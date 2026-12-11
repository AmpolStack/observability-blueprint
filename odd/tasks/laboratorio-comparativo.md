# Feature: laboratorio-comparativo

Objetivo: laboratorio local (sin cloud, sin AWS) para ejecutar el mismo pipeline OpenTelemetry contra los perfiles A (LGTM) y B (SigNoz), medir consumo real y evaluar la experiencia "APM casual" (servicios, RED, trazas, logs correlacionados).
Branch: `main` — repositorio privado en `https://github.com/AmpolStack/observability-blueprint`. Los work-unit commits se hacen ahí.
Delivery: artefactos en `lab/` (layout por perfil: `lab/lab-a`, `lab/lab-b`) + documentación condensada en `docs/` + serie original en `docs/raw/`.
Runner: Docker Desktop 29.10.1 (WSL2, engine: 16 vCPU / 15.4 GiB RAM) + smoke tests HTTP.

## Specs

- S1. El laboratorio corre 100% local, sin dependencias de AWS ni nubes; puertos publicados solo en 127.0.0.1.
- S2. Pipeline único OTLP (D2/D3/D4): 4 servicios → `otel-agent` → `otel-gateway` → backend del perfil activo. Ningún servicio habla directo con el backend.
- S3. Cuatro servicios mínimos instrumentados en NestJS, Next.js, ASP.NET/C# y Python, encadenados (next → nest → python → dotnet) con contrato `mode=ok|slow|fail` determinista.
- S4. `trace_id` presente en logs JSON de los 4 servicios (D6) y resource attributes `service.name`, `service.namespace`, `deployment.environment=lab` (D7).
- S5. Perfil A: Grafana + Prometheus + Loki + Tempo con provisioning automático (datasources + dashboard "APM casual"); Tempo metrics-generator para span metrics y service graph.
- S6. Perfil B: stack SigNoz vigente (v0.130+ vía Foundry: ClickHouse Keeper, Postgres metastore, ingester) vendorizado y pinneado en `lab/lab-b/`.
- S7. Mismo load generator y mismo perfil de tráfico contra A y B; medición de RAM/CPU por contenedor con muestreo periódico a CSV.
- S8. `07-laboratorio-comparativo.md` con diagramas Mermaid, comandos exactos, protocolo de medición, scorecard, hallazgos y limitaciones.
- S9. Sin exposición a internet: puertos host en loopback; backend B sin publicar OTLP al host.
- S10. Honestidad numérica (README): cifras observadas se registran como observadas (fecha, host, método); estimaciones marcadas `≈`; versiones/imágenes resueltas se anotan al ejecutar.
- S11. Cada perfil es **un** proyecto Compose autocontenido (app + backend) con red propia; las APIs y las UIs se publican en rangos de puerto que no se solapan entre perfiles, de modo que ambos puedan correr a la vez y las APIs se puedan invocar desde `localhost`.

## Tasks

| ID | Specs | Route | Status | Evidence |
|----|-------|-------|--------|----------|
| T1 | S1,S8 | inline | done | `odd/tasks/laboratorio-comparativo.md` |
| T2 | S2,S5 | inline | done | `compose config -q` OK en A y B; gateway→PRW/Loki/Tempo con datos; span metrics + service graph vistos en Prometheus |
| T3 | S3,S4 | inline | done | `lab/services/*`; cadena 200/500/200-slow verificada; `app_requests_total` en los 4 (tras `AddMeter` en .NET); logs JSON con `trace_id` |
| T4 | S6 | inline | done | Render Foundry v0.5.0 arrancó healthy: keeper/clickhouse/postgres/signoz; sin segfault de Keeper en Docker Desktop |
| T5 | S5,S7 | inline | in-progress | A corrió 15:33:20–15:39:21 (233 filas CSV, 6 min); dashboard `apm-casual` con datos; falta corrida final de 10 min y totales de tráfico |
| T6 | S7 | inline | in-progress | B re-medido 16:07:50–16:17:50 bajo el layout final (`lab-b` único, puertos 3011/801x) |
| T7 | S8,S10 | inline | pending | `07-laboratorio-comparativo.md` + lint mermaid |
| T8 | S9 | inline | done | `docker ps`: 3001/8001-8003, 3011/8011-8013, 3000/8080/8123/9090/3100/3200 solo en 127.0.0.1; 4317/4318 no publicados |
| T9 | S11 | inline | done | A y B corren simultáneos con redes de proyecto separadas (`lab-a_default`, `lab-b_default`); `GET localhost:3011/api/orders?mode=ok` → 200; sin solape de puertos |

## Log

### L1 — solicitud original (2026-12-10)

> "A partir de @compaction-context.md permiteme un laboratorio, para probar tanto LGTM, como SigNoz, sin alcance para con cloud u otros entornos similares, cercano a un APM casual"

### L2 — decisiones de implementación

- Alcance: laboratorio local; AWS/YACE/CUR quedan fuera (documentado en 07 como límite).
- Mismo pipeline OTel para ambos perfiles; perfil B cambia solo el exporter del gateway.
- Servicios propios mínimos en los 4 lenguajes (no se usa OpenTelemetry Demo: 20+ servicios inflan el consumo y no reflejan el stack del usuario).
- Red Docker compartida `lab-net` (externa) para que gateway resuelva `signoz-ingester`, `prometheus`, `tempo`, `loki` por DNS sin publicar OTLP.
- SigNoz v0.130+ ya no soporta compose propio: se vendoriza el render oficial de Foundry (lock v0.5.0, ClickHouse 25.12.5, Postgres 16). Riesgo conocido documentado por SigNoz: ClickHouse Keeper puede segfaultear bajo Docker Desktop; se valida empíricamente y se documenta el fallback (Docker Engine nativo en WSL2).
- Fechas/versiones observadas se registrarán en el doc 07 al validar.

### L3 — evidencia de entorno (2026-12-10)

- Docker Desktop 29.10.1 RUNNING; engine: NCPU=16, MemTotal=15.4 GiB.
- WSL distros: Ubuntu (stopped), docker-desktop (stopped). Sin `.wslconfig` → WSL2 toma ~50% RAM del host.
- Engram respondió `project=observability-blueprint` con estado `degraded (HTTP)`; el mirror puede quedar pendiente.

### L4 — evidencia de ejecución (2026-12-10)

- A (LGTM): `compose config -q` OK; imágenes construidas; cadena 200/500/200-slow verificada con `python-api` como cliente interno. Señales validadas: `app_requests_total` en los 4 servicios (en .NET requirió `AddMeter("dotnet-api")`), `traces_spanmetrics_*` y `traces_service_graph_*` desde el metrics-generator de Tempo, logs en Loki con labels `service_name`/`service_namespace`/`deployment_environment` y `trace_id` en el cuerpo JSON, trazas multi-servicio en Tempo (7–21 spans). Dashboard `apm-casual` aprovisionado con 8 paneles.
- Corrida A #1: 15:33:20–15:39:21 (233 filas de `docker stats`, ~6 min de carga); el usuario detuvo el stack antes de los 10 min, así que el resumen del loadgen se perdió (contenedor exit 137). Se repetirá A con ventana completa para que las cifras sean comparables.
- B (SigNoz): render Foundry v0.5.0 arrancó healthy (keeper, clickhouse, postgres, signoz); Keeper NO segfaulteó en Docker Desktop. **Hallazgo OpAMP:** el ingester con `--manager-config` recibió `cannot create agent without orgId` y pipelines `nop`; 4317 cerrado, gateway reintentando. Se deshabilitó OpAMP (config estática del render) y la ingesta empezó: 26.998 spans y 39.381 logs en los primeros ~4 min, 4 servicios presentes, 0 fallos de export posteriores.
- Imágenes B resueltas: signoz v0.154.0 (`sha256:333974a3…`), collector latest (=v0.144.0, `sha256:95e40acc…`), clickhouse 25.12.5 (`sha256:cacf32d6…`), keeper 25.12.5 (`sha256:525b8b0f…`), postgres 16 (`sha256:ce811508…`).

### L5 — reagrupamiento por stack y puertos de API (2026-12-10)

- Pedido del usuario: agrupar cada perfil como un solo stack y exponer las APIs en localhost para pruebas.
- Cambio: B deja de ser dos proyectos (`lab-b` app + `signoz` backend) y pasa a **un proyecto** `lab-b` con tres archivos (`app.yaml`, `app-signoz.yaml`, `backend-b/compose.yaml`). A ya era un proyecto (`lab-a`).
- Puertos nuevos (solo loopback): A `3001/8001/8002/8003`; B `3011/8011/8012/8013`. Sin colisiones entre perfiles: pueden convivir; la medición sigue siendo secuencial.
- **Gotcha real:** al combinar compose files, los bind mounts relativos se resuelven contra el *project directory* (carpeta del primer `-f` = `compose/`), no contra el archivo declarante. Los `./telemetrykeeper/...` del backend apuntaron a rutas inexistentes, Docker creó directorios vacíos y Keeper murió con `exit 139` idéntico al segfault documentado de Windows. Corregido con prefijos `./backend-b/...`; documentado en doc 07 §4.2 y §11 para no confundirlo con el bug de virtualización.
- Verificación: `docker ps` con puertos correctos, `GET localhost:3011/api/orders?mode=ok` → 200, ClickHouse con datos previos intactos (66.881 spans / 3.172 trazas) y sin fallos de export. B final medido 16:07:50–16:17:50; A final pendiente.

### L6 — aislamiento de red por perfil y recuperación de B (2026-12-10)

- Reporte del usuario: "el lab A no está funcionando, no veo logs". Confirmado: A no estaba levantado; al levantarlo, métricas y logs de `next-web`/`nest-api` funcionaban pero faltaban logs de `python-api`/`dotnet-api` y **0 trazas** en Tempo durante 40 min.
- **Causa raíz:** `app.yaml` declaraba la red `lab-net` como red *por defecto* de todo el stack de app. Con los dos perfiles en la misma red externa, los alias se repetían (`next-web`, `otel-agent`, `otel-gateway`, `tempo`, …) y Docker DNS respondía con el contenedor del otro perfil o con ninguno; el gateway de A quedó con `lookup tempo ... no such host` y su cliente gRPC nunca se recuperó. Era una consecuencia directa del reagrupamiento anterior (L5).
- **Corrección:** cada perfil usa su red de proyecto (`lab-a_default` / `lab-b_default`). Solo el gateway de B se suma a `lab-net` para llegar a `signoz-ingester` (que sigue viviendo ahí). Verificado: A con logs de los 4 servicios en Loki (2.854/3.731/2.232/5.471 líneas por servicio), trazas en Tempo (`tempo_distributor_spans_received_total` 5.387 y creciendo), span metrics y service graph (4 series) en Prometheus.
- **Segundo hallazgo:** al borrar solo el volumen de Keeper conservando el de ClickHouse, este último quedó en `Table is in readonly mode since table metadata was not found in zookeeper`. En un stack SigNoz los dos volúmenes son un par: se borran juntos y las migraciones recrean el esquema. B se reconstruyó desde cero y volvió a ingerir las tres señales (12.298→15.993 spans en 45 s, 24.244 logs, 7.711 samples, 0 fallos de export).
- Nuevo puerto de consulta B: ClickHouse HTTP en `127.0.0.1:8123`, para que el perfil B también tenga "info" consultable por API además de su UI en 8080. Sin solape con A (3000/9090/3100/3200).

### L7 — reorganización del repositorio (2026-12-11)

- A pedido del usuario: la documentación de la raíz se mueve a `docs/raw/` (sin editar) y el proyecto se separa por perfil.
- Layout nuevo: `docs/raw/` (serie original); `lab/lab-a/` y `lab/lab-b/` como proyectos Compose **autocontenidos** (apps + pipeline + backend en un solo archivo por perfil); `lab/services/`, `lab/otel/agent.yaml`, `lab/scripts/` y `lab/results/` compartidos.
- Movimientos: `gateway-lgtm.yaml` → `lab/lab-a/gateway.yaml`; `gateway-signoz.yaml` → `lab/lab-b/gateway.yaml`; configs de A en `lab/lab-a/{prometheus,loki,tempo,grafana}/`; backend B en `lab/lab-b/{ingester,telemetrykeeper,telemetrystore}/`.
- Simplificación: la red externa `lab-net` deja de usarse; el gateway y el ingester conviven en la red de proyecto `lab-b_default` (alias `signoz-ingester`). Ya no hay prerequisito de crear redes a mano.
- Comandos vigentes: `cd lab/lab-a && docker compose up -d --build`; `cd lab/lab-b && docker compose up -d --build`; `down -v` borra datos del perfil. Puertos y nombres de volúmenes sin cambios: los datos existentes se conservan.
- Evidencia: `docker compose config -q` OK en ambos perfiles y toda ruta de bind mount resuelta existe en disco. No se ejecutó `up`: Docker Engine estaba apagado durante la reorganización; la validación de runtime queda pendiente.

### L8 — documentación condensada y publicación (2026-12-11)

- Nueva documentación navegable: `docs/comparativa.md` (decisión A/B con puntajes y árbol), `docs/arquitectura.md` (modelo de producción y aislamiento del lab) y `docs/instalacion.md` (runtime Compose, mapa de carpetas/archivos, instalación A/B, puertos, medición, troubleshooting y actualización de SigNoz vía Foundry). README raíz y `docs/README.md` reescritos como índices.
- Aclaración clave documentada: ambos perfiles corren con `docker compose`. Foundry **no** es un runtime: es el generador del render vendorizado de SigNoz que vive en `lab/lab-b/` (Foundry v0.5.0, SigNoz v0.154.0).
- Seis diagramas Mermaid nuevos con la convención "Qué muestra / Qué implica"; enlaces internos verificados; sin dialectos prohibidos.
- Publicación: repositorio git inicializado en `main`, primer commit `98e4ad7`, remoto privado `https://github.com/AmpolStack/observability-blueprint`. Se eligió privado porque `docs/raw` contiene IPs y rutas internas del entorno on-premise.

### L9 — precisión sobre datos privados y visibilidad (2026-12-11)

- El usuario aclaró que las rutas de `docs/raw` son privadas de su máquina/red y que la máquina on-premise evaluada es tentativa, no el destino definitivo. Precisión aplicada en `docs/arquitectura.md` e `docs/instalacion.md`: se eliminó la lectura de "servidor actual = destino de producción".
- Contenido real en `docs/raw`: una IP privada RFC1918 (`192.168.100.209`), nombres de shares SMB y rutas de usuario. No hay credenciales, tokens ni direcciones públicas.
- El repositorio pasó a **público** a pedido del usuario (`visibility: PUBLIC`). `docs/raw` se conserva sin editar.
