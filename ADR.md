# ADR.md — Registro de decisiones de arquitectura, RAG RGPD

Formato: Contexto / Decisión / Consecuencias. Se añaden entradas nuevas al final, nunca se reescribe una entrada ya cerrada (si se revierte, se añade una entrada nueva que referencia a la anterior).

---

## ADR-001: Stack del proyecto

**Fecha:** 2026-12-19
**Estado:** Aceptada

### Contexto

El proyecto es un asistente de preguntas y respuestas con recuperación
(RAG) sobre el RGPD y la LOPDGDD. Lo que lo distingue no es el chat, sino la
evaluación: búsqueda, corrección, validez de las citas, alucinación,
abstención, coste y latencia, comparando configuraciones y contra una línea
base sin recuperación. Eso exige controlar cada pieza (prompt exacto, tokens
de cada llamada, tiempo de cada fase) y poder repetir una ejecución.

Restricciones:

- **Coste cero.** Solo niveles gratuitos: NVIDIA NIM y Google AI Studio para
  LLM y embeddings; Postgres con pgvector en un plan gratuito.
- **Portátil de 8 GB que se cuelga.** Nada de modelos locales, Docker ni
  builds pesados en local; se valida en GitHub Actions.
- **Demo pública** con un hosting gratuito, que suele dar poca memoria.
- Carlos trabaja con Java/Spring Boot, Python, SQL y Angular.

El corpus es pequeño: el RGPD tiene 99 artículos y 173 considerandos, y la
LOPDGDD 97 artículos más sus disposiciones. Unos pocos miles de trozos por
estrategia de troceado.

### Decisión

1. **Python 3.12** para ingesta, recuperación, evaluación y API. Es el
   ecosistema natural para RAG y evaluación, y Carlos lo domina.
2. **Sin LangChain ni LlamaIndex.** Clientes HTTP propios (`httpx`) contra la
   API compatible con OpenAI de NIM y la REST de Google AI Studio. Son unas
   decenas de líneas por proveedor y a cambio el prompt, los tokens contados
   y los tiempos medidos son exactamente los que se ven en el código. Un
   marco intermedio esconde reintentos, prompts y troceados por defecto que
   contaminarían la comparación.
3. **Postgres + pgvector** como único almacén (dónde, en ADR-002), con
   `psycopg` 3 y `pgvector-python`. El texto, los metadatos, los vectores y
   el índice de texto completo (`tsvector`, diccionario `spanish`) viven en
   la misma base, lo que permite comparar búsqueda vectorial, léxica e
   híbrida con una sola consulta SQL.
4. **Búsqueda exacta, sin índice ANN** (HNSW/IVFFlat). Con este tamaño de
   corpus recorrer todos los vectores cuesta milisegundos y da recall del
   100 %: así un fallo de recuperación es culpa del troceado o del modelo de
   embeddings, no de la aproximación del índice. La columna `vector` no fija
   dimensión para guardar varios modelos de embeddings a la vez; un `CHECK`
   impide mezclar tamaños.
5. **Embeddings por API, no locales.** Un modelo local (sentence-transformers)
   no cabe con holgura ni en el portátil ni en un hosting gratuito.
6. **Esquema por migraciones SQL numeradas e idempotentes**
   (`src/rag_rgpd/migraciones/`), aplicadas con un script propio de veinte
   líneas. Sin Alembic ni ORM: son cuatro tablas.
7. **API con FastAPI y demo en HTML + JavaScript sin framework**, servida por
   la misma aplicación (fase 5). Una caja de pregunta, una respuesta con
   enlaces y un panel de métricas no justifican Angular ni un build de
   frontend.
8. **Calidad:** `pytest` y `ruff` en CI. Los tests de base de datos corren
   contra un contenedor `pgvector/pgvector:pg17` efímero del runner; en local
   se saltan y en CI su ausencia es un fallo (`REQUIERE_BD=1`). `gitleaks`
   sobre todo el historial en cada PR.
9. **Los modelos (generador y embeddings) no se fijan aquí.** Se eligen en la
   fase 3 tras consultar `GET /v1/models` y calibrar latencia y errores con
   llamadas espaciadas, como en Motor 4; irán en su propio ADR.

Alternativas descartadas:

| Alternativa | Por qué no |
| --- | --- |
| Java + Spring AI | Carlos ya tiene proyectos en Spring; aquí pesa la evaluación, donde Python tiene mejores herramientas (numpy, estadística) y menos ceremonia. |
| LangChain / LlamaIndex | Esconden prompts, reintentos y troceado; dificultan medir tokens y tiempos exactos. |
| Base vectorial dedicada (Qdrant, Chroma, Pinecone) | Otro servicio que mantener; Postgres ya da vectores, texto completo y SQL, y Carlos ya usa Neon. |
| FAISS / numpy en memoria | Válido para este tamaño, pero pierde la búsqueda híbrida en SQL y la persistencia compartida entre evaluación y demo. |
| Angular para la demo | Build de frontend y dependencias para una página de tres piezas. |

### Consecuencias

- Todo el código que habla con modelos es propio y pequeño: más líneas que
  con un marco, pero cada número del informe se puede rastrear hasta una
  llamada concreta.
- La búsqueda exacta deja de escalar a partir de cientos de miles de trozos.
  No es el caso; si el corpus creciera, se añade un índice HNSW por modelo
  con un índice de expresión sobre `embedding::vector(N)`.
- Depender de APIs gratuitas implica que los modelos pueden retirarse (como
  `meta/llama-3.3-70b-instruct` en agosto de 2026): cada informe de
  evaluación guarda el identificador exacto del modelo y la fecha.
- En el portátil no se ejecuta nada pesado; la validación es el CI.

---

## ADR-002: Postgres con pgvector en un proyecto Neon gratuito propio

**Fecha:** 2026-12-19
**Estado:** Aceptada

### Contexto

Hace falta un Postgres con pgvector accesible desde dos sitios: el portátil
(para ingerir y lanzar las evaluaciones, que son solo llamadas HTTP) y el
hosting de la demo. Coste cero. Carlos ya usa Neon para el backend de su
portfolio.

Estimación de tamaño (no medida todavía, se medirá en la fase 2): el texto
de las dos normas ronda 1–2 MB. Con ~3.000 trozos por estrategia, 3
estrategias y 2 modelos de embeddings de 1.024 dimensiones (4 bytes por
componente), los vectores ocupan del orden de
3.000 × 3 × 2 × 1.024 × 4 B ≈ 74 MB, más índices y texto. Muy por debajo del
límite de almacenamiento del plan gratuito de Neon (0,5 GB por proyecto
según su página de precios; Carlos debe confirmarlo en su panel).

Opciones:

| Opción | A favor | En contra |
| --- | --- | --- |
| **Proyecto Neon nuevo** | Aislado del portfolio: credenciales, cuota de cómputo y almacenamiento propios; borrarlo no toca nada más. pgvector disponible. | Hay que crearlo (lo hace Carlos). El cómputo se suspende tras inactividad: la primera consulta tras la pausa es más lenta. |
| Otra base dentro del proyecto Neon del portfolio | No crea nada nuevo. | Comparte cuota de cómputo y almacenamiento con el backend del portfolio: una evaluación larga puede comérsela. Mezcla credenciales de dos proyectos. |
| Supabase gratuito | pgvector incluido. | Otra cuenta y otro proveedor; los proyectos gratuitos se pausan tras una semana sin actividad y hay que reactivarlos a mano. |
| Postgres local con Docker | Sin límites. | Prohibido en el portátil de 8 GB; no sirve para la demo. |

### Decisión

**Un proyecto Neon nuevo, en el plan gratuito, dedicado a este repo**, con
Postgres 17 y la extensión `vector`. Si el plan gratuito de Carlos no
admitiera otro proyecto, la alternativa es una base de datos aparte dentro
del proyecto del portfolio, con un rol propio que solo tenga permisos sobre
ella; se registraría en un ADR nuevo.

La cadena de conexión va en la variable `DATABASE_URL` (en `.env` local,
ignorado por git, y en los secretos del hosting). Nunca en el repo.

El CI no usa Neon: levanta su propio `pgvector/pgvector:pg17` efímero, de la
misma versión mayor.

### Consecuencias

- La demo y el portfolio no compiten por cuota.
- La suspensión por inactividad de Neon añade latencia a la primera consulta
  tras una pausa. El arnés de evaluación mide por separado el tiempo de
  recuperación y el de generación, y hace una consulta de calentamiento
  antes de medir, para que ese arranque no se confunda con la latencia del
  sistema; la demo lo sufrirá y el README lo dirá.
- Lo que crea Carlos: el proyecto Neon y la variable `DATABASE_URL`. Las
  migraciones las aplica `python -m rag_rgpd.db`.

---

## ADR-003: Fuentes de los textos, correcciones de errores y qué se versiona en el repo

**Fecha:** 2026-12-19
**Estado:** Aceptada

### Contexto

El asistente tiene que citar texto legal exacto. Hay que decidir de dónde se
descarga cada norma, qué versión se usa y si el texto va en el repo o solo un
script de descarga.

**Condiciones de reutilización** (comprobadas el 2026-12-19, citadas en el
README):

- **EUR-Lex**: su aviso legal permite reutilizar los documentos legales
  publicados, con fines comerciales o no, según la Decisión 2011/833/UE. Solo
  es auténtica la versión del Diario Oficial. Los textos consolidados se
  publican bajo CC BY 4.0.
- **BOE**: su aviso legal permite copiar, distribuir y modificar si se cita
  la fuente («Fuente de los datos: Agencia Estatal Boletín Oficial del
  Estado», con enlace), se indica la fecha de la última actualización, no se
  desnaturaliza el sentido y no se sugiere carácter oficial ni respaldo. El
  texto consolidado es informativo y no tiene valor jurídico.

Las dos permiten redistribuir con atribución.

**Lo que se encontró al descargar:**

1. La web de EUR-Lex responde a clientes automáticos con un `202` vacío (un
   reto anti-bots). El mismo documento se sirve sin reto desde el
   repositorio **Cellar** de la Oficina de Publicaciones
   (`publications.europa.eu/resource/celex/32016R0679`, con
   `Accept-Language: spa`): es el XHTML de la publicación en el DO L 119 de
   4.5.2016.
2. **La versión española del RGPD tiene dos correcciones de errores** que
   cambian texto con efecto real: DO L 127 de 23.5.2018 (20 puntos) y DO L 74
   de 4.3.2021 (19 puntos). Por ejemplo, el art. 3.2 decía «interesados que
   residan en la Unión» y debe decir «que se encuentren en la Unión», el
   art. 12.3 añade «sin dilación indebida» y el art. 58.2 cambia «sancionar…
   con una advertencia» por «dirigir… una advertencia». El texto del DO
   original no las incluye.
3. EUR-Lex publica una **versión consolidada** (`02016R0679-20160504`) que
   incorpora las dos correcciones, pero **no trae los considerandos** y es
   solo un instrumento de documentación.
4. La **API de datos abiertos del BOE** devuelve el texto consolidado de la
   LOPDGDD en XML estructurado (con `Accept: application/xml`; sin esa
   cabecera responde `400`), con todas las redacciones de cada precepto y su
   fecha de vigencia. La última modificación publicada es del 27/12/2025
   (art. 23, por la Ley 10/2025).

### Decisión

1. **RGPD**: se parte del XHTML del DO L 119 (Cellar) y se le aplican las
   **dos correcciones de errores**, transcritas a mano en
   `data/correcciones_rgpd.json` como 45 sustituciones exactas (los 39 puntos,
   algunos partidos en varias sustituciones). Cada fragmento a sustituir debe
   aparecer exactamente una vez en su unidad, o el proceso falla.
2. **Cotejo automático**: tras corregir, los 99 artículos se comparan (sin
   espacios) con la versión consolidada de la Oficina de Publicaciones. Hoy
   coinciden todos. La única diferencia documentada es una errata del DO
   original en el art. 45.6 («6 La Comisión», sin punto) que la consolidada
   arregla por su cuenta, sin corrección oficial: se mantiene el texto
   publicado. Los considerandos corregidos (23, 24, 71 y 80) no tienen contra
   qué cotejarse; se revisaron a mano contra el texto de las correcciones.
3. **LOPDGDD**: API del BOE; para cada precepto, la redacción más reciente
   cuya fecha de vigencia no pase de la fecha de corte (la de la descarga).
   Las notas del BOE («Se modifica el apartado 1 por…») se guardan como
   metadato, no dentro del texto. Preámbulo y firma no se indexan.
4. **Integridad**: el paso `procesar` compara, sin espacios, el texto de cada
   unidad con el de la fuente; si falta o sobra un párrafo, falla. Lo único
   que se altera es la normalización de espacios y la eliminación de las
   llamadas a notas al pie del DO («(1)»).
5. **El repo versiona el corpus procesado** (`data/corpus/unidades.jsonl`,
   ~750 KB, y `fuentes.json` con URL, sha256 de lo descargado, versión,
   fecha de corte y atribución), **no los ficheros descargados**
   (`data/raw/`, ignorado). Las licencias lo permiten con atribución, y así:
   los tests de CI no dependen de la red de terceros, el conjunto de oro de
   la fase 4 se escribe contra un texto fijo y revisable, y cualquier cambio
   de la fuente aparece como un diff.
6. **Detección de cambios en la fuente**: el workflow semanal `Verificar
   fuentes` descarga, procesa y compara con el corpus versionado. No bloquea
   las PR: la disponibilidad de EUR-Lex o el BOE no debe romper el CI normal.
7. **Detalles técnicos**: las peticiones van espaciadas (3 s); el XML se
   analiza con `defusedxml` (es contenido descargado); TLS se verifica con el
   almacén de certificados del sistema (`truststore`), porque el portátil
   tiene una CA raíz propia de inspección TLS y desactivar la verificación no
   es una opción.

### Consecuencias

- El texto del RGPD que se cita es el corregido: el que vale jurídicamente,
  no el del DO original con sus erratas.
- Si la Oficina de Publicaciones publica otra corrección de errores, hay que
  añadirla a mano a `correcciones_rgpd.json`. El cotejo con la consolidada
  lo detecta en los artículos (el workflow semanal falla), pero no en los
  considerandos.
- Una reforma de la LOPDGDD entra en el corpus cuando entra en vigor y se
  vuelve a ejecutar `procesar`; el workflow semanal avisa.
- Cualquier página o respuesta que muestre texto de la LOPDGDD lleva la
  atribución del BOE y la fecha de la última modificación; las del RGPD, la
  de EUR-Lex. Ninguna sugiere carácter oficial.

---

## ADR-004: Troceado por estructura legal y estrategias a comparar

**Fecha:** 2026-12-19
**Estado:** Aceptada

### Contexto

El conjunto de oro (fase 4) dirá en qué artículo está cada respuesta, y la
validez de una cita se comprueba contra lo recuperado. Si un trozo mezcla el
final de un artículo con el principio del siguiente, la cita deja de ser
inequívoca. Además, el tamaño de trozo es una de las variables a comparar.

Tamaños medidos del corpus: el RGPD tiene 367.950 caracteres (99 artículos y
173 considerandos) y la LOPDGDD, 190.925 (98 artículos contando el 53 bis y
46 disposiciones). La unidad más larga es el art. 4 del RGPD (26
definiciones, ~9.200 caracteres).

### Decisión

1. **La unidad citable es el artículo, el considerando o la disposición.**
   Ningún trozo cruza dos unidades, en ninguna estrategia.
2. Las unidades se guardan con sus **apartados**: los `div` numerados del DO
   en el RGPD; en los artículos sin apartados (como el art. 4), cada punto
   «N)» de primer nivel; en la LOPDGDD, los párrafos «N.» consecutivos. Las
   letras «a)» se quedan dentro de su apartado.
3. Cada trozo empieza con una **cabecera** («RGPD, artículo 6 (Licitud del
   tratamiento), apartado 1») que entra en el embedding y en el índice de
   texto. Así un trozo suelto sigue diciendo de dónde es.
4. **Tres estrategias** de partida, todas cargadas a la vez en `trozos`:

   | Estrategia | Regla | Trozos | Mediana | p95 |
   | --- | --- | --- | --- | --- |
   | `apartado-1500` | un trozo por apartado; los de más de 1.500 caracteres se parten por líneas | 1.002 | 498 | 1.495 |
   | `articulo-4000` | la unidad entera; si pasa de 4.000, se parte por apartados juntando los que quepan | 444 | 998 | 3.647 |
   | `ventana-1000-200` | ventanas de 1.000 caracteres con 200 de solape, sin mirar la estructura | 824 | 1.013 | 1.106 |

   (Caracteres de cada trozo con su cabecera; el límite se aplica al
   contenido sin ella.) La ventana fija es la línea base de troceado: si no
   pierde frente a las estructurales, la estructura no aporta.
5. La carga es **idempotente y conservadora**: recargar solo borra los trozos
   cuyo texto cambia (y sus embeddings en cascada), para no recalcular
   vectores sin necesidad.

### Consecuencias

- Toda recuperación se puede citar por unidad; la validez de la cita se
  comprueba con un `id` (`RGPD:art:17`), no con heurísticas sobre el texto.
- Algunos modelos de embeddings truncan la entrada (p. ej. a 512 tokens):
  los trozos de `articulo-4000` pueden pasar de ese límite. Se decide al
  elegir el modelo (fase 3) y, si trunca, se registra en el informe.
- Las estrategias no son definitivas: la fase 4 medirá cuál recupera mejor, y
  se pueden añadir otras sin tocar el esquema.
