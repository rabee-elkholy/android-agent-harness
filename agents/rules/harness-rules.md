---
trigger: always_on
description: Android Agent Harness v2 rules — fail-closed guard, ordered Orchestrator-native pipeline, and strict code compliance.
---
<!-- managed-by: android-agent-harness -->

# Android Agent Harness Rules (v2)

## Execution Model

- Plan, research, delegate, and batch MCP calls natively via host runtime (no v1 state machines: `workflow.py`, `pm/`, `subagents/`, `current-run.json`).
- `.agents/hooks.json` runs `SessionStart` + cache-safe compaction-aware `PreInvocation` (`session_start_context.py`) and stateless `PreToolUse` (`pre_tool_safety.py`) **only on shell and file-mutation tools**. Reads, MCP, and browser calls bypass `PreToolUse` (0 ms).
- **Pre-code check (5+ files or arch/UI):** Read `.agents/project-context/developer-instructions.json` + `project-notes.md` and validate planned design before coding.

## Mandatory Delivery Pipeline (Run in Order)

**Skip & Delta Scope:** Skip for Q&A, research, docs-only, or companion-backend-only edits. Scope file-count tiers and gates strictly to **this task's delta** (never re-audit unrelated dirty files or restart from scratch on mid-task tweaks). Never run raw `./gradlew` or capture Gradle in shell variables; use `python .agents/harness.py`:

1. **Static gate (0 tokens):** `python .agents/harness.py check` (`--staged`/`--all`). Fix issues before compiling.
2. **Compile & tests (0 tokens):** `python .agents/harness.py test --impacted` (or `test --all`, `compile`, `gradle <tasks...>` on shared/multi-module edits). Never declare done or review uncompiled code.
3. **Parallel Quality Audit (after compile & tests pass):**
   - **Independent Diff Review** against `developer-instructions.json`, `project-notes.md`, `.agents/skills/android-code-review/SKILL.md` (pass delta paths + `git diff` summary since `research` is read-only):
     - `1-2` delta files: focused self-review.
     - `3-10` delta files: **mandatory** `research` subagent (1 reviewer, all 5 lenses — never self-review).
     - `>10` delta files or clinical/security/contract edits: **2 parallel** `research` subagents (A: Lenses 1-3 bugs/arch/security; B: Lenses 4-5 UI/DS/previews/strings/tests).
   - **Visual UI Check (Compose UI delta only):** Run AFTER compile/test & IN PARALLEL with `research` (never concurrently with Gradle `test`/`device`). Render `@Preview` PNGs (`android-ui list` -> `render --fqn <PreviewFqn>`, Light/Dark & RTL) and inspect via `read_file` (skip cleanly if `android-ui capabilities --json` is unavailable).
4. **Fix, Re-verify & Device:** Fix `BLOCKER`/`MAJOR`, re-run `check` + `test --impacted`; re-render only changed `@Preview`s if fixes touched Compose; max 1 delta re-review pass if fixes touch 3+ files. Check `device status`; if connected, run `device install-start --build` + `debug` (never start emulator or fail disconnected).
- **Extras (on request only — never run phone E2E unprompted):** `doctor` | `health` (Lint/Detekt) | `pre-commit --install` | `assemble` | `e2e` / `maestro` / `roborazzi` / `android-inspect`.

## Strict Code & Security Rules

- **Project rules verbatim:** Enforce every `ACTIVE` directive in `developer-instructions.json` (DS tokens/grouped lists, `@Preview` on every new/edited visual Composable & section, MVI, clinical guards, Start/End RTL).
- **Clean Kotlin:** Modular files (`<= 450` lines target; new `> 650` fail `check`), zero hardcoded UI strings (`values/` + `values-ar/` parity; single `%` in Compose `composeResources/**/strings.xml`), unify constants, keep `commonMain`/domain free of Android imports, check callers (`graph --blast-radius`) on shared edits.
- **Concurrency & Secrets:** Structured coroutines, never swallow `CancellationException`, immutable UI state (`collectAsStateWithLifecycle`), stable `LazyColumn` keys, no main-thread I/O; never read/commit secrets or run destructive Git/ADB; ask before `git commit`/`push` in mobile repos.
