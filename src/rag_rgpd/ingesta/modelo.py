"""Unidad estructural de una norma: artículo, considerando o disposición."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field


@dataclass
class Apartado:
    etiqueta: str | None  # '1', '2', ... o None si la unidad no está numerada
    lineas: list[str]

    @property
    def texto(self) -> str:
        return "\n".join(self.lineas)


@dataclass
class Unidad:
    id: str  # 'RGPD:art:17', 'RGPD:cons:65', 'LOPDGDD:disp:adicional-1'
    documento_id: str
    tipo: str  # 'articulo' | 'considerando' | 'disposicion'
    numero: str
    titulo: str | None
    ruta: str | None
    url: str
    orden: int
    apartados: list[Apartado]
    notas: list[str] = field(default_factory=list)  # notas de la fuente, fuera del texto
    vigencia: str | None = None  # fecha de vigencia de la versión usada (BOE)

    @property
    def texto(self) -> str:
        return "\n".join(a.texto for a in self.apartados)

    def a_dict(self) -> dict:
        d = asdict(self)
        d["texto"] = self.texto
        return d

    @classmethod
    def de_dict(cls, d: dict) -> Unidad:
        d = dict(d)
        texto = d.pop("texto", None)
        d["apartados"] = [Apartado(**a) for a in d["apartados"]]
        u = cls(**d)
        if texto is not None and texto != u.texto:
            raise ValueError(f"{u.id}: 'texto' no coincide con sus apartados")
        return u


_ESPACIOS = re.compile(r"[ \t\u00a0\u2002\u2003\u2009\u202f]+")


def limpiar(texto: str) -> str:
    """Normaliza espacios (incluidos los no separables) sin tocar el contenido."""
    return _ESPACIOS.sub(" ", texto).strip()
