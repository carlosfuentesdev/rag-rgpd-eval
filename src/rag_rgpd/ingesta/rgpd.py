"""Análisis del RGPD en el XHTML oficial del Diario Oficial (Cellar).

El fichero es el de la publicación en el DO L 119 de 4.5.2016, que la
Oficina de Publicaciones sirve en ``publications.europa.eu/resource/celex/``.
Estructura que se usa:

- ``div.eli-subdivision#rct_N``: considerando N.
- ``div.eli-subdivision#art_N``: artículo N, con ``p.oj-sti-art`` como epígrafe
  y ``div#NNN.MMM`` como apartado MMM.
- ``p.oj-ti-section-1`` / ``p.oj-ti-section-2``: capítulo o sección y su nombre.

Lo único que se altera del texto: espacios normalizados y llamadas a notas
al pie (``span.oj-note-tag``) eliminadas. Las listas en tabla se aplanan como
``a) texto``.
"""

from __future__ import annotations

import re
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring as xml_seguro

from rag_rgpd.ingesta.modelo import Apartado, Unidad, limpiar

DOC = "RGPD"
URL_BASE = "https://eur-lex.europa.eu/legal-content/ES/TXT/HTML/?uri=CELEX:32016R0679"
_ID_APARTADO = re.compile(r"^\d{3}\.(\d{3})$")
_PUNTO = re.compile(r"^(\d+)\) ")


def _local(el: ET.Element) -> str:
    return el.tag.rsplit("}", 1)[-1]


def _clases(el: ET.Element) -> set[str]:
    return set((el.get("class") or "").split())


def _texto_plano(el: ET.Element) -> str:
    partes: list[str] = []

    def recorrer(e: ET.Element) -> None:
        if "oj-note-tag" in _clases(e) or (
            _local(e) == "a" and any("oj-note-tag" in _clases(d) for d in e.iter())
        ):
            # Se omite la llamada a la nota, "(1)", y el espacio que la precede;
            # su tail (p. ej. el punto final) se añade fuera.
            if partes:
                partes[-1] = partes[-1].rstrip()
            return
        if e.text:
            partes.append(e.text)
        for hijo in e:
            recorrer(hijo)
            if hijo.tail:
                partes.append(hijo.tail)

    recorrer(el)
    return limpiar("".join(partes))


def _filas(tabla: ET.Element) -> list[ET.Element]:
    filas = []
    for hijo in tabla:
        if _local(hijo) == "tr":
            filas.append(hijo)
        elif _local(hijo) == "tbody":
            filas.extend(h for h in hijo if _local(h) == "tr")
    return filas


def _lineas_fila(fila: ET.Element) -> tuple[str, list[str]]:
    celdas = [c for c in fila if _local(c) == "td"]
    etiqueta = _texto_plano(celdas[0]) if celdas else ""
    resto: list[str] = []
    for celda in celdas[1:]:
        resto.extend(_lineas(celda))
    if not resto:
        return etiqueta, [etiqueta] if etiqueta else []
    return etiqueta, [f"{etiqueta} {resto[0]}".strip(), *resto[1:]]


def _lineas(el: ET.Element) -> list[str]:
    salida: list[str] = []
    for hijo in el:
        tag, clases = _local(hijo), _clases(hijo)
        if tag == "p":
            if clases & {"oj-ti-art", "oj-sti-art", "oj-note"}:
                continue
            t = _texto_plano(hijo)
            if t:
                salida.append(t)
        elif tag == "table":
            for fila in _filas(hijo):
                salida.extend(_lineas_fila(fila)[1])
        elif tag == "div":
            if "eli-title" in clases:
                continue
            salida.extend(_lineas(hijo))
    return salida


def _apartados_articulo(art: ET.Element) -> list[Apartado]:
    hijos = [h for h in art if not (_clases(h) & {"oj-ti-art", "eli-title"})]
    numerados = [h for h in hijos if _ID_APARTADO.match(h.get("id") or "")]
    if numerados:
        apartados: list[Apartado] = []
        for h in hijos:
            m = _ID_APARTADO.match(h.get("id") or "")
            lineas = _lineas(h) if _local(h) == "div" else _lineas(_envolver(h))
            if not lineas:
                continue
            if m:
                apartados.append(Apartado(str(int(m.group(1))), lineas))
            else:
                apartados.append(Apartado(None, lineas))
        return apartados

    # Sin apartados numerados: cada punto "N)" de primer nivel (p. ej. las 26
    # definiciones del artículo 4) abre un apartado; las letras y el texto
    # que siguen se quedan en él, y lo anterior al primer punto va aparte.
    apartados = []
    actual = Apartado(None, [])
    for linea in _lineas(_envolver_todos(hijos)):
        m = _PUNTO.match(linea)
        if m:
            if actual.lineas:
                apartados.append(actual)
            actual = Apartado(m.group(1), [])
        actual.lineas.append(linea)
    if actual.lineas:
        apartados.append(actual)
    return apartados


def _envolver_todos(elementos: list[ET.Element]) -> ET.Element:
    caja = ET.Element("div")
    caja.extend(elementos)
    return caja


def _envolver(el: ET.Element) -> ET.Element:
    caja = ET.Element("div")
    caja.append(el)
    return caja


def _ruta(capitulo: str | None, seccion: str | None) -> str | None:
    partes = [p for p in (capitulo, seccion) if p]
    return " > ".join(partes) or None


def analizar(xhtml: str) -> list[Unidad]:
    xhtml = re.sub(r"<!DOCTYPE[^>]*>", "", xhtml, count=1)
    raiz = xml_seguro(xhtml)
    unidades: list[Unidad] = []
    capitulo: str | None = None
    seccion: str | None = None
    cabecera: str | None = None  # texto del último p.oj-ti-section-1
    orden = 0

    for el in raiz.iter():
        clases = _clases(el)
        if _local(el) == "p" and "oj-ti-section-1" in clases:
            cabecera = _texto_plano(el)
            continue
        if _local(el) == "p" and "oj-ti-section-2" in clases and cabecera:
            nombre = f"{cabecera} ({_texto_plano(el)})"
            if cabecera.upper().startswith("CAP"):
                capitulo, seccion = nombre, None
            else:
                seccion = nombre
            cabecera = None
            continue
        if "eli-subdivision" not in clases:
            continue
        ident = el.get("id") or ""
        if ident.startswith("rct_"):
            orden += 1
            n = ident.removeprefix("rct_")
            unidades.append(
                Unidad(
                    id=f"{DOC}:cons:{n}",
                    documento_id=DOC,
                    tipo="considerando",
                    numero=n,
                    titulo=None,
                    ruta="Considerandos",
                    url=f"{URL_BASE}#{ident}",
                    orden=orden,
                    apartados=[Apartado(None, _lineas(el))],
                )
            )
        elif re.fullmatch(r"art_\d+", ident):
            orden += 1
            n = ident.removeprefix("art_")
            titulo_el = next(
                (p for p in el.iter() if "oj-sti-art" in _clases(p)),
                None,
            )
            unidades.append(
                Unidad(
                    id=f"{DOC}:art:{n}",
                    documento_id=DOC,
                    tipo="articulo",
                    numero=n,
                    titulo=_texto_plano(titulo_el) if titulo_el is not None else None,
                    ruta=_ruta(capitulo, seccion),
                    url=f"{URL_BASE}#{ident}",
                    orden=orden,
                    apartados=_apartados_articulo(el),
                )
            )
    return unidades


def version(xhtml: str) -> str:
    """Referencia de publicación tomada de la cabecera, p. ej. 'DO L 119/1 de 4.5.2016'."""
    oj = re.search(r'class="oj-hd-oj">([^<]+)<', xhtml)
    fecha = re.search(r'class="oj-hd-date">([^<]+)<', xhtml)
    if not (oj and fecha):
        raise ValueError("No se encuentra la cabecera del Diario Oficial")
    return f"DO {limpiar(oj.group(1))} de {limpiar(fecha.group(1))}"


def comprobar_integridad(xhtml: str, unidades: list[Unidad]) -> list[str]:
    """Compara, sin espacios, el texto de cada unidad con el de la fuente.

    Devuelve los identificadores que no coinciden (vacía si todo cuadra). El
    texto de la fuente se toma entero, salvo número y epígrafe del artículo y
    llamadas a notas, así que detecta párrafos perdidos o duplicados.
    """
    raiz = xml_seguro(re.sub(r"<!DOCTYPE[^>]*>", "", xhtml, count=1))
    por_id = {u.id: u for u in unidades}
    vistos: set[str] = set()
    fallos: list[str] = []
    for el in raiz.iter():
        m = re.fullmatch(r"(art|rct)_(\d+)", el.get("id") or "")
        if not m or "eli-subdivision" not in _clases(el):
            continue
        partes: list[str] = []

        def recorrer(e: ET.Element, partes: list[str] = partes) -> None:
            if _clases(e) & {"oj-ti-art", "oj-sti-art"}:
                return
            if _local(e) == "a" and any("oj-note-tag" in _clases(d) for d in e.iter()):
                return
            if e.text:
                partes.append(e.text)
            for hijo in e:
                recorrer(hijo)
                if hijo.tail:
                    partes.append(hijo.tail)

        recorrer(el)
        uid = f"{DOC}:{'art' if m.group(1) == 'art' else 'cons'}:{m.group(2)}"
        vistos.add(uid)
        unidad = por_id.get(uid)
        if unidad is None or _sin_espacios("".join(partes)) != _sin_espacios(unidad.texto):
            fallos.append(uid)
    fallos.extend(sorted(set(por_id) - vistos))
    return fallos


def _sin_espacios(texto: str) -> str:
    return re.sub(r"\s+", "", texto)


class ErrorCorreccion(ValueError):
    pass


def aplicar_correcciones(unidades: list[Unidad], datos: dict) -> list[Unidad]:
    """Aplica las correcciones de errores publicadas en el Diario Oficial.

    Cada corrección sustituye un fragmento exacto que debe aparecer una sola
    vez en su unidad y dentro de una misma línea. A la unidad corregida se le
    añade una nota con la referencia de la corrección.
    """
    por_id = {u.id: u for u in unidades}
    notas: dict[str, set[str]] = {}
    for c in datos["correcciones"]:
        u = por_id.get(c["unidad"])
        if u is None:
            raise ErrorCorreccion(f"{c['id']}: no existe la unidad {c['unidad']}")
        if u.texto.count(c["antes"]) != 1:
            raise ErrorCorreccion(
                f"{c['id']}: el fragmento aparece {u.texto.count(c['antes'])} veces en {u.id}"
            )
        hecho = False
        for ap in u.apartados:
            for i, linea in enumerate(ap.lineas):
                if c["antes"] in linea:
                    ap.lineas[i] = linea.replace(c["antes"], c["despues"])
                    hecho = True
        if not hecho:
            raise ErrorCorreccion(f"{c['id']}: el fragmento cruza dos líneas en {u.id}")
        notas.setdefault(u.id, set()).add(c["id"].split("-")[0])
    for uid, diarios in notas.items():
        for d in sorted(diarios):
            ref = datos["diarios"][d]["referencia"]
            por_id[uid].notas.append(f"Texto corregido según la corrección de errores del {ref}.")
    return unidades


_MARCA_CONSOLIDADA = re.compile(r"[►▼◄](?:[A-Z]\d*)?")


_NOTA_EN_LINEA = re.compile(r"\(\s*\d+\s*\)")


def cotejar_consolidado(
    xhtml_consolidado: str, unidades: list[Unidad], diferencias: list[dict] | None = None
) -> list[str]:
    """Compara, sin espacios, cada artículo con la versión consolidada.

    La consolidada (02016R0679-20160504) incorpora las correcciones de errores
    pero no trae considerandos; sirve para comprobar que las correcciones
    transcritas a mano dejan cada artículo igual que la Oficina de
    Publicaciones. ``diferencias`` recoge erratas del original que la
    consolidada arregla sin corrección oficial (se mantiene el original).
    Devuelve los artículos que no coinciden.
    """
    raiz = xml_seguro(re.sub(r"<!DOCTYPE[^>]*>", "", xhtml_consolidado, count=1))
    por_id = {u.id: u for u in unidades if u.tipo == "articulo"}
    vistos: set[str] = set()
    fallos: list[str] = []
    for el in raiz.iter():
        m = re.fullmatch(r"art_(\d+)", el.get("id") or "")
        if not m:
            continue
        partes: list[str] = []

        def recorrer(e: ET.Element, partes: list[str] = partes) -> None:
            if _clases(e) & {"title-article-norm", "stitle-article-norm", "modref", "footnote"}:
                return
            if _local(e) == "a" and e.get("title", "").startswith("32016R0679"):
                return  # marcas ▼C1/►C2 enlazadas
            if e.text:
                partes.append(e.text)
            for hijo in e:
                recorrer(hijo)
                if hijo.tail:
                    partes.append(hijo.tail)

        recorrer(el)
        uid = f"{DOC}:art:{m.group(1)}"
        vistos.add(uid)
        # Llamadas a notas en línea, "( 1 )": ningún artículo del texto
        # original contiene un número entre paréntesis, así que no hay ambigüedad.
        texto = _NOTA_EN_LINEA.sub("", _MARCA_CONSOLIDADA.sub("", "".join(partes)))
        texto = _sin_espacios(texto)
        for d in diferencias or []:
            if d["unidad"] == uid:
                texto = texto.replace(_sin_espacios(d["consolidada"]), _sin_espacios(d["original"]))
        if uid not in por_id or _sin_espacios(texto) != _sin_espacios(por_id[uid].texto):
            fallos.append(uid)
    fallos.extend(sorted(set(por_id) - vistos))
    return fallos
