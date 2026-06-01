from __future__ import annotations

import json
import sqlite3
import threading
from typing import Any

from .config import ensure_parent_dir
from .models import CheckResult, Monitor
from .timeutil import iso_now


class SQLiteStore:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            ensure_parent_dir(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self.migrate()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def migrate(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS monitors (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL UNIQUE,
                    enabled INTEGER NOT NULL,
                    request TEXT NOT NULL,
                    checks TEXT NOT NULL,
                    schedule TEXT NOT NULL,
                    alerting TEXT NOT NULL,
                    retention TEXT NOT NULL,
                    owners TEXT NOT NULL,
                    tags TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS results (
                    id TEXT PRIMARY KEY,
                    monitor_id TEXT NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
                    checked_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    http_status INTEGER,
                    response_time_ms INTEGER,
                    error_type TEXT,
                    error_message TEXT,
                    response_excerpt TEXT,
                    check_summary TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_results_monitor_time
                    ON results(monitor_id, checked_at DESC);

                CREATE TABLE IF NOT EXISTS monitor_state (
                    monitor_id TEXT PRIMARY KEY REFERENCES monitors(id) ON DELETE CASCADE,
                    current_status TEXT NOT NULL DEFAULT 'unknown',
                    consecutive_failures INTEGER NOT NULL DEFAULT 0,
                    last_checked_at TEXT,
                    last_success_at TEXT,
                    last_failure_at TEXT,
                    open_incident_id TEXT
                );

                CREATE TABLE IF NOT EXISTS incidents (
                    id TEXT PRIMARY KEY,
                    monitor_id TEXT NOT NULL REFERENCES monitors(id) ON DELETE CASCADE,
                    status TEXT NOT NULL,
                    opened_at TEXT NOT NULL,
                    resolved_at TEXT,
                    consecutive_failures_at_open INTEGER NOT NULL,
                    last_notified_at TEXT,
                    notification_count INTEGER NOT NULL DEFAULT 0,
                    next_notify_at TEXT
                );

                CREATE TABLE IF NOT EXISTS notification_logs (
                    id TEXT PRIMARY KEY,
                    incident_id TEXT,
                    monitor_id TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    recipient TEXT NOT NULL,
                    sent_at TEXT NOT NULL,
                    status TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    error_message TEXT
                );

                CREATE TABLE IF NOT EXISTS config (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def add_monitor(self, monitor: Monitor) -> dict[str, Any]:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO monitors
                (id, name, enabled, request, checks, schedule, alerting, retention, owners, tags, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                self._monitor_values(monitor),
            )
            self._conn.execute(
                "INSERT OR IGNORE INTO monitor_state (monitor_id) VALUES (?)",
                (monitor.id,),
            )
            self._conn.commit()
            return monitor.to_dict()

    def update_monitor(self, monitor_id: str, patch: dict[str, Any], config) -> dict[str, Any] | None:
        current = self.get_monitor(monitor_id)
        if not current:
            return None
        merged = {**current, **patch, "id": current["id"], "updated_at": iso_now()}
        if "request" in patch:
            merged["request"] = {**current["request"], **patch["request"]}
        if "checks" in patch:
            merged["checks"] = {**current["checks"], **patch["checks"]}
        if "schedule" in patch:
            merged["schedule"] = {**current["schedule"], **patch["schedule"]}
        if "alerting" in patch:
            merged["alerting"] = {**current["alerting"], **patch["alerting"]}
        if "retention" in patch:
            merged["retention"] = {**current["retention"], **patch["retention"]}
        monitor = Monitor.from_dict(merged, config)
        with self._lock:
            self._conn.execute(
                """
                UPDATE monitors
                SET name=?, enabled=?, request=?, checks=?, schedule=?, alerting=?, retention=?, owners=?, tags=?, updated_at=?
                WHERE id=?
                """,
                (
                    monitor.name,
                    int(monitor.enabled),
                    json.dumps(monitor.request),
                    json.dumps(monitor.checks),
                    json.dumps(monitor.schedule),
                    json.dumps(monitor.alerting),
                    json.dumps(monitor.retention),
                    json.dumps([owner.to_dict() for owner in monitor.owners]),
                    json.dumps(monitor.tags),
                    monitor.updated_at,
                    monitor.id,
                ),
            )
            self._conn.commit()
        return monitor.to_dict()

    def delete_monitor(self, monitor_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM monitors WHERE id=? OR name=?", (monitor_id, monitor_id))
            self._conn.commit()
            return cur.rowcount > 0

    def get_monitor(self, monitor_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM monitors WHERE id=? OR name=?",
                (monitor_id, monitor_id),
            ).fetchone()
            return self._row_to_monitor(row) if row else None

    def list_monitors(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM monitors ORDER BY name").fetchall()
            monitors = [self._row_to_monitor(row) for row in rows]
            states = {state["monitor_id"]: dict(state) for state in self._conn.execute("SELECT * FROM monitor_state").fetchall()}
            for monitor in monitors:
                state = states.get(monitor["id"], {})
                monitor.update(
                    {
                        "current_status": state.get("current_status", "unknown"),
                        "consecutive_failures": state.get("consecutive_failures", 0),
                        "last_checked_at": state.get("last_checked_at"),
                        "last_success_at": state.get("last_success_at"),
                        "open_incident_id": state.get("open_incident_id"),
                    }
                )
            return monitors

    def enabled_monitors(self) -> list[dict[str, Any]]:
        return [monitor for monitor in self.list_monitors() if monitor["enabled"]]

    def add_result(self, result: CheckResult, retention_count: int) -> dict[str, Any]:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO results
                (id, monitor_id, checked_at, status, http_status, response_time_ms, error_type, error_message, response_excerpt, check_summary)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    result.id,
                    result.monitor_id,
                    result.checked_at,
                    result.status,
                    result.http_status,
                    result.response_time_ms,
                    result.error_type,
                    result.error_message,
                    result.response_excerpt,
                    json.dumps(result.check_summary),
                ),
            )
            self._trim_results(result.monitor_id, retention_count)
            self._conn.commit()
            return result.to_dict()

    def list_results(self, monitor_id: str, limit: int = 10) -> list[dict[str, Any]]:
        monitor = self.get_monitor(monitor_id)
        if not monitor:
            return []
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM results WHERE monitor_id=? ORDER BY checked_at DESC LIMIT ?",
                (monitor["id"], limit),
            ).fetchall()
            return [self._row_to_result(row) for row in rows]

    def update_state_after_result(self, monitor_id: str, result: CheckResult) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM monitor_state WHERE monitor_id=?", (monitor_id,)).fetchone()
            state = dict(row) if row else {"monitor_id": monitor_id, "consecutive_failures": 0, "open_incident_id": None}
            failures = int(state.get("consecutive_failures") or 0)
            if result.status == "success":
                failures = 0
                current_status = "up"
                last_success_at = result.checked_at
                last_failure_at = state.get("last_failure_at")
            else:
                failures += 1
                current_status = "down"
                last_success_at = state.get("last_success_at")
                last_failure_at = result.checked_at
            self._conn.execute(
                """
                INSERT INTO monitor_state
                (monitor_id, current_status, consecutive_failures, last_checked_at, last_success_at, last_failure_at, open_incident_id)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(monitor_id) DO UPDATE SET
                    current_status=excluded.current_status,
                    consecutive_failures=excluded.consecutive_failures,
                    last_checked_at=excluded.last_checked_at,
                    last_success_at=excluded.last_success_at,
                    last_failure_at=excluded.last_failure_at
                """,
                (monitor_id, current_status, failures, result.checked_at, last_success_at, last_failure_at, state.get("open_incident_id")),
            )
            self._conn.commit()
            return self.get_state(monitor_id)

    def get_state(self, monitor_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._conn.execute("SELECT * FROM monitor_state WHERE monitor_id=?", (monitor_id,)).fetchone()
            return dict(row) if row else {"monitor_id": monitor_id, "current_status": "unknown", "consecutive_failures": 0}

    def open_incident(self, incident_id: str, monitor_id: str, opened_at: str, failures: int) -> dict[str, Any]:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO incidents
                (id, monitor_id, status, opened_at, consecutive_failures_at_open)
                VALUES (?, ?, 'open', ?, ?)
                """,
                (incident_id, monitor_id, opened_at, failures),
            )
            self._conn.execute(
                "UPDATE monitor_state SET open_incident_id=? WHERE monitor_id=?",
                (incident_id, monitor_id),
            )
            self._conn.commit()
            return self.get_incident(incident_id)

    def update_incident_notification(self, incident_id: str, sent_at: str, next_notify_at: str | None) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE incidents
                SET last_notified_at=?, notification_count=notification_count + 1, next_notify_at=?
                WHERE id=?
                """,
                (sent_at, next_notify_at, incident_id),
            )
            self._conn.commit()

    def resolve_incident(self, incident_id: str, resolved_at: str) -> None:
        with self._lock:
            incident = self.get_incident(incident_id)
            if not incident:
                return
            self._conn.execute(
                "UPDATE incidents SET status='resolved', resolved_at=? WHERE id=?",
                (resolved_at, incident_id),
            )
            self._conn.execute(
                "UPDATE monitor_state SET open_incident_id=NULL WHERE monitor_id=?",
                (incident["monitor_id"],),
            )
            self._conn.commit()

    def get_open_incident(self, monitor_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM incidents WHERE monitor_id=? AND status='open' ORDER BY opened_at DESC LIMIT 1",
                (monitor_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_incident(self, incident_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM incidents WHERE id=?", (incident_id,)).fetchone()
            return dict(row) if row else None

    def list_incidents(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM incidents ORDER BY opened_at DESC").fetchall()
            return [dict(row) for row in rows]

    def add_notification_log(self, row: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO notification_logs
                (id, incident_id, monitor_id, channel, recipient, sent_at, status, subject, payload, error_message)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["id"],
                    row.get("incident_id"),
                    row["monitor_id"],
                    row["channel"],
                    row["recipient"],
                    row["sent_at"],
                    row["status"],
                    row["subject"],
                    json.dumps(row["payload"]),
                    row.get("error_message"),
                ),
            )
            self._conn.commit()

    def list_notification_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM notification_logs ORDER BY sent_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [self._row_to_notification(row) for row in rows]

    def stats(self) -> dict[str, Any]:
        with self._lock:
            monitor_count = self._conn.execute("SELECT COUNT(*) FROM monitors").fetchone()[0]
            enabled_count = self._conn.execute("SELECT COUNT(*) FROM monitors WHERE enabled=1").fetchone()[0]
            open_incident_count = self._conn.execute("SELECT COUNT(*) FROM incidents WHERE status='open'").fetchone()[0]
            result_count = self._conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
            return {
                "monitors": monitor_count,
                "enabled_monitors": enabled_count,
                "open_incidents": open_incident_count,
                "check_results": result_count,
            }

    def export_data(self) -> dict[str, Any]:
        return {"monitors": self.list_monitors()}

    def _trim_results(self, monitor_id: str, retention_count: int) -> None:
        self._conn.execute(
            """
            DELETE FROM results
            WHERE monitor_id=?
              AND id NOT IN (
                SELECT id FROM results
                WHERE monitor_id=?
                ORDER BY checked_at DESC
                LIMIT ?
              )
            """,
            (monitor_id, monitor_id, retention_count),
        )

    def _monitor_values(self, monitor: Monitor) -> tuple:
        return (
            monitor.id,
            monitor.name,
            int(monitor.enabled),
            json.dumps(monitor.request),
            json.dumps(monitor.checks),
            json.dumps(monitor.schedule),
            json.dumps(monitor.alerting),
            json.dumps(monitor.retention),
            json.dumps([owner.to_dict() for owner in monitor.owners]),
            json.dumps(monitor.tags),
            monitor.created_at,
            monitor.updated_at,
        )

    def _row_to_monitor(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "name": row["name"],
            "enabled": bool(row["enabled"]),
            "request": json.loads(row["request"]),
            "checks": json.loads(row["checks"]),
            "schedule": json.loads(row["schedule"]),
            "alerting": json.loads(row["alerting"]),
            "retention": json.loads(row["retention"]),
            "owners": json.loads(row["owners"]),
            "tags": json.loads(row["tags"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def _row_to_result(self, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "monitor_id": row["monitor_id"],
            "checked_at": row["checked_at"],
            "status": row["status"],
            "http_status": row["http_status"],
            "response_time_ms": row["response_time_ms"],
            "error_type": row["error_type"],
            "error_message": row["error_message"],
            "response_excerpt": row["response_excerpt"],
            "check_summary": json.loads(row["check_summary"]),
        }

    def _row_to_notification(self, row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["payload"] = json.loads(data["payload"])
        return data
