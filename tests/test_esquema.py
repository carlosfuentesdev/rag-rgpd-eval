import numpy as np
import psycopg
import pytest

from rag_rgpd.db import migrar

SHA = "0" * 64


def _poblar(conn):
    conn.execute(
        "INSERT INTO documentos VALUES ('RGPD', 'Reglamento (UE) 2016/679', "
        "'https://eur-lex.europa.eu/', 'DO L 119 de 4.5.2016', now(), %s)",
        (SHA,),
    )
    conn.execute(
        "INSERT INTO unidades (id, documento_id, tipo, numero, titulo, texto, url, orden) "
        "VALUES ('RGPD:art:17', 'RGPD', 'articulo', '17', 'Derecho de supresión', "
        "'El interesado tendrá derecho a obtener la supresión de los datos.', "
        "'https://eur-lex.europa.eu/#art_17', 17)"
    )
    ids = []
    for pos, texto in enumerate(["supresión de los datos personales", "portabilidad de datos"]):
        fila = conn.execute(
            "INSERT INTO trozos (unidad_id, estrategia, posicion, texto) "
            "VALUES ('RGPD:art:17', 'apartado', %s, %s) RETURNING id",
            (pos, texto),
        ).fetchone()
        ids.append(fila[0])
    return ids


def test_migrar_es_idempotente(conn):
    assert migrar(conn) == []
    nombres = [r[0] for r in conn.execute("SELECT nombre FROM migraciones ORDER BY nombre")]
    assert nombres == ["001_esquema.sql", "002_unidades_metadatos.sql", "003_demo_uso.sql"]


def test_busqueda_por_coseno_y_texto(conn):
    a, b = _poblar(conn)
    conn.execute(
        "INSERT INTO embeddings VALUES (%s, 'prueba', 3, %s), (%s, 'prueba', 3, %s)",
        (a, np.array([1.0, 0.0, 0.0]), b, np.array([0.0, 1.0, 0.0])),
    )
    sql = """
        SELECT trozo_id FROM embeddings
        WHERE modelo = 'prueba'
        ORDER BY embedding <=> %s
        LIMIT 1
    """
    cercano = conn.execute(sql, (np.array([0.9, 0.1, 0.0]),)).fetchone()[0]
    assert cercano == a

    # Columna tsv generada con el diccionario español: 'dato personal' casa con
    # 'datos personales' por la raíz, y el segundo trozo no dice 'personal'.
    por_texto = conn.execute(
        "SELECT id FROM trozos WHERE tsv @@ plainto_tsquery('spanish', 'dato personal')"
    ).fetchall()
    assert [r[0] for r in por_texto] == [a]


def test_no_se_mezclan_dimensiones(conn):
    a, _ = _poblar(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO embeddings VALUES (%s, 'prueba', 4, %s)",
            (a, np.array([1.0, 0.0, 0.0])),
        )


def test_tipo_de_unidad_restringido(conn):
    _poblar(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO unidades (id, documento_id, tipo, numero, texto, url, orden) "
            "VALUES ('RGPD:x:1', 'RGPD', 'anexo', '1', 't', 'u', 1)"
        )
