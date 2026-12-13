import json
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from browser_agent.agent import CompletionClaim, verify_visible_answer
from browser_agent.browser_runtime import BrowserRuntime
from browser_agent.browser_tools import ActionType, BrowserAction, BrowserToolLayer
from browser_agent.model import OpenAICompatibleModel
from browser_agent.observation import PageObservation
from browser_agent.task_state import TaskState


def _page(text: str) -> PageObservation:
    return PageObservation(
        "https://example.test", "Fixture", text, (), None, datetime.now(UTC)
    )


def test_comparison_requires_support_for_each_answer_line() -> None:
    state = TaskState("Compare prices", 5)
    state.record_observation(_page("Model A: $20"))
    state.record_observation(_page("Model B: $30"))

    assert verify_visible_answer(
        CompletionClaim("Model A: $20\nModel B: $30", ("Model A: $20", "Model B: $30")),
        state,
    )
    assert not verify_visible_answer(
        CompletionClaim("Model A: $20\nModel B: $10", ("Model A: $20", "Model B: $10")),
        state,
    )


@pytest.mark.asyncio
async def test_tools_reject_boolean_in_integer_argument() -> None:
    runtime = AsyncMock(spec=BrowserRuntime)
    result = await BrowserToolLayer(runtime).execute(
        BrowserAction(ActionType.SCROLL, arguments={"delta_y": True})
    )

    assert not result.success
    assert result.error_code == "INVALID_ARGUMENT"
    runtime.scroll.assert_not_awaited()


@pytest.mark.asyncio
async def test_model_adapter_reads_json_and_usage() -> None:
    state = TaskState("Read the city", 5)
    state.record_observation(_page("City: Shenzhen"))
    payload = {
        "choices": [
            {
                "message": {
                    "content": json.dumps(
                        {
                            "action": "COMPLETE",
                            "answer": "Shenzhen",
                            "evidence": "City: Shenzhen",
                        }
                    )
                }
            }
        ],
        "usage": {"prompt_tokens": 22, "completion_tokens": 9},
    }
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(
        payload
    ).encode()
    with patch("browser_agent.model.build_opener", return_value=opener):
        turn = await OpenAICompatibleModel("fixture", "fixture-key").decide(state)

    assert turn.decision == CompletionClaim("Shenzhen", "City: Shenzhen")
    assert (turn.input_tokens, turn.output_tokens) == (22, 9)
    request = opener.open.call_args.args[0]
    assert request.full_url.endswith("/v1/chat/completions")
    assert json.loads(request.data)["response_format"] == {"type": "json_object"}
