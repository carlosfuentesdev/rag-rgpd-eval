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
