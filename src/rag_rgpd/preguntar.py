"""Pregunta suelta desde la línea de comandos (para probar a mano).

    python -m rag_rgpd.preguntar "¿Qué plazo hay para notificar una brecha?"
    python -m rag_rgpd.preguntar --sin-rag "..."

No registra la pregunta en ningún sitio.
"""

from __future__ import annotations

import argparse
import sys

from rag_rgpd.config import cargar_env
from rag_rgpd.db import conectar, registrar_vector
from rag_rgpd.modelos import crear_embeddings, crear_llm
from rag_rgpd.recuperacion import Recuperador
from rag_rgpd.respuesta import Asistente

GENERADOR = "google:gemini-3.5-flash-lite"  # ADR-005
EMBEDDINGS = "google:gemini-embedding-001"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m rag_rgpd.preguntar")
    p.add_argument("pregunta")
    p.add_argument("--generador", default=GENERADOR)
    p.add_argument("--embeddings", default=EMBEDDINGS)
    p.add_argument("--estrategia", default="apartado-1500")
    p.add_argument("--modo", default="hibrido", choices=["vector", "texto", "hibrido"])
    p.add_argument("-k", type=int, default=8)
    p.add_argument("--sin-rag", action="store_true")
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    cargar_env()
    with conectar() as conn:
        registrar_vector(conn)
        ids = {r[0] for r in conn.execute("SELECT id FROM unidades")}
        rec = None
        if not a.sin_rag:
            emb = crear_embeddings(a.embeddings) if a.modo != "texto" else None
            rec = Recuperador(conn, emb, a.estrategia, a.modo, a.k)
        r = Asistente(crear_llm(a.generador), ids, rec).responder(a.pregunta)
    print(r.texto)
    print()
    print(f"Recuperadas: {', '.join(r.unidades_recuperadas) or '—'}")
    print(f"Citas válidas: {', '.join(r.citas_validas) or '—'}")
    if r.citas_inexistentes or r.citas_no_recuperadas:
        print(
            f"Citas inválidas: inexistentes {r.citas_inexistentes}, "
            f"no recuperadas {r.citas_no_recuperadas}"
        )
    entrada, salida = r.tokens
    print(f"Tokens: {entrada} entrada / {salida} salida · {r.latencia_total_s:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
