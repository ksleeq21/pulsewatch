from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any

from .config import AppConfig
from .timeutil import iso_now


JsonDict = dict[str, Any]


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


@dataclass
class Owner:
    email: str
    name: str | None = None
    role: str = "primary"

    @classmethod
    def from_dict(cls, data: JsonDict | str) -> "Owner":
        if isinstance(data, str):
            return cls(email=data)
        email = str(data.get("email", "")).strip()
        if not email:
            raise ValueError("owner email is required")
        return cls(email=email, name=data.get("name"), role=data.get("role", "primary"))

    def to_dict(self) -> JsonDict:
        return {"email": self.email, "name": self.name, "role": self.role}


@dataclass
class Monitor:
    name: str
    request: JsonDict
    owners: list[Owner]
    id: str = field(default_factory=lambda: new_id("mon"))
    enabled: bool = True
    checks: JsonDict = field(default_factory=dict)
    schedule: JsonDict = field(default_factory=dict)
    alerting: JsonDict = field(default_factory=dict)
    retention: JsonDict = field(default_factory=dict)
    tags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=iso_now)
    updated_at: str = field(default_factory=iso_now)

    @classmethod
    def from_dict(cls, data: JsonDict, config: AppConfig) -> "Monitor":
        name = str(data.get("name", "")).strip()
        if not name:
            raise ValueError("name is required")
        request = dict(data.get("request") or {})
        if "url" not in request and data.get("url"):
            request["url"] = data["url"]
        if not request.get("url"):
            raise ValueError("request.url is required")
        request["method"] = str(request.get("method") or "GET").upper()
        request["timeout_seconds"] = int(request.get("timeout_seconds", config.default_timeout_seconds))

        owners_raw = data.get("owners") or []
        owners = [Owner.from_dict(item) for item in owners_raw]
        if not owners:
            raise ValueError("at least one owner is required")

        schedule = dict(data.get("schedule") or {})
        schedule["interval_seconds"] = int(schedule.get("interval_seconds", data.get("interval_seconds", config.default_interval_seconds)))

        alerting = dict(data.get("alerting") or {})
        alerting["failure_threshold"] = int(alerting.get("failure_threshold", data.get("failure_threshold", config.default_failure_threshold)))
        alerting["backoff"] = list(alerting.get("backoff", config.default_backoff))
        alerting["repeat_after"] = alerting.get("repeat_after", config.default_repeat_after)
        alerting["notify_on_recovery"] = bool(alerting.get("notify_on_recovery", config.notify_on_recovery))

        retention = dict(data.get("retention") or {})
        retention["count"] = int(retention.get("count", data.get("retention_count", config.default_retention_count)))

        checks = dict(data.get("checks") or {})
        if data.get("expected_status") and "expected_status" not in checks:
            checks["expected_status"] = data["expected_status"]

        return cls(
            id=data.get("id") or new_id("mon"),
            name=name,
            enabled=bool(data.get("enabled", True)),
            request=request,
            checks=checks,
            schedule=schedule,
            alerting=alerting,
            retention=retention,
            owners=owners,
            tags=list(data.get("tags") or []),
            created_at=data.get("created_at") or iso_now(),
            updated_at=data.get("updated_at") or iso_now(),
        )

    def to_dict(self) -> JsonDict:
        return {
            "id": self.id,
            "name": self.name,
            "enabled": self.enabled,
            "owners": [owner.to_dict() for owner in self.owners],
            "request": self.request,
            "checks": self.checks,
            "schedule": self.schedule,
            "alerting": self.alerting,
            "retention": self.retention,
            "tags": self.tags,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class CheckResult:
    monitor_id: str
    status: str
    checked_at: str
    http_status: int | None = None
    response_time_ms: int | None = None
    error_type: str | None = None
    error_message: str | None = None
    response_excerpt: str | None = None
    check_summary: JsonDict = field(default_factory=dict)
    id: str = field(default_factory=lambda: new_id("res"))

    def to_dict(self) -> JsonDict:
        return {
            "id": self.id,
            "monitor_id": self.monitor_id,
            "checked_at": self.checked_at,
            "status": self.status,
            "http_status": self.http_status,
            "response_time_ms": self.response_time_ms,
            "error_type": self.error_type,
            "error_message": self.error_message,
            "response_excerpt": self.response_excerpt,
            "check_summary": self.check_summary,
        }
