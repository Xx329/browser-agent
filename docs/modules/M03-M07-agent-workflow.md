# M03–M07 Browser Agent Workflow

## M03 Browser Tools

`BrowserToolLayer.execute()` validates the action target and argument shape
before calling the Browser Runtime. Each `ActionResult` contains success,
error code, elapsed time and whether the URL changed. The Agent Runtime
observes the page after the action to account for changes within the same URL.

## M04 Agent Runtime

`AgentRuntime.run()` accepts a natural-language goal and an entry URL. It
observes the page, requests a typed decision from the configured model, checks
the action, runs the tool, and records the new state. The default verifier
checks each answer line against a literal excerpt from an observed page.
Callers can supply an independent verifier for domain-specific correctness.

The entry URL and any caller-authorized origins define the scope of navigation
actions and observations. Test-site interaction requires explicit opt-in,
targets a currently observed control ID, and blocks known form-submit controls
and credential inputs. This is a policy for Agent actions. Chromium still
handles redirects and webpage network requests.

## M05 Task State

`TaskState` records the current URL, observations, action results and terminal
status. Defaults are 30 browser tool calls, 300 seconds and five consecutive
failures. The initial navigation counts as the first browser tool call. The
loop detects repeated actions, alternating destinations, and prolonged
unchanged page state.

## M06 Trace

`TaskTrace` records start, actions, observations, model calls, errors and
terminal status as structured events. JSONL output is optional. Trace events
keep observation sizes and control counts. They redact string action
arguments and strip query, fragment and user information from navigation URLs.
Provider usage is recorded when available.

## M07 Evaluation

The built-in benchmark serves 20 cases over localhost and runs Chromium.
Five cases per category cover reading, navigation, test-form interaction and
multi-step workflows. Expected answers are checked independently of the
decision model. The report includes task success, completion accuracy,
tool errors, loop rate, step counts, latency, provider usage and failures.
Reference runs use a deterministic fixture model. Use the configured-model
mode to measure an actual model.
