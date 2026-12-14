---
trigger: always_on
description: Android Agent Harness v2 rules — fail-closed guard, ordered Orchestrator-native pipeline, and strict code compliance.
---
<!-- managed-by: android-agent-harness -->

# Android Agent Harness Rules (v2)

## Execution Model

- Plan, research, delegate, and batch MCP calls natively via host runtime (no v1 state machines).
- `.agents/hooks.json` runs `SessionStart`/compaction `PreInvocation` (`session_start_context.py`) and stateless `PreToolUse` (`pre_tool_safety.py`) on shell/file writes only (reads/MCP = 0 ms).
- **Context budget (5+ files/mocks/specs):** Trust `SessionStart` anchor (don't dump `developer-instructions.json`/`decision-log.md`); offload heavy reads to `research` (`flash`, `<=120L`) or `graph`/`context`.

## Mandatory Delivery Pipeline (Run in Order)

**Delta Scope:** Skip for Q&A, docs, or companion-only edits. Scope tiers & gates strictly to **this task's delta** (never re-audit unrelated files). Never run raw `./gradlew`; use `python .agents/harness.py`:

1. **Static gate (0 tokens):** `python .agents/harness.py check` (`--staged`/`--all`). Fix issues before compiling.
2. **Compile & tests (0 tokens):** `python .agents/harness.py test --impacted` (or `test --all`/`compile`/`gradle <tasks>` on shared edits). **Fresh Evidence:** Never claim done/pass/fixed without fresh exit-0 output this turn (no "should pass", stale runs, or uncompiled code).
3. **Parallel Quality Audit (after compile & tests pass):**
   - **Independent Diff Review** against `developer-instructions.json`, `project-notes.md`, `.agents/skills/android-code-review/SKILL.md` (pass delta paths + `git diff` summary):
     - `1-2` delta files: focused self-review.
     - `3-10` delta files: **mandatory** `research` (`flash`) subagent (1 reviewer, 5 lenses; defer to `qa-tester` (`flash`) if Company OS active).
     - `>10` delta files or clinical/security/contract edits: **2 parallel** `research` (`flash`) subagents (A: Lenses 1-3 bugs/arch/security; B: Lenses 4-5 UI/DS/previews/strings/tests).
   - **Visual UI Check (Compose UI delta only):** Run AFTER compile/test & IN PARALLEL with `research` (never concurrently with Gradle `test`/`device`). Render `@Preview` PNGs (`android-ui list` -> `render --fqn <PreviewFqn>`, Light/Dark & RTL) and inspect via `read_file` (skip cleanly if `android-ui capabilities --json` is unavailable).
4. **Fix, Re-verify & Device:** Verify findings before patching `BLOCKER`/`MAJOR` (after 2 failed fixes on one bug, STOP & question architecture). Re-run `check` + `test --impacted` (+ changed `@Preview`s); max 1 re-review on 3+ fixed files. If `device status` connected, run `device install-start --build` + `debug` (never start emulator/fail disconnected).
- **Extras (on request only — never run phone E2E unprompted):** `doctor` | `health` (Lint/Detekt) | `pre-commit --install` | `assemble` | `qa` / `e2e` / `maestro` / `roborazzi` / `android-inspect`.
- **Session handoff:** Update `.agents/project-context/HANDOFF.md` (and `current-status.md` on milestones) via `harness.py context memory-write` before ending a multi-step session.

## Strict Code & Security Rules

- **Project rules verbatim:** Enforce every `ACTIVE` directive in `developer-instructions.json` (DS tokens/grouped lists, `@Preview` on every new/edited visual Composable & section, MVI, clinical guards, Start/End RTL).
- **Clean Kotlin:** Modular files (`<= 450` lines target; new `> 650` fail `check`), zero hardcoded UI strings (`values/` + `values-ar/` parity; single `%` in Compose `composeResources/**/strings.xml`), unify constants, keep `commonMain`/domain free of Android imports, check callers (`graph --blast-radius`) on shared edits.
- **Concurrency & Secrets:** Structured coroutines, never swallow `CancellationException`, immutable UI state (`collectAsStateWithLifecycle`), stable `LazyColumn` keys, no main-thread I/O; never read/commit secrets or run destructive Git/ADB; ask before `git commit`/`push` in mobile repos.
