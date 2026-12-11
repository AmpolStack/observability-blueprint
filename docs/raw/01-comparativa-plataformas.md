# 01 — Comparativa de Plataformas de Observabilidad

Comparación de las tres rutas viables para este proyecto, sobre once dimensiones pedidas, más el flujo de trabajo diario de cada una.

**Conclusión al inicio:** con tus restricciones (open source, multilenguaje, calidad media, equipo pequeño), hay dos finalistas reales y una descartada.

| Perfil | Stack | Veredicto |
|--------|-------|-----------|
| **A** | LGTM modular (Grafana + Prometheus/VictoriaMetrics + Loki + Tempo) | Elegir si el hardware es escaso o si quieres máxima flexibilidad |
| **B** | SigNoz (todo-en-uno sobre ClickHouse) | **Recomendado** si dispones de ≈4 vCPU / 8–16 GB para el backend |
| **C** | ELK/OpenSearch + Jaeger + Prometheus | Descartado para esta escala |

---

## 1. Qué se está comparando

Cinco componentes conceptuales, idénticos en las tres rutas; cambia quién los provee y cuánto pesan.

```mermaid
flowchart LR
    subgraph Apps["Aplicaciones"]
        A1[NestJS]
        A2[Next.js]
        A3[ASP.NET C#]
        A4[Python]
    end
    A1 & A2 & A3 & A4 -->|OTLP| C[OTel Collector<br/>agent]
    C -->|OTLP/TLS| G[OTel Collector<br/>gateway]
    G --> L[(Logs)]
    G --> M[(Métricas)]
    G --> T[(Trazas)]
    L & M & T --> UI[UI única]
    UI --> AL[Alertas]
```

**Qué muestra:** el modelo mental común. Las apps nunca hablan con el backend; hablan con un collector.
**Qué implica:** cambiar de perfila A a B no requiere tocar una línea de código de aplicación. Solo se reconfigura el gateway.

---

## 2. Arquitectura de cada perfil

### Perfil A — LGTM modular

```mermaid
flowchart TB
    subgraph Host["VM del backend — 4 vCPU / 8 GB"]
        G[OTel Gateway] --> PR[Prometheus<br/>≈1.5 GB]
        G --> LO[Loki<br/>≈1 GB + disco]
        G --> TE[Tempo<br/>≈0.8 GB + S3]
        PR --> GR[Grafana<br/>≈0.3 GB]
        LO --> GR
        TE --> GR
        PR --> AM[Alertmanager<br/>≈0.1 GB]
        PY[Pyroscope<br/>opcional ≈0.5 GB] --> GR
    end
    NE[node_exporter + cAdvisor] --> PR
    BB[blackbox_exporter] --> PR
```

**Qué muestra:** seis a ocho procesos independientes, cada uno con su configuración.
**Qué implica:** máxima libertad de reemplazo por pieza, y máxima superficie de configuración.

### Perfil B — SigNoz

```mermaid
flowchart TB
    subgraph Host["VM del backend — 4 vCPU / 8-16 GB"]
        G[SigNoz Collector] --> CORE[SigNoz Core<br/>≈2-4 GB]
        CORE --> CH[(ClickHouse<br/>≈4-8 GB + disco)]
        CORE --> PG[(PostgreSQL<br/>≈0.5 GB)]
        CORE --> UI[UI unificada<br/>APM + logs + trazas]
        UI --> AL[Alertas nativas]
    end
    NE[node_exporter] --> G
    BB[blackbox_exporter] --> G
```

**Qué muestra:** tres servicios de datos y un binario que lo unifica.
**Qué implica:** menos piezas que operar, pero ClickHouse exige disco con IOPS decentes y no perdona la falta de RAM.

### Perfil C — ELK / OpenSearch + Jaeger

```mermaid
flowchart TB
    subgraph Cluster["Cluster mínimo realista — 3 nodos"]
        N1[OpenSearch data<br/>8-16 GB] 
        N2[OpenSearch data<br/>8-16 GB]
        N3[OpenSearch master + Kibana<br/>8 GB]
    end
    G[OTel / Filebeat] --> N1 & N2
    J[Jaeger + Elasticsearch propio] --> N1
    N1 & N2 & N3 --> KB[Kibana]
```

**Qué muestra:** un clúster de tres máquinas como mínimo operativo serio.
**Qué implica:** ~24–40 GB de RAM solo para arrancar. Inviable en tu infra actual sin una inversión desproporcionada.

---

## 3. Posicionamiento: esfuerzo operativo vs cobertura

```mermaid
quadrantChart
    title Esfuerzo operativo (eje X) vs cobertura funcional (eje Y)
    x-axis "Bajo esfuerzo" --> "Alto esfuerzo"
    y-axis "Baja cobertura" --> "Alta cobertura"
    quadrant-1 "Sobredimensionado"
    quadrant-2 "Zona óptima"
    quadrant-3 "Base mínima"
    quadrant-4 "Trampa operativa"
    "SigNoz": [0.30, 0.88]
    "LGTM modular": [0.62, 0.76]
    "ELK + Jaeger": [0.90, 0.62]
    "Uptime Kuma": [0.08, 0.18]
```

**Qué muestra:** SigNoz ofrece más cobertura con menos esfuerzo; ELK ofrece menos cobertura con más esfuerzo.
**Qué implica:** la única razón válida para elegir LGTM sobre SigNoz es el presupuesto de hardware, no la funcionalidad.

---

## 4. Matriz de dimensiones

Escala 1–5. Es **juicio experto documentado**, no benchmark. El perfil C se puntúa contra el requisito de "clúster realista", no contra un despliegue de juguete.

| Dimensión | A · LGTM | B · SigNoz | C · ELK | Comentario |
|-----------|:--------:|:----------:|:-------:|------------|
| Rendimiento de consulta | 4 | 5 | 3 | ClickHouse gana en agregaciones sobre volumen alto; PromQL es excelente pero limitado a series |
| Facilidad de configuración inicial | 3 | **5** | 2 | A requiere 6–8 archivos de config; B es un `compose up`; C es un proyecto en sí mismo |
| Sencillez de operación diaria | 3 | **4** | 1 | A: muchos procesos que actualizar. B: tres. C: JVM, índices, shards, GC |
| Peso operativo (upgrades, backups) | 3 | **4** | 1 | Backup de ClickHouse es más simple que snapshots coordinados de ES |
| Cobertura de necesidades | 4 | **5** | 4 | Ver sección 5 |
| Acceso a herramientas (UI, API, query) | 4 | **5** | 3 | Grafana: potente y fragmentado. SigNoz: APM integrado tipo Datadog. Kibana: potente, lento |
| Necesidades computacionales | 4 | 2 | 1 | 5 = ligero. Ver sección 6 |
| Consumo de recursos | 4 | 2 | 1 | Con ≈ valores en sección 7 |
| Soporte multilenguaje / ecosistema | **5** | **5** | 4 | Las tres consumen OTLP; el diferenciador es la calidad del SDK, que es idéntica: OTel |
| Extensibilidad / no lock-in | **5** | 4 | 4 | A permite cambiar cualquier pieza; B te ata a su esquema de datos |
| Madurez de la comunidad | 5 | 4 | **5** | Grafana y Elastic son enormes; SigNoz crece rápido |
| **Ponderado** | **3.75** | **4.35** | **2.45** | Pesos en sección 8 |

### Lectura en una frase por dimensión

- **Rendimiento:** con <50 servicios y <100 GB/día de telemetría, las tres sobran. La diferencia aparece al consultar 30 días de logs.
- **Configuración inicial:** SigNoz te da valor en una tarde. LGTM en dos o tres días. ELK en semanas.
- **Peso operativo:** cada componente adicional es un upgrade que se puede romper. LGTM tiene 7 oportunidades de romperse por release; SigNoz, 3.
- **Cobertura:** solo SigNoz trae vista de excepciones y latencia por endpoint sin trabajo extra.
- **Acceso:** Grafana es más potente como *visor*; SigNoz es mejor como *herramienta de diagnóstico*.
- **Computacional:** la diferencia real es RAM. A entra en 8 GB; B pide 8–16 GB para estar cómodo.
- **Multilenguaje:** empate técnico. OTel resuelve los cuatro lenguajes igual en ambos.
- **Extensibilidad:** si mañana AWS te obliga a algo específico, en A cambias una pieza; en B cambias de producto.

---

## 5. Cuota de necesidades: cobertura por requisito

Tus seis requisitos originales, más los tres que añadiste después.

| # | Necesidad | A · LGTM | B · SigNoz | C · ELK | Nota |
|---|-----------|:--------:|:----------:|:-------:|------|
| 1 | Logs de aplicaciones | ✅ Loki | ✅ Nativo | ✅ Nativo | Loki indexa labels; ELK indexa contenido (mejor búsqueda, mucho más costo) |
| 2 | Telemetría de infraestructura | ✅ node_exporter + cAdvisor | ✅ Vía collector | ✅ Metricbeat | Igual en A y B: es OTel/prometheus, no la plataforma |
| 3 | Métricas de negocio y app | ✅ Prometheus | ✅ Nativo | ✅ | |
| 4 | Trazas distribuidas | ✅ Tempo | ✅ Nativo | ⚠️ Jaeger aparte | En C son dos productos que sincronizar |
| 5 | Rendimiento (profiling) | ✅ Pyroscope | ⚠️ Limitado | ❌ | Flamegraphs requieren pieza extra en A; B no lo cubre bien |
| 6 | Estado de aplicaciones / health | ✅ blackbox + Uptime Kuma | ✅ + Uptime Kuma | ✅ | Uptime Kuma se añade en las tres: da la status page |
| 7 | Estado de servicios AWS | ✅ YACE | ✅ YACE / receptor AWS | ✅ | Idéntico: es un exporter |
| 8 | Consumo y gasto (costos) | ✅ CUR→Athena | ✅ CUR→Athena | ✅ | Idéntico |
| 9 | Causas de caída | ✅ Requiere correlación manual | ✅ Correlación integrada | ⚠️ | Depende de `trace_id` en logs en las tres |

**Lectura:** el 60% de la cobertura no la da el backend, la da OpenTelemetry. La elección A/B solo mueve las filas 4, 5 y 9.

---

## 6. Necesidades de máquina virtual

Requisito mínimo para el backend central, en un solo nodo.

| Perfil | vCPU | RAM | Disco | Tipo AWS sugerido | Nota |
|--------|:----:|:---:|:-----:|-------------------|------|
| A · LGTM | 4 | 8 GB | 100 GB SSD | `t3.xlarge` / `t4g.xlarge` | Disco crece con retención; Tempo puede ir a S3 y bajarlo a 50 GB |
| B · SigNoz | 4 | 8–16 GB | 50–100 GB SSD | `t3.xlarge` / `t4g.xlarge` | **Mínimo oficial Docker: 4 GB.** 8 GB es la zona cómoda. ClickHouse necesita IOPS |
| C · ELK | 8+ | 24–40 GB | 200 GB+ | 3 nodos `m5.xlarge` | No es un solo nodo |

### Escala de SigNoz según despliegue (cifras oficiales)

| Escenario | vCPU | RAM | Fuente |
|-----------|:----:|:---:|--------|
| Docker standalone (mínimo) | 2 | **4 GB** | Documentación oficial de instalación |
| Kubernetes (mínimo) | 4 | 8 GB | Documentación oficial de instalación |
| Producción HA (referencia) | ≈56 | ≈152 GB | Planificación de capacidad: 5 componentes, 10 pods |

La última fila es la que asusta y no aplica aquí. Es para alta disponibilidad con millones de series.

---

## 7. Consumo de recursos por componente (≈ estimado)

```mermaid
pie showData
    title Perfil A — reparto de RAM en 8 GB
    "Prometheus" : 1.5
    "Loki" : 1.0
    "Tempo" : 0.8
    "Grafana" : 0.3
    "Alertmanager" : 0.1
    "SO y margen" : 2.3
```

```mermaid
pie showData
    title Perfil B — reparto de RAM en 12 GB
    "ClickHouse" : 6
    "SigNoz Core" : 3
    "PostgreSQL" : 0.5
    "SO y margen" : 2.5
```

**Qué muestran:** en A el gasto está repartido y es fácil de recortar; en B está concentrado en ClickHouse.
**Qué implica:** en B no puedes "apagar una pieza" para ahorrar. En A sí.

| Componente | RAM típica | Nota |
|------------|:----------:|------|
| OTel Collector (agent) | 100–200 MB | Por host; escala con throughput |
| OTel Collector (gateway) | 0.5–2 GB | Tail sampling consume más |
| Prometheus | 1–2 GB | ≈2–3 KB por serie activa |
| VictoriaMetrics | 0.5–1.5 GB | Alternativa si superas ~1M series |
| Loki | 1 GB | Más disco que RAM; S3 opcional |
| Tempo | 0.5–1 GB | Stateless, barato |
| Grafana | 0.3 GB | |
| ClickHouse | 4–8 GB | El costo real de SigNoz |
| OpenSearch (nodo) | 8–16 GB | JVM heap = 50% de RAM |

---

## 8. Ponderación usada

| Criterio | Peso | Justificación |
|----------|:----:|---------------|
| Cobertura de necesidades | 20% | Es el objetivo declarado |
| Peso operativo | 20% | Equipo pequeño; cada pieza extra cuesta mantenimiento |
| Configuración inicial | 15% | Tiempo hasta el primer valor |
| Consumo de recursos | 15% | Hardware limitado en on-prem |
| Rendimiento de consulta | 10% | Suficiente en las tres a esta escala |
| Soporte multilenguaje | 10% | Empate por OTel, pero pesa |
| Acceso y UX | 10% | Afecta la adopción real del equipo |

Ajusta los pesos si tu realidad difiere. **Si el hardware manda**, sube "consumo de recursos" a 30% y el resultado invierte el orden entre A y B.

---

## 9. Árbol de decisión

```mermaid
flowchart TD
    S[¿Cuánta RAM libre tienes<br/>para el backend central?] --> A{≥ 8 GB<br/>dedicados}
    A -->|Sí| B{¿Quién opera esto?}
    A -->|No| C[Perfil A<br/>LGTM modular]
    B -->|Equipo pequeño<br/>sin DevOps dedicado| D[Perfil B<br/>SigNoz]
    B -->|Equipo con<br/>práctica de SRE| E{¿Necesitas<br/>profiling de CPU?}
    E -->|Sí| C
    E -->|No| D
    C --> F[+ Uptime Kuma<br/>+ blackbox_exporter]
    D --> F
    F --> G[+ YACE + CUR<br/>para AWS]
```

**Qué muestra:** el hardware es la primera bifurcación; el perfil del equipo, la segunda.
**Qué implica:** ninguna decisión es irreversible. Ambas rutas comparten el 80% del trabajo (OTel) y la migración entre ellas es de días, no de meses.

---

## 10. Comparativa de flujos de uso

Los cuatro flujos que el equipo repetirá cada semana.

### 10.1 Agregar un servicio nuevo

| Paso | A · LGTM | B · SigNoz |
|------|----------|------------|
| Instrumentar | SDK OTel del lenguaje | Idéntico |
| Configurar destino | `OTEL_EXPORTER_OTLP_ENDPOINT` | Idéntico |
| Registrar en el backend | Rediscover en Prometheus o `file_sd` | Automático |
| Crear dashboard | Importar o escribir JSON | Automático + plantillas |
| Definir alerta | Escribir regla PromQL | UI guiada |
| **Tiempo realista** | **2–4 h** | **30–60 min** |

### 10.2 Investigar un error 500

```mermaid
sequenceDiagram
    participant U as Usuario
    participant G as Gateway
    participant T as Trazas
    participant L as Logs
    participant D as Dashboard
    U->>G: reporta 500 en /orders
    G->>D: ve tasa de error por endpoint
    D->>T: abre la traza fallida
    T->>T: identifica el span que falló
    T->>L: filtra por trace_id
    L->>D: devuelve logs de ese request
    D->>U: causa raíz
```

**Qué muestra:** el camino de diagnóstico es idéntico en A y B. Lo que cambia es cuántos clics y cuántas pestañas.
**Qué implica:** sin `trace_id` en los logs, este flujo se rompe en el penúltimo paso y el diagnóstico vuelve a ser manual en ambas plataformas.

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Del dashboard a la traza | 2–3 saltos entre pestañas | 1 clic |
| De la traza al log | Construir query LogQL con `trace_id` | Enlace directo |
| Vista de excepciones | No existe; se hace con logs | Nativa |
| **Sensación de uso** | Herramienta de datos | Herramienta de diagnóstico |

### 10.3 Alertar por degradación

| Aspecto | A · LGTM | B · SigNoz |
|---------|----------|------------|
| Motor | Alertmanager (estándar de facto) | Alertas nativas |
| Versionado en Git | Nativo | Limitado |
| Rutas y silencios | Muy potente | Suficiente |
| **Veredicto** | Mejor para flotas grandes | Mejor para empezar |

### 10.4 Revisar costo y capacidad

Idéntico en ambos: CUR en Athena, dashboards en Grafana o queries en SigNoz. No es criterio de decisión.

---

## 11. Cuándo NO usar cada perfil

| Perfil | No usarlo cuando |
|--------|------------------|
| A · LGTM | Tu equipo no tiene a nadie que sepa YAML, PromQL y retención de series |
| B · SigNoz | El backend tendría que convivir con los servicios en la misma VM de 8 GB |
| C · ELK | Siempre, en esta escala. Reconsidera solo si necesitas búsqueda full-text sobre petabytes |

---

## 12. Recomendación

1. **Elige B (SigNoz)** si puedes reservar ≈4 vCPU / 8–16 GB y 100 GB de SSD. Es el mejor retorno por hora invertida para un equipo pequeño.
2. **Elige A (LGTM)** si el hardware es apretado, si el on-prem ya está saturado, o si quieres la libertad de reemplazar piezas.
3. **En ambos casos**, añade `Uptime Kuma` (status page), `blackbox_exporter` (probes), `YACE` (AWS) y `Pyroscope` si el rendimiento es crítico.

Siguiente documento: `02-arquitectura-topologia.md` para el diseño de red y despliegue concreto.
