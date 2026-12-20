"""Campaña de evaluación completa, de principio a fin (ADR-007, ADR-009).

    python -m rag_rgpd.campana                 # todo
    python -m rag_rgpd.campana --sin-indexar   # si el índice ya está

Pasos, cada uno con su tope de tiempo. Un paso que falla no detiene los
siguientes, y el fallo queda anotado:

1. Indexar ``apartado-1500`` y ``articulo-4000`` con los dos modelos de
   embeddings, con un tope de textos que deja margen en la cuota diaria
   (ADR-005). Derivar ``gemini-embedding-2@768``.
2. Medir la cobertura del índice. Solo se evalúan con vectores las
   estrategias completas: una estrategia a medias saldría peor por falta de
   vectores, no por ser peor.
3. Recuperación vectorial e híbrida con cada modelo de embeddings, cada
   estrategia completa y k = 4, 8 y 12.
4. Respuestas con RAG híbrido, k = 8:
   - el generador principal, con la mejor combinación de embeddings y
     estrategia del paso 3;
   - el generador principal, con la otra estrategia (compara el tamaño de
     los trozos);
   - el generador alternativo, con la mejor combinación (compara los
     generadores).
5. Juez sobre las respuestas nuevas.
6. Informe de la fecha, que incluye también las evaluaciones de fechas
   anteriores.

Es reanudable: un paso cuyo resultado ya existe en la carpeta de la fecha no
se repite. Deja ``campana.json`` con el estado de cada paso y la cobertura
del índice.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from rag_rgpd.evaluar import DIR, nombre_config

EMBEDDINGS = ("google:gemini-embedding-001", "google:gemini-embedding-2")
DERIVADO = "google:gemini-embedding-2@768"
ESTRATEGIAS = ("apartado-1500", "articulo-4000")
GENERADOR = "google:gemini-3.5-flash-lite"
GENERADOR_ALT = "nim:qwen/qwen4-35b-a3b"
K_RESPUESTA = 8
MAX_TEXTOS = 600  # por modelo: deja ~350 de la cuota de 1.000 para consultas


def elegir(resumenes: list[dict], k: int = K_RESPUESTA) -> tuple[str, str] | None:
    """(embeddings, estrategia) con mejor recuperación híbrida a ese k.

    Criterio: acierto@k, después cobertura y después MRR. Ante un empate
    exacto gana el orden de EMBEDDINGS/ESTRATEGIAS, para que sea reproducible.
    """
    candidatos = [
        d
        for d in resumenes
        if d.get("nivel") == "recuperacion" and d.get("modo") == "hibrido" and d.get("k") == k
    ]
    if not candidatos:
        return None
    orden_emb = {e: i for i, e in enumerate((*EMBEDDINGS, DERIVADO))}
    orden_est = {e: i for i, e in enumerate(ESTRATEGIAS)}

    def clave(d):
        r = d["resumen"]
        return (
            -(r.get("acierto") or 0),
            -(r.get("cobertura") or 0),
            -(r.get("mrr") or 0),
            orden_emb.get(d["embeddings"], 99),
            orden_est.get(d["estrategia"], 99),
        )

    mejor = min(candidatos, key=clave)
    return mejor["embeddings"], mejor["estrategia"]


def configuraciones_respuesta(mejor: tuple[str, str], completas: list[str]) -> list[dict[str, str]]:
    emb, estrategia = mejor
    configs = [{"generador": GENERADOR, "embeddings": emb, "estrategia": estrategia}]
    for otra in completas:
        if otra != estrategia:
            configs.append({"generador": GENERADOR, "embeddings": emb, "estrategia": otra})
    configs.append({"generador": GENERADOR_ALT, "embeddings": emb, "estrategia": estrategia})
    return configs


def nombre_respuesta(c: dict[str, str]) -> str:
    return nombre_config(
        n="resp",
        g=c["generador"],
        e=c["embeddings"],
        s=c["estrategia"],
        m="hibrido",
        k=f"k{K_RESPUESTA}",
    )


class Campana:
    def __init__(self, carpeta: Path):
        self.carpeta = carpeta
        self.estado: dict = {"fecha": carpeta.name, "pasos": []}

    def guardar(self) -> None:
        self.carpeta.mkdir(parents=True, exist_ok=True)
        (self.carpeta / "campana.json").write_text(
            json.dumps(self.estado, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

    def ejecutar(self, nombre: str, args: list[str], tope_min: int) -> bool:
        inicio = time.monotonic()
        print(f"\n== {time.strftime('%H:%M:%S')} {nombre}", flush=True)
        try:
            proc = subprocess.run(  # noqa: S603 (argumentos fijos, sin shell)
                [sys.executable, "-m", *args], timeout=tope_min * 60, check=False
            )
            resultado = "ok" if proc.returncode == 0 else f"código {proc.returncode}"
        except subprocess.TimeoutExpired:
            resultado = f"cortado a los {tope_min} min"
        minutos = round((time.monotonic() - inicio) / 60, 1)
        self.estado["pasos"].append({"paso": nombre, "resultado": resultado, "min": minutos})
        self.guardar()
        print(f"== {nombre}: {resultado} ({minutos} min)", flush=True)
        return resultado == "ok"


def cobertura() -> dict[str, dict[str, list[int]]]:
    from rag_rgpd.db import conectar

    with conectar() as conn:
        filas = conn.execute(
            """
            SELECT m.modelo, t.estrategia, count(e.trozo_id), count(*)
            FROM trozos t
            CROSS JOIN (SELECT DISTINCT modelo FROM embeddings) m
            LEFT JOIN embeddings e ON e.trozo_id = t.id AND e.modelo = m.modelo
            GROUP BY 1, 2 ORDER BY 1, 2
            """
        ).fetchall()
    salida: dict[str, dict[str, list[int]]] = {}
    for modelo, estrategia, con, total in filas:
        salida.setdefault(modelo, {})[estrategia] = [con, total]
    return salida


def _resumenes(carpeta: Path) -> list[dict]:
    return [
        json.loads(r.read_text(encoding="utf-8")) for r in sorted(carpeta.glob("resumen-*.json"))
    ]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m rag_rgpd.campana")
    p.add_argument("--sin-indexar", action="store_true")
    p.add_argument("--max-textos", type=int, default=MAX_TEXTOS)
    a = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    from rag_rgpd.config import cargar_env

    cargar_env()
    carpeta = DIR / date.today().isoformat()
    c = Campana(carpeta)

    # 1. Índice
    if not a.sin_indexar:
        for modelo in EMBEDDINGS:
            c.ejecutar(
                f"indexar {modelo}",
                [
                    "rag_rgpd.indexar",
                    "--modelo",
                    modelo,
                    "--estrategias",
                    *ESTRATEGIAS,
                    "--max-textos",
                    str(a.max_textos),
                    "--intervalo",
                    "20",
                ],
                60,
            )
        c.ejecutar(
            "derivar @768",
            ["rag_rgpd.indexar", "--modelo", EMBEDDINGS[1], "--truncar-a", "768"],
            10,
        )

    # 2. Cobertura
    cob = cobertura()
    c.estado["cobertura"] = cob
    c.guardar()
    completas = {
        modelo: [e for e in ESTRATEGIAS if e in por_est and por_est[e][0] == por_est[e][1]]
        for modelo, por_est in cob.items()
    }
    print(json.dumps(completas, ensure_ascii=False), flush=True)

    # 3. Recuperación
    for emb in (*EMBEDDINGS, DERIVADO):
        hecha = lambda e, emb=emb: (  # noqa: E731
            carpeta / f"resumen-{nombre_config(n='rec', e=emb, s=e, m='hibrido', k='k12')}.json"
        ).is_file()
        estrategias = [e for e in completas.get(emb, []) if not hecha(e)]
        if not estrategias:
            continue
        c.ejecutar(
            f"recuperación {emb}",
            [
                "rag_rgpd.evaluar",
                "recuperacion",
                "--embeddings",
                emb,
                "--estrategias",
                *estrategias,
                "--modos",
                "vector",
                "hibrido",
                "-k",
                "4",
                "8",
                "12",
            ],
            30,
        )

    # 4. Respuestas
    mejor = elegir(_resumenes(carpeta))
    if mejor is None:
        c.estado["error"] = "Sin recuperación híbrida con la que elegir configuración."
        c.guardar()
        return 1
    c.estado["mejor_recuperacion"] = {"embeddings": mejor[0], "estrategia": mejor[1]}
    configs = configuraciones_respuesta(mejor, completas.get(mejor[0], []))
    for cfg in configs:
        nombre = nombre_respuesta(cfg)
        if (carpeta / f"{nombre}.jsonl").is_file():
            continue
        tope = 40 if cfg["generador"] == GENERADOR else 90  # NIM tiene colas variables
        c.ejecutar(
            nombre,
            [
                "rag_rgpd.evaluar",
                "respuesta",
                "--generador",
                cfg["generador"],
                "--embeddings",
                cfg["embeddings"],
                "--estrategias",
                cfg["estrategia"],
                "--modos",
                "hibrido",
                "-k",
                str(K_RESPUESTA),
            ],
            tope,
        )

    # 5. Juez
    for resp in sorted(carpeta.glob("resp_*.jsonl")):
        if resp.with_name(resp.name.replace("resp_", "juez_", 1)).is_file():
            continue
        c.ejecutar(f"juez {resp.stem}", ["rag_rgpd.juez", "juzgar", str(resp)], 90)

    # 6. Informe con todas las fechas
    anteriores = sorted(
        x.name for x in DIR.glob("????-??-??") if x.is_dir() and x.name != carpeta.name
    )
    c.ejecutar("informe", ["rag_rgpd.informe", carpeta.name, "--con", *anteriores], 5)
    fallidos = [x for x in c.estado["pasos"] if x["resultado"] != "ok"]
    print(f"\nPasos con fallo: {len(fallidos)}", flush=True)
    return 1 if fallidos else 0


if __name__ == "__main__":
    sys.exit(main())
