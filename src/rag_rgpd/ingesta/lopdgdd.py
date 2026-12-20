"""Análisis de la LOPDGDD desde la API de legislación consolidada del BOE.

``GET https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/BOE-A-2018-16673/texto``
con ``Accept: application/xml`` devuelve el texto consolidado en bloques:

- ``bloque[tipo=encabezado]``: título, capítulo o sección.
- ``bloque[tipo=precepto]``: artículo o disposición, con una ``version`` por
  cada redacción. Se usa la más reciente cuya ``fecha_vigencia`` no sea
  posterior a la fecha de corte.
- ``p.nota_pie``: notas del BOE sobre la modificación; se guardan aparte,
  no dentro del texto.

El preámbulo y la firma no son parte dispositiva y no se incluyen.
"""

from __future__ import annotations

import re
from datetime import date
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring as xml_seguro

from rag_rgpd.ingesta.modelo import Apartado, Unidad, limpiar

DOC = "LOPDGDD"
ID_BOE = "BOE-A-2018-16673"
URL_BASE = f"https://www.boe.es/buscar/act.php?id={ID_BOE}"
_TIPOS_DISP = {"da": "adicional", "dt": "transitoria", "dd": "derogatoria", "df": "final"}
_CLASES_CABECERA = {"titulo_num", "titulo_tit", "capitulo_num", "capitulo_tit", "seccion"}
_APARTADO = re.compile(r"^(\d+)\. ")
_RUTA_DISP = {
    "adicional": "Disposiciones adicionales",
    "transitoria": "Disposiciones transitorias",
    "derogatoria": "Disposición derogatoria",
    "final": "Disposiciones finales",
}


def _texto(p: ET.Element) -> str:
    return limpiar("".join(p.itertext()))


def version_vigente(bloque: ET.Element, corte: date) -> ET.Element | None:
    """Redacción más reciente en vigor en ``corte``; None si aún no existía."""
    limite = corte.strftime("%Y%m%d")
    versiones = [v for v in bloque.findall("version") if v.get("fecha_vigencia", "") <= limite]
    if not versiones:
        return None
    return max(versiones, key=lambda v: v.get("fecha_vigencia", ""))


def _numero_y_tipo(bloque: ET.Element, cabecera: str) -> tuple[str, str]:
    ident = bloque.get("id") or ""
    if cabecera.startswith("Artículo"):
        m = re.match(r"Artículo (\d+(?: bis| ter)?)\.", cabecera)
        if not m:
            raise ValueError(f"{ident}: cabecera de artículo inesperada: {cabecera!r}")
        return "articulo", m.group(1)
    m = re.fullmatch(r"(da|dt|dd|df)(?:-(\d+))?", ident)
    if not m:
        raise ValueError(f"{ident}: identificador de disposición inesperado")
    clase = _TIPOS_DISP[m.group(1)]
    if clase == "derogatoria":
        return "disposicion", "derogatoria-unica"
    return "disposicion", f"{clase}-{m.group(2) or 1}"


def _titulo(cabecera: str) -> str | None:
    """'Artículo 7. Consentimiento de los menores de edad.' -> 'Consentimiento ...'."""
    m = re.match(r"(?:Artículo \S+(?: bis| ter)?|Disposición \S+ \S+(?: \S+)?)\. (.+)$", cabecera)
    if not m:
        return None
    return m.group(1).rstrip(".")


def _apartados(parrafos: list[ET.Element]) -> list[Apartado]:
    """Agrupa los párrafos en apartados '1.', '2.', ... consecutivos.

    Un número que no es el siguiente esperado (p. ej. dentro de un texto que
    una disposición final inserta en otra ley) no abre apartado nuevo.
    """
    apartados: list[Apartado] = []
    actual = Apartado(None, [])
    siguiente = 1
    for p in parrafos:
        t = _texto(p)
        if not t:
            continue
        m = _APARTADO.match(t)
        if m and int(m.group(1)) == siguiente and p.get("class") in ("parrafo", "parrafo_2"):
            if actual.lineas:
                apartados.append(actual)
            actual = Apartado(m.group(1), [])
            siguiente += 1
        actual.lineas.append(t)
    if actual.lineas:
        apartados.append(actual)
    return apartados


def analizar(xml: str | bytes, corte: date | None = None) -> list[Unidad]:
    corte = corte or date.today()
    raiz = xml_seguro(xml)
    unidades: list[Unidad] = []
    titulo = capitulo = seccion = None
    orden = 0
    for bloque in raiz.iter("bloque"):
        tipo_bloque = bloque.get("tipo")
        if tipo_bloque == "encabezado":
            v = version_vigente(bloque, corte)
            if v is None:
                continue
            textos = {p.get("class"): _texto(p) for p in v.iter("p")}
            if "titulo_num" in textos:
                titulo = f"{textos['titulo_num']} ({textos.get('titulo_tit', '')})"
                capitulo = seccion = None
            if "capitulo_num" in textos:
                capitulo = f"{textos['capitulo_num']} ({textos.get('capitulo_tit', '')})"
                seccion = None
            if "seccion" in textos:
                seccion = textos["seccion"]
            continue
        if tipo_bloque != "precepto":
            continue

        v = version_vigente(bloque, corte)
        if v is None:
            continue  # precepto añadido después de la fecha de corte
        parrafos = list(v.iter("p"))
        if not parrafos or parrafos[0].get("class") != "articulo":
            raise ValueError(f"{bloque.get('id')}: falta la cabecera del precepto")
        cabecera = _texto(parrafos[0])
        tipo, numero = _numero_y_tipo(bloque, cabecera)
        notas = [_texto(p) for p in parrafos if p.get("class") == "nota_pie"]
        cuerpo = [p for p in parrafos[1:] if p.get("class") != "nota_pie"]
        if tipo == "articulo":
            ruta = " > ".join(x for x in (titulo, capitulo, seccion) if x) or None
            uid = f"{DOC}:art:{numero.replace(' ', '-')}"
        else:
            ruta = _RUTA_DISP[numero.split("-")[0]]
            uid = f"{DOC}:disp:{numero}"
        orden += 1
        unidades.append(
            Unidad(
                id=uid,
                documento_id=DOC,
                tipo=tipo,
                numero=numero,
                titulo=_titulo(cabecera),
                ruta=ruta,
                url=f"{URL_BASE}#{bloque.get('id')}",
                orden=orden,
                apartados=_apartados(cuerpo),
                notas=notas,
                vigencia=v.get("fecha_vigencia"),
            )
        )
    return unidades


def ultima_modificacion(xml: str | bytes, corte: date | None = None) -> str:
    """Fecha de publicación (AAAAMMDD) de la redacción vigente más reciente."""
    corte = corte or date.today()
    raiz = xml_seguro(xml)
    fechas = []
    for b in raiz.iter("bloque"):
        v = version_vigente(b, corte) if b.get("tipo") in ("precepto", "encabezado") else None
        if v is not None:
            fechas.append(v.get("fecha_publicacion", ""))
    return max(fechas)


def comprobar_integridad(xml: str | bytes, unidades: list[Unidad], corte: date) -> list[str]:
    """Compara, sin espacios, cada precepto con su versión vigente en la fuente."""
    raiz = xml_seguro(xml)
    textos: list[str] = []
    for bloque in raiz.iter("bloque"):
        if bloque.get("tipo") != "precepto":
            continue
        v = version_vigente(bloque, corte)
        if v is None:
            continue
        ps = list(v.iter("p"))[1:]
        textos.append("".join("".join(p.itertext()) for p in ps if p.get("class") != "nota_pie"))
    fallos = []
    if len(textos) != len(unidades):
        fallos.append(f"preceptos: fuente {len(textos)}, analizados {len(unidades)}")
    for fuente, unidad in zip(textos, unidades, strict=False):
        if re.sub(r"\s+", "", fuente) != re.sub(r"\s+", "", unidad.texto):
            fallos.append(unidad.id)
    return fallos
