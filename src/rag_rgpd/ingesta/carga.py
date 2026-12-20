"""Carga del corpus en Postgres: documentos, unidades y trozos.

Idempotente y conservadora con los embeddings: solo se borran (en cascada)
los trozos cuyo texto cambia o que sobran, así que recargar el mismo corpus
no obliga a recalcular ningún vector.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date

import psycopg

from rag_rgpd.ingesta.modelo import Unidad
from rag_rgpd.ingesta.troceado import ESTRATEGIAS, trocear_todo


def cargar(
    conn: psycopg.Connection,
    unidades: list[Unidad],
    meta: dict,
    estrategias: Iterable[str] = ESTRATEGIAS,
) -> dict[str, int]:
    resumen: dict[str, int] = {}
    with conn.transaction():
        for doc, d in meta["documentos"].items():
            conn.execute(
                """
                INSERT INTO documentos
                    (id, titulo, fuente_url, version_fuente, descargado_en, sha256, fecha_corte)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET
                    titulo = EXCLUDED.titulo, fuente_url = EXCLUDED.fuente_url,
                    version_fuente = EXCLUDED.version_fuente,
                    descargado_en = EXCLUDED.descargado_en, sha256 = EXCLUDED.sha256,
                    fecha_corte = EXCLUDED.fecha_corte
                """,
                (
                    doc,
                    d["titulo"],
                    d["fuente_url"],
                    d["version_fuente"],
                    meta["descargado_en"],
                    d["sha256"],
                    date.fromisoformat(meta["fecha_corte"]),
                ),
            )

        ids = [u.id for u in unidades]
        conn.execute("DELETE FROM unidades WHERE NOT (id = ANY(%s))", (ids,))
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO unidades
                    (id, documento_id, tipo, numero, titulo, ruta, texto, url, orden,
                     notas, vigencia)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, to_date(%s, 'YYYYMMDD'))
                ON CONFLICT (id) DO UPDATE SET
                    documento_id = EXCLUDED.documento_id, tipo = EXCLUDED.tipo,
                    numero = EXCLUDED.numero, titulo = EXCLUDED.titulo, ruta = EXCLUDED.ruta,
                    texto = EXCLUDED.texto, url = EXCLUDED.url, orden = EXCLUDED.orden,
                    notas = EXCLUDED.notas, vigencia = EXCLUDED.vigencia
                """,
                [
                    (
                        u.id,
                        u.documento_id,
                        u.tipo,
                        u.numero,
                        u.titulo,
                        u.ruta,
                        u.texto,
                        u.url,
                        u.orden,
                        u.notas,
                        u.vigencia,
                    )
                    for u in unidades
                ],
            )
        resumen["unidades"] = len(unidades)

        for estrategia in estrategias:
            deseados = {
                (t.unidad_id, t.posicion): (t.apartado, t.texto)
                for t in trocear_todo(unidades, estrategia)
            }
            existentes = {
                (uid, pos): (tid, ap, txt)
                for tid, uid, pos, ap, txt in conn.execute(
                    "SELECT id, unidad_id, posicion, apartado, texto FROM trozos "
                    "WHERE estrategia = %s",
                    (estrategia,),
                )
            }
            sobran = [
                tid
                for clave, (tid, ap, txt) in existentes.items()
                if deseados.get(clave) != (ap, txt)
            ]
            conn.execute("DELETE FROM trozos WHERE id = ANY(%s)", (sobran,))
            nuevos = [
                (uid, estrategia, pos, ap, txt)
                for (uid, pos), (ap, txt) in deseados.items()
                if (uid, pos) not in existentes or existentes[(uid, pos)][0] in sobran
            ]
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO trozos (unidad_id, estrategia, posicion, apartado, texto) "
                    "VALUES (%s, %s, %s, %s, %s)",
                    nuevos,
                )
            resumen[estrategia] = len(deseados)
            resumen[f"{estrategia}:nuevos"] = len(nuevos)
    return resumen
