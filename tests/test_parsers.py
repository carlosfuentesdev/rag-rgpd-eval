"""Parsers sobre ficheros mínimos que imitan la estructura de cada fuente."""

from datetime import date
from pathlib import Path

from rag_rgpd.ingesta import lopdgdd, rgpd

FIX = Path(__file__).parent / "fixtures"


def _rgpd():
    xhtml = (FIX / "rgpd_mini.xhtml").read_text(encoding="utf-8")
    return xhtml, {u.id: u for u in rgpd.analizar(xhtml)}


def test_rgpd_unidades_y_metadatos():
    xhtml, u = _rgpd()
    assert list(u) == ["RGPD:cons:1", "RGPD:art:1", "RGPD:art:2"]
    assert rgpd.version(xhtml) == "DO L 119/1 de 4.5.2016"
    art2 = u["RGPD:art:2"]
    assert art2.titulo == "Licitud"
    assert art2.ruta == "CAPÍTULO I (Disposiciones generales) > Sección 2 (Derechos)"
    assert art2.url.endswith("CELEX:32016R0679#art_2")
    assert [a.orden for a in u.values()] == [1, 2, 3]


def test_rgpd_quita_llamadas_a_notas():
    _, u = _rgpd()
    assert u["RGPD:cons:1"].texto == "(1) Primer considerando, con nota en medio."


def test_rgpd_apartados_por_div_y_listas_aplanadas():
    _, u = _rgpd()
    art2 = u["RGPD:art:2"]
    assert [a.etiqueta for a in art2.apartados] == ["1", "2"]
    assert art2.apartados[0].lineas == [
        "1. El tratamiento solo será lícito si:",
        "a) hay consentimiento;",
        "Párrafo final del apartado 1.",
    ]


def test_rgpd_puntos_numerados_sin_div_son_apartados():
    _, u = _rgpd()
    art1 = u["RGPD:art:1"]
    assert [a.etiqueta for a in art1.apartados] == [None, "1", "2"]
    # Las letras se quedan dentro del punto 2.
    assert art1.apartados[2].lineas == [
        "2) «sede»:",
        "a) la del responsable;",
        "b) la del encargado;",
    ]


def test_rgpd_integridad_detecta_texto_perdido():
    xhtml, u = _rgpd()
    unidades = list(u.values())
    assert rgpd.comprobar_integridad(xhtml, unidades) == []
    unidades[2].apartados.pop()  # se "pierde" el apartado 2
    assert rgpd.comprobar_integridad(xhtml, unidades) == ["RGPD:art:2"]


def _lopd(corte=date(2026, 12, 19)):
    xml = (FIX / "lopdgdd_mini.xml").read_bytes()
    return xml, {u.id: u for u in lopdgdd.analizar(xml, corte)}


def test_lopdgdd_unidades_sin_preambulo_ni_firma():
    _, u = _lopd()
    assert list(u) == [
        "LOPDGDD:art:1",
        "LOPDGDD:art:1-bis",
        "LOPDGDD:disp:adicional-1",
        "LOPDGDD:disp:derogatoria-unica",
    ]
    assert u["LOPDGDD:art:1"].ruta == "TÍTULO I (Disposiciones generales)"
    assert u["LOPDGDD:disp:adicional-1"].ruta == "Disposiciones adicionales"
    assert u["LOPDGDD:disp:adicional-1"].titulo == "Seguridad"
    assert u["LOPDGDD:art:1-bis"].url.endswith("BOE-A-2018-16673#a2")


def test_lopdgdd_elige_la_redaccion_vigente_en_la_fecha_de_corte():
    xml, u = _lopd()
    art1 = u["LOPDGDD:art:1"]
    assert art1.vigencia == "20230510"
    assert art1.notas == ["Se modifica por la Ley Y."]
    assert "Se modifica" not in art1.texto
    assert [a.etiqueta for a in art1.apartados] == ["1", "2"]
    assert art1.apartados[0].lineas == ["1. Redacción de 2023.", "Segundo párrafo del apartado 1."]
    assert lopdgdd.ultima_modificacion(xml, date(2026, 12, 19)) == "20230509"

    _, antes = _lopd(date(2020, 1, 1))
    assert antes["LOPDGDD:art:1"].texto == "1. Redacción original."
    assert "LOPDGDD:art:1-bis" not in antes  # aún no existía en esa fecha


def test_lopdgdd_numero_fuera_de_secuencia_no_abre_apartado():
    _, u = _lopd()
    art = u["LOPDGDD:art:1-bis"]
    assert [a.etiqueta for a in art.apartados] == [None]
    assert len(art.apartados[0].lineas) == 2


def test_lopdgdd_integridad():
    xml, u = _lopd()
    corte = date(2026, 12, 19)
    unidades = list(u.values())
    assert lopdgdd.comprobar_integridad(xml, unidades, corte) == []
    unidades[0].apartados[1].lineas.pop()
    assert lopdgdd.comprobar_integridad(xml, unidades, corte) == ["LOPDGDD:art:1"]


CORRECCIONES = {
    "diarios": {"C1": {"referencia": "DO L 127 de 23.5.2018, p. 3"}},
    "correcciones": [
        {
            "id": "C1-1",
            "unidad": "RGPD:art:2",
            "antes": "hay consentimiento;",
            "despues": "hay consentimiento explícito;",
        }
    ],
}


def test_rgpd_correcciones_y_cotejo_con_consolidada():
    _, u = _rgpd()
    unidades = list(u.values())
    cons = (FIX / "rgpd_consolidado_mini.xhtml").read_text(encoding="utf-8")
    assert rgpd.cotejar_consolidado(cons, unidades) == ["RGPD:art:2"]  # sin corregir
    rgpd.aplicar_correcciones(unidades, CORRECCIONES)
    assert u["RGPD:art:2"].apartados[0].lineas[1] == "a) hay consentimiento explícito;"
    assert u["RGPD:art:2"].notas == [
        "Texto corregido según la corrección de errores del DO L 127 de 23.5.2018, p. 3."
    ]
    assert rgpd.cotejar_consolidado(cons, unidades) == []


def test_rgpd_correccion_que_no_encaja_falla():
    import pytest

    _, u = _rgpd()
    malo = {
        "diarios": CORRECCIONES["diarios"],
        "correcciones": [{"id": "X", "unidad": "RGPD:art:2", "antes": "no está", "despues": "y"}],
    }
    with pytest.raises(rgpd.ErrorCorreccion, match="0 veces"):
        rgpd.aplicar_correcciones(list(u.values()), malo)
