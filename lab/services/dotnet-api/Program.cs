using System.Diagnostics;
using System.Diagnostics.Metrics;
using OpenTelemetry.Logs;
using OpenTelemetry.Metrics;
using OpenTelemetry.Resources;
using OpenTelemetry.Trace;

var builder = WebApplication.CreateBuilder(args);
var serviceName = Environment.GetEnvironmentVariable("OTEL_SERVICE_NAME") ?? "dotnet-api";

var meter = new Meter("dotnet-api");
var requestCounter = meter.CreateCounter<long>("app_requests_total");

builder.Logging.ClearProviders();
builder.Logging.AddJsonConsole(options =>
{
    options.IncludeScopes = true;
    options.TimestampFormat = "yyyy-MM-ddTHH:mm:ss.fffZ ";
});
builder.Logging.AddOpenTelemetry(options =>
{
    options.IncludeScopes = true;
    options.IncludeFormattedMessage = true;
    options.AddOtlpExporter();
});

builder.Services.AddOpenTelemetry()
    .ConfigureResource(resource => resource.AddService(serviceName))
    .WithTracing(tracing => tracing
        .AddAspNetCoreInstrumentation()
        .AddHttpClientInstrumentation()
        .AddOtlpExporter())
    .WithMetrics(metrics => metrics
        .AddMeter("dotnet-api")
        .AddAspNetCoreInstrumentation()
        .AddRuntimeInstrumentation()
        .AddOtlpExporter());

var app = builder.Build();

app.MapGet("/health", () => Results.Ok(new { status = "ok", service = serviceName }));

app.MapPost("/stock", (HttpContext context, ILogger<Program> logger) =>
{
    var mode = context.Request.Headers["x-mode"].FirstOrDefault() ?? "ok";
    var traceId = Activity.Current?.TraceId.ToString() ?? string.Empty;

    requestCounter.Add(1,
        new KeyValuePair<string, object?>("route", "/stock"),
        new KeyValuePair<string, object?>("status", "200"));
    logger.LogInformation("stock_checked mode={mode} trace_id={trace_id}", mode, traceId);

    return Results.Ok(new { stock = 42, mode });
});


app.MapGet("/temp", (HttpContext context, ILoggear<Porgram> logger) => {
    var mode = context.Request.Headers["x-mode"].FirstOrDefault() ?? "ok";
    var traceId = Activiy.Current?.TraceId.ToString() ?? string.Empty;

    logger.LogInformation("test log", mode, traceId)

    return Results.Ok("logged")
});

app.Run();
