import pytest

from rag_rgpd.juez import (
    interpretar,
    juzgar,
    kappa_cohen,
    medir_sesgo,
    muestra_para_hoja,
    resumir_juicio,
)
from rag_rgpd.modelos import Generacion, Uso
from rag_rgpd.oro import PreguntaOro


def test_interpretar_json_con_adornos():
    d = interpretar('```json\n{"correccion": "parcial", "hechos_cubiertos": ["1"]}\n```')
    assert d["correccion"] == "parcial" and d["hechos_cubiertos"] == [1]
    assert d["afirmaciones_no_respaldadas"] == []
    with pytest.raises(ValueError):
        interpretar('{"correccion": "regular"}')
    with pytest.raises(ValueError):
        interpretar("sin json")


class JuezFalso:
    nombre = "falso"

    def __init__(self):
        self.mensajes = []

    def generar(self, sistema, usuario, max_tokens=2048, temperatura=0.0):
        self.mensajes.append(usuario)
        texto = (
            '{"correccion": "correcta", "hechos_cubiertos": [1], '
            '"afirmaciones_no_respaldadas": [], "justificacion": "ok"}'
        )
        return Generacion(texto, Uso("falso", 50, 20))


def _fila(id, tipo, abst_esp, abst, texto="", citas=(), inexistentes=(), error=None):
    return {
        "id": id,
        "tipo": tipo,
        "abstencion_esperada": abst_esp,
        "abstencion": abst,
        "texto": texto,
        "citas": list(citas),
        "citas_inexistentes": list(inexistentes),
        "error": error,
    }


def test_juzgar_solo_llama_al_juez_cuando_hace_falta():
    preguntas = {
        "P1": PreguntaOro("P1", "rgpd", "¿plazo?", ("RGPD:art:33",), False, "72 h", ("72 horas",)),
        "P2": PreguntaOro("P2", "rgpd", "¿multa?", ("RGPD:art:83",), False, "20 M", ("20 M",)),
        "P3": PreguntaOro("P3", "sin_respuesta", "¿estafa?", (), True, "no consta"),
        "P4": PreguntaOro("P4", "rgpd", "¿x?", ("RGPD:art:6",), False, "r", ("h",)),
        "P5": PreguntaOro("P5", "rgpd", "¿y?", ("RGPD:art:6",), False, "r", ("h",)),
    }
    textos = {"RGPD:art:33": "72 horas", "RGPD:art:83": "20 000 000 EUR", "RGPD:art:6": "lícito"}
    filas = [
        _fila("P1", "rgpd", False, False, "72 horas [RGPD:art:33]", ["RGPD:art:33"]),
        _fila("P2", "rgpd", False, True),
        _fila("P3", "sin_respuesta", True, True),
        _fila("P4", "rgpd", False, False, "x [RGPD:art:999]", ["RGPD:art:999"], ["RGPD:art:999"]),
        _fila("P5", "rgpd", False, False, error="503"),
    ]
    juez = JuezFalso()
    v = juzgar(filas, preguntas, textos, juez)
    assert len(juez.mensajes) == 2  # P1 y P4
    assert "<texto_oficial>\n[RGPD:art:33]\n72 horas" in juez.mensajes[0]
    assert [x["correccion"] for x in v] == ["correcta", "incorrecta", "correcta", "correcta", None]
    assert [x["alucinacion"] for x in v] == [False, False, None, True, None]
    r = resumir_juicio(v)
    assert r["juzgadas"] == 2 and r["sin_veredicto"] == 1
    assert r["correcta"] == round(2 / 3, 4) and r["incorrecta"] == round(1 / 3, 4)
    assert r["alucinacion"] == round(1 / 3, 4)


def test_kappa_y_sesgo():
    assert kappa_cohen(["a", "b"], ["a", "b"]) == 1.0
    assert kappa_cohen([], []) is None
    pares = [
        ("correcta", "correcta"),
        ("correcta", "parcial"),
        ("incorrecta", "incorrecta"),
        ("parcial", "parcial"),
    ]
    s = medir_sesgo(pares)
    assert s["n"] == 4 and s["acuerdo"] == 0.75
    assert s["sesgo_correcta"] == 0.25  # el juez da una «correcta» más que el humano
    assert s["sesgo_puntos"] == 0.125
    assert s["matriz"]["correcta"]["parcial"] == 1


def test_muestra_estratificada_y_reproducible():
    por_cfg = {
        "a": [{"id": f"A{i}", "juez": "j"} for i in range(10)],
        "b": [{"id": f"B{i}", "juez": "j"} for i in range(10)] + [{"id": "B99", "juez": None}],
    }
    m1 = muestra_para_hoja(por_cfg, 6)
    assert m1 == muestra_para_hoja(por_cfg, 6)
    assert sum(c == "a" for c, _ in m1) == 3 and all(v["juez"] for _, v in m1)
