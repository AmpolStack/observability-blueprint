import { log, recordRequest } from '../../../lib/logger';

const NEST_URL = process.env.NEST_API_URL ?? 'http://nest-api:8002';

export const dynamic = 'force-dynamic';

export async function GET(request: Request) {
  const mode = new URL(request.url).searchParams.get('mode') ?? 'ok';
  const started = Date.now();

  try {
    const upstream = await fetch(`${NEST_URL}/orders?mode=${mode}`, {
      method: 'POST',
      headers: { 'x-mode': mode },
      cache: 'no-store',
    });
    const body = await upstream.text();
    const duration_ms = Date.now() - started;

    recordRequest('/api/orders', upstream.status);
    log(upstream.ok ? 'INFO' : 'ERROR', 'order_flow_finished', {
      mode,
      status: upstream.status,
      duration_ms,
    });

    return new Response(body, {
      status: upstream.status,
      headers: { 'content-type': 'application/json' },
    });
  } catch (err) {
    recordRequest('/api/orders', 502);
    log('ERROR', 'order_flow_failed', { mode, error: String(err) });
    return Response.json({ error: 'upstream_unreachable' }, { status: 502 });
  }
}
