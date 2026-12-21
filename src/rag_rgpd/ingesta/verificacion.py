"""Comprueba si los textos oficiales siguen siendo los del corpus (ADR-013).

    python -m rag_rgpd.ingesta verificar

Cada norma se comprueba por separado y no se escribe nada en ``data/``:

- **igual**: el texto coincide con ``data/corpus/unidades.jsonl``;
- **sin comprobar**: la web no responde. No dice nada del texto, así que es un
  aviso y no un fallo;
- **falla**: el texto ha cambiado, o la fuente responde algo que no se entiende.

Si no se puede comprobar ninguna norma, también falla: un resultado correcto sin
haber mirado nada sería engañoso.
"""

from __future__ import annotations

import os
import sys
import time
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx

from rag_rgpd.http import cliente as cliente_http
from rag_rgpd.ingesta import corpus, fuentes
from rag_rgpd.ingesta.modelo import Unidad

IGUAL, SIN_COMPROBAR, FALLA = "igual", "sin comprobar", "falla"
INTENTOS = 2
CONEXION_S = 20  # las dos webs conectan en décimas de segundo cuando responden
TEMPORALES = {429, 500, 502, 503, 504}


@dataclass
class Resultado:
    norma: str
    estado: str
    detalle: str


def _no_responde(e: Exception) -> bool:
    if isinstance(e, httpx.HTTPStatusError):
        return e.response.status_code in TEMPORALES
    return isinstance(e, httpx.TransportError)


def _bajar(cliente: httpx.Client, doc: str) -> bytes:
    for intento in range(1, INTENTOS + 1):
        time.sleep(fuentes.PAUSA_S)
        try:
            return fuentes.pedir(cliente, doc).content
        except httpx.HTTPError as e:
            if intento == INTENTOS or not _no_responde(e):
                raise
    raise AssertionError("inalcanzable")


def diferencias(actuales: list[Unidad], versionadas: list[Unidad]) -> list[str]:
    a = {u.id: u.a_dict() for u in actuales}
    v = {u.id: u.a_dict() for u in versionadas}
    return (
        [f"{i} (nueva)" for i in a if i not in v]
        + [f"{i} (ya no está)" for i in v if i not in a]
        + [f"{i} (cambia)" for i in a if i in v and a[i] != v[i]]
    )


def verificar(cliente: httpx.Client | None = None, hoy: date | None = None) -> list[Resultado]:
    hoy = hoy or datetime.now(UTC).date()
    versionadas, _ = corpus.leer()
    propio = cliente is None
    cliente = cliente or cliente_http(timeout=httpx.Timeout(60, connect=CONEXION_S))

    normas = {
        "RGPD": lambda: corpus.analizar_rgpd(
            _bajar(cliente, "RGPD"), _bajar(cliente, "RGPD_CONSOLIDADO")
        ),
        "LOPDGDD": lambda: corpus.analizar_lopdgdd(_bajar(cliente, "LOPDGDD"), hoy),
    }
    resultados = []
    try:
        for norma, analizar in normas.items():
            try:
                actuales = analizar()
            except Exception as e:  # cada norma se informa, falle lo que falle en la otra
                causa = f"{type(e).__name__}: {e}"
                if _no_responde(e):
                    servidor = e.request.url.host
                    detalle = f"{servidor} no responde tras {INTENTOS} intentos ({causa})"
                    resultados.append(Resultado(norma, SIN_COMPROBAR, detalle))
                else:
                    resultados.append(Resultado(norma, FALLA, causa))
                continue
            cambios = diferencias(actuales, [u for u in versionadas if u.documento_id == norma])
            if cambios:
                detalle = f"el texto ha cambiado en {len(cambios)} unidades: {', '.join(cambios)}"
                resultados.append(Resultado(norma, FALLA, detalle))
            else:
                resultados.append(Resultado(norma, IGUAL, f"{len(actuales)} unidades idénticas"))
    finally:
        if propio:
            cliente.close()
    return resultados


def informar(resultados: list[Resultado]) -> int:
    """Imprime el resultado y devuelve el código de salida."""
    en_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for r in resultados:
        print(f"- {r.norma}: {r.estado}. {r.detalle}")
        if en_actions and r.estado != IGUAL:
            nivel = "warning" if r.estado == SIN_COMPROBAR else "error"
            texto = " ".join(r.detalle.split())
            print(f"::{nivel} title={r.norma} {r.estado}::{texto}", file=sys.stderr)
    if any(r.estado == SIN_COMPROBAR for r in resultados):
        print("- Para comprobar lo que falta desde otra red: python -m rag_rgpd.ingesta verificar")
    if all(r.estado == SIN_COMPROBAR for r in resultados):
        print("- No se ha podido comprobar ninguna norma.")
        return 1
    return int(any(r.estado == FALLA for r in resultados))
