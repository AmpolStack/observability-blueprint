# Laboratorio A/B

Mismo pipeline OpenTelemetry contra dos backends, en local, sin AWS: cuatro servicios políglotas → `otel-agent` → `otel-gateway` → backend del perfil. Sirve para medir consumo real y comparar la experiencia "APM casual" antes de decidir.

## Mapa

| Ruta | Qué es |
|------|--------|
| `lab-a/` | Perfil **A**: Grafana + Prometheus + Loki + Tempo. Compose autocontenido. |
| `lab-b/` | Perfil **B**: SigNoz (ingester + ClickHouse + Keeper + Postgres). Compose autocontenido. |
| `services/` | Código compartido de `next-web`, `nest-api`, `python-api`, `dotnet-api` y `loadgen`. |
| `otel/agent.yaml` | Agente Collector compartido (recibe OTLP de los servicios). |
| `lab-a/gateway.yaml`, `lab-b/gateway.yaml` | Gateway de cada perfil: misma recepción y tail sampling; distinto exporter. |
| `scripts/` | `measure.ps1` (Windows) y `measure.sh` (bash): muestrean `docker stats` a CSV. |
| `results/` | CSV de corridas anteriores. |

Regla de diseño: los cuatro servicios de aplicación están **duplicados a propósito** en `lab-a/compose.yaml` y `lab-b/compose.yaml` para que cada laboratorio sea un solo archivo legible. Si cambias un servicio o su entorno en un compose, replica el cambio en el otro.

## Puertos (solo loopback)

| Componente | Perfil A | Perfil B |
|------------|----------|----------|
| UI (Grafana / SigNoz) | `127.0.0.1:3000` | `127.0.0.1:8080` |
| Prometheus | `127.0.0.1:9090` | — |
| Loki | `127.0.0.1:3100` | — |
| Tempo | `127.0.0.1:3200` | — |
| ClickHouse HTTP | — | `127.0.0.1:8123` |
| `next-web` | `127.0.0.1:3001` | `127.0.0.1:3011` |
| `python-api` | `127.0.0.1:8001` | `127.0.0.1:8011` |
| `nest-api` | `127.0.0.1:8002` | `127.0.0.1:8012` |
| `dotnet-api` | `127.0.0.1:8003` | `127.0.0.1:8013` |

OTLP no se publica al host: los servicios hablan con el agente por la red interna del proyecto. Cada perfil tiene su propia red (`lab-a_default` / `lab-b_default`), así que ambos pueden convivir sin colisión de alias DNS ni de puertos.

## Levantar y bajar

```powershell
# Perfil A
cd lab-a
docker compose up -d --build
docker compose down          # conserva volúmenes
docker compose down -v       # borra datos del perfil A

# Perfil B
cd lab-b
docker compose up -d --build
docker compose down
docker compose down -v       # borra ClickHouse + Keeper (ver nota en lab-b/README.md)
```

## Medición

Un perfil a la vez, con carga y muestreo en paralelo. Desde esta carpeta (`lab/`):

```powershell
# Windows
.\scripts\measure.ps1 -Out results\a.csv -IntervalSec 15 -DurationSec 780
```

```bash
# bash
./scripts/measure.sh results/a.csv 15 780
```

Tráfico y cadena completa (contrato `mode=ok|slow|fail`):

```bash
curl "http://localhost:3001/api/orders?mode=ok"    # cadena completa en A
curl "http://localhost:3011/api/orders?mode=fail"  # cadena completa en B
curl "http://localhost:8001/health"                # python-api de A
curl "http://localhost:8013/health"                # dotnet-api de B
```

Sondas de verificación por API:

```bash
curl -s "http://localhost:9090/api/v1/query?query=sum%20by%20(service_name)%20(rate(app_requests_total%5B5m%5D))"
curl -s "http://localhost:3100/loki/api/v1/labels"
curl -s "http://localhost:3200/api/search?limit=5"
```

## Datos y limpieza

- Volúmenes A: `lab-a_prom-data`, `lab-a_loki-data`, `lab-a_tempo-data`, `lab-a_grafana-data`.
- Volúmenes B: `signoz-metastore-postgres-0-data`, `signoz-telemetrykeeper-0-data`, `signoz-telemetrystore-0-0-data`, `signoz-telemetrystore-user-scripts`.
- `down` conserva los volúmenes; `down -v` los elimina. Los nombres no cambiaron respecto del layout anterior, así que los datos existentes se conservan.
- El laboratorio anterior usaba una red externa `lab-net`. Ya no se necesita: si quedó creada y sin uso, `docker network rm lab-net`.
- Si los stacks del layout anterior siguen existiendo, `docker compose down` desde la carpeta nueva los retira (mismo nombre de proyecto `lab-a`/`lab-b`) sin tocar los volúmenes.

## Estado y hallazgos

- Protocolo completo, scorecard, cifras observadas y limitaciones: [`../docs/raw/07-laboratorio-comparativo.md`](../docs/raw/07-laboratorio-comparativo.md).
- Estado real de tareas y evidencia de cada corrida: [`../odd/tasks/laboratorio-comparativo.md`](../odd/tasks/laboratorio-comparativo.md).
