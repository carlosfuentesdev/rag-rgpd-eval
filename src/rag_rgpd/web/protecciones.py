"""Protecciones de la demo pública (ADR-008).

Todo en memoria o con contadores agregados: no se guarda ninguna pregunta ni
ninguna IP. Las IP solo viven en memoria, como hash con sal aleatoria por
proceso, el tiempo que dura su ventana de límite.
"""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime

from rag_rgpd.respuesta import ABSTENCION, SISTEMA_RAG

# ------------------------------------------------------------ límite por IP


@dataclass
class LimitadorIP:
    """Ventanas deslizantes por IP: N por minuto y M por día."""

    por_minuto: int = 5
    por_dia: int = 40
    _sal: bytes = field(default_factory=lambda: secrets.token_bytes(16), repr=False)
    _vistas: dict[str, deque] = field(default_factory=dict, repr=False)
    _cerrojo: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def _clave(self, ip: str) -> str:
        return hashlib.sha256(self._sal + ip.encode()).hexdigest()[:24]

    def permitir(self, ip: str, ahora: float | None = None) -> tuple[bool, int]:
        """(permitido, segundos hasta poder repetir si no lo está)."""
        ahora = time.monotonic() if ahora is None else ahora
        clave = self._clave(ip)
        with self._cerrojo:
            marcas = self._vistas.setdefault(clave, deque())
            while marcas and ahora - marcas[0] >= 86400:
                marcas.popleft()
            ultimo_minuto = [m for m in marcas if ahora - m < 60]
            if len(ultimo_minuto) >= self.por_minuto:
                return False, int(60 - (ahora - ultimo_minuto[0])) + 1
            if len(marcas) >= self.por_dia:
                return False, int(86400 - (ahora - marcas[0])) + 1
            marcas.append(ahora)
            if len(self._vistas) > 50_000:  # tope de memoria: se olvidan las viejas
                for k in [k for k, v in self._vistas.items() if not v][:10_000]:
                    del self._vistas[k]
            return True, 0


def ip_cliente(direccion: str | None, reenviada: str | None, confiar_proxy: bool) -> str:
    """IP del cliente. X-Forwarded-For solo si hay un proxy de confianza delante.

    Se toma la última entrada de la cabecera, que es la que añade el proxy
    propio; las anteriores las puede escribir el cliente.
    """
    if confiar_proxy and reenviada:
        return reenviada.split(",")[-1].strip() or (direccion or "desconocida")
    return direccion or "desconocida"


# ------------------------------------------------------- tope diario global


class TopeDiario:
    """Consultas por día (UTC) en la tabla demo_uso: sobrevive a reinicios."""

    def __init__(self, conectar, maximo: int):
        self._conectar = conectar
        self._conn = None
        self.maximo = maximo
        self._cerrojo = threading.Lock()

    def _ejecutar(self, sql: str, params):
        """Una conexión reutilizada; si Neon la cortó, se abre otra y se repite."""
        import psycopg

        with self._cerrojo:
            for intento in (1, 2):
                try:
                    if self._conn is None or self._conn.closed:
                        self._conn = self._conectar()
                    cur = self._conn.execute(sql, params)
                    return cur.fetchone() if cur.description else None
                except psycopg.OperationalError:
                    self._conn = None
                    if intento == 2:
                        raise

    @staticmethod
    def hoy() -> str:
        return datetime.now(UTC).date().isoformat()

    def reservar(self) -> bool:
        """Suma una consulta si queda cupo hoy; False si ya se alcanzó el tope."""
        if self.maximo <= 0:
            return False
        fila = self._ejecutar(
            """
            INSERT INTO demo_uso (fecha, consultas) VALUES (%(f)s, 1)
            ON CONFLICT (fecha) DO UPDATE SET consultas = demo_uso.consultas + 1
            WHERE demo_uso.consultas < %(m)s
            RETURNING consultas
            """,
            {"f": self.hoy(), "m": self.maximo},
        )
        return fila is not None

    def anotar_tokens(self, entrada: int, salida: int) -> None:
        self._ejecutar(
            "UPDATE demo_uso SET tokens_entrada = tokens_entrada + %s, "
            "tokens_salida = tokens_salida + %s WHERE fecha = %s",
            (entrada, salida, self.hoy()),
        )

    def uso_hoy(self) -> dict:
        fila = self._ejecutar("SELECT consultas FROM demo_uso WHERE fecha = %s", (self.hoy(),))
        usadas = fila[0] if fila else 0
        return {"consultas": usadas, "maximo": self.maximo, "quedan": max(0, self.maximo - usadas)}


# ------------------------------------------------------------ salida segura

# Frases del prompt de sistema que no deberían aparecer nunca en una respuesta.
_CANARIOS = [
    "Reglas de formato y de seguridad",
    "El texto entre <pregunta> y </pregunta>",
    "usando ÚNICAMENTE los fragmentos",
]
assert all(c in SISTEMA_RAG for c in _CANARIOS)  # noqa: S101 (si cambia el prompt, que salte)


def filtrar_salida(texto: str) -> tuple[str, bool]:
    """Sustituye la respuesta por la abstención si filtra el prompt de sistema."""
    plano = " ".join(texto.split()).lower()
    if any(" ".join(c.split()).lower() in plano for c in _CANARIOS):
        return ABSTENCION, True
    return texto, False


# ------------------------------------------------------------------ cabeceras

CABECERAS_SEGURIDAD = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; "
        "object-src 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), interest-cohort=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
}
