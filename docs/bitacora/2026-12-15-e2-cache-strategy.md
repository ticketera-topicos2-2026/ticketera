# 2026-12-15 · e2-cache-strategy

- **Autor**: Eduardo Piray (Integrante A)
- **Issue / pull request**: #71 · #72 (planificación) y el de implementación, rama `feature/e2-cache-strategy-redis`
- **Fechas**: votación, planificación, implementación y mediciones, el 2026-12-15, después de la entrega de la Etapa II

## Qué se hizo

La cache de `recommendation` pasó de la memoria del proceso a un contenedor Redis (D-44):

- el contenedor `redis`, en una red que comparte solo con `recommendation`, sin persistencia ni puertos publicados;
- el adaptador de Redis y el modo degradado: si la cache falla, el servicio recomienda igual;
- una comprobación nueva en la prueba de humo: un pedido repetido se responde desde Redis;
- el ADR-0013, el `README.md` y los pasos de `CONTRIBUTE.md` para actualizar un clon.

No cambiaron `sales`, `catalog`, `payments`, el gateway ni la API pública.

**El resultado, sin adornos:** la cache se conserva al reiniciar `recommendation` y no vuelve a gastar cuota de Gemini.
No hace más rápidas las respuestas ni permite correr más réplicas, porque el índice sigue siendo de un solo proceso.

## Decisiones tomadas

- D-44 (cache de `recommendation` en Redis): aprobada por los tres el 2026-12-15.
- Arquitectura: [ADR-0013](../adr/adr-0013-cache-de-recomendaciones-en-redis.md), que actualiza la parte de la cache de
  NEG-002 del ADR-0012.
- Durante la implementación se sumó el alias `redis.internal`, con su motivo en el design y en el ADR.

## Evidencia

Todo se midió en la máquina de A: Intel Core i7-10700T (16 hilos), 15 GiB de memoria para WSL 2 y Docker 29.9.2, con los
modelos falsos.

### Pruebas (tarea 1.7, sobre el commit `c97bafa`)

Corrieron en un clon aparte, con una base limpia. Desde ese commit solo cambiaron documentos, así que no se repitieron
en la tarea 1.8.

| Prueba | Resultado |
|---|---|
| Prueba de humo | 174 de 174 |
| Tests de plataforma | 54 de 54 |
| Aislamiento de bases | 11 de 11 |
| Bruno, a mano | `sales` 11 de 11, `catalog` 13 de 13, `platform` 2 de 2, `seed` 35 de 35, `recommendation` 10 de 10 |
| pytest de `recommendation` | 462 en verde (358 antes del change), con 99,29 % de cobertura de `domain` y `application` |

También se siguieron los pasos de `CONTRIBUTE.md` para actualizar un clon desde el `main` anterior: quedaron 12
contenedores sanos y los 12 eventos que ya tenía, sin `docker compose down -v`.

### Pedido repetido cuando algo falla (tarea 1.8)

El mismo pedido, con el texto «Me gusta el teatro clásico». Todas las respuestas fueron iguales a la primera, con sus 5
explicaciones. Los aciertos son los de `keyspace_hits` de Redis:

| Situación | Status | Tiempo | ¿Salió de Redis? |
|---|---|---|---|
| Primer pedido | 200 | 0,058 s | No se midió |
| Repetido | 200 | 0,047 s | Sí |
| Después de reiniciar `recommendation` | 200 | 0,058 s | Sí |
| Con `redis` detenido, dos pedidos | 200 y 200 | 0,119 s y 0,050 s | No |
| `redis` iniciado otra vez, dos pedidos | 200 y 200 | 0,052 s y 0,057 s | El primero no, porque arranca vacío; el segundo sí |
| Con `redis` en pausa, dos pedidos | 200 y 200 | 0,269 s y 0,260 s | No: cada uno espera el límite de 0,2 s |
| `redis` reanudado | 200 | 0,051 s | Sí |

Los modelos falsos responden al instante, así que estos tiempos no muestran lo que ahorra la cache con Gemini.

### Tiempo de respuesta (tarea 1.8)

100 pedidos secuenciales a través del gateway, con la *seed* cargada. El límite es un p95 de 500 ms:

| Cache | p50 | p95 | Máximo | Resultado |
|---|---|---|---|---|
| En memoria (2026-12-14) | 41,2 ms | 61,2 ms | 69,4 ms | Cumple |
| En Redis | 42,9 ms | **65,0 ms** | 90,5 ms | Cumple |

De los 110 pedidos del script, contando los 10 de calentamiento, 109 salieron de Redis: todos menos el primero.

La suba de 3,8 ms en el p95 sale de una sola medición con cada cache, así que puede ser variación normal entre corridas.

### Memoria (tarea 1.8)

`redis` usó **5,5 MiB** de los 64 de su límite. Los 12 contenedores usaron **1922 MiB**, 249 más que los 1673 de la
Etapa II, pero casi toda la diferencia está en otros contenedores:

| Contenedor | Etapa II, 2026-12-14 | 2026-12-15 | Diferencia |
|---|---|---|---|
| `redis` | No existía | 5,5 MiB | **+5,5** |
| `recommendation` | 110,6 MiB | 131,2 MiB | +20,6 |
| `identity` | 736,8 MiB | 788,3 MiB | +51,5 |
| `loki` | 65,3 MiB | 86,6 MiB | +21,3 |
| `grafana` | 249,4 MiB | 266,7 MiB | +17,3 |
| `alloy` | 75,0 MiB | 74,0 MiB | −1,0 |
| `frontend`, `catalog`, `sales`, `payments`, `database` y `gateway` | 435,9 MiB | 569,7 MiB | +133,8 |
| **Total** | **1673 MiB** | **1922 MiB** | **+249** |

De los seis últimos, en la Etapa II solo se guardó la suma. Hoy usaron 205,6, 98,2, 98,0, 91,5, 57,0 y 19,4 MiB, en ese
orden. Lo más probable es que casi toda su diferencia sea de `frontend`, que este change no toca: en otras muestras del
13 al 15 de diciembre usó entre 75 y 88 MiB o cerca de 205, y ya había llegado a 204,7 MiB el 14, antes de que existiera
`redis`. Los otros cinco variaron poco.

Las dos mediciones no son iguales: la de la Etapa II se tomó con 112 eventos indexados y `recommendation` recién
reiniciado, y esta, con los 11 de la *seed* y un minuto después de terminar la medición del p95. Parte de los 20,6 MiB
de `recommendation` puede venir del cliente de Redis, pero no se midió por separado.

### Nombre de `redis` (tarea 1.5)

Con `redis` detenido y 40 pedidos simultáneos, otra búsqueda de nombres esperaba 2,40 s. Con el alias `redis.internal`
espera 0,00 s, en las tres rondas.

## Problemas encontrados

- **El nombre `redis` tardaba unos 4 s en fallar** con el contenedor detenido, y el límite de 0,2 s no corta esa
  búsqueda. Se resolvió con el alias.
- **`alloy` quedó `unhealthy` en varios arranques en frío**, y `docker compose up --wait` falló. Se resolvió cada vez
  con `docker compose restart alloy`. No lo causa este change: también pasó con el `main` anterior, que no tiene
  `redis`.
- **La base de A no tenía órdenes, tickets ni asientos** al empezar las mediciones, aunque sí los 11 eventos de la
  *seed*. La causa probable está en el segundo pendiente. Se volvió a correr la *seed* (35 de 35) antes de medir el
  p95.

## Pendientes

Fuera de este change:

- **Arranque en frío de `alloy`**: darle un `start_period` a su healthcheck, en un pull request propio. Puede hacer
  fallar el job `smoke-test` de la CI; mientras tanto, alcanza con repetirlo.
- **Los tests de integración de `sales` borran datos del sistema levantado.** Usan la misma base que el servicio y,
  antes y después de cada test, borran las órdenes, los tickets, los asientos y las claves de idempotencia
  (`services/sales/tests/integration/test_postgres_repositories.py`). Los de `catalog` hacen lo mismo con los eventos
  (`services/catalog/tests/integration/conftest.py`). Hace falta una base aparte para los tests. Mientras tanto,
  después de correrlos hay que volver a cargar la *seed*.
- Mejorar las explicaciones de Gemini (#69).

De este change: archivarlo después de `project-bootstrap` y de `e2-semantic-recommendations`.

## Uso de IA

- **Claude Code**: borradores de la planificación, implementación en TDD, pruebas en contenedores, ADR-0013, guías y
  esta entrada. La skill de ADR no se puede invocar desde el asistente, así que siguió su plantilla a mano.
- **Claude (chat)**: análisis previo y revisión de la planificación; durante la implementación, revisión del diff o del
  resumen de cada tarea y preparación de las instrucciones para Claude Code.
- **A** revisó cada tarea, hizo los commits y corrió la *seed* y las mediciones de p95 y de memoria.

La planificación (#72) la aprobaron B y C.
