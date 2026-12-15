# Ticketera (GoPass)

Ticketera virtual para eventos construida con microservicios: los organizadores publican eventos y los clientes
compran entradas sin que un asiento se venda dos veces. Es el trabajo final de **Tópicos de Ingeniería de
Software II (2026)**, desarrollado en tres etapas con un flujo guiado por requerimientos: Domain-Driven Design para
las fronteras, Spec-Driven Development con [OpenSpec](https://github.com/Fission-AI/OpenSpec) para el contrato y
Test-Driven Development para la implementación.

«GoPass» es el nombre que ve el usuario; el repositorio y los servicios se llaman `ticketera`.

| Integrante | Usuario de GitHub | Áreas principales |
|---|---|---|
| A · Eduardo Piray | `edupiray` | Gateway, identidad y onboarding |
| B · Ariel Bulacio | `arielbulacio-coder` | Bitácora HTTP, observabilidad y catálogo de eventos |
| C · Gustavo Futo | `gustavoandresfu` | Compra idempotente y esqueleto hexagonal de referencia |

El informe del proyecto, que cubre las Etapas I y II, está en
[Google Docs](https://docs.google.com/document/d/1OGfdbUqsDxVivWU2cEGKTJTtwcojpwHIAwakDU-zVvU/edit).

## Contenido

1. [Propósito y alcance](#1-propósito-y-alcance)
2. [Estado del proyecto](#2-estado-del-proyecto)
3. [Arquitectura y tecnologías](#3-arquitectura-y-tecnologías)
4. [Cómo levantarlo](#4-cómo-levantarlo)
5. [Cómo usarlo](#5-cómo-usarlo)
6. [Pruebas](#6-pruebas)
7. [Flujo de OpenSpec](#7-flujo-de-openspec)
8. [Flujo de trabajo en GitHub](#8-flujo-de-trabajo-en-github)
9. [Herramientas de IA y entornos](#9-herramientas-de-ia-y-entornos)
10. [Estructura del repositorio y documentación](#10-estructura-del-repositorio-y-documentación)

## 1. Propósito y alcance

| Rol | Qué hace |
|---|---|
| `ADMIN` | Opera la plataforma y carga el inventario de asientos en ventas |
| `EVENT_OWNER` | Crea, edita y publica sus eventos |
| `CLIENT` | Explora el catálogo público, compra entradas y recibe recomendaciones |

| Etapa | Alcance |
|---|---|
| **I** (entregada el 29/11/2026) | API gateway con identidad, bitácora HTTP con medición de tiempos, catálogo mínimo de eventos y compra idempotente, que resuelve la doble venta |
| **II** (entregada el 14/12/2026) | Recomendaciones semánticas según el historial de compras y las preferencias del cliente, con un modelo de lenguaje que las explica (RAG) y cache. Después de la entrega, la cache pasó de la memoria a Redis (D-44) |
| **III** | Colas de venta, devoluciones, búsqueda y prueba de estrés |

En la Etapa I cuentan las APIs funcionales, los tests y los mockups. Las pantallas de React de cada feature quedan
para después de la Etapa I, por decisión del equipo. La Etapa II se limita a las recomendaciones (D-40 del
[plan](docs/PLAN.md)): la pasarela de pagos y las pantallas de React siguen pendientes.

## 2. Estado del proyecto

Las cuatro features del core de la Etapa I, con sus APIs, tests y mockups, y las recomendaciones de la Etapa II, con
su API y sus tests, están en `main`. Todo el sistema son 12 contenedores que se levantan con un solo comando. Hay 13
ADR (registros de decisiones de arquitectura) en [`docs/adr/`](docs/adr/README.md).

| Change de OpenSpec | Responsable | Qué entrega | Estado |
|---|---|---|---|
| [`project-bootstrap`](openspec/changes/project-bootstrap/) | Los tres, por área | Base de datos, Keycloak, gateway, servicios con `/health`, página de estado, CI con tres checks obligatorios y onboarding en un clon limpio | 64 de 78 tareas; falta el cierre y archivo |
| [`e1-identity-access`](openspec/changes/e1-identity-access/) | A | Validación de tokens en el gateway, realm con roles y 4 usuarios de prueba, rutas públicas, mockups, ADR-0010 | Backend completo; faltan las pantallas |
| [`e1-request-log`](openspec/changes/e1-request-log/) | B | Una línea JSON por solicitud con duración y *correlation id*, recolección con Alloy, Loki y Grafana, ADR-0011 | 21 de 21 tareas |
| [`e1-event-catalog`](openspec/changes/e1-event-catalog/) | B | API de gestión (borradores, edición con versión, publicación) y catálogo público | 20 de 22; faltan las pantallas |
| [`e1-idempotent-purchase`](openspec/changes/e1-idempotent-purchase/) | C | Inventario de asientos, consulta de disponibles y compra idempotente con `Idempotency-Key`; ADR-0007 a 0009 | 22 de 24; faltan las pantallas |
| [`e2-semantic-recommendations`](openspec/changes/e2-semantic-recommendations/) | A: servicio, plataforma e integración; B: índice y datos de prueba; C: historial de compras, recomendación y cache | Servicio `recommendation`, `GET /orders` en ventas y ADR-0012 | Completo; se archiva después de `project-bootstrap` |
| [`e2-cache-strategy`](openspec/changes/e2-cache-strategy/) | A | Cache de `recommendation` en Redis, que se conserva al reiniciar el servicio y puede fallar sin afectarlo; ADR-0013 | Completo; se archiva después de `e2-semantic-recommendations` |

La última corrida completa sobre una base limpia dio: prueba de humo 174 de 174, tests de plataforma 54 de 54,
aislamiento de bases 11 de 11 y, con Bruno, ventas 11 de 11, catálogo 13 de 13, plataforma 2 de 2, datos de prueba 35
de 35 y recomendaciones 10 de 10. `recommendation` tiene además 462 tests propios, con una cobertura del 99 %. Los
tiempos p95 a través del gateway, medidos aparte en una máquina del equipo, fueron 65 ms para las recomendaciones
guardadas en Redis (61 ms cuando la cache estaba en memoria), 14 ms para la lista de órdenes y 15 ms para el catálogo.

## 3. Arquitectura y tecnologías

Cada servicio es un contenedor con su propia base lógica, salvo `recommendation`, que guarda solo un índice que puede
volver a armar. El único acceso a la API es el gateway: los servicios no publican puertos y ninguno lee la base de
otro. El gateway valida cada token contra Keycloak antes de derivar la solicitud; los servicios solo autorizan por
rol. Alloy, Loki y Grafana forman la observabilidad, en su propia red, y ningún servicio depende de ellos. Redis es
solo la cache de `recommendation`, que funciona también sin ella.

```mermaid
flowchart LR
    user(["Navegador o cliente HTTP"])

    subgraph edge["Red edge"]
        frontend["frontend<br/>React · :5173"]
        gateway["gateway<br/>NGINX · :18080"]
    end

    subgraph backend["Red backend"]
        identity["identity<br/>Keycloak"]
        catalog["catalog<br/>FastAPI"]
        sales["sales<br/>FastAPI"]
        payments["payments<br/>FastAPI"]
        recommendation["recommendation<br/>FastAPI<br/>índice de Chroma embebido"]
        database[("database<br/>PostgreSQL 18<br/>una base por servicio")]
    end

    subgraph cache["Red cache"]
        redis[("redis<br/>Redis 8.12<br/>solo cache")]
    end

    subgraph observability["Red observability"]
        alloy["alloy<br/>lee los logs por el socket de Docker"]
        loki["loki"]
        grafana["grafana · :3000"]
    end

    gemini(["API de Gemini<br/>(opcional, con clave)"])

    user --> frontend
    user --> gateway
    user --> grafana
    gateway -->|auth_request a /userinfo| identity
    gateway --> catalog
    gateway --> sales
    gateway --> payments
    gateway --> recommendation
    recommendation -->|eventos publicados| catalog
    recommendation -->|compras del usuario| sales
    recommendation -->|resultados y embeddings| redis
    recommendation -.-> gemini
    identity --> database
    catalog --> database
    sales --> database
    alloy --> loki
    grafana --> loki
```

Son cuatro redes. El gateway es el único contenedor conectado a `edge` y a `backend`, y la red `cache` une solo a
`recommendation` con `redis`. Solo se publican en `127.0.0.1` los
puertos del gateway (18080), el frontend (5173) y Grafana (3000).

| Componente | Tecnología | Qué hace |
|---|---|---|
| `frontend` | React 19, TypeScript 6, Vite 8 sobre Node 24; Vitest | Página de estado; las pantallas de cada feature llegan con Tailwind CSS y shadcn/ui |
| `gateway` | NGINX 1.28 (imagen sin privilegios) | Rutas `/api/<servicio>/` sin versión, validación del token con `auth_request` contra `/userinfo`, CORS, *correlation id* y 502 si un servicio cae |
| `identity` | Keycloak 26.8.2 (OAuth 2.0 y OIDC) | Realm `ticketera`, roles y usuarios de prueba; importa el realm al arrancar |
| `catalog`, `sales`, `payments` | Python 3.13, FastAPI 0.121, SQLAlchemy 2 con Alembic, psycopg 3, uv; Ruff, mypy, import-linter y pytest | Arquitectura hexagonal (dominio, aplicación, infraestructura, API); contrato en `openapi.yaml` por servicio |
| `recommendation` | Las mismas herramientas que los otros servicios, sin base de datos; Chroma 1.5 embebido; API de Gemini, opcional | Recomienda eventos por significado y explica cada uno (sección 3.1) |
| `redis` | Redis 8.12 (Alpine) | Cache de `recommendation`: sin persistencia, con contraseña y hasta 64 MiB de memoria |
| `database` | PostgreSQL 18 (Alpine) | Una base y un rol por servicio, creados en el primer arranque |
| `alloy`, `loki`, `grafana` | Grafana Alloy 1.22, Loki 3.7, Grafana 13.3 | Recolectan, guardan y muestran la bitácora de solicitudes |
| Tests | pytest, Vitest, tests de contrato, prueba de humo en bash y Bruno | Corren dentro de Docker. GitHub Actions ejecuta en cada PR y en cada push a `main` todos menos las colecciones de Bruno, que se corren a mano |

Todas las imágenes están fijadas por digest, y los contenedores corren sin root y sin capacidades extra, salvo Alloy,
que necesita leer el socket de Docker (excepción registrada en
[ADR-0011](docs/adr/adr-0011-bitacora-http-y-observabilidad.md)).

### 3.1 Cómo funciona `recommendation`

El servicio combina una búsqueda por significado con un modelo de lenguaje que explica los resultados (RAG):

1. **Indexa.** Lee los eventos publicados de la API pública de `catalog`, al arrancar y cada 60 segundos, y convierte
   el texto de cada uno en un vector (*embedding*). Los guarda en un índice de Chroma que corre dentro del propio
   servicio.
2. **Consulta las compras.** Pide a `sales` las órdenes del cliente, con su mismo token.
3. **Busca.** Elige hasta 5 eventos parecidos a los que compró, al texto que escribió o a las dos cosas. Nunca incluye
   eventos que ya empezaron ni los que figuran en esas órdenes.
4. **Explica.** Le pide al modelo una frase por evento. El modelo no puede agregar, quitar ni reordenar eventos.
5. **Guarda el resultado** en Redis durante 30 minutos. Una compra nueva o un cambio en el índice lo invalidan.

La cache se conserva cuando se reinicia `recommendation`, así que no vuelve a gastar la cuota de Gemini. No hace más
rápidas las respuestas que la cache en memoria anterior ni permite correr más réplicas, porque el índice sigue siendo de
un solo proceso. Si Redis falla, el servicio recomienda igual, sin cache.

El campo `basis` de la respuesta dice en qué se basa la lista:

| `basis` | Cuándo aparece |
|---|---|
| `HISTORY` | El cliente tiene compras y no mandó texto |
| `PREFERENCES` | Mandó un texto y no tiene compras |
| `HISTORY_AND_PREFERENCES` | Tiene compras y mandó un texto: se alternan los resultados de las dos búsquedas |
| `UPCOMING` | No tiene compras ni mandó texto: son los próximos eventos, sin explicación |

Con una clave configurada, los vectores y las explicaciones son de Gemini. Sin ella, como en la CI, el servicio usa
modelos falsos y deterministas: busca por palabras clave y explica con una frase fija. Si Gemini falla al explicar,
los eventos llegan igual, sin explicación.

Las decisiones y sus alternativas están en [ADR-0012](docs/adr/adr-0012-recomendaciones-semanticas.md) y, las de la
cache, en [ADR-0013](docs/adr/adr-0013-cache-de-recomendaciones-en-redis.md); el contrato, en
[`services/recommendation/openapi.yaml`](services/recommendation/openapi.yaml); las specs y el diseño, en los changes
[`e2-semantic-recommendations`](openspec/changes/e2-semantic-recommendations/) y
[`e2-cache-strategy`](openspec/changes/e2-cache-strategy/).

## 4. Cómo levantarlo

Todo el sistema se levanta con un único `docker compose up` desde la raíz del repositorio, y nadie instala
dependencias del proyecto en su máquina: lint, tipos y tests también corren dentro de los contenedores.

**Requisitos:** Git y Docker con Compose. En Windows, WSL 2 con el clon dentro del sistema de archivos de Linux
(por ejemplo, `~/ticketera`), no en `/mnt/c`. Los requisitos completos están en [`CONTRIBUTE.md`](CONTRIBUTE.md).

1. Clonar el repositorio y crear la configuración local. `.env` no se sube a Git; los valores de `.env.example`
   sirven tal cual en local.

   ```bash
   git clone https://github.com/ticketera-topicos2-2026/ticketera.git
   cd ticketera
   cp .env.example .env
   ```

   Un clon anterior a la cache en Redis necesita una variable nueva: ver «Actualizar un clon que ya usabas» en
   [`CONTRIBUTE.md`](CONTRIBUTE.md#actualizar-un-clon-que-ya-usabas).

2. **Opcional: una clave gratuita de Gemini**, para que un modelo real busque y explique las recomendaciones. Sin ella
   todo funciona igual, con explicaciones de una frase fija. Para usarla, entrar a
   [Google AI Studio](https://aistudio.google.com/) con una cuenta de Google, elegir *Get API key*, crear una clave y
   pegarla en el archivo `.env`, en la línea `GEMINI_API_KEY=`. No hay que subirla a Git ni compartirla.

3. Levantar y esperar a que los 12 contenedores estén sanos. La primera vez descarga las imágenes y Keycloak importa
   el realm, así que tarda unos minutos.

   ```bash
   docker compose up -d --wait --wait-timeout 300
   ```

4. Comprobar los contenedores. El primer comando muestra el estado de cada uno; el segundo tiene que dar `12`:

   ```bash
   docker compose ps --format 'table {{.Service}}\t{{.Status}}'
   docker compose ps --format '{{.Health}}' | grep -c '^healthy$'
   ```

   Si el único que falla es `alloy`, que junta los logs, alcanza con reiniciarlo. Ningún servicio depende de él:

   ```bash
   docker compose restart alloy
   ```

5. Comprobar que <http://127.0.0.1:18080/healthz> responde 200 y que la página de estado de
   <http://localhost:5173> muestra los cuatro servicios en «Disponible».

El catálogo empieza vacío. La sección 5.5 carga eventos de prueba; después hay que esperar unos 70 segundos, hasta que
`recommendation` los lea en su próxima actualización.

| Variable de `.env` | Para qué sirve |
|---|---|
| `GATEWAY_PORT` (18080), `FRONTEND_PORT` (5173), `GRAFANA_PORT` (3000) | Los únicos puertos publicados, todos en `127.0.0.1` |
| `KC_BOOTSTRAP_ADMIN_USERNAME` y `KC_BOOTSTRAP_ADMIN_PASSWORD` | Administrador de la consola de Keycloak, creado en el primer arranque |
| `TEST_USER_*_PASSWORD` (4) | Contraseñas de los usuarios de prueba del realm |
| `GRAFANA_ADMIN_USER` y `GRAFANA_ADMIN_PASSWORD` | Acceso a Grafana (sin acceso anónimo) |
| `POSTGRES_PASSWORD` y `*_DB_PASSWORD` | Superusuario y un rol propio por base de cada servicio |
| `REDIS_PASSWORD` | Contraseña de la cache de `recommendation`: solo letras, números y guiones |
| `GEMINI_API_KEY` | Opcional: clave de Gemini para `recommendation`. Vacía, el servicio usa modelos falsos |

| Quiero… | Comando |
|---|---|
| Ver los logs de un servicio | `docker compose logs -f <servicio>` |
| Detener sin borrar datos | `docker compose down` |
| Empezar de cero (borra bases, realm, índice y logs) | `docker compose down -v` |
| Cargar eventos y compras de prueba | `tests/api/run.sh seed` |
| Correr los tests de un servicio | `docker compose run --rm catalog pytest` |
| Correr los tests de API con Bruno | `tests/api/run.sh catalog` (las demás, en la sección 6.2) |

Si el gateway responde 502 después de recrear un servicio, `docker compose restart gateway` lo resuelve, porque NGINX
resuelve las direcciones al arrancar. Otros problemas frecuentes, y cómo cambiar de modelos falsos a Gemini con el
sistema ya levantado, están en [`CONTRIBUTE.md`](CONTRIBUTE.md).

## 5. Cómo usarlo

Toda solicitud a la API entra por el gateway (<http://localhost:18080>), que valida el token contra Keycloak, agrega
un *correlation id* y la deriva al servicio. Las rutas públicas son `/api/<servicio>/health`, el catálogo público y
`/auth/`. Sin token válido el gateway responde 401; con token pero sin el rol necesario, el servicio responde 403.

### 5.1 Accesos y usuarios

Todas las credenciales salen del `.env` local y ninguna está en el repositorio.

| Qué | Dirección | Cómo se entra |
|---|---|---|
| Página de estado | <http://localhost:5173> | Sin login |
| API (gateway) | `http://localhost:18080/api/<servicio>/` | Token Bearer, salvo en las rutas públicas |
| Consola de Keycloak | <http://localhost:18080/auth/admin/> | `KC_BOOTSTRAP_ADMIN_USERNAME` y `KC_BOOTSTRAP_ADMIN_PASSWORD` |
| Grafana | <http://localhost:3000> | `GRAFANA_ADMIN_USER` y `GRAFANA_ADMIN_PASSWORD` |
| Base de datos | Sin puerto publicado | `docker compose exec database sh -c 'psql -U "$POSTGRES_USER" -d postgres'` |

El realm `ticketera` trae cuatro usuarios de prueba, uno por rol y un segundo dueño para probar la propiedad de los
eventos. Sus contraseñas son las variables `TEST_USER_*_PASSWORD` de `.env`.

| Usuario | Rol | Para qué sirve |
|---|---|---|
| `test-admin` | `ADMIN` | Cargar el inventario de ventas y ver todos los eventos |
| `test-event-owner` | `EVENT_OWNER` | Crear, editar y publicar sus eventos |
| `test-other-event-owner` | `EVENT_OWNER` | Comprobar que un dueño no ve ni toca los eventos de otro (404) |
| `test-client` | `CLIENT` | Consultar asientos, comprar entradas y pedir recomendaciones |

### 5.2 Cómo viaja una solicitud

1. El cliente llama a `http://localhost:18080/api/<servicio>/<ruta>` con el encabezado
   `Authorization: Bearer <token>`.
2. NGINX le asigna un *correlation id* y, si la ruta no es pública, hace una subsolicitud interna (`auth_request`) al
   endpoint `userinfo` de Keycloak. Si el token falta, venció o no tiene el scope `openid`, responde 401 sin llegar
   al servicio.
3. Con el token válido, deriva la solicitud al servicio por la red interna de Docker, junto con el *correlation id*.
4. El servicio lee del token el usuario (`sub`) y sus roles, y autoriza la operación; si el rol no alcanza, responde
   403.
5. El servicio trabaja solo con su propia base en PostgreSQL y responde. `recommendation` usa su índice y le pide las
   compras a `sales`, con el mismo token y el mismo *correlation id*. El gateway devuelve la respuesta con el
   encabezado `X-Correlation-ID`.
6. El gateway y el servicio escriben una línea JSON con el resultado y la duración; Alloy la recolecta y Loki la
   guarda.

Si Keycloak o el servicio no responden, el gateway devuelve 502 y las demás rutas siguen funcionando.

### 5.3 Cómo obtener un token

Para probar la API a mano se pide un token al cliente `ticketera-api-tests` con usuario y contraseña; el scope
`openid` es obligatorio. El token dura 60 s: pasado ese tiempo el gateway responde 401 y hay que pedir otro. El
comando lee la contraseña sin mostrarla, para que no quede en el historial:

```bash
read -rsp 'Contraseña: ' password; echo
token=$(curl -s --data-urlencode grant_type=password \
  --data-urlencode client_id=ticketera-api-tests \
  --data-urlencode username=test-event-owner \
  --data-urlencode scope=openid --data-urlencode password@- \
  http://localhost:18080/auth/realms/ticketera/protocol/openid-connect/token \
  < <(printf '%s' "$password") | sed -E 's/.*"access_token":"([^"]+)".*/\1/')
unset password
```

Para actuar con otro rol se cambia `username`, por ejemplo `test-admin` para cargar el inventario. Cada solicitud
lleva después el encabezado `Authorization: Bearer $token`.

Para `test-client` hay un atajo. Esta función toma su contraseña de `.env`, sin mostrarla ni cargar el resto del
archivo, y deja el token en la misma variable `token`. Se define una vez por terminal, desde la raíz del repositorio:

```bash
pedir_token() {
  token=$(sed -n 's/^TEST_USER_CLIENT_PASSWORD=//p' .env | tr -d '\r\n' |
    curl -s --data-urlencode grant_type=password --data-urlencode client_id=ticketera-api-tests \
      --data-urlencode username=test-client --data-urlencode scope=openid --data-urlencode password@- \
      http://localhost:18080/auth/realms/ticketera/protocol/openid-connect/token |
    sed -nE 's/.*"access_token":"([^"]+)".*/\1/p')
  if [ -n "$token" ]; then echo "Token de test-client listo: dura 60 s"; else echo "No se pudo obtener el token"; fi
}
```

### 5.4 Recorrido de punta a punta

El ejemplo crea un evento con una platea numerada de tres asientos, lo publica, carga el inventario y compra una
entrada. `<id>` es el id que devuelve la creación del evento. Los contratos completos están en
[`services/catalog/openapi.yaml`](services/catalog/openapi.yaml) y
[`services/sales/openapi.yaml`](services/sales/openapi.yaml).

1. **Crear el evento** (token de `test-event-owner`). `POST /api/catalog/manage/events` con una `Idempotency-Key`
   nueva crea un borrador y responde 201 con su `id`, `status: DRAFT` y `version: 1`:

   ```bash
   curl -s -X POST http://localhost:18080/api/catalog/manage/events \
     -H "Authorization: Bearer $token" -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid)" \
     -H 'Content-Type: application/json' -d '{"title": "Recital de prueba", "type": "CONCERT",
     "organizer_name": "GoPass", "starts_at": "2027-12-20T21:00:00-03:00",
     "venue": {"name": "Teatro Central", "city": "Córdoba"},
     "zones": [{"code": "PLATEA", "name": "Platea", "modality": "NUMBERED", "seat_count": 3}]}'
   ```

2. **Editarlo, si hace falta.** `PUT /api/catalog/manage/events/<id>` reemplaza el borrador con el cuerpo completo
   más la `version` leída. Con una versión vieja responde 409, y para otro dueño, 404.
3. **Publicarlo.** `POST /api/catalog/manage/events/<id>/publish` responde 200. Sin zonas o con fecha pasada responde
   422, y publicarlo de nuevo no cambia nada.
4. **Verlo en el catálogo público**, sin token. `GET /api/catalog/events` lista los eventos publicados futuros
   (filtros `type`, `starts_from`, `starts_to`, `limit` y `offset`), y `GET /api/catalog/events/<id>` devuelve el
   detalle con los asientos `PLATEA-1` a `PLATEA-3`.
5. **Cargar el inventario** (token de `test-admin`). Cada servicio tiene su base, así que en la Etapa I el
   administrador copia los asientos a ventas con el mismo id de evento y les pone precio en centavos. Responde 201, y
   una segunda carga responde 409:

   ```bash
   curl -s -X POST http://localhost:18080/api/sales/events/<id>/inventory \
     -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
     -d '{"seats": [{"seat_id": "PLATEA-1", "category": "PLATEA", "price_centavos": 1500000},
     {"seat_id": "PLATEA-2", "category": "PLATEA", "price_centavos": 1500000},
     {"seat_id": "PLATEA-3", "category": "PLATEA", "price_centavos": 1500000}]}'
   ```

6. **Ver los asientos disponibles** (token de `test-client` o `test-admin`): `GET /api/sales/events/<id>/seats`; con
   `?status=SOLD`, los vendidos.
7. **Comprar** (token de `test-client`). La `Idempotency-Key` identifica la compra: se genera una vez y se reusa en
   los reintentos. Responde 201 con la orden `CONFIRMED`, el total en centavos y un ticket con su código por cada
   asiento:

   ```bash
   key=$(cat /proc/sys/kernel/random/uuid)
   curl -s -X POST http://localhost:18080/api/sales/events/<id>/orders \
     -H "Authorization: Bearer $token" -H "Idempotency-Key: $key" \
     -H 'Content-Type: application/json' -d '{"seat_ids": ["PLATEA-1"]}'
   ```

8. **Probar la idempotencia.** Repetir el mismo comando, con la misma `$key` y el mismo cuerpo, devuelve la misma
   orden sin duplicar tickets. La misma clave con otro cuerpo responde 422, y otra compra de `PLATEA-1`, con otra
   clave o de otro cliente, responde 409 porque el asiento ya se vendió.
9. **Consultar la orden**: `GET /api/sales/orders/<order_id>`. Solo la ven su comprador y un `ADMIN`; para cualquier
   otro usuario responde 404.

El mismo recorrido se corre de forma automática con Bruno (sección 6.2).

### 5.5 Recomendaciones, paso a paso

Cada bloque se puede copiar tal cual, en la misma terminal y desde la raíz del repositorio. Necesita la función
`pedir_token` de la sección 5.3.

1. **Cargar los datos de prueba** y esperar a que el servicio los indexe. Son 11 eventos publicados, con sus asientos,
   y 2 compras de conciertos de rock de `test-client`. Se puede repetir sin duplicar nada.

   ```bash
   tests/api/run.sh seed
   sleep 70
   ```

2. **Pedir recomendaciones sin texto.** Como `test-client` ya compró, se basan en su historial:

   ```bash
   pedir_token
   curl -s http://localhost:18080/api/recommendation/recommendations -H "Authorization: Bearer $token" |
     docker compose exec -T recommendation python -m json.tool --no-ensure-ascii
   ```

   La respuesta trae hasta 5 eventos, del más al menos parecido. Estos son los dos primeros, sin clave de Gemini:

   ```json
   {
       "basis": "HISTORY",
       "items": [
           {
               "event_id": "787cf968-d0fe-4d58-a5c2-6167a2798bc0",
               "title": "Festival de Rock del Litoral",
               "type": "FESTIVAL",
               "starts_at": "2027-05-15T18:00:00Z",
               "venue": {
                   "name": "Parque de la Costa",
                   "city": "Santa Fe"
               },
               "explanation": "Te puede interesar «Festival de Rock del Litoral», un festival."
           },
           {
               "event_id": "5346077a-cdf2-46b2-8ca8-d17cc67a6d8a",
               "title": "Jazz al Atardecer",
               "type": "CONCERT",
               "starts_at": "2027-03-20T21:00:00Z",
               "venue": {
                   "name": "Terraza del Club",
                   "city": "Buenos Aires"
               },
               "explanation": "Te puede interesar «Jazz al Atardecer», un concierto."
           }
       ]
   }
   ```

   Los dos conciertos comprados no aparecen. Con Gemini, la explicación del primero fue: «Este festival de rock es
   ideal para ti, ya que has comprado entradas para eventos similares de rock anteriormente».

3. **Pedirlas con un texto de preferencia**, de hasta 200 caracteres. Ahora `basis` es `HISTORY_AND_PREFERENCES` y la
   lista alterna eventos de música y obras de teatro. El texto llega a Gemini si hay una clave: no debe llevar datos
   personales.

   ```bash
   pedir_token
   curl -s -G http://localhost:18080/api/recommendation/recommendations -H "Authorization: Bearer $token" \
     --data-urlencode 'preference_text=Me gusta el teatro clásico' |
     docker compose exec -T recommendation python -m json.tool --no-ensure-ascii
   ```

4. **Comprar el primer evento recomendado.** El bloque toma su id de la lista y compra el asiento `PLATEA-1`. Responde
   con la orden `CONFIRMED`:

   ```bash
   pedir_token
   evento=$(curl -s http://localhost:18080/api/recommendation/recommendations -H "Authorization: Bearer $token" |
     grep -o '"event_id":"[^"]*"' | head -n 1 | cut -d '"' -f 4)
   curl -s -X POST "http://localhost:18080/api/sales/events/$evento/orders" \
     -H "Authorization: Bearer $token" -H "Idempotency-Key: $(cat /proc/sys/kernel/random/uuid)" \
     -H 'Content-Type: application/json' -d '{"seat_ids": ["PLATEA-1"]}'; echo
   ```

5. **Pedirlas de nuevo.** El evento comprado ya no está, aunque la respuesta anterior estuviera en la cache: el
   servicio consulta las compras en cada pedido. El último comando tiene que dar `0`:

   ```bash
   pedir_token
   curl -s http://localhost:18080/api/recommendation/recommendations -H "Authorization: Bearer $token" |
     grep -c "$evento"
   ```

Para ver `PREFERENCES` y `UPCOMING` hace falta un cliente sin compras. Con `sales` detenido, el servicio recomienda
como si no las hubiera:

```bash
docker compose stop sales
pedir_token
curl -s http://localhost:18080/api/recommendation/recommendations -H "Authorization: Bearer $token" |
  grep -o '"basis":"[^"]*"'
curl -s -G http://localhost:18080/api/recommendation/recommendations -H "Authorization: Bearer $token" \
  --data-urlencode 'preference_text=Me gusta el teatro clásico' | grep -o '"basis":"[^"]*"'
docker compose start sales
```

### 5.6 Cómo ver la bitácora en Grafana

1. Entrar a <http://localhost:3000> con `GRAFANA_ADMIN_USER` y `GRAFANA_ADMIN_PASSWORD` de `.env`; no hay acceso
   anónimo.
2. Abrir *Dashboards → Ticketera → Request log*: muestra las solicitudes por servicio y por clase de status, y los
   percentiles 50, 95 y 99 de la duración.
3. Para seguir una solicitud, tomar su id del encabezado `X-Correlation-ID` (por ejemplo, con `curl -i`) y pegarlo en
   el campo *Correlation id* del tablero: aparecen juntas la línea del gateway y la del servicio.
4. Para consultas propias, ir a *Explore*, elegir la fuente Loki y filtrar por la etiqueta `service`, por ejemplo
   `{service="sales"} | json | status >= 500` para los errores de ventas, o `{service=~".+"} |= "<correlation id>"`
   para una solicitud.

Las líneas nunca llevan tokens, encabezados, cuerpos ni el query string, y registran la plantilla de la ruta
(`/events/{event_id}/orders`), no la ruta pedida. Loki las guarda 7 días.

### 5.7 Respuestas de error

| Código | Quién responde | Cuándo |
|---|---|---|
| 400 | Servicio | Falta la `Idempotency-Key` o no es un UUID |
| 401 | Gateway | Sin token, con el token vencido o sin el scope `openid` |
| 403 | Servicio | El rol no alcanza, por ejemplo un `CLIENT` que carga inventario |
| 404 | Servicio | El recurso no existe, no está publicado o pertenece a otro usuario |
| 409 | Servicio | Asiento ya vendido, inventario ya cargado o versión vieja al editar |
| 422 | Servicio | Datos inválidos, publicar sin zonas o con fecha pasada, la misma clave con otro cuerpo, o un texto de preferencia de más de 200 caracteres |
| 502 | Gateway | Keycloak o el servicio no responden |
| 503 | Servicio | `recommendation` no puede leer su índice |

### 5.8 Limitaciones conocidas

- **Explicaciones de Gemini:** pueden faltar algunas o decir por qué un evento no encaja. La lista de eventos no
  cambia ([#69](https://github.com/ticketera-topicos2-2026/ticketera/issues/69)).
- **`sales` sin responder:** se puede recomendar un evento que el cliente ya compró (NEG-008 de
  [ADR-0012](docs/adr/adr-0012-recomendaciones-semanticas.md)).
- **Cuota gratuita de Gemini:** indexar usa una solicitud por evento, con un máximo de 100 por minuto y 1000 por día.
  Al agotarse, los eventos nuevos esperan y las explicaciones llegan en `null` ([todos
  los límites](openspec/changes/e2-semantic-recommendations/design.md#open-questions)).

## 6. Pruebas

Todas las pruebas corren dentro de contenedores. La CI ejecuta en cada pull request y en cada push a `main` los tests
de cada servicio, la prueba de humo y el aislamiento de las bases; las colecciones de Bruno se corren a mano.

### 6.1 Tests de cada servicio

```bash
docker compose run --rm catalog pytest     # unitarias, de integración, de aceptación y de contrato
docker compose run --rm catalog bin/lint   # Ruff e import-linter
docker compose run --rm catalog mypy       # tipos
```

Lo mismo vale para `sales` y `recommendation`. Los tests de `recommendation` no necesitan la clave de Gemini, pero sí
Redis, que el comando levanta solo. `payments` es un esqueleto
con `/health`: la pasarela de pagos quedó fuera de la Etapa II (D-40) y sigue pendiente.

Para correr solo los tests de contrato, que comparan cada `openapi.yaml` con la API que genera el servicio:

```bash
docker compose run --rm recommendation pytest tests/test_openapi_contract.py
```

### 6.2 Tests de API con Bruno

[Bruno](https://www.usebruno.com/) es un cliente de API, como Postman, cuyas colecciones son archivos de texto
versionados en el repositorio, una por servicio en [`tests/api/`](tests/api/). El script
[`tests/api/run.sh`](tests/api/run.sh) corre una colección contra el sistema levantado dentro de un contenedor de
Node, así que no hace falta instalar Bruno ni Postman. Antes de empezar pide tokens reales a `ticketera-api-tests`
para los cuatro usuarios de prueba, con las contraseñas de `.env`.

La colección de ventas usa un id de evento (`ev-smoke-1`) y claves de idempotencia fijos, así que pasa una sola vez
sobre una base recién creada. Para correr todas desde cero (`docker compose down -v` borra los datos locales):

```bash
docker compose down -v && docker compose up -d --wait --wait-timeout 300
tests/api/run.sh sales
tests/api/run.sh catalog
tests/api/run.sh platform
tests/api/run.sh seed
tests/api/run.sh recommendation
```

`recommendation` va siempre después de `seed`, y espera hasta 40 segundos a que los eventos estén indexados. Cada
corrida compra un evento, así que una base limpia que solo tiene los datos de `seed` alcanza para 9 corridas; cada
compra hecha a mano en la sección 5.5 usa una. Cuando no quedan eventos, la colección lo avisa: para seguir hay que
empezar de cero, o correr `tests/api/run.sh catalog`, que publica un evento más, y esperar un minuto.

El comando termina con código 0 si pasan todos los pedidos y sus comprobaciones; si no puede obtener un token, se
detiene y nombra el usuario.

| Colección | Pedidos | Qué comprueba |
|---|---|---|
| `sales` | 11 | Carga del inventario, asientos disponibles, compra, reintento con la misma clave (misma orden), compra del mismo asiento (409) y lista de órdenes propias, con sus permisos |
| `catalog` | 13 | Creación del borrador y reintentos con la misma clave, permisos (403 a un cliente, 404 a otro dueño, 401 sin token), edición con versión actual y vieja, publicación, catálogo público y detalle con asientos |
| `platform` | 2 | El gateway agrega un *correlation id* a cada pedido y reemplaza el que manda el cliente |
| `seed` | 35 | Carga los datos de prueba: 11 eventos publicados con su inventario y 2 compras de `test-client` |
| `recommendation` | 10 | Contrato de la respuesta, permisos (403 y 401), límite de 200 caracteres (422) y que un evento comprado deja de recomendarse |

### 6.3 Prueba de humo y tests de plataforma

La prueba de humo prueba cada servicio a través del gateway, con el sistema levantado; necesita `curl` 8.1 o posterior
en el host. No borra los datos.

```bash
export COMPOSE_FILE=docker-compose.yml:tests/smoke/compose.echo.yml
docker compose up -d --wait --wait-timeout 300
tests/smoke/smoke-test.sh --require-echo
tests/platform/database-isolation.sh
docker compose down
```

`tests/smoke/compose.echo.yml` agrega un contenedor `echo` para las pruebas de reenvío de encabezados; nunca forma
parte del sistema real. Para volver al sistema normal, sin ese contenedor:

```bash
unset COMPOSE_FILE
docker compose up -d --wait
```

## 7. Flujo de OpenSpec

Cada feature es un *change* de OpenSpec: una carpeta `openspec/changes/<nombre>/` con la propuesta, las specs, el
diseño y las tareas, que se escribe y se aprueba antes del código. Las specs de un change son *deltas*: los
requisitos que agrega, modifica o quita respecto de las specs vigentes de `openspec/specs/`. Los tres integrantes
usan OpenSpec 1.14.1 con el mismo perfil de workflows, y las reglas comunes del copiloto viven en
[`AGENTS.md`](AGENTS.md), que [`CLAUDE.md`](CLAUDE.md) importa.

1. **Explorar** (`/opsx:explore`): el copiloto lee el código y las specs, y conversa sin escribir archivos.
2. **Planificar** (`/opsx:new` y `/opsx:continue`): genera `proposal.md` (por qué y qué), las specs con requisitos y
   escenarios WHEN/THEN, `design.md` (cómo, con decisiones numeradas) y `tasks.md`, donde cada tarea tiene un
   *Verify* que dice cómo comprobarla.
3. **Validar y revisar**: `openspec validate --strict` y un PR de planificación con `Refs #n`, que aprueba otro
   integrante.
4. **Implementar** (`/opsx:apply`): una tarea por vez, en TDD. El commit `test(...)` con el test en rojo va antes del
   `feat(...)` que lo pone en verde, y la tarea se marca solo cuando su *Verify* pasa completo.
5. **Registrar las decisiones de arquitectura**: las importantes se escriben como ADR con la skill
   `create-architectural-decision-record`, dentro del change que implementa la decisión, como una tarea más de su
   `tasks.md`, y su `design.md` lo enlaza. Solo lleva ADR una decisión difícil de revertir, que sorprendería sin
   contexto y que salió de un trade-off real. El índice está en [`docs/adr/README.md`](docs/adr/README.md).
6. **Cerrar** (`/opsx:verify` y `/opsx:archive`): el PR de implementación lleva `Closes #n`; al archivar, el change
   pasa a `openspec/changes/archive/` y sus deltas se fusionan en las specs vigentes.

El primer change fue el propio flujo de trabajo (`project-bootstrap`), como pidió la cátedra; su archivo va primero
porque los changes de la Etapa I modifican specs que recién existen cuando él se archiva.

## 8. Flujo de trabajo en GitHub

Todo cambio llega a `main` por pull request revisado por otra persona. La organización `ticketera-topicos2-2026`
exige doble factor de autenticación (2FA) a sus miembros y agrupa a los tres en el team `ticketera-devs`.

**Protección de `main`** (ruleset `proteger-main`, sin excepciones, ni siquiera para administradores):

- Prohibido el push directo, el *force push* y borrar la rama; GitHub rechaza el push directo con el error GH013.
- Pull request obligatorio con una aprobación; un commit nuevo invalida las aprobaciones anteriores y el último push
  lo aprueba alguien distinto de quien lo hizo.
- Conversaciones resueltas antes de integrar, y tres checks de la CI obligatorios: `openspec-validate`, `quality`
  (lint, tipos y tests de cada servicio) y `smoke-test` (levanta todo y prueba cada servicio a través del gateway).
- Solo *squash and merge*; la rama remota se borra sola al integrar.

**Ciclo de un cambio:**

1. **Issue** para cada change, grupo del bootstrap o cambio de comportamiento, CI o Compose; título en inglés y
   cuerpo en español. Las erratas y los cambios menores van sin issue, explicado en el PR.
2. **Rama** `feature/<change-o-tema>` desde `main` actualizado, con commits en
   [Conventional Commits](https://www.conventionalcommits.org/) en inglés (`test(sales): …`, `feat(sales): …`).
3. **Pull request** con título en inglés, descripción en español, `Refs #n` o `Closes #n` y la sección obligatoria
   «Uso de IA» de la [plantilla](.github/pull_request_template.md).
4. **Revisión cruzada** asignada por [`CODEOWNERS`](.github/CODEOWNERS): B revisa a A, C revisa a B y A revisa a C.
   Los cambios a `docs/PLAN.md` y `openspec/config.yaml` los aprueban los otros dos. Una IA puede ayudar a revisar,
   pero aprueba una persona.
5. **Integración**: con la aprobación y la CI en verde, integra el autor del PR.

La CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) corre en cada pull request y en cada push a `main`, en
GitHub Actions y dentro de Docker Compose, con las acciones fijadas por SHA y un token de solo lectura. El avance
diario se registra en [`docs/bitacora/`](docs/bitacora/README.md), con la evidencia de cada tarea en
`docs/bitacora/evidencia/`. La guía completa para contribuir está en [`CONTRIBUTE.md`](CONTRIBUTE.md).

## 9. Herramientas de IA y entornos

Cada integrante eligió su copiloto, con una condición: que ejecute los comandos de OpenSpec. El repositorio trae las
integraciones para Claude Code (`.claude/`), OpenCode (`.opencode/`, la sugerida por la cátedra) y Antigravity
(`.agents/`), y las tres leen las mismas reglas de [`AGENTS.md`](AGENTS.md): DDD, TDD, todo dentro de Docker y una
tarea por vez.

| Integrante | Entorno de trabajo | Copiloto de IA |
|---|---|---|
| A · Eduardo Piray | Windows con WSL 2 (Ubuntu), Docker Desktop y VS Code del lado de WSL | Claude Code en VS Code y en la terminal; Claude (proyecto en claude.ai) para planificar, revisar PR y redactar |
| B · Ariel Bulacio | Windows con WSL 2 y Docker | Antigravity con Gemini y Claude Code |
| C · Gustavo Futo | Windows 11 con Docker Desktop (motor WSL 2) | Antigravity con Gemini y OpenCode |

El repositorio trae los workflows de OpenSpec como skills para cada copiloto (de `openspec-explore` a
`openspec-archive-change`), y los ADR se escriben con la skill `create-architectural-decision-record`. La IA se guía
paso a paso (explorar, luego una tarea), cada PR declara en «Uso de IA» qué herramienta se usó y para qué, y todo
código generado lo revisa y lo aprueba otra persona.

## 10. Estructura del repositorio y documentación

```text
ticketera/
├── .agents/ .claude/ .opencode/   # Integraciones de OpenSpec para cada copiloto
├── .github/                       # CI, CODEOWNERS y plantilla de PR
├── openspec/                      # config.yaml, specs/ vigentes y changes/
├── frontend/                      # React
├── services/
│   ├── catalog/                   # FastAPI, arquitectura hexagonal
│   ├── sales/
│   ├── payments/
│   └── recommendation/            # Recomendaciones: índice de Chroma, Gemini y cache en Redis
├── infra/                         # database, gateway (NGINX), keycloak (realm) y observability
├── docs/
│   ├── PLAN.md                    # Plan del proyecto y decisiones
│   ├── adr/                       # Architecture Decision Records
│   ├── bitacora/                  # Bitácora del equipo y evidencias
│   └── mockups/                   # Mockups de identidad, catálogo y ventas
├── tests/
│   ├── api/                       # Colecciones de Bruno y datos de prueba
│   ├── platform/                  # Tests de la plataforma (realm, bitácora, aislamiento)
│   └── smoke/                     # Prueba de humo y mediciones de tiempos
├── scripts/                       # Verificaciones auxiliares
├── docker-compose.yml
├── .env.example
├── AGENTS.md
├── CLAUDE.md
├── CONTRIBUTE.md
└── LICENSE
```

| Documento | Para qué |
|---|---|
| [`docs/PLAN.md`](docs/PLAN.md) | Requisitos, decisiones (D-xx), etapas y reglas del proyecto |
| [`openspec/config.yaml`](openspec/config.yaml) | Contexto y reglas que OpenSpec le pasa al copiloto |
| [`docs/adr/`](docs/adr/README.md) | Decisiones de arquitectura con su índice |
| [`docs/mockups/`](docs/mockups/) | Mockups de las pantallas de cada feature |
| [`docs/bitacora/`](docs/bitacora/README.md) | Avance del equipo y evidencias |
| [`CONTRIBUTE.md`](CONTRIBUTE.md) | Cómo llevar un cambio desde una issue hasta `main` |
| [`AGENTS.md`](AGENTS.md) | Reglas comunes para los copilotos de IA |

## Licencia

[MIT](LICENSE).
