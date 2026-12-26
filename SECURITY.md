# Security model

HarnessCraft is a teaching harness, not a hardened agent runtime.

## What is enforced

- **Workspace guard:** file tool paths are resolved and checked to remain inside the workspace root. `../` escapes are rejected.
- **Approval gate:** `write_file`, `replace_in_file` and `run_command` are denied by default unless an approval callback returns true.
- **Explicit warning for auto-approval:** CLI `--yes` exists for disposable test workspaces only.
- **Limits:** model steps are capped; command timeout is capped; tool output is truncated.
- **No secrets in transcripts:** the API key is read from the environment and never added to messages.

## What is not enforced

- **No OS sandbox.** An approved `run_command` runs with your full user privileges. A malicious prompt or mistaken approval can delete or read anything your user can.
- **No network isolation.** Code run by the shell command can reach the network.
- **No malware scanning.** Only run the harness on workspaces you trust.
- **No protection from prompt injection** inside files the agent reads.

For real use with untrusted repositories, run the harness in a disposable VM, container or OS account with limited privileges and take a snapshot first. Do not enable `--yes` on a primary work machine or a repository containing credentials.

Report security issues privately via GitHub's security advisory feature on this repository rather than opening a public issue with exploit details.

