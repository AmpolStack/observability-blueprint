# Perfil A — LGTM

Grafana + Prometheus (métricas, remote write) + Loki (logs, OTLP) + Tempo (trazas, OTLP). Un solo proyecto Compose: apps, pipeline y backend en `compose.yaml`.

## Componentes

| Servicio | Rol |
|----------|-----|
| `next-web`, `nest-api`, `python-api`, `dotnet-api` | Cadena instrumentada; código en `../services/` |
| `loadgen` | Genera tráfico determinista (`LAB_RATE`, `LAB_DURATION`, `LAB_SEED`) |
| `otel-agent` | Recibe OTLP de los servicios y reenvía al gateway |
| `otel-gateway` | Tail sampling (100% errores y >600 ms, 20% del resto) y export a LGTM |
| `prometheus` | Métricas (`--web.enable-remote-write-receiver`, exemplars) |
| `loki` | Logs vía OTLP |
| `tempo` | Trazas + metrics-generator (span metrics y service graph) |
| `grafana` | UI y datasources provisionados |

## Uso

```powershell
docker compose up -d --build
docker compose down
```

- UI: <http://127.0.0.1:3000> — acceso anónimo con rol Admin, sin login.
- Dashboard: **APM casual - laboratorio** (uid `apm-casual`), provisionado desde `grafana/dashboards/`.
- Datasources: `Prometheus` (uid `prom`), `Tempo` (uid `tempo`), `Loki` (uid `loki`), con correlación en ambos sentidos: exemplars métrica→traza, `trace_id` log→traza y traza→logs.

## Notas

- Configuración de laboratorio: retención de 24 h, sin reglas de alerta ni backup. No es una configuración de producción.
- Si cambias un servicio o variable de entorno, replica el cambio en `../lab-b/compose.yaml` (los servicios de aplicación están duplicados a propósito).
- Hallazgos medidos del perfil: `docs/raw/07-laboratorio-comparativo.md`.
