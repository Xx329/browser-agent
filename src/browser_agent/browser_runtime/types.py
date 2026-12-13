"""Typed values exposed by the M01 Browser Runtime."""

from dataclasses import dataclass
from enum import StrEnum


class BrowserRuntimeState(StrEnum):
    """Internal lifecycle states for one BrowserRuntime instance."""

    STOPPED = "STOPPED"
    STARTING = "STARTING"
    READY = "READY"
    BROKEN = "BROKEN"
    CLOSING = "CLOSING"


@dataclass(frozen=True, slots=True)
class NavigationResult:
    """Describe the observable result of a browser navigation."""

    requested_url: str
    final_url: str
    status_code: int | None

