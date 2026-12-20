"""Arnés de evaluación sobre el conjunto de oro (ADR-007).

Dos niveles, que se pueden lanzar por separado:

- **recuperación** (sin generar, solo embeddings de las preguntas): acierto@k,
  cobertura de las unidades esperadas y MRR, por configuración de búsqueda;
- **respuesta** (con el generador, con o sin RAG): abstención correcta e
  indebida, validez de las citas, cita de la unidad esperada, tokens y
  latencias. La corrección y la alucinación las añade el juez (``juez.py``).

    python -m rag_rgpd.evaluar recuperacion --embeddings google:gemini-embedding-001 \
        --estrategias apartado-1500 --modos vector texto hibrido -k 4 8 12
    python -m rag_rgpd.evaluar respuesta --generador google:gemini-3.5-flash-lite \
        --embeddings google:gemini-embedding-001 [--sin-rag]

Cada ejecución escribe en ``docs/evaluacion/AAAA-MM-DD/``: un ``.jsonl`` por
configuración (una línea por pregunta) y un ``resumen-*.json``. Todas las
cifras son las que salgan: un fallo de la API se registra como fallo.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from rag_rgpd.ingesta import corpus
from rag_rgpd.modelos import ErrorModelo
from rag_rgpd.oro import PreguntaOro

DIR = corpus.RAIZ / "docs" / "evaluacion"
CACHE = corpus.RAIZ / "data" / "cache" / "vectores_consultas.jsonl"


# ---------------------------------------------------------------- recuperación


def puntuar_recuperacion(esperadas: Iterable[str], recuperadas: list[str]) -> dict:
    """Acierto (alguna esperada recuperada), cobertura y rango recíproco."""
    esperadas = list(esperadas)
    rango = next((i + 1 for i, u in enumerate(recuperadas) if u in esperadas), None)
    return {
        "acierto": rango is not None,
        "cobertura": sum(u in recuperadas for u in esperadas) / len(esperadas),
        "rr": 1 / rango if rango else 0.0,
        "rango": rango,
    }


def resumir_recuperacion(filas: list[dict]) -> dict:
    con = [f for f in filas if f["unidades_esperadas"]]
    if not con:
        return {"n": 0}
    return {
        "n": len(con),
        "acierto": _media(f["acierto"] for f in con),
        "cobertura": _media(f["cobertura"] for f in con),
        "mrr": _media(f["rr"] for f in con),
        "por_tipo": {
            t: {
                "n": len(g),
                "acierto": _media(f["acierto"] for f in g),
                "cobertura": _media(f["cobertura"] for f in g),
            }
            for t, g in _agrupar(con, "tipo").items()
        },
    }


def evaluar_recuperacion(recuperador, preguntas: list[PreguntaOro]) -> list[dict]:
    filas = []
    for p in preguntas:
        if not p.unidades:
            continue
        b = recuperador.buscar(p.pregunta)
        filas.append(
            {
                "id": p.id,
                "tipo": p.tipo,
                "unidades_esperadas": list(p.unidades),
                "recuperadas": b.unidades,
                **puntuar_recuperacion(p.unidades, b.unidades),
                "latencia_bd_s": round(b.latencia_bd_s, 3),
            }
        )
    return filas


# ------------------------------------------------------------------- respuesta


@dataclass
class FilaRespuesta:
    id: str
    tipo: str
    abstencion_esperada: bool
    con_rag: bool
    error: str | None = None
    texto: str = ""
    abstencion: bool = False
    citas: list[str] | None = None
    citas_inexistentes: list[str] | None = None
    citas_no_recuperadas: list[str] | None = None
    unidades_esperadas: list[str] | None = None
    unidades_recuperadas: list[str] | None = None
    cita_esperada: bool = False  # cita al menos una unidad esperada
    acierto_busqueda: bool | None = None
    tokens_entrada: int = 0
    tokens_salida: int = 0
    latencia_generacion_s: float = 0.0
    latencia_con_reintentos_s: float = 0.0
    latencia_total_s: float = 0.0  # recuperación + generación, sin esperas de ritmo
    latencia_reloj_s: float = 0.0
    reintentos: int = 0


def evaluar_respuestas(asistente, preguntas: list[PreguntaOro], pausa_s: float = 0.0):
    """Responde cada pregunta; un fallo de la API se anota y se sigue."""
    filas: list[FilaRespuesta] = []
    for i, p in enumerate(preguntas):
        fila = FilaRespuesta(p.id, p.tipo, p.abstencion_esperada, asistente.recuperador is not None)
        fila.unidades_esperadas = list(p.unidades)
        try:
            r = asistente.responder(p.pregunta)
        except ErrorModelo as e:
            fila.error = str(e)[:300]
            print(f"  {p.id} error: {fila.error[:100]}", file=sys.stderr)
            filas.append(fila)
            continue
        gen = r.usos[-1]
        fila.texto = r.texto
        fila.abstencion = r.abstencion
        fila.citas = r.citas
        fila.citas_inexistentes = r.citas_inexistentes
        fila.citas_no_recuperadas = r.citas_no_recuperadas
        fila.unidades_recuperadas = r.unidades_recuperadas
        fila.cita_esperada = bool(set(r.citas_validas) & set(p.unidades))
        if r.con_rag and p.unidades:
            fila.acierto_busqueda = bool(set(r.unidades_recuperadas) & set(p.unidades))
        fila.tokens_entrada, fila.tokens_salida = r.tokens
        fila.latencia_generacion_s = round(gen.latencia_s, 3)
        fila.latencia_con_reintentos_s = round(gen.latencia_con_reintentos_s, 3)
        fila.latencia_total_s = round(r.latencia_total_s, 3)
        fila.latencia_reloj_s = round(r.latencia_reloj_s, 3)
        fila.reintentos = gen.reintentos
        filas.append(fila)
        print(f"  {i + 1}/{len(preguntas)} {p.id} {r.latencia_total_s:.1f} s", file=sys.stderr)
        if pausa_s:
            time.sleep(pausa_s)
    return filas


def resumir_respuestas(filas: list[FilaRespuesta]) -> dict:
    ok = [f for f in filas if f.error is None]
    con_resp = [f for f in ok if not f.abstencion_esperada]
    sin_resp = [f for f in ok if f.abstencion_esperada]
    respondidas = [f for f in con_resp if not f.abstencion]
    citas = [c for f in ok for c in (f.citas or [])]
    malas = [c for f in ok for c in (f.citas_inexistentes or []) + (f.citas_no_recuperadas or [])]
    inexistentes = [c for f in ok for c in (f.citas_inexistentes or [])]
    lat = [f.latencia_generacion_s for f in ok]
    lat_r = [f.latencia_con_reintentos_s for f in ok]
    lat_t = [f.latencia_total_s for f in ok]
    return {
        "n": len(filas),
        "fallos_api": len(filas) - len(ok),
        "abstencion_correcta": _media(f.abstencion for f in sin_resp),
        "abstencion_indebida": _media(f.abstencion for f in con_resp),
        "respuestas_con_cita": _media(bool(f.citas) for f in respondidas),
        "cita_esperada": _media(f.cita_esperada for f in respondidas),
        "citas_total": len(citas),
        "citas_validas": (1 - len(malas) / len(citas)) if citas else None,
        "citas_inexistentes": len(inexistentes),
        "acierto_busqueda": _media(
            f.acierto_busqueda for f in con_resp if f.acierto_busqueda is not None
        ),
        "tokens_entrada_media": _media(f.tokens_entrada for f in ok),
        "tokens_salida_media": _media(f.tokens_salida for f in ok),
        "latencia_generacion_p50_s": _percentil(lat, 50),
        "latencia_generacion_p95_s": _percentil(lat, 95),
        "latencia_con_reintentos_p95_s": _percentil(lat_r, 95),
        "latencia_total_p50_s": _percentil(lat_t, 50),
        "latencia_total_p95_s": _percentil(lat_t, 95),
        "reintentos": sum(f.reintentos for f in ok),
        "por_tipo": {
            t: {
                "n": len(g),
                "abstencion": _media(f.abstencion for f in g),
                "cita_esperada": _media(f.cita_esperada for f in g if not f.abstencion),
            }
            for t, g in _agrupar(ok, "tipo").items()
        },
    }


# --------------------------------------------------------------------- utilidades


def _media(valores: Iterable) -> float | None:
    v = [float(x) for x in valores]
    return round(statistics.fmean(v), 4) if v else None


def _percentil(valores: list[float], p: int) -> float | None:
    """Percentil por el método del rango más cercano (sin interpolar)."""
    if not valores:
        return None
    orden = sorted(valores)
    i = max(0, min(len(orden) - 1, -(-p * len(orden) // 100) - 1))
    return round(orden[i], 3)


def _agrupar(filas, clave: str) -> dict[str, list]:
    grupos: dict[str, list] = {}
    for f in filas:
        valor = f[clave] if isinstance(f, dict) else getattr(f, clave)
        grupos.setdefault(valor, []).append(f)
    return grupos


def nombre_config(**partes) -> str:
    texto = "_".join(f"{v}" for v in partes.values() if v not in (None, ""))
    return texto.replace(":", "-").replace("/", "-").replace("@", "-")


def guardar(nombre: str, filas: list, resumen: dict, meta: dict) -> Path:
    destino = DIR / date.today().isoformat()
    destino.mkdir(parents=True, exist_ok=True)
    with (destino / f"{nombre}.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for fila in filas:
            datos = asdict(fila) if hasattr(fila, "__dataclass_fields__") else fila
            f.write(json.dumps(datos, ensure_ascii=False) + "\n")
    ruta = destino / f"resumen-{nombre}.json"
    ruta.write_text(
        json.dumps({**meta, "resumen": resumen}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return ruta


# ------------------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    from rag_rgpd import oro
    from rag_rgpd.config import cargar_env
    from rag_rgpd.db import conectar_con_vector
    from rag_rgpd.modelos import crear_embeddings, crear_llm
    from rag_rgpd.recuperacion import CacheVectores, Recuperador
    from rag_rgpd.respuesta import Asistente

    p = argparse.ArgumentParser(prog="python -m rag_rgpd.evaluar")
    p.add_argument("nivel", choices=["recuperacion", "respuesta"])
    p.add_argument("--embeddings", default="google:gemini-embedding-001")
    p.add_argument("--estrategias", nargs="+", default=["apartado-1500"])
    p.add_argument("--modos", nargs="+", default=["hibrido"])
    p.add_argument("-k", nargs="+", type=int, default=[8])
    p.add_argument("--generador", default="google:gemini-3.5-flash-lite")
    p.add_argument("--sin-rag", action="store_true")
    p.add_argument("--solo", nargs="*", help="ids de preguntas (para pruebas)")
    p.add_argument("--pausa", type=float, default=0.0, help="segundos extra entre preguntas")
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cargar_env()

    preguntas = oro.cargar()
    if a.solo:
        preguntas = [q for q in preguntas if q.id in set(a.solo)]
    cache = CacheVectores(CACHE)
    with conectar_con_vector() as conn:
        ids = {r[0] for r in conn.execute("SELECT id FROM unidades")}
        meta_base = {"fecha": date.today().isoformat(), "preguntas": len(preguntas)}
        if a.nivel == "recuperacion":
            for estrategia in a.estrategias:
                for modo in a.modos:
                    emb = crear_embeddings(a.embeddings) if modo != "texto" else None
                    for k in a.k:
                        rec = Recuperador(conn, emb, estrategia, modo, k, cache=cache)
                        rec.reconectar = conectar_con_vector
                        filas = evaluar_recuperacion(rec, preguntas)
                        res = resumir_recuperacion(filas)
                        emb_nombre = a.embeddings if modo != "texto" else None
                        nombre = nombre_config(
                            n="rec", e=emb_nombre, s=estrategia, m=modo, k=f"k{k}"
                        )
                        meta = {
                            **meta_base,
                            "nivel": "recuperacion",
                            "embeddings": emb_nombre,
                            "estrategia": estrategia,
                            "modo": modo,
                            "k": k,
                        }
                        guardar(nombre, filas, res, meta)
                        print(
                            f"{nombre}: acierto {res.get('acierto')} "
                            f"cobertura {res.get('cobertura')} mrr {res.get('mrr')}"
                        )
            return 0

        rec = None
        if not a.sin_rag:
            modo, k, estrategia = a.modos[0], a.k[0], a.estrategias[0]
            emb = crear_embeddings(a.embeddings) if modo != "texto" else None
            rec = Recuperador(conn, emb, estrategia, modo, k, cache=cache)
            rec.reconectar = conectar_con_vector
            rec.buscar("calentamiento")  # Neon puede estar suspendido (ADR-002)
        asistente = Asistente(crear_llm(a.generador), ids, rec)
        filas = evaluar_respuestas(asistente, preguntas, a.pausa)
        res = resumir_respuestas(filas)
        if a.sin_rag:
            nombre = nombre_config(n="resp", g=a.generador, r="sin-rag")
            meta = {**meta_base, "nivel": "respuesta", "generador": a.generador, "con_rag": False}
        else:
            emb_nombre = a.embeddings if modo != "texto" else None  # la léxica no usa
            nombre = nombre_config(
                n="resp", g=a.generador, e=emb_nombre, s=estrategia, m=modo, k=f"k{k}"
            )
            meta = {
                **meta_base,
                "nivel": "respuesta",
                "generador": a.generador,
                "con_rag": True,
                "embeddings": emb_nombre,
                "estrategia": estrategia,
                "modo": modo,
                "k": k,
            }
        print(guardar(nombre, filas, res, meta))
        print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
