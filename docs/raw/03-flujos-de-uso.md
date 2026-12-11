# 03 — Flujos de Uso Operativos

Los once procedimientos que el equipo repetirá. Cada uno con disparador, pasos, herramienta concreta por perfil, consulta de ejemplo, tiempo objetivo y señal de éxito.

**Conclusión al inicio:** la mayoría de los flujos se resuelven con las mismas tres consultas — tasa de error, percentil de latencia y `trace_id` — y todos dependen de dos reglas de disciplina: `trace_id` en cada log (D6) y resource attributes correctos (D7). La herramienta cambia entre perfiles A y B; el procedimiento no. Si el procedimiento cambia al cambiar de backend, el diseño está mal.

---

## 0. Cómo leer este documento

| Convención | Significado |
|------------|-------------|
| **A · LGTM** | Grafana + Prometheus + Loki + Tempo + Alertmanager (doc 01) |
| **B · SigNoz** | SigNoz sobre ClickHouse, con alertas nativas |
| **Tiempo esperado** | Objetivo operativo, no medición. Marcado con `≈` |
| **Consulta** | Ejemplo ejecutable en la herramienta del perfil; los nombres exactos varían por versión |

Tres advertencias que aplican a todas las consultas de este documento:

1. **Nombres de métricas.** Se usan los nombres Prometheus clásicos derivados de las convenciones semánticas de OTel (`http_server_request_duration_seconds`). El `prometheus` exporter del Collector puede traducir puntos a guiones bajos o conservarlos según su `translation_strategy` y su versión. Verifica una vez con `{__name__=~".*http.*duration.*"}` y fija el nombre en los dashboards.
2. **Nombres de tabla en SigNoz.** Su esquema en ClickHouse cambia entre versiones. Los SQL de este documento usan nombres habituales (`signoz_traces.signoz_index_v2`, `signoz_logs.distributed_logs_v2`) y deben confirmarse con `SHOW TABLES` en la instancia concreta. No los tomes como contrato.
3. **Cardinalidad.** Ninguna consulta de este documento agrupa por `path` sin normalizar, `user_id` ni `request_id` (D9). Si tu consulta de triage necesita eso, el problema es el modelo de datos, no la consulta.

El método de análisis es fijo: **RED** para servicios, **USE** para infraestructura (D8). Los flujos de abajo lo asumen y no lo repiten.

---

## 3.1 Onboarding de un servicio nuevo — de cero a dashboard

**Disparador:** se despliega un servicio nuevo, o se instrumenta por primera vez uno existente.

**Pasos:**

1. Fijar la identidad antes de escribir código: `service.name`, `service.namespace`, `deployment.environment` (D7). Un servicio sin estos tres atributos no entra a producción.
2. Instrumentar con el SDK de OTel del lenguaje (detalle en doc 04). Autoinstrumentación para HTTP y cliente de base de datos; spans manuales solo en los tres caminos de negocio que importan.
3. Emitir logs en JSON con `trace_id` en cada línea (D6). Un log sin `trace_id` es texto, no evidencia.
4. Apuntar `OTEL_EXPORTER_OTLP_ENDPOINT` al agent local del host (`:4317` gRPC). La aplicación nunca conoce la dirección del backend (D4).
5. Configurar el agent con `memory_limiter` y `batch`; sin sampling en el agent.
6. Configurar el gateway con tail sampling (D10) y un filtro que descarte atributos de alta cardinalidad antes de almacenar.
7. Registrar el servicio en el backend: en A, entrada en `file_sd` o service discovery de EC2/DNS; en B, es automático en cuanto llegan señales.
8. Crear el dashboard RED mínimo: rate, errors, duration por endpoint normalizado. Añadir USE del host que lo aloja.
9. Definir dos alertas, versionadas en Git (D11): tasa de error > 5 % durante 10 min; p95 por encima del SLO durante 10 min.
10. Verificar las tres señales con las consultas de abajo y recién entonces cerrar el alta.

**Qué muestra:** el alta completa como una sola cadena, desde el código hasta la alerta que despertará a alguien.

```mermaid
sequenceDiagram
    autonumber
    participant APP as Servicio NestJS
    participant AG as Collector agent
    participant GW as Collector gateway
    participant BE as Backend perfiles A o B
    participant DB as Dashboard
    participant AL as Alerta
    APP->>AG: exporta OTLP 4317 métrica log y traza
    AG->>GW: reenvía con resource attributes
    GW->>BE: tail sampling y batching
    BE->>DB: series y trazas consultables
    DB->>DB: importa plantilla RED y USE
    DB->>AL: publica umbral de error 5 por ciento
    AL-->>APP: dispara acción de mitigación
```

**Qué implica:** el paso 9 es el único que se olvida con frecuencia. Un servicio instrumentado sin alerta es un servicio que solo se descubre cuando el usuario se queja.

| Paso | A · LGTM | B · SigNoz |
|------|----------|------------|
| Registro del servicio | `file_sd` o service discovery de EC2/DNS | Automático al llegar señales |
| Dashboard | JSON versionado + provisioning de Grafana | Plantilla automática, se guarda como vista |
| Alerta | Regla YAML de Prometheus + ruta de Alertmanager | Regla nativa; se versiona el payload de la API en Git |
| Verificación de datos | Explore de Grafana contra Prometheus/Loki/Tempo | Explorer unificado |

```promql
# ¿llegaron las métricas del servicio nuevo?
count by (service_name) (http_server_request_duration_seconds_count{service_name="orders-api"})
```

```traceql
# ¿llegaron las trazas del servicio nuevo?
{ resource.service.name = "orders-api" }
```

La UI muestra el total y el desglose por estado. Si además quieres el conteo como métrica, añade `| count()`. Lo que no se negocia es el nombre del recurso: si `service.name` está mal, la traza existe pero es invisible para todas las consultas.

**Tiempo esperado:** A ≈ 2–4 h; B ≈ 30–60 min (coherente con la tabla 10.1 del doc 01).

**Señal de éxito:** las tres señales responden con el `service_name` correcto, el dashboard muestra tráfico real, la alerta está en estado `inactive` y una traza de prueba se ve completa de punta a punta con sus logs enlazados por `trace_id`.

---

## 3.2 Triage de un incidente — el flujo más importante

**Disparador:** una alerta se dispara, o un usuario reporta un fallo.

**Regla de oro:** clasifica antes de investigar. La primera pregunta no es "¿qué se rompió?" sino "¿de qué tipo es el síntoma?". Tres ramas, tres consultas, tres conjuntos de hipótesis.

**Pasos:**

1. **Minuto 0–2:** abrir el dashboard del servicio afectado y leer los tres indicadores RED. No abras logs todavía.
2. **Minuto 2–5:** clasificar en una rama — disponibilidad, latencia o errores. Una sola. Si el síntoma cae en dos, empieza por disponibilidad.
3. **Minuto 5–15:** ejecutar la consulta de la rama y localizar el componente (servicio propio, dependencia, base de datos, host).
4. **Minuto 15–20:** pasar de la señal agregada al caso individual: abrir una traza representativa del problema.
5. **Minuto 20–25:** desde la traza, saltar a los logs por `trace_id` y confirmar la causa.
6. **Minuto 25–30:** decidir mitigación (rollback, reinicio, aumento de capacidad, desvío de tráfico) y comunicar.
7. Si no hay diagnóstico en 30 min, mitiga a ciegas y sigue investigando con el servicio estabilizado. Nunca se investiga con el usuario caído.

**Qué muestra:** el árbol de decisión del triage, con la consulta que define cada rama.

```mermaid
flowchart TD
    I["Alerta o reporte de usuario"] --> Q1{"¿Responde el servicio?"}
    Q1 -->|"No"| AV["Rama disponibilidad"]
    Q1 -->|"Sí"| Q2{"¿p95 dentro del SLO?"}
    Q2 -->|"No"| LA["Rama latencia"]
    Q2 -->|"Sí"| ER["Rama errores"]
    AV --> AVQ["up igual a 0 y probe_success igual a 0"]
    LA --> LAQ["histogram_quantile 0.95 por servicio"]
    ER --> ERQ["ratio 5xx y trazas con status error"]
    AVQ --> H["Hipótesis con evidencia"]
    LAQ --> H
    ERQ --> H
    H --> M["Mitigar y comunicar"]
```

**Qué implica:** la rama de errores es la única que exige llegar a la traza. En disponibilidad y latencia, la métrica agregada suele bastar para decidir la mitigación. Ese ahorro de saltos es lo que hace que 30 minutos sean suficientes.

**Rama disponibilidad** — el servicio no responde o no recibe tráfico:

```promql
# proceso caído o probe externo fallando
up{job=~"orders-api|payments-api"} == 0

probe_success{job="blackbox-http"} == 0

# trampa: el servicio corre pero dejó de recibir tráfico (problema de ruta, no de proceso)
absent_over_time(http_server_request_duration_seconds_count{service_name="orders-api"}[5m])
```

Si `up == 1` pero `absent_over_time` devuelve algo, el problema está antes del servicio: balanceador, DNS o regla de ingress. Baja al flujo 3.8.

**Rama latencia** — responde, pero lento:

```promql
histogram_quantile(0.95,
  sum by (le, service_name) (
    rate(http_server_request_duration_seconds_bucket{service_name="orders-api"}[5m])
  )
)
```

Compara p95 contra p50 antes de concluir. Si p50 está bien y p95 se disparó, es cola: una dependencia lenta o un pool agotado. Si p50 también subió, es saturación general y toca USE del host.

**Rama errores** — responde, pero falla:

```promql
sum by (service_name) (rate(http_server_request_duration_seconds_count{http_response_status_code=~"5.."}[5m]))
/
sum by (service_name) (rate(http_server_request_duration_seconds_count[5m]))
```

```traceql
{ resource.service.name = "orders-api" && status = error }
```

```logql
{service_name="orders-api"} | json | severity_text = "ERROR"
```

**Tiempo esperado:** primer diagnóstico ≈ 5–10 min; mitigación ≈ 15–30 min.

**Señal de éxito:** existe una hipótesis con evidencia de al menos dos señales, y de las tres cuando la rama es errores (métrica que la sugiere, traza que la ejemplifica, log que la confirma), y el servicio vuelve al SLO. Si solo hay una señal, es una corazonada.

---

## 3.3 Diagnóstico de una caída — el servicio no responde

**Disparador:** el proceso murió, el contenedor se reinició o la VM se quedó sin recursos.

**Regla de orden:** la evidencia caduca. El estado del contenedor es lo primero porque descarta la mitad de las hipótesis en 30 segundos y desaparece con el siguiente reinicio. Los logs son lo último porque son el volumen más grande.

**Pasos:**

1. **Estado del contenedor:** `docker inspect` del contenedor afectado. Leer `State.ExitCode`, `State.OOMKilled` y `State.FinishedAt`. Exit code 137 con `OOMKilled: true` es diagnóstico cerrado: no fue un bug, fue memoria.
2. **Métricas del contenedor:** `container_oom_events_total` y `container_memory_working_set_bytes` en la ventana previa. Confirma si el consumo creció linealmente (fuga) o dio un salto (pico de carga).
3. **Métricas del host:** `node_memory_MemAvailable_bytes` y presión de CPU. Distingue "el servicio se comió la máquina" de "otro proceso se comió la máquina".
4. **Última traza:** buscar la traza más reciente anterior al corte. Su ausencia también es evidencia: si no hay ninguna, el servicio dejó de exportar antes de morir, lo que apunta a saturación del propio Collector o del host.
5. **Últimos logs:** el último request procesado y el último error. En ASP.NET, el stack de la excepción no capturada; en Node, el `unhandledRejection`.
6. **Correlacionar** por `trace_id` y por hora exacta del `FinishedAt`. La causa raíz es el primer evento anómalo, no el último.

**Qué muestra:** cómo se encadena la evidencia de una caída, de lo más barato y perecedero a lo más costoso.

```mermaid
sequenceDiagram
    autonumber
    participant OC as On-call
    participant DK as Docker y host
    participant MT as Métricas
    participant TR as Trazas
    participant LG as Logs
    OC->>DK: docker inspect del contenedor
    DK-->>OC: ExitCode y OOMKilled
    OC->>MT: oom events y memoria disponible
    MT-->>OC: caída previa de MemAvailable
    OC->>TR: última traza antes del corte
    TR-->>OC: span sin cierre o sin exportar
    OC->>LG: últimos logs del contenedor
    LG-->>OC: último request y stack final
    OC->>OC: correlaciona por trace_id y hora
```

**Qué implica:** el orden no es estético. Si empiezas por los logs, el reinicio del contenedor ya borró el estado y perdiste la única prueba binaria que tenías.

```promql
# el contenedor fue matado por el kernel por falta de memoria
increase(container_oom_events_total{name="orders-api"}[30m]) > 0

# memoria del host en la ventana previa a la caída
node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes < 0.10

# el contenedor dejó de reportar (reinicio o muerte)
time() - container_last_seen{name="orders-api"} > 60
```

```logql
{service_name="orders-api"} | json | severity_text =~ "ERROR|FATAL"
```

| Paso | A · LGTM | B · SigNoz |
|------|----------|------------|
| Estado del contenedor | `docker inspect` + cAdvisor en Prometheus | Idéntico (es Docker, no el backend) |
| Memoria y OOM | PromQL sobre cAdvisor + node_exporter | Igual, panel de infraestructura |
| Última traza | Tempo, buscar por servicio y ventana | Vista de trazas filtrada por servicio |
| Últimos logs | LogQL sobre Loki | Query sobre ClickHouse |
| Correlación | Manual con `trace_id` | Enlace traza-log nativo |

**Tiempo esperado:** ≈ 15–30 min hasta causa raíz si el exit code es concluyente; ≈ 1 h si hay que reconstruir la línea de tiempo.

**Señal de éxito:** una frase que nombra el primer evento anómalo con su hora, y una acción concreta (límite de memoria, corrección de fuga, ajuste de pool). "Se cayó por memoria" sin decir por qué creció la memoria no es un diagnóstico.

---

## 3.4 Post-mortem con evidencia

**Disparador:** se cierra un incidente de severidad 1 o 2.

**Principio:** la evidencia tiene fecha de caducidad. Las trazas y logs se expiran por retención; un enlace a un dashboard que ya no tiene datos es un documento inútil. Por eso se guarda el artefacto crudo, no solo el enlace.

**Pasos:**

1. Abrir el post-mortem dentro de los 5 días hábiles, con la memoria fresca y los datos aún retenidos.
2. Guardar en `postmortems/AAAA-MM-DD-tema.md` del repositorio, con la línea de tiempo en minutos.
3. Exportar los artefactos crudos a un bucket S3 con lifecycle propio: resultados de consulta en CSV o JSON, no solo la URL.
4. Adjuntar permalinks de segundo orden: snapshot de Grafana, vista guardada de SigNoz, rango de Tempo con la ventana del incidente.
5. Enlazar el post-mortem desde el ticket del incidente en el gestor de tareas, no al revés.
6. Derivar acciones con dueño y fecha. Una acción sin dueño no existe.
7. Revisar a los 30 días si las acciones se cerraron. Un post-mortem sin seguimiento es un ritual.

**Qué muestra:** el ciclo de vida del documento de post-mortem y sus dos ramas de almacenamiento.

```mermaid
flowchart LR
    E["Evidencia recolectada"] --> G["postmortems en Git con línea de tiempo"]
    E --> S["Artefactos crudos en S3 con lifecycle"]
    G --> P["Permalinks de snapshot y ventana de trazas"]
    P --> TK["Ticket con enlace al post-mortem"]
    S --> TK
    TK --> AC["Acciones con dueño y fecha"]
    AC --> RV["Revisión a 30 días"]
```

**Qué implica:** Git guarda el razonamiento, S3 guarda la prueba. Si solo guardas el enlace, el post-mortem se vuelve una anécdota cuando expira la retención.

```logql
# conteo de errores durante la ventana del incidente, para la línea de tiempo
sum(count_over_time({service_name="orders-api"} | json | severity_text = "ERROR" [1h]))
```

```traceql
# trazas lentas de la ventana, exportar a CSV para el archivo
{ resource.service.name = "orders-api" && traceDuration > 2s }
```

| Elemento | A · LGTM | B · SigNoz |
|----------|----------|------------|
| Snapshot del panel | Snapshot de Grafana (revisar que no dependa de datos vivos) | Captura o vista guardada |
| Consulta reproducible | Query en el `.md` + CSV exportado | SQL en el `.md` + CSV exportado |
| Retención de la prueba | S3 con lifecycle independiente | S3 con lifecycle independiente |

**Tiempo esperado:** ≈ 45–90 min de redacción; ≈ 5 días hábiles de plazo máximo.

**Señal de éxito:** una persona que no vivió el incidente puede reconstruirlo leyendo solo el documento, y cada afirmación tiene un artefacto que la respalda.

---

## 3.5 Ciclo de vida de una traza

**Disparador:** cada request que entra a un servicio instrumentado.

**Política (D10):** en el gateway, tail sampling conserva el 100 % de las trazas con error y el 100 % de las que superan el p95 de latencia, y una muestra aleatoria del 10–20 % del resto. La decisión se toma después de ver la traza completa, no antes.

**Pasos:**

1. La aplicación crea la traza y la exporta por OTLP al agent.
2. El agent aplica `memory_limiter` y `batch`. Por defecto **no muestrea**: un head sampler antes del tail sampling destruiría la garantía de conservar el 100 % de los errores.
3. El agent reenvía al gateway. Aquí hay un requisito técnico que se olvida: todos los spans de una misma traza deben llegar a la **misma instancia** del gateway, o el tail sampler ve trazas incompletas y decide mal. Se resuelve con el exporter `loadbalancing` usando `routing_key: traceID`.
4. El gateway acumula spans durante `decision_wait` (≈ 30 s por defecto) y evalúa las políticas en orden: primero error, después latencia (umbral estático fijado a partir del p95 observado, no un percentil dinámico), después probabilística.
5. La traza conservada se escribe al backend; la descartada se libera de memoria.
6. La traza vive hasta que expira su retención (una política operativa habitual es 7–14 días en Tempo y un TTL equivalente en SigNoz; ninguno de los dos impone retención por defecto, hay que configurarla).

**Qué muestra:** los estados de una traza desde su creación hasta su expiración, con los dos puntos de descarte posibles.

```mermaid
stateDiagram-v2
    state "Muestreo head" as HeadSampler
    state "Tail sampling" as TailSampler
    state "Muestreo probabilístico" as Probabilistico
    [*] --> Creada
    Creada --> Agente: export OTLP
    Agente --> HeadSampler: opcional solo en alto volumen
    HeadSampler --> Gateway: conservada
    HeadSampler --> [*]: descartada por head
    Agente --> Gateway: sin head sampling
    Gateway --> TailSampler: acumula decision_wait
    TailSampler --> Almacenada: error o mayor a p95
    TailSampler --> Probabilistico: resto de trazas
    Probabilistico --> Almacenada: 10 a 20 por ciento
    Probabilistico --> [*]: descartada
    Almacenada --> Expirada: TTL cumplido
    Expirada --> [*]
```

**Qué implica:** el head sampler es la única forma de romper la promesa de D10. Si lo activas en un servicio, ese servicio ya no conserva el 100 % de sus errores, y debes documentarlo como excepción. El coste real del tail sampling es memoria en el gateway: acumular 30 s de trazas de un servicio con mucho tráfico no es gratis.

```promql
# proporción realmente conservada por el tail sampler
sum(rate(otelcol_processor_tail_sampling_count_traces_sampled{sampled="true"}[15m]))
/
sum(rate(otelcol_processor_tail_sampling_count_traces[15m]))
```

Los nombres de estas métricas del Collector cambian entre versiones; verifícalos en `/metrics` del gateway antes de fijar el panel. Si el resultado es muy inferior al 10 %, revisa que el `loadbalancing` esté bien configurado: es el síntoma clásico de trazas partidas entre instancias.

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Dónde se decide | Gateway OTel (idéntico) | Gateway OTel (idéntico) |
| Almacenamiento | Tempo, respaldo en S3 | ClickHouse |
| Retención | `block_retention` de Tempo | TTL de tabla ClickHouse |
| Latencia de visibilidad | ≈ 30–60 s por `decision_wait` | ≈ 30–60 s, igual |

**Tiempo esperado:** visible ≈ 30–60 s después del request; expira según política de retención.

**Señal de éxito:** una traza con error aparece siempre, sin excepción, y el panel de proporción conservada está entre el 10 % y el 20 % del tráfico sano. Si el porcentaje se acerca al 100 %, el sampler no está filtrando; si baja del 5 %, está perdiendo errores.

---

## 3.6 Ciclo de vida de un log

**Disparador:** cada línea que la aplicación escribe en stdout.

**Pasos:**

1. El contenedor escribe a stdout. Nunca a un archivo propio: el archivo dentro del contenedor se pierde con el contenedor.
2. El agent recolecta con `filelog` receiver, leyendo el archivo de log del runtime Docker, con un parser de contenedor que separe el stream (`stdout`/`stderr`) y añada metadatos del contenedor.
3. Se parsea el JSON con `json_parser`. Si la aplicación emite OTLP directamente, este paso y el anterior se omiten: es la ruta preferida cuando el SDK lo soporta bien.
4. Se extrae `trace_id` del cuerpo y se promueve a atributo del registro (D6). En Loki se puede consultar como structured metadata; en SigNoz queda como columna.
5. Se aplica `memory_limiter` y `batch`. Sin `batch`, el Collector hace una llamada por línea y se ahoga.
6. El gateway filtra y enriquece: descarta líneas de health check y añade `deployment.environment` si falta.
7. Se escribe en el almacén: Loki (indexa solo labels) o ClickHouse (indexa columnas).
8. Retención por período: 30 días en caliente es una política razonable; Loki no aplica retención por defecto, hay que configurarla por stream. Más allá de ese período, se archiva en S3 y se consulta con Athena.
9. Expiración: la línea desaparece del almacén y solo queda el archivo si se exportó.

**Qué muestra:** el recorrido completo de una línea de log, incluida la bifurcación por ausencia de `trace_id`.

```mermaid
flowchart LR
    A["stdout del contenedor"] --> B["filelog receiver en el agent"]
    B --> C["json_parser"]
    C --> D{"¿trae trace_id?"}
    D -->|"Sí"| E["atributo trace_id"]
    D -->|"No"| F["se conserva sin correlación"]
    E --> G["batch y memory_limiter"]
    F --> G
    G --> H["gateway filtra y enriquece"]
    H --> I[("Loki o ClickHouse")]
    I --> J["retención de 30 días"]
    J --> K["expiración o archivo en S3"]
```

**Qué implica:** el `filelog` sobre Docker es la pieza más frágil de la cadena. La rotación del runtime puede truncar líneas a medio escribir y las trazas de pila de C# rompen el JSON si no se usa `multiline`. Si el SDK del lenguaje emite OTLP de logs de forma estable, esa ruta elimina las dos fragilidades.

```logql
# ¿está llegando trace_id en los logs?
{service_name="orders-api"} | json | trace_id != ""

# ¿hay líneas que no parsean?
{service_name="orders-api"} | json | __error__ != ""
```

La segunda consulta es la que importa a diario. Si devuelve algo, tu parser tiene un caso que no cubre y esos logs no serán correlacionables.

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Recolección | `filelog` + `json_parser` en el agent | Idéntico |
| Índice | Solo labels (`service_name`, `level`) | Columnas de ClickHouse |
| Búsqueda por contenido | `|=` sobre Loki, costosa en volumen alto | SQL, más rápido en volumen alto |
| Retención | `retention_period` por stream | TTL de tabla |

**Tiempo esperado:** visible ≈ 5–15 s desde que se escribe la línea con `batch` de 5 s.

**Señal de éxito:** toda línea de error tiene `trace_id` y ese `trace_id` abre la traza correspondiente. Si el enlace no existe, el diagnóstico de causas (requisito 9 del doc 01) no está cubierto.

---

## 3.7 Flujo de alerta y escalado

**Disparador:** una regla evalúa su expresión como verdadera durante su `for`.

**Pasos:**

1. La regla está en Git (D11) y se carga por el mecanismo de configuración del perfil.
2. Se evalúa cada 30–60 s. Cuando la condición se mantiene durante `for: 10m`, pasa a `firing`.
3. Alertmanager recibe la alerta con sus labels (`service`, `severity`, `team`) y la agrupa por servicio y severidad.
4. La ruta decide el canal: `critical` a Slack y Telegram con mención, `warning` solo a Slack, `info` a correo o a un canal silencioso.
5. El on-call recibe el mensaje con enlace al dashboard del servicio y al runbook.
6. Reconocer (`ack`) detiene los recordatorios. Sin reconocimiento, Alertmanager repite cada 4 h.
7. Si no hay reconocimiento en 15 min, escala al siguiente en la rotación.
8. Silenciar exige siempre expiración explícita, máximo 4 h. Un silencio sin fecha es un incidente futuro.

**Qué muestra:** el recorrido de una alerta desde la regla hasta el reconocimiento o el escalado.

```mermaid
sequenceDiagram
    autonumber
    participant R as Regla versionada en Git
    participant P as Prometheus o SigNoz
    participant AM as Alertmanager
    participant RT as Ruta por severidad
    participant CH as Slack Telegram correo
    participant OC as On-call
    R->>P: regla cargada
    P->>AM: firing con labels de servicio
    AM->>RT: agrupa por servicio y severidad
    RT->>CH: notifica canal crítico
    CH->>OC: mensaje con dashboard y runbook
    OC->>AM: reconocimiento
    AM->>AM: silencio con expiración o escalado
```

**Qué implica:** en perfil B no hay Alertmanager. SigNoz tiene alertas nativas con canales propios, así que el paso 3 y el 4 los ejecuta su motor interno. La disciplina de D11 se mantiene igual: el payload de la regla (JSON de la API) se guarda en Git y se aplica por script, nunca se crea a mano en la UI y se olvida.

```promql
# regla: tasa de error por servicio
(
  sum by (service_name) (rate(http_server_request_duration_seconds_count{http_response_status_code=~"5.."}[5m]))
  /
  sum by (service_name) (rate(http_server_request_duration_seconds_count[5m]))
) > 0.05
```

Con `for: 10m` para evitar disparos por un pico de un solo minuto. Una alerta que dispara y se resuelve sola entrena al equipo a ignorar alertas.

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Motor | Prometheus + Alertmanager | Motor nativo de SigNoz |
| Rutas y silencios | Muy potentes, por label | Básicos: canal por severidad |
| Versionado | YAML nativo en Git | Payload de API en Git + script |
| Agrupación | `group_by` configurable | Agrupación por regla |

**Tiempo esperado:** detección ≈ 10–12 min desde el inicio del fallo (`for` incluido); notificación ≈ 15 s; escalado a los 15 min sin ack.

**Señal de éxito:** el on-call recibe la alerta con tres datos: qué servicio, qué síntoma y dónde mirar. No recibe "algo falla".

---

## 3.8 Health checks y status page — tres capas

**Disparador:** continuo. Esta capa no se dispara, se consulta.

**Principio (D13):** tres capas con propósitos distintos y coberturas distintas. Confundirlas es el error más común: creer que un `/health` en verde significa que el servicio funciona para el usuario.

**Pasos:**

1. **Capa 1 — `/health` de la aplicación.** `liveness` responde si el proceso está vivo. `readiness` responde si las dependencias críticas están disponibles. Readiness debe fallar cerrado: si la base no responde, no recibas tráfico.
2. **Capa 2 — probe sintético con `blackbox_exporter`.** Una sonda externa al servicio hace una petición HTTP real cada minuto desde fuera del host. Prueba lo que la capa 1 no puede: DNS, TLS, balanceador, reglas de ingress y ruta completa.
3. **Capa 3 — `Uptime Kuma`.** Consume las dos capas anteriores y publica una status page orientada al negocio. Es comunicación, no detección.
4. Definir el SLA de cada capa: liveness 30 s, readiness 30 s, probe 60 s, status page 60 s.
5. Alertar sobre la capa 2 principalmente. La capa 1 genera ruido si se alerta directamente: un reinicio de readiness es normal durante un despliegue.

**Qué muestra:** las tres capas y qué alimenta a qué.

```mermaid
flowchart TB
    subgraph L1["Capa 1 - health de la app"]
        H1["liveness: proceso vivo"]
        H2["readiness: dependencias listas"]
    end
    subgraph L2["Capa 2 - blackbox_exporter"]
        B1["probe HTTP real cada minuto"]
        B2["DNS TLS balanceador y ruta"]
    end
    subgraph L3["Capa 3 - Uptime Kuma"]
        U1["status page pública"]
        U2["vista de negocio"]
    end
    H1 --> B1
    H2 --> B1
    B1 --> U1
    B2 --> U1
    U1 --> U2
```

**Qué implica:** cada capa tapa un agujero de la anterior. Sin la capa 2, un servicio con proceso vivo pero balanceador mal configurado aparece sano. Sin la capa 3, el negocio se entera antes que el equipo.

| Capa | Cubre | NO cubre |
|------|-------|----------|
| `/health` liveness | Proceso vivo, event loop no bloqueado | Dependencias, red, ruta |
| `/health` readiness | Base de datos y colas disponibles | TLS, DNS, balanceador |
| `blackbox_exporter` | Ruta completa desde fuera, certificado, código HTTP | Lógica de negocio, calidad de datos |
| `Uptime Kuma` | Percepción externa agregada | Diagnóstico, correlación, trazas |

```promql
probe_success{job="blackbox-http"} == 0
probe_http_status_code{job="blackbox-http"} >= 500
probe_duration_seconds{job="blackbox-http"} > 2
```

Si el probe está en verde y el usuario se queja, tu problema está dentro de la aplicación y no en la infraestructura. Esa distinción ahorra la mitad de las investigaciones.

**Tiempo esperado:** detección por probe ≈ 1–2 min; actualización de status page ≈ 1–2 min.

**Señal de éxito:** una caída real de ruta produce alerta de `probe_success` antes de que llegue el ticket del usuario. Si el ticket llega primero, la capa 2 no está mirando donde debe.

---

## 3.9 Revisión mensual de costo AWS

**Disparador:** calendario, el primer día hábil del mes.

**Principio (D12):** el CUR en S3 consultado con Athena, no la Cost Explorer API, que cobra por request y no es consultable en SQL. El CUR no es tiempo real: el dato de un día aparece con ≈ 24 h de retraso. YACE cubre otra cosa: trae métricas de CloudWatch al sistema de métricas. **No sirve para costo.** Confundir ambos es el error habitual.

**Pasos:**

1. Confirmar que el CUR está activo, en formato Parquet y con particiones por año y mes.
2. Consultar en Athena con partition projection para no escanear el bucket entero ni ejecutar `MSCK REPAIR` cada mes.
3. Graficar en Grafana (perfil A) o en un panel de SigNoz (perfil B) el costo por producto y por día.
4. Comparar contra el presupuesto mensual definido en el mismo repositorio.
5. Si el desvío supera el 15 %, identificar el servicio o recurso culpable y abrir acción.
6. Si el desvío es por observabilidad, cruzar con el crecimiento de series y de volumen de logs (doc 05). El costo de observabilidad tiene que crecer con el valor, no por inercia.
7. Registrar la conclusión del mes en el repositorio de operación.

**Qué muestra:** la cadena de costo, del dato crudo a la acción.

```mermaid
flowchart LR
    C["CUR en S3 formato Parquet"] --> AT["Athena con partition projection"]
    AT --> GF["Grafana o panel de SigNoz"]
    GF --> BG{"¿desvío mayor al 15 por ciento?"}
    BG -->|"Sí"| AC["Identificar servicio o recurso"]
    BG -->|"No"| OK["Registrar y cerrar el mes"]
    AC --> SV["Right-sizing o apagado"]
    SV --> RV["Verificar el mes siguiente"]
```

**Qué implica:** sin particiones y sin projection, cada consulta de Athena escanea más de lo necesario y el remedio del costo se convierte en parte del costo. La partición es la optimización, no el detalle.

```sql
-- costo por producto en el mes, ordenado
SELECT line_item_product_code,
       sum(line_item_unblended_cost) AS costo
FROM cur_db.cur
WHERE year = '2026' AND month = '12'
GROUP BY 1
ORDER BY costo DESC
LIMIT 20
```

```sql
-- costo diario, para detectar el día que se rompió el presupuesto
SELECT line_item_usage_start_date,
       sum(line_item_unblended_cost) AS costo
FROM cur_db.cur
WHERE year = '2026' AND month = '12'
GROUP BY 1
ORDER BY 1
```

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Fuente | CUR en S3 | CUR en S3 (idéntico) |
| Consulta | Athena | Athena (idéntico) |
| Visualización | Grafana con datasource Athena | Panel con SQL, o Grafana aparte |
| Presupuesto | Archivo en Git + panel | Igual |

**Tiempo esperado:** ≈ 20–30 min al mes; la primera vez ≈ 2 h por el montaje del datasource y las particiones.

**Señal de éxito:** el desvío se explica por una causa nombrada antes de que llegue la factura. Si el equipo se entera por la factura, la revisión es teatro.

---

## 3.10 Game day — simulacro de caída

**Disparador:** calendario trimestral.

**Objetivo:** medir el tiempo real de detección (MTTD), no la capacidad de arreglar. El ejercicio valida el sistema de observabilidad, no al equipo.

**Pasos:**

1. Definir dos fallos a inyectar, uno de latencia y uno de recursos. Nunca dos del mismo tipo: el ejercicio debe probar ramas distintas del triage.
2. Registrar la hora exacta de inyección en un canal dedicado. Sin ese timestamp no hay MTTD.
3. Inyectar latencia artificial (≈ 2 s) en un endpoint con tráfico real y controlado.
4. Cronometrar hasta la primera alerta de p95. Objetivo: ≤ 5 min.
5. Inyectar un OOM en un contenedor no crítico.
6. Cronometrar hasta la detección de reinicio u OOM. Objetivo: ≤ 2 min.
7. Comparar MTTD real contra objetivo y anotar los huecos: qué no se detectó, qué alertó tarde, qué alertó por la razón equivocada.
8. Convertir cada hueco en una acción con dueño.

**Qué muestra:** la agenda de un ejercicio de 2 horas, con las dos inyecciones y sus objetivos de detección.

```mermaid
timeline
    title Game day de 2 horas
    section T+0 a T+20
        Briefing : se elige el fallo y el servicio
        Línea base : se capturan métricas previas
    section T+20 a T+60
        Inyección de latencia : 2 segundos en un endpoint
        Objetivo : alerta de p95 en 5 minutos
    section T+60 a T+100
        Inyección de OOM : contenedor no crítico
        Objetivo : detección de reinicio en 2 minutos
    section T+100 a T+120
        Cierre : MTTD real y huecos anotados
```

**Qué implica:** un game day que solo prueba lo que ya sabes detectar no aporta. El valor está en la inyección que **no** dispara alerta: ese hueco es el que te va a doler en producción.

```promql
# qué alertas están disparando en este momento
ALERTS{alertstate="firing"}

# confirmación de que la latencia inyectada se ve en la métrica
histogram_quantile(0.95,
  sum by (le) (rate(http_server_request_duration_seconds_bucket{service_name="orders-api"}[5m]))
)
```

El MTTD no se calcula con una consulta: `ALERTS` no guarda el instante del primer `firing`. Se mide comparando el timestamp de inyección registrado en el canal con la hora de la primera notificación en Alertmanager (o en el historial de alertas de SigNoz). Pretender derivarlo de PromQL da un número falso.

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Inyección de latencia | `tc` o un flag de la app | Idéntico |
| Inyección de OOM | `docker update --memory` + carga | Idéntico |
| Registro de detección | Historial de Alertmanager | Historial de alertas de SigNoz |
| Métrica del ejercicio | MTTD manual desde el log del canal | Igual |

**Tiempo esperado:** 2 h de ejercicio; ≈ 30 min de análisis posterior.

**Señal de éxito:** los dos fallos se detectan dentro del objetivo, y cada hueco tiene una acción con dueño y fecha. Si todos los fallos se detectaron perfecto, la próxima vez inyecta algo más difícil.

---

## 3.11 Cierre del día — rutina de 5 minutos

**Disparador:** fin de la jornada del on-call de turno.

**Objetivo:** dejar el sistema en un estado conocido para el que entra mañana. Cinco minutos, cuatro preguntas, una nota.

**Pasos:**

1. **Errores del día:** tasa de 5xx por servicio contra el día anterior. Un salto sin incidente asociado es un incidente no declarado.
2. **Alertas abiertas:** ¿hay alertas en `firing` sin reconocer o silencios que expiran de madrugada? Un silencio que expira a las 3 a.m. despierta a alguien.
3. **Capacidad:** disco del backend y crecimiento de retención. Si el disco está al 80 %, mañana es tarde.
4. **Costo del día:** solo si el día anterior tuvo un pico anómalo (consulta del flujo 3.9).
5. **Nota de traspaso:** una línea en el canal con lo anómalo y lo pendiente. Sin nota, el turno siguiente empieza a ciegas.

**Qué muestra:** la rutina mínima de cierre, en orden de costo de omisión.

```mermaid
flowchart LR
    S["Inicio del cierre"] --> A["Errores del día por servicio"]
    A --> B["Alertas abiertas y silencios"]
    B --> C["Disco y crecimiento de retención"]
    C --> D["Costo del día si hubo pico"]
    D --> E["Nota de traspaso en el canal"]
```

**Qué implica:** el orden importa. Los tres primeros puntos se consultan en un panel; el cuarto casi nunca aplica. Si la rutina lleva más de 5 minutos, el panel está mal diseñado.

```promql
# errores del día por servicio, en una sola consulta
sum by (service_name) (
  increase(http_server_request_duration_seconds_count{http_response_status_code=~"5.."}[24h])
)

# disco del backend en riesgo
node_filesystem_avail_bytes{mountpoint="/"} / node_filesystem_size_bytes{mountpoint="/"} < 0.20
```

| Punto | A · LGTM | B · SigNoz |
|-------|----------|------------|
| Errores del día | Panel de Grafana con rango 24 h | Vista de servicios con rango 24 h |
| Alertas | UI de Alertmanager | Historial de alertas |
| Disco | Panel USE de node_exporter | Panel de infraestructura |
| Nota | Canal de chat | Canal de chat |

**Tiempo esperado:** ≈ 5 min.

**Señal de éxito:** el on-call del día siguiente entiende el estado del sistema leyendo solo la nota, sin preguntar nada.

---

## 3.12 Tabla resumen

| # | Flujo | Frecuencia | Dueño | Tiempo objetivo |
|---|-------|------------|-------|-----------------|
| 3.1 | Onboarding de servicio | Por servicio nuevo | Dev del servicio + Plataforma | A ≈ 2–4 h · B ≈ 30–60 min |
| 3.2 | Triage de incidente | Por incidente | On-call (SRE) | Primer diagnóstico ≈ 5–10 min |
| 3.3 | Diagnóstico de caída | Por caída | On-call + dueño del servicio | ≈ 15–30 min hasta causa raíz |
| 3.4 | Post-mortem | Tras incidente sev 1–2 | Dueño del servicio (redacta) + Plataforma (archiva) | ≈ 45–90 min, plazo ≤ 5 días |
| 3.5 | Ciclo de traza | Continuo | Plataforma | Visible ≈ 30–60 s |
| 3.6 | Ciclo de log | Continuo | Plataforma | Visible ≈ 5–15 s |
| 3.7 | Alerta y escalado | Por alerta | Plataforma + SRE | Notificación ≈ 15 s, escalado a 15 min |
| 3.8 | Health y status page | Continuo, revisión semanal | SRE + Plataforma | Detección ≈ 1–2 min |
| 3.9 | Revisión de costo AWS | Mensual | Plataforma + Finanzas | ≈ 20–30 min |
| 3.10 | Game day | Trimestral | SRE | 2 h de ejercicio |
| 3.11 | Cierre del día | Diario | On-call de turno | ≈ 5 min |

**Lectura de la tabla:** solo dos flujos consumen tiempo de ingeniería de forma significativa (3.1 y 3.4). El resto son minutos, y su costo real es la disciplina de hacerlos siempre. Un blueprint que se ejecuta a medias produce dashboards sin triage, que es peor que no tener dashboards.

---

## Límites de este documento

Lo que **no** afirmo con certeza y debes verificar en tu despliegue:

- **Nombres exactos de métricas del Collector** (`otelcol_processor_tail_sampling_*`): cambian entre versiones. Confírmalos en `/metrics` antes de fijar paneles.
- **Nombres de tabla de SigNoz en ClickHouse**: dependen de la versión. `SHOW TABLES` es la fuente de verdad.
- **Labels de cAdvisor** (`name` frente a `container` y a las etiquetas `container_label_*`): cambian entre versiones. Las consultas de 3.3 se escriben con `name`; ajústalas a lo que exponga tu instancia.
- **Particiones del CUR**: los nombres de columna de partición dependen de cómo se configuró el reporte (CUR clásico o Data Exports). Los SQL de 3.9 asumen `year` y `month`; si tu export usa otro esquema, la consulta cambia aunque el resto del flujo no.
- **Soporte de filtrado por `trace_id` como structured metadata en Loki**: depende de la versión de Loki y de si usas la ruta OTLP o `filelog` + `json`. Verifícalo con la consulta de 3.6.
- **API de alertas de SigNoz**: existe y permite versionar reglas por script, pero la forma del payload varía por versión. Si no puedes versionarla, esa es la brecha de D11 en perfil B y debe quedar registrada como riesgo en `06-roadmap-y-riesgos.md`.
- **Tiempos**: todos son objetivos operativos de orden de magnitud, no mediciones de este entorno. Los únicos datos de recursos citados de fuente oficial son 4 GB RAM mínimo en Docker standalone y 4 vCPU / 8 GB en Kubernetes para SigNoz (doc 01).

Un flujo no documentado no existe. Si tu equipo hace algo que no está aquí, este documento está incompleto: agrégalo con el mismo formato.
