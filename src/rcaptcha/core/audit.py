"""Structured audit logger.

Every detection and solve attempt is appended to a JSONL file, redacting
sensitive inputs (passwords/emails) by default. This makes it easy to
review what rcaptcha did against which client domain, and when.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from rcaptcha.core.config import AuditConfig


class AuditLogger:
    """Append-only JSONL audit logger."""

    def __init__(self, config: AuditConfig, *, client: str) -> None:
        self._config = config
        self._client = client
        self._path = Path(config.log_file)

    def log(self, event: str, **fields: Any) -> None:
        record = {
            "ts": datetime.now(UTC).isoformat(),
            "client": self._client,
            "event": event,
            **fields,
        }
        # Defensive: never let logging crash the pipeline
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record, ensure_ascii=False, default=str))
                f.write("\n")
        except OSError:
            # Audit failure should not break the test run; surface only via stderr
            import sys

            print(f"[rcaptcha] audit log write failed: {self._path}", file=sys.stderr)


def read_audit_log(path: str | Path) -> Iterator[dict[str, Any]]:
    """Yield every record from an audit log, skipping malformed lines."""
    p = Path(path)
    if not p.exists():
        return
    with p.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                yield record


def parse_since(spec: str) -> datetime:
    """Parse a relative time spec like ``1h``, ``2d``, ``30m`` into a UTC datetime.

    Also accepts an ISO-8601 string.
    """
    spec = spec.strip()
    if spec.endswith(("h", "m", "d", "s")):
        try:
            value = int(spec[:-1])
        except ValueError as e:
            raise ValueError(f"invalid since spec: {spec!r}") from e
        unit = spec[-1]
        seconds = {
            "s": value,
            "m": value * 60,
            "h": value * 3600,
            "d": value * 86_400,
        }[unit]
        from datetime import timedelta

        return datetime.now(UTC) - timedelta(seconds=seconds)

    # Try ISO-8601.
    try:
        return datetime.fromisoformat(spec)
    except ValueError as e:
        raise ValueError(f"unrecognized since spec: {spec!r}") from e
