"""Calcula los embeddings que faltan para un modelo y lo guarda en Postgres.

    python -m rag_rgpd.indexar --modelo google:gemini-embedding-001

Reanudable: solo procesa los trozos que aún no tienen vector para ese
modelo, y confirma cada lote. Las llamadas van espaciadas (modelos.RITMOS).
La cuota gratuita de embeddings de Google es de 1.000 textos al día por
modelo (ADR-005): ``--max-textos`` la respeta, y las estrategias se procesan
en el orden dado, así que la principal se completa primero.
"""

from __future__ import annotations

import argparse
import sys
import time

import psycopg

from rag_rgpd.config import cargar_env
from rag_rgpd.db import conectar, conectar_con_vector, registrar_vector
from rag_rgpd.ingesta.troceado import ESTRATEGIAS
from rag_rgpd.modelos import RITMOS, ErrorModelo, crear_embeddings


def _insertar(conn, filas) -> None:
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO embeddings (trozo_id, modelo, dimension, embedding) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
            filas,
        )


def indexar(
    conn, cliente, estrategias, lote: int = 20, reconectar=None, max_textos: int | None = None
) -> dict:
    pendientes = conn.execute(
        """
        SELECT t.id, t.texto FROM trozos t
        WHERE t.estrategia = ANY(%s)
          AND NOT EXISTS (
              SELECT 1 FROM embeddings e WHERE e.trozo_id = t.id AND e.modelo = %s
          )
        ORDER BY array_position(%s, t.estrategia), t.id
        """,
        (list(estrategias), cliente.nombre, list(estrategias)),
    ).fetchall()
    resumen = {"pendientes": len(pendientes), "trozos": 0, "llamadas": 0, "reintentos": 0}
    resumen["tokens"] = 0
    if max_textos is not None:
        pendientes = pendientes[:max_textos]
    inicio = time.perf_counter()
    for i in range(0, len(pendientes), lote):
        bloque = pendientes[i : i + lote]
        try:
            vectores, uso = cliente.embeber([t for _, t in bloque], "pasaje")
        except ErrorModelo as e:
            # Lo ya confirmado se queda; se informa y se para (p. ej. cuota diaria agotada).
            resumen["detenido"] = str(e)[:200]
            break
        filas = [
            (tid, cliente.nombre, len(v), v) for (tid, _), v in zip(bloque, vectores, strict=True)
        ]
        try:
            _insertar(conn, filas)
        except psycopg.OperationalError:
            # Neon suspende la base si pasa un rato sin consultas (p. ej. durante
            # esperas por cuota): se reconecta y se repite el lote, que es idempotente.
            if reconectar is None:
                raise
            conn = reconectar()
            _insertar(conn, filas)
        resumen["trozos"] += len(bloque)
        resumen["llamadas"] += 1
        resumen["reintentos"] += uso.reintentos
        resumen["tokens"] += uso.tokens_entrada
        print(f"  {i + len(bloque)}/{len(pendientes)}", file=sys.stderr)
    resumen["segundos"] = round(time.perf_counter() - inicio, 1)
    return resumen


def derivar_truncado(conn, origen: str, dimension: int) -> dict:
    """Crea 'origen@dimension' truncando y normalizando los vectores de 'origen'.

    Válido para modelos Matryoshka como gemini-embedding-2: se comprobó que
    pedir outputDimensionality=768 a la API da el mismo vector (coseno 1,000000)
    que truncar el de 3.072 y normalizar (ADR-005). Sin llamadas a la API.
    """
    destino = f"{origen}@{dimension}"
    with conn.transaction():
        n = conn.execute(
            """
            INSERT INTO embeddings (trozo_id, modelo, dimension, embedding)
            SELECT trozo_id, %(d)s, %(n)s,
                   l2_normalize(subvector(embedding, 1, %(n)s)::vector)
            FROM embeddings WHERE modelo = %(o)s
            ON CONFLICT DO NOTHING
            """,
            {"d": destino, "n": dimension, "o": origen},
        ).rowcount
    return {"modelo": destino, "derivados": n}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m rag_rgpd.indexar")
    p.add_argument("--modelo", required=True)
    p.add_argument("--estrategias", nargs="*", default=list(ESTRATEGIAS))
    p.add_argument("--lote", type=int, default=20)
    p.add_argument("--intervalo", type=float, help="segundos mínimos entre llamadas")
    p.add_argument("--max-textos", type=int, help="tope de textos en esta ejecución (cuota)")
    p.add_argument("--truncar-a", type=int, help="derivar MODELO@N de los vectores de MODELO")
    a = p.parse_args(argv)
    cargar_env()
    with conectar() as conn:
        registrar_vector(conn)
        if a.truncar_a:
            print(derivar_truncado(conn, a.modelo, a.truncar_a))
            return 0
        cliente = crear_embeddings(a.modelo)
        if a.intervalo:
            RITMOS[a.modelo.split(":")[0] + "-emb"].intervalo_s = a.intervalo
        resumen = indexar(conn, cliente, a.estrategias, a.lote, conectar_con_vector, a.max_textos)
        print(resumen)
    return 1 if "detenido" in resumen else 0


if __name__ == "__main__":
    sys.exit(main())
