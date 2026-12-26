"""A tiny workspace toolbox with explicit approval gates and output limits."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable


class ToolError(RuntimeError):
    """A tool failed in a way the model should see and can recover from."""


Approval = Callable[[str, dict[str, Any]], bool]
MUTATING_TOOLS = frozenset({"write_file", "replace_in_file", "run_command"})
SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build"})


class ToolBox:
    """Four small file tools + one shell tool, bound to one workspace directory."""

    def __init__(self, workspace: str | Path, approve: Approval | None = None, timeout: int = 30, max_output: int = 12000) -> None:
        self.root = Path(workspace).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.approve: Approval = approve if approve is not None else (lambda _name, _args: False)
        self.timeout = timeout
        self.max_output = max_output

    def _path(self, relative: str) -> Path:
        if not isinstance(relative, str) or not relative.strip():
            raise ToolError("path must be a non-empty string")
        candidate = (self.root / relative).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise ToolError(f"path escapes the workspace: {relative}") from exc
        return candidate

    def _display(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def list_files(self, path: str = ".", limit: int = 200) -> str:
        start = self._path(path)
        if not start.exists():
            raise ToolError(f"path does not exist: {path}")
        if start.is_file():
            return self._display(start)
        found: list[str] = []
        for current, dirs, files in os.walk(start):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                if name.endswith(".pyc"):
                    continue
                found.append(self._display(Path(current) / name))
                if len(found) >= limit:
                    return "\n".join(found) + f"\n… truncated at {limit} files"
        return "\n".join(found) if found else "(empty directory)"

    def read_file(self, path: str, start_line: int = 1, end_line: int | None = None) -> str:
        file = self._path(path)
        if not file.is_file():
            raise ToolError(f"not a file: {path}")
        try:
            lines = file.read_text(encoding="utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise ToolError(f"file is not valid UTF-8 text: {path}") from exc
        start = max(1, int(start_line))
        end = len(lines) if end_line is None else min(len(lines), int(end_line))
        end = min(end, start + 399)  # cap one read to 400 lines
        if start > end:
            raise ToolError(f"invalid line range: {start}-{end}")
        return "\n".join(f"{number:4d}: {lines[number - 1]}" for number in range(start, end + 1))

    def write_file(self, path: str, content: str) -> str:
        file = self._path(path)
        if file.exists() and file.is_dir():
            raise ToolError(f"path is a directory: {path}")
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding="utf-8", newline="\n")
        return f"Wrote {len(content)} characters to {self._display(file)}"

    def replace_in_file(self, path: str, old: str, new: str) -> str:
        file = self._path(path)
        if not file.is_file():
            raise ToolError(f"not a file: {path}")
        if not old:
            raise ToolError("old text must not be empty")
        text = file.read_text(encoding="utf-8")
        occurrences = text.count(old)
        if occurrences == 0:
            raise ToolError("old text was not found; read the file again before editing")
        if occurrences > 1:
            raise ToolError(f"old text occurs {occurrences} times; include more context to make the edit unique")
        file.write_text(text.replace(old, new, 1), encoding="utf-8", newline="\n")
        return f"Replaced one occurrence in {self._display(file)}"

    def run_command(self, command: str, timeout: int | None = None) -> str:
        if not isinstance(command, str) or not command.strip():
            raise ToolError("command must be a non-empty string")
        seconds = max(1, min(int(timeout or self.timeout), 120))
        env = os.environ.copy()
        env.setdefault("PYTHONIOENCODING", "utf-8")
        try:
            completed = subprocess.run(command, cwd=str(self.root), shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=seconds, env=env)
        except subprocess.TimeoutExpired:
            return f"exit_code: TIMEOUT after {seconds}s\ncommand: {command}"
        output = f"exit_code: {completed.returncode}\ncommand: {command}\nstdout:\n{completed.stdout}\nstderr:\n{completed.stderr}"
        if len(output) > self.max_output:
            output = output[: self.max_output] + f"\n… truncated at {self.max_output} characters"
        return output

    def specs(self) -> list[dict[str, Any]]:
        def function(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
            return {"type": "function", "function": {"name": name, "description": description, "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}}
        return [
            function("list_files", "List files inside the workspace, recursively, skipping dependency/cache folders.", {"path": {"type": "string", "description": "Relative directory or file path."}, "limit": {"type": "integer"}}, []),
            function("read_file", "Read a UTF-8 text file with line numbers.", {"path": {"type": "string"}, "start_line": {"type": "integer"}, "end_line": {"type": "integer"}}, ["path"]),
            function("write_file", "Create or overwrite a workspace text file. Requires approval.", {"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
            function("replace_in_file", "Replace exactly one unique occurrence of old text in a workspace file. Requires approval.", {"path": {"type": "string"}, "old": {"type": "string"}, "new": {"type": "string"}}, ["path", "old", "new"]),
            function("run_command", "Run a shell command in the workspace, with timeout and output limits. Requires approval.", {"command": {"type": "string"}, "timeout": {"type": "integer"}}, ["command"]),
        ]

    def call(self, name: str, arguments: dict[str, Any]) -> str:
        if name not in {"list_files", "read_file", "write_file", "replace_in_file", "run_command"}:
            return f"ERROR: unknown tool {name!r}. Available: list_files, read_file, write_file, replace_in_file, run_command."
        if name in MUTATING_TOOLS and not self.approve(name, arguments):
            return f"DENIED: the user did not approve {name}. Do not retry with hidden workarounds; ask for permission or choose another approach."
        try:
            method = getattr(self, name)
            return method(**arguments)
        except ToolError as exc:
            return f"ERROR: {exc}"
        except (TypeError, ValueError) as exc:
            return f"ERROR: invalid arguments for {name}: {exc}"
        except Exception as exc:  # keep the loop alive; the model gets the real error text
            return f"ERROR: {type(exc).__name__}: {exc}"

