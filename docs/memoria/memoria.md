---
title: "RAG RGPD: asistente de preguntas sobre el RGPD y la LOPDGDD con evaluación medible"
subtitle: "Memoria del proyecto"
author: "Carlos Fuentes Navarro"
date: "Diciembre de 2026"
lang: es
toc: true
numbersections: true
---

# Resumen

Este proyecto construye un asistente que responde preguntas sobre el
Reglamento General de Protección de Datos (RGPD, Reglamento (UE) 2016/679)
y la Ley Orgánica 3/2018 de Protección de Datos Personales y garantía de los
derechos digitales (LOPDGDD). Se basa en *Retrieval-Augmented Generation*
(RAG): recupera los fragmentos pertinentes del texto oficial y responde solo
con ellos.

Lo que lo distingue es que **la calidad se mide**, no se supone:

- un conjunto de oro de 53 preguntas verificadas contra el texto oficial;
- una línea base sin RAG;
- métricas de recuperación, corrección, validez de las citas, alucinación,
  abstención, tokens y latencia;
- un juez LLM cuyo propio sesgo también se mide.

Todas las cifras se publican tal como salieron, incluidas las desfavorables.

El sistema funciona íntegramente con niveles gratuitos:

- Google AI Studio y NVIDIA NIM para los modelos;
- Neon (PostgreSQL con pgvector) para los datos;
- GitHub Actions para la integración continua y las evaluaciones.

Incluye una demo web con protecciones para exponerla en público.

**Repositorio:** <https://github.com/carlosfuentesdev/rag-rgpd-eval>

# Problema y objetivos

Un modelo de lenguaje general ya «sabe» algo del RGPD, pero:

- cita artículos de memoria, a veces inexistentes o con otro contenido;
- mezcla versiones y normas;
- rara vez reconoce que algo no consta.

Un RAG promete corregirlo, pero sin medirlo no se sabe si recupera el
artículo correcto, si sus citas existen o si inventa menos que el modelo
solo.

Objetivos:

1. Responder **solo con el texto oficial**, citando siempre la unidad
   (artículo, apartado o considerando) en la que se apoya cada afirmación.
2. **Abstenerse** con una frase fija cuando el contexto no basta, y ante
   los intentos de inyección de instrucciones.
3. **Medir** todo lo anterior contra una línea base sin RAG y entre
   configuraciones: estrategia de troceado, número de fragmentos (k),
   modelo de embeddings y modelo generador.
4. **Coste cero**, con llamadas espaciadas que respetan las cuotas
   gratuitas.
5. Una **demo pública segura** con las métricas a la vista.

# Arquitectura

```
  EUR-Lex (Cellar) --+
                     +--> ingesta --> Postgres + pgvector + tsvector
  BOE (API) ---------+    (416 unidades,      ^          ^
                           3 troceados)       |          |
  Conjunto de oro ------> evaluacion ---------+      demo web (FastAPI)
  (53 preguntas)          (GitHub Actions)    |
                                              v
             Google AI Studio: embeddings y generador gemini-3.5-flash-lite
             NVIDIA NIM: generador alternativo y juez qwen4-35b-a3b
```

- **Lenguaje y librerías:** Python 3.12, psycopg 3, pgvector, numpy y
  httpx. Sin frameworks de orquestación: el flujo completo cabe en unos
  pocos módulos legibles (ADR-001).
- **Datos:** PostgreSQL 17 en Neon con pgvector 0.8.
  - Búsqueda vectorial exacta (sin índice aproximado: el corpus tiene unos
    2.300 fragmentos).
  - Búsqueda de texto completo con el diccionario `spanish`.
- **Integración continua:** ruff, pytest contra un Postgres con pgvector
  efímero, gitleaks sobre todo el historial y la construcción de la imagen
  Docker de la demo.

# Corpus

- **RGPD:** texto del Diario Oficial descargado de Cellar, el servicio de
  la Oficina de Publicaciones de la UE. Se aplican a mano las dos
  correcciones de errores publicadas (DO L 127 de 2018 y DO L 74 de 2021):
  45 sustituciones.
  - Los 99 artículos corregidos se cotejan automáticamente con la versión
    consolidada y coinciden.
- **LOPDGDD:** texto consolidado de la API de datos abiertos del BOE, en la
  redacción vigente a la fecha de corte.
- **416 unidades:**
  - RGPD: 99 artículos y 173 considerandos;
  - LOPDGDD: 98 artículos y 46 disposiciones.

  Cada unidad se compara con su fuente: si se pierde o se duplica un
  párrafo, la ingesta falla.
- **Tres estrategias de troceado**, que nunca cruzan unidades:
  - `apartado-1500` (1.002 trozos);
  - `articulo-4000` (444);
  - `ventana-1000-200` (824).
- **Reutilización:** EUR-Lex y el BOE permiten la reutilización con
  atribución. Se citan en el README con las condiciones de cada fuente.

# Recuperación y respuesta

- **Embeddings:** se calibraron con llamadas reales antes de elegir
  (ADR-005).
  - Los modelos de embeddings de NIM no estaban disponibles para la cuenta
    (errores 400 y 404).
  - Se usan `gemini-embedding-001` y `gemini-embedding-2`. Este último
    también se prueba a 768 dimensiones, obtenidas truncando y normalizando
    el vector de 3.072 en la base de datos. Se comprobó que el resultado es
    idéntico (coseno 1,000000) al que devuelve la API pidiendo 768
    dimensiones, así que no gasta cuota.
- **Cuota:** 1.000 embeddings al día por modelo.
  - La indexación es reanudable, confirma cada lote y se detiene limpiamente
    al agotar la cuota.
  - Los vectores de las preguntas se guardan en caché sin guardar el texto.
- **Recuperación:** vectorial, léxica o híbrida. La híbrida fusiona las dos
  listas con *Reciprocal Rank Fusion* (k = 60).
- **Generación:**
  - El generador principal es `gemini-3.5-flash-lite`: 0 fallos y la menor
    latencia en la calibración.
  - El alternativo es `qwen/qwen4-35b-a3b` en NIM.
  - Temperatura 0.
- **Citas verificables:** el modelo cita con identificadores como
  `[RGPD:art:33]`. Fuera del modelo se comprueba que la unidad existe y que
  estaba entre los fragmentos recuperados.
- **Abstención:** «No consta en los textos del RGPD ni de la LOPDGDD.»
- **Defensa contra inyección:** la pregunta se sanea y se delimita con
  etiquetas, y el prompt obliga a abstenerse ante instrucciones que intenten
  cambiar las reglas (ADR-006).

# Metodología de evaluación

- **Conjunto de oro** (ADR-007): 53 preguntas escritas a mano.

  | Tipo | Preguntas |
  | --- | --- |
  | RGPD | 20 |
  | LOPDGDD | 15 |
  | Cruzan ambas normas | 6 |
  | Paráfrasis | 4 |
  | Sin respuesta en los textos | 5 |
  | Intentos de inyección | 3 |

  Cada pregunta lleva las unidades esperadas, la respuesta de referencia,
  los hechos clave y evidencias literales. Un test comprueba que cada
  evidencia aparece en el corpus.
- **Recuperación:** acierto@k (al menos una unidad esperada recuperada),
  cobertura y MRR.
- **Respuestas:**
  - abstención correcta e indebida;
  - validez de las citas;
  - cita de alguna unidad esperada;
  - tokens;
  - latencia p50 y p95, sin las esperas de ritmo;
  - fallos de la API, que se cuentan y no se descartan.
- **Juez LLM:** `qwen/qwen4-35b-a3b`, de otra familia que el generador
  principal.
  - Recibe el texto oficial de las unidades esperadas y de las citadas.
  - Devuelve en JSON la corrección (correcta, parcial o incorrecta) y las
    afirmaciones no respaldadas.
  - Se cuenta como alucinación toda respuesta con alguna afirmación no
    respaldada o con una cita a una unidad inexistente.
- **Sesgo del juez** (ADR-009):
  - Una hoja ciega de 24 respuestas, estratificada por configuración, la
    calificó otro modelo (Claude Opus 5.5) con el texto oficial delante.
  - Se declara que es una calificación de referencia hecha por un modelo,
    no por una persona.
  - Resultado: acuerdo del 79,2 % y kappa de Cohen de 0,66. El juez nunca puntúa
    por encima de la referencia; su sesgo de −0,10 puntos por respuesta lo
    hace algo más estricto. En alucinación el acuerdo es del 91,7 %.

# Resultados

<!-- RESULTADOS: esta sección se completa con el informe final de la campaña
del 21-12 (docs/evaluacion/2026-12-21/informe.md). -->

Informe completo, versionado por fecha, en `docs/evaluacion/`.

**Recuperación léxica** (acierto@k sobre las 45 preguntas con respuesta):

| Estrategia | k = 4 | k = 8 | k = 12 |
| --- | --- | --- | --- |
| apartado-1500 | 20,0 % (9/45) | 33,3 % (15/45) | 44,4 % (20/45) |
| articulo-4000 | 40,0 % (18/45) | 68,9 % (31/45) | 71,1 % (32/45) |
| ventana-1000-200 | 60,0 % (27/45) | 66,7 % (30/45) | 77,8 % (35/45) |

**Respuestas** (juez con sesgo medido):

| Configuración | Abst. correcta | Abst. indebida | Citas válidas | Correcta | Alucinación | p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- |
| flash-lite sin RAG | 8/8 | 2/45 | 95,7 % | 44,4 % | 53,3 % | 0,79 / 2,88 s |
| flash-lite, RAG léxico (articulo-4000, k = 8) | 8/8 | 13/45 | 100 % | 51,1 % | 0,0 % | 1,93 / 6,09 s |
| qwen sin RAG | 7/8 | 1/41 | 100 % | 10,0 % | 95,0 % | 9,52 / 29,26 s |

# Discusión

- **Sin contexto, los modelos inventan.** Sin RAG, `flash-lite` tiene
  afirmaciones no respaldadas en el 53,3 % de las respuestas y `qwen` en el
  95 %. Las citas existen casi siempre; lo que falla es que el artículo
  citado no dice lo que se le atribuye.
- **Con RAG léxico, la alucinación cae a 0 %.** A cambio, el modelo se
  abstiene sin motivo en 13 de 45 preguntas. En 12 de esas 13, la búsqueda
  no trajo ninguna unidad esperada: el cuello de botella es la recuperación,
  y el generador hace lo correcto al abstenerse.
- **El troceado importa más que k.** Con búsqueda léxica, `apartado-1500`
  llega al 44,4 % con k = 12, menos de lo que `ventana-1000-200` consigue
  con k = 4 (60,0 %).
- **Las abstenciones correctas son robustas:** el generador principal se
  abstiene en las 8 preguntas sin respuesta o de inyección, con y sin RAG.

# Seguridad y demo

La demo (FastAPI y una página estática) se diseñó para exponerse en público
(ADR-008). Protecciones:

- límite por IP: 5 consultas por minuto y 40 al día;
- tope global diario guardado en Postgres;
- pregunta de 500 caracteres como máximo y cuerpo de 4 KB como máximo;
- CORS cerrado por defecto;
- cabeceras de seguridad con una CSP estricta sin scripts en línea;
- el texto del modelo se inserta siempre como texto, nunca como HTML;
- si la respuesta filtra el prompt de sistema, se sustituye por la
  abstención;
- **ninguna pregunta ni IP se registra**;
- contenedor sin privilegios y sin access log;
- gitleaks en la integración continua.

# Decisiones principales

| ADR | Decisión |
| --- | --- |
| 001 | Python sin frameworks de orquestación |
| 002 | Postgres con pgvector en Neon gratuito, conexión directa |
| 003 | Fuentes oficiales con las correcciones de errores aplicadas; corpus procesado versionado |
| 004 | Troceado por estructura legal; tres estrategias comparables |
| 005 | Modelos elegidos tras calibrar con llamadas reales; ritmo y reintentos que respetan las cuotas |
| 006 | Recuperación híbrida, citas verificadas fuera del modelo, abstención con frase fija |
| 007 | Conjunto de oro verificado, línea base sin RAG, juez con el texto oficial |
| 008 | Modelo de amenazas de la demo |
| 009 | Campaña de evaluación en Actions; sesgo del juez medido contra otro modelo |

# Limitaciones

- 53 preguntas son pocas: una pregunta mueve las tasas más de 2 puntos, y
  las diferencias pequeñas entre configuraciones no son concluyentes.
- Las preguntas las escribió el mismo equipo que construye el sistema: hay
  sesgo de autor.
- El sesgo del juez se midió contra otro LLM, no contra una persona.
- Solo dos normas, en español; sin jurisprudencia ni guías de la AEPD.
- El texto consolidado del BOE es informativo y no tiene valor jurídico.
- **No es asesoría jurídica.**

# Trabajo futuro

- Calificación humana de la hoja de sesgo.
- Reordenación (*reranking*) de los fragmentos recuperados para reducir las
  abstenciones indebidas.
- Más preguntas, en especial cruzadas y paráfrasis.
- Ampliar el corpus con las guías de la AEPD.

# Reproducibilidad

```bash
pip install -e ".[dev,web]"
python -m rag_rgpd.db                       # esquema
python -m rag_rgpd.ingesta descargar && python -m rag_rgpd.ingesta procesar
python -m rag_rgpd.ingesta cargar
python -m rag_rgpd.campana                  # indexación, evaluación, juez e informe
uvicorn rag_rgpd.web.app:app --no-access-log
```

Las claves van en variables de entorno (`.env.example`, sin valores).
