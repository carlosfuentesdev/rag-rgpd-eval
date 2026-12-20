"""Estrategias de troceado. Ningún trozo cruza dos unidades.

Así cada trozo recuperado se puede citar por su unidad (artículo,
considerando o disposición) sin ambigüedad. Cada trozo empieza con una
cabecera que dice de dónde sale ("RGPD, artículo 6 (Licitud del
tratamiento), apartado 1"), que también entra en el embedding.

Estrategias:

- ``apartado-N``: un trozo por apartado; los de más de N caracteres se parten
  por líneas (párrafo o letra).
- ``articulo-N``: la unidad entera; si pasa de N caracteres se parte por
  apartados, juntando los consecutivos que quepan.
- ``ventana-N-S``: ventanas de N caracteres con S de solape sobre el texto de
  la unidad, sin mirar la estructura (línea base del troceado).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from rag_rgpd.ingesta.modelo import Unidad

ESTRATEGIAS = ("apartado-1500", "articulo-4000", "ventana-1000-200")

_NOMBRE_TIPO = {"articulo": "artículo", "considerando": "considerando"}


@dataclass(frozen=True)
class Trozo:
    unidad_id: str
    estrategia: str
    posicion: int
    apartado: str | None
    contenido: str
    cabecera: str

    @property
    def texto(self) -> str:
        return f"{self.cabecera}\n{self.contenido}"


def cabecera(u: Unidad, apartado: str | None = None) -> str:
    if u.tipo == "disposicion":
        if u.numero == "derogatoria-unica":
            nombre = "disposición derogatoria única"
        else:
            clase, n = u.numero.rsplit("-", 1)
            nombre = f"disposición {clase} {n}"
    else:
        nombre = f"{_NOMBRE_TIPO[u.tipo]} {u.numero}"
    texto = f"{u.documento_id}, {nombre}"
    if u.titulo:
        texto += f" ({u.titulo})"
    if apartado:
        texto += f", apartado {apartado}"
    return texto


def _partir_lineas(lineas: list[str], maximo: int) -> list[str]:
    """Junta líneas consecutivas en bloques de hasta ``maximo`` caracteres.

    Una línea más larga que ``maximo`` se parte por ventanas sin solape.
    """
    bloques: list[str] = []
    actual: list[str] = []
    for linea in lineas:
        piezas = [linea] if len(linea) <= maximo else _ventanas(linea, maximo, 0)
        for pieza in piezas:
            if actual and len("\n".join([*actual, pieza])) > maximo:
                bloques.append("\n".join(actual))
                actual = []
            actual.append(pieza)
    if actual:
        bloques.append("\n".join(actual))
    return bloques


def _ventanas(texto: str, tam: int, solape: int) -> list[str]:
    """Ventanas de hasta ``tam`` caracteres que cortan en un espacio si pueden."""
    if len(texto) <= tam:
        return [texto]
    piezas: list[str] = []
    inicio = 0
    while inicio < len(texto):
        fin = min(inicio + tam, len(texto))
        if fin < len(texto):
            corte = texto.rfind(" ", inicio + tam // 2, fin)
            if corte > inicio:
                fin = corte
        piezas.append(texto[inicio:fin].strip())
        if fin >= len(texto):
            break
        siguiente = fin - solape
        if solape:
            espacio = texto.find(" ", siguiente, fin)
            siguiente = espacio + 1 if espacio != -1 else siguiente
        inicio = max(siguiente, inicio + 1)
    return [p for p in piezas if p]


def trocear(u: Unidad, estrategia: str) -> list[Trozo]:
    tipo, *params = estrategia.split("-")
    trozos: list[tuple[str | None, str]] = []
    if tipo == "apartado":
        (maximo,) = map(int, params)
        for ap in u.apartados:
            for bloque in _partir_lineas(ap.lineas, maximo):
                trozos.append((ap.etiqueta, bloque))
    elif tipo == "articulo":
        (maximo,) = map(int, params)
        if len(u.texto) <= maximo:
            trozos.append((None, u.texto))
        else:
            actual: list[str] = []
            for ap in u.apartados:
                for bloque in _partir_lineas(ap.lineas, maximo):
                    if actual and len("\n".join([*actual, bloque])) > maximo:
                        trozos.append((None, "\n".join(actual)))
                        actual = []
                    actual.append(bloque)
            if actual:
                trozos.append((None, "\n".join(actual)))
    elif tipo == "ventana":
        tam, solape = map(int, params)
        trozos = [(None, v) for v in _ventanas(u.texto, tam, solape)]
    else:
        raise ValueError(f"Estrategia desconocida: {estrategia}")

    return [
        Trozo(u.id, estrategia, i, etiqueta, contenido, cabecera(u, etiqueta))
        for i, (etiqueta, contenido) in enumerate(trozos)
    ]


def trocear_todo(unidades: Iterable[Unidad], estrategia: str) -> list[Trozo]:
    return [t for u in unidades for t in trocear(u, estrategia)]
