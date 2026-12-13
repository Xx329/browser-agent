"""Loopback server for the Chinese Browser Agent workbench."""

import asyncio
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from threading import Lock, Thread
from urllib.parse import urlsplit
from uuid import uuid4

from browser_agent.agent import AgentRuntime, CompletionClaim, ModelError, ModelTurn
from browser_agent.browser_runtime import BrowserRuntime, BrowserRuntimeConfig
from browser_agent.browser_tools import ActionType, BrowserAction
from browser_agent.model import OpenAICompatibleModel, model_from_environment
from browser_agent.observation import PageObservation
from browser_agent.task_state import (
    EvidenceSource,
    TaskLimits,
    TaskRequest,
    TaskState,
    TaskStatus,
)

_DEMO_PATH = "/demo/admissions"
_DEMO_DETAIL = f"{_DEMO_PATH}/graduate"
_DEMO_GOAL = "找出栖山设计学院 2027 年秋季研究生申请的截止时间，并给出招生简章原文。"
_DEMO_PREFIX = "申请截止时间："
_HISTORY_LIMIT = 12
_TASK_PATH = re.compile(r"/api/tasks/([a-f0-9]{32})(?:/(preview|stop))?")
_ASSETS: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/favicon.ico": ("favicon.png", "image/png"),
    "/assets/workbench.css": ("workbench.css", "text/css; charset=utf-8"),
    "/assets/workbench.js": ("workbench.js", "text/javascript; charset=utf-8"),
    "/assets/admissions.css": ("admissions.css", "text/css; charset=utf-8"),
    "/assets/campus.webp": ("campus.webp", "image/webp"),
    _DEMO_PATH: ("admissions.html", "text/html; charset=utf-8"),
    _DEMO_DETAIL: ("graduate.html", "text/html; charset=utf-8"),
}
_CONTENT_POLICY = (
    "default-src 'self'; frame-ancestors 'self'; "
    "base-uri 'none'; object-src 'none'; form-action 'self'"
)


@dataclass(slots=True)
class _Job:
    goal: str
    url: str
    mode: str
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    status: str = TaskStatus.CREATED
    steps: int = 0
    events: list[dict[str, object]] = field(default_factory=list)
    page_url: str | None = None
    page_title: str | None = None
    preview: bytes | None = None
    preview_version: int = 0
    answer: str | None = None
    sources: list[EvidenceSource] = field(default_factory=list)
    error: str | None = None
    duration_ms: float | None = None
    stop_requested: bool = False
    loop: asyncio.AbstractEventLoop | None = None
    task: asyncio.Task[None] | None = None

    def public(self, *, details: bool = True) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "goal": self.goal,
            "url": self.url,
            "mode": self.mode,
            "createdAt": self.created_at,
            "status": self.status,
            "steps": self.steps,
        }
        if details:
            result.update(
                events=list(self.events),
                pageUrl=self.page_url,
                pageTitle=self.page_title,
                previewVersion=self.preview_version,
                answer=self.answer,
                sources=[asdict(source) for source in self.sources],
                error=self.error,
                durationMs=self.duration_ms,
            )
        return result


class _DemoModel:
    """Follow the demo site's link and extract the literal deadline."""

    async def decide(self, state: TaskState) -> ModelTurn:
        await asyncio.sleep(0.55)
        page = state.observation_history[-1]
        for line in page.visible_text.splitlines():
            if line.startswith(_DEMO_PREFIX):
                return ModelTurn(
                    CompletionClaim(line.removeprefix(_DEMO_PREFIX).strip(), line)
                )
        for control in page.interactive_elements:
            if control.dom_id == "graduate-guide" and control.href:
                return ModelTurn(BrowserAction(ActionType.NAVIGATE, control.href))
        raise ModelError("demo page missing the application information")


class _Jobs:
    def __init__(self, model: OpenAICompatibleModel | None) -> None:
        self.model = model
        self.lock = Lock()
        self.jobs: dict[str, _Job] = {}
        self.worker: Thread | None = None
        self.active_id: str | None = None

    def start(self, mode: str, goal: str, url: str) -> dict[str, object]:
        with self.lock:
            if self.active_id is not None:
                raise RuntimeError("已有任务在运行，请先等待它结束或停止它。")
            if len(self.jobs) == _HISTORY_LIMIT:
                del self.jobs[next(iter(self.jobs))]
            job = _Job(goal, url, mode)
            self.jobs[job.id] = job
            self.active_id = job.id
            self.worker = Thread(target=self._run, args=(job,), daemon=True)
            self.worker.start()
            return job.public()

    def list(self) -> list[dict[str, object]]:
        with self.lock:
            return [job.public(details=False) for job in reversed(self.jobs.values())]

    def detail(self, task_id: str) -> dict[str, object] | None:
        with self.lock:
            job = self.jobs.get(task_id)
            return job.public() if job else None

    def preview(self, task_id: str) -> bytes | None:
        with self.lock:
            job = self.jobs.get(task_id)
            return job.preview if job else None

    def stop(self, task_id: str) -> dict[str, object] | None:
        with self.lock:
            job = self.jobs.get(task_id)
            if job and self.active_id == job.id and not job.stop_requested:
                if job.status in {TaskStatus.CREATED, TaskStatus.RUNNING}:
                    job.stop_requested = True
                    job.status = "STOPPING"
                    if job.loop is not None and job.task is not None:
                        job.loop.call_soon_threadsafe(job.task.cancel)
            return job.public() if job else None

    def shutdown(self) -> None:
        with self.lock:
            active_id = self.active_id
            worker = self.worker
        if active_id is not None:
            self.stop(active_id)
        if worker is not None:
            worker.join(timeout=5)

    def _run(self, job: _Job) -> None:
        try:
            asyncio.run(self._execute(job))
        except Exception:
            with self.lock:
                job.status = TaskStatus.FAILED
                job.error = "UNKNOWN_ERROR"
        finally:
            with self.lock:
                if self.active_id == job.id:
                    self.active_id = None

    async def _execute(self, job: _Job) -> None:
        with self.lock:
            if job.stop_requested:
                job.status = TaskStatus.STOPPED
                self.active_id = None
                return
            job.loop = asyncio.get_running_loop()
            job.task = asyncio.current_task()
            job.status = TaskStatus.RUNNING
        model = _DemoModel() if job.mode == "demo" else self.model
        assert model is not None
        runtime_config = BrowserRuntimeConfig(viewport_width=1120, viewport_height=700)
        runner = AgentRuntime(
            model, runtime_factory=lambda: BrowserRuntime(runtime_config)
        )
        request = TaskRequest(job.goal, job.url, limits=TaskLimits(max_task_time=120))

        def on_event(event: dict[str, object]) -> None:
            with self.lock:
                job.events.append(event)
                if event["event"] == "action":
                    job.steps += 1

        def on_page(page: PageObservation, screenshot: bytes | None) -> None:
            with self.lock:
                job.page_title = page.title
                job.page_url = page.url
                job.preview = screenshot
                job.preview_version += 1

        try:
            result = await runner.run(request, on_event=on_event, on_page=on_page)
            with self.lock:
                job.status = result.state.task_status
                job.answer = result.state.answer
                job.sources = result.state.sources
                job.error = result.state.failure_code
                job.duration_ms = result.duration_ms
        except asyncio.CancelledError:
            with self.lock:
                job.status = TaskStatus.STOPPED
        finally:
            with self.lock:
                job.loop = None
                job.task = None
                if self.active_id == job.id:
                    self.active_id = None


class _WorkbenchServer(ThreadingHTTPServer):
    def __init__(self, port: int, model: OpenAICompatibleModel | None) -> None:
        super().__init__(("127.0.0.1", port), _Handler)
        self.jobs = _Jobs(model)
        self.origin = f"http://127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    server: _WorkbenchServer

    def do_GET(self) -> None:
        if not self._check_host():
            return
        path = urlsplit(self.path).path
        if path in _ASSETS:
            name, content_type = _ASSETS[path]
            content = files("browser_agent").joinpath("web_assets", name).read_bytes()
            self._send(HTTPStatus.OK, content, content_type)
        elif path == "/api/config":
            self._json(
                HTTPStatus.OK,
                {
                    "modelConfigured": self.server.jobs.model is not None,
                    "demoGoal": _DEMO_GOAL,
                    "demoPath": _DEMO_PATH,
                },
            )
        elif path == "/api/tasks":
            self._json(HTTPStatus.OK, self.server.jobs.list())
        elif match := _TASK_PATH.fullmatch(path):
            task_id, operation = match.groups()
            if operation == "preview":
                screenshot = self.server.jobs.preview(task_id)
                if screenshot is not None:
                    self._send(HTTPStatus.OK, screenshot, "image/png")
                    return
            elif operation is None:
                task = self.server.jobs.detail(task_id)
                if task is not None:
                    self._json(HTTPStatus.OK, task)
                    return
            self._json(HTTPStatus.NOT_FOUND, {"error": "没有找到该任务或预览。"})
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "没有找到该页面。"})

    def do_POST(self) -> None:
        if not self._check_host():
            return
        origin = self.headers.get("Origin")
        if origin is not None and origin not in {
            self.server.origin,
            f"http://localhost:{self.server.server_port}",
        }:
            self._json(HTTPStatus.FORBIDDEN, {"error": "请从本地工作台发起请求。"})
            return
        path = urlsplit(self.path).path
        if path == "/api/tasks":
            self._start_task()
        elif (match := _TASK_PATH.fullmatch(path)) and match[2] == "stop":
            task = self.server.jobs.stop(match[1])
            self._json(
                HTTPStatus.OK if task else HTTPStatus.NOT_FOUND,
                task or {"error": "没有找到该任务。"},
            )
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "没有找到该接口。"})

    def _check_host(self) -> bool:
        port = self.server.server_port
        if self.headers.get("Host") in {f"127.0.0.1:{port}", f"localhost:{port}"}:
            return True
        self._json(HTTPStatus.FORBIDDEN, {"error": "请使用本机地址访问工作台。"})
        return False

    def _start_task(self) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if (
                self.headers.get_content_type() != "application/json"
                or not 0 < length <= 16384
            ):
                raise ValueError
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError
        except (ValueError, OSError):
            self._json(HTTPStatus.BAD_REQUEST, {"error": "无法读取这条任务。"})
            return
        mode = data.get("mode")
        if mode == "demo":
            goal, url = _DEMO_GOAL, self.server.origin + _DEMO_PATH
        elif mode == "live":
            if self.server.jobs.model is None:
                self._json(
                    HTTPStatus.BAD_REQUEST, {"error": "请先配置模型并重启工作台。"}
                )
                return
            raw_goal, raw_url = data.get("goal"), data.get("url")
            if not _valid_task_input(raw_goal, raw_url):
                self._json(
                    HTTPStatus.BAD_REQUEST, {"error": "请填写任务目标和有效的网址。"}
                )
                return
            assert isinstance(raw_goal, str) and isinstance(raw_url, str)
            goal, url = raw_goal.strip(), raw_url.strip()
        else:
            self._json(HTTPStatus.BAD_REQUEST, {"error": "请选择任务模式。"})
            return
        try:
            task = self.server.jobs.start(mode, goal, url)
        except RuntimeError as exc:
            self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
            return
        self._json(HTTPStatus.ACCEPTED, task)

    def _json(self, status: HTTPStatus, value: object) -> None:
        data = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._send(status, data, "application/json; charset=utf-8")

    def _send(self, status: HTTPStatus, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", _CONTENT_POLICY)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, format: str, *args: object) -> None:
        pass


def _valid_task_input(goal: object, url: object) -> bool:
    if not isinstance(goal, str) or not 1 <= len(goal.strip()) <= 1200:
        return False
    if not isinstance(url, str) or not 1 <= len(url.strip()) <= 2048:
        return False
    try:
        parts = urlsplit(url.strip())
        _ = parts.port
        return (
            parts.scheme in {"http", "https"}
            and bool(parts.hostname)
            and parts.username is None
            and parts.password is None
        )
    except ValueError:
        return False


def serve(port: int = 8765) -> None:
    """Serve the workbench on the local host until interrupted."""
    try:
        model = model_from_environment()
    except ValueError:
        model = None
    with _WorkbenchServer(port, model) as server:
        print(f"浏览器智能体工作台已启动。打开 {server.origin}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.jobs.shutdown()
