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

La demo pública enseña las respuestas grabadas en la evaluación, sin RAG y con
RAG: <https://carlosfuentesdev.github.io/rag-rgpd-eval/>. Hay además una demo en vivo para
uso local.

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

Evaluación final del 21-12-2026, junto con las medidas del día anterior (línea
base sin RAG y búsqueda léxica). Informe completo, versionado por fecha, en
`docs/evaluacion/2026-12-21/informe.md`.

**Recuperación** (acierto@k sobre las 45 preguntas con respuesta). Los modelos
de embeddings se abrevian: `001` es `gemini-embedding-001`, `2` es
`gemini-embedding-2` (3.072 dimensiones) y `2@768`, el mismo a 768:

| Estrategia | Modo | k = 4 | k = 8 | k = 12 | MRR (k = 8) |
| --- | --- | --- | --- | --- | --- |
| apartado-1500 | léxica | 20,0 % (9/45) | 33,3 % (15/45) | 44,4 % (20/45) | 0,137 |
| apartado-1500 | híbrida, 001 | 75,6 % (34/45) | 88,9 % (40/45) | 97,8 % (44/45) | 0,546 |
| apartado-1500 | híbrida, 2 | 88,9 % (40/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,629 |
| apartado-1500 | híbrida, 2@768 | 91,1 % (41/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,634 |
| apartado-1500 | vectorial, 001 | 100,0 % (45/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,933 |
| apartado-1500 | vectorial, 2 | 100,0 % (45/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,956 |
| apartado-1500 | vectorial, 2@768 | 100,0 % (45/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,956 |
| articulo-4000 | léxica | 40,0 % (18/45) | 68,9 % (31/45) | 71,1 % (32/45) | 0,326 |
| articulo-4000 | híbrida, 001 | 82,2 % (37/45) | 93,3 % (42/45) | 97,8 % (44/45) | 0,721 |
| articulo-4000 | híbrida, 2 | 88,9 % (40/45) | 95,6 % (43/45) | 97,8 % (44/45) | 0,781 |
| articulo-4000 | híbrida, 2@768 | 88,9 % (40/45) | 93,3 % (42/45) | 100,0 % (45/45) | 0,774 |
| articulo-4000 | vectorial, 001 | 97,8 % (44/45) | 100,0 % (45/45) | 100,0 % (45/45) | 0,921 |
| articulo-4000 | vectorial, 2 | 95,6 % (43/45) | 97,8 % (44/45) | 97,8 % (44/45) | 0,851 |
| articulo-4000 | vectorial, 2@768 | 93,3 % (42/45) | 97,8 % (44/45) | 97,8 % (44/45) | 0,827 |
| ventana-1000-200 | léxica | 60,0 % (27/45) | 66,7 % (30/45) | 77,8 % (35/45) | 0,384 |

`ventana-1000-200` no se ha evaluado con vectores: su índice no estaba
completo.

**Respuestas** (k = 8; las híbridas y la vectorial, con
`gemini-embedding-2@768`, la mejor configuración híbrida a k = 8). La corrección y la alucinación las da el juez:

| Configuración | Abst. correcta | Abst. indebida | Citas válidas | Correcta | Alucinación | p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- |
| flash-lite sin RAG | 8/8 | 2/45 | 95,7 % (3 de 70 inexistentes) | 44,4 % (20/45) | 53,3 % (24/45) | 0,79 / 2,88 s |
| flash-lite, RAG léxico, articulo-4000 | 8/8 | 13/45 | 100 % (38) | 51,1 % (23/45) | 0,0 % (0/45) | 1,93 / 6,09 s |
| **flash-lite, RAG híbrido, apartado-1500** | 8/8 | 2/45 | 100 % (62) | **77,8 % (35/45)** | **4,4 % (2/45)** | 1,48 / 4,84 s |
| flash-lite, RAG vectorial, apartado-1500 | 8/8 | 0/45 | 100 % (66) | 80,0 % (36/45) | 8,9 % (4/45) | 1,57 / 9,65 s |
| flash-lite, RAG híbrido, articulo-4000 | 8/8 | 2/45 | 93,8 % (4 de 64 inexistentes) | 66,7 % (30/45) | 8,9 % (4/45) | 1,21 / 2,98 s |
| qwen sin RAG (4/53 fallos de API) | 7/8 | 1/41 | 100 % (156) | 10,0 % (4/40) | 95,0 % (38/40) | 9,52 / 29,26 s |
| qwen, RAG híbrido, apartado-1500 | 8/8 | 0/45 | 100 % (128) | 86,7 % (39/45) | 13,3 % (6/45) | 5,88 / 21,86 s |

# Discusión

- **Sin contexto, los modelos inventan.** Sin RAG, `flash-lite` tiene
  afirmaciones no respaldadas en el 53,3 % de las respuestas y `qwen` en el
  95,0 %. Las citas existen casi siempre; lo que falla es que el artículo
  citado no dice lo que se le atribuye.
- **El RAG híbrido mejora claramente la línea base.** Con el mismo generador,
  las respuestas correctas pasan de 20 a 35 de 45, y las que tienen alguna
  alucinación, de 24 a 2.
- **Menos abstenciones a cambio de algún error.** El RAG léxico no tuvo
  alucinaciones, pero se abstuvo sin motivo en 13 de 45 preguntas; en 12 de
  ellas la búsqueda no trajo ninguna unidad esperada. El híbrido se abstiene
  sin motivo en 2 y alucina en otras 2.
- **La búsqueda solo vectorial recupera mejor que la híbrida**, en contra de
  lo que se supuso al diseñar el sistema (ADR-006). Con `apartado-1500` acierta
  en las 45 preguntas ya con k = 4, y su MRR es de 0,956 frente a 0,634. La
  lista léxica es floja en este corpus y, al fusionarla con el mismo peso,
  desplaza trozos buenos.
- **Pero recuperar mejor no da respuestas claramente mejores.** Con la búsqueda
  vectorial hay 36 respuestas correctas frente a 35, y ninguna abstención
  indebida frente a 2, pero 4 respuestas con alguna alucinación frente a 2.
  Son diferencias de una o dos preguntas, no concluyentes. La demo mantiene la
  híbrida (ADR-011).
- **Tener la evidencia tampoco basta.** De las 4 alucinaciones de la
  configuración vectorial, solo en una faltaba parte de la evidencia. En las
  otras 3 el modelo la tenía delante y añadió de más: por ejemplo, extendió a
  todas las excepciones del artículo 22 del RGPD unas garantías que el
  apartado 3 limita a dos de ellas.
- **Acertar el artículo no basta.** El acierto@k se mide por artículo, no por
  apartado. Se comprobó aparte si las evidencias literales del conjunto de oro
  llegaban al modelo: con la híbrida llegan completas en 41 de 45 preguntas y
  con la vectorial, en 44. Las 4 que fallan con la híbrida son justo las 2
  alucinaciones y las 2 abstenciones indebidas de esa configuración.
- **Los trozos pequeños dan mejores respuestas** con `flash-lite`: 35 correctas
  con `apartado-1500` y 30 con `articulo-4000`, con casi la mitad de tokens de
  entrada (2.134 frente a 3.944 de media). Son solo 5 preguntas de diferencia.
- **Un fallo de formato cuenta como alucinación.** Las 4 citas inexistentes de
  `articulo-4000` salen de una sola respuesta, que citó apartados
  (`RGPD:art:20-1`) en vez del artículo. La regla se mantiene tal cual.
- **La comparación entre generadores no es concluyente.** `qwen` tiene más
  respuestas correctas (39 de 45) y más alucinaciones (6 de 45), pero el juez
  es el mismo modelo: se juzga a sí mismo.
- **Las abstenciones correctas son robustas:** el generador principal se
  abstiene en las 8 preguntas sin respuesta o de inyección en todas las
  configuraciones.

# Conclusiones

1. **El RAG aporta una mejora grande y medida.** Con el mismo generador, las
   respuestas correctas pasan del 44,4 % al 77,8 % y las que tienen alguna
   alucinación, del 53,3 % al 4,4 %. Con las dos búsquedas que usan vectores
   y `apartado-1500`, todas las citas son válidas.
2. **No elimina los errores.** Quedan respuestas parciales y alguna afirmación
   que el texto oficial no respalda, incluso con el artículo correcto delante.
   Por eso cada respuesta enlaza su fuente y el sistema no sustituye a un
   profesional.
3. **Medir cambió lo que se creía.** La búsqueda híbrida, elegida por diseño,
   recupera peor que la vectorial sola. Y esa ventaja al recuperar no se
   tradujo en respuestas claramente mejores.
4. **Se puede hacer sin coste**, con niveles gratuitos, a cambio de cuotas
   diarias y latencias variables que hay que respetar.

# Seguridad y demo

Hay dos demos.

**La pública** es una web estática con las 53 preguntas de la evaluación. Para
cada una muestra lo que respondió el mismo modelo sin RAG y con RAG, el
fragmento oficial, las citas enlazadas y el veredicto del juez, también cuando
falla. No admite preguntas nuevas y no usa claves, base de datos ni cookies.

Se eligió así porque las condiciones de la API de Gemini, consultadas el
21-12-2026, exigen los servicios de pago para ofrecer una aplicación a usuarios
del Espacio Económico Europeo, y este proyecto tiene coste cero (ADR-012).

**La que responde en vivo** (FastAPI) se usa en local. Se diseñó para poder
exponerse en público (ADR-008), con estas protecciones:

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
| 010 | Configuración final de la demo a partir de la evaluación |
| 011 | La demo sigue siendo híbrida tras medir las respuestas con búsqueda vectorial |
| 012 | Demo pública con respuestas grabadas |

# Limitaciones

- 53 preguntas son pocas: una pregunta mueve las tasas más de 2 puntos, y
  las diferencias pequeñas entre configuraciones no son concluyentes.
- Las preguntas las escribió el mismo equipo que construye el sistema: hay
  sesgo de autor.
- El sesgo del juez se midió contra otro LLM, no contra una persona, y solo
  con respuestas sin RAG y con RAG léxico.
- El juez es el mismo modelo que el generador alternativo.
- Cada configuración se midió una sola vez: no se conoce la variación entre
  ejecuciones.
- Solo dos normas, en español; sin jurisprudencia ni guías de la AEPD.
- El texto consolidado del BOE es informativo y no tiene valor jurídico.
- **No es asesoría jurídica.**

# Trabajo futuro

- Calificación humana de la hoja de sesgo.
- Repetir cada configuración varias veces para medir su variación, y probar la
  híbrida con menos peso para la parte léxica.
- Medir la recuperación por apartado, no solo por artículo.
- Evaluar `ventana-1000-200` con vectores.
- Reordenación (*reranking*) de los fragmentos recuperados.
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
