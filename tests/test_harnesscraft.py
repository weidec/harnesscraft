from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from harnesscraft.agent import Agent
from harnesscraft.demo import run_demo
from harnesscraft.models import ModelError, OpenAICompatibleModel, ScriptedModel
from harnesscraft.tools import ToolBox, ToolError


class ToolBoxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="harnesscraft-test-")
        self.root = Path(self.tmp.name)
        self.tools = ToolBox(self.root, approve=lambda _name, _args: True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_write_read_replace_and_list(self):
        self.tools.write_file("src/app.py", "value = 1\nprint(value)\n")
        self.assertIn("value = 1", self.tools.read_file("src/app.py"))
        self.assertIn("Replaced", self.tools.replace_in_file("src/app.py", "value = 1", "value = 2"))
        self.assertIn("value = 2", self.tools.read_file("src/app.py"))
        listing = self.tools.list_files()
        self.assertIn("src/app.py", listing)

    def test_path_traversal_is_blocked(self):
        outside = self.root.parent / "outside-harnesscraft-test.txt"
        with self.assertRaises(ToolError):
            self.tools.read_file("../outside-harnesscraft-test.txt")
        result = self.tools.call("read_file", {"path": "../outside-harnesscraft-test.txt"})
        self.assertTrue(result.startswith("ERROR:"))
        self.assertFalse(outside.exists())

    def test_non_unique_or_missing_replacement_fails(self):
        self.tools.write_file("a.txt", "same\nsame\n")
        self.assertTrue(self.tools.call("replace_in_file", {"path": "a.txt", "old": "same", "new": "x"}).startswith("ERROR:"))
        self.assertTrue(self.tools.call("replace_in_file", {"path": "a.txt", "old": "missing", "new": "x"}).startswith("ERROR:"))
        self.assertEqual("same\nsame\n", (self.root / "a.txt").read_text(encoding="utf-8"))

    def test_write_requires_approval(self):
        gated = ToolBox(self.root, approve=lambda _name, _args: False)
        result = gated.call("write_file", {"path": "blocked.txt", "content": "nope"})
        self.assertTrue(result.startswith("DENIED:"))
        self.assertFalse((self.root / "blocked.txt").exists())

    def test_unknown_tool_is_fed_back_as_error(self):
        self.assertTrue(self.tools.call("delete_everything", {}).startswith("ERROR: unknown tool"))

    def test_run_command_exit_code_and_timeout(self):
        result = self.tools.call("run_command", {"command": f'"{sys.executable}" -c "print(\'hello\')"'})
        self.assertIn("exit_code: 0", result)
        self.assertIn("hello", result)
        limited = ToolBox(self.root, approve=lambda _n, _a: True, timeout=1)
        self.assertIn("TIMEOUT", limited.call("run_command", {"command": f'"{sys.executable}" -c "import time; time.sleep(3)"', "timeout": 1}))


class AgentTests(unittest.TestCase):
    def test_offline_demo_finds_fixes_and_tests_bug(self):
        with tempfile.TemporaryDirectory(prefix="harnesscraft-demo-test-") as td:
            result = run_demo(Path(td))
            self.assertEqual("completed", result.status)
            self.assertIn("a + b", (Path(td) / "calc.py").read_text(encoding="utf-8"))
            self.assertIn("a + b", result.final)
            roles = [message["role"] for message in result.messages]
            self.assertEqual(["system", "user"], roles[:2])
            self.assertIn("tool", roles)
            self.assertEqual("assistant", roles[-1])
            self.assertTrue(any(m.get("tool_calls") for m in result.messages if m["role"] == "assistant"))
            tool_results = [m["content"] for m in result.messages if m["role"] == "tool"]
            self.assertTrue(any("exit_code: 0" in t for t in tool_results), tool_results)

    def test_max_steps_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            model = ScriptedModel([
                {"role": "assistant", "content": "", "tool_calls": [{"id": "1", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]},
                {"role": "assistant", "content": "", "tool_calls": [{"id": "2", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]},
            ])
            result = Agent(model, ToolBox(td), max_steps=2).run("inspect")
            self.assertEqual("max_steps", result.status)
            self.assertEqual(2, result.steps)
            self.assertTrue(result.final.startswith("Stopped after"))

    def test_bad_tool_arguments_become_tool_error_not_crash(self):
        with tempfile.TemporaryDirectory() as td:
            model = ScriptedModel([
                {"role": "assistant", "content": "", "tool_calls": [{"id": "bad", "type": "function", "function": {"name": "read_file", "arguments": "{not json"}}]},
                {"role": "assistant", "content": "I could not read the file because the arguments were invalid."},
            ])
            result = Agent(model, ToolBox(td), max_steps=3).run("read")
            self.assertEqual("completed", result.status)
            self.assertTrue(result.messages[3]["content"].startswith("ERROR: tool arguments"))


class OpenAICompatibleModelTests(unittest.TestCase):
    def test_request_and_response_shape(self):
        captured = {}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                captured["path"] = self.path
                captured["auth"] = self.headers.get("Authorization")
                length = int(self.headers.get("Content-Length", "0"))
                captured["body"] = json.loads(self.rfile.read(length))
                payload = {"choices": [{"message": {"role": "assistant", "content": "ready", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "list_files", "arguments": "{}"}}]}}]}
                raw = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            model = OpenAICompatibleModel(base_url=f"http://127.0.0.1:{server.server_port}/v1", model="test-model", api_key="test-key")
            tools = ToolBox(".").specs()
            message = model.complete([{"role": "user", "content": "hi"}], tools)
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual("/v1/chat/completions", captured["path"])
        self.assertEqual("Bearer test-key", captured["auth"])
        self.assertEqual("test-model", captured["body"]["model"])
        self.assertFalse(captured["body"]["stream"])
        self.assertEqual("list_files", captured["body"]["tools"][0]["function"]["name"])
        self.assertEqual("ready", message["content"])
        self.assertEqual("list_files", message["tool_calls"][0]["function"]["name"])

    def test_unreachable_endpoint_is_model_error(self):
        model = OpenAICompatibleModel(base_url="http://127.0.0.1:9/v1", model="x", timeout=1)
        with self.assertRaises(ModelError):
            model.complete([{"role": "user", "content": "hi"}], [])


if __name__ == "__main__":
    unittest.main()
