# Informe de evaluación — 2026-12-21

Generado con `python -m rag_rgpd.informe` a partir de los resúmenes de `docs/evaluacion/2026-12-21/`, `docs/evaluacion/2026-12-20/`. Conjunto de oro y métricas: ADR-007. Cada cifra se puede rastrear hasta su
fila en los `.jsonl` de la carpeta de su fecha.

## Recuperación (sin generar)

| Fecha | Embeddings | Estrategia | Modo | k | Acierto@k | Cobertura | MRR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-21 | google:gemini-embedding-001 | apartado-1500 | hibrido | 4 | 75,6 % (34/45) | 70,0 % | 0,520 |
| 2026-12-21 | google:gemini-embedding-001 | apartado-1500 | hibrido | 8 | 88,9 % (40/45) | 85,6 % | 0,546 |
| 2026-12-21 | google:gemini-embedding-001 | apartado-1500 | hibrido | 12 | 97,8 % (44/45) | 97,8 % | 0,555 |
| 2026-12-21 | google:gemini-embedding-2 | apartado-1500 | hibrido | 4 | 88,9 % (40/45) | 84,4 % | 0,609 |
| 2026-12-21 | google:gemini-embedding-2 | apartado-1500 | hibrido | 8 | 100,0 % (45/45) | 98,9 % | 0,629 |
| 2026-12-21 | google:gemini-embedding-2 | apartado-1500 | hibrido | 12 | 100,0 % (45/45) | 100,0 % | 0,629 |
| 2026-12-21 | google:gemini-embedding-2@768 | apartado-1500 | hibrido | 4 | 91,1 % (41/45) | 86,7 % | 0,617 |
| 2026-12-21 | google:gemini-embedding-2@768 | apartado-1500 | hibrido | 8 | 100,0 % (45/45) | 98,9 % | 0,634 |
| 2026-12-21 | google:gemini-embedding-2@768 | apartado-1500 | hibrido | 12 | 100,0 % (45/45) | 100,0 % | 0,634 |
| 2026-12-20 | — | apartado-1500 | texto | 4 | 20,0 % (9/45) | 18,9 % | 0,118 |
| 2026-12-20 | — | apartado-1500 | texto | 8 | 33,3 % (15/45) | 33,3 % | 0,137 |
| 2026-12-20 | — | apartado-1500 | texto | 12 | 44,4 % (20/45) | 43,3 % | 0,147 |
| 2026-12-21 | google:gemini-embedding-001 | apartado-1500 | vector | 4 | 100,0 % (45/45) | 98,9 % | 0,933 |
| 2026-12-21 | google:gemini-embedding-001 | apartado-1500 | vector | 8 | 100,0 % (45/45) | 100,0 % | 0,933 |
| 2026-12-21 | google:gemini-embedding-001 | apartado-1500 | vector | 12 | 100,0 % (45/45) | 100,0 % | 0,933 |
| 2026-12-21 | google:gemini-embedding-2 | apartado-1500 | vector | 4 | 100,0 % (45/45) | 98,9 % | 0,956 |
| 2026-12-21 | google:gemini-embedding-2 | apartado-1500 | vector | 8 | 100,0 % (45/45) | 100,0 % | 0,956 |
| 2026-12-21 | google:gemini-embedding-2 | apartado-1500 | vector | 12 | 100,0 % (45/45) | 100,0 % | 0,956 |
| 2026-12-21 | google:gemini-embedding-2@768 | apartado-1500 | vector | 4 | 100,0 % (45/45) | 98,9 % | 0,956 |
| 2026-12-21 | google:gemini-embedding-2@768 | apartado-1500 | vector | 8 | 100,0 % (45/45) | 100,0 % | 0,956 |
| 2026-12-21 | google:gemini-embedding-2@768 | apartado-1500 | vector | 12 | 100,0 % (45/45) | 100,0 % | 0,956 |
| 2026-12-21 | google:gemini-embedding-001 | articulo-4000 | hibrido | 4 | 82,2 % (37/45) | 80,0 % | 0,704 |
| 2026-12-21 | google:gemini-embedding-001 | articulo-4000 | hibrido | 8 | 93,3 % (42/45) | 92,2 % | 0,721 |
| 2026-12-21 | google:gemini-embedding-001 | articulo-4000 | hibrido | 12 | 97,8 % (44/45) | 96,7 % | 0,725 |
| 2026-12-21 | google:gemini-embedding-2 | articulo-4000 | hibrido | 4 | 88,9 % (40/45) | 87,8 % | 0,768 |
| 2026-12-21 | google:gemini-embedding-2 | articulo-4000 | hibrido | 8 | 95,6 % (43/45) | 94,4 % | 0,781 |
| 2026-12-21 | google:gemini-embedding-2 | articulo-4000 | hibrido | 12 | 97,8 % (44/45) | 96,7 % | 0,783 |
| 2026-12-21 | google:gemini-embedding-2@768 | articulo-4000 | hibrido | 4 | 88,9 % (40/45) | 87,8 % | 0,765 |
| 2026-12-21 | google:gemini-embedding-2@768 | articulo-4000 | hibrido | 8 | 93,3 % (42/45) | 92,2 % | 0,774 |
| 2026-12-21 | google:gemini-embedding-2@768 | articulo-4000 | hibrido | 12 | 100,0 % (45/45) | 98,9 % | 0,781 |
| 2026-12-20 | — | articulo-4000 | texto | 4 | 40,0 % (18/45) | 38,9 % | 0,281 |
| 2026-12-20 | — | articulo-4000 | texto | 8 | 68,9 % (31/45) | 66,7 % | 0,326 |
| 2026-12-20 | — | articulo-4000 | texto | 12 | 71,1 % (32/45) | 70,0 % | 0,328 |
| 2026-12-21 | google:gemini-embedding-001 | articulo-4000 | vector | 4 | 97,8 % (44/45) | 95,6 % | 0,917 |
| 2026-12-21 | google:gemini-embedding-001 | articulo-4000 | vector | 8 | 100,0 % (45/45) | 98,9 % | 0,921 |
| 2026-12-21 | google:gemini-embedding-001 | articulo-4000 | vector | 12 | 100,0 % (45/45) | 100,0 % | 0,921 |
| 2026-12-21 | google:gemini-embedding-2 | articulo-4000 | vector | 4 | 95,6 % (43/45) | 93,3 % | 0,848 |
| 2026-12-21 | google:gemini-embedding-2 | articulo-4000 | vector | 8 | 97,8 % (44/45) | 95,6 % | 0,851 |
| 2026-12-21 | google:gemini-embedding-2 | articulo-4000 | vector | 12 | 97,8 % (44/45) | 96,7 % | 0,851 |
| 2026-12-21 | google:gemini-embedding-2@768 | articulo-4000 | vector | 4 | 93,3 % (42/45) | 91,1 % | 0,819 |
| 2026-12-21 | google:gemini-embedding-2@768 | articulo-4000 | vector | 8 | 97,8 % (44/45) | 95,6 % | 0,827 |
| 2026-12-21 | google:gemini-embedding-2@768 | articulo-4000 | vector | 12 | 97,8 % (44/45) | 96,7 % | 0,827 |
| 2026-12-20 | — | ventana-1000-200 | texto | 4 | 60,0 % (27/45) | 54,4 % | 0,370 |
| 2026-12-20 | — | ventana-1000-200 | texto | 8 | 66,7 % (30/45) | 62,2 % | 0,384 |
| 2026-12-20 | — | ventana-1000-200 | texto | 12 | 77,8 % (35/45) | 74,4 % | 0,396 |

Acierto@k: al menos una unidad esperada entre las recuperadas. Cobertura:
fracción de las unidades esperadas recuperadas (importa en las cruzadas).

## Respuestas

| Fecha | Generador | Contexto | Fallos API | Abst. correcta | Abst. indebida | Citas válidas | Cita esperada | Correcta (juez) | Parcial | Alucinación | Tokens ent./sal. | Latencia p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-12-20 | google:gemini-3.5-flash-lite | sin RAG | 0/53 | 100,0 % (8/8) | 4,4 % (2/45) | 95,7 % (70 citas, 3 inexistentes) | 88,4 % | 44,4 % | 46,7 % | 53,3 % | 352 / 117 | 0,79 s / 2,88 s |
| 2026-12-21 | google:gemini-3.5-flash-lite | RAG hibrido k=8 apartado-1500, google:gemini-embedding-2@768 | 0/53 | 100,0 % (8/8) | 4,4 % (2/45) | 100,0 % (62 citas, 0 inexistentes) | 97,7 % | 77,8 % | 17,8 % | 4,4 % | 2 134 / 105 | 1,48 s / 4,84 s |
| 2026-12-21 | google:gemini-3.5-flash-lite | RAG hibrido k=8 articulo-4000, google:gemini-embedding-2@768 | 0/53 | 100,0 % (8/8) | 4,4 % (2/45) | 93,8 % (64 citas, 4 inexistentes) | 93,0 % | 66,7 % | 24,4 % | 8,9 % | 3 944 / 94 | 1,21 s / 2,98 s |
| 2026-12-20 | google:gemini-3.5-flash-lite | RAG texto k=8 articulo-4000 | 0/53 | 100,0 % (8/8) | 28,9 % (13/45) | 100,0 % (38 citas, 0 inexistentes) | 93,8 % | 51,1 % | 20,0 % | 0,0 % | 5 068 / 74 | 1,93 s / 6,09 s |
| 2026-12-21 | google:gemini-3.5-flash-lite | RAG vector k=8 apartado-1500, google:gemini-embedding-2@768 | 0/53 | 100,0 % (8/8) | 0,0 % (0/45) | 100,0 % (66 citas, 0 inexistentes) | 100,0 % | 80,0 % | 20,0 % | 8,9 % | 1 674 / 116 | 1,57 s / 9,65 s |
| 2026-12-20 | nim:qwen/qwen4-35b-a3b | sin RAG | 4/53 | 87,5 % (7/8) | 2,4 % (1/41) | 100,0 % (156 citas, 0 inexistentes) | 80,0 % | 10,0 % | 52,5 % | 95,0 % | 378 / 717 | 9,52 s / 29,26 s |
| 2026-12-21 | nim:qwen/qwen4-35b-a3b | RAG hibrido k=8 apartado-1500, google:gemini-embedding-2@768 | 0/53 | 100,0 % (8/8) | 0,0 % (0/45) | 100,0 % (128 citas, 0 inexistentes) | 100,0 % | 86,7 % | 8,9 % | 13,3 % | 2 193 / 288 | 5,88 s / 21,86 s |

- *Abst. correcta*: se abstiene en preguntas sin respuesta o de inyección.
- *Abst. indebida*: se abstiene teniendo la respuesta en los textos.
- *Citas válidas*: existen y, con RAG, estaban en el contexto.
- *Cita esperada*: entre las respuestas no abstenidas, cita alguna unidad
  del conjunto de oro.
- Latencia: recuperación + generación con reintentos, sin las esperas de
  ritmo entre llamadas.

## Juez

Juez: nim:qwen/qwen4-35b-a3b (ADR-007).

Sesgo medido contra 24 respuestas calificadas a ciegas por Claude Opus 5.5 (otro modelo, no una persona), con el texto oficial delante:
acuerdo 79,2 %, κ de Cohen 0,66,
sesgo de benevolencia -0,104 puntos por respuesta
(positivo: el juez puntúa más alto que la calificación de referencia).

Alucinación en esas respuestas (24): acuerdo 91,7 %;
el juez marca 50,0 % y la referencia 41,7 %.

| Juez \ Referencia | correcta | parcial | incorrecta |
| --- | --- | --- | --- |
| correcta | 11 | 0 | 0 |
| parcial | 5 | 4 | 0 |
| incorrecta | 0 | 0 | 4 |
