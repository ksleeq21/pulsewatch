from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any

from .models import CheckResult
from .timeutil import iso_now


class HttpChecker:
    def run(self, monitor: dict[str, Any]) -> CheckResult:
        request_cfg = monitor["request"]
        checks = monitor.get("checks") or {}
        started = time.monotonic()
        try:
            body = request_cfg.get("body")
            data = body.encode("utf-8") if isinstance(body, str) else body
            headers = dict(request_cfg.get("headers") or {})
            req = urllib.request.Request(
                request_cfg["url"],
                data=data,
                headers=headers,
                method=request_cfg.get("method", "GET"),
            )
            timeout = int(request_cfg.get("timeout_seconds", 10))
            with urllib.request.urlopen(req, timeout=timeout) as response:
                raw_body = response.read(1024 * 64)
                http_status = int(response.status)
        except urllib.error.HTTPError as exc:
            raw_body = exc.read(1024 * 64)
            http_status = int(exc.code)
        except TimeoutError as exc:
            return self._failure(monitor["id"], started, "timeout", str(exc), status="timeout")
        except Exception as exc:
            return self._failure(monitor["id"], started, exc.__class__.__name__, str(exc))

        response_text = raw_body.decode("utf-8", errors="replace")
        response_time_ms = int((time.monotonic() - started) * 1000)
        ok, error_type, error_message, summary = evaluate_response(http_status, response_time_ms, response_text, checks)
        return CheckResult(
            monitor_id=monitor["id"],
            checked_at=iso_now(),
            status="success" if ok else "failure",
            http_status=http_status,
            response_time_ms=response_time_ms,
            error_type=error_type,
            error_message=error_message,
            response_excerpt=response_text[:500],
            check_summary=summary,
        )

    def _failure(self, monitor_id: str, started: float, error_type: str, error_message: str, status: str = "failure") -> CheckResult:
        return CheckResult(
            monitor_id=monitor_id,
            checked_at=iso_now(),
            status=status,
            response_time_ms=int((time.monotonic() - started) * 1000),
            error_type=error_type,
            error_message=error_message,
            check_summary={"passed": False, "reason": error_type},
        )


def evaluate_response(http_status: int, response_time_ms: int, body: str, checks: dict[str, Any]) -> tuple[bool, str | None, str | None, dict[str, Any]]:
    summary: dict[str, Any] = {"passed": True, "checks": []}
    expected_status = checks.get("expected_status", [200])
    if isinstance(expected_status, int):
        expected_status = [expected_status]
    if http_status not in expected_status:
        return _failed(summary, "unexpected_status", f"Expected {expected_status}, got {http_status}")

    max_response_time_ms = checks.get("max_response_time_ms")
    if max_response_time_ms is not None and response_time_ms > int(max_response_time_ms):
        return _failed(summary, "slow_response", f"Expected <= {max_response_time_ms}ms, got {response_time_ms}ms")

    if checks.get("expected_text"):
        for item in checks["expected_text"]:
            text = item["value"] if isinstance(item, dict) else str(item)
            operator = item.get("operator", "contains") if isinstance(item, dict) else "contains"
            contains = text in body
            if operator == "contains" and not contains:
                return _failed(summary, "text_check_failed", f"Response does not contain {text!r}")
            if operator == "not_contains" and contains:
                return _failed(summary, "text_check_failed", f"Response contains forbidden text {text!r}")

    if checks.get("expected_json"):
        try:
            parsed = json.loads(body)
        except json.JSONDecodeError as exc:
            return _failed(summary, "invalid_json", str(exc))
        for check in checks["expected_json"]:
            actual, exists = get_json_path(parsed, check["path"])
            if not compare_json_value(actual, exists, check.get("operator", "equals"), check.get("value")):
                return _failed(summary, "json_check_failed", f"{check['path']} did not satisfy {check.get('operator', 'equals')}")

    return True, None, None, summary


def _failed(summary: dict[str, Any], error_type: str, message: str) -> tuple[bool, str, str, dict[str, Any]]:
    summary["passed"] = False
    summary["reason"] = error_type
    return False, error_type, message, summary


def get_json_path(data: Any, path: str) -> tuple[Any, bool]:
    if path == "$":
        return data, True
    if not path.startswith("$."):
        raise ValueError(f"unsupported JSON path: {path}")
    current = data
    for part in path[2:].split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None, False
    return current, True


def compare_json_value(actual: Any, exists: bool, operator: str, expected: Any) -> bool:
    if operator == "exists":
        return exists
    if operator == "not_exists":
        return not exists
    if not exists:
        return False
    if operator == "equals":
        return actual == expected
    if operator == "not_equals":
        return actual != expected
    if operator == "contains":
        return expected in actual
    if operator == "gt":
        return actual > expected
    if operator == "gte":
        return actual >= expected
    if operator == "lt":
        return actual < expected
    if operator == "lte":
        return actual <= expected
    raise ValueError(f"unsupported operator: {operator}")
