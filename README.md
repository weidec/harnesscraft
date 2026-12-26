# HarnessCraft

**A coding-agent harness small enough to read in one sitting — and real enough to fix a bug.**

Most “build Claude Code from scratch” material is either a high-level article or a large framework. HarnessCraft is a different bet: **one small, dependency-free Python core with deterministic, offline tests for every mechanism that matters.**

No SDK. No framework. No API key needed for the demo.

```bash
python -m harnesscraft demo
```

The demo starts a scripted model, gives it a tiny workspace with a failing unit test, and watches it:

```text
[tool #1] list_files({})
calc.py
test_calc.py

[tool #2] read_file({"path": "calc.py"})
return a - b          ← here is the bug

[tool #3] replace_in_file({"path": "calc.py", ...})
Replaced one occurrence in calc.py

[tool #4] run_command({"command": "<python> -m unittest -q"})
exit_code: 0
Ran 1 test … OK

[assistant #5] Fixed add() in calc.py: it returned a - b; it now returns a + b.
Verified by running the unit tests with exit code 0.
```

Real files. Real subprocess. Real loop. The model is scripted only so the demo runs offline and deterministically; swap in any OpenAI-compatible model with one flag.

## Why this exists

The 2026 GitHub charts are full of two things: **“build your own X”** and **AI coding agents/harness**. Existing harness courses are valuable, but it is still surprisingly hard to find a tiny executable reference you can audit line by line.

HarnessCraft keeps the core boring on purpose:

- a real OpenAI-compatible HTTP client (no SDK),
- five tools with JSON schemas and a workspace path guard,
- explicit approval gates for every mutating action,
- tool errors returned to the model instead of crashing the loop,
- a hard step budget and clear termination states,
- output limits and command timeouts,
- replayable JSON transcripts,
- an offline scripted model for teaching and tests,
- 11 tests, including a real end-to-end bug fix.

The entire harness package is a handful of Python files. Read it in one sitting, then change it.

## Run a real model

Any OpenAI-compatible `/chat/completions` endpoint works: Ollama, llama.cpp server, vLLM, LiteLLM, or a hosted compatible gateway.

```bash
# 1. optional: use a local model with Ollama (default base URL is already http://127.0.0.1:11434/v1)
ollama pull qwen2.5-coder:7b

# 2. inspect before asking for edits
python -m harnesscraft tools

# 3. run a task in a disposable workspace copy
python -m harnesscraft run "Find failing tests, fix the smallest real bug, then run the tests." \
  --workspace ./my-project-copy \
  --model qwen2.5-coder:7b \
  --max-steps 10 \
  --transcript ./transcript.json
```

For a hosted endpoint, pass `--base-url` and `--model`, and put the key in an environment variable — never in a file you commit:

```bash
export HARNESSCRAFT_API_KEY="..."
python -m harnesscraft run "Fix the bug in calc.py" --workspace ./copy --base-url https://your-provider/v1 --model your-model --yes
```

`--yes` auto-approves writes and shell commands. **Only use it inside a disposable workspace you trust.** Without `--yes`, the CLI pauses for approval before every `write_file`, `replace_in_file` or `run_command`.

## Loop in one picture

```mermaid
sequenceDiagram
    participant U as You
    participant A as Agent loop
    participant M as Model
    participant T as ToolBox
    U->>A: task + system rules
    loop up to max_steps
        A->>M: messages + tool schemas
        alt assistant requests tools
            M-->>A: assistant message with tool_calls
            loop each tool call
                A->>T: validate + approval + execute
                T-->>A: text result (or ERROR / DENIED)
                A->>A: append role=tool message
            end
        else final answer
            M-->>A: assistant content
            A-->>U: AgentResult(completed)
        end
    end
    A-->>U: AgentResult(max_steps) if budget is exhausted
```

The code is split the same way:

| File | Responsibility |
|---|---|
| [`harnesscraft/agent.py`](harnesscraft/agent.py) | The loop, message protocol, step budget, transcript |
| [`harnesscraft/tools.py`](harnesscraft/tools.py) | Five tools, schemas, path guard, approval, limits |
| [`harnesscraft/models.py`](harnesscraft/models.py) | OpenAI-compatible client + scripted model |
| [`harnesscraft/cli.py`](harnesscraft/cli.py) | `demo`, `run`, `tools` commands |
| [`harnesscraft/demo.py`](harnesscraft/demo.py) | Offline bug-fix scenario |

## Tools

| Tool | Mutates? | Approval | Notes |
|---|---|---|---|
| `list_files` | no | no | Skips `.git`, dependency and cache folders |
| `read_file` | no | no | Line-numbered, capped range, UTF-8 only |
| `write_file` | yes | required | Creates parent directories inside workspace |
| `replace_in_file` | yes | required | Requires a unique old-text match; refuses ambiguous edits |
| `run_command` | yes | required | Shell command in workspace, timeout ≤ 120 s, truncated output |

The path guard prevents `../` escapes. It is **not an OS-level sandbox**: an approved shell command runs with your user permissions. That is why mutating tools require approval and why `--yes` is only for disposable test workspaces. See [SECURITY.md](SECURITY.md).

## Tests

```bash
python -m unittest discover -s tests -v
```

What the 11 tests cover:

- read/write/replace/list happy path;
- path traversal rejection;
- non-unique and missing replacements;
- approval denial leaves the file untouched;
- unknown tools become model-visible errors;
- command exit code, timeout and truncation;
- a full offline scripted-model run that edits `calc.py` and passes a real unit test;
- max-step termination;
- malformed tool arguments do not crash the loop;
- OpenAI-compatible request shape, auth header, and response parsing against a local HTTP server;
- unreachable endpoint becomes a clear `ModelError`.

The sanitized transcript from the real offline run is in [`examples/demo-transcript.json`](examples/demo-transcript.json).

## Lessons: make it yours

Read [docs/lessons.md](docs/lessons.md) for five short exercises with the exact files to change:

1. **The loop is the product** — trace one task through message roles.
2. **Tool results are data, not magic** — add a tool and understand error feedback.
3. **Permissions are part of the architecture** — remove an approval gate and observe the consequence.
4. **Budgets and termination** — make the model loop forever and watch `max_steps` stop it.
5. **Provider adapter** — point the same harness at any compatible endpoint.

For the invariants and wire format, read [docs/architecture.md](docs/architecture.md).

## Companion tools

Five small tools built around the same message format and safety model:

| Tool | What it does |
|---|---|
| [MockPilot](https://github.com/weidec/mockpilot) | Deterministic, OpenAI-compatible mock model server for agent tests |
| [HarnessGate](https://github.com/weidec/harnessgate) | Policy-as-code approval gates for tool calls (`approve=gate.as_approval()`) |
| [TraceScope](https://github.com/weidec/tracescope) | Validate and explain transcripts; catches orphan tool calls and broken pairing |
| [ContextCrunch](https://github.com/weidec/contextcrunch) | Prune old context without splitting assistant tool calls from their results |
| [SkillSentinel](https://github.com/weidec/skillsentinel) | Static quality/safety audit for Agent Skills |

## What is deliberately not here

This is a first-principles core, not a production agent. Not yet included: streaming, context compaction, MCP, subagents, a sandbox/container runtime, rich diff patches, code indexing, or a GUI. Those are intentionally separate exercises; the point is that you can understand every line before adding them.

## Development

```bash
python -m pip install -e .
harnesscraft demo
python -m unittest discover -s tests -v
```

Requires Python 3.10+. Zero runtime dependencies.

## License

MIT. Contributions and counterexamples welcome.
