# Arquitectura

> Diseño completo y decisiones de red: [`raw/02-arquitectura-topologia.md`](raw/02-arquitectura-topologia.md). Aquí está el modelo mental y cómo se refleja en el laboratorio.

## Modelo de producción

Las aplicaciones nunca hablan con el backend. Emiten OTLP a un collector local, que reenvía a un gateway central. El gateway decide qué se guarda (tail sampling) y lo escribe en el backend elegido.

```mermaid
flowchart LR
    subgraph AWS["VMs de aplicación (AWS)"]
        S1[NestJS]
        S2[Next.js]
        S3[ASP.NET]
        S4[Python]
    end
    subgraph ONP["Docker on-premise"]
        S5[Servicios internos]
    end
    S1 & S2 & S3 & S4 --> AG1["agent<br/>por host"]
    S5 --> AG2["agent<br/>por host"]
    AG1 & AG2 -->|"OTLP push"| GW["gateway central<br/>tail sampling"]
    GW --> BE[("Backend<br/>A o B")]
    BE --> UI["UI única"]
```

**Qué muestra:** dos capas de collector y transporte push desde el origen.
**Qué implica:** el on-premise no expone puertos hacia internet; los servicios solo conocen la dirección de su agent local. Cambiar de backend es reconfigurar el gateway.

## Qué hace cada capa

| Capa | Responsabilidad | Pieza en el lab |
|------|-----------------|-----------------|
| Aplicación | Instrumentar y emitir OTLP; `trace_id` en logs JSON | `lab/services/*` |
| Agent | Recibir localmente y reenviar; nada de almacenamiento | `otel-agent` |
| Gateway | Muestreo, filtrado, export al backend | `otel-gateway` |
| Backend | Almacenar y consultar señales | LGTM (A) o SigNoz (B) |

El muestreo se aplica **después** de ver la traza completa: se conserva el 100% de las trazas con error o sobre el umbral de latencia y un 20% del resto. Así se controla el costo sin perder lo que importa.

## Dónde vive el backend

El eje es el costo de egreso: el tráfico desde on-premise hacia AWS es ingreso (gratis), mientras que desde AWS hacia internet se cobra por GB. Por eso la recomendación del estudio es el backend central en **AWS**, y el on-premise solo ejecuta collectors. La máquina on-premise de referencia —la evaluada en este estudio, no necesariamente la definitiva— no tiene margen para alojarlo: ≈2.8 GiB de RAM libres y disco al 96%.

## Laboratorio local

El laboratorio replica el mismo pipeline dos veces, sin nube: cuatro servicios políglotas → agent → gateway → backend del perfil. Cada perfil es un proyecto Compose independiente.

```mermaid
flowchart LR
    subgraph LA["Proyecto lab-a · red lab-a_default"]
        A1["4 servicios"] --> AA["agent"] --> AG["gateway"] --> AB["Prometheus + Loki + Tempo"] --> AUI["Grafana :3000"]
    end
    subgraph LB["Proyecto lab-b · red lab-b_default"]
        B1["4 servicios"] --> BA["agent"] --> BG["gateway"] --> BB["SigNoz + ClickHouse"] --> BUI["SigNoz :8080"]
    end
```

**Qué muestra:** dos stacks completos y paralelos, con los mismos servicios y distinto backend.
**Qué implica:** ambos pueden correr a la vez sin solaparse, porque tienen redes y puertos propios. Para medir recursos se ejecuta un perfil a la vez.

## Aislamiento entre perfiles

- Cada perfil tiene su propio proyecto Compose (`lab-a`, `lab-b`) y su propia red (`lab-a_default`, `lab-b_default`).
- Los puertos internos se repiten sin problema: el DNS resuelve dentro de cada red.
- Los puertos publicados al host no se solapan: A usa `3000/3001/3100/3200/8001-8003/9090`; B usa `3011/8011-8013/8080/8123`. Todos en `127.0.0.1`.
- Los códigos de los servicios y el agent son compartidos; lo único distinto es el gateway y los backends.

## Qué se puede cambiar sin tocar aplicaciones

| Cambio | Dónde se hace |
|--------|---------------|
| Destino del backend | `gateway.yaml` de cada perfil |
| Política de muestreo | `gateway.yaml` |
| Atributos de recurso y destino del agent | `compose.yaml` de cada perfil |
| Retención de cada señal | Configuración del backend (A) o SigNoz (B) |
