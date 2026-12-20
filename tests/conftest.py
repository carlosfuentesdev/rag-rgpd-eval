import os
from urllib.parse import urlsplit

import pytest

from rag_rgpd.config import Config
from rag_rgpd.db import conectar, migrar


@pytest.fixture
def conn():
    """Conexión a una base de pruebas vacía.

    En CI la da un contenedor pgvector efímero y REQUIERE_BD=1 hace que su
    ausencia sea un fallo, no un test saltado. En local se salta: en el
    portátil no se levanta Postgres.
    """
    cfg = Config.desde_entorno()
    if not cfg.database_url:
        if os.environ.get("REQUIERE_BD") == "1":
            pytest.fail("REQUIERE_BD=1 pero DATABASE_URL está vacía")
        pytest.skip("Sin DATABASE_URL: tests de base de datos solo en CI")
    host = urlsplit(cfg.database_url).hostname
    if host not in {"localhost", "127.0.0.1", "::1"}:
        # Los tests borran el esquema public: nunca contra Neon ni otra base real.
        pytest.fail(f"Los tests solo corren contra un Postgres local (host: {host})")
    with conectar(cfg) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.commit()
        migrar(c)
        c.commit()
        yield c
        c.rollback()
