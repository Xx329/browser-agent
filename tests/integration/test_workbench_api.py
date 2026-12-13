import json
from collections.abc import Iterator
from threading import Thread
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from browser_agent.workbench import _WorkbenchServer

_DEADLINE = "2027 年 3 月 31 日 17:00（北京时间）"


@pytest.fixture
def workbench_origin() -> Iterator[str]:
    with _WorkbenchServer(0, None) as server:
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        thread.start()
        try:
            yield server.origin
        finally:
            server.jobs.shutdown()
            server.shutdown()
            thread.join(timeout=2)


def _request_json(
    url: str, *, post: dict[str, str] | None = None, origin: str | None = None
) -> dict[str, object] | list[dict[str, object]]:
    headers = {"Content-Type": "application/json"}
    if origin is not None:
        headers["Origin"] = origin
    data = json.dumps(post).encode("utf-8") if post is not None else None
    with urlopen(Request(url, data=data, headers=headers), timeout=3) as response:
        return json.load(response)


def _wait_until_done(url: str) -> dict[str, object]:
    deadline = monotonic() + 15
    while monotonic() < deadline:
        task = _request_json(url)
        assert isinstance(task, dict)
        if task["status"] not in {"CREATED", "RUNNING", "STOPPING"}:
            return task
        sleep(0.06)
    pytest.fail("workbench task did not finish")


def test_demo_uses_real_browser_and_exposes_verified_result(
    workbench_origin: str,
) -> None:
    with urlopen(workbench_origin, timeout=3) as response:
        html = response.read().decode("utf-8")
    assert 'lang="zh-CN"' in html
    assert "运行示例" in html

    tasks_url = workbench_origin + "/api/tasks"
    created = _request_json(tasks_url, post={"mode": "demo"}, origin=workbench_origin)
    assert isinstance(created, dict)
    task_url = f"{tasks_url}/{created['id']}"
    task = _wait_until_done(task_url)

    assert task["status"] == "COMPLETED"
    assert task["steps"] == 2
    assert task["previewVersion"] == 2
    assert task["answer"] == _DEADLINE
    sources = task["sources"]
    assert isinstance(sources, list) and len(sources) == 1
    assert sources[0]["url"] == workbench_origin + "/demo/admissions/graduate"
    assert sources[0]["excerpt"] == "申请截止时间：" + _DEADLINE
    with urlopen(task_url + "/preview", timeout=3) as response:
        assert response.headers.get_content_type() == "image/png"
        assert response.read(8) == b"\x89PNG\r\n\x1a\n"

    history = _request_json(tasks_url)
    assert isinstance(history, list) and history[0]["id"] == created["id"]


def test_running_task_can_be_stopped_and_blocks_other_submissions(
    workbench_origin: str,
) -> None:
    tasks_url = workbench_origin + "/api/tasks"
    with pytest.raises(HTTPError) as cross_origin:
        _request_json(tasks_url, post={"mode": "demo"}, origin="https://example.test")
    assert cross_origin.value.code == 403
    cross_origin.value.close()

    created = _request_json(tasks_url, post={"mode": "demo"})
    assert isinstance(created, dict)
    with pytest.raises(HTTPError) as already_running:
        _request_json(tasks_url, post={"mode": "demo"})
    assert already_running.value.code == 409
    already_running.value.close()

    task_url = f"{tasks_url}/{created['id']}"
    _request_json(task_url + "/stop", post={})
    result = _wait_until_done(task_url)
    assert result["status"] == "STOPPED"
    assert result["answer"] is None
