"""Async Chromium lifecycle and browser actions for M01."""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from ipaddress import IPv6Address
from types import TracebackType
from urllib.parse import urlparse

from playwright.async_api import (
    Browser,
    BrowserContext,
    Locator,
    Page,
    Playwright,
    Response,
    async_playwright,
)
from playwright.async_api import (
    Error as PlaywrightError,
)
from playwright.async_api import (
    TimeoutError as PlaywrightTimeoutError,
)

from ._page_snapshot import READ_PAGE_SNAPSHOT
from .config import BrowserRuntimeConfig
from .errors import BrowserRuntimeError, BrowserRuntimeErrorCode
from .types import (
    BrowserElementSnapshot,
    BrowserPageSnapshot,
    BrowserRuntimeState,
    NavigationResult,
)

logger = logging.getLogger(__name__)

_MAX_EXPLICIT_WAIT_MS = 10_000
_HOST_LABEL = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?")


def _invalid_argument(operation: str, message: str) -> BrowserRuntimeError:
    return BrowserRuntimeError(
        code=BrowserRuntimeErrorCode.INVALID_ARGUMENT,
        operation=operation,
        message=message,
        recoverable=False,
    )


def _validate_url(url: str) -> None:
    """Validate the public navigation URL contract."""
    if not isinstance(url, str) or not url or any(
        char.isspace() or ord(char) < 32 or char in "\x7f\\"
        for char in url
    ):
        raise _invalid_argument("navigate", "url must be a non-empty HTTP(S) URL")

    try:
        parsed = urlparse(url)
        hostname = parsed.hostname
        _ = parsed.port
    except ValueError as exc:
        raise _invalid_argument("navigate", "url is malformed") from exc

    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise _invalid_argument(
            "navigate", "only http:// and https:// URLs are allowed"
        )
    if hostname is None or "@" in parsed.netloc:
        raise _invalid_argument("navigate", "url must have a host and no credentials")
    try:
        if parsed.netloc.startswith("["):
            IPv6Address(hostname)
            if not re.fullmatch(r"\[[^\]]+\](?::[0-9]+)?", parsed.netloc):
                raise ValueError("invalid IPv6 authority")
        else:
            domain = hostname.encode("idna").decode("ascii").removesuffix(".")
            if len(domain) > 253 or not all(
                _HOST_LABEL.fullmatch(label) for label in domain.split(".")
            ):
                raise ValueError("invalid hostname")
    except ValueError as exc:
        raise _invalid_argument("navigate", "url must have a valid host") from exc


class BrowserRuntime:
    """Own and serialize access to one Playwright Chromium browser session.

    Args:
        config: Runtime timeouts, viewport, and headless mode. Defaults are used
            when omitted.
    """

    def __init__(self, config: BrowserRuntimeConfig | None = None) -> None:
        self.config = config or BrowserRuntimeConfig()
        self._state = BrowserRuntimeState.STOPPED
        self._playwright: Playwright | None = None
        self._driver_start: asyncio.Task[Playwright] | None = None
        self._driver_stop: asyncio.Task[None] | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._lifecycle_lock = asyncio.Lock()
        self._action_lock = asyncio.Lock()

    async def __aenter__(self) -> BrowserRuntime:
        """Start the runtime and return it for an async context manager."""
        await self.start()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close all owned resources, preserving an exception from the block."""
        try:
            await self.close()
        except Exception:
            if exc is None:
                raise
            logger.error(
                "Browser runtime cleanup failed while handling an exception"
            )

    @property
    def is_ready(self) -> bool:
        """Return whether the runtime has a connected browser and active page."""
        return (
            self._state is BrowserRuntimeState.READY
            and self._playwright is not None
            and self._browser is not None
            and self._browser.is_connected()
            and self._context is not None
            and self._page is not None
            and not self._page.is_closed()
        )

    async def start(self) -> None:
        """Start Chromium and create this runtime's context and active page.

        Raises:
            BrowserRuntimeError: If Chromium or a required resource cannot start.
            asyncio.CancelledError: If the calling task is cancelled.
        """
        async with self._lifecycle_lock, self._action_lock:
            if self.is_ready:
                return
            if self._state is BrowserRuntimeState.BROKEN:
                raise BrowserRuntimeError(
                    code=BrowserRuntimeErrorCode.BROWSER_CRASH,
                    operation="start",
                    message="runtime is broken; call restart() to recover",
                    recoverable=True,
                )
            await self._start_locked()

    async def _start_locked(self) -> None:
        if self._has_resources:
            await self._stop_locked("start")
        self._state = BrowserRuntimeState.STARTING
        logger.info("Starting browser runtime")
        try:
            async with asyncio.timeout(self.config.startup_timeout_ms / 1_000):
                self._driver_start = asyncio.create_task(async_playwright().start())
                await self._resolve_driver_start()
                assert self._playwright is not None
                self._browser = await self._playwright.chromium.launch(
                    headless=self.config.headless
                )
                self._browser.on("disconnected", self._on_browser_disconnected)
                self._context = await self._browser.new_context(
                    accept_downloads=False,
                    viewport={
                        "width": self.config.viewport_width,
                        "height": self.config.viewport_height,
                    },
                )
                self._context.set_default_timeout(self.config.default_timeout_ms)
                self._context.set_default_navigation_timeout(
                    self.config.navigation_timeout_ms
                )
                self._page = await self._context.new_page()
            self._state = BrowserRuntimeState.READY
            logger.info("Browser runtime ready")
        except asyncio.CancelledError:
            await self._finish_cleanup()
            raise
        except Exception as exc:
            await self._finish_cleanup()
            error = BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.BROWSER_START_FAILED,
                operation="start",
                message="failed to start Chromium browser runtime",
                recoverable=True,
                cause=exc,
            )
            logger.error("Browser runtime start failed (%s)", type(exc).__name__)
            raise error from exc

    async def close(self) -> None:
        """Idempotently close Page, Context, Browser, and Playwright in order.

        Raises:
            BrowserRuntimeError: If an unexpected cleanup operation fails.
            asyncio.CancelledError: If the calling task is cancelled.
        """
        async with self._lifecycle_lock, self._action_lock:
            if self._state is BrowserRuntimeState.STOPPED and not self._has_resources:
                return
            logger.info("Closing browser runtime")
            await self._stop_locked("close")
            logger.info("Browser runtime closed")

    async def restart(self) -> None:
        """Discard all current state and start a fresh Chromium session.

        Raises:
            BrowserRuntimeError: If cleanup or startup fails.
            asyncio.CancelledError: If the calling task is cancelled.
        """
        logger.info("Restarting browser runtime")
        async with self._lifecycle_lock, self._action_lock:
            await self._stop_locked("restart")
            await self._start_locked()

    async def _stop_locked(self, operation: str) -> None:
        error = await self._finish_cleanup()
        if error is not None:
            raise BrowserRuntimeError(
                code=(
                    BrowserRuntimeErrorCode.BROWSER_START_FAILED
                    if operation == "start"
                    else BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR
                ),
                operation=operation,
                message="could not cleanly close browser resources",
                recoverable=True,
                cause=error,
            ) from error

    async def _finish_cleanup(self) -> Exception | None:
        self._state = BrowserRuntimeState.CLOSING
        cleanup = asyncio.create_task(self._cleanup_resources())
        cancelled = False
        try:
            # Hold both locks until the one cleanup task completes, even on re-cancel.
            while not cleanup.done():
                try:
                    await asyncio.shield(cleanup)
                except asyncio.CancelledError:
                    cancelled = True
            error = cleanup.result()
        finally:
            self._state = (
                BrowserRuntimeState.BROKEN
                if self._has_resources
                else BrowserRuntimeState.STOPPED
            )
        if cancelled:
            raise asyncio.CancelledError
        return error

    async def navigate(self, url: str) -> NavigationResult:
        """Navigate the active page to an HTTP(S) URL.

        Args:
            url: Absolute HTTP or HTTPS URL.

        Returns:
            Requested URL, resulting page URL, and HTTP status when available.

        Raises:
            BrowserRuntimeError: If validation, readiness, timeout, or navigation fails.
        """
        _validate_url(url)
        async with self._action_lock:
            page = self._require_page("navigate")
            logger.info("Navigating browser page")
            try:
                response = await page.goto(
                    url,
                    wait_until="load",
                    timeout=self.config.navigation_timeout_ms,
                )
            except PlaywrightTimeoutError as exc:
                raise self._navigation_error(
                    BrowserRuntimeErrorCode.NAVIGATION_TIMEOUT,
                    "navigation timed out",
                    exc,
                ) from exc
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation="navigate",
                    fallback_code=BrowserRuntimeErrorCode.NAVIGATION_FAILED,
                    message="navigation failed",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error("navigate", exc) from exc
            return self._navigation_result(url, response, page.url)

    async def click(self, selector: str) -> None:
        """Click the element identified by a Playwright-compatible selector.

        Args:
            selector: Non-empty Playwright-compatible selector.

        Raises:
            BrowserRuntimeError: If validation, readiness, or interaction fails.
        """
        await self._element_action("click", selector)

    async def fill(self, selector: str, text: str) -> None:
        """Replace the value of an editable element.

        Args:
            selector: Non-empty Playwright-compatible selector.
            text: Complete value to place in the element.

        Raises:
            BrowserRuntimeError: If validation, readiness, or interaction fails.
        """
        if not isinstance(text, str):
            raise _invalid_argument("fill", "text must be a string")
        await self._element_action("fill", selector, text)

    async def select_option(self, selector: str, value: str) -> None:
        """Select an option by value from a select element.

        Args:
            selector: Non-empty Playwright-compatible selector.
            value: Option value to select.

        Raises:
            BrowserRuntimeError: If validation, readiness, or interaction fails.
        """
        if not isinstance(value, str):
            raise _invalid_argument("select_option", "value must be a string")
        await self._element_action("select_option", selector, value)

    async def scroll(self, delta_y: int) -> None:
        """Scroll the active page vertically by the supplied pixel delta.

        Args:
            delta_y: Signed number of pixels to scroll.

        Raises:
            BrowserRuntimeError: If validation, readiness, or execution fails.
        """
        if isinstance(delta_y, bool) or not isinstance(delta_y, int):
            raise _invalid_argument("scroll", "delta_y must be an integer")
        async with self._action_lock:
            page = self._require_page("scroll")
            try:
                await page.evaluate("deltaY => window.scrollBy(0, deltaY)", delta_y)
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation="scroll",
                    fallback_code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                    message="scroll failed",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error("scroll", exc) from exc

    async def go_back(self) -> NavigationResult | None:
        """Navigate to the previous history entry when one exists.

        Returns:
            A navigation result, or None when the browser has no prior entry.

        Raises:
            BrowserRuntimeError: If readiness, timeout, or navigation fails.
        """
        async with self._action_lock:
            page = self._require_page("go_back")
            previous_url = page.url
            try:
                async with asyncio.timeout(self.config.default_timeout_ms / 1_000):
                    same_origin_history = await page.evaluate(
                        "window.navigation?.canGoBack === true"
                    )
                response = await page.go_back(
                    wait_until="load", timeout=self.config.navigation_timeout_ms
                )
            except (PlaywrightTimeoutError, TimeoutError) as exc:
                raise BrowserRuntimeError(
                    code=BrowserRuntimeErrorCode.NAVIGATION_TIMEOUT,
                    operation="go_back",
                    message="back navigation timed out",
                    recoverable=True,
                    cause=exc,
                ) from exc
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation="go_back",
                    fallback_code=BrowserRuntimeErrorCode.NAVIGATION_FAILED,
                    message="back navigation failed",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error("go_back", exc) from exc
            if (
                response is None
                and page.url == previous_url
                and not same_origin_history
            ):
                return None
            return self._navigation_result(page.url, response, page.url)

    async def wait(self, milliseconds: int) -> None:
        """Explicitly wait for a bounded number of milliseconds.

        Args:
            milliseconds: Duration satisfying ``0 < milliseconds <= 10_000``.

        Raises:
            BrowserRuntimeError: If the duration or runtime state is invalid.
        """
        if (
            isinstance(milliseconds, bool)
            or not isinstance(milliseconds, int)
            or not 0 < milliseconds <= _MAX_EXPLICIT_WAIT_MS
        ):
            raise _invalid_argument(
                "wait", "milliseconds must satisfy 0 < milliseconds <= 10000"
            )
        async with self._action_lock:
            page = self._require_page("wait")
            try:
                await page.wait_for_timeout(milliseconds)
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation="wait",
                    fallback_code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                    message="explicit wait failed",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error("wait", exc) from exc

    async def get_current_url(self) -> str:
        """Return the active page URL.

        Raises:
            BrowserRuntimeError: If the runtime is not ready or has crashed.
        """
        async with self._action_lock:
            return self._require_page("get_current_url").url

    async def get_title(self) -> str:
        """Return the active page title.

        Raises:
            BrowserRuntimeError: If readiness or browser execution fails.
        """
        async with self._action_lock:
            page = self._require_page("get_title")
            try:
                return await page.title()
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation="get_title",
                    fallback_code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                    message="could not read page title",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error("get_title", exc) from exc

    async def screenshot(self) -> bytes:
        """Capture and return a PNG screenshot of the active page.

        Returns:
            PNG image bytes.

        Raises:
            BrowserRuntimeError: If readiness or screenshot capture fails.
        """
        async with self._action_lock:
            page = self._require_page("screenshot")
            try:
                return await page.screenshot(type="png")
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation="screenshot",
                    fallback_code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                    message="screenshot failed",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error("screenshot", exc) from exc

    async def capture_page_snapshot(
        self, *, max_text_characters: int, max_elements: int
    ) -> BrowserPageSnapshot:
        """Read the active main-frame document under the runtime's action lock.

        Args:
            max_text_characters: Positive limit in UTF-16 code units.
            max_elements: Positive limit on the number of rendered controls.

        Returns:
            Plain snapshot data from one document evaluation.

        Raises:
            BrowserRuntimeError: If limits are invalid or the read fails.
            asyncio.CancelledError: If the calling task is cancelled.
        """
        operation = "capture_page_snapshot"
        for name, limit in (
            ("max_text_characters", max_text_characters),
            ("max_elements", max_elements),
        ):
            if isinstance(limit, bool) or not isinstance(limit, int) or limit <= 0:
                raise _invalid_argument(operation, f"{name} must be a positive integer")

        async with self._action_lock:
            page = self._require_page(operation)
            try:
                # Page.evaluate does not inherit Playwright's default action timeout.
                async with asyncio.timeout(self.config.default_timeout_ms / 1_000):
                    data = await page.evaluate(
                        READ_PAGE_SNAPSHOT,
                        {
                            "maxTextCharacters": max_text_characters,
                            "maxElements": max_elements,
                        },
                    )
                return BrowserPageSnapshot(
                    url=data["url"],
                    title=data["title"],
                    visible_text=data["visible_text"],
                    interactive_elements=tuple(
                        BrowserElementSnapshot(**element)
                        for element in data["interactive_elements"]
                    ),
                )
            except TimeoutError as exc:
                raise BrowserRuntimeError(
                    code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                    operation=operation,
                    message="page snapshot timed out",
                    recoverable=True,
                    cause=exc,
                ) from exc
            except PlaywrightError as exc:
                raise self._playwright_operation_error(
                    operation=operation,
                    fallback_code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                    message="could not capture page snapshot",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error(operation, exc) from exc

    @property
    def _has_resources(self) -> bool:
        return any(
            resource is not None
            for resource in (
                self._page,
                self._context,
                self._browser,
                self._playwright,
                self._driver_start,
                self._driver_stop,
            )
        )

    async def _cleanup_resources(self) -> Exception | None:
        first_error: Exception | None = None

        page = self._page
        if page is not None:
            error = await self._close_resource("page", page.close)
            if error is None:
                self._page = None
            first_error = first_error or error

        context = self._context
        if context is not None:
            error = await self._close_resource("context", context.close)
            if error is None:
                self._page = self._context = None
            first_error = first_error or error

        browser = self._browser
        if browser is not None:
            error = await self._close_resource("browser", browser.close)
            if error is None:
                self._page = self._context = self._browser = None
            first_error = first_error or error

        if self._driver_start is not None:
            error = await self._close_resource(
                "playwright startup", self._resolve_driver_start
            )
            first_error = first_error or error

        if self._playwright is not None:
            error = await self._close_resource("playwright", self._stop_driver)
            if error is None:
                self._page = self._context = self._browser = self._playwright = None
            first_error = first_error or error

        return first_error

    async def _resolve_driver_start(self) -> None:
        task = self._driver_start
        assert task is not None
        try:
            self._playwright = await asyncio.shield(task)
        except Exception:
            self._driver_start = None
            raise
        # A cancelled waiter may race a successfully completed task. Keep it
        # until a waiter has actually acquired the resulting driver handle.
        self._driver_start = None

    async def _stop_driver(self) -> None:
        if self._driver_stop is None:
            assert self._playwright is not None
            self._driver_stop = asyncio.create_task(self._playwright.stop())
        task = self._driver_stop
        try:
            await asyncio.shield(task)
        except Exception:
            self._driver_stop = None
            raise
        self._driver_stop = None

    async def _close_resource(
        self, name: str, close: Callable[[], Awaitable[None]]
    ) -> Exception | None:
        try:
            async with asyncio.timeout(self.config.default_timeout_ms / 1_000):
                await close()
        except Exception as exc:
            if isinstance(exc, PlaywrightError) and (
                exc.name == "TargetClosedError"
                or type(exc).__name__ == "TargetClosedError"
            ):
                logger.debug("Browser resource already closed: %s", name)
                return None
            logger.error(
                "Browser resource close failed: %s (%s)", name, type(exc).__name__
            )
            return exc
        return None

    def _on_browser_disconnected(self, _browser: Browser) -> None:
        if self._state is BrowserRuntimeState.READY:
            self._state = BrowserRuntimeState.BROKEN
            logger.error("Browser disconnected; runtime marked broken")

    def _require_page(self, operation: str) -> Page:
        browser = self._browser
        if self._state is BrowserRuntimeState.BROKEN or (
            browser is not None and not browser.is_connected()
        ):
            self._state = BrowserRuntimeState.BROKEN
            raise BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.BROWSER_CRASH,
                operation=operation,
                message="browser is disconnected",
                recoverable=True,
            )
        if self._state is not BrowserRuntimeState.READY:
            raise BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                operation=operation,
                message="browser runtime is not ready",
                recoverable=True,
            )
        if browser is None or self._context is None or self._page is None:
            raise BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                operation=operation,
                message="browser runtime resources are unavailable",
                recoverable=True,
            )
        if self._page.is_closed():
            raise BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                operation=operation,
                message="active browser page is closed",
                recoverable=True,
            )
        return self._page

    async def _element_action(
        self, operation: str, selector: str, value: str | None = None
    ) -> None:
        if not isinstance(selector, str) or not selector.strip():
            raise _invalid_argument(operation, "selector must be a non-empty string")
        async with self._action_lock:
            page = self._require_page(operation)
            locator = page.locator(selector)
            try:
                if operation == "click":
                    await locator.click(timeout=self.config.default_timeout_ms)
                elif operation == "fill":
                    await locator.fill(
                        value or "", timeout=self.config.default_timeout_ms
                    )
                else:
                    await locator.select_option(
                        value=value or "", timeout=self.config.default_timeout_ms
                    )
            except PlaywrightTimeoutError as exc:
                raise await self._classify_element_timeout(
                    operation, locator, exc
                ) from exc
            except PlaywrightError as exc:
                if self._looks_like_invalid_selector(exc):
                    raise BrowserRuntimeError(
                        code=BrowserRuntimeErrorCode.INVALID_ARGUMENT,
                        operation=operation,
                        message="selector is not valid",
                        recoverable=False,
                        cause=exc,
                    ) from exc
                raise self._playwright_operation_error(
                    operation=operation,
                    fallback_code=BrowserRuntimeErrorCode.ELEMENT_NOT_INTERACTABLE,
                    message="element could not be interacted with",
                    cause=exc,
                ) from exc
            except Exception as exc:
                raise self._unexpected_error(operation, exc) from exc

    async def _classify_element_timeout(
        self,
        operation: str,
        locator: Locator,
        cause: PlaywrightTimeoutError,
    ) -> BrowserRuntimeError:
        if self._browser is None or not self._browser.is_connected():
            self._state = BrowserRuntimeState.BROKEN
            return BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.BROWSER_CRASH,
                operation=operation,
                message="browser disconnected during element interaction",
                recoverable=True,
                cause=cause,
            )
        try:
            async with asyncio.timeout(self.config.default_timeout_ms / 1_000):
                count = await locator.count()
        except TimeoutError as exc:
            return BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                operation=operation,
                message="element verification timed out",
                recoverable=True,
                cause=exc,
            )
        except PlaywrightError as exc:
            return self._playwright_operation_error(
                operation=operation,
                fallback_code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
                message="could not verify element after timeout",
                cause=exc,
            )
        if count == 0:
            code = BrowserRuntimeErrorCode.ELEMENT_NOT_FOUND
            message = "element was not found before the timeout"
        else:
            code = BrowserRuntimeErrorCode.ELEMENT_NOT_INTERACTABLE
            message = "element was present but not interactable before the timeout"
        return BrowserRuntimeError(
            code=code,
            operation=operation,
            message=message,
            recoverable=True,
            cause=cause,
        )

    def _navigation_error(
        self,
        code: BrowserRuntimeErrorCode,
        message: str,
        cause: BaseException,
    ) -> BrowserRuntimeError:
        if self._browser is None or not self._browser.is_connected():
            self._state = BrowserRuntimeState.BROKEN
            return BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.BROWSER_CRASH,
                operation="navigate",
                message="browser disconnected during navigation",
                recoverable=True,
                cause=cause,
            )
        return BrowserRuntimeError(
            code=code,
            operation="navigate",
            message=message,
            recoverable=True,
            cause=cause,
        )

    def _playwright_operation_error(
        self,
        *,
        operation: str,
        fallback_code: BrowserRuntimeErrorCode,
        message: str,
        cause: PlaywrightError,
    ) -> BrowserRuntimeError:
        if self._browser is None or not self._browser.is_connected():
            self._state = BrowserRuntimeState.BROKEN
            return BrowserRuntimeError(
                code=BrowserRuntimeErrorCode.BROWSER_CRASH,
                operation=operation,
                message="browser disconnected during operation",
                recoverable=True,
                cause=cause,
            )
        return BrowserRuntimeError(
            code=fallback_code,
            operation=operation,
            message=message,
            recoverable=True,
            cause=cause,
        )

    @staticmethod
    def _looks_like_invalid_selector(error: PlaywrightError) -> bool:
        lowered = str(error).lower()
        return "selector" in lowered and (
            "unexpected token" in lowered
            or "unknown engine" in lowered
            or "invalid" in lowered
            or "parse" in lowered
        )

    @staticmethod
    def _navigation_result(
        requested_url: str, response: Response | None, final_url: str
    ) -> NavigationResult:
        return NavigationResult(
            requested_url=requested_url,
            final_url=final_url,
            status_code=response.status if response is not None else None,
        )

    @staticmethod
    def _unexpected_error(operation: str, cause: Exception) -> BrowserRuntimeError:
        logger.error(
            "Unexpected browser runtime error in %s (%s)",
            operation,
            type(cause).__name__,
        )
        return BrowserRuntimeError(
            code=BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR,
            operation=operation,
            message="unexpected browser runtime execution error",
            recoverable=True,
            cause=cause,
        )
