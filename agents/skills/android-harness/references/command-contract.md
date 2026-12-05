# Android Agent Harness — Public Command Contract

> **Core Invariant**: During normal Android application tasks, installed harness engine source under `.agents/scripts/**` is an implementation detail. Do not inspect or recursively read harness Python implementation before executing a documented harness command. Use this documented public command contract and its output directly.

Companion modular references:
- [Context, Graph & PM Tracker Commands](./commands-context-and-pm.md)
- [Execution Mode, Symbol Surgery, UI Diagnostics & Web-Relay Commands](./commands-execution-and-web-relay.md)

## 1. Discovery, Classification & Policy
```bash
python .agents/harness.py graph --feature <feature_name> --json
python .agents/harness.py graph --find <SymbolName> --json
python .agents/harness.py task-context --file <path> --json   # repeat --file or --symbol up to 8
python .agents/scripts/project_graph.py --feature <feature_name>
python .agents/harness.py policy --json
```
- `draft`/`revise` classify declared scope automatically; `prepare-verification` classifies the actual diff and freezes immutable policy (`surfaces`: affected surfaces, `severity`: `LOW`|`MEDIUM`|`HIGH`|`CRITICAL`, `reviewers`: routed roles, `gates`: deterministic checks). `UNKNOWN` surfaces require explicit file inclusion in `--expected-files` (`APPROVED_PLAN_FILES`, reviewed at `T2+`). Do not inspect `project_graph.py` or policy scripts before execution.

## 2. Task Lifecycle (`DRAFT` -> `IMPLEMENTING` -> `VERIFYING` -> `READY_FOR_DELIVERY` -> `DELIVERED`)
```bash
# 1. Draft plan (--planning-depth BOUNDED default | ARCHITECTURAL; --expected-surfaces optional/auto-inferred)
python .agents/harness.py task draft --repo . --task-id <id> --outcome "<outcome>" \
  --kind <AUTO|BUG|FEATURE|REFACTOR|CONFLICT> --planning-depth <BOUNDED|ARCHITECTURAL> \
  --expected-files "<paths>" [--expected-surfaces "<COMPOSE_UI,MANIFEST_PERMISSION,ROOM_SCHEMA,SECURITY,...>"] \
  [--expected-modules "<modules>"] [--architecture-intent <EXISTING_CHANGE|NEW_SCREEN|NEW_FEATURE|REFACTOR|MIGRATION>] \
  [--test-strategy "<tests>"] [--approach "<how>"] [--device-strategy "<checks>"] [--risks "<risks>"] [--external-write zoho_sprints] \
  [--phase "p1:Title 1" --phase "p2:Title 2" | --phases "p1:Title 1;p2:Title 2"]

# 2. Express 1-2 file T0/T1 quick-start (auto-falls back to AWAITING_DEVELOPER_APPROVAL on T2+)
python .agents/harness.py task quick-start --repo . --outcome "<goal>" --files "<1-2 paths>" --source conversation --proof-reference "<request>"

# 3. Approve plan (atomically enters IMPLEMENTING; `harness.py task begin` is legacy idempotent compatibility only)
python .agents/harness.py task approve --repo . --task-id <id> --source conversation --proof-reference "<reply>" --enforcement-tier RULE_ENFORCED --plan-hash <hash from PLAN_HASH>

# 4. Revise, clarify, reserve scope, or cancel
python .agents/harness.py task revise --repo . --task-id <id> [changed flags] [--material-change-reason "<expansion>"]
python .agents/harness.py task plan-note --task-id <id> --text "<english>" --source conversation --proof-reference "<words>"
python .agents/harness.py task change-decision --task-id <id> --mode <extend-scope|accept-edits|review-edits> --file <path> --reason "<why>"
python .agents/harness.py task cancel --repo . --task-id <id> --source conversation --proof-reference "<developer words>"

# 5. Checkpoint phases, run consecutive gates, resume, verify, complete, and deliver
python .agents/harness.py task checkpoint-phase --repo . --task-id <id> [--advance-all-ready]
python .agents/harness.py verify-steps --task-id <id> --host antigravity
python .agents/harness.py task prepare-verification --repo . --task-id <id> --host antigravity
python .agents/harness.py task resume --repo . --task-id <id> [--reopen]
python .agents/harness.py task verify --repo . --task-id <id>
python .agents/harness.py task complete --repo . --task-id <id>
python .agents/harness.py task ship --repo . --task-id <id> --host antigravity
python .agents/harness.py task deliver --repo . --task-id <id>
```
- **Material Drift**: When `prepare-verification` reports `PLAN_REVISION_REQUIRED`, run `harness.py task revise` (never re-`draft`).
- **Recovery**: `task begin-next-phase --task-id <id>`, `task recover-active --task-id <id>`, `task recover-stale`.

## 3. Preflight, Unit Tests, Review Protocol V2 & Device Gates
```bash
# Preflight & standalone checks
python .agents/harness.py preflight                      # engine: preflight.py / preflight_check.py
python .agents/scripts/check_strings.py
python .agents/scripts/fast_kt_lint.py
python .agents/scripts/room_guard.py

# Unit tests gate (run_tests_gate.py)
python .agents/harness.py test --record-start            # before first edit when untouched tests fail
python .agents/harness.py test --capture-red             # BUG tasks before touching production files
python .agents/harness.py test                           # GREEN unit-test gate

# Specialist reviews (review_package.py / record_review.py)
python .agents/harness.py review package --task-id <id>
python .agents/harness.py review complete --task <id> --reviewer <role> --execution-id <convId>
python .agents/harness.py review complete-all --task <id>
python .agents/harness.py phase-review complete-all --task-id <id> --phase-id <phase>
python .agents/harness.py review finalize --task <id>
python .agents/harness.py task validate-finding --task-id <id> --finding-id <fid> --status <CONFIRMED|FALSE_POSITIVE|NEEDS_CONTEXT|NOT_REPRODUCIBLE> --reason "<why>"
python .agents/harness.py task review-budget --task-id <id> [--limit 12..100] --source conversation --proof-reference "<phrase>"
python .agents/harness.py task approve-sensitive --task-id <id> --source conversation --proof-reference "<phrase>" --enforcement-tier RULE_ENFORCED

# Assemble, device deployment & doctor (run_gradle_task.py / run_device.py)
python .agents/harness.py compile
python .agents/harness.py assemble
python .agents/scripts/run_device.py status
python .agents/harness.py device install-start [--build] [--allow-downgrade]
python .agents/harness.py device signoff --task-id <id> --verdict PASS --source conversation --proof-reference "<answer>"
python .agents/harness.py device skip-validation --task-id <id> --source conversation --proof-reference "<phrase>"
python .agents/harness.py doctor
```
- **Zero-Polling Invariant**: Never poll background tasks or subagents with `manage_subagents`, `manage_task`, or `schedule`. Wait for `run_device.py install-start` exit code `0` before presenting the mobile walkthrough.

## 4. Failure Escape Hatch (4 Allowed Exceptions)
Do not inspect `.agents/scripts/**` during normal work unless: (1) a documented command **fails unexpectedly**, (2) output **violates the documented contract**, (3) **Doctor reports** corruption/inconsistency, or (4) **explicit developer request**.

## 5. Canonical Command Catalog

| Step | Canonical Command | Purpose |
| :--- | :--- | :--- |
| **Discovery & Context** | `python .agents/harness.py task-context --file <path> --json` / `graph --feature <name> --json` / `context instruct "<rule>" --scope <SCOPE> --source conversation --proof-reference "<phrase>" [--entry "SCOPE :: rule"]` | Graph slice, discovery receipt, and scoped rules |
| **Exec Mode & Web** | `python .agents/harness.py execution-mode show --files <csv> --json` / `web-pack [--retry-failure]` / `web-apply --source conversation --proof-reference "<phrase>"` | Heavy-task mode check and optional Web-Relay |
| **Draft & Approve** | `python .agents/harness.py task draft --repo . --task-id <id> --outcome "..." --kind <KIND> --expected-files <paths> [--phase "p1:Title"]` -> `task approve --repo . --task-id <id> --plan-hash <hash> --source conversation --proof-reference "<reply>"` | Hash-bound plan registration and approval |
| **Verify & Review** | `python .agents/harness.py verify-steps --task-id <id> --host antigravity` / `review complete-all --task <id>` / `task ship --task-id <id> --host antigravity` | Consecutive deterministic gates and V2 review completion |
| **Device & Health** | `python .agents/harness.py device install-start --build` / `device signoff` / `doctor` / `commands [--filter <kw>]` | APK install, walkthrough sign-off, and health diagnostics |
