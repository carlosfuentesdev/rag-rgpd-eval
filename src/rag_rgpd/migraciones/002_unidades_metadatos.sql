-- Metadatos de las unidades que vienen de la fuente (fase 2, ADR-003).

-- Notas del BOE sobre cada modificación ("Se modifica el apartado 1 por...").
ALTER TABLE unidades ADD COLUMN IF NOT EXISTS notas text[] NOT NULL DEFAULT '{}';

-- Fecha de vigencia de la redacción usada (LOPDGDD consolidada).
ALTER TABLE unidades ADD COLUMN IF NOT EXISTS vigencia date;

-- Fecha de corte con la que se eligió la redacción vigente.
ALTER TABLE documentos ADD COLUMN IF NOT EXISTS fecha_corte date;
