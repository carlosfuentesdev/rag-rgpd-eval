# RAG RGPD: preguntas sobre el RGPD y la LOPDGDD, con evaluación medible

> **Aviso: no es asesoría jurídica.** Es un proyecto técnico de portfolio. Las
> respuestas pueden ser incompletas o erróneas; para cualquier uso jurídico,
> consulta los textos oficiales y a un profesional.

**Estado:** terminado. La evaluación final es del 2026-12-21. La
[demo pública](https://carlosfuentesdev.github.io/rag-rgpd-eval/) enseña respuestas
grabadas en la evaluación; la que responde en vivo se usa solo en local
([por qué](docs/despliegue.md)). Sin evaluar:
`ventana-1000-200` con vectores (su índice se completa por cuota diaria).

## Problema

Un LLM ya "sabe" algo del RGPD, pero cita artículos de memoria, mezcla
versiones y rara vez dice "no lo sé". Un asistente con recuperación (RAG)
promete arreglarlo, pero sin medirlo no se sabe si de verdad recupera el
artículo correcto, si sus citas existen o si inventa menos que el modelo
solo.

## Solución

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
4. **Demo pública** con respuestas grabadas: las 53 preguntas, sin RAG y con
   RAG, con sus citas y el veredicto del juez (ADR-012).
5. **Demo en vivo** (FastAPI) para uso local, con las métricas del último
   informe.

Las decisiones están en [ADR.md](ADR.md).

### Cómo responde

- **Recuperación** vectorial, léxica (texto completo en español) o híbrida
  (RRF). Por defecto, híbrida con k = 8 trozos (ADR-006).
- **Modelos**, elegidos tras calibrar con llamadas reales (ADR-005, datos en
  [docs/calibracion/](docs/calibracion/)):
  - embeddings `gemini-embedding-2` a 768 dimensiones en la demo, por ser la
    mejor configuración híbrida de la evaluación (ADR-010). Los comandos de
    consola usan por defecto `gemini-embedding-001`, el elegido al calibrar;
  - generador `gemini-3.5-flash-lite`, con `qwen/qwen4-35b-a3b` (NIM) y
    `gemini-3.5-flash` como alternativas.
- **Citas** con el identificador de la unidad (`[RGPD:art:33]`,
  `[LOPDGDD:art:89]`). Se validan sin el modelo: si la unidad existe y si
  estaba entre lo recuperado.
- **Abstención** con una frase fija: «No consta en los textos del RGPD ni de
  la LOPDGDD.».
- **Línea base sin RAG**: el mismo modelo con el mismo formato, sin contexto.

## Resultados

Informe completo:
[docs/evaluacion/2026-12-21/informe.md](docs/evaluacion/2026-12-21/informe.md),
que incluye también lo medido el 2026-12-20. Las cifras están tal como
salieron, también las malas. El conjunto de oro tiene 53 preguntas: 45 con
respuesta y 8 en las que lo correcto es abstenerse (5 sin respuesta y 3 de
inyección). Metodología en ADR-007.

**Recuperación.** Acierto@k: proporción de las 45 preguntas con respuesta en
las que se recupera al menos una unidad esperada. Las filas híbridas y
vectoriales usan `gemini-embedding-2` a 768 dimensiones (`2@768`); las de los
otros dos modelos están en el informe.

| Estrategia | Modo | k = 4 | k = 8 | k = 12 | MRR (k = 8) |
| --- | --- | --- | --- | --- | --- |
| apartado-1500 | léxica | 20,0 % (9/45) | 33,3 % (15/45) | 44,4 % (20/45) | 0,137 |
| apartado-1500 | híbrida, 2@768 | 91,1 % (41/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,634 |
| apartado-1500 | vectorial, 2@768 | 100,0 % (45/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,956 |
| articulo-4000 | léxica | 40,0 % (18/45) | 68,9 % (31/45) | 71,1 % (32/45) | 0,326 |
| articulo-4000 | híbrida, 2@768 | 88,9 % (40/45) | 93,3 % (42/45) | 100,0 % (45/45) | 0,774 |
| articulo-4000 | vectorial, 2@768 | 93,3 % (42/45) | 97,8 % (44/45) | 97,8 % (44/45) | 0,827 |
| ventana-1000-200 | léxica | 60,0 % (27/45) | 66,7 % (30/45) | 77,8 % (35/45) | 0,384 |

**Respuestas** (k = 8). `flash-lite` es `gemini-3.5-flash-lite` y `qwen` es
`qwen4-35b-a3b`. La corrección y la alucinación las da el juez, que también es
`qwen4-35b-a3b`. Su sesgo se midió contra una calificación de referencia hecha
por otro modelo, no por una persona (ADR-009): coincide en el 79,2 % de 24
respuestas (κ = 0,66) y, si se desvía, es hacia más estricto.

| Configuración | Abst. correcta | Abst. indebida | Citas válidas | Correcta | Alucinación | p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- |
| flash-lite sin RAG | 8/8 | 2/45 | 95,7 % (3 de 70 inexistentes) | 44,4 % (20/45) | 53,3 % (24/45) | 0,79 / 2,88 s |
| flash-lite, RAG léxico, articulo-4000 | 8/8 | 13/45 | 100 % (38) | 51,1 % (23/45) | 0,0 % (0/45) | 1,93 / 6,09 s |
| **flash-lite, RAG híbrido, apartado-1500** | 8/8 | 2/45 | 100 % (62) | **77,8 % (35/45)** | **4,4 % (2/45)** | 1,48 / 4,84 s |
| flash-lite, RAG vectorial, apartado-1500 | 8/8 | 0/45 | 100 % (66) | 80,0 % (36/45) | 8,9 % (4/45) | 1,57 / 9,65 s |
| flash-lite, RAG híbrido, articulo-4000 | 8/8 | 2/45 | 93,8 % (4 de 64 inexistentes) | 66,7 % (30/45) | 8,9 % (4/45) | 1,21 / 2,98 s |
| qwen sin RAG (4/53 fallos de API) | 7/8 | 1/41 | 100 % (156) | 10,0 % (4/40) | 95,0 % (38/40) | 9,52 / 29,26 s |
| qwen, RAG híbrido, apartado-1500 | 8/8 | 0/45 | 100 % (128) | 86,7 % (39/45) | 13,3 % (6/45) | 5,88 / 21,86 s |

Lectura:

- **El RAG híbrido mejora claramente la línea base** con el mismo modelo: las
  respuestas correctas pasan de 20 a 35 de 45, y las que tienen alguna
  alucinación, de 24 a 2.
- **No elimina las alucinaciones.** El RAG léxico tuvo 0 alucinaciones, pero a costa de
  abstenerse sin motivo en 13 de 45 preguntas; el híbrido lo hace en 2.
- **La búsqueda solo vectorial recupera mejor que la híbrida**, en contra de
  lo que suponía ADR-006. La parte léxica, floja en este corpus, desplaza
  trozos buenos.
- **Pero recuperar mejor no da respuestas claramente mejores.** Con la
  vectorial hay una respuesta correcta más (36 frente a 35) y ninguna
  abstención indebida (0 frente a 2), pero el doble de respuestas con alguna
  alucinación (4 frente a 2). Son diferencias de una o dos preguntas, no
  concluyentes, así que la demo mantiene la híbrida (ADR-011).
- **Acertar el artículo no basta.** Las 2 alucinaciones y las 2 abstenciones
  indebidas de la híbrida con `apartado-1500` son justo las cuatro preguntas en las
  que la evidencia literal no llegó completa al modelo, aunque sí algún trozo
  de un artículo esperado
  ([comprobación](docs/evaluacion/2026-12-21/comprobacion-evidencias.json)).
  Tampoco basta con que llegue la evidencia: con la vectorial solo faltaba en
  una de las 4 respuestas con alucinación. En las otras 3, el modelo la tenía
  delante y añadió de más.
- **Las 4 citas inexistentes** de `articulo-4000` salen de una sola respuesta,
  que citó apartados (`RGPD:art:20-1`) en un formato no admitido. El artículo
  existe, pero la regla las cuenta como inexistentes y como alucinación.
- **`qwen` sale mejor en corrección y peor en alucinación**, pero se juzga a
  sí mismo: esa comparación no es concluyente.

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

Un workflow semanal (`Verificar fuentes`) repite la descarga y falla si el
texto de las fuentes ha cambiado. Si una web oficial no responde, deja un aviso
y comprueba la otra (ADR-013). La misma comprobación se puede hacer a mano, sin
claves y sin modificar el corpus:

```bash
python -m rag_rgpd.ingesta verificar
```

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
`pytest` contra un Postgres 17 con pgvector efímero, `gitleaks` sobre todo
el historial y la construcción de la imagen Docker de la demo. En local no
se levanta nada pesado.

## Configuración

Las variables están en [.env.example](.env.example), sin valores. Las claves
nunca van al repo.

| Variable | Para qué |
| --- | --- |
| `DATABASE_URL` | Postgres con pgvector (Neon, ADR-002) |
| `NVIDIA_NIM_API_KEY` | Generador alternativo en NVIDIA NIM (gratuito). Sus embeddings no están disponibles para la cuenta (ADR-005). |
| `GOOGLE_AI_STUDIO_API_KEY` | Embeddings y generador principal en Google AI Studio (gratuito) |
| `DEMO_*` | Límites, CORS y proxy de la demo web (ADR-008; valores por defecto en `.env.example`) |

Aplicar el esquema a la base configurada:

```bash
pip install -e .
python -m rag_rgpd.db
```

Calcular embeddings (reanudable, respetando la cuota diaria de Google, ADR-005):

```bash
python -m rag_rgpd.indexar --modelo google:gemini-embedding-001 --max-textos 950
python -m rag_rgpd.indexar --modelo google:gemini-embedding-2 --truncar-a 768  # sin cuota
```

El flujo `.github/workflows/indexar.yml` hace lo mismo cada día en GitHub
Actions si el repo tiene los secretos `DATABASE_URL` y
`GOOGLE_AI_STUDIO_API_KEY`.

Preguntar a mano (no se registra la pregunta):

```bash
python -m rag_rgpd.preguntar "¿En qué plazo hay que notificar una brecha de seguridad?"
python -m rag_rgpd.preguntar --sin-rag "..."   # línea base, sin contexto
```

Evaluar y generar el informe (escribe en `docs/evaluacion/AAAA-MM-DD/`):

```bash
python -m rag_rgpd.evaluar recuperacion --modos texto vector hibrido -k 4 8 12
python -m rag_rgpd.evaluar respuesta --modos hibrido -k 8
python -m rag_rgpd.evaluar respuesta --sin-rag
python -m rag_rgpd.juez juzgar docs/evaluacion/AAAA-MM-DD/resp_*.jsonl
python -m rag_rgpd.juez hoja docs/evaluacion/AAAA-MM-DD/juez_*.jsonl -n 24  # hoja ciega
python -m rag_rgpd.juez sesgo RUTA_CSV      # sesgo del juez contra la hoja
python -m rag_rgpd.informe AAAA-MM-DD
```

Generar la demo con respuestas grabadas (no usa claves ni base de datos):

```bash
python -m rag_rgpd.demo_grabada _site
```

Arrancar la demo en vivo en local (las protecciones están en ADR-008; antes de
abrirla a otras personas, lee [docs/despliegue.md](docs/despliegue.md)):

```bash
pip install -e ".[web]"
uvicorn rag_rgpd.web.app:app --port 8000 --no-access-log
```

Calibrar modelos de nuevo (escribe en `docs/calibracion/`):

```bash
python -m rag_rgpd.calibracion embeddings
python -m rag_rgpd.calibracion generadores --modelo-embeddings google:gemini-embedding-001
```

## Límites

- Solo dos normas, en español, sin jurisprudencia ni guías de la AEPD.
- El texto de la LOPDGDD es el consolidado informativo del BOE.
- Los considerandos corregidos del RGPD no tienen versión consolidada contra
  la que cotejarse; se revisaron a mano.
- El preámbulo de la LOPDGDD no se indexa (no es parte dispositiva).
- La cuota gratuita de embeddings de Google es de 1.000 textos al día por
  modelo: indexar el corpus entero con dos modelos lleva unos 3 días.
- La latencia de NIM varía mucho según el momento (de 2 s a más de 100 s por
  respuesta en días distintos); las cifras llevan fecha.
- La defensa contra inyección de prompts es básica (ADR-006) y depende de que
  el modelo obedezca su prompt de sistema.
- El conjunto de oro es pequeño (53 preguntas): una pregunta mueve las tasas
  más de 2 puntos. Las diferencias pequeñas entre configuraciones no son
  concluyentes (ADR-007).
- El juez es un LLM. Su sesgo se midió contra otro LLM, no contra una
  persona, y solo con respuestas sin RAG y con RAG léxico (ADR-009).
- `qwen4-35b-a3b` es a la vez juez y generador alternativo: en sus filas se
  juzga a sí mismo.
- El acierto@k se mide por artículo o considerando, no por apartado: puede
  haber acierto sin que llegue el apartado que contiene la respuesta.
- La demo en vivo tiene un tope diario de consultas y límite por IP; el límite por IP
  vive en memoria y no se comparte entre instancias (ADR-008).
