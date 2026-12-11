# Comparativa básica: LGTM vs SigNoz

> Versión condensada de la comparativa completa: [`raw/01-comparativa-plataformas.md`](raw/01-comparativa-plataformas.md). Aquí está lo necesario para decidir; el detalle técnico vive en la serie original.

## El punto de partida

Todos los servicios se instrumentan con **OpenTelemetry** y exportan **OTLP**. El backend es intercambiable: elegir A o B no cambia una línea de código de las aplicaciones, solo la configuración del gateway.

| | **A · LGTM** | **B · SigNoz** |
|---|---|---|
| Componentes | Grafana + Prometheus + Loki + Tempo | SigNoz (core + UI) + ClickHouse + PostgreSQL + Keeper |
| Modelo | Modular: una pieza por señal | Todo-en-uno |
| Configuración inicial | 6–8 archivos YAML | Un compose; la UI queda lista |
| Operación diaria | Más piezas que actualizar | Tres servicios de datos |
| Cobertura APM | Buena, con correlación manual | Nativa: servicios, endpoints, excepciones |
| Profiling | Sí, añadiendo Pyroscope | Limitado |
| Libertad de reemplazo | Total, pieza por pieza | Atada al esquema de SigNoz |
| Mínimo de hardware | 4 vCPU / 8 GB / 100 GB SSD | 4 GB RAM en Docker; cómodo con 4 vCPU / 8–16 GB / 50–100 GB |
| Mejor para | Hardware justo o equipo con práctica SRE | Equipo pequeño que quiere valor rápido |

## Posicionamiento

```mermaid
quadrantChart
    title Esfuerzo operativo vs cobertura funcional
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

**Qué muestra:** SigNoz ofrece más cobertura con menos esfuerzo; ELK queda fuera de escala.
**Qué implica:** la única razón válida para elegir LGTM sobre SigNoz es el presupuesto de hardware, no la funcionalidad.

## Puntaje ponderado

Escala 1–5 por dimensión. Es juicio experto documentado, no un benchmark.

| Dimensión | Peso | A · LGTM | B · SigNoz |
|-----------|:----:|:--------:|:----------:|
| Cobertura de necesidades | 20% | 4 | **5** |
| Peso operativo | 20% | 3 | **4** |
| Configuración inicial | 15% | 3 | **5** |
| Consumo de recursos | 15% | **4** | 2 |
| Rendimiento de consulta | 10% | 4 | **5** |
| Soporte multilenguaje | 10% | **5** | **5** |
| Acceso y UX | 10% | 4 | **5** |
| **Resultado ponderado** | | **3.75** | **4.35** |

**Lectura:** con los pesos del blueprint gana B. Si el hardware manda, sube el peso de "consumo de recursos" al 30% y el orden se invierte. Esa es exactamente la pregunta que responde el laboratorio con datos propios.

## Árbol de decisión

```mermaid
flowchart TD
    RAM{"¿Hay ≥ 8 GB de RAM<br/>libres para el backend?"} -->|Sí| EQ{"¿Equipo con<br/>práctica SRE?"}
    RAM -->|No| A["Perfil A · LGTM"]
    EQ -->|No| B["Perfil B · SigNoz"]
    EQ -->|Sí| PROF{"¿Necesitas<br/>profiling de CPU?"}
    PROF -->|Sí| A
    PROF -->|No| B
```

**Qué muestra:** el hardware es la primera bifurcación; el perfil del equipo, la segunda.
**Qué implica:** la decisión es reversible. Ambas rutas comparten el 80% del trabajo (OpenTelemetry) y migrar de una a otra toma días, no meses.

## Diferencias que se notan en el día a día

| Tarea | A · LGTM | B · SigNoz |
|-------|----------|------------|
| Agregar un servicio nuevo | 2–4 h (registrar, dashboard y alerta a mano) | 30–60 min (descubrimiento y plantillas) |
| Investigar un error 500 | 2–3 saltos entre pestañas | 1 clic: traza → log → métrica |
| Ver excepciones | Solo por logs | Vista nativa |
| Alertas versionadas en Git | Nativo con Alertmanager | Posible, pero menos natural |
| Reemplazar una pieza | Cambias solo esa pieza | Cambias de producto |

## Cuándo no usar cada perfil

| Perfil | Evítalo si… |
|--------|-------------|
| A · LGTM | Nadie del equipo domina YAML, PromQL y retención de series |
| B · SigNoz | El backend tendría que convivir con las apps en una VM de 8 GB |
| C · ELK | Siempre, a esta escala: exige 3 nodos y 24–40 GB de RAM solo para arrancar |

## Qué dicen las mediciones

El protocolo y los hallazgos del laboratorio local están en [`raw/07-laboratorio-comparativo.md`](raw/07-laboratorio-comparativo.md). Hasta que la sección de resultados de ese documento esté cerrada con la corrida final de A, trata las cifras de recursos como **cualitativas**: el veredicto de esta guía es el puntaje ponderado de arriba.

## Siguiente lectura

- Cómo está montado todo: [`arquitectura.md`](arquitectura.md).
- Cómo instalarlo y ejecutarlo: [`instalacion.md`](instalacion.md).
