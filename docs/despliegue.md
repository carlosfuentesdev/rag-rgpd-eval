# Guía de despliegue de las demos

Hay dos demos:

| Demo | Qué hace | Dónde |
| --- | --- | --- |
| **Grabada** (pública, ADR-012) | Enseña las 53 preguntas de la evaluación, con las respuestas sin RAG y con RAG | GitHub Pages: <https://carlosfuentesdev.github.io/rag-rgpd-eval/> |
| **En vivo** (ADR-008) | Responde a cualquier pregunta con la API de Google | En local |

## 1. Demo grabada

Es una web estática: no usa claves, base de datos ni modelos.

1. **Activar Pages una sola vez.** En GitHub, *Settings → Pages → Build and
   deployment → Source: GitHub Actions*.
2. **Publicar.** El flujo «Demo grabada» (`.github/workflows/demo.yml`) se lanza
   al cambiar la demo en `main` y también a mano.
3. **Verla en local:**

   ```bash
   python -m rag_rgpd.demo_grabada _site
   python -m http.server 8766 --bind 127.0.0.1 --directory _site
   ```

Tras una evaluación nueva, cambia las fechas y los nombres de fichero de
`CONFIGURACIONES` en `src/rag_rgpd/demo_grabada.py`.

Comprobaciones tras publicar:

- [ ] La página muestra el aviso de respuestas grabadas y el de «no es asesoría
  jurídica».
- [ ] La tabla da las mismas cifras que el último informe.
- [ ] Los enlaces de las citas abren EUR-Lex o el BOE.

## 2. Demo en vivo

> **No la abras al público con las claves gratuitas.** Las condiciones de la API
> de Gemini exigen los servicios de pago para ofrecer una aplicación a usuarios
> del Espacio Económico Europeo, Suiza o el Reino Unido, y el acceso gratuito de
> NVIDIA es solo para desarrollo y pruebas (ADR-012, consultado el 21-12-2026).
> Las condiciones cambian: vuelve a leerlas antes de desplegar.

Con una clave de pago se puede desplegar como contenedor (`Dockerfile`), que
sirve la página y la API en un solo proceso. No está preparada para varias
instancias ni para funciones *serverless*: el límite por IP vive en memoria.

### Antes de desplegar

1. **La base de datos ya está lista** (Neon, ADR-002). Aplica la migración
   de la demo, que crea la tabla `demo_uso`:

   ```bash
   python -m rag_rgpd.db
   ```

2. **El índice tiene que estar completo** para la configuración de la demo:
   `apartado-1500` con `gemini-embedding-2@768` (ADR-010). Compruébalo con el resumen
   del flujo «Indexar embeddings» o con:

   ```sql
   SELECT count(*) FROM trozos t
   WHERE t.estrategia = 'apartado-1500' AND NOT EXISTS (
     SELECT 1 FROM embeddings e
     WHERE e.trozo_id = t.id AND e.modelo = 'google:gemini-embedding-2@768');
   -- debe dar 0
   ```

3. **Variables de entorno del hosting.** Se ponen en el panel del proveedor,
   nunca en el repositorio ni en la imagen.

   | Variable | Valor |
   | --- | --- |
   | `DATABASE_URL` | la de Neon (conexión directa, `sslmode=require`) |
   | `GOOGLE_AI_STUDIO_API_KEY` | clave de Google AI Studio; de un proyecto con facturación si se abre al público |
   | `NVIDIA_NIM_API_KEY` | opcional: solo si cambias el generador a NIM |
   | `DEMO_CORS_ORIGENES` | vacío si la página y la API van en el mismo dominio (lo normal) |
   | `DEMO_MAX_CONSULTAS_DIA` | tope global diario; por defecto 300, por debajo de la cuota gratuita |
   | `DEMO_CONFIAR_PROXY` | `1` solo si delante hay un proxy tuyo que añade `X-Forwarded-For` (ver más abajo) |
   | `PORT` | el que pida la plataforma (por defecto 8000) |

   El tope diario tiene que dejar margen. Cada consulta gasta 1 embedding
   (cuota de 1.000 al día por modelo, ADR-005) y 1 generación. La
   indexación diaria también gasta de la cuota de embeddings, así que no
   conviene abrir la demo mientras se esté indexando.

### Desplegarla en una máquina virtual propia

1. En la VM, con Docker instalado:

   ```bash
   git clone <repo> rag-rgpd-eval && cd rag-rgpd-eval
   docker build -t rag-rgpd-demo .
   # .env.demo con las variables de arriba: chmod 600, fuera del repo
   docker run -d --name rag-rgpd-demo --restart unless-stopped \
     --env-file /ruta/segura/.env.demo -e DEMO_CONFIAR_PROXY=1 \
     -p 127.0.0.1:8000:8000 rag-rgpd-demo
   ```

   El puerto se publica **solo en 127.0.0.1**: desde fuera se entra por el
   proxy.
2. HTTPS con Caddy, que obtiene y renueva el certificado solo. En el
   `Caddyfile`:

   ```
   rgpd.tu-dominio.example {
       reverse_proxy 127.0.0.1:8000
   }
   ```

   Caddy añade la IP del cliente a `X-Forwarded-For`, por eso aquí se pone
   `DEMO_CONFIAR_PROXY=1`.
3. Abre en el cortafuegos de la VM (y en el del proveedor) solo
   los puertos 80 y 443.
4. La imagen se construye en la VM. Si es ARM, también vale: el `python:3.12-slim`
   oficial es multiarquitectura. No se construye en el portátil.

### Comprobaciones tras desplegar

- [ ] `GET /api/salud` devuelve `{"ok": true}`.
- [ ] La página muestra el aviso de «no es asesoría jurídica» y el panel de
  métricas con la fecha de la última evaluación.
- [ ] Una pregunta de prueba devuelve citas con enlaces a EUR-Lex o al BOE.
- [ ] Las cabeceras están presentes:

  ```bash
  curl -sI https://rgpd.tu-dominio.example/ | grep -iE "content-security|x-frame|strict-transport"
  ```

- [ ] Seis preguntas seguidas desde la misma IP devuelven un 429 en la
  sexta.
- [ ] `GET /docs` da 404.
- [ ] Los logs del contenedor (`docker logs rag-rgpd-demo`) no contienen
  preguntas ni IP.

El panel de métricas lee `docs/evaluacion/` incluida en la imagen: tras una
evaluación nueva hay que reconstruirla y redesplegar.
