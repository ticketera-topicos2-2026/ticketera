# 2026-12-11 · e2-semantic-recommendations

- **Autor**: Eduardo Piray (Integrante A)
- **Issue / pull request**: #62 · #63 a #68 y el pull request de integración, rama
  `feature/e2-semantic-recommendations-integration`
- **Fechas**: implementación desde el 2026-12-06 (#64 y #65; el inicio planificado era el 2026-12-07); mediciones y
  entrega de la Etapa II, el 2026-12-14
- **Informe del proyecto**, que ahora cubre las Etapas I y II:
  [Google Docs](https://docs.google.com/document/d/1OGfdbUqsDxVivWU2cEGKTJTtwcojpwHIAwakDU-zVvU/edit)

## Qué se hizo

El change `e2-semantic-recommendations`, que es toda la Etapa II (D-40): el servicio `recommendation` recomienda a un
`CLIENT` hasta 5 eventos según sus compras y un texto de preferencia, y un modelo de lenguaje explica cada uno (RAG).

| Parte | Quién la completó | Pull request |
|---|---|---|
| Planificación: propuesta, specs, design, tareas y decisiones D-40 a D-43 | A | #63 |
| Historial de compras: `GET /orders` en `sales` (grupo 2) | C | #64, #65 |
| Esqueleto del servicio, puertos, modelos falsos y plataforma (grupo 1) | A | #67 |
| Lector del catálogo, embeddings de Gemini, índice de Chroma y datos de prueba, la *seed* (grupo 3) | B | #66 |
| Caso de uso de recomendación, cache, cliente de `sales` y chat de Gemini (grupo 4) | C | #68 |
| Integración (grupo 5) | A | El de integración |

La integración agregó:

- el ADR-0012, `recommendation` en la página de estado y, en la prueba de humo, el seguimiento del *correlation id*
  hasta `sales` y `catalog`;
- la colección de Bruno `recommendation` y los scripts que miden los tiempos de respuesta;
- la sección de recomendaciones de `CONTRIBUTE.md`, la Etapa II en el `README.md` y esta entrada.

## Decisiones tomadas

- D-40 (alcance), D-41 (`GET /orders` como única excepción al core), D-42 (modelos de Gemini, con modelos falsos
  cuando no hay clave) y D-43 (reparto): aprobadas; el detalle está en el [plan](../PLAN.md).
- Arquitectura de las recomendaciones: [ADR-0012](../adr/adr-0012-recomendaciones-semanticas.md).
- Se mantienen el lote de 20 eventos y la actualización del índice cada 60 s, después de leer los límites de Gemini.
- Las mediciones se hicieron con `alloy` corriendo, como en el sistema real.
- La guía de `CONTRIBUTE.md` (tarea 5.10) la siguió A, su autor, y no otro integrante, por el plazo de entrega.

## Evidencia

Las mediciones son del 2026-12-14, salvo las de la tarea 1.19, en la máquina de A: Intel Core i7-10700T (16 hilos),
15 GiB de memoria para WSL 2 y Docker 29.9.2.

### Imagen, memoria y CI (tarea 1.19, en #67)

| Medición | Valor |
|---|---|
| Imagen de `recommendation` | 843 MB (`catalog`, 442 MB; `sales`, 441 MB; `payments`, 425 MB); la diferencia viene de las dependencias de `chromadb` |
| Job `quality`: #67 / última corrida en `main` | 2,6 min / 2,4 min |
| Job `smoke-test`: #67 / última corrida en `main` | 4,9 min / 4,0 min |

La memoria en reposo se midió dos veces, siempre con los modelos falsos:

| Contenedores | En #67, antes de Chroma | 2026-12-14, con Chroma y 112 eventos indexados |
|---|---|---|
| `recommendation` | 71 a 82 MiB | **110,6 MiB** |
| `identity` | ~795 MiB | 736,8 MiB |
| Los 11 | ~1,8 GiB | **1673 MiB** |

El total no creció, aunque `recommendation` usa más memoria. Solo tienen un límite de memoria `grafana` (249,4 de 384
MiB), `alloy` (75,0 de 128 MiB) y `loki` (65,3 de 256 MiB).

### Tiempos de respuesta (tareas 5.6 y 5.7)

Cada fila son 100 solicitudes secuenciales a través del gateway, con los modelos falsos:

| Solicitud | p50 | p95 | Máximo | Límite (p95) | Resultado |
|---|---|---|---|---|---|
| Recomendaciones guardadas en la cache | 41,2 ms | **61,2 ms** | 69,4 ms | 500 ms | Cumple |
| `GET /orders?limit=100`, con 114 órdenes | 8,8 ms | **13,6 ms** | 20,9 ms | 300 ms | Cumple |

### Armado del índice (tarea 5.8)

Con 112 eventos publicados y el índice borrado. El límite es de 120 s desde que el servicio está `healthy`:

| Modelo | `healthy` desde el arranque | Índice completo desde el arranque | Desde `healthy` | Resultado |
|---|---|---|---|---|
| `gemini-embedding-2@768` | 4,1 s | 72,4 s (100 eventos a los 11,3 s) | **68,3 s** | Cumple |
| `keyword-embedding-v1` (falso) | 3,9 s | 4,1 s | **0,2 s** | Cumple |

### Gemini con una clave real (tarea 5.9)

**Las explicaciones no cumplieron el objetivo de la tarea**, que pedía explicaciones adecuadas en español para las
tres bases. Se probó en un proyecto aparte, sobre una base limpia con la *seed*:

| Pedido | `basis` | Tiempo | Explicaciones adecuadas |
|---|---|---|---|
| Sin texto | `HISTORY` | 3,15 s | 1 de 5; las otras 4 llegaron en `null` |
| El mismo, repetido | `HISTORY` | 0,07 s | Las mismas: salió de la cache |
| «Me gusta el teatro clásico» | `HISTORY_AND_PREFERENCES` | 4,26 s | 2 de 5; las otras 3 dicen por qué el evento no encaja |
| El mismo texto, con `sales` detenido | `PREFERENCES` | 6,53 s | 0 de 5: se agotó el tiempo del modelo |

Lo demás fue lo esperado: las bases, los eventos recomendados y que, al agregar la clave, los 11 eventos se indexaron
de nuevo en una colección aparte. Ningún resultado tiene la clave ni datos personales.

Límites del plan gratuito, leídos en AI Studio:

| Modelo | Solicitudes por minuto | Tokens por minuto | Solicitudes por día |
|---|---|---|---|
| `gemini-embedding-2` | 100 | 30 000 | 1000 |
| `gemini-3.5-flash-lite` | 15 | 250 000 | 500 |

Cada texto cuenta como una solicitud, aunque vaya en un lote: al indexar los 112 eventos, el contador diario pasó de 1
a 112. En la tarea 5.9 pasó de 112 a 124, por 11 eventos y 1 texto de preferencia, lo que lo confirma.

### Hallazgos de la tarea 5.9

No se cambió código. El issue #69 numera los suyos del 1 al 4:

| Hallazgo | Dónde quedó |
|---|---|
| 1. Gemini respondió a tiempo, pero solo 1 de las 5 explicaciones llegó al cliente; no se sabe por qué | #69, punto 1 |
| 2. Con historial y texto, los eventos que vienen del historial se explican contra el texto | #69, punto 2 |
| 3. Un resultado con explicaciones incompletas se guarda 30 minutos en la cache | #69, punto 3 |
| 4. Si `sales` no responde, se puede recomendar un evento ya comprado | No está en #69: lo acepta la spec y figura en los riesgos del design y en NEG-008 del ADR-0012 |
| 5. El límite de 4,5 s es justo para `gemini-3.5-flash-lite` | #69, punto 4 |
| 6. Indexar 100 eventos usa todas las solicitudes de un minuto | No está en #69: documentado en el design, *Open Questions* |

### Comprobaciones finales (tareas 5.10 y 5.11)

- **Guía de `CONTRIBUTE.md`**, con los modelos falsos: índice borrado y vuelto a armar; después de
  `docker compose down -v`, los contenedores quedaron sanos en 72 s, y pasaron la *seed* (35 de 35) y la colección
  `recommendation` (10 de 10).
- **`README.md`**, con sus propios comandos en un clon limpio y `.env` copiado de `.env.example`:

| Prueba | Resultado |
|---|---|
| Arranque | 11 contenedores sanos en 80 s, con las imágenes base ya descargadas |
| Prueba de humo | 172 de 172 |
| Aislamiento de bases | 11 de 11 |
| Tests de plataforma | 54 de 54 |
| Bruno, a mano | `sales` 11 de 11, `catalog` 13 de 13, `platform` 2 de 2, `seed` 35 de 35, `recommendation` 10 de 10 |
| pytest | `catalog` 149, `sales` 81 y `recommendation` 358 en verde; 1 omitido en `catalog` y 1 en `sales` |

## Problemas encontrados

- **La primera corrida de la 5.9 quedó con los modelos falsos**, porque se salteó el paso que reinicia
  `recommendation` con la clave. Se notó por las explicaciones, que eran la frase fija de los modelos falsos, y por
  los tiempos de 0,07 y 0,08 s. Se repitió con Gemini, y esos son los resultados de esta entrada.
- **La prueba de humo falló una vez con la máquina cargada** (2026-12-13): 170 chequeos en verde y 2 en rojo, los que
  buscan líneas en Loki, porque `alloy` no llegó a leer los logs de Docker. Repetida sobre el mismo código, dio 172 en
  verde.
- **`alloy` puede quedar `unhealthy` cerca de su límite de memoria**: usó entre 113 y 120 de 128 MiB y cerca de 800 %
  de CPU. Después de un nuevo arranque volvió a la normalidad. Es la causa probable de la carga anterior, pero no está
  demostrado.
- **Los pasos de la guía para borrar el índice usaban la clave de `.env`**, así que volvían a indexar con Gemini.
  Ahora llevan `GEMINI_API_KEY=` adelante.

## Pendientes

- Mejorar las explicaciones de Gemini (#69).
- Abrir un issue por la memoria de `alloy`.
- Correr las colecciones de Bruno en la CI, como dice D-24: hoy se corren a mano.
- La pasarela de pagos y las pantallas de React, fuera del alcance de la Etapa II.
- Archivar el change, después de archivar `project-bootstrap`.

## Uso de IA

Según lo que declara cada pull request:

- **A**: Claude Code, para los borradores de la planificación, la implementación en TDD, los scripts de medición y la
  documentación; Claude (chat), para el análisis previo y la revisión. Las mediciones de las tareas 5.6 a 5.9 las
  corrió A.
- **B**: Claude Code, para los tests, la implementación y la colección `seed`.
- **C**: Antigravity, para los tests, la implementación y la verificación en contenedores.

A cada pull request, del #63 al #68, lo aprobó al menos otro integrante.
