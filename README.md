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

El informe de la Etapa I, con este mismo contenido en formato de documento, está en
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
| `CLIENT` | Explora el catálogo público y compra entradas |

| Etapa | Alcance |
|---|---|
| **I** (entregada el 25/11/2026) | API gateway con identidad, bitácora HTTP con medición de tiempos, catálogo mínimo de eventos y compra idempotente, que resuelve la doble venta |
| **II** | Pagos, recomendaciones y cache |
| **III** | Colas de venta, devoluciones, búsqueda y prueba de estrés |

En la Etapa I cuentan las APIs funcionales, los tests y los mockups. Las pantallas de React de cada feature quedan
para después del 25/11, por decisión del equipo.

## 2. Estado del proyecto

Las cuatro features del core de la Etapa I están en `main` con sus APIs, tests y mockups, sobre un esqueleto que
levanta 10 contenedores con un solo comando. Hay 11 ADR (registros de decisiones de arquitectura) en
[`docs/adr/`](docs/adr/README.md).

| Change de OpenSpec | Responsable | Qué entrega | Estado |
|---|---|---|---|
| [`project-bootstrap`](openspec/changes/project-bootstrap/) | Los tres, por área | Base de datos, Keycloak, gateway, servicios con `/health`, página de estado, CI con tres checks obligatorios y onboarding en un clon limpio | 64 de 78 tareas; falta el cierre y archivo |
| [`e1-identity-access`](openspec/changes/e1-identity-access/) | A | Validación de tokens en el gateway, realm con roles y 4 usuarios de prueba, rutas públicas, mockups, ADR-0010 | Backend completo; faltan las pantallas |
| [`e1-request-log`](openspec/changes/e1-request-log/) | B | Una línea JSON por solicitud con duración y *correlation id*, recolección con Alloy, Loki y Grafana, ADR-0011 | 21 de 21 tareas |
| [`e1-event-catalog`](openspec/changes/e1-event-catalog/) | B | API de gestión (borradores, edición con versión, publicación) y catálogo público | 20 de 22; faltan las pantallas |
| [`e1-idempotent-purchase`](openspec/changes/e1-idempotent-purchase/) | C | Inventario de asientos, consulta de disponibles y compra idempotente con `Idempotency-Key`; ADR-0007 a 0009 | 22 de 24; faltan las pantallas |

La última corrida completa sobre una base limpia dio: prueba de humo 161 de 161, tests de plataforma 54 de 54,
aislamiento de bases 10 de 10, colecciones de Bruno de ventas 5 de 5, catálogo 13 de 13 y plataforma 2 de 2, y
latencia p95 de 15 ms a través del gateway.

## 3. Arquitectura y tecnologías

Cada servicio es un contenedor con su propia base lógica, y el único acceso a la API es el gateway: los servicios no
publican puertos y ninguno lee la base de otro. El gateway valida cada token contra Keycloak antes de derivar la
solicitud; los servicios solo autorizan por rol. Alloy, Loki y Grafana forman la observabilidad, en su propia red, y
ningún servicio depende de ellos.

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
        database[("database<br/>PostgreSQL 18<br/>una base por servicio")]
    end

    subgraph observability["Red observability"]
        alloy["alloy<br/>lee los logs por el socket de Docker"]
        loki["loki"]
        grafana["grafana · :3000"]
    end

    user --> frontend
    user --> gateway
    user --> grafana
    gateway -->|auth_request a /userinfo| identity
    gateway --> catalog
    gateway --> sales
    gateway --> payments
    identity --> database
    catalog --> database
    sales --> database
    alloy --> loki
    grafana --> loki
```

El gateway es el único contenedor conectado a las redes `edge` y `backend`. Solo se publican en `127.0.0.1` los
puertos del gateway (18080), el frontend (5173) y Grafana (3000).

| Componente | Tecnología | Qué hace |
|---|---|---|
| `frontend` | React 19, TypeScript 6, Vite 8 sobre Node 24; Vitest | Página de estado; las pantallas de cada feature llegan con Tailwind CSS y shadcn/ui |
| `gateway` | NGINX 1.28 (imagen sin privilegios) | Rutas `/api/<servicio>/` sin versión, validación del token con `auth_request` contra `/userinfo`, CORS, *correlation id* y 502 si un servicio cae |
| `identity` | Keycloak 26.8.2 (OAuth 2.0 y OIDC) | Realm `ticketera`, roles y usuarios de prueba; importa el realm al arrancar |
| `catalog`, `sales`, `payments` | Python 3.13, FastAPI 0.121, SQLAlchemy 2 con Alembic, psycopg 3, uv; Ruff, mypy, import-linter y pytest | Arquitectura hexagonal (dominio, aplicación, infraestructura, API); contrato en `openapi.yaml` por servicio |
| `database` | PostgreSQL 18 (Alpine) | Una base y un rol por servicio, creados en el primer arranque |
| `alloy`, `loki`, `grafana` | Grafana Alloy 1.22, Loki 3.7, Grafana 13.3 | Recolectan, guardan y muestran la bitácora de solicitudes |
| Tests y CI | Bruno, tests de contrato, prueba de humo en bash, GitHub Actions | Corren dentro de Docker, igual en las máquinas y en la CI |

Todas las imágenes están fijadas por digest, y los contenedores corren sin root y sin capacidades extra, salvo Alloy,
que necesita leer el socket de Docker (excepción registrada en
[ADR-0011](docs/adr/adr-0011-bitacora-http-y-observabilidad.md)).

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

2. Levantar y esperar a que los 10 contenedores estén sanos. La primera vez descarga las imágenes y Keycloak importa
   el realm, así que tarda unos minutos.

   ```bash
   docker compose up -d --wait --wait-timeout 300
   docker compose ps
   ```

3. Comprobar que <http://127.0.0.1:18080/healthz> responde 200 y que la página de estado de
   <http://localhost:5173> muestra los tres servicios en «Disponible».

| Variable de `.env` | Para qué sirve |
|---|---|
| `GATEWAY_PORT` (18080), `FRONTEND_PORT` (5173), `GRAFANA_PORT` (3000) | Los únicos puertos publicados, todos en `127.0.0.1` |
| `KC_BOOTSTRAP_ADMIN_USERNAME` y `KC_BOOTSTRAP_ADMIN_PASSWORD` | Administrador de la consola de Keycloak, creado en el primer arranque |
| `TEST_USER_*_PASSWORD` (4) | Contraseñas de los usuarios de prueba del realm |
| `GRAFANA_ADMIN_USER` y `GRAFANA_ADMIN_PASSWORD` | Acceso a Grafana (sin acceso anónimo) |
| `POSTGRES_PASSWORD` y `*_DB_PASSWORD` | Superusuario y un rol propio por base de cada servicio |

| Quiero… | Comando |
|---|---|
| Ver los logs de un servicio | `docker compose logs -f <servicio>` |
| Detener sin borrar datos | `docker compose down` |
| Empezar de cero (bases, realm y logs) | `docker compose down -v` |
| Correr los tests de un servicio | `docker compose run --rm catalog pytest` |
| Correr los tests de API con Bruno | `tests/api/run.sh catalog` (también `sales` y `platform`) |

Si el gateway responde 502 después de recrear un servicio, `docker compose restart gateway` lo resuelve, porque NGINX
resuelve las direcciones al arrancar. Si Alloy queda *unhealthy* en un arranque en frío,
`docker compose restart alloy`; ningún servicio depende de él.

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
| `test-client` | `CLIENT` | Consultar asientos y comprar entradas |

### 5.2 Cómo viaja una solicitud

1. El cliente llama a `http://localhost:18080/api/<servicio>/<ruta>` con el encabezado
   `Authorization: Bearer <token>`.
2. NGINX le asigna un *correlation id* y, si la ruta no es pública, hace una subsolicitud interna (`auth_request`) al
   endpoint `userinfo` de Keycloak. Si el token falta, venció o no tiene el scope `openid`, responde 401 sin llegar
   al servicio.
3. Con el token válido, deriva la solicitud al servicio por la red interna de Docker, junto con el *correlation id*.
4. El servicio lee del token el usuario (`sub`) y sus roles, y autoriza la operación; si el rol no alcanza, responde
   403.
5. El servicio trabaja solo con su propia base en PostgreSQL y responde. El gateway devuelve la respuesta con el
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

Para actuar con otro rol se cambia `username`, por ejemplo `test-client` para comprar. Cada solicitud lleva después
el encabezado `Authorization: Bearer $token`.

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
     "organizer_name": "GoPass", "starts_at": "2026-12-20T21:00:00-03:00",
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

### 5.5 Cómo ver la bitácora en Grafana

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

### 5.6 Respuestas de error

| Código | Quién responde | Cuándo |
|---|---|---|
| 400 | Servicio | Falta la `Idempotency-Key` o no es un UUID |
| 401 | Gateway | Sin token, con el token vencido o sin el scope `openid` |
| 403 | Servicio | El rol no alcanza, por ejemplo un `CLIENT` que carga inventario |
| 404 | Servicio | El recurso no existe, no está publicado o pertenece a otro usuario |
| 409 | Servicio | Asiento ya vendido, inventario ya cargado o versión vieja al editar |
| 422 | Servicio | Datos inválidos, publicar sin zonas o con fecha pasada, o la misma clave con otro cuerpo |
| 502 | Gateway | Keycloak o el servicio no responden |

## 6. Pruebas

Todas las pruebas corren dentro de contenedores, igual en las máquinas del equipo y en la CI.

### 6.1 Tests de cada servicio

```bash
docker compose run --rm catalog pytest     # unitarias, de integración, de aceptación y de contrato
docker compose run --rm catalog bin/lint   # Ruff e import-linter
docker compose run --rm catalog mypy       # tipos
```

Lo mismo vale para `sales`. `payments` es por ahora un esqueleto con `/health` y llega con la Etapa II.

### 6.2 Tests de API con Bruno

[Bruno](https://www.usebruno.com/) es un cliente de API, como Postman, cuyas colecciones son archivos de texto
versionados en el repositorio, una por servicio en [`tests/api/`](tests/api/). El script
[`tests/api/run.sh`](tests/api/run.sh) corre una colección contra el sistema levantado dentro de un contenedor de
Node, así que no hace falta instalar Bruno ni Postman. Antes de empezar pide tokens reales a `ticketera-api-tests`
para los cuatro usuarios de prueba, con las contraseñas de `.env`.

La colección de ventas usa un id de evento (`ev-smoke-1`) y claves de idempotencia fijos, así que pasa una sola vez
sobre una base recién creada. `docker compose down -v` borra los datos locales.

```bash
docker compose down -v && docker compose up -d --wait
tests/api/run.sh sales
tests/api/run.sh catalog
tests/api/run.sh platform
```

El comando termina con código 0 si pasan todos los pedidos y sus comprobaciones; si no puede obtener un token, se
detiene y nombra el usuario.

| Colección | Pedidos | Qué comprueba |
|---|---|---|
| `sales` | 5 | Carga del inventario, asientos disponibles, compra, reintento con la misma clave (misma orden) y compra del mismo asiento (409) |
| `catalog` | 13 | Creación del borrador y reintentos con la misma clave, permisos (403 a un cliente, 404 a otro dueño, 401 sin token), edición con versión actual y vieja, publicación, catálogo público y detalle con asientos |
| `platform` | 2 | El gateway agrega un *correlation id* a cada pedido y reemplaza el que manda el cliente |

### 6.3 Prueba de humo y tests de plataforma

La prueba de humo levanta todo y prueba cada servicio a través del gateway; necesita `curl` 8.1 o posterior en el
host.

```bash
export COMPOSE_FILE=docker-compose.yml:tests/smoke/compose.echo.yml
docker compose up -d --wait --wait-timeout 300
tests/smoke/smoke-test.sh --require-echo
tests/platform/database-isolation.sh
docker compose down
unset COMPOSE_FILE
```

`tests/smoke/compose.echo.yml` agrega un contenedor `echo` para las pruebas de reenvío de encabezados; nunca forma
parte del sistema real.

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

La CI ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) corre en GitHub Actions dentro de Docker Compose, con
las acciones fijadas por SHA y un token de solo lectura. El avance diario se registra en
[`docs/bitacora/`](docs/bitacora/README.md), con la evidencia de cada tarea en `docs/bitacora/evidencia/`. La guía
completa para contribuir está en [`CONTRIBUTE.md`](CONTRIBUTE.md).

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
│   └── payments/
├── infra/                         # database, gateway (NGINX), keycloak (realm) y observability
├── docs/
│   ├── PLAN.md                    # Plan del proyecto y decisiones
│   ├── adr/                       # Architecture Decision Records
│   ├── bitacora/                  # Bitácora del equipo y evidencias
│   └── mockups/                   # Mockups de identidad, catálogo y ventas
├── tests/
│   ├── api/                       # Colecciones de Bruno, una por servicio
│   ├── platform/                  # Tests de la plataforma (realm, bitácora, aislamiento)
│   └── smoke/                     # Prueba de humo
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
