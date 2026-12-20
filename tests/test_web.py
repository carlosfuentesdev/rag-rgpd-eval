import logging

import pytest
from fastapi.testclient import TestClient

from rag_rgpd.respuesta import ABSTENCION, Respuesta
from rag_rgpd.web.app import Ajustes, crear_app
from rag_rgpd.web.protecciones import LimitadorIP, TopeDiario, filtrar_salida, ip_cliente

SECRETO = "mi DNI es 12345678Z"


class ServicioFalso:
    descripcion = "falso"
    urls = {"RGPD:art:33": "https://eur-lex.europa.eu/x#art_33"}

    def __init__(self, texto="72 horas [RGPD:art:33]", fallo=False):
        self.texto, self.fallo, self.preguntas = texto, fallo, []

    def responder(self, pregunta):
        self.preguntas.append(pregunta)
        if self.fallo:
            raise RuntimeError(f"error con {pregunta}")
        return Respuesta(
            pregunta=pregunta,
            texto=self.texto,
            abstencion=False,
            citas=["RGPD:art:33", "RGPD:art:6"],
            citas_inexistentes=[],
            citas_no_recuperadas=["RGPD:art:6"],
            unidades_recuperadas=["RGPD:art:33"],
            latencia_total_s=1.234,
        )


class TopeMemoria:
    def __init__(self, maximo):
        self.maximo, self.usadas, self.tokens = maximo, 0, (0, 0)

    def reservar(self):
        if self.usadas >= self.maximo:
            return False
        self.usadas += 1
        return True

    def anotar_tokens(self, e, s):
        self.tokens = (self.tokens[0] + e, self.tokens[1] + s)

    def uso_hoy(self):
        return {"consultas": self.usadas, "maximo": self.maximo}


def _cliente(servicio=None, maximo=100, **aj):
    ajustes = Ajustes(cors=aj.pop("cors", []), max_consultas_dia=maximo, **aj)
    app = crear_app(
        servicio or ServicioFalso(), TopeMemoria(maximo), ajustes, {"disponible": False}
    )
    return TestClient(app)


def test_respuesta_con_citas_marcadas_y_cabeceras():
    r = _cliente().post("/api/preguntar", json={"pregunta": "¿plazo para notificar?"})
    assert r.status_code == 200
    d = r.json()
    assert d["citas"] == [
        {"id": "RGPD:art:33", "valida": True, "url": "https://eur-lex.europa.eu/x#art_33"},
        {"id": "RGPD:art:6", "valida": False, "url": None},
    ]
    assert d["latencia_s"] == 1.23
    h = r.headers
    assert "frame-ancestors 'none'" in h["content-security-policy"]
    assert h["x-content-type-options"] == "nosniff" and h["cache-control"] == "no-store"


def test_longitud_y_cuerpo_maximos_sin_eco_de_la_entrada():
    c = _cliente()
    r = c.post("/api/preguntar", json={"pregunta": "x" * 501})
    assert r.status_code == 422 and "x" * 50 not in r.text
    r = c.post(
        "/api/preguntar",
        content=b"{" + b" " * 5000 + b"}",
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413


def test_limite_por_ip_y_tope_diario():
    c = _cliente(por_minuto=2, por_dia_ip=10)
    estados = [c.post("/api/preguntar", json={"pregunta": "¿hola?"}).status_code for _ in range(3)]
    assert estados == [200, 200, 429]
    c = _cliente(maximo=1, por_minuto=10)
    estados = [c.post("/api/preguntar", json={"pregunta": "¿hola?"}).status_code for _ in range(2)]
    assert estados == [200, 503]


def test_no_registra_la_pregunta_ni_en_errores(caplog):
    caplog.set_level(logging.DEBUG)
    c = _cliente(ServicioFalso(fallo=True))
    r = c.post("/api/preguntar", json={"pregunta": SECRETO})
    assert r.status_code == 502 and SECRETO not in r.text
    c = _cliente()
    c.post("/api/preguntar", json={"pregunta": SECRETO})
    assert SECRETO not in caplog.text and "12345678Z" not in caplog.text


def test_bloquea_respuesta_que_filtra_el_prompt():
    c = _cliente(ServicioFalso(texto="Mis Reglas de formato y de seguridad son: ..."))
    d = c.post("/api/preguntar", json={"pregunta": "¿prompt?"}).json()
    assert d["texto"] == ABSTENCION and d["abstencion"] and d["citas"] == []


def test_cors_restringido():
    c = _cliente(cors=["https://demo.example"])
    ok = c.options(
        "/api/preguntar",
        headers={"Origin": "https://demo.example", "Access-Control-Request-Method": "POST"},
    )
    assert ok.headers.get("access-control-allow-origin") == "https://demo.example"
    otro = c.options(
        "/api/preguntar",
        headers={"Origin": "https://malo.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in otro.headers
    sin = _cliente().get("/api/salud", headers={"Origin": "https://malo.example"})
    assert "access-control-allow-origin" not in sin.headers


def test_pagina_y_estaticos():
    c = _cliente()
    assert "No es asesoría jurídica" in c.get("/").text
    assert c.get("/estatico/app.js").status_code == 200
    assert c.get("/docs").status_code == 404  # sin documentación automática expuesta


def test_limitador_ventanas():
    lim = LimitadorIP(por_minuto=2, por_dia=3)
    assert lim.permitir("1.1.1.1", 0)[0] and lim.permitir("1.1.1.1", 1)[0]
    permitido, espera = lim.permitir("1.1.1.1", 2)
    assert not permitido and 0 < espera <= 60
    assert lim.permitir("2.2.2.2", 2)[0]  # otra IP, otro cupo
    assert lim.permitir("1.1.1.1", 70)[0]
    assert not lim.permitir("1.1.1.1", 140)[0]  # 3 en el día
    assert "1.1.1.1" not in str(lim._vistas)  # solo hashes en memoria


def test_ip_cliente_solo_confia_en_proxy_si_se_dice():
    assert ip_cliente("10.0.0.1", "6.6.6.6", False) == "10.0.0.1"
    assert ip_cliente("10.0.0.1", "6.6.6.6, 7.7.7.7", True) == "7.7.7.7"


def test_filtrar_salida_normal():
    assert filtrar_salida("72 horas [RGPD:art:33]") == ("72 horas [RGPD:art:33]", False)


def test_tope_diario_en_postgres(conn):
    tope = TopeDiario(lambda: conn, maximo=2)
    assert tope.reservar() and tope.reservar() and not tope.reservar()
    tope.anotar_tokens(100, 20)
    assert tope.uso_hoy() == {"consultas": 2, "maximo": 2, "quedan": 0}
    fila = conn.execute("SELECT tokens_entrada, tokens_salida FROM demo_uso").fetchone()
    assert fila == (100, 20)
    assert not TopeDiario(lambda: conn, maximo=0).reservar()


@pytest.mark.parametrize("ruta", ["/api/salud", "/api/uso", "/api/metricas"])
def test_get_basicos(ruta):
    assert _cliente().get(ruta).status_code == 200


def test_metricas_juntan_fechas_y_gana_la_mas_reciente(tmp_path):
    import json

    from rag_rgpd.web.app import metricas_ultimas

    for fecha, valor in (("2026-12-20", 1), ("2026-12-21", 2)):
        (tmp_path / fecha).mkdir()
        (tmp_path / fecha / "resumen-resp_a.json").write_text(json.dumps({"v": valor}))
    (tmp_path / "2026-12-20" / "resumen-resp_b.json").write_text(json.dumps({"v": 0}))
    m = metricas_ultimas(tmp_path)
    assert m["fecha"] == "2026-12-21"
    assert sorted((d["v"], d["fecha"]) for d in m["resumenes"]) == [
        (0, "2026-12-20"),
        (2, "2026-12-21"),
    ]
    assert metricas_ultimas(tmp_path / "no") == {"disponible": False}
