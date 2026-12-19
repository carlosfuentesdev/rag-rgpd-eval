-- Esquema inicial (ADR-001, ADR-002). Idempotente: se puede aplicar varias veces.

CREATE EXTENSION IF NOT EXISTS vector;

-- Una fila por norma descargada, con la versión exacta de la fuente.
CREATE TABLE IF NOT EXISTS documentos (
    id              text PRIMARY KEY,             -- 'RGPD', 'LOPDGDD'
    titulo          text NOT NULL,
    fuente_url      text NOT NULL,
    version_fuente  text NOT NULL,                -- p. ej. 'DO L 119 de 4.5.2016'
    descargado_en   timestamptz NOT NULL,
    sha256          text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$')
);

-- Unidad estructural íntegra: artículo, considerando o disposición.
-- Es lo que se cita y lo que la evaluación compara con el conjunto de oro.
CREATE TABLE IF NOT EXISTS unidades (
    id            text PRIMARY KEY,               -- 'RGPD:art:17', 'RGPD:cons:65', 'LOPDGDD:da:1'
    documento_id  text NOT NULL REFERENCES documentos (id) ON DELETE CASCADE,
    tipo          text NOT NULL CHECK (tipo IN ('articulo', 'considerando', 'disposicion')),
    numero        text NOT NULL,                  -- '17', '65', 'adicional-1'
    titulo        text,                           -- epígrafe del artículo, si lo tiene
    ruta          text,                           -- 'Capítulo III > Sección 3'
    texto         text NOT NULL,
    url           text NOT NULL,                  -- enlace directo a la unidad en la fuente
    orden         integer NOT NULL,
    UNIQUE (documento_id, tipo, numero)
);

-- Trozos que se indexan. Una misma unidad se trocea con varias estrategias
-- (apartado, artículo completo, ventana fija...) para compararlas.
CREATE TABLE IF NOT EXISTS trozos (
    id           bigserial PRIMARY KEY,
    unidad_id    text NOT NULL REFERENCES unidades (id) ON DELETE CASCADE,
    estrategia   text NOT NULL,
    posicion     integer NOT NULL,
    apartado     text,                            -- '1', '2.a' cuando aplica
    texto        text NOT NULL,
    n_caracteres integer GENERATED ALWAYS AS (char_length(texto)) STORED,
    tsv          tsvector GENERATED ALWAYS AS (to_tsvector('spanish', texto)) STORED,
    UNIQUE (unidad_id, estrategia, posicion)
);

CREATE INDEX IF NOT EXISTS trozos_estrategia_idx ON trozos (estrategia);
CREATE INDEX IF NOT EXISTS trozos_tsv_idx ON trozos USING gin (tsv);

-- Un vector por trozo y modelo de embeddings. La columna no fija dimensión
-- para poder comparar modelos distintos; el CHECK impide mezclar tamaños.
-- Sin índice ANN: con unos pocos miles de trozos la búsqueda exacta es
-- barata y da recall del 100 %, así que el índice no mete ruido en la
-- evaluación (ADR-001).
CREATE TABLE IF NOT EXISTS embeddings (
    trozo_id   bigint NOT NULL REFERENCES trozos (id) ON DELETE CASCADE,
    modelo     text NOT NULL,
    dimension  integer NOT NULL CHECK (dimension > 0),
    embedding  vector NOT NULL,
    PRIMARY KEY (trozo_id, modelo),
    CHECK (vector_dims(embedding) = dimension)
);

CREATE INDEX IF NOT EXISTS embeddings_modelo_idx ON embeddings (modelo);

-- Migraciones aplicadas.
CREATE TABLE IF NOT EXISTS migraciones (
    nombre      text PRIMARY KEY,
    aplicada_en timestamptz NOT NULL DEFAULT now()
);
