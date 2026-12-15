---
title: "ADR-0013: Cache de recomendaciones en Redis"
status: "Accepted"
date: "2026-12-15"
authors: "Integrante A"
deciders: "Integrante A, Integrante B, Integrante C"
tags: ["architecture", "decision", "recommendations", "cache", "redis", "resilience"]
supersedes: ""
superseded_by: ""
---

# ADR-0013: Cache de recomendaciones en Redis

## Status

Proposed | **Accepted** | Rejected | Superseded | Deprecated

Decisión D-44 del plan, aprobada por los tres integrantes el 2026-12-15 en la planilla de decisiones del equipo.
Registra CS-01, CS-03 y CS-07 del design de `e2-cache-strategy`.

Actualiza solo la parte de la cache de NEG-002 de [ADR-0012](adr-0012-recomendaciones-semanticas.md), que sigue
vigente: desde este ADR, NEG-002 vale solo para el índice.

## Context

DT-04 pide una estrategia de cache justificada: qué se guarda, dónde, cómo se invalida y cuánto dura. En la entrega de
la Etapa II, `recommendation` guardaba en la memoria de su proceso los resultados y los *embeddings* de los textos de
preferencia.

Hechos que enmarcan la decisión:

- Cada reinicio de `recommendation` vaciaba esa cache, y los pedidos siguientes volvían a gastar cuota de Gemini. El
  plan gratuito permite 500 pedidos de explicaciones y 1000 *embeddings* por día.
- Sin cache, una recomendación con Gemini tardó entre 3 y 7 segundos, y repetida desde la cache en memoria, 0,07 s
  (tarea 5.9 de `e2-semantic-recommendations`).
- `recommendation` corre con un solo proceso, porque es el único que escribe en su índice de Chroma (ADR-0012).
- PostgreSQL es el único árbitro de una venta ([ADR-0008](adr-0008-concurrencia-e-idempotencia-postgresql.md)).
- Algunas máquinas del equipo tienen unos 3 GiB para WSL (#24).

## Decision Drivers

- **DRV-001**: Conservar los resultados cuando se reinicia `recommendation`, para no gastar cuota otra vez.
- **DRV-002**: La cache no puede ser una forma nueva de que el servicio falle.
- **DRV-003**: Un valor viejo nunca puede decidir una venta (D-30).
- **DRV-004**: Poca memoria (#24).
- **DRV-005**: El cambio queda detrás del puerto de la cache: no toca el dominio, la API pública ni los otros servicios
  ([ADR-0005](adr-0005-arquitectura-hexagonal.md)).

## Decision

1. **Redis 8.12, solo como cache (CS-01).** Es un contenedor sin persistencia, sin volumen y sin puertos publicados, en
   una red que comparte solo con `recommendation`. Usa hasta 32 MB para datos, descarta la clave que hace más tiempo no
   se usa y tiene un límite de 64 MiB de memoria.
2. **Si la cache falla, el servicio responde igual (CS-03).** Ver «Modo degradado».
3. **`recommendation` espera a que `redis` arranque, no a que esté sano (CS-07).** Con `service_healthy`, una cache rota
   impediría arrancar a `recommendation` y al gateway.

### Qué se guarda y qué no

| Dato | ¿Se guarda? | Por qué |
|---|---|---|
| Resultados de las recomendaciones | En Redis, 30 minutos | Es la respuesta más lenta, y cada una gasta cuota de Gemini |
| *Embeddings* de los textos de preferencia | En Redis, 24 horas | Cada uno gasta cuota de Gemini, y el vector de un texto no cambia |
| Historial de órdenes | No | Se lee en cada pedido, así una compra se refleja enseguida |
| Lista pública de eventos y detalle de un evento | Por ahora no | La lista tiene un p95 de 15 ms: una cache sumaría invalidación por poca ganancia. Se revisa con la prueba de estrés de la Etapa III |
| Disponibilidad de asientos | Nunca para vender | Solo PostgreSQL decide una venta (D-30, ADR-0008); un valor viejo mostraría como libre un asiento vendido |

**Invalidación:** no se borra nada. La clave incluye el usuario, los eventos que compró, el texto, el modelo de
*embeddings* y la versión del índice: si algo cambia, la clave es otra y la entrada vieja vence sola.

**Diferencias con la diapositiva 39 de la clase 7.** Coincidimos en dos puntos: las recomendaciones van en Redis y la
disponibilidad para vender nunca se guarda. Nos apartamos en otros tres:

| | Diapositiva 39 | Este ADR |
|---|---|---|
| Catálogo | El detalle del evento en Redis y la lista pública en el gateway o una CDN | Ninguno de los dos hasta la prueba de estrés de la Etapa III |
| Duración de las recomendaciones | Horas | 30 minutos, porque también se guardan los resultados a los que les faltan explicaciones (#69) |
| Invalidación | Se recalculan con el evento `TicketVendido` | Las órdenes se leen en cada pedido y forman parte de la clave: una compra cambia la clave, sin mensajería (D-40) |

### Modo degradado

- Cada llamada a la cache tiene un límite de 0,2 s y no se reintenta.
- Una falla cuenta como un dato que no estaba: el servicio calcula la recomendación y responde `200`.
- Después de la primera falla, ese pedido no vuelve a usar la cache. El siguiente prueba de nuevo, así que el servicio
  se recupera solo cuando vuelve Redis.
- Una cache caída o colgada suma como máximo 0,2 s a un pedido.
- `/health` no consulta la cache, porque el servicio funciona sin ella.

### El alias `redis.internal`

`REDIS_URL` usa el alias `redis.internal` y no el nombre del servicio, `redis`. Parece redundante, pero no lo es. Con el
contenedor detenido, resolver `redis` tarda unos 4 segundos en Docker Desktop, y el límite de 0,2 s corta la espera del
pedido, pero no la búsqueda, que sigue ocupando un hilo del proceso. Con muchos pedidos a la vez se ocupan todos los
hilos, y las llamadas a `sales` esperan uno libre. Un nombre con punto falla enseguida.

Medido con `redis` detenido y 40 pedidos simultáneos, en tres rondas:

| Nombre en `REDIS_URL` | Espera de otra búsqueda de nombres |
|---|---|
| `redis` | 2,40 s |
| `redis.internal` | 0,00 s |

## Consequences

### Positive

- **POS-001**: Los resultados y los *embeddings* sobreviven a un reinicio de `recommendation` y a una versión nueva de
  su imagen, y repetir esos pedidos no gasta cuota de Gemini.
- **POS-002**: Con Redis detenido o colgado, el servicio sigue respondiendo `200` con las mismas recomendaciones.
- **POS-003**: No cambian `sales`, `catalog`, el gateway ni la API pública.
- **POS-004**: Al cambiar el modelo de *embeddings* nunca se devuelve un resultado del modelo anterior.
- **POS-005**: Usa poca memoria: entre 3,9 y 4,7 MiB en reposo.

### Negative

- **NEG-001**: **No acelera las respuestas.** La cache en memoria ya evitaba las llamadas a Gemini, y Redis suma un
  viaje por la red. La ganancia es conservar los datos, no responder más rápido.
- **NEG-002**: **No permite más réplicas.** El índice de Chroma sigue siendo de un solo proceso. Para correr más de una
  réplica hay que cambiar el almacén del índice, con un ADR nuevo (NEG-002 de ADR-0012).
- **NEG-003**: La cache no sobrevive a Redis: reiniciar ese contenedor o correr `docker compose down` la vacía. No se
  pierde nada que no se pueda volver a calcular.
- **NEG-004**: Un contenedor más y una variable obligatoria, `REDIS_PASSWORD`, en el `.env` de cada integrante.
- **NEG-005**: Una cache caída no se ve en `/health` ni en la bitácora. Se ve en `docker compose ps -a`, y la prueba
  de humo falla.
- **NEG-006**: **Limitación conocida:** si se borra el volumen del índice, sus versiones empiezan otra vez desde 1, y se
  podría servir un resultado viejo durante 30 minutos. Por eso los pasos de `CONTRIBUTE.md` recrean también `redis`.
- **NEG-007**: Un cambio en el *prompt* o en el modelo de chat no cambia la clave, y reiniciar `recommendation` ya no lo
  disimula. Ese cambio tiene que subir la versión del formato (`v1` en la clave).
- **NEG-008**: Una explicación guardada puede mencionar las preferencias del usuario o el título de un evento que
  compró. Las claves son *hashes*, los valores no llevan identificadores ni tokens, vencen y nunca se escriben en disco.

## Confirmation

- **CNF-001**: La prueba de humo repite un pedido sin texto de preferencia y comprueba que aumente `keyspace_hits` de
  Redis. Falla con `redis` detenido.
- **CNF-002**: `services/recommendation/tests/contract/test_recommendation_cache.py` corre la misma suite contra la
  cache en memoria y contra Redis.
- **CNF-003**: `services/recommendation/tests/unit/test_recommend_without_cache.py` comprueba el modo degradado con una
  cache que falla y con una que nunca responde.
- **CNF-004**: `services/recommendation/tests/integration/test_redis_cache.py` comprueba que los datos sobrevivan a un
  reinicio del servicio, que venzan y que no contengan credenciales ni el texto de preferencia.
- **CNF-005**: `import-linter` impide que el dominio importe `redis`.

## Alternatives Considered

El equipo votó entre tres opciones: pasar la cache a Redis en la Etapa II, que es la elegida, y las dos primeras de esta
lista. Las otras dos se evaluaron en el design.

### Seguir con la cache en memoria y explicarla en un ADR

- **ALT-001**: **Description**: No cambiar nada y justificar por escrito la cache del proceso.
- **ALT-002**: **Rejection Reason**: Cada reinicio la sigue vaciando y vuelve a gastar cuota. Se conserva como adaptador
  para los tests unitarios y para correr el servicio sin `REDIS_URL` (CS-08).

### Sumar Redis en la Etapa III

- **ALT-003**: **Description**: Esperar a la Etapa III, donde la prueba de estrés puede pedir más datos en cache.
- **ALT-004**: **Rejection Reason**: DT-04 pertenece a la Etapa II.

### Una tabla en PostgreSQL

- **ALT-005**: **Description**: Guardar los resultados en el contenedor `database`, que ya existe.
- **ALT-006**: **Rejection Reason**: `recommendation` no tiene base (ADR-0012): habría que crear una, con su rol y sus
  migraciones, y una tarea que borre lo vencido. Redis vence las claves solo.

### Memcached

- **ALT-007**: **Description**: Una cache en memoria más simple, también en su propio contenedor.
- **ALT-008**: **Rejection Reason**: Alcanza para esta necesidad, pero no da ninguna ventaja aquí, y tanto el material
  del curso como el plan (D-30) ya apuntaban a Redis.

## Implementation Notes

- **IMP-001**: Change `e2-cache-strategy` (issue #71): la planificación en #72 y la implementación, con este ADR, en el
  segundo pull request.
- **IMP-002**: Cada integrante agrega `REDIS_PASSWORD` a su `.env` y reconstruye el sistema. Los comandos están en
  `CONTRIBUTE.md`, «Actualizar un clon que ya usabas».
- **IMP-003**: No hay datos que migrar: los primeros pedidos encuentran la cache vacía.
- **IMP-004**: Para volver atrás se revierte el pull request y se corre
  `docker compose up -d --build --remove-orphans`. No se pierde ningún dato.

## References

- **REF-001**: [ADR-0005](adr-0005-arquitectura-hexagonal.md) (puertos y adaptadores),
  [ADR-0008](adr-0008-concurrencia-e-idempotencia-postgresql.md) (PostgreSQL como árbitro de la venta) y
  [ADR-0012](adr-0012-recomendaciones-semanticas.md) (el servicio `recommendation` y su índice).
- **REF-002**: `docs/PLAN.md`: DT-04 (sección 2.3), secciones 4.5 y 4.7, y D-30, D-40 y D-44 (sección 5).
- **REF-003**: `openspec/changes/e2-cache-strategy/` (proposal, specs, design CS-01 a CS-08, tasks).
- **REF-004**: Material del curso, clase 7, diapositiva 39 (qué guardar en la cache de una ticketera).
- **REF-005**: Documentación de Redis:
  [políticas de descarte](https://redis.io/docs/latest/develop/reference/eviction/).
