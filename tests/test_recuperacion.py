import numpy as np

from rag_rgpd.ingesta.modelo import Apartado, Unidad
from rag_rgpd.recuperacion import (
    Recuperado,
    Recuperador,
    buscar_texto,
    buscar_vector,
    consulta_ts,
    fusionar_rrf,
)


def _r(i, uid="RGPD:art:1"):
    return Recuperado(i, uid, "RGPD", None, "u", f"t{i}", 0.0)


def test_consulta_ts_solo_palabras_sin_sintaxis():
    assert (
        consulta_ts("¿Qué plazo hay para notificar? ') | !x & (")
        == "qué | plazo | hay | para | notificar"
    )
    assert consulta_ts("a ¿? !!") is None


def test_rrf_premia_lo_que_aparece_en_ambas_listas():
    vec = [_r(1), _r(2), _r(3)]
    tex = [_r(3), _r(4)]
    ids = [r.trozo_id for r in fusionar_rrf([vec, tex], k=3)]
    assert ids[0] == 3 and set(ids) <= {1, 2, 3, 4} and len(ids) == 3


class EmbFalso:
    nombre = "falso"

    def embeber(self, textos, tipo):
        from rag_rgpd.modelos import Uso

        return [np.array([1.0, 0.0, 0.0])], Uso("falso", 3)


def _poblar(conn):
    from rag_rgpd.ingesta.carga import cargar

    unidades = [
        Unidad(
            "RGPD:art:33",
            "RGPD",
            "articulo",
            "33",
            "Notificación",
            None,
            "u33",
            1,
            [Apartado("1", ["1. Notificará la violación de la seguridad en 72 horas."])],
        ),
        Unidad(
            "RGPD:art:6",
            "RGPD",
            "articulo",
            "6",
            "Licitud",
            None,
            "u6",
            2,
            [Apartado("1", ["1. El tratamiento será lícito con consentimiento."])],
        ),
    ]
    meta = {
        "fecha_corte": "2026-12-19",
        "descargado_en": "2026-12-19T00:00:00+00:00",
        "documentos": {
            "RGPD": {"titulo": "t", "fuente_url": "u", "version_fuente": "v", "sha256": "0" * 64}
        },
    }
    cargar(conn, unidades, meta, ["apartado-1500"])
    filas = conn.execute("SELECT id, unidad_id FROM trozos ORDER BY id").fetchall()
    vec = {"RGPD:art:33": [1.0, 0.0, 0.0], "RGPD:art:6": [0.0, 1.0, 0.0]}
    for tid, uid in filas:
        conn.execute(
            "INSERT INTO embeddings VALUES (%s, 'falso', 3, %s)", (tid, np.array(vec[uid]))
        )


def test_busquedas_en_postgres(conn):
    _poblar(conn)
    v = buscar_vector(conn, np.array([0.9, 0.1, 0.0]), "falso", "apartado-1500", 2)
    assert [r.unidad_id for r in v] == ["RGPD:art:33", "RGPD:art:6"]
    assert v[0].puntuacion > v[1].puntuacion
    t = buscar_texto(conn, "¿Cuándo es lícito el tratamiento?", "apartado-1500", 5)
    assert [r.unidad_id for r in t][0] == "RGPD:art:6"
    assert buscar_texto(conn, "zzz qqq", "apartado-1500", 5) == []

    rec = Recuperador(conn, EmbFalso(), "apartado-1500", "hibrido", k=2)
    res = rec.buscar("violación de la seguridad")
    assert res.unidades[0] == "RGPD:art:33"
    assert res.uso_embedding is not None
    # La segunda vez el vector de la pregunta sale de la caché.
    assert rec.vector_consulta("violación de la seguridad")[2] is True


def test_cache_vectores_persistente_sin_texto(tmp_path):
    from rag_rgpd.modelos import Uso
    from rag_rgpd.recuperacion import CacheVectores

    ruta = tmp_path / "c.jsonl"
    c = CacheVectores(ruta)
    c.put("m", "¿pregunta secreta?", np.array([0.5, 0.5], dtype=np.float32), Uso("m", 3))
    assert "secreta" not in ruta.read_text(encoding="utf-8")
    v, uso = CacheVectores(ruta).get("m", "¿pregunta secreta?")
    assert np.allclose(v, [0.5, 0.5]) and uso.tokens_entrada == 3
    assert CacheVectores(ruta).get("otro", "¿pregunta secreta?") is None


def test_vector_truncado_sale_del_vector_completo_sin_llamar(tmp_path):
    from rag_rgpd.modelos import Uso
    from rag_rgpd.recuperacion import CacheVectores, Recuperador

    class Prohibido:
        nombre = "g:emb@2"

        def embeber(self, textos, tipo):
            raise AssertionError("no debe llamar a la API")

    cache = CacheVectores()
    cache.put("g:emb", "¿p?", np.array([3.0, 4.0, 12.0], dtype=np.float32), Uso("g:emb", 1))
    rec = Recuperador(None, Prohibido(), cache=cache)
    v, uso, de_cache = rec.vector_consulta("¿p?")
    assert np.allclose(v, [0.6, 0.8]) and de_cache and uso.tokens_entrada == 0
