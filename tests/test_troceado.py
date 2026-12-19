import re

import pytest

from rag_rgpd.ingesta import corpus
from rag_rgpd.ingesta.modelo import Apartado, Unidad
from rag_rgpd.ingesta.troceado import ESTRATEGIAS, cabecera, trocear, trocear_todo


@pytest.fixture(scope="module")
def unidades():
    return corpus.leer()[0]


def _unidad(apartados, tipo="articulo", numero="6", titulo="Licitud"):
    return Unidad(
        id=f"RGPD:art:{numero}",
        documento_id="RGPD",
        tipo=tipo,
        numero=numero,
        titulo=titulo,
        ruta=None,
        url="u",
        orden=1,
        apartados=apartados,
    )


def test_cabeceras():
    u = _unidad([Apartado("1", ["1. Texto."])])
    assert cabecera(u, "1") == "RGPD, artículo 6 (Licitud), apartado 1"
    d = Unidad(
        id="LOPDGDD:disp:adicional-1",
        documento_id="LOPDGDD",
        tipo="disposicion",
        numero="adicional-1",
        titulo="Seguridad",
        ruta=None,
        url="u",
        orden=1,
        apartados=[Apartado(None, ["x"])],
    )
    assert cabecera(d) == "LOPDGDD, disposición adicional 1 (Seguridad)"


def test_apartado_parte_por_lineas_sin_pasarse():
    lineas = ["1. Intro:"] + [f"{c}) " + "palabra " * 30 for c in "abcdef"]
    u = _unidad([Apartado("1", lineas), Apartado("2", ["2. Corto."])])
    trozos = trocear(u, "apartado-500")
    assert all(len(t.contenido) <= 500 for t in trozos)
    assert [t.apartado for t in trozos][-1] == "2"
    assert "\n".join(t.contenido for t in trozos) == u.texto
    assert [t.posicion for t in trozos] == list(range(len(trozos)))


def test_articulo_entero_si_cabe():
    u = _unidad([Apartado("1", ["1. A."]), Apartado("2", ["2. B."])])
    (t,) = trocear(u, "articulo-4000")
    assert t.contenido == u.texto
    assert t.texto == "RGPD, artículo 6 (Licitud)\n1. A.\n2. B."


def test_ventana_cubre_todo_el_texto():
    texto = " ".join(f"p{i}" for i in range(600))
    u = _unidad([Apartado(None, [texto])])
    trozos = trocear(u, "ventana-300-60")
    assert all(len(t.contenido) <= 300 for t in trozos)
    palabras = set()
    for t in trozos:
        palabras |= set(t.contenido.split())
    assert palabras == set(texto.split())


@pytest.mark.parametrize("estrategia", ESTRATEGIAS)
def test_corpus_real_sin_perder_texto(unidades, estrategia):
    trozos = trocear_todo(unidades, estrategia)
    ids = {u.id for u in unidades}
    assert {t.unidad_id for t in trozos} == ids  # toda unidad tiene trozos
    maximo = int(estrategia.split("-")[1])
    assert all(len(t.contenido) <= maximo for t in trozos)
    if not estrategia.startswith("ventana"):
        # Sin solape: concatenar los trozos devuelve la unidad. Solo cambian los
        # espacios donde se partió una línea de más de N caracteres.
        por_unidad: dict[str, list[str]] = {}
        for t in trozos:
            por_unidad.setdefault(t.unidad_id, []).append(t.contenido)
        for u in unidades:
            unido = re.sub(r"\s+", " ", "\n".join(por_unidad[u.id]))
            assert unido == re.sub(r"\s+", " ", u.texto), (estrategia, u.id)
