# Blueprint de Observabilidad — Microservicios AWS + On-Premise

Documento base y contrato común de la serie. Fija las decisiones canónicas que el resto de documentos asume, para que no se repitan ni se contradigan.

**Alcance:** observabilidad de calidad media (no enterprise, no APM comercial) sobre servicios NestJS, Next.js, ASP.NET/C#, Python, desplegados en VMs de AWS (producción) y Docker en un servidor on-premise. Todo con tecnología open source y sin costo de licencia.

**Regla de oro de la serie:** el estándar de instrumentación es **OpenTelemetry**. El backend es reemplazable. Ningún documento asume lock-in con una herramienta.

---

## Quick path

1. Lee este documento completo (5 minutos).
2. Lee `01-comparativa-plataformas.md` y elige el perfil de backend (A o B).
3. Si todavía dudas entre A y B, ejecuta el laboratorio local de `07-laboratorio-comparativo.md` antes de decidir.
4. Del perfil elegido, ejecuta en orden las fases de `06-roadmap-y-riesgos.md`.

---

## Decisiones canónicas

| ID | Decisión | Consecuencia |
|----|----------|--------------|
| D1 | Instrumentación con **OpenTelemetry SDK** en todos los servicios | Un solo estándar para los 4 lenguajes; sin agentes propietarios |
| D2 | Protocolo único **OTLP** (gRPC :4317 / HTTP :4318) | Cualquier backend futuro se conecta sin tocar código de aplicación |
| D3 | **OTel Collector en dos capas**: agent (por host) y gateway (central) | El filtrado y el muestreo ocurren antes de pagar almacenamiento |
| D4 | Transporte **push** desde el origen hacia el gateway | El on-premise no expone puertos hacia internet; no requiere VPN punto a punto obligatoria |
| D5 | Backend en **dos perfiles**: A = LGTM modular, B = SigNoz todo-en-uno | Decisión diferida y reversible; ver doc 01 |
| D6 | **`trace_id` en logs estructurados JSON** en los 4 lenguajes | Es la bisagra entre logs y trazas. Sin esto no hay diagnóstico de causas |
| D7 | Resource attributes obligatorios: `service.name`, `service.namespace`, `deployment.environment` | Toda señal es filtrable y agregable sin ambigüedad |
| D8 | Métodos de análisis: **RED** para servicios, **USE** para infraestructura | Evita dashboards decorativos |
| D9 | **Prohibidos labels de alta cardinalidad en métricas** (`user_id`, `request_id`, `session_id`, `path` sin normalizar) | Es la causa #1 de caída de un Prometheus en producción |
| D10 | **Tail sampling** en el gateway: 100% de trazas con error o sobre p95, 10–20% del resto | Controla el costo de trazas sin perder lo que importa |
| D11 | Alertas versionadas en Git, disparadas por **Alertmanager** | Revisables y auditables, no clickeadas en una UI |
| D12 | AWS: **YACE** para CloudWatch y **CUR → Athena** para costos | Evita el costo por request de la Cost Explorer API |
| D13 | Health con tres capas: `/health` en app, probes sintéticos (blackbox), status page (Uptime Kuma) | Cubre "¿está vivo?", "¿responde bien?" y "¿cómo lo ve el negocio?" |

## Índice de la serie

| Documento | Contenido | Cuándo leerlo |
|-----------|-----------|---------------|
| `01-comparativa-plataformas.md` | Matriz multidimensional, perfiles A/B, árbol de decisión | Antes de instalar nada |
| `02-arquitectura-topologia.md` | Topología, red, ubicación del backend, entornos | Al diseñar el despliegue |
| `03-flujos-de-uso.md` | Onboarding de servicio, triage de incidente, post-mortem, revisión de costo | Durante la operación |
| `04-integracion-lenguajes.md` | NestJS, Next.js, ASP.NET, Python: snippets y cobertura | Cuando instrumentas un servicio |
| `05-dimensionamiento-y-operacion.md` | Sizing por escenario, retención, crecimiento, backups | Antes de comprar capacidad |
| `06-roadmap-y-riesgos.md` | Fases, ADRs, trampas, criterios de salida | Al planificar |
| `07-laboratorio-comparativo.md` | Laboratorio local A/B, protocolo de medición, scorecard, hallazgos | Antes de decidir el backend |

## Glosario

| Término | Significado en esta serie |
|---------|---------------------------|
| **Señal** | Un tipo de dato observacional: log, métrica, traza o perfil |
| **Agent** | Collector local al host; recibe y reenvía |
| **Gateway** | Collector central; decide qué se guarda y qué se descarta |
| **LGTM** | Loki + Grafana + Tempo + Mimir (aquí: Prometheus/VictoriaMetrics en lugar de Mimir) |
| **RED** | Rate, Errors, Duration — método para servicios |
| **USE** | Utilization, Saturation, Errors — método para recursos |
| **Cardinalidad** | Número de combinaciones únicas de labels; el enemigo del almacenamiento de métricas |
| **Tail sampling** | Decidir si se conserva una traza *después* de verla completa |

## Convenciones de diagramas

- Formato: **Mermaid**, compatible con Obsidian y GitHub.
- Dialectos permitidos: `flowchart`, `sequenceDiagram`, `classDiagram`, `stateDiagram-v2`, `erDiagram`, `gantt`, `pie`, `quadrantChart`, `timeline`, `mindmap`.
- Dialectos **prohibidos** por soporte irregular: `xychart-beta`, `architecture-beta`, `sankey-beta`.
- Máximo ~15 nodos por diagrama. Si necesita más, se divide.
- Todo diagrama lleva una frase de "qué muestra" antes y una de "qué implica" después.

## Criterio de honestidad numérica

Toda cifra de recursos en esta serie es **orden de magnitud**, no un benchmark. Las que provienen de documentación oficial se citan. Las estimadas se marcan con `≈` y se justifican. Ningún documento debe inventar benchmarks.
