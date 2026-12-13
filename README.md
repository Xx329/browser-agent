# Browser Agent · 巡页

**基于大语言模型的自主浏览器智能体平台**

巡页是一个独立开发的个人项目。给它一个起始网址和自然语言目标，它会在 Chromium 中观察网页、调用浏览器工具，并用页面原文核验答案。中文工作台可以查看网页截图、执行步骤和证据来源，也可以中途停止任务。

**技术栈**　Python 3.11+ · asyncio · Playwright / Chromium · HTML / CSS / JavaScript · pytest · GitHub Actions

![巡页中文工作台，显示招生查询任务、网页预览和执行记录](docs/assets/workbench-preview.webp)

[快速上手](#快速上手) · [接入真实模型](#接入真实模型) · [关键实现](#关键实现) · [测试与评测](#测试与评测)

## 关键实现

| 能力 | 实现 |
| --- | --- |
| 智能体执行循环 | 将页面文本、交互控件和近期操作交给模型，解析结构化决策，校验工具参数后执行。完成时逐条核对答案与观察历史中的原文。 [执行循环](src/browser_agent/agent.py) · [浏览器工具](src/browser_agent/browser_tools.py) |
| Chromium 生命周期管理 | 使用 Playwright 异步接口管理浏览器、上下文和页面。状态机跟踪启动、就绪、清理和异常，异步锁串行化生命周期操作与页面动作。 [Browser Runtime](src/browser_agent/browser_runtime/runtime.py) |
| 任务执行与进度 | 本地 HTTP API 支持创建、停止和查询任务。工作台轮询任务进度与截图，进程内存保存最近的任务记录。 [工作台服务](src/browser_agent/workbench.py) |
| 异常处理与可观测性 | 处理任务取消、操作超时、浏览器断连、错误归类和资源清理。任务设有步数、时长和连续失败上限，执行轨迹支持导出为 JSONL，便于定位失败步骤。 [任务状态](src/browser_agent/task_state.py) · [执行轨迹](src/browser_agent/trace.py) |

```mermaid
flowchart LR
    Input["中文工作台 / CLI"] --> Agent["任务执行循环"]
    Agent --> Model["模型决策"]
    Agent --> Tools["校验与调用工具"]
    Tools --> Browser["Chromium"]
    Browser --> Observation["页面观察"]
    Observation --> Agent
    Agent --> Trace["任务状态与记录"]
    Agent --> Result["证据校验与结果"]
```

## 快速上手

```bash
git clone https://github.com/Xx329/browser-agent.git
cd browser-agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m playwright install chromium
browser-agent web --port 8765
```

打开 [本地工作台](http://127.0.0.1:8765/)，点击「运行示例」。内置示例使用 Chromium 从虚构的栖山设计学院招生首页进入招生简章，两次导航后返回 **2027 年 3 月 31 日 17:00（北京时间）**，并附上原文与来源链接。运行示例无需 API Key。

## 接入真实模型

使用支持 JSON 输出的 Chat Completions 接口。下面以 DeepSeek 为例，将密钥通过终端读入环境变量，再启动工作台。已有服务运行时，载入配置后重启服务。 [DeepSeek 接口文档](https://api-docs.deepseek.com/)

```bash
export BROWSER_AGENT_MODEL=deepseek-flash
export BROWSER_AGENT_API_BASE=https://api.deepseek.com
printf 'DeepSeek API Key: '
read -rs BROWSER_AGENT_API_KEY
printf '\n'
export BROWSER_AGENT_API_KEY
browser-agent web --port 8765
```

在工作台切换到「自定义任务」，填写网址与目标。也可以用 CLI 运行已验证的真实网页任务并保留执行轨迹。

```bash
browser-agent run --url https://api-docs.deepseek.com/ \
  --goal '从参数表提取 OpenAI 格式的 Base URL，只返回网址并逐字引用网页原文。' \
  --expect-answer 'https://api.deepseek.com' \
  --trace trace.jsonl
```

默认允许在授权站点内读取和导航。CLI 支持用 `--allow-origin` 添加站点，用 `--test-site` 开启可信测试页的交互。模型运行时会把网页观察发送给配置的模型服务。

## 测试与评测

| 检查 | 已验证结果 |
| --- | --- |
| 单元测试与 Chromium 集成测试 | **85 项通过**，覆盖状态转换、超时、断连与重启、取消清理、工作台和证据校验 |
| 本地参考评测 | **20/20 通过**，覆盖信息读取、导航、测试表单和多步骤任务，浏览器工具错误率为 **0%** |
| 真实模型实测 | 用 `deepseek-flash` 从 DeepSeek 官方文档提取 Base URL，返回答案、原文和来源链接 |

20 项本地评测使用固定的参考决策器，测量浏览器和任务执行链路。配置模型后可加 `--live-model`，对同一组任务评测实际模型。 [GitHub Actions 验证记录](https://github.com/Xx329/browser-agent/actions/runs/49087110456)

```bash
python -m pip install -e '.[dev]'
python -m pytest
python -m ruff check .
python -m mypy
browser-agent evaluate --output benchmark.json
```

[总体设计](docs/MASTER_SPEC.md) · [浏览器运行时](docs/modules/M01-browser-runtime.md) · [页面观察](docs/modules/M02-observation-layer.md) · [任务执行与评测](docs/modules/M03-M07-agent-workflow.md)

界面截图使用内置招生示例。 [校园配图由 ImageGen 生成](src/browser_agent/web_assets/campus.webp)
