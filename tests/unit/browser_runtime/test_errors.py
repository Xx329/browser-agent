from browser_agent.browser_runtime import (
    BrowserRuntimeError,
    BrowserRuntimeErrorCode,
)


def test_error_exposes_structured_fields_and_cause() -> None:
    cause = RuntimeError("low-level detail")
    error = BrowserRuntimeError(
        code=BrowserRuntimeErrorCode.NAVIGATION_FAILED,
        operation="navigate",
        message="navigation failed",
        recoverable=True,
        cause=cause,
    )

    assert error.code is BrowserRuntimeErrorCode.NAVIGATION_FAILED
    assert error.operation == "navigate"
    assert error.message == "navigation failed"
    assert error.recoverable is True
    assert error.cause is cause

