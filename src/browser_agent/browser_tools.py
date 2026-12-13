"""M03 structured browser actions and tool results."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from time import perf_counter
from uuid import uuid4

from browser_agent.browser_runtime import BrowserRuntime, BrowserRuntimeError


class ActionType(StrEnum):
    """Supported browser operations."""

    NAVIGATE = "NAVIGATE"
    CLICK = "CLICK"
    TYPE = "TYPE"
    SELECT = "SELECT"
    SCROLL = "SCROLL"
    BACK = "BACK"
    WAIT = "WAIT"


@dataclass(frozen=True, slots=True)
class BrowserAction:
    """Describe a browser tool request."""

    action_type: ActionType
    target: str | None = None
    arguments: dict[str, str | int] = field(default_factory=dict)
    action_id: str = field(default_factory=lambda: uuid4().hex)
    timestamp: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True, slots=True)
class ActionResult:
    """Report the outcome of one browser tool call."""

    action_id: str
    success: bool
    duration_ms: float
    error_code: str | None
    error_message: str | None
    page_changed: bool
    timestamp: datetime


class BrowserToolLayer:
    """Validate and dispatch typed actions to one browser runtime."""

    def __init__(self, runtime: BrowserRuntime) -> None:
        self.runtime = runtime

    async def execute(self, action: BrowserAction) -> ActionResult:
        """Execute one action and report any normalized validation or runtime error."""
        started = perf_counter()
        code = message = None
        page_changed = False
        try:
            before = await self.runtime.get_current_url()
            await self._dispatch(action)
            page_changed = before != await self.runtime.get_current_url()
        except BrowserRuntimeError as exc:
            code, message = exc.code.value, exc.message
        except ValueError as exc:
            code, message = "INVALID_ARGUMENT", str(exc)
        return ActionResult(
            action.action_id,
            code is None,
            (perf_counter() - started) * 1_000,
            code,
            message,
            page_changed,
            datetime.now(UTC),
        )

    async def _dispatch(self, action: BrowserAction) -> None:
        arguments = action.arguments
        match action.action_type:
            case ActionType.NAVIGATE:
                await self.runtime.navigate(_target(action))
            case ActionType.CLICK:
                await self.runtime.click(_target(action))
            case ActionType.TYPE:
                await self.runtime.fill(
                    _target(action, "text"), _string(arguments, "text")
                )
            case ActionType.SELECT:
                await self.runtime.select_option(
                    _target(action, "value"), _string(arguments, "value")
                )
            case ActionType.SCROLL:
                await self.runtime.scroll(_integer(action, "delta_y"))
            case ActionType.BACK:
                if arguments or action.target is not None:
                    raise ValueError("BACK does not accept a target or arguments")
                await self.runtime.go_back()
            case ActionType.WAIT:
                await self.runtime.wait(_integer(action, "milliseconds"))
            case _:
                raise ValueError("unknown browser action")


def _target(action: BrowserAction, *keys: str) -> str:
    if not isinstance(action.target, str) or not action.target.strip():
        raise ValueError("action requires a non-empty target")
    if action.arguments.keys() != set(keys):
        raise ValueError("unexpected or missing action arguments")
    return action.target


def _string(arguments: dict[str, str | int], name: str) -> str:
    value = arguments[name]
    if not isinstance(value, str):
        raise ValueError(f"{name} must be text")
    return value


def _integer(action: BrowserAction, name: str) -> int:
    if action.target is not None or action.arguments.keys() != {name}:
        raise ValueError(f"action requires only the {name} argument")
    value = action.arguments[name]
    if type(value) is not int:
        raise ValueError(f"{name} must be an integer")
    return value
