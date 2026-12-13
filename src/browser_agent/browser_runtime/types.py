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


@dataclass(frozen=True, slots=True)
class BrowserElementSnapshot:
    """Describe one rendered control using plain DOM and ARIA metadata."""

    tag: str
    role: str
    label: str
    dom_id: str | None
    disabled: bool
    href: str | None = None
    input_type: str | None = None
    submits_form: bool = False


@dataclass(frozen=True, slots=True)
class BrowserPageSnapshot:
    """Hold browser data captured from a single main-frame document read."""

    url: str
    title: str
    visible_text: str
    interactive_elements: tuple[BrowserElementSnapshot, ...]

