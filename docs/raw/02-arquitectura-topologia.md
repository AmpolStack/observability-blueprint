# 02 — Arquitectura y Topología

Diseño del despliegue: qué componentes existen, dónde viven, cómo se hablan, dónde se guarda la telemetría y cómo se sobrevive a una caída del backend.

**Conclusión al inicio:** la topología canónica es **push** desde cada host hacia un gateway central, con el backend en **una sola ubicación**. Las tres decisiones que importan —dónde va el gateway, dónde va el backend y cómo se conectan AWS y on-prem— se reducen a una cuenta de egress y a un requisito de firewall. Todo lo demás es configuración de OpenTelemetry.

Este documento asume las decisiones D1–D13 del `README.md`. No las repite ni las contradice; las aterriza en una topología concreta.

---

## 1. Resumen

1. Cada servicio instrumentado con OTel SDK envía OTLP a un **agent local** en su propio host.
2. Cada agent reenvía a un **gateway central**, que filtra, muestrea y exporta.
3. El gateway vive en **una** ubicación (AWS u on-prem); el backend, en la misma o en otra.
4. El transporte es **push**: el origen siempre inicia la conexión, nunca la recibe.
5. El on-prem solo necesita **egress** si el gateway está en AWS. Si el backend está on-prem, esa propiedad se rompe y hay que resolverla con un túnel (sección 7).

**Qué muestra:** el sistema completo, sus tres tipos de actor y el sentido único del flujo de telemetría.

```mermaid
flowchart LR
    subgraph EXT["Actores externos"]
        EQ["Equipo de guardia"]
        US["Usuarios finales"]
        CLOUD["APIs de AWS<br/>(CloudWatch, CUR)"]
    end
    subgraph AWSZ["Producción · AWS"]
        APP["Servicios<br/>NestJS · Next.js · C# · Python"]
        AG1["OTel Agent<br/>(por VM)"]
        APP --> AG1
    end
    subgraph ONP["On-premise · Docker"]
        AG2["OTel Agent<br/>(host Docker)"]
        GW["OTel Gateway"]
        BE[("Backend<br/>LGTM o SigNoz")]
        UI["UI única"]
        AG2 --> GW
        GW --> BE
        BE --> UI
    end
    US --> APP
    AG1 -->|"OTLP + TLS"| GW
    CLOUD -->|"YACE · CUR"| BE
    EQ --> UI
```

**Qué implica:** el equipo y los usuarios solo tocan los extremos del sistema. Toda la plomería intermedia es reemplazable sin cambiar una línea de aplicación, porque la frontera es OTLP.

---

## 2. Inventario de componentes

Once piezas, cada una con una función distinta. Las que aparecen como "ambos" se despliegan igual en los dos sitios, con configuración distinta.

| Componente | Dónde vive | Protocolo | Función |
|-----------|------------|-----------|---------|
| **OTel SDK** | Ambos (dentro de cada app) | OTLP | Genera spans, métricas y logs correlacionados |
| **OTel Agent** | Ambos (uno por host) | OTLP in / OTLP out | Recibe del SDK, añade atributos de host, reenvía |
| **OTel Gateway** | Uno solo: AWS u on-prem | OTLP in / OTLP + remoto write out | Filtra, muestrea, enruta y exporta |
| **Backend** | Uno solo: AWS u on-prem | OTLP, HTTP, PromQL, LogQL | Almacena y consulta (perfil A o B) |
| **UI** | Junto al backend | HTTPS | Grafana o SigNoz UI; único punto de lectura |
| **node_exporter** | Ambos | HTTP :9100 | Métricas de host (CPU, RAM, disco, red) |
| **cAdvisor** | On-prem (y AWS con Docker) | HTTP :8080 | Métricas por contenedor |
| **blackbox_exporter** | Ambos | HTTP :9115 | Probes sintéticos externos |
| **YACE** | AWS | HTTP :5000 | CloudWatch → series Prometheus |
| **Uptime Kuma** | On-prem o VM barata | HTTP :3001 | Status page pública |
| **Reverse proxy** | Junto a la UI | HTTPS :443 | TLS, autenticación, un solo puerto público |

**Nota de honestidad:** `cAdvisor` en hosts con alta rotación de contenedores genera cardinalidad peligrosa por `container_id`. Se normaliza a `container_name` y se descarta el ID (ver D9 y sección 6).

**Qué muestra:** la separación entre lo que se despliega **por host** (agent, exporters) y lo que se despliega **una vez** (gateway, backend).

```mermaid
flowchart TB
    subgraph PERHOST["Desplegado por host · N veces"]
        S["SDK en la app"]
        AG["Agent"]
        NE["node_exporter"]
        CA["cAdvisor"]
        BB["blackbox_exporter"]
        S --> AG
        NE --> AG
        CA --> AG
    end
    subgraph ONCE["Desplegado una vez · 1 instancia"]
        GW["Gateway"]
        BE[("Backend")]
        UI["UI + proxy"]
        GW --> BE --> UI
    end
    AG -->|"OTLP/TLS"| GW
    BB -->|"scrape"| GW
```

**Qué implica:** el coste operativo crece con el número de hosts, no con el número de servicios. Añadir un servicio a un host existente solo cambia una variable de entorno.

---

## 3. Topología de red

El modelo **push** (D4) es la decisión estructural: el agent abre la conexión hacia el gateway y mantiene el canal. El gateway nunca llama al agent.

**Qué muestra:** la ruta canónica cuando el gateway y el backend están en AWS. El on-prem abre una sola conexión saliente.

```mermaid
flowchart LR
    subgraph AWSZ["AWS · VPC de producción"]
        S1["VM de aplicación"]
        A1["Agent"]
        NAT["NAT Gateway o IGW"]
        S1 --> A1 --> NAT
    end
    subgraph LINK["Salida a internet"]
        EGR["TCP 4317 / 4318<br/>TLS"]
    end
    subgraph ONP["On-premise"]
        APP2["Contenedores Docker"]
        A2["Agent"]
        EGR2["Egress del firewall"]
        APP2 --> A2 --> EGR2
    end
    subgraph BEZ["Backend · AWS"]
        GW["Gateway<br/>:4317 / :4318"]
        BE[("Almacenamiento")]
        GW --> BE
    end
    NAT --> EGR --> GW
    EGR2 -->|"misma ruta"| GW
```

**Qué implica:** en esta variante el on-prem no publica nada. El firewall solo permite salida TCP hacia el endpoint del gateway; no hay port forwarding, ni IP pública, ni regla de entrada.

### 3.1 Conectividad: cuatro opciones

| Opción | Costo | Latencia | Complejidad | Requisito de firewall |
|--------|-------|----------|-------------|----------------------|
| **Sin VPN — solo egress** | 0 de infraestructura; pagas el egress de AWS | La de internet: RTT variable, jitter | Baja | On-prem: salida TCP 4317/4318. Entrada: nada |
| **VPN site-to-site (IPsec)** | ≈2 endpoints gestionados + horas de configuración | Baja y estable | Media-alta | UDP 500/4500 y ESP entre los dos gateways |
| **WireGuard** | ≈5 USD/mes por un VPS pequeño como relay | Baja, sin relay si hay ruta directa | Media | Un puerto UDP alto (ej. 51820) entre los dos peers |
| **Tailscale** | Gratis en el plan básico; pago por usuario | Baja, sube si cae a relays DERP | Baja | Solo salida TCP 443; ningún puerto abierto |

**Qué muestra:** el reparto real entre coste y complejidad operativa de las cuatro alternativas.

```mermaid
quadrantChart
    title Conectividad AWS ↔ on-prem
    x-axis "Baja complejidad" --> "Alta complejidad"
    y-axis "Bajo costo" --> "Alto costo"
    quadrant-1 "Caro y complejo"
    quadrant-2 "Caro y simple"
    quadrant-3 "Barato y simple"
    quadrant-4 "Barato y complejo"
    "Solo egress": [0.10, 0.20]
    "Tailscale": [0.30, 0.25]
    "WireGuard": [0.45, 0.15]
    "VPN site-to-site": [0.85, 0.70]
```

**Qué implica:** si el gateway vive en AWS, la opción "solo egress" gana para empezar y no obliga a decidir nada más. La VPN se justifica solo si después exiges que el tráfico nunca atraviese internet pública, y eso es un requisito de compliance, no técnico.

**Regla práctica:** el push sobre internet público con TLS protege la confidencialidad, no la disponibilidad. Si el enlace de internet del on-prem es inestable, la cola del collector absorbe los cortes; si el corte dura más que la cola, se pierde telemetría, no servicio.

---

## 4. Puertos y protocolos

Tabla completa. "Interno" significa que el puerto no sale del host o de la red privada; "público" significa expuesto a internet, siempre detrás del proxy.

| Origen | Destino | Puerto | Protocolo | Cifrado | Notas |
|--------|---------|:------:|-----------|---------|-------|
| App (SDK) | Agent, mismo host | 4317 | OTLP gRPC | Opcional en loopback | Default del SDK |
| App (SDK) | Agent, mismo host | 4318 | OTLP HTTP | Opcional en loopback | Útil si el runtime no hace gRPC |
| Agent | Gateway | 4317 | OTLP gRPC | **TLS obligatorio** | mTLS opcional |
| Agent | Gateway | 4318 | OTLP HTTP | **TLS obligatorio** | Fallback y batchs grandes |
| Gateway | Prometheus / VictoriaMetrics | 9090 | HTTP `remote_write` | TLS interno opcional | Interno |
| Gateway | Loki | 3100 | HTTP (OTLP o push API) | TLS interno opcional | Interno |
| Gateway | Tempo | 4317 | OTLP gRPC | Interno | Puerto distinto al del gateway si comparten host |
| Gateway | SigNoz Collector | 4317 / 4318 | OTLP | Interno | Solo en perfil B |
| SigNoz Core | ClickHouse | 9000 / 8123 | Native / HTTP | Interno | Nunca público |
| SigNoz Core | PostgreSQL | 5432 | PostgreSQL | Interno | Nunca público |
| Prometheus | node_exporter | 9100 | HTTP | Interno | Solo scrape |
| Prometheus | cAdvisor | 8080 | HTTP | Interno | Solo scrape |
| Prometheus | blackbox_exporter | 9115 | HTTP | Interno | Probes |
| Prometheus | YACE | 5000 | HTTP | Interno | Solo en AWS |
| Grafana | Prometheus / Loki / Tempo | 9090 / 3100 / 3200 | HTTP | Interno | |
| Usuario | Reverse proxy → UI | 443 | HTTPS | **TLS obligatorio** | Único puerto público |
| Usuario | Uptime Kuma | 443 | HTTPS | **TLS obligatorio** | Tras el mismo proxy |
| Operador | Cualquier host | 22 | SSH | Solo por bastión o VPN | Nunca abierto a 0.0.0.0/0 |

**Qué muestra:** el mapa de exposición. Solo 443 es público; todo lo demás vive en red privada o en loopback.

```mermaid
flowchart LR
    subgraph PUB["Público · internet"]
        U["Usuario"]
        UPT["Uptime Kuma"]
    end
    subgraph DMZ["Borde"]
        RP["Reverse proxy :443"]
    end
    subgraph PRIV["Red privada"]
        GW["Gateway :4317/:4318"]
        BE[("Backend")]
        EXP["Exporters :9100 · :8080 · :9115"]
    end
    U --> RP
    UPT --> RP
    RP --> BE
    GW --> BE
    EXP --> GW
```

**Qué implica:** un escaneo desde internet debe devolver un solo puerto abierto. Si devuelve 9090, 3000, 8123 o 9000, hay un incidente de seguridad, no una decisión de arquitectura pendiente.

**Conflicto de puertos frecuente:** el gateway escucha en 4317 y Tempo también. Si conviven en la misma VM, Tempo se mueve (por ejemplo a 14317) o el gateway escucha en una IP distinta. Es el error de despliegue más común en el perfil A.

---

## 5. Capa agent

El agent (D3) es un Collector con dos funciones y ninguna decisión: **normaliza** lo que llega y **reenvía**. No muestrea trazas, porque el tail sampling necesita la traza completa y eso solo ocurre en el gateway.

### 5.1 En una VM de AWS

| Receiver | Recolecta | Configuración clave |
|----------|-----------|---------------------|
| `otlp` | Spans, métricas y logs del SDK | 4317 y 4318 en loopback |
| `hostmetrics` | CPU, memoria, disco, red, load, filesystem, paging | Intervalo 15–30 s; `scrapers` por recurso |
| `filelog` | Logs de aplicación desde archivos | Parser JSON; extrae `trace_id` |
| `prometheus` | Scrape de `node_exporter` y `cAdvisor` | Targets locales |

Además: `resourcedetection` con el detector `ec2` completa `cloud.provider`, `cloud.region`, `host.id` y `host.type` desde el IMDS. Es la forma barata de saber en qué instancia corre un span sin etiquetar a mano.

**Matiz sobre `filelog`:** solo lee archivos. Si la aplicación escribe a systemd/journald en lugar de a un archivo, hace falta el receiver `journald` de la distribución contrib. La ruta con menos fricción es que la app escriba a stdout y el runtime lo redirija a un archivo.

### 5.2 En el host Docker on-prem

| Receiver | Recolecta | Configuración clave |
|----------|-----------|---------------------|
| `otlp` | Spans, métricas y logs del SDK | 4317 y 4318 |
| `hostmetrics` | Recursos del host físico | Igual que en AWS |
| `prometheus` | Scrape de `cAdvisor` para métricas por contenedor | `container_name` normalizado |
| `filelog` | Logs de contenedor | Ruta `/var/lib/docker/containers/*/*-json.log`, parser `container` |

**Qué muestra:** el flujo de datos dentro de un host, desde la fuente hasta la salida, y qué se añade en cada paso.

```mermaid
flowchart LR
    SDK["SDK de la app"] -->|"OTLP"| OTLP["receiver otlp"]
    NE["node_exporter"] -->|"scrape"| PROM["receiver prometheus"]
    CA["cAdvisor"] -->|"scrape"| PROM
    LOG["Archivos de log"] -->|"tail"| FL["receiver filelog"]
    HM["Kernel y /proc"] -->|"lectura"| HOST["receiver hostmetrics"]
    OTLP --> MEM["memory_limiter"]
    PROM --> MEM
    FL --> MEM
    HOST --> MEM
    MEM --> RES["resourcedetection"]
    RES --> BATCH["batch"]
    BATCH -->|"OTLP/TLS"| GW["Gateway"]
```

**Qué implica:** el agent no filtra ni descarta salvo por límite de memoria. Su valor es añadir contexto (host, cloud, entorno) y desacoplar la app del gateway: si el gateway cae, el agent sigue aceptando y encolando.

**Dos advertencias concretas:**

- **`filelog` con Docker**: el archivo `*-json.log` rota y se trunca; el receiver lleva su propio checkpoint en disco. Sin `storage: file_storage`, un reinicio relee desde el principio y duplica logs. Es un error silencioso y caro.
- **`hostmetrics` no ve contenedores**: en el on-prem, la CPU del host y la suma de la CPU de los contenedores no coinciden, porque el host incluye el sistema y el daemon de Docker. No es un bug; se documenta para que nadie persiga la diferencia.

---

## 6. Capa gateway

El gateway (D3) es donde se decide qué se guarda y qué se tira. Es el único componente con criterio.

| Responsabilidad | Mecanismo | Consecuencia si falta |
|-----------------|-----------|-----------------------|
| **Batching** | `batch` processor | Miles de requests pequeños; CPU y red desperdiciadas |
| **Tail sampling** | `tail_sampling` processor | Guardas el 100% de las trazas o pierdes las que fallan |
| **Filtrado** | `filter` processor | Ruido de health checks y preflight ocupa disco |
| **Control de cardinalidad** | `transform` y `filter` sobre labels | Prometheus se cae por series infinitas (D9) |
| **Atribución de tenant y entorno** | `attributes` processor | No puedes separar dev de prod ni facturar por equipo |
| **Exportación** | `otlphttp`, `prometheusremotewrite`, `loki` | Sin destino, el dato muere en la cola |

**Qué muestra:** el pipeline interno del gateway, en el orden en que los datos lo atraviesan.

```mermaid
flowchart LR
    subgraph R["Receivers"]
        R1["otlp"]
        R2["prometheus"]
        R3["filelog"]
    end
    subgraph P["Processors"]
        P1["memory_limiter"]
        P2["resourcedetection"]
        P3["attributes<br/>(env y tenant)"]
        P4["filter"]
        P5["tail_sampling"]
        P6["batch"]
    end
    subgraph E["Exporters"]
        E1["otlphttp → SigNoz"]
        E2["prometheusremotewrite"]
        E3["loki"]
        E4["otlp → Tempo"]
    end
    R1 & R2 & R3 --> P1 --> P2 --> P3 --> P4 --> P5 --> P6
    P6 --> E1 & E2 & E3 & E4
```

**Qué implica:** hay un pipeline por señal, no uno solo. Métricas y logs no pasan por `tail_sampling`; las trazas sí. El diagrama muestra el orden lógico compartido, no un único flujo literal.

### 6.1 La restricción que casi nadie documenta

El **tail sampling exige que todos los spans de una misma traza lleguen a la misma instancia** del gateway. Si hay dos réplicas y el balanceo es round-robin, cada una ve media traza y decide mal. Dos salidas:

1. Una sola réplica de gateway (aceptable hasta que hay un incidente).
2. Varias réplicas detrás de un `loadbalancing` exporter con `routing_key: traceID`, que envía por hash de traza.

**Qué muestra:** por qué el export de trazas se retrasa: el gateway espera a tener la traza completa antes de decidir.

```mermaid
sequenceDiagram
    participant A as App (SDK)
    participant AG as Agent
    participant GW as Gateway
    participant BE as Backend
    A->>AG: spans por batch
    AG->>GW: reenvío con cola y reintentos
    GW->>GW: acumula la traza durante decision_wait
    alt traza con error o sobre p95
        GW->>BE: exporta 100%
    else resto
        GW->>BE: exporta muestra del 10–20%
    end
```

**Qué implica:** `decision_wait` (≈10–30 s) es latencia de exportación, no de aplicación. El usuario ve su traza con retraso; el dashboard de "trazas en vivo" siempre va por detrás. Diseñar alertas sobre trazas exige tolerar ese desfase.

**Capacidad de referencia:** ≈0.5–2 GB de RAM por gateway, con el extremo alto cuando el tail sampling acumula muchas trazas concurrentes. Es orden de magnitud; depende de `decision_wait` y del throughput.

---

## 7. Ubicación del backend central

Tres opciones, y una sola pregunta que las ordena: **¿cuánto dato sale de AWS cada día?**

La respuesta se mide, no se estima: el propio gateway reporta bytes exportados por señal. Mientras no haya medida, usa la tabla con supuestos explícitos.

### 7.1 Opción 1 — Backend en AWS

- **A favor:** el tráfico AWS → backend no paga egress (misma región); la latencia es de milisegundos; el almacenamiento escalable está a un clic (`gp3`, S3).
- **En contra:** pagas instancia, disco y snapshots. El on-prem paga su propio egress hacia AWS si algún día envía algo.

### 7.2 Opción 2 — Backend on-prem

- **A favor:** hardware ya pagado; control total; ningún coste de instancia.
- **En contra:** **el tráfico AWS → on-prem sí paga egress**, y además hay que resolver el sentido de la conexión (sección 7.5).

### 7.3 Opción 3 — Híbrido

- **A favor:** métricas calientes on-prem (volumen pequeño, consulta frecuente); logs y trazas a **S3** con ciclo de vida. El dato originado en AWS no paga egress al ir a S3; el originado on-prem paga la subida de su ISP, que suele ser barata o gratuita.
- **En contra:** dos almacenes, dos formas de consultar, y S3 no es un backend de observabilidad: sin Athena o Tempo, no hay búsqueda interactiva.

### 7.4 La cuenta del egress

**Supuesto declarado:** región `us-east-1`, precio on-demand, transferencia de salida a internet de **≈0.09 USD/GB** para los primeros 10 TB/mes, sin descuento por volumen, sin Direct Connect y sin tener en cuenta la compresión del payload OTLP. El precio cambia por región y por año: verifícalo antes de firmar.

| Volumen diario (comprimido) | Volumen mensual | Egress ≈ | Instancia `t3.xlarge` ≈ | Más barato |
|:---:|:---:|:---:|:---:|:---|
| 10 GB | ≈0.3 TB | ≈27 USD | ≈121 USD | **AWS** |
| 50 GB | ≈1.5 TB | ≈135 USD | ≈121 USD | **Empate** |
| 100 GB | ≈3 TB | ≈270 USD | ≈121 USD | **On-prem** |
| 200 GB | ≈6 TB | ≈540 USD | ≈121 USD | **On-prem** |

**Lectura:** el punto de cruce está en **≈50 GB/día comprimidos**, y a partir de ahí el egress crece lineal mientras la instancia no. Con 200 GB/día, el backend en AWS cuesta una cuarta parte que el egress hacia on-prem. La conclusión se invierte si ya tienes el hardware on-prem amortizado y el volumen es bajo.

**Qué muestra:** el árbol de decisión con el volumen como primera bifurcación.

```mermaid
flowchart TD
    Q1{"¿Cuánto sale de AWS<br/>por día, comprimido?"} -->|"menos de ≈50 GB"| AWS["Backend en AWS<br/>sin egress saliente"]
    Q1 -->|"≈50 GB o más"| Q2{"¿Hay hardware<br/>on-prem libre?"}
    Q2 -->|"No"| AWS
    Q2 -->|"Sí"| Q3{"¿Aceptas conexión<br/>entrante desde AWS?"}
    Q3 -->|"Sí, por túnel"| ONP["Backend on-prem<br/>más WireGuard"]
    Q3 -->|"No"| HYB["Híbrido<br/>métricas on-prem, logs y trazas en S3"]
```

**Qué implica:** el volumen manda sobre la preferencia. Elegir on-prem "porque el hardware ya está" sin medir el egress es la forma más común de convertir un ahorro en una factura.

### 7.5 El detalle que rompe el modelo push

Con el backend on-prem, los agents de AWS tienen que alcanzar el gateway on-prem. Eso es **tráfico entrante**, y contradice la propiedad "solo egress" del on-prem. Tres formas de resolverlo, en orden de preferencia:

1. **Túnel inverso (WireGuard o Tailscale):** el on-prem inicia el túnel hacia una VPS o hacia AWS; el tráfico entra por la interfaz del túnel, no por un puerto público. El firewall sigue cerrado.
2. **Endpoint público del gateway on-prem:** TLS + mTLS y allowlist de CIDRs de AWS. Funciona, pero ya hay un puerto expuesto a internet.
3. **Gateway intermedio en AWS:** un gateway pequeño en AWS recibe, filtra y reenvía por el túnel al backend on-prem. Añade un salto y un punto de fallo, pero conserva el aislamiento.

**Si el backend está en AWS, nada de esto aplica.** Es la razón por la que el backend en AWS es la opción por defecto y las otras dos son excepciones justificadas.

---

## 8. Multi-entorno

Un solo gateway puede servir a los tres entornos, pero **dev no debe compartir cardinalidad con prod**. Un desarrollador que despliega una feature con un label nuevo no puede degradar el Prometheus de producción.

### 8.1 Separación por atributos

| Atributo | Valores | Quién lo pone |
|----------|---------|---------------|
| `deployment.environment` | `dev`, `staging`, `prod` | `OTEL_RESOURCE_ATTRIBUTES` en cada despliegue (D7) |
| `service.namespace` | equipo o dominio | El SDK o el manifiesto |
| `service.name` | Nombre estable del servicio | El SDK |
| `service.version` | Commit o tag | CI |

`deployment.environment` es obligatorio (D7) y es la bisagra de todo lo demás: retención, muestreo, alertas y permisos se filtran por él.

### 8.2 Retención y muestreo por entorno

| Entorno | Retención de logs | Retención de trazas | Muestreo | Backend |
|---------|:-----------------:|:-------------------:|----------|---------|
| `dev` | 3–7 días | 1–3 días | 100% del poco volumen, con tope diario | Instancia pequeña o el mismo backend con `filter` |
| `staging` | 14 días | 7 días | 20–50% | El de prod, aislado por atributo |
| `prod` | 30–90 días | 15–30 días | Tail sampling de D10 | Backend principal |

**Qué muestra:** el flujo por entorno desde la app hasta su almacenamiento, con la retención como propiedad de cada destino.

```mermaid
flowchart LR
    subgraph DEV["dev"]
        DA["Apps dev"] --> DG["Gateway dev"]
        DG --> DB[("Backend dev<br/>3–7 días")]
    end
    subgraph STG["staging"]
        SA["Apps staging"] --> SG["Gateway staging"]
        SG --> SB[("Backend staging<br/>14 días")]
    end
    subgraph PRD["prod"]
        PA["Apps prod"] --> PG["Gateway prod"]
        PG --> PB[("Backend prod<br/>30–90 días")]
    end
```

**Qué implica:** dev y staging pueden compartir instancia física con prod, pero **no el mismo pipeline de métricas**. La separación mínima es un `filter` en el gateway que descarta etiquetas nuevas de dev antes de llegar al almacenamiento de prod.

### 8.3 Por qué dev no comparte cardinalidad

Tres razones concretas, no teóricas:

1. **Series nuevas cada día.** Cada rama desplegada en dev inventa labels; Prometheus las indexa y no las olvida hasta que expiran.
2. **Volumen impredecible.** Un bucle de error en dev puede generar más spans que todo prod.
3. **Alertas contaminadas.** Una alerta de "tasa de error > 1%" que incluye dev dispara cada tarde y entrena al equipo a ignorarla.

**Regla operativa:** `dev` corre en un gateway propio, o en el mismo gateway con un pipeline que aplique `filter` por `deployment.environment` **antes** de `batch` y exporte a un destino con retención corta. Nunca comparte el destino de series de prod.

---

## 9. Alta disponibilidad y evolución

Un nodo único es correcto al principio y es un punto de fallo conocido. No se escala por estética: se escala cuando aparece una señal.

### 9.1 Qué cambia al pasar a HA

| Capa | Nodo único | HA |
|------|-----------|-----|
| **Ingesta** | 1 gateway, cola en memoria | 2+ réplicas con afinidad por `trace_id`; cola persistente en disco |
| **Almacenamiento de trazas** | Tempo con S3, o ClickHouse local | S3 compartido, o ClickHouse replicado |
| **Métricas** | 1 Prometheus | Prometheus HA o VictoriaMetrics en clúster |
| **Logs** | 1 Loki | Loki con réplicas y almacenamiento compartido |
| **Metadatos** | PostgreSQL local | PostgreSQL con réplica y failover |
| **Consulta** | UI en el mismo host | Réplicas de lectura detrás de balanceo |

**Qué muestra:** el orden en que se escala, de la resiliencia más barata a la más cara.

```mermaid
timeline
    title Escalado de un nodo a HA
    section Fase 0
        Nodo único · gateway y backend juntos
    section Fase 1
        Cola persistente en disco y límites de memoria
    section Fase 2
        Dos réplicas de gateway con afinidad por trace_id
    section Fase 3
        Almacenamiento replicado · ClickHouse o Prometheus HA
    section Fase 4
        Réplicas de lectura y balanceo de consultas
```

**Qué implica:** las fases 1 y 2 cuestan horas y eliminan la mayoría de las caídas. Las fases 3 y 4 cuestan días y dinero, y solo se justifican con un SLA escrito.

### 9.2 Señales de que ya lo necesitas

- Pérdida de telemetría en más de un incidente al trimestre por caída del backend.
- Cola del gateway que se llena de forma recurrente en horas pico.
- Un despliegue del backend que obliga a una ventana de mantenimiento visible.
- Consultas que bloquean la ingesta (mismo host, misma CPU).
- Requisito de auditoría que exige retención sin ventana de pérdida.

**Umbral de referencia de SigNoz HA** (cifras oficiales de planificación, no de este proyecto): Collectors 3×(4 CPU/16 GiB), ClickHouse 2 shards ×(16 CPU/32 GiB), SigNoz Core 4 CPU/8 GiB, PostgreSQL 2 CPU/8 GiB, ZooKeeper 3×(2 CPU/8 GiB). Es el techo, no el punto de partida. Este blueprint no lo necesita.

---

## 10. Seguridad

El dato de observabilidad contiene rutas, IDs de usuario, cuerpos de request y errores con stack traces. **Es dato sensible**, y se trata como tal.

### 10.1 Reglas mínimas

| Regla | Implementación | Motivo |
|-------|----------------|--------|
| TLS obligatorio agent → gateway | Certificado del gateway; `insecure: false` | El hop cruza internet |
| mTLS opcional | Certificado de cliente por host | Impide que un agent no autorizado escriba |
| Secretos fuera de Git | Variables de entorno, Docker secrets o SOPS | Un token en un YAML es un token filtrado |
| Un solo puerto público | Reverse proxy en 443 | Reduce la superficie a una regla |
| Sin `anonymous` en la UI | Auth en el proxy o en Grafana/SigNoz | La telemetría revela la arquitectura interna |
| SSH solo por bastión o VPN | Security group restringido | Evita el escaneo de fuerza bruta |

### 10.2 Qué NO se expone nunca a internet

- `4317` / `4318` del gateway, salvo con mTLS y allowlist.
- `9000` y `8123` de ClickHouse.
- `5432` de PostgreSQL.
- `9090` de Prometheus (incluye la API de administración y `/-/quit`).
- `3000` de Grafana sin autenticación.
- `9100`, `8080`, `9115`, `5000`: exporters de scrape.
- El socket de Docker (`/var/run/docker.sock`): montarlo en un collector es equivalente a dar root en el host.

### 10.3 Rotación de credenciales

**Qué muestra:** el ciclo de vida de un certificado o token, con la ventana de doble validez.

```mermaid
flowchart TD
    A["T-30 días: emitir el nuevo"] --> B["T-7 días: publicar ambos en el trust store"]
    B --> C["T0: recargar agentes y usar el nuevo"]
    C --> D["T+7 días: verificar que nadie usa el viejo"]
    D --> E["T+30 días: revocar el viejo"]
    E --> F["Registrar en el runbook y repetir"]
```

**Qué implica:** la rotación sin ventana de solapamiento es una caída programada. Con solapamiento es un cambio invisible, y por eso se puede automatizar.

**Periodicidad sugerida:** 90 días para tokens de escritura y certificados; 24 horas para credenciales de emergencia. Los certificados de mTLS se renuevan con la misma ventana.

---

## 11. Modo degradado

El backend caerá. La pregunta no es si, sino cuánto dato se pierde y en qué orden.

### 11.1 Mecánica

1. El SDK envía al agent. Si el agent no responde, el SDK reintenta y luego **descarta en silencio** (su cola es pequeña y en memoria).
2. El agent reenvía al gateway con `sending_queue`. Con `file_storage`, la cola sobrevive a un reinicio.
3. El gateway reintenta con backoff. Si la cola se llena, **descarta el dato nuevo** por defecto.
4. `memory_limiter` rechaza datos antes de que el proceso muera por OOM; los rechazos se propagan como error y el emisor reintenta.

### 11.2 Límites y orden de pérdida

| Límite | Valor de partida | Nota |
|--------|------------------|------|
| `sending_queue.queue_size` | ≈1 000–5 000 batches | Crecimiento lineal con RAM |
| Cola persistente en disco | ≈1–10 GB por host | Dimensionar con el volumen diario |
| `decision_wait` | 10–30 s | Más espera, más RAM |
| `memory_limiter` | 80% de RAM del proceso | Deja margen para el GC |
| Reintentos | Backoff exponencial hasta ≈5 min | Sin límite de tiempo para no perder datos |

**Orden de pérdida diseñado** (no el que ocurre por azar): primero telemetría de `dev` y `debug`, después trazas muestreadas de bajo valor, después logs no críticos, y **al final métricas y logs de `prod` con error**. Se implementa con prioridad por pipeline, no con una sola cola.

**Qué muestra:** los estados del collector bajo presión y las transiciones entre ellos.

```mermaid
stateDiagram-v2
    [*] --> Normal
    Normal --> Alerta : cola supera 70%
    Alerta --> Descarte : cola supera 90%
    Descarte --> Alerta : cola baja de 60%
    Alerta --> Normal : cola baja de 40%
    Descarte --> Bloqueo : WAL lleno
    Bloqueo --> Descarte : backend responde
    Bloqueo --> [*] : reinicio con pérdida
```

**Qué implica:** hay histéresis entre estados; sin ella, el colector oscila y martilla al backend que intenta recuperarse. El estado `Bloqueo` es el único con pérdida garantizada, y es visible: debe disparar una alerta, no solo un log.

### 11.3 Qué se pierde primero, en la práctica

- **Si cae el agent:** se pierde lo que el SDK no pudo encolar, típicamente segundos. El SDK no avisa.
- **Si cae el gateway:** el agent aguanta minutos u horas según el disco. Al llenarse, se pierde lo más nuevo.
- **Si cae el backend:** el gateway aguanta; al llenarse, se pierde según la prioridad configurada.
- **Si se llena el disco del host:** se pierde todo lo que estaba en cola, incluido lo persistente.

**Nunca** se debe configurar el collector para bloquear la aplicación. Un backend caído no puede convertirse en una caída de servicio.

---

## Referencias

- `README.md` — decisiones canónicas D1–D13 y glosario.
- `01-comparativa-plataformas.md` — perfiles A (LGTM) y B (SigNoz), mínimos de recursos y árbol de decisión.
- `03-flujos-de-uso.md` — cómo se opera esta topología día a día.
- `04-integracion-lenguajes.md` — configuración del SDK por lenguaje.
- `05-dimensionamiento-y-operacion.md` — sizing, retención y backups sobre esta topología.
- `06-roadmap-y-riesgos.md` — orden de implementación y trampas conocidas.

**Sobre las cifras:** los precios de egress son órdenes de magnitud con supuestos declarados en la sección 7.4. Los mínimos de SigNoz provienen de su documentación oficial. El resto de valores de recursos son estimaciones marcadas con `≈`; ningún número de este documento es un benchmark.
