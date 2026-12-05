---
name: web-relay
description: Offloads heavy multi-file planning or implementation (`web-pack` -> external AI chat -> `web-apply`) when opt-in Web-Relay mode is selected, preserving 100% local safety gates, Gradle builds, and Review Protocol V2. Don't use on normal local tasks unless `web` execution mode is active or explicitly requested by the developer.
version: 1.6.0
kernel-major: 1
disable-model-invocation: true
---

# Manual Stateless Web-Relay Bridge (`/web-relay`)

Ordinary tasks run locally (`normal`) without prompting. Use Web-Relay only when the developer selects `web-task` / `web-project` or explicitly asks for `web-pack`.

## 1. Mode Selection & Packing (`web-pack`)
1. When checking heavy-task eligibility (`10+` files, `80+ KB` code mass, `2+` phases), run `python .agents/harness.py execution-mode show --files <csv> [--surfaces <csv>] [--phases <N>] --json`, present the 3 choices (`normal-task`, `web-task`, `normal-project`) with approximate quota savings (`~60%-85%`) via `ask_question`, and record `execution-mode set --choice <choice> --source conversation --proof-reference "<words>"`.
2. Generate the self-contained bundle via `python .agents/harness.py web-pack [--task-id <id>] [--file <paths...>] [--prompt "<goal>"] [--feature <name>] [--dirty] [--add-files <paths...>] [--retry | --retry-failure] [--batch-size <N> | --all-in-one]`.
3. Instruct the developer to open a **NEW external AI chat** for each new task (reuse the **SAME external chat** only for sequential batches or `--retry-failure`).

## 2. Zero-Rewrite Apply & Local Verification (`web-apply`)
1. Stage incoming external replies in `.agents/state/web-relay/inbox/` (if pasted) and run `python .agents/harness.py web-apply --source conversation --proof-reference "<phrase>" [--task-id <id>] [--staged-phase] [--approve-sensitive]` **without `--file` first**.
2. Do not re-read applied files; run `python .agents/harness.py verify-steps --task-id <id> --host antigravity` immediately (on multi-line compile/test failure, pack delta context via `web-pack --task-id <id> --retry-failure` for the same external chat).
