"""Recuperación de trozos: vectorial, léxica (texto completo en español) e híbrida.

Búsqueda exacta, sin índice ANN (ADR-001). La híbrida fusiona las dos listas
con Reciprocal Rank Fusion (RRF), que no necesita calibrar las escalas de
puntuación de cada búsqueda.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import psycopg

from rag_rgpd.modelos import ClienteEmbeddings, Uso

Modo = Literal["vector", "texto", "hibrido"]
RRF_K = 60


@dataclass(frozen=True)
class Recuperado:
    trozo_id: int
    unidad_id: str
    documento_id: str
    titulo: str | None
    url: str
    texto: str
    puntuacion: float


@dataclass
class ResultadoBusqueda:
    trozos: list[Recuperado]
    uso_embedding: Uso | None
    latencia_bd_s: float

    @property
    def unidades(self) -> list[str]:
        """Unidades recuperadas, sin repetir, en orden de aparición."""
        vistas: list[str] = []
        for t in self.trozos:
            if t.unidad_id not in vistas:
                vistas.append(t.unidad_id)
        return vistas


_COLUMNAS = "t.id, t.unidad_id, u.documento_id, u.titulo, u.url, t.texto"


def buscar_vector(
    conn: psycopg.Connection, vector: np.ndarray, modelo: str, estrategia: str, k: int
) -> list[Recuperado]:
    filas = conn.execute(
        f"""
        SELECT {_COLUMNAS}, 1 - (e.embedding <=> %(v)s) AS similitud
        FROM embeddings e
        JOIN trozos t ON t.id = e.trozo_id
        JOIN unidades u ON u.id = t.unidad_id
        WHERE e.modelo = %(m)s AND t.estrategia = %(e)s
        ORDER BY e.embedding <=> %(v)s
        LIMIT %(k)s
        """,  # noqa: S608 - solo se interpolan nombres de columna fijos
        {"v": vector, "m": modelo, "e": estrategia, "k": k},
    ).fetchall()
    return [Recuperado(*f[:6], float(f[6])) for f in filas]


def consulta_ts(texto: str) -> str | None:
    """Pregunta en lenguaje natural -> tsquery 'a | b | c' (cualquiera de las palabras).

    Con AND (plainto_tsquery) una pregunta natural casi nunca casa con un
    trozo; con OR, ts_rank_cd premia los que contienen más términos. Solo se
    dejan letras y dígitos, así que no hay sintaxis de tsquery que inyectar.
    """
    normal = unicodedata.normalize("NFC", texto.lower())
    palabras = [p for p in re.findall(r"[0-9a-záéíóúüñ]+", normal) if len(p) > 2]
    return " | ".join(dict.fromkeys(palabras)) or None


def buscar_texto(
    conn: psycopg.Connection, consulta: str, estrategia: str, k: int
) -> list[Recuperado]:
    q = consulta_ts(consulta)
    if not q:
        return []
    filas = conn.execute(
        f"""
        SELECT {_COLUMNAS}, ts_rank_cd(t.tsv, q) AS rango
        FROM trozos t
        JOIN unidades u ON u.id = t.unidad_id,
             to_tsquery('spanish', %(q)s) q
        WHERE t.estrategia = %(e)s AND t.tsv @@ q
        ORDER BY rango DESC, t.id
        LIMIT %(k)s
        """,  # noqa: S608 - solo se interpolan nombres de columna fijos
        {"q": q, "e": estrategia, "k": k},
    ).fetchall()
    return [Recuperado(*f[:6], float(f[6])) for f in filas]


def fusionar_rrf(listas: list[list[Recuperado]], k: int, rrf_k: int = RRF_K) -> list[Recuperado]:
    puntos: dict[int, float] = {}
    por_id: dict[int, Recuperado] = {}
    for lista in listas:
        for rango, r in enumerate(lista, start=1):
            puntos[r.trozo_id] = puntos.get(r.trozo_id, 0.0) + 1.0 / (rrf_k + rango)
            por_id.setdefault(r.trozo_id, r)
    orden = sorted(puntos, key=lambda i: (-puntos[i], i))[:k]
    return [Recuperado(**{**por_id[i].__dict__, "puntuacion": round(puntos[i], 6)}) for i in orden]


class CacheVectores:
    """Vectores de consultas ya calculados, opcionalmente persistidos en un .jsonl.

    La cuota gratuita de embeddings de Google es de 1.000 textos al día por
    modelo (ADR-005): repetir la misma pregunta en cada configuración de la
    evaluación no debe gastarla. La clave es un hash de modelo y pregunta, así
    que el fichero no guarda el texto de las preguntas.
    """

    def __init__(self, ruta: Path | None = None):
        self.ruta = ruta
        self._datos: dict[str, tuple[np.ndarray, Uso]] = {}
        if ruta and ruta.is_file():
            for linea in ruta.read_text(encoding="utf-8").splitlines():
                d = json.loads(linea)
                uso = Uso(**d["uso"])
                self._datos[d["clave"]] = (np.asarray(d["vector"], dtype=np.float32), uso)

    @staticmethod
    def clave(modelo: str, texto: str) -> str:
        return hashlib.sha256(f"{modelo}\n{texto}".encode()).hexdigest()

    def get(self, modelo: str, texto: str) -> tuple[np.ndarray, Uso] | None:
        return self._datos.get(self.clave(modelo, texto))

    def put(self, modelo: str, texto: str, vector: np.ndarray, uso: Uso) -> None:
        clave = self.clave(modelo, texto)
        self._datos[clave] = (vector, uso)
        if self.ruta:
            self.ruta.parent.mkdir(parents=True, exist_ok=True)
            with self.ruta.open("a", encoding="utf-8") as f:
                registro = {"clave": clave, "uso": uso.__dict__, "vector": vector.tolist()}
                f.write(json.dumps(registro) + "\n")


@dataclass
class Recuperador:
    conn: psycopg.Connection
    embeddings: ClienteEmbeddings | None
    estrategia: str = "apartado-1500"
    modo: Modo = "hibrido"
    k: int = 8
    candidatos: int = 30  # tamaño de cada lista antes de fusionar (modo híbrido)
    cache: CacheVectores = field(default_factory=CacheVectores, repr=False)
    # Neon suspende la base tras unos minutos sin uso y corta las conexiones:
    # si se da, se abre otra y se repite la consulta una vez.
    reconectar: Callable[[], psycopg.Connection] | None = field(default=None, repr=False)

    def vector_consulta(self, pregunta: str) -> tuple[np.ndarray, Uso, bool]:
        """Vector de la pregunta; con caché para no repetir llamadas en la evaluación."""
        nombre = self.embeddings.nombre
        guardado = self.cache.get(nombre, pregunta)
        if guardado is not None:
            return guardado[0], guardado[1], True
        base, _, dim = nombre.partition("@")
        en_base = self.cache.get(base, pregunta) if dim else None
        if en_base is not None:
            # Matryoshka: truncar y normalizar el vector completo da el mismo que
            # pedir la dimensión a la API (ADR-005), y no gasta cuota.
            vector = en_base[0][: int(dim)]
            vector = vector / np.linalg.norm(vector)
            uso = Uso(nombre)
            self.cache.put(nombre, pregunta, vector, uso)
            return vector, uso, True
        (vector,), uso = self.embeddings.embeber([pregunta], "consulta")
        self.cache.put(self.embeddings.nombre, pregunta, vector, uso)
        return vector, uso, False

    def _con_reconexion(self, funcion, *args):
        try:
            return funcion(self.conn, *args)
        except psycopg.OperationalError:
            if self.reconectar is None:
                raise
            self.conn = self.reconectar()
            return funcion(self.conn, *args)

    def buscar(self, pregunta: str) -> ResultadoBusqueda:
        uso = None
        vector = None
        if self.modo in ("vector", "hibrido"):
            if self.embeddings is None:
                raise ValueError(f"El modo {self.modo} necesita un modelo de embeddings")
            vector, uso, _ = self.vector_consulta(pregunta)
        inicio = time.perf_counter()
        if self.modo == "vector":
            nombre = self.embeddings.nombre
            trozos = self._con_reconexion(buscar_vector, vector, nombre, self.estrategia, self.k)
        elif self.modo == "texto":
            trozos = self._con_reconexion(buscar_texto, pregunta, self.estrategia, self.k)
        else:
            nombre, n = self.embeddings.nombre, self.candidatos
            v = self._con_reconexion(buscar_vector, vector, nombre, self.estrategia, n)
            t = self._con_reconexion(buscar_texto, pregunta, self.estrategia, n)
            trozos = fusionar_rrf([v, t], self.k)
        return ResultadoBusqueda(trozos, uso, time.perf_counter() - inicio)
