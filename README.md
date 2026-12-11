# Observability Blueprint

Estudio comparativo y laboratorio local para elegir un backend de observabilidad **open source y sin costo de licencia** para servicios NestJS, Next.js, ASP.NET/C# y Python desplegados en VMs de AWS (producción) y Docker on-premise.

El estándar es **OpenTelemetry**; el backend es reemplazable.

```mermaid
flowchart LR
    subgraph App["Aplicaciones"]
        S["NestJS · Next.js<br/>ASP.NET · Python"]
    end
    S -->|"OTLP"| A["agent<br/>por host"]
    A -->|"OTLP"| G["gateway<br/>tail sampling"]
    G --> B[("Backend<br/>A o B")]
    B --> UI["UI única"]
```

**Qué muestra:** las aplicaciones nunca hablan con el backend; hablan con un collector.
**Qué implica:** cambiar de perfil es reconfigurar el gateway, no tocar el código de las apps.

## Los dos perfiles

| | **A · LGTM** | **B · SigNoz** |
|---|---|---|
| Stack | Grafana + Prometheus + Loki + Tempo | SigNoz todo-en-uno sobre ClickHouse |
| Runtime | Docker Compose | Docker Compose |
| UI | <http://127.0.0.1:3000> | <http://127.0.0.1:8080> |
| Fuerte | Modular, reemplazable, entra en 8 GB | Cobertura APM con menos esfuerzo |
| Puntaje ponderado | 3.75 | 4.35 |

La comparación completa y el criterio están en [`docs/comparativa.md`](docs/comparativa.md).

## Inicio rápido

Requisito: Docker Engine o Docker Desktop corriendo.

```bash
# Perfil A
cd lab/lab-a
docker compose up -d --build

# Perfil B
cd lab/lab-b
docker compose up -d --build
```

Cada perfil es un proyecto Compose independiente, con su propia red. Pueden correr a la vez sin solaparse. La medición de recursos se hace un perfil a la vez.

Guía de instalación completa, mapa de archivos y problemas comunes: [`docs/instalacion.md`](docs/instalacion.md).

## Estructura

```text
.
├── docs/
│   ├── comparativa.md      Decisión A/B en versión breve
│   ├── arquitectura.md     Modelo de producción y del laboratorio
│   ├── instalacion.md      Setup, carpetas, archivos y operación
│   └── raw/                Serie documental original completa (referencia)
├── lab/
│   ├── lab-a/              Perfil A: Compose autocontenido
│   ├── lab-b/              Perfil B: Compose autocontenido
│   ├── services/           4 servicios mínimos + loadgen (compartido)
│   ├── otel/               Agente Collector compartido
│   ├── scripts/            Medición a CSV
│   └── results/            Evidencia de corridas
└── odd/tasks/              Bitácora de trabajo
```

## Documentación

| Documento | Para qué |
|-----------|----------|
| [`docs/comparativa.md`](docs/comparativa.md) | Elegir entre LGTM y SigNoz, con puntajes y árbol de decisión |
| [`docs/arquitectura.md`](docs/arquitectura.md) | Cómo fluyen las señales y cómo se aísla cada laboratorio |
| [`docs/instalacion.md`](docs/instalacion.md) | Qué hace cada carpeta y archivo, cómo instalar y correr cada perfil |
| [`lab/README.md`](lab/README.md) | Puertos, comandos y protocolo de medición |
| [`docs/raw/`](docs/raw/) | Serie original de 7 documentos: fuente y detalle técnico |
| [`odd/tasks/laboratorio-comparativo.md`](odd/tasks/laboratorio-comparativo.md) | Estado real del trabajo y evidencia de cada corrida |

## Estado y límites

- El laboratorio ejecuta ambos perfiles con las tres señales (logs, métricas y trazas). La corrida final de A está pendiente; el detalle vive en la bitácora y en [`docs/raw/07-laboratorio-comparativo.md`](docs/raw/07-laboratorio-comparativo.md).
- Configuración de laboratorio: solo loopback, sin TLS, sin backups ni alta disponibilidad. No es una configuración de producción.
- El dimensionamiento para producción está en [`docs/raw/05-dimensionamiento-y-operacion.md`](docs/raw/05-dimensionamiento-y-operacion.md).

## Criterio de honestidad numérica

Toda cifra del estudio es **orden de magnitud** salvo que se marque como observada (con fecha y método). Las estimaciones se marcan con `≈`. Ningún documento inventa benchmarks.
