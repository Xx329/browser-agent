# ADR-001：浏览器自动化引擎选型

**文件：** `docs/adr/ADR-001-browser-engine.md`  
**项目：** Browser Agent  
**ADR 编号：** ADR-001  
**状态：** Accepted  
**版本：** v1.0  
**日期：** 2026-09-01  
**决策负责人：** Xuan  

---

# 1. Context

Browser Agent 的最底层能力是可靠控制真实浏览器。

Browser Runtime 必须支持：

- 启动和关闭浏览器；
- 创建隔离浏览器会话；
- 网页导航；
- 元素点击；
- 文本输入；
- Select 操作；
- Scroll；
- Back；
- Timeout；
- Screenshot；
- Browser crash detection；
- 异步执行；
- 后续支持多个并发 Agent Session。

Browser Runtime 是整个 Browser Agent 的基础。

如果该层不稳定，则后续 Observation、Agent Runtime、Planning、Evaluation、Failure Recovery 均无法可靠工作。

因此 Browser Engine 的选择必须优先考虑：

> Reliability、Async Support、Isolation、Error Handling、可测试性以及 Python AI 生态兼容性。

---

# 2. Candidates

本 ADR 比较三个主要方案：

1. Playwright
2. Selenium
3. Puppeteer

---

# 3. Decision Criteria

| 维度 | 权重 |
|---|---:|
| Browser Interaction Reliability | 25% |
| Async Support | 15% |
| Browser Session Isolation | 15% |
| Python Integration | 15% |
| Dynamic Web Support | 10% |
| Testing / Debugging | 10% |
| Ecosystem Maturity | 5% |
| Future Agent Scalability | 5% |

---

# 4. Option A — Playwright

Playwright 提供：

- Python API；
- Native Async API；
- Chromium / Firefox / WebKit；
- BrowserContext；
- Locator；
- Auto-waiting；
- Actionability checks；
- Screenshot；
- Network interception；
- Popup / tab handling；
- Browser event handling。

Playwright 官方提供同步和异步 Python API；对于 asyncio 项目，采用 async API 更符合本项目 async-first 架构。

BrowserContext 可以创建相互隔离的浏览器会话，非常适合未来一个 Agent Task 对应一个隔离 Session 的设计。

Playwright 在 click 等操作前会进行 actionability 检查并自动等待，能减少 Browser Agent 在动态页面上的 timing 问题。

---

# 5. Option B — Selenium

Selenium 是成熟的跨语言 Browser Automation Framework。

优点：

- 历史悠久；
- WebDriver 标准；
- 多语言支持；
- Browser 支持广泛；
- 企业自动化应用广泛。

缺点：

动态网页通常需要开发者更加显式地处理等待、Expected Condition 与 Page readiness。

对于 LLM 动态决定下一步行为的 Browser Agent，减少 timing 处理复杂度更有利。

---

# 6. Option C — Puppeteer

Puppeteer 是成熟的 Browser Automation Framework。

它支持 Chrome、Firefox、BrowserContext、Browser automation、DevTools Protocol 与 WebDriver BiDi。

但 Puppeteer 的核心生态主要围绕 Node.js / TypeScript。

本项目的 Agent Backend 计划采用 Python，未来核心能力预计包括 LLM、Agent、Evaluation、ML、Data Processing、Benchmark，这些主要位于 Python AI 生态。

如果底层 Browser Runtime 使用 Node.js，则 V1 阶段会引入没有必要的跨语言复杂度。

---

# 7. Comparison

| 能力 | Playwright | Selenium | Puppeteer |
|---|---:|---:|---:|
| Python | ★★★★★ | ★★★★★ | ★★ |
| Async Python | ★★★★★ | ★★★ | ★ |
| Auto-waiting | ★★★★★ | ★★★ | ★★★★ |
| Context Isolation | ★★★★★ | ★★★★ | ★★★★★ |
| Dynamic Web | ★★★★★ | ★★★★ | ★★★★★ |
| Agent Integration | ★★★★★ | ★★★★ | ★★★ |
| Node.js | ★★★ | ★★★ | ★★★★★ |
| Ecosystem Maturity | ★★★★★ | ★★★★★ | ★★★★★ |

---

# 8. Decision

Browser Agent V1 正式采用：

> **Playwright Python Async API**

浏览器引擎：

> **Chromium**

编程语言：

> **Python**

异步模型：

> **asyncio**

---

# 9. Explicit Technical Decisions

## D1 — Async API Only

项目只允许：

```python
playwright.async_api
```

不允许在核心 Runtime 中使用：

```python
playwright.sync_api
```

原因：未来 Browser Agent 需要处理 LLM 网络请求、Browser I/O、Tool Calls、多 Session、Trace 与 API 请求，整个 Backend 将采用 async-first Architecture。

---

# 10. D2 — Chromium Only in V1

虽然 Playwright支持多个 Browser Engine，但 V1 只支持 Chromium，以减少 Browser-specific bugs、Testing matrix、CI complexity 和 Debug complexity。

---

# 11. D3 — BrowserContext = Session Isolation Boundary

V1 设计：

```text
Browser Process
      │
      ├── BrowserContext A
      │       └── Task A
      ├── BrowserContext B
      │       └── Task B
      └── BrowserContext C
              └── Task C
```

M01 初始实现可以只管理：

```text
1 Browser
1 Context
1 Page
```

但设计不得阻止未来扩展到多 Context。

---

# 12. D4 — Prefer Locator + Auto-waiting

Browser Runtime 应优先使用 Playwright Locator API。

不得在正常代码中大量使用：

```python
time.sleep(...)
```

等待策略优先级：

```text
Locator auto-wait
↓
Expected page/event condition
↓
Explicit Playwright wait
↓
Fixed timeout（仅特殊情况）
```

---

# 13. D5 — Browser Engine Must Be Hidden Behind Runtime Interface

Agent 其他模块不得直接依赖：

```python
playwright.Page
playwright.Browser
playwright.BrowserContext
```

结构必须为：

```text
Agent
↓
Browser Tool Layer
↓
Browser Runtime Interface
↓
Playwright
↓
Chromium
```

---

# 14. D6 — No Playwright Objects Across Module Boundary

M01 之外的模块不得依赖 Playwright 原始对象。

禁止公开 Page、Browser、BrowserContext、Locator 作为跨模块 Public API。

Browser Runtime 对上层只暴露 typed input、typed output、normalized error。

---

# 15. Consequences

## Positive

获得：

- Async browser control；
- Auto-wait；
- Context isolation；
- Chromium control；
- 成熟 Python API；
- Screenshot；
- Event handling；
- Dynamic page support。

## Negative

项目将：

- 依赖 Playwright browser binaries；
- 增加 Docker image size；
- 需要 CI 安装 Chromium；
- 需要处理 Playwright version 与 browser binary compatibility；
- 初期绑定 Chromium。

这些是可接受的 trade-off。

---

# 16. Rejected Decisions

V1 不采用：

```text
Selenium
Puppeteer
Browser-use 直接作为底层 Runtime
SeleniumBase
自定义 Chrome DevTools Protocol Client
```

---

# 17. Dependency Policy

项目应：

- 使用 `pyproject.toml` 管理 dependency；
- 使用 lock file 固定可复现环境；
- Dependency upgrade 单独进行；
- Upgrade 后必须运行 Browser Runtime regression tests。

---

# 18. Revisit Conditions

出现以下情况时重新评估 ADR-001：

1. Chromium 无法覆盖重要目标网站；
2. Playwright 出现无法解决的生产稳定性问题；
3. Browser Runtime 需要 Remote Browser Infrastructure；
4. 出现明显更优的标准 Browser Control Protocol；
5. 项目必须支持 Safari/WebKit；
6. Agent 需要特殊 CDP-only 能力；
7. Browser Execution 独立成单独服务。

届时创建新的 ADR，不直接修改本 ADR 的历史决策。

---

# 19. Final Decision

Browser Agent V1 浏览器技术栈：

```text
Python
↓
asyncio
↓
Playwright Async API
↓
Browser Runtime Abstraction
↓
Chromium
```

该决策正式进入：

> ACCEPTED

状态。

---

**End of ADR-001-browser-engine.md**
