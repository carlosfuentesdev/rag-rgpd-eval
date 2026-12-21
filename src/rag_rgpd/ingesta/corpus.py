"""Corpus procesado y versionado en ``data/corpus/`` (ADR-003).

- ``unidades.jsonl``: una unidad por línea, en orden, con sus apartados.
- ``fuentes.json``: de dónde sale cada documento, versión, sha256 del
  fichero descargado, fecha de corte y atribución.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from rag_rgpd.ingesta import fuentes, lopdgdd, rgpd
from rag_rgpd.ingesta.modelo import Unidad

RAIZ = Path(__file__).resolve().parents[3]
DIR_RAW = RAIZ / "data" / "raw"
DIR_CORPUS = RAIZ / "data" / "corpus"
CORRECCIONES = RAIZ / "data" / "correcciones_rgpd.json"

ATRIBUCION = {
    "RGPD": (
        "© Unión Europea, https://eur-lex.europa.eu. Reutilización autorizada según la "
        "Decisión 2011/833/UE. Solo es auténtica la versión publicada en el Diario Oficial."
    ),
    "LOPDGDD": (
        "Fuente de los datos: Agencia Estatal Boletín Oficial del Estado (https://www.boe.es). "
        "Texto consolidado de carácter informativo, sin valor jurídico."
    ),
}


class ErrorIntegridad(RuntimeError):
    pass


def analizar_rgpd(xhtml_b: bytes, cons_b: bytes) -> list[Unidad]:
    """RGPD corregido, con la integridad y el cotejo comprobados."""
    xhtml = xhtml_b.decode("utf-8")
    unidades = rgpd.analizar(xhtml)
    if fallos := rgpd.comprobar_integridad(xhtml, unidades):
        raise ErrorIntegridad(f"Texto que no cuadra con la fuente: {fallos}")
    # Correcciones de errores del RGPD, cotejadas con la versión consolidada.
    correcciones = json.loads(CORRECCIONES.read_text(encoding="utf-8"))
    rgpd.aplicar_correcciones(unidades, correcciones)
    discrepancias = rgpd.cotejar_consolidado(
        cons_b.decode("utf-8"), unidades, correcciones.get("diferencias_conocidas")
    )
    if discrepancias:
        raise ErrorIntegridad(f"Artículos que no cuadran con la consolidada: {discrepancias}")
    return unidades


def analizar_lopdgdd(xml_b: bytes, corte: date) -> list[Unidad]:
    """LOPDGDD vigente en la fecha de corte, con la integridad comprobada."""
    unidades = lopdgdd.analizar(xml_b, corte)
    if fallos := lopdgdd.comprobar_integridad(xml_b, unidades, corte):
        raise ErrorIntegridad(f"Texto que no cuadra con la fuente: {fallos}")
    return unidades


def procesar(dir_raw: Path = DIR_RAW, corte: date | None = None) -> tuple[list[Unidad], dict]:
    """Analiza los ficheros descargados y comprueba que no se pierde texto."""
    descarga = json.loads((dir_raw / "descarga.json").read_text(encoding="utf-8"))
    corte = corte or date.fromisoformat(descarga["descargado_en"][:10])

    xhtml_b = (dir_raw / descarga["RGPD"]["fichero"]).read_bytes()
    cons_b = (dir_raw / descarga["RGPD_CONSOLIDADO"]["fichero"]).read_bytes()
    xml_b = (dir_raw / descarga["LOPDGDD"]["fichero"]).read_bytes()
    for doc, datos in (("RGPD", xhtml_b), ("RGPD_CONSOLIDADO", cons_b), ("LOPDGDD", xml_b)):
        if fuentes.sha256(datos) != descarga[doc]["sha256"]:
            raise ErrorIntegridad(f"{doc}: el fichero no coincide con el sha256 de la descarga")

    u_rgpd = analizar_rgpd(xhtml_b, cons_b)
    u_lopd = analizar_lopdgdd(xml_b, corte)
    correcciones = json.loads(CORRECCIONES.read_text(encoding="utf-8"))
    refs = " y del ".join(d["referencia"].split(",")[0] for d in correcciones["diarios"].values())

    version_rgpd = rgpd.version(xhtml_b.decode("utf-8"))
    ultima = lopdgdd.ultima_modificacion(xml_b, corte)
    meta = {
        "fecha_corte": corte.isoformat(),
        "descargado_en": descarga["descargado_en"],
        "documentos": {
            "RGPD": {
                "titulo": fuentes.FUENTES["RGPD"]["titulo"],
                "fuente_url": fuentes.FUENTES["RGPD"]["url_publica"],
                "descarga_url": descarga["RGPD"]["url_final"],
                "version_fuente": f"{version_rgpd}, con las correcciones de errores del {refs}",
                "sustituciones_por_correccion": len(correcciones["correcciones"]),
                "cotejo_url": descarga["RGPD_CONSOLIDADO"]["url_final"],
                "cotejo_sha256": descarga["RGPD_CONSOLIDADO"]["sha256"],
                "sha256": descarga["RGPD"]["sha256"],
                "atribucion": ATRIBUCION["RGPD"],
            },
            "LOPDGDD": {
                "titulo": fuentes.FUENTES["LOPDGDD"]["titulo"],
                "fuente_url": fuentes.FUENTES["LOPDGDD"]["url_publica"],
                "descarga_url": descarga["LOPDGDD"]["url_final"],
                "version_fuente": (
                    "Texto consolidado, última modificación publicada el "
                    f"{ultima[6:8]}/{ultima[4:6]}/{ultima[:4]}"
                ),
                "sha256": descarga["LOPDGDD"]["sha256"],
                "atribucion": ATRIBUCION["LOPDGDD"],
            },
        },
    }
    return u_rgpd + u_lopd, meta


def escribir(unidades: list[Unidad], meta: dict, destino: Path = DIR_CORPUS) -> None:
    destino.mkdir(parents=True, exist_ok=True)
    with (destino / "unidades.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for u in unidades:
            # Sin el campo "texto": es la unión de los apartados y se recalcula al leer.
            d = u.a_dict()
            del d["texto"]
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (destino / "fuentes.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n"
    )


def leer(origen: Path = DIR_CORPUS) -> tuple[list[Unidad], dict]:
    with (origen / "unidades.jsonl").open(encoding="utf-8") as f:
        unidades = [Unidad.de_dict(json.loads(linea)) for linea in f if linea.strip()]
    meta = json.loads((origen / "fuentes.json").read_text(encoding="utf-8"))
    return unidades, meta
