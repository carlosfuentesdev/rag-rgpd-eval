from rag_rgpd import campana


def _rec(emb, est, acierto, mrr=0.3, modo="hibrido", k=8):
    return {
        "nivel": "recuperacion",
        "embeddings": emb,
        "estrategia": est,
        "modo": modo,
        "k": k,
        "resumen": {"acierto": acierto, "cobertura": acierto, "mrr": mrr},
    }


def test_elegir_mejor_hibrida_a_k8():
    e1, e2 = campana.EMBEDDINGS
    resumenes = [
        _rec(e1, "apartado-1500", 0.7),
        _rec(e2, "articulo-4000", 0.8),
        _rec(e2, "apartado-1500", 0.9, modo="vector"),  # no cuenta: no es híbrida
        _rec(e1, "articulo-4000", 0.95, k=12),  # no cuenta: otro k
    ]
    assert campana.elegir(resumenes) == (e2, "articulo-4000")
    assert campana.elegir([]) is None


def test_elegir_desempata_por_mrr_y_luego_por_orden():
    e1, e2 = campana.EMBEDDINGS
    assert campana.elegir(
        [_rec(e2, "apartado-1500", 0.8, 0.5), _rec(e1, "apartado-1500", 0.8, 0.4)]
    ) == (e2, "apartado-1500")
    assert campana.elegir([_rec(e2, "apartado-1500", 0.8), _rec(e1, "articulo-4000", 0.8)]) == (
        e1,
        "articulo-4000",
    )


def test_configuraciones_de_respuesta():
    e1 = campana.EMBEDDINGS[0]
    configs = campana.configuraciones_respuesta(
        (e1, "articulo-4000"), ["apartado-1500", "articulo-4000"]
    )
    assert [(c["generador"], c["estrategia"]) for c in configs] == [
        (campana.GENERADOR, "articulo-4000"),
        (campana.GENERADOR, "apartado-1500"),
        (campana.GENERADOR_ALT, "articulo-4000"),
    ]
    assert campana.nombre_respuesta(configs[0]) == (
        "resp_google-gemini-3.5-flash-lite_google-gemini-embedding-001_articulo-4000_hibrido_k8"
    )
