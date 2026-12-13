"""M06 structured execution trace with form-value redaction."""

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from browser_agent.browser_tools import ActionResult, ActionType, BrowserAction


@dataclass(slots=True)
class TaskTrace:
    """Collect task events and optionally write them as JSON lines."""

    task_id: str
    events: list[dict[str, object]] = field(default_factory=list)

    def record(self, kind: str, **details: object) -> None:
        """Append a structured event with a UTC timestamp."""
        self.events.append(
            {
                "timestamp": datetime.now(UTC).isoformat(),
                "task_id": self.task_id,
                "event": kind,
                **details,
            }
        )

    def action(self, action: BrowserAction, result: ActionResult) -> None:
        """Record a browser action and result without storing typed form values."""
        target = action.target
        if action.action_type is ActionType.NAVIGATE and target:
            target = trace_url(target)
        self.record(
            "action",
            action_id=action.action_id,
            action=action.action_type.value,
            target=target,
            arguments={
                key: "[redacted]" if isinstance(value, str) else value
                for key, value in action.arguments.items()
            },
            success=result.success,
            duration_ms=result.duration_ms,
            page_changed=result.page_changed,
            error=result.error_code,
        )

    def write_jsonl(self, path: Path) -> None:
        """Write captured events to the caller-selected path."""
        with path.open("w", encoding="utf-8") as output:
            for event in self.events:
                output.write(json.dumps(event, ensure_ascii=False) + "\n")


def trace_url(url: str) -> str | None:
    """Return a URL without query, fragment, or user information."""
    try:
        parts = urlsplit(url)
        if parts.hostname is None:
            return None
        host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
        port = f":{parts.port}" if parts.port is not None else ""
    except ValueError:
        return None
    return f"{parts.scheme}://{host}{port}{parts.path}"
