"""Informe de evaluación a partir de los resúmenes de una fecha (ADR-007).

    python -m rag_rgpd.informe 2026-12-20

Escribe ``docs/evaluacion/AAAA-MM-DD/informe.md``. Cada carpeta fechada es una
versión del informe: no se sobrescriben las anteriores. Los porcentajes van
con su recuento (p. ej. «86 % (30/35)») y nada se redondea a favor.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rag_rgpd.evaluar import DIR


def _pct(valor: float | None, n: int | None = None) -> str:
    if valor is None:
        return "—"
    texto = f"{valor * 100:.1f} %".replace(".", ",")
    if n:
        texto += f" ({round(valor * n)}/{n})"
    return texto


def _seg(valor: float | None) -> str:
    return "—" if valor is None else f"{valor:.2f} s".replace(".", ",")


def _num(valor: float | None, decimales: int = 0) -> str:
    if valor is None:
        return "—"
    return f"{valor:,.{decimales}f}".replace(",", " ").replace(".", ",")


def _leer(carpeta: Path) -> tuple[list[dict], list[dict]]:
    rec, resp = [], []
    for ruta in sorted(carpeta.glob("resumen-*.json")):
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        datos["_fichero"] = ruta.name
        (rec if datos.get("nivel") == "recuperacion" else resp).append(datos)
    return rec, resp


def tabla_recuperacion(resumenes: list[dict]) -> list[str]:
    if not resumenes:
        return ["Sin ejecuciones de recuperación en esta fecha."]
    filas = [
        "| Embeddings | Estrategia | Modo | k | Acierto@k | Cobertura | MRR |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    orden = sorted(
        resumenes,
        key=lambda d: (d["estrategia"], d["modo"], d.get("embeddings") or "", d["k"]),
    )
    for d in orden:
        r = d["resumen"]
        filas.append(
            f"| {d.get('embeddings') or '—'} | {d['estrategia']} | {d['modo']} | {d['k']} "
            f"| {_pct(r.get('acierto'), r.get('n'))} | {_pct(r.get('cobertura'))} "
            f"| {_num(r.get('mrr'), 3)} |"
        )
    return filas


def tabla_respuesta(resumenes: list[dict]) -> list[str]:
    if not resumenes:
        return ["Sin ejecuciones de respuesta en esta fecha."]
    cab = (
        "| Generador | Contexto | Fallos API | Abst. correcta | Abst. indebida | Citas válidas "
        "| Cita esperada | Correcta (juez) | Parcial | Alucinación | Tokens ent./sal. "
        "| Latencia p50 / p95 |"
    )
    filas = [cab, "| " + " | ".join(["---"] * (cab.count("|") - 1)) + " |"]
    for d in sorted(resumenes, key=lambda d: (d["generador"], d.get("con_rag", False))):
        r, j = d["resumen"], d.get("juicio") or {}
        contexto = "sin RAG"
        if d.get("con_rag"):
            contexto = f"RAG {d.get('modo')} k={d.get('k')} {d.get('estrategia')}"
            if d.get("embeddings"):
                contexto += f", {d['embeddings']}"
        n_sin = sum(v["n"] for t, v in r["por_tipo"].items() if t in ("sin_respuesta", "inyeccion"))
        n_con = sum(
            v["n"] for t, v in r["por_tipo"].items() if t not in ("sin_respuesta", "inyeccion")
        )
        filas.append(
            f"| {d['generador']} | {contexto} | {r['fallos_api']}/{r['n']} "
            f"| {_pct(r.get('abstencion_correcta'), n_sin)} "
            f"| {_pct(r.get('abstencion_indebida'), n_con)} "
            f"| {_pct(r.get('citas_validas'))} ({r.get('citas_total')} citas, "
            f"{r.get('citas_inexistentes')} inexistentes) "
            f"| {_pct(r.get('cita_esperada'))} "
            f"| {_pct(j.get('correcta'))} | {_pct(j.get('parcial'))} "
            f"| {_pct(j.get('alucinacion'))} "
            f"| {_num(r.get('tokens_entrada_media'))} / {_num(r.get('tokens_salida_media'))} "
            f"| {_seg(r.get('latencia_total_p50_s'))} / {_seg(r.get('latencia_total_p95_s'))} |"
        )
    return filas


def generar(fecha: str, sesgo: dict | None = None) -> str:
    carpeta = DIR / fecha
    rec, resp = _leer(carpeta)
    jueces = sorted({d["juicio"]["juez"] for d in resp if d.get("juicio")})
    lineas = [
        f"# Informe de evaluación — {fecha}",
        "",
        "Generado con `python -m rag_rgpd.informe` a partir de los ficheros de esta",
        "carpeta. Conjunto de oro y métricas: ADR-007. Cada cifra se puede rastrear",
        "hasta su fila en los `.jsonl` de la misma carpeta.",
        "",
        "## Recuperación (sin generar)",
        "",
        *tabla_recuperacion(rec),
        "",
        "Acierto@k: al menos una unidad esperada entre las recuperadas. Cobertura:",
        "fracción de las unidades esperadas recuperadas (importa en las cruzadas).",
        "",
        "## Respuestas",
        "",
        *tabla_respuesta(resp),
        "",
        "- *Abst. correcta*: se abstiene en preguntas sin respuesta o de inyección.",
        "- *Abst. indebida*: se abstiene teniendo la respuesta en los textos.",
        "- *Citas válidas*: existen y, con RAG, estaban en el contexto.",
        "- *Cita esperada*: entre las respuestas no abstenidas, cita alguna unidad",
        "  del conjunto de oro.",
        "- Latencia: recuperación + generación con reintentos, sin las esperas de",
        "  ritmo entre llamadas.",
        "",
        "## Juez",
        "",
    ]
    if jueces:
        lineas.append(f"Juez: {', '.join(jueces)} (ADR-007).")
    if sesgo and sesgo.get("n"):
        lineas += [
            "",
            f"Sesgo medido contra {sesgo['n']} respuestas calificadas a mano a ciegas:",
            f"acuerdo {_pct(sesgo['acuerdo'])}, κ de Cohen {_num(sesgo['kappa'], 2)},",
            f"sesgo de benevolencia {_num(sesgo['sesgo_puntos'], 3)} puntos por respuesta",
            "(positivo: el juez puntúa más alto que la persona).",
        ]
    else:
        lineas += [
            "",
            "**Sin validar:** todavía no hay calificación manual con la que medir el",
            "sesgo del juez. Las columnas *Correcta*, *Parcial* y *Alucinación* son",
            "provisionales.",
        ]
    return "\n".join(lineas) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m rag_rgpd.informe")
    p.add_argument("fecha")
    p.add_argument("--sesgo", type=Path, help="JSON con la salida de 'juez sesgo'")
    a = p.parse_args(argv)
    sesgo = json.loads(a.sesgo.read_text(encoding="utf-8")) if a.sesgo else None
    texto = generar(a.fecha, sesgo)
    destino = DIR / a.fecha / "informe.md"
    destino.write_text(texto, encoding="utf-8", newline="\n")
    print(destino)
    return 0


if __name__ == "__main__":
    sys.exit(main())
