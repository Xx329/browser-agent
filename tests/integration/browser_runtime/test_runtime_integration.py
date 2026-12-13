from __future__ import annotations

import asyncio

import pytest
import pytest_asyncio

from browser_agent.browser_runtime import (
    BrowserRuntime,
    BrowserRuntimeConfig,
    BrowserRuntimeError,
    BrowserRuntimeErrorCode,
    BrowserRuntimeState,
)


@pytest_asyncio.fixture
async def runtime() -> BrowserRuntime:
    instance = BrowserRuntime(
        BrowserRuntimeConfig(
            headless=True,
            default_timeout_ms=1_500,
            navigation_timeout_ms=3_000,
            viewport_width=800,
            viewport_height=600,
        )
    )
    await instance.start()
    try:
        yield instance
    finally:
        await instance.close()


@pytest.mark.asyncio
async def test_it_01_start_browser() -> None:
    instance = BrowserRuntime()
    try:
        await instance.start()

        assert instance.is_ready is True
        assert instance._browser is not None
        assert instance._context is not None
        assert instance._page is not None
    finally:
        await instance.close()


@pytest.mark.asyncio
async def test_it_02_navigate(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    requested_url = f"{browser_test_server}/index.html"

    result = await runtime.navigate(requested_url)

    assert result.requested_url == requested_url
    assert result.final_url == requested_url
    assert result.status_code == 200
    assert await runtime.get_current_url() == requested_url


@pytest.mark.asyncio
async def test_it_03_get_title(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    assert await runtime.get_title() == "Browser Runtime Test"


@pytest.mark.asyncio
async def test_it_04_click(runtime: BrowserRuntime, browser_test_server: str) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    await runtime.click("#test-button")

    assert runtime._page is not None
    assert await runtime._page.locator("#click-result").text_content() == "clicked"


@pytest.mark.asyncio
async def test_it_05_fill(runtime: BrowserRuntime, browser_test_server: str) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    await runtime.fill("#test-input", "Browser Agent")

    assert runtime._page is not None
    assert await runtime._page.locator("#test-input").input_value() == "Browser Agent"


@pytest.mark.asyncio
async def test_it_06_select(runtime: BrowserRuntime, browser_test_server: str) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    await runtime.select_option("#test-select", "beta")

    assert runtime._page is not None
    assert await runtime._page.locator("#test-select").input_value() == "beta"


@pytest.mark.asyncio
async def test_it_07_scroll(runtime: BrowserRuntime, browser_test_server: str) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")
    assert runtime._page is not None

    await runtime.scroll(500)

    scroll_y = await runtime._page.evaluate("window.scrollY")
    assert scroll_y > 0


@pytest.mark.asyncio
async def test_it_08_back_navigation(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    index_url = f"{browser_test_server}/index.html"
    await runtime.navigate(index_url)
    await runtime.click("#page2-link")
    assert await runtime.get_title() == "Browser Runtime Page 2"

    result = await runtime.go_back()

    assert result is not None
    assert result.final_url == index_url
    assert await runtime.get_title() == "Browser Runtime Test"


@pytest.mark.asyncio
async def test_back_with_same_url(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    url = f"{browser_test_server}/index.html"
    await runtime.navigate(url)
    assert runtime._page is not None
    await runtime._page.evaluate("history.pushState({step: 2}, '', location.href)")

    result = await runtime.go_back()

    assert result is not None
    assert result.final_url == url
    assert await runtime._page.evaluate("history.state") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["close", "restart"])
async def test_cancel_lifecycle_during_active_action(
    runtime: BrowserRuntime, method: str
) -> None:
    async with runtime._action_lock:
        lifecycle = asyncio.create_task(getattr(runtime, method)())
        await asyncio.sleep(0)
        lifecycle.cancel()
        with pytest.raises(asyncio.CancelledError):
            await lifecycle

    assert runtime._state is BrowserRuntimeState.READY
    assert runtime.is_ready


@pytest.mark.asyncio
async def test_it_09_missing_element(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.click("#does-not-exist")

    assert captured.value.code is BrowserRuntimeErrorCode.ELEMENT_NOT_FOUND


@pytest.mark.asyncio
async def test_present_disabled_element_is_not_interactable(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.click("#disabled-button")

    assert captured.value.code is BrowserRuntimeErrorCode.ELEMENT_NOT_INTERACTABLE


@pytest.mark.asyncio
@pytest.mark.parametrize("milliseconds", [0, -1, 10_001])
async def test_it_10_invalid_wait_is_rejected(
    runtime: BrowserRuntime, milliseconds: int
) -> None:
    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.wait(milliseconds)

    assert captured.value.code is BrowserRuntimeErrorCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_it_10_valid_wait(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")
    await runtime.wait(10)


@pytest.mark.asyncio
async def test_it_11_screenshot(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    await runtime.navigate(f"{browser_test_server}/index.html")

    screenshot = await runtime.screenshot()

    assert isinstance(screenshot, bytes)
    assert len(screenshot) > 8
    assert screenshot.startswith(b"\x89PNG\r\n\x1a\n")


@pytest.mark.asyncio
async def test_it_12_repeated_start() -> None:
    instance = BrowserRuntime()
    try:
        await instance.start()
        original_resources = (
            instance._playwright,
            instance._browser,
            instance._context,
            instance._page,
        )

        await instance.start()

        assert (
            instance._playwright,
            instance._browser,
            instance._context,
            instance._page,
        ) == original_resources
    finally:
        await instance.close()


@pytest.mark.asyncio
async def test_it_13_repeated_close() -> None:
    instance = BrowserRuntime()
    await instance.start()

    await instance.close()
    await instance.close()

    assert instance._state is BrowserRuntimeState.STOPPED
    assert instance._playwright is None
    assert instance._browser is None
    assert instance._context is None
    assert instance._page is None


@pytest.mark.asyncio
async def test_it_14_context_manager_cleanup_preserves_error() -> None:
    instance = BrowserRuntime()

    with pytest.raises(ValueError, match="block failed"):
        async with instance:
            raise ValueError("block failed")

    assert instance._state is BrowserRuntimeState.STOPPED
    assert instance._playwright is None
    assert instance._browser is None
    assert instance._context is None
    assert instance._page is None


@pytest.mark.asyncio
async def test_it_15_browser_disconnect(runtime: BrowserRuntime) -> None:
    assert runtime._browser is not None

    await runtime._browser.close()
    await asyncio.sleep(0)

    assert runtime._state is BrowserRuntimeState.BROKEN
    assert runtime.is_ready is False
    with pytest.raises(BrowserRuntimeError) as captured:
        await runtime.get_title()
    assert captured.value.code is BrowserRuntimeErrorCode.BROWSER_CRASH


@pytest.mark.asyncio
async def test_it_16_restart(
    runtime: BrowserRuntime, browser_test_server: str
) -> None:
    assert runtime._browser is not None
    original_browser = runtime._browser
    await original_browser.close()
    await asyncio.sleep(0)

    await runtime.restart()
    result = await runtime.navigate(f"{browser_test_server}/index.html")

    assert runtime.is_ready is True
    assert runtime._browser is not original_browser
    assert result.status_code == 200


@pytest.mark.asyncio
async def test_navigation_timeout_is_normalized(browser_test_server: str) -> None:
    instance = BrowserRuntime(
        BrowserRuntimeConfig(default_timeout_ms=400, navigation_timeout_ms=100)
    )
    try:
        await instance.start()

        with pytest.raises(BrowserRuntimeError) as captured:
            await instance.navigate(f"{browser_test_server}/slow.html")

        assert captured.value.code is BrowserRuntimeErrorCode.NAVIGATION_TIMEOUT
    finally:
        await instance.close()
