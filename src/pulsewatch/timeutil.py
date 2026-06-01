from __future__ import annotations

from datetime import UTC, datetime, timedelta


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso_now() -> str:
    return utcnow().isoformat().replace("+00:00", "Z")


def parse_duration(value: str) -> timedelta:
    raw = value.strip().lower()
    if not raw:
        raise ValueError("duration cannot be empty")
    unit = raw[-1]
    amount = int(raw[:-1])
    if unit == "s":
        return timedelta(seconds=amount)
    if unit == "m":
        return timedelta(minutes=amount)
    if unit == "h":
        return timedelta(hours=amount)
    if unit == "d":
        return timedelta(days=amount)
    raise ValueError(f"unsupported duration unit: {value}")


def add_duration_iso(base_iso: str, duration: str) -> str:
    base = parse_iso(base_iso)
    return (base + parse_duration(duration)).isoformat().replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)
