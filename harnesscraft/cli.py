"""Command line entry point for HarnessCraft."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from . import __version__
from .agent import Agent
from .demo import run_demo
from .models import ModelError, OpenAICompatibleModel
from .tools import ToolBox


def short(value: Any, limit: int = 300) -> str:
    text = str(value).replace("\r", "").strip()
    return text if len(text) <= limit else text[:limit] + " …"


def print_event(event: dict[str, Any]) -> None:
    kind = event["type"]
    if kind == "tool":
        args = json.dumps(event["arguments"], ensure_ascii=False)
        print(f"\n[tool #{event['step']}] {event['name']}({short(args, 180)})")
        print(short(event["result"], 600))
    elif kind == "final":
        print(f"\n[assistant #{event['step']}] {event['content']}")


def make_approval(auto_yes: bool):
    def approve(name: str, arguments: dict[str, Any]) -> bool:
        if auto_yes:
            print(f"[approval] auto-approved {name}")
            return True
        try:
            answer = input(f"\n[approval required] {name} {json.dumps(arguments, ensure_ascii=False)[:300]} — allow? [y/N] ")
        except EOFError:
            return False
        return answer.strip().lower() in {"y", "yes"}
    return approve


def cmd_demo(args: argparse.Namespace) -> int:
    print("HarnessCraft offline demo — scripted model, real files, real unit tests.")
    if args.workdir:
        workdir = Path(args.workdir).resolve()
        if workdir.exists() and any(workdir.iterdir()):
            print(f"refusing to use non-empty workspace: {workdir}", file=sys.stderr)
            return 2
        run_dir = workdir
        temp = None
    else:
        temp = tempfile.mkdtemp(prefix="harnesscraft-demo-")
        run_dir = Path(temp)
    try:
        print("workspace:", run_dir)
        result = run_demo(run_dir, on_event=print_event)
        print(f"\nstatus: {result.status} · steps: {result.steps}")
        if args.transcript:
            result.save(args.transcript, "Find why the test in this workspace is failing, fix the bug, and run the tests.", "ScriptedModel")
            print("transcript:", Path(args.transcript).resolve())
        if args.workdir:
            print("final calc.py:\n" + (run_dir / "calc.py").read_text(encoding="utf-8"))
        return 0 if result.status == "completed" else 2
    finally:
        if temp:
            shutil.rmtree(temp, ignore_errors=True)


def cmd_run(args: argparse.Namespace) -> int:
    task = " ".join(args.task).strip()
    if not task:
        print("task must not be empty", file=sys.stderr)
        return 2
    model = OpenAICompatibleModel(base_url=args.base_url, model=args.model, timeout=args.timeout)
    tools = ToolBox(args.workspace, approve=make_approval(args.yes), timeout=min(args.timeout, 120))
    agent = Agent(model, tools, max_steps=args.max_steps)
    print(f"workspace: {tools.root}\nmodel: {model.model} @ {model.base_url}\n")
    try:
        result = agent.run(task, on_event=print_event)
    except ModelError as exc:
        print(f"\nModel error: {exc}", file=sys.stderr)
        return 3
    print(f"\nstatus: {result.status} · steps: {result.steps}")
    if args.transcript:
        result.save(args.transcript, task, model.model)
        print("transcript:", Path(args.transcript).resolve())
    return 0 if result.status == "completed" else 2


def cmd_tools(_args: argparse.Namespace) -> int:
    print(json.dumps(ToolBox(".").specs(), ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="harnesscraft", description="A small, testable coding-agent harness.")
    parser.add_argument("--version", action="version", version=f"harnesscraft {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    demo = sub.add_parser("demo", help="run the offline scripted-model bug-fix demo")
    demo.add_argument("--workdir", help="optional empty directory to keep the demo workspace in")
    demo.add_argument("--transcript", help="write the full model/tool transcript as JSON")
    demo.set_defaults(func=cmd_demo)

    run = sub.add_parser("run", help="run one task using an OpenAI-compatible model endpoint")
    run.add_argument("task", nargs="+", help="what the agent should do")
    run.add_argument("--workspace", default=".", help="workspace directory (default: current directory)")
    run.add_argument("--base-url", help="OpenAI-compatible base URL; falls back to HARNESSCRAFT_BASE_URL or Ollama localhost")
    run.add_argument("--model", help="model name; falls back to HARNESSCRAFT_MODEL")
    run.add_argument("--max-steps", type=int, default=12)
    run.add_argument("--timeout", type=int, default=180, help="model request timeout in seconds; command tool capped at 120s")
    run.add_argument("--yes", action="store_true", help="auto-approve writes and shell commands (only in a disposable, trusted workspace)")
    run.add_argument("--transcript", help="write the full transcript as JSON (does not include API key)")
    run.set_defaults(func=cmd_run)

    tools = sub.add_parser("tools", help="print the tool schemas sent to the model")
    tools.set_defaults(func=cmd_tools)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
