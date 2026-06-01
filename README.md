# Pulsewatch

Pulsewatch is a standalone REST health monitoring server with a companion CLI. It periodically calls HTTP health endpoints, stores recent results in SQLite, opens incidents after repeated failures, and creates email notification stub payloads for every service owner.

The project is based on [docs/PRD.md](docs/PRD.md).

## Features

- Standalone HTTP monitoring server
- SQLite persistence
- REST API for monitor CRUD, manual runs, results, incidents, import, and export
- CLI for day-to-day operations
- JSON, CSV, and curl-style monitor input
- Multiple owners per monitored service
- Consecutive failure threshold and backoff-based notification events
- Email sender stub with notification logs instead of real SMTP delivery
- Docker-ready layout
- Standard-library runtime for easy testing and extension

## Program Name

Recommended name: **Pulsewatch**.

The primary CLI command is `pulsewatch`. A `watcher` alias is also declared for compatibility with the original PRD examples.

## Quick Start

Run the server from a checkout:

```bash
PYTHONPATH=src python3 -m pulsewatch server start --host 127.0.0.1 --port 8080 --db-path pulsewatch.db
```

Create `monitor.json`:

```json
{
  "name": "example-api",
  "enabled": true,
  "owners": [
    { "email": "primary@example.com", "role": "primary" },
    { "email": "secondary@example.com", "role": "secondary" }
  ],
  "request": {
    "method": "GET",
    "url": "https://example.com/health",
    "timeout_seconds": 10
  },
  "checks": {
    "expected_status": [200]
  },
  "schedule": {
    "interval_seconds": 60
  },
  "alerting": {
    "failure_threshold": 10,
    "backoff": ["10m", "20m", "1h", "3h"],
    "repeat_after": "3h",
    "notify_on_recovery": true
  },
  "retention": {
    "count": 1440
  }
}
```

Register it:

```bash
PYTHONPATH=src python3 -m pulsewatch monitors create --file monitor.json
```

List monitors:

```bash
PYTHONPATH=src python3 -m pulsewatch monitors list
```

Run a monitor manually:

```bash
PYTHONPATH=src python3 -m pulsewatch monitors run example-api
```

## CLI Examples

Create from curl:

```bash
PYTHONPATH=src python3 -m pulsewatch monitors create-from-curl \
  --name billing-api \
  --owner primary@example.com \
  --owner secondary@example.com \
  -- 'curl -X GET https://billing.example.com/health -H "Authorization: Bearer ${BILLING_HEALTH_TOKEN}"'
```

Disable and enable:

```bash
PYTHONPATH=src python3 -m pulsewatch monitors disable billing-api
PYTHONPATH=src python3 -m pulsewatch monitors enable billing-api
```

Show recent results:

```bash
PYTHONPATH=src python3 -m pulsewatch monitors results billing-api --limit 10 --json
```

Import CSV:

```csv
name,url,method,owners,interval_seconds,failure_threshold,expected_status,tags
billing-api,https://billing.example.com/health,GET,"primary@example.com;secondary@example.com",60,10,200,"prod,billing"
```

```bash
PYTHONPATH=src python3 -m pulsewatch import monitors.csv --format csv
```

## REST API

The server exposes:

```text
GET    /health
GET    /api/v1/config
PATCH  /api/v1/config
GET    /api/v1/stats
GET    /api/v1/monitors
POST   /api/v1/monitors
GET    /api/v1/monitors/{id-or-name}
PATCH  /api/v1/monitors/{id-or-name}
DELETE /api/v1/monitors/{id-or-name}
POST   /api/v1/monitors/{id-or-name}/enable
POST   /api/v1/monitors/{id-or-name}/disable
POST   /api/v1/monitors/{id-or-name}/run
GET    /api/v1/monitors/{id-or-name}/results
GET    /api/v1/incidents
GET    /api/v1/incidents/{id}
POST   /api/v1/import
GET    /api/v1/export
```

Set `PULSEWATCH_API_TOKEN` to require bearer token authentication:

```bash
PULSEWATCH_API_TOKEN=change-me PYTHONPATH=src python3 -m pulsewatch server start
```

## Docker

Build:

```bash
docker build -t pulsewatch:latest .
```

Run:

```bash
docker run --rm -p 8080:8080 \
  -v pulsewatch-data:/data \
  -e PULSEWATCH_HOST=0.0.0.0 \
  -e PULSEWATCH_DB_PATH=/data/pulsewatch.db \
  pulsewatch:latest
```

Or use Compose:

```bash
docker compose up --build
```

## Testing

Run the test suite:

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

The core service is structured so tests can instantiate `PulsewatchService` with an in-memory or temporary SQLite database and injected checker/notifier implementations.

## Architecture

```text
CLI/API client -> REST server -> PulsewatchService
                                -> SQLiteStore
                                -> HttpChecker
                                -> AlertEngine -> EmailStubNotifier
```

Most application behavior lives in `PulsewatchService`, `SQLiteStore`, `HttpChecker`, and `AlertEngine`, not in the HTTP layer. This keeps future API, UI, notification, and storage changes isolated.

## License

MIT
