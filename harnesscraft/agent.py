"""The whole agent loop, deliberately small enough to audit."""
from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .models import ModelError
from .tools import ToolBox


SYSTEM_PROMPT = """You are HarnessCraft, a small coding agent working inside one local workspace.

Rules:
- Inspect before editing: list files and read the relevant code first.
- Prefer replace_in_file with a unique old snippet over rewriting whole files.
- Mutating tools require the user's approval. If a call is DENIED, stop that line of action.
- After changing code, use run_command to run the most relevant tests or checks.
- Only claim what the tool outputs actually show. If a test fails, report it and keep investigating.
- When finished, reply in the user's language with: what changed, what was verified, and what remains uncertain.
- Keep the final answer short."""


@dataclass
class AgentResult:
    status: str  # completed | max_steps
    final: str
    steps: int
    messages: list[dict[str, Any]]

    def transcript(self, task: str, model: str = "unknown") -> dict[str, Any]:
        return {"task": task, "model": model, "status": self.status, "steps": self.steps, "messages": self.messages}

    def save(self, path: str | Path, task: str, model: str = "unknown") -> None:
        destination = Path(path)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(self.transcript(task, model), ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")


EventCallback = Callable[[dict[str, Any]], None]


class Agent:
    def __init__(self, model: Any, tools: ToolBox, max_steps: int = 12, system_prompt: str = SYSTEM_PROMPT) -> None:
        self.model = model
        self.tools = tools
        self.max_steps = max_steps
        self.system_prompt = system_prompt

    def run(self, task: str, on_event: EventCallback | None = None) -> AgentResult:
        if not task.strip():
            raise ValueError("task must not be empty")
        messages: list[dict[str, Any]] = [{"role": "system", "content": self.system_prompt}, {"role": "user", "content": task}]
        for step in range(1, self.max_steps + 1):
            try:
                raw = self.model.complete(messages, self.tools.specs())
            except ModelError:
                raise
            content = raw.get("content") or ""
            raw_calls = raw.get("tool_calls") or []
            if raw_calls:
                calls: list[dict[str, Any]] = []
                for index, call in enumerate(raw_calls):
                    function = call.get("function") or {}
                    name = function.get("name", "")
                    arguments = function.get("arguments", "{}")
                    if not isinstance(arguments, str):
                        arguments = json.dumps(arguments, ensure_ascii=False)
                    calls.append({"id": call.get("id") or f"call_{step}_{index}", "type": "function", "function": {"name": name, "arguments": arguments}})
                messages.append({"role": "assistant", "content": content, "tool_calls": calls})
                if on_event:
                    on_event({"type": "assistant", "step": step, "content": content, "tool_calls": calls})
                for call in calls:
                    name = call["function"]["name"]
                    raw_arguments = call["function"]["arguments"]
                    try:
                        arguments = json.loads(raw_arguments) if raw_arguments.strip() else {}
                        if not isinstance(arguments, dict):
                            raise ValueError("arguments must be a JSON object")
                        result = self.tools.call(name, arguments)
                    except (ValueError, TypeError) as exc:
                        arguments = {}
                        result = f"ERROR: tool arguments were not valid JSON for {name}: {exc}"
                    messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
                    if on_event:
                        on_event({"type": "tool", "step": step, "name": name, "arguments": arguments, "result": result})
                continue
            messages.append({"role": "assistant", "content": content})
            if on_event:
                on_event({"type": "final", "step": step, "content": content})
            return AgentResult("completed", content, step, copy.deepcopy(messages))
        return AgentResult("max_steps", f"Stopped after {self.max_steps} steps without a final answer.", self.max_steps, copy.deepcopy(messages))
