# Documentación

## Guías del proyecto

Versión condensada y navegable del estudio. Empieza aquí.

| Guía | Responde |
|------|----------|
| [`comparativa.md`](comparativa.md) | ¿LGTM o SigNoz? Puntajes, posicionamiento y árbol de decisión |
| [`arquitectura.md`](arquitectura.md) | Cómo fluyen las señales, dónde vive el backend y cómo se aíslan los laboratorios |
| [`instalacion.md`](instalacion.md) | Qué corre cada perfil, qué hace cada carpeta y archivo, cómo instalar y operar |

## `raw/` — serie original

Los siete documentos del estudio, conservados **sin editar** como fuente y contrato técnico. Las decisiones canónicas D1–D13 están en [`raw/README.md`](raw/README.md).

> Las rutas de ejemplo de `raw/` (`lab/compose/...`, `lab/backends/...`) describen el layout anterior a la reorganización. Los comandos vigentes están en [`instalacion.md`](instalacion.md) y [`../lab/README.md`](../lab/README.md).

| Documento | Contenido |
|-----------|-----------|
| `raw/README.md` | Decisiones D1–D13, glosario y convenciones |
| `raw/01-comparativa-plataformas.md` | Matriz de 11 dimensiones y comparativa A/B/C |
| `raw/02-arquitectura-topologia.md` | Topología, red, collectors y ubicación del backend |
| `raw/03-flujos-de-uso.md` | Onboarding, triage, post-mortem y revisión de costo |
| `raw/04-integracion-lenguajes.md` | Instrumentación por lenguaje |
| `raw/05-dimensionamiento-y-operacion.md` | Sizing, retención, crecimiento y backups |
| `raw/06-roadmap-y-riesgos.md` | Fases, ADRs, riesgos y checklist de producción |
| `raw/07-laboratorio-comparativo.md` | Protocolo del laboratorio, hallazgos y limitaciones |
| `raw/compaction-context.md`, `raw/temp.md` | Notas de sesión y specs del servidor on-premise (contexto histórico) |

## Rutas de lectura

| Objetivo | Orden |
|----------|-------|
| Decidir backend | `raw/README.md` → `raw/01` → `raw/07` → `raw/06` |
| Entender el diseño | [`arquitectura.md`](arquitectura.md) → `raw/02` |
| Instalar y correr | [`instalacion.md`](instalacion.md) → [`../lab/README.md`](../lab/README.md) |
| Instrumentar un servicio | `raw/04` |
| Operar en producción | `raw/03` → `raw/05` |
