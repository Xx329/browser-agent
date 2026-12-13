import asyncio

import pytest
from playwright.async_api import Error as PlaywrightError

from browser_agent.browser_runtime import (
    BrowserRuntime,
    BrowserRuntimeConfig,
    BrowserRuntimeError,
    BrowserRuntimeErrorCode,
    BrowserRuntimeState,
)
from browser_agent.browser_runtime.runtime import _validate_url


def test_initial_state_is_stopped() -> None:
    runtime = BrowserRuntime()

    assert runtime._state is BrowserRuntimeState.STOPPED
    assert runtime.is_ready is False


@pytest.mark.asyncio
async def test_repeated_close_before_start_is_safe() -> None:
    runtime = BrowserRuntime()

    await runtime.close()
    await runtime.close()

    assert runtime._state is BrowserRuntimeState.STOPPED


@pytest.mark.asyncio
async def test_operation_before_start_is_normalized() -> None:
    runtime = BrowserRuntime()

    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.get_title()

    assert captured.value.code is BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR
    assert captured.value.operation == "get_title"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8080/index.html",
        "https://example.test/path?query=value",
        "http://[::1]:8080/",
        "https://例子.test/",
    ],
)
def test_http_and_https_urls_are_accepted(url: str) -> None:
    _validate_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/index.html",
        "javascript:alert(1)",
        "data:text/plain,hello",
        "not-a-url",
        "https://",
        "https://bad host.test",
        "https://example.test:not-a-port",
        "https://.",
        "https://a..test",
        "https://-bad.test",
        "https://user:pass@example.test/",
        "https://example.test/a\x00b",
        "https://[::1]suffix/",
        "",
    ],
)
def test_unsafe_or_malformed_urls_are_rejected(url: str) -> None:
    with pytest.raises(BrowserRuntimeError) as captured:
        _validate_url(url)

    assert captured.value.code is BrowserRuntimeErrorCode.INVALID_ARGUMENT
    assert captured.value.operation == "navigate"


@pytest.mark.asyncio
async def test_start_cancellation_restores_stopped_state(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entered = asyncio.Event()
    finish_start = asyncio.Event()
    stopped = asyncio.Event()

    class CancelledStarter:
        async def start(self) -> "CancelledStarter":
            entered.set()
            await finish_start.wait()
            return self

        async def stop(self) -> None:
            stopped.set()

    monkeypatch.setattr(
        "browser_agent.browser_runtime.runtime.async_playwright",
        lambda: CancelledStarter(),
    )
    runtime = BrowserRuntime()
    task = asyncio.create_task(runtime.start())
    await entered.wait()

    task.cancel()
    finish_start.set()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert stopped.is_set()
    assert runtime._state is BrowserRuntimeState.STOPPED
    assert runtime._playwright is None


@pytest.mark.asyncio
async def test_start_failure_is_normalized(monkeypatch: pytest.MonkeyPatch) -> None:
    class FailingStarter:
        async def start(self) -> None:
            raise RuntimeError("synthetic startup failure")

    monkeypatch.setattr(
        "browser_agent.browser_runtime.runtime.async_playwright",
        lambda: FailingStarter(),
    )
    runtime = BrowserRuntime()

    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.start()

    assert captured.value.code is BrowserRuntimeErrorCode.BROWSER_START_FAILED
    assert captured.value.operation == "start"
    assert isinstance(captured.value.cause, RuntimeError)
    assert runtime._state is BrowserRuntimeState.STOPPED


@pytest.mark.asyncio
async def test_partial_startup_failure_stops_playwright(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingChromium:
        async def launch(self, *, headless: bool) -> None:
            raise RuntimeError(f"synthetic launch failure (headless={headless})")

    class PartialPlaywright:
        def __init__(self) -> None:
            self.chromium = FailingChromium()
            self.stopped = False

        async def stop(self) -> None:
            self.stopped = True

    partial_playwright = PartialPlaywright()

    class PartialStarter:
        async def start(self) -> PartialPlaywright:
            return partial_playwright

    monkeypatch.setattr(
        "browser_agent.browser_runtime.runtime.async_playwright",
        lambda: PartialStarter(),
    )
    runtime = BrowserRuntime()

    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.start()

    assert captured.value.code is BrowserRuntimeErrorCode.BROWSER_START_FAILED
    assert partial_playwright.stopped is True
    assert runtime._state is BrowserRuntimeState.STOPPED
    assert runtime._playwright is None


@pytest.mark.asyncio
async def test_close_cancellation_finishes_cleanup_before_propagating() -> None:
    close_started = asyncio.Event()
    finish_close = asyncio.Event()

    class SlowClosePage:
        def __init__(self) -> None:
            self.close_calls = 0

        async def close(self) -> None:
            self.close_calls += 1
            close_started.set()
            await finish_close.wait()

    page = SlowClosePage()
    runtime = BrowserRuntime()
    runtime._page = page  # type: ignore[assignment]
    close_task = asyncio.create_task(runtime.close())
    await asyncio.wait_for(close_started.wait(), timeout=1)

    close_task.cancel()
    await asyncio.sleep(0)
    close_task.cancel()
    assert not close_task.done()
    finish_close.set()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(close_task, timeout=1)

    assert page.close_calls == 1
    assert runtime._page is None
    assert runtime._state is BrowserRuntimeState.STOPPED


@pytest.mark.asyncio
@pytest.mark.parametrize("times_out", [False, True])
async def test_failed_close_preserves_resources_for_retry(times_out: bool) -> None:
    class FlakyPage:
        close_calls = 0

        async def close(self) -> None:
            self.close_calls += 1
            if self.close_calls == 1:
                if times_out:
                    await asyncio.Future()
                raise PlaywrightError("synthetic close failure")

    runtime = BrowserRuntime(BrowserRuntimeConfig(default_timeout_ms=25))
    page = FlakyPage()
    runtime._page = page  # type: ignore[assignment]

    with pytest.raises(BrowserRuntimeError) as captured:
        await asyncio.wait_for(runtime.close(), timeout=1)

    error_type = TimeoutError if times_out else PlaywrightError
    assert isinstance(captured.value.cause, error_type)
    assert runtime._page is page
    assert runtime._state is BrowserRuntimeState.BROKEN
    await runtime.close()
    assert runtime._page is None
    assert runtime._state is BrowserRuntimeState.STOPPED


@pytest.mark.asyncio
async def test_retry_waits_for_driver_shutdown_already_in_progress() -> None:
    finish_stop = asyncio.Event()

    class SlowDriver:
        stop_calls = 0

        async def stop(self) -> None:
            self.stop_calls += 1
            await finish_stop.wait()

    driver = SlowDriver()
    runtime = BrowserRuntime(BrowserRuntimeConfig(default_timeout_ms=25))
    runtime._playwright = driver  # type: ignore[assignment]

    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.close()

    assert isinstance(captured.value.cause, TimeoutError)
    assert runtime._playwright is driver
    assert runtime._state is BrowserRuntimeState.BROKEN
    finish_stop.set()
    await runtime.close()
    assert driver.stop_calls == 1
    assert runtime._state is BrowserRuntimeState.STOPPED
