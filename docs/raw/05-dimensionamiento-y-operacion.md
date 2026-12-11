# 05 — Dimensionamiento y Operación

Cómo pasar de "no sé cuánto cuesta observar" a "sé cuántos vCPU comprar, cuánto disco retener y cuándo escalar", sin benchmarks inventados: solo órdenes de magnitud con el supuesto declarado al lado.

**Conclusión al inicio:**

1. **El volumen lo decide el log, no la traza.** En una plataforma típica de este blueprint, los logs son ≈60–70 % del ingest. Las trazas brutas son enormes, pero el tail sampling (D10) las reduce a una fracción. Optimizar trazas sin tocar logs es optimizar el 20 % del problema.
2. **Tres escenarios cubren todo el rango 5–60 servicios.** Pequeño (≤16 GB/día), medio (16–65 GB/día) y grande (65–200 GB/día). Por encima de 200 GB/día ya no es "un servidor más grande": es otra arquitectura (§10).
3. **La observabilidad es un sistema que también se cae.** Si no te monitoreas a ti mismo y no tienes un *dead man's switch* externo, el día que el backend muere te enteras por un cliente.

**Límites de este documento:** las cifras de recursos son órdenes de magnitud derivados de fórmulas explícitas, no mediciones. Los tamaños de span y línea de log son supuestos de trabajo; cámbialos por los tuyos en cuanto tengas una semana de datos reales. Los precios de AWS son referencias de orden relativo y cambian: verifícalos en la calculadora antes de comprar.

---

## 1. Cómo estimar tu volumen antes de instalar nada

No instales para descubrir el tamaño. Mide lo que ya tienes: access logs del ALB o Nginx, `rate(http_requests_total[...])` si ya existe Prometheus, o simplemente un `wc -l` sobre un día de logs de aplicación. Con tres números —peticiones por segundo, spans por petición y líneas de log por petición— el resto es aritmética.

### 1.1 Las fórmulas

```text
spans_por_segundo   = RPS × spans_por_peticion
bytes_spans_dia     = spans_por_segundo × 86 400 × tamaño_span
tamaño_span         ≈ 1–2 KB        (1.5 KB como valor de trabajo)

lineas_por_segundo  = RPS × lineas_por_peticion
bytes_logs_dia      = lineas_por_segundo × 86 400 × tamaño_linea
tamaño_linea        ≈ 500 B–2 KB    (0.8 KB como valor de trabajo, JSON estructurado)

series_activas      = Σ (series por servicio) + Σ (series por exporter)
RAM_prometheus      ≈ series_activas × 2–3 KB
bytes_metricas_dia  ≈ series_activas × (86 400 / scrape_interval) × ≈2 B

ingest_dia          = bytes_spans_almacenados + bytes_logs_filtrados + bytes_metricas
disco_necesario     = Σ (ingest_dia × dias_retencion) / ratio_compresion
ratio_compresion    ≈ 3–5:1         (bloques comprimidos de Loki/Tempo)
```

Tres advertencias que ahorran meses de sufrimiento:

- **Spans brutos ≠ spans almacenados.** Con tail sampling al 10–20 % (D10), lo que generas y lo que guardas difieren en un factor de 5–10. Dimensiona el **gateway** con lo bruto y el **almacenamiento** con lo muestreado.
- **Líneas de log ≠ líneas almacenadas.** El gateway descarta `debug` y `health` antes de escribir. Un 30–50 % de reducción es normal y es la palanca de costo más grande que tienes.
- **Las métricas son baratas de almacenar y caras de consultar.** 50 000 series ocupan menos de 1 GB/día en disco; el problema nunca es el disco, es la cardinalidad (D9).

### 1.2 Ejemplo numérico completo

Plataforma de **12 servicios**, 150 peticiones/s agregadas, 6 spans por petición, 5 líneas de log por petición.

| Paso | Cálculo | Resultado |
|------|---------|-----------|
| Spans generados | 150 × 6 | 900 spans/s |
| Spans brutos/día | 900 × 86 400 × 1.5 KB | ≈117 GB/día |
| Spans almacenados | 117 GB × 15 % (tail sampling) | ≈17,5 GB/día |
| Líneas de log | 150 × 5 | 750 líneas/s |
| Logs brutos/día | 750 × 86 400 × 0.8 KB | ≈52 GB/día |
| Logs tras filtrado | 52 GB × 60 % | ≈31 GB/día |
| Series activas | 12 servicios × ≈3 000 + exporters | ≈40 000 series |
| RAM de métricas | 40 000 × 2,5 KB | ≈100 MB (más overhead del proceso) |
| Disco de métricas | 40 000 × 5 760 muestras × 2 B | ≈0,5 GB/día |
| **Ingest total** | 17,5 + 31 + 0,5 | **≈49 GB/día** |
| Disco comprimido (14 d logs, 7 d trazas, 30 d métricas) | (31×14 + 17,5×7)/4 + 0,5×30 | **≈150–170 GB** |

Conclusión del ejemplo: **≈50 GB/día de ingest caben en una VM de 8 vCPU / 16–32 GB con 500 GB de disco y S3 para bloques.** No necesitas HA. Necesitas que el gateway filtre bien.

### 1.3 Tabla de conversión

Supuestos fijos de la tabla: 6 spans/petición, 1,5 KB/span, tail sampling 15 %, 5 líneas de log/petición, 0,8 KB/línea, descarte de 40 % de logs en el gateway. Métricas aparte: ≈0,6 GB/día por cada 50 000 series.

| RPS | Spans/s | Trazas GB/día | Líneas/s | Logs GB/día | **Ingest ≈GB/día** | Escenario |
|----:|--------:|--------------:|---------:|------------:|-------------------:|-----------|
| 10 | 60 | 1,2 | 50 | 2,1 | **≈3** | Pequeño |
| 50 | 300 | 5,8 | 250 | 10,4 | **≈16** | Pequeño / borde medio |
| 150 | 900 | 17,5 | 750 | 31,1 | **≈49** | Medio |
| 200 | 1 200 | 23,3 | 1 000 | 41,5 | **≈65** | Medio / borde grande |
| 500 | 3 000 | 58,3 | 2 500 | 103,7 | **≈162** | Grande |
| 1 000 | 6 000 | 116,6 | 5 000 | 207,4 | **≈324** | Fuera de un solo nodo |

**Léela así:** duplicar RPS duplica el ingest, pero cambiar de 5 a 20 líneas de log por petición lo multiplica por cuatro sin tocar el tráfico. Antes de comprar hardware, mide cuántas líneas por petición escribes de verdad.

```mermaid
flowchart LR
    R["RPS medido<br/>en ALB o Nginx"] --> S["× spans por petición"]
    S --> B["× ≈1.5 KB por span"]
    B --> RAW["Spans brutos/día"]
    RAW --> TS["Tail sampling<br/>10–20 %"]
    TS --> ST["Spans almacenados/día"]
    L["Líneas de log/s<br/>medidas en app"] --> LB["× ≈0.8 KB por línea"]
    LB --> FIL["Descarte debug/health<br/>≈40 %"]
    FIL --> LST["Logs almacenados/día"]
    M["Series activas<br/>estimadas"] --> MR["× ≈2.5 KB de RAM"]
    ST --> TOT["Ingest diario total"]
    LST --> TOT
    TOT --> DISK["Disco =<br/>ingest × retención ÷ 4"]
```

**Qué muestra:** el cálculo completo desde tres medidas que ya tienes hasta un número de disco, con los dos filtros que separan "lo generado" de "lo pagado".
**Qué implica:** puedes dimensionar sin instalar nada y sin adivinar; cada supuesto es ajustable y visible.

---

## 2. Tres escenarios de despliegue

El escenario se elige por ingest diario y número de servicios, no por "importancia". Un sistema crítico con 10 servicios sigue siendo pequeño en recursos; lo que cambia es la redundancia, no el tamaño.

| | **Pequeño** | **Medio** | **Grande** |
|---|---|---|---|
| Servicios | 5–10 | 10–30 | 30–60 |
| Ingest | ≤16 GB/día | 16–65 GB/día | 65–200 GB/día |
| vCPU | 4 | 8 | 16 |
| RAM | 8 GB | 16–32 GB | 64 GB |
| Disco | 100 GB SSD + S3 | 500 GB gp3 + S3 | 2 TB gp3 (IOPS provistos) + S3 |
| Instancia AWS | `t4g.xlarge` (4/16) | `c6i.2xlarge` (8/16) o `m7g.2xlarge` (8/32) | `m6i.4xlarge` (16/64) + nodo de almacenamiento |
| Perfil que encaja | B (SigNoz); A si el hardware aprieta | B con S3; A si hay práctica de SRE | B con separación de planos, o A con VictoriaMetrics |
| Nodos | 1 | 1 (2 si quieres collector aparte) | 2–3 (backend + storage + collector) |
| HA | No | No (aceptable) | Sí, en collectors y storage |

Regla de dimensionamiento de disco: parte de la ventana de retención calculada en §3 y **duplícala**. La mitad del disco es para merges, WAL, caché de bloques y el pico que no previste; llenar un disco de ClickHouse al 90 % no es "uso eficiente", es un incidente esperando fecha.

### 2.1 Pequeño — 5–10 servicios, ≤16 GB/día

Punto de partida realista para este blueprint. Una sola VM, Docker Compose, backend y servicios en hosts distintos (no compartas la VM de 8 GB con la aplicación: eso ya está descartado en `01`).

- **Perfil B:** cumple el mínimo oficial de SigNoz en Docker standalone (**4 GB de RAM asignados a Docker**), y 8 GB es la zona cómoda. ClickHouse exige SSD con IOPS decentes, no disco de red lento.
- **Perfil A:** entra en 4 vCPU / 8 GB con Prometheus + Loki + Tempo + Grafana. Elige A si no tienes 8 GB libres o si quieres profiling con Pyroscope.
- **Acepta el riesgo:** un solo nodo significa que un `apt upgrade` malo te deja sin observabilidad. Mitígnalo con reinicio programado y un *dead man's switch* externo (§7).

### 2.2 Medio — 10–30 servicios, 16–65 GB/día

Aquí empieza a doler el disco, no la CPU. Los cambios respecto al pequeño:

- **Bloques a S3.** Loki y Tempo escriben bloques comprimidos a S3; el nodo solo mantiene índice y caché. Esto corta el disco local a la mitad o menos (§4).
- **Collector gateway separado** del backend, aunque sea en otra VM pequeña. El tail sampling consume RAM proporcional al tráfico y no debe competir con ClickHouse.
- **Evita `t3` sostenido.** Los créditos de burst se agotan con ingest constante y la latencia de consulta se desploma sin aviso. Usa `c6i` o `m7g`.
- **Disco:** gp3 con 3 000 IOPS base; si ClickHouse hace merges pesados, súbelas a 6 000–12 000 antes de que los merges se atrasen.

### 2.3 Grande — 30–60 servicios, 65–200 GB/día

Ya no es "una VM más grande", es **separar planos**:

- **Plano de ingest:** 1–2 nodos con el gateway, escalables horizontalmente porque son stateless.
- **Plano de almacenamiento:** ClickHouse (B) o Loki + Prometheus (A) en su propio nodo con discos NVMe o gp3 de IOPS provistos.
- **Plano de consulta/UI:** puede vivir con el de almacenamiento hasta que las consultas de 30 días empiecen a competir con la ingesta.

Referencia oficial de SigNoz para alta disponibilidad: Collectors **3 × (4 CPU / 16 GiB)**, ClickHouse **2 shards × (16 CPU / 32 GiB)**, SigNoz Core **4 CPU / 8 GiB**, PostgreSQL **2 CPU / 8 GiB**, ZooKeeper **3 × (2 CPU / 8 GiB)**. Suma ≈**56 vCPU / 152 GiB** y diez pods. Esa cifra existe: es el techo de esta sección, no su punto de partida.

```mermaid
flowchart TD
    Q["¿Cuántos servicios<br/>instrumentas?"] --> Q2["¿Ingest estimado<br/>GB/día?"]
    Q2 -->|"≤ 16"| P["Pequeño<br/>4 vCPU / 8 GB / 100 GB<br/>1 nodo, sin HA"]
    Q2 -->|"16–65"| M["Medio<br/>8 vCPU / 16–32 GB / 500 GB<br/>gateway aparte + S3"]
    Q2 -->|"> 65"| G{"¿Puedes separar<br/>almacenamiento?"}
    G -->|"Sí"| GR["Grande<br/>16 vCPU / 64 GB / 2 TB<br/>2–3 nodos"]
    G -->|"No"| GF["Rediseña: no metas<br/>200 GB/día en un nodo"]
    P -->|"crece el log"| M
    M -->|"crece el log"| GR
```

**Qué muestra:** la decisión depende del ingest, no del número de servicios; el número de servicios solo valida si la instrumentación está completa.
**Qué implica:** el salto de pequeño a medio lo dispara el disco, y el de medio a grande lo dispara la imposibilidad de separar planos en una sola máquina.

---

## 3. Retención y su costo

La retención se decide por **pregunta de negocio**, no por defecto del producto. Si nadie consulta logs de hace 20 días, guardarlos 30 es pagar por tranquilidad que no usas.

| Señal | Retención recomendada | Dónde vive | Impacto en disco | Justificación |
|-------|----------------------|-----------|------------------|---------------|
| **Métricas** | 30 días (15–90) | SSD local, TSDB de Prometheus o ClickHouse | Medio: ≈0,5–1 GB/día por 50 k series | Tendencias y planificación de capacidad; 30 días cubre un ciclo mensual completo. Baratas por serie, caras por cardinalidad |
| **Logs** | 7–14 días caliente | Disco local + bloques a S3/MinIO | **Alto: el mayor consumidor** | El 90 % de las consultas caen en las últimas 48 h. 14 días cubren dos fines de semana y un incidente que se descubre tarde |
| **Trazas** | 7 días | S3/MinIO (Tempo) o ClickHouse | Bajo en local | Solo se guardan las interesantes (D10). Sirven para depurar, no para tendencia histórica |
| **Perfiles** | 7 días | Disco local (Pyroscope) | Medio | Se comparan contra una línea base reciente; un flamegraph de hace un mes rara vez responde la pregunta de hoy |
| **Configuración, dashboards, reglas** | Indefinido | Git | Ninguno | Es código, no telemetría (§9) |

### 3.1 Por qué esos números y no otros

- **Logs 7–14 días:** es la señal con peor ratio valor/byte. Un log de hace 15 días pesa lo mismo que uno de ayer y se consulta cien veces menos. Si necesitas más por auditoría o compliance, eso no es observabilidad: es archivo, y va a otro bucket con otra política de ciclo de vida y otro presupuesto.
- **Métricas 30 días:** el costo marginal por serie es bajo y el valor de la tendencia es alto. Comparar el p95 de este mes con el anterior es cómo detectas una regresión lenta que ninguna alerta disparó.
- **Trazas 7 días:** con tail sampling conservas el 100 % de los errores y del p95. Ese subconjunto es pequeño y se consulta en caliente solo durante el triage. Pasada la semana, la traza ya no aporta.
- **Perfiles 7 días:** el profiling responde "por qué este endpoint está lento *ahora*". La comparación útil es contra la versión anterior del despliegue, no contra el trimestre pasado.

### 3.2 Reparto real del almacenamiento

Escenario medio del §1.2: 14 días de logs, 7 de trazas, 30 de métricas, 7 de perfiles, compresión 4:1.

```mermaid
pie showData
    title Disco ocupado por señal — escenario medio
    "Logs (14 d)" : 65
    "Trazas (7 d)" : 18
    "Métricas (30 d)" : 8
    "Perfiles (7 d)" : 9
```

**Qué muestra:** los logs ocupan casi dos tercios del disco aunque su retención es la mitad que la de métricas.
**Qué implica:** cualquier discusión de "necesitamos más disco" es en realidad una discusión sobre retención de logs o sobre cuánto `debug` estás escribiendo.

---

## 4. Dónde guardar cada señal

Regla de oro: **lo que se consulta en caliente vive en disco local; lo que se consulta ocasionalmente vive en objeto.** El disco local es caro, rápido y finito. El object storage es barato, lento y elástico.

| Señal | Disco local | Objeto (S3 / MinIO) | Motivo |
|-------|:-----------:|:-------------------:|--------|
| Métricas | **Sí, únicamente** | No en este alcance | Prometheus/ClickHouse necesitan acceso aleatorio de baja latencia; no hay lectura parcial eficiente sobre objeto |
| Logs | Índice + caché | **Sí, bloques** | Loki escribe chunks comprimidos; el índice es pequeño y el cuerpo es inmenso |
| Trazas | Caché de bloques | **Sí, preferente** | Tempo está diseñado para leer bloques de objeto; en local solo mantiene el WAL |
| Perfiles | **Sí** | No | Volumen pequeño y consulta interactiva; el objeto añadiría latencia sin ahorro relevante |
| Configuración | Git | — | Versionado, revisable, restaurable (§9) |

### 4.1 Costo relativo

Índice relativo sobre precio de lista de AWS (verifica antes de comprar; varía por región y por fecha). No son cifras contractuales.

| Medio | Costo relativo | Latencia de primera lectura | Cuándo usarlo |
|-------|:--------------:|:---------------------------:|---------------|
| EBS gp3 | 1,0 | < 1 ms | Índice, TSDB, caché caliente |
| S3 Standard | ≈0,3 | 20–100 ms | Bloques de logs y trazas en ventana de consulta |
| S3 Infrequent Access | ≈0,15 | 20–100 ms (+ penalización de recuperación) | Bloques de 8–30 días |
| S3 Glacier Instant Retrieval | ≈0,05 | < 100 ms | Archivo con consulta excepcional |
| MinIO on-premise | Coste del disco físico | ≈1–5 ms en LAN | Cuando ya tienes servidor y quieres evitar egreso |

La diferencia de latencia se nota en la primera consulta a un rango antiguo. Los backends la esconden con caché de bloques: Tempo y Loki mantienen en disco local los bloques que ya se leyeron. La segunda consulta al mismo rango es rápida; la primera paga el precio del objeto.

### 4.2 Ciclo de vida del dato

```mermaid
flowchart LR
    A["App emite<br/>OTLP"] --> AG["Collector agent<br/>en el host"]
    AG --> GW{"Gateway<br/>¿pasa el filtro?"}
    GW -->|"No"| DROP["Descartado<br/>debug / health / ruido"]
    GW -->|"Sí"| MEM["Buffer en memoria<br/>y en disco si hay backpressure"]
    MEM --> HOT["Almacenamiento caliente<br/>SSD local"]
    HOT -->|"flush de bloques"| OBJ["Object storage<br/>S3 / MinIO"]
    OBJ -->|"consulta histórica"| CACHE["Caché local<br/>de bloques"]
    HOT -->|"TTL cumplido"| DEL["Eliminación<br/>automática"]
    OBJ -->|"política de ciclo de vida"| DEL
```

**Qué muestra:** todo dato pasa por el gateway antes de tocar disco, y la eliminación es una propiedad del ciclo de vida, no una tarea manual.
**Qué implica:** si el gateway deja de filtrar, pagas almacenamiento por ruido; si el TTL no está configurado explícitamente, el disco se llena solo.

---

## 5. Cuándo escalar

Escalar por sensación llega tarde. Estos son los hitos medibles; cuando uno se cruza de forma sostenida (no un pico de cinco minutos), se ejecuta la acción asociada.

| Hito | Umbral | Qué significa | Acción |
|------|--------|---------------|--------|
| Series activas en Prometheus | **> 1 M** | La TSDB empieza a consumir RAM y a alargar consultas | Migrar a VictoriaMetrics o remote write a ClickHouse/Mimir |
| Logs | **> 50 GB/día** | El disco local ya no es suficiente para 14 días | Bloques a S3/MinIO, escalar ingesters, subir retención caliente solo a 7 días |
| Latencia de consulta | **p95 > 5 s** | El backend compite consigo mismo o le faltan índices | Revisar cardinalidad, particiones, réplicas de lectura; separar plano de consulta |
| Disco | **> 70 %** | Menos del 30 % de margen para merges, WAL y picos | Bajar retención, mover bloques a objeto, ampliar volumen |
| Cola del collector | **> 80 % de capacidad** sostenido | El backend no absorbe el ritmo de entrada | Escalar gateway, aplicar backpressure en agents, revisar tail sampling |
| Un solo nodo con backend crítico | — | Cualquier reinicio es una caída total | Pasar a dos nodos: collectors en HA primero, storage después |

```mermaid
timeline
    title Hitos de escalado en orden de aparición
    section Disco
        70 % ocupado : bajar retención o mover a S3
        85 % ocupado : incidente inminente, runbook §8.1
    section Ingest
        50 GB/día de logs : object storage obligatorio
        cola del gateway al 80 % : más collectors
    section Cardinalidad
        1 M de series : VictoriaMetrics o remote write
    section Consulta
        p95 mayor a 5 s : separar plano de consulta
    section Topología
        segundo nodo : HA de collectors antes que de storage
```

**Qué muestra:** el orden real en que los límites aparecen en la práctica: disco primero, ingesta después, cardinalidad y consulta al final.
**Qué implica:** el primer gasto de escalado casi nunca es CPU; es almacenamiento y disciplinas de filtrado.

---

## 6. Auto-monitoreo del stack de observabilidad

Si el pipeline se degrada en silencio, pierdes datos sin saberlo y lo descubres cuando necesitas un log que ya no existe. Estas son las métricas que debes vigilar de ti mismo.

| Componente | Métrica | Umbral de alerta | Acción |
|------------|---------|------------------|--------|
| Collector (gateway) | `otelcol_exporter_queue_size` / `otelcol_exporter_queue_capacity` | > 0,8 durante 5 min | Escalar gateway o reducir tasa en agents |
| Collector | `otelcol_processor_dropped_spans` (memory_limiter) | > 0 en 5 min | Subir límite de memoria o bajar concurrencia; el `memory_limiter` está protegiendo el proceso a costa de datos |
| Collector | `otelcol_exporter_send_failed_spans` | tasa > 0 durante 10 min | Revisar conectividad y salud del backend |
| Prometheus | `prometheus_tsdb_head_series` | > 1 000 000 | Revisar labels de alta cardinalidad (D9); migrar a VictoriaMetrics |
| Prometheus | `prometheus_tsdb_head_chunks_storage_size` | crecimiento > 20 %/hora | Posible explosión de series por un despliegue nuevo |
| Prometheus | `prometheus_rule_evaluation_failures_total` | > 0 | Regla rota o consulta demasiado costosa; el alerting se vuelve ciego |
| Prometheus | `prometheus_tsdb_compactions_failed_total` | > 0 | Disco lleno o corrupción; revisar espacio y logs del proceso |
| Loki | `loki_distributor_ingester_append_failures_total` | tasa > 0 | Ingester saturado o caído: se están perdiendo logs |
| Loki | `loki_ingester_memory_streams` | > 80 % del límite configurado | Demasiados labels en streams; reducir cardinalidad de logs |
| ClickHouse | `system.merges` con `elapsed` creciente y `system.parts` en aumento | partes > 300 por tabla | Merges atrasados: más IOPS o menos ingest por nodo |
| ClickHouse | `system.replication_queue` (si hay réplica) | longitud > 0 sostenida | Réplica atascada; revisar ZooKeeper y disco |
| Host | `node_filesystem_avail_bytes` | < 30 % libre | Runbook §8.1 |
| Host | CPU steal / iowait | iowait > 20 % | Disco insuficiente: es el cuello real de ClickHouse y Loki |

**El vigilante necesita vigilante.** Ninguna alerta de este stack sirve si el propio Alertmanager está caído. Solución mínima: una alerta `Watchdog` que dispara siempre, enviada a un servicio externo (healthchecks.io, Uptime Kuma en otro host, o un cron en una máquina distinta). Si el *heartbeat* deja de llegar, te enteras de que tu observabilidad murió, no de que el mundo está sano.

---

## 7. Alertas de la propia observabilidad

Seis a ocho alertas cubren el 90 % de las formas en que este stack falla. Todas versionadas en Git y disparadas por Alertmanager (D11). Las expresiones son conceptuales: el nombre exacto de la métrica depende del perfil A/B y de la versión.

| # | Alerta | Expresión conceptual | Severidad |
|---|--------|----------------------|-----------|
| 1 | Disco se llenará en 4 h | `predict_linear(node_filesystem_avail_bytes[6h], 4*3600) < 0` | crítica |
| 2 | Cola del gateway saturada | `otelcol_exporter_queue_size / otelcol_exporter_queue_capacity > 0.8` por 5 min | alta |
| 3 | Spans descartados | `rate(otelcol_processor_dropped_spans[5m]) > 0` | alta |
| 4 | Explosión de series | `prometheus_tsdb_head_series > 1e6` o incremento > 10 %/h | alta |
| 5 | Ingester de Loki fallando | `rate(loki_distributor_ingester_append_failures_total[5m]) > 0` | crítica |
| 6 | Merges de ClickHouse atrasados | `max(ClickHouseMergesElapsed) > 600` o `parts > 300` | media |
| 7 | Backend de observabilidad caído | `up{job=~"prometheus|loki|tempo|clickhouse"} == 0` por 5 min | crítica |
| 8 | Latencia de consulta alta | sonda sintética contra la API de query, p95 > 5 s en 15 min | media |

La alerta 1 es la más valiosa de la lista: predice en lugar de reaccionar. Un disco al 60 % que crece 5 %/hora es más urgente que uno al 90 % que lleva un mes estable. Acompáñala con una variante estática (`avail_bytes / size_bytes < 0.15`) para los crecimientos por escalón, que rompen la linealidad de la predicción.

```mermaid
sequenceDiagram
    participant NE as node_exporter
    participant PR as Prometheus
    participant AM as Alertmanager
    participant OC as On-call
    participant GW as OTel Gateway
    participant CH as ClickHouse
    NE->>PR: avail_bytes baja de 15 %
    PR->>PR: predict_linear anticipa 4 h
    PR->>AM: dispara alerta crítica
    AM->>OC: página con runbook §8.1
    OC->>GW: activa límite de ingesta temporal
    GW->>CH: reduce escritura a lo esencial
    OC->>CH: purga particiones antiguas
    CH-->>PR: disco recuperado, alerta resuelve
```

**Qué muestra:** el camino completo desde una métrica de host hasta una acción que compra tiempo, con el gateway como válvula de emergencia.
**Qué implica:** sin la válvula del gateway, la única salida cuando el disco se llena es perder datos sin control; con ella, decides tú qué perder.

---

## 8. Runbooks cortos

Cuatro incidentes. Cada uno con síntoma, diagnóstico, acción y prevención. Escritos para ser ejecutados a las 3 a.m. por alguien que no construyó el sistema.

```mermaid
stateDiagram-v2
    [*] --> Detectado
    Detectado --> Diagnosticando: alerta o reporte
    Diagnosticando --> Mitigando: causa identificada
    Diagnosticando --> Escalado: sin causa en 15 min
    Escalado --> Mitigando: apoyo del dueño
    Mitigando --> Verificando: acción aplicada
    Verificando --> Mitigando: no resuelve
    Verificando --> Cerrado: métricas estables
    Cerrado --> [*]: post-mortem en 48 h
```

**Qué muestra:** el ciclo de vida de un incidente con su criterio de salida y el límite de tiempo antes de escalar.
**Qué implica:** "mitigando" sin "verificando" es cómo se cierran incidentes que vuelven a la semana siguiente.


### 8.1 Disco lleno

- **Síntoma:** alerta de disco; escrituras fallando; ClickHouse en modo solo lectura; Loki rechazando appends; Grafana mostrando huecos.
- **Diagnóstico:** `df -h` en el nodo; tamaño de directorios por señal (`du -sh` sobre data dirs); comparar con el ingest esperado; verificar si un despliegue empezó a emitir logs en `debug` o si un label nuevo multiplicó los streams.
- **Acción:** (1) bajar retención temporalmente en la señal más voluminosa; (2) forzar flush y expiración de bloques ya subidos a S3; (3) purgar las particiones más antiguas de ClickHouse o los chunks más viejos de Loki; (4) si nada alcanza, limitar el ingest en el gateway y aceptar pérdida controlada antes que corrupción.
- **Prevención:** TTL explícito en todas las señales, alerta predictiva a 4 h, y un límite duro de tamaño por señal que el equipo revisa cada trimestre.

### 8.2 Collector caído

- **Síntoma:** hueco total de datos de uno o varios hosts; `up{job="otel-collector"} == 0`; las apps siguen funcionando pero nadie las ve.
- **Diagnóstico:** `docker ps` / `systemctl status`; logs del collector; verificar OOM kill (`dmesg`), configuración inválida tras un cambio, o certificado TLS expirado en el endpoint del gateway.
- **Acción:** reiniciar el proceso; si es OOM, subir `memory_limiter` y revisar si el tail sampling creció; si es configuración, revertir al último commit conocido bueno; confirmar con un span de prueba que el pipeline vuelve a fluir.
- **Prevención:** agents con `restart: always`, configuración validada en CI antes de aplicar, y dos gateways detrás de un endpoint balanceado en escenarios medio y grande.

### 8.3 Backend lento

- **Síntoma:** dashboards que tardan > 5 s, timeouts de query, alertas que llegan tarde, UI que se siente congelada.
- **Diagnóstico:** latencia p95 por tipo de consulta; `iowait` del host; número de series activas; consultas concurrentes en curso; revisar si alguien abrió un rango de 30 días sobre logs de alta cardinalidad.
- **Acción:** matar la consulta ofensora; añadir límite de tiempo de query en Grafana/SigNoz; si es cardinalidad, identificar el label culpable y eliminarlo con una regla en el gateway; si es IOPS, ampliar el volumen antes de tocar la retención.
- **Prevención:** límites de rango temporal por defecto en los dashboards, revisión de cardinalidad en cada onboarding de servicio, y separación del plano de consulta en escenarios grandes.

### 8.4 Pérdida de datos

- **Síntoma:** métricas o trazas con huecos que no corresponden a una caída de la app; `dropped_spans` o `append_failures` en aumento; el equipo descubre que "no hay logs de ese incidente".
- **Diagnóstico:** comparar el conteo de spans emitidos por los agents con los almacenados; revisar colas y errores del gateway; verificar que el tail sampling no esté descartando errores por una política mal escrita (debe conservar el 100 %, D10); revisar si un `memory_limiter` está recortando por falta de RAM.
- **Acción:** corregir la política de muestreo; ampliar memoria del gateway; confirmar la recuperación con un error provocado que debe aparecer en trazas y logs.
- **Prevención:** una alerta que compare el volumen esperado contra el almacenado (detector de huecos), y pruebas periódicas de que un error conocido llega completo al backend.

---

## 9. Backups y recuperación

**La telemetría no se respalda. Se descarta por diseño.** Un log de ayer es una caché con TTL, no un registro contable. Respaldar terabytes de telemetría es pagar dos veces por el mismo dato: una para guardarlo y otra para restaurarlo cuando ya no sirve. Lo que sí se respalda es **lo que no puedes reconstruir**: la configuración y el conocimiento operativo.

| Se respalda | Dónde | Frecuencia | RPO | RTO |
|-------------|-------|-----------|-----|-----|
| Collector config (agents y gateway) | Git | cada cambio | último commit | minutos |
| Reglas de Prometheus / Alertmanager | Git | cada cambio | último commit | minutos |
| Dashboards (JSON provisionado) | Git | cada cambio | último commit | minutos |
| Dashboards y alertas creados en UI de SigNoz | Export periódico a Git + dump | diario | 24 h | 1–2 h |
| Metadatos de SigNoz (PostgreSQL: usuarios, org, alertas) | `pg_dump` a S3 | diario | 24 h | 1–2 h |
| Esquema de ClickHouse | Dump DDL a Git | cada cambio | último commit | minutos |
| `.env` y secretos | Gestor de secretos, no Git | rotación definida | — | — |

**No se respalda:** series temporales de Prometheus, chunks de Loki, bloques de Tempo, partes de ClickHouse, perfiles de Pyroscope.

Restaurar es levantar la infraestructura con IaC, aplicar la configuración desde Git y dejar que la telemetría vuelva a fluir. La historia anterior se perdió y eso es aceptable: está declarado en el diseño.

```mermaid
flowchart TD
    S["Configuración<br/>y dashboards"] --> G["Commit en Git"]
    G --> CI["Pipeline valida<br/>YAML y JSON"]
    CI --> ART["Artefacto versionado<br/>por release"]
    UI["Cambios hechos<br/>en UI"] --> EXP["Export diario"]
    EXP --> G
    PG["PostgreSQL<br/>de SigNoz"] --> DUMP["pg_dump diario"]
    DUMP --> S3["Bucket de backups<br/>con ciclo de vida"]
    INC["Incidente"] --> REST["Restaurar artefacto<br/>+ dump"]
    ART --> REST
    S3 --> REST
    REST --> VER["Verificar con span<br/>de prueba"]
    TEL["Telemetría histórica"] --> X["No se respalda<br/>se descarta por TTL"]
```

**Qué muestra:** dos caminos separados —lo reconstruible va a Git, lo generado por la herramienta va a un dump— y la telemetría fuera del alcance.
**Qué implica:** el plan de recuperación entero se puede ejecutar en horas porque no incluye restaurar terabytes.

---

## 10. Crecimiento a 12 y 24 meses

Supuestos de crecimiento, declarados y ajustables: los servicios crecen de 12 a 24 (año 1) y a 40 (año 2); el tráfico se duplica cada año; las líneas de log por petición se mantienen (si suben, el ingest crece más rápido que el tráfico).

| Horizonte | Servicios | RPS | Ingest logs | Arquitectura | Cambio principal |
|-----------|:---------:|:---:|:-----------:|--------------|------------------|
| Hoy | 12 | 150 | ≈31 GB/día | 1 nodo, 8 vCPU / 16–32 GB, S3 | Línea base |
| +12 meses | 24 | 300 | ≈62 GB/día | 2 nodos: gateway + almacenamiento; S3 obligatorio | Separar ingest de storage; HA de collectors |
| +24 meses | 40 | 600 | ≈124 GB/día | 3 nodos; ClickHouse con réplica o VictoriaMetrics; multi-AZ | HA de storage; planificar capacidad trimestral como rutina |

Lo que **no** cambia: el estándar OTel, OTLP como protocolo y el gateway como punto de control. Eso es precisamente lo que hace que el crecimiento sea un cambio de infraestructura y no una reescritura (D1, D2, D3).

```mermaid
gantt
    title Crecimiento de la plataforma de observabilidad
    dateFormat YYYY-MM
    axisFormat %Y-%m
    section Línea base
    Nodo único con S3 :done, b1, 2026-01, 6M
    Tail sampling y filtros afinados :active, b2, 2026-01, 4M
    section Año 1
    Gateway separado del backend :a1, 2026-07, 3M
    Segundo nodo de almacenamiento :a2, 2026-09, 3M
    Revisión trimestral de capacidad :a3, 2026-10, 6M
    section Año 2
    Réplica de ClickHouse o VictoriaMetrics :c1, 2027-04, 4M
    Multi-AZ y HA de storage :c2, 2027-08, 4M
    Revisión de costos por señal :c3, 2027-10, 4M
```

**Qué muestra:** el crecimiento se planifica por fases con disparadores medibles, no por pánico cuando algo se rompe.
**Qué implica:** cada fase es reversible y ninguna exige tocar el código de las aplicaciones; el riesgo está en el almacenamiento, no en el estándar.

---

## Capacidad contratada vs capacidad usada

Tabla para llenar cada trimestre. Si una fila supera el 80 % de uso sostenido, se abre la acción correspondiente del §5. Si lleva dos trimestres por debajo del 40 %, estás pagando de más y conviene bajar el contrato o la retención.

| Recurso | Contratado | Uso pico | % uso | Acción si > 80 % | Trimestre | Dueño |
|---------|:----------:|:--------:|:-----:|------------------|-----------|-------|
| vCPU del backend | | | | Escalar vertical u horizontal | | |
| RAM del backend | | | | Revisar cardinalidad antes de ampliar | | |
| Disco de métricas | | | | Revisar series y retención | | |
| Disco de logs | | | | Bajar retención caliente o mover a S3 | | |
| Disco de trazas | | | | Revisar política de tail sampling | | |
| Series activas | | | | Migrar a VictoriaMetrics (§5) | | |
| Ingest de logs (GB/día) | | | | Filtrar en gateway antes de ampliar | | |
| Costo mensual de object storage | | | | Política de ciclo de vida | | |
| Costo total de observabilidad | | | | Revisión de costos (D12) | | |

**Cómo usarla:** una fila por recurso, una columna por trimestre. La conversación no es "¿nos alcanza?", es "esta fila está al 85 % y su acción es esta". Eso convierte el dimensionamiento en una decisión con fecha, no en una emergencia.
