import json

from rag_rgpd.demo_grabada import CONFIGURACIONES, EVALUACION, generar, generar_datos


def test_estan_todas_las_preguntas_con_sus_dos_respuestas():
    d = generar_datos()
    assert len(d["preguntas"]) == 53
    assert all(p["sin_rag"]["texto"] and p["con_rag"]["texto"] for p in d["preguntas"])


def test_el_resumen_coincide_con_el_del_informe():
    """La página no puede dar cifras distintas de las publicadas."""
    d = generar_datos()
    for clave, (fecha, nombre) in CONFIGURACIONES.items():
        oficial = json.loads(
            (EVALUACION / fecha / f"resumen-resp_{nombre}.json").read_text(encoding="utf-8")
        )
        r, n = d["resumen"][clave], d["resumen"][clave]["con_respuesta"]
        assert round(r["correctas"] / n, 4) == oficial["juicio"]["correcta"]
        assert round(r["alucinacion"] / n, 4) == oficial["juicio"]["alucinacion"]
        assert round(r["abstencion_indebida"] / n, 4) == oficial["resumen"]["abstencion_indebida"]
        assert r["citas"] == oficial["resumen"]["citas_total"]
        assert r["citas_inexistentes"] == oficial["resumen"]["citas_inexistentes"]


def test_solo_las_citas_no_validas_se_quedan_sin_enlace():
    d = generar_datos()
    for p in d["preguntas"]:
        for clave in CONFIGURACIONES:
            sin_url = {c for c in p[clave]["citas"] if c not in d["urls"]}
            assert sin_url == set(p[clave]["citas_inexistentes"])
    oficiales = ("https://eur-lex.europa.eu/", "https://www.boe.es/")
    assert all(u.startswith(oficiales) for u in d["urls"].values())


def test_sitio_estatico_sin_nada_externo(tmp_path):
    generar(tmp_path)
    assert {f.name for f in tmp_path.iterdir()} == {
        "index.html",
        "app.js",
        "estilo.css",
        "datos.json",
    }
    html = (tmp_path / "index.html").read_text(encoding="utf-8")
    js = (tmp_path / "app.js").read_text(encoding="utf-8")
    assert "Content-Security-Policy" in html and "default-src 'none'" in html
    assert "respuestas grabadas" in html and "No es asesoría jurídica" in html
    assert "innerHTML" not in js
    assert 'fetch("datos.json")' in js and js.count("fetch(") == 1
