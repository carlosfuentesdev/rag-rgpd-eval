"""Configuración leída de variables de entorno.

Las claves nunca se imprimen: los campos secretos van con ``repr=False`` y
``describir()`` solo dice si cada variable está definida.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

SECRETOS = ("DATABASE_URL", "NVIDIA_NIM_API_KEY", "GOOGLE_AI_STUDIO_API_KEY")


@dataclass(frozen=True)
class Config:
    database_url: str | None = field(default=None, repr=False)
    nvidia_nim_api_key: str | None = field(default=None, repr=False)
    google_ai_studio_api_key: str | None = field(default=None, repr=False)

    @classmethod
    def desde_entorno(cls, entorno: dict[str, str] | None = None) -> Config:
        env = os.environ if entorno is None else entorno

        def leer(nombre: str) -> str | None:
            valor = env.get(nombre, "").strip()
            return valor or None

        return cls(
            database_url=leer("DATABASE_URL"),
            nvidia_nim_api_key=leer("NVIDIA_NIM_API_KEY"),
            google_ai_studio_api_key=leer("GOOGLE_AI_STUDIO_API_KEY"),
        )

    def describir(self) -> dict[str, str]:
        """Estado de cada variable sin revelar su valor."""
        valores = {
            "DATABASE_URL": self.database_url,
            "NVIDIA_NIM_API_KEY": self.nvidia_nim_api_key,
            "GOOGLE_AI_STUDIO_API_KEY": self.google_ai_studio_api_key,
        }
        return {k: ("definida" if v else "vacía") for k, v in valores.items()}


def cargar_env(ruta: str | Path = ".env") -> list[str]:
    """Carga en ``os.environ`` las variables de un fichero .env que aún no estén.

    Solo para la línea de comandos en local; en el hosting las variables las
    pone la plataforma. No imprime nada: devuelve los nombres cargados.
    """
    ruta = Path(ruta)
    if not ruta.is_file():
        return []
    cargadas = []
    for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$", linea)
        if not m or linea.lstrip().startswith("#"):
            continue
        nombre, valor = m.group(1), m.group(2)
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "\"'":
            valor = valor[1:-1]
        if valor and nombre not in os.environ:
            os.environ[nombre] = valor
            cargadas.append(nombre)
    return cargadas
