"""Clientes de embeddings y de LLM para NVIDIA NIM y Google AI Studio.

Sin marcos intermedios (ADR-001): cada llamada es una petición HTTP cuyo
prompt, tokens, latencia y reintentos se ven aquí y se devuelven en ``Uso``.

Ritmo (ADR-005, como el ADR-009 de Motor 4): cada proveedor tiene un
intervalo mínimo entre llamadas y nunca se lanzan en ráfaga. Los 429 y 5xx
se reintentan con espera creciente y se cuentan, para que el informe de
evaluación pueda decir cuántas llamadas necesitaron reintento.

Las claves se leen de ``Config`` y solo viajan en cabeceras; nunca se
imprimen ni se guardan en ``Uso``.
"""

from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Literal, Protocol

import httpx
import numpy as np

from rag_rgpd.config import Config
from rag_rgpd.http import cliente as cliente_http

NIM_BASE = "https://integrate.api.nvidia.com/v1"
GOOGLE_BASE = "https://generativelanguage.googleapis.com/v1beta"

TipoTexto = Literal["consulta", "pasaje"]


class ErrorModelo(RuntimeError):
    """Fallo de la API tras agotar los reintentos (sin datos de la clave)."""


@dataclass
class Uso:
    modelo: str
    tokens_entrada: int = 0
    tokens_salida: int = 0
    latencia_s: float = 0.0
    reintentos: int = 0
    estimado: bool = False  # True si la API no devolvió el recuento de tokens
    # Desde el primer intento hasta la respuesta buena, con los reintentos y sus
    # esperas (sin la espera de ritmo previa): lo que notaría un usuario.
    latencia_con_reintentos_s: float = 0.0


@dataclass
class Generacion:
    texto: str
    uso: Uso
    razonamiento_omitido: bool = False  # el modelo razonó (<think> o reasoning_content)


class Ritmo:
    """Garantiza un intervalo mínimo entre llamadas al mismo proveedor."""

    def __init__(self, intervalo_s: float):
        self.intervalo_s = intervalo_s
        self._ultima = 0.0
        self._cerrojo = threading.Lock()

    def esperar(self) -> None:
        with self._cerrojo:
            espera = self._ultima + self.intervalo_s - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            self._ultima = time.monotonic()


# Intervalos por defecto: holgados respecto a los límites gratuitos para no
# encadenar 429 (calibrados en ADR-005).
# Embeddings y generación van por separado: las cuotas de Google son por modelo,
# y compartir el ritmo hacía esperar 4,5 s entre el embedding de la pregunta y
# la respuesta en cada consulta de la demo.
RITMOS = {
    "nim": Ritmo(2.0),
    "google": Ritmo(4.5),
    "nim-emb": Ritmo(2.0),
    "google-emb": Ritmo(4.5),
}


def _post(
    http: httpx.Client,
    url: str,
    cuerpo: dict,
    cabeceras: dict,
    ritmo: Ritmo,
    reintentos_max: int = 5,
) -> tuple[dict, float, int, float]:
    """POST con ritmo y reintentos.

    Devuelve (json, latencia de la llamada buena, reintentos, latencia contando
    los reintentos y sus esperas).
    """
    reintentos = 0
    primero = None
    while True:
        ritmo.esperar()
        inicio = time.perf_counter()
        primero = primero if primero is not None else inicio
        try:
            r = http.post(url, json=cuerpo, headers=cabeceras)
        except httpx.TransportError as e:
            r, error = None, type(e).__name__
        latencia = time.perf_counter() - inicio
        if r is not None and r.status_code == 200:
            return r.json(), latencia, reintentos, time.perf_counter() - primero
        if r is not None and r.status_code not in (408, 429, 500, 502, 503, 504):
            # Error definitivo: se informa el código y un trozo del cuerpo (que
            # devuelve la API y no contiene la clave), nunca las cabeceras.
            raise ErrorModelo(f"HTTP {r.status_code}: {_ocultar(r.text[:300])}")
        espera_api, cuota = _detalles_429(r)
        if reintentos >= reintentos_max:
            if r is None:
                estado = error
            else:
                estado = f"{r.status_code}{f' {cuota}' if cuota else ''}: {_ocultar(r.text[:200])}"
            raise ErrorModelo(f"Sin respuesta válida tras {reintentos} reintentos ({estado})")
        reintentos += 1
        # Espera creciente, y nunca menos de lo que pida la API (RetryInfo de Google).
        time.sleep(max(min(60.0, 5.0 * 2 ** (reintentos - 1)), espera_api))


def _detalles_429(r: httpx.Response | None) -> tuple[float, str | None]:
    """(segundos que pide esperar la API, identificador de la cuota agotada)."""
    if r is None or r.status_code != 429:
        return 0.0, None
    try:
        detalles = r.json().get("error", {}).get("details", [])
    except ValueError:
        return 0.0, None
    espera, cuota = 0.0, None
    for d in detalles:
        tipo = d.get("@type", "")
        if tipo.endswith("RetryInfo"):
            m = re.match(r"([\d.]+)s", str(d.get("retryDelay", "")))
            espera = float(m.group(1)) + 1.0 if m else 0.0
        elif tipo.endswith("QuotaFailure"):
            ids = [v.get("quotaId") for v in d.get("violations", []) if v.get("quotaId")]
            cuota = ",".join(ids) or None
    return min(espera, 120.0), cuota


_CUENTA = re.compile(r"(account|cuenta|project|org)(\s*[:=]?\s*)'[^']*'", re.I)


def _ocultar(texto: str) -> str:
    """Quita identificadores de cuenta que algunas APIs incluyen en sus errores."""
    return _CUENTA.sub(r"\1\2'[oculto]'", texto)


def _estimar_tokens(texto: str) -> int:
    # Aproximación para español (~4 caracteres por token); se marca como estimado.
    return max(1, len(texto) // 4)


# --------------------------------------------------------------------------- embeddings


class ClienteEmbeddings(Protocol):
    nombre: str

    def embeber(self, textos: list[str], tipo: TipoTexto) -> tuple[list[np.ndarray], Uso]: ...


@dataclass
class NimEmbeddings:
    modelo: str
    clave: str = field(repr=False)
    http: httpx.Client = field(repr=False, default_factory=cliente_http)

    @property
    def nombre(self) -> str:
        return f"nim:{self.modelo}"

    def embeber(self, textos: list[str], tipo: TipoTexto) -> tuple[list[np.ndarray], Uso]:
        cuerpo = {
            "model": self.modelo,
            "input": textos,
            "input_type": "query" if tipo == "consulta" else "passage",
            "encoding_format": "float",
            "truncate": "END",
        }
        datos, lat, rein, lat_total = _post(
            self.http,
            f"{NIM_BASE}/embeddings",
            cuerpo,
            {"Authorization": f"Bearer {self.clave}"},
            RITMOS["nim-emb"],
        )
        vectores = [
            np.asarray(d["embedding"], dtype=np.float32)
            for d in sorted(datos["data"], key=lambda d: d["index"])
        ]
        usage = datos.get("usage") or {}
        uso = Uso(
            self.nombre,
            tokens_entrada=usage.get("prompt_tokens") or sum(map(_estimar_tokens, textos)),
            latencia_s=lat,
            reintentos=rein,
            latencia_con_reintentos_s=lat_total,
            estimado=not usage.get("prompt_tokens"),
        )
        return vectores, uso


@dataclass
class GoogleEmbeddings:
    modelo: str
    clave: str = field(repr=False)
    http: httpx.Client = field(repr=False, default_factory=cliente_http)
    dimension: int | None = None

    @property
    def nombre(self) -> str:
        return f"google:{self.modelo}" + (f"@{self.dimension}" if self.dimension else "")

    def embeber(self, textos: list[str], tipo: TipoTexto) -> tuple[list[np.ndarray], Uso]:
        tarea = "RETRIEVAL_QUERY" if tipo == "consulta" else "RETRIEVAL_DOCUMENT"
        peticiones = []
        for t in textos:
            p = {
                "model": f"models/{self.modelo}",
                "content": {"parts": [{"text": t}]},
                "taskType": tarea,
            }
            if self.dimension:
                p["outputDimensionality"] = self.dimension
            peticiones.append(p)
        datos, lat, rein, lat_total = _post(
            self.http,
            f"{GOOGLE_BASE}/models/{self.modelo}:batchEmbedContents",
            {"requests": peticiones},
            {"x-goog-api-key": self.clave},
            RITMOS["google-emb"],
        )
        vectores = [np.asarray(e["values"], dtype=np.float32) for e in datos["embeddings"]]
        # batchEmbedContents no devuelve recuento de tokens.
        uso = Uso(
            self.nombre,
            tokens_entrada=sum(map(_estimar_tokens, textos)),
            latencia_s=lat,
            reintentos=rein,
            latencia_con_reintentos_s=lat_total,
            estimado=True,
        )
        return vectores, uso


# --------------------------------------------------------------------------- generación


class ClienteLLM(Protocol):
    nombre: str

    def generar(
        self, sistema: str, usuario: str, max_tokens: int = 2048, temperatura: float = 0.0
    ) -> Generacion: ...


_THINK = re.compile(r"<think>.*?</think>\s*", re.S)


def _sin_razonamiento(texto: str) -> tuple[str, bool]:
    limpio = _THINK.sub("", texto)
    return limpio.strip(), limpio != texto


@dataclass
class NimLLM:
    modelo: str
    clave: str = field(repr=False)
    http: httpx.Client = field(repr=False, default_factory=lambda: cliente_http(timeout=120))
    extra: dict = field(default_factory=dict)  # parámetros propios del modelo

    @property
    def nombre(self) -> str:
        return f"nim:{self.modelo}"

    def generar(
        self, sistema: str, usuario: str, max_tokens: int = 2048, temperatura: float = 0.0
    ) -> Generacion:
        cuerpo = {
            "model": self.modelo,
            "messages": [
                {"role": "system", "content": sistema},
                {"role": "user", "content": usuario},
            ],
            "temperature": temperatura,
            "max_tokens": max_tokens,
            **self.extra,
        }
        datos, lat, rein, lat_total = _post(
            self.http,
            f"{NIM_BASE}/chat/completions",
            cuerpo,
            {"Authorization": f"Bearer {self.clave}"},
            RITMOS["nim"],
        )
        eleccion = datos["choices"][0]
        mensaje = eleccion.get("message") or {}
        if not (mensaje.get("content") or "").strip():
            # Pasa cuando el razonamiento agota max_tokens (Motor 4, ADR-013): es
            # un fallo explícito, no una respuesta vacía que se cuente como válida.
            raise ErrorModelo(f"Respuesta vacía (finish_reason={eleccion.get('finish_reason')})")
        texto, omitido = _sin_razonamiento(mensaje["content"])
        omitido = omitido or bool(mensaje.get("reasoning_content"))
        usage = datos.get("usage") or {}
        uso = Uso(
            self.nombre,
            tokens_entrada=usage.get("prompt_tokens") or _estimar_tokens(sistema + usuario),
            tokens_salida=usage.get("completion_tokens") or _estimar_tokens(texto),
            latencia_s=lat,
            reintentos=rein,
            latencia_con_reintentos_s=lat_total,
            estimado=not usage,
        )
        return Generacion(texto, uso, omitido)


@dataclass
class GoogleLLM:
    modelo: str
    clave: str = field(repr=False)
    http: httpx.Client = field(repr=False, default_factory=lambda: cliente_http(timeout=120))
    generation_config: dict = field(default_factory=dict)

    @property
    def nombre(self) -> str:
        return f"google:{self.modelo}"

    def generar(
        self, sistema: str, usuario: str, max_tokens: int = 2048, temperatura: float = 0.0
    ) -> Generacion:
        cuerpo = {
            "systemInstruction": {"parts": [{"text": sistema}]},
            "contents": [{"role": "user", "parts": [{"text": usuario}]}],
            "generationConfig": {
                "temperature": temperatura,
                "maxOutputTokens": max_tokens,
                **self.generation_config,
            },
        }
        datos, lat, rein, lat_total = _post(
            self.http,
            f"{GOOGLE_BASE}/models/{self.modelo}:generateContent",
            cuerpo,
            {"x-goog-api-key": self.clave},
            RITMOS["google"],
        )
        candidatos = datos.get("candidates") or []
        partes = (candidatos[0].get("content") or {}).get("parts", []) if candidatos else []
        texto = "".join(p.get("text", "") for p in partes if not p.get("thought"))
        if not texto.strip():
            motivo = candidatos[0].get("finishReason") if candidatos else "sin candidatos"
            raise ErrorModelo(f"Respuesta vacía (finishReason={motivo})")
        meta = datos.get("usageMetadata") or {}
        salida = (meta.get("candidatesTokenCount") or 0) + (meta.get("thoughtsTokenCount") or 0)
        uso = Uso(
            self.nombre,
            tokens_entrada=meta.get("promptTokenCount") or _estimar_tokens(sistema + usuario),
            tokens_salida=salida or _estimar_tokens(texto),
            latencia_s=lat,
            reintentos=rein,
            latencia_con_reintentos_s=lat_total,
            estimado=not meta,
        )
        return Generacion(texto.strip(), uso, bool(meta.get("thoughtsTokenCount")))


# --------------------------------------------------------------------------- fábricas


def crear_embeddings(nombre: str, config: Config | None = None) -> ClienteEmbeddings:
    """'nim:nvidia/nemotron-3.5-embed-1b' o 'google:gemini-embedding-2[@768]'."""
    config = config or Config.desde_entorno()
    proveedor, modelo = nombre.split(":", 1)
    if proveedor == "nim":
        return NimEmbeddings(modelo, _clave(config.nvidia_nim_api_key, "NVIDIA_NIM_API_KEY"))
    if proveedor == "google":
        modelo, _, dim = modelo.partition("@")
        clave = _clave(config.google_ai_studio_api_key, "GOOGLE_AI_STUDIO_API_KEY")
        return GoogleEmbeddings(modelo, clave, dimension=int(dim) if dim else None)
    raise ValueError(f"Proveedor desconocido: {proveedor}")


def crear_llm(nombre: str, config: Config | None = None, **opciones) -> ClienteLLM:
    """'nim:qwen/qwen4-35b-a3b' o 'google:gemini-3.5-flash-lite'."""
    config = config or Config.desde_entorno()
    proveedor, modelo = nombre.split(":", 1)
    if proveedor == "nim":
        return NimLLM(modelo, _clave(config.nvidia_nim_api_key, "NVIDIA_NIM_API_KEY"), **opciones)
    if proveedor == "google":
        clave = _clave(config.google_ai_studio_api_key, "GOOGLE_AI_STUDIO_API_KEY")
        return GoogleLLM(modelo, clave, **opciones)
    raise ValueError(f"Proveedor desconocido: {proveedor}")


def _clave(valor: str | None, variable: str) -> str:
    if not valor:
        raise RuntimeError(f"Falta la variable {variable} (ver .env.example)")
    return valor
