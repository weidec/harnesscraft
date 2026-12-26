# Architecture and invariants

HarnessCraft is a synchronous ReAct loop over the OpenAI Chat Completions message schema. The scope is deliberately small so every mechanism can be (a) read and (b) tested without a live LLM.

## Wire format

Messages sent to the model:

```json
[
  {"role": "system", "content": "Rules for the agent"},
  {"role": "user", "content": "The task"},
  {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {"name": "read_file", "arguments": "{\"path\":\"calc.py\"}"}}]},
  {"role": "tool", "tool_call_id": "call_1", "content": "   1: def add(a, b):\n   2:     return a - b"}
]
```

The next completion either:

- has `tool_calls` → normalize each call, execute, append one `role=tool` message per call, and repeat; or
- has only `content` → stop with `status="completed"`.

Unknown tools, path escapes, missing files, ambiguous replacements, invalid JSON arguments and denied approvals all produce a **text result the model can read**. Tool failures do not raise out of the loop.

## Invariants

1. **The loop always terminates.** At most `max_steps` model calls. When exhausted, return `status="max_steps"`; never silently continue.
2. **Only the runner changes files.** The model emits data; `ToolBox.call` decides whether/how to execute it.
3. **Every mutating tool is approval-gated.** `MUTATING_TOOLS = {write_file, replace_in_file, run_command}`. Default approval is deny.
4. **Workspace containment is checked after resolving.** `ToolBox._path` resolves the candidate (including symlinks) and requires it to remain under the workspace root. This guard is not OS sandboxing and does not restrict the effects of an approved shell command.
5. **Outputs are bounded.** `read_file` caps at 400 lines per call; `run_command` caps at 120 seconds and 12,000 characters by default.
6. **The transcript is JSON.** `AgentResult.save` stores the task, model name, status, step count and messages. The API key is never placed in messages and therefore never written.
7. **The model can be fake.** `ScriptedModel` implements the same `complete(messages, tools)` interface as `OpenAICompatibleModel`, so the complete loop is deterministic under test.

## Tool return conventions

| Prefix / field | Meaning |
|---|---|
| `ERROR: ...` | The call was invalid or failed; the model should read the message and adapt |
| `DENIED: ...` | The user refused the approval; do not work around it |
| `exit_code: N` | Shell command finished; stdout/stderr follow |
| `exit_code: TIMEOUT ...` | Shell command exceeded its allowed depth |

## Minimal extension path

- **Add a tool:** add a method + JSON schema in `ToolBox.specs()` and add the name to the allow-list check in `ToolBox.call()`. Put it in `MUTATING_TOOLS` if it can change state.
- **Use another provider:** keep the OpenAI schema adapter in `models.py`; return a normalized assistant dict with optional `tool_calls`.
- **Add streaming:** consume SSE deltas, assemble complete tool-call JSON per call id, then feed the same normalized message into the loop. This is not implemented yet.
- **Reduce context:** add a policy before each model call that preserves system + recent tool results; never mutate the stored transcript. This is not implemented yet.

