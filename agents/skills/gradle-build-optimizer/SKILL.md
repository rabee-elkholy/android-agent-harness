---
name: gradle-build-optimizer
description: Prevents Gradle daemon contention, Windows file locks, and full-project rebuild waste by routing targeted module/variant tasks through `run_gradle_task.py`. Don't use for pure Kotlin code style or non-build UI layout design.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---

# Gradle Build & Daemon Optimizer

## Mandatory Build Execution Rules
- Prefer invoking Gradle via `python .agents/harness.py compile`, `test`, or `assemble` (`run_gradle_task.py`) for serialized builds and parsed error summaries, and always run the **repo-root** Gradle wrapper rather than nested `app/gradlew`.
- On Windows multi-edit or `ui-map sync` sessions, start `python .agents/harness.py gradle --warm-daemon` once (`IsDaemon=true`; stays warm up to **4 hours** and auto-exits when the daemon stops) to avoid repeated Gradle/Kotlin JVM cold starts.
- Never launch a second concurrent Gradle wrapper while a build or test daemon is active on the same checkout.
- Resolve exact module/flavor tasks from project facts (`_product.py` / `_variants.py`) rather than assuming a fixed module path.
- Wait for terminal completion (`BUILD SUCCESSFUL` or structured error summary from `gradle_error_parser.py`); never poll `.system_generated/tasks/*.log`. Use `dep-inspect <group:artifact[:ver]> --query <symbol>` to read library sources without triggering heavy Gradle tasks.
