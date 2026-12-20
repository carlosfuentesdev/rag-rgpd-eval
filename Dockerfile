# Imagen de la demo (fase 5, docs/despliegue.md). Se construye en CI, no en el
# portátil. No lleva claves: se pasan como variables de entorno al arrancar.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

RUN useradd --create-home --uid 10001 demo
WORKDIR /app

# Instalación editable: el código localiza docs/evaluacion y data/ desde la
# raíz del repositorio (corpus.RAIZ).
COPY pyproject.toml ./
COPY src ./src
COPY data/corpus ./data/corpus
COPY data/oro ./data/oro
COPY docs/evaluacion ./docs/evaluacion
RUN pip install -e ".[web]" && chown -R demo /app

USER demo
EXPOSE 8000

# Sin access log: incluiría la IP de cada visitante, que es un dato personal (ADR-008).
CMD ["sh", "-c", "exec uvicorn rag_rgpd.web.app:app --host 0.0.0.0 --port ${PORT} --no-access-log --no-server-header"]
