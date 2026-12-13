"""Run a browser task or the built-in benchmark."""

import argparse
import asyncio
import json
from pathlib import Path

from browser_agent.agent import AgentRuntime, CompletionClaim, verify_visible_answer
from browser_agent.evaluation import run_benchmark
from browser_agent.model import model_from_environment
from browser_agent.task_state import TaskLimits, TaskRequest, TaskState, TaskStatus


async def _run(args: argparse.Namespace) -> int:
    if args.command == "evaluate":
        report = await run_benchmark(
            model_from_environment(args.model) if args.live_model else None
        )
        output = json.dumps(report, indent=2, ensure_ascii=False)
        if args.output:
            args.output.write_text(output + "\n", encoding="utf-8")
        print(output)
        return 0 if report["successes"] == report["tasks"] else 1

    runner = AgentRuntime(model_from_environment(args.model))

    def verify(claim: CompletionClaim, state: TaskState) -> bool:
        return (
            args.expect_answer is None or claim.answer.strip() == args.expect_answer
        ) and verify_visible_answer(claim, state)

    result = await runner.run(
        TaskRequest(
            goal=args.goal,
            start_url=args.url,
            trusted_test_site=args.test_site,
            additional_origins=tuple(args.allow_origin),
            limits=TaskLimits(max_steps=args.max_steps, max_task_time=args.timeout),
        ),
        verify=verify,
    )
    if args.trace:
        result.trace.write_jsonl(args.trace)
    state = result.state
    print(
        json.dumps(
            {
                "task_id": state.task_id,
                "status": state.task_status.value,
                "answer": state.answer,
                "error": state.failure_code,
                "steps": state.current_step,
                "duration_ms": result.duration_ms,
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0 if state.task_status is TaskStatus.COMPLETED else 1


def main() -> int:
    """Parse CLI arguments and return a conventional process exit status."""
    parser = argparse.ArgumentParser(prog="browser-agent")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="execute one browser task")
    run.add_argument("--url", required=True)
    run.add_argument("--goal", required=True)
    run.add_argument("--allow-origin", action="append", default=[])
    run.add_argument(
        "--test-site", action="store_true", help="authorize fixture interaction"
    )
    run.add_argument("--max-steps", type=int, default=30)
    run.add_argument("--timeout", type=float, default=300)
    run.add_argument("--model")
    run.add_argument(
        "--expect-answer", help="require an exact independently supplied answer"
    )
    run.add_argument("--trace", type=Path)
    evaluate = commands.add_parser("evaluate", help="run 20 local Chromium tasks")
    evaluate.add_argument("--live-model", action="store_true")
    evaluate.add_argument("--model")
    evaluate.add_argument("--output", type=Path)
    web = commands.add_parser("web", help="open the local Chinese workbench")
    web.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    try:
        if args.command == "web":
            from browser_agent.workbench import serve

            serve(args.port)
            return 0
        return asyncio.run(_run(args))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
