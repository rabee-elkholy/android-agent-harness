---
trigger: glob
globs: "**/*.gradle.kts, **/*.gradle, **/gradle.properties, **/libs.versions.toml, **/AndroidManifest.xml"
description: Scoped Gradle build, dependency catalog, and AndroidManifest safety guidance.
---
<!-- managed-by: android-agent-harness -->

Keep `.agents/rules/harness-rules.md` authoritative. Load `.agents/skills/gradle-build-optimizer/SKILL.md` for Gradle wrapper, daemon reuse, and variant resolution (`python .agents/harness.py assemble|compile|test` or `run_gradle_task.py` for Gradle serialization). Preserve dependency versions, signing configs, and exported component/permission boundaries in `AndroidManifest.xml` unless explicitly requested by the developer. Use `dep-inspect` or `.agents/skills/android-ui-diagnostics/SKILL.md` (`android-inspect docs-search`) for official API verification without uploading private code or logs.

- **Windows PowerShell Gradle Properties:** Quote `-P` flags in PowerShell (`'-Pkey=value'`) so dots are not split, and pass `-P` (never `-D`, which forked test worker JVMs ignore).
- **Room Entity Hygiene:** Avoid gratuitous edits to Room `*Entities.kt` files when no table schema change is intended (prevents unnecessary static Room migration blocks).
- **Fast 2-Tier Build/Test Loop:** On Windows multi-edit or `ui-map sync` sessions, start `python .agents/harness.py gradle --warm-daemon` once via `IsDaemon=true` so the Gradle/Kotlin daemon stays warm up to **4 hours** across commands (reuses any live daemon, auto-exits when the daemon stops, and avoids 6-10s JVM startup per build/capture). Never write `>8` Kotlin files blind: iterate per slice with compile-only (`python .agents/harness.py compile`) or targeted unit tests (`python .agents/harness.py gradle :module:testDebugUnitTest --tests "*ClassName*"`); run the full test suite + `assembleDebug` only once for final verification. Enable `org.gradle.parallel=true`, `org.gradle.vfs.watch=true`, `maxParallelForks`, and disable Firebase Perf ASM instrumentation on `debug` builds (keep `staging`/`release` instrumented).
