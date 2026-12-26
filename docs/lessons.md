# Five lessons in one small harness

These exercises take about 30–60 minutes each. Run `python -m unittest discover -s tests -v` after each change.

## 1. The loop is the product

Run the offline demo and open `examples/demo-transcript.json`.

- Find the first assistant message with `tool_calls`. Why is `content` empty but the call still valid?
- Find the `role=tool` message. Which `tool_call_id` connects it to the request?
- Why must the assistant message that requested tools be appended **before** the tool result?

Then read `harnesscraft/agent.py`. The core is a `for step in range(max_steps)` with two branches: continue with tools, or return a final answer.

**Exercise:** change the demo task string to something else. Does the scripted model still match? Why is a real model needed for a different task?

## 2. Tool results are data, not exceptions

Read `ToolBox.call` in `harnesscraft/tools.py` and `test_bad_tool_arguments_become_tool_error_not_crash` in the tests.

The model can send malformed JSON, a missing file, an unknown tool, a path escape, or a non-unique replacement. In every case the loop stays alive and the model receives text that starts with `ERROR:`.

**Exercise:** add a `count_lines(path)` tool:

1. Add a method to `ToolBox` returning the number of lines.
2. Add its JSON schema in `specs()`.
3. Allow it in `call()`.
4. Add one unit test for success and one for a missing file.

Is it read-only? If so it does not require approval. Why?

## 3. Permissions are architecture

`MUTATING_TOOLS` and the injected `approve` callback separate “the model asked” from “the harness did”.

**Exercise:** in a copy of the repo (not the original), remove `replace_in_file` from `MUTATING_TOOLS`, run a new test with an approval callback that always denies, and observe what changes. Then restore it. Why is “approval is enforced by the runner, not the prompt” a stronger property than asking the model to be careful?

Read `docs/architecture.md § Invariants` and the CLI `--yes` warning. The guard is not an OS sandbox; an approved shell command can do anything your user can. Discuss what a real sandbox would add.

## 4. Budgets make failure explicit

`Agent(max_steps=2)` with a model that only calls tools returns `AgentResult(status="max_steps")`. It does not hang and it does not pretend it completed.

**Exercise:** set `max_steps=1` in the demo and run it from Python. Which messages exist? What would a user-facing UI need to show so “not finished” is not confused with “finished”?

**Exercise 2:** lower `ToolBox(timeout=1)` and run a sleeping command. Where does the `TIMEOUT` text go? Why is returning it to the model better than crashing the process?

## 5. Provider adapters are thin

`OpenAICompatibleModel.complete` is one HTTP POST followed by extracting `choices[0].message`. The test starts a local `ThreadingHTTPServer`, captures the request, and verifies model, auth header and tool schema shape.

**Exercise:** define the three properties you would test in any new provider adapter (request shape, tool-call normalization, usable error text). Then add a timeout test.

Once this is comfortable, pick one missing capability from the README’s “not here” list and add it behind a test. Keep the core small.

