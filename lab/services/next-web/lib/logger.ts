import { logs } from '@opentelemetry/api-logs';
import { metrics, trace } from '@opentelemetry/api';

const SERVICE = 'next-web';
const otelLogger = logs.getLogger(SERVICE);
const meter = metrics.getMeter(SERVICE);
const requestCounter = meter.createCounter('app_requests_total');

type LogFields = Record<string, string | number | boolean>;

export function log(
  level: 'INFO' | 'ERROR',
  msg: string,
  fields: LogFields = {},
): void {
  const ctx = trace.getActiveSpan()?.spanContext();
  const payload: Record<string, string | number | boolean> = { ...fields };
  if (ctx?.traceId) {
    payload.trace_id = ctx.traceId;
    payload.span_id = ctx.spanId;
  }
  otelLogger.emit({ severityText: level, body: msg, attributes: payload });
  console.log(
    JSON.stringify({
      ts: new Date().toISOString(),
      level,
      service: SERVICE,
      msg,
      ...payload,
    }),
  );
}

export function recordRequest(route: string, status: number | string): void {
  requestCounter.add(1, { route, status: String(status) });
}
