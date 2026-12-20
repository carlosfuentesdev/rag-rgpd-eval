-- Contador diario de consultas de la demo pública (ADR-008). Sin datos
-- personales: ni preguntas ni IP, solo cuántas consultas y tokens por día.
CREATE TABLE IF NOT EXISTS demo_uso (
    fecha          date PRIMARY KEY,
    consultas      integer NOT NULL DEFAULT 0 CHECK (consultas >= 0),
    tokens_entrada bigint  NOT NULL DEFAULT 0,
    tokens_salida  bigint  NOT NULL DEFAULT 0
);
