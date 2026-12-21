"""python -m rag_rgpd.ingesta {descargar|procesar|cargar|verificar}"""

from __future__ import annotations

import argparse
import sys

from rag_rgpd.config import cargar_env
from rag_rgpd.db import conectar, migrar
from rag_rgpd.ingesta import corpus, fuentes


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m rag_rgpd.ingesta")
    p.add_argument("orden", choices=["descargar", "procesar", "cargar", "verificar"])
    args = p.parse_args(argv)
    cargar_env()

    if args.orden == "descargar":
        reg = fuentes.descargar(corpus.DIR_RAW)
        for doc in fuentes.FUENTES:
            print(f"{doc}: {reg[doc]['bytes']} bytes, sha256 {reg[doc]['sha256'][:12]}…")
    elif args.orden == "procesar":
        unidades, meta = corpus.procesar()
        corpus.escribir(unidades, meta)
        print(
            f"{len(unidades)} unidades escritas en {corpus.DIR_CORPUS} "
            "(integridad, correcciones y cotejo comprobados)"
        )
    elif args.orden == "verificar":
        from rag_rgpd.ingesta import verificacion

        return verificacion.informar(verificacion.verificar())
    else:
        from rag_rgpd.ingesta.carga import cargar

        unidades, meta = corpus.leer()
        with conectar() as conn:
            migrar(conn)
            for clave, valor in cargar(conn, unidades, meta).items():
                print(f"{clave}: {valor}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
