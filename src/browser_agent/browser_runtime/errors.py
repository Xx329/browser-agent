"""Normalized public errors for the M01 Browser Runtime."""

from enum import StrEnum


class BrowserRuntimeErrorCode(StrEnum):
    """Standard M01 error codes aligned with the master failure taxonomy."""

    BROWSER_START_FAILED = "BROWSER_START_FAILED"
    BROWSER_CRASH = "BROWSER_CRASH"
    NAVIGATION_TIMEOUT = "NAVIGATION_TIMEOUT"
    NAVIGATION_FAILED = "NAVIGATION_FAILED"
    ELEMENT_NOT_FOUND = "ELEMENT_NOT_FOUND"
    ELEMENT_NOT_INTERACTABLE = "ELEMENT_NOT_INTERACTABLE"
    INVALID_ARGUMENT = "INVALID_ARGUMENT"
    TOOL_EXECUTION_ERROR = "TOOL_EXECUTION_ERROR"


class BrowserRuntimeError(RuntimeError):
    """A normalized browser runtime failure.

    Args:
        code: Stable error category for callers and telemetry.
        operation: Runtime operation that failed.
        message: Human-readable failure description.
        recoverable: Whether retry or restart may reasonably recover.
        cause: Optional underlying exception retained for debugging.
    """

    def __init__(
        self,
        *,
        code: BrowserRuntimeErrorCode,
        operation: str,
        message: str,
        recoverable: bool,
        cause: BaseException | None = None,
    ) -> None:
        self.code = code
        self.operation = operation
        self.message = message
        self.recoverable = recoverable
        self.cause = cause
        super().__init__(f"{code}: {operation}: {message}")

