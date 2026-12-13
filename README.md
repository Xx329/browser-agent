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
