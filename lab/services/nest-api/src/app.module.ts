import { Controller, Get, HttpCode, HttpException, Module, Post, Query } from '@nestjs/common';
import { log, recordRequest } from './logger';

const PYTHON_URL = process.env.PYTHON_API_URL ?? 'http://python-api:8001';

@Controller()
export class AppController {
  @Get('health')
  health() {
    return { status: 'ok', service: 'nest-api' };
  }

  @Post('orders')
  @HttpCode(200)
  async orders(@Query('mode') mode: string = 'ok') {
    const started = Date.now();
    try {
      const res = await fetch(`${PYTHON_URL}/reserve?mode=${mode}`, {
        method: 'POST',
        headers: { 'x-mode': mode },
      });
      const body = await res.text();
      const duration_ms = Date.now() - started;
      recordRequest('/orders', res.status);
      log(res.ok ? 'INFO' : 'ERROR', 'reserve_call_finished', {
        mode,
        status: res.status,
        duration_ms,
      });
      if (!res.ok) {
        throw new HttpException({ error: 'downstream_error', body }, res.status);
      }
      return { status: res.status, body: JSON.parse(body) };
    } catch (err) {
      if (err instanceof HttpException) {
        throw err;
      }
      recordRequest('/orders', 502);
      log('ERROR', 'reserve_call_failed', { mode, error: String(err) });
      throw new HttpException({ error: 'downstream_unreachable' }, 502);
    }
  }
}

@Module({ controllers: [AppController] })
export class AppModule {}
