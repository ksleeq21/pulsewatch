from __future__ import annotations

from typing import Any

from .models import CheckResult, new_id
from .timeutil import add_duration_iso, iso_now, parse_iso


class EmailStubNotifier:
    channel = "email"

    def notify(self, monitor: dict[str, Any], incident: dict[str, Any], results: list[dict[str, Any]], event_type: str) -> list[dict[str, Any]]:
        recipients = [owner["email"] for owner in monitor.get("owners", [])]
        state = "recovered" if event_type == "recovery" else "is DOWN"
        subject = f"[Pulsewatch] {monitor['name']} {state}"
        if event_type != "recovery":
            subject = f"[Pulsewatch] {monitor['name']} is DOWN after {incident['consecutive_failures_at_open']} consecutive failures"
        payload = {
            "channel": self.channel,
            "status": "stubbed",
            "recipients": recipients,
            "subject": subject,
            "incident_id": incident["id"],
            "monitor_id": monitor["id"],
            "event_type": event_type,
            "recent_failures": results[:10],
        }
        return [
            {
                "id": new_id("not"),
                "incident_id": incident["id"],
                "monitor_id": monitor["id"],
                "channel": self.channel,
                "recipient": recipient,
                "sent_at": iso_now(),
                "status": "stubbed",
                "subject": subject,
                "payload": payload,
            }
            for recipient in recipients
        ]


class AlertEngine:
    def __init__(self, store, notifier: EmailStubNotifier | None = None):
        self.store = store
        self.notifier = notifier or EmailStubNotifier()

    def process(self, monitor: dict[str, Any], result: CheckResult, state: dict[str, Any]) -> None:
        open_incident = self.store.get_open_incident(monitor["id"])
        if result.status == "success":
            if open_incident:
                self.store.resolve_incident(open_incident["id"], result.checked_at)
                if monitor["alerting"].get("notify_on_recovery", True):
                    resolved = {**open_incident, "status": "resolved", "resolved_at": result.checked_at}
                    self._notify(monitor, resolved, "recovery")
            return

        threshold = int(monitor["alerting"].get("failure_threshold", 10))
        failures = int(state.get("consecutive_failures", 0))
        if not open_incident and failures >= threshold:
            incident = self.store.open_incident(new_id("inc"), monitor["id"], result.checked_at, failures)
            self._notify(monitor, incident, "incident_open")
            return

        if open_incident and self._should_repeat(open_incident, result.checked_at):
            self._notify(monitor, open_incident, "incident_repeat")

    def _should_repeat(self, incident: dict[str, Any], now_iso: str) -> bool:
        next_notify_at = incident.get("next_notify_at")
        if not next_notify_at:
            return False
        return parse_iso(now_iso) >= parse_iso(next_notify_at)

    def _notify(self, monitor: dict[str, Any], incident: dict[str, Any], event_type: str) -> None:
        recent_results = self.store.list_results(monitor["id"], limit=10)
        rows = self.notifier.notify(monitor, incident, recent_results, event_type)
        for row in rows:
            self.store.add_notification_log(row)
        sent_at = rows[0]["sent_at"] if rows else iso_now()
        next_notify_at = None if event_type == "recovery" else self._next_notify_at(monitor, incident, sent_at)
        if event_type != "recovery":
            self.store.update_incident_notification(incident["id"], sent_at, next_notify_at)

    def _next_notify_at(self, monitor: dict[str, Any], incident: dict[str, Any], sent_at: str) -> str:
        backoff = monitor["alerting"].get("backoff", ["10m", "20m", "1h", "3h"])
        repeat_after = monitor["alerting"].get("repeat_after", "3h")
        count = int(incident.get("notification_count") or 0)
        duration = backoff[count] if count < len(backoff) else repeat_after
        return add_duration_iso(sent_at, duration)
