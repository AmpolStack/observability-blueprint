# Instalación y setup

## Respuesta corta: los dos perfiles usan Docker Compose

| Pregunta | Respuesta |
|----------|-----------|
| ¿El perfil A corre con Compose? | Sí. Es un `compose.yaml` propio de este repositorio. |
| ¿El perfil B corre con Compose? | Sí, con una aclaración: desde v0.130 SigNoz **dejó de publicar** un compose oficial. La vía soportada es **Foundry**, un generador que produce el compose. |
| ¿Foundry es un runtime o un proveedor? | No. `foundryctl` se usa una vez para **generar** los archivos. El repositorio vendoriza el render oficial de Foundry v0.5.0 en `lab/lab-b/`, así que para correr no necesitas Foundry. |
| ¿Hay un servicio SaaS de por medio? | No. SigNoz Cloud existe como alternativa, pero este blueprint es **self-hosted**. |
| ¿Kubernetes? | No. Todo es Docker Compose. |

En ambos casos el runtime real es el mismo: `docker compose up`. A aporta sus propios archivos de configuración; B aporta el compose generado por Foundry, con las versiones pinneadas y los ajustes de laboratorio documentados en los comentarios.

```mermaid
flowchart LR
    R["Clonar el repositorio"] --> D["Motor Docker arriba"] --> P["Elegir perfil<br/>lab-a o lab-b"]
    P --> U["docker compose up -d --build"] --> H{"¿Contenedores healthy?"}
    H -->|"Sí"| OK["UI y APIs en 127.0.0.1"]
    H -->|"No"| T["Problemas comunes"]
```

**Qué muestra:** el camino mínimo de instalación, igual para ambos perfiles.
**Qué implica:** la única diferencia real es el tiempo del primer arranque de B (imágenes y migraciones); los comandos son idénticos.

| Perfil | Imágenes principales |
|--------|----------------------|
| A · LGTM | `otelcol-contrib 0.115.1`, `prometheus 2.55.1`, `loki 3.2.1`, `tempo 2.6.1`, `grafana 11.3.1` |
| B · SigNoz | `signoz v0.154.0`, `signoz-otel-collector latest`, `clickhouse 25.12.5`, `clickhouse-keeper 25.12.5`, `postgres 16` |

## Requisitos

- **Docker Engine o Docker Desktop** con Compose moderno: los compose usan `name:` para fijar el proyecto. Validado con Compose v5.1.1; cualquier v2 reciente sirve.
- **Internet en el primer arranque**: descarga de imágenes, dependencias de build y un binario auxiliar de ClickHouse.
- **Recursos**: A necesita ≈8 GB de RAM libres en el host; B necesita al menos 4 GB asignados a Docker (8 GB es la zona cómoda). Varios GB de disco para imágenes y volúmenes.
- **Puertos libres** en `127.0.0.1` (ver tabla más abajo).
- **No hace falta** cuenta de AWS, Kubernetes ni ningún agente propietario.

En Windows, Docker Desktop debe estar **corriendo**: si `docker version` dice `failed to connect to the docker API`, el motor está apagado.

## Mapa de carpetas y archivos

```text
observability-blueprint/
├── README.md                     Portada del proyecto
├── .gitignore                    Excluye .codegraph y archivos del sistema
├── docs/
│   ├── README.md                 Índice de documentación
│   ├── comparativa.md            Decisión A/B en versión breve
│   ├── arquitectura.md           Modelo de producción y del laboratorio
│   ├── instalacion.md            Este documento
│   └── raw/                      Serie original completa (referencia, sin editar)
├── lab/
│   ├── README.md                 Operación: puertos, comandos, medición
│   ├── lab-a/                    Perfil A: un proyecto Compose completo (LGTM)
│   ├── lab-b/                    Perfil B: un proyecto Compose completo (SigNoz)
│   ├── services/                 Código compartido de los 4 servicios + loadgen
│   ├── otel/agent.yaml           Agente Collector compartido
│   ├── scripts/                  Medición de docker stats a CSV
│   ├── results/                  CSV de corridas
│   └── …
└── odd/tasks/                    Bitácora de trabajo del laboratorio
```

### Perfil A — `lab/lab-a/`

| Archivo | Para qué sirve |
|---------|----------------|
| `compose.yaml` | Define todo el perfil: 4 servicios, loadgen, agent, gateway y backends. Es el único punto de arranque. |
| `gateway.yaml` | Collector gateway: recibe del agent y exporta a Prometheus, Loki y Tempo; aplica tail sampling. |
| `prometheus/prometheus.yml` | Scrape del propio Prometheus; retención de 24 h (laboratorio). |
| `loki/loki.yaml` | Almacenamiento de logs en filesystem local. |
| `tempo/tempo.yaml` | Almacenamiento de trazas y metrics-generator (span metrics y service graph). |
| `grafana/provisioning/datasources/datasources.yaml` | Datasources Prometheus, Loki y Tempo, con correlación traza↔log↔métrica. |
| `grafana/provisioning/dashboards/dashboards.yaml` | Carga automática de dashboards desde disco. |
| `grafana/dashboards/apm-casual.json` | Dashboard "APM casual - laboratorio" (uid `apm-casual`). |
| `README.md` | Resumen y comandos del perfil. |

### Perfil B — `lab/lab-b/`

| Archivo | Para qué sirve |
|---------|----------------|
| `compose.yaml` | Define todo el perfil: 4 servicios, loadgen, agent, gateway y backend SigNoz completo. |
| `gateway.yaml` | Collector gateway: mismo muestreo que A; exporta al ingester de SigNoz. |
| `ingester/ingester.yaml` | Configuración del collector propio de SigNoz (recibe OTLP y escribe en ClickHouse). |
| `ingester/opamp.yaml` | Archivo heredado del render de Foundry; no se usa (OpAMP está deshabilitado a propósito). |
| `telemetrykeeper/clickhousekeeper/keeper-0.yaml` | Configuración de ClickHouse Keeper (coordinación). |
| `telemetrystore/clickhouse/config-0-0.yaml` | Configuración del servidor ClickHouse. |
| `telemetrystore/clickhouse/functions.yaml` | Funciones definidas por el usuario que usa SigNoz. |
| `README.md` | Resumen, operación y avisos del perfil. |

### Compartido — `lab/`

| Ruta | Para qué sirve |
|------|----------------|
| `services/next-web/` | Frontend Next.js; inicia la cadena y llama a `nest-api`. |
| `services/nest-api/` | API NestJS; llama a `python-api`. |
| `services/python-api/` | API Python; llama a `dotnet-api`. |
| `services/dotnet-api/` | API ASP.NET; cierra la cadena. |
| `services/loadgen/` | Generador de tráfico determinista (`LAB_RATE`, `LAB_DURATION`, `LAB_SEED`). |
| `otel/agent.yaml` | Agente compartido: recibe OTLP de los servicios y reenvía al gateway. |
| `scripts/measure.ps1` | Muestreo de `docker stats` a CSV en Windows. |
| `scripts/measure.sh` | Lo mismo en bash. |
| `results/` | Evidencia de corridas: `a.csv`, `b.csv`, etc. |

La cadena tiene contrato determinista: `/api/orders?mode=ok|slow|fail`. Cada servicio registra logs JSON con `trace_id` y atributos de recurso `service.name`, `service.namespace` y `deployment.environment`.

## Correr el perfil A

```bash
cd lab/lab-a
docker compose up -d --build
docker compose ps
```

El primer build tarda unos minutos porque compila los cuatro servicios. Cuando esté arriba:

- Grafana: <http://127.0.0.1:3000> (anónimo, rol Admin).
- Dashboard: **APM casual - laboratorio**.
- Cadena completa: `curl "http://localhost:3001/api/orders?mode=ok"`.

Apagar:

```bash
docker compose down       # conserva datos
docker compose down -v    # borra los volúmenes del perfil A
```

## Correr el perfil B

```bash
cd lab/lab-b
docker compose up -d --build
docker compose ps
```

El primer arranque descarga imágenes y del binario `histogramQuantile` desde GitHub; después corre migraciones. La UI puede tardar uno o dos minutos en responder mientras eso ocurre.

- SigNoz: <http://127.0.0.1:8080>. Health: <http://127.0.0.1:8080/api/v1/health>.
- ClickHouse HTTP: `127.0.0.1:8123`.
- Cadena completa: `curl "http://localhost:3011/api/orders?mode=ok"`.

Verificar ingesta directa:

```bash
docker exec signoz-telemetrystore-clickhouse-0-0 \
  clickhouse-client --query "SELECT count() FROM signoz_traces.distributed_signoz_index_v3"
```

Apagar:

```bash
docker compose down       # conserva datos
docker compose down -v    # borra ClickHouse y Keeper: son un par, no borres uno solo
```

## Correr ambos a la vez

Está soportado: cada perfil tiene su proyecto, su red y sus puertos. La única precaución es la medición.

```bash
# ventana 1
cd lab/lab-a && docker compose up -d --build

# ventana 2
cd lab/lab-b && docker compose up -d --build
```

Si vas a **medir recursos**, levanta un solo perfil con carga. Si quieres ambos arriba para comparar UIs, deja el loadgen de uno en cero:

```bash
docker compose up -d --scale loadgen=0
```

## Puertos publicados (solo loopback)

| Componente | A | B |
|------------|:-:|:-:|
| UI | `3000` (Grafana) | `8080` (SigNoz) |
| Prometheus | `9090` | — |
| Loki | `3100` | — |
| Tempo | `3200` | — |
| ClickHouse HTTP | — | `8123` |
| `next-web` | `3001` | `3011` |
| `python-api` | `8001` | `8011` |
| `nest-api` | `8002` | `8012` |
| `dotnet-api` | `8003` | `8013` |

OTLP (`4317/4318`) no se publica al host: queda dentro de la red de cada proyecto.

## Medición

Desde `lab/`, con el perfil corriendo y su loadgen activo:

```powershell
# Windows
.\scripts\measure.ps1 -Out results\a.csv -IntervalSec 15 -DurationSec 780
```

```bash
# bash
./scripts/measure.sh results/a.csv 15 780
```

El protocolo completo, las consultas de verificación y los hallazgos están en [`raw/07-laboratorio-comparativo.md`](raw/07-laboratorio-comparativo.md).

## Datos y limpieza

- A: `lab-a_prom-data`, `lab-a_loki-data`, `lab-a_tempo-data`, `lab-a_grafana-data`.
- B: `signoz-metastore-postgres-0-data`, `signoz-telemetrykeeper-0-data`, `signoz-telemetrystore-0-0-data`, `signoz-telemetrystore-user-scripts`.
- `docker compose down` conserva volúmenes; `down -v` los elimina.
- Los nombres de volúmenes no cambiaron con la reorganización, así que los datos de corridas anteriores se conservan.

## Problemas comunes

| Síntoma | Causa probable | Acción |
|---------|----------------|--------|
| `failed to connect to the docker API` | Motor apagado | Abrir Docker Desktop o iniciar el servicio |
| `permission denied` al montar archivos | Bind mount con ruta inexistente | Verificar que el archivo exista; no ejecutar compose desde otra carpeta |
| B healthy pero sin trazas | OpAMP reactivado o gateway apuntando mal | No reactivar OpAMP; revisar logs del `ingester` y del `gateway` |
| Keeper en bucle `exit 139` | Segfault conocido bajo virtualización o mount inválido | Revisar mounts; si es virtualización, usar Docker Engine nativo en WSL2 |
| `Table is in readonly mode … zookeeper` | Se borró el volumen de Keeper y no el de ClickHouse | `docker compose down -v` y reconstruir ambos |
| `port is already allocated` | Otro stack o proceso usa el puerto | `docker compose down` en ambos perfiles y revisar el puerto |
| `lookup … no such host` | Contenedores de un layout anterior | `docker compose down` en ambos perfiles; eliminar la red vieja `lab-net` si quedó |
| UI de B no responde en el primer minuto | Migraciones en curso | Esperar y revisar `docker compose ps` y logs del migrator |

## Actualizar el backend de SigNoz

El backend de B está **vendorizado**: los archivos viven en `lab/lab-b/` y no se generan al arrancar. Para actualizarlo:

1. Genera el render actual con Foundry siguiendo la documentación oficial de SigNoz.
2. Compáralo contra `lab/lab-b/compose.yaml` y `lab/lab-b/*`.
3. Conserva los ajustes del laboratorio: puertos en loopback, alias `signoz-ingester`, red del proyecto, versiones pinneadas y **OpAMP deshabilitado**.
4. Valida con `docker compose config -q` y vuelve a correr el protocolo de medición.

No hace falta Foundry para el uso diario: solo para regenerar.

## Límites de este setup

- Es un laboratorio: puertos solo en loopback, sin TLS, retención de 24 h en A y sin backups ni alta disponibilidad.
- A y B comparten el mismo Docker Engine: el aislamiento es de red y de proyecto, no de recursos.
- La máquina on-premise evaluada no puede alojar el backend; el laboratorio corre en un portátil. El estudio recomienda AWS para el backend en este escenario; la máquina on-premise definitiva queda por definir.
- Para dimensionar producción, usa [`raw/05-dimensionamiento-y-operacion.md`](raw/05-dimensionamiento-y-operacion.md).
