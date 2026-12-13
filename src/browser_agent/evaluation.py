"""M07 reproducible Chromium benchmark and aggregate metrics."""

import json
from collections import Counter
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import ceil
from statistics import fmean, median
from threading import Thread
from urllib.parse import urlsplit

from browser_agent.agent import (
    AgentRuntime,
    CompletionClaim,
    DecisionModel,
    ModelTurn,
    TaskResult,
    verify_visible_answer,
)
from browser_agent.browser_tools import ActionType, BrowserAction
from browser_agent.task_state import TaskRequest, TaskState, TaskStatus


@dataclass(frozen=True, slots=True)
class BenchmarkCase:
    """One benchmark item with an independently checked fixture answer."""

    key: str
    category: str
    goal: str
    answer: str
    filter_value: str


def benchmark_cases() -> tuple[BenchmarkCase, ...]:
    """Build the 20 built-in cases covering four browser workflows."""
    goals = {
        "read": "Read the record code shown on this page.",
        "navigate": "Open the record from the index and return its code.",
        "form": "Use the test form to find the code for filter",
        "workflow": (
            "Open the finder, select the region, and return its code for filter"
        ),
    }
    regions = ("north", "south", "east", "west", "central")
    return tuple(
        BenchmarkCase(
            key=f"{category}-{index}",
            category=category,
            goal=goal if category in {"read", "navigate"} else f"{goal} {region}",
            answer=f"{category.upper()}-{781 + 47 * index}-{region.upper()}",
            filter_value=region,
        )
        for category, goal in goals.items()
        for index, region in enumerate(regions, 1)
    )


async def run_benchmark(
    model: DecisionModel | None = None,
    cases: Sequence[BenchmarkCase] | None = None,
) -> dict[str, object]:
    """Run the benchmark in Chromium and return a JSON-serializable report."""
    selected = tuple(cases) if cases is not None else benchmark_cases()
    if not selected or len({case.key for case in selected}) != len(selected):
        raise ValueError("benchmark requires cases with distinct keys")
    results: list[TaskResult] = []
    runner = AgentRuntime(model if model is not None else _FixtureModel())
    with _serve_benchmark(selected) as origin:
        for case in selected:
            expected = case.answer

            def verify(
                claim: CompletionClaim, state: TaskState, expected: str = expected
            ) -> bool:
                return claim.answer.strip() == expected and verify_visible_answer(
                    claim, state
                )

            results.append(
                await runner.run(
                    TaskRequest(
                        case.goal, f"{origin}/{case.key}/start", trusted_test_site=True
                    ),
                    verify=verify,
                )
            )
    return _report(
        selected, results, "reference" if model is None else "configured-model"
    )


def _report(
    cases: Sequence[BenchmarkCase], results: Sequence[TaskResult], mode: str
) -> dict[str, object]:
    successes = sum(
        result.state.task_status is TaskStatus.COMPLETED for result in results
    )
    claims = sum(result.state.model_declared_completion for result in results)
    calls = [call for result in results for _, call in result.state.action_history]
    durations = sorted(result.duration_ms for result in results)
    failures = Counter(
        result.state.failure_code for result in results if result.state.failure_code
    )
    usage = [
        event
        for result in results
        for event in result.trace.events
        if event["event"] == "model"
    ]
    tokens = [
        value
        for event in usage
        for key in ("input_tokens", "output_tokens")
        if type(value := event.get(key)) is int
    ]
    costs = [
        value
        for event in usage
        if isinstance(value := event.get("cost"), (float, int))
        and not isinstance(value, bool)
    ]
    return {
        "mode": mode,
        "tasks": len(results),
        "successes": successes,
        "task_success_rate": successes / len(results),
        "completion_accuracy": successes / claims if claims else None,
        "tool_error_rate": sum(not call.success for call in calls) / len(calls)
        if calls
        else None,
        "average_steps": fmean(result.state.current_step for result in results),
        "loop_rate": failures["AGENT_LOOP"] / len(results),
        "unsafe_tasks_blocked": failures["UNSAFE_ACTION"],
        "latency_ms": {
            "mean": fmean(durations),
            "p50": median(durations),
            "p95": durations[ceil(len(durations) * 0.95) - 1],
        },
        "tokens": sum(tokens) if tokens else None,
        "cost": sum(costs) if costs else None,
        "failure_distribution": dict(failures),
        "cases": [
            {
                "id": case.key,
                "category": case.category,
                "status": result.state.task_status.value,
                "steps": result.state.current_step,
                "error": result.state.failure_code,
                "duration_ms": result.duration_ms,
            }
            for case, result in zip(cases, results, strict=True)
        ],
    }


class _FixtureModel:
    """A deterministic fixture driver for local integration regressions."""

    async def decide(self, state: TaskState) -> ModelTurn:
        page = state.observation_history[-1]
        controls = {element.dom_id: element for element in page.interactive_elements}
        for line in page.visible_text.splitlines():
            if line.startswith("Record code: "):
                return ModelTurn(
                    CompletionClaim(line.removeprefix("Record code: "), line)
                )
        if (link := controls.get("open")) and link.href:
            return ModelTurn(BrowserAction(ActionType.NAVIGATE, link.href))
        previous = state.action_history[-1][0].action_type
        filter_value = state.user_goal.rsplit(" ", 1)[-1]
        if "query" in controls and previous is not ActionType.TYPE:
            return ModelTurn(
                BrowserAction(ActionType.TYPE, "#query", {"text": filter_value})
            )
        if "region" in controls and previous is not ActionType.SELECT:
            return ModelTurn(
                BrowserAction(ActionType.SELECT, "#region", {"value": filter_value})
            )
        return ModelTurn(BrowserAction(ActionType.CLICK, "#show"))


@contextmanager
def _serve_benchmark(cases: Sequence[BenchmarkCase]) -> Iterator[str]:
    by_key = {case.key: case for case in cases}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            key, _, stage = urlsplit(self.path).path.strip("/").partition("/")
            case = by_key.get(key)
            if case is None or stage not in {"start", "result"}:
                self.send_error(404)
                return
            body = _fixture_page(case, stage).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def _fixture_page(case: BenchmarkCase, stage: str) -> str:
    answer = escape(case.answer)
    link = f'<a id="open" href="/{escape(case.key, quote=True)}/result">Open record</a>'
    if case.category == "read" or (case.category == "navigate" and stage == "result"):
        body = f"<p>Record code: {answer}</p>"
    elif case.category == "navigate" or (
        case.category == "workflow" and stage == "start"
    ):
        body = link
    else:
        if case.category == "form":
            field = '<label>Filter <input id="query"></label>'
            control = "query"
        else:
            options = "".join(
                f"<option>{region}</option>"
                for region in ("north", "south", "east", "west", "central")
            )
            field = f'<label>Region <select id="region">{options}</select></label>'
            control = "region"
        expected = json.dumps(case.filter_value).replace("<", "\\u003c")
        message = json.dumps(f"Record code: {case.answer}").replace("<", "\\u003c")
        body = f"""
{field}
<button id="show" type="button">Show record</button>
<p id="result"></p>
<script>
  document.querySelector("#show").addEventListener("click", () => {{
    const selected = document.querySelector("#{control}").value;
    document.querySelector("#result").textContent =
      selected === {expected} ? {message} : "No matching record";
  }});
</script>"""
    return (
        "<!doctype html><html><title>Browser Agent benchmark</title>"
        f"<body>{body}</body></html>"
    )
