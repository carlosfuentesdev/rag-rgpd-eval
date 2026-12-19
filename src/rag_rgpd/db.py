"""Conexión a Postgres y aplicación de migraciones."""

from __future__ import annotations

from importlib import resources

import psycopg
from pgvector.psycopg import register_vector

from rag_rgpd.config import Config


def conectar(config: Config | None = None) -> psycopg.Connection:
    config = config or Config.desde_entorno()
    if not config.database_url:
        raise RuntimeError("Falta la variable DATABASE_URL (ver .env.example)")
    conn = psycopg.connect(config.database_url)
    return conn


def registrar_vector(conn: psycopg.Connection) -> None:
    """Registra el tipo vector; requiere que la extensión ya exista."""
    register_vector(conn)


def migraciones_disponibles() -> list[tuple[str, str]]:
    carpeta = resources.files("rag_rgpd") / "migraciones"
    ficheros = sorted(f for f in carpeta.iterdir() if f.name.endswith(".sql"))
    return [(f.name, f.read_text(encoding="utf-8")) for f in ficheros]


def migrar(conn: psycopg.Connection) -> list[str]:
    """Aplica en orden las migraciones idempotentes. Devuelve las nuevas."""
    nuevas: list[str] = []
    for nombre, sql in migraciones_disponibles():
        with conn.transaction():
            conn.execute(sql)
            fila = conn.execute(
                "INSERT INTO migraciones (nombre) VALUES (%s) "
                "ON CONFLICT (nombre) DO NOTHING RETURNING nombre",
                (nombre,),
            ).fetchone()
            if fila:
                nuevas.append(nombre)
    registrar_vector(conn)
    return nuevas


if __name__ == "__main__":
    with conectar() as c:
        aplicadas = migrar(c)
        print("Migraciones nuevas:", ", ".join(aplicadas) or "ninguna")
