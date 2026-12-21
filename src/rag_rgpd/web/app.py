"""Demo web: API y página estática (fase 5, ADR-008).

    pip install -e ".[web]"
    uvicorn rag_rgpd.web.app:app --host 0.0.0.0 --port 8000

Variables (además de las de .env.example): ``DEMO_CORS_ORIGENES``,
``DEMO_MAX_CONSULTAS_DIA``, ``DEMO_POR_MINUTO``, ``DEMO_POR_DIA_IP`` y
``DEMO_CONFIAR_PROXY``; y la configuración del RAG (ADR-010, ADR-011):
``DEMO_GENERADOR``, ``DEMO_EMBEDDINGS``, ``DEMO_ESTRATEGIA``, ``DEMO_MODO`` y
``DEMO_K``. Ninguna pregunta se registra: los logs solo llevan
el estado, la latencia y si hubo abstención.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from rag_rgpd.respuesta import MAX_PREGUNTA
from rag_rgpd.web.protecciones import (
    CABECERAS_SEGURIDAD,
    LimitadorIP,
    TopeDiario,
    filtrar_salida,
    ip_cliente,
)

ESTATICO = Path(__file__).parent / "estatico"
MAX_CUERPO = 4096  # bytes
log = logging.getLogger("rag_rgpd.web")


class Pregunta(BaseModel):
    pregunta: str = Field(min_length=3, max_length=MAX_PREGUNTA)


@dataclass
class Ajustes:
    cors: list[str]
    max_consultas_dia: int = 300
    por_minuto: int = 5
    por_dia_ip: int = 40
    confiar_proxy: bool = False

    @classmethod
    def desde_entorno(cls) -> Ajustes:
        e = os.environ

        def entero(nombre: str, defecto: int) -> int:
            return int(e.get(nombre) or defecto)  # vacía en .env = valor por defecto

        return cls(
            cors=[o.strip() for o in e.get("DEMO_CORS_ORIGENES", "").split(",") if o.strip()],
            max_consultas_dia=entero("DEMO_MAX_CONSULTAS_DIA", 300),
            por_minuto=entero("DEMO_POR_MINUTO", 5),
            por_dia_ip=entero("DEMO_POR_DIA_IP", 40),
            confiar_proxy=e.get("DEMO_CONFIAR_PROXY", "") == "1",
        )


def _error(estado: int, mensaje: str, **extra) -> JSONResponse:
    return JSONResponse({"error": mensaje, **extra}, status_code=estado)


def crear_app(servicio, tope: TopeDiario, ajustes: Ajustes, metricas: dict | None = None):
    """``servicio.responder(pregunta)`` devuelve una ``Respuesta``; ``urls`` da enlaces."""
    app = FastAPI(title="RAG RGPD", docs_url=None, redoc_url=None, openapi_url=None)
    limitador = LimitadorIP(ajustes.por_minuto, ajustes.por_dia_ip)
    cerrojo = threading.Lock()  # una consulta a la vez: demo gratuita, una conexión

    if ajustes.cors:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=ajustes.cors,
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
            max_age=600,
        )

    @app.exception_handler(RequestValidationError)
    async def entrada_invalida(request: Request, exc: RequestValidationError):
        # Mensaje genérico: la respuesta por defecto devolvería el texto enviado.
        return _error(422, f"La pregunta debe tener entre 3 y {MAX_PREGUNTA} caracteres.")

    @app.middleware("http")
    async def seguridad(request: Request, siguiente):
        largo = request.headers.get("content-length")
        if largo and (not largo.isdigit() or int(largo) > MAX_CUERPO):
            return _error(413, "Petición demasiado grande.")
        respuesta = await siguiente(request)
        for clave, valor in CABECERAS_SEGURIDAD.items():
            respuesta.headers.setdefault(clave, valor)
        respuesta.headers.setdefault("Cache-Control", "no-store")
        return respuesta

    @app.get("/api/salud")
    def salud():
        return {"ok": True}

    @app.get("/api/uso")
    def uso():
        return tope.uso_hoy()

    @app.get("/api/metricas")
    def ver_metricas():
        return metricas or {"disponible": False}

    @app.post("/api/preguntar")
    def preguntar(cuerpo: Pregunta, request: Request):
        ip = ip_cliente(
            request.client.host if request.client else None,
            request.headers.get("x-forwarded-for"),
            ajustes.confiar_proxy,
        )
        permitido, espera = limitador.permitir(ip)
        if not permitido:
            return _error(
                429, "Demasiadas preguntas seguidas. Prueba más tarde.", reintentar_en_s=espera
            )
        if not tope.reservar():
            return _error(503, "Se ha alcanzado el tope diario de consultas de la demo.")
        inicio = time.perf_counter()
        try:
            with cerrojo:
                r = servicio.responder(cuerpo.pregunta)
        except Exception:  # noqa: BLE001 — nunca se devuelve el detalle (ni la pregunta)
            log.warning("consulta fallida tras %.1f s", time.perf_counter() - inicio)
            return _error(502, "El modelo no ha respondido. Prueba de nuevo en un rato.")
        texto, bloqueada = filtrar_salida(r.texto)
        tope.anotar_tokens(*r.tokens)
        log.info(
            "consulta ok %.1f s abstencion=%s bloqueada=%s citas=%d",
            time.perf_counter() - inicio,
            r.abstencion or bloqueada,
            bloqueada,
            len(r.citas),
        )
        malas = set(r.citas_inexistentes) | set(r.citas_no_recuperadas)
        return {
            "texto": texto,
            "abstencion": r.abstencion or bloqueada,
            "citas": []
            if bloqueada
            else [
                {"id": c, "valida": c not in malas, "url": servicio.urls.get(c)} for c in r.citas
            ],
            "recuperadas": []
            if bloqueada
            else [{"id": u, "url": servicio.urls.get(u)} for u in r.unidades_recuperadas],
            "latencia_s": round(r.latencia_total_s, 2),
            "modelo": servicio.descripcion,
        }

    @app.get("/")
    def inicio():
        return FileResponse(ESTATICO / "index.html")

    app.mount("/estatico", StaticFiles(directory=ESTATICO), name="estatico")
    return app


# --------------------------------------------------------- arranque real


NOMBRES_MODO = {"vector": "vectorial", "texto": "léxica", "hibrido": "híbrida"}


class Servicio:
    """Asistente con la recuperación y el generador elegidos (ADR-005, ADR-011)."""

    def __init__(self, generador: str, embeddings: str, estrategia: str, k: int, modo: str):
        from rag_rgpd.db import conectar_con_vector
        from rag_rgpd.modelos import crear_embeddings, crear_llm
        from rag_rgpd.recuperacion import Recuperador
        from rag_rgpd.respuesta import Asistente

        self.conn = conectar_con_vector()
        filas = self.conn.execute("SELECT id, url FROM unidades").fetchall()
        self.urls = dict(filas)
        rec = Recuperador(self.conn, crear_embeddings(embeddings), estrategia, modo, k)
        rec.reconectar = conectar_con_vector
        self.asistente = Asistente(crear_llm(generador), set(self.urls), rec)
        self.descripcion = (
            f"{generador}, {embeddings}, {estrategia}, búsqueda {NOMBRES_MODO[modo]}, k={k}"
        )

    def responder(self, pregunta: str):
        return self.asistente.responder(pregunta)


def metricas_ultimas(directorio: Path) -> dict:
    """Resúmenes de todas las evaluaciones fechadas, para el panel de la demo.

    Si una misma configuración se evaluó en varias fechas, queda la más reciente.
    """
    fechas = sorted(p for p in directorio.glob("????-??-??") if p.is_dir())
    if not fechas:
        return {"disponible": False}
    por_nombre: dict[str, dict] = {}
    for carpeta in fechas:
        for ruta in sorted(carpeta.glob("resumen-*.json")):
            d = json.loads(ruta.read_text(encoding="utf-8"))
            d.setdefault("fecha", carpeta.name)
            por_nombre[ruta.name] = d
    return {"disponible": True, "fecha": fechas[-1].name, "resumenes": list(por_nombre.values())}


def _app_desde_entorno():
    from rag_rgpd.config import cargar_env
    from rag_rgpd.db import conectar_con_vector
    from rag_rgpd.evaluar import DIR

    cargar_env()
    logging.basicConfig(level=logging.INFO)
    ajustes = Ajustes.desde_entorno()
    servicio = Servicio(
        os.environ.get("DEMO_GENERADOR", "google:gemini-3.5-flash-lite"),
        os.environ.get("DEMO_EMBEDDINGS", "google:gemini-embedding-2@768"),
        os.environ.get("DEMO_ESTRATEGIA", "apartado-1500"),
        int(os.environ.get("DEMO_K", "8")),
        os.environ.get("DEMO_MODO", "hibrido"),
    )
    tope = TopeDiario(conectar_con_vector, ajustes.max_consultas_dia)
    return crear_app(servicio, tope, ajustes, metricas_ultimas(DIR))


def __getattr__(nombre: str):
    # `uvicorn rag_rgpd.web.app:app` crea la app al pedirla, no al importar el
    # módulo: así los tests importan crear_app sin base de datos ni claves.
    if nombre == "app":
        return _app_desde_entorno()
    raise AttributeError(nombre)
