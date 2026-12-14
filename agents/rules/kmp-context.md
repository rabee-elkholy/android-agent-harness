---
trigger: glob
globs: "**/commonMain/**/*.kt, **/androidMain/**/*.kt, **/iosMain/**/*.kt, **/commonTest/**/*.kt, **/androidApp/src/main/**/*.kt"
description: Source-set purity and platform boundary guidance for Kotlin Multiplatform changes.
---
<!-- managed-by: android-agent-harness -->

Resolve the target module and source set (`python .agents/harness.py graph --module <mod>`) before editing. Keep `commonMain` free of Android/JVM-only imports (`java.*`, `android.*`) and inspect all `expect`/`actual` counterparts when modifying shared contracts. Use `.agents/skills/android-ui-diagnostics/SKILL.md` (`android-inspect`) for optional indexed symbol lookups when Android Studio is active; never migrate build plugins or waive platform targets implicitly.

- **Compiler & KDoc Hygiene:** Keep edits at 0 compiler warnings; never write `/v1/*` inside `/** ... */` KDoc (`/*` opens a nested Kotlin block comment — write `/v1/`); never leave bare `runCatching { ... }` with ignored `Result` values (use explicit `try/catch` and rethrow `CancellationException` in `suspend` functions).
- **Binary/Caller & Resource Safety:** Append new defaulted properties at the end of Kotlin `data class`/DTO constructors to preserve positional caller/preview compatibility; in Compose Multiplatform `composeResources/**/strings.xml`, use single `%` (never `%%`) and literal `'` (never `\'`).
- **Platform Interop Gotchas:** Build Android share `ClipData` directly without main-thread `ContentResolver` IPC; inject a `uriResolver` when testing AndroidX `FileProvider` on Windows Robolectric; on iOS never pair `.duckOthers` with `AVAudioSessionCategoryAmbient` (use `.playback` + `[.mixWithOthers, .duckOthers]`).
