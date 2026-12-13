"""M05 state and limits for a browser task."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from math import isfinite
from uuid import uuid4

from browser_agent.browser_tools import ActionResult, BrowserAction
from browser_agent.observation import PageObservation


class TaskStatus(StrEnum):
    """Lifecycle status of one agent run."""

    CREATED = "CREATED"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    STOPPED = "STOPPED"
    UNSAFE = "UNSAFE"


@dataclass(frozen=True, slots=True)
class TaskLimits:
    """Bound the number of steps, wall time, and consecutive failures."""

    max_steps: int = 30
    max_task_time: float = 300
    max_consecutive_errors: int = 5

    def __post_init__(self) -> None:
        if (
            type(self.max_steps) is not int
            or type(self.max_consecutive_errors) is not int
            or min(self.max_steps, self.max_consecutive_errors) < 1
            or not isfinite(self.max_task_time)
            or self.max_task_time <= 0
        ):
            raise ValueError("task limits must be positive and finite")


@dataclass(frozen=True, slots=True)
class TaskRequest:
    """The user's goal, entry page, and authorized navigation context."""

    goal: str
    start_url: str
    trusted_test_site: bool = False
    additional_origins: tuple[str, ...] = ()
    limits: TaskLimits = field(default_factory=TaskLimits)


@dataclass(frozen=True, slots=True)
class EvidenceSource:
    """A verified excerpt and the observed page that contained it."""

    url: str
    title: str
    excerpt: str


@dataclass(slots=True)
class TaskState:
    """Keep the browser history and result for one run."""

    user_goal: str
    max_steps: int
    authorized_urls: tuple[str, ...] = ()
    test_interaction_allowed: bool = False
    task_id: str = field(default_factory=lambda: uuid4().hex)
    current_url: str | None = None
    action_history: list[tuple[BrowserAction, ActionResult]] = field(
        default_factory=list
    )
    observation_history: list[PageObservation] = field(default_factory=list)
    task_status: TaskStatus = TaskStatus.CREATED
    start_time: datetime = field(default_factory=lambda: datetime.now(UTC))
    answer: str | None = None
    failure_code: str | None = None
    model_declared_completion: bool = False
    sources: list[EvidenceSource] = field(default_factory=list)

    @property
    def current_step(self) -> int:
        """Return the number of browser tool calls attempted."""
        return len(self.action_history)

    def record_observation(self, observation: PageObservation) -> None:
        """Append a fresh observation and track the current URL."""
        self.observation_history.append(observation)
        self.current_url = observation.url
