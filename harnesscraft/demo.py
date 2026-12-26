"""Offline, end-to-end demo: a scripted model finds and fixes a bug in a temp workspace."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Callable

from .agent import Agent, AgentResult
from .models import ScriptedModel
from .tools import ToolBox

BUGGY_FILE = '''def add(a, b):
    """Return the sum of a and b."""
    return a - b
'''
TEST_FILE = '''import unittest
from calc import add


class CalcTests(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(2, 3), 5)


if __name__ == "__main__":
    unittest.main()
'''


def scripts_for_demo(python_executable: str) -> list[dict]:
    command = f'"{python_executable}" -m unittest -q'
    return [
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_inspect", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_read", "type": "function", "function": {"name": "read_file", "arguments": '{"path":"calc.py"}'}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_fix", "type": "function", "function": {"name": "replace_in_file", "arguments": '{"path":"calc.py","old":"return a - b","new":"return a + b"}'}}]},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "call_test", "type": "function", "function": {"name": "run_command", "arguments": __import__("json").dumps({"command": command})}}]},
        {"role": "assistant", "content": "Fixed `add()` in `calc.py`: it returned `a - b`; it now returns `a + b`. Verified by running the unit tests with exit code 0."},
    ]


def create_demo_workspace(workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    (workdir / "calc.py").write_text(BUGGY_FILE, encoding="utf-8", newline="\n")
    (workdir / "test_calc.py").write_text(TEST_FILE, encoding="utf-8", newline="\n")
    return workdir


def run_demo(workdir: Path, approve: Callable[[str, dict], bool] | None = None, on_event=None) -> AgentResult:
    create_demo_workspace(workdir)
    tools = ToolBox(workdir, approve=approve if approve is not None else (lambda _name, _args: True))
    model = ScriptedModel(scripts_for_demo(sys.executable))
    agent = Agent(model, tools, max_steps=8)
    return agent.run("Find why the test in this workspace is failing, fix the bug, and run the tests.", on_event=on_event)

