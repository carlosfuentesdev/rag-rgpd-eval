"""Cliente HTTP común.

Verifica TLS con el almacén de certificados del sistema (``truststore``) en
vez del paquete de certifi: así funciona en máquinas con una CA raíz propia
(p. ej. inspección TLS de un antivirus) sin desactivar nunca la verificación.
"""

from __future__ import annotations

import ssl

import httpx
import truststore

USER_AGENT = "rag-rgpd-eval/0.1 (+https://github.com/carlosfuentesdev/rag-rgpd-eval)"


def contexto_tls() -> ssl.SSLContext:
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def cliente(timeout: float = 60, **kwargs) -> httpx.Client:
    cabeceras = {"User-Agent": USER_AGENT, **kwargs.pop("headers", {})}
    return httpx.Client(
        verify=contexto_tls(),
        headers=cabeceras,
        follow_redirects=True,
        timeout=timeout,
        **kwargs,
    )
