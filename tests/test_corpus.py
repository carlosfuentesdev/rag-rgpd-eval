"""Corpus versionado en data/corpus: completo y con los artículos clave íntegros.

Los textos esperados se copiaron del corpus tras comprobar, en el paso
``procesar``, que coincide carácter a carácter (salvo espacios) con las
fuentes oficiales descargadas el 2026-12-19.
"""

import json
import re

import pytest

from rag_rgpd.ingesta import corpus


@pytest.fixture(scope="module")
def datos():
    unidades, meta = corpus.leer()
    return {u.id: u for u in unidades}, meta


def _numeros(u, doc, tipo):
    return [x.numero for x in u.values() if x.documento_id == doc and x.tipo == tipo]


def test_rgpd_completo(datos):
    u, meta = datos
    assert _numeros(u, "RGPD", "articulo") == [str(n) for n in range(1, 100)]
    assert _numeros(u, "RGPD", "considerando") == [str(n) for n in range(1, 174)]
    assert meta["documentos"]["RGPD"]["version_fuente"] == (
        "DO L 119/1 de 4.5.2016, con las correcciones de errores del DO L 127 de 23.5.2018 "
        "y del DO L 74 de 4.3.2021"
    )


def test_lopdgdd_completa(datos):
    u, meta = datos
    arts = _numeros(u, "LOPDGDD", "articulo")
    assert arts == [str(n) for n in range(1, 54)] + ["53 bis"] + [str(n) for n in range(54, 98)]
    disp = _numeros(u, "LOPDGDD", "disposicion")
    assert sum(d.startswith("adicional-") for d in disp) == 23
    assert sum(d.startswith("transitoria-") for d in disp) == 6
    assert disp.count("derogatoria-unica") == 1
    assert sum(d.startswith("final-") for d in disp) == 16
    assert "27/12/2025" in meta["documentos"]["LOPDGDD"]["version_fuente"]


def test_ids_orden_y_enlaces(datos):
    u, _ = datos
    for doc in ("RGPD", "LOPDGDD"):
        ordenes = [x.orden for x in u.values() if x.documento_id == doc]
        assert ordenes == list(range(1, len(ordenes) + 1))
    for x in u.values():
        assert x.texto.strip(), x.id
        assert re.search(r"#(art_\d+|rct_\d+|[a-z]+(-\d+)?\d*)$", x.url), x.url
        assert "  " not in x.texto and "\u00a0" not in x.texto


def test_rgpd_art6_licitud(datos):
    art = datos[0]["RGPD:art:6"]
    assert art.titulo == "Licitud del tratamiento"
    assert [a.etiqueta for a in art.apartados] == ["1", "2", "3", "4"]
    ap1 = art.apartados[0].lineas
    assert ap1[0] == (
        "1. El tratamiento solo será lícito si se cumple al menos una de las siguientes "
        "condiciones:"
    )
    assert [linea[:3] for linea in ap1[1:7]] == ["a) ", "b) ", "c) ", "d) ", "e) ", "f) "]
    assert ap1[1] == (
        "a) el interesado dio su consentimiento para el tratamiento de sus datos personales "
        "para uno o varios fines específicos;"
    )
    assert ap1[7] == (
        "Lo dispuesto en la letra f) del párrafo primero no será de aplicación al tratamiento "
        "realizado por las autoridades públicas en el ejercicio de sus funciones."
    )


def test_rgpd_art4_definiciones(datos):
    art = datos[0]["RGPD:art:4"]
    assert [a.etiqueta for a in art.apartados] == [None] + [str(n) for n in range(1, 27)]
    assert art.apartados[11].texto == (
        "11) «consentimiento del interesado»: toda manifestación de voluntad libre, específica, "
        "informada e inequívoca por la que el interesado acepta, ya sea mediante una declaración "
        "o una clara acción afirmativa, el tratamiento de datos personales que le conciernen;"
    )


def test_rgpd_art9_y_art17_con_todas_sus_letras(datos):
    u, _ = datos
    letras9 = [linea[:3] for linea in u["RGPD:art:9"].apartados[1].lineas[1:]]
    assert letras9 == [f"{c}) " for c in "abcdefghij"]
    art17 = u["RGPD:art:17"]
    assert art17.titulo == "Derecho de supresión («el derecho al olvido»)"
    assert [a.etiqueta for a in art17.apartados] == ["1", "2", "3"]
    assert [linea[:3] for linea in art17.apartados[2].lineas[1:]] == [f"{c}) " for c in "abcde"]


def test_rgpd_plazos_y_multas(datos):
    u, _ = datos
    assert "a más tardar 72 horas después" in u["RGPD:art:33"].apartados[0].texto
    ap5 = u["RGPD:art:83"].apartados[4].lineas[0]
    assert "20 000 000 EUR como máximo" in ap5 and "4 % como máximo" in ap5
    assert u["RGPD:art:99"].texto == (
        "1. El presente Reglamento entrará en vigor a los veinte días de su publicación en el "
        "Diario Oficial de la Unión Europea.\n2. Será aplicable a partir del 25 de mayo de 2018."
    )


def test_lopdgdd_art7_menores(datos):
    art = datos[0]["LOPDGDD:art:7"]
    assert art.titulo == "Consentimiento de los menores de edad"
    assert art.texto == (
        "1. El tratamiento de los datos personales de un menor de edad únicamente podrá fundarse "
        "en su consentimiento cuando sea mayor de catorce años.\n"
        "Se exceptúan los supuestos en que la ley exija la asistencia de los titulares de la "
        "patria potestad o tutela para la celebración del acto o negocio jurídico en cuyo "
        "contexto se recaba el consentimiento para el tratamiento.\n"
        "2. El tratamiento de los datos de los menores de catorce años, fundado en el "
        "consentimiento, solo será lícito si consta el del titular de la patria potestad o "
        "tutela, con el alcance que determinen los titulares de la patria potestad o tutela."
    )


def test_lopdgdd_redacciones_modificadas(datos):
    u, _ = datos
    art23 = u["LOPDGDD:art:23"]
    assert art23.vigencia == "20251228"
    assert art23.notas == [
        "Se modifica el apartado 1 por la disposición final 4 de la Ley 10/2025, de 26 de "
        "diciembre. Ref. BOE-A-2025-26698#df-4"
    ]
    assert u["LOPDGDD:art:53-bis"].vigencia == "20230510"
    assert u["LOPDGDD:art:89"].titulo.startswith("Derecho a la intimidad frente al uso")
    assert u["LOPDGDD:disp:final-16"].texto == (
        "La presente ley orgánica entrará en vigor el día siguiente al de su publicación en el "
        "Boletín Oficial del Estado."
    )


def test_rgpd_correcciones_de_errores_aplicadas(datos):
    u, _ = datos
    corr = json.loads(corpus.CORRECCIONES.read_text(encoding="utf-8"))
    assert len(corr["correcciones"]) == 45
    for c in corr["correcciones"]:
        texto = u[c["unidad"]].texto
        assert texto.count(c["despues"]) == 1, c["id"]
        if c["antes"] not in c["despues"]:
            assert c["antes"] not in texto, c["id"]
    # Algunas de fondo, comprobadas a mano contra las correcciones publicadas.
    assert "datos personales de interesados que se encuentren en la Unión" in (
        u["RGPD:art:3"].apartados[1].texto
    )
    assert "en la medida en que así lo autorice el Derecho de la Unión o de los Estados" in (
        u["RGPD:art:9"].apartados[1].texto
    )
    assert "artículos 15 a 22, sin dilación indebida y, en cualquier caso," in (
        u["RGPD:art:12"].apartados[2].texto
    )
    assert u["RGPD:art:12"].notas == [
        "Texto corregido según la corrección de errores del DO L 74 de 4.3.2021, p. 35."
    ]
    assert len(u["RGPD:cons:71"].notas) == 2
    # Errata del original que ninguna corrección arregla: se mantiene.
    assert u["RGPD:art:45"].apartados[5].lineas[0].startswith("6 La Comisión entablará")


def test_sin_restos_de_llamadas_a_notas(datos):
    u, _ = datos
    for x in u.values():
        assert not re.search(r"\s[;.,:]", x.texto), x.id
        assert "()" not in x.texto, x.id
