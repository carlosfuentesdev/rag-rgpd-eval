from rag_rgpd.config import SECRETOS, Config

FALSA = "test-dummy-not-a-real-key"


def test_lee_variables_y_trata_vacias_como_ausentes():
    cfg = Config.desde_entorno(
        {"NVIDIA_NIM_API_KEY": FALSA, "GOOGLE_AI_STUDIO_API_KEY": "  ", "DATABASE_URL": ""}
    )
    assert cfg.nvidia_nim_api_key == FALSA
    assert cfg.google_ai_studio_api_key is None
    assert cfg.database_url is None


def test_repr_y_describir_no_revelan_valores():
    cfg = Config.desde_entorno({nombre: FALSA for nombre in SECRETOS})
    assert FALSA not in repr(cfg)
    assert FALSA not in str(cfg)
    estado = cfg.describir()
    assert set(estado) == set(SECRETOS)
    assert set(estado.values()) == {"definida"}
    assert FALSA not in str(estado)
