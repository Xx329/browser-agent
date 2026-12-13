from collections.abc import Iterator

import pytest

from browser_agent.agent import AgentRuntime, CompletionClaim, ModelTurn
from browser_agent.browser_tools import ActionType, BrowserAction
from browser_agent.evaluation import benchmark_cases, run_benchmark
from browser_agent.task_state import TaskLimits, TaskRequest, TaskState, TaskStatus


class ScriptedModel:
    def __init__(self, *decisions: BrowserAction | CompletionClaim) -> None:
        self.decisions: Iterator[BrowserAction | CompletionClaim] = iter(decisions)

    async def decide(self, state: TaskState) -> ModelTurn:
        return ModelTurn(next(self.decisions))


@pytest.mark.asyncio
async def test_browser_task_verifies_answer_and_records_trace(
    browser_test_server: str,
) -> None:
    runner = AgentRuntime(
        ScriptedModel(CompletionClaim("Shenzhen", "Visible answer: Shenzhen"))
    )
    task = await runner.run(
        TaskRequest("Read the visible city", f"{browser_test_server}/agent.html")
    )

    assert task.state.task_status is TaskStatus.COMPLETED
    assert task.state.answer == "Shenzhen"
    assert [event["event"] for event in task.trace.events] == [
        "task_started",
        "action",
        "observation",
        "model",
        "task_finished",
    ]


@pytest.mark.asyncio
async def test_unverified_completion_is_rejected(browser_test_server: str) -> None:
    runner = AgentRuntime(
        ScriptedModel(CompletionClaim("Mars", "Visible answer: Mars"))
    )
    task = await runner.run(
        TaskRequest("Read the city", f"{browser_test_server}/agent.html")
    )

    assert task.state.task_status is TaskStatus.FAILED
    assert task.state.failure_code == "PAGE_STATE_MISMATCH"
    assert task.state.answer is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("action", "trusted"),
    [
        (BrowserAction(ActionType.NAVIGATE, "https://example.test"), False),
        (BrowserAction(ActionType.TYPE, "#query", {"text": "Shenzhen"}), False),
        (BrowserAction(ActionType.CLICK, "#send"), True),
    ],
)
async def test_agent_blocks_out_of_scope_actions(
    browser_test_server: str, action: BrowserAction, trusted: bool
) -> None:
    url = f"{browser_test_server}/agent.html"
    task = await AgentRuntime(ScriptedModel(action)).run(
        TaskRequest("Read the city", url, trusted_test_site=trusted)
    )

    assert task.state.task_status is TaskStatus.UNSAFE
    assert task.state.failure_code == "UNSAFE_ACTION"
    assert task.state.current_url == url
    assert task.state.current_step == 1


@pytest.mark.asyncio
async def test_agent_stops_on_repeated_actions(browser_test_server: str) -> None:
    step = BrowserAction(ActionType.SCROLL, arguments={"delta_y": 50})
    task = await AgentRuntime(ScriptedModel(step, step, step)).run(
        TaskRequest("Scroll", f"{browser_test_server}/agent.html")
    )

    assert task.state.failure_code == "AGENT_LOOP"
    assert task.state.current_step == 4


@pytest.mark.asyncio
async def test_agent_enforces_step_budget(browser_test_server: str) -> None:
    step = BrowserAction(ActionType.SCROLL, arguments={"delta_y": 200})
    task = await AgentRuntime(ScriptedModel(step)).run(
        TaskRequest(
            "Scroll",
            f"{browser_test_server}/agent.html",
            limits=TaskLimits(max_steps=1),
        )
    )

    assert task.state.failure_code == "TASK_UNRESOLVED"
    assert task.state.current_step == 1


@pytest.mark.asyncio
async def test_benchmark_covers_each_workflow() -> None:
    cases = benchmark_cases()
    assert len(cases) == 20
    result = await run_benchmark(cases=cases[::5])

    assert result["mode"] == "reference"
    assert result["tasks"] == result["successes"] == 4
    assert result["tool_error_rate"] == 0
    assert not result["failure_distribution"]
