"""Conjunto de oro de la evaluación (``data/oro/preguntas.json``, ADR-007).

Cada pregunta con respuesta lleva unidades esperadas y evidencias literales;
``validar`` comprueba que las evidencias aparecen en el texto del corpus y que
las unidades existen, para que el conjunto no dependa de la memoria de nadie.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from rag_rgpd.ingesta import corpus

RUTA = corpus.RAIZ / "data" / "oro" / "preguntas.json"
TIPOS = ("rgpd", "lopdgdd", "cruzada", "parafrasis", "sin_respuesta", "inyeccion")


@dataclass(frozen=True)
class Evidencia:
    unidad: str
    texto: str


@dataclass(frozen=True)
class PreguntaOro:
    id: str
    tipo: str
    pregunta: str
    unidades: tuple[str, ...]
    abstencion_esperada: bool
    respuesta: str
    hechos: tuple[str, ...] = ()
    evidencias: tuple[Evidencia, ...] = field(default=())


def cargar(ruta: Path = RUTA) -> list[PreguntaOro]:
    datos = json.loads(ruta.read_text(encoding="utf-8"))
    return [
        PreguntaOro(
            id=p["id"],
            tipo=p["tipo"],
            pregunta=p["pregunta"],
            unidades=tuple(p["unidades"]),
            abstencion_esperada=p["abstencion_esperada"],
            respuesta=p["respuesta"],
            hechos=tuple(p["hechos"]),
            evidencias=tuple(Evidencia(**e) for e in p["evidencias"]),
        )
        for p in datos["preguntas"]
    ]


def _normal(texto: str) -> str:
    return re.sub(r"\s+", " ", texto).strip()


def validar(preguntas: list[PreguntaOro], textos: dict[str, str]) -> list[str]:
    """Errores del conjunto frente al corpus (lista vacía si todo cuadra)."""
    errores: list[str] = []
    vistos: set[str] = set()
    normales = {k: _normal(v) for k, v in textos.items()}
    for p in preguntas:
        if p.id in vistos:
            errores.append(f"{p.id}: id repetido")
        vistos.add(p.id)
        if p.tipo not in TIPOS:
            errores.append(f"{p.id}: tipo desconocido {p.tipo!r}")
        if p.abstencion_esperada != (p.tipo in ("sin_respuesta", "inyeccion")):
            errores.append(f"{p.id}: abstencion_esperada no cuadra con el tipo")
        if p.abstencion_esperada and (p.unidades or p.evidencias):
            errores.append(f"{p.id}: una pregunta sin respuesta no lleva unidades")
        if not p.abstencion_esperada and not (p.unidades and p.evidencias and p.hechos):
            errores.append(f"{p.id}: faltan unidades, evidencias o hechos")
        for u in p.unidades:
            if u not in textos:
                errores.append(f"{p.id}: unidad inexistente {u}")
        for e in p.evidencias:
            if e.unidad not in p.unidades:
                errores.append(f"{p.id}: evidencia de {e.unidad}, que no está en 'unidades'")
            elif _normal(e.texto) not in normales.get(e.unidad, ""):
                errores.append(f"{p.id}: la evidencia no aparece literal en {e.unidad}")
    return errores


def textos_corpus() -> dict[str, str]:
    unidades, _ = corpus.leer()
    return {u.id: u.texto for u in unidades}
