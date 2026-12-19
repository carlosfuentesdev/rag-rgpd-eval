# RAG RGPD: preguntas sobre el RGPD y la LOPDGDD, con evaluación medible

> **Aviso: no es asesoría jurídica.** Es un proyecto técnico de portfolio. Las
> respuestas pueden ser incompletas o erróneas; para cualquier uso jurídico,
> consulta los textos oficiales y a un profesional.

**Estado:** fase 2 de 5 (ingesta y troceado). Todavía no hay respuestas ni
resultados; esta página se irá completando con los números que salgan.

## Problema

Un LLM ya "sabe" algo del RGPD, pero cita artículos de memoria, mezcla
versiones y rara vez dice "no lo sé". Un asistente con recuperación (RAG)
promete arreglarlo, pero sin medirlo no se sabe si de verdad recupera el
artículo correcto, si sus citas existen o si inventa menos que el modelo
solo.

## Solución (en construcción)

1. **Ingesta** de los textos oficiales: el RGPD desde EUR-Lex y la LOPDGDD
   desde el BOE, troceados por su estructura (artículo, apartado,
   considerando) y guardados en Postgres con pgvector.
2. **Respuesta** solo con el contexto recuperado, **citando siempre los
   artículos**, y respondiendo que no consta en los textos cuando el
   contexto no basta.
3. **Evaluación**, que es lo importante: un conjunto de oro de 40–60
   preguntas escritas a mano y verificadas contra el texto oficial (incluidas
   preguntas que cruzan las dos normas y preguntas sin respuesta a
   propósito), con acierto de búsqueda, corrección, validez de las citas,
   tasa de alucinación, abstención correcta, coste en tokens y latencia
   p50/p95. Todo comparado contra una **línea base sin RAG** (mismo modelo,
   sin contexto) y entre configuraciones.
4. **Demo web** con las métricas del último informe.

Las decisiones están en [ADR.md](ADR.md).

## Resultados

Pendientes (fase 4). Se publicarán todas las cifras tal como salgan,
incluidas las malas.

## Fuentes y condiciones de reutilización

Comprobadas el 2026-12-19 en los avisos legales de cada fuente.

**RGPD — Reglamento (UE) 2016/679**, texto publicado en el DO L 119 de
4.5.2016, desde
[EUR-Lex](https://eur-lex.europa.eu/legal-content/ES/TXT/HTML/?uri=CELEX:32016R0679).
El [aviso legal de EUR-Lex](https://eur-lex.europa.eu/content/legal-notice/legal-notice.html?locale=es)
permite reutilizar los documentos legales publicados, con fines comerciales
o no, salvo que se indique lo contrario, conforme a la Decisión 2011/833/UE
de la Comisión. Solo se consideran auténticos los textos publicados en el
Diario Oficial de la UE.

**LOPDGDD — Ley Orgánica 3/2018**, texto consolidado
[BOE-A-2018-16673](https://www.boe.es/buscar/act.php?id=BOE-A-2018-16673).
El [aviso legal del BOE](https://www.boe.es/informacion/aviso_legal/index.php#reutilizacion)
permite la reutilización, incluida la copia y distribución, con condiciones:
citar «Fuente de los datos: Agencia Estatal Boletín Oficial del Estado» con
enlace a <https://www.boe.es>, indicar la fecha de la última actualización,
no desnaturalizar el sentido de la información y no sugerir carácter
oficial ni respaldo del BOE. El texto consolidado es informativo y **no
tiene valor jurídico**; para fines jurídicos hay que consultar la
publicación oficial.

Fuente de los datos de la LOPDGDD: Agencia Estatal Boletín Oficial del
Estado (<https://www.boe.es>). Este proyecto no tiene carácter oficial ni
está respaldado por el BOE ni por la Oficina de Publicaciones de la UE.

### Qué texto exacto se usa

- **RGPD**: la publicación del DO L 119 de 4.5.2016, descargada del
  repositorio Cellar de la Oficina de Publicaciones, **con las dos
  correcciones de errores de la versión española aplicadas** (DO L 127 de
  23.5.2018 y DO L 74 de 4.3.2021; 45 sustituciones en
  [data/correcciones_rgpd.json](data/correcciones_rgpd.json)). Los 99
  artículos corregidos se cotejan automáticamente con la versión consolidada
  de la Oficina de Publicaciones y coinciden (la consolidada solo se usa para
  cotejar; no se redistribuye). Los considerandos corregidos (23, 24, 71 y
  80) se revisaron a mano.
- **LOPDGDD**: texto consolidado de la API de datos abiertos del BOE, con la
  redacción vigente de cada precepto a la fecha de la descarga (2026-12-19);
  última modificación publicada el 27/12/2025.

El proceso comprueba que no se pierde ni se duplica ningún párrafo respecto a
la fuente. Lo único que cambia es la normalización de espacios y la
eliminación de las llamadas a notas al pie. Detalle y motivos en ADR-003.

### Corpus versionado

El repo incluye el texto procesado en [data/corpus/](data/corpus/)
(`unidades.jsonl`: 416 unidades, con apartados; `fuentes.json`: URL, sha256
de lo descargado, versión y atribución), no los ficheros descargados. Para
regenerarlo:

```bash
pip install -e .
python -m rag_rgpd.ingesta descargar   # 3 peticiones espaciadas
python -m rag_rgpd.ingesta procesar    # analiza, corrige, coteja y escribe data/corpus
python -m rag_rgpd.ingesta cargar      # migra y carga unidades y trozos en DATABASE_URL
```

Un workflow semanal (`Verificar fuentes`) repite la descarga y avisa si el
texto de las fuentes ha cambiado.

| | Unidades | Caracteres |
| --- | --- | --- |
| RGPD | 99 artículos y 173 considerandos | 367.950 |
| LOPDGDD | 98 artículos (con el 53 bis) y 46 disposiciones | 190.925 |

Troceado (ADR-004): ningún trozo cruza dos unidades, así que todo lo
recuperado se cita por artículo. Hay tres estrategias para comparar en la
fase 4: por apartado (1.002 trozos), por artículo (444) y por ventana fija
de 1.000 caracteres (824).

## Cómo se valida

Todo se valida en GitHub Actions (`.github/workflows/ci.yml`): `ruff`,
`pytest` contra un Postgres 17 con pgvector efímero, y `gitleaks` sobre todo
el historial. En local no se levanta nada.

## Configuración

Las variables están en [.env.example](.env.example), sin valores. Las claves
nunca van al repo.

| Variable | Para qué |
| --- | --- |
| `DATABASE_URL` | Postgres con pgvector (Neon, ADR-002) |
| `NVIDIA_NIM_API_KEY` | LLM y embeddings en NVIDIA NIM (gratuito) |
| `GOOGLE_AI_STUDIO_API_KEY` | Alternativa en Google AI Studio (gratuito) |

Aplicar el esquema a la base configurada:

```bash
pip install -e .
python -m rag_rgpd.db
```

## Límites

Se irán documentando con los resultados. De partida:

- Solo dos normas, en español, sin jurisprudencia ni guías de la AEPD.
- El texto de la LOPDGDD es el consolidado informativo del BOE.
- Los considerandos corregidos del RGPD no tienen versión consolidada contra
  la que cotejarse; se revisaron a mano.
- El preámbulo de la LOPDGDD no se indexa (no es parte dispositiva).
