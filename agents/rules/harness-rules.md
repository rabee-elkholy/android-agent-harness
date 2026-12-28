---
trigger: always_on
description: Android Agent Harness v2 rules — fail-closed guard, ordered pipeline, and strict code compliance.
---
<!-- managed-by: android-agent-harness -->

# Android Agent Harness Rules (v2)

## Execution Model

- Works directly in single-model sessions (Neon) or w/ subagents (`research`/`qa-tester`); pick Model+effort (`inherit`, never force `flash`) and batch MCP natively.
- `.agents/hooks.json` runs `SessionStart`/`PreInvocation` & stateless `PreToolUse` (`pre_tool_safety.py`) on writes/shell only (reads/MCP = 0 ms).
- **Context & Media Hygiene:** Trust `SessionStart` anchor; offload heavy reads to `research` (`<=120L`). **Never `read_file` PNGs in main chat** (prevents Base64 re-upload bloat): delegate PNG checks (`ui-map` full-res w/ `high` res on tall screens, `montage`, `e2e`) to `research`/`qa-tester` returning text findings. Verify backend on real data before mobile.

## Mandatory Delivery Pipeline (Run in Order)

**Delta Scope:** Skip for Q&A/docs/companion edits. Scope to **this task's delta**. Never run raw `./gradlew` or `gradle -D`; use `python .agents/harness.py`:

0. **Skills, UI & Pre-Plan Audit (BEFORE planning/coding):** Check `.agents/skills/` (+ host), `.agents/rules/`, & `DESIGN.md`; **declare used skills/rules in your plan** & `read_file` each first. On UI edits, run `ui-map query --find`/`--links` & delegate PNG checks to `research`. Before Draft 1 of non-trivial plans, run **1 adversarial `research` 6-boundary audit** (`file:line`): Build/R8, SQL/GDPR, Real Data, Cache/CORS/Links, Skills/`ui-map`, DRY.
1. **Static gate (0 tokens):** `python .agents/harness.py check` (`--staged`/`--all`; auto-syncs `ui-map` on UI edits). Fix first.
2. **Compile & tests (0 tokens):** On Windows, start `gradle --warm-daemon` (`IsDaemon=true`; 4h). Iterate `<=8` Kotlin files/slice via `compile` or `gradle <task> --tests "*Class*"`, then `test --impacted` (+ `assembleDebug`). Verify DTO/catalog keys & constants vs **real fixtures/live dev** (not mocks). **Fresh Evidence:** exit-0 this turn.
3. **Quality Audit & Visual Diff (after tests pass):**
   - **Diff Review** (`developer-instructions.json`, `project-notes.md`, `android-code-review/SKILL.md`): `1-2` files = self; `3-10` = `research` (or `qa-tester`); `>10` or clinical/security/contract = 2 parallel `research` (A: logic/contracts/security; B: UI/RTL/previews/tests + PNG audit).
   - **UI Map Diff (UI delta):** Run `ui-map sync` (`--resume`/`--modes`) -> `ui-map diff --montage` (else `android-ui`); inspect updated PNGs via `research`/`qa-tester` (`high` res on tall screens; never parallel w/ Gradle).
4. **Fix, Device & Closure (STRICT ORDER):** Patch `BLOCKER`/`MAJOR` (2 failed fixes -> STOP), re-run `check` + `test --impacted`. If `device status` connected: `device install-start --build` + `debug`; if PO lock/spec mandates phone QA (or Gear 2), run `qa-tester` or ask/run `phone-e2e` **before** claiming done (else E2E on request only). **Update `HANDOFF.md` & spec `[x]` LAST — after all gates PASS.**
- **Extras:** `doctor` | `health` | `pre-commit --install` | `assemble` | `ui-map` | `qa` / `e2e` / `maestro` / `roborazzi` / `android-inspect`.

## Strict Code & Security Rules

- **Project rules:** Enforce `ACTIVE` directives in `developer-instructions.json` (DS tokens, `@Preview` on visual Composables, MVI, clinical guards, RTL).
- **Clean Kotlin & SOLID:** Modular files (`<= 450L`, new `> 650L` fail `check`), search before building (Rule-of-3 vs YAGNI), zero hardcoded UI strings (`values/`+`values-ar/`; single `%` in `composeResources`), unify constants, no Android imports in `commonMain`/domain, check callers (`graph`/`ui-map query --links`).
- **Scale, Concurrency & Secrets:** Bounded/paginated/indexed queries, structured coroutines (rethrow `CancellationException`), `collectAsStateWithLifecycle`, stable `LazyColumn` keys, no main-thread I/O; never leak secrets or run destructive Git/ADB; ask before `git commit`/`push`.
