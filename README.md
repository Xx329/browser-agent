# Browser Agent

Browser Agent runs a bounded browser task in Chromium. It reads the page,
executes typed actions, and checks a proposed answer against observed evidence.

## Install

Use Python 3.11 or later.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
python -m playwright install chromium
```

## 中文工作台

```sh
browser-agent web --port 8765
```

打开 [本地工作台](http://127.0.0.1:8765)，点击「运行示例」。巡页会从虚构的栖山
设计学院官网进入研究生招生简章，返回「2027 年 3 月 31 日 17:00（北京时间）」、
原文和来源链接。示例使用真实 Chromium 浏览本地页面，无需模型密钥。

可以用「执行记录」查看两次导航，用「任务记录」重新打开本次会话中的结果。
运行期间点击「停止任务」，任务会结束浏览器会话。

要浏览自己的网址，先在启动服务的终端设置下文的模型环境变量，再选择「自定义任务」、
填写网址和目标。任务历史保留在服务内存中，重启服务后会清空。

<details>
<summary>示例校园配图</summary>

[校园图片](src/browser_agent/web_assets/campus.webp)由内置 ImageGen 生成，用于虚构招生站点。

> Generate a wide landscape 16:9 editorial architectural photograph for the header of a fictional Chinese design academy admissions webpage. Contemporary low-slung concrete and timber design school with elegant horizontal lines built into a lush mountain foothill, tall pines and bamboo, distant Chinese mountains and hazy pale morning sky. Wide view down a tree-lined stone path toward the building at mid distance, no people. Quiet, restrained, sophisticated photography with authentic film grain and muted olive green, charcoal and warm natural off-white, natural overcast morning light. The grounds and architecture should fill the frame enough for a 2:1 horizontal crop. No lettering, no logos, no watermarks, no graphic overlays, no text. This is a photograph, not a mockup of a webpage.

</details>

## Local benchmark

```sh
browser-agent evaluate --output benchmark.json
```

This runs 20 local fixtures covering reading, navigation, form interaction and
multi-step workflows. It uses a deterministic fixture model and requires no
provider credentials. Add `--live-model` to evaluate a configured model against
the same cases.

## Browser task with a model

Provide the model and key through `BROWSER_AGENT_MODEL` and
`BROWSER_AGENT_API_KEY`. The adapter also reads `OPENAI_API_KEY` and supports a
custom Chat Completions base URL through `BROWSER_AGENT_API_BASE`.
The configured model must support JSON mode.
[Chat Completions API reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

```sh
browser-agent run --url https://example.com \
  --goal 'Read the main heading and return it verbatim.' \
  --expect-answer 'Example Domain' --trace trace.jsonl
```

The default mode reads and navigates within authorized origins. Use
`--allow-origin` for each additional origin and `--test-site` for interaction
with a trusted test page. Model-backed runs send page observations to the
configured provider. Use `--trace` to save structured progress locally.

## Development

```sh
python -m pytest
python -m ruff check .
python -m mypy
```

- M01 Chromium lifecycle and actions. [Browser Runtime spec](docs/modules/M01-browser-runtime.md)
- M02 visible text and structured controls. [Observation Layer spec](docs/modules/M02-observation-layer.md)
- M03–M07 tools, task loop, state, trace and benchmark. [Workflow spec](docs/modules/M03-M07-agent-workflow.md)
