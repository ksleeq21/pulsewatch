from __future__ import annotations

import csv
import dataclasses
import io
import threading
import time
from typing import Any

from .alerts import AlertEngine
from .checker import HttpChecker
from .config import AppConfig
from .curl_parser import parse_curl
from .models import Monitor
from .storage import SQLiteStore


class PulsewatchService:
    def __init__(self, store: SQLiteStore, config: AppConfig, checker: HttpChecker | None = None, alerts: AlertEngine | None = None):
        self.store = store
        self.config = config
        self.checker = checker or HttpChecker()
        self.alerts = alerts or AlertEngine(store)
        self._scheduler_stop = threading.Event()
        self._scheduler_thread: threading.Thread | None = None
        self._last_run: dict[str, float] = {}

    def create_monitor(self, data: dict[str, Any]) -> dict[str, Any]:
        monitor = Monitor.from_dict(data, self.config)
        return self.store.add_monitor(monitor)

    def create_from_curl(self, name: str, owners: list[str], command: str) -> dict[str, Any]:
        request = parse_curl(command)
        return self.create_monitor(
            {
                "name": name,
                "owners": [{"email": owner} for owner in owners],
                "request": request,
            }
        )

    def update_monitor(self, monitor_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        return self.store.update_monitor(monitor_id, patch, self.config)

    def set_enabled(self, monitor_id: str, enabled: bool) -> dict[str, Any] | None:
        return self.update_monitor(monitor_id, {"enabled": enabled})

    def delete_monitor(self, monitor_id: str) -> bool:
        return self.store.delete_monitor(monitor_id)

    def list_monitors(self) -> list[dict[str, Any]]:
        return self.store.list_monitors()

    def get_monitor(self, monitor_id: str) -> dict[str, Any] | None:
        return self.store.get_monitor(monitor_id)

    def run_monitor(self, monitor_id: str) -> dict[str, Any] | None:
        monitor = self.store.get_monitor(monitor_id)
        if not monitor:
            return None
        result = self.checker.run(monitor)
        retention_count = int(monitor["retention"].get("count", self.config.default_retention_count))
        self.store.add_result(result, retention_count)
        state = self.store.update_state_after_result(monitor["id"], result)
        self.alerts.process(monitor, result, state)
        return result.to_dict()

    def list_results(self, monitor_id: str, limit: int = 10) -> list[dict[str, Any]]:
        return self.store.list_results(monitor_id, limit)

    def list_incidents(self) -> list[dict[str, Any]]:
        return self.store.list_incidents()

    def get_incident(self, incident_id: str) -> dict[str, Any] | None:
        return self.store.get_incident(incident_id)

    def import_json(self, data: dict[str, Any]) -> dict[str, Any]:
        monitors = data if isinstance(data, list) else data.get("monitors", [])
        created = []
        for item in monitors:
            created.append(self.create_monitor(item))
        return {"created": created, "count": len(created)}

    def import_csv(self, text: str) -> dict[str, Any]:
        reader = csv.DictReader(io.StringIO(text))
        created = []
        for row in reader:
            owners = [{"email": email.strip()} for email in row.get("owners", "").split(";") if email.strip()]
            tags = [tag.strip() for tag in row.get("tags", "").split(",") if tag.strip()]
            expected_status = [int(row["expected_status"])] if row.get("expected_status") else [200]
            created.append(
                self.create_monitor(
                    {
                        "name": row["name"],
                        "owners": owners,
                        "request": {"url": row["url"], "method": row.get("method") or "GET"},
                        "schedule": {"interval_seconds": int(row.get("interval_seconds") or self.config.default_interval_seconds)},
                        "alerting": {"failure_threshold": int(row.get("failure_threshold") or self.config.default_failure_threshold)},
                        "checks": {"expected_status": expected_status},
                        "tags": tags,
                    }
                )
            )
        return {"created": created, "count": len(created)}

    def export_data(self) -> dict[str, Any]:
        return self.store.export_data()

    def stats(self) -> dict[str, Any]:
        return self.store.stats()

    def config_payload(self) -> dict[str, Any]:
        return {
            "default_interval_seconds": self.config.default_interval_seconds,
            "default_timeout_seconds": self.config.default_timeout_seconds,
            "default_failure_threshold": self.config.default_failure_threshold,
            "default_retention_count": self.config.default_retention_count,
            "default_backoff": self.config.default_backoff,
            "default_repeat_after": self.config.default_repeat_after,
            "notify_on_recovery": self.config.notify_on_recovery,
        }

    def update_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        allowed = set(self.config_payload())
        updates = {key: value for key, value in patch.items() if key in allowed}
        if "default_interval_seconds" in updates:
            updates["default_interval_seconds"] = int(updates["default_interval_seconds"])
        if "default_timeout_seconds" in updates:
            updates["default_timeout_seconds"] = int(updates["default_timeout_seconds"])
        if "default_failure_threshold" in updates:
            updates["default_failure_threshold"] = int(updates["default_failure_threshold"])
        if "default_retention_count" in updates:
            updates["default_retention_count"] = int(updates["default_retention_count"])
        if "default_backoff" in updates:
            updates["default_backoff"] = list(updates["default_backoff"])
        self.config = dataclasses.replace(self.config, **updates)
        return self.config_payload()

    def start_scheduler(self) -> None:
        if self._scheduler_thread and self._scheduler_thread.is_alive():
            return
        self._scheduler_stop.clear()
        self._scheduler_thread = threading.Thread(target=self._scheduler_loop, name="pulsewatch-scheduler", daemon=True)
        self._scheduler_thread.start()

    def stop_scheduler(self) -> None:
        self._scheduler_stop.set()
        if self._scheduler_thread:
            self._scheduler_thread.join(timeout=5)

    def _scheduler_loop(self) -> None:
        while not self._scheduler_stop.is_set():
            now = time.monotonic()
            for monitor in self.store.enabled_monitors():
                interval = int(monitor["schedule"].get("interval_seconds", self.config.default_interval_seconds))
                last = self._last_run.get(monitor["id"], 0)
                if now - last >= interval:
                    self._last_run[monitor["id"]] = now
                    try:
                        self.run_monitor(monitor["id"])
                    except Exception:
                        # Keep the scheduler alive; detailed request errors are stored by the checker.
                        pass
            self._scheduler_stop.wait(1)
