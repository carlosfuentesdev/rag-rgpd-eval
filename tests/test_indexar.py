import numpy as np

from rag_rgpd.indexar import derivar_truncado, indexar
from rag_rgpd.modelos import ErrorModelo, Uso
from tests.test_recuperacion import _poblar


class EmbContador:
    nombre = "contador"

    def __init__(self):
        self.llamadas = 0

    def embeber(self, textos, tipo):
        assert tipo == "pasaje"
        self.llamadas += 1
        return [np.array([3.0, 4.0, 0.0, 0.0]) for _ in textos], Uso("contador", 5 * len(textos))


def test_indexar_es_reanudable_y_por_lotes(conn):
    _poblar(conn)  # 2 trozos con estrategia apartado-1500
    cli = EmbContador()
    r = indexar(conn, cli, ["apartado-1500"], lote=1, max_textos=1)
    assert r["pendientes"] == 2 and r["trozos"] == 1 == cli.llamadas
    r = indexar(conn, cli, ["apartado-1500"], lote=1)
    assert r["pendientes"] == 1 and r["trozos"] == 1 and cli.llamadas == 2
    # Segunda pasada: no queda nada pendiente.
    assert indexar(conn, cli, ["apartado-1500"], lote=1)["pendientes"] == 0
    assert cli.llamadas == 2


def test_derivar_truncado_normaliza(conn):
    _poblar(conn)
    indexar(conn, EmbContador(), ["apartado-1500"], lote=10)
    assert derivar_truncado(conn, "contador", 2) == {"modelo": "contador@2", "derivados": 2}
    (v,) = conn.execute(
        "SELECT embedding FROM embeddings WHERE modelo = 'contador@2' LIMIT 1"
    ).fetchone()
    assert np.allclose(np.asarray(v), [0.6, 0.8])
    dims = conn.execute("SELECT DISTINCT dimension FROM embeddings WHERE modelo = 'contador@2'")
    assert [d[0] for d in dims] == [2]


def test_indexar_se_detiene_sin_perder_lo_hecho(conn):
    _poblar(conn)

    class Cuota(EmbContador):
        def embeber(self, textos, tipo):
            if self.llamadas == 1:
                raise ErrorModelo("Sin respuesta válida tras 5 reintentos (429 PorDia)")
            return super().embeber(textos, tipo)

    r = indexar(conn, Cuota(), ["apartado-1500"], lote=1)
    assert r["trozos"] == 1 and "429" in r["detenido"]
    n = conn.execute("SELECT count(*) FROM embeddings WHERE modelo = 'contador'").fetchone()
    assert n == (1,)
