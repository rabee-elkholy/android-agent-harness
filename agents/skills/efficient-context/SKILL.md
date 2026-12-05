---
name: efficient-context
description: Minimizes token and KV-cache burn using batched `task-context` resolution, symbol-level AST reads, parallel Hydrogen scout subagents, and seamless `task bridge` handoffs. Don't use for single-file trivial edits already loaded in context.
version: 1.6.0
kernel-major: 1
---

# Efficient Context, KV-Cache & Smart Bridge (`/efficient-context`)

## 1. Batched Graph & Delta Context (`task-context`)
- Batch up to 8 known targets in a single call: `python .agents/harness.py task-context --file <p1> --file <p2> --json` (or `--symbol <s1> --symbol <s2>`).
- Read `shared_context_refs` + `shared_context` from the SUMMARY JSON without re-querying; pass `--full` only when truncated neighbor/test lists are required, and `--since <context_digest>` within live turns.
- On files exceeding `350` lines, run `python .agents/harness.py symbol outline --file <path>` and `symbol read --file <path> --symbol <Class.member>` instead of full-file reads. Never paginate `.system_generated/steps/*/output.txt` or `build/**` via `ByteOffset` (use `pm find-item` or `dep-inspect`).

## 2. Parallel Scout Offloading & Anti-Reread
- For `4+` files or unfamiliar flows, dispatch `1–3` parallel `harness-scout-agent` subagents (`Workspace = "inherit"`, `Model = "flash"` unconditionally unless explicit `inherit` is configured).
- Never re-run `graph` or re-read files already summarized by scouts or reviewers (`<= 3` surgical `<= 200`-line gap checks).

## 3. Seamless Context Bridge (`task bridge`)
- Execute `python .agents/harness.py task bridge --save` / `task continue` automatically on the developer's behalf when rotating long sessions — never ask the developer to run raw bridge CLI commands.
