---
trigger: glob
globs: "**/commonMain/**/*.kt, **/androidMain/**/*.kt, **/iosMain/**/*.kt, **/commonTest/**/*.kt"
description: Source-set purity and platform boundary guidance for Kotlin Multiplatform changes.
---
<!-- managed-by: android-agent-harness -->

Resolve the target module and source set (`python .agents/harness.py graph --module <mod>`) before editing. Keep `commonMain` free of Android/JVM-only imports (`java.*`, `android.*`) and inspect all `expect`/`actual` counterparts when modifying shared contracts. Use `.agents/skills/android-ui-diagnostics/SKILL.md` (`android-inspect`) for optional indexed symbol lookups when Android Studio is active; never migrate build plugins or waive platform targets implicitly.
