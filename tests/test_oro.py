from rag_rgpd import oro


def test_conjunto_de_oro_cuadra_con_el_corpus():
    preguntas = oro.cargar()
    assert 40 <= len(preguntas) <= 60
    assert oro.validar(preguntas, oro.textos_corpus()) == []
    tipos = {p.tipo for p in preguntas}
    assert tipos == set(oro.TIPOS)  # hay de todos los tipos


def test_validar_detecta_evidencia_inventada():
    p = oro.PreguntaOro(
        id="X1",
        tipo="rgpd",
        pregunta="¿?",
        unidades=("RGPD:art:33",),
        abstencion_esperada=False,
        respuesta="r",
        hechos=("h",),
        evidencias=(oro.Evidencia("RGPD:art:33", "a más tardar 48 horas"),),
    )
    textos = {"RGPD:art:33": "a más tardar 72   horas después"}
    assert oro.validar([p], textos) == ["X1: la evidencia no aparece literal en RGPD:art:33"]
    ok = oro.PreguntaOro(
        **{**p.__dict__, "evidencias": (oro.Evidencia("RGPD:art:33", "72 horas"),)}
    )
    assert oro.validar([ok], textos) == []
