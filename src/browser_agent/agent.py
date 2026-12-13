"""M04 bounded observe, decide, act, and verify loop."""

import asyncio
import re
from collections.abc import Callable
from dataclasses import dataclass
from time import perf_counter
from typing import Protocol
from urllib.parse import urlsplit

from browser_agent.browser_runtime import BrowserRuntime, BrowserRuntimeError
from browser_agent.browser_tools import ActionType, BrowserAction, BrowserToolLayer
from browser_agent.observation import ObservationLayer, PageObservation
from browser_agent.task_state import EvidenceSource, TaskRequest, TaskState, TaskStatus
from browser_agent.trace import TaskTrace, TraceListener, trace_url

_CONTROL_ID = re.compile(r"#[A-Za-z_][A-Za-z0-9_-]*")
_INTERACTIVE_ACTIONS = {ActionType.CLICK, ActionType.TYPE, ActionType.SELECT}
_TEST_INPUT_TYPES = {"text", "search", "email", "tel", "url", "number"}


@dataclass(frozen=True, slots=True)
class CompletionClaim:
    """A proposed answer with a literal excerpt from the browser."""

    answer: str
    evidence: str | tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ModelTurn:
    """One model decision and optional provider usage data."""

    decision: BrowserAction | CompletionClaim
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: float | None = None


class DecisionModel(Protocol):
    """Supply typed decisions to the agent runtime."""

    async def decide(self, state: TaskState) -> ModelTurn:
        """Choose one next browser action or propose completion."""
        ...


class ModelError(RuntimeError):
    """A decision request failed or produced an unusable response."""


CompletionVerifier = Callable[[CompletionClaim, TaskState], bool]
PageListener = Callable[[PageObservation, bytes | None], None]


def verify_visible_answer(claim: CompletionClaim, state: TaskState) -> bool:
    """Check that the answer appears in a claimed excerpt and an observed page."""
    answers = [_normalize(line) for line in claim.answer.splitlines() if line.strip()]
    excerpts = (claim.evidence,) if isinstance(claim.evidence, str) else claim.evidence
    evidence = [_normalize(excerpt) for excerpt in excerpts]
    observations = [
        _normalize(observation.visible_text)
        for observation in state.observation_history
    ]
    return (
        bool(answers and evidence)
        and all(
            excerpt and any(excerpt in page for page in observations)
            for excerpt in evidence
        )
        and all(any(answer in excerpt for excerpt in evidence) for answer in answers)
    )


@dataclass(frozen=True, slots=True)
class TaskResult:
    """The final state, execution trace, and wall-clock duration."""

    state: TaskState
    trace: TaskTrace
    duration_ms: float


class AgentRuntime:
    """Run bounded browser tasks using a trusted decision-model adapter."""

    def __init__(
        self,
        model: DecisionModel,
        *,
        runtime_factory: Callable[[], BrowserRuntime] = BrowserRuntime,
    ) -> None:
        self._model = model
        self._runtime_factory = runtime_factory

    async def run(
        self,
        request: TaskRequest,
        *,
        verify: CompletionVerifier = verify_visible_answer,
        on_event: TraceListener | None = None,
        on_page: PageListener | None = None,
    ) -> TaskResult:
        """Execute the task and record terminal status and failure details."""
        state = TaskState(
            request.goal,
            request.limits.max_steps,
            authorized_urls=(request.start_url, *request.additional_origins),
            test_interaction_allowed=request.trusted_test_site,
        )
        trace = TaskTrace(state.task_id, listener=on_event)
        started = perf_counter()
        state.task_status = TaskStatus.RUNNING
        trace.record("task_started", max_steps=state.max_steps)
        try:
            origins = _allowed_origins(request)
            if not request.goal.strip() or None in origins:
                _fail(state, "INVALID_ARGUMENT")
            else:
                async with asyncio.timeout(request.limits.max_task_time):
                    async with self._runtime_factory() as runtime:
                        await self._run_browser(
                            request, runtime, state, trace, verify, on_page
                        )
        except BrowserRuntimeError as exc:
            _fail(state, exc.code.value)
        except TimeoutError:
            _fail(state, "TASK_TIMEOUT", TaskStatus.TIMEOUT)
        except ModelError:
            _fail(state, "MODEL_ERROR")
        except asyncio.CancelledError:
            _fail(state, "TASK_UNRESOLVED", TaskStatus.STOPPED)
            raise
        except Exception as exc:
            trace.record("error", exception_type=type(exc).__name__)
            _fail(state, "UNKNOWN_ERROR")
        finally:
            duration_ms = (perf_counter() - started) * 1_000
            trace.record(
                "task_finished",
                status=state.task_status.value,
                error=state.failure_code,
                duration_ms=duration_ms,
            )
        return TaskResult(state, trace, duration_ms)

    async def _run_browser(
        self,
        request: TaskRequest,
        runtime: BrowserRuntime,
        state: TaskState,
        trace: TaskTrace,
        verify: CompletionVerifier,
        on_page: PageListener | None,
    ) -> None:
        tools = BrowserToolLayer(runtime)
        observations = ObservationLayer(runtime)
        action = BrowserAction(ActionType.NAVIGATE, request.start_url)
        origins = _allowed_origins(request)
        consecutive_errors = 0
        while True:
            if state.current_step:
                current_url = await runtime.get_current_url()
                if _origin(current_url) not in origins:
                    trace.record("origin_blocked", url=trace_url(current_url))
                    _fail(state, "UNSAFE_ACTION", TaskStatus.UNSAFE)
                    return
                if (
                    action.action_type in _INTERACTIVE_ACTIONS
                    and current_url != state.current_url
                ):
                    _fail(state, "PAGE_STATE_MISMATCH")
                    return
            if not _action_allowed(request, state, action):
                trace.record("action_blocked", action=action.action_type.value)
                _fail(state, "UNSAFE_ACTION", TaskStatus.UNSAFE)
                return
            result = await tools.execute(action)
            state.action_history.append((action, result))
            trace.action(action, result)
            consecutive_errors = 0 if result.success else consecutive_errors + 1
            if not result.success and (
                state.current_step == 1
                or consecutive_errors >= request.limits.max_consecutive_errors
            ):
                _fail(state, result.error_code or "TOOL_EXECUTION_ERROR")
                return

            current_url = await runtime.get_current_url()
            if _origin(current_url) not in origins:
                trace.record("origin_blocked", url=trace_url(current_url))
                _fail(state, "UNSAFE_ACTION", TaskStatus.UNSAFE)
                return
            observation = await observations.observe()
            if _origin(observation.url) not in origins:
                trace.record("origin_blocked", url=trace_url(observation.url))
                _fail(state, "UNSAFE_ACTION", TaskStatus.UNSAFE)
                return
            state.record_observation(observation)
            if on_page is not None:
                screenshot = None
                try:
                    screenshot = await runtime.screenshot()
                except BrowserRuntimeError:
                    trace.record("preview_unavailable")
                on_page(observation, screenshot)
            trace.record(
                "observation",
                url=trace_url(observation.url),
                text_length=len(observation.visible_text),
                control_count=len(observation.interactive_elements),
            )

            if _has_loop(state):
                _fail(state, "AGENT_LOOP")
                return
            model_started = perf_counter()
            try:
                turn = await self._model.decide(state)
            except Exception as exc:
                trace.record(
                    "model",
                    duration_ms=(perf_counter() - model_started) * 1_000,
                    error="MODEL_ERROR",
                )
                raise ModelError("decision request failed") from exc
            trace.record(
                "model",
                duration_ms=(perf_counter() - model_started) * 1_000,
                input_tokens=turn.input_tokens,
                output_tokens=turn.output_tokens,
                cost=turn.cost,
            )
            if isinstance(turn.decision, CompletionClaim):
                state.model_declared_completion = True
                if verify(turn.decision, state):
                    state.answer = turn.decision.answer
                    state.sources = _find_sources(turn.decision, state)
                    state.task_status = TaskStatus.COMPLETED
                else:
                    _fail(state, "PAGE_STATE_MISMATCH")
                return
            if state.current_step >= state.max_steps:
                _fail(state, "TASK_UNRESOLVED")
                return
            action = turn.decision


def _normalize(text: str) -> str:
    return " ".join(text.casefold().split())


def _find_sources(claim: CompletionClaim, state: TaskState) -> list[EvidenceSource]:
    excerpts = (claim.evidence,) if isinstance(claim.evidence, str) else claim.evidence
    sources = []
    for excerpt in excerpts:
        query = _normalize(excerpt)
        if not query:
            continue
        for page in reversed(state.observation_history):
            if query in _normalize(page.visible_text):
                source = EvidenceSource(page.url, page.title, excerpt.strip())
                if source not in sources:
                    sources.append(source)
                break
    return sources


def _fail(state: TaskState, code: str, status: TaskStatus = TaskStatus.FAILED) -> None:
    state.failure_code = code
    state.task_status = status
    state.answer = None
    state.sources.clear()


def _origin(url: str) -> tuple[str, str, int] | None:
    try:
        parts = urlsplit(url)
        if (
            parts.scheme in {"http", "https"}
            and parts.hostname
            and parts.username is None
            and parts.password is None
        ):
            default_port = 443 if parts.scheme == "https" else 80
            host = parts.hostname.encode("idna").decode("ascii")
            return (
                parts.scheme,
                host,
                parts.port if parts.port is not None else default_port,
            )
    except ValueError:
        pass
    return None


def _allowed_origins(request: TaskRequest) -> set[tuple[str, str, int] | None]:
    return {_origin(url) for url in (request.start_url, *request.additional_origins)}


def _action_allowed(
    request: TaskRequest, state: TaskState, action: BrowserAction
) -> bool:
    if action.action_type is ActionType.NAVIGATE:
        return bool(
            action.target and _origin(action.target) in _allowed_origins(request)
        )
    if action.action_type not in _INTERACTIVE_ACTIONS:
        return True

    if (
        not request.trusted_test_site
        or not action.target
        or not _CONTROL_ID.fullmatch(action.target)
        or not state.observation_history
    ):
        return False
    matches = [
        element
        for element in state.observation_history[-1].interactive_elements
        if element.dom_id == action.target[1:]
    ]
    if len(matches) != 1 or matches[0].disabled:
        return False
    element = matches[0]
    if action.action_type is ActionType.TYPE:
        return element.tag == "textarea" or element.input_type in _TEST_INPUT_TYPES
    if action.action_type is ActionType.SELECT:
        return element.tag == "select"
    return (
        not element.submits_form
        and element.input_type not in {"file", "password", "submit", "image"}
        and (element.href is None or _origin(element.href) in _allowed_origins(request))
    )


def _has_loop(state: TaskState) -> bool:
    recent_actions = [
        (action.action_type, action.target, action.arguments)
        for action, _ in state.action_history[-3:]
    ]
    if (
        len(recent_actions) == 3
        and recent_actions[0] == recent_actions[1] == recent_actions[2]
    ):
        return True
    visits = [
        observation.url
        for action, observation in zip(
            state.action_history, state.observation_history, strict=False
        )
        if action[1].page_changed
    ]
    if len(visits) >= 4:
        first, second, third, fourth = visits[-4:]
        if first == third and second == fourth and first != second:
            return True
    recent_pages = [
        (page.url, page.visible_text, page.interactive_elements)
        for page in state.observation_history[-7:]
    ]
    return (
        len(recent_pages) == 7
        and all(page == recent_pages[0] for page in recent_pages)
        and not any(
            result.success
            and action.action_type in {ActionType.SELECT, ActionType.TYPE}
            for action, result in state.action_history[-6:]
        )
    )
