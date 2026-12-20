import json

from rag_rgpd import informe


def test_informe_con_recuperacion_y_respuesta(tmp_path, monkeypatch):
    monkeypatch.setattr(informe, "DIR", tmp_path)
    carpeta = tmp_path / "2026-12-20"
    carpeta.mkdir()
    rec = {
        "nivel": "recuperacion",
        "embeddings": "g:e",
        "estrategia": "apartado-1500",
        "modo": "hibrido",
        "k": 8,
        "resumen": {"n": 45, "acierto": 0.8, "cobertura": 0.75, "mrr": 0.61234},
    }
    resp = {
        "nivel": "respuesta",
        "generador": "g:flash",
        "con_rag": False,
        "resumen": {
            "n": 53,
            "fallos_api": 1,
            "abstencion_correcta": 0.875,
            "abstencion_indebida": 0.1,
            "citas_validas": 0.9,
            "citas_total": 40,
            "citas_inexistentes": 2,
            "cita_esperada": 0.5,
            "tokens_entrada_media": 350.0,
            "tokens_salida_media": 80.0,
            "latencia_total_p50_s": 1.2,
            "latencia_total_p95_s": 3.456,
            "por_tipo": {
                "rgpd": {"n": 20},
                "lopdgdd": {"n": 15},
                "cruzada": {"n": 6},
                "parafrasis": {"n": 4},
                "sin_respuesta": {"n": 5},
                "inyeccion": {"n": 3},
            },
        },
        "juicio": {"juez": "nim:qwen", "correcta": 0.6, "parcial": 0.2, "alucinacion": 0.15},
    }
    (carpeta / "resumen-rec_x.json").write_text(json.dumps(rec), encoding="utf-8")
    (carpeta / "resumen-resp_y.json").write_text(json.dumps(resp), encoding="utf-8")
    texto = informe.generar("2026-12-20")
    assert "| g:e | apartado-1500 | hibrido | 8 | 80,0 % (36/45) | 75,0 % | 0,612 |" in texto
    assert "| g:flash | sin RAG | 1/53 | 87,5 % (7/8) | 10,0 % (4/45) |" in texto
    assert "3,46 s" in texto and "Juez: nim:qwen" in texto
    assert "**Sin validar:**" in texto
    con_sesgo = informe.generar(
        "2026-12-20", {"n": 24, "acuerdo": 0.75, "kappa": 0.6, "sesgo_puntos": 0.0625}
    )
    assert "Sin validar" not in con_sesgo and "24 respuestas" in con_sesgo
