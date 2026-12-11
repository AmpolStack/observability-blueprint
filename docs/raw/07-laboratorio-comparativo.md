# 07 — Laboratorio comparativo local: LGTM vs SigNoz

Este documento describe un laboratorio **local** para ejecutar el mismo pipeline OpenTelemetry contra los dos perfiles de backend del doc 01 y comparar la experiencia real: qué se ve, cuánto pesa y cuánto tarda. No cubre AWS, ni costos de nube, ni alertas productivas: esas partes siguen siendo teoría en `05-dimensionamiento-y-operacion.md` y `06-roadmap-y-riesgos.md`.

**Regla de honestidad:** todo número de esta serie es orden de magnitud salvo que diga "observado". Las cifras observadas de este documento se obtuvieron el **2026-12-10** en un portátil con las características de §11.1 y no son extrapolables a un servidor Linux de producción.

---

## 1. Qué permite probar este laboratorio

El laboratorio responde cuatro preguntas concretas, con las manos en el teclado:

1. ¿Cuál de los dos backends da una experiencia "APM casual" (servicios, latencia, errores, trazas, logs) con menos fricción?
2. ¿Cuánta RAM y CPU consume cada perfil con una carga idéntica y conocida?
3. ¿Cuánto tarda cada uno desde cero hasta el primer dato útil?
4. ¿Qué se rompe o qué hay que saber antes de llevarlo al servidor on-premise?

**Qué muestra:** el alcance deliberadamente recortado del laboratorio frente a lo que queda fuera.

```mermaid
flowchart LR
    subgraph LAB["Dentro del laboratorio (local)"]
        SVC["4 servicios instrumentados<br/>NestJS + Next.js + ASP.NET + Python"]
        OTEL["agent + gateway<br/>OTLP :4317/:4318"]
        A["Perfil A<br/>Grafana + Prometheus + Loki + Tempo"]
        B["Perfil B<br/>SigNoz single-node"]
        LOAD["Load generator<br/>ok / slow / fail"]
        SVC --> OTEL
        OTEL --> A
        OTEL --> B
        LOAD --> SVC
    end
    subgraph OUT["Fuera del laboratorio (sigue siendo teoría)"]
        AWS["Estado de servicios AWS<br/>YACE / CloudWatch"]
        CUR["Costos y picos<br/>CUR -> Athena"]
        ALERT["Alertmanager + reglas en Git"]
        PAGE["Status page<br/>Uptime Kuma"]
    end
    LAB -.->|"no se prueba aquí"| OUT
```

**Qué implica:** si el laboratorio valida un perfil, valida su ergonomía, su consumo base y su pipeline OTLP. No valida la capa AWS ni la operación 24/7, que se abordan por separado en los docs 05 y 06.

---

## 2. Diseño del laboratorio

### 2.1 Topología

La pieza central es que **ambos perfiles reciben exactamente el mismo flujo**: los servicios hablan solo con el agent local; el agent reenvía al gateway; el gateway aplica tail sampling y exporta al backend activo. Cambiar de perfil es cambiar **un archivo de configuración del gateway**, no tocar los servicios.

**Qué muestra:** topología de red completa. Cada perfil es un proyecto Compose con **su propia red**; `lab-net` solo existe para que el gateway de B alcance el ingester de SigNoz y porque es la red interna de ese stack. Todos los puertos publicados están en loopback.

```mermaid
flowchart TB
    subgraph HOST["Host Windows (Docker Desktop, WSL2)"]
        subgraph NETA["Red del proyecto lab-a (lab-a_default)"]
            NEXT["next-web :3000"]
            NEST["nest-api :8002"]
            PY["python-api :8001"]
            DOTNET["dotnet-api :8003"]
            AGENT["otel-agent<br/>:4317 / :4318"]
            GW["otel-gateway<br/>tail sampling"]
            NEXT --> NEST --> PY --> DOTNET
            NEXT --> AGENT
            NEST --> AGENT
            PY --> AGENT
            DOTNET --> AGENT
            AGENT --> GW
            subgraph PROF_A["Perfil A (proyecto lab-a)"]
                PROM["prometheus :9090"]
                LOKI["loki :3100"]
                TEMPO["tempo :3200"]
                GRAF["grafana :3000"]
            end
            GW -->|"remote-write / otlp / otlp"| PROM
            GW --> LOKI
            GW --> TEMPO
        end
        subgraph NETB["Red del proyecto lab-b (lab-b_default) + lab-net"]
            NEXTB["next-web :3000"]
            AGENTB["otel-agent"]
            GWB["otel-gateway"]
            NEXTB --> AGENTB --> GWB
            subgraph PROF_B["Perfil B (proyecto lab-b)"]
                ING["signoz-ingester :4317"]
                SIG["signoz :8080"]
                CH["clickhouse :9000"]
                PG["postgres :5432"]
                KEEP["clickhouse-keeper :9181"]
            end
            GWB -->|"OTLP"| ING
        end
        subgraph PORTS["Puertos en 127.0.0.1"]
            P1["3000 Grafana"]
            P2["8080 SigNoz / 8123 ClickHouse HTTP"]
            P3["9090 / 3100 / 3200 (diagnóstico A)"]
            P4["A: 3001 / 8001-8003 (APIs)"]
            P5["B: 3011 / 8011-8013 (APIs)"]
        end
        NETA --- PORTS
        NETB --- PORTS
    end
```

**Qué implica:** OTLP nunca se publica al host; el tráfico entre proyectos ocurre por DNS interno. Cada perfil tiene su **propia red de proyecto**, así que los alias (`next-web`, `otel-agent`, `otel-gateway`) pueden repetirse sin colisionar: es lo que permite tener A y B arriba al mismo tiempo. La única conexión entre mundos es el gateway de B, que se suma a `lab-net` para resolver `signoz-ingester`; `lab-net` es también la red interna del stack SigNoz.

### 2.2 El tráfico: un contrato determinista

El load generator no inventa tráfico: recorre la cadena completa con tres modos y pesos fijos.

| Modo | Peso | Efecto |
|------|------|--------|
| `ok` | 75% (70 + 5 extra) | 200 en 4 saltos |
| `fail` | 15% | `python-api` responde 500 `payment_declined`; el error se propaga como 5xx |
| `slow` | 10% | `python-api` duerme 1,2 s después de llamar a .NET; dispara la política de tail sampling "> 600 ms" |

**Qué muestra:** el recorrido de una petición y dónde se originan la latencia y el error.

```mermaid
sequenceDiagram
    participant L as loadgen
    participant N as next-web
    participant S as nest-api
    participant P as python-api
    participant D as dotnet-api
    participant C as otel-agent/gateway
    L->>N: GET /api/orders?mode=ok|slow|fail
    N->>S: POST /orders
    S->>P: POST /reserve
    P->>D: POST /stock
    D-->>P: 200 {stock:42}
    alt mode=fail
        P-->>S: 500 payment_declined
        S-->>N: 500 downstream_error
        N-->>L: 500
    else mode=slow
        P-->>S: 200 tras +1.2 s
        S-->>N: 200
        N-->>L: 200
    else mode=ok
        P-->>S: 200
        S-->>N: 200
        N-->>L: 200
    end
    Note over N,C: Cada salto emite span + log JSON con trace_id.<br/>El gateway decide muestreo al cerrar la traza.
```

**Qué implica:** ambos perfiles reciben errores reales, latencia real y trazas multi-servicio de forma idéntica (los SDKs agregan spans internos: entre 7 y 21 por petición según lenguaje y framework). La comparación de UX y consumo es justa porque la entrada es idéntica.

### 2.3 De la señal al panel

**Qué muestra:** qué procesa cada pieza y qué se puede consultar en cada perfil.

```mermaid
flowchart LR
    APP["Servicios<br/>OTLP traces/metrics/logs"] --> AG["agent<br/>memory_limiter + batch"]
    AG --> GW["gateway<br/>tail sampling 100/100/20"]
    GW -->|"Perfil A"| T["tempo<br/>traces + span metrics"]
    GW -->|"Perfil A"| L["loki<br/>logs OTLP"]
    GW -->|"Perfil A"| PR["prometheus<br/>remote-write"]
    T --> G["grafana<br/>datasources + dashboard"]
    L --> G
    PR --> G
    GW -->|"Perfil B"| SI["signoz ingester"]
    SI --> CH["clickhouse<br/>traces/logs/metrics"]
    CH --> UI["signoz UI<br/>APM integrado"]
```

**Qué implica:** en A la "vista APM" se compone (Tempo deriva métricas de spans hacia Prometheus y Grafana las pinta); en B viene empaquetada. Esa diferencia de arquitectura es exactamente lo que el laboratorio pone a prueba en ergonomía y consumo.

---

## 3. Preparación del host

Requisitos observados en el portátil de referencia:

- Docker Desktop con backend WSL2 operativo (probado con engine 29.10.1).
- Motor con al menos 12 GiB asignados (por defecto WSL2 toma ~50% de la RAM del host).
- Puertos libres: 3000, 3100, 3200, 8080, 9090.
- ~15 GB de disco libre para imágenes y volúmenes.

Comando único de preparación (red compartida por ambos perfiles):

```bash
docker network create lab-net
```

> La red es externa a los compose a propósito: así el gateway del perfil B resuelve `signoz-ingester` por DNS y ningún perfil necesita publicar OTLP al host.

---

## 4. Cómo levantar cada perfil

Todos los comandos se ejecutan desde `lab/`.

### 4.1 Perfil A — LGTM

```bash
docker compose -p lab-a -f compose/app.yaml -f compose/backend-a.yaml up -d --build
```

- UI: <http://localhost:3000> (anónimo con rol Admin; `admin`/`admin` como respaldo).
- Datasources y dashboard se aprovisionan solos desde `backends/grafana/provisioning/`.
- Diagnóstico directo: Prometheus <http://localhost:9090>, Loki `:3100`, Tempo `:3200`.
- APIs del stack A: `next-web` <http://localhost:3001>, `nest-api` `:8002`, `python-api` `:8001`, `dotnet-api` `:8003`.

### 4.2 Perfil B — SigNoz

SigNoz v0.130+ ya no distribuye compose propio: la vía soportada es **Foundry**, que genera el compose. Este laboratorio vendoriza el render oficial de Foundry v0.5.0 (`compose/backend-b/`) y solo cambia red, puertos, pin de versión y la gestión OpAMP del ingester (§10.5).

Cada perfil es **un proyecto Compose**: en B, la app y el backend SigNoz se levantan juntos.

```bash
docker compose -p lab-b -f compose/app.yaml -f compose/app-signoz.yaml -f compose/backend-b/compose.yaml up -d --build
```

- UI: <http://localhost:8080> (el primer acceso pide crear la cuenta admin local).
- El ingester tarda en arrancar hasta que ClickHouse y Keeper están sanos y corren las migraciones (2–5 min la primera vez).
- APIs del stack B: `next-web` <http://localhost:3011>, `nest-api` `:8012`, `python-api` `:8011`, `dotnet-api` `:8013`.

> **Ojo con los bind mounts al combinar archivos Compose:** las rutas relativas se resuelven contra el *project directory* (la carpeta del primer `-f`, aquí `compose/`), no contra el archivo que las declara. Por eso `backend-b/compose.yaml` usa prefijos `./backend-b/...`. Si se cambia el orden de los `-f`, los mounts apuntan a rutas inexistentes, Docker crea directorios vacíos y, en este stack, Keeper muere con `exit 139` sin mensaje útil.

> **Advertencia oficial de SigNoz:** ClickHouse Keeper puede caer en bucle (`exit 139`, segfault) bajo la capa de virtualización de Docker Desktop en Windows. Si ocurre, el fallback documentado es usar Docker Engine nativo dentro de WSL2 (ver §13). Este laboratorio verifica el caso empíricamente y registra el resultado en §11.

> **Desviación controlada del render oficial:** en este laboratorio el ingester de SigNoz corre con su configuración estática (la del propio render) y sin gestión OpAMP. Con OpAMP activo, el manager de SigNoz empuja pipelines `nop` cuando el agente no resuelve `orgId` y el puerto 4317 nunca queda escuchando. Evidencia y detalle en §10.5.

### 4.3 Cambiar de perfil sin tocar servicios

| Pieza | Perfil A | Perfil B |
|-------|----------|----------|
| Gateway config | `otel/gateway-lgtm.yaml` | `otel/gateway-signoz.yaml` |
| Overlay de compose | `backend-a.yaml` | `app-signoz.yaml` |
| Backend | `lab-a` (mismo proyecto) | `backend-b/compose.yaml` (mismo proyecto) |
| Proyecto Compose | `lab-a` | `lab-b` |

Cada stack es un proyecto autocontenido: bajar uno es `docker compose -p lab-a ... down` o `docker compose -p lab-b ... down`, sin tocar el otro.

### 4.4 Puertos publicados (solo 127.0.0.1)

Los dos perfiles usan rangos **distintos**: pueden convivir en el mismo host para comparar lado a lado.

| Servicio | A (proyecto `lab-a`) | B (proyecto `lab-b`) |
|----------|----------------------|----------------------|
| next-web (entrada de la cadena) | `3001` | `3011` |
| nest-api | `8002` | `8012` |
| python-api | `8001` | `8011` |
| dotnet-api | `8003` | `8013` |
| Grafana | `3000` | — |
| SigNoz UI | — | `8080` |
| ClickHouse HTTP (consulta directa B) | — | `8123` |
| Prometheus / Loki / Tempo (diagnóstico A) | `9090` / `3100` / `3200` | — |

Ejemplos de llamada directa:

```bash
curl "http://localhost:3001/api/orders?mode=ok"    # cadena completa en A
curl "http://localhost:3011/api/orders?mode=fail"  # cadena completa en B
curl "http://localhost:8001/health"                # python-api de A
curl "http://localhost:8013/health"                # dotnet-api de B
```

> **Para comparar en paralelo**, levantar ambos stacks pero escalar el loadgen a cero en uno: `docker compose -p lab-b ... up -d --scale loadgen=0`. El protocolo de medición (§5) sigue siendo **un perfil a la vez** para que las cifras de RAM no se contaminen.

---

## 5. Protocolo de medición

El objetivo es comparar con el mismo tráfico y el mismo host. Se ejecuta **un perfil a la vez** para que las cifras de RAM no se contaminen.

**Qué muestra:** el ciclo completo de una corrida y el orden entre perfiles.

```mermaid
flowchart TD
    START["Preparar: docker network create lab-net"] --> AUP["A: compose up --build"]
    AUP --> AREADY["Esperar 3 min<br/>(arranque + warmup)"]
    AREADY --> AMEAS["10 min de carga fija<br/>loadgen 10 rps"]
    AMEAS --> AMON["measure.ps1<br/>docker stats cada 15 s"]
    AMON --> ACAP["Capturar: checklist APM,<br/>consultas de prueba, docker system df"]
    ACAP --> ADOWN["compose down -v<br/>(reset limpio)"]
    ADOWN --> BUP["B: backend + app<br/>up -d"]
    BUP --> BREADY["Esperar migraciones<br/>+ 3 min warmup"]
    BREADY --> BMEAS["10 min de carga fija<br/>mismo loadgen y seed"]
    BMEAS --> BMON["measure.ps1<br/>docker stats cada 15 s"]
    BMON --> BCAP["Capturar: checklist APM,<br/>consultas de prueba, docker system df"]
    BCAP --> CMP["Comparar CSV + scorecard"]
```

**Qué implica:** cualquier diferencia de consumo o de tiempos se atribuye al backend, no al tráfico ni al orden de arranque. Si se repite la corrida, se alterna el orden (B primero) para descartar sesgos de caché de imágenes.

### 5.1 Pasos exactos

1. Levantar el perfil (§4) y esperar a que `loadgen` imprima `loadgen start`.
2. En otra terminal, muestrear consumo:

   ```powershell
   .\scripts\measure.ps1 -Out results\a.csv -IntervalSec 15 -DurationSec 780
   ```

   ```bash
   ./scripts/measure.sh results/a.csv 15 780
   ```

3. A los 3 minutos de warmup, cronometrar y ejecutar el checklist APM de §7 (una sola pasada, misma secuencia en ambos perfiles).
4. Al terminar la carga, el contenedor `loadgen` imprime el resumen JSON de tráfico: guardarlo como evidencia (`docker logs lab-a-loadgen-1`).
5. Capturar disco: `docker system df -v` (el script de medición lo anexa al final).
6. Bajar el perfil y **borrar volúmenes** antes del siguiente: `down -v`.

### 5.2 Qué se mide y con qué

| Dato | Método | Archivo/evidencia |
|------|--------|-------------------|
| RAM y CPU por contenedor | `docker stats --no-stream` cada 15 s | `results/a.csv`, `results/b.csv` |
| Consumo de disco | `docker system df` antes/después | `results/a-df.txt`, `results/b-df.txt` |
| Tráfico real generado | resumen JSON del loadgen | logs del contenedor |
| Tiempo a primer dato | cronómetro manual: `up` → primer panel con datos | hoja de la corrida |
| Ergonomía APM | checklist §7, misma secuencia | tabla §11.5 |
| Estabilidad | `docker ps` y logs del backend al final de la corrida | notas §11 |

---

## 6. Consultas de verificación (sirven en ambos perfiles)

En A, comprobar que las tres señales llegaron:

```bash
# métricas: tasa por servicio (label service_name viene del resource attribute)
curl -s "http://localhost:9090/api/v1/query?query=sum%20by%20(service_name)%20(rate(app_requests_total%5B5m%5D))"

# logs: existen streams con trace_id
curl -s "http://localhost:3100/loki/api/v1/labels"

# trazas: búsqueda reciente
curl -s "http://localhost:3200/api/search?limit=5"
```

En B, el ingester escribe en ClickHouse; verificación directa:

```bash
docker exec signoz-telemetrystore-clickhouse-0-0 \
  clickhouse-client --query "SELECT count() FROM signoz_traces.distributed_signoz_index_v3"
```

Y en la UI de SigNoz: Services → debe aparecer `next-web`, `nest-api`, `python-api`, `dotnet-api`; Traces → una traza multi-servicio (los SDKs agregan spans internos: 7–21 spans por petición); Logs → filtrar por `trace_id`.

---

## 7. Checklist "APM casual"

Misma secuencia, mismo cronómetro, en ambos perfiles. Cada ítem se marca **Sí / No / Con esfuerzo** y se anota el tiempo empleado.

| # | Prueba | Cómo se hace |
|---|--------|--------------|
| 1 | Ver lista de servicios con throughput, errores y latencia sin configurar nada | Abrir la vista principal del backend |
| 2 | Abrir una traza multi-servicio (7–21 spans) y leer el waterfall | Buscar `next-web` → última traza |
| 3 | Encontrar la traza exacta de un 500 a partir de un log | Logs → filtrar `payment_declined` → clic en `trace_id` |
| 4 | Desde la traza, saltar a sus logs | Vista de traza → "logs relacionados" |
| 5 | Ver errores agrupados por tipo/mensaje | Vista de errores/excepciones |
| 6 | Obtener p95 por endpoint y por servicio | Panel o query predefinida |
| 7 | Ver el mapa de dependencias entre servicios | Service map / dependencias |
| 8 | Buscar por atributo (`mode=fail`) y por `trace_id` | Búsqueda de trazas |
| 9 | Crear una alerta de tasa de error (aunque no se versiones en el lab) | Reglas del backend |
| 10 | Medir tiempo total desde `up` hasta el primer panel con datos | Cronómetro |

---

## 8. Scorecard

Escala 1–5 por dimensión observada, con los mismos pesos del doc 01. Se llena al ejecutar §5; las celdas **A** y **B** son las observaciones de este laboratorio (§11), no estimaciones.

| Dimensión | Peso | A (LGTM) | B (SigNoz) | Evidencia |
|-----------|------|----------|------------|-----------|
| Performance de consulta percibida | 15% | §11.5 | §11.5 | cronómetro §7 |
| Facilidad de configuración | 15% | §11.5 | §11.5 | fricción observada §11.4 |
| Peso operacional (contenedores) | 10% | §11.2 | §11.2 | `docker ps` + CSV |
| Cobertura de necesidades APM | 20% | §11.5 | §11.5 | checklist §7 |
| Acceso a herramientas (UI/API) | 10% | §11.5 | §11.5 | §4 |
| Consumo de recursos | 15% | §11.2 | §11.2 | CSV de `docker stats` |
| Simplicidad de configuración | 15% | §11.5 | §11.5 | archivos necesarios |

La matriz completa de 11 dimensiones sigue viviendo en `01-comparativa-plataformas.md`; este scorecard solo agrega la evidencia local.

---

## 9. Resultados observados

> Esta sección se completa con la corrida del 2026-12-10. Si una prueba no pudo ejecutarse, se indica el motivo exacto en lugar de inventar el dato.

### 9.1 Entorno

| Dato | Valor |
|------|-------|
| Host | Portátil del usuario, Windows, Docker Desktop 29.10.1 (WSL2) |
| Motor Docker | 16 vCPU, 15,4 GiB RAM |
| Red | Una red de proyecto por perfil (`lab-a_default`, `lab-b_default`) + `lab-net` (bridge) para el ingester de B |
| Imágenes A | `otelcol-contrib 0.115.1`, `prometheus 2.55.1`, `loki 3.2.1`, `tempo 2.6.1`, `grafana 11.3.1` |
| Imágenes B | `signoz v0.154.0`, `signoz-otel-collector latest`, `clickhouse 25.12.5`, `clickhouse-keeper 25.12.5`, `postgres 16` |
| Carga | loadgen 10 rps, seed 42, 10 min por perfil |

### 9.2 Consumo de recursos

*(pendiente de la corrida; se llena con `results/a.csv` y `results/b.csv`)*

### 9.3 Tiempos y estabilidad

*(pendiente de la corrida)*

### 9.4 Checklist APM

*(pendiente de la corrida)*

### 9.5 Veredicto del laboratorio local

*(pendiente de la corrida)*

---

## 10. Hallazgos de la investigación (independientes de la corrida)

1. **SigNoz cambió su instalación.** Desde v0.130.0, el compose propio en `deploy/` está deprecado; Foundry (`foundryctl`) genera el compose y añade Postgres como metastore y ClickHouse Keeper. El compose vendorizado aquí es el render oficial de Foundry v0.5.0.
2. **v0.154.0 duplica ingesta de logs** (transición a JSON nativo): el propio release advierte más CPU/RAM de collector y ClickHouse. Cualquier comparación de recursos con esa versión debe declararlo.
3. **Keeper bajo Docker Desktop.** SigNoz documenta segfaults de ClickHouse Keeper en Windows/Docker Desktop; la vía recomendada es Docker Engine nativo dentro de WSL2. En esta corrida Keeper arrancó sano en Docker Desktop (dos reinicios completos incluidos); el `exit 139` que sí apareció tuvo otra causa —un bind mount mal resuelto que montó un directorio vacío sobre `keeper.yaml`, ver §4.2 y §11—. Es decir: el riesgo oficial sigue vigente, pero no fue el que se materializó aquí.
4. **El gateway sigue siendo el punto de control.** Aplicar el mismo tail sampling en ambos perfiles funciona sin cambios en servicios ni en backends; solo cambia el exporter. La decisión D3 se sostiene empíricamente en el diseño del lab.
5. **OpAMP puede dejar el ingester mudo (v0.154.0).** El ingester del render de Foundry arranca con `--manager-config` apuntando a `signoz-signoz-0:4320/v1/opamp`. En una instalación recién levantada, el servidor OpAMP respondió `failed to find or create agent ... cannot create agent without orgId` y, acto seguido, escribió una configuración con pipelines `nop` (sin receivers OTLP) en `/var/tmp/collector-config.yaml`. Resultado observable: el ingester "sano" pero el puerto 4317 cerrado y el gateway reintentando `connection refused` indefinidamente. Deshabilitar la gestión OpAMP (usar solo `--config`) restaura la ingesta al instante. Es un riesgo real de primer día: un stack que reporta `healthy` sin estar ingiriendo.

---

## 11. Troubleshooting

| Síntoma | Causa probable | Acción |
|---------|----------------|--------|
| `Cannot connect to the Docker daemon` | Docker Desktop apagado | Iniciar Docker Desktop y esperar el engine |
| `network lab-net not found` | Falta la red externa | `docker network create lab-net` |
| Keeper en bucle `exit 139` justo después de combinar archivos Compose | Bind mounts resueltos contra el project directory equivocado; montó un directorio vacío en vez de `keeper.yaml` | Revisar `docker inspect <keeper> --format '{{json .HostConfig.Binds}}'` y usar prefijos `./backend-b/...` (§4.2) |
| Keeper en bucle `exit 139` con los binds correctos | Segfault documentado en Docker Desktop | Usar Docker Engine nativo en WSL2 (§4.2) |
| SigNoz UI en 502/healthcheck fallando | Migraciones aún corriendo | Esperar; revisar `docker logs signoz-signoz-0` |
| Todo "healthy" pero ClickHouse con 0 spans y gateway en `connection refused` a `signoz-ingester:4317` | OpAMP empujó pipelines `nop` al ingester (§10.5) | Verificar listener dentro del ingester y correrlo solo con `--config` |
| `loadgen` sale con `target_not_ready` | next-web aún compilando/arrancando | Reintentar el servicio loadgen |
| Falta `app_requests_total` solo en .NET | Un `Meter` propio no se exporta sin `AddMeter("<nombre>")` en `WithMetrics` | Agregar `AddMeter`; pasó en este laboratorio y quedó corregido |
| `traces_spanmetrics_*` no aparece | El metrics-generator de Tempo tarda un ciclo (~1 min) y necesita `remote_write` bajo `storage` | Revisar `tempo.yaml` y esperar un minuto |
| Sin datos en Grafana | Gateway sin backend o tail sampling descartó todo | Revisar logs de `otel-gateway`; consultar Prometheus directo |
| npm/pip/nuget fallan en build | Sin red o registry lento | Reintentar `build`; los layers previos se cachean |
| El motor se queda sin RAM | B + A simultáneos o WSL sin límite | Un perfil a la vez; ajustar `%UserProfile%\.wslconfig` |
| Un perfil arranca pero no llega nada a su backend (logs sí, trazas no; o servicios de un perfil escribiendo en el otro) | Los dos proyectos compartían la misma red externa: los alias (`next-web`, `otel-gateway`, `tempo`, ...) colisionaban y Docker DNS devolvía el contenedor del otro perfil, o ninguno | Cada perfil debe usar su red de proyecto (`lab-a_default` / `lab-b_default`); solo el gateway de B se suma a `lab-net` para llegar a `signoz-ingester` (§2.1) |
| ClickHouse de SigNoz en `Table is in readonly mode since table metadata was not found in zookeeper` | Se borró el volumen de Keeper conservando el de ClickHouse: las réplicas perdieron su ruta en ZooKeeper | Borrar ambos volúmenes a la vez (`signoz-telemetrykeeper-0-data` y `signoz-telemetrystore-0-0-data`) y volver a levantar; las migraciones recrean el esquema |
| `Ingester not ready: waiting for 15s after being ready` en Tempo | Ventana normal del ingester justo después de arrancar | Esperar unos segundos y volver a consultar |

---

## 12. Limpieza

```bash
# perfil A (con volúmenes)
docker compose -p lab-a -f compose/app.yaml -f compose/backend-a.yaml down -v

# perfil B (app + backend en un solo proyecto)
docker compose -p lab-b -f compose/app.yaml -f compose/app-signoz.yaml -f compose/backend-b/compose.yaml down -v

# red compartida
docker network rm lab-net
```

Los volúmenes de B tienen nombre fijo (`signoz-*`), así que `down -v` sobre el proyecto `lab-b` es obligatorio para liberar disco.

---

## 13. Limitaciones y validez

- **Un solo nodo y Docker Desktop.** Los números no representan un Linux de producción: la virtualización de Windows agrega overhead y el filesystem de volúmenes no es comparable a ext4 nativo.
- **Carga sintética.** 10 rps con 4 servicios es suficiente para comparar ergonomía y consumo base, no para estresar retención ni cardinalidad.
- **Tail sampling activo.** Ambos perfiles ven la misma muestra (100% errores y lentas, 20% del resto); el consumo de almacenamiento no refleja el 100% del tráfico.
- **Perfil B en versión recién publicada.** v0.154.0 salió el mismo día de la corrida y duplica ingesta de logs durante la migración a JSON nativo; el sobrecosto es real de esa versión, no del diseño.
- **AWS fuera de alcance.** Estado de servicios, costos y picos requieren YACE/CUR y no se validan aquí.
- **Una corrida por perfil.** Válido para descartar diferencias gruesas; para decisiones finas, repetir alternando orden.

---

## 14. Próximos pasos sugeridos

1. Ejecutar el protocolo completo y archivar CSV + capturas en `lab/results/`.
2. Si el perfil B convence en ergonomía pero Keeper es inestable en Windows, probar la misma corrida con Docker Engine nativo en WSL2 antes de descartarlo.
3. Llevar el perfil elegido al servidor on-premise solo después de repetir el dimensionamiento del doc 05 con los números observados aquí como cota inferior.
4. Recién entonces abordar la capa AWS (YACE, CUR→Athena) del doc 06.
