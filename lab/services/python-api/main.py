"""python-api: third hop of the lab chain (next -> nest -> python -> dotnet).

Instrumentation is explicit (no auto-instrument launcher) so traces, metrics
and logs all share one Resource and export over OTLP/gRPC to the agent.
"""
import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.grpc._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.grpc.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

SERVICE = os.getenv("OTEL_SERVICE_NAME", "python-api")
OTLP_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://otel-agent:4317")
DOTNET_URL = os.getenv("DOTNET_API_URL", "http://dotnet-api:8003")

resource = Resource.create(
    {
        "service.name": SERVICE,
        "service.namespace": os.getenv("OTEL_SERVICE_NAMESPACE", "lab"),
        "deployment.environment": os.getenv("OTEL_ENVIRONMENT", "lab"),
    }
)

tracer_provider = TracerProvider(resource=resource)
tracer_provider.add_span_processor(
    BatchSpanProcessor(OTLPSpanExporter(endpoint=OTLP_ENDPOINT, insecure=True))
)
trace.set_tracer_provider(tracer_provider)

meter_provider = MeterProvider(
    resource=resource,
    metric_readers=[
        PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=OTLP_ENDPOINT, insecure=True),
            export_interval_millis=15000,
        )
    ],
)
metrics.set_meter_provider(meter_provider)

logger_provider = LoggerProvider(resource=resource)
logger_provider.add_log_record_processor(
    BatchLogRecordProcessor(OTLPLogExporter(endpoint=OTLP_ENDPOINT, insecure=True))
)
set_logger_provider(logger_provider)

_STANDARD_LOG_KEYS = set(vars(logging.LogRecord("", 0, "", 0, "", (), None)).keys())


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ctx = trace.get_current_span().get_span_context()
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "level": record.levelname,
            "service": SERVICE,
            "msg": record.getMessage(),
        }
        if ctx.trace_id:
            payload["trace_id"] = format(ctx.trace_id, "032x")
            payload["span_id"] = format(ctx.span_id, "016x")
        for key, value in record.__dict__.items():
            if key not in _STANDARD_LOG_KEYS and not key.startswith("_"):
                payload.setdefault(key, value)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


app = FastAPI(title="python-api")
logger = logging.getLogger("python-api")

FastAPIInstrumentor.instrument_app(
    app, tracer_provider=tracer_provider, meter_provider=meter_provider
)
HTTPXClientInstrumentor().instrument(tracer_provider=tracer_provider)

meter = metrics.get_meter("python-api")
request_counter = meter.create_counter("app_requests_total")


def log_event(level: int, msg: str, **fields) -> None:
    ctx = trace.get_current_span().get_span_context()
    if ctx.trace_id:
        fields.setdefault("trace_id", format(ctx.trace_id, "032x"))
        fields.setdefault("span_id", format(ctx.span_id, "016x"))
    logger.log(level, msg, extra=fields)


@app.get("/health")
async def health():
    return {"status": "ok", "service": SERVICE}


@app.post("/reserve")
async def reserve(request: Request):
    mode = request.query_params.get("mode") or request.headers.get("x-mode", "ok")
    started = time.monotonic()

    async with httpx.AsyncClient(timeout=10) as client:
        upstream = await client.post(f"{DOTNET_URL}/stock", headers={"x-mode": mode})
    stock = upstream.json()

    if mode == "slow":
        await asyncio.sleep(1.2)

    duration_ms = int((time.monotonic() - started) * 1000)

    if mode == "fail":
        request_counter.add(1, {"route": "/reserve", "status": "500"})
        log_event(logging.ERROR, "payment_declined", mode=mode, duration_ms=duration_ms)
        return JSONResponse({"error": "payment_declined"}, status_code=500)

    request_counter.add(1, {"route": "/reserve", "status": "200"})
    log_event(logging.INFO, "reservation_confirmed", mode=mode, duration_ms=duration_ms, stock=stock)
    return {"reservation": "ok", "stock": stock}


def configure_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    console = logging.StreamHandler()
    console.setFormatter(JsonFormatter())
    root.addHandler(console)
    root.addHandler(LoggingHandler(level=logging.INFO, logger_provider=logger_provider))


configure_logging()
