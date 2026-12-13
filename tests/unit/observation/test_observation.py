import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from browser_agent.browser_runtime import (
    BrowserRuntime,
    BrowserRuntimeConfig,
    BrowserRuntimeError,
    BrowserRuntimeErrorCode,
)
from browser_agent.observation import ObservationLayer


@pytest.mark.asyncio
@pytest.mark.parametrize("max_text_characters,max_elements", [(0, 1), (1, False)])
async def test_snapshot_requires_positive_integer_limits(
    max_text_characters: int, max_elements: int
) -> None:
    with pytest.raises(BrowserRuntimeError) as error:
        await BrowserRuntime().capture_page_snapshot(
            max_text_characters=max_text_characters, max_elements=max_elements
        )

    assert error.value.code == BrowserRuntimeErrorCode.INVALID_ARGUMENT


@pytest.mark.asyncio
async def test_observe_reports_runtime_not_ready() -> None:
    with pytest.raises(BrowserRuntimeError) as error:
        await ObservationLayer(BrowserRuntime()).observe()

    assert error.value.code == BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR
    assert error.value.operation == "capture_page_snapshot"


@pytest.mark.asyncio
async def test_observe_normalizes_snapshot_timeout() -> None:
    async def wait_for_response(*_args: object) -> None:
        await asyncio.Event().wait()

    runtime = BrowserRuntime(BrowserRuntimeConfig(default_timeout_ms=25))
    page = AsyncMock()
    page.evaluate.side_effect = wait_for_response
    with (
        patch.object(runtime, "_require_page", return_value=page),
        pytest.raises(BrowserRuntimeError, match="page snapshot timed out") as error,
    ):
        await ObservationLayer(runtime).observe()

    assert error.value.code == BrowserRuntimeErrorCode.TOOL_EXECUTION_ERROR
    assert error.value.recoverable
    assert not runtime._action_lock.locked()


@pytest.mark.asyncio
async def test_observe_propagates_task_cancellation() -> None:
    evaluation_started = asyncio.Event()

    async def wait_for_response(*_args: object) -> None:
        evaluation_started.set()
        await asyncio.Event().wait()

    runtime = BrowserRuntime()
    page = AsyncMock()
    page.evaluate.side_effect = wait_for_response
    with patch.object(runtime, "_require_page", return_value=page):
        task = asyncio.create_task(ObservationLayer(runtime).observe())
        await asyncio.wait_for(evaluation_started.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert not runtime._action_lock.locked()
