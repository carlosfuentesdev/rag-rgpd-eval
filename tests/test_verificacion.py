"""Verificación de las fuentes sin red: «no responde» no es «ha cambiado» (ADR-013)."""

from datetime import date

import httpx
import pytest

from rag_rgpd.ingesta import corpus, fuentes, verificacion

HOY = date(2026, 12, 21)
BOE = "www.boe.es"


@pytest.fixture
def unidades(monkeypatch):
    """Los analizadores devuelven el corpus versionado: aquí se prueba lo demás."""
    todas, _ = corpus.leer()
    por_norma = {n: [u for u in todas if u.documento_id == n] for n in ("RGPD", "LOPDGDD")}
    monkeypatch.setattr(corpus, "analizar_rgpd", lambda x, c: por_norma["RGPD"])
    monkeypatch.setattr(corpus, "analizar_lopdgdd", lambda x, corte: por_norma["LOPDGDD"])
    monkeypatch.setattr(fuentes, "PAUSA_S", 0)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    return por_norma


def _verificar(responder):
    peticiones = []

    def transporte(peticion):
        peticiones.append(peticion.url.host)
        return responder(peticion)

    with httpx.Client(transport=httpx.MockTransport(transporte)) as cliente:
        return verificacion.verificar(cliente, HOY), peticiones


def _bien(peticion):
    return httpx.Response(200, content=b"texto")


def _boe_caido(peticion):
    if peticion.url.host == BOE:
        raise httpx.ConnectTimeout("timed out", request=peticion)
    return _bien(peticion)


def test_todo_igual(unidades):
    resultados, _ = _verificar(_bien)
    assert [(r.norma, r.estado) for r in resultados] == [("RGPD", "igual"), ("LOPDGDD", "igual")]
    assert verificacion.informar(resultados) == 0


def test_boe_no_responde_avisa_sin_fallar(unidades, monkeypatch, capsys):
    resultados, peticiones = _verificar(_boe_caido)
    assert [r.estado for r in resultados] == ["igual", "sin comprobar"]
    assert peticiones.count(BOE) == verificacion.INTENTOS
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert verificacion.informar(resultados) == 0
    salida = capsys.readouterr()
    assert "LOPDGDD: sin comprobar. www.boe.es no responde" in salida.out
    assert "::warning title=LOPDGDD" in salida.err


def test_un_cambio_de_texto_falla_aunque_la_otra_web_no_responda(unidades, capsys):
    cambiada = unidades["RGPD"][0]
    cambiada.apartados[0].lineas[0] += " y algo más"
    resultados, _ = _verificar(_boe_caido)
    assert [r.estado for r in resultados] == ["falla", "sin comprobar"]
    assert verificacion.informar(resultados) == 1
    assert f"{cambiada.id} (cambia)" in capsys.readouterr().out


def test_unidades_nuevas_y_retiradas(unidades):
    rgpd = unidades["RGPD"]
    assert verificacion.diferencias(rgpd[1:], rgpd) == [f"{rgpd[0].id} (ya no está)"]
    assert verificacion.diferencias(rgpd, rgpd[1:]) == [f"{rgpd[0].id} (nueva)"]


@pytest.mark.parametrize("codigo, estado", [(503, "sin comprobar"), (404, "falla")])
def test_codigos_http(unidades, codigo, estado):
    """Un 503 es pasajero; un 404 indica que la dirección ya no vale."""
    resultados, _ = _verificar(lambda p: httpx.Response(codigo) if p.url.host == BOE else _bien(p))
    assert resultados[1].estado == estado


def test_respuesta_vacia_falla(unidades):
    """EUR-Lex contesta así a los clientes automáticos: no es una caída."""
    resultados, _ = _verificar(lambda p: httpx.Response(202) if p.url.host != BOE else _bien(p))
    assert [r.estado for r in resultados] == ["falla", "igual"]


def test_si_no_se_comprueba_nada_falla(unidades):
    def caido(peticion):
        raise httpx.ConnectTimeout("timed out", request=peticion)

    resultados, _ = _verificar(caido)
    assert {r.estado for r in resultados} == {"sin comprobar"}
    assert verificacion.informar(resultados) == 1
