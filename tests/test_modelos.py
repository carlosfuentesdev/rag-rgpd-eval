"""Clientes de modelos contra un transporte simulado: sin red ni claves reales."""

import json

import httpx
import pytest

from rag_rgpd import modelos
from rag_rgpd.modelos import (
    ErrorModelo,
    GoogleEmbeddings,
    GoogleLLM,
    NimEmbeddings,
    NimLLM,
    Ritmo,
)

CLAVE = "test-dummy-not-a-real-key"


@pytest.fixture(autouse=True)
def sin_esperas(monkeypatch):
    for nombre in modelos.RITMOS:
        monkeypatch.setitem(modelos.RITMOS, nombre, Ritmo(0))
    monkeypatch.setattr(modelos.time, "sleep", lambda s: None)


def _cliente(manejador):
    return httpx.Client(transport=httpx.MockTransport(manejador))


def test_nim_embeddings_cuerpo_cabecera_y_orden():
    vistos = []

    def manejador(req):
        vistos.append(req)
        cuerpo = json.loads(req.content)
        assert cuerpo["input_type"] == "passage" and cuerpo["truncate"] == "END"
        datos = [{"index": 1, "embedding": [0.0, 1.0]}, {"index": 0, "embedding": [1.0, 0.0]}]
        return httpx.Response(200, json={"data": datos, "usage": {"prompt_tokens": 7}})

    cli = NimEmbeddings("m", CLAVE, _cliente(manejador))
    vectores, uso = cli.embeber(["a", "b"], "pasaje")
    assert [v.tolist() for v in vectores] == [[1.0, 0.0], [0.0, 1.0]]
    assert uso.tokens_entrada == 7 and not uso.estimado
    assert vistos[0].headers["Authorization"] == f"Bearer {CLAVE}"
    assert CLAVE not in repr(cli)


def test_google_embeddings_tarea_y_dimension():
    def manejador(req):
        cuerpo = json.loads(req.content)
        assert req.headers["x-goog-api-key"] == CLAVE
        assert all(r["taskType"] == "RETRIEVAL_QUERY" for r in cuerpo["requests"])
        assert all(r["outputDimensionality"] == 2 for r in cuerpo["requests"])
        return httpx.Response(200, json={"embeddings": [{"values": [0.5, 0.5]}]})

    cli = GoogleEmbeddings("g", CLAVE, _cliente(manejador), dimension=2)
    (v,), uso = cli.embeber(["¿pregunta?"], "consulta")
    assert v.tolist() == [0.5, 0.5]
    assert cli.nombre == "google:g@2"
    assert uso.estimado  # la API no da recuento de tokens


def test_reintenta_429_y_cuenta_reintentos():
    respuestas = iter([httpx.Response(429), httpx.Response(503), None])

    def manejador(req):
        r = next(respuestas)
        if r is not None:
            return r
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "<think>x</think>Hola [RGPD:art:6]"}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3},
            },
        )

    gen = NimLLM("q", CLAVE, _cliente(manejador)).generar("s", "u")
    assert gen.texto == "Hola [RGPD:art:6]"
    assert gen.razonamiento_omitido
    assert gen.uso.reintentos == 2
    assert gen.uso.latencia_con_reintentos_s >= gen.uso.latencia_s > 0
    assert (gen.uso.tokens_entrada, gen.uso.tokens_salida) == (10, 3)


def test_error_definitivo_no_reintenta_y_oculta_la_cuenta():
    llamadas = []

    def manejador(req):
        llamadas.append(req)
        return httpx.Response(404, text="Not found for account 'c_secreto123'")

    with pytest.raises(ErrorModelo) as e:
        NimLLM("q", CLAVE, _cliente(manejador)).generar("s", "u")
    assert len(llamadas) == 1
    assert "c_secreto123" not in str(e.value) and "[oculto]" in str(e.value)
    assert CLAVE not in str(e.value)


def test_google_llm_ignora_partes_de_pensamiento():
    def manejador(req):
        cuerpo = json.loads(req.content)
        assert cuerpo["systemInstruction"]["parts"][0]["text"] == "sistema"
        assert cuerpo["generationConfig"]["temperature"] == 0.0
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": "pienso", "thought": True}, {"text": "Sí."}]}}
                ],
                "usageMetadata": {
                    "promptTokenCount": 20,
                    "candidatesTokenCount": 2,
                    "thoughtsTokenCount": 5,
                },
            },
        )

    gen = GoogleLLM("g", CLAVE, _cliente(manejador)).generar("sistema", "usuario")
    assert gen.texto == "Sí."
    assert (gen.uso.tokens_entrada, gen.uso.tokens_salida) == (20, 7)


def test_fabrica_exige_clave():
    from rag_rgpd.config import Config

    with pytest.raises(RuntimeError, match="NVIDIA_NIM_API_KEY"):
        modelos.crear_llm("nim:q", Config())
    assert modelos.crear_embeddings(
        "google:g@768", Config(google_ai_studio_api_key=CLAVE)
    ).nombre == ("google:g@768")


def test_respeta_retry_delay_de_google(monkeypatch):
    esperas = []
    monkeypatch.setattr(modelos.time, "sleep", esperas.append)
    cuerpo_429 = {
        "error": {
            "code": 429,
            "details": [
                {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"},
                {
                    "@type": "type.googleapis.com/google.rpc.QuotaFailure",
                    "violations": [{"quotaId": "EmbedPorMinuto"}],
                },
            ],
        }
    }
    respuestas = iter([httpx.Response(429, json=cuerpo_429)] * 6)

    def manejador(req):
        return next(respuestas)

    cli = GoogleEmbeddings("g", CLAVE, _cliente(manejador))
    with pytest.raises(ErrorModelo, match="EmbedPorMinuto"):
        cli.embeber(["x"], "pasaje")
    assert esperas[0] == 38.0  # retryDelay + 1 s, más que la espera propia (5 s)
    assert len(esperas) == 5


def test_respuesta_vacia_es_un_fallo():
    def manejador(req):
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": None, "reasoning_content": "pienso…"},
                        "finish_reason": "length",
                    }
                ]
            },
        )

    with pytest.raises(ErrorModelo, match="finish_reason=length"):
        NimLLM("q", CLAVE, _cliente(manejador)).generar("s", "u")
