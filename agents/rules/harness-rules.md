---
trigger: always_on
description: Android Agent Harness v2 rules — fail-closed guard, ordered pipeline, and strict code compliance.
---
<!-- managed-by: android-agent-harness -->

# Android Agent Harness Rules (v2)

## Execution Model

- Plan, research, delegate, batch MCP natively; main model picks explicit subagent Model+effort (or `inherit`) for accuracy (never force `flash`).
- `.agents/hooks.json` runs `SessionStart`/`PreInvocation` (`session_start_context.py`) & stateless `PreToolUse` (`pre_tool_safety.py`) on writes/shell only (reads/MCP = 0 ms).
- **Context budget (5+ files/mocks/specs):** Trust `SessionStart` anchor (don't dump `developer-instructions.json`/`decision-log.md`); offload heavy reads to `research` (`<=120L`) or `graph`/`context`.

## Mandatory Delivery Pipeline (Run in Order)

**Delta Scope:** Skip for Q&A/docs/companion-only edits. Scope gates to **this task's delta** (never re-audit unrelated files). Never run raw `./gradlew`; use `python .agents/harness.py`:

1. **Static gate (0 tokens):** `python .agents/harness.py check` (`--staged`/`--all`). Fix issues before compiling.
2. **Compile & tests (0 tokens):** On Windows multi-edit/`ui-map` sessions, start `gradle --warm-daemon` once (`IsDaemon=true`; 4h warm, auto-exits on idle). Never write `>8` Kotlin files blind: iterate per slice with `compile` or targeted `gradle <task> --tests "*Class*"`, then run `test --impacted` (or full tests + `assembleDebug`) once at end. **Fresh Evidence:** Never claim done/pass/fixed without fresh exit-0 output this turn.
3. **Parallel Quality Audit (after compile & tests pass):**
   - **Independent Diff Review** (`developer-instructions.json`, `project-notes.md`, `.agents/skills/android-code-review/SKILL.md`; pass delta paths + `git diff` summary):
     - `1-2` delta files: focused self-review.
     - `3-10` delta files: **mandatory** `research` subagent (1 reviewer, 5 lenses; defer to `qa-tester` if Company OS active).
     - `>10` delta files or clinical/security/contract edits: **2 parallel** `research` subagents (A: Lenses 1-3 bugs/arch/security; B: Lenses 4-5 UI/DS/previews/strings/tests).
   - **Visual UI Check (Compose delta only):** Run AFTER compile/test parallel with `research` (never with Gradle `test`/`device`). If `.agents/ui-map/` exists, run `ui-map sync` -> `ui-map diff --montage` (else `android-ui` Light/Dark+RTL) & inspect ONLY updated PNGs via `read_file`.
4. **Fix, Re-verify & Device:** Verify findings before patching `BLOCKER`/`MAJOR` (after 2 failed fixes on 1 bug, STOP & question architecture). Re-run `check` + `test --impacted` (+ changed `@Preview`s); max 1 re-review on 3+ fixed files. If `device status` connected, run `device install-start --build` + `debug` (never start emulator/fail disconnected).
- **Extras (on request only — never run E2E unprompted):** `doctor` | `health` | `pre-commit --install` | `assemble` | `ui-map` | `qa` / `e2e` / `maestro` / `roborazzi` / `android-inspect`.
- **Session handoff:** Update `.agents/project-context/HANDOFF.md` (`current-status.md` on milestones) via `harness.py context memory-write` before ending a multi-step session.

## Strict Code & Security Rules

- **Project rules:** Enforce `ACTIVE` directives in `developer-instructions.json` (DS tokens, `@Preview` on visual Composables, MVI, clinical guards, RTL).
- **Clean Kotlin & SOLID:** Modular files (`<= 450L`, new `> 650L` pure code excl. comments/imports/`@Preview` fail `check`), search before building (Rule-of-3 vs YAGNI), zero hardcoded UI strings (`values/` + `values-ar/`; single `%` in `composeResources`), unify constants, no Android imports in `commonMain`/domain, check callers (`graph --blast-radius`).
- **Scale, Concurrency & Secrets:** Bounded/paginated/indexed queries (no N+1), structured coroutines (rethrow `CancellationException`), `collectAsStateWithLifecycle`, stable `LazyColumn` keys, no main-thread I/O; never leak secrets or run destructive Git/ADB; ask before `git commit`/`push`.
