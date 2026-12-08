---
trigger: always_on
description: Android Agent Harness v2 rules — fail-closed safety guard and zero-token static/Gradle gates for native Orchestrator and single-model workflows.
---
<!-- managed-by: android-agent-harness -->

# Android Agent Harness Rules (v2)

## Execution Model

- Plan, research, delegate subagents, batch MCP calls, and coordinate natively via the host runtime (Orchestrator or single model).
- Do not look for v1 state-machine artifacts (`workflow.py`, `pm/`, `subagents/`, or `current-run.json`).
- `.agents/hooks.json` runs one-shot `SessionStart` context injection (`session_start_context.py`) and stateless fail-closed `PreToolUse` safety (`pre_tool_safety.py`) **only on local shell and file-mutation tools**. File reads, MCP calls, and browser tools bypass `PreToolUse` completely (0 ms overhead, unrestricted parallel batching).
- **Project instructions & notes**: Follow the injected `SessionStart` rules anchor and read `.agents/project-context/project-notes.md` and `.agents/project-context/developer-instructions.json` before modifying code or posting external tracker updates.

## Android & KMP Engineering Gates

Run deterministic CLI checks through `python .agents/harness.py` (never raw `./gradlew` and never capture Gradle into shell variables like `$out = .\gradlew.bat ...`; `harness.py` streams live progress, heartbeats, locks, and parsed failures):

- **Pre-commit / delivery static gate**: `python .agents/harness.py check` (`--staged` or `--all` for full repo scan).
- **JVM unit tests**: `python .agents/harness.py test --impacted` (or `--all`).
- **Compile / APK build / Gradle tasks**: `python .agents/harness.py compile` / `assemble` / `gradle <tasks...>`.
- **Device & UI**: `python .agents/harness.py device install-start --build`, `debug`, `e2e`, `maestro`, `roborazzi`, `android-ui`, `android-inspect`.
- **Visual UI check (auto on Compose UI edits)**: Render affected `@Preview` PNGs (`android-ui list` -> `render --fqn <PreviewFqn>`, Light/Dark & RTL) and inspect them via `read_file` before delivery (skip cleanly if `android-ui capabilities --json` is unavailable).
- **Pre-delivery diff review (auto on multi-file production edits)**: Before declaring done, review `git diff` against `.agents/project-context/developer-instructions.json`, `project-notes.md`, and `.agents/skills/android-code-review/SKILL.md` (via a read-only `research` subagent or focused self-review) and fix any `BLOCKER`/`MAJOR` defects (hardcoded strings/constants, spec drift, concurrency/lifecycle hazards, broken callers).
- **Physical device check (auto only when connected)**: After building Android app changes, check `device status`; if an eligible physical device is connected, run `device install-start` and check `debug` for startup crashes. If no device is connected, do nothing (never start an emulator or fail delivery).
- **Diagnostics**: `python .agents/harness.py doctor` | `health` (Android Lint/Detekt) | `pre-commit --install`.

## Code & Security Boundaries

- Never read, print, or commit secrets (`.env*`, `local.properties`, keystores, `*.jks`, `google-services.json`, tokens).
- Keep Kotlin files modular (`<= 450` pure code lines target; new files `> 650` lines fail `check`), preserve Android string parity (`values/` + `values-ar/`), and keep `commonMain` free of Android/JVM imports.
- Never run destructive Git/ADB actions (`push --force`, `reset --hard`, `adb uninstall`), and ask for confirmation before `git commit` or `git push` in the mobile repo.
