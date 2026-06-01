from __future__ import annotations

import json
import tempfile
import unittest

from pulsewatch.alerts import AlertEngine
from pulsewatch.checker import evaluate_response
from pulsewatch.config import AppConfig
from pulsewatch.curl_parser import parse_curl
from pulsewatch.models import CheckResult
from pulsewatch.service import PulsewatchService
from pulsewatch.storage import SQLiteStore
from pulsewatch.timeutil import iso_now


class PulsewatchCoreTests(unittest.TestCase):
    def test_parse_curl_into_request(self):
        request = parse_curl('curl -X POST https://example.com/health -H "X-Test: yes" -d "{}" --max-time 3')
        self.assertEqual(request["method"], "POST")
        self.assertEqual(request["url"], "https://example.com/health")
        self.assertEqual(request["headers"]["X-Test"], "yes")
        self.assertEqual(request["timeout_seconds"], 3)

    def test_evaluate_json_and_status_checks(self):
        ok, error_type, _, _ = evaluate_response(
            200,
            30,
            json.dumps({"status": "ok", "count": 3}),
            {
                "expected_status": [200],
                "expected_json": [
                    {"path": "$.status", "operator": "equals", "value": "ok"},
                    {"path": "$.count", "operator": "gte", "value": 3},
                ],
            },
        )
        self.assertTrue(ok)
        self.assertIsNone(error_type)

    def test_service_creates_multiple_owners_and_retains_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(f"{tmp}/pulsewatch.db")
            service = PulsewatchService(store, AppConfig(default_retention_count=2))
            monitor = service.create_monitor(
                {
                    "name": "api",
                    "owners": [{"email": "a@example.com"}, {"email": "b@example.com"}],
                    "request": {"url": "http://127.0.0.1/health"},
                    "retention": {"count": 2},
                }
            )
            self.assertEqual(len(monitor["owners"]), 2)
            for idx in range(3):
                store.add_result(
                    CheckResult(monitor_id=monitor["id"], status="failure", checked_at=f"2026-01-01T00:00:0{idx}Z"),
                    retention_count=2,
                )
            self.assertEqual(len(store.list_results(monitor["id"], limit=10)), 2)

    def test_alert_stub_created_once_at_threshold_for_all_owners(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = SQLiteStore(f"{tmp}/pulsewatch.db")
            service = PulsewatchService(store, AppConfig(default_failure_threshold=2))
            monitor = service.create_monitor(
                {
                    "name": "api",
                    "owners": [{"email": "a@example.com"}, {"email": "b@example.com"}],
                    "request": {"url": "http://127.0.0.1/health"},
                    "alerting": {"failure_threshold": 2, "backoff": ["10m"], "repeat_after": "3h"},
                }
            )
            engine = AlertEngine(store)
            for _ in range(2):
                result = CheckResult(monitor_id=monitor["id"], status="failure", checked_at=iso_now())
                store.add_result(result, 10)
                state = store.update_state_after_result(monitor["id"], result)
                engine.process(monitor, result, state)

            logs = store.list_notification_logs()
            self.assertEqual(len(logs), 2)
            self.assertEqual({log["recipient"] for log in logs}, {"a@example.com", "b@example.com"})
            self.assertEqual({log["status"] for log in logs}, {"stubbed"})


if __name__ == "__main__":
    unittest.main()
