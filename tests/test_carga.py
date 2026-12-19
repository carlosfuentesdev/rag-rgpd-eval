"""Carga del corpus real en Postgres (solo en CI, con el contenedor pgvector)."""

import numpy as np

from rag_rgpd.ingesta import corpus
from rag_rgpd.ingesta.carga import cargar
from rag_rgpd.ingesta.troceado import trocear_todo

ESTRATEGIAS = ("apartado-1500", "articulo-4000")


def test_carga_completa_e_integra(conn):
    unidades, meta = corpus.leer()
    resumen = cargar(conn, unidades, meta, ESTRATEGIAS)
    assert resumen["unidades"] == 416
    for e in ESTRATEGIAS:
        n = conn.execute("SELECT count(*) FROM trozos WHERE estrategia = %s", (e,)).fetchone()[0]
        assert n == len(trocear_todo(unidades, e)) == resumen[e]

    por_id = {u.id: u for u in unidades}
    for uid in ("RGPD:art:6", "RGPD:art:17", "RGPD:art:4", "LOPDGDD:art:7", "LOPDGDD:art:53-bis"):
        texto, url = conn.execute(
            "SELECT texto, url FROM unidades WHERE id = %s", (uid,)
        ).fetchone()
        assert texto == por_id[uid].texto
        assert url == por_id[uid].url

    vig, notas = conn.execute(
        "SELECT vigencia::text, notas FROM unidades WHERE id = 'LOPDGDD:art:23'"
    ).fetchone()
    assert vig == "2025-12-28" and len(notas) == 1
    docs = dict(conn.execute("SELECT id, version_fuente FROM documentos").fetchall())
    assert docs["RGPD"].startswith("DO L 119/1 de 4.5.2016, con las correcciones de errores")


def test_recarga_conserva_embeddings(conn):
    unidades, meta = corpus.leer()
    cargar(conn, unidades, meta, ESTRATEGIAS)
    ids = [r[0] for r in conn.execute("SELECT id FROM trozos ORDER BY id")]
    conn.execute(
        "INSERT INTO embeddings (trozo_id, modelo, dimension, embedding) "
        "SELECT id, 'prueba', 2, %s FROM trozos",
        (np.array([1.0, 0.0]),),
    )

    # Recargar lo mismo no toca nada.
    resumen = cargar(conn, unidades, meta, ESTRATEGIAS)
    assert all(resumen[f"{e}:nuevos"] == 0 for e in ESTRATEGIAS)
    assert [r[0] for r in conn.execute("SELECT id FROM trozos ORDER BY id")] == ids

    # Si cambia una unidad, solo se rehacen sus trozos (y se pierden sus vectores).
    cambiada = next(u for u in unidades if u.id == "RGPD:art:99")
    cambiada.apartados[0].lineas[0] += " (cambio)"
    resumen = cargar(conn, unidades, meta, ESTRATEGIAS)
    assert resumen["apartado-1500:nuevos"] == 1
    assert resumen["articulo-4000:nuevos"] == 1
    sin_vector = conn.execute(
        "SELECT t.unidad_id FROM trozos t LEFT JOIN embeddings e ON e.trozo_id = t.id "
        "WHERE e.trozo_id IS NULL"
    ).fetchall()
    assert {r[0] for r in sin_vector} == {"RGPD:art:99"}
