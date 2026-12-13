# M01 — Browser Runtime Specification

**文件：** `docs/modules/M01-browser-runtime.md`  
**项目：** Browser Agent  
**模块：** M01 Browser Runtime  
**版本：** v1.0  
**状态：** Ready for Implementation  
**依赖 ADR：** ADR-001  
**负责人：** Xuan  

---

# 1. Module Purpose

M01 Browser Runtime 是 Browser Agent 的最底层浏览器执行模块。

它的唯一核心职责是：

> **稳定、可预测地控制 Chromium，并把底层 Playwright 异常转换成统一 Browser Runtime 行为。**

M01 不理解：

- 用户目标；
- Agent reasoning；
- Task planning；
- Completion；
- Evaluation。

它只是：

> Browser Execution Engine。

---

# 2. Module Position

```text
未来 Agent Runtime
        ↓
未来 Browser Tool Layer
        ↓
┌────────────────────────┐
│ M01 Browser Runtime    │
└────────────────────────┘
        ↓
Playwright Async API
        ↓
Chromium
```

M01 是 Playwright 与项目其他模块之间唯一允许的直接连接层。

---

# 3. Technology

M01 必须采用：

```text
Python >= 3.11
asyncio
Playwright Python Async API
Chromium
```

禁止使用：

```text
Selenium
Puppeteer
playwright.sync_api
browser-use
```

---

# 4. M01 Goals

完成 M01 后，系统必须能够：

1. 启动 Chromium；
2. 创建 BrowserContext；
3. 创建 Page；
4. 打开指定网页；
5. 点击元素；
6. 填写输入框；
7. 操作 select；
8. Scroll；
9. Back；
10. 执行显式 Wait；
11. 获取当前 URL；
12. 获取页面 Title；
13. 截图；
14. 正确处理 Timeout；
15. 正确处理元素操作失败；
16. 检测 Browser disconnect；
17. 正确 Cleanup；
18. 在 Browser failure 后显式 Restart。

---

# 5. Explicit Non-Goals

M01 不实现：

```text
LLM
Agent
Planning
Task State
Observation extraction
DOM summarization
Accessibility tree processing
Element ranking
Element ID generation
RAG
Memory
MCP
Evaluation framework
Web UI
FastAPI
Database
Multi-user session manager
```

M01 不得调用任何 LLM API。

---

# 6. Allowed Repository Scope

M01 允许新增或修改：

```text
pyproject.toml

src/
└── browser_agent/
    └── browser_runtime/
        ├── __init__.py
        ├── config.py
        ├── errors.py
        ├── runtime.py
        └── types.py

tests/
├── unit/
│   └── browser_runtime/
├── integration/
│   └── browser_runtime/
└── fixtures/
    └── browser_runtime/
```

如果 Repository 现有结构略有不同，可以保持现有 src-layout，但不得擅自重构整个 Repository。

---

# 7. Dependencies

Runtime Dependency：

```text
playwright
```

Development Dependencies：

```text
pytest
pytest-asyncio
ruff
mypy
```

使用 `pyproject.toml` 管理。

不得为 M01 引入：

```text
FastAPI
Pydantic
LangChain
LangGraph
OpenAI SDK
Anthropic SDK
Redis
SQLAlchemy
Browser-use
```

---

# 8. BrowserRuntimeConfig

必须提供：

```python
BrowserRuntimeConfig
```

推荐使用：

```python
@dataclass(frozen=True)
```

至少包含：

```text
headless: bool
default_timeout_ms: int
navigation_timeout_ms: int
viewport_width: int
viewport_height: int
startup_timeout_ms: int
```

建议默认值：

```text
headless = True
default_timeout_ms = 10_000
navigation_timeout_ms = 30_000
viewport_width = 1440
viewport_height = 900
startup_timeout_ms = 30_000
```

所有值必须校验：

```text
timeout > 0
viewport > 0
```

无效参数必须产生明确错误。

---

# 9. Browser Runtime Lifecycle

Runtime 状态：

```text
STOPPED
STARTING
READY
BROKEN
CLOSING
```

正常生命周期：

```text
STOPPED
↓
STARTING
↓
READY
↓
CLOSING
↓
STOPPED
```

异常断开：

```text
READY
↓
Browser disconnect
↓
BROKEN
```

重新启动：

```text
BROKEN
↓
restart()
↓
READY
```

---

# 10. Lifecycle Requirements

## 10.1 start()

首次调用：

```text
STOPPED
↓
启动 Playwright
↓
启动 Chromium
↓
创建 BrowserContext
↓
创建 Page
↓
READY
```

## 10.2 Repeated start()

当 Runtime 已经 READY，再次调用 `await runtime.start()` 不得创建第二 Browser、第二 Context 或泄漏资源。

操作必须是 idempotent。

---

# 11. close()

`close()` 必须按合理顺序释放：

```text
Page
↓
BrowserContext
↓
Browser
↓
Playwright
```

发生部分资源已经关闭时不得 Crash。

连续两次 `close()` 必须安全，最终状态 STOPPED。

生命周期操作和浏览器动作串行执行。等待操作锁时取消关闭或重启，运行时保留
原有状态。开始清理后，运行时在处理完清理结果后传播取消。每项资源关闭受
运行时默认超时限制。关闭失败时保留尚未确认释放的资源，供调用方再次清理。

---

# 12. Async Context Manager

BrowserRuntime 必须支持：

```python
async with BrowserRuntime(config) as runtime:
    ...
```

进入调用 `start()`，退出调用 `close()`。

即使 block 中产生异常，也必须 cleanup。

---

# 13. Public API

M01 Public API 固定如下。未经批准不得自行更名。

## 13.1 Lifecycle

```python
async def start(self) -> None
async def close(self) -> None
async def restart(self) -> None
```

## 13.2 Health

```python
@property
def is_ready(self) -> bool
```

## 13.3 Navigation

```python
async def navigate(self, url: str) -> NavigationResult
```

## 13.4 Click

```python
async def click(self, selector: str) -> None
```

## 13.5 Fill

```python
async def fill(self, selector: str, text: str) -> None
```

不得通过逐字符 keyboard typing 作为默认实现。

## 13.6 Select

```python
async def select_option(self, selector: str, value: str) -> None
```

## 13.7 Scroll

```python
async def scroll(self, delta_y: int) -> None
```

## 13.8 Back

```python
async def go_back(self) -> NavigationResult | None
```

如果无历史页面允许返回 None，不得伪造导航成功。

---

# 14. Explicit Wait

```python
async def wait(self, milliseconds: int) -> None
```

限制：

```text
0 < milliseconds <= 10_000
```

该 API 只用于用户或上层明确要求等待。

不得在 Runtime 内部把它大量用于网页同步。

---

# 15. Diagnostic Accessors

M01 可提供：

```python
async def get_current_url(self) -> str
async def get_title(self) -> str
```

这些接口只用于 Runtime verification、Debug、后续 Observation Layer 底层能力。

M01 不得因此开始实现 Observation Layer。

---

# 16. Screenshot

必须提供：

```python
async def screenshot(self) -> bytes
```

返回 PNG bytes。

M01 本身不决定截图存哪里、是否长期保存、是否进入 Observation、是否发给模型。

---

# 17. NavigationResult

在 `types.py` 定义：

```python
@dataclass(frozen=True)
class NavigationResult:
    requested_url: str
    final_url: str
    status_code: int | None
```

如果没有 HTTP Response，`status_code` 可以为 None，不得伪造 200。

---

# 18. Selector Contract

M01 `selector` 是底层 Browser Runtime selector。

V1 允许 Playwright-compatible selector。

但 Agent 未来不得直接生成这些 selector。

未来关系：

```text
Agent semantic target
↓
Observation / Tool Layer
↓
Runtime selector
```

---

# 19. URL Validation

`navigate()` 必须验证 URL。

V1 外部导航只允许：

```text
http://
https://
```

内部 Browser 初始化可使用 `about:blank`。

禁止用户导航目标：

```text
file://
javascript:
data:
```

无效 URL 必须产生 `INVALID_ARGUMENT` 对应 Runtime Error。

---

# 20. Browser Context

启动时必须：

```text
Browser
↓
New BrowserContext
↓
New Page
```

不得直接长期使用 default context。

Context 创建时 V1 建议：

```text
accept_downloads = False
```

Viewport 使用 Config。

---

# 21. Resource Ownership

一个 BrowserRuntime instance 拥有：

```text
1 Playwright instance
1 Browser
1 BrowserContext
1 active Page
```

M01 不处理多 Page / 多 Tab workflow。

---

# 22. Concurrency Contract

一个 BrowserRuntime Instance 不允许多个 Browser Action 同时执行。

推荐使用 internal `asyncio.Lock` 串行化 Browser Action。

未来并发通过 Multiple BrowserRuntime Instances 实现。

---

# 23. Runtime Error Model

`errors.py` 必须定义：

```python
BrowserRuntimeError
```

作为 Runtime 已知错误的 Base Class。

至少提供结构化字段：

```text
code
operation
message
recoverable
```

允许保留 `cause` 供 Debug。

---

# 24. Standard Error Codes

至少支持：

```text
BROWSER_START_FAILED
BROWSER_CRASH
NAVIGATION_TIMEOUT
NAVIGATION_FAILED
ELEMENT_NOT_FOUND
ELEMENT_NOT_INTERACTABLE
INVALID_ARGUMENT
TOOL_EXECUTION_ERROR
```

与 `MASTER_SPEC Failure Model` 对齐。

---

# 25. Runtime Not Ready

如果调用 navigate/click/fill 而 Runtime 尚未 READY，必须产生明确 Runtime Error。

不得产生 `NoneType has no attribute ...` 这类实现泄漏错误。

如实现人员认为需要新增 Error Code，必须提出 Spec Change。

---

# 26. Playwright Error Normalization

Playwright 原始异常不得直接作为主要 Public Error Contract 泄漏到上层。

例如 Playwright TimeoutError 需要按 operation 转换为对应标准错误。

---

# 27. Element Timeout Classification

Locator action timeout 后：

如果目标完全不存在：

```text
ELEMENT_NOT_FOUND
```

如果目标存在但 invisible、disabled、covered、unstable，则：

```text
ELEMENT_NOT_INTERACTABLE
```

---

# 28. Unexpected Errors

Unexpected exception 必须 Log、保留 cause，并转换或向上抛出。

禁止：

```python
except Exception:
    return
```

---

# 29. Browser Disconnect

Runtime 必须监听或检测 Browser disconnected。

发生 Browser process crash、Browser manually terminated 或 Browser disconnected 后：

```text
state = BROKEN
is_ready = False
```

后续 Browser operation 应返回 `BROWSER_CRASH`。

---

# 30. Restart

`restart()` 必须：

```text
cleanup existing partial resources
↓
start new browser
↓
create new context
↓
create new page
↓
READY
```

Restart 不恢复原网页、Cookie、页面状态、表单状态。

---

# 31. Logging

M01 使用 Python standard logging。

至少记录：

```text
browser start
browser ready
navigation
browser disconnect
runtime error
browser restart
browser close
```

日志不得输出 Cookie、Password、Authorization header 或完整敏感表单数据。

---

# 32. No `time.sleep`

Production M01 禁止：

```python
time.sleep(...)
```

如果需要显式等待，使用 `await runtime.wait(...)` 或相应 Playwright async wait API。

---

# 33. Unit Tests

至少覆盖：

### Config

```text
valid config
invalid timeout
invalid viewport
```

### Lifecycle state

```text
initial STOPPED
repeated close
invalid operation before start
```

### URL Validation

```text
https accepted
http accepted
file rejected
javascript rejected
malformed URL rejected
```

### Error object

检查：

```text
code
operation
recoverable
```

---

# 34. Integration Test Environment

Integration Tests 不依赖公网网站。

必须建立本地 deterministic test page。

目录：

```text
tests/fixtures/browser_runtime/
```

至少包含：

```text
index.html
page2.html
```

可以通过 Python standard library 启动 localhost HTTP server。

不得因为测试方便引入完整 Web Framework。

---

# 35. Test Fixture Page

`index.html` 至少拥有：

```html
<button id="test-button">...</button>
<input id="test-input">
<select id="test-select">...</select>
<div id="click-result">...</div>
<a id="page2-link">...</a>
```

同时提供：

- 足够高度用于 scroll；
- JavaScript 点击后修改文本；
- 简单延迟出现元素；
- 页面 title。

---

# 36. Required Integration Tests

## IT-01 Start Browser

`start` 后 `is_ready == True`。

## IT-02 Navigate

导航 localhost test page，并验证 requested_url、final_url、status_code、current URL。

## IT-03 Title

验证 `get_title()` 返回预期值。

## IT-04 Click

点击 `#test-button`，网页状态发生预期改变。

## IT-05 Fill

调用：

```python
fill("#test-input", "Browser Agent")
```

验证 input value。

测试层允许使用测试专用手段验证，但不得向 Production Public API 暴露 Page。

## IT-06 Select

调用 `select_option` 并验证选项变化。

## IT-07 Scroll

调用 `scroll` 并验证网页发生垂直滚动。

## IT-08 Back Navigation

Page A → Page B → go_back() → Page A。

## IT-09 Missing Element

点击不存在 Selector，必须得到 `BrowserRuntimeError`，Code 为 `ELEMENT_NOT_FOUND`。

## IT-10 Explicit Wait Validation

验证 0、负数、>10,000 ms 被拒绝，合法短等待正常工作。

## IT-11 Screenshot

验证返回 bytes、长度 > 0、PNG signature valid。

## IT-12 Repeated Start

连续两次 `start()`，验证无重复 Browser 与资源泄漏。

## IT-13 Repeated Close

连续两次 `close()` 必须成功。

## IT-14 Context Manager Cleanup

block 中抛异常后，资源必须 cleanup，原异常不得被吞掉。

## IT-15 Browser Disconnect

测试代码可强制关闭底层 Browser，验证状态变为 BROKEN、is_ready=False，后续操作返回 BROWSER_CRASH。

## IT-16 Restart

forced disconnect 后 `restart()`，验证重新 READY 并可导航。

---

# 48. Acceptance Criteria

M01 只有全部满足以下条件才能进入 CODEX COMPLETE。

## Functionality

- [ ] Chromium 可以启动
- [ ] BrowserContext 创建成功
- [ ] Page 创建成功
- [ ] Navigate 正常
- [ ] Click 正常
- [ ] Fill 正常
- [ ] Select 正常
- [ ] Scroll 正常
- [ ] Back 正常
- [ ] Wait 正常
- [ ] URL accessor 正常
- [ ] Title accessor 正常
- [ ] Screenshot 正常
- [ ] Browser disconnect 可检测
- [ ] Restart 正常
- [ ] Cleanup 正常

## Reliability

- [ ] start idempotent
- [ ] close idempotent
- [ ] Async context manager 正常
- [ ] Timeout 不导致整个 Python process crash
- [ ] Element error 被标准化
- [ ] Browser crash 被标准化
- [ ] 没有已知 resource leak

## Architecture

- [ ] 只有 M01 直接 import Playwright
- [ ] 没有 LLM dependency
- [ ] 没有 Agent code
- [ ] 没有 Observation Layer
- [ ] 没有 FastAPI
- [ ] 没有未来模块代码

## Code Quality

- [ ] Public API 有 type hints
- [ ] Public API 有合理 docstring
- [ ] 无 silent exception
- [ ] 无 `time.sleep`
- [ ] 无 hard-coded secret
- [ ] 无不必要 dependency

## Tests

- [ ] Unit tests 全部通过
- [ ] Integration tests 全部通过
- [ ] `ruff check` 通过
- [ ] `mypy` 通过
- [ ] 无核心测试被 skip

---

# 49. M01 Definition of Done

M01 完成标准：

```text
Implementation complete
+
Tests complete
+
Acceptance Criteria complete
+
Codex completion report
+
Human review
+
Manual smoke test
```

项目负责人必须至少亲自执行一次：

```text
Start Browser
↓
Open Test Page
↓
Click
↓
Fill
↓
Navigate
↓
Close
```

确认实际行为。

---

# 50. Forbidden “Done” Conditions

出现以下任何情况，M01 不得标记 Done：

```text
"Most tests pass"
"Works on my machine"
"Integration tests were not run"
"Playwright browser was not installed"
"Timeout test skipped"
"Crash handling TODO"
"Type checking not configured"
"Future Agent code already included"
```

---

# 51. Expected Codex Completion Report

完成后 Codex必须输出：

```text
IMPLEMENTATION SUMMARY

Module:
M01 Browser Runtime

Implemented:
- ...

Files created:
- ...

Files modified:
- ...

Tests added:
- ...

Commands executed:
- ...

Test results:
- ...

Lint:
- ...

Type check:
- ...

Known limitations:
- ...

Spec deviations:
- None / details

Follow-up:
- ...
```

---

# 52. Freeze Gate

Codex完成 M01 后不得自动开始 M02。

必须停止。

项目状态：

```text
M01 CODEX COMPLETE
```

等待 Human Review。

只有明确收到：

```text
M01 ACCEPTED
```

后，M01 才变成 FROZEN，然后才允许开始 M02 Observation Layer。

---

# 53. Initial Codex Task

第一次启动 Codex 时，应给出的任务是：

```text
Read these files completely before making any changes:

1. docs/MASTER_SPEC.md
2. CODEX_RULES.md
3. docs/adr/ADR-001-browser-engine.md
4. docs/modules/M01-browser-runtime.md

Implement M01 Browser Runtime exactly according to the specifications.

Do not implement M02 or any future module.

Before declaring completion:
- run all required unit tests
- run all integration tests
- run ruff
- run mypy
- provide the required implementation completion report

If any specification is inconsistent or cannot be implemented cleanly, report the conflict instead of silently changing the architecture.
```

---

# 54. M01 Final Goal

M01 不追求智能。

它只追求：

> **稳定。**

M01 成功的标志不是 Agent 能浏览网页，而是：

> **我们拥有一个完全独立于 Agent Intelligence、可靠、异步、可测试、错误可控的 Browser Execution Layer。**

只有这个底层稳定后，才开始让 Browser Agent 看网页，然后才开始让它思考。

---

**End of M01-browser-runtime.md v1.0**
