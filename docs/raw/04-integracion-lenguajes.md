# 04 — Integración por Lenguaje y Framework

Guías de instrumentación concretas para los cuatro lenguajes del stack, sobre el contrato común de `README.md` y las decisiones D1–D13.

**Conclusión al inicio:** los cuatro lenguajes se instrumentan con el mismo SDK estándar, exportan al mismo endpoint OTLP y comparten el mismo esquema de log. Lo único que cambia de verdad es **el orden de arranque**: dónde se inicializa el SDK respecto del framework. Si respetas ese orden y el esquema de log, el resto es copiar y ajustar nombres.

**Cómo usar este documento:** lee la sección 1 una vez (aplica a los cuatro lenguajes). Después ve directo a la sección de tu lenguaje. La sección 7 (`traceparent`) y la 8 (checklist) son obligatorias para todos.

---

## 1. Principios comunes

Estas reglas valen para NestJS, Next.js, ASP.NET y Python sin excepción. Si una guía de lenguaje las contradice, gana esta sección.

### 1.1 Resource attributes obligatorios

Toda señal (traza, métrica, log) debe llevar la identidad del servicio. Sin esto, el backend recibe datos anónimos y el diagnóstico se vuelve arqueología.

| Atributo | Obligatorio | Ejemplo | Por qué |
|----------|:-----------:|---------|---------|
| `service.name` | **Sí** (D7) | `orders-api` | Es el label sobre el que se calcula RED. Debe ser único por servicio desplegable |
| `service.namespace` | **Sí** (D7) | `commerce` | Agrupa servicios del mismo dominio. Evita colisiones de nombres entre equipos |
| `deployment.environment` | **Sí** (D7) | `prod` | Separa prod de staging en la misma base de datos |
| `service.version` | **Sí** (extensión de D7) | `1.8.3` o SHA corto | Sin versión no puedes comparar antes/después de un deploy |
| `service.instance.id` | Automático | `a1b2-...` | Lo genera el detector de recursos; no lo pongas a mano |

**Aviso de nomenclatura:** en las convenciones semánticas recientes el atributo `deployment.environment` fue renombrado a `deployment.environment.name` y el anterior quedó deprecado. D7 sigue siendo válido en la exigencia; durante la transición escribe **ambos** si tu backend tiene un esquema fijo. Verifica el nombre exacto en la versión de convenciones que traiga tu SDK antes de estandarizar.

Forma canónica del `service.name`: `<dominio>-<función>`, en minúsculas y con guiones. `orders-api`, `orders-worker`, `web-b2c`, `billing-api`. Nunca el nombre del repositorio ni el del hostname.

### 1.2 Convenciones semánticas: usar las de OTel, no inventar

Los atributos de span tienen nombres definidos por OTel. Inventarlos rompe los dashboards que el backend genera automáticamente.

| Concepto | Atributo correcto | Atributo que NO debes usar |
|----------|-------------------|----------------------------|
| Ruta HTTP | `http.route` | `path`, `url`, `endpoint` |
| Método | `http.request.method` | `method`, `verb` |
| Código de estado | `http.response.status_code` | `status`, `code` |
| Llamada saliente | `server.address`, `server.port` | `host`, `target` |
| Base de datos | `db.system`, `db.namespace`, `db.operation` | `database`, `query_type` |
| Mensajería | `messaging.system`, `messaging.destination.name` | `queue` |
| Error | `error.type` + evento `exception` | `error: true` como atributo |

Regla práctica: si el atributo empieza con un prefijo de dominio (`orders.*`, `tenant.*`), es tuyo y lo inventas tú, pero documentado en el repo. Si describe HTTP, base de datos o mensajería, es de OTel y ya existe.

### 1.3 Esquema de log JSON común

Los cuatro lenguajes escriben logs con la misma forma. Esto es lo que convierte "logs" en "logs correlacionados" (D6).

```json
{
  "timestamp": "2026-01-14T10:12:33.481Z",
  "level": "info",
  "message": "order created",
  "service.name": "orders-api",
  "service.namespace": "commerce",
  "deployment.environment": "prod",
  "service.version": "1.8.3",
  "trace_id": "4bf92f3577b34da6a3ce929d0e0e4736",
  "span_id": "00f067aa0ba902b7",
  "trace_flags": "01",
  "logger": "OrdersService",
  "http.request.method": "POST",
  "http.route": "/orders",
  "http.response.status_code": 201,
  "orders.channel": "mobile"
}
```

Reglas del esquema:

1. **JSON en una línea.** Un log multilínea rompe el parseo y multiplica el costo de ingesta.
2. **`timestamp` en RFC 3339 UTC con milisegundos.** No epoch, no hora local.
3. **`level` en minúsculas**: `debug`, `info`, `warn`, `error`, `fatal`.
4. **`trace_id` y `span_id` en hex sin prefijo `0x`.** Vacío o ausente si no hay span activo; nunca un valor inventado.
5. **Atributos de recurso repetidos en cada línea.** El collector los usa para enrutar y el backend para filtrar sin joins.
6. **Los atributos de OTel conservan su nombre.** Si el span dice `http.route`, el log dice `http.route`.

```mermaid
flowchart LR
    A["App<br/>log JSON a stdout"] --> B["Agente del SO<br/>vector / promtail / driver docker"]
    B --> C["OTel Collector<br/>agent"]
    C --> D["transform<br/>trace_id a TraceId"]
    C --> E["resource<br/>añade host y k8s"]
    D --> F["OTel Collector<br/>gateway"]
    E --> F
    F --> G["Loki o ClickHouse"]
    G --> H["UI<br/>salto desde la traza"]
```

**Qué muestra:** el log sale de la app como texto plano en stdout; la normalización ocurre en el collector, no en el código.
**Qué implica:** el modelo de datos de OTel nombra estos campos `TraceId` y `SpanId` en mayúscula. Normalízalo **una vez** con un processor `transform` en el agent, no en cada aplicación.

```yaml
# agent: normaliza el esquema propio al modelo de datos de OTel
processors:
  transform:
    log_statements:
      - context: log
        statements:
          - set(attributes["trace_id"], attributes["TraceId"]) where attributes["TraceId"] != nil
          - delete_key(attributes, "TraceId")
```

> Nota de honestidad: el `transform` processor no rellena el campo nativo `TraceId` del recurso de log; si tu backend necesita el campo nativo para el enlace traza→log, envía los logs por OTLP desde la app o usa el operador `logrecord` disponible en tu versión del collector. Comprueba la versión antes de dar por hecho que el enlace funciona.

### 1.4 Qué NO instrumentar a mano

```mermaid
flowchart TD
    S["Necesito visibilidad de..."] --> Q1{"¿Es HTTP,<br/>base de datos,<br/>cache o cola?"}
    Q1 -->|Sí| A["Automatico<br/>instrumentation library"]
    Q1 -->|No| Q2{"¿Es una operación<br/>de negocio?"}
    Q2 -->|Sí| B["Manual<br/>span con atributos de dominio"]
    Q2 -->|No| Q3{"¿Consume CPU o<br/>memoria del runtime?"}
    Q3 -->|Sí| C["Automatico<br/>runtime metrics"]
    Q3 -->|No| Q4{"¿Es un loop o un<br/>job en background?"}
    Q4 -->|Sí| D["Manual<br/>span por iteracion"]
    Q4 -->|No| E["No instrumentar<br/>usar logs"]
```

**Qué muestra:** cuatro preguntas resuelven el 95% de los casos; el resultado por defecto es "automático" o "no instrumentar".
**Qué implica:** escribir spans a mano para HTTP o SQL es trabajo perdido y genera duplicados. El esfuerzo manual se reserva para lo que solo tú sabes que existe.

| No instrumentar a mano | Ya lo hace |
|------------------------|-----------|
| Spans de servidor HTTP y cliente HTTP | `instrumentation-http`, `AspNetCoreInstrumentation`, `Instrumentation.Http` |
| Consultas SQL y Redis | `instrumentation-pg`/`-ioredis`, `SqlClient`, `opentelemetry-instrumentation-sqlalchemy` |
| Routing del framework, parseo de body | Instrumentación del framework |
| GC, memoria, threadpool, event loop | Runtime metrics del SDK |
| `/health`, `/readyz`, `/metrics`, assets estáticos | **No lo hace nadie: exclúyelos tú** |

Lo que **sí** se instrumenta a mano:

- Operaciones de negocio con significado: `order.create`, `payment.authorize`, `invoice.issue`.
- Iteraciones de `BackgroundService`, workers de cola, cron jobs.
- Publicación y consumo de mensajes donde la librería no emita spans.
- Métricas custom: contadores de negocio y RED cuando la instrumentación automática no cubre la ruta.
- Atributos de dominio en el span: `tenant.id`, `order.channel`, `plan.tier`.

### 1.5 Muestreo: la app exporta el 100%

Decisión D10: el muestreo es **tail sampling en el gateway**. Consecuencia operativa directa: la aplicación **no** configura sampler. Si pones `sampler: parentbased_traceidratio` en el código, el gateway ya no puede decidir "guardar todo lo que falló", porque esa traza nunca llegó.

Regla: sampler por defecto (always-on) en la app, `OTEL_TRACES_SAMPLER=parentbased_always_on` explícito para que nadie lo cambie por accidente. El recorte de costo vive en el collector.

---

## 2. NestJS (Node 20 / 22)

**Conclusión al inicio:** la instrumentación se carga **antes** de que exista `NestFactory`. Con `--require` es imposible equivocarse; con un `import` en `main.ts` es cuestión de tiempo que alguien lo mueva.

### 2.1 Paquetes

```bash
npm i @opentelemetry/sdk-node \
      @opentelemetry/auto-instrumentations-node \
      @opentelemetry/exporter-trace-otlp-http \
      @opentelemetry/exporter-metrics-otlp-http \
      @opentelemetry/sdk-metrics \
      @opentelemetry/resources \
      @opentelemetry/api
npm i pino nestjs-pino
```

| Paquete | Para qué |
|---------|----------|
| `@opentelemetry/sdk-node` | `NodeSDK`: arranque único de trazas, métricas y logs |
| `@opentelemetry/auto-instrumentations-node` | Bundle de instrumentaciones (HTTP, Express, pg, ioredis, amqplib...) |
| `@opentelemetry/exporter-trace-otlp-http` | Exporta a `:4318` con HTTP/protobuf |
| `@opentelemetry/exporter-metrics-otlp-http` | Ídem para métricas |
| `@opentelemetry/sdk-metrics` | `PeriodicExportingMetricReader` |
| `@opentelemetry/resources` | Construcción del `Resource` |
| `@opentelemetry/api` | `trace`, `metrics`, `context` en el código de negocio |

Si prefieres gRPC (`:4317`), cambia a `@opentelemetry/exporter-trace-otlp-grpc` y `@opentelemetry/exporter-metrics-otlp-grpc`. En Node, HTTP/protobuf es más simple de depurar: puedes hacer `curl` al endpoint.

### 2.2 Bootstrap mínimo

```typescript
// tracing.ts — se ejecuta antes que cualquier otro módulo
import { NodeSDK } from '@opentelemetry/sdk-node';
import { getNodeAutoInstrumentations } from '@opentelemetry/auto-instrumentations-node';
import { OTLPTraceExporter } from '@opentelemetry/exporter-trace-otlp-http';
import { OTLPMetricExporter } from '@opentelemetry/exporter-metrics-otlp-http';
import { PeriodicExportingMetricReader } from '@opentelemetry/sdk-metrics';
import { resourceFromAttributes } from '@opentelemetry/resources';

const sdk = new NodeSDK({
  resource: resourceFromAttributes({
    'service.name': process.env.OTEL_SERVICE_NAME ?? 'orders-api',
    'service.namespace': 'commerce',
    'deployment.environment': process.env.DEPLOY_ENV ?? 'dev',
    'deployment.environment.name': process.env.DEPLOY_ENV ?? 'dev',
    'service.version': process.env.GIT_SHA ?? '0.0.0',
  }),
  traceExporter: new OTLPTraceExporter(), // lee OTEL_EXPORTER_OTLP_ENDPOINT
  metricReader: new PeriodicExportingMetricReader({
    exporter: new OTLPMetricExporter(),
    exportIntervalMillis: 15_000,
  }),
  instrumentations: [
    getNodeAutoInstrumentations({
      // fs instrumentado genera un span por cada lectura de archivo: ruido puro
      '@opentelemetry/instrumentation-fs': { enabled: false },
    }),
  ],
});

sdk.start();

process.on('SIGTERM', () => {
  void sdk.shutdown().finally(() => process.exit(0));
});
```

```typescript
// main.ts
import { NestFactory } from '@nestjs/core';
import { Logger } from 'nestjs-pino';
import { AppModule } from './app.module';

async function bootstrap(): Promise<void> {
  const app = await NestFactory.create(AppModule, { bufferLogs: true });
  app.useLogger(app.get(Logger));
  await app.listen(3000);
}

void bootstrap();
```

```bash
# arranque: --require carga tracing.js ANTES de main.js
node --require ./dist/tracing.js dist/main.js
```

```bash
# variables de entorno del contenedor
OTEL_SERVICE_NAME=orders-api
DEPLOY_ENV=prod
GIT_SHA=1.8.3
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-agent:4318
OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
OTEL_TRACES_SAMPLER=parentbased_always_on
```

> **Nota de versión:** `resourceFromAttributes` corresponde a `@opentelemetry/resources` 2.x. En la línea 1.x se usaba `new Resource({...})`, y `NodeSDK` aceptaba `serviceName` como atajo. Verifica la versión que instales antes de copiar el bloque.

### 2.3 El orden de arranque

```mermaid
sequenceDiagram
    autonumber
    participant CLI as Arranque node
    participant T as tracing.js
    participant SDK as NodeSDK
    participant M as Modulo http
    participant NF as NestFactory
    participant S as Servidor HTTP
    CLI->>T: --require carga el archivo primero
    T->>SDK: new NodeSDK y start
    SDK->>M: parchea http, https y drivers
    CLI->>NF: importa main.js
    NF->>NF: instancia el grafo de modulos
    NF->>S: listen en el puerto 3000
    S->>SDK: primera request crea el span raiz
    S->>SDK: SIGTERM ejecuta shutdown
```

**Qué muestra:** el parcheo de `http` ocurre antes de que Nest importe nada; los módulos de Nest ya ven el `http` instrumentado.
**Qué implica:** si mueves `sdk.start()` después de `NestFactory.create`, arrancas igual, no ves ningún error, y pierdes spans de forma intermitente. Es el fallo más silencioso de esta guía.

### 2.4 Logging estructurado con `trace_id`

```typescript
// logger.config.ts
import { trace } from '@opentelemetry/api';
import type { Params } from 'nestjs-pino';

export const loggerConfig: Params = {
  pinoHttp: {
    level: process.env.LOG_LEVEL ?? 'info',
    // mixin corre en el hilo que atiende la request: el contexto ALS está vivo
    mixin() {
      const span = trace.getActiveSpan();
      if (!span) return {};
      const ctx = span.spanContext();
      return {
        trace_id: ctx.traceId,
        span_id: ctx.spanId,
        trace_flags: ctx.traceFlags.toString(16).padStart(2, '0'),
      };
    },
    // atributos estables en todas las líneas
    base: {
      'service.name': process.env.OTEL_SERVICE_NAME ?? 'orders-api',
      'service.namespace': 'commerce',
      'deployment.environment': process.env.DEPLOY_ENV ?? 'dev',
      'service.version': process.env.GIT_SHA ?? '0.0.0',
    },
    formatters: {
      level: (label) => ({ level: label }),
    },
    timestamp: () => `,"timestamp":"${new Date().toISOString()}"`,
    autoLogging: {
      ignore: (req) => req.url?.startsWith('/health') ?? false,
    },
  },
};
```

Alternativa con `winston`: `winston.format.printf` o un `format` propio que lea `trace.getActiveSpan()` en el momento de serializar. Con `pino` es más limpio porque `mixin()` se evalúa por invocación de log, no al construir el logger.

### 2.5 Métrica custom

```typescript
// orders.metrics.ts
import { metrics } from '@opentelemetry/api';

const meter = metrics.getMeter('commerce.orders', '1.0.0');

export const ordersCreated = meter.createCounter('orders.created', {
  description: 'Orders accepted by the API',
  unit: '{order}',
});

export const orderValue = meter.createHistogram('orders.value', {
  description: 'Order total amount',
  unit: 'EUR',
});
```

```typescript
// uso en el servicio
ordersCreated.add(1, {
  'orders.channel': order.channel,     // bounded: 3-5 valores
  'orders.status': 'accepted',         // bounded
});
orderValue.record(order.total, { 'orders.channel': order.channel });
```

Nunca como label: `order.id`, `user.id`, `session.id`, ni la URL completa. Es D9 y es la causa número uno de un Prometheus caído.

### 2.6 Trampas de NestJS

1. **`import './tracing'` no es suficiente.** Sirve en local, pero un reformateo de imports, un `eslint --fix` o un bundler que tree-shakea side-effects lo rompe sin avisar. Usa `--require` en el `CMD` del contenedor.
2. **ESM puro.** Si compilas a ESM (`"type": "module"`), `--require` no existe: usa `node --import ./dist/tracing.js`. En CommonJS, `--require`. Mezclarlos produce `ERR_REQUIRE_ESM`.
3. **`sdk.start()` dentro de `bootstrap()`.** Arranca, no falla, y pierdes las trazas de la primera petición y las de inicialización de conexiones (pool de base de datos incluida).
4. **Sin `sdk.shutdown()`.** En un deploy rodante pierdes los últimos ≈15 s de spans y métricas de cada instancia. El `SIGTERM` debe esperar al flush.
5. **`fs` instrumentado.** NestJS lee módulos del disco al arrancar; con `fs` activo se generan cientos de spans de arranque que solo ensucian el backend.
6. **`/health` dentro de la traza.** El orquestador hace polling cada 10 s; sin exclusión, el 90% de tus trazas son health checks. Exclúyelos en la instrumentación HTTP o en el `filter` del collector.
7. **`mixin` de pino dentro de un `transport`.** Los transports de pino corren en un worker thread, y el `AsyncLocalStorage` del request **no** cruza. El `trace_id` sale vacío. Mantén el `mixin` en el hilo principal.
8. **Logger de Nest por defecto.** `Logger` de `@nestjs/core` escribe texto plano sin `trace_id`. Si no lo sustituyes con `app.useLogger()`, pierdes D6 en toda la app.
9. **Precedencia de `service.name`.** El `resource` del código gana sobre `OTEL_SERVICE_NAME` según la versión del SDK. Fija uno solo: el del código, leído de la variable de entorno.

---

## 3. Next.js (App Router)

**Conclusión al inicio:** el servidor de Next.js se instrumenta con un único archivo en la raíz, `instrumentation.ts`. El navegador es otro SDK, otro despliegue y **otra fase del proyecto**.

### 3.1 Paquetes

```bash
# servidor: opción corta, mantenida por el equipo de Next
npm i @vercel/otel

# servidor: opción explícita, control total del Resource y de las instrumentaciones
npm i @opentelemetry/sdk-node \
      @opentelemetry/auto-instrumentations-node \
      @opentelemetry/exporter-trace-otlp-http \
      @opentelemetry/instrumentation-undici

# navegador: fase posterior, no lo instales todavía
# npm i @opentelemetry/sdk-trace-web @opentelemetry/context-zone \
#       @opentelemetry/instrumentation-fetch @opentelemetry/instrumentation-document-load \
#       @opentelemetry/exporter-trace-otlp-http
```

### 3.2 Bootstrap mínimo (versión corta)

```typescript
// instrumentation.ts — en la raíz del proyecto, junto a next.config.js
import { registerOTel } from '@vercel/otel';

export function register(): void {
  registerOTel({ serviceName: process.env.SERVICE_NAME ?? 'web-b2c' });
}
```

Eso es todo para el caso normal. `@vercel/otel` configura el SDK de Node, las instrumentaciones habituales y el exportador OTLP leyendo `OTEL_EXPORTER_OTLP_ENDPOINT`.

### 3.3 Bootstrap explícito

```typescript
// instrumentation.ts — necesitas distinguir web de api o controlar el Resource
export async function register(): Promise<void> {
  // 1) el runtime edge no soporta el SDK de Node
  if (process.env.NEXT_RUNTIME !== 'nodejs') return;

  // 2) en next dev el server se reinicia; evita SDKs duplicados
  const g = globalThis as typeof globalThis & { __otelStarted?: boolean };
  if (g.__otelStarted) return;
  g.__otelStarted = true;

  const { NodeSDK } = await import('@opentelemetry/sdk-node');
  const { getNodeAutoInstrumentations } = await import(
    '@opentelemetry/auto-instrumentations-node'
  );
  const { OTLPTraceExporter } = await import(
    '@opentelemetry/exporter-trace-otlp-http'
  );

  const sdk = new NodeSDK({
    traceExporter: new OTLPTraceExporter(),
    instrumentations: [
      getNodeAutoInstrumentations({
        '@opentelemetry/instrumentation-fs': { enabled: false },
      }),
    ],
  });

  sdk.start();
  process.on('SIGTERM', () => void sdk.shutdown());
}
```

`service.name` lo decide el despliegue, no el código:

```bash
# el frontend
SERVICE_NAME=web-b2c
# el BFF o las route handlers desplegadas aparte
SERVICE_NAME=api-b2c
```

> **Nota de honestidad:** `instrumentation.ts` requiere `experimental.instrumentationHook: true` en versiones anteriores a Next 15; en 15 es estable y el flag sobra. Comprueba tu versión en `next.config.js` antes de depurar por qué `register()` nunca se ejecuta — el síntoma es exactamente ese: silencio total.

### 3.4 Frontera servidor / cliente

```mermaid
flowchart TB
    subgraph B["Navegador"]
        B1["Client Components<br/>sin SDK en esta fase"]
        B2["fetch del navegador<br/>sin traceparent todavia"]
    end
    subgraph S["Servidor Next.js nodejs"]
        S1["instrumentation.ts<br/>register"]
        S2["Server Components<br/>span del request"]
        S3["Route Handlers<br/>span con http.route"]
        S4["fetch saliente<br/>instrumentation-undici"]
    end
    subgraph E["Runtime edge"]
        E1["middleware.ts<br/>sin sdk-node"]
        E2["solo logs y spans parciales"]
    end
    B1 --> S2
    B2 --> S3
    S1 --> S2
    S1 --> S3
    S2 --> S4
    S3 --> S4
    S4 --> X["OTLP al collector"]
    E1 --> E2
    E2 --> X
```

**Qué muestra:** el SDK de Node cubre Server Components, Route Handlers y el `fetch` saliente; el edge queda fuera del SDK completo y el navegador, fuera de esta fase.
**Qué implica:** no esperes una traza continua navegador→servidor todavía. La primera fase da trazas de servidor correctas; el RUM se añade después y sin tocar lo anterior.

### 3.5 Trampas de Next.js

1. **Dos SDKs distintos.** `@opentelemetry/sdk-node` en un Client Component revienta el build o infla el bundle con polyfills de Node. Si un archivo empieza con `'use client'`, no puede importar nada de `sdk-node`.
2. **`fetch` no lo ve `instrumentation-http`.** En Node 18+ `fetch` va por `undici`, no por `http`. Sin `@opentelemetry/instrumentation-undici` las llamadas salientes **no generan span** y no hay error que lo delate.
3. **Doble instrumentación.** `@vercel/otel` **y** un `NodeSDK` manual en el mismo `register()` producen spans duplicados: el backend muestra el doble de requests y la latencia se duplica en los percentiles. Elige una ruta.
4. **`register()` corre en los dos runtimes.** Sin la guarda `NEXT_RUNTIME !== 'nodejs'`, el edge intenta cargar `sdk-node` y falla en el build con un error de módulo nativo.
5. **`register()` se re-ejecuta en `next dev`.** El hot reload del servidor vuelve a llamar a `register()`; sin la guarda de `globalThis`, cada recarga añade un SDK nuevo y multiplicas los exports.
6. **`service.name` colapsado.** Un solo `web` para frontend y BFF destruye el RED por servicio: no puedes ver qué latencia es de render y qué latencia es de API.
7. **Edge disfrazado.** Si despliegas route handlers con `export const runtime = 'edge'`, esos endpoints no aparecen en trazas. Si los necesitas, cámbialos a `nodejs` o acéptalo explícitamente.
8. **Build con spans.** Según la versión, `register()` puede ejecutarse durante el build (prerender). Si ves trazas con `service.name` correcto pero sin usuarios, revisa si el collector está recibiendo actividad del pipeline de CI.

### 3.6 RUM del navegador (fase posterior)

No lo hagas ahora. Cuando toque:

- `@opentelemetry/sdk-trace-web` + `@opentelemetry/context-zone` para propagación.
- `@opentelemetry/instrumentation-fetch` para spans de `fetch` en el cliente.
- Exportador OTLP **contra el agent**, nunca contra el gateway: el gateway no debe escuchar en internet.
- `traceparent` debe estar en `Access-Control-Allow-Headers` del CORS, o el navegador bloqueará la cabecera.
- Muestreo agresivo en el cliente (≈1–5%): el volumen de sesiones reales es otro orden de magnitud frente al del servidor.

---

## 4. ASP.NET / C# (.NET 8)

**Conclusión al inicio:** .NET es el lenguaje con la integración más limpia de los cuatro. Todo pasa por DI, `ActivitySource` ya existe en el runtime, y no hay problemas de orden de arranque.

### 4.1 Paquetes

```bash
dotnet add package OpenTelemetry.Extensions.Hosting
dotnet add package OpenTelemetry.Instrumentation.AspNetCore
dotnet add package OpenTelemetry.Instrumentation.Http
dotnet add package OpenTelemetry.Instrumentation.Runtime
dotnet add package OpenTelemetry.Exporter.OpenTelemetryProtocol
dotnet add package Serilog.AspNetCore
dotnet add package Serilog.Formatting.Compact
dotnet add package Serilog.Enrichers.Span
dotnet add package Serilog.Sinks.OpenTelemetry   # solo si envías logs por OTLP
```

| Paquete | Para qué |
|---------|----------|
| `OpenTelemetry.Extensions.Hosting` | `AddOpenTelemetry()` en el `IServiceCollection` |
| `OpenTelemetry.Instrumentation.AspNetCore` | Span de servidor por request, con `http.route` |
| `OpenTelemetry.Instrumentation.Http` | Spans de `HttpClient` saliente |
| `OpenTelemetry.Instrumentation.Runtime` | GC, heap, threadpool, excepciones |
| `OpenTelemetry.Exporter.OpenTelemetryProtocol` | Exportador OTLP |
| `Serilog.Enrichers.Span` | Añade `TraceId` y `SpanId` a cada evento de log |

### 4.2 Bootstrap mínimo

```csharp
// Program.cs
using OpenTelemetry.Metrics;
using OpenTelemetry.Resources;
using OpenTelemetry.Trace;
using Serilog;
using Serilog.Formatting.Compact;

var builder = WebApplication.CreateBuilder(args);

builder.Host.UseSerilog((ctx, cfg) => cfg
    .ReadFrom.Configuration(ctx.Configuration)
    .Enrich.WithSpan()                                  // TraceId + SpanId
    .Enrich.WithProperty("service.name", "orders-api")
    .Enrich.WithProperty("service.namespace", "commerce")
    .Enrich.WithProperty("deployment.environment", builder.Environment.EnvironmentName)
    .Enrich.WithProperty("service.version",
        typeof(Program).Assembly.GetName().Version?.ToString() ?? "0.0.0")
    .WriteTo.Console(new CompactJsonFormatter()));      // JSON de una línea en stdout

builder.Services.AddOpenTelemetry()
    .ConfigureResource(r => r
        .AddService(
            serviceName: "orders-api",
            serviceNamespace: "commerce",
            serviceVersion: typeof(Program).Assembly.GetName().Version?.ToString() ?? "0.0.0")
        .AddAttributes(new Dictionary<string, object>
        {
            ["deployment.environment"] = builder.Environment.EnvironmentName,
            ["deployment.environment.name"] = builder.Environment.EnvironmentName,
        }))
    .WithTracing(t => t
        .AddAspNetCoreInstrumentation(o =>
        {
            o.Filter = ctx => !ctx.Request.Path.StartsWithSegments("/health");
            o.RecordException = true;
        })
        .AddHttpClientInstrumentation()
        .AddSource("Commerce.Orders.Worker")            // tu propio ActivitySource
        .AddOtlpExporter())
    .WithMetrics(m => m
        .AddAspNetCoreInstrumentation()
        .AddHttpClientInstrumentation()
        .AddRuntimeInstrumentation()
        .AddOtlpExporter());

var app = builder.Build();
app.MapGet("/health", () => Results.Ok(new { status = "ok" }));
app.MapControllers();
app.Run();
```

```bash
OTEL_SERVICE_NAME=orders-api
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-agent:4318
OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
```

### 4.3 El pipeline y el span

```mermaid
sequenceDiagram
    autonumber
    participant C as Cliente
    participant K as Kestrel
    participant MW as Middleware pipeline
    participant OT as AspNetCore instrumentation
    participant CT as Controlador
    participant DB as Base de datos
    C->>K: POST /orders
    K->>MW: invoca el pipeline
    MW->>OT: Hosting crea Activity de servidor
    OT->>MW: Activity.Current disponible
    MW->>CT: ejecuta la accion
    CT->>DB: query instrumentada
    DB-->>CT: filas
    CT-->>OT: 201 Created
    OT->>OT: cierra el span con status code
    OT-->>C: respuesta
```

**Qué muestra:** el span de servidor nace en el host, antes de tus middlewares, y `Activity.Current` está disponible en todo el pipeline.
**Qué implica:** no necesitas crear el span raíz. Lo que sí necesitas es que tus middlewares no lo pierdan: `Task.Run` sin capturar el contexto y `Activity.Current = null` mal puesto rompen la cadena.

### 4.4 Logging con `TraceId`

`Serilog.Enrichers.Span` lee `Activity.Current` y añade `TraceId` y `SpanId` a cada evento. Con `CompactJsonFormatter` obtienes JSON de una línea, que es lo que pide D6.

Si tu esquema común exige `trace_id` en minúsculas y snake_case, añade un enricher propio en lugar de retocar el formatter:

```csharp
public sealed class SnakeCaseSpanEnricher : ILogEventEnricher
{
    public void Enrich(LogEvent logEvent, ILogEventPropertyFactory factory)
    {
        var activity = Activity.Current;
        if (activity is null) return;

        logEvent.AddPropertyIfAbsent(factory.CreateProperty(
            "trace_id", activity.TraceId.ToHexString()));
        logEvent.AddPropertyIfAbsent(factory.CreateProperty(
            "span_id", activity.SpanId.ToHexString()));
    }
}
```

```csharp
.Enrich.With<SnakeCaseSpanEnricher>()
```

Configura `Serilog` **antes** de `builder.Build()` para capturar también los logs de arranque del host.

### 4.5 `BackgroundService` instrumentado

```csharp
public sealed class OrderReconciliationWorker : BackgroundService
{
    private static readonly ActivitySource Source = new("Commerce.Orders.Worker", "1.0.0");
    private readonly ILogger<OrderReconciliationWorker> _logger;

    public OrderReconciliationWorker(ILogger<OrderReconciliationWorker> logger)
        => _logger = logger;

    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        while (!stoppingToken.IsCancellationRequested)
        {
            // parentContext: default fuerza un span raíz, no hijo del arranque del host
            using var activity = Source.StartActivity(
                "orders.reconcile", ActivityKind.Internal, default(ActivityContext));

            var pending = await LoadPendingAsync(stoppingToken);
            activity?.SetTag("orders.batch.size", pending.Count);

            foreach (var order in pending)
            {
                using var item = Source.StartActivity("orders.reconcile.item");
                item?.SetTag("order.channel", order.Channel);
                await ReconcileAsync(order, stoppingToken);
            }

            _logger.LogInformation("reconciled {Count} orders", pending.Count);
            await Task.Delay(TimeSpan.FromMinutes(1), stoppingToken);
        }
    }
}
```

Dos detalles que importan: `AddSource("Commerce.Orders.Worker")` debe estar en el `TracerProvider`, y `ActivityKind` debe ser `Internal`.

### 4.6 Métrica custom

```csharp
private static readonly Meter OrdersMeter = new("Commerce.Orders", "1.0.0");

private static readonly Counter<long> OrdersCreated = OrdersMeter.CreateCounter<long>(
    name: "orders.created",
    unit: "{order}",
    description: "Orders accepted by the API");

// uso
OrdersCreated.Add(1, new KeyValuePair<string, object?>("orders.channel", order.Channel));
```

Nunca uses `order.Id` ni `Activity.Current?.TraceId` como tag de métrica: sería una serie nueva por request.

### 4.7 Trampas de .NET

1. **`ActivitySource` no registrado.** Creas spans, no aparece ninguno, y no hay error. El `TracerProvider` solo escucha las fuentes declaradas con `AddSource`. Comprueba el nombre exacto, con namespace incluido.
2. **Exporters duplicados.** `UseOtlpExporter()` **más** `.AddOtlpExporter()` en `WithTracing` y en `WithMetrics` = todo enviado dos veces. El síntoma es un conteo de spans exactamente doble y un costo de almacenamiento doble.
3. **gRPC sobre `http://`.** Con `:4317` y endpoint en claro, `Grpc.Net.Client` puede fallar con *HTTP/2 over cleartext is not supported*. Dos salidas: usar `:4318` con HTTP/protobuf (recomendado), o habilitar h2c en el cliente. En .NET Core 3.1 la solución era `AppContext.SetSwitch("System.Net.Http.SocketsHttpHandler.Http2UnencryptedSupport", true)`; en versiones posteriores el comportamiento cambió y hay casos donde sigue haciendo falta. No lo des por hecho: si falla, es esta.
4. **`Activity.Current` en hilos crudos.** Es un `AsyncLocal`: fluye por `async/await`, no por `new Thread(...)` ni por `ThreadPool.UnsafeQueueUserWorkItem`. Ahí tienes que pasar el `ActivityContext` a mano.
5. **`BackgroundService` colgando del arranque.** Sin `parentContext: default`, todos los spans del worker son hijos de la actividad de startup del host: una traza gigante que dura lo que el proceso. Inútil y costosa.
6. **Doble escritura de logs.** `WriteTo.Console` **y** `Serilog.Sinks.OpenTelemetry` en el mismo servicio: cada log aparece dos veces en el backend. Un camino por servicio: stdout JSON, o OTLP.
7. **Errores tragados por middleware.** Si un middleware de excepciones captura la excepción y responde 200, el span no se marca como error y tu tasa de errores miente. Marca el span explícitamente o deja que `RecordException` actúe.
8. **`AddService` sobrescrito por variables.** `OTEL_SERVICE_NAME` y `AddService(serviceName: ...)` compiten; el que gane depende de la versión. Elige uno.

---

## 5. Python (FastAPI / Django / Flask)

**Conclusión al inicio:** Python es el lenguaje donde menos código escribes. `opentelemetry-instrument` inyecta el SDK sin tocar la aplicación; el trabajo real está en el arranque de los workers.

### 5.1 Paquetes

```bash
pip install opentelemetry-distro opentelemetry-exporter-otlp-proto-http
opentelemetry-bootstrap -a install
```

| Paquete | Para qué |
|---------|----------|
| `opentelemetry-distro` | Metapaquete: API, SDK y `opentelemetry-instrument` |
| `opentelemetry-exporter-otlp-proto-http` | Exportador OTLP (`:4318`) |
| `opentelemetry-bootstrap -a install` | Escanea lo instalado e instala las instrumentaciones correspondientes |

El bootstrap detecta `fastapi`, `flask`, `django`, `sqlalchemy`, `requests`, `psycopg2`, `redis`, `celery` y compañía, e instala `opentelemetry-instrumentation-<lib>` por cada una. **Pínalo**: corre en el build de la imagen, nunca en el arranque del contenedor.

### 5.2 Bootstrap mínimo

```bash
OTEL_SERVICE_NAME=orders-api \
OTEL_SERVICE_NAMESPACE=commerce \
OTEL_RESOURCE_ATTRIBUTES=deployment.environment=prod,service.version=1.8.3 \
OTEL_EXPORTER_OTLP_ENDPOINT=http://otel-agent:4318 \
OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf \
OTEL_TRACES_SAMPLER=parentbased_always_on \
OTEL_PYTHON_LOG_CORRELATION=true \
opentelemetry-instrument \
  gunicorn -k uvicorn.workers.UvicornWorker -w 4 -b 0.0.0.0:8000 app.main:app
```

Sin una línea de código: spans de servidor por request, spans de SQLAlchemy y de `requests`, métricas de runtime y correlación de logs.

### 5.3 Cómo arranca

```mermaid
flowchart TB
    A["opentelemetry-instrument"] --> B["lee OTEL_* del entorno"]
    B --> C["carga instrumentaciones<br/>por entry point"]
    C --> D["TracerProvider<br/>+ MeterProvider"]
    D --> E["exportador OTLP<br/>batch en background"]
    E --> F["importa tu app<br/>gunicorn o uvicorn"]
    F --> G["cada worker hereda<br/>el SDK del master"]
    G --> H["parchea FastAPI<br/>Flask o Django"]
    H --> I["primera request<br/>genera span"]
    I --> J["flush por batch<br/>al collector"]
```

**Qué muestra:** el wrapper arranca el SDK antes de importar tu aplicación; los workers heredan ese estado por `fork`.
**Qué implica:** el punto frágil es exactamente el `fork`. El exportador tiene hilos y sockets abiertos en el master antes de que existan los workers.

### 5.4 Logging con `trace_id`

La vía corta, ya cubierta por el instrumentor de logging:

```python
import logging

logging.basicConfig(
    level=logging.INFO,
    format=(
        '{"timestamp":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s",'
        '"message":"%(message)s","trace_id":"%(otelTraceID)s","span_id":"%(otelSpanID)s"}'
    ),
)
```

`otelTraceID` y `otelSpanID` los inyecta `opentelemetry-instrumentation-logging`. Se activa con `OTEL_PYTHON_LOG_CORRELATION=true` o llamando a `LoggingInstrumentor().instrument(set_logging_format=True)`. Confirma el nombre exacto de la variable en la documentación de la versión que instales: ha cambiado entre releases.

Control total, con `Filter` propio:

```python
# logging_setup.py
import logging
import time
from opentelemetry import trace

class TraceContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        ctx = trace.get_current_span().get_span_context()
        record.trace_id = format(ctx.trace_id, "032x") if ctx.is_valid else ""
        record.span_id = format(ctx.span_id, "016x") if ctx.is_valid else ""
        return True

def configure() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(
        '{"timestamp":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s",'
        '"message":"%(message)s","trace_id":"%(trace_id)s","span_id":"%(span_id)s"}'
    ))
    # el filtro va en el HANDLER, no en el logger raiz
    handler.addFilter(TraceContextFilter())
    handler.formatter.converter = time.gmtime
    handler.formatter.datefmt = "%Y-%m-%dT%H:%M:%SZ"

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
```

### 5.5 Métrica custom

```python
from opentelemetry import metrics

meter = metrics.get_meter("commerce.orders", "1.0.0")

orders_created = meter.create_counter(
    name="orders.created",
    unit="{order}",
    description="Orders accepted by the API",
)

orders_created.add(1, {"orders.channel": order.channel, "orders.status": "accepted"})
```

### 5.6 Trampas de Python

1. **`gunicorn --preload`.** El SDK se inicializa en el master, hace `fork`, y los workers heredan el exportador con hilos y sockets en un estado que no sobrevive al `fork`. Síntoma: exportaciones perdidas, duplicadas o `RuntimeError` en el batch. **No uses `--preload`.** Si lo necesitas, inicializa en un hook `post_fork`.
2. **`uvicorn --workers` no es inmune.** También usa procesos hijos. La regla es la misma: la inicialización debe ocurrir en el proceso que atiende.
3. **`opentelemetry-bootstrap -a install` en runtime.** Instala versiones sin pin, puede arrastrar conflictos con tu `requirements.txt` y añade latencia al arranque. Va en el Dockerfile.
4. **`requests` no cubre `httpx`.** Son instrumentaciones distintas. Si migras a `httpx` y olvidas `opentelemetry-instrumentation-httpx`, pierdes esos spans sin ningún aviso.
5. **`requests` dentro de `async def`.** Bloquea el event loop y el span padre se estira hasta que la llamada síncrona termina: latencias falsas. Usa `httpx.AsyncClient`.
6. **`loop.run_in_executor` pierde el contexto.** Los `contextvars` no se copian al hilo del executor. `asyncio.to_thread` sí los copia: úsalo.
7. **`Filter` en el logger raíz.** Un `Filter` añadido a un logger solo se aplica a los registros emitidos por ese logger, no por sus hijos. Ponlo en el handler.
8. **`manage.py` instrumentado.** `migrate`, `collectstatic` y `shell` generan trazas y métricas que no son tráfico. En esos comandos: `OTEL_SDK_DISABLED=true`.
9. **Celery sin instrumentación explícita.** Si lo usas, `opentelemetry-instrumentation-celery` debe estar instalado y el worker arrancado con `opentelemetry-instrument celery ...`; el `traceparent` viaja en las cabeceras del mensaje, no en HTTP.

---

## 6. Matriz de cobertura

Leyenda: ✅ cubierto por la instrumentación estándar · ⚠️ cubierto con trabajo extra o con limitaciones · ❌ no cubierto.

| Lenguaje | Traza automática | Métricas runtime | Logs correlacionados | Profiling con Pyroscope | Esfuerzo de adopción |
|----------|:----------------:|:----------------:|:--------------------:|:-----------------------:|:--------------------:|
| **NestJS** | ✅ | ⚠️ | ⚠️ | ⚠️ | Medio |
| **Next.js** | ⚠️ | ❌ | ⚠️ | ⚠️ | Medio-alto |
| **ASP.NET / C#** | ✅ | ✅ | ✅ | ⚠️ | Bajo |
| **Python** | ✅ | ⚠️ | ✅ | ⚠️ | Bajo |

**Explicación de cada marca que no es ✅:**

- **NestJS · métricas runtime ⚠️.** El SDK de Node no trae métricas de proceso por defecto: hay que añadir `@opentelemetry/host-metrics` (CPU, memoria, event loop lag, GC) o `@opentelemetry/instrumentation-runtime-node`. El event loop lag es la métrica que más te va a servir, y no viene sola.
- **NestJS · logs correlacionados ⚠️.** Requiere sustituir el `Logger` de Nest y escribir el `mixin` de pino. El SDK no toca el logger del framework.
- **Next.js · traza automática ⚠️.** Funciona en runtime `nodejs`. En `edge` no hay SDK completo, y el `fetch` saliente necesita `instrumentation-undici` o no emite span.
- **Next.js · métricas runtime ❌.** El servidor de Next no expone un proceso propio que puedas medir con sentido en un despliegue serverless o multi-instancia efímero. Si necesitas métricas de proceso, son del contenedor, no del framework: usa `node_exporter`/`cAdvisor`.
- **Next.js · logs correlacionados ⚠️.** Posible, pero fuera del `request` de servidor el contexto se pierde; y en `edge` el logger es distinto.
- **Python · métricas runtime ⚠️.** `opentelemetry-instrumentation-system-metrics` lee `/proc`: en Linux da lo que necesitas; en macOS/Windows da poco o nada. Para contenedores, las métricas de cgroup las tomas del host.
- **Profiling · ⚠️ en los cuatro.** El proyecto Pyroscope pasó a Grafana; el estado de mantenimiento de los SDKs por lenguaje varía y hay que verificarlo antes de comprometerse. La ruta más estable y agnóstica al lenguaje es el **profiler eBPF de Grafana Alloy**, que funciona a nivel de proceso sin tocar el código. Decídelo con la evidencia de la versión actual, no con este documento.

```mermaid
mindmap
  root
    NestJS
      Trazas con require previo
      Logs con pino mixin
    Next.js
      Trazas solo en nodejs
      Edge fuera del SDK
    ASP.NET
      Trazas y metricas nativas
      Logs con enricher Span
    Python
      Trazas sin codigo
      Metricas por proc
```

**Qué muestra:** .NET es el más completo por defecto; Next.js el más fragmentado; Python el de menor coste de entrada.
**Qué implica:** el orden de instrumentación del roadmap debe empezar por .NET y Python (rápidos, alto valor), seguir por NestJS (medio) y dejar Next.js para cuando el servidor esté estable.

---

## 7. Propagación de contexto entre servicios

**Conclusión al inicio:** no escribas cabeceras a mano. El SDK inyecta `traceparent` en cada llamada saliente y lo extrae en cada entrada; si el `trace_id` se corta, casi siempre es por un proxy, un gateway con lista blanca de cabeceras, o un cliente que no es HTTP.

### 7.1 Formato W3C

```
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
             │  └─ trace-id (32 hex) ──────────┘ └ span-id ┘ └ flags
             └─ versión
tracestate:  vendor=value
baggage:     tenant.id=acme
```

- `trace_id` es idéntico en todos los servicios del recorrido.
- `span_id` cambia en cada salto: identifica el tramo concreto.
- `flags=01` significa "muestreada"; es lo que permite que una decisión de muestreo sobreviva el recorrido.
- `baggage` lleva datos de negocio acotados (tenant, plan). Nunca credenciales ni datos personales.

### 7.2 Request que cruza tres lenguajes

```mermaid
sequenceDiagram
    autonumber
    participant C as Cliente
    participant N as NestJS orders-api
    participant P as Python pricing
    participant A as ASP.NET billing
    participant X as OTel Collector
    C->>N: POST /orders
    N->>N: span orders.create
    N->>P: GET /price con traceparent
    Note over N,P: 00-traza-span-01
    P->>P: span price.calc hijo
    P->>A: POST /invoice con traceparent
    Note over P,A: mismo trace_id nuevo span_id
    A->>A: span invoice.issue hijo
    N-->>X: spans por OTLP
    P-->>X: spans por OTLP
    A-->>X: spans por OTLP
```

**Qué muestra:** el `trace_id` es constante y el `span_id` cambia tres veces; cada servicio exporta sus propios spans al mismo collector.
**Qué implica:** con los cuatro servicios apuntando al agent correcto, la traza se reconstruye sola en el backend. No hay correlación que programar: hay contexto que propagar.

### 7.3 Qué rompe la propagación

| Punto | Qué pasa | Cómo se detecta |
|-------|----------|-----------------|
| Proxy con lista blanca de cabeceras | `traceparent` se descarta | La traza termina en el servicio A y empieza de cero en B |
| `fetch` sin `instrumentation-undici` en Next.js | No se inyecta la cabecera | B recibe una traza huérfana |
| Cliente que no es HTTP (cola, gRPC, SQS) | No hay cabecera estándar | Necesitas inyección explícita en el mensaje |
| CORS sin `traceparent` en `Allow-Headers` | El navegador bloquea la cabecera | Solo falla en RUM, no en servidor |
| `baggage` con datos personales | Riesgo de privacidad y costo | Auditoría del collector |

Para colas y mensajería: inyecta el contexto en las cabeceras del mensaje con la API de propagación y recupéralo al consumir. Es el único caso donde sí escribes propagación a mano, y se hace con `propagation.inject()` / `propagation.extract()`, nunca serializando el `trace_id` como campo del payload.

---

## 8. Checklist de aceptación

Un servicio está instrumentado cuando **todo** lo siguiente se ve en el backend. No es una lista de deseos: es el criterio de cierre de la fase.

| # | Verificación | Cómo comprobarlo | Falla típica |
|---|--------------|------------------|--------------|
| 1 | Aparece en la lista de servicios con el `service.name` acordado | Selector de servicio del backend | `service.name` con el nombre del repo |
| 2 | Una request real genera una traza con ≥2 spans (servidor + al menos una dependencia) | Buscar la traza por endpoint | Instrumentación cargada tarde |
| 3 | El span de servidor tiene `http.route` y `http.response.status_code` | Inspeccionar el span raíz | Ruta sin normalizar (`/orders/123`) |
| 4 | Los logs de esa misma request comparten el `trace_id` | Filtrar logs por `trace_id` del span | Logger del framework sin `mixin` |
| 5 | Existe al menos una métrica custom con labels acotados | Consultar la serie | `user_id` como label |
| 6 | `/health` y `/metrics` no generan spans | Buscar `/health` en trazas | Sin filtro de exclusión |
| 7 | Un 5xx produce un span marcado como error con evento `exception` | Forzar un error controlado | Middleware que responde 200 |
| 8 | `service.version` cambia tras un deploy | Comparar trazas de dos versiones | Versión hardcodeada |
| 9 | No hay spans duplicados (conteo doble de requests) | Comparar con el log de acceso | Dos exporters activos |
| 10 | Los cuatro atributos de recurso están en trazas, métricas y logs | Inspeccionar un span y una línea de log | Atributos solo en trazas |
| 11 | El servicio sobrevive a un `SIGTERM` sin perder el último lote | Deploy rodante y revisar el hueco | Sin `shutdown()` |
| 12 | Una llamada saliente a otro servicio mantiene el mismo `trace_id` | Traza de dos servicios | Cabecera descartada por el proxy |

```mermaid
stateDiagram-v2
    [*] --> SinInstrumentar
    SinInstrumentar --> ConSpans: SDK inicializado
    ConSpans --> ConLogsCorrelacionados: esquema de log aplicado
    ConLogsCorrelacionados --> ConMetricas: metrica custom con labels acotados
    ConMetricas --> Aceptado: checklist 12 de 12
    ConSpans --> Regresion: exporter duplicado
    ConLogsCorrelacionados --> Regresion: logger sustituido
    Regresion --> ConSpans: corregido y verificado
    Aceptado --> [*]
```

**Qué muestra:** el camino de madurez de un servicio y las dos regresiones más frecuentes.
**Qué implica:** "tiene trazas" no es "está instrumentado". Un servicio aceptado cumple los 12 puntos y sigue cumpliéndolos después de un deploy.

---

## 9. Errores frecuentes

| Síntoma | Causa | Solución |
|---------|-------|----------|
| El servicio arranca y no aparece ninguna traza | SDK inicializado después del framework | `--require`/`--import` en Node, `instrumentation.ts` en Next, `AddOpenTelemetry` en .NET, `opentelemetry-instrument` en Python |
| Aparecen trazas solo después del primer minuto | Exportador batch sin flush inicial, o `sdk.start()` tardío | Arrancar el SDK antes del framework; no bloquea nada, es orden |
| Trazas duplicadas: cada request cuenta doble | Dos exporters o dos SDKs activos | Un solo camino: o `@vercel/otel`, o `NodeSDK`; o `UseOtlpExporter`, o `AddOtlpExporter` |
| `trace_id` vacío en los logs | Logger propio sin enriquecer; o `mixin` dentro de un worker thread | Enricher en el hilo del request; filtro en el handler, no en el logger raíz |
| La traza se corta al cruzar un servicio | Proxy o gateway descarta `traceparent`; `fetch` sin instrumentación undici | Revisar cabeceras permitidas; añadir `instrumentation-undici` |
| `service.name` es el del repositorio o el hostname | Detector por defecto sin sobrescribir | Fijar el atributo en el `Resource` y en la variable de entorno, uno de los dos |
| Las métricas explotan en cardinalidad | `user_id`, `session_id` o `path` completo como label | D9: solo labels acotados; el id va en el span, no en la métrica |
| 90% de las trazas son `/health` | Sin exclusión de health checks | `Filter` en la instrumentación o `filter` en el collector |
| Los percentiles de latencia son el doble | Spans duplicados | Igual que el síntoma de duplicados: revisar exporters |
| Tras un deploy se pierden ≈15 s de datos | Sin `shutdown()` en `SIGTERM` | Flush explícito y `stop` del host con timeout |
| Spans del worker cuelgan de una traza eterna | `Activity.Current` heredado del arranque del host | `parentContext: default` al crear el span raíz del loop |
| El collector rechaza con *HTTP/2 over cleartext* | gRPC a `:4317` sobre `http://` | Usar `:4318` con HTTP/protobuf, o habilitar h2c |
| Exportaciones perdidas o erráticas en Python | `gunicorn --preload` con `fork` | Quitar `--preload`; inicializar en el proceso que atiende |
| El edge de Next no emite nada | `sdk-node` no soporta edge | Cambiar la ruta a `runtime = 'nodejs'` o aceptar la limitación |
| Logs duplicados en el backend | `Console` + sink OTLP simultáneos | Un solo camino por servicio |
| El span de error aparece como exitoso | Middleware captura la excepción y responde 200 | `RecordException` o marcar el span explícitamente |

```mermaid
flowchart TD
    S["No veo el dato esperado"] --> Q1{"¿Es una traza<br/>que no aparece?"}
    Q1 -->|Sí| A["Revisar orden de arranque<br/>y endpoint OTLP"]
    Q1 -->|No| Q2{"¿Es un log sin<br/>trace_id?"}
    Q2 -->|Sí| B["Revisar enricher<br/>y logger del framework"]
    Q2 -->|No| Q3{"¿Es una traza<br/>cortada entre servicios?"}
    Q3 -->|Sí| C["Revisar proxy<br/>y propagacion W3C"]
    Q3 -->|No| D["Revisar atributos<br/>y filtros del collector"]
```

**Qué muestra:** el triage de los cuatro fallos que cubren casi todo: nada aparece, falta correlación, la traza se corta, o el dato no es el esperado.
**Qué implica:** ningún síntoma de esta tabla requiere tocar el backend. Todos son de configuración de la aplicación o del collector.

---

## 10. Cierre

Tres reglas resumen el documento:

1. **El SDK arranca antes que el framework.** Es la única diferencia real entre los cuatro lenguajes.
2. **La identidad del servicio es un dato de configuración, no del código.** `service.name`, `namespace`, `environment` y `version` vienen del despliegue.
3. **La correlación no se programa, se propaga.** Si `traceparent` viaja y el log lleva `trace_id`, el diagnóstico funciona en los dos perfiles de backend (A y B) sin cambiar una línea.

Siguiente documento: `05-dimensionamiento-y-operacion.md` para traducir este volumen de señales a capacidad real.
