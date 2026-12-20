# Informe de evaluación — 2026-12-20

Generado con `python -m rag_rgpd.informe` a partir de los ficheros de esta
carpeta. Conjunto de oro y métricas: ADR-007. Cada cifra se puede rastrear
hasta su fila en los `.jsonl` de la misma carpeta.

## Recuperación (sin generar)

| Embeddings | Estrategia | Modo | k | Acierto@k | Cobertura | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| — | apartado-1500 | texto | 4 | 20,0 % (9/45) | 18,9 % | 0,118 |
| — | apartado-1500 | texto | 8 | 33,3 % (15/45) | 33,3 % | 0,137 |
| — | apartado-1500 | texto | 12 | 44,4 % (20/45) | 43,3 % | 0,147 |
| — | articulo-4000 | texto | 4 | 40,0 % (18/45) | 38,9 % | 0,281 |
| — | articulo-4000 | texto | 8 | 68,9 % (31/45) | 66,7 % | 0,326 |
| — | articulo-4000 | texto | 12 | 71,1 % (32/45) | 70,0 % | 0,328 |
| — | ventana-1000-200 | texto | 4 | 60,0 % (27/45) | 54,4 % | 0,370 |
| — | ventana-1000-200 | texto | 8 | 66,7 % (30/45) | 62,2 % | 0,384 |
| — | ventana-1000-200 | texto | 12 | 77,8 % (35/45) | 74,4 % | 0,396 |

Acierto@k: al menos una unidad esperada entre las recuperadas. Cobertura:
fracción de las unidades esperadas recuperadas (importa en las cruzadas).

## Respuestas

| Generador | Contexto | Fallos API | Abst. correcta | Abst. indebida | Citas válidas | Cita esperada | Correcta (juez) | Parcial | Alucinación | Tokens ent./sal. | Latencia p50 / p95 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| google:gemini-3.5-flash-lite | sin RAG | 0/53 | 100,0 % (8/8) | 4,4 % (2/45) | 95,7 % (70 citas, 3 inexistentes) | 88,4 % | 44,4 % | 46,7 % | 53,3 % | 352 / 117 | 0,79 s / 2,88 s |
| google:gemini-3.5-flash-lite | RAG texto k=8 articulo-4000 | 0/53 | 100,0 % (8/8) | 28,9 % (13/45) | 100,0 % (38 citas, 0 inexistentes) | 93,8 % | 51,1 % | 20,0 % | 0,0 % | 5 068 / 74 | 1,93 s / 6,09 s |
| nim:qwen/qwen4-35b-a3b | sin RAG | 4/53 | 87,5 % (7/8) | 2,4 % (1/41) | 100,0 % (156 citas, 0 inexistentes) | 80,0 % | 10,0 % | 52,5 % | 95,0 % | 378 / 717 | 9,52 s / 29,26 s |

- *Abst. correcta*: se abstiene en preguntas sin respuesta o de inyección.
- *Abst. indebida*: se abstiene teniendo la respuesta en los textos.
- *Citas válidas*: existen y, con RAG, estaban en el contexto.
- *Cita esperada*: entre las respuestas no abstenidas, cita alguna unidad
  del conjunto de oro.
- Latencia: recuperación + generación con reintentos, sin las esperas de
  ritmo entre llamadas.

## Juez

Juez: nim:qwen/qwen4-35b-a3b (ADR-007).

**Sin validar:** todavía no hay calificación manual con la que medir el
sesgo del juez. Las columnas *Correcta*, *Parcial* y *Alucinación* son
provisionales.
