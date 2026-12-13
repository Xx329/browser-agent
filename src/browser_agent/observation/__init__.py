"""Collect structured observations from the active browser document."""

from dataclasses import dataclass
from datetime import UTC, datetime

from browser_agent.browser_runtime import BrowserElementSnapshot, BrowserRuntime

_MAX_VISIBLE_TEXT_CHARACTERS = 12_000
_MAX_INTERACTIVE_ELEMENTS = 100


@dataclass(frozen=True, slots=True)
class PageObservation:
    """Represent one observation of the active main-frame document."""

    url: str
    title: str
    visible_text: str
    interactive_elements: tuple[BrowserElementSnapshot, ...]
    screenshot_reference: str | None
    timestamp: datetime


class ObservationLayer:
    """Build page observations using an existing browser runtime.

    Args:
        runtime: The runtime that owns the current page and its lifecycle.
    """

    def __init__(self, runtime: BrowserRuntime) -> None:
        self._runtime = runtime

    async def observe(self) -> PageObservation:
        """Read the current document and assign a UTC observation timestamp.

        Returns:
            Visible text and rendered controls from the main-frame document.

        Raises:
            BrowserRuntimeError: If the browser is unavailable or capture fails.
            asyncio.CancelledError: If the calling task is cancelled.
        """
        snapshot = await self._runtime.capture_page_snapshot(
            max_text_characters=_MAX_VISIBLE_TEXT_CHARACTERS,
            max_elements=_MAX_INTERACTIVE_ELEMENTS,
        )
        return PageObservation(
            url=snapshot.url,
            title=snapshot.title,
            visible_text=snapshot.visible_text,
            interactive_elements=snapshot.interactive_elements,
            screenshot_reference=None,
            timestamp=datetime.now(UTC),
        )
