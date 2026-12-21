# Guía de despliegue de la demo

La demo es un contenedor (`Dockerfile`) que sirve la página y la API en un
solo proceso. Las protecciones están en ADR-008.

> Las condiciones de los planes gratuitos cambian. Antes de elegir, comprueba
> en la web de cada proveedor que el plan sigue siendo gratuito y qué límites
> tiene. Esta guía no da por buena ninguna condición que no se haya comprobado
> en el momento de desplegar.

## 1. Antes de desplegar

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
   | `GOOGLE_AI_STUDIO_API_KEY` | clave gratuita de Google AI Studio |
   | `NVIDIA_NIM_API_KEY` | opcional: solo si cambias el generador a NIM |
   | `DEMO_CORS_ORIGENES` | vacío si la página y la API van en el mismo dominio (lo normal) |
   | `DEMO_MAX_CONSULTAS_DIA` | tope global diario; por defecto 300, por debajo de la cuota gratuita |
   | `DEMO_CONFIAR_PROXY` | `1` solo si delante hay un proxy tuyo que añade `X-Forwarded-For` (ver más abajo) |
   | `PORT` | el que pida la plataforma (por defecto 8000) |

   El tope diario tiene que dejar margen. Cada consulta gasta 1 embedding
   (cuota de 1.000 al día por modelo, ADR-005) y 1 generación. La
   indexación diaria también gasta de la cuota de embeddings, así que no
   conviene abrir la demo mientras se esté indexando.

## 2. Opción A: plataforma de contenedores con plan gratuito

Sirve cualquier plataforma que construya el `Dockerfile` desde el
repositorio y dé HTTPS, por ejemplo un *web service* de Render o un
*Space* de tipo Docker en Hugging Face. Comprueba antes las condiciones
actuales de cada una.

1. Conecta el repositorio (es privado: la plataforma pedirá permiso de
   lectura) y elige el `Dockerfile` de la raíz.
2. Pon las variables del apartado 1.
3. Puerto: el de la variable `PORT` que inyecte la plataforma. El `CMD` de
   la imagen ya la usa.
4. **Proxy:** estas plataformas ponen un proxy delante. Para que el límite
   por IP sea por visitante y no global, hacen falta dos cosas:
   - que la documentación de la plataforma confirme que el proxy **añade**
     la IP real al final de `X-Forwarded-For`;
   - poner entonces `DEMO_CONFIAR_PROXY=1`.

   Si no está claro, déjalo vacío: el límite será común para todos, que es
   más restrictivo pero no inseguro.
5. Los planes gratuitos suelen suspender la instancia sin tráfico. La
   primera visita tras la pausa tarda más, y Neon también despierta
   (ADR-002). El README lo avisa.

## 3. Opción B: máquina virtual propia (p. ej. Oracle Cloud Always Free)

Carlos ya usa una VM Ampere A1 de Oracle Cloud Always Free para Motor 4
(ADR-014 de ese proyecto). La demo puede vivir en ella, junto a Motor 4.

1. En la VM, con Docker instalado:

   ```bash
   git clone <repo> rag-rgpd-eval && cd rag-rgpd-eval
   docker build -t rag-rgpd-demo .
   # .env.demo con las variables del apartado 1: chmod 600, fuera del repo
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
3. Abre en el cortafuegos de la VM y en la *security list* de Oracle solo
   los puertos 80 y 443.
4. La imagen se construye en la VM, que es ARM: el `python:3.12-slim`
   oficial es multiarquitectura. No se construye en el portátil.

## 4. Comprobaciones tras desplegar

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

## 5. Actualizar las métricas del panel

El panel lee la carpeta más reciente de `docs/evaluacion/` incluida en la
imagen. Tras una evaluación nueva hay que reconstruir y redesplegar: en la
opción A basta con hacer push a la rama desplegada; en la B, con
`git pull && docker build`.
