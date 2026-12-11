# Perfil B — SigNoz

SigNoz todo-en-uno sobre ClickHouse. Un solo proyecto Compose: apps, pipeline y backend en `compose.yaml`. Backend vendorizado del render oficial de Foundry v0.5.0, con SigNoz pinneado a `v0.154.0` y ajustes de laboratorio documentados en los comentarios del compose.

## Componentes

| Servicio | Rol |
|----------|-----|
| `next-web`, `nest-api`, `python-api`, `dotnet-api` | Cadena instrumentada; código en `../services/` |
| `loadgen` | Genera tráfico determinista (`LAB_RATE`, `LAB_DURATION`, `LAB_SEED`) |
| `otel-agent` | Recibe OTLP de los servicios y reenvía al gateway |
| `otel-gateway` | Mismo tail sampling que A; exporta a `signoz-ingester` |
| `ingester` | Collector propio de SigNoz; recibe OTLP y escribe en ClickHouse |
| `signoz-signoz-0` | UI y API de SigNoz (consulta Postgres + ClickHouse) |
| `signoz-metastore-postgres-0` | Metadatos de SigNoz |
| `signoz-telemetrykeeper-clickhousekeeper-0` | ClickHouse Keeper (coordinación) |
| `signoz-telemetrystore-clickhouse-0-0` | Almacén de trazas, métricas y logs |
| `signoz-telemetrystore-migrator`, `…-user-scripts` | Migraciones y binario `histogramQuantile` |

## Uso

```powershell
docker compose up -d --build
docker compose down
```

- UI: <http://127.0.0.1:8080> — primera carga puede tardar mientras corren las migraciones; health en <http://127.0.0.1:8080/api/v1/health>.
- ClickHouse HTTP: `127.0.0.1:8123`.
- El primer arranque necesita internet: descarga de imágenes y del binario `histogram-quantile` desde GitHub.

Verificar ingesta por API:

```bash
docker exec signoz-telemetrystore-clickhouse-0-0 \
  clickhouse-client --query "SELECT count() FROM signoz_traces.distributed_signoz_index_v3"
```

## Notas operativas

- **OpAMP deshabilitado a propósito** en el comando del `ingester`. Con OpAMP activo y sin `orgId`, el manager empuja pipelines `nop`, el puerto 4317 nunca abre y el gateway reintenta sin fin. No lo reactives sin configurar una organización.
- **ClickHouse y Keeper son un par:** sus volúmenes se borran juntos. Si se borra solo el de Keeper, ClickHouse queda en `Table is in readonly mode since table metadata was not found in zookeeper`. La reconstrucción limpia es `docker compose down -v` y volver a levantar.
- **`exit 139` en Keeper** puede ser el segfault conocido bajo virtualización de Docker Desktop, pero también una ruta de bind mount inválida (Docker crea directorios vacíos y Keeper muere igual). En este layout todos los mounts son relativos a esta carpeta, así que ese segundo caso no aplica; si aparece, revisa primero los mounts.
- Los nombres de volúmenes (`signoz-*`) no cambiaron respecto del layout anterior, así que los datos existentes se conservan entre reorganizaciones.
- Si cambias un servicio o variable de entorno, replica el cambio en `../lab-a/compose.yaml` (los servicios de aplicación están duplicados a propósito).
