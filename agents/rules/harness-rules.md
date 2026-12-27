---
trigger: always_on
description: Android Agent Harness v2 rules — fail-closed guard, ordered pipeline, and strict code compliance.
---
<!-- managed-by: android-agent-harness -->

# Android Agent Harness Rules (v2)

## Execution Model

- Works directly in single-model sessions (e.g., Gemini Neon) or w/ optional subagents (`research`/`qa-tester`); main model picks Model+effort (or `inherit`, never force `flash`) and batches MCP natively.
- `.agents/hooks.json` runs `SessionStart`/`PreInvocation` (`session_start_context.py`) & stateless `PreToolUse` (`pre_tool_safety.py`) on writes/shell only (reads/MCP = 0 ms).
- **Context Hygiene:** Trust `SessionStart` anchor; offload heavy reads to `research` (`<=120L`) or `graph`/`context`. Verify backend on real data before mobile (split chats only if needed).

## Mandatory Delivery Pipeline (Run in Order)

**Delta Scope:** Skip for Q&A/docs/companion-only edits. Scope gates to **this task's delta**. Never run raw `./gradlew` or hand-crafted `gradle -D`; use `python .agents/harness.py`:

0. **Skills, UI & Pre-Plan Audit (BEFORE planning/coding):** Check `.agents/skills/` (+ host), `.agents/rules/`, & `DESIGN.md`; **declare used skills/rules in your plan** & `read_file` each first. On UI edits, run `ui-map query --find`/`--links` & `read_file` target `.agents/ui-map/` PNGs. Before Draft 1 of non-trivial plans, run **1 adversarial `research` 6-boundary audit** (`file:line` proof): Build/Bundler/R8, SQL/Concurrency/GDPR, Real Data/Constants, Cache/CORS/DeepLinks, Skills/`ui-map`, DRY.
1. **Static gate (0 tokens):** `python .agents/harness.py check` (`--staged`/`--all`; auto-syncs `ui-map` on UI edits). Fix first.
2. **Compile & tests (0 tokens):** On Windows multi-edit/`ui-map`, start `gradle --warm-daemon` (`IsDaemon=true`; 4h). Iterate `<=8` Kotlin files/slice via `compile` or `gradle <task> --tests "*Class*"`, then `test --impacted` (+ `assembleDebug`). Verify DTO/catalog keys & constants vs **real fixtures/live dev** (not mocks alone). **Fresh Evidence:** exit-0 output this turn.
3. **Quality Audit & Visual Diff (after tests pass):**
   - **Diff Review** (`developer-instructions.json`, `project-notes.md`, `android-code-review/SKILL.md`): `1-2` files = self-review; `3-10` = `research` (5 lenses, or `qa-tester` if Company OS); `>10` or clinical/security/contract = 2 parallel `research` (A: logic/contracts/security; B: UI/RTL/previews/tests).
   - **UI Map Diff (UI delta):** Run `ui-map sync` (`--resume`/`--modes`) -> `ui-map diff --montage` (else `android-ui`) & `read_file` ONLY updated PNGs (parallel w/ `research`, never w/ Gradle).
4. **Fix, Live Device & Closure (STRICT ORDER):** Patch `BLOCKER`/`MAJOR` (2 failed fixes -> STOP & rethink), re-run `check` + `test --impacted`. If `device status` connected: `device install-start --build` + `debug`; if PO lock/spec mandates phone QA (or Gear 2), run `qa-tester` or ask/run `phone-e2e` **before** claiming done (else E2E on request only). **Update `HANDOFF.md` & spec `[x]` LAST — after all gates PASS.**
- **Extras:** `doctor` | `health` | `pre-commit --install` | `assemble` | `ui-map` | `qa` / `e2e` / `maestro` / `roborazzi` / `android-inspect`.

## Strict Code & Security Rules

- **Project rules:** Enforce `ACTIVE` directives in `developer-instructions.json` (DS tokens, `@Preview` on visual Composables, MVI, clinical guards, RTL).
- **Clean Kotlin & SOLID:** Modular files (`<= 450L`, new `> 650L` fail `check`), search before building (Rule-of-3 vs YAGNI), zero hardcoded UI strings (`values/`+`values-ar/`; single `%` in `composeResources`), unify constants, no Android imports in `commonMain`/domain, check callers (`graph`/`ui-map query --links`).
- **Scale, Concurrency & Secrets:** Bounded/paginated/indexed queries, structured coroutines (rethrow `CancellationException`), `collectAsStateWithLifecycle`, stable `LazyColumn` keys, no main-thread I/O; never leak secrets or run destructive Git/ADB; ask before `git commit`/`push`.
