---
name: gradle-build-optimizer
description: Prevents Gradle daemon contention, Windows file locks, and full-project rebuild waste by routing targeted module/variant tasks through `run_gradle_task.py`. Don't use for pure Kotlin code style or non-build UI layout design.
version: 1.6.0
kernel-major: 1
disable-slash-command: true
---

# Gradle Build & Daemon Optimizer

## Mandatory Build Execution Rules
- Always invoke the **repo-root** Gradle wrapper through `python .agents/scripts/run_gradle_task.py <resolvedTask>` (or `python .agents/harness.py compile` / `test` / `assemble`). Never run raw `./gradlew` or `gradlew.bat`, and never use nested `app/gradlew`.
- Never launch a second concurrent Gradle wrapper while a build or test daemon is active on the same checkout.
- Resolve exact module/flavor tasks from project facts (`_product.py` / `_variants.py`) rather than assuming a fixed module path.
- Wait for terminal completion (`BUILD SUCCESSFUL` or structured error summary from `gradle_error_parser.py`); never poll `.system_generated/tasks/*.log`. Use `dep-inspect <group:artifact[:ver]> --query <symbol>` to read library sources without triggering heavy Gradle tasks.
