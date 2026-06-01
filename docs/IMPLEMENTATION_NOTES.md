# Pulsewatch Implementation Notes

## Name

The recommended program name is **Pulsewatch**.

Rationale:

- "Pulse" signals periodic service health checks.
- "watch" signals continuous monitoring.
- The name is short enough for a CLI command: `pulsewatch`.

The package also exposes a `watcher` console alias for compatibility with the PRD examples.

## Implementation Decisions

- The MVP uses only Python standard library modules. This keeps local tests, Docker builds, and standalone execution simple.
- The REST API is implemented with `http.server.ThreadingHTTPServer` instead of FastAPI or Flask to avoid runtime dependencies.
- SQLite is the default persistent store and is wrapped by `SQLiteStore` so a future PostgreSQL store can implement the same service-facing methods.
- Email is intentionally a stub. `EmailStubNotifier` creates per-recipient notification payloads and writes `NotificationLog` rows with `status=stubbed`.
- The CLI is an API client for normal operations. Server-side local operations stay inside `PulsewatchService`, which makes behavior testable without starting an HTTP server.
- curl input is parsed, not executed. Unsupported shell behavior is rejected to avoid unsafe command execution.

## Current MVP Gaps

- `PATCH /api/v1/config` updates runtime defaults for newly created monitors. These values are not persisted across server restarts yet.
- JSON path support currently covers simple dot paths such as `$.status` and `$.nested.value`; array indexing is not implemented.
- SMTP, Slack, PagerDuty, and Web UI are intentionally outside the MVP.
- API token authentication is supported when `PULSEWATCH_API_TOKEN` or `WATCHER_API_TOKEN` is set. Local development can run without a token.

## Extension Points

- Add a new store by matching the `SQLiteStore` method surface used by `PulsewatchService`.
- Add notification channels by implementing a notifier with `notify(monitor, incident, results, event_type)`.
- Add check types by extending `HttpChecker` or injecting a checker into `PulsewatchService`.
- Add richer API routing by replacing `server.py` while keeping `PulsewatchService` unchanged.
