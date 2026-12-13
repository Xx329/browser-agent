# Browser Agent 总体设计规范  
## MASTER_SPEC.md

**项目名称：** Browser Agent  
**文档类型：** Master Specification / 总体设计规范  
**版本：** v0.1  
**状态：** Draft  
**最后更新：** 2026-09-01  
**项目负责人：** Xuan  

---

# 0. 文档定位

本文件是 Browser Agent 项目的最高层级设计规范，也是项目当前设计的 **Single Source of Truth（唯一事实来源）**。

本文件用于定义：

- 项目要解决的问题；
- 产品目标；
- 功能边界；
- 核心设计原则；
- 系统总体架构；
- 核心模块边界；
- 模块间数据契约；
- Agent 执行模型；
- Failure Model；
- Evaluation Strategy；
- Security Model；
- 项目成功标准。

任何代码实现、模块设计或后续功能都不得与本文件冲突。

如果现有代码与本文件发生冲突：

> 默认认为代码需要修改，而不是自动修改本规范。

如果后续发现本规范设计存在问题，应通过明确的设计决策流程修改本文件，并更新版本号。

---

# 1. 项目愿景 Project Vision

Browser Agent 是一个能够根据自然语言任务，自主观察网页、理解当前页面状态、选择浏览器操作、执行操作、判断任务进展，并持续工作直到任务完成或安全终止的智能 Web Agent 系统。

系统的目标不是开发一个通用聊天机器人，而是研究并实现一个：

> **可靠、可测试、可观察、可评估、可安全执行真实网页任务的 Browser Agent。**

Browser Agent 应能够完成多步骤网页任务，例如：

- 搜索并提取信息；
- 在多个网页之间导航；
- 比较来自多个网站的信息；
- 填写网页表单；
- 操作交互式网页；
- 根据任务状态决定下一步操作；
- 在执行失败后尝试恢复；
- 判断任务是否真正完成。

本项目尤其关注以下工程问题：

- Browser Agent 如何稳定理解网页；
- 如何可靠定位并操作元素；
- 如何避免重复行为和死循环；
- 如何恢复失败的浏览器操作；
- 如何判断任务是否真正完成；
- 如何记录 Agent 的完整执行轨迹；
- 如何系统化评估 Agent 的能力；
- 如何限制高风险操作；
- 如何将 Agent 从 Demo 演化为 Production-ready AI System。

---

# 2. 问题定义 Problem Statement

传统浏览器自动化系统通常依赖人工提前定义明确流程。

例如：

```text
打开网页
↓
查找元素 A
↓
点击元素 A
↓
填写输入框 B
↓
点击按钮 C
```

这种方式在固定流程中非常可靠，但缺乏泛化能力。

当网页结构发生变化，或者用户给出的任务没有预先编写对应脚本时，传统自动化方法很难继续工作。

LLM 为 Browser Automation 提供了一种新的可能：

```text
自然语言任务
↓
理解网页状态
↓
动态选择操作
↓
执行
↓
观察新状态
↓
继续决策
```

但是当前 Browser Agent 普遍存在以下问题：

### 2.1 元素识别失败

Agent 可能：

- 找不到正确按钮；
- 选择错误元素；
- DOM 变化后失效；
- 对动态页面判断错误。

### 2.2 行为幻觉

Agent 可能尝试执行：

- 页面不存在的操作；
- 不存在的工具；
- 错误参数；
- 不符合当前页面状态的操作。

### 2.3 Loop

Agent 可能重复：

```text
点击 A
↓
返回
↓
点击 A
↓
返回
```

或者不断重复相同搜索。

### 2.4 Completion Detection 不可靠

Agent 可能说：

> Task completed.

但实际上任务并未完成。

### 2.5 Failure Recovery 能力弱

发生：

- Timeout；
- Navigation failure；
- Element not found；
- Browser crash；
- Page state mismatch；

之后，Agent 可能无法恢复。

### 2.6 缺乏可观察性

很多 Agent 系统只能看到：

```text
用户输入
↓
最终输出
```

却无法回答：

- Agent 中间做了什么；
- 为什么做；
- 哪一步失败；
- 哪个工具调用最慢；
- Token 花在哪里；
- 失败原因是什么。

### 2.7 缺乏统一评估

单纯展示几个成功 Demo 并不能证明 Agent 的真实能力。

因此本项目的核心问题是：

> **如何构建一个能够稳定执行浏览器任务，并且其可靠性可以通过系统化 Benchmark 和 Evaluation 被验证的 Browser Agent？**

---

# 3. 目标用户 Target Users

## 3.1 第一阶段主要用户

V1 的主要用户为：

> **开发者、技术人员、AI Agent 研究和开发人员。**

目标不是一开始做成全民消费者产品，而是先构建一个技术可靠的 Browser Agent Platform。

典型用户包括：

- 希望自动执行网页任务的开发者；
- 研究 Browser Agent 的 AI Engineer；
- 需要测试 Browser Agent 能力的研究人员；
- 希望构建 Web Workflow Automation 的开发者。

---

## 3.2 后续潜在用户

项目成熟后可以扩展到：

- 普通消费者；
- 企业业务人员；
- 数据分析人员；
- Research 用户；
- 自动化工作流用户。

但这些不属于 V1 核心目标。

---

# 4. 核心使用场景 Core Use Cases

V1 不追求“什么网页任务都能完成”。

第一阶段重点支持以下四类任务。

---

## UC-01：网页信息检索

用户给出自然语言任务：

> 找到某大学某硕士项目的申请截止日期。

Agent 应能够：

```text
搜索
↓
进入相关网页
↓
导航
↓
读取页面
↓
提取关键信息
↓
验证来源
↓
返回结果
```

核心能力：

- Search；
- Navigation；
- Information Extraction；
- Source Verification。

---

## UC-02：多网页信息比较

示例：

> 比较三个产品的价格、核心配置和保修政策。

Agent：

```text
访问网页 A
↓
提取信息
↓
访问网页 B
↓
提取信息
↓
访问网页 C
↓
提取信息
↓
结构化整理
↓
比较
```

用于验证：

- Multi-page navigation；
- Structured extraction；
- Task state；
- Cross-page memory。

---

## UC-03：表单交互

示例：

> 在测试网站中搜索深圳到上海的航班。

Agent需要：

```text
定位输入框
↓
输入出发地
↓
输入目的地
↓
选择日期
↓
点击搜索
↓
读取结果
```

核心能力：

- Click；
- Type；
- Select；
- Form interaction；
- Page transition。

V1 默认使用：

- 测试网站；
- Sandbox；
- Mock website；

而不是直接操作高风险生产网站。

---

## UC-04：多步骤 Web Workflow

示例：

> 找到满足指定条件的餐厅，并把预约表单填写到提交之前。

流程：

```text
Search
↓
Compare
↓
Choose
↓
Navigate
↓
Fill form
↓
Stop before submission
```

该场景用于验证：

- Long-horizon task；
- Planning；
- Task state；
- Completion detection；
- Safety control。

---

# 5. 非目标 Non-Goals

明确“不做什么”与定义“做什么”同等重要。

V1 不实现以下能力。

---

## 5.1 不执行支付

Browser Agent V1 不允许：

- 购买商品；
- 支付；
- 转账；
- 提交银行卡信息；
- 自动完成金融交易。

---

## 5.2 不绕过验证码

禁止：

- CAPTCHA bypass；
- 验证码破解；
- 绕过 anti-bot；
- 绕过网站安全机制。

---

## 5.3 不绕过身份认证

系统不得尝试：

- 破解登录；
- 窃取 Cookie；
- 窃取密码；
- 绕过登录限制；
- 提权。

---

## 5.4 不自动执行不可逆高风险操作

包括：

- 删除账号；
- 删除数据；
- 发布公开内容；
- 发送重要消息；
- 提交金融操作；
- 取消订单；
- 修改账户安全设置。

---

## 5.5 V1 不实现 Multi-Agent

V1 采用：

> Single Agent Architecture。

不引入：

- Planner Agent；
- Browser Agent；
- Critic Agent；
- Manager Agent；

等多 Agent 结构。

只有在 Evaluation 明确证明 Multi-Agent 能显著改善系统后，才考虑引入。

---

## 5.6 V1 不实现 Long-Term Memory

V1 只维护：

> 当前任务 Task State。

长期用户记忆不属于 V1。

---

## 5.7 V1 不支持多个浏览器引擎

V1 默认：

> Chromium。

暂不支持：

- Safari；
- Firefox；
- Mobile Browser。

---

# 6. 产品设计原则 Product Principles

所有未来技术决策必须优先遵守以下原则。

## P1 — Reliability > Cleverness

可靠性优先于架构复杂度。

如果：

```text
简单方案成功率 80%
复杂方案成功率 82%
```

但复杂方案显著增加：

- Debug 难度；
- 维护成本；
- 不可解释性；

优先使用简单方案。

系统不以“看起来高级”为目标。

## P2 — Evaluation First

任何核心功能都必须能够被评估。

原则：

> **无法测量的能力不视为完成。**

新增：

- Planner；
- Memory；
- RAG；
- Visual Understanding；

之前都必须先回答：

> 如何判断它是否真的提升 Agent？

## P3 — Observable by Default

Agent执行的每一步必须可观察。

至少记录：

```text
Task
Action
Tool
Input
Output
Latency
Error
Page State
Timestamp
```

后期进一步记录：

```text
Token
Cost
Model
Trace
```

## P4 — Explicit Interfaces

模块之间必须通过明确 Interface 通信。

禁止：

- 隐式共享全局状态；
- Browser Runtime 直接调用 LLM；
- Eval 修改 Agent 内部行为；
- Module 跨层访问不属于自己的组件。

## P5 — Safe by Default

默认原则：

```text
Read > Write

Preview > Submit

Approval > Irreversible Action
```

任何具有外部影响的高风险操作都必须受到限制。

## P6 — Framework Independence

核心业务逻辑不得完全依赖单一 Agent Framework。

允许使用：

- LangGraph；
- OpenAI Agents SDK；
- Browser-use；
- 第三方库；

但核心系统应该拥有自己的：

- Data Contract；
- Task State；
- Tool Interface；
- Evaluation；
- Browser Abstraction。

项目目标不是：

> 某一个 Framework 的 Demo。

## P7 — AI-assisted, Human-owned

项目允许大量使用 Codex 辅助实现。

但是以下内容必须由项目负责人掌握：

- Architecture；
- Interface；
- Evaluation methodology；
- Trade-offs；
- Security decisions；
- Technology selection。

原则：

> **代码可以 AI-assisted，但系统必须 Human-owned。**

任何由 Codex 生成的核心代码，项目负责人必须能够解释其：

- 为什么存在；
- 如何工作；
- 输入输出；
- 失败模式；
- Alternative；
- Trade-off。

---

# 7. 系统总体架构 System Architecture

V1 采用以下总体结构：

```text
                    User
                      │
                      ↓
                  Task API
                      │
                      ↓
                Agent Runtime
                      │
          ┌───────────┼───────────┐
          │           │           │
          ↓           ↓           ↓
      Task State   Decision    Trace System
                      │
                      ↓
                Browser Tools
                      │
                      ↓
               Browser Runtime
                      │
                      ↓
                  Chromium
                      │
                      ↓
                    Web
                      │
                      ↓
             Observation Layer
                      │
                      ↓
           Structured Observation
                      │
                      └──────────→ Agent Runtime
```

形成核心闭环：

```text
Observe
   ↓
Decide
   ↓
Act
   ↓
Observe
   ↓
Evaluate Progress
   ↓
Continue / Finish
```

---

# 8. 核心模块 Core Modules

## M01 — Browser Runtime

Browser Runtime 是最低层浏览器控制模块。

负责：

- 启动 Browser；
- 创建 Browser Context；
- 创建 Page；
- Navigate；
- Click；
- Type；
- Select；
- Scroll；
- Back；
- Wait；
- Timeout handling；
- Browser cleanup；
- Crash recovery 基础机制。

不负责：

- LLM reasoning；
- Planning；
- Task Completion；
- Evaluation。

Browser Runtime 不知道：

> 用户真正想完成什么任务。

它只负责：

> 可靠执行浏览器动作。

## M02 — Observation Layer

负责将当前网页转换为 Agent 可消费的结构化 Observation。

Observation 可以包含：

- URL；
- Title；
- Visible text；
- Interactive elements；
- Accessibility information；
- DOM metadata；
- Screenshot reference；
- Timestamp。

不负责：

> 决定下一步点击哪个元素。

## M03 — Browser Tool Layer

Browser Tool Layer 位于 Agent 与 Browser Runtime 之间。

提供标准化 Agent Tool：

```text
navigate
click
type
select
scroll
back
wait
```

负责：

- Parameter validation；
- Tool schema；
- Structured Tool Result；
- Error normalization。

## M04 — Agent Runtime

Agent Runtime 是系统核心。

负责：

- 接收 Task；
- 初始化 Task State；
- 获取 Observation；
- 调用模型；
- 选择下一步 Action；
- 调用 Tool；
- 更新 State；
- 判断下一步；
- 控制任务生命周期。

## M05 — Task State

Task State 负责记录当前任务状态。

至少包括：

```text
task_id
user_goal
current_url
current_step
max_steps
action_history
observation_history
task_status
start_time
```

未来可以扩展：

```text
plan
subgoals
evidence
confidence
memory
```

## M06 — Trace / Observability

Trace 模块记录整个 Agent 执行过程。

包括：

- Action；
- Observation；
- Tool Call；
- Error；
- Duration；
- Model call；
- Token；
- Cost。

后续用于：

- Debug；
- Evaluation；
- Failure Analysis；
- UI Visualization。

## M07 — Evaluation

负责：

- 加载 Benchmark；
- 执行 Tasks；
- 判断结果；
- 计算 Metrics；
- 记录失败；
- 生成 Evaluation Report。

Eval 不允许：

> 为了提高分数而改变 Agent 行为。

## Future Modules

未来可能增加：

```text
Planner
Short-term Memory
Failure Recovery
RAG
Visual Understanding
MCP
Multi-Agent
Production Scheduler
```

这些模块不属于 V1 核心范围。

---

# 9. 核心数据契约 Core Data Contracts

所有模块必须通过结构化数据交互。

## 9.1 BrowserAction

表示 Agent 希望执行的浏览器动作。

逻辑字段：

```text
action_id
action_type
target
arguments
timestamp
```

支持的 ActionType：

```text
NAVIGATE
CLICK
TYPE
SELECT
SCROLL
BACK
WAIT
```

未来如需新增 ActionType，必须更新规范。

## 9.2 ActionResult

表示 Browser Runtime 的执行结果。

```text
action_id
success
duration_ms
error_code
error_message
page_changed
timestamp
```

## 9.3 PageObservation

表示当前网页状态。

```text
url
title
visible_text
interactive_elements
screenshot_reference
timestamp
```

## 9.4 TaskState

```text
task_id
goal
status
step_count
max_steps
current_observation
action_history
start_time
```

Task Status：

```text
CREATED
RUNNING
COMPLETED
FAILED
TIMEOUT
STOPPED
UNSAFE
```

---

# 10. Agent 执行模型 Agent Execution Model

Agent处理一个任务时遵循以下生命周期：

```text
START
  ↓
Initialize TaskState
  ↓
Start Browser
  ↓
Observe
  ↓
Generate Next Action
  ↓
Validate Action
  ↓
Execute Action
  ↓
Record Trace
  ↓
Observe New State
  ↓
Evaluate Progress
  ↓
Is Task Completed?
   ├─ YES → Verify → COMPLETE
   └─ NO  → Continue Loop
```

## 10.1 Task Limits

为避免无限运行，每个任务必须设置：

```text
max_steps
max_task_time
max_consecutive_errors
```

初始建议值：

```text
max_steps = 30
max_task_time = 300 seconds
max_consecutive_errors = 5
```

具体参数未来可通过 Evaluation 调整。

## 10.2 Completion Verification

Agent 自己声明：

> DONE

不能直接认为任务完成。

系统必须尽量使用：

- Page state；
- Expected output；
- URL；
- DOM state；
- Benchmark validator；

验证任务是否真正完成。

---

# 11. Failure Model

所有失败应该标准化分类。

V1 Failure Taxonomy：

```text
BROWSER_START_FAILED
BROWSER_CRASH
NAVIGATION_TIMEOUT
NAVIGATION_FAILED
ELEMENT_NOT_FOUND
ELEMENT_NOT_INTERACTABLE
INVALID_ACTION
INVALID_ARGUMENT
TOOL_EXECUTION_ERROR
PAGE_STATE_MISMATCH
AGENT_LOOP
MODEL_ERROR
TASK_TIMEOUT
TASK_UNRESOLVED
UNSAFE_ACTION
UNKNOWN_ERROR
```

所有错误都必须：

- 可记录；
- 可追踪；
- 可统计；
- 尽量不导致整个系统 Crash。

## 11.1 Loop Detection

系统需要检测：

- 相同 Action 连续出现；
- 相同页面反复访问；
- A→B→A→B 模式；
- 长时间没有有效状态变化。

触发后：

```text
AGENT_LOOP
```

未来可以增加自动恢复策略。

---

# 12. Evaluation Strategy

Evaluation 是本项目的核心能力之一。

项目不能依赖少量成功 Demo 证明 Agent 有效。

必须建立标准 Benchmark。

## 12.1 Task Success Rate

```text
成功完成任务数量
────────────
总任务数量
```

这是第一核心指标。

## 12.2 Completion Accuracy

衡量：

> Agent说自己完成任务时，到底是不是真的完成。

防止 False Completion。

## 12.3 Tool Error Rate

```text
失败 Tool Calls
────────────
总 Tool Calls
```

## 12.4 Average Step Count

统计平均每个任务需要多少 Browser Actions。

## 12.5 Loop Rate

统计发生循环任务数量 / 总任务数量。

## 12.6 Latency

记录：

```text
Average Task Latency
P50
P95
```

## 12.7 Cost

如果使用付费模型：

```text
Input Tokens
Output Tokens
Cost / Task
```

## 12.8 Failure Distribution

将失败按照 Failure Taxonomy 统计，用于指导系统优化。

## 12.9 后续指标

后续版本可以加入：

```text
Trajectory Efficiency
Recovery Success Rate
Safety Violation Rate
Tool Selection Accuracy
Action Redundancy
Cost / Successful Task
```

---

# 13. Security Model

Browser Agent 必须坚持：

> Safe by Default。

## 13.1 自动允许

默认允许：

```text
Search
Read
Navigate
Scroll
Extract information
填写非敏感测试表单
```

## 13.2 需要用户确认

未来以下行为必须 Human Approval：

```text
Submit Form
Send Message
Post Content
Modify Account
Place Reservation
Create External Resource
```

## 13.3 禁止自动执行

包括：

```text
Payment
Financial Transaction
Password Extraction
Credential Theft
CAPTCHA Bypass
Security Bypass
Destructive Account Operations
```

## 13.4 Audit

所有 Browser Action 都必须被记录。

至少包含：

```text
timestamp
task_id
action
target
arguments
result
error
```

---

# 14. V1 项目成功标准

V1 的目标不是成为最强 Browser Agent。

V1 的目标是构建：

> **第一个稳定、可评估、可观察的完整 Agent Loop。**

## 14.1 Functional

系统能够：

- 接收自然语言任务；
- 启动 Chromium；
- 读取网页状态；
- 使用 Browser Tools；
- 自动执行多步骤任务；
- 判断任务结束；
- 记录完整执行轨迹。

## 14.2 Benchmark

至少建立：

```text
20 个 Browser Agent Benchmark Tasks
```

覆盖：

- Information Retrieval；
- Navigation；
- Form Interaction；
- Multi-step Tasks。

## 14.3 初始目标指标

目标：

```text
Task Success Rate ≥ 70%
Browser Tool Error Rate < 5%
Unsafe irreversible actions = 0
所有 Agent Step 可 Trace
```

这些数字仅作为开发目标。

项目公开数据和求职简历必须使用实际测试结果。

## 14.4 Engineering

V1 应做到：

```text
One-command local startup
Automated tests
Structured logging
Clear module boundaries
Typed public interfaces
Reproducible benchmark
```

---

# 15. 项目版本规划

初步版本：

```text
V0
Browser Runtime
↓
V0.2
Observation + Browser Tools
↓
V0.3
Agent Loop
↓
V1.0
Evaluated Browser Agent
↓
V1.5
Failure Recovery
↓
V2.0
Planning + Improved State
↓
V2.5
Production Observability
↓
V3.0
Public Beta
```

版本功能可根据实际 Evaluation 结果调整。

---

# 16. 架构决策管理 ADR

任何重大架构决策必须记录为 Architecture Decision Record。

目录：

```text
docs/adr/
```

示例：

```text
ADR-001-browser-engine.md
ADR-002-observation-representation.md
ADR-003-agent-runtime.md
ADR-004-model-provider.md
ADR-005-state-storage.md
```

ADR 必须包含：

```text
Context
Decision
Alternatives
Reasons
Trade-offs
Consequences
```

重大技术选择不能只存在于 ChatGPT 对话、Codex 输出或开发者记忆中。

---

# 17. AI / Codex 开发原则

Codex 是项目的实现工具之一，而不是系统架构负责人。

Codex 在实现任何模块之前必须：

1. 阅读 `MASTER_SPEC.md`；
2. 阅读对应 Module Spec；
3. 阅读相关 ADR；
4. 检查现有 Interface；
5. 明确当前任务范围。

Codex不得：

- 未经要求修改系统架构；
- 提前实现未来 Module；
- 随意修改 Public Interface；
- 无理由加入新 Dependency；
- 修改无关代码；
- 删除测试以通过测试；
- 为了方便实现而绕过模块边界。

任何模块只有同时满足：

```text
Implementation
+
Unit Test
+
Integration Test
+
Acceptance Criteria
+
Documentation
```

才可以被认为 DONE。

---

# 18. 总体开发原则

整个项目采用：

> **Spec-driven + Module-driven Development**

而不是 Prompt-driven Development。

开发流程：

```text
Master Spec
↓
Architecture Decision
↓
Module Specification
↓
Development Issue
↓
Codex Implementation
↓
Unit Test
↓
Integration Test
↓
Acceptance Test
↓
Human Review
↓
Freeze Module
↓
Next Module
```

一个 Module 没有通过 Acceptance Criteria 之前：

> 不进入下一个核心 Module。

---

# 19. 当前阶段

当前项目状态：

```text
MASTER_SPEC v0.1
```

当前尚未开始正式代码实现。

下一阶段：

```text
ADR-001
Browser Engine Selection
↓
M01
Browser Runtime Specification
↓
M01 Implementation
```

首个核心技术里程碑：

> 系统能够通过统一 Browser Runtime API 稳定启动 Chromium、打开网页、读取状态、点击元素、输入文本、处理 Timeout，并在异常情况下正确返回 Structured Error。

在 M01 通过完整 Acceptance Test 之前：

> 不开始 Agent Runtime 开发。

---

# 20. 最终原则

Browser Agent 项目不以“功能最多”为目标。

而以：

> **功能可靠、架构清晰、行为可观察、能力可评估、失败可分析、系统可持续演进**

为目标。

整个项目必须始终能够回答以下问题：

1. Agent 当前做什么？
2. Agent 为什么这样做？
3. 这个操作成功了吗？
4. 如果失败，为什么失败？
5. Agent 是否真正完成了任务？
6. 我们如何证明新版 Agent 比旧版更好？
7. 新增复杂度是否真的带来了可测量的收益？

如果一个新功能无法回答：

> **它究竟提高了什么指标？**

则默认不应该加入系统。

---

**End of MASTER_SPEC.md v0.1**
