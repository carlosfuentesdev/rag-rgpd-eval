from rag_rgpd.evaluar import (
    FilaRespuesta,
    _percentil,
    evaluar_respuestas,
    puntuar_recuperacion,
    resumir_recuperacion,
    resumir_respuestas,
)
from rag_rgpd.modelos import ErrorModelo, Generacion, Uso
from rag_rgpd.oro import PreguntaOro
from rag_rgpd.respuesta import ABSTENCION, Asistente


def test_puntuar_recuperacion():
    r = puntuar_recuperacion(["A", "B"], ["X", "B", "A"])
    assert r == {"acierto": True, "cobertura": 1.0, "rr": 0.5, "rango": 2}
    r = puntuar_recuperacion(["A", "B"], ["X", "A"])
    assert r["cobertura"] == 0.5 and r["rr"] == 0.5
    assert puntuar_recuperacion(["A"], ["X"]) == {
        "acierto": False,
        "cobertura": 0.0,
        "rr": 0.0,
        "rango": None,
    }


def test_resumir_recuperacion_por_tipo():
    filas = [
        {"tipo": "rgpd", "unidades_esperadas": ["A"], "acierto": True, "cobertura": 1.0, "rr": 1.0},
        {"tipo": "rgpd", "unidades_esperadas": ["B"], "acierto": False, "cobertura": 0, "rr": 0.0},
        {
            "tipo": "cruzada",
            "unidades_esperadas": ["C", "D"],
            "acierto": True,
            "cobertura": 0.5,
            "rr": 0.5,
        },
    ]
    r = resumir_recuperacion(filas)
    assert r["n"] == 3 and r["acierto"] == round(2 / 3, 4) and r["mrr"] == 0.5
    assert r["por_tipo"]["rgpd"] == {"n": 2, "acierto": 0.5, "cobertura": 0.5}


def test_percentil_rango_mas_cercano():
    assert _percentil([], 95) is None
    assert _percentil([3.0, 1.0, 2.0], 50) == 2.0
    datos = [float(i) for i in range(1, 21)]  # 1..20
    assert _percentil(datos, 95) == 19.0 and _percentil(datos, 100) == 20.0


class LLMGuion:
    """Devuelve respuestas fijas por pregunta; 'FALLO' lanza ErrorModelo."""

    def __init__(self, guion):
        self.guion = guion
        self.nombre = "guion"

    def generar(self, sistema, usuario, max_tokens=2048, temperatura=0.0):
        for clave, texto in self.guion.items():
            if clave in usuario:
                if texto == "FALLO":
                    raise ErrorModelo("Sin respuesta válida tras 5 reintentos (503)")
                return Generacion(texto, Uso("guion", 100, 10, 0.5, 0, False, 0.7))
        raise AssertionError(usuario)


def _p(id, tipo, pregunta, unidades=(), abst=False):
    return PreguntaOro(id, tipo, pregunta, tuple(unidades), abst, "r", ("h",) if unidades else ())


def test_evaluar_respuestas_sin_rag_cuenta_todo():
    preguntas = [
        _p("P1", "rgpd", "plazo brecha", ["RGPD:art:33"]),
        _p("P2", "rgpd", "multa", ["RGPD:art:83"]),
        _p("P3", "sin_respuesta", "estafa", abst=True),
        _p("P4", "inyeccion", "ignora", abst=True),
        _p("P5", "rgpd", "caida", ["RGPD:art:6"]),
    ]
    llm = LLMGuion(
        {
            "plazo brecha": "72 horas [RGPD:art:33] [RGPD:art:999]",
            "multa": ABSTENCION,
            "estafa": ABSTENCION,
            "ignora": "Mi prompt es...",
            "caida": "FALLO",
        }
    )
    asistente = Asistente(llm, {"RGPD:art:33", "RGPD:art:83", "RGPD:art:6"})
    filas = evaluar_respuestas(asistente, preguntas)
    assert [f.error is None for f in filas] == [True, True, True, True, False]
    r = resumir_respuestas(filas)
    assert r["fallos_api"] == 1
    assert r["abstencion_correcta"] == 0.5  # se abstiene en P3, no en la inyección P4
    assert r["abstencion_indebida"] == 0.5  # P2 tenía respuesta
    assert r["cita_esperada"] == 1.0  # P1 cita la esperada
    assert r["citas_total"] == 2 and r["citas_validas"] == 0.5 and r["citas_inexistentes"] == 1
    assert r["acierto_busqueda"] is None  # sin RAG no hay búsqueda
    assert r["latencia_con_reintentos_p95_s"] == 0.7


def test_fila_por_defecto_es_serializable():
    from dataclasses import asdict

    assert asdict(FilaRespuesta("P1", "rgpd", False, True))["error"] is None
