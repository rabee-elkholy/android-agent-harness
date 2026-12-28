---
name: ui-neural-map
description: Full-height Roborazzi Screen & Neural UI Map (`python .agents/harness.py ui-map`) — understand every screen, popup, component, state, mode, and navigation flow before editing, and surgically verify ONLY updated designs after editing.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---
<!-- managed-by: android-agent-harness -->

# UI Neural Map (`ui-map`) Playbook

Use this skill whenever you need to understand the app's UI screens (Jetpack Compose, XML Views/Activities/Fragments, or hybrid), dialogs/bottom sheets, reusable components (`@Composable`, `<include>`, Custom Views), states (`Loading`/`Empty`/`Error`/`Content`), display modes (Light/Dark, LTR/RTL), or navigation graph — or after editing any UI, Layout XML, Theme, or Navigation code.

## Canonical Command Sequence

### 1. Understand & Visually Inspect the App (Before Editing Code)
1. Read `.agents/ui-map/UI_MAP.md` first (compact index of all screens, overlays, components, navigation flows, and coverage gaps).
2. Drill into any screen, overlay, or shared component and inspect ALL its incoming/outgoing links and blast radius without scanning raw Kotlin files:
   ```bash
   python .agents/harness.py ui-map query --find <KeywordOrRoute>
   python .agents/harness.py ui-map query --links <ScreenOrComponent> --depth 2 --json
   python .agents/harness.py ui-map query --screen <ScreenName> --json
   python .agents/harness.py ui-map query --component <ComponentName> --json
   python .agents/harness.py ui-map query --path-from <ScreenA> --path-to <ScreenB> --json
   ```
3. **Inspect existing screenshots before editing via a short-lived subagent (strongly recommended):** Open `.agents/ui-map/cards/<card>.json` for exact full-height PNG paths and `.uitree.json` semantic summaries, then **delegate `read_file` on those PNGs to a short-lived `research` subagent** (passing `ImageOptions.MediaResolution: "high"` for long scrolled screens so fine text, Arabic diacritics, borders, and RTL spacing stay 100% analyzable). The subagent returns a concise structured visual summary (`<= 40L`) and exits — keeping `0` Base64 images stuck in your long-lived main conversation history.

### 2. Verify ONLY Your Updated Designs (After Editing UI / Nav / Theme)
1. On Windows multi-edit sessions, ensure `python .agents/harness.py gradle --warm-daemon` is started once (`IsDaemon=true`; stays warm up to **4 hours** and auto-exits on idle) to skip repeated Gradle/Kotlin JVM cold starts.
2. Run incremental sync (re-captures **only** added/modified/dependency-impacted previews via `--rerun` on the test task while keeping upstream compilation `UP-TO-DATE`, prunes deleted screens/PNGs immediately, and regenerates `ui-map.json`, `UI_MAP.md`, changed `cards/*.json`, and `ui-map.html`):
   ```bash
   python .agents/harness.py ui-map sync
   ```
   *(Use `--graph-only` for an instant topology + deletion-prune update without Gradle; use `--resume` to finish ONLY missing PNGs after an interrupted `--full` without re-capturing existing screenshots; use `--modes dark_ltr` or `--modes light_rtl,dark_rtl` to target specific display modes — never hand-craft raw `gradle ... -Droborazzi.uiMap.*` commands.)*
3. Inspect **ONLY** what changed in this task:
   ```bash
   python .agents/harness.py ui-map diff --montage
   python .agents/harness.py ui-map diff --json --pixel-changed-only
   ```
4. **Delegate visual diff inspection to a short-lived `research` or `qa-tester` subagent** (combine with Diff Reviewer B when running Step 3 review): have the subagent inspect `.agents/ui-map/last-sync-montage.png` first for a fast overview AND call `read_file` with `ImageOptions.MediaResolution: "high"` on any individual full-resolution `updated_captures[].png_repo_rel` PNG that is tall (`height_px > 2600`) or shows potential clipping/RTL/contrast defects. All individual `.agents/ui-map/images/**/*.png` files remain at full native zoomable resolution; keeping `read_file` inside the short-lived subagent prevents repeated Base64 media re-uploads on every subsequent turn in the main session.

### 3. Automatic Lifecycle, Setup & Closing Missing Preview Gaps
- **Zero-setup automation:** Harness `install`/`update` automatically bootstraps `.agents/project-context/ui-map-config.json` and `.agents/ui-map/` (`UI_MAP.md`, `ui-map.json`, `ui-map.html`, `cards/`) in Android/Compose repos. Every non-staged `python .agents/harness.py check` on UI/Nav/Theme edits automatically refreshes the topology/HTML and prunes deleted screens (`0 ms` on non-UI/clean/staged diffs). `ui-map sync` also auto-initializes config (and scaffolds the Kotlin capture suite if Roborazzi is already in Gradle).
- Explicitly (re-)initialize config + Smart Hybrid full-height Roborazzi Kotlin capture suite (`UiMapFullHeightCapturer.kt`, `UiMapRoborazziSuiteTest.kt`):
  ```bash
  python .agents/harness.py ui-map init
  ```
- Find screens, overlays, or `UiState` variants missing `@Preview` coverage and print ready-to-use stubs:
  ```bash
  python .agents/harness.py ui-map query --gaps --json
  python .agents/harness.py ui-map scaffold-previews
  ```
- Check freshness in `<150ms` (or gate CI/pre-push with `--check`):
  ```bash
  python .agents/harness.py ui-map status --check
  ```
- Let the user browse the interactive neural canvas in their browser:
  ```bash
  python .agents/harness.py ui-map open
  python .agents/harness.py ui-map open --serve
  ```

## Strict Guardrails (Do / Do Not)
- **DO** inspect target screen & component PNGs **before** editing and run `ui-map sync` -> `ui-map diff --montage` **after** UI/Nav/Theme edits via a short-lived `research`/`qa-tester` subagent (using `MediaResolution: "high"` on full-res tall screens for fine detail) so you verify ONLY the affected screens/popups/components without accumulating Base64 images in the main chat.
- **DO NOT** call `read_file` on PNG screenshots directly inside a long-lived main chat unless the user explicitly asks you to view a specific image directly (otherwise historical Base64 media bloats every subsequent turn).
- **DO NOT** run raw `./gradlew` for screenshot capture or manually edit `.agents/ui-map/ui-map.json` / `UI_MAP.md` / `ui-map.html` (they are regenerated deterministically).
- **DO NOT** read dozens of unrelated PNGs from `.agents/ui-map/images/` when `ui-map diff` gives you the exact delta.
- **DO NOT** leave deleted screens behind — `ui-map sync` automatically prunes removed nodes, edges, cards, and orphaned PNGs.
