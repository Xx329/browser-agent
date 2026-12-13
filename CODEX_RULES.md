# Browser Agent — Codex 开发规范

**文件：** `CODEX_RULES.md`  
**版本：** v1.0  
**状态：** Active  
**适用对象：** Codex 及其他 AI Coding Agent  

---

# 1. 文件目的

本文件定义 AI Coding Agent 在 Browser Agent Repository 中工作时必须遵守的规则。

Codex 的角色是：

> **Implementation Engineer**

而不是 Product Manager、System Architect、Technical Decision Maker。

Codex 可以：

- 实现明确要求的代码；
- 编写测试；
- 修复 Bug；
- 重构指定范围代码；
- 完善对应文档。

Codex 不得自行重新定义：

- 产品需求；
- 系统架构；
- 模块边界；
- Public Interface；
- Security Policy；
- Evaluation Methodology。

---

# 2. Specification Hierarchy

当不同文件存在冲突时，优先级如下：

```text
1. MASTER_SPEC.md
2. Accepted ADR
3. Module Specification
4. Issue / 当前任务说明
5. Existing implementation
6. Codex 自身判断
```

如果现有代码与 `MASTER_SPEC.md` 冲突，不得默认保留现有代码，应报告冲突。

---

# 3. Required Reading Before Coding

在任何实现任务开始之前，必须按顺序阅读：

```text
1. MASTER_SPEC.md
2. CODEX_RULES.md
3. 与任务相关的 ADR
4. 当前 Module Specification
5. 当前 Issue / Task
6. 当前模块已有代码和测试
```

不得只阅读用户最后一句 Prompt 就开始写代码。

---

# 4. Task Scope Rule

每次任务必须存在明确 Scope。

例如当前任务属于 M01 时，允许修改：

```text
src/browser_agent/browser_runtime/
tests/browser_runtime/
对应配置文件
M01 必需的 dependency configuration
```

不得因为“以后可能需要”提前修改 agent/、planner/、memory/、eval/、frontend/、api/。

---

# 5. Do Not Implement Future Modules

开发 M01 时不得提前实现：

```text
Observation Layer
Browser Tool Layer
Agent Runtime
Planner
Memory
RAG
MCP
Multi-Agent
Web UI
```

即使这些功能很容易顺便加入，也禁止。

---

# 6. Architecture Change Rule

Codex 不得静默修改架构。

如果实现过程中发现 Specification 无法合理实现，必须报告：

```text
SPEC CONFLICT

Current requirement:
...

Observed problem:
...

Why current design may fail:
...

Possible alternatives:
A.
B.
C.

Recommended option:
...
```

不得自行选择并修改 Master Spec。

---

# 7. Public Interface Stability

Public Interface 一旦在 Module Specification 中确定，不得随意改变 function name、method name、parameter、return type、error semantics、exported class。

---

# 8. Dependency Rule

增加任何 Runtime Dependency 前必须回答：

```text
Why is this dependency necessary?
Can standard library solve it?
Is the dependency actively maintained?
What module requires it?
What is the future maintenance cost?
```

M01 当前允许的核心依赖：

```text
playwright
```

开发依赖允许：

```text
pytest
pytest-asyncio
ruff
mypy
```

除非当前 Spec 明确批准，否则不得加入：

```text
langchain
langgraph
browser-use
selenium
fastapi
pydantic
redis
sqlalchemy
openai
anthropic
```

---

# 9. Python Development Rules

项目采用：

```text
Python >= 3.11
async-first
type hints
pyproject.toml
```

核心 Runtime 不使用同步 Playwright API。

异步 I/O 使用 `async` / `await`。

禁止为了绕过 async 问题使用 `time.sleep(...)`。

---

# 10. Code Simplicity Rule

优先：

```text
Simple
Explicit
Readable
Testable
```

而不是：

```text
Abstract
Generic
Clever
Prematurely Extensible
```

没有实际需求时不得创建复杂工厂、插件框架、通用 DI Container、Meta programming 或复杂继承树。

---

# 11. Module Boundary Rule

模块不得绕过公开接口访问其他模块内部实现。

例如禁止 Agent Runtime 直接访问 Playwright Page。

---

# 12. Error Handling Rule

禁止：

```python
except Exception:
    pass
```

禁止 silent failure。

所有异常必须处理、转换、记录或明确向上抛出。

---

# 13. No Fake Success

任何函数不得在失败时返回看起来成功的结果。

尤其禁止：

- Catch Error 后返回 Success；
- Test 中跳过核心行为；
- Mock 掉真正需要验证的 Integration Path。

---

# 14. Testing Rule

任何新行为必须附带测试。

测试分为：

```text
Unit Test
Integration Test
Acceptance Test
```

---

# 15. Test Independence

测试必须：

- 可重复；
- 尽量 deterministic；
- 不依赖 Google 等外部生产网站；
- 不依赖随机公网状态；
- 不要求人工点击。

Browser Runtime Integration Test 优先使用本地测试网页。

---

# 16. Never Delete Tests to Pass

如果测试失败，必须修复实现。

不得：

- 删除测试；
- 注释测试；
- 修改 assertion 使错误行为通过；
- 添加无理由 skip；
- 降低 acceptance criteria。

---

# 17. Lint and Type Rules

Module 完成前至少运行：

```text
ruff check
mypy
pytest
```

---

# 18. Logging Rule

禁止在 Runtime Production Code 中大量使用 `print(...)`。

日志不得包含 Password、Cookie、Authorization Header、Secret、Token、用户敏感输入。

---

# 19. Secret Rule

禁止将 API key、Password、Cookie、Token、Credential 硬编码。

---

# 20. Browser Safety Rule

Codex 不得实现：

- CAPTCHA bypass；
- Anti-bot bypass；
- Credential theft；
- Password extraction；
- Payment automation；
- 安全机制规避。

---

# 21. No Hidden Global State

不得使用隐式 mutable global state 保存 Browser、Context、Page、Task、Session。

---

# 22. Resource Lifecycle Rule

任何打开的资源必须有明确关闭路径，包括 Browser、BrowserContext、Page、Temporary File、Async Task。

必须考虑 normal completion、exception、cancellation、partial startup failure。

---

# 23. Async Cancellation

长期异步操作必须允许 cancellation。

发生 `asyncio.CancelledError` 时不得错误吞掉 cancellation，必须执行必要 cleanup 后继续传播。

---

# 24. Timeout Rule

任何可能无限等待的外部操作必须有 Timeout。

Timeout 不得散落为大量 magic numbers，应通过 Config 集中管理。

---

# 25. Configuration Rule

可配置参数不得大量硬编码，例如 headless、default_timeout、navigation_timeout、viewport。

---

# 26. Documentation Rule

Public Class / Public Method 必须具备足够 docstring 说明 Purpose、Args、Returns、Raises。

Comment 应主要解释 Why，而不是 What。

---

# 27. No Large Unrequested Refactor

当前 Issue 只要求实现某一个功能时，不得顺便重构整个 Package、修改所有 naming、重写 test framework 或改项目目录。

---

# 28. File Scope Report

每次实现完成后必须报告：

```text
Files created:
Files modified:
Files deleted:
```

---

# 29. Test Report

每次完成任务必须报告实际运行的命令和结果。

不得说：

> Tests should pass.

必须实际执行。

---

# 30. Completion Report Format

Codex完成一个 Issue 时，最后输出必须采用：

```text
IMPLEMENTATION SUMMARY

Implemented:
- ...

Files changed:
- ...

Tests added:
- ...

Commands executed:
- ...

Results:
- ...

Known limitations:
- ...

Spec deviations:
- None

Follow-up:
- ...
```

---

# 31. Module Definition of Done

一个模块只有满足全部适用条件才能标记 DONE：

```text
Required API implemented
Acceptance Criteria satisfied
Unit tests pass
Integration tests pass
Lint passes
Type check passes
No known P0 bug
No known P1 bug
Documentation updated
No silent Spec deviation
```

---

# 32. Human Review Gate

状态流程：

```text
IMPLEMENTING
↓
CODEX COMPLETE
↓
HUMAN REVIEW
↓
ACCEPTED
↓
FROZEN
```

只有项目负责人确认后 Module 才可 FROZEN。

---

# 33. Frozen Module Rule

模块 Frozen 后，其他模块不得随意修改其内部逻辑。

如需改变，必须走 Change Request、更新 Spec、Regression Test、重新 Review。

---

# 34. Fundamental Principle

Codex必须始终遵守：

> **Implement the requested system, not the system you imagine might be useful later.**

如果当前任务只要求 M01，则目标是把 M01 做得正确、简单、可测试，而不是提前造完整 Browser Agent。

---

**End of CODEX_RULES.md**
