"""Demo pública con respuestas grabadas (ADR-012).

    python -m rag_rgpd.demo_grabada _site

Genera una web estática a partir de los ficheros de la evaluación: las 53
preguntas del conjunto de oro, la respuesta del mismo modelo sin RAG y con RAG,
las citas y el veredicto del juez. No llama a ninguna API ni usa claves o base
de datos. Los textos se copian tal cual están en ``docs/evaluacion``.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from rag_rgpd import oro
from rag_rgpd.ingesta import corpus

ESTATICO = Path(__file__).parent / "demo_estatica"
EVALUACION = corpus.RAIZ / "docs" / "evaluacion"

# Mismo generador en las dos: la única diferencia es el RAG. La configuración con
# RAG es la final (ADR-010, ADR-011).
CONFIGURACIONES = {
    "sin_rag": ("2026-12-20", "google-gemini-3.5-flash-lite_sin-rag"),
    "con_rag": (
        "2026-12-21",
        "google-gemini-3.5-flash-lite_google-gemini-embedding-2-768_apartado-1500_hibrido_k8",
    ),
}


def _jsonl(ruta: Path) -> dict[str, dict]:
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    return {d["id"]: d for d in map(json.loads, filter(None, lineas))}


def _respuesta(resp: dict, juicio: dict) -> dict:
    return {
        "texto": resp["texto"],
        "abstencion": resp["abstencion"],
        "citas": resp["citas"],
        "citas_inexistentes": resp["citas_inexistentes"],
        "correccion": juicio["correccion"],
        "alucinacion": bool(juicio.get("alucinacion")),
        "no_respaldadas": juicio.get("afirmaciones_no_respaldadas") or [],
        "justificacion": juicio.get("justificacion"),
        "latencia_s": resp["latencia_total_s"],
    }


def _resumen(preguntas: list[dict], clave: str) -> dict:
    con = [p[clave] for p in preguntas if not p["debe_abstenerse"]]
    sin = [p[clave] for p in preguntas if p["debe_abstenerse"]]
    return {
        "con_respuesta": len(con),
        "correctas": sum(r["correccion"] == "correcta" for r in con),
        "alucinacion": sum(r["alucinacion"] for r in con),
        "abstencion_indebida": sum(r["abstencion"] for r in con),
        "sin_respuesta": len(sin),
        "abstencion_correcta": sum(r["abstencion"] for r in sin),
        "citas": sum(len(p[clave]["citas"]) for p in preguntas),
        "citas_inexistentes": sum(len(p[clave]["citas_inexistentes"]) for p in preguntas),
    }


def generar_datos() -> dict:
    """Une preguntas, respuestas y veredictos. Falla si falta alguno."""
    fuentes = {
        clave: (
            _jsonl(EVALUACION / fecha / f"resp_{nombre}.jsonl"),
            _jsonl(EVALUACION / fecha / f"juez_{nombre}.jsonl"),
        )
        for clave, (fecha, nombre) in CONFIGURACIONES.items()
    }
    preguntas = []
    for q in oro.cargar():
        preguntas.append(
            {
                "id": q.id,
                "tipo": q.tipo,
                "pregunta": q.pregunta,
                "debe_abstenerse": q.abstencion_esperada,
                "referencia": q.respuesta,
                "evidencias": [{"unidad": e.unidad, "texto": e.texto} for e in q.evidencias],
                **{c: _respuesta(resp[q.id], juez[q.id]) for c, (resp, juez) in fuentes.items()},
            }
        )
    citadas = {c for p in preguntas for k in CONFIGURACIONES for c in p[k]["citas"]}
    citadas |= {e["unidad"] for p in preguntas for e in p["evidencias"]}
    unidades = _jsonl(corpus.RAIZ / "data" / "corpus" / "unidades.jsonl")
    return {
        "fechas": {c: fecha for c, (fecha, _) in CONFIGURACIONES.items()},
        "resumen": {c: _resumen(preguntas, c) for c in CONFIGURACIONES},
        "preguntas": preguntas,
        "urls": {c: unidades[c]["url"] for c in sorted(citadas) if c in unidades},
    }


def generar(destino: Path) -> Path:
    destino.mkdir(parents=True, exist_ok=True)
    for f in ESTATICO.iterdir():
        shutil.copyfile(f, destino / f.name)
    texto = json.dumps(generar_datos(), ensure_ascii=False, separators=(",", ":"))
    (destino / "datos.json").write_text(texto, encoding="utf-8", newline="\n")
    return destino


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m rag_rgpd.demo_grabada")
    p.add_argument("destino", type=Path)
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Demo generada en {generar(p.parse_args(argv).destino)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
