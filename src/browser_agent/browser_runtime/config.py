"""Configuration for the M01 Browser Runtime."""

from dataclasses import dataclass

from .errors import BrowserRuntimeError, BrowserRuntimeErrorCode


@dataclass(frozen=True, slots=True)
class BrowserRuntimeConfig:
    """Configure one Chromium runtime session.

    Raises:
        BrowserRuntimeError: If a timeout or viewport dimension is invalid.
    """

    headless: bool = True
    default_timeout_ms: int = 10_000
    navigation_timeout_ms: int = 30_000
    viewport_width: int = 1440
    viewport_height: int = 900
    startup_timeout_ms: int = 30_000

    def __post_init__(self) -> None:
        """Validate configuration values when the immutable object is created."""
        if not isinstance(self.headless, bool):
            self._raise_invalid("headless must be a bool")

        positive_integers = {
            "default_timeout_ms": self.default_timeout_ms,
            "navigation_timeout_ms": self.navigation_timeout_ms,
            "viewport_width": self.viewport_width,
            "viewport_height": self.viewport_height,
            "startup_timeout_ms": self.startup_timeout_ms,
        }
        for name, value in positive_integers.items():
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                self._raise_invalid(f"{name} must be a positive integer")

    @staticmethod
    def _raise_invalid(message: str) -> None:
        raise BrowserRuntimeError(
            code=BrowserRuntimeErrorCode.INVALID_ARGUMENT,
            operation="config",
            message=message,
            recoverable=False,
        )

