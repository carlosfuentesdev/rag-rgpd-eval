"""Descarga de los textos oficiales, con peticiones espaciadas.

- RGPD: XHTML de la publicación en el DO L 119 de 4.5.2016, servido por el
  repositorio Cellar de la Oficina de Publicaciones de la UE (la misma fuente
  que EUR-Lex; la web de EUR-Lex responde a clientes automáticos con un reto
  anti-bots sin contenido). Más la versión consolidada, solo para cotejar las
  correcciones de errores.
- LOPDGDD: texto consolidado de la API de datos abiertos del BOE.
"""

from __future__ import annotations

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from rag_rgpd.http import cliente as cliente_http

PAUSA_S = 3.0

FUENTES = {
    "RGPD": {
        "fichero": "rgpd.xhtml",
        "url": "https://publications.europa.eu/resource/celex/32016R0679",
        "cabeceras": {"Accept": "application/xhtml+xml", "Accept-Language": "spa"},
        "titulo": (
            "Reglamento (UE) 2016/679 del Parlamento Europeo y del Consejo, de 27 de abril "
            "de 2016 (Reglamento general de protección de datos)"
        ),
        "url_publica": "https://eur-lex.europa.eu/legal-content/ES/TXT/HTML/?uri=CELEX:32016R0679",
    },
    # Solo para cotejar: incorpora las correcciones de errores pero no trae
    # considerandos y no tiene valor jurídico. No se redistribuye (ADR-003).
    "RGPD_CONSOLIDADO": {
        "fichero": "rgpd_consolidado.xhtml",
        "url": "https://publications.europa.eu/resource/celex/02016R0679-20160504",
        "cabeceras": {"Accept": "application/xhtml+xml", "Accept-Language": "spa"},
        "titulo": "Reglamento (UE) 2016/679, texto consolidado 02016R0679-20160504",
        "url_publica": "https://eur-lex.europa.eu/legal-content/ES/TXT/?uri=CELEX:02016R0679-20160504",
    },
    "LOPDGDD": {
        "fichero": "lopdgdd.xml",
        "url": (
            "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/BOE-A-2018-16673/texto"
        ),
        "cabeceras": {"Accept": "application/xml"},
        "titulo": (
            "Ley Orgánica 3/2018, de 5 de diciembre, de Protección de Datos Personales y "
            "garantía de los derechos digitales (texto consolidado)"
        ),
        "url_publica": "https://www.boe.es/buscar/act.php?id=BOE-A-2018-16673",
    },
}


def sha256(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


def pedir(cliente: httpx.Client, doc: str) -> httpx.Response:
    f = FUENTES[doc]
    r = cliente.get(f["url"], headers=f["cabeceras"])
    r.raise_for_status()
    if not r.content:
        raise RuntimeError(f"{doc}: respuesta vacía ({r.status_code}) desde {f['url']}")
    return r


def descargar(destino: Path, cliente: httpx.Client | None = None) -> dict:
    """Descarga las dos fuentes en ``destino`` y escribe ``descarga.json``."""
    destino.mkdir(parents=True, exist_ok=True)
    propio = cliente is None
    cliente = cliente or cliente_http()
    registro: dict = {"descargado_en": datetime.now(UTC).isoformat(timespec="seconds")}
    try:
        for i, (doc, f) in enumerate(FUENTES.items()):
            if i:
                time.sleep(PAUSA_S)
            r = pedir(cliente, doc)
            (destino / f["fichero"]).write_bytes(r.content)
            registro[doc] = {
                "fichero": f["fichero"],
                "url": f["url"],
                "url_final": str(r.url),
                "sha256": sha256(r.content),
                "bytes": len(r.content),
            }
    finally:
        if propio:
            cliente.close()
    (destino / "descarga.json").write_text(
        json.dumps(registro, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return registro
