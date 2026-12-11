# 06 — Hoja de Ruta, Decisiones y Riesgos

Cómo se llega desde cero hasta el estado descrito en los documentos anteriores: en qué orden, con qué criterio de salida, qué se decide por el camino y qué se rompe si se ignora.

**Conclusión al inicio:** el 70% del valor observable se consigue en las tres primeras fases y con ≈7 semanas de esfuerzo real. Las tres fases restantes son mejoras, no requisitos. La hoja de ruta completa cabe en ≈13 semanas calendario con una persona a tiempo parcial. El riesgo dominante no es técnico: es que el equipo instale plataforma sin haber instrumentado una sola aplicación.

**Depende de:** `README.md` (decisiones D1–D13) y `01-comparativa-plataformas.md` (perfiles A y B). Este documento no decide el backend: explica cómo ejecutar la decisión ya tomada.

---

## 1. Principio rector

El objetivo de la fase 1 no es tener observabilidad. Es tener **valor observable**: una pregunta que hoy se responde por SSH y mañana se responde en un dashboard, en menos de un minuto, por alguien distinto de quien lo instaló.

El anti-patrón que hay que evitar tiene nombre y es frecuente:

> **"Instalar todo antes de instrumentar una sola aplicación."**
>
> Se ve así: tres semanas montando Grafana, Loki, Tempo, Prometheus, Alertmanager, exporters y dashboards de plantilla; cero servicios emitiendo telemetría; a la cuarta semana nadie recuerda por qué se levantó cada pieza y el proyecto queda como un museo de contenedores.
>
> Duele porque cada componente instalado sin datos detrás es superficie de configuración sin retorno. Y porque el equipo aprende a operar la plataforma con datos falsos, no con sus propios incidentes.

**Qué muestra:** qué cuenta como valor en la fase 1 y qué no.

```mermaid
mindmap
  root((Valor en F1))
    Saber si el host respira
    Un servicio con logs JSON
    Un dashboard USE que alguien abre
    Una alerta con nombre y dueño
    Cero dashboards de plantilla
```

**Qué implica:** si al final de la fase 1 no puedes responder "¿cuánta memoria libre tenía el host de órdenes ayer a las 14:00?", la fase no terminó, aunque todos los contenedores estén en verde.

La consecuencia práctica de este principio es una regla de admisión: **no se instala ningún componente que no responda una pregunta que el equipo ya se hizo al menos dos veces**. Esa regla es lo que convierte el roadmap en una secuencia y no en una lista de compras.

---

## 2. Fases

Seis fases, ordenadas por dependencia técnica y por retorno. Cada una tiene un criterio de salida **medible y verificable por un tercero**: si no se puede comprobar sin preguntar a quien la ejecutó, no es criterio.

> **Supuesto de esfuerzo.** Una persona con ≈8 h/semana dedicadas a observabilidad, sin experiencia previa en OpenTelemetry ni en el backend elegido. No incluye instrumentar cada servicio adicional: ≈2–4 h por servicio en perfil A y 30–60 min en perfil B (doc 01, sección 10.1). Con dos personas a media jornada el calendario se acorta, pero no a la mitad: las fases 2 y 3 dependen de coordinación entre cuatro lenguajes, no de velocidad de tecleo.

| Fase | Objetivo en una línea | Esfuerzo `≈` | Valor acumulado |
|------|-----------------------|:------------:|:---------------:|
| F1 Fundamentos | Backend vivo y métricas de host | 2 semanas | 25% |
| F2 Logs con `trace_id` | Todo log es JSON y correlacionable | 2 semanas | 50% |
| F3 Trazas con sampling | Una request completa entre servicios | 3 semanas | 70% |
| F4 Alertas y health | Enterarse antes que el usuario | 2 semanas | 85% |
| F5 AWS y costos | La infra y el gasto dejan de ser cajas negras | 2 semanas | 95% |
| F6 Perfiles y madurez | Rendimiento, status page y sostenibilidad | 4 semanas | 100% |

### F1 — Fundamentos: collectors y métricas de host

**Objetivo.** Que el backend central arranque y reciba métricas de cada VM y cada contenedor, sin tocar una línea de código de aplicación.

**Entregables.**
- Backend del perfil elegido (A o B) desplegado en su VM, con volumen persistente y política de reinicio.
- Un OTel Collector **agent** por host (servicio `systemd` o contenedor con `restart: always`).
- Un OTel Collector **gateway** central, aunque al principio solo reenvíe.
- Métricas de host y contenedor: `node_exporter` + `cAdvisor`, o receivers `hostmetrics` / `docker_stats` del propio Collector. Elige una vía, no las dos: duplicar series es el primer pecado de cardinalidad.
- Resource attributes obligatorios definidos y documentados (D7).
- Un dashboard USE por host: utilización, saturación y errores.

**Criterio de salida.** Las N VMs y M contenedores de producción aparecen en el backend con CPU, memoria, disco y red. Una persona distinta de quien instaló responde "¿cuánta memoria libre tiene el host X ayer a las 14:00?" en menos de un minuto, sin SSH.

**Riesgo de no hacerla.** Cada incidente se sigue diagnosticando con `top` por SSH y sin historia. Y las fases 2 a 4 no tienen dónde entregar datos: se quedan sin destino.

### F2 — Logs estructurados con `trace_id`

**Objetivo.** Que todo log de aplicación sea JSON estructurado y lleve `trace_id`, `service.name` y `deployment.environment`.

**Entregables.**
- Un logger común por lenguaje con salida JSON y campos fijos (`timestamp`, `level`, `service.name`, `deployment.environment`, `message`).
- Middleware o interceptor que inyecta el contexto de trace en cada request.
- Pipeline de envío: OTLP nativo desde la app, o `filelog` / `journald` en el agent. Elige OTLP si puedes: evita depender del formato de archivo.
- Consulta guardada de "últimos errores por servicio".
- Retención caliente definida (7–14 días es un punto de partida razonable para esta escala).

**Criterio de salida.** El 100% de los servicios en producción emite JSON parseable — se verifica con un `count` de líneas no-JSON en el backend, y el resultado es cero. Una búsqueda por `trace_id` devuelve los logs de esa misma request en al menos dos servicios distintos.

**Riesgo de no hacerla.** Las trazas de la fase 3 quedan huérfanas: ves el span que falló y no sabes qué dijo la aplicación en ese instante. El tiempo de diagnóstico no baja, solo se muda de pantalla.

### F3 — Trazas con sampling

**Objetivo.** Ver una request completa a través de todos los servicios que toca.

**Entregables.**
- SDK de OTel y auto-instrumentación en los cuatro lenguajes (NestJS, Next.js, ASP.NET, Python).
- Propagación W3C `tracecontext` verificada en un salto de cada tipo: Node→Node, Node→C#, Node→Python, Next.js→NestJS.
- Spans manuales en las 2–3 operaciones que el equipo discute cada semana: la consulta a base de datos, la llamada a un tercero, el cálculo caro.
- Tail sampling en el gateway según D10: 100% de trazas con error y por encima de p95, 10–20% del resto.
- Un flujo end-to-end documentado con captura de pantalla o enlace guardado.

**Criterio de salida.** Ante un error 500 provocado a propósito en staging, el equipo llega del dashboard al span que falló en ≤3 clics y desde ahí a sus logs por `trace_id`. Y se confirma que la traza del error **se conservó** bajo el muestreo configurado, no que "debería conservarse".

**Riesgo de no hacerla.** La latencia se sigue discutiendo con opiniones. Cada servicio es una caja negra que responde "yo tardé 40 ms" mientras el usuario espera tres segundos.

### F4 — Alertas y health checks

**Objetivo.** Enterarse de una falla antes que el usuario, y saber qué hacer cuando llega.

**Entregables.**
- `/health` (liveness) y `/ready` (readiness con dependencias) en cada aplicación.
- Probes sintéticos con `blackbox_exporter` sobre los endpoints públicos.
- De 5 a 8 alertas versionadas en Git (D11), formuladas sobre síntomas y no sobre causas: tasa de error, latencia p95, host caído, disco >85%, ausencia de datos.
- Ruta de notificación a Slack o correo, con horario y escalado definidos.
- Un runbook de una página por alerta, enlazado desde la propia alerta.

**Criterio de salida.** Cero alertas sin runbook y sin dueño. En un simulacro — matar un contenedor, llenar un disco al 90%, inyectar 5% de errores — la notificación llega en menos de 5 minutos y nombra el servicio y el host correctos.

**Riesgo de no hacerla.** Existen los dashboards y nadie los mira a las 3 a.m. La observabilidad se convierte en arqueología forense: útil para el post-mortem, inútil para prevenir.

### F5 — AWS: YACE y costos

**Objetivo.** Que las VMs de AWS y el gasto mensual dejen de ser cajas negras.

**Entregables.**
- YACE exportando métricas de CloudWatch para los servicios que realmente se usan (EC2, ALB, RDS si aplica). No para los 200 servicios de AWS: solo los que existen en tu cuenta.
- CUR exportado a S3 y consultable por Athena (D12), con partición por mes.
- Dashboard de costo por servicio y por etiqueta.
- Una alerta de desvío de gasto: más de 20% sobre la media móvil de 7 días.

**Criterio de salida.** El costo del mes en curso por servicio se responde con una consulta, no con la consola de facturación. Un pico de gasto simulado dispara la alerta.

**Riesgo de no hacerla.** El gasto se descubre el día 1 del mes siguiente, cuando ya no se puede corregir. Y nadie sabe cuál de los doce servicios se está comiendo el presupuesto.

**Nota de honestidad:** el primer reporte de CUR puede tardar hasta 24–48 h en aparecer, y la primera consulta en Athena requiere crear la tabla y el particionado. Planifica esa espera dentro de la fase; no la descubras el último día.

### F6 — Perfiles, status page y madurez

**Objetivo.** Cerrar el ciclo: entender el rendimiento a nivel de función, comunicar el estado del servicio y dejar el sistema sostenible sin la persona que lo montó.

**Entregables.**
- Pyroscope (perfil A) o profiling continuo equivalente; si el perfil es B y el profiling no está cubierto, se declara explícitamente fuera de alcance en lugar de fingir cobertura.
- Uptime Kuma como status page, interna o pública, actualizada por los probes y no a mano (D13).
- 2–3 SLOs por servicio crítico, con error budget visible.
- Plantilla de post-mortem sin culpables y un post-mortem escrito de verdad.
- Revisión de retención, cardinalidad y tasas de muestreo, con los cambios aplicados.

**Criterio de salida.** Status page que se actualiza sola; al menos dos SLOs con error budget consultable; un post-mortem del trimestre; y una segunda persona capaz de operar el backend sin ayuda — demostrada, no declarada.

**Riesgo de no hacerla.** La observabilidad se estanca en "tenemos dashboards". Se vuelve un gasto fijo que nadie defiende cuando aprieta el presupuesto.

### Calendario

**Qué muestra:** el orden y el solapamiento real de las seis fases sobre un trimestre.

```mermaid
gantt
    title Hoja de ruta en un trimestre
    dateFormat YYYY-MM-DD
    axisFormat %d %b
    section F1 Fundamentos
    Collectors y metricas de host :f1, 2027-01-05, 14d
    section F2 Logs
    Logs JSON con trace_id :f2, after f1, 14d
    section F3 Trazas
    Trazas y tail sampling :f3, after f2, 21d
    section F4 Alertas
    Alertas y health checks :f4, after f3, 14d
    section F5 AWS
    YACE y costos con CUR :f5, after f3, 14d
    section F6 Madurez
    Perfiles status page y SLOs :f6, after f4, 28d
```

**Qué implica:** F1–F5 caben en un trimestre si F5 corre en paralelo con F4, que es posible porque solo depende de F1 en su parte de infraestructura. F6 cruza el borde del trimestre por diseño: la madurez no se planifica, se acumula.

### Dependencias

**Qué muestra:** qué bloquea a qué si se intenta adelantar una fase.

```mermaid
flowchart TD
    P["Perfil A o B decidido<br/>doc 01"] --> F1["F1 Fundamentos<br/>collectors y métricas de host"]
    F1 --> F2["F2 Logs estructurados<br/>con trace_id"]
    F1 --> F5["F5 AWS<br/>YACE y costos"]
    F2 --> F3["F3 Trazas<br/>con tail sampling"]
    F3 --> F4["F4 Alertas<br/>y health checks"]
    F3 --> F5
    F4 --> F6["F6 Perfiles<br/>status page y madurez"]
    F5 --> F6
```

**Qué implica:** las flechas son técnicas, no burocráticas. F3 sin F2 produce trazas que no se pueden explicar; F4 sin F3 alerta sobre promedios que nadie puede descomponer; F6 sin F4 es una status page que nunca se actualiza porque nadie detecta nada. La única holgura real es F5 en paralelo con F4.

### Qué significa "terminado" para un servicio

**Qué muestra:** el estado de un servicio a medida que avanza el roadmap; sirve como tablero de progreso por servicio.

```mermaid
stateDiagram-v2
    [*] --> SinInstrumentar
    SinInstrumentar --> ConMetricas : F1 aplicada
    ConMetricas --> ConLogsCorrelados : F2 aplicada
    ConLogsCorrelados --> ConTrazas : F3 aplicada
    ConTrazas --> ConAlertado : F4 aplicada
    ConAlertado --> Maduro : F6 aplicada
    Maduro --> [*]
```

**Qué implica:** "instrumentado" no es binario. Un servicio con métricas y sin `trace_id` está en el segundo escalón, y decirlo así evita la discusión estéril de "ya lo instrumentamos" cuando solo se ve la CPU.

---

## 3. Valor acumulado por fase

La cobertura se mide contra las nueve necesidades del doc 01, sección 5. Cada fase cierra un grupo de filas de esa tabla. El porcentaje es la proporción de filas cerradas al terminar la fase, y la rebanada es el aporte de esa fase al total — por eso suman 100% entre todas, con la acumulada indicada en la columna de la tabla.

**Qué muestra:** cuánto del problema aporta cada fase, en proporción del total.

```mermaid
pie showData
    title Aporte de cada fase a la cobertura total
    "F1 aporta 25% de cobertura" : 25
    "F2 aporta 25% de cobertura" : 25
    "F3 aporta 20% de cobertura" : 20
    "F4 aporta 15% de cobertura" : 15
    "F5 aporta 10% de cobertura" : 10
    "F6 aporta 5% de cobertura" : 5
```

**Qué implica:** la mitad del resultado se consigue en cuatro semanas. El otro 50% cuesta el doble — es la ley de rendimientos decrecientes aplicada a la observabilidad, y explica por qué el presupuesto debe repartirse con F1–F3 primero.

| Fase | Necesidades del doc 01 que cierra | Qué pregunta deja de ser un misterio |
|------|-----------------------------------|--------------------------------------|
| F1 | 2 (infraestructura), 3 (métricas de app) | ¿El host está saturado o el código está lento? |
| F2 | 1 (logs), parte de 9 (causas) | ¿Qué dijo la aplicación en ese request? |
| F3 | 4 (trazas) | ¿Dónde se fue el tiempo entre servicios? |
| F4 | 6 (health), parte de 9 | ¿Me voy a enterar antes que el usuario? |
| F5 | 7 (AWS), 8 (costos) | ¿Cuánto cuesta esto y qué lo está encareciendo? |
| F6 | 5 (profiling), cierre de 9 | ¿Qué función concreta consume la CPU? |

---

## 4. Registros de decisión de arquitectura (ADR)

Formato: Contexto / Decisión / Alternativas / Consecuencias. Cada ADR registra también lo que se pierde, porque una decisión sin costo declarado es publicidad.

### ADR-001 — OpenTelemetry en lugar de agentes propietarios

**Contexto.** Cuatro lenguajes, dos infraestructuras, cero presupuesto de licencia y una probabilidad alta de que el backend cambie en 18 meses (es exactamente lo que hace D5 al diferir la elección A/B).

**Decisión.** SDK de OpenTelemetry + protocolo OTLP en todos los servicios. Ningún agente propietario toca el código de aplicación (D1, D2).

**Alternativas.**
- Agentes propietarios (Datadog, New Relic, Dynatrace): mejor UX y correlación inmediata, con costo por host y por GB.
- Auto-instrumentación por framework sin OTel: menos dependencias, pero cuatro integraciones distintas que mantener y sin formato común.
- OpenTracing: descartado, absorbido por OTel.

**Consecuencias.** Una sola semántica para los cuatro lenguajes y cambio de backend sin tocar aplicación. A cambio: la calidad de la auto-instrumentación **no es pareja** — Next.js es el eslabón débil, sobre todo en runtime edge — y las actualizaciones de SDK son trabajo recurrente que hay que presupuestar (≈2–4 h por lenguaje por año, supuesto: dos releases mayores).

### ADR-002 — Push en lugar de pull entre redes

**Contexto.** El on-premise no expone puertos hacia internet y no hay VPN punto a punto garantizada (D4). El backend, en cualquiera de los dos perfiles, es quien necesita recibir.

**Decisión.** Transporte **push** desde el origen hacia el gateway, por OTLP sobre 443.

**Alternativas.**
- Pull desde el backend hacia cada host: es el modelo de Prometheus y funciona muy bien, pero exige conectividad entrante a cada host — justo lo que la red no permite.
- VPN site-to-site o Transit Gateway: resuelve el problema de red pagando con complejidad y costo mensual fijo.
- Recolección por SSH o cron con `scp`: descartado, es lo que se quiere dejar atrás.

**Consecuencias.** Atraviesa NAT y firewalls con una regla de salida. Pero **el push no detecta la ausencia**: si un collector muere, el backend simplemente deja de recibir y no hay error. Mitigación obligatoria: alerta de "no data" por servicio y por host, con umbral explícito, más métricas propias del collector.

### ADR-003 — SigNoz frente a LGTM: el desempate es el hardware

**Contexto.** Doc 01 deja dos finalistas con ponderado 4.35 y 3.75. La diferencia funcional es real pero pequeña a esta escala; la diferencia de recursos es grande.

**Decisión.** Desempatar con dos preguntas, en este orden: ¿hay 8 GB de RAM dedicados al backend? ¿quién lo opera? Con ≥8 GB y equipo sin práctica de SRE, perfil B (SigNoz). Con hardware apretado, o necesidad de profiling, perfil A (LGTM). El criterio se aplica una vez y se registra.

**Alternativas.** ELK/OpenSearch (descartado por recursos, doc 01 sección 11); SaaS (descartado por la restricción de licencias del proyecto).

**Consecuencias.** El desempate es objetivo y no eterno. Migrar entre perfiles cuesta días porque el 80% del trabajo es OTel, pero **no es gratis**: dashboards, reglas de alerta y retención se reconstruyen, porque el esquema de datos cambia.

### ADR-004 — Ubicación del backend: on-premise frente a AWS

**Contexto.** El backend puede vivir en la VM on-premise o en AWS. La intuición dice "AWS porque es donde está producción". La factura dice otra cosa: la telemetría de las VMs de AWS hacia un backend on-premise es **salida a internet**, y sale cara.

**Decisión.** Backend **on-premise** si hay hardware, porque el volumen de telemetría es la variable que manda. Si el backend va en AWS, los agents de AWS envían **dentro de la misma región** (sin costo de salida) y solo el on-premise cruza internet, donde el tráfico es de entrada y por tanto no se factura.

**Alternativas.**
- Backend en AWS recibiendo todo desde on-premise: el tráfico de on-prem hacia AWS es entrada, pero el NAT y el procesamiento asociado sí tienen costo, y las consultas y backups hacia fuera vuelven a generar salida.
- Backend en AWS con todo en la misma región: válido si la mayor parte de la telemetría nace en AWS.
- Backend como servicio gestionado: fuera de alcance por licencias.

**Consecuencias.** Con un backend on-premise el costo de red es ≈0 y el riesgo se traslada al hardware y a la energía. Con backend en AWS, el orden de magnitud del costo de salida por telemetría es ≈0,09 USD/GB (tarifa pública de referencia; **confirmar el precio vigente de tu región**, cambia por región y por tipo de tráfico). Es decir: ≈50 GB/día de telemetría saliendo de AWS son ≈1,5 TB al mes, ≈135 USD/mes solo en transferencia — más que la VM del backend. Con backend en la misma región, ese costo desaparece y el número se vuelve irrelevante. La conclusión es contraintuitiva y por eso se registra: **la ubicación del backend la decide el costo de salida, no la cercanía a producción**.

### ADR-005 — Tail sampling en lugar de head sampling

**Contexto.** Al 100% de trazas, el almacenamiento crece linealmente con el tráfico y no con el valor. El head sampling decide en el origen, cuando todavía no se sabe si la request va a fallar.

**Decisión.** Tail sampling en el gateway: se conserva el 100% de las trazas con error y las que superan p95, y un 10–20% del resto (D10).

**Alternativas.**
- Head sampling probabilístico en el SDK: trivial de configurar, y descarta exactamente las trazas que importan con la misma probabilidad que las demás.
- Sampling por ruta: sesga el sistema hacia las rutas conocidas y deja ciego lo nuevo.
- Sin sampling: honesto hasta que llega la factura.

**Consecuencias.** Se conservan los errores y las lentas, que es el objetivo. A cambio: el tail sampling **espera** a que la traza se complete, así que consume RAM en el gateway y añade latencia al export; y exige que todos los spans de una misma traza lleguen al mismo gateway. Con un único gateway eso se cumple por construcción. **Si algún día hay más de uno, hará falta load-balancing por `trace_id`**, y ese día hay que recordarlo antes de escalar horizontalmente.

### ADR-006 — Loki en lugar de OpenSearch

**Contexto.** Nueve servicios a esta escala generan pocos GB de logs al día. OpenSearch resuelve búsqueda full-text mejor que nadie y cuesta, en RAM y en operación, como un clúster de tres nodos.

**Decisión.** Logs en Loki cuando el perfil es A y en ClickHouse cuando el perfil es B. **Ningún despliegue de OpenSearch/ELK en esta escala.**

**Alternativas.**
- OpenSearch/ELK: mejor búsqueda de texto libre, mínimo realista de 24–40 GB de RAM (doc 01).
- CloudWatch Logs: cero operación, costo por ingesta y consulta que crece con el volumen.
- S3 + Athena: baratísimo para análisis batch, inútil para investigar un incidente en caliente.

**Consecuencias.** Costo y RAM bajos, y retención larga sin drama. A cambio: se indexan **labels, no contenido**, así que la búsqueda de texto libre es más limitada y menos amable que un grep. Eso obliga a disciplina: `trace_id` y `service.name` como campos consultables, y un vocabulario de logs acordado. El ADR-007 no es una recomendación aparte: es la condición que hace viable este.

### ADR-007 — `trace_id` en logs como requisito no negociable

**Contexto.** D6. Sin correlación, el diagnóstico consiste en abrir dos pestañas y adivinar mirando timestamps.

**Decisión.** Un servicio **no se considera en producción observado** si sus logs no llevan `trace_id`. Es criterio de aceptación de despliegue, no una mejora pendiente.

**Alternativas.**
- Correlación por timestamp: frágil y ambigua en cuanto hay dos requests en el mismo milisegundo.
- `request_id` propio: funciona dentro de un servicio y muere en el primero que llama a otro.
- Correlación manual por usuario y hora: es lo que se hace hoy y es lo que se quiere eliminar.

**Consecuencias.** Un clic de la traza al log y el tiempo de diagnóstico baja de forma medible. A cambio: obliga a un logger común y a propagar contexto asíncrono en los cuatro lenguajes; los dos puntos frágiles son Python (contextvars en workers) y Next.js (runtime edge, donde el contexto no viaja solo). Presupuéstalo como trabajo de la fase 2, no como detalle de implementación.

### Árbol de decisión global

**Qué muestra:** cómo se encadenan los siete ADR en una sola ruta de decisión.

```mermaid
flowchart TD
    S["Decisión de observabilidad"] --> A1["ADR-001<br/>OTel y OTLP"]
    A1 --> A2["ADR-002<br/>push al gateway"]
    A2 --> Q1{"¿8 GB libres<br/>para el backend?"}
    Q1 -->|No| PA["Perfil A LGTM<br/>ADR-003"]
    Q1 -->|Sí| Q2{"¿Equipo con<br/>práctica SRE?"}
    Q2 -->|Sí| PA
    Q2 -->|No| PB["Perfil B SigNoz<br/>ADR-003"]
    PA --> Q3{"¿Telemetría de más<br/>de 20 GB por día?"}
    PB --> Q3
    Q3 -->|Sí| ON["Backend on-prem<br/>ADR-004"]
    Q3 -->|No| AW["Backend en AWS<br/>misma región ADR-004"]
    ON --> A5["Tail sampling en gateway<br/>ADR-005"]
    AW --> A5
    A5 --> A6["Logs en Loki o ClickHouse<br/>ADR-006"]
    A6 --> A7["trace_id obligatorio<br/>ADR-007"]
```

**Qué implica:** los dos primeros ADR no tienen alternativa en este proyecto; los otros cinco son decisiones con bifurcación real y deben quedar registradas con fecha y responsable. El umbral de 20 GB/día es una heurística declarada, no una medición: por debajo de ese volumen el costo de salida rara vez supera el costo de operar hardware propio.

---

## 5. Riesgos

**Probabilidad** e **impacto** son cualitativos (alta, media, baja) y reflejan juicio experto sobre este proyecto, no estadística. Los dueños son **roles**, no personas: asígnalos con nombre el día que arranca la fase 1, o el riesgo no tiene dueño.

| Riesgo | Prob. | Impacto | Señal temprana | Mitigación | Dueño |
|--------|:-----:|:-------:|----------------|------------|-------|
| **Cardinalidad descontrolada** | Alta | Alto | Series activas suben >30% semana a semana sin servicio nuevo; dashboard que tarda cada vez más; OOM del motor de métricas | D9 aplicado en code review; revisión semanal del top-10 de series por label; `metric_relabel_configs` que descartan labels; límite de series en el gateway | Quien opera el backend |
| **Costo de egress** | Media | Alto | Línea de "Data Transfer" creciendo mes a mes; collector con cola llena y reintentos | Backend on-prem o in-region (ADR-004); compresión; filtrar en el agent antes de enviar; medir GB/día desde la fase 1 | Responsable de costos |
| **Equipo sin tiempo** | Alta | Alto | Una fase lleva más de 3 semanas; nadie abre el dashboard en dos semanas seguidas | Fases de 2 semanas con criterio de salida; un solo servicio piloto por fase; horas protegidas en el calendario, no "cuando haya espacio" | Tech lead |
| **Collector caído** | Media | Medio | Hueco en las series; alerta de "no data"; logs que dejan de llegar sin error visible | `memory_limiter` + `batch` + `sending_queue`; agent como servicio con reinicio automático; métricas propias del collector; alerta por ausencia de datos, no por error | Plataforma |
| **Backend mal dimensionado** | Media | Alto | **Sobredimensionado:** CPU <20% constante y RAM ociosa. **Subdimensionado:** consultas >10 s, OOMKilled, ingesta rechazada con 429 | Arrancar en el mínimo oficial (4 GB en Docker standalone), medir 30 días antes de escalar; escalar vertical antes que horizontal; aplicar retención y límites de cardinalidad antes de añadir RAM | Plataforma |
| **Dependencia de una sola persona** | Alta | Alto | Los cambios solo los hace una persona; el ritual semanal se salta cuando esa persona está de vacaciones | Infra como código en Git, ADR escritos, runbooks, rotación obligatoria en el ritual semanal, segunda persona asignada a cada fase | Tech lead |
| **Retención sin límite** | Media | Medio | Disco del backend >70% y creciendo de forma monótona | Retención explícita por señal desde la fase 1; TTL nativo del motor; alerta de disco al 75% y al 85% | Plataforma |
| **Ruido de alertas** | Alta | Medio | Alguien silencia una alerta sin runbook; más de 5 alertas al día en horario laboral | Revisión semanal de alertas disparadas; regla de las tres apariciones — a la tercera, la alerta se arregla o se borra | On-call |

**Qué muestra:** dónde se concentra el riesgo real del programa.

```mermaid
quadrantChart
    title Probabilidad frente a impacto de los riesgos
    x-axis "Probabilidad baja" --> "Probabilidad alta"
    y-axis "Impacto bajo" --> "Impacto alto"
    quadrant-1 "Atender ya"
    quadrant-2 "Preparar plan"
    quadrant-3 "Aceptar"
    quadrant-4 "Vigilar"
    "Sin tiempo del equipo": [0.80, 0.88]
    "Una sola persona": [0.60, 0.90]
    "Cardinalidad": [0.72, 0.86]
    "Egress": [0.55, 0.78]
    "Mal dimensionado": [0.50, 0.62]
    "Collector caido": [0.45, 0.55]
    "Retencion": [0.65, 0.52]
    "Ruido de alertas": [0.70, 0.48]
```

**Qué implica:** tres riesgos del cuadrante superior derecho no son técnicos — tiempo, persona única y cardinalidad, que es un problema de disciplina más que de herramienta. Ninguno se mitiga comprando software; los tres se mitigan con proceso y con criterios de salida que no se negocian.

---

## 6. Anti-patrones

Diez formas conocidas de arruinar el proyecto. Cada una con cómo se reconoce, por qué duele y qué hacer en su lugar.

### 6.1 Etiquetar `user_id` en métricas

- **Se ve así:** un contador de requests con `user_id="12345"` "para poder filtrar por usuario". Al mes hay 20 000 series nuevas.
- **Por qué duele:** es la causa número uno de caída de un Prometheus en producción (D9). La cardinalidad se multiplica por cada label de alta entropía y el motor de métricas se queda sin memoria antes de quedarse sin disco.
- **En su lugar:** el `user_id` va **en logs y trazas**, que están hechos para eso. En métricas se agrega: total por servicio, por endpoint normalizado, por código de estado.

### 6.2 Instrumentar todo a mano

- **Se ve así:** un `span.start()` y `span.end()` en cada método de cada servicio, con nombres inconsistentes y spans que nadie termina.
- **Por qué duele:** la instrumentación manual no escala al número de servicios y envejece mal: cada refactor rompe spans, y nadie los arregla porque no hay test que lo detecte.
- **En su lugar:** auto-instrumentación primero, spans manuales solo en las 2–3 operaciones que el equipo discute cada semana. Regla: un span manual debe tener una pregunta asignada.

### 6.3 Un solo entorno

- **Se ve así:** la observabilidad solo existe en producción, porque "en staging no hay tráfico que valga la pena".
- **Por qué duele:** no se puede probar una alerta, un runbook, un muestreo ni una migración de esquema sin arriesgar producción. Y la primera vez que se prueba el tail sampling es durante un incidente.
- **En su lugar:** staging con el mismo pipeline y el mismo collector, aunque el volumen sea 1%. Las alertas se prueban ahí; los errores se inyectan ahí.

### 6.4 Alertas sin runbook

- **Se ve así:** una alerta que dice "error rate alto en orders-service" y nadie sabe si eso es reiniciar, escalar o llamar a alguien.
- **Por qué duele:** el on-call improvisa a las 3 a.m. con la peor información posible. La alerta transfiere ansiedad, no información.
- **En su lugar:** una página por alerta con tres cosas: qué significa, cómo confirmar, qué hacer primero. Si no se puede escribir, la alerta todavía no está lista.

### 6.5 Dashboard por vanidad

- **Se ve así:** doce paneles con números grandes que suben, capturas para la presentación trimestral, y cero enlaces a trazas o logs.
- **Por qué duele:** un dashboard que nadie usa para decidir consume mantenimiento y credibilidad. Cuando aparece un incidente real, nadie sabe qué panel mirar.
- **En su lugar:** dashboards RED por servicio, con el mismo orden en todos, y enlace directo a la consulta de trazas. Un panel que no cambia ninguna decisión se borra.

### 6.6 Retención infinita

- **Se ve así:** "guardemos todo por si acaso", hasta que el disco se llena un viernes.
- **Por qué duele:** el 95% de la telemetría de más de 14 días nunca se consulta, pero cuesta disco, backup y tiempo de restauración todos los días. Y un backend lleno deja de ingerir: se pierde también lo reciente.
- **En su lugar:** retención explícita por señal (logs 7–14 días calientes, métricas 30–90, trazas 7–30), con la regla escrita y revisada cada trimestre.

### 6.7 Muestrear todo al 100%

- **Se ve así:** "no queremos perdernos nada", y el almacenamiento de trazas crece al ritmo del tráfico.
- **Por qué duele:** el costo crece con la carga y no con el valor. El 100% de trazas sanas es el dato menos útil del sistema y el más caro.
- **En su lugar:** tail sampling con 100% de errores y lentas, 10–20% del resto, verificado con un error provocado (D10, ADR-005).

### 6.8 Comprar APM comercial por impaciencia

- **Se ve así:** en la semana tres, cuando falta el primer dashboard, aparece la propuesta de firmar un SaaS "para no perder tiempo".
- **Por qué duele:** resuelve el síntoma — velocidad de instalación — y crea el problema — costo por host y por GB, y lock-in justo cuando la instrumentación ya es portable. Además contradice la restricción de licencias del proyecto.
- **En su lugar:** terminar F1 y F2 con OTel. Si aun así hace falta un SaaS, se conecta por OTLP sin reescribir nada: esa es precisamente la razón de D2.

### 6.9 Logs como fuente de alertas

- **Se ve así:** una regla que cuenta líneas con la palabra "ERROR" en el log y alerta cuando supera un umbral.
- **Por qué duele:** es caro de consultar, frágil ante un cambio de mensaje y ruidoso, porque los logs incluyen errores esperados.
- **En su lugar:** alertar sobre métricas derivadas de la instrumentación — tasa de error por código HTTP, latencia p95 — y usar los logs para el diagnóstico, no para la detección.

### 6.10 Probes sintéticos que no usan el camino real

- **Se ve así:** un chequeo a `/health` que devuelve 200 siempre porque solo comprueba que el proceso vive.
- **Por qué duele:** da una falsa sensación de cobertura. El servicio "está sano" mientras la base de datos está caída y los usuarios ven errores.
- **En su lugar:** tres capas explícitas (D13): `/health` para el proceso, probes sintéticos sobre endpoints reales con datos de prueba, y status page para la comunicación.

---

## 7. Checklist de "listo para producción"

Un servicio puede recibir tráfico de producción solo si todas las casillas están marcadas. Cada casilla incluye cómo se verifica, porque una casilla que no se puede comprobar es una opinión.

- [ ] `service.name`, `service.namespace` y `deployment.environment` presentes en logs, métricas y trazas — *verificación: consulta por los tres atributos devuelve datos.*
- [ ] Logs en JSON con `trace_id` en cada línea — *verificación: cero líneas no-JSON en las últimas 24 h.*
- [ ] `/health` y `/ready` respondiendo, con la dependencia crítica incluida en readiness — *verificación: detener la base de datos en staging y ver el readiness en rojo.*
- [ ] Alerta de tasa de error y alerta de latencia p95, ambas con runbook y dueño — *verificación: enlace al runbook desde la propia alerta.*
- [ ] Retención definida para las tres señales del servicio — *verificación: la política está en el repositorio, no en la cabeza de alguien.*
- [ ] Cero labels de alta cardinalidad en métricas — *verificación: revisión del diff del PR de instrumentación.*
- [ ] Muestreo configurado y probado con un error provocado — *verificación: la traza del error existe en el backend.*
- [ ] Backup del backend probado con **restauración**, no solo con volcado — *verificación: restaurar en un entorno limpio y consultar los últimos 7 días.*
- [ ] Costo mensual del servicio visible en el dashboard de costos — *verificación: aparece en el top de la consulta de CUR.*
- [ ] Un servicio nuevo del mismo stack se instrumenta en menos de una hora sin tocar el backend — *verificación: cronometrado, una vez.*

---

## 8. Qué NO hacer el primer trimestre

- **No instalar los ocho componentes del perfil A "por completitud".** Se instala lo que responde una pregunta que ya existió.
- **No instrumentar los treinta servicios.** Dos, elegidos por dolor: el que más incidentes causa y el que más ingresa.
- **No migrar a un SaaS ni firmar un APM comercial.** La instrumentación tiene que ser portable primero; la decisión se toma con datos propios.
- **No construir un dashboard por servicio.** Un dashboard RED por tipo de servicio, con enlaces.
- **No definir SLOs antes de tener 30 días de métricas estables.** Un SLO sobre una serie que se reinicia cada semana es teatro.
- **No habilitar session replay ni grabación de frontend.** Costo y superficie de datos personales sin retorno demostrado.
- **No habilitar profiling en producción antes de tener trazas funcionando.** Primero saber dónde duele, después mirar la función.
- **No comprar hardware antes de medir 30 días.** El mínimo oficial es el punto de partida, no la compra final.
- **No abrir puertos de entrada hacia on-premise para "simplificar".** El push existe por una razón de red, no por moda.

---

## 9. KPIs de éxito de la observabilidad

Objetivos internos, definidos contra la línea base que se mide en la fase 1. **No son benchmarks de industria**: son metas de este proyecto, revisables cada trimestre.

| KPI | Definición operativa | Objetivo a 6 meses | Cómo se mide | Frecuencia |
|-----|----------------------|--------------------|--------------|:----------:|
| **MTTD** | Tiempo entre el primer síntoma y la alerta | < 5 min para fallas con alerta; < 24 h para degradaciones sin alerta | Restar marca de la alerta y marca del primer evento en telemetría | Mensual |
| **MTTR** | Tiempo entre la alerta y el servicio restablecido | < 45 min en la mediana | Registro del incidente, campo de cierre | Mensual |
| **% servicios instrumentados** | Servicios en producción con los 3 entregables de F1–F3 | 100% de los de producción | Inventario contra checklist de la sección 7 | Mensual |
| **% incidentes diagnosticados solo con telemetría** | Incidentes resueltos sin SSH ni acceso a la VM | ≥ 70% | Campo obligatorio en el post-mortem | Trimestral |
| **Costo mensual por servicio** | Gasto total de observabilidad dividido entre servicios instrumentados | Estable o decreciente mientras crece el número de servicios | CUR más costos de la VM del backend | Mensual |

**Por qué estos cinco y no veinte.** MTTD y MTTR miden el resultado; los otros tres miden la sostenibilidad. Un programa con buen MTTD y costo por servicio creciente es un programa que se va a cancelar.

---

## 10. Rituales del equipo

La observabilidad no se degrada por falta de herramientas, se degrada por falta de costumbre. Cuatro rituales, con duración fija y salida concreta.

| Cadencia | Duración | Quiénes | Salida esperada |
|----------|:--------:|---------|-----------------|
| **Diario** | 10 min | On-call y quien esté de guardia secundaria | Alertas abiertas con dueño asignado; silencios justificados por escrito |
| **Semanal** | 30 min | Equipo completo | Top-3 de series por cardinalidad; alertas que dispararon de más; dashboards que nadie abrió |
| **Mensual** | 45 min | Tech lead y responsable de costos | Costo por servicio; error budget de cada SLO; ajuste de retención o muestreo |
| **Trimestral** | 90 min | Equipo completo | KPIs de la sección 9; ADR nuevos o revisados; tasas de muestreo; plan de la siguiente fase |

**Qué muestra:** cómo se distribuyen los rituales en el tiempo de un trimestre.

```mermaid
timeline
    title Rituales de observabilidad
    section Diario
        Triage : 10 min de alertas abiertas con dueño asignado
    section Semanal
        Revision : 30 min de cardinalidad, ruido y dashboards muertos
    section Mensual
        Costo y SLO : 45 min de gasto por servicio y error budget
    section Trimestral
        Retrospectiva : 90 min de KPIs, ADRs y tasas de muestreo
```

**Qué implica:** el ritual semanal es el único no negociable. Es donde se corrige la cardinalidad antes de que tumbe el backend y donde se borran las alertas que nadie atiende. Los otros tres pueden moverse de fecha; ese no.

---

## 11. Siguiente paso concreto

La primera acción de la fase 1 es **una**: reservar el hardware y levantar el backend en el mínimo oficial. Nada más. El primer día no se instrumenta ninguna aplicación.

**Checklist del día 1**

1. Decidir perfil A o B con el árbol del doc 01 y **escribir la decisión con fecha y responsable** (es el ADR-003 aplicado).
2. Reservar la VM: 4 vCPU / 8 GB como punto de partida; 4 GB es el mínimo oficial de SigNoz en Docker standalone, y 8 GB la zona cómoda. No compres más antes de medir.
3. Desplegar el backend con volumen persistente y política de reinicio, siguiendo la documentación oficial de la versión que instales.
4. Verificar que el receptor OTLP responde antes de configurar nada más:

```bash
# Un codigo HTTP significa que el endpoint existe; un error de conexion significa que no.
curl -s -o /dev/null -w "%{http_code}\n" http://BACKEND:4318/v1/traces
```

5. Desplegar el primer collector **agent** en un host no crítico, con el esquema mínimo de abajo.
6. Comprobar que ese host aparece en el backend con CPU, memoria, disco y red. Ese es el criterio de salida de la fase, en pequeño.

```yaml
# Esquema minimo de un agent. Verifica los nombres de los procesadores
# contra la documentacion de TU version del Collector: han cambiado entre versiones.
receivers:
  otlp:
    protocols:
      grpc: { endpoint: 0.0.0.0:4317 }
      http: { endpoint: 0.0.0.0:4318 }
processors:
  memory_limiter: { check_interval: 1s, limit_percentage: 75 }
  batch: {}
exporters:
  otlp:
    endpoint: "gateway.interno:4317"
    tls: { insecure: true }   # solo dentro de la red privada
service:
  pipelines:
    traces:
      receivers: [otlp]
      processors: [memory_limiter, batch]
      exporters: [otlp]
```

**Qué muestra:** la secuencia del primer día, de la decisión al primer dato visible.

```mermaid
sequenceDiagram
    participant D as Desarrollador
    participant G as Gateway
    participant A as Host piloto
    participant B as Backend
    D->>G: desplegar el collector gateway
    D->>A: instalar el collector agent
    A->>G: exportar metricas de host
    G->>B: reenviar por OTLP
    D->>B: consultar el host piloto
    B-->>D: series de CPU, memoria y disco
    D->>D: escribir el criterio de salida
```

**Qué implica:** si el paso 6 falla, no hay fase 1, y casi siempre falla por lo mismo: el agent apunta a un nombre que no resuelve o el puerto está cerrado. Verifica resolución de DNS y conectividad **antes** de depurar configuración de Collector.

---

## 12. Límites de este documento

Lo que **no** sé con certeza y no debe leerse como medido:

- **Volumen real de telemetría.** No conozco el número de servicios en producción, ni los GB/día, ni el tráfico por servicio. Todas las fases y esfuerzos son proyecciones bajo el supuesto declarado en la sección 2. El umbral de 20 GB/día del ADR-004 es una heurística.
- **Precios de AWS.** La cifra de ≈0,09 USD/GB es una tarifa pública de referencia, no una cotización. Cambia por región, por tipo de tráfico y por acuerdos. Verifica en la calculadora de AWS antes de decidir la ubicación del backend.
- **Rendimiento de SigNoz a tu volumen.** El doc 01 cita mínimos oficiales de instalación; no hay aquí una medición propia de latencia de consulta con tus datos.
- **Fechas del `gantt`.** Son un ejemplo de secuencia con un inicio arbitrario, no un compromiso de calendario.
- **Dueños de riesgo y de ritual.** Son roles. La asignación nominal es una decisión del equipo y ocurre al arrancar la fase 1.

Siguiente lectura: `03-flujos-de-uso.md` para convertir estas fases en el trabajo diario del equipo.
