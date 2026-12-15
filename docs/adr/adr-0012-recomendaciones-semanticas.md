---
title: "ADR-0012: Recomendaciones semánticas"
status: "Accepted"
date: "2026-12-06"
authors: "Integrante A"
deciders: "Integrante A, Integrante B, Integrante C"
tags: ["architecture", "decision", "recommendations", "vector-store", "llm", "integration"]
supersedes: ""
superseded_by: ""
---

# ADR-0012: Recomendaciones semánticas

## Status

Proposed | **Accepted** | Rejected | Superseded | Deprecated

Decisiones D-40 y D-42 del plan, aprobadas por los tres integrantes en la planilla de decisiones del equipo; la
votación se completó el 2026-12-06. Registra SR-03, SR-04 y SR-08 del design de `e2-semantic-recommendations` en un
solo ADR, porque las tres forman una misma decisión: cómo se construye un índice que se puede rehacer. Es una excepción
a [ADR-0004](adr-0004-contenedor-y-base-logica-por-servicio.md), que sigue vigente para los demás servicios.

## Context

DF-05 pide recomendar eventos según el historial y las preferencias del `CLIENT`. Por D-40, la Etapa II se limita a
eso: el servicio nuevo `recommendation` busca por significado entre los eventos publicados y un modelo de lenguaje
explica por qué encaja cada uno (RAG). Para buscar hacen falta los *embeddings* de los eventos, un lugar donde
guardarlos y una forma de enterarse de los cambios del catálogo.

Hechos que enmarcan la decisión:

- ADR-0004 da a cada servicio una base lógica en PostgreSQL, y ningún servicio lee la base de otro (D-06).
- `recommendation` no es dueño de ningún dato: todo lo que guarda sale de la API pública de `catalog` y se puede
  volver a calcular, salvo los eventos comprados que ya pasaron, que `catalog` deja de listar (NEG-003).
- `GET /events` de `catalog` es público y lista solo los eventos publicados que no empezaron. El evento de
  integración `EventPublished` está documentado (EC-13 de `e1-event-catalog`), pero todavía no sale de `catalog`, y
  RabbitMQ queda fuera de la Etapa II (D-40).
- El sistema tiene que levantarse con un solo `docker compose up` (RB-09), también en la CI y en una máquina sin
  clave de Gemini. Algunas máquinas del equipo tienen unos 3 GiB para WSL (#24).
- Es la primera vez que el sistema llama a un servicio externo. El plan gratuito de Gemini permite que Google use el
  contenido que recibe y pide no enviarle datos personales.
- La Etapa II tenía ocho días hasta la fecha objetivo, con tres personas en paralelo.

## Decision Drivers

- **DRV-001**: Búsqueda por significado, con los filtros del dominio (listado, no empezado, no comprado).
- **DRV-002**: Ningún servicio lee la base de otro (D-06) ni accede a borradores.
- **DRV-003**: Pocos contenedores y poca memoria (#24).
- **DRV-004**: El sistema funciona sin clave, sin Internet y sin cuota, y la CI no depende de un tercero (D-42).
- **DRV-005**: Ningún dato que identifique al usuario llega al proveedor de los modelos.
- **DRV-006**: Una falla de `recommendation` o de Gemini nunca afecta a una compra.
- **DRV-007**: Cambiar de proveedor o de almacén toca un adaptador, no el dominio
  ([ADR-0005](adr-0005-arquitectura-hexagonal.md)).

## Decision

1. **Índice vectorial embebido, sin base en PostgreSQL (SR-03; excepción a ADR-0004).** `recommendation` guarda los
   *embeddings* en Chroma, que corre dentro del propio proceso y escribe en el volumen
   `ticketera-recommendation-index`. No existe una base ni un rol `recommendation`. La excepción vale solo para un
   servicio que guarda únicamente un índice que se puede reconstruir desde las API de otros; uno que sea dueño de
   algún dato sigue ADR-0004. Un solo proceso escribe en el volumen, así que el servicio corre con un worker y una
   réplica.
2. **Índice alimentado por la API pública de `catalog` (SR-04).** Una tarea del servicio lee todas las páginas de
   `GET /events`, sin token, al arrancar y cada 60 segundos. Solo pide los *embeddings* de los eventos nuevos o cuyo
   texto cambió, y publica una versión nueva del índice cuando algo cambió. Si la lectura no es completa, conserva la
   versión anterior.
3. **Gemini como proveedor externo de modelos (SR-08, D-42).** Es un solo proveedor gratuito para los dos modelos, y
   la CI del repositorio, que es público, no usa ninguna clave. `gemini-embedding-2`, con 768 dimensiones, calcula los
   *embeddings* y `gemini-3.5-flash-lite` escribe las explicaciones. Se llaman por su API REST con `httpx`, detrás de
   los puertos `EmbeddingModel` y `ChatModel`:
   - la clave `GEMINI_API_KEY` es opcional, vive solo en `.env` y viaja en un encabezado, nunca en la URL;
   - sin clave, el servicio usa adaptadores falsos y deterministas, que son también los de la CI;
   - el modelo de chat solo explica los eventos que recuperó el índice: no agrega, quita ni reordena;
   - a Gemini llegan los datos públicos de los eventos, el texto de preferencia y, para las explicaciones, hasta
     tres títulos de eventos comprados, sin identificadores de usuario ni de órdenes, importes, códigos de ticket ni
     tokens;
   - cada modelo tiene sus propias colecciones en Chroma, y nunca se comparan vectores de modelos distintos.

## Consequences

### Positive

- **POS-001**: Ni un contenedor de base más ni una extensión de PostgreSQL: la Etapa II agrega un solo contenedor.
- **POS-002**: El índice es descartable. Si se daña, se borra el volumen y el servicio lo rehace solo, sin *backup* ni
  migraciones (ver la excepción en NEG-003).
- **POS-003**: `catalog` no cambia ni sabe que existe `recommendation`, y los borradores no pueden llegar al índice,
  porque la API pública no los muestra.
- **POS-004**: El sistema y la CI funcionan sin clave ni Internet, y los tests son deterministas.
- **POS-005**: Si Gemini falla o se queda sin cuota, el servicio sigue respondiendo desde el índice, sin
  explicaciones. Ningún otro servicio depende de `recommendation`.

### Negative

- **NEG-001**: **Limitación conocida:** la lectura del índice en `GET /recommendations` no tiene un límite de tiempo
  propio. `RecommendEvents` limita las llamadas a `sales` (2 s) y a los modelos (2 s y 4,5 s), pero no la apertura ni
  las búsquedas de Chroma, para las que el design solo reserva 1,5 s. Un índice ilegible responde `503`, pero uno que
  se cuelga deja esperando al cliente más de 10 s, hasta que el gateway se rinde y responde `502` (60 s, el valor por
  defecto de NGINX). `/health` sí corta a los 2 s, pero solo comprueba la apertura del índice, no las búsquedas. Es la
  nota 6 del pull request #67, que sigue abierta después del #68. La mejora es un `asyncio.timeout` alrededor de esas
  lecturas en `RecommendEvents`, que termine en `503`.
- **NEG-002**: El índice y la cache pertenecen a un solo proceso. Para correr más de una réplica hay que cambiar el
  almacén, con un ADR nuevo. La parte de la cache la actualiza
  [ADR-0013](adr-0013-cache-de-recomendaciones-en-redis.md): desde entonces, esta limitación vale solo para el índice.
- **NEG-003**: **Limitación conocida:** si se borra el índice o cambia el modelo de *embeddings*, se pierden del
  historial los eventos comprados que ya pasaron, porque `catalog` ya no los lista. El servicio usa el resto del
  historial, el texto de preferencia o los próximos eventos.
- **NEG-004**: Un evento nuevo o modificado tarda hasta un refresco en verse (unos 60 segundos; la spec admite 5
  minutos), y el servicio lee el catálogo completo en cada refresco aunque nada haya cambiado.
- **NEG-005**: Chroma trae paquetes que el servicio no usa, como `onnxruntime` y `kubernetes`. La imagen pesa 843 MB,
  contra 442 MB de `catalog` (medición de la tarea 1.19).
- **NEG-006**: Dependencia de un tercero: Google puede cambiar los modelos, los límites del plan gratuito, que no
  publica, o sus condiciones.
- **NEG-007**: El texto de preferencia es libre: un `CLIENT` puede escribir datos personales, y el servicio los
  enviaría a Google. Se mitiga con la advertencia de `CONTRIBUTE.md` y usando solo usuarios de prueba.
- **NEG-008**: **Limitación conocida:** si `sales` falla o no responde en 2 segundos, se puede recomendar un evento que
  el `CLIENT` ya compró. La spec `event-recommendations` lo acepta: sin `sales`, el servicio recomienda como si no
  hubiera órdenes («Recommendations work without sales», escenario «Sales stopped, with preference text»), y solo
  excluye los eventos de las órdenes que `sales` informa («Past and already bought events are never recommended»,
  escenario «Event already bought»). El resultado no se guarda en la cache, así que el pedido siguiente con `sales`
  disponible vuelve a excluir el evento. Se observó en la tarea 5.9.

## Confirmation

- **CNF-001**: `tests/platform/database-isolation.sh` verifica que no existan una base ni un rol `recommendation`.
- **CNF-002**: La misma suite, `services/recommendation/tests/contract/test_event_index_store.py`, corre contra el
  índice en memoria y contra Chroma en una carpeta temporal.
- **CNF-003**: `import-linter` impide que el dominio importe `chromadb` o `httpx`.
- **CNF-004**: Los tests unitarios verifican, con un transporte HTTP simulado, que la lectura del catálogo no lleve
  token y que ningún pedido a un modelo contenga el `sub`, órdenes, tickets ni el token.
- **CNF-005**: La prueba de humo corre sin clave en la CI y verifica el `GET /health` del servicio y su línea de
  bitácora a través del gateway.
- **CNF-006**: La prueba con una clave real se hace a mano (tarea 5.9) y queda en la bitácora del equipo, sin la clave
  ni datos personales.

## Alternatives Considered

### pgvector en PostgreSQL

- **ALT-001**: **Description**: Una base lógica `recommendation` con la extensión pgvector, sin excepción a ADR-0004.
- **ALT-002**: **Rejection Reason**: Obliga a cambiar la imagen de `database`, que comparten todos los servicios, y a
  mantener migraciones y credenciales para datos que se pueden rehacer en cualquier momento. Es la opción a retomar
  si hacen falta varias réplicas.

### Chroma como servidor

- **ALT-003**: **Description**: Chroma en su propio contenedor, al que `recommendation` llama por HTTP.
- **ALT-004**: **Rejection Reason**: Un contenedor más que anclar, asegurar y mantener sano, para un índice con un
  solo cliente.

### El evento `EventPublished` por RabbitMQ

- **ALT-005**: **Description**: La arquitectura de referencia del curso (diapositiva 20 de «RAG y agentes»), de la que
  este ADR se aparta: allí el índice se alimenta con eventos de dominio que llegan por RabbitMQ. `catalog` publicaría
  `EventPublished` y `recommendation` lo consumiría.
- **ALT-006**: **Rejection Reason**: Necesita RabbitMQ, que D-40 deja fuera de la Etapa II, un cambio en `catalog` y,
  además, una carga inicial para los eventos ya publicados. Con un catálogo de este tamaño, leer la API cada 60
  segundos cumple el plazo de la spec.

### Leer la base de `catalog`

- **ALT-007**: **Description**: `recommendation` consulta las tablas de `catalog` directamente.
- **ALT-008**: **Rejection Reason**: Lo prohíben D-06 y ADR-0004, y dejaría los borradores al alcance del índice.

### Ollama (alternativa de D-42)

- **ALT-009**: **Description**: Los modelos corren en un contenedor local, sin proveedor externo ni clave.
- **ALT-010**: **Rejection Reason**: No entra en la máquina más chica del equipo, que tiene unos 2,8 GB para WSL: un
  modelo de 4B usa unos 2,5 GB y uno de 8B, unos 6 GB, además de los otros contenedores.

### Groq (alternativa de D-42)

- **ALT-011**: **Description**: Proveedor externo de modelos de chat.
- **ALT-012**: **Rejection Reason**: No tiene modelos de *embeddings*, así que haría falta un segundo proveedor.

### OpenAI (alternativa de D-42)

- **ALT-013**: **Description**: Proveedor externo con modelos de chat y de *embeddings*.
- **ALT-014**: **Rejection Reason**: Es pago.

### SDK de Google o LangChain

- **ALT-015**: **Description**: Llamar a Gemini con su SDK de Python o con LangChain, que usan los cuadernos del curso.
- **ALT-016**: **Rejection Reason**: Agregan dependencias, y LangChain también una capa de abstracción, para dos
  llamadas HTTP que ya están detrás de puertos propios.

### `gemini-embedding-001`

- **ALT-017**: **Description**: El modelo de *embeddings* anterior de Gemini.
- **ALT-018**: **Rejection Reason**: Es más viejo y obliga a normalizar los vectores a mano.

## Implementation Notes

- **IMP-001**: Change `e2-semantic-recommendations`: esqueleto (#67), indexación (#66), recomendación (#68) e
  integración, que agrega este ADR. `GET /orders` de `sales`, que da el historial, es de #64 (D-41).
- **IMP-002**: Cada versión del índice es una colección nueva, que se usa recién cuando está completa; se conserva la
  anterior para las solicitudes en curso (SR-05). El índice se abre en el primer uso, así que uno dañado responde
  `503` en `/health` sin detener el proceso (SR-15).
- **IMP-003**: Agregar `GEMINI_API_KEY` a `.env` y volver a crear el contenedor (`docker compose up -d`) indexa de
  nuevo todos los eventos listados, con el modelo nuevo.
- **IMP-004**: Los nombres de los modelos son constantes de los adaptadores `gemini_embedding.py` y `gemini_chat.py`.
- **IMP-005**: Para volver atrás se revierten los pull requests y se borra el volumen; ningún otro servicio depende de
  `recommendation`.

## References

- **REF-001**: [ADR-0004](adr-0004-contenedor-y-base-logica-por-servicio.md) (la regla que este ADR exceptúa),
  [ADR-0005](adr-0005-arquitectura-hexagonal.md) (puertos y adaptadores).
- **REF-002**: `docs/PLAN.md`: DF-05 (sección 2.2), secciones 4.1, 4.5 y 4.7, y D-06, D-07, D-40 a D-43 (sección 5).
- **REF-003**: `openspec/changes/e2-semantic-recommendations/` (proposal, specs, design SR-01 a SR-16, tasks); design
  de `e1-event-catalog` (EC-13).
- **REF-004**: Gemini API: [embeddings](https://ai.google.dev/gemini-api/docs/embeddings),
  [límites](https://ai.google.dev/gemini-api/docs/rate-limits) y
  [condiciones de uso](https://ai.google.dev/gemini-api/terms).
- **REF-005**: Documentación de Chroma: <https://docs.trychroma.com/>.
- **REF-006**: Material del curso, «RAG y agentes», diapositiva 20 (arquitectura de referencia).
