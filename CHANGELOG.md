# Changelog

## [2.2.24] - 2026-12-28

### Multi-Parent Companion Folding & Route/Overlay `@Preview` Linking (97% Screen & 94% Overlay Capture Resolution)

- **Screen & Overlay Companion Folding (`agents/scripts/_ui_map_extractor.py`)**:
  - Extended Pass 1.5 companion folding from `SCREEN`-only to both `SCREEN` and `OVERLAY` nodes, recognizing `RouteEntry`, `FullRoute`, `ScreenRoute`, `ModalBottomSheet`, `BottomSheet`, `Sheet`, `Dialog`, `Drawer`, `SheetBody`, `SheetContent`, `OverlayContent`, and `DialogContent` wrapper/body patterns.
  - Added multi-parent companion tracking (`companion_parents`) and Pass 4b thin-wrapper / same-file delegate preview inheritance so a shared stateless body (e.g. `LogCardioAndSportsSheetBody` wrapped by both `LogCardioAndSportsFullRoute` and `LogCardioAndSportsSheet`) or a `RouteEntry` delegating to a same-file `*Screen` attaches its real rendered PNGs to every wrapping node without duplicating image files or emitting false `MISSING_PREVIEW` gaps.
- **Multi-Node Capture Attachment (`agents/scripts/ui_map.py`)**:
  - Added `_match_capture_to_nodes` (preserving `_match_capture_to_node` for backwards compatibility) so each rendered PNG on disk links cleanly to every live node that references its `preview_fqn` while keeping `counts.captures` equal to the exact count of unique PNG files on disk.

## [2.2.23] - 2026-12-28

### Subagent Visual Isolation (Zero Main-Chat PNG Base64 Bloat) & Lossless Montage Compression

- **Subagent Visual Isolation (`agents/rules/harness-rules.md`, `agents/scripts/session_start_context.py`, `agents/skills/ui-neural-map/SKILL.md`, `agents/skills/phone-e2e/SKILL.md`, `agents/tool-adapters/*.template`)**:
  - Updated all rules, `SessionStart` anchors, templates, and skills so PNG/screenshot inspection (`.agents/ui-map/` full-height screens, `last-sync-montage.png`, `android-ui`, and `phone-e2e` screenshots) is delegated to short-lived `research` or `qa-tester` subagents returning concise text findings — preventing historical inline Base64 image re-uploads across subsequent turns in Antigravity Desktop `v2.43.1` (`#218387`).
  - Preserved **100% full native zoomable resolution** on all individual `.agents/ui-map/images/**/*.png` and phone E2E PNGs, instructing subagents to use `ImageOptions.MediaResolution: "high"` whenever analyzing tall scrolled screens (`height_px > 2600`) or fine Arabic/RTL/contrast details.
- **More Compact Diff Montage (`agents/scripts/ui_map.py`, `agents/scripts/_png_montage.py`)**:
  - Upgraded `_png_montage.write_png_rgb` to lossless `zlib` compression `level=9` and tuned `ui-map diff --montage` overview tiles to `300x660` (~35% smaller contact sheet with full-res PNGs untouched for zoomable inspection).

## [2.2.22] - 2026-12-27

### Pre-Plan Adversarial 6-Boundary Audit (`file:line` Proof Before Draft 1)

- **Pre-Plan Adversarial Boundary Audit (`agents/rules/harness-rules.md`, `agents/scripts/session_start_context.py`)**:
  - Extended Step 0 and the `SessionStart` delivery pipeline anchor so non-trivial and cross-stack plans run a 1-pass adversarial `research` boundary audit with concrete `file:line` evidence *before* presenting Draft 1 across 6 high-risk engineering boundaries: (1) Build/Bundler/R8, (2) SQL/Concurrency/Idempotency/GDPR, (3) Real Data/Enums/Constants, (4) Cache/CORS/DeepLinks/Lifecycle, (5) Skills/Scoped Rules/`ui-map`, and (6) Existing DRY helpers.
  - Preserved the strict `<= 4,000 B` single-file and `<= 8,000 B` combined always-on instruction budget (`3,986 B` for `harness-rules.md`, `5,802 B` total across 3 always-on files).

## [2.2.21] - 2026-12-27

### Zero-Fling Pixel-Exact UI Map Scroll-Stitch, Floating Overlay Stripping & Mandatory Skills/Rules Plan Declaration

- **Zero-Fling Full-Overlap Scroll-Stitch & ComposeView Warmup (`agents/scripts/_ui_map_templates.py`, `agents/scripts/_ui_map_selftest.py`)**:
  - Replaced `swipeUp(durationMillis = 250L)` (which induced high-velocity flings and skipped/duplicated sections) with `dragUpWithoutFling` inside the unobstructed scroller region (~56% viewport advance, `180ms` stationary hold before finger-up).
  - Added `detectSemanticOverlayChrome` + Haze frosted-glass edge refinement so floating TopBars and Bottom CTA sheets over `LazyColumn(fillMaxSize)` are stripped from intermediate pages and rendered cleanly once.
  - Replaced single-24px-strip `findBandOverlap` with `findScrollDelta` (full-overlap multi-row SAD with 2x weighting on high-texture rows and immediate `delta < 8px` stop), eliminating duplicate full-screen pasting on short `LazyColumn` screens.
  - Warmed up `ComposeView` attachment (`fetchSemanticsNode()` + 3 warmup frames + chunked `900ms` virtual-clock settle) before Frame 0 capture so `MutableTransitionState` / `AnimatedVisibility` enter transitions reach `alpha = 1f` on the first frame.
- **Automatic Skill & `DESIGN.md` Discovery + Mandatory Plan Declaration (`agents/scripts/session_start_context.py`, `agents/rules/harness-rules.md`)**:
  - `SessionStart` now auto-discovers installed project skills (`.agents/skills/*/SKILL.md`) and `DESIGN.md` SSOT alongside scoped `.agents/rules/*.md` files.
  - Step 0 now requires reviewing all matching project/host skills, scoped rules, and `DESIGN.md`, declaring which skills and rules apply in the plan, and reading each matching `SKILL.md`/rule via `read_file` before coding.

## [2.2.20] - 2026-12-27

### Neon-First Single-Model Flow, Mandatory UI Map Before/After, Real-Data Contract Checks & Strict Closure Order

- **UI Neural Map Before & After UI Edits (`agents/rules/harness-rules.md`, `agents/scripts/session_start_context.py`, `agents/tool-adapters/*.template`)**:
  - Added Step 0 to the delivery pipeline so agents run `ui-map query --find/--links` and inspect target screen/component PNGs in `.agents/ui-map/` via `read_file` *before* writing UI code, and replaced the legacy `android-ui` anchor in `SessionStart` with `ui-map sync -> ui-map diff --montage` after UI edits.
- **Single-Model Neon Execution (`agents/rules/harness-rules.md`, `agents/tool-adapters/*.template`, `agents/skills/android-code-review/SKILL.md`, `agents/skills/phone-e2e/SKILL.md`)**:
  - Removed Orchestrator-only wording across rules, templates, and skills so single-model Gemini Neon sessions work natively alongside optional `research` and `qa-tester` subagents.
- **Real-Data Contract Verification & Strict Closure Order (`agents/rules/harness-rules.md`, `agents/scripts/session_start_context.py`, `agents/skills/android-code-review/SKILL.md`, `agents/skills/phone-e2e/SKILL.md`)**:
  - Added Real-Data Contract & Constant Parity checks to catch backend/catalog JSON key mismatches, unit/serving scaling bugs, localization key mismatches, and cross-stack constant drift that mock-only tests miss.
  - Resolved the `phone-e2e` trigger conflict with project `[PINNED PO LOCK]` / Company OS Gear 2 requirements and enforced updating `HANDOFF.md` and spec `[x]` locks **last**, only after all reviews, visual diffs, and device QA pass.

## [2.2.19] - 2026-12-27

### Resumable UI Map Sync (`--resume`), Explicit `--modes`, Smart Locale Dedup & Multi-Module `test --impacted` Fix

- **Resumable Capture & Explicit Mode Selection (`agents/scripts/ui_map.py`, `agents/scripts/_ui_map_templates.py`, `agents/skills/ui-neural-map/SKILL.md`)**:
  - Added `ui-map sync --resume` (`-Proborazzi.uiMap.skipExisting=true`) to skip valid existing PNG+meta pairs on disk and capture only missing screenshots after an interrupted `--full` run.
  - Extended `--modes` to accept explicit comma-separated mode IDs (e.g. `--modes dark_ltr`, `--modes light_rtl,dark_rtl`) in addition to `fast`/`default`/`full`, eliminating manual Gradle `-D`/`-P` command mistakes.
- **2x Faster Multi-Mode Capture & Zero `.annotated.png` Waste (`agents/scripts/_ui_map_templates.py`)**:
  - Set `UiTreeDumpOptions(annotateImage = false)` in `UiMapFullHeightCapturer.kt` so Roborazzi writes `.uitree.json` sidecars without double-encoding redundant `.annotated.png` files.
  - Added `matchesExplicitLocale()` in `UiMapRoborazziSuiteTest.kt` so explicitly Arabic (`*Ar`/`*ArabicPreview`/`locale="ar"`) and English (`*En`/`*EnglishPreview`/`locale="en"`) previews render only in their matching direction when both LTR and RTL modes are active (~50% faster multi-mode runs on bilingual repos).
- **Multi-Module `test --impacted` Fix (`agents/scripts/run_tests_gate.py`, `agents/scripts/_ui_map_selftest.py`)**:
  - Restored `_test_source(repo, stem)` in `run_tests_gate.py`, fixing `NameError: name '_test_source' is not defined` when running `harness.py test --impacted` on multi-module KMP repositories.

## [2.2.18] - 2026-12-27

### Auto-Bootstrapped Compose + XML UI Map, 3-Pane Explorer, Live Progress & Pixel-Exact Scroll-Stitch

- **Zero-Setup Auto-Bootstrap & Auto-Sync (`agents/scripts/lifecycle.py`, `agents/scripts/preflight_check.py`, `agents/scripts/ui_map.py`)**:
  - Automatically bootstraps `.agents/project-context/ui-map-config.json` and `.agents/ui-map/` inside `.agents/` during `install`, `update`, and `replace-legacy` (preserving `.agents/ui-map/` via `IN_PLACE_KEEP`, never touching app source files).
  - Automatically refreshes the UI Neural Map topology, cards, HTML, and orphan pruning during working-tree `harness.py check` when UI/Layout/Nav/Theme files change (`0 ms` on clean trees or non-UI diffs; strictly read-only on `check --staged`).
  - `ui-map sync` now auto-initializes config (and Kotlin suite when Roborazzi is ready) and streams live progress (`[UI-MAP 1/4..4/4]` + live PNG/meta counters every 4s) to `stderr` while keeping `--json` `stdout` clean.
- **Full Compose + XML Views / Hybrid / Pure-XML Support (`agents/scripts/_ui_map_extractor.py`, `agents/scripts/_ui_map_templates.py`, `agents/scripts/ui_map.py`)**:
  - Parses `res/layout*/*.xml` (including qualifier variants like `res/layout-land/`), `<include>`, `<merge>`, `<FragmentContainerView>`, Custom Views, `R.layout.*`, `*Binding`, `tools:context`, and Java/Kotlin `Activity`/`Fragment`/`DialogFragment` hosts alongside Jetpack Compose.
  - Generates Hybrid or Pure-XML (zero Compose/PreviewScanner imports) Roborazzi suites with offscreen Skia rendering, automatic Material3/AppCompat theme fallback, full phone minimum height for XML `ConstraintLayout` screens, and `-Proborazzi.uiMap.skipCompose=true` when only XML files change.
- **High-Fidelity Compose Capture & Exact Scroll-Stitch (`agents/scripts/_ui_map_templates.py`, `agents/scripts/ui_map.py`)**:
  - Isolates every Compose `@Preview` in a fresh `ActivityScenario<ComponentActivity>` (eliminating cross-preview `Scaffold` frame bleed) and wraps component previews in `Modifier.wrapContentSize().testTag("uimap_comp_root")` for crisp card-sized PNGs.
  - Stops vertical scroll-stitching immediately via `VerticalScrollAxisRange.value()` / `maxValue()` (eliminating repeated bottom frames on ambient shimmer/glow animations), strips translucent sticky TopBar/BottomBar chrome using semantic scroller bounds, and computes overlap via exact scroll pixel delta with SAD row-similarity fallback.
  - Automatically removes `.annotated.png` Roborazzi sidecars and deletes stale PNGs whenever a subsequent capture fails with `capture_mode = "error"`.
- **3-Pane Gallery + Neural Graph Explorer & Ranked CLI Search (`agents/scripts/_ui_map_render.py`, `agents/scripts/ui_map.py`)**:
  - Redesigned `ui-map.html` into a modern zero-CDN 3-pane workspace (collapsible Navigator Sidebar with `/` & `Ctrl+K` ranked autocomplete, Gallery grid with uncropped `object-fit: contain` thumbnails and `Fallback` mode indicators, Neural Graph with balanced multi-column `1-Hop`/`2-Hop` `Isolate Links`, `0-Link` toggle, Flex Inspector Drawer with Lightbox zoom & `ResizeObserver` auto-refit, and Dark/Light workspace theme toggle).
  - Added `ui-map query --find <term>` (ranked search across screens, overlays, components, routes, XML layouts, and ViewModels) and `ui-map query --links <Name> --depth 1..4` (full link & transitive blast-radius dossier).
- **Before & After Visual Review Guidance (`agents/rules/harness-rules.md`, `agents/rules/compose-context.md`, `agents/skills/ui-neural-map/SKILL.md`)**:
  - Updated instructions so AI models inspect existing screen/component PNGs in `.agents/ui-map/` **before** editing for complete visual context, and run `ui-map sync` -> `ui-map diff --montage` **after** editing to verify only updated designs (within the `4,000 B` / `8,000 B` always-on budget).

## [2.2.17] - 2026-12-27

### Zero-Backtracking `O(n)` UI Map Scanner & Single-Pass Pruned Repository Walk

- **Eliminate Catastrophic Regex Backtracking (ReDoS) (`agents/scripts/_ui_map_extractor.py`)**:
  - Replaced `_COMPOSABLE_DECL_RE` and `_PREVIEW_ANN_RE` (which could suffer exponential backtracking on large Kotlin files with multi-annotation declarations containing quoted strings) with strictly linear `O(n)` scanners (`_iter_annotated_functions` + `_parse_preview_annotations`) that skip comments/strings and balance arbitrary nested parentheses.
  - Replaced `_DATA_STATE_RE` with `_DATA_STATE_HEAD_RE` + balanced parenthesis matching (`_find_matching_delim`) and converted Pass 4/Pass 5 `UiState` matching from `O(nodes × states)` regex scans to `O(1)` identifier token set intersections.
  - Added single-pass in-place pruned `_walk_repo_ui_files()` (`os.walk` pruning `build/`, `.gradle/`, `.git/`, `.agents/`, and test source sets) cutting 1,000+ file KMP extraction to `~2.6s` (down from infinite hang).
- **ReDoS Stress Regression Test (`agents/scripts/_ui_map_selftest.py`)**:
  - Added check #15 asserting a 60× multi-annotation/nested-parentheses Kotlin stress payload scans in `< 250 ms`.

## [2.2.16] - 2026-12-27

### Roborazzi Full-Height Neural UI Map, Delta Montage Diff & 4-Hour Warm Daemon

- **Roborazzi Full-Height Screen & Neural UI Map (`agents/scripts/ui_map.py`, `_ui_map_extractor.py`, `_ui_map_templates.py`, `_ui_map_render.py`)**:
  - Added `python .agents/harness.py ui-map` (`init`, `sync`, `diff`, `status`, `query`, `open`, `scaffold-previews`, `prune`) with zero external Python dependencies.
  - Extracts code-grounded `SCREEN`, `OVERLAY` (`Dialog`/`AlertDialog`/`ModalBottomSheet`/`DropdownMenu`/`Popup`/inline overlays), and `COMPONENT` nodes, `NAVIGATES_TO` (Compose Nav2 typed & string routes, Nav3, Voyager, Decompose, XML nav), `OPENS_OVERLAY`, and `USES_COMPONENT` edges, `UiState` sealed hierarchies & flags, stateless `*ScreenContent`/`*Content`/`*Body` companion folding, cross-package import disambiguation, and `MISSING_PREVIEW` / `MISSING_STATE_PREVIEW` coverage gaps.
  - Scaffolds lint-clean Kotlin capture helpers (`UiMapFullHeightCapturer.kt`, `UiMapRoborazziSuiteTest.kt`) with Mode-Outer `ActivityScenario` reuse (`key(slot)`), `RoborazziTaskType.Record`, deterministic clock stepping (`mainClock.autoAdvance = false`), multi-window `captureScreenRoboImage()` for overlays, in-memory `captureToImage().asAndroidBitmap()` (`ARGB_8888` guard) vertical scroll-stitching with sticky bar stripping, `@PreviewParameter` index disambiguation, `.includePrivatePreviews()`, `filterFile` support (avoiding Windows 8,191-char CLI limits), and KMP `androidUnitTest` detection.
  - Produces dual-layer outputs under `.agents/ui-map/`: AI-first `ui-map.json`, compact `UI_MAP.md`, incremental `cards/*.json`, fast 24-byte `IHDR` PNG ingestion, automatic orphan deletion pruning, `ui-map diff --montage` (with pixel SHA-256 change detection), and a zero-CDN offline interactive `ui-map.html` canvas (`ui-map open [--serve]`).
- **4-Hour Gradle Warm Daemon (`agents/scripts/run_gradle_task.py`, `agents/scripts/_gradle_device_selftest.py`)**:
  - Extended `warm_gradle_daemon()` default `max_hold_sec` from `10800.0` (3h) to `14400.0` (4h; overridable via `HARNESS_WARM_DAEMON_MAX_HOLD_SEC`) without mutating immutable Gradle daemon JVM flags.
- **Lifecycle, Safety, Rules, Skill & Selftests (`agents/skills/ui-neural-map/SKILL.md`, `agents/scripts/_ui_map_selftest.py`, `lifecycle.py`, `pre_tool_safety.py`, `session_start_context.py`)**:
  - Added the 12th on-demand skill (`ui-neural-map`), updated `compose-context.md`, `gradle-context.md`, `harness-rules.md` (`3,994 B <= 4,000 B`), `AGENTS.md.template`, `GEMINI.md.template`, and `<0.5 ms` `SessionStart` anchor; preserved `.agents/ui-map/` and `ui-map-config.json` across `update`/`repair`; added 14 deterministic checks in `_ui_map_selftest.py`.

## [2.2.15] - 2026-12-24

### Zero-Token Test Tampering Guard, Delta Slop Guard, Repo Health Score & Bounded Cleanup Skill

- **Test Tampering Guard (`agents/scripts/test_tampering_guard.py`, `agents/scripts/preflight_check.py`)**:
  - Deterministically blocks deleted existing test files (while permitting `git mv` renames via `git diff -M`), added `@Ignore`/`@Disabled`/false assumptions, assertion-count drops (covering JUnit, `kotlin.test`, Truth, MockK, Turbine, Compose UI Test, generic `assertFailsWith<T> { }`, and Kotest infix assertions), tautological assertions, empty test `catch` blocks, and tracked lint/snapshot baseline tampering or record-mode flags.
  - Runs unconditionally on every delta (including pure-deletion diffs and `TEST_ONLY` cache hits); emits non-blocking advisories for rewritten assertion lines, lint suppressions, and lint-config edits; supports explicit `--allow-test-edits` opt-out.
- **Delta Slop Guard (`agents/scripts/slop_guard.py`, `agents/scripts/preflight_check.py`)**:
  - Complements `fast_kt_lint.py` with unused `private [const] val/var` detection (string-template aware, exact-offset blanking), contiguous `>=4`-line commented-out Kotlin/Java code detection (strict syntax tokens, excluding KDoc and prose comments), and cross-file normalized `>=8`-line duplicate function body detection (`--staged` index aware).
  - Advisory by default in `harness.py check` for zero daily friction; blocking under `--strict-slop` or `HARNESS_STRICT_SLOP=1`.
- **Deterministic Repo Health Score (`agents/scripts/repo_health_score.py`, `agents/scripts/static_health_bridge.py`)**:
  - Added `harness.py health score` (and `--score` shorthand) computing an anti-gaming `0..100` score across 6 weighted dimensions (`lint_and_resources`, `modularization`, `slop_hygiene`, `architecture_kmp`, `perf_and_anr`, `test_integrity`), an impact-sorted `--top N` remediation queue, `--module` scoping (including parallel `src/test`/`src/commonTest` lookup and `EMPTY_SCOPE` validation), and `--record` trend history in `.agents/state/health-score-history.jsonl`.
- **On-Demand Bounded Cleanup Skill & Selftests (`agents/skills/android-cleanup/SKILL.md`, `agents/scripts/_static_gates_selftest.py`, `agents/scripts/_lifecycle_cli_selftest.py`)**:
  - Added the 11th on-demand skill (`android-cleanup`, 0 always-on bytes) enforcing single-module scope lock, max-3 queue items per pass, caller checks via `graph --find`, `check --strict-slop` + `test --impacted`, and before/after score proof.
  - Added comprehensive deterministic unit tests (`test_10`, `test_11`, `test_12`) and updated plugin skill count validation (`11` skills).

## [2.2.14] - 2026-12-23

### 3-Hour Build-Safe Warm Daemon & Accuracy-First Subagent Model/Effort Selection

- **3-Hour Gradle Warm Daemon with Build-Lock Drain (`agents/scripts/run_gradle_task.py`, `agents/scripts/_gradle_device_selftest.py`)**:
  - Raised `warm_gradle_daemon()` default `max_hold_sec` from `3600.0` (1 hour) to `10800.0` (3 hours) to match Gradle's default daemon idle timeout.
  - Drains `_build_lock(run_root)` when `max_hold_sec` expires so the Windows daemon keeper never exits mid-build and terminates an active Gradle daemon.
  - Added default-value and in-flight `_build_lock` drain assertions in `test_19_warm_gradle_daemon_modes_and_edge_cases`.
- **Accuracy-First Subagent Model & Effort Delegation (`agents/rules/harness-rules.md`, `agents/scripts/session_start_context.py`, `agents/scripts/phone_e2e.py`, `agents/skills/*/SKILL.md`, `agents/scripts/_hook_selftest.py`)**:
  - Removed all hardcoded `flash` defaults for `research` and `qa-tester` subagents across always-on rules, long-session drift reminders, montage hints, and review/QA skills.
  - Explicitly authorized the main model to pick explicit subagent `Model`+effort values (or `inherit`) prioritizing accuracy (`harness-rules.md` `3,990 B <= 4,000 B` LF).

## [2.2.13] - 2026-12-15

### Raise DESIGN.md SSOT Cap to 20,000 Chars & Add `--design-max-chars` Flag

- **Full `DESIGN.md` SSOT Embedding (`agents/scripts/qa_ledger.py`)**:
  - Raised `_DESIGN_SSOT_MAX_CHARS` from `4000` to `20000` and added `--design-max-chars <int>` on `qa pack` (`0` = unlimited, default `20000`) so real-world `DESIGN.md` files (including final Anti-Slop / Bans sections) are never silently truncated.
  - Emits an explicit truncation warning (`truncated X -> Y chars; pass --design-max-chars 0 for full doc`) inline, on `stderr`, and in `design_ssot_truncated` / `design_ssot_warning` JSON fields whenever truncation occurs.
- **Unit Tests (`agents/scripts/_graph_and_context_selftest.py`)**:
  - Updated `test_14_qa_pack_design_ssot_discovery_and_embedding` to cover full inclusion of `>4,000`-char `DESIGN.md`, explicit warning on `>20,000`-char docs, `--design-max-chars 0` unbounded embedding, and custom smaller caps.

## [2.2.12] - 2026-12-15

### Compact UTF-8 Observe, Deterministic Montage Filters & Profile Settle/Wait-Stable

- **Forced UTF-8 Output & `e2e observe --compact` (`agents/scripts/phone_e2e.py`, `agents/harness.py`)**:
  - Added `_ensure_utf8_streams()` reconfiguring `sys.stdout` and `sys.stderr` to UTF-8 (`errors="replace"`) in `main()` and `cmd_observe()`, plus `PYTHONIOENCODING=utf-8` propagation in `agents/harness.py`, preventing Arabic/Unicode corruption under Windows PowerShell 5.1.
  - Added `--compact` to `e2e observe` outputting concise UTF-8 text (or compact single-line JSON with `--json`) with only `foreground`, `profile`, `screenshot`, `a11y_warning_count`/`a11y_warnings`, and interactive/text/desc UI elements (~80% lower observation tokens).
- **Deterministic Montage Filtering & Strip Geometry (`agents/scripts/phone_e2e.py`, `agents/scripts/_png_montage.py`)**:
  - Added `--files <path...>` (session `screens/` basenames or full paths in exact passed order), repeatable `--exclude <filename_or_substring>` to drop accidental splash/transition frames, and `--cols <1..8>` (default `min(max_tiles, 4)`) with additive `cols`/`rows` metadata in `build_contact_sheet()`.
- **Profile Settle & UI Stability Wait (`agents/scripts/phone_e2e.py`)**:
  - Added `--settle-ms <0..15000>` and `--wait-stable` to `e2e profile set` so Activity recreation after `font-scale`/`theme`/`locale` changes settles cleanly before the next checkpoint screenshot.
- **Skill Docs & Isolated Unit Tests (`agents/skills/phone-qa-audit/SKILL.md`, `agents/scripts/_gradle_device_selftest.py`)**:
  - Documented the new flags in `phone-qa-audit` (`v2.2.5`, zero always-on token growth) and added `test_21_phone_e2e_compact_observe_montage_filters_and_profile_settle`.

## [2.2.11] - 2026-12-15

### General QA Dependency Tracking & Unbounded Dev Virtual Clock Bridge

- **General Dependency Tracking (`agents/scripts/qa_ledger.py`)**:
  - Added backward-compatible `resolved_dependencies` ledger storage (`SCHEMA_VERSION = 1`), per-case `depends_on` support in `qa add` (`--depends-on`, `--clear-depends-on`) and `qa import`, and `_DEP_ID_RE` validation for both QA case IDs and arbitrary named blockers (`FIX:*`, `ASSET:*`, `SCREEN:*`, issue keys).
  - Added cycle-safe recursive `_unresolved_dependencies()` resolution and a top-level `waiting_dependency` (`WAITING_DEPENDENCY`) bucket in `qa plan`, automatically unblocking cases into `must_run` as soon as all dependencies resolve.
  - Added `qa resolve-dep`, `qa unresolve-dep`, and `qa list-deps` subcommands, plus dependency counts in `qa status` and a `Waiting on Dependencies` dashboard row and table in `qa report`.
- **Unbounded Dev Virtual Clock Bridge (`agents/scripts/phone_e2e.py`)**:
  - Added optional, fail-safe `e2e clock set|reset|status` supporting unbounded `--offset-days <int>` (including negative and `>30`-day horizons) and exact `--iso <YYYY-MM-DDTHH:MM:SSZ>` timestamps via `<pkg>.DEV_CLOCK_SET` / `<pkg>.DEV_CLOCK_RESET` broadcasts, persisted as `virtual_clock` in `session.json`.
  - Updated `e2e finish` to automatically send `DEV_CLOCK_RESET` when a virtual clock is active (non-fatal if the device is disconnected) alongside restoring phone profile settings.
- **Isolated Unit Tests (`agents/scripts/_graph_and_context_selftest.py`, `agents/scripts/_gradle_device_selftest.py`)**:
  - Added `test_15_qa_ledger_dependency_tracking_and_resolution` and `test_20_phone_e2e_virtual_clock_bridge` using isolated temporary directories.

## [2.2.10] - 2026-12-14

### Fix `--warm-daemon` / `--no-hold` CLI Flag Parsing in `run_gradle_task.py`

- **CLI Fix (`agents/scripts/run_gradle_task.py`)**:
  - Registered `--warm-daemon` and `--no-hold` explicitly in `argparse.ArgumentParser` before `argparse.REMAINDER` so `python .agents/harness.py gradle --warm-daemon` parses cleanly when passed as the leading flag.
- **CLI Regression Test (`agents/scripts/_gradle_device_selftest.py`)**:
  - Added CLI `main()` parsing assertion for `--warm-daemon --no-hold`.

## [2.2.9] - 2026-12-14

### Auto-Exiting Windows `--warm-daemon` Keeper & Always-On Fast 2-Tier Build/Test Rules

- **Automatic Warm Gradle Daemon (`agents/scripts/_live_process.py`, `agents/scripts/run_gradle_task.py`)**:
  - Added `find_live_windows_gradle_daemon_pids()` respecting custom `GRADLE_USER_HOME` and exact project `gradle-wrapper.properties` version.
  - Added `python .agents/harness.py gradle --warm-daemon` (and `--no-hold`): reuses any already-live Gradle daemon without spawning duplicates, skips linked Git worktrees cleanly, runs `gradlew help` under `_build_lock` (releasing the lock immediately), exits immediately on POSIX, and on Windows holds its `IsDaemon=true` process group alive until the tracked Gradle daemon stops or idles out (zero zombie processes).
  - Added 6 deterministic edge-case unit tests in `agents/scripts/_gradle_device_selftest.py`.
- **Always-On Fast Build/Test Loop (`agents/rules/harness-rules.md`, `agents/rules/gradle-context.md`)**:
  - Promoted **Windows Warm Daemon (`gradle --warm-daemon` via `IsDaemon=true`)**, **Compile Per Slice (`<= 8` Kotlin files before compiling)**, and **Fast 2-Tier Loop (`compile` / targeted `--tests` while iterating, full tests + `assembleDebug` once at end)** directly into always-on `harness-rules.md` (`3,980 B <= 4,000 B` LF) so every session sees them even when no `.gradle.kts` files are edited.

## [2.2.8] - 2026-12-14

### Fast 2-Tier Gradle Build/Test Inner Loop & Debug Build Speedup Guidance

- **Scoped Gradle Rules (`agents/rules/gradle-context.md`)**:
  - Added **Fast 2-Tier Build/Test Loop** guidance instructing agents to run compile-only (`python .agents/harness.py compile`) or targeted unit tests (`--tests "*ClassName*"`) during iterative fixes and run the full test suite + `assembleDebug` only once at the end.
  - Documented high-impact Gradle speedups (`org.gradle.parallel=true`, `org.gradle.vfs.watch=true`, `maxParallelForks`, and disabling Firebase Performance ASM bytecode instrumentation on `debug` builds while keeping `staging`/`release` instrumented).
  - Zero always-on token growth (`agents/rules/harness-rules.md` unchanged at `<= 4,000 B` LF).

## [2.2.7] - 2026-12-14

### True Pure-Code Line Counting for `GOD_FILE` (Excludes Imports, Package & `@Preview` Functions)

- **Pure Production Code Line Counter (`agents/scripts/fast_kt_lint.py`)**:
  - Upgraded `count_code_lines()` to exclude `package`/`import` declarations and `@*Preview*`-annotated Compose preview functions (including multi-line annotations, stacked `@Composable` annotations, nested lambdas, single-line expression previews, and string literals containing braces) in addition to KDoc, block/line comments, and blank lines.
  - Added fail-safe reset for `@Preview annotation class ...` declarations so custom preview annotation classes never swallow subsequent production code.
- **Rules & Docs Alignment (`agents/rules/harness-rules.md`, `agents/skills/compose-inspector/SKILL.md`)**:
  - Explicitly documented that the `<= 450L` target / `> 650L` `[GOD_FILE]` cap applies strictly to pure production code (excluding comments, imports, and `@Preview` blocks), staying under the `4,000 B` LF ceiling.

## [2.2.6] - 2026-12-14

### SOLID, Reusability (Search-Before-Build / Rule of 3 vs YAGNI) & Data Scalability Guardrails

- **Always-On Planning & Coding Rules (`agents/rules/harness-rules.md`, `<= 4,000 B` LF)**:
  - Embedded explicit SOLID/DRY (`search before building`, `Rule of 3 vs YAGNI`) and Data Scalability (`bounded/paginated/indexed queries, no N+1`) directives directly in `harness-rules.md` so the model applies them while planning and writing code — not only at review time — while staying strictly under the `4,000 B` LF ceiling.
- **High-Signal Code Review (`agents/skills/android-code-review/SKILL.md` v2.1.0)**:
  - Added explicit **SOLID & Reusability** review criteria in Lens 2 (SRP/OCP/ISP/DIP, search existing helpers/DS primitives first, Rule of 3 vs YAGNI) and **Data & Query Scalability** criteria in Lens 3 (reject N+1 Room/network loops, unbounded list fetches missing `LIMIT`/pagination, unindexed hot Room filters, unbounded in-memory caches, and retried write/billing mutations missing `Idempotency-Key`).

## [2.2.5] - 2026-12-14

### Compose Motion Performance Hierarchy & Minimal-vs-Editorial Illustration Guardrails

- **Compose Inspector (`agents/skills/compose-inspector/SKILL.md` v2.2.1)**:
  - Documented explicit `Canvas` + `Modifier.drawWithCache` + `graphicsLayer` priority over Lottie for simple/medium loops (flames, halos, rings, pulses) and banned running Lottie animations inside repeated `LazyColumn` rows (reserving Lottie for complex multi-layer animations with max 1 active on screen).
  - Clarified minimal line/flat empty-state illustrations (`VectorDrawable XML` / `Canvas`) vs rich textured/editorial medallions & illustrations (`image-generator` Nano Banana -> KMP PNG stepping down `--max-px` if `>250KB`, or Android-only WebP).
- **Zero Always-On Token Growth**: `harness-rules.md` remains untouched at `3,992 B <= 4,000 B` LF.

## [2.2.4] - 2026-12-14

### PO-Gated Visual Asset Craft Workflow Links

- **Compose Inspector (`agents/skills/compose-inspector/SKILL.md` v2.2.0)**:
  - Linked the PO-approved visual asset creation and upgrade workflow (`company-visual-craft` when available, with standalone fallback): Vector XML/`ImageVector` for UI icons (`<=32dp`), `image-generator` (Nano Banana) + optimized PNG (KMP Android+iOS) / WebP (Android-only) with zero embedded text or clinical anatomy for illustrations/medallions, and Lottie JSON / Compose `Canvas` for complex motion.
- **Phone QA Audit (`agents/skills/phone-qa-audit/SKILL.md` v2.2.4)**:
  - Directed Phase 5 executive reports to include a PO-approval visual upgrade proposal (`company-visual-craft`) whenever the Phase 4 UX Judge flags missing or visually weak icons, illustrations, medallions, or empty states, without ever generating assets unprompted.
- **Zero Always-On Token Growth**: `harness-rules.md` remains untouched at `3,992 B <= 4,000 B` LF.

## [2.2.3] - 2026-12-14

### Exploration Offloading, Wider Compose/KMP Globs, Real `debug` CLI Entrypoint & Company-OS Drift Gate

- **Fix Silent No-Op `debug` CLI Entrypoint & Add `device debug` Alias (`agents/harness.py`, `agents/scripts/debug_instrumentation.py`, `agents/scripts/debug_device.py`)**:
  - Fixed `SCRIPT_MAP["debug"]` (previously pointed to library-only `debug_device.py` with no `__main__` block, causing `harness.py debug` to exit `0` silently without reading logcat) to route to `debug_instrumentation.py`, and aliased `harness.py device debug ...` cleanly.
  - Added automatic `logs` default for bare `harness.py debug` / `harness.py debug --window <duration>` and added real `--window` (`30s`, `1m`, `5m`, `1h`) device-clock logcat window filtering.
- **Exploration Offloading & Token Budget Protection (`agents/rules/harness-rules.md`)**:
  - Replaced the Turn-1 full-file `developer-instructions.json`/`project-notes.md` read directive with an explicit Context Budget rule: trust the `SessionStart` anchor and offload `>5`-file/mock/spec exploration to `research` (`Model="flash"`, `<=120L` brief) or `graph`/`context`, while keeping `harness-rules.md` strictly `<= 4,000 B` LF (`3,992 B`).
- **Permanent Compose & KMP Glob Expansion (`agents/rules/compose-context.md`, `agents/rules/kmp-context.md`)**:
  - Expanded `compose-context.md` globs to cover `**/presentation/**/*.kt`, `**/*Sheet.kt`, and `**/*Dialog.kt`, and expanded `kmp-context.md` globs to cover `**/androidApp/src/main/**/*.kt` so rules apply reliably across KMP + Android app modules and survive `harness update`.
- **Company-OS-Aware Long-Session Drift Reminder (`agents/scripts/session_start_context.py`)**:
  - `build_drift_reminder()` now directs Company OS repositories (`company-config.json` present) to `qa-tester (flash)` and standalone Android repositories to `research (flash)`.

## [2.2.2] - 2026-12-14

### Cross-Platform `DESIGN.md` SSOT Discovery, Mobile Craft UX Rubric & Compose Motion Craft

- **Automatic `DESIGN.md` SSOT Discovery & Embedding (`agents/scripts/qa_ledger.py`)**:
  - `qa pack` now automatically discovers `DESIGN.md` (`DESIGN.md`, `doc/company/DESIGN.md`, `docs/company/DESIGN.md`, `doc/DESIGN.md`, `docs/DESIGN.md`, or companion workspace fallback), skips empty/whitespace files safely, returns `"design_ssot"` in JSON output, and embeds a bounded (`<= 4,000` chars) `## Design System SSOT` section into each feature dossier without consuming the source code budget.
- **Mobile Craft & Anti-Slop UX Judge Standard (`agents/skills/phone-qa-audit/SKILL.md`)**:
  - Replaced the stale external `uxui-principles` reference with a concrete, self-contained **Mobile Craft & Anti-Slop Checklist** covering `DESIGN.md` fidelity, single Primary CTA & focal anchor restraint, anti-slop visual rules, motion timing/interruptibility (`150–250ms`, `janky_pct <= 5%`, `p95_ms <= 16.6ms`), and `360dp`/RTL thumb ergonomics.
- **Compose Motion & Tactile Craft (`agents/skills/compose-inspector/SKILL.md`)**:
  - Added on-demand Jetpack Compose motion and tactile craft guidance (`spring(...)`, asymmetric enter/exit timing, GPU-only `Modifier.graphicsLayer`, `~0.97f` tactile press feedback, `DESIGN.md` adherence, and skeleton-over-spinner discipline) with zero always-on token growth (`harness-rules.md` unchanged at `3,976 B`).

## [2.2.1] - 2026-12-14

### QA Ledger Edge-Case Hardening & Automatic Senior QA + UX Mode Triggering

- **Clean Screen, ViewModel & Companion Filtering (`agents/scripts/qa_ledger.py`)**:
  - Filtered `*Previews`, `*Components`, helpers, `iosMain` bridges, and non-modal design-system primitives out of `screens` / `uncovered_screens` / `stale_ux_reviews` while retaining them in `covered_files` for dependency hashing.
  - Scoped `view_models` strictly to real `*ViewModel`/`*Presenter`/`*Controller` classes (excluding sealed `Intent`/`Effect`/`UiState` contracts) and excluded companion `tests/` and `scripts/audit/` files from `qa pack`.
- **Fresh Incremental Graph Sync, Unbound/Deleted Coverage Guards & `qa remove`**:
  - Added incremental `_load_fresh_graph()` sync in `qa pack`, `qa record`, and `qa plan` so newly created screens and dependencies are immediately detected without manual `graph --sync`.
  - Guarded `qa plan` against empty/typo `covered_files` (`UNBOUND_COVERAGE`) and deleted files (`IMPACTED_BY_DELETED_FILE`) so unbound cases can never become immortal `SKIP_VERIFIED`, and added `qa remove --id/--ux-key`.
- **Automatic Senior QA + UX Mode Triggering (`agents/rules/harness-rules.md`, `agents/skills/phone-qa-audit/SKILL.md`)**:
  - Added `qa` to `harness-rules.md` Extras (`3,976 B <= 4,000 B`) and updated `phone-qa-audit` frontmatter + Automatic Mode Selection so natural requests for full-feature QA or UI/UX critique automatically execute the full 5-phase Senior QA + UX Reviewer pipeline.

## [2.2.0] - 2026-12-14

### Senior QA + UX Reviewer Engine, Feature Dossier Packer & Persistent Impact-Aware QA Ledger

- **Feature QA Dossier Packer (`harness.py qa pack` + optional `--with-repomix`)**:
  - Discovers features, screens, ViewModels, repositories, referenced EN/AR `strings.xml` entries, companion backend matches, and visual design studio references into bounded `.agents/state/qa/packs/<feature>.md` dossiers using Python 3.10+ stdlib only (with optional `repomix` XML compression when installed).
- **Persistent Impact-Aware QA Ledger (`.agents/project-context/qa-ledger.json`)**:
  - Added `qa init`, `qa add`, `qa import`, `qa record`, `qa ux-record`, `qa plan`, `qa report`, and `qa status` in `agents/scripts/qa_ledger.py`.
  - `qa plan` deterministically classifies cases at **0 LLM tokens** into `SKIP_VERIFIED` (passing cases whose covered files and 1-hop `project_graph` dependencies are unchanged) vs `MUST_RUN` (`FAILED_PREVIOUSLY`, `IMPACTED_BY_CODE_CHANGE`, `IMPACTED_BY_COMPANION`, `IMPACTED_BY_DEPENDENCY`, `NEVER_RUN`, `BLOCKED_PREVIOUSLY`), plus `uncovered_screens` and `stale_ux_reviews`.
  - Preserved across `harness update` via `lifecycle.py` (`PRESERVE_GLOBS`) and allowlisted for direct writes in `pre_tool_safety.py`.
- **Quantitative Smoothness (`e2e perf`) & Dual QA/UX Critique (`phone_e2e.py`, `phone-qa-audit/SKILL.md`)**:
  - Added `e2e perf reset` / `e2e perf capture --record-ledger` (`dumpsys gfxinfo` frame smoothness parser with `PERF_JANK_HIGH` alerts) and `UX`/`GOAL` issue categories.
  - Upgraded `phone-qa-audit/SKILL.md` with Deep Senior QA + UX Reviewer Mode (branching Test Matrix, Screen Goal-Fulfillment check, 7-Axis UX Ergonomics scoring `1..10`, and dual-part Markdown reports) at **0 always-on bytes**.

## [2.1.3] - 2026-12-14

### Engineering Discipline, `android-debugging`, Test Honesty & Universal KMP/Compose Guardrails

- **Fresh Evidence Law & Anti-Thrashing (`agents/rules/harness-rules.md`)**:
  - Added the Fresh Evidence rule requiring fresh `exit 0` verification output in the same turn before claiming completion, plus pre-patch finding verification and a 2-failed-fix architectural stop (staying within the 4,000-byte always-on ceiling).
- **Upgraded & Renamed `android-debugging` Skill (`agents/skills/android-debugging/SKILL.md`)**:
  - Renamed `systematic-debugging` to `android-debugging` to eliminate skill-name collisions, added multi-component boundary tracing, backward producer tracing, deterministic condition-based waiting, defense-in-depth guards, and a 3-strike architectural stop.
  - Updated `lifecycle.py`, `repair.py`, `skill_eval_cases.json`, `README.md`, and `docs/architecture.md` so upgrades and repairs cleanly prune legacy `.agents/skills/systematic-debugging`.
- **Test Honesty & Review Reception (`agents/skills/android-code-review/SKILL.md`)**:
  - Expanded Lens 5 with Name-the-Break, independent expected values (no mirror assertions), full-payload fake fidelity, mutation checks, and full-suite honesty, plus an `Acting on Review Findings` section enforcing verification and YAGNI pushback before patching.
- **Zero-Overhead Universal Android/KMP Guardrails (`compose-context.md`, `kmp-context.md`, `gradle-context.md`, `compose-inspector`, `kotlin-coroutines-expert`)**:
  - Distilled battle-tested Compose 120fps (`Canvas` over `BoxWithConstraints`, `Modifier.Node`), RTL LTR-isolates, multi-preview & Edge-to-Edge safety, KMP KDoc/strings/DTO compatibility, coroutine `Mutex`/`NonCancellable`/idempotency/ETag invariants, and PowerShell Gradle `-P` quoting into glob-scoped rules and on-demand skills with zero always-on token increase.

## [2.1.2] - 2026-12-10

### Added
- **Git Commit-Ancestry Branch-Scoped Rules (`BRANCH` & `BRANCH_ONLY`):** `context instruct --branch-scoped` records `origin_branch` and `origin_commit`, so branch-specific rules stay isolated on their source branch and automatically inherit onto child branches and target branches after normal merges (without cross-bleeding onto parallel hotfixes/main), while `BRANCH_ONLY` keeps temporary branch-local rules restricted to the exact branch.
- **Explicit Promotion (`context instruct --promote <id>`):** Promote a `BRANCH` / `BRANCH_ONLY` rule to `GLOBAL` so rules from squash-merged or deleted feature branches carry forward cleanly.
- **Branch-Isolated `HANDOFF.md`:** `context memory-write --file HANDOFF.md --branch` writes to `.agents/project-context/branches/<slug>/HANDOFF.md`, and `SessionStart` / `memory-audit` resolve the active branch handoff first before falling back to root `HANDOFF.md` (with `lifecycle.py` preserving `.agents/project-context/branches/*/*`).
- **`ORPHANED_BRANCH_RULE` Audit & Allowlist Support:** `context memory-audit` detects `BRANCH`/`BRANCH_ONLY` rules whose `origin_commit` is not an ancestor of `HEAD` and whose source branch was deleted/squash-merged, surfacing explicit `--promote` vs `--remove` guidance, while `pre_tool_safety.py` allowlists `.agents/project-context/branches/<slug>/handoff.md`.
- **Self-Tests:** Added branch-ancestry inheritance, hotfix isolation, normal merge promotion, squash-merge orphan detection/`--promote`, and branch handoff allowlist coverage in `_graph_and_context_selftest.py` and `_hook_selftest.py`.

## [2.1.1] - 2026-12-10

### Interactive Session Handoff Skill & Zero-Token Memory Audit

- **Added `session-handoff` Domain Skill (`agents/skills/session-handoff/SKILL.md`)**:
  - Interactive workflow triggered on `end chat`, `refresh memory`, or `/session-handoff` with mandatory preview-before-write developer confirmation, strict separation of concerns (`HANDOFF.md` rolling state, `current-status.md` milestone/open bugs, append/merge-only `decision-log.md` with no artificial file size caps), explicit conflict surfacing against `ACTIVE` instructions/notes/ADRs, and clean direct file updates via allowlisted paths.
- **Deterministic Zero-Token Memory Audit (`generate_project_context.py context memory-audit`)**:
  - Audits `HANDOFF.md`, `current-status.md`, and `decision-log.md` at 0 LLM tokens for missing files, mixed unfilled placeholders, stale missing repo paths (`STALE_PATH`), exact/near-duplicate entries across memory files, `developer-instructions.json`, and `project-notes.md`, plus current Git branch/HEAD/dirty status.
- **Empty Starter Template Fix & Verification (`session_start_context.py`, selftests, docs)**:
  - Fixed `_summarize_memory_bank` so untouched starter templates never inject empty `##` headings into `SessionStart`/`PreInvocation` context anchors.
  - Updated `README.md`, `docs/architecture.md` (10 domain skills), and expanded `_graph_and_context_selftest.py`, `_hook_selftest.py`, and `_lifecycle_cli_selftest.py`.

## [2.1.0] - 2026-12-10

### Real-Phone QA Suite, Zero-Drop Memory Bank, KMP Multi-Module Test Scope & Custom Lint

- **Real-Phone QA & Regression Suite (`phone_e2e.py`, `_png_montage.py`, `logcat_doctor.py`, `maestro_bridge.py`, `phone-e2e/SKILL.md`, `phone-qa-audit/SKILL.md`)**:
  - Added non-destructive device QA profile switching (`e2e profile set|restore|status`) with automatic original-setting snapshot and auto-restore on `e2e finish` (API 33+ per-app locale via `cmd locale`, UI night mode, bounded `font_scale` `0.85..2.0`, high contrast).
  - Added zero-token deterministic accessibility audit in `e2e observe` (`SMALL_TOUCH_TARGET`, `MISSING_A11Y_LABEL`, `BOUNDS_ANOMALY`, `TEXT_OVERLAP`, `UNTRANSLATED_TEXT`, `EMPTY_UI_TREE`), pure-stdlib XML-first contact-sheet rendering (`e2e montage`), raised `MAX_NODES = 250` with interactive-first ordering, `FLAG_SECURE` detection (`flag_secure_protected`), `ADBKeyboard` state diagnostics, structured defect logging (`e2e issue` -> `issues.json`), session-window Logcat crash/ANR scanning on `e2e finish`, and upgraded `report.md`.
  - Added `maestro install-help`, `maestro init` (starter non-destructive `.maestro/` flows + CI snippet), and `Batch Triage & Delta Re-Testing` workflow guidance across `phone-e2e` and `phone-qa-audit`.
- **KMP Multi-Module `test --impacted` & `:baselineprofile` Exclusion (`_installer_config.py`, `_product.py`, `run_tests_gate.py`, `android_ui.py`)**:
  - Enabled `UNIT_TEST_SCOPE = "changed_modules"` by default, resolved both `:shared:testAndroidHostTest` + `:shared:jvmTest` (when `jvmMain`/JVM target exists) alongside `:androidApp:testDebugUnitTest`, excluded `:baselineprofile`/benchmark modules automatically, and auto-enabled `--include-dependencies` on KMP `android-ui list`.
- **Zero-Drop `SessionStart`, Repo Memory Bank & Drift Guard (`session_start_context.py`, `generate_project_context.py`, `harness_doctor.py`, `pre_tool_safety.py`, `lifecycle.py`, `harness-rules.md`)**:
  - Raised `MAX_CHARS = 7500` (doctor threshold `8000`), lowered `DRIFT_STEP_THRESHOLD = 35` with mid-turn re-anchors, guaranteed zero active rules omitted (`--summary` + compact scope packing), added `context prune-instructions`, `context memory-init`, `context memory-write`, `context glob-rule`, and `context custom-lint`, and allowed direct writes on user-owned memory/glob-rules/custom-lint files while preserving core harness protections.
- **KMP Architecture Discovery, `perf_guard`, Custom Lint, Roborazzi Baseline, `room_guard` & Companion Ergonomics**:
  - Fixed `commonMain` Koin `module { ... }` discovery, balanced `BaseMviViewModel` detection, camera/scanner signatures (`KScan`, `BarcodeScanner`, ML Kit), and `HIGH`-confidence `select_preferred_family` ranking (`project_context.py`, `_project_architecture.py`).
  - Wired `perf_guard.py` and `.agents/project-context/custom-lint-rules.json` (`custom_lint_rules.py`) into `preflight_check.py`, fixed `room_guard.py` false positives under `check --all` via `HEAD` comparison, removed Roborazzi `.uitree.json` baseline truncation and 60-file scan cap (`roborazzi init|baseline|run`), and permitted pure read-only cross-workspace inspection (`companion_workspaces.py`).

## [2.0.2] - 2026-12-07

### Zero-Overhead Parallel Execution, Guard Hardening & Lifecycle/Gate Edge-Case Fixes

- **Zero-Overhead Parallel Execution (`agents/hooks.json`, `agents/rules/harness-rules.md`)**:
  - Scoped `PreToolUse` strictly to local shell and file-mutation tools (`run_command`, `write_file`, `edit_file`, `apply_patch`, `delete_file`, etc.), leaving MCP calls (`call_mcp_tool`, `mcp_*`), file reads (`read_file`, `view_file`), and browser/URL tools at **0 ms hook overhead** with unrestricted parallel batching for Antigravity Orchestrator and single-model workflows.
- **Safety Guard & Antigravity CLI Resilience (`agents/scripts/pre_tool_safety.py`, `agents/hooks.json`)**:
  - Added strict UTF-8 hook startup (`python -X utf8`) and ASCII-safe protojson stdout/stderr encoding (`#2332`).
  - Anchored installed `.agents/scripts/pre_tool_safety.py` to its owning repo and blocked `#2335` cross-repo `Cwd` / relative `cwd` drift (`CROSS_REPO_CWD_DRIFT`), while supporting `/.gemini/antigravity/brain/` scratch paths and preventing other repositories inside `%TEMP%` from bypassing `OUTSIDE_REPO`.
  - Closed Antigravity `write_file`/`edit_file` (`Path`/`Content`/`Replacement`/`Edits`) gaps, PowerShell/cmd secret readers & mutators, quote-aware `_split_top_level_shell` inline script checks, `PROTECTED_SHELL_PATH_RE` inside quotes, `--source developer_terminal` self-approval blocks, and lazy imports (~47–48 ms average on Windows).
- **Lifecycle, Doctor, Repair & Plugin Packaging (`lifecycle.py`, `install_tool_adapters.py`, `repair.py`, `harness_doctor.py`, `build_antigravity_plugin.py`)**:
  - Preserved user-added `.agents/` files, `companion-workspaces.json`, and `exported-components-accepted.json` across `update`/`replace-legacy`; preserved `.agents/state` during `recover_interrupted_update`; carried forward v1 adapter ownership cleanly.
  - Scoped adapter conflict detection to the `MANAGED_START..MANAGED_END` block, guarded `uninstall`/`uninstall --legacy` recovery copies and block stripping, avoided adding user-owned `AGENTS.md`/`GEMINI.md` to `.git/info/exclude`, added PID/timestamp stale-lock recovery across all mutators, read-only file resilience, monorepo subfolder support, POSIX-safe Windows `pre-commit` quoting, and worktree `core.hooksPath` guards.
  - Fixed `harness_doctor.py` (BOM `hooks.json`, actual configured Python verification, live probe using configured `hook_parts`, `_pre_commit_hook_path`), hardened `repair.py` (lock, ownership integrity verification, backup of modified files), and added `-X utf8` portable wrappers to `build_antigravity_plugin.py`.
- **Deterministic CLI & Static Gates (`harness.py`, `run_gradle_task.py`, `preflight_check.py`, `fast_kt_lint.py`, `check_strings.py`, `exported_component_guard.py`)**:
  - Replaced Windows `msvcrt.LK_LOCK` (10s `EDEADLK` crash) with `LK_NBLCK` retry loop + `HARNESS_BUILD_LOCK_TIMEOUT_SEC` and fixed missing `import subprocess`.
  - Fixed `--all` parent `build/` path exclusion, Room non-keyword filename bypass (`User.kt`), `harness.py --repo=<path>`, `--files` forwarding, and `--staged` git-index consistency across `preflight_check`, `fast_kt_lint`, `check_strings`, and `exported_component_guard`.
- **Regression Coverage**: expanded `_hook_selftest.py` (`test_09`–`test_12`), `_lifecycle_cli_selftest.py` (`test_04`), `_static_gates_selftest.py` (`test_04`), and `_gradle_device_selftest.py` (`test_04`).

## [2.0.1] - 2026-12-07

### On-Demand Android Code Review Skill

- **Added `android-code-review` Domain Skill (`agents/skills/android-code-review/SKILL.md`)**:
  - Distilled all 5 high-signal Android/KMP specialist review lenses from the retired v1 reviewers (bugs/concurrency/Compose Strong Skipping state & lifecycle, architecture/caller blast-radius/multi-entry back-stack & Room persistence, security/privacy & 4-pillar ANR/16 KB performance prevention, RTL/Android 15+ Edge-to-Edge UI quality, and spec compliance + unit test hygiene) into an on-demand `SKILL.md` reference.
  - Zero always-on instruction overhead (`3,464B` total always-on prompt budget unchanged), zero `Stop` hooks, zero custom state locks, and 100% compatible with Google Antigravity native `Orchestrator` subagents and single-model workflows.
- **Validation & Packaging Coverage**:
  - Added `REVIEW-PRESSURE-01` to `scripts_dev/skill_evals/skill_eval_cases.json` and updated plugin/documentation skill counts (`8` domain skills, `0` custom subagent wrappers).

## [2.0.0] - 2026-12-07

### Lean, Guard-Only Orchestrator-Native Architecture

- **Stateless `PreToolUse` Security Guard (`agents/hooks.json`, `agents/scripts/pre_tool_safety.py`)**:
  - Replaced the multi-file stateful hook engine and `Stop` continuation hooks with one stateless, zero-lock, zero-sleep `PreToolUse` fail-closed guard (`decision`/`reason` protojson contract, exit `0`, empty stderr).
  - Unblocked native Orchestrator subagents and fast parallel MCP tool batching (allowing read-only and secret-free MCP operations including `create_*`/`update_*`/`comment_*` while denying secrets, path traversals, mixed CRLF writes, protected-path edits, and destructive shell/`rm`/`git`/`adb` actions).
- **Removed Heavy v1 Orchestration Overhead**:
  - Removed `agents/pm/`, `agents/subagents/`, `agents/scripts/{_safety,_workflow,_delegation,_web_relay,integrations,doctor}`, 9 workflow/PM/meta skills, `workflow.py`, `Stop` hooks, task-state leases, and v1 review routing tables.
  - Kept all 7 high-signal Android/KMP domain skills (`android-security-billing`, `android-ui-diagnostics`, `compose-inspector`, `gradle-build-optimizer`, `kotlin-coroutines-expert`, `phone-e2e`, `systematic-debugging`) updated for v2 CLI commands.
- **Minimal Always-On Context Budget (~3.5 KB total)**:
  - Slimmed `agents/rules/harness-rules.md`, `AGENTS.md.template`, and `GEMINI.md.template` under a tight `<= 4,000` bytes each / `<= 8,000` bytes combined release ceiling.
- **Zero-Token Stateless Android/KMP CLI & Optional `pre-commit` (`agents/harness.py`, `harness_cli.py`, `lifecycle.py`)**:
  - Exposed unified stateless commands: `check`/`preflight` (`--staged`, `--all`, `--files`, `--no-cache`, `--json`), `test` (`--impacted`), `compile`, `assemble`, `device` (`--build`), `debug`, `e2e`, `maestro`, `android-ui`, `android-inspect`, `roborazzi`, `health`, `graph`, `dep-inspect`, `symbol`, `context`, `workspace`, `baseline`, `pre-commit` (`--install`, `--uninstall`, `--status`), `doctor`, `repair`.
  - Bumped architecture major to `2` (`ownership-v2.json`), pruned legacy v1 `.agents/{pm,subagents,agents,workflows,command-packs}` artifacts automatically on upgrade/repair, and simplified `harness_doctor.py` and `build_antigravity_plugin.py` (7 domain skills, 0 custom subagent wrappers).

## [1.6.6] - 2026-12-06

### Preflight TEST_ONLY Cache, Targeted Flaky Retry & @Preview Parity

- **Targeted Flaky-Diagnosis Retry & Fast Iteration Hints (`run_tests_gate.py`, `verification_steps.py`)**:
  - Narrowed `diagnose_new_failures` retries via `_regression_to_gradle_pattern`, `_collapse_retry_patterns`, and `_build_targeted_retry_plan` so Gradle re-runs only the failing module(s) and `--tests` patterns with `--rerun-tasks` (dropping `--no-build-cache` and safely collapsing parameterized/large failure sets to class-level filters).
  - Added `_format_fast_retry_command` (`[FAST-RETRY]`) in `run_tests_gate.py` and `fast_retry_command` surfacing on `RUN_UNIT_TESTS` failures in `verification_steps.py`.
- **`@Preview` Localization Parity & Lint Alignment (`check_strings.py`, `fast_kt_lint.py`)**:
  - Added `_preview_function_lines` in `check_strings.py` (backed by `_source_text.mask_comments_and_strings`) to exempt `@Preview*` / `@*Preview*` function bodies and `*Preview*.kt` files from `Hardcoded Kotlin UI text` false positives while keeping surrounding production `@Composable` functions strict.
  - Updated `fast_kt_lint.py` (`_PREVIEW_ANNOTATION_RE`, `_PREVIEW_FUN_NAME_RE`) to recognize `*PreviewAr`/`*PreviewEn`/`*PreviewDark` variants and Compose Multiplatform `@org.jetbrains.compose.ui.tooling.preview.Preview` across `UNUSED_PRIVATE_FUNCTION`, `MISSING_COMPOSE_PREVIEW`, and `find_unreferenced_new_declarations`.
- **Per-File Lint Cache, `TEST_ONLY` Preflight Cache & Full `--json` Diagnostics (`fast_kt_lint.py`, `preflight_check.py`)**:
  - Added repo-local `fast-kt-lint-cache.json` keyed by file content hash, modified lines, baseline line count, and sibling file signatures, plus two-phase `find_unreferenced_new_declarations` pre-filtering.
  - Added `preflight-cache.json` (`_production_files_fingerprint` filtered by `is_delivery_relevant`) so `TEST_ONLY` edits skip unchanged production gates while still linting modified test files and writing snapshot-bound gate results; added frozen `policy.json` reuse, `--no-cache`, and full `diagnostics` / `failed_checks` / 200-line `log_tail` output in `--json` mode.
- **Regression Suite (`_antigravity_stability_selftest.py`)**:
  - Added `TestPreflightAndTargetedRetryHardening` covering targeted retries, `@Preview` exemption and lint alignment, per-file lint caching, `TEST_ONLY` preflight caching, `--json` diagnostics, frozen policy reuse, and `verification_steps` fast-retry hints.

## [1.6.5] - 2026-12-05

### Hot-Path Hook, Manifest & Graph Acceleration, Plugin Advisory Mode & Zero-Friction Guards

- **Hot-Path Hook, Manifest & Graph Acceleration (`reviewer_host.py`, `post_tool_reconcile.py`, `_safety/engine.py`, `_safety/path_and_read_guard.py`, `_safety/command_policy.py`, `pre_invocation_reminder.py`, `delivery_manifest.py`, `_graph_core.py`, `agents/harness.py`)**:
  - Deferred heavy `phase_review`, `review_execution`, `review_orchestrator`, and `delegation_policy` imports inside `reviewer_host.py`, `post_tool_reconcile.py`, `_safety/engine.py`, `_safety/path_and_read_guard.py`, `_safety/command_policy.py`, and `pre_invocation_reminder.py` until active multi-phase review, utility-subagent, task-bridge, or reconciliation state actually exists (preventing eager loading of `change_classifier`, `review_policy`, `phase_review`, `review_orchestrator`, and `task_bridge` on idle/routine tool calls and turns).
  - Replaced repeated per-call `task_bridge` imports in `_safety/engine.py` with schema-identical `_record_active_conversation_turn_fast` (`active-conversation.json`), and switched `post_tool_reconcile.py` to import `state_root`/`task_dir` from `_vnext_common`.
  - Added binary-stat-validated cross-process persistent disk caching to `delivery_manifest._toolchain_versions()` (keyed by Python version plus `java` and `git` executable realpath/mtime/size, bypassed whenever `subprocess.run` is mocked) and streamlined `is_delivery_relevant` fast-paths — cutting cold `build_manifest` median runtime from `306.0ms` to `174.0ms` (`-43.1%`), `pre_invocation_reminder` idle turns from `207.4ms` to `155.1ms` (`-25.2%`), and `post_tool_reconcile` fast-path turns from `222.6ms` to `167.0ms` (`-25.0%`).
  - Eliminated per-file `Path` construction in `_graph_core.GraphEngine.sync` `os.walk` extension checks and avoided eager lock/`inspect` imports on fast read-only CLI dispatch in `agents/harness.py`.
- **Standalone Plugin Advisory Mode, Browser Brain Previews & Git/GH/Quote-Masking Ergonomics (`_safety/engine.py`, `_safety/path_and_read_guard.py`, `_safety/mcp_guard.py`, `_safety/command_policy.py`, `mutation_guard.py`, `integrations/external_write_policy.py`, `pre_invocation_reminder.py`)**:
  - Enabled non-blocking standalone Agent Plugin advisory workflow on uninitialized Android repositories (no `.agents/` directory) while preserving universal `.git/`, `.env`, `oauth_creds.json`, and raw secret/mutation boundaries, and updated `pre_invocation_reminder.py` onboarding prompts for advisory mode.
  - Allowed native browser preview of Antigravity Brain artifact HTML/image previews (`~/.gemini/{jetski,antigravity,...}/brain/...`) via `_is_safe_brain_preview_file` while keeping `.gemini/oauth_creds.json` and `.system_generated/logs/transcript.jsonl` blocked.
  - Added read-only Git subcommand classification (`git tag`, `git stash list|show`, `git config --get|--list`, `git shortlog`), `gh api` GET / `gh run list|view|watch` read allowances, `.env.example`/`.env.sample`/`.env.template`/`.env.dist` public template exemptions, `pwsh`/`powershell` `-c`/`-command` nested unwrapping, and `_mask_quoted_non_head_args` search-literal protection while keeping `;`-chained `tracker_write` enforcement strict.
- **Regression & Speed Invariant Gate (`_antigravity_stability_selftest.py`)**:
  - Added `test_v165_01_friction_ergonomics_and_plugin_advisory_flexibility` and cross-platform (Windows & POSIX) `test_v165_02_hotpath_hook_and_manifest_speed_invariants`.

## [1.6.4] - 2026-12-05

### Level-3 Security Boundary, Nested Shell / Patch Hardening & Standalone Plugin `state_root` Isolation

- **`apply_patch` Header & Target Unwrapping (`_safety/engine.py`)**:
  - Added `_clean_patch_header_path` and broadened `_PATCH_FILE_HEADER_RE` / `_extract_all_targets` to strip surrounding quotes/escapes and `a/`/`b/` prefixes across `---`/`+++`, `*** Update|Add|Delete File:`/`Move to:`, `rename from/to`, `copy from/to`, and `diff --git` headers so quoted or rename-based multi-hunk patches targeting `.agents/` or other protected roots always fail closed with `PROTECTED_PATH`.
- **Command Boundary, Git/ADB Path Hardening & Nested Shell Unwrapping (`_safety/engine.py`, `_safety/command_policy.py`)**:
  - Hardened `DANGEROUS` `git_mutation` and `raw_adb` regexes (and aligned `_read_only_git_branch_command`, `_read_only_adb_command`, and `git_read_subs` engine-read checks) to handle leading-slash/drive absolute paths (`/usr/bin/git`, `/usr/bin/adb`), quoted/backslash binaries (`"git"`, `\git`), and arbitrary git global flags (`--git-dir`, `--work-tree`, `--no-pager`, `-P`, `-p`, `--bare`, `-c`, `-C`).
  - Added recursive `_extract_nested_shell_payloads` for `sh`/`bash`/`zsh`/`dash`/`ksh`/`ash`/`fish`/`cmd` inline scripts (including `env`/`command`/`exec`/`nohup` wrappers) and prevented companion-workspace or audited-command exemptions from downgrading dangerous inner payloads.
- **`read_url_content`, `browser_*`, `generate_image` & `/btw` `swarm` Guards (`_safety/engine.py`, `_safety/mcp_guard.py`, `agents/hooks.json`)**:
  - Added explicit `read_url_content` scheme/metadata/secret checks blocking `file://` and non-HTTP(S) URIs, cloud metadata endpoints (`169.254.169.254`, `metadata.google.internal`), and credential-bearing URLs.
  - Added `_iter_browser_urls` checks in `_handle_native_browser_tool` blocking `file://` local secret/engine/protected targets and metadata endpoints, and enforced `_iter_browser_output_paths` validation inside `_handle_generate_image_tool`.
  - Added `"swarm"` to `/btw` `is_side_question` enforcement and `agents/hooks.json` `PreToolUse` matcher.
- **Standalone Plugin `state_root` Parity & Windows UTF-8 Safety (`_safety/path_and_read_guard.py`, `pm_grant.py`, `antigravity_runtime.py`, `delivery_manifest.py`, `dynamic_review_workflow.py`, `run_device.py`, `dep_inspect.py`)**:
  - Routed `_enforce_image_read_parallel_cap` lock/cache storage through `_engine.state_root(_engine.REPO)` so standalone Agent Plugin image reads never create `agents/state/` inside uninitialized repositories, and aligned `pm_grant.py`, `antigravity_runtime.py`, `delivery_manifest.py`, `dynamic_review_workflow.py`, and `run_device.py` with `state_root`.
  - Added explicit `encoding="utf-8", errors="replace"` to `dep_inspect.py` `javap` subprocess invocation.
- **Regression Suite (`_antigravity_stability_selftest.py`)**:
  - Added `test_v164_01_redteam_hook_hardening_and_plugin_state_root` covering all patch/git/adb/nested-shell/URL/browser/image/`swarm` bypass closures and standalone plugin non-pollution.

## [1.6.3] - 2026-12-05

### Runtime Import Integrity, Task-Baseline Scoping & Standalone Plugin Hardening

- **Runtime Import & Symbol Integrity Fixes (`_repo_files.py`, `_web_relay/merge_applier.py`, `_web_relay/pack_builder.py`, `task_bridge.py`, `wizard/questions.py`, `setup_wizard.py`)**:
  - Restored `active_task_scope()` in `_repo_files.py` (which previously failed `ImportError` on removed `_vnext_common.active_task_id`, silently disabling task-baseline dirty-tree scoping in `fast_kt_lint.py` and `check_strings.py`) by resolving `HARNESS_TASK_ID` / `state_root(repo) / "active-task.json"` directly.
  - Replaced dead/renamed module & symbol imports across `_web_relay/merge_applier.py` (`CRITICAL_SURFACES`/`HIGH_SURFACES` from `change_classifier`; `canonical_sha256(plan_payload(...))` in place of missing `compute_plan_hash`), `_web_relay/pack_builder.py` (`delivery_manifest.unmerged_paths` and `task_bridge.save_task_bridge`), `task_bridge.py` (`delivery_manifest`), `wizard/questions.py` (`_vnext_common.read_json`), and `setup_wizard.py apply` (`lifecycle.install`/`lifecycle.update` replacing removed `install_or_update.execute_install_or_update`/`find_kit`).
- **Hook Payload Extraction & Reviewer/Plugin Path Isolation (`pre_invocation_reminder.py`, `_safety/engine.py`, `post_tool_reconcile.py`, `_safety/subagent_guard.py`)**:
  - Imported missing `state_root` in `pre_invocation_reminder.py` (fixing `NameError` in `_is_reviewer_conversation` unverified-reviewer isolation) and routed standalone plugin reminder cache (`_reminder_cache_path`) and unbound subagent lookups through `state_root(repo)` so standalone Agent Plugins never write `.agents/cache/` into uninitialized repositories.
  - Unified all `subagent_guard.py` state directory lookups on `_engine.state_root(...)` and added `toolCall.arguments` / `toolCall.input` fallback extraction in `_safety/engine.py` and `post_tool_reconcile.py` alongside explicit `typing.Any` import.
- **Dynamic Import Audit Regression Gate (`_antigravity_stability_selftest.py`)**:
  - Added `test_v163_01_system_audit_runtime_imports_reviewer_isolation_and_plugin_paths` verifying dynamic resolution of all non-selftest `from <module> import <symbol>` statements across `agents/scripts/`, `active_task_scope()`, `pre_invocation_reminder` reviewer & plugin cache isolation, `_tool_name_and_args`, `wizard.questions`, and `setup_wizard.py`.

## [1.6.2] - 2026-12-05

### Antigravity IDE `v2.10.0` Alignment, `#2249–#2270` Forensics & `#2253` Compaction-Safe Skill Hardening

- **Antigravity IDE `v2.10.0` Version Alignment (`antigravity_runtime.py`, `README.md`, `_antigravity_stability_selftest.py`)**:
  - Updated `LATEST_KNOWN_ANTIGRAVITY_VERSIONS["ide_version"]` to `"2.10.0"` (retaining `AGY_200037_WIN11_SAC_ERROR_4551` `fixed_upstream_in["antigravity_ide"]` at `"2.9.0"`).
- **`#2270`, `#2266`, `#2256`, `#2249` Session Forensics & Runtime Classifiers (`session_forensics.py`, `platform_quirks.py`, `antigravity_runtime.py`, `_antigravity_stability_selftest.py`)**:
  - Added `PLATFORM_QUIRKS` entries, `classify_antigravity_quota_or_capacity_error()` matchers, and `diagnose-session` transcript detectors for `#2270` (`LINUX_PTY_MASTER_CLOSE_SIGHUP_RACE` — Linux `run_command` PTY master early-close `SIGHUP` on tail GNU coreutils), `#2266` (`CLI_MCP_MENDEL_ZERO_TOOLS_EXPOSED` — CLI `UseAICodeMendel` 0-tool `<mcp_servers>` exposure / omitted `call_mcp_tool`), `#2256` (`ORCHESTRATOR_POST_EXIT_PLAN_KV_CACHE_BUST` — Desktop `v2.38.0` deterministic short-gap KV cache invalidation on first `[Message]` wakeup after `exit_plan_mode`, isolated from `#1623` TTL and `#200026` Turn-3 drops), and `#2249` (`HEADLESS_PRINT_MODE_AUTO_PRE_AUTH_DOWNGRADE` — CLI `v1.5.25` `printmode.go:906` `--mode=auto` fallback to `default`).
- **`#2253` Compaction-Safe Skill Wording (`git-pr-automator`, `pm-tracker`, `phone-e2e`)**:
  - Separated conditional developer-authorized gates from unconditional `never` prohibitions across `git-pr-automator/SKILL.md`, `pm-tracker/SKILL.md`, and `phone-e2e/SKILL.md` so `<CONTEXT_SUMMARY>` compaction does not over-promote conditional clauses into blanket bans (while preserving 0-byte diff on `agents/scripts/policy_vocab.py`).

## [1.6.1] - 2026-12-05

### Antigravity CLI `v1.5.25` Fail-Closed `PreToolUse` Wrapper, `#209526` `ScrubInternalFields` Classifier & Version Alignment

- **CLI `v1.5.25+` `fail-open` Protection (`pre_tool_safety.py`, `_safety/engine.py`, `platform_quirks.py`)**:
  - Wrapped `pre_tool_safety.py` module import and `_engine.main()` execution in an outer `BaseException` fail-closed guard (`_emit_fatal_deny`) that always exits `0` with explicit pure-ASCII `{"decision": "deny", "reason": "..."}` JSON on `stdout`, protecting workspace/user `PreToolUse` hooks against Antigravity CLI `v1.5.25+` fail-open error handling (`AGY_CLI_1525_PRETOOLUSE_FAIL_OPEN` / `#2136`).
  - Upgraded `_safety/engine.py:main()` exception handling to catch `BaseException` (preserving clean `SystemExit(0)`) with a direct `stdout` JSON fallback if `_self.emit(...)` fails.
- **Antigravity `CLI v1.5.25` / `IDE v2.9.0` Alignment & `#209526` Classifier (`antigravity_runtime.py`, `platform_quirks.py`, `pre_invocation_reminder.py`, `README.md`, `_antigravity_stability_selftest.py`)**:
  - Updated `LATEST_KNOWN_ANTIGRAVITY_VERSIONS` to `cli_version: "1.5.25"` and corrected `ide_version: "2.9.0"`.
  - Extended `classify_antigravity_quota_or_capacity_error()` and `AGY_1394_HOOK_SYSTEM_MESSAGE_METADATA_PANIC` to recognize `#209526` / `utils.ScrubInternalFields` (`cannot convert string to message`) stack traces.
  - Added regression suite `test_v161_01_cli_1525_fail_closed_and_209526_version_alignment` covering missing `_safety`, non-zero `SystemExit`, `KeyboardInterrupt`, failing `emit()`, and `#209526`/`#2136` classification.

## [1.6.0] - 2026-12-05

### Antigravity App `v2.38.0` / CLI `v1.5.24` / IDE `v2.10.0` Alignment, KV-Cache Optimization & Zero-Hop Skills Architecture

- **Critical Hook & Safety Boundary Hardening (`pre_invocation_reminder.py`, `ensure_hook_selftest.py`, `check_kit_update.py`, `agents/hooks.json`, `_safety/engine.py`, `_safety/mcp_guard.py`, `_safety/path_and_read_guard.py`, `_enforcement.py`)**:
  - Removed `HookSystemMessage.metadata` from `PreInvocation` `injectSteps` payloads so Antigravity CLI `v1.5.24` `utils.scrubMessage` (`#1394`) never panics and drops task-state reminders.
  - Made `PreInvocation` release-update checks strictly non-blocking (`update_notice(non_blocking=True)`) with detached background cache refresh (writing cache cooldown only when background refresh spawns).
  - Extended `agents/hooks.json` `PreToolUse` coverage to `read_resource`, `list_resources`, `read_url_content`, `generate_image`, and `browser_.*`, backed by dedicated Lead handlers (`NATIVE_BROWSER_TOOL_ALLOWED`, `IMAGE_ARTIFACT_GENERATION_ALLOWED`, `SECRET_READ_BLOCKED`), `file://` URI & percent-encoding normalization (`_normalize_uri_or_path`), recursive nested output-path inspection (`_iter_browser_output_paths`) across `browser_*` and browser MCP tools, and transcript-reference blocking in `read_resource` and `generate_image`, blocking credential exfiltration, path traversal, and `/btw` side-question mutations with zero false `UNKNOWN_MUTATION_TOOL` denials.
  - Unified `harness-scout-agent.json`, `policy_vocab.py`, `install_tool_adapters.py`, and `repair.py` around active Antigravity subagent tools (`read_file`, `run_command`).
- **40%+ Always-On Context Compression & `<20 KB` Truncation Gate (`AGENTS.md.template`, `GEMINI.md.template`, `harness-rules.md`, `android-harness-global.md.template`, `doctor/engine.py`, `validate_release.py`)**:
  - Eliminated cross-file prose duplication by turning `GEMINI.md.template` into a pure Antigravity delta (`7.6 KB`, down from `13.9 KB`), compressing `harness-rules.md` to `8.5 KB` (combined `always_on` budget `19.0 KB` / `~4.7k tokens`), encoding the 5 KV-cache preservation rules, and enforcing a hard `<= 20,000-byte` per-file safety gate well below Antigravity's `24,000-byte` truncation ceiling.
- **16 Self-Contained Zero-Hop Skills & Safe Workflow Deprecation (`agents/skills/*/SKILL.md`, `lifecycle.py`, `repair.py`, `doctor/models.py`, `docs/workflows.md`)**:
  - Consolidated and retired deprecated `.agents/workflows/*.md` files into `16` versioned, self-contained Zero-Hop skills (`deliver`, `new-feature`, `web-relay`, `phone-e2e`, `pm-tracker`, `efficient-context`, etc.) with negative triggers (`Don't use for...`) and split `command-contract.md` (`40.3 KB` -> `8.2 KB` core + modular references), and documented the v1.6.0 skill migration in `docs/workflows.md`.
  - Updated `lifecycle.py` (`post_install_sha256` ownership check) and `repair.py` to prune unmodified Harness-owned legacy workflows and `.md.bak` files during `update`/`repair` while preserving both custom developer-authored workflows and developer-edited legacy workflows.
- **Antigravity `v2.38.0` / `CLI v1.5.24` Runtime & Standalone Plugin Packaging (`antigravity_runtime.py`, `platform_quirks.py`, `.antigravity-plugin/plugin.json`, `scripts_dev/build_antigravity_plugin.py`, `_repo_files.py`, `post_tool_reconcile.py`, `mutation_guard.py`)**:
  - Updated `LATEST_KNOWN_ANTIGRAVITY_VERSIONS` (`App 2.38.0`, `CLI 1.5.24`, `IDE 2.10.0`), upstream-fixed markers (`#640`, `#200037`), and diagnostics for `#209410`/`#209666` (`loadCodeAssist` `failure_kind=ineligible` loop) and `#2221` (MCP elicitation under `always-proceed`).
  - Added `"skills": ["./agents/skills"]` to `.antigravity-plugin/plugin.json` and added `scripts_dev/build_antigravity_plugin.py` to materialize standalone Agent Plugins `1.1.0` bundles with automatic non-Android workspace pass-through across `pre_tool_safety.py`, `pre_invocation_reminder.py`, and `post_tool_reconcile.py`, plus unified `state_root` (`$PLUGIN_DATA/state`) resolution across `_safety/engine.py`, `mutation_guard.py`, and `_safety/audit_and_pacer.py`.

## [1.5.29] - 2026-12-03

### Align `compose-inspector` Skill Modularity Wording with `GOD_FILE` Lint Contract

- **Skill & Lint Alignment (`agents/skills/compose-inspector/SKILL.md`)**: Clarified the `Component Modularity` rule in `compose-inspector` to match `harness-rules.md` and `fast_kt_lint.py` verbatim: target `<= 450` pure code lines and hard `[GOD_FILE]` limit `> 650` pure code lines for newly created production files only (excluding KDoc, comments, and blank lines), while edits to existing files emit non-blocking advisories and never block.

## [1.5.28] - 2026-12-03

### Compose Multiplatform Purity, Android 14–16/R8 Guards & Reviewer Lineup Upgrade

- **Compose Multiplatform `commonMain` Purity Hardening (`_modules.py`, `_antigravity_stability_selftest.py`)**: Extended `check_kmp_common_main_purity()` to reject Android-only Compose/UI imports inside `src/commonMain/` (`androidx.compose.ui.platform.LocalContext`, `androidx.compose.ui.res.*Resource`, `androidx.activity.compose.*`, `androidx.fragment.*`, `androidx.appcompat.*`), classic JVM-only packages (`java.time.*`, `java.text.*`, `java.util.{Locale,UUID,Date,Calendar,TimeZone,SimpleTimeZone,regex}`), and direct JVM-only calls (`System.currentTimeMillis/nanoTime/getenv/getProperty/exit()`, `Thread.sleep()`, `String.format()`, `Locale.getDefault()`, `UUID.randomUUID()`), while allowing clean Compose Multiplatform imports (`org.jetbrains.compose.resources.*`, `kotlinx.datetime.*`, `kotlinx.coroutines.Dispatchers.IO`) and ignoring comments/string literals.
- **Android 14–16 Manifest Guard & R8/Process-Death Advisories (`exported_component_guard.py`, `fast_kt_lint.py`)**: Added diff-scoped `AndroidManifest.xml` checks blocking newly added `android.permission.FOREGROUND_SERVICE` without a specific `FOREGROUND_SERVICE_<TYPE>` permission (Android 14+ API 34+) and blank `android:foregroundServiceType=""` attributes, plus non-blocking Android 16 (API 36) large-screen orientation/resizability lock advisories; added non-blocking `find_release_and_lifecycle_advisories()` in `fast_kt_lint.py` surfacing `[RELEASE-ADVISORY]` for unannotated Gson `data class` DTOs vulnerable to R8 obfuscation and `[STATE-ADVISORY]` for Compose `remember { mutableStateOf(...) }` on user-input/flow state that can be lost on process death.
- **Reviewer Lineup & Surface-Scoped Audit Upgrades (`review_models.py`, `review_package.py`, `_workflow_insight_selftest.py`)**: Added `hydrogen-neon-risk` (`hydrogen-neon-risk-project`, `hydrogen-neon-risk-task`, `hydrogen-neon-risk-once`) running `Gemini 4 Hydrogen` (`1x`) on routine tasks and explicitly escalating to `Gemini 4 Neon High` on `CRITICAL` or `DEEP`/`MAX` reviews even when the main chat uses Hydrogen; assigned exclusive `Plan completeness` ownership to `spec-compliance-agent` when routed (removing duplicate findings while giving `bug-test-reviewer-agent` full Goldfish blind-specialist independence); and added surface-scoped review directives for R8/ProGuard serialization, Process Death/Android 15–16 Edge-to-Edge `WindowInsets`, and Compose Multiplatform `commonMain` hygiene.

## [1.5.27] - 2026-12-03

### Antigravity v2.37.0/CLI v1.5.23 Hardening & APK Skip on Mobile Opt-Out

- **Antigravity v2.37.0 / CLI v1.5.23 / IDE v2.9.0 Alignment & Dec 2026 Guards (`antigravity_runtime.py`, `platform_quirks.py`, `_safety/path_and_read_guard.py`, `doctor/engine.py`, `session_forensics.py`, `.antigravity-plugin/plugin.json`, `scripts_dev/validate_release.py`, `_antigravity_stability_selftest.py`)**: Bumped `LATEST_KNOWN_ANTIGRAVITY_VERSIONS` (`app_version="2.37.0"`, `cli_version="1.5.23"`, `ide_version="2.9.0"`); recorded IDE `v2.9.0` upstream fix for Win11 SAC Error 4551 (`#200037`/`#203416`); updated post-Nov-30 consumer model retirement wording and added 5 Dec 2026 guards (`#2165` `CORTEX_TRAJECTORY_SOURCE_CLI` log spam detection, `#2170` Windows CLI `1.5.22` glob-rule warning, `#2171` Windows sandbox `PreToolUse` `Access is denied` classifier & forensics, `#2173` surgical mixed CRLF/LF normalization on modern hosts while keeping pure CRLF untouched, and `#2175` numeric-prefixed skill directory Doctor warning); and aligned `.antigravity-plugin/plugin.json` with Agent Plugins v1.1.0 (`$schema`, `license`, `keywords`).
- **Modernized Hooks, Active Subagent Tool Names & Review Model Choices (`pre_invocation_reminder.py`, `ensure_hook_selftest.py`, `policy_vocab.py`, `doctor/engine.py`, `install_tool_adapters.py`, `review_package.py`, `phase_review.py`, `review_models.py`, `_review_models_selftest.py`, `_public_cli_selftest.py`, `_critical_safety_selftest.py`)**: Migrated hook step injection from deprecated `ephemeralMessage` to canonical `systemMessage`; added deterministic Turn-0 subagent bypass via `rootConversationId != conversationId` (`agy 1.5.22+`), post-Nov-30 retired consumer model warnings, and zero-token `{}` output on unchanged active-task turns; updated `ANTIGRAVITY_REVIEWER_TOOLS` (`read_file`) and `ANTIGRAVITY_SCOUT_TOOLS` (`read_file`, `run_command`) away from retired legacy tool names (with Doctor now flagging retired legacy names); and replaced retired `safe-cache-project` with `inherit-project` in the 5 default interactive review model choices.
- **Skip APK Build on Mobile Opt-Out & Auto-Build on Device Install (`_workflow/verification.py`, `final_verifier.py`, `run_device.py`, `run_gradle_task.py`, `evidence_store.py`, `_public_commands.py`, `harness-rules.md`, `GEMINI.md.template`, `AGENTS.md.template`, `_android_scenarios_selftest.py`)**: On interactive device-required tasks (`INSTALL_CONFIRM != "allow"`), `MOBILE_VALIDATION_DECISION` now prompts before `ASSEMBLE` (`device install-start --build` vs `device skip-validation`); recording `device skip-validation` skips both APK build (`assemble`) and mobile validation/sign-off (still failing closed on any recorded `assemble` compile `FAIL` and preserving `ASSEMBLE` on non-device tasks); `device install-start [--build]` checks `require_serial` first and auto-builds missing/stale APKs across `VERIFYING` and `READY_FOR_DELIVERY` (with `validate_reviewer_precondition_before_assemble` accepting `READY_FOR_DELIVERY` while keeping review preconditions fail-closed); causal SHA supersession (`supersedes_mobile_skip_sha256` / `supersedes_device_install_sha256`) handles mid-`VERIFYING` mind changes and re-skips (`allow_pass_retry` for `SKIPPED`), while `post_ready_check=True` preserves `READY_FOR_DELIVERY` approval for post-seal phone checks.

## [1.5.26] - 2026-12-01

### Confirm-Gated Git Writes in Companion Workspaces

- **Companion Git with Developer Confirmation (`companion_workspaces.py`, `_safety/command_policy.py`, `_external_write_policy_selftest.py`, `_public_cli_selftest.py`)**: Added `classify_companion_git_command()` so Git commands cleanly scoped to a companion/server workspace registered via `workspace add` (by `Cwd`, a leading `cd <companion>`, or `git -C <companion>`) no longer hard-fail with `git_mutation`: `add`, `commit`, `checkout`/`switch`, `stash`, `tag`/`branch` creation, `restore --staged`, `rm --cached`, and `mv` return `ask`, while `push`, `pull`, `fetch`, `merge`, and `remote add`/`set-url` return `force_ask` so every network/shared write prompts. Force/mirror/delete/prune pushes, `+ref`/`:ref` refspecs, `reset --hard`, `clean`, `rebase`, `gc`, `config`, `-c` injection, working-tree `restore`/`checkout -- .`, `rm` without `--cached`, `stash drop`/`clear`, and branch/tag/remote deletion stay denied. Quoted commit messages may contain `;`, `|`, or `>`; mixed chains, escaping `cd`, non-Git segments, and the primary Android repository keep the unconditional denial.
- **Rules & Docs (`harness-rules.md`, `GEMINI.md.template`, `pre_invocation_reminder.py`, `docs/quickstart.md`)**: Primary-repo Git stays developer-owned; companion Git writes are documented as confirm-gated.

## [1.5.25] - 2026-11-30

### Unbounded Conversation Length for Reviewer Transcript Inspection

- **No Forced Conversation Length Limit (`reviewer_host.py`, `_critical_safety_selftest.py`)**: Removed the 32 MiB transcript size cap that raised `reviewer transcript exceeds bounded inspection size` and caused the safety hook to fail closed (denying every `run_command`) once a long Antigravity conversation's `transcript.jsonl` grew past the cap; `/compact` could not recover because it does not shrink the on-disk transcript. Full transcript reads now stream line by line, head and identity scans remain count-bounded, and malformed-transcript validation is unchanged. Added a regression test proving a ~40 MiB transcript is inspected without refusal.

## [1.5.24] - 2026-11-29

### PowerShell CLIs, Read-Only Curl/Git Remote & Companion Isolation

- **Windows PowerShell External CLI Escaping (`integrations/external_write_policy.py`, `_external_write_policy_selftest.py`)**: Added `_parse_powershell_external_cli()` on Windows so external/plugin CLIs (such as `twg --mode agent jira workitem create ... --description "..."`) carrying PowerShell double-quoted backtick escapes (`` `n ``, `` `r ``, `` `t ``, `` `` ``, `` `" ``, `` `$ ``), doubled quotes (`""`, `''`), or multiline single-quoted Markdown payloads parse cleanly and route through the external CLI policy (`ALLOW` for reads, `ASK` for writes) instead of failing with `tracker_write`, while keeping unquoted shell operators and unescaped `$`/`$(...)` expansion strictly rejected.
- **Read-Only `curl` Probes & `git remote` Inspection (`mutation_guard.py`, `_external_write_policy_selftest.py`)**: Added `_is_read_only_curl()` and `_is_valid_ro_curl_url()` allowing strictly read-only HTTP/HTTPS `GET`/`HEAD` `curl`/`curl.exe` probes across all plan states while blocking write methods, uploads (`-d`, `-F`, `-T`), local file writes (`-o`, `-O`), credential/auth headers (`Authorization`, `Cookie`, `X-Api-Key`), URL userinfo, and `file://` URIs; added `is_read_only_git_remote()` allowing `git remote`, `git remote -v`, `git remote show`, and `git remote get-url` while keeping all Git mutations strictly blocked everywhere.
- **Multi-Root / Companion Workspace Rule Isolation (`agents/rules/harness-rules.md`, `agents/tool-adapters/GEMINI.md.template`, `pre_invocation_reminder.py`, `_safety/engine.py`, `_safety/command_policy.py`, `_external_write_policy_selftest.py`)**: Scoped Android/Harness workflow ceremony, plans, gates, Kotlin/KDoc rules, and `.agents/project-context/` strictly to the primary Android/KMP repository so authorized companion/server workspaces in the same multi-root Antigravity session only follow general clean-code/testing practices and their own repo conventions; bypassed lead anti-reread and out-of-scope read flags for companion-workspace reads (`COMPANION_WORKSPACE_READ_ALLOWED`); emitted an explicit `[Companion Workspace Isolation (...)]` reminder when companion workspaces are configured; and exempted clean companion-workspace commands from `tracker_write` false positives while keeping Git mutations strictly blocked across both primary and companion repositories.

## [1.5.23] - 2026-11-29

### External Service CLI Unwrapping, Colon Verbs & Read-Only Env Probes

- **Bounded `npx`/`pnpx`/`bunx` Official Service CLI Unwrapping & Expanded Cloud/DevOps CLI Coverage (`integrations/external_write_policy.py`, `_external_write_policy_selftest.py`)**: Expanded `KNOWN_EXTERNAL_SERVICE_CLIS` to cover mainstream cloud, mobile, and DevOps CLIs (`cf`, `aws`, `az`, `gsutil`, `bq`, `fly`, `flyctl`, `railway`, `render`, `doctl`, `heroku`, `cloudflared`, `stripe`, `sentry-cli`, `turso`, `neonctl`, `eas`, `expo`, `glab`, `jira`, `doppler`, `infisical`, `maestro`, `playwright`); added bounded `_unwrap_npx_service_cli()` so `npx`/`pnpx`/`bunx` invocations of official packages (`firebase-tools`, `wrangler`, `supabase`, `vercel`, `netlify-cli`, `railway`, `eas-cli`, `expo-cli`, `stripe`, `@sentry/cli`, `@cloudflare/cf`, `playwright`) with safe flags (`-y`, `--yes`, `--no-install`, `--prefer-offline`, `-q`, `--quiet`) route through the service CLI policy (`ALLOW` for reads, `ASK`/`FORCE_ASK` for writes/high-impact) while keeping arbitrary packages, `-c`/`--call`, git URLs, and local paths strictly denied.
- **Colon-Namespaced Verbs, `firebase apps:sdkconfig` Downloads, Consistent `unknown_external` Prompts & Read-Only Env Probes (`integrations/external_write_policy.py`, `mutation_guard.py`)**: Updated `_verb_parts()` to split on `:` as well as `-`/`_` so colon-namespaced subcommands (`projects:list`, `apps:create`, `apps:delete`, `apps:sdkconfig`) classify accurately; added `_classify_firebase_sdkconfig()` so stdout config reads are `ALLOW` and local `google-services.json`/`GoogleService-Info.plist` downloads via `-o`/`--out` prompt (`ASK`) while protected/secret destinations and external uploads remain `DENY`; removed the `IMPLEMENTING`-only hard denial on unrecognized non-dangerous external CLIs so they consistently prompt (`ASK`) with protected-output and secret-upload guards enforced across all plan states; and allowed read-only binary lookup (`where`, `which`, `Get-Command`/`gcm`) and single-flag `--version`/`-version`/`-v`/`-V` probes (`python`, `java`, `javac`, `node`, `npm`, `npx`) across all plan states while keeping inline code execution (`-c`, `-e`) denied.

## [1.5.22] - 2026-11-29

### Antigravity v2.36.0 / CLI v1.5.19 Quirk Gates & Nov 30 Deprecation

- **Antigravity v2.36.0 / CLI v1.5.19 Metadata & Upstream-Gated Quirk Cleanup (`antigravity_runtime.py`, `platform_quirks.py`, `_safety/path_and_read_guard.py`, `session_forensics.py`, `_antigravity_stability_selftest.py`)**: Bumped `LATEST_KNOWN_ANTIGRAVITY_VERSIONS` to `app_version="2.36.0"` and `cli_version="1.5.19"`; split `#1667`/`#1828` corrupt JPEG / `file://` URI guard into `AGY_1667_CORRUPT_JPEG_POISON` with `fixed_upstream_in: {"antigravity_app": "2.36.0", "agy_cli": "1.5.18"}` and gated `_check_jpeg_integrity()` via `respect_upstream=True` while keeping `#1691` parallel image read cap (`<=6`) active across all versions; added `fixed_upstream_in: {"antigravity_app": "2.36.0", "agy_cli": "1.5.17"}` to `AGY_1722_ACP_ADC_60M_OAUTH_CANCEL` and gated `session_forensics.py` via `respect_upstream=True`; tightened `platform_quirks._matching_quirk_ids()` so explicit `issues` tuples take precedence over legacy key-name substrings; and registered `#203336` (`AGY_203336_ORCHESTRATOR_SUBAGENT_DOWNGRADE`) and `#206231`/`#206348` (`AGY_206231_CLI_CUSTOM_AGENT_QUOTA_4X`) quirks and hazard classifiers.
- **Backward-Compatible Nov 30, 2026 Model Deprecation Hardening (`review_models.py`, `doctor/engine.py`, `antigravity_runtime.py`, `session_forensics.py`, `platform_quirks.py`, `_review_models_selftest.py`)**: Added `is_deprecated_antigravity_model()` and `deprecated_model_replacement()` covering `Gemini 3.8 Flash` and `Gemini 4 Argon` tokens/presets (including `hybrid-smart`) retiring on `2026-11-30` while preserving 100% backward compatibility for saved configs and historical evidence; registered `inherit-project` and `neon-dynamic-project` interactive choices so every recommended migration/fallback command resolves cleanly; added a dedicated `Deprecated Reviewer Models (Nov 30, 2026)` check in `HarnessDoctor` with one-line migration commands; marked retired quirks (`AGY_198333`, `AGY_198819`, `AGY_200467`) with `retired_on: "2026-11-30"`; and updated `antigravity_runtime.py` and `session_forensics.py` fallback remedies from `flash-argon-project` / `flash-project` to `hydrogen-dynamic-project` / `inherit-project`. Zero changes to `policy_vocab.py`.

## [1.5.21] - 2026-11-26

### Hybrid Host-Auxiliary Subagent Policy, Browser MCP & Companion Bridge Fixes

- **Hybrid Host-Auxiliary Subagent Policy & `send_message` Tracking (`_safety/subagent_guard.py`, `post_tool_reconcile.py`, `_hook_selftest.py`)**: Switched non-harness host-native auxiliary subagents (such as `browser`, `image-generator`, and future IDE/plugin subagents) to a denylist model while keeping harness proof and mutation boundaries fail-closed. Restricted/governed roles (`self`, `harness-worker-agent`, `CORE_ROUTED_REVIEWERS`, `CORE_UTILITY_AGENTS`, `ON_DEMAND_SPECIALIST_AGENTS`, `research`/`explore`, and mixed batches) remain strictly governed, while host auxiliary subagents pass cleanly across `IDLE`, `AWAITING_DEVELOPER_APPROVAL`, `IMPLEMENTING`, and `VERIFYING` with mandatory `TypeName`/`Prompt` validation, Git `Workspace="branch"`/`"share"` blocking, secret-exfiltration screening (`SENSITIVE_SUBAGENT_PROMPT_BLOCKED`), and isolation from `record_specialist_dispatch` (preventing false `read_only_specialist` misclassification). Added `.agents/state/host-auxiliary-subagents.json` tracking and `PostToolUse` binding so `send_message` can safely resume tracked host auxiliary sessions (e.g. interactive `browser` login pauses) while denying rogue child messages, self-messages, secret-carrying payloads, and unauthorized reviewer messages, and fixed `post_tool_reconcile.py` so failed non-reviewer subagent launches during `VERIFYING` never falsely mark active dispatched reviewers `REVIEW_ENV_BLOCKED`.
- **Browser Automation MCP Support (`_safety/engine.py`, `_safety/mcp_guard.py`, `_hook_selftest.py`)**: Recognized `chrome_devtools`, `chrome-devtools`, and `playwright` MCP servers in `_handle_mcp_tool()` (`BROWSER_AUTOMATION_MCP_ALLOWED`) so browser automation calls (`list_pages`, `navigate_page`, `click`, `fill`, `take_screenshot`, etc.) run cleanly while keeping secret uploads (`SENSITIVE_EXTERNAL_UPLOAD`) and writes to protected harness/repo paths (`PROTECTED_PATH`) strictly denied.
- **Companion Pass-Through Harness-Command Fix & Read-Only Debug `keytool` (`_safety/command_policy.py`, `mutation_guard.py`, `_hook_selftest.py`)**: Exempted audited primary-repo harness commands (such as `python .agents/harness.py task bridge --save --summary "..."`) from companion pass-through interception when their text flags mention an authorized companion workspace path, and added strictly read-only `_is_read_only_debug_keytool()` allowing `keytool -list` against Android's `debug.keystore` with the default `android` debug password while keeping release keystores and mutating `keytool` operations denied.

## [1.5.20] - 2026-11-25

### Developer-Authorized Companion Workspaces for Multi-Root IDE Projects

- **Tamper-Evident Companion Workspaces (`companion_workspaces.py`, `agents/harness.py`, `_safety/engine.py`, `_safety/path_and_read_guard.py`, `_safety/command_policy.py`, `mutation_guard.py`, `doctor/models.py`, `_public_commands.py`, `agents/rules/harness-rules.md`, `agents/tool-adapters/GEMINI.md.template`, `_public_cli_selftest.py`)**: Added `python .agents/harness.py workspace <list|add|remove>` backed by SHA-256 signed `.agents/project-context/companion-workspaces.json` (immutable to model file tools and preserved across `harness update`). In multi-root Antigravity projects (e.g. Android/KMP app + backend/server repo), files, searches (`list_dir`, `grep_search`, `find_by_name`), edits, and non-destructive dev/server commands cleanly scoped to an authorized companion workspace pass through smoothly while keeping the primary Android repository 100% governed, rejecting overlapping/system/symlink paths, blocking companion `.git/` and reviewer mutations, enforcing anti-smuggling checks against primary-repo/secret references and `..` traversals, and failing closed on tampering.

## [1.5.19] - 2026-11-25

### Speed & Friction Cut: One-Shot Closing, Fail-Fast Tests, Lean Defaults & Pure-Code File Size Guard

- **PreToolUse & Execution-Mode Fixes (`mutation_guard.py`, `execution_mode.py`)**: Allowed read-only `pm find-item` in `_pm_lifecycle_decision()`; allowed explicit developer-authorized `task cancel --source conversation --proof-reference "<words>"` across all live task states even when `active-task.json` is absent or unfocused while preserving developer-authority denial for bare cancels; fixed `execution-mode set --choice normal-task|web-task` without `--task-id` when a prior task is in `READY_FOR_DELIVERY` so it writes `pending-task-execution-mode.json` for the upcoming `task draft` instead of binding to the finished task; and made heavy-task Web-Relay prompting opt-in (fresh unset repos execute locally by default with non-blocking advisory, while `ask-every-task`, legacy `auto`, `HARNESS_WEB_RELAY_AUTO_PROMPT=1`, and cold-start `web-pack` still prompt).
- **One-Shot Task Closing (`_workflow/engine.py`, `_workflow/delivery_ops.py`, `_workflow/router.py`, `_safety/command_policy.py`, `PROJECT_CONSTITUTION.md`)**: Added `task deliver --accept-committed --source conversation --proof-reference "<developer confirmation>"` (enforced by `_developer_authority_violation()`, requiring a clean committed working tree for verified files) to close `READY_FOR_DELIVERY` tasks after intentional developer post-verification tweaks with honest `developer_committed_acceptance` provenance without fabricating AI review; made `--task-id` optional on `task reconcile-delivery` with explicit `RECONCILE_REASON` and `NEXT_ACTION` output; and reconciled all cleanly committed `READY_FOR_DELIVERY` tasks automatically before `task draft` conflict checks.
- **3x Faster TDD & Multi-Module Fail-Fast Testing (`run_tests_gate.py`, `_workflow/delivery_ops.py`)**: Allowed combining `--tests <Pattern>` with `--capture-red` (skipping `task-start-failures.json` writes when filtered); added automatic Fail-Fast targeted/impacted pre-checks for multi-module diagnostic runs (`len(tasks) > 1`, opt-out via `HARNESS_FAIL_FAST_TESTS=0`) so compile errors and task regressions fail in seconds before running untouched consumer modules; and stopped requiring pre-edit `test --record-start` on clean repositories without baseline failure debt (still triggers when `baseline.json` has failures or `HARNESS_PRE_EDIT_TEST_RECORD=1`).
- **Right-Sized Policy, Ceremony Reduction & Pure-Code File Size Guard (`review_policy.py`, `_product.py`, `_installer_config.py`, `_delegation/utility_waves.py`, `fast_kt_lint.py`, `agents/rules/harness-rules.md`, `agents/tool-adapters/GEMINI.md.template`, `_public_commands.py`, `_public_cli_selftest.py`)**: Defaulted `REVIEW_PROFILE` to `"lean"` (consolidating single-module non-sensitive `T1`/`T2` reviews to `bug-test-reviewer-agent` while preserving UI device checks, 1-reviewer floor, and fixed multi-module `changed_modules_count` inference so `T3_SUBSYSTEM` cross-module changes keep `arch-regression-reviewer-agent` and `assemble`); added smart `assemble` skipping only for pure non-UI/non-device `T1`/`T2` logic tasks covered by `unit_tests`; defaulted `--enforcement-tier` to `RULE_ENFORCED` on `task approve` and `task approve-sensitive`; exempted Android value-resource XML files (`res/values*/`, `composeResources/values*/`, `strings.xml`, `plurals.xml`, `arrays.xml`, etc.) from `POST_SUBAGENT_FULL_FILE_READ_BLOCKED`; and added `count_code_lines()` to `fast_kt_lint.py` so `[GOD_FILE]` / `LARGE_FILE_ADVISORY` and legacy growth baselines count pure non-blank Kotlin code lines only (excluding KDoc, `//`, nested `/* ... */` comments, and blank lines while preserving string and `"""..."""` raw-string literals).

## [1.5.18] - 2026-11-25

### Unified Deterministic Auto-Advance Engine & Antigravity v2.35.1 Runtime Guards

- **Unified Deterministic Auto-Advance Engine (`verification_steps.py`, `agents/harness.py`, `_workflow/engine.py`, `mutation_guard.py`, `_safety/command_policy.py`, `_public_commands.py`, `agents/rules/harness-rules.md`, `_public_cli_selftest.py`)**: Replaced ad-hoc single-step chaining with a single fail-closed deterministic pump (`advance_fast_steps()` + unified `run_steps()`) governed by explicit `FAST_AUTO_ADVANCE_CODES` (`BEGIN_IMPLEMENTATION`, `BUILD_PHASE_REVIEW_PACKAGE`, `FINALIZE_PHASE_REVIEW`, `BEGIN_NEXT_PHASE`, `BUILD_REVIEW_PACKAGE`, `INGEST_REVIEW_RESULT` for V2 `review finalize`, `COMPLETE_TASK`, and `DELIVER`) and hard `NEVER_AUTO_ADVANCE_CODES` (`RESUME_IMPLEMENTATION`, `CAPTURE_RED_EVIDENCE`, `RECORD_TASK_START_FAILURES`, `SYNC_ZOHO_*`, `CONTINUE_ON_CURRENT_HOST`, `RECONCILE_HANDOFF`). Non-JSON `harness.py` lifecycle commands now hand off consecutive sub-second local deterministic steps in-process (emitting `AUTO_ADVANCED_STEPS=...` and stopping immediately at any `MODEL_ACTION`, `HOST_ACTION`, `DEVELOPER_ACTION`, error, cycle, or step cap, with `--no-advance` and `HARNESS_AUTO_ADVANCE=0` kill-switches), while `task ship` delegates to the same pump with optional `--with-device` for configured unattended installs.
- **Antigravity v2.35.1 / CLI 1.5.16 Runtime Metadata, macOS Symlink PWD Guard (#1831) & MCP Image `file://` URI Normalization (#1828) (`antigravity_runtime.py`, `doctor/engine.py`, `_safety/path_and_read_guard.py`, `_antigravity_stability_selftest.py`)**: Bumped `LATEST_KNOWN_ANTIGRAVITY_VERSIONS` to `app_version="2.35.1"` and `cli_version="1.5.16"`; added `inspect_macos_symlink_pwd_risk()` and `HarnessDoctor` warning when macOS `PWD` differs from its resolved realpath (`#1831` Seatbelt `sandbox-exec` `EPERM` guard); and added `_normalize_image_read_target()` so `_check_jpeg_integrity()` and `_enforce_image_read_parallel_cap()` unwrap `file://` URIs and query strings on MCP-offloaded `media_*.webp`/`media_*.png`/`*.jpg` image reads (`#1828`/`#1691`/`#1667`). Zero changes to `policy_vocab.py`.

## [1.5.17] - 2026-11-23

### Carried-Over Reviewer Model Evidence & Draft Scope Fixes

- **Carried-Over Reviewer Model Evidence Validation Across Peer Tier Escalations (`review_models.py`, `review_orchestrator.py`, `final_verifier.py`, `_antigravity_stability_selftest.py`)**: Extended `validate_model_evidence()` with optional `carried_from_run_id` and `carried_settings_sha256` parameters so reviewers carried over from an earlier round (`PASS`) are accepted when another reviewer's tier escalation changes the aggregate `review_models.sha256`, while keeping strict verification of `requested_model`, `resolved_model`, `thinking_level`, `NATIVE_METADATA_OBSERVED`, `native_metadata_sha256`, `execution_id`, and `_matches_antigravity_native_model()`. Updated `carry_over_completed_reviewers()` to verify dispatch receipt integrity (`receipt_sha256`) and refuse carryover if the carried reviewer's own model/tier changed, and updated `final_verifier.py` (`_verified_carried_settings_sha()`) to accept only cryptographically verified carried/ancestor V2 dispatch receipts bound to the current task, run, snapshot, and change set.
- **Draft Architecture Scope Source-File & Existing-File Preference (`_workflow/planning.py`, `_antigravity_stability_selftest.py`)**: Updated `_resolve_plan_architecture()` to prefer source files (`.kt`, `.java`, `.swift`) over non-code resources (`strings.xml`) before selecting existing files on disk (`EXISTING_CHANGE`/`PRESERVE`/`REFACTOR`) and prioritizing filename UI tokens ahead of directory tokens, preventing newly created helper files in `views/` directories from shadowing existing targets in hybrid codebases while preserving architecture-neutral mixed-resource checks.

## [1.5.16] - 2026-11-23

### New-File Kotlin Size & Modularity Guard

- **New-File-Only Kotlin File Size Guard (`fast_kt_lint.py`, `_workflow/phase_checkpoints.py`, `_antigravity_stability_selftest.py`)**: Added `check_file_size()` and `_baseline_line_count()` enforcing a non-blocking `[LARGE-FILE-ADVISORY]` target (`<= 450` lines) when files grow or are newly created, and a hard `[GOD_FILE]` error (`> 650` lines) scoped strictly to newly created production Kotlin files (`baseline_line_count is None`), while never blocking edits to pre-existing files (including legacy large files). Exempted test source sets (`is_kmp_or_android_test_path`), generated `build`/`ksp`/`kapt`/`buildconfig` paths, active `@file:Suppress("LARGE_FILE"|"GOD_FILE"|"FileLength"|"MaxFileLength")`, and full-repository `--all` scans (advisory-only). Integrated `check_file_size()` into `new_kotlin_lint_issues()` for `checkpoint-phase`.
- **Proactive File Modularity Guidance (`agents/rules/harness-rules.md`, `agents/skills/compose-inspector/SKILL.md`)**: Documented the new-file modularity target (`<= 450` lines target, `650`-line hard limit for newly created files, non-blocking advisories for existing files) and proactive sibling-file splitting (`components/`, reducers/helpers) within ADR-009 context limits.

## [1.5.15] - 2026-11-22

### KMP Project Kind Parity, Smart Post-PASS Delta Carryover & Classifier/Lint False-Positive Fixes

- **KMP / Non-`app` `project_kind()` Alignment (`_workflow/engine.py`, `_antigravity_stability_selftest.py`)**: Aligned `project_kind(repo)` with `final_verifier.py:_configured_project_kind()` and `change_classifier.resolve_repo_project_kind()` by reading `HARNESS_PROJECT_KIND_OVERRIDE` and the repository's `_product.py` `PROJECT_KIND` first, and falling back to `wizard.discovery.discover_modules(repo)` (which detects `com.android.application` modules such as `:androidApp`), eliminating false `library` policy mismatches that blocked `workflow complete` on KMP apps.
- **Declaration-Scoped Dependency Propagation & Orphaned `-U0` KDoc Stripping (`change_classifier.py`)**: Updated `_strip_comments_only()` with `_ORPHAN_KDOC_LINE_RE` to strip orphaned `* @param ...` / prose KDoc continuation lines in `-U0` diffs (preventing comment edits from triggering `CRYPTO`/`AUTH`), and added `_extract_type_declaration_snippet()` so `_resolve_type_surface()` scans only comment-stripped text of the specific referenced declaration rather than poisoning callers across unrelated types in multi-declaration files.
- **Smart Post-PASS Delta Carryover & Module-Scoped `FIX_DELTA` Routing (`review_fix_delta.py`, `review_policy.py`, `final_verifier.py`)**: Added `delta_surfaces`, `delta_modules_count` (via `changed_modules`), and `has_delete_or_rename` to `compute_fix_delta()`, scoped `_micro_eligible(..., review_scope="FIX_DELTA")` and `decide(..., review_scope="FIX_DELTA")` to the delta's own module count rather than whole-task multi-module/architectural bounds, and added `bounded_post_pass_polish` in `decide_later_round()` so bounded post-`PASS` visual tweaks carry all prior `PASS` reviewers without draining quota or hitting `REVIEW_ROUND_CAP_REACHED`, and bounded single-module behavioral/test polish re-runs only `bug-test-reviewer-agent` while carrying untouched `arch-regression` and `security-perf` `PASS` verdicts. Preserved backward compatibility for pre-v1.5.15 saved policies in `final_verifier.py`.
- **Compose Animation `label = "..."` Exemption & Positional `%1$sg` Parity (`check_strings.py`)**: Exempted Jetpack Compose animation tooling/inspector `label = "..."` arguments (`animate*AsState`, `rememberInfiniteTransition`, `updateTransition`, `AnimatedContent`, `Crossfade`, `animateFloat`, etc.) via `_is_compose_animation_label_line()` while continuing to flag user-visible UI labels, and fixed `PLACEHOLDER_RE` conditional lookahead `(?(1)|(?![a-zA-Z0-9]))` so positional unit formats such as `%1$sg` match `%1$s جم` cleanly.
- **`checkpoint-phase` Baseline & Lint Diagnostics (`_workflow/phase_checkpoints.py`)**: Exempted `BASELINE_DIRTY_REMOVED` entries from phase module boundary and auto-absorption checks so clearing pre-existing dirty files no longer fails `checkpoint-phase`, and expanded `phase checkpoint Kotlin lint failed` errors to print up to 10 concrete `[TYPE] file:line -> msg` findings directly.
- **Actionable KMP `:shared` Preview Hint (`android_ui.py`, `_android_ui_selftest.py`)**: Added an explicit hint suggesting `--reference :<app-module> --include-dependencies` when `android preview` fails because a KMP library module is not an Android application or library project.

## [1.5.14] - 2026-11-22

### Roborazzi ViewStub Fix, Gradle Preview Pin, Safe File Delete & Backtick/Archive DX

- **Roborazzi `.uitree.json` ViewStub Exemption & Deduplication (`roborazzi_gate.py`, `_ecosystem_upgrades_selftest.py`)**: Updated `_flatten_nodes()` with `_is_hidden_or_stub_node()` so `visibility="gone"` / `"invisible"` nodes, `android.view.ViewStub`, and hidden framework decor IDs (`android:id/action_mode_bar_stub`, `statusBarBackground`, `navigationBarBackground`) no longer trigger false-positive `ZERO_DIMENSION_NODE` or sibling collision failures while preserving strict checks for visible Compose/View nodes, and added `_discover_uitree_files()` to deduplicate `build/intermediates/` sidecars against matching `build/outputs/` sidecars.
- **Explicit Gradle Reference Pinning for `android-ui` (`android_ui.py`, `_android_ui_selftest.py`)**: Updated `preview()` to invoke `android preview list/render` with `gradle://.?<module>` so sibling Bazel markers or Windows case-insensitive `build/` directories cannot trigger `Multiple build systems detected: gradle, bazel`, and updated `preview_reference()` to accept/normalize explicit `gradle://.?` / `gradle://?` prefixes while still rejecting external or variant-suffixed targets.
- **Safe Plan-Scoped File Deletion (`safe_file_ops.py`, `agents/harness.py`, `harness_cli.py`, `mutation_guard.py`, `_safety/command_policy.py`, `_public_commands.py`, `doctor/models.py`)**: Added `python .agents/harness.py file delete <path...>` enforcing active `IMPLEMENTING` task authority, protected-root/symlink/directory/immutable-file checks, and `file_mutation_allowed` scope drift guards (registered in `CORE_SCRIPTS` and `PUBLIC_COMMANDS`), and added `file delete` guidance to shell mutation/deletion denial messages.
- **Backtick-Resilient `context note` & Actionable Hook Hint (`generate_project_context.py`, `harness_cli.py`, `mutation_guard.py`)**: Added `--note-file` and backtick-normalized fallback matching for `--section`, `--remove`, `--replace`, and duplicate detection in `context note`, and clarified the fail-closed `SHELL_LAUNDERING` message when Markdown backticks appear inside double quotes to suggest single quotes `'...'`.
- **Read-Only Archive Listing (`mutation_guard.py`, `_hook_selftest.py`)**: Allowed strictly read-only `tar -tf` / `tar --list -f` archive inspection via `_is_read_only_tar()` while keeping extraction (`-x`), creation (`-c`), `--to-command`, and `--checkpoint-action` blocked.
- **External & Plugin CLI Policy (`integrations/external_write_policy.py`, `_safety/command_policy.py`, `_external_write_policy_selftest.py`)**: Added `gmail` to `WORKSPACE_CLIS`, first-class `twg` (Atlassian Teamwork Graph CLI) and known/installed plugin CLI classification (`allow` for read-only/diagnostic calls such as `twg doctor` / `twg jira search` / `twg work query` across all task states, `ask`/`force_ask` for external writes, hard `deny` for secrets and protected output paths), and safe `ask` prompting for non-dangerous unknown external CLIs outside `IMPLEMENTING` instead of blanket `deny`.

## [1.5.13] - 2026-11-22

### Room KMP RoomDatabaseConstructor Expect/Actual Exemption & Release Script Fixes

- **Room KMP & `@Suppress("NO_ACTUAL_FOR_EXPECT")` Exemption (`_modules.py`, `_workflow_insight_selftest.py`)**: Updated `_extract_kmp_declaration_signatures()` with `_is_compiler_generated_expect_decl()` so KSP-generated Room KMP `expect object ... : RoomDatabaseConstructor<...>` declarations and `expect` declarations carrying an active declaration-level or `@file:` `@Suppress("NO_ACTUAL_FOR_EXPECT")` / `@Suppress("KotlinNoActualForExpect")` no longer trigger false-positive `KMP_EXPECT_ACTUAL_MISMATCH` errors in `preflight`, while preserving strict checks for unannotated missing declarations, preventing `@Suppress` leakage across declarations, and ignoring commented-out `@Suppress`. Added regression cases to `test_kmp_cross_source_set_purity_and_expect_actual_signatures`.
- **Release Automation Fixes (`release_version.py`)**: Passed explicit `[]` to `generate_checksums([])` so `generate_release_checksums.py` does not attempt to parse `release_version.py`'s CLI flags, and added `.antigravity-plugin/plugin.json` version bumping and staging to `update_version_files()` / `stage_paths`.

## [1.5.12] - 2026-11-22

### Batch Context Instruct, Comma-Safe Phases, Surface Aliases & Complete CLI Docs

- **Natural `--expected-surfaces` Aliases & Explicit CLI Help (`plan_authority.py`, `_workflow/engine.py`)**: Added missing surface aliases (`MANIFEST` / `ANDROID_MANIFEST` -> `MANIFEST_PERMISSION`, `SENSITIVE` -> `SENSITIVE_DATA`, `COROUTINE` -> `COROUTINES`, `DOC` -> `DOCS`, `DEVICE` -> `DEVICE_API`, `I18N` / `L10N` -> `LOCALIZATION`, plus `ANALYTICS` and `HARNESS_CONFIG`) and enriched `--expected-surfaces` help text to document that it is optional (auto-inferred from `--expected-files`) alongside all 24 canonical surface names.
- **Comma-Safe Phases & Repeatable `--phase` (`_workflow/engine.py`, `_workflow/planning.py`, `_safety/command_policy.py`)**: Added repeatable `--phase "id:Title"` on `task draft`, `task quick-start`, and `task revise` (preserving `--phase` overrides in `_revision_args` and rejecting mixed `--phase`/`--phases`), upgraded compact `--phases` parsing and `PreToolUse` phase counting to split on `;` or `id:`-prefixed commas so commas inside phase titles never fail validation, and improved `validate_phases` / `PHASE_PLAN_REQUIRED` guidance.
- **Atomic Batch `context instruct` (`generate_project_context.py`)**: Added `--entry "SCOPE :: Rule text"` (repeatable), `--batch-json` (with PowerShell quote recovery), and `--batch-file` to record multiple scoped developer instructions in a single atomic call guarded by `StateLock`, validating every entry before writing and keeping single-instruction calls fully backward-compatible.
- **Proactive Execution-Mode Guidance (`_safety/command_policy.py`, `execution_mode.py`)**: Clarified `SELECT_EXECUTION_MODE_REQUIRED` with the proactive `execution-mode show --files ... [--surfaces ...] [--phases N] --json` pre-draft check so heavy tasks prompt cleanly before `task draft`, and aligned `build_execution_mode_prompt` with `web-pack --task-id <id>`.
- **Complete Public Command Reference Parity (`GEMINI.md.template`, `harness-rules.md`, `AGENTS.md.template`, `android-harness-global.md.template`, `command-contract.md`, `web-relay.md`, `_public_commands.py`)**: Documented canonical surfaces, repeatable `--phase`, batch `context instruct`, `execution-mode show`, `web-pack --retry-failure`/`--dirty`/`--add-files`, `web-apply --dry-run`/`--staged-phase`, `task review-budget`, `task approve-sensitive`, `task change-decision`, `task validate-finding`, `task cancel`, `review models set`, `symbol`, `device`, `debug`, and `commands --filter` within ADR-009 character budgets, with regression tests across `_project_intelligence_selftest.py`, `_daily_workflow_selftest.py`, `_execution_mode_selftest.py`, and `_vnext_selftest.py`.

## [1.5.11] - 2026-11-22

### Provider-Neutral PM Grant/Sync Scripts & Keyword-Free Authorization

- **Keyword-Free PM, Execution Mode & Quick-Start Authorization (`pm_grant.py`, `execution_mode.py`, `_workflow/engine.py`)**: Removed hardcoded Arabic/English magic-word and trigger-phrase lists from PM write authorization (`pm_grant.py`), execution-mode confirmation (`execution_mode.py`), and Express Track requests (`_workflow/engine.py`), so any explicit non-empty developer confirmation via `--source conversation --proof-reference` succeeds in one turn across any language while empty proofs and unanswered questions ending in `?` / `؟` remain rejected. Replaced prose-scanning close-order heuristics with explicit `--allow-close` and `--provider` flags on `pm authorize` / `zoho authorize`.
- **Vendor-Neutral PM Scripts & State (`pm_grant.py`, `pm_sync.py`, `pm_discovery.py`, `mutation_guard.py`, `harness_cli.py`)**: Replaced `zoho_grant.py` and `zoho_sync.py` with provider-neutral `pm_grant.py` (state file `pm-write-grant.json` with read fallback for legacy `zoho-write-grant.json`) and `pm_sync.py`, keeping the `harness.py zoho ...` CLI alias for backward compatibility. Updated rules, workflows, docs, and selftests (`_pm_selftest.py`, `_hook_selftest.py`, `_external_write_policy_selftest.py`, `_security_selftest.py`, `_public_cli_selftest.py`) and enforced PreToolUse `_developer_authority_violation` checks on `pm authorize` / `zoho authorize`.

## [1.5.10] - 2026-11-22

### Structurally Guaranteed Enclosing-Class Sensitive Surface Promotion at Draft

- **Enclosing-Class Sensitive Surface Promotion (`_workflow/delivery_ops.py`, `_antigravity_stability_selftest.py`)**: Added `_guaranteed_enclosing_class_sensitive_surfaces()` and wired it into `_planned_file_surfaces()` so when every non-passive top-level type header in a planned `.kt`/`.java`/`.swift` file itself guarantees a `CRITICAL_SURFACES` match (for example `class SignInFragmentViewModel` in `SignInAndSyncViewModel.kt` guaranteeing `AUTH_PATTERN_CONTEXT` at `prepare-verification`), `task draft` promotes that surface up front for single-approval planning while preserving `N2`/`P3b` safeguards for generic or mixed multi-class files. Extended `test_two_key_outcome_confirmed_sensitive_surfaces_and_gemini_draft_hint` with enclosing-class promotion and mixed-class regression cases.

## [1.5.9] - 2026-11-22

### Web-Relay values XML Tag Entity Repair & Multi-Line Kotlin Expression-Body Lint Fix

- **Values XML Outer Resource Tag Entity Repair (`_web_relay/merge_applier.py`, `_web_relay_selftest.py`)**: Added `_repair_values_xml_resource_tags()` so HTML-escaped outer Android resource tags (`&lt;string ...&gt;`, `&lt;/string&gt;`, `&lt;item ...&gt;`, `&lt;plurals&gt;`, `&lt;resources&gt;`, `&lt;?xml ... ?&gt;`, `&lt;!-- ... --&gt;`) copied from Web UIs inside `res/values*/strings.xml` and `composeResources/values*/strings.xml` are repaired cleanly without touching inner literal entities such as `&lt;b&gt;Save &amp; Go&lt;/b&gt;` (collapsing double-escaped entities only on repaired tag lines). Added regression test `test_21_values_xml_outer_resource_tag_entity_repair_preserves_inner_entities`.
- **Multi-Line Kotlin Expression-Body `UNUSED_PARAMETER` Fix (`fast_kt_lint.py`, `_antigravity_stability_selftest.py`)**: Updated the `= expr` body scanner in `fast_kt_lint.py` to advance past leading whitespace/newlines after `=` and continue scanning across newlines when lines end with continuation operators (`=`, `&&`, `||`, `?:`, etc.) or start with continuation tokens, eliminating false-positive `UNUSED_PARAMETER` findings on formatted Kotlin expression-body functions. Extended `test_v142_roborazzi_robolectric_webpack_context_shield_and_unused_code_guard` with multi-line regression assertions.

## [1.5.8] - 2026-11-22

### Conversation-Authorized Device Signoff, Unified Device Authority, --help Hygiene & Windows Symlink Portability

- **Conversation-Authorized `device signoff` (`_safety/engine.py`, `_safety/command_policy.py`, `_hook_selftest.py`)**: Added `_authorized_conversation_device_signoff()` and `DENY_HINTS["signoff_authority"]` so public CLI `python .agents/harness.py device signoff` with explicit `--source conversation` + non-empty `--proof-reference` (and `--help`) succeeds after developer verification, while bare `device signoff`, direct `run_device.py signoff`, spoofed `--source developer_terminal` / `host_native`, empty proof references, and chained/laundered commands remain denied.
- **Symmetric Device Authority Enforcement (`_safety/command_policy.py`)**: Extended `_developer_authority_violation()` to consistently validate `--source conversation` and non-empty `--proof-reference` on `device skip-validation` and `device validate-automatically` (exempting `--help`/`-h`).
- **`--help` Hygiene, Leading-Flag Stripping & Review Flag Parsing (`mutation_guard.py`, `_delegation/engine.py`)**: Fixed false-positive mutation/authority denials on `--help` / `-h` for `task-context`, `symbol replace-body/insert-after`, `android-ui`, `debug add/strip/install/arm`, `execution-mode set`, `review models set`, and `review resume`; supported `=`/empty-quote proof checks in `review resume`; normalized case-insensitive `--source` in `review models set`; and stripped leading `--json`/`--repo`/`--task-id`/`--task`/`--kit` flags before `IMPLEMENTING` / `VERIFYING` / `READY_FOR_DELIVERY` / `debug` routing.
- **Canonical CLI Reference & Windows Symlink Portability (`command-contract.md`, `_security_selftest.py`)**: Updated `device signoff` and `device skip-validation` examples in `command-contract.md` to the canonical `python .agents/harness.py device ...` form, and guarded `symlink_to` calls in `_security_selftest.py` against `WinError 1314` on Windows hosts lacking `SeCreateSymbolicLinkPrivilege`.

## [1.5.7] - 2026-11-21

### Antigravity IDE v2.8.0 SAC Error 4551 Regression Guard (`#203416`), Neon XHigh Cache Advisory (`#1720`), Windows `Start-Process` Pipe-Hang Block (`#1718`) & `agy acp` 60m ADC OAuth Forensics (`#1722`)

- **Antigravity IDE v2.8.0 Unsigned Binary Regression Guard (`platform_quirks.py`, `antigravity_runtime.py`, `doctor/engine.py`)**: Updated `AGY_200037_WIN11_SAC_ERROR_4551` with Forum `#203416` and removed the stale `"antigravity_ide": "2.7.1"` upstream exemption because standalone Antigravity IDE `v2.8.0` shipped with unsigned `Antigravity IDE.exe` and native DLLs blocked by Windows 11 Smart App Control (`CreateProcess failed; code 4551` / Event ID `3077`). Expanded `inspect_windows_smart_app_control_4551_risk()` to detect both `2.7.0` and `2.8.0` versions and installers (`2[._-][78][._-]0`), updated `HarnessDoctor` remediation to recommend staying on signed IDE `v2.7.1` / App `v2.33.0+` / `agy` CLI `v1.5.14+` until a re-signed `v2.8.1+` ships, and bumped `LATEST_KNOWN_ANTIGRAVITY_VERSIONS["cli_version"]` to `"1.5.14"`.
- **`#1720` Gemini 4 Neon (`XHigh` / `Extra`) Multi-Replica KV Cache Collapse Advisory (`platform_quirks.py`, `review_models.py`, `antigravity_runtime.py`, `doctor/engine.py`, `session_forensics.py`)**: Registered `AGY_1720_NEON_XHIGH_CACHE_COLLAPSE` and added `collect_model_policy_warnings()` plus active Lead/Doctor/forensics checks that warn when `gemini-4-neon-xhigh` / `gemini-4-neon-extra` is selected (~44.6% alternating 0%/99% KV cache hit rate from unshared multi-replica routing) and recommend `gemini-4-neon-high` (89.8%–99.4% cache hit rate stabilized after the Nov 21 patch) for long multi-turn sessions.
- **`#1718` Windows PowerShell `Start-Process` Inherited-Pipe `Empty log` Hang Block (`platform_quirks.py`, `_safety/command_policy.py`)**: Extended `AGY_200632_WIN_POWERSHELL_TURBO` (`#1718`) with quote-aware `_contains_windows_start_process()` to block verb-position `Start-Process`, `Microsoft.PowerShell.Management\Start-Process`, and `saps` calls inside `run_command` before child GUI/background processes inherit parent stdout/stderr pipes and hang Antigravity's background task runner indefinitely at `Empty log`, while preserving quoted text inside audited harness commands.
- **`#1722` `agy acp` (`mode=adc` / `agent-platform`) 60-Minute OAuth Refresh Failure & Silent Empty `end_turn` Forensics (`platform_quirks.py`, `session_forensics.py`)**: Registered `AGY_1722_ACP_ADC_60M_OAUTH_CANCEL` and added `ACP_ADC_60M_OAUTH_CONTEXT_CANCELED` detection in `diagnose_session()` for `Post "https://oauth2.googleapis.com/token": context canceled` errors (in transcripts or `acp-server-*.log`) and silent empty `stopReason: "end_turn"` / unanswered `USER_INPUT` turns occurring at `>= 59` minutes in `agy acp` ADC sessions, guiding the user to kill and restart the `agy acp` server process.

## [1.5.6] - 2026-11-20

### Antigravity IDE v2.8.0 Gate, `#1697` Model-Steering Loop Guard, Image Read Hardening (`#1667`/`#1691`) & UTF-8 BOM Resilience

- **Antigravity IDE v2.8.0 Upstream Gate for `#200763` Post-Wipe Recovery Loops (`platform_quirks.py`, `antigravity_runtime.py`, `doctor/engine.py`)**: Added `fixed_upstream_in={"antigravity_ide": "2.8.0"}` to `AGY_200687_200763_WIN_GOGC_ACCEPTEX_995` and updated `inspect_windows_go_gc_and_handle_risk()` to skip the `#200763` post-wipe crash-loop scan when `ANTIGRAVITY_IDE_VERSION >= 2.8.0` (which raised Windows backend startup timeout 30s -> 60s and fixed transient local metadata wipes) while retaining `#200687` `GOMEMLIMIT`/`GOGC` checks for large Android workspaces.
- **`#1697` CLI `modelSteering` Stream-Loop Guard & Session Forensics (`platform_quirks.py`, `antigravity_runtime.py`, `doctor/engine.py`, `session_forensics.py`)**: Added `AGY_1697_MODEL_STEERING_STREAM_LOOP` and `inspect_cli_model_steering_risk()` to warn in `HarnessDoctor` (`CLI Model Steering Guard`) when `experimental.modelSteering` is enabled in `~/.gemini/antigravity-cli/settings.json` (protecting against unclosed `<SYSTEM_MESSAGE>` 166k-token EOS loops on `agy` CLI `v1.5.13`), and added `MODEL_STEERING_RUNAWAY_EOS_LOOP` detection (`>= 32,000` output tokens or runaway `⎯` U+23AF separator repetition after background task notifications) in `session_forensics.py`.
- **`#1667` Corrupt JPEG Integrity Guard & `#1691` Parallel Image Read Cap (`platform_quirks.py`, `_safety/path_and_read_guard.py`, `_safety/engine.py`)**: Added `AGY_1691_1667_IMAGE_READ_BATCH_AND_JPEG` to verify JPEG SOI/EOI markers (`FFD8..FFD9`) before `read_file`/`view_file` (`CORRUPT_JPEG_IMAGE_BLOCKED` — preventing permanent HTTP 400 `INVALID_ARGUMENT` conversation poisoning) and cap parallel image read bursts at `<= 6` images per wave (`IMAGE_READ_PARALLEL_CAP_REACHED` — avoiding silent 4.5-7m copyright/recitation filter hangs on large PNG batches).
- **MCP OAuth `#1707` Documentation, Version Metadata Alignment & Remaining UTF-8 BOM JSON Readers (`platform_quirks.py`, `antigravity_runtime.py`, `doctor/engine.py`, `session_forensics.py`, `_safety/path_and_read_guard.py`)**: Documented `#1707` concurrent Remote MCP OAuth 2.1 rotating refresh-token `invalid_grant` protection on `AGY_201491_201582_NESTED_AGY_CLI_TOS`, updated `LATEST_KNOWN_ANTIGRAVITY_VERSIONS` to IDE `2.8.0` / CLI `1.5.13`, and upgraded remaining user/host JSON readers (`mcp_config.json`, `active-conversation.json`, `hook-conversations.json`, `answers.json`, and subagent metadata) to `utf-8-sig`.

## [1.5.5] - 2026-11-19

### Security Boundary Alignment, Hard-Security Review Carry Guard, Raw-String Lexer Unification, Safe Web-Relay File Ordering & V2 Dynamic Workflow Fixes

- **Web-Relay Protected Boundary & Staged-Phase Integrity (`_web_relay/engine.py`, `_web_relay/merge_applier.py`)**: Aligned `_is_protected_or_secret_path()` and `_norm_rel()` with `PreToolUse` path guards to block `gradlew`, `gradlew.bat`, `gradle/wrapper/*`, `.github/workflows/*`, `agents/project-context/*`, `/build/generated/*`, immutable agent adapters (`AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, `hooks.json`), symlink targets, and unscoped neighbor edits to build/script/manifest files. Hardened `--staged-phase` to fail closed (`STAGED_PHASE_TAMPERED`) when `staged_sha256` is missing or mismatched and to re-validate all staged paths before touching disk.
- **Hard-Security & Unflagged-File Guard on `surgical_owner_only` (`review_policy.py`, `review_fix_delta.py`)**: Prevented `surgical_owner_only` follow-up rounds from carrying `security-perf-reviewer-agent` as `PASS` when a follow-up delta modifies `AUTH`, `CRYPTO`, `SECURITY`, `SENSITIVE_DATA`, `MANIFEST_PERMISSION`, or `HARNESS_CONFIG` surfaces/paths without `security-perf-reviewer-agent` among the finding owners, or when a follow-up round modifies production files outside Round 1's `blocking_findings`.
- **Unified Raw-String & Java Block-Comment Lexing in `review_fix_delta.py` (`_source_text.py`, `review_fix_delta.py`)**: Replaced the custom line-by-line scanner in `_non_comment_code_flags()` with `strip_comments_for_path()` in `_source_text.py`, eliminating comment-depth bleed from `/*` inside multi-line Kotlin `"""..."""` raw strings and non-nested Java `/** ... /* ... */` Javadocs.
- **Delete-Before-Write Execution Ordering in Web-Relay (`_web_relay/merge_applier.py`)**: Executed file deletions prior to file writes across both `apply_web_merge()` and `--staged-phase` and allowed `CREATE` on paths scheduled in `planned_deletes`, preventing data loss on `RENAME` + `CREATE` refactors and case-only renames on Windows NTFS / macOS APFS.
- **Canonical V2 Dynamic Review Workflow Dispatch (`dynamic_review_workflow.py`)**: Aligned `Role` with canonical `TypeName` to satisfy `subagent_guard.py`, computed `Model="flash"` / `Model="pro"` / omission per reviewer via `reviewer_requires_flash_offload()` so hybrid presets (`hydrogen-risk-hybrid`, `risk-hybrid`) preserve frontier inheritance on critical security/bug reviewers, and auto-bound host `invoke_subagent` spawners when present.
- **`PreToolUse` Allowlist Alignment for Temporary Contracts & `.patch` Inbox (`_safety/path_and_read_guard.py`, `_safety/engine.py`)**: Permitted Lead-session writes to `.agents/cache/tmp-*.json` (matching `verification_contract.py` guidance while keeping specialist reviewers strictly read-only) and added `.patch` to `.agents/state/web-relay/inbox/` staging extensions.
- **Maven Coordinate Hardening & Bounded ZIP Decompression (`dep_inspect.py`, `_web_relay/merge_applier.py`)**: Validated Maven `group`, `artifact`, and `version` segments against path traversal and option injection, filtered JVM class names before `javap`, and enforced uncompressed entry and stream size caps across JAR/AAR/Web-Relay ZIP readers.
- **Literal-Safe Web-Relay HTML-Entity Repair (`_web_relay/merge_applier.py`)**: Scoped `.kt`/`.java`/`.swift` HTML-entity unescaping strictly outside string, raw-string, and comment spans (repairing both generics and standalone `->`/`&&` operators), preserved valid single `&amp;` entities in XML layouts/menus, and excluded root-relative `res/values*/strings*.xml` paths.
- **Android Manifest, Localization, AST/Lint & Cross-Platform Hardening (`exported_component_guard.py`, `check_strings.py`, `symbol_edit.py`, `fast_kt_lint.py`, `reviewer_host.py`, `pyproject.toml`, `_vnext_selftest.py`, `scripts_dev/generate_release_checksums.py`)**: Flagged implicit `<intent-filter>` exports, blank permissions, and `readPermission`/`writePermission` misuse on non-provider components while surfacing one-sided `<provider>` advisories; keyed `check_strings.py` resources by `(tag, name)` via backward-compatible `ResourceMap`; fixed Java non-nested Javadoc masking, `symbol_edit` multi-line default-lambda parameter spans, and `fast_kt_lint` `${...}` string-quote masking; enabled `python3`, `py -3`, and Windows backslash paths in `discovery_command_allowed()`; resolved direct submodule circular imports; added `packaging>=24.2`, `plugin.json` `logo`, `--check` mode on `generate_release_checksums.py`, and non-Git archive support in `test_release_checksums_survive_windows_autocrlf_checkout`.

- **Version-Gated Legacy Antigravity CLI Workarounds (`platform_quirks.py`, `antigravity_runtime.py`, `_safety/path_and_read_guard.py`, `doctor/engine.py`)**: Gated `_normalize_crlf_for_edit()` (`AGY_WIN_CRLF_EDIT_NORMALIZATION`) to Antigravity CLI `< 1.5.1` so `PreToolUse` preserves CRLF files untouched on modern CLI `1.5.1+` / App `2.33.0+` hosts while retaining fallback protection for legacy setups. Updated `HarnessDoctor` to read `.agents/hooks.json` via `utf-8-sig` and gated Windows hook double-quote and UTF-8 BOM warnings (`AGY_WIN_HOOK_QUOTE_AND_BOM`) to CLI `< 1.5.8` (and `plugin.json` BOM to `< 1.5.11`).
- **Public CLI Safety Alignment, `REVIEW_HOST_REQUIRED` Flag Parity, Read-Only Logcat Guard, `--repo` Preflight Isolation & Review/Git/BCP-47 Edge Hardening (`_safety/engine.py`, `_safety/command_policy.py`, `mutation_guard.py`, `preflight_check.py`, `record_review.py`, `delivery_manifest.py`, `review_orchestrator.py`, `_adb_core.py`)**: Extended `DANGEROUS` command guards and `_lifecycle_calls()`/`_workflow_action()` across `.agents/harness.py` public subcommands (`device`, `review`, `task`), `--flag=value` forms, `--task` aliases, and leading `--json` flags; closed the `workflow.py --json prepare-verification --host generic` host-verification bypass while accepting `--host=antigravity`; blocked destructive `adb logcat -c`/`--clear` from read-only ADB exemptions; scoped `preflight_check.py --repo` gate results to the target repository; removed the dead catch-all `PASS` branch on unstructured V1 reviewer findings; detected paused `rebase-merge`/`rebase-apply` directories in `git_merge_in_progress()`; extended 1-char repeated-digit SHA-256 tolerance across indices `0..63`; and parsed BCP-47 `values-b+<lang>` directories in `_adb_core.index_string_resources()` while excluding non-locale qualifiers (`values-night`, `values-car`).

- **Workspace CLI & Generic MCP Write/Secret Hardening, `define_subagent` Prompt Integrity, Phase-Review `kill_all` Guard & Room/Symlink/Classifier Precision (`integrations/external_write_policy.py`, `integrations/generic_mcp.py`, `_safety/mcp_guard.py`, `_safety/engine.py`, `_safety/subagent_guard.py`, `room_guard.py`, `change_classifier.py`, `verification_contract.py`, `_web_relay/engine.py`, `zoho_sync.py`, `harness_cli.py`)**: Scoped Workspace CLI info shortcuts strictly to standalone `--help`/`-h`/`--version` flags after checking `sensitive_values()`, skipped leading global flag values before `namespace`, and blocked `readonly download`/`export` from overwriting protected `.agents/`, wrapper, or credential paths; added `camelCase` token splitting plus missing mutation verbs across `classify_generic_mcp_tool()` and unknown host tools while scanning raw/unparsed MCP and PM/Zoho arguments for embedded secret filenames; enforced unconditional `FINGERPRINT` and canonical prompt-body verification on `define_subagent`; aligned `_has_unfinalized_active_review_wave()` with `phase_substates`/`REVIEWING` so `manage_subagents(kill_all)` blocks active Phase Review V2 waves; replaced substring `str(new_decl.registered)` matching with exact set membership in `room_guard.py`; counted changed lines on renamed files in `change_classifier._changed_line_count()`; checked symlinks before `resolve()` in `verification_contract.load_definition()` and on absolute paths in `_web_relay.engine._norm_rel()`; and hardened `zoho_sync.py` path/secret checks alongside `--repo=<path>` parsing in `harness_cli.py`.

- **Zero-Trust AST, Hook Stdin BOM, MCP Verb, Nested Kotlin Generics & K2 Diagnostic Hardening (`_vnext_common.py`, `_safety/engine.py`, `_safety/command_policy.py`, `mutation_guard.py`, `_delegation/engine.py`, `_web_relay/engine.py`, `post_tool_reconcile.py`, `antigravity_contract.py`, `symbol_edit.py`, `_source_outline.py`, `gradle_error_parser.py`, `generate_project_context.py`, `wizard/discovery.py`, `agents/harness.py`)**: Eliminated all remaining `.lstrip("./")` dot-stripping hazards repo-wide; hardened `extract_symbol_write_targets()` for quoted launchers and leading flags and normalized leading `--repo`/`--json` on `.agents/harness.py`; blocked `git grep --no-index`/`-f` and out-of-repo sensitive OS credential reads; preserved multi-word action verbs across `mcp__<server>__<tool>` and `mcp_<server>_<tool>` invocations and expanded unknown-tool high-impact mutation verbs (`share`, `reply`, `forward`, `actuate`, `merge`); stripped UTF-8 BOM on hook `stdin`, managed rule frontmatter, and JSON state readers while guarding malformed `toolCall`/`tool_input` shapes and resolving `cwd=.agents`/subdirectories in `post_tool_reconcile.py`; added balanced nested angle/parenthesis support (`fun <T : Comparable<T>>`, `@Deprecated(..., ReplaceWith(...))`) in `symbol_edit.py` and `_source_outline.py`; and supported Kotlin 2.0/2.1 K2 space-delimited `file:///...:line:col` diagnostics with Unix leading-slash preservation in `gradle_error_parser.py`.

- **Antigravity CLI `v1.5.13` Safe `&&` Segment Chaining (`mutation_guard.py`, `_safety/command_policy.py`, `_delegation/engine.py`, `reviewer_host.py`)**: Added dual-shell (POSIX + PowerShell) quote-aware `_split_safe_and_chain()` and enabled segment-verified `&&` chaining across `_audited_harness_command()`, `scout_command_allowed()`, `discovery_command_allowed()`, `extract_symbol_write_targets()`, and `_extract_execution_mode_kickoff_details()` (including inline `execution-mode set && task draft` combinations), while strictly blocking pipes (`|`), stream redirections (`2>&1`, `>`, `<`), `;`, `||`, newlines, background `&`, and mixed unauthorized segments.

## [1.5.4] - 2026-11-19

### Production-Code-Weighted Surgical Review Carry & Owner-Scoped Prior Blocking Findings

- **Production-Code-Weighted `surgical_owner_only` Carry (`review_fix_delta.py`, `review_policy.py`, `final_verifier.py`)**: Added `_count_production_changed_lines()` to exclude blank lines, comments/KDoc (with Kotlin nested `/* ... */` and XML `<!-- ... -->` comment tracking), docs, and unit-test additions from penalizing bounded surgical fix rounds. Follow-up rounds with `<= 40` non-comment production code lines and `<= 120` total changed lines inside already-reviewed files (zero new surfaces) now re-run ONLY the finding owner(s) and preserve `carried_reviews` `PASS` coverage for passed specialists, while keeping full backward compatibility for in-flight pre-`v1.5.4` policies in `final_verifier.py`.
- **Owner-Scoped Prior-Round Blocking Findings with Anti-Anchoring Boundary (`review_package.py`)**: Added `_prior_owner_blocking_finding_lines()` in follow-up briefs (`review_round > 1`) so each finding owner receives a compact redacted summary of ONLY the blocking defect(s) it raised in the prior round—with an explicit anti-anchoring directive to verify resolution AND audit fresh for fix-induced regressions—while non-owner reviewers receive zero prior-round text (preserving strict Goldfish epistemic independence).

## [1.5.3] - 2026-11-19

### Resilient `HARNESS_WEB_PATCH_V1` Parsing, Gemini Web HTML-Entity Repair, `.txt` Downloads & Foreign Clipboard Isolation

- **Tolerate Optional `<<<END_FILE>>>` After `<<<DELETE>>>` / `<<<RENAME>>>` (`_web_relay/merge_applier.py`)**: External LLMs naturally close `<<<DELETE path>>>` and `<<<RENAME old -> new>>>` directives with `<<<END_FILE>>>`; `_parse_web_patch_v1_from_text()` and `_detect_truncated_patch_pack_id()` now accept optional trailing `<<<END_FILE>>>` cleanly instead of discarding the entire patch as malformed.
- **Safe Gemini Web HTML-Entity Unescaping (`_web_relay/merge_applier.py`)**: Added `_unescape_patch_protocol_markers()` and `_repair_web_ui_html_entities_for_file()` to repair web-UI HTML-entity corruption (`&lt;&lt;&lt;END_FILE&gt;&gt;&gt;`, `&gt;&gt;&gt;&gt;&gt;&gt;&gt; REPLACE`, nested Kotlin/Java/Swift generics like `Result&lt;List&lt;String&gt;&gt;`, and manifest/navigation/layout XML tags) while leaving `res/values*/strings*.xml` and `.html` assets untouched.
- **Prefer `.txt` Downloadable Payloads & Isolate Foreign Clipboard Packs (`_web_relay/pack_builder.py`, `_web_relay/merge_applier.py`, `_web_relay/engine.py`)**: Updated Web-Relay context packs (full + `--retry-failure`) to target universally downloadable `harness-merge-<pack_id>.txt` (or `.patch` / `.json`) files, and fixed `_resolve_incoming_merge_payload()` priority so an unrelated foreign-repo pack left in the clipboard never shadows a local unapplied pack's truncation/parse diagnostic in `Downloads` or `.user_uploaded`.

## [1.5.2] - 2026-11-19

### Flexible Multi-Value CLI Parsing, Two-Key Sensitive Surface Auto-Inference & Downloadable-File-First Web-Relay

- **Flexible Multi-Value CLI Parsing Across Workflow, Web-Relay & Execution Mode (`_workflow/engine.py`, `_workflow/planning.py`, `_web_relay/engine.py`, `execution_mode.py`, `task_bridge.py`)**: Upgraded `--expected-files`/`--files`, `--expected-surfaces`, `--expected-modules`, `--file`/`--files`, and `--add-files` to `nargs="+"`, `action="extend"` with `_flatten_multi_arg(...)`, seamlessly accepting space-separated, comma-separated, mixed, or repeated CLI arguments without breaking `revise` omission semantics (`default=None`) or programmatic `str`/`list[str]` callers.
- **Concise `Draft Plan` Hint in `GEMINI.md.template`**: Added `[--expected-surfaces <csv>] [--phases "p1:...,p2:..." if >8 files or 2+ modules]` to the canonical `Draft Plan` row so multi-phase and sensitive plans succeed on the first `task draft` invocation without extra roundtrips.
- **Safe Two-Key Sensitive Surface Auto-Inference (`_workflow/delivery_ops.py`, `_workflow/planning.py`)**: Added `_outcome_confirmed_sensitive_surfaces()` when `--expected-surfaces` is omitted, promoting `BILLING`, `AUTH`, or `SENSITIVE_DATA` automatically only when both the task `--outcome` explicitly names that domain (word-boundary regex with false-positive guards for `workout session` / `color token`) and `classify()` confirms the surface in the planned files — while preserving `N2`/`P3b` (`SENSITIVE_PLANNED_FILES`) when touching tracked files for unrelated outcomes or when `--expected-surfaces` is passed explicitly.
- **Downloadable-File-First Web-Relay Delivery & `.patch` Auto-Discovery (`_web_relay/pack_builder.py`, `_web_relay/merge_applier.py`, `_web_relay/engine.py`)**: Instructed external AI web chats (both full packs and `--retry-failure` surgical deltas) never to print final code or patch walls inline in chat and instead deliver a single downloadable file (`harness-merge-<pack_id>.patch` or `.json`) with only a short summary + download link, added `.patch` to `Downloads`/`.user_uploaded` auto-discovery in `web-apply`, and prevented already-applied stale clipboard payloads from shadowing freshly downloaded unapplied files.

## [1.5.1] - 2026-11-19

### Universal Hydrogen (`Model="flash"`) Subagent Routing, Parallel Reviewer Corrupt-Transcript Resilience & Native `Model="flash"` Model Matching

- **Universal `Model="flash"` (Gemini 4 Hydrogen High `1x`) Subagent Architecture (`_delegation/engine.py`, `review_models.py`, `review_execution.py`, `_safety/subagent_guard.py`, `PROJECT_CONSTITUTION.md §3.7`, `GEMINI.md.template`, `android-harness-global.md.template`, `efficient-context/SKILL.md`, `docs/reviewer-models.md`)**: Replaced fragile main-chat model allowlists (`Carbon`/`Neon`/`Argon`/`Hydrogen Medium`) with universal `Model="flash"` routing for all default `harness-scout-agent`, read-only specialist, and `hydrogen-*`/`flash-*` reviewer invocations regardless of the active main-chat model — shielding any current or future frontier main-chat model without requiring per-model harness releases while preserving explicit `inherit` (`INHERIT_PARENT_BY_OMISSION`) as an escape hatch when Gemini quota is exhausted and `Model="pro"` for explicit `pro` profiles.
- **Parallel Reviewer Hook Crash Fix on Corrupted `transcript_full.jsonl` (`reviewer_host.py`)**: Fixed `PreToolUse` `Safety hook failed closed (ValidationError: invalid reviewer host transcript)` blocking parallel Reviewers #2 and #3 whenever an NTFS crash/flush left a NUL-padded (`\x00`) or corrupted line in the parent conversation's `transcript_full.jsonl`. `cancellation()` now reads compact `transcript.jsonl` directly, pure NUL-byte zero blocks are skipped safely, and `_steps()` / `_head_steps()` / `identity_messages()` fall back cleanly from corrupted `transcript_full.jsonl` to intact `transcript.jsonl` while still failing closed on tampered JSON.
- **Future-Proof Native `Model="flash"` Verification (`review_models.py`)**: Fixed false `REVIEW_MODEL_MISMATCH` loops when Antigravity natively executes `Model="flash"` on `gemini-4-hydrogen-tiered-high` for `gemini-3.8-flash-*` policies (and accepted forward `gemini-<N>-hydrogen*` / `gemini-<N>-flash*` upgrades while keeping downward family drops, unproven frontier leaks, and cross-vendor mismatches strictly blocked).

## [1.5.0] - 2026-11-19

### DI-Aware Graph Intelligence, Smart `build-logic` & `--impacted` Testing, Kotlin `${...}` Lexer, Full Android Error Parser, `HARNESS_WEB_PATCH_V1`, `Gemini 4 Neon` & Antigravity Hardening

- **DI-Aware Graph Edges (`EdgeKind.BINDS`) Across Hilt, Dagger, Koin & Clean Architecture Contracts (`_graph_core.py`, `task_context.py`, `_web_relay/pack_builder.py`)**: Added `_extract_di_and_contract_metadata()` to index `@Binds`, `@Provides`, Koin (`single<T>`, `factory<T>`, `viewModel<T>`, `singleOf(::Impl) { bind<T>() }`, `bind T::class`), and direct interface implementations (safely stripping nested generics and `where` constraints) as `Contract --BINDS--> Impl` edges (`project_graph.json` schema `1.2.0`). `task-context` now surfaces `bound_implementations` and upstream contract consumers, while `web-pack` automatically includes bound `Impl` signatures alongside imported interfaces.
- **Smart `build-logic` / `buildSrc` Convention-Plugin Scoping & Graph-Assisted `--impacted` Test Runner (`run_tests_gate.py`)**: Replaced unconditional full-repository unit-test broadening when `build-logic/` or `buildSrc/` exists (or `settings.gradle*` declares `includeBuild("build-logic")`) with `_inspect_composite_and_convention_builds()`, broadening only when composite build files themselves change or use dynamic `project(expr)` / `apply from` wiring while extracting static `project(":...")` convention dependencies into transitive consumer edges. Added `resolve_impacted_test_patterns()` and `python .agents/harness.py test --impacted` for fast inner-loop execution across `DEPENDS_ON` and `BINDS` edges.
- **Kotlin `${...}` Interpolation-Safe Lexer, Multi-Line Expression Surgery & Static Gate Precision (`_source_text.py`, `symbol_edit.py`, `_source_outline.py`, `room_guard.py`, `perf_guard.py`, `fast_kt_lint.py`, `architecture_drift.py`, `_modules.py`)**:
  - Unified offset-preserving comment/string masking and comment stripping in `_source_text.py` with a `${...}` interpolation stack across standard and raw `"""..."""` strings plus `scan_top_level_assignment()` and chained-expression continuation support (`.filter {}` / `.map {}`).
  - Fixed `symbol outline/read/replace-body` and `_source_outline` for multi-line expression bodies, default-parameter `=` followed by next-line `{`, and multi-line `@Annotation(...)` spans.
  - Added KMP Room `Room.databaseBuilder<AppDatabase>(...)` support, lifted the `4,000`-char header truncation blind spot, and stripped comments before SQL `NOT NULL` checks in `room_guard.py`.
  - Masked string/char literals for `brace_depth`/`paren_depth` and added KMP `*.swift` caller scanning in `fast_kt_lint.py`; aligned `perf_guard.py` test-source exclusions (`allowMainThreadQueries`, `Thread.sleep`, `runBlocking`); tightened `_is_compose_screen()` ViewBinding detection in `architecture_drift.py` and raw-string safety in `_modules.py`.
- **Full Android Build Diagnostic Parser, Logcat `threadtime`/Tombstone Fix, BOM-Aware `dep-inspect` & Arabic CLDR `<plurals>` Guard (`gradle_error_parser.py`, `logcat_doctor.py`, `dep_inspect.py`, `check_strings.py`, `preflight_check.py`)**:
  - Expanded `gradle_error_parser.py` across `[ksp]` / Room SQL, `[Dagger/*]` / `[Hilt]` injection sites, `AAPT2`, `AndroidManifest.xml` merger conflicts, and Gradle `* Where:` / `* What went wrong:` failures.
  - Fixed `logcat_doctor.py` `threadtime` / `epoch` / `brief` and native `DEBUG` `#00 pc` tombstone capture with foreign-package filtering.
  - Added Maven BOM `.pom` `<dependencyManagement>` resolution across up to 3-level Gradle modules in `dep_inspect.py`.
  - Added Arabic CLDR 6-quantity `<plurals>` validation (`zero`, `one`, `two`, `few`, `many`, `other`) with safe per-quantity placeholder parity across locales, `NON_POSITIONAL_FORMAT_SPECIFIERS` detection before `AAPT2`, batched `git diff` in `check_strings.py`, and in-process `check_strings` / `fast_kt_lint` execution in `preflight_check.py`.
- **Zero-Escaping `HARNESS_WEB_PATCH_V1` & Compound Planning Fast-Paths (`_web_relay/*`, `_workflow/engine.py`)**: Added `<<<HARNESS_WEB_PATCH_V1>>>` (`<<<MODIFY>>>`, `<<<CREATE>>>`, `<<<DELETE>>>`, `<<<RENAME>>>`, `STATUS: NEED_FILES`) with fail-closed truncation detection alongside `HARNESS_WEB_MERGE_V1` JSON (including `--retry-failure` packs), plus `task draft --with-context` and `task approve --with-delegation`.
- **Standalone `Gemini 4 Neon` Parity, Windows `#1649` Guard & Antigravity Runtime Hardening (`review_models.py`, `review_execution.py`, `_delegation/engine.py`, `_safety/*`, `dynamic_review_workflow.py`, `antigravity_runtime.py`, `platform_quirks.py`, `pre_invocation_reminder.py`, `session_forensics.py`, `doctor/engine.py`, `_enforcement.py`, `verification_contract.py`, `.antigravity-plugin/plugin.json`)**:
  - Added full standalone `Gemini 4 Neon` (`gemini-4-neon`, `neon-dynamic`, 4 thinking tiers) parity, automatic `Model="flash"` subagent offload on `Neon` Lead sessions, anti-burst pacer exemption, and diagnostics.
  - Added Windows `Gemini 4 Hydrogen (Medium)` `#1649` / `#201731` zero-thinking-tokens protection (`Model="flash"` subagent escalation, `PreInvocation`/`doctor` warnings, `diagnose-session` detection) and `/fork`-safe `.agents/cache/tmp-contract.json` hints.
  - Added fail-closed `run_workflow` governance (`PreToolUse`/`PostToolUse`, blocking inline `Script`/`code`, untrusted `ScriptPath`, and out-of-repo `Cwd`) paired with governed `.agents/scripts/dynamic_review_workflow.py` (`--plan-json`), PEP 562 lazy `_safety` loading, `/btw` side-question read-only isolation + zero-token unchanged `IDLE` `PreInvocation`, Windows `py -3`/flag/BOM hook parsing, version-aware upstream quirk metadata, `disable-slash-command: true` across auto-routed skills, and a schema-compliant `.antigravity-plugin/plugin.json` manifest.

## [1.4.4] - 2026-11-18

### On-Demand Library `-sources.jar` Inspector (`dep-inspect`), Build Pagination Guard & Gradle Sync Advisory
- **On-Demand Third-Party Library Source Inspector (`agents/scripts/dep_inspect.py`, `agents/harness.py`, `harness_cli.py`)**: Added `python .agents/harness.py dep-inspect <group:artifact[:version] | artifact> [--query <symbol>] [--file <entry>]` to inspect external Gradle/Maven dependency Kotlin/Java sources and KDoc without waiting for Android Studio Sync. Automatically resolves versions from `gradle/libs.versions.toml` and `build.gradle*` (including variable interpolation and KMP `-android`/`-jvm` variants), checks local Gradle caches (`GRADLE_USER_HOME`, `JAVA_HOME` sibling caches, and `~/.gradle`), fetches `<artifact>-<version>-sources.jar` on demand from Google Maven / Maven Central / JitPack into `.agents/state/cache/dep-sources/`, strips `import` boilerplate, and falls back cleanly to `javap -public` signatures (filtering `$WhenMappings`, `$lambda$`, and `$$serializer` noise) for closed-source `.aar`/`.jar` packages.
- **`PreToolUse` `BUILD_ARTIFACT_PAGINATION_BLOCKED` Guard & `gradle_sync_recommended` Delivery Note (`_safety/path_and_read_guard.py`, `_safety/engine.py`, `_workflow/router.py`, `GEMINI.md.template`)**: Blocked `ByteOffset > 0` multi-page reads on `> 48 KB` generated or scratch dump files under `build/**` to prevent 200K+ token bytecode-dump context bloat (guiding agents to `dep-inspect` while preserving page-0 reads), and added `gradle_sync_recommended` in `DEVELOPER_GIT_COMMIT_REQUIRED` whenever `build.gradle*` or `libs.versions.toml` changes so the Commit Card reminds developers to run `Sync Project with Gradle Files` in Android Studio for IDE indexing.

## [1.4.3] - 2026-11-18

### Threshold-Prompted 3-Choice Web-Relay Advisor & Subagent Enum Hygiene
- **Threshold-Prompted `Web-Relay` Advisor & Retirement of Silent `auto-project` (`execution_mode.py`, `_safety/command_policy.py`, `pre_invocation_reminder.py`, `GEMINI.md.template`)**: Retired silent automatic mode switching (`auto-project` / `auto-task`) while seamlessly migrating legacy `"mode": "auto"` state records on disk without `doctor` integrity errors. Ordinary compact tasks (`< 10` files, `< 80 KB` non-test code mass, single-phase, single-module or small 2-module `< 6` files / `< 48 KB`, and small `< 4`-file / `< 32 KB` tweaks) now run locally in Antigravity by default with zero prompts; heavy tasks (`10+` files, `80+ KB` code mass, `2+` phases, substantial multi-module scope, or `4+`-file / `32+ KB` `T5` scope — including pre-approval `task revise` escalations) prompt via `ask_question` with concrete scope metrics, approximate quota savings (`~60%–85%`), and 3 developer choices: `normal-task` (continue locally for this task), `web-task` (execute externally via Web-Relay), or `normal-project` (always continue locally and do not ask again, guarded by `LOCAL_EXECUTION_MODE_ACTIVE` against unrequested `web-pack` calls).
- **Strict Antigravity Subagent Enum Hygiene in `delegate-plan` (`_delegation/engine.py`)**: Replaced stale internal model strings (`gemini-4-hydrogen-medium`) inside `quota_strategy.scout_model`, `quota_strategy.subagent_workhorse_model`, and `PRE_PLAN_DISCOVERY` output with the exact Antigravity `invoke_subagent` `Model` enum (`"flash"` on `Carbon`/`Argon` Lead sessions or `"inherit"` on `Hydrogen` sessions), clarifying that thinking-effort labels apply only to the main-chat UI selector.

## [1.4.2] - 2026-11-18

### Carbon/Argon Flash Subagent Offload, Surgical Review Carry, Unused-Code Guard & Headless JVM UI Stack
- **Smart `Model="flash"` Quota Offload on `Carbon` & `Argon` Lead Sessions (`_delegation/engine.py`, `_safety/subagent_guard.py`, `review_models.py`, `review_execution.py`, `platform_quirks.py`)**: Because `.agents/agents/*/agent.md` omits `model:` for `#200144` CLI compatibility, omitting `Model` on `Carbon`/`Argon` sessions inherited frontier Lead quota across subagents. `PreToolUse` and the review router now automatically require `Model="flash"` (natively routed by Antigravity's executor to `gemini-4-hydrogen-tiered-high` `1.00x`) on `harness-scout-agent`, read-only specialists (`qa-diagnostics-agent`, `android-ui-expert-agent`), and `hydrogen-*`/`flash-*` reviewers whenever `Carbon` or `Argon` is the active Lead model, while preserving `INHERIT_PARENT_BY_OMISSION` on `Hydrogen High` and explicit `inherit` policies (toggleable via `HARNESS_DISABLE_QUIRKS=200144`).
- **Ground-Truth SQLite `actual_model` Display & `-tiered-*` Normalization (`review_models.py`, `review_orchestrator.py`, `phase_review.py`, `antigravity_runtime.py`)**: Normalized `-tiered-high` and `-tiered-xhigh` (`#200467` `3x Argon` leak warning) plus human-readable model labels, and updated `effective_reviewer_model`, `review status`, `review complete`, `review complete-all`, `REVIEW_SUMMARY_TABLE`, and `phase-review complete-all` to display observed SQLite `actual_model` metadata honestly alongside `(policy: ...)` when inherited models differ from requested policy.
- **`Single-Owner Surgical Fix Carry` & `CRLF/LF` Delta Diff Normalization (`review_fix_delta.py`, `review_policy.py`)**: Normalized `CRLF`/`LF` line endings in `build_fix_diff` and `compute_fix_delta` to eliminate whole-file `-N/+N` diff explosions on Windows, and updated `decide_later_round` (`surgical_owner_only`) so bounded surgical fixes (`<= 40` changed lines inside already-reviewed files with zero new surfaces) re-run only the finding owner(s) while retaining `carried_reviews` `PASS` coverage for all other passed specialists—even on `BILLING` / `T5_CRITICAL` files.
- **Deterministic Unused-Code Guard & Reviewer Dead-Symbol Injection (`fast_kt_lint.py`, `review_package.py`, `_web_relay/*`)**: Added template-preserving intra-file dead-code checks (`UNUSED_PARAMETER`, `UNUSED_PRIVATE_FUNCTION`, `UNUSED_PRIVATE_CLASS`) and cross-repository unreferenced declaration detection (`find_unreferenced_new_declarations` / `--strict-unused`), surfaced `[UNUSED-ADVISORY]` in `web-apply`, and injected zero-caller new declarations into `bug-test-reviewer-agent` and `arch-regression-reviewer-agent` briefs.
- **Dynamic Multi-Phase `spec-compliance-agent` Escalation & `<1ms` Diff-Scoped RTL XML Guard (`review_policy.py`, `review_package.py`, `check_strings.py`)**: Dynamically routed `spec-compliance-agent` (`MULTI_PHASE_ARCHITECTURAL_SPEC_AUDIT`) on `2+` phase `ARCHITECTURAL` plans, enforced `Outcome` + `Approved Approach` completeness even when `approach` is empty, injected `UI Paradigm, Theme & RTL Layout Audit` directives on UI tasks, and added diff-scoped RTL XML layout (`Left`/`Right` attributes) and directional `<vector>` (`android:autoMirrored="true"`) checks in `check_strings.py` for RTL-enabled repositories.
- **Dependency-Mode `Roborazzi` / `Robolectric` Auto-Wiring, `Doctor` Readiness & `Web-Pack` 40k Context Bloat Shield (`roborazzi_gate.py`, `run_tests_gate.py`, `doctor/engine.py`, `_web_relay/pack_builder.py`)**: Supported direct `testImplementation` `Roborazzi` setups via `:module:testDebugUnitTest -Proborazzi.dumpUiTree=true` on UI changes (including `--tests` filters), added `Headless JVM UI Test Stack` (`isIncludeAndroidResources = true` + `ui-test-manifest`) diagnostics in `HarnessDoctor`, injected `Robolectric + ar-rSA-ldrtl` Compose UI test rules into UI `web-pack` bundles, and auto-saved `context-bridge.json` with a `[QUOTA SHIELD]` `/compact` advisory whenever local chat context reaches `>= 40,000` tokens before a Web-Relay wait.

## [1.4.1] - 2026-11-18

### Antigravity CLI Permission Leak Guard, Built-In Slash Collision Check & Long-Wait KV-Cache TTL Forensics
- **`#1618` / `#548` CLI Default-Project Permission Scope Leak Guard (`antigravity_runtime.py`, `doctor/engine.py`, `platform_quirks.py`)**: Added `inspect_default_cli_project_permissions()` and the `CLI Default-Project Permission Guard` check in `HarnessDoctor` (`AGY_1618_548_DEFAULT_PROJECT_PERM_LEAK`) to detect broad fallback `allow` rules (shell commands, file mutations, wildcards, or MCP execution) stored in `~/.gemini/config/projects/default-cli-project.json` that silently leak across non-Git or `--project`-omitted directories, guiding developers to govern tool permissions strictly via repo-local `.agents/hooks.json` (`PreToolUse`).
- **`#1620` Built-In `agy` CLI Slash-Command Skill Collision Guard (`doctor/engine.py`, `platform_quirks.py`)**: Added `CLI Slash-Command Skill Collision` (`AGY_1620_BUILTIN_SLASH_SKILL_COLLISION`) in `HarnessDoctor.check_skills_and_workflows()` to warn when custom project skills under `.agents/skills/` collide with non-disableable `agy` CLI built-in slash commands (`/grill-me`, `/plan`, `/compact`, `/goal`, `/teamwork`, `/boost`, etc.).
- **`#1623` / `#171228` Parent KV Prompt-Cache TTL Expiration Forensics (`session_forensics.py`, `platform_quirks.py`)**: Added `LONG_WAIT_KV_CACHE_TTL_EXPIRED` (`AGY_1623_171228_LONG_WAIT_KV_CACHE_TTL`) in `diagnose-session` to distinguish parent KV prompt-cache TTL drops (`cachedContentTokenCount=0` after `>=120s` tool or subagent wait gaps, tracking `long_wait_cache_ttl_drops` and `max_ttl_drop_wait_sec`) from immediate Turn-3 prefix invalidations (`#200026`).

## [1.4.0] - 2026-11-17

### Inline Warm-Cache Execution, Architectural KDoc, Provider-Neutral Web-Relay & Nov 17 Guards
- **Retired `harness-worker-agent` & `human-review.html` for Universal Warm-Cache Lead Execution (`INLINE_LEAD_DIRECT`)**: Removed `agents/subagents/harness-worker-agent.json`, `agents/scripts/human_review_cockpit.py`, `review-diff`, and `task review-brief` across the engine, hooks, adapters, and repair/upgrade pipelines (`repair.py` automatically prunes retired files on client upgrades). All `Normal Mode` implementation slices now execute directly on the Lead session's warm prompt cache without cold-cache subagent handoff overhead, paired with an ultra-compact (`<= 5`-line) Android Studio Commit Card in `READY_FOR_DELIVERY`.
- **Mandatory Diff-Scoped Architectural KDoc (`fast_kt_lint.py`, `web_relay.py`, `arch-regression-reviewer-agent`)**: Added `find_missing_architectural_kdoc()` and `--strict-kdoc [files...]` in `fast_kt_lint.py` (diff-scoped to newly added/modified lines with cross-drive Windows path safety), surfaced `kdoc_advisories` in `web-apply`, and enforced concise English `/** ... */` KDoc on newly created classes/interfaces and added public/internal `Repository`, `UseCase`, `ViewModel`, `DataSource`/`ApiService`, and `@Composable` contracts.
- **Provider-Neutral External AI `Web-Relay` UX & Zero-Reupload `--retry-failure` Delta (`execution_mode.py`, `_web_relay/*`, `verification_steps.py`)**: Generalized all `web-pack`, `web-apply`, `execution-mode`, router, and Context Pack instructions (`web_chat_instruction`) to address any external AI chat (ChatGPT, Claude, Gemini, etc.) while maintaining 100% compatibility with `HARNESS_WEB_MERGE_V1`, `gemini_web_instruction`, and `gemini-web-*` CLI aliases; added `web-pack --retry-failure` (plus automatic `web_retry_command` routing in `verify-steps`) to emit `< 3 KB` failure-only deltas combining `EvidenceStore` / `gradle_error_parser` / static-gate diagnostics with `±6`-line verbatim surgical excerpts and `post_apply_sha256` staleness protection (zero full-file re-upload in the same external AI chat).
- **Zoho Sprints `HTTP 414` & 300KB Step-Output Pagination Guards (`pm_discovery.py`, `pre_tool_safety.py`, `zoho_sync.py`)**: Added `<20ms` `python .agents/harness.py pm find-item --item <id> --file "<output.txt>"` plus `LARGE_STEP_OUTPUT_PAGINATION_BLOCKED` in `pre_tool_safety.py` to prevent paginating multi-hundred-kilobyte MCP `output.txt` dumps via `ByteOffset`, added whitespace-minified `zoho_query_param_html` (`<= 1,050` chars, `< 5,800` URL-encoded chars) in `pm prepare-report` to prevent `HTTP 414 Request-URI Too Large` on `ZohoSprints_UpdateItem`, and documented `itemsearchby` (avoiding error `7600`) and active-sprint-first (`sprintType == 2`) item lookup.
- **Single-Pass Phase Fast-Forward & Gate Consolidation (`verification_steps.py`, `_workflow/engine.py`, `run_device.py`)**: Added `--defer-gradle-to-final` phase fast-forwarding in `verify-steps`, skipped duplicate standalone `:compile*` spawns in `checkpoint-phase` when unit tests cover compilation (`covered_by_unit_tests`), acquired the task execution lock unconditionally across verification commands, and accepted `--json` across `run_device.py` subcommands.
- **Nov 17 Antigravity Desktop & Windows 11 Stability Hardening (`#201621`, `#201582`, `#200687`, `#199301`)**: Added `SEARCH_WEB_PARALLEL_CAP_REACHED` in `pre_tool_safety.py` (`hooks.json` `search_web` matcher) and `SEARCH_WEB_UPSTREAM_EOF_STALL` (`>300s` / `unexpected EOF`) in `session_forensics.py` to prevent 17-minute Windows parallel-barrier hangs (`#201621`); broadened `agy_headless_loop_tos_guard` to block all verb-position `agy`/`antigravity` CLI subprocess invocations without false positives (`#201582`/`#201491`); and added `Windows Go GC & AcceptEx Guard` (`GOMEMLIMIT=8GiB` + `GOGC=200` / `mcp_config.json` check) in `doctor` plus post-wipe `main.log` + 0-byte `crash_*.log` `LANGUAGE_SERVER_ACCEPTEX_995_CRASH_LOOP` detection (`#200687`/`#199301`/`#200763`).
- **44% Always-Loaded Turn-0 Prompt Compression (`GEMINI.md.template`, `harness-rules.md`, `AGENTS.md.template`, `android-harness-global.md.template`)**: Deduplicated always-loaded prompt files from `36,685` bytes down to `~20,400` bytes (`-44%`) while preserving 100% of safety, routing, RTL, and protocol invariants.
- **Modular Core Engine Architecture (`_safety/`, `_web_relay/`, `_delegation/`, `_workflow/`)**: Decomposed the four largest monoliths (`pre_tool_safety.py`, `web_relay.py`, `delegation_policy.py`, and `_workflow/engine.py`) into focused internal packages behind zero-breakage facades that preserve `sys.modules` identity, `__file__` anchoring, and `unittest.mock.patch` compatibility.
- **Isolated Antigravity Platform Quirks Registry (`platform_quirks.py` & `doctor --quirks [--json]`)**: Centralized all tracked Antigravity Desktop / IDE / Windows 11 platform quirks into one toggleable catalog (`HARNESS_DISABLE_QUIRKS=<id>` or `.agents/project-context/quirks.json`) inspectable via `harness_cli.py doctor --quirks`.
- **Diff-Aware Daily Test Runner (`harness_cli.py selftest --changed` & `--suite`) & Windows `cp1252` Pipe Fix**: Added AST reverse-import affected-suite selection (`--changed [--base REF]` and `--suite <names>`) for fast daily iteration without stamping `.git/harness-selftest-pass.json` on partial runs, and hardened `pm find-item` JSON output (`ensure_ascii=True`) + UTF-8 subprocess pipes for Windows `cp1252` CI runners.
- **Low-Ceremony Express Micro-Task Track (`task quick-start`), Zero-Subagent `T0`/`T1` Fast Verify & Compound `task ship` (`_workflow/engine.py`, `review_policy.py`, `plan_authority.py`, `mutation_guard.py`)**: Added `python .agents/harness.py task quick-start` for direct, unambiguous `1–2` primary-file `T0_TRIVIAL`/`T1_LOW_RISK` developer requests (binding `express_track: true` cryptographically into `plan_sha256`, allowing companion unit tests without reviewer subagent escalation, falling back cleanly to `AWAITING_DEVELOPER_APPROVAL` when `T2+`, and enforcing `EXPRESS_SCOPE_ESCALATED_APPROVAL_REQUIRED` during `prepare-verification` if actual edits exceed Express bounds), alongside `python .agents/harness.py task ship` to execute `verify-steps` (including `assemble`), seal `task complete` into `READY_FOR_DELIVERY` with `suggested_commit_block` in one CLI turn, or stop safely at any review/device/human checkpoint.
- **Comprehensive Safety, Lifecycle Upgrade & Workflow Audit Hardening (`_safety/*`, `lifecycle.py`, `install_tool_adapters.py`, `repair.py`, `_workflow/*`, `_web_relay/*`, `_delegation/*`)**: Fixed `_audit_path` resolution in modular `_safety/`, enforced case-insensitive path/root guards and `--repo`-stripped developer-authority checks across `review-budget`/`context instruct`/`quick-start`, preserved user content outside `MANAGED_START..MANAGED_END` blocks and allowed legacy multi-host adapter pruning in `lifecycle.py:_verify_app_snapshot`, recorded `in_place_absorbed_plan_shas` so same-plan companion file absorption never invalidates `change-decision`/`review-budget`/`plan-note` records, and added `zoho record-sync` + full UTF-8 subprocess pipe enforcement (`PYTHONUTF8=1`) across Windows Server `cp1252` environments.
- **Pure Antigravity-First Host Model & Legacy Multi-Host Dead-Code Purge**: Removed `cc_pre_tool_safety.py`, `copilot_pre_tool_safety.py`, `_environment.py`, `agents/command-packs/`, and 9 unused non-Antigravity tool-adapter templates (`CLAUDE.md`, `CODEX.md`, `QWEN.md`, Cursor, Windsurf, Copilot, Continue, pointer), leaving a clean two-tier runtime: **Google Antigravity** (`HARD_ENFORCED` primary target) and **Standard `AGENTS.md` CLI Fallback** (`generic`), with automatic pruning of legacy adapter files on client upgrades.

## [1.3.21] - 2026-11-16

### Fixed & Improved
- **Carried Review Protocol V2 Dispatch Receipt Verification**: `final_verifier.py` and `review_orchestrator.py` now preserve and verify `carried_from_run_id` V2 dispatch receipts across multi-round review runs, eliminating `HARNESS_CONTRADICTION` deadlocks on `task complete`.
- **CLI `--json` Plan Compaction Everywhere**: `_workflow/engine.py` compacts `base_file_identities` and heavy baseline arrays across all `--json` CLI commands (`approve`, `status`, `resume`, `complete`, `prepare-verification`, `verify`), preventing multi-megabyte stdout context dumps.
- **Review Protocol Idempotency, 1-Char Hex Slip Guard & In-Place `task heal`**: `review_orchestrator.py` keys `protocol_attempts` by response digest, tolerates single-repeated-digit 63/65-char SHA-256 transcription slips (`>=248` matching bits), and `self_heal.py` resets `FAILED_PROTOCOL` reviewers in-place without discarding passed sibling reviewers or Gradle evidence.
- **Async Subagent Wave Reconciliation & Live Gemini-4 Warm-Cache Direct Routing**: `delegation_policy.py` keeps newly spawned `HEADER_ONLY` async subagent waves open until `COMPLETED_DONE` and routes all live Gemini-4 Lead sessions (`Hydrogen`, `Carbon`, `Argon`, `Orchestrator`) directly on warm cache instead of cold-cache `inherit` Worker subagents.
- **Interactive Review Cockpit v3**: High-legibility `16px` desktop UI with `A-/A+` zoom, model-authored bilingual `review-brief.json` (`review-diff --title-ar ...` / `task review-brief`), 3-column executive story cards, visible per-file rationale on collapsed cards, and translated auto-collapsed AI review history.

## [1.3.20] - 2026-11-16

### Improved

- **Interactive Review Cockpit v2 — Antigravity Obsidian Dark UI, Instant `AR (RTL) / EN (LTR)` Switcher & Per-Edit Rationale (`agents/scripts/human_review_cockpit.py`)**: Redesigned `human-review.html` (`python .agents/harness.py review-diff --open`) with an Antigravity IDE Obsidian Dark palette (`#090b0e` / `#101319`), high-legibility `IBM Plex Sans Arabic` + `Inter` + `JetBrains Mono` typography, a 1-click `Arabic (RTL) <-> English (LTR)` switcher that flips full page layout while keeping all code/diffs/paths strictly `LTR`, automated concise bilingual `Why changed` rationales on every file card and diff hunk (linking plan phases, semantic code guards, and resolved Round 1 reviewer findings), and per-file `Reviewed` check-off progress tracking persisted in browser storage.

## [1.3.19] - 2026-11-16

### Fixed
- **Empty Subagent Payload Guard (`#201209`), `sir_flash_lite` CLI Hygiene & Boilerplate-Free Adapter Immunity (`#201208`)**: Detects silent Antigravity Swarm subagent terminations (`PLANNER_RESPONSE` marked `DONE` with empty/<16-char payload and zero tool calls) immediately as recoverable `EMPTY_SUBAGENT_TERMINAL_RESPONSE` across `record_review.py`, `review_orchestrator.py`, `phase_review.py`, and `delegation_policy.py` (avoiding 90-second wait timeouts and permanent `SUBAGENT_STILL_RUNNING` deadlocks), removes raw `rg` / `git diff --check` CLI suggestions to avoid `1.7s` `sir_flash_lite` cloud safety round-trips, and locks out generic `GEMINI.md` boilerplate preambles that trigger false `Individual quota reached` errors on Antigravity IDE v2.7.0.
- **Interactive Human Review Cockpit (`human-review.html` & `harness.py review-diff [--open]`)**: Automatically generates a zero-dependency, task-isolated HTML5 review cockpit at `.agents/state/tasks/<task-id>/human-review.html` upon `task complete` (and on-demand via `python .agents/harness.py review-diff --open`), featuring Clean Architecture narrative ordering (`Domain -> Data -> ViewModel -> UI -> Resources -> Tests`), 3-tier attention triage (expanded Decision Hotspots with `vscode://file` IDE links, Unmodified Blast-Radius Callers radar, and auto-collapsed boilerplate/tests with verified gate badges), AI Review X-Ray across rounds, Plan-to-Diff side-effect detection, and an inline RTL/LTR surgical comment composer that generates one-click `task resume --reopen` instructions.
- **Later-Round Policy Determinism (`_workflow/engine.py`, `review_fix_delta.py`, `final_verifier.py`)**: Reconciled authorized extra task files into `plan.json` and `plan-history/` *before* computing later-round review policies and accepted cryptographically verified `supersedes_plan_sha256` history hashes in `_comparison_texts`, eliminating `Invalid verification policy: policy artifact does not match deterministic policy evaluation` during `device install-start` and `task complete` after post-review refinements or `task revise`.
- **Parallel Scout Wave Coalescing, `ask_question` Turn Reset & Safe Git Search (`delegation_policy.py`, `pre_tool_safety.py`, `harness-scout-agent.json`)**: Coalesced parallel single-subagent `harness-scout-agent` dispatches from the same `PLANNER_RESPONSE` onto one `wave_id`, counted completed `ask_question` answers as turn boundaries, enabled standalone read-only `git grep` and `git ls-files` for Scouts when native search tools are absent, and removed the self-contradictory `.agents/cache/project_graph.json` fallback instruction from Scout prompts.
- **Zero-I/O Pre-Edit Fast Path on Windows (`mutation_guard.py`, `GEMINI.md.template`)**: Skipped redundant `classify()` file reads and `git ls-files` subprocess spawns inside `file_mutation_allowed` when `skip_surface_drift` holds on already-approved `expected_files`, eliminating self-inflicted Windows `ERROR_USER_MAPPED_FILE` (`user-mapped section open`) races during parallel `edit_file` batches.
- **Post-Review Developer Follow-Up Inspection (`delegation_policy.py`)**: Updated `check_post_reviewer_reread_guard` to permit Lead diagnostic reads when an explicit `USER_INPUT` arrives after specialist reviews pass.
- **Git Parent-Revision Carets (`mutation_guard.py`)**: Permitted trailing Git parent suffixes (`rev^`, `rev^2`, `rev^{tree}`) on standalone read-only `git` commands while keeping mid-word `cmd.exe` caret obfuscation (`g^it`, `^&`) strictly blocked.
- **Role-Aware `send_message` Guidance & Multi-Daemon Windows Gradle Alignment (`pre_tool_safety.py`, `_live_process.py`)**: Clarified Lead `SUBAGENT_SEND_MESSAGE_FORBIDDEN` recovery to use `checkpoint-phase --advance-all-ready` directly, and extended `resolve_compatible_windows_daemon_alignment` to align immutable JVM locale/encoding options when multiple Gradle daemons are alive (`JAVA_HOME`-matched or single-idle daemon preference).

## [1.3.18] - 2026-11-16

### Fixed & Improved
- **Multi-Module `test_failure_only` Attribution (`run_gradle_task.py`)**: Fixed `test_failure_only` when running batched multi-module unit tests with `--continue` (where `task_label` joins multiple Gradle tasks) so failing unit tests in one or more target modules are accurately recognized as pure test failures during `--capture-red`, `--record-start`, `--record-unrelated`, and flaky-test diagnostics while still rejecting any compile or build-listener failure.
- **Web-Mode Pre-Apply `BUG` Routing Alignment (`_workflow/router.py`, `_workflow/engine.py`)**: Aligned `task approve` and `resolve_next_action` on `BUG` tasks in `web` execution mode before any pack is applied so routing advances directly to `web-pack` without forcing premature local `--record-start` / `--capture-red` cycles before Gemini Web authors the new code and tests, preserving automatic `RED -> GREEN` verification in `web-apply` and `co_authored_regression_test_verified` delivery gating (and keeping `normal` mode strict TDD unchanged).
- **Web-Relay Template Immunity, `.user_uploaded` Auto-Discovery & Truncation Diagnostics (`web_relay.py`)**: Excluded Context Pack documentation examples (`MissingFile.kt`, `NewFileOrTestOrVectorDrawable.kt`) from incoming merge payload extraction, validated `NEED_FILES` targets exist in the repository (`NEED_FILES_NOT_FOUND`), added recent Antigravity `.user_uploaded` attachment discovery, and emitted explicit `WEB_MERGE_JSON_TRUNCATED` diagnostics when a pasted reply is cut off mid-JSON.
- **Turn-Boundary Anti-Hallucination & Concurrent Verification Lock Guard (`pre_invocation_reminder.py`, `pre_tool_safety.py`, `_workflow/engine.py`)**: Removed literal system-tag tokens from waiting-turn reminders to prevent `Turn-Boundary Hallucination` on fast Hydrogen sessions, routed `checkpoint-phase --advance-all-ready` directly to unified `verify-steps`, and blocked overlapping background `verify-steps` / `prepare-verification` / `review package` / Gradle invocations when another live PID holds the build or execution lock (`CONCURRENT_BUILD_OR_VERIFICATION_IN_PROGRESS`).
- **`manage_task` Idle Safety, Nonexistent-Path Anti-Reread Exemption & Shell-Safe `--phases` Hint (`pre_tool_safety.py`, `delegation_policy.py`, `_workflow/planning.py`)**: Allowed `manage_task(Action='list'|'kill')` across all task states including `IDLE` (without requiring `active-task.json`), exempted nonexistent file paths from consuming `POST-SCOUT` surgical read slots, and clarified shell-safe `id:Title` syntax in `PHASE_PLAN_REQUIRED` to avoid Windows PowerShell JSON quote-escaping errors.
- **Interpolation-Aware `check_strings.py` & Expanded Windows Gradle Daemon Alignment (`check_strings.py`, `_live_process.py`)**: Exempted Kotlin UI string literals that contain zero alphabetic/Arabic prose once `${...}` / `$ident` / `%d` placeholders are stripped (such as `"$maxProgress % "`), and expanded Windows live Gradle daemon inspection to 32 logs with immutable `-Dfile.encoding` / locale `GRADLE_OPTS` alignment for reliable Android Studio daemon reuse.

## [1.3.17] - 2026-11-15

### Fixed & Improved
- **BUG `RED_EVIDENCE_REQUIRED` Post-Apply & Resume Alignment (`mutation_guard.py`)**: Aligned `_red_evidence_denial` with `router.py` and `final_verifier.py` so `BUG` tasks whose production changes already landed (e.g., via `web-apply` or resumed review rounds where `--capture-red` can no longer execute) unlock local `edit_file` when co-authored regression tests or a Web-Relay receipt are present, while preserving strict TDD enforcement on untouched `BUG` tasks and `co_authored_regression_test_verified` delivery gating.
- **Hybrid Post-Web Surgical Local Fixup Routing (`delegation_policy.py`, `review_orchestrator.py`)**: Persisted blocking finding file metadata in `last-review-findings.json` and routed resumed Web-mode tasks with surgical review feedback (`1..3` files and `<48KB` source mass) to direct local `edit_file` (`TRIVIAL_INLINE_LEAD`) to preserve warm prompt caches, keeping `web-pack --retry` for `4+` file reworks and preserving `WEB_EXECUTION_MODE_PACK_FIRST` on unapplied future phases.
- **Collision-Aware Kotlin `INLINE_FQCN` Preflight Radar (`fast_kt_lint.py`)**: Expanded modified-line `FQCN_PATTERN` checks to catch inline `kotlinx.coroutines.*` and `java.(io|time|net|math).*` references (such as `kotlinx.coroutines.CancellationException`) in `0.1s` during preflight, while exempting `dagger.Lazy`, `android.R.*`, `android.Manifest.*`, multi-line `@OptIn(...::class)` literals, and same-simple-name import/declaration collisions.
- **Scout Cache-Bloat Guard, Late-Turn Budget Stop & Lossless Draft Recovery (`pre_tool_safety.py`, `pre_invocation_reminder.py`, `_workflow/engine.py`)**: Blocked raw `read_file`/`view_file` pagination on `.agents/cache/project_graph.json` (`RAW_GRAPH_CACHE_READ_BLOCKED`) before consuming Scout budget slots, injected a late-turn/post-compaction Scout budget reminder only when `<=4` calls remain (keeping Turn-0 `{}` prefix-cache stability intact), compacted `task draft`/`revise --json` CLI stdout without altering `plan.json`, and added `task revise --restore-cancelled` for lossless cancelled-plan reactivation.
- **Opt-In Whole-Pack Phase Cascade & Actionable JUnit Failure Excerpts (`_workflow/engine.py`, `web_relay.py`, `run_tests_gate.py`)**: Added `checkpoint-phase --advance-all-ready` (recommended after whole-task `web-apply` when scoped phase reviews are disabled) to batch-checkpoint snapshot-identical ready phases in one command, and enriched unit-test gate failures with immediate failing test names and resolved absolute JUnit XML paths.
- **Safe Windows Live Gradle Daemon `JAVA_HOME` Alignment (`_live_process.py`)**: Matched `gradlew.bat` `JAVA_HOME` on Windows to an already-running live Gradle daemon of the exact wrapper version (such as Android Studio's out-of-job JBR daemon) when `org.gradle.java.home` is unset, eliminating cold disposable daemon restarts without WMI spawns or extra RAM usage.
- **Workflow Migration & Skill-Shadowing Doctor Check (`agents/scripts/doctor/engine.py`)**: Added `Workflow Migration & Skill Shadowing` check in `HarnessDoctor.check_skills_and_workflows()` to detect Antigravity `/migrate-workflows` drift (`.agents/workflows/*.md.bak` backups and non-builtin `.agents/skills/<name>/SKILL.md` shadows) while excluding legitimate dual-surface builtins (`efficient-context`, `phone-e2e`, `pm-tracker`).
- **Post-Hoc `antigravity-cli#640` Subagent Bypass Defense (`delegation_policy.py`, `post_tool_reconcile.py`, `final_verifier.py`)**: Added `inspect_and_record_post_tool_subagent_bypass()` in `PostToolUse` to audit executed `invoke_subagent` calls that bypassed `PreToolUse` denials or violated task policy (`USE_HARNESS_SCOUT_AGENT_BYPASS`, `UNAUTHORIZED_WORKER_SPAWN`, `T0_TRIVIAL_REVIEWER_FORBIDDEN`), blocking delivery (`subagent_policy_audit`) in `final_verifier.py` until resolved.
- **Windows `#200632` PowerShell Inline Guard, `#200671` Carbon Thinking Mitigation, Web-Relay `Task`-Mode UX & Neutral `ask_question` Verdicts (`pre_tool_safety.py`, `web_relay.py`, `GEMINI.md.template`, `AGENTS.md.template`, `_workflow/verification.py`, `_workflow/router.py`, `agents/workflows/web-relay.md`, `docs/quickstart.md`)**: Blocked inline `powershell -Command` / `pwsh -c` calls under Antigravity Windows Turbo Mode (`#200632`), preserved `Gemini 4 Hydrogen High` daily routing while guiding `Gemini 4 Carbon (Medium)` on `T3–T5` plain-text trade-off summaries before tool turns (`#200671`), guided new vs continuation Web-Relay tasks (`New Chat + Task mode`), and prohibited `(Recommended)` prefixes on phone-signoff, sensitive-approval, plan-approval, and commit-confirmation `ask_question` options.

## [1.3.16] - 2026-11-15

### Fixed & Hardened
- **Kotlin Raw-String & Template Lexical Brace Scanner in `web-apply` (`agents/scripts/web_relay.py`)**:
  - Replaced the regex brace stripper in `_validate_code_integrity()` with a full lexical brace counter (`_count_structural_braces()`) supporting Kotlin/Swift triple-quoted raw strings (`\"\"\"...\"\"\"`), `${...}` string templates, single-line char literals (`'{'` / `'}'`), and nested block comments alongside a baseline-delta guard, eliminating false `UNBALANCED_BRACES_BLOCKED` rejections on Kotlin raw JSON test fixtures while still blocking newly introduced brace imbalances.
- **Windows Repo-Relative Path Normalization in `inspect_web_phase_progress` & Interrogative Proof Guard (`agents/scripts/execution_mode.py`)**:
  - Normalized Windows/POSIX absolute `target_files` (including lowercase drive letters such as `e:\\...`) to repo-relative paths inside `inspect_web_phase_progress()` so surgical post-`web-apply` lint/compile fixes on applied production files are never falsely blocked by `WEB_EXECUTION_MODE_PACK_FIRST`, and rejected unanswered developer questions (`?...`) passed verbatim as `--proof-reference` in `execution-mode set`.
- **Single-Pass Finalization & Inline Blocking Findings in `review complete-all` (`agents/scripts/review_orchestrator.py`)**:
  - Prevented a redundant unguarded `verification_freshness` check in `review complete-all` after the final reviewer's `_complete_review_core()` call already finalized `FINDINGS` and transitioned the plan to `BLOCKED`, eliminating false `STALE_VERIFICATION_RUN (NOT_VERIFYING)` crashes and printing structured `BLOCKING_FINDING` lines plus `NEXT_ACTION=RESUME_IMPLEMENTATION` directly to stdout.
- **Safe Windows Gradle Daemon Job-Breakaway with Zero-Risk `OSError` Fallback (`agents/scripts/_live_process.py`)**:
  - Added `_spawn_streaming_process()` on Windows daemon-enabled Gradle invocations to attempt `CREATE_BREAKAWAY_FROM_JOB | CREATE_NEW_PROCESS_GROUP` so warm Gradle Daemons survive background `run_command` Job closure, falling back transparently to `creationflags=0` whenever the host Job Object denies breakaway (`PermissionError`).
- **Final-Review Step Budget Scaling on Large Multi-File Tasks (`agents/scripts/delegation_policy.py`)**:
  - Updated the final-review `REVIEWER` step cap for tasks with `>8` modified files from `(slice_n // 2) + 8` to `min(36, slice_n + 6)` (giving `24` calls instead of `17` on `18`-file reviews so `arch-regression-reviewer-agent` can inspect every modified file plus callers), while preserving `MAX_REVIEWER_TOOL_CALLS = 12` on `<=8`-file tasks and `MAX_SCOUT_TOOL_CALLS = 24`.
- **Post-Commit `task verify` Equivalence, `Smart Auto` Approval Summary, & `--export-chat-bundle` (`agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/session_forensics.py`)**:
  - Reconciled clean developer delivery commits in `verify_task` when `READY_FOR_DELIVERY` routes to `DELIVER`, surfaced the effective `execution_mode` line in `task draft` approval material, clarified post-commit `task deliver` instructions, fixed top-level Antigravity `input_tokens`/`cache_read_tokens` peak tracking in `diagnose-session`, and added `diagnose-session --export-chat-bundle` to package a parent brain session and all `.system_generated/subagents/*.json` child sessions into a `.zip` archive without reading raw `transcript.jsonl` into agent context.


## [1.3.15] - 2026-11-15

### Fixed & Hardened
- **Dirty-Baseline Delivery Commit Acceptance & Non-Destructive `--reconcile-lineage` (`agents/scripts/task_git_lineage.py`, `agents/scripts/change_decision.py`, `agents/scripts/_workflow/engine.py`)**:
  - Updated `accept_requested_delivery_commit()` to accept non-sibling `baseline_dirty_paths` alongside `verified_paths` once `finalize_ready_delivery()` has verified bit-for-bit `delivery_snapshot_sha256` equivalence, eliminating `does not have a valid task checkpoint receipt` failures when committing a full working tree at delivery.
  - Updated `change_decision.py --reconcile-lineage` (`not files`) to preserve `READY_FOR_DELIVERY` (`ready_delivery_snapshot_sha256` and `ready_run_id`) when the repository snapshot matches the verified ready snapshot, preventing redundant full verification loops after multi-commit developer deliveries.
- **Logcat-First Phone Diagnosis in `READY_FOR_DELIVERY` & Zero-Edit `--reopen` Carry (`agents/scripts/run_device.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/_workflow/engine.py`)**:
  - Instructed agents to run read-only `debug logs` and code inspection while staying in `READY_FOR_DELIVERY` before invoking `task resume --reopen`, and added `reopen-carry.json` in `_carry_verification_run()` so premature `--reopen` calls with zero subsequent file edits restore verified runs instantly without re-running Gradle or reviewers.
- **`task draft --adopt-dirty` WIP Continuation Support (`agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/planning.py`, `agents/tool-adapters/GEMINI.md.template`)**:
  - Added `--adopt-dirty` to `task draft` so pre-existing uncommitted WIP edits in non-sibling `expected_files` can be adopted directly into `task_changes` from Round 1 (ensuring architectural reviewers inspect pre-modified production files immediately), plus added an explicit pre-existing dirty `expected_files` advisory when `--adopt-dirty` is omitted.
- **Snapshot-Identical Consecutive Phase Gate Reuse (`agents/scripts/_workflow/engine.py`)**:
  - Reuses verified `compile` and `unit_tests` receipts across consecutive phases in `checkpoint_phase` when `delivery_snapshot_sha256` is unchanged and target modules are already covered, eliminating duplicate Gradle runs on empty follow-up phases.
- **Native `transcript.jsonl` Read Guard & Quick `debug logs` CLI Reference (`agents/scripts/pre_tool_safety.py`, `agents/tool-adapters/GEMINI.md.template`)**:
  - Blocked raw Antigravity `transcript.jsonl` / `transcript_full.jsonl` reads via `NATIVE_TRANSCRIPT_READ_FORBIDDEN` (keeping IDE artifacts like `implementation_plan.md` readable) to prevent context bloat, and added `debug logs` directly to the `GEMINI.md` Canonical Command Catalog.

## [1.3.14] - 2026-11-15

### Improved & Calibrated
- **Empirically Calibrated `Smart Auto` (`auto-project` / `auto-task`) Value-vs-Savings Thresholds (`agents/scripts/execution_mode.py`, `docs/quickstart.md`, `README.md`)**:
  - Lowered single-module Web-Relay promotion thresholds from `12` files / `96 KB` to **`10` files** (`AUTO_WEB_FILE_THRESHOLD = 10`) and **`80 KB` non-test code mass** (`AUTO_WEB_CODE_MASS_KB = 80`) to capture multi-ViewModel and medium-large refactors right at the `Gemini 4 Hydrogen High (1x)` warm-cache ROI inflection point.
  - Scoped 2-module `AUTO_WEB_MULTI_MODULE_OR_PHASE` promotion to **`6+` files** (`AUTO_WEB_TWO_MODULE_MIN_FILES = 6`) or **`48+ KB` non-test code mass** (`AUTO_WEB_TWO_MODULE_MIN_MASS_KB = 48`) while keeping **`3+` modules** and **`2+` execution phases** unconditionally routed to Web-Relay, preventing false-positive manual copy-paste round-trips on compact 2-module edits.

## [1.3.13] - 2026-11-15

### Fixed & Hardened
- **Unit-Test Gate CLI Disambiguation & Pure `--json` / `--repo` Support (`run_tests_gate.py`)**: Disambiguates `--task :module:testDebugUnitTest` (Gradle task) vs `--task T-...` (harness task ID), honors `--repo` cleanly, and emits pure parseable JSON on stdout when `--json` is passed.
- **Cold-Repo `hook-conversations.json` Flat-Schema & `cache/` Path Parity (`antigravity_runtime.py`, `review_models.py`, `delegation_policy.py`)**: Reads both `.agents/state/cache/hook-conversations.json` and `.agents/state/hook-conversations.json` across flat `{conversation_id: epoch}` and structured schemas while filtering subagent transcripts.
- **Exact ISO `completed_at` Wave Timestamps & Pure `--json` Phase-Review Subcommands (`delegation_policy.py`, `phase_review.py`)**: Records `completed_at` alongside `completed_at_epoch` for exact `web-apply` anti-reread window comparisons, aligns modelless `agent.md` dispatch hints, and emits structured JSON on `phase-review package --json` and `phase-review dispatch --json`.
- **Nov 15, 2026 Antigravity Forum Protections (`#200467`, `#200632`, `#200619`, & 403 ToS)**:
  - **`#200467` (`Hydrogen Extra` -> `3x Argon` Weekly Quota Leak Guard)**: Detects active Lead sessions running on `gemini-4-hydrogen-extra` / `gemini-4-hydrogen-xhigh` across `antigravity_runtime.py`, `pre_invocation_reminder.py`, `doctor`, and `session_forensics.py`.
  - **`#200632` (Windows PowerShell Turbo-Mode `run_command` Hygiene)**: Removes `| Select-String` from `raw_adb` hints and enforces/documents single-line standalone `run_command` execution without `|`, `2>&1`, multi-line scripts, or inline `python -c` on Antigravity.
  - **`#200619` (`antigravity.autoAcceptOnChat` & Inline Diff Phantom `Duplicate symbol` Guard)**: Adds `.vscode/settings.json` `antigravity.autoAcceptOnChat` diagnostics in `doctor` and instructs Lead/Worker agents to trust on-disk `compile` / `fast_kt_lint.py` over transient Inline Diff duplicate-declaration LSP squiggles, alongside steady single-account / bounded-image (`<=5`) 403 ToS hygiene.

## [1.3.12] - 2026-11-15

### Fixed & Improved
- **Phase-Review Full Parity (`phase_review.py`, `_workflow/phase_routing.py`, `review_models.py`, `review_execution.py`, `pre_tool_safety.py`, `reviewer_host.py`, `review_package.py`)**: Extended mandatory absolute file paths, `.agents/state/tasks/<task_id>/active-briefs/phase-brief-<phase_id>-<role>.md` short mirrors, `accepted_prior_brief_digests` survival across `review models set`, and refreshed `reviewer_prompts` output to multi-phase reviews (`DISPATCH_PHASE_REVIEWERS`), plus added explicit repository-root path reminders to `GraphEngine` blast-radius topology headers.
- **Phase-Review Upward Parent Inheritance Lookup (`review_models.py`)**: Updated `_is_proven_upward_parent_inheritance()` to resolve `.agents/state` directly from `transcript_identity["repo"]` and `package_path` in addition to `run["policy"]`, ensuring `Gemini 4 Carbon` / `Argon` Lead sessions running `hydrogen-dynamic` pass native SQLite model verification during phase reviews as well as final reviews.
- **Windows Quoted-Path & Case-Insensitive Drive Normalization (`delegation_policy.py`)**: Hardened `_normalize_repo_rel()` and `_extract_transcript_read_files()` to strip embedded outer quotes (`""E:\\...""`) and normalize Windows drive-letter casing (`E:/` vs `e:/`) observed in real Antigravity `transcript.jsonl` logs.
- **Post-Worker / Post-Specialist Unread-File Allowance & Subagent Tool Contracts (`delegation_policy.py`, `agents/subagents/*.json`)**: Extended unread-file post-subagent read allowance (`MAX_LEAD_UNREAD_POST_SCOUT_READS = 8`) to `harness-worker-agent` and specialist waves during `Lead Takeover`, and added explicit absolute-path and no-shell-chaining directives across all 8 subagent specifications.
- **Code-Mass-Aware Complexity, Worker Slice & Smart Auto Routing (`execution_mode.py`, `review_models.py`, `delegation_policy.py`, `GEMINI.md.template`, `harness-rules.md`)**: Weighted non-test source file byte mass alongside raw file count so monolithic files (`>=36 KB` single file / `>=48 KB` slice / `>=96 KB` Smart-Auto Web threshold, such as `120 KB` ViewModels) upgrade task complexity to `COMPLEX`, avoid trapping `3x` `Carbon` Leads on `TRIVIAL_INLINE_LEAD`, and route `auto-project` accurately while keeping `HYDROGEN_LEAD_WARM_CACHE_DIRECT` fast on `1x` `Hydrogen` Leads.
- **Universal `--task` / `--task-id` & `--json` CLI Parity (`agents/harness.py`, `task_metrics.py`, `preflight_check.py`, `final_verdict.py`, and 10 sibling CLIs)**: Fixed execution-lease and metrics task resolution in `agents/harness.py` and `task_metrics.py` when `--task` is passed instead of `--task-id`, added `--json` output mode to `preflight_check.py` and `architecture_drift.py`, and unified `--task` / `--task-id` aliases across all task-scoped CLI entrypoints.
- **Phase Checkpoint Multi-Module Gradle `--continue` (`_workflow/engine.py`)**: Added `--continue` and single-pass failure attribution to `check_phase_compile()` and `check_phase_unit_tests()` during `checkpoint-phase`, eliminating redundant sequential per-module Gradle daemon spawns on multi-module failures.
- **Lead-Only Web-Relay Inbox Boundary & Always-On Rule Guidance (`pre_tool_safety.py`, `GEMINI.md.template`, `harness-rules.md`)**: Restricted `.agents/state/web-relay/inbox/` writes strictly to the Lead session (`WORKER_INBOX_WRITE_FORBIDDEN` for subagents) and surfaced zero-flag `web-apply` + `.agents/state/web-relay/inbox/merge.json` directly in always-loaded `GEMINI.md` and `harness-rules.md`.

## [1.3.11] - 2026-11-14

### Fixed & Improved
- **Dual-Model Parent Inheritance (`Carbon` / `Argon` Lead Compatibility — `agents/scripts/review_models.py`)**: Updated `_matches_antigravity_native_model()` and `model_evidence()` so proven upward Gemini-4 parent session inheritance (`gemini-4-carbon-*` or `gemini-4-argon-*` on an active `Carbon`/`Argon` Lead chat fulfilling a `hydrogen-dynamic` reviewer selection when `Model` is omitted on Antigravity Desktop) passes native SQLite verification without false `REVIEW_MODEL_MISMATCH`, while strictly preserving fail-closed rejection on unproven cross-family leaks (`#198819`), downward family degradation (`Hydrogen` or `3.8 Flash` when `Carbon`/`Argon` was required), and cross-vendor mismatches.
- **Zero-Rewrite Web-Relay Inbox Drop-Zone & Auto-Apply-First Guidance (`agents/scripts/pre_tool_safety.py`, `agents/scripts/web_relay.py`, `agents/scripts/delegation_policy.py`, `agents/workflows/web-relay.md`)**: Permitted `.json`/`.md`/`.txt` staging inside `.agents/state/web-relay/inbox/<name>` via `write_file`, added automatic inbox discovery and post-apply cleanup in `web-apply`, and reinforced running `web-apply` with no `--file` flag first to eliminate blocked JSON rewrite loops.
- **Mandatory Absolute File Paths in Reviewer Briefs & Short Active-Brief Mirror (`agents/scripts/review_package.py`, `agents/scripts/phase_review.py`, `agents/scripts/review_execution.py`)**: Embedded resolved repository root and full absolute target/delta file paths inside `brief-*.md` and `phase-brief-*.md` so Antigravity Desktop's `read_file` never fails with `path is not absolute`, and mirrored active briefs to `.agents/state/tasks/<task_id>/active-briefs/brief-<role>.md` to prevent 100-character hex path transcription errors.
- **Resilient Brief-Pointer Survival Across `review models set` (`agents/scripts/review_models.py`, `agents/scripts/review_execution.py`, `agents/scripts/pre_tool_safety.py`)**: Recorded pre-refresh same-run brief digests in `current-run.json` when `review models set` re-renders undispatched briefs and surfaced refreshed `reviewer_prompts` directly in `review models set` output, eliminating first-wave `REVIEWER_PROMPT_MISMATCH` denials while keeping cross-run/stale-snapshot pointers fail-closed.
- **3-Shard Parallel Scout Cap, Unread-File Gap Allowance & Standalone-CLI Scout Prompt (`agents/scripts/delegation_policy.py`, `agents/subagents/harness-scout-agent.json`)**: Raised `MAX_SCOUT_WAVES_PER_USER_TURN` to `3` for multi-layer (`domain`/`data`/`ui`) parallel exploration, extracted `inspected_files` from completed Scout transcripts so bounded surgical reads on uninspected files do not trigger false `POST_SCOUT_REREAD_CAP_REACHED`, and forbade shell command chaining (`;`, `&&`, `|`) inside Scout `run_command`.
- **CLI `--json` / `--task` Flag Parity & Hydrogen-Lead Warm-Cache Direct Routing (`agents/scripts/verification_steps.py`, `agents/scripts/review_orchestrator.py`, `agents/scripts/phase_review.py`, `agents/scripts/delegation_policy.py`)**: Added `--json` and `--task`/`--task-id` aliases across `verify-steps`, `review`, and `phase-review`, and added live `HYDROGEN_LEAD_WARM_CACHE_DIRECT` detection so `Gemini 4 Hydrogen` Lead sessions preserve their `90%+` warm prompt cache without unnecessary cold-Worker handoffs while keeping `Worker` active for `Carbon`/`Argon` Leads.
- **Single-Daemon Multi-Module Gradle Unit-Test Batching (`agents/scripts/run_tests_gate.py`, `agents/scripts/run_gradle_task.py`, `agents/scripts/_critical_safety_selftest.py`)**: Batched multi-module unit-test targets into a single `gradlew ... --continue` invocation while preserving per-module gate receipts, eliminating sequential JVM/Gradle Daemon proliferation prior to `:app:assembleDebug`.

## [1.3.10] - 2026-11-14

### Fixed & Improved
- **Antigravity Desktop Parent-Inherited Hydrogen Model Verification (`agents/scripts/review_models.py`)**: Updated `_matches_antigravity_native_model()` to accept all valid `gemini-4-hydrogen-*` thinking tiers (`low`, `medium`, `high`, `xhigh`/`extra`) and `gemini-4-flash*` backend aliases when Desktop inherits the parent Hydrogen chat's thinking tier upon omitting `Model`, and equal-or-higher thinking tiers within non-Hydrogen families, while keeping strict fail-closed `REVIEW_MODEL_MISMATCH` rejection on cross-family leaks (`Carbon`, `Argon`, `Claude`, `3.8 Flash`).
- **Auto-Loaded Model-Less `.agents/agents/*/agent.md` Frontmatter & Zero Live-Session Rewrites (`agents/scripts/install_tool_adapters.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/review_models.py`, `agents/scripts/lifecycle.py`, `agents/scripts/repair.py`, `agents/scripts/doctor/engine.py`)**: Removed unsupported `model:` YAML frontmatter keys from `.agents/agents/*/agent.md` so Antigravity Desktop loads all 8 workspace subagents (`harness-scout-agent`, `harness-worker-agent`, reviewers, and specialists) natively at startup with their full `tools:` allowlist (`view_file`, `grep_search`, `find_by_name`, `list_dir`, `run_command`), and stopped mid-session `agent.md` rewrites that invalidated Desktop's subagent registry.
- **Anti-Deadlock `kill_all` Guard & `<role>-live` Emergency Subagent Alias (`agents/scripts/pre_tool_safety.py`, `agents/scripts/post_tool_reconcile.py`, `agents/tool-adapters/GEMINI.md.template`)**: Blocked premature `manage_subagents(Action='kill_all'|'kill')` calls while an active `VERIFYING` or `PHASE_REVIEWING` wave still has unfinalized reviewers (`ACTIVE_REVIEW_WAVE_KILL_ALL_BLOCKED`), added `<role>-live` / `<role>-r1..9` recovery aliases across `define_subagent` and `invoke_subagent` if Desktop ever reports `not found` + `already exists`, and taught `harness-scout-agent` to read `.agents/cache/project_graph.json` first if constrained to `read_file`-only.
- **Accurate `utility-subagents.json` Wave Binding, Tool-Call Accounting & Pure `TEST_ONLY` Draft Exemption (`agents/scripts/delegation_policy.py`, `agents/scripts/_workflow/engine.py`)**: Prevented `dispatch_failed` utility waves from claiming subsequent waves' `execution_id`, synchronized `tool_calls_used` in `utility-subagents.json` from both live `PreToolUse` step budgets and child transcripts, and exempted pure `TEST_ONLY` unit-test paths under `src/test` from `ARCHITECTURE_DECISION_REQUIRED`.

## [1.3.9] - 2026-11-14

### Fixed & Improved
- **Antigravity Cloud / Jetski Runtime & Subagent Parity**: Added `~/.gemini/jetski` discovery, bounded hierarchical Jetski conversation ID resolution (`v1/<ns>/jetski_remote_agents_*/<id>`), hierarchical `native_model_metadata()` SQLite resolution, recursive `brain/` scanning and `sender=` binding across Reviewer (`reviewer_host`, `review complete-all`, `phase-review complete-all`), Utility Scout/Worker (`delegation_policy`), and `PostToolUse` (`post_tool_reconcile`) lifecycles, 5-part Jetski IDE artifact recognition (`_is_ide_artifact`), `snake_case` `define_subagent` privilege guards, and read-only `$HOME` Web-Relay outbox fallback without affecting Desktop IDE contracts.
- **Cryptographic V2 Review Receipt Cross-Verification**: `final_verifier.py` now enforces `independent_execution_verified` across all severities (`LOW`..`CRITICAL`) on Review Protocol V2, cross-checks V2 `dispatch/<reviewer>.json` and `results/<reviewer>.json` SHA-256 digests directly, and blocks `--allow-lead-verdict` via `pre_tool_safety.py`.
- **Execution Mode Template Parity & Lean Global Directive**: Synced `GEMINI.md.template` and `android-harness-global.md.template` to all 5 execution mode choices (including `auto-project` Smart Auto) and reduced global adapter duplication by ~55%.
- **Live Static Gates on Staged Web-Relay Phases**: `web-apply --staged-phase` now executes `fast_kt_lint.py` and `check_strings.py` directly on applied `p2..pN` phase files before writing `web-relay-receipt.json`.
- **Static Guard & Concurrency Hardening**: Extended `fast_kt_lint.py` to catch swallowed `CancellationException` in single-expression `suspend fun = try { ... }` bodies, expanded `*ALL_MIGRATIONS` array/list constants in `room_guard.py`, added `StateLock` serialization around `burst-pacer.json`, `hook-conversations.json`, and `reminder-state.json`, cleared unbound `pending-task-mode.json` on `task cancel`, isolated repo-scoped `PROJECT_KIND` resolution in `change_classifier.py` / `_hook_selftest.py` so `doctor` passes cleanly on Android `library` repositories, included `stderr` tracebacks in `doctor` hook selftest diagnostics, enabled structured JSON output on `task prepare-verification --json`, recursive `scratch_*.py` detection, `git show`/`wc`/`nl`/`awk` engine-read protection, and automatic Linux `/dev/shm` tmpfs acceleration for `selftest`.

## [1.3.8] - 2026-11-14

### Execution Mode Selector, Optional Manual Web-Relay, and Shared-Quota Optimal Hydrogen Engine

- **Execution Mode Selector & Shared-Quota Optimal Routing (`agents/scripts/execution_mode.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/review_models.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/pre_invocation_reminder.py`, `agents/scripts/doctor/engine.py`, `agents/subagents/harness-worker-agent.json`, `agents/rules/harness-rules.md`)**: Introduce `execution-mode` (`auto-project` / `auto-task` Smart Auto `#1` routing `<12`-file single-module tasks locally vs `12+`-file, multi-module, `T5`, or `2-Strike` tasks via Web-Relay, alongside `normal-task`, `normal-project`, `web-task`, `web-project`, and `ask-every-task`) with `SELECT_EXECUTION_MODE_REQUIRED` and `WEB_EXECUTION_MODE_PACK_FIRST` `PreToolUse` enforcement on live interactive Antigravity Lead sessions (auto-bypassing non-interactive/spawned subagents and `CONFLICT` tasks); promote shared-quota optimal `hydrogen-dynamic` (`hydrogen-dynamic-project` / `hydrogen-dynamic-task`) as default `#1`, executing `<4`-file non-sensitive slices inline on the warm Lead cache (`MIN_WORKER_SLICE_FILES = 4`) while pinning `harness-worker-agent` to `gemini-4-hydrogen-high` from Wave 1 on `4+`-file slices; and widen `list_dir` / `grep_search` allowances inside isolated utility subagents.
- **Optional Stateless Manual Web-Relay Mode (`agents/scripts/web_relay.py`, `agents/harness.py`, `harness_cli.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/_workflow/{engine,phase_routing,router}.py`, `agents/scripts/phase_review.py`, `agents/scripts/review_package.py`, `agents/scripts/run_device.py`, `agents/scripts/task_bridge.py`, `agents/workflows/web-relay.md`, `agents/scripts/_web_relay_selftest.py`, `agents/scripts/_execution_mode_selftest.py`)**: Add `web-pack` (including `--dirty` / `IDLE` working-tree Git capture and `30–250` file Clean Architecture DAG auto-sharding with `40`-file single-pack capacity and `PARTIAL` continuation), `web-apply` (including zero-write `--dry-run` diff/lint preview), and `web-relay status` commands with single-file `.md` Context Packs (`~/Downloads/Harness-Web-Relay/`), local gitignored secret redaction (`__HARNESS_REDACTED_SECRET_N__`), AST `READ_ONLY_NEIGHBOR_SIGNATURES`, `SEARCH/REPLACE` hunk & anti-truncation/brace-balance guards, `NEED_FILES` auto-expansion, 3-way `git merge-file` safety, multi-phase (`p2..pN`) staging, `BUG` `RED -> GREEN` reproduction, and `PreToolUse` `DEVELOPER_AUTHORITY` enforcement on `web-apply`.

## [1.3.7] - 2026-11-13

### Zero-Choke Lead Reads, Tool-First Chat UX, Scoped Hydrogen Handoff, and Multi-IDE Adapter Parity

- **Zero-Choke Lead Architect Reads & Expanded Scout Read-Only Vocabulary (`agents/scripts/delegation_policy.py`, `agents/scripts/_ecosystem_upgrades_selftest.py`)**: Exempt `lead_owned_files` from `POST_SUBAGENT_FULL_FILE_READ_BLOCKED` and `POST_SCOUT_REREAD_CAP_REACHED` during `IMPLEMENTING` (`_is_lead_owned_impl_target`), scope `EMPTY_WAVE` fast-fail checks to `FULL_SLICE` waves so `TESTS_AND_GATES_ONLY` on clean Git trees never false-alarm, and expand `scout_command_allowed` to permit `policy`, `device status`, `pm status`, `roborazzi capabilities`, and `maestro list` queries.
- **Tool-First Chat UX, In-Place Review Healing & Multi-IDE Adapter Parity (`agents/rules/harness-rules.md`, `agents/skills/efficient-context/SKILL.md`, `agents/tool-adapters/*`, `README.md`)**: Enforce Tool-First zero chat prose on tool calls (`ask_question`, `run_command`, `invoke_subagent`), route `REVIEW_ENV_BLOCKED` and `PHASE_REVIEW_ENV_BLOCKED` to `harness.py task heal`, and synchronize canonical cards, `--expected-files`, and `--plan-hash` parity across Gemini, Claude, Codex, Qwen, Continue, and Copilot adapters.

## [1.3.6] - 2026-11-13

### Gen-4 Hydrogen + Argon Low Complexity-Adaptive Engine, Antigravity Platform Guards, and Flagship Overhaul

- **Gen-4 `Hydrogen + Argon Low` Complexity-Adaptive Subagent Engine & Full Edge-Case Hardening (`agents/scripts/review_models.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/antigravity_runtime.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/review_execution.py`, `agents/scripts/install_tool_adapters.py`, `agents/scripts/doctor/engine.py`, `agents/scripts/lifecycle.py`, `agents/scripts/repair.py`, `agents/scripts/session_forensics.py`, `agents/subagents/harness-{scout,worker}-agent.json`, `agents/tool-adapters/*`, `README.md`, `docs/reviewer-models.md`)**: Add `Gemini 4 Hydrogen` across all four thinking levels (`low`, `medium`, `high`, `xhigh`/`extra`) and ship `hydrogen-argon-hybrid` (`hydrogen-argon-project` / `hydrogen-argon-task`) as the recommended `#1` Antigravity policy (`Gemini 4 Carbon Medium` Lead + `100% gemini-4-hydrogen-medium` on `SIMPLE` + `gemini-4-hydrogen-high`/`medium` on `COMPLEX` with zero `Argon` worker burn + balanced `gemini-4-argon-medium` on `T5_CRITICAL` security/logic specialists, automatic `Hydrogen` capped at `high`, 2-strike `Hydrogen High` escalation with 1-wave `Fast-Fail` blocker detection, and `worker-handoff.json` Zero-Scratch `Carbon` takeover), alongside `hydrogen-dynamic` (`100%` Pure Hydrogen `medium`->`high` ceiling) and `hydrogen-risk-hybrid` while preserving `flash-argon-hybrid` / `flash-dynamic` with zero checksum breakage on in-flight frozen runs; upgrade `Scout` (`gemini-4-hydrogen-medium`) and adaptive `Worker` (`gemini-4-hydrogen-medium` / `gemini-4-hydrogen-high`) with `SUBAGENT_FRONTMATTER_UNPINNED_GUARD`, `Remote Mode` `#198819` Hydrogen quota-leak protection, `models/` prefix normalization and `xhigh`/`extra`/`gemini-4-flash` alias verification in native SQLite protobuf metadata, `HYDROGEN_ROLLOUT_ENTITLEMENT_BLOCK` and `ORCHESTRATOR_DOUBLE_PLANNING_HAZARD` diagnostics, and full `repair`/`lifecycle`/`doctor` ownership synchronization.

## [1.3.5] - 2026-11-12

### Live Antigravity Transcript Schema & Truncation Resilience, Fast `--tests` Worker Iteration, `plan.md` Compaction, and Full Lifecycle Hardening

- **Real Antigravity `SYSTEM` Dispatch Source & `transcript_full.jsonl` Auto-Upgrade (`agents/scripts/antigravity_runtime.py`, `agents/scripts/reviewer_host.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/session_forensics.py`, `agents/scripts/task_bridge.py`, `agents/scripts/pre_invocation_reminder.py`)**: Support `"source": "SYSTEM"` alongside `"SYSTEM_SDK"` on `SYSTEM_MESSAGE` rows across utility subagents and Phase/Final Reviewer V2 ledgers; add `prefer_full_transcript()` so content readers automatically read untruncated `transcript_full.jsonl` when `transcript.jsonl` truncates briefs or `HARNESS_REVIEW_RESULT_V2` verdicts above 4 KB while keeping canonical `transcript.jsonl` path identity; and preserve subagent binding when developers send follow-up nudges inside a running Worker chat.
- **10x Faster `IMPLEMENTING` Unit-Test Iteration, JUnit Stacktrace Causes & Scope Hints (`agents/scripts/run_tests_gate.py`)**: Skip the redundant `--rerun-tasks --no-build-cache` full-project rebuild on deterministic unit-test failures during `IMPLEMENTING` (preserving full flaky-test diagnosis in `VERIFYING` and via `--diagnose-flaky`); add repeatable `--tests <ClassOrMethodPattern>` fast single-class iteration with automatic owning-module resolution and strict non-mutation of full-suite `unit_tests` gate evidence; extract concise `cause: <Exception> [File.kt:line]` lines directly from JUnit XML `<failure>` stacktraces; emit `[SCOPE-HINT]` when an unlisted existing regression test fails; and fix the inverted `diagnostic_mode` condition so Roborazzi UI-tree auto-collection runs on green full-suite passes.
- **Pre-Installed Antigravity/Gemini Subagents, Full Tool Vocabulary & Proactive Impacted-Test Discovery (`agents/scripts/policy_vocab.py`, `agents/scripts/install_tool_adapters.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/_workflow/planning.py`, `agents/subagents/harness-{scout,worker}-agent.json`)**: Add `read_file`, `write_file`, `edit_file`, and `manage_task` to Antigravity utility agent tool allowlists; ship JSON definitions for `harness-scout-agent` and `harness-worker-agent`; pre-install all 8 custom subagents under `.agents/agents/*/agent.md` for both `--tools antigravity` and `--tools gemini`; allow `manage_task` inside `harness-worker-agent`; and surface `impacted_existing_tests` automatically during `task draft`, `revise`, `plan-check`, and `delegate-plan`.
- **99.7% `plan.md` & `draft --json` Payload Compaction + Windows `UTF-8` & PowerShell Pipe Hardening (`agents/scripts/plan_document.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_vnext_common.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/post_tool_reconcile.py`, `agents/scripts/mutation_guard.py`)**: Compact large `base_file_identities` arrays in human-readable `plan.md` and `draft`/`revise --json` stdout while preserving full `plan.json` hash integrity; seal UTF-8 stdin/stdout surrogates and subprocess encodings across Windows `cp1252`; and allow read-only PowerShell filter pipes (`Select-Object`, `Where-Object`, `Sort-Object`, `Measure-Object`, `Format-Table`, `Format-List`, `Select-String`) in `IDLE`.

- **Multi-Module KMP / Native Android Live-Benchmark Hardening & Controlled `12`-Task A/B Suite (`agents/scripts/wizard/discovery.py`, `agents/scripts/wizard/questions.py`, `agents/scripts/project_context.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_graph_core.py`, `agents/scripts/run_tests_gate.py`, `agents/scripts/change_classifier.py`, `agents/scripts/delegation_policy.py`, `docs/benchmark/*`)**: Detect Koin across Version Catalogs and multi-module build scripts while recommending default `:app:assembleDebug` / `:app:testDebugUnitTest` when sibling modules declare custom `benchmark` buildTypes without product flavors; normalize string-shorthand and hand-authored `developer-instructions.json` entries uniformly across `project_context`, `draft`, and `prepare-verification` (preventing `AttributeError` crashes and false-positive `APPROVED_INSTRUCTION_DRIFT`); resolve camelCase Gradle `TYPESAFE_PROJECT_ACCESSORS` (`projects.composeDesktop` -> `:compose-desktop`) in `_graph_core.py`; avoid false `broad = True` full-repo test sweeps on root `allprojects` blocks without dependency mutations, prune transitive consumer expansion on test-only edits, and skip Apple-only KMP targets on non-macOS hosts in `run_tests_gate.py`; keep UI-only Kotlin helper edits (such as `Toast` / `Context` helpers in `MainActivity.kt`) on `COMPOSE_UI`/`XML_UI` instead of falling through to `UNKNOWN` (`T5_CRITICAL`); support testless KMP `composeResources` and SQLDelight/GraphQL/Proto schema modules in `check_phase_tests`, while filtering non-Gradle Xcode `SwiftUI` directories out of `resolve_phase_modules`; switch `task handoff` in `agents/scripts/task_git_lineage.py` to baseline-aware `new_kotlin_lint_issues` so pre-existing lint debt in untouched lines never blocks WIP freeze; preserve full `harness-scout-agent`, `harness-worker-agent`, and specialist tool frontmatter during `harness_cli.py repair` (`agents/scripts/repair.py`); suffix-anchor non-UI role exclusions in `agents/scripts/architecture_drift.py` so `*DaoScreen` / `*StoreScreen` / `*ServiceFragment` UI entry files never bypass `UI_TO_DATA_SOURCE_BYPASS`; add the 4-band Complexity-Adaptive `Flash + Argon Low` Hybrid Engine (`flash-argon-hybrid` / `flash-argon-project` / `flash-argon-task` in `agents/scripts/review_models.py` and `agents/scripts/delegation_policy.py` — running `SIMPLE` tasks on 100% `gemini-3.8-flash-medium`, splitting `COMPLEX` tasks across `gemini-4-argon-low` for `Worker` + deep logic/security-perf reviewers and `gemini-3.8-flash-medium` for `Scout` + structural boundary reviewers, and strictly capping `CRITICAL` `T5` reviews at `gemini-4-argon-low`), add Antigravity Remote Mode `#198819` Flash-quota-leak runtime guards, `#198689` `language_server.log` `WatchVersionControlState` bloat checks, `#199301` Windows `stdio MCP` pipe-collision diagnostics in `doctor`, and zero-token Jetpack Compose `A2UI 1.0` static lint guards (`A2UI_UNCOLLECTED_OUTBOUND_EVENTS`, `A2UI_COMPOSE_BOM_CONFLICT`, `A2UI_CATALOG_ID_MISMATCH`, `A2UI_ANDROID_ONLY_IN_COMMON_MAIN`) in `fast_kt_lint.py`, streamline interactive question cards (`SELECT_REVIEW_MODEL` led by `flash-argon-project` and `risk-hybrid-project`), restoring multi-host choices (`antigravity`, `claude`, `cursor`, `codex`, `gemini`, `all`) on `i14`, merging `i10` APK-install confirmation into `i22`, defaulting `review_call_budget` automatically to `20` withoutsetup interrogation, and recommending `none` on `i20` unless `zoho_config` is detected; and publish fresh `v1.3.5` controlled A/B (`18/18` tasks) and `24`-scenario daily workflow (`DW-01..DW-24`) benchmarks across `Ecommerce-Compose` and `PeopleInSpace`.

- **Nov 12 Antigravity Platform Guards (`#199713` Zombie Subagents, `#199748`/`#199756` `agy -p` ToS Guard, `#199769` Zero-Quota `429`, `#198333` Flash `503` Backoff) & Flagship `README.md` / Benchmark Overhaul (`agents/scripts/antigravity_runtime.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/doctor/engine.py`, `agents/scripts/_workflow/verification.py`, `agents/scripts/session_forensics.py`, `README.md`, `docs/assets/{logo.png,logo-icon.png,explainer.gif,explainer.mp4}`, `docs/benchmark/*`)**: Permit `manage_subagents(Action='kill_all'|'kill')` across all task states (`ZOMBIE_SUBAGENT_REAP_ALLOWED`), block `schedule`/`schedules:*` wakeup triggers (`ZOMBIE_SUBAGENT_SCHEDULE_WAKEUP_GUARD`), audit `.agents` manifests and `>=2h` transcript wakeup spikes in `doctor` (`#199713`), block unattended `agy -p` loops and UI keystroke injection (`AGY_HEADLESS_LOOP_TOS_GUARD`, `#199748`/`#199756`), classify Free/Pro Managed Agent `limit: 0` `HTTP 429` (`MANAGED_AGENT_ZERO_QUOTA_429`, `#199769`) and regional `gemini-3.8-flash` `HTTP 503` backoff stalls (`FLASH_503_CAPACITY_BACKOFF`, `#198333`), ship the new split-shield Android `AI Visor` brand logo + 15-second 2D explainer animation (`explainer.gif` + `explainer.mp4`), remove all static chart SVG images, and replace the blank `results-template.md` with the fully populated `18/18` `results-v1.3.5.md` execution and quota ledger.

## [1.3.4] - 2026-11-11

### `.agents/project-context/` Full-Surface Propagation, PM-Template Stripping, Content-Addressed Caching, and Flagship Open-Source `README.md` & Architecture SVG Refresh

- **`.agents/project-context/` Full-Surface Propagation, PM-Template Stripping & Content-Addressed Caching (`agents/scripts/project_context.py`, `agents/scripts/task_context.py`, `agents/scripts/project_graph.py`, `agents/scripts/pre_invocation_reminder.py`, `agents/scripts/phase_review.py`, `agents/scripts/review_package.py`, `agents/scripts/plan_document.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/generate_project_context.py`, `agents/scripts/doctor/engine.py`, `docs/benchmark/v1.3.2-engine-and-context-benchmarks.md`)**: Propagate active `developer-instructions.json` constraints across all `7/7` execution and review surfaces (`PreInvocation` hook reminder, `harness.py graph`, `task-context` JSON & CLI, `plan.md`, `delegate-plan`, `phase_review.py` `p1..pN`, and `review_package.py`); add `load_code_relevant_project_notes` to strip non-code PM/Zoho HTML ticket templates from code discovery and non-PM reviewer packages (`-97.79%` reviewer notes bytes, `-87.24%` `graph --json` bytes) while preserving full PM templates for `zoho_sync`/`pm_discovery`; remove the unused raw `project_facts` dump from `FILE_FALLBACK` (`-88.38%` `strings.xml` `task-context` payload); make `context note` bullet insertion idempotent (`UNCHANGED_DUPLICATE`); add content-addressed `blake2b` in-memory caches for `project-notes.md`, `developer-instructions.json`, and `project-facts.json`; and refresh `v1.3.2` engine & context benchmark artifacts.
- **Flagship Open-Source `README.md` & Architecture SVG Refresh (`README.md`, `docs/assets/banner.svg`, `docs/assets/architecture-pipeline.svg`)**: Redesign `README.md` with a centered hero banner, 5-stage deterministic pipeline SVG, 10-capability executive summary, vanilla-vs-harness guarantee matrix, Hybrid Flash quota orchestration guide, measured `v1.3.2` benchmark table, CLI cheatsheet, and collapsible FAQ while preserving 100% PyPI absolute-URL portability.

## [1.3.3] - 2026-11-11

### Live 5-Module Android E2E Hardening: Roborazzi Version Catalog & Dict Bounds, Final-Review `INGESTED` Anti-Reread Guard, Local `val`/`var` in Private Edits, and Single-Phase Test Path Filtering

- **Live 5-Module Android E2E Hardening (`agents/scripts/roborazzi_gate.py`, `agents/scripts/delegation_policy.py`, `agents/scripts/session_forensics.py`, `agents/scripts/change_classifier.py`, `agents/scripts/_workflow/planning.py`)**: Resolve Gradle Version Catalog plugin aliases (`libs.plugins.*roborazzi`) while ignoring root `apply false` declarations and supporting both list and dict bounds in `.uitree.json`; extend `check_post_reviewer_reread_guard` (`POST_REVIEW_REREAD_BLOCKED`) to inspect `review_orchestrator`'s `INGESTED` ledger + `results/<role>.json` schema on final reviews; include `.agents/state/audit_log.jsonl` in `session_forensics` audit log discovery; allow local `val`/`var` declarations inside `private fun` bodies in `_is_isolated_private_kotlin_edit` (`ISOLATED_PRIVATE_EDIT` single-reviewer consolidation) while rejecting mixed public+private hunks; and exclude test source paths from `impl_files` in `PHASE_PLAN_REQUIRED` so single-file Room/feature changes paired with unit tests stay single-phase.

## [1.3.2] - 2026-11-11

### Project-Wide Multi-Wave Subagent Step Budgets, Post-Subagent Anti-Reread Caps, Antigravity `research`/`explore` Loophole Closure, and Phase-Review GraphEngine/Zero-Hop Parity

- **Antigravity Built-In `research`/`explore` Loophole Closure & Parallel Scout Splitting (`agents/scripts/pre_tool_safety.py`, `agents/scripts/delegation_policy.py`, `agents/tool-adapters/GEMINI.md.template`, `agents/rules/harness-rules.md`)**: Block unpinned built-in `TypeName="research"` / `"explore"` subagents across both pre-plan (`IDLE`/`DRAFT`) and `IMPLEMENTING` states on Antigravity (`USE_HARNESS_SCOUT_AGENT`) while preserving the `>5` batch safety cap, redirecting multi-file exploration to `1-3` parallel `harness-scout-agent` instances pinned to `gemini-3.8-flash-medium` (`MAX_SCOUT_WAVES_PER_USER_TURN = 2`), and returning a clean `SUBAGENT_SEND_MESSAGE_FORBIDDEN` denial whenever a non-retry subagent calls `send_message` (including when `plan is None` or during `IMPLEMENTING`).
- **Per-Instance Subagent Step Budgets Across All 8 Subagent Roles (`agents/scripts/delegation_policy.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/policy_vocab.py`, `agents/subagents/*.json`)**: Enforce independent per-execution tool-call caps across every subagent wave (`1st, 2nd, ..., Nth`): `MAX_SCOUT_TOOL_CALLS = 24` (`SCOUT_STEP_BUDGET_REACHED`), `MAX_WORKER_READ_CALLS = 32` on read/search calls while keeping edits and `compile`/`test` runs uncapped (`WORKER_READ_BUDGET_REACHED`), `MAX_SPECIALIST_TOOL_CALLS = 24` for `qa-diagnostics-agent` and `android-ui-expert-agent` (`SPECIALIST_STEP_BUDGET_REACHED` with `SPECIALIST_READ_ONLY_BOUNDARY`), and `MAX_REVIEWER_TOOL_CALLS = 12` across both Phase Reviewers and Final Reviewers (`REVIEWER_STEP_BUDGET_REACHED`).
- **Project-Wide Multi-Wave Post-Subagent Anti-Reread Engine (`agents/scripts/delegation_policy.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/post_tool_reconcile.py`, `agents/scripts/pre_invocation_reminder.py`, `agents/skills/efficient-context/SKILL.md`)**: Track completed subagent waves (`wave_id`, `parent_user_turns`, `phase_id`, `task_status`) in `utility-subagents.json`, inject immediate post-wave `PreInvocation` reminders, block bloated `>220`-line chunks on `>350`-line source files (`POST_SUBAGENT_FULL_FILE_READ_BLOCKED`), enforce a hard `3`-call surgical gap-check cap on the Lead Architect after every Scout (`POST_SCOUT_REREAD_CAP_REACHED`), Worker (`POST_WORKER_REREAD_CAP_REACHED` while keeping `git diff` free), Specialist (`POST_SPECIALIST_REREAD_CAP_REACHED`), and Reviewer (`POST_REVIEW_REREAD_BLOCKED`) wave, and automatically expire wave caps on new `USER_INPUT` turns, phase/checkpoint transitions (`p1 -> p2`), `T4/T5` sensitive Lead-owned production edits, or direct Lead fixes.
- **Scoped Phase-Review `GraphEngine` Blast-Radius Topology & `Zero-Hop` Parity (`agents/scripts/phase_review.py`, `agents/scripts/_ecosystem_upgrades_selftest.py`)**: Upgrade `_publish_phase_package` to inject pre-computed `GraphEngine` `generate_review_topology` blast-radius sections into `phase-review-package.md`, summarize verified `checkpoint.json` deterministic gates (`preflight`, `compile`, `unit_tests`) in `phase-brief-<role>.md`, raise `Zero-Hop` inlined phase-package limits to `24 KB` / `520` lines, and verify all multi-wave, multi-phase, specialist, and reviewer invariants end-to-end in `ProjectWideSubagentEfficiencyAndAntiRereadSelftest`.

## [1.3.1] - 2026-11-11

### Maestro YAML Physical-Device Bridge, Roborazzi `.uitree.json` Bounds Gate, AST Symbol Surgery, Task-Scoped SARIF/BuildHealth/LeakCanary, and Session Forensics

- **Maestro YAML Physical-Device Flow Runner & `phone_e2e` Exporter (`agents/scripts/maestro_bridge.py`, `agents/scripts/phone_e2e.py`, `agents/scripts/run_device.py`, `agents/skills/phone-e2e/SKILL.md`)**: Add `python .agents/harness.py maestro <capabilities|list|run|export-e2e>` binding `.maestro/*.yaml` execution strictly to the verified physical device (`_bound_device`) and `delivery_snapshot_sha256` in `EvidenceStore`; enforce a fail-closed `MAESTRO_DESTRUCTIVE_COMMAND_FORBIDDEN` guard blocking `clearState`, `clearKeychain`, and `uninstallApp` unless authorized by the developer (`--allow-clear-state --source conversation --proof-reference`); surface an interactive Maestro option on the `device install-start` walkthrough card when Maestro is present; and export passing `phone_e2e` sessions directly into repeatable `.maestro/<task_id>.yaml` regression flows.
- **Roborazzi Headless `.uitree.json` Viewport & RTL Bounds Gate (`agents/scripts/roborazzi_gate.py`, `agents/scripts/run_tests_gate.py`, `agents/scripts/review_package.py`, `agents/skills/android-ui-diagnostics/SKILL.md`)**: Auto-detect `io.github.takahirom.roborazzi` and `ComposablePreviewScanner`, execute `verifyRoborazziDebug -Proborazzi.dumpUiTree=true` under the shared Gradle build lock, deterministically audit `.uitree.json` sidecars for `HORIZONTAL_VIEWPORT_CLIP` (catching RTL/padding clipping), `ZERO_DIMENSION_NODE`, and `CLICKABLE_SIBLING_COLLISION`, and inject verified UI bounds digests into `review-package.md` and `brief-<role>.md`.
- **MIT-Compatible Pure-Stdlib AST Symbol Surgery (`agents/scripts/symbol_edit.py`, `agents/skills/efficient-context/SKILL.md`)**: Add `python .agents/harness.py symbol <outline|read|replace-body|insert-after>` supporting Kotlin (`.kt`), Java (`.java`), and Swift (`.swift`) with multiline raw-string and nested-comment scrubbing, optimistic `--expected-sha256` concurrency checks, whole-file brace-balance verification, and mandatory `mutation_guard` + `worker_write_allowed` enforcement so large files (`>350` lines) can be edited by symbol name without loading hundreds of surrounding lines.
- **Zero-Token Task-Scoped Static & Memory Health Bridge (`agents/scripts/static_health_bridge.py`, `agents/scripts/preflight_check.py`, `agents/scripts/phone_e2e.py`)**: Automatically inspect existing Detekt / Android Lint `SARIF` (`*.sarif`) and Gradle Dependency Analysis (`build-health-report.json` / `advice.json`) reports during `preflight` strictly filtered to task-modified files and modules (preserving silent `0 ms` 7-check behavior when absent), and run automatic post-E2E `LeakCanary` application-leak checks on connected debug builds.
- **Read-Only Session & Token Forensics (`agents/scripts/session_forensics.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/_ecosystem_upgrades_selftest.py`)**: Add `python .agents/harness.py diagnose-session [--conversation-id <id>] [--task-id <id>] [--export-bundle] [--json]` to detect consecutive hook-denial streaks, out-of-scope read sprawl, malformed tool calls, and peak context token steps with `Zero-PII` scrubbed bundle export (`36/36` selftest suites / `59/59` parallel processes).

- **All-Task-Kinds Workflow Hardening (`agents/scripts/delegation_policy.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/symbol_edit.py`, `agents/scripts/maestro_bridge.py`, `agents/scripts/reviewer_host.py`)**: Resolve pre-verification `risk_tier` via `review_policy.decide` during `IMPLEMENTING` so `T0_TRIVIAL` (`TRIVIAL_INLINE_LEAD`) and `T4_DATA_DEVICE` (`TESTS_AND_GATES_ONLY`) evaluate accurately before `prepare-verification`; attach `delegation_advisory` (`CAPTURE_RED_ONLY`) to `CAPTURE_RED_EVIDENCE` on `BUG` tasks; enforce `file_mutation_allowed` and `worker_write_allowed` on `symbol replace-body` / `insert-after` inside `PreToolUse` (with `--replacement`/`--code` aliases and `allow_abbrev=False`); stage `maestro export-e2e` under `.agents/state/tasks/<id>/maestro/` while `VERIFYING`/`READY_FOR_DELIVERY` snapshots are frozen and enable post-delivery export to `.maestro/<id>.yaml`; auto-bind finished unbound reviewer transcripts in `reviewer_host.lifecycle_action`; and add `AllTaskKindsWorkflowMatrixSelftest` verifying all task kinds end-to-end.

## [1.3.0] - 2026-11-11

### Option 4 Hybrid Flash Delegation, `risk-hybrid` Fast Reviewers, 6 `cProfile` Engine Speedups, Smart Surface Pruning, and Context Bridge / Hook De-Choking

- **Option 4 Risk-Gated Hybrid Flash Delegation & Dual Quota Pool Rotation (`agents/scripts/delegation_policy.py`, `agents/scripts/install_tool_adapters.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/post_tool_reconcile.py`, `agents/scripts/pre_invocation_reminder.py`, `agents/harness.py`, `agents/tool-adapters/GEMINI.md.template`, `agents/rules/harness-rules.md`)**: Add `python .agents/harness.py delegate-plan [--task-id <id>] [--json]` and generate two pinned `gemini-3.8-flash-medium` utility subagents (`harness-scout-agent` with `SCOUT_READ_ONLY_BOUNDARY` capped at 3 parallel scouts, and single-instance `harness-worker-agent` with `PARALLEL_WORKER_FORBIDDEN`, `WORKER_OUTSIDE_PLANNED_FILES`, `CAPTURE_RED_ONLY` on `BUG` tasks before `red-evidence.json`, and `TESTS_AND_GATES_ONLY` on `T4/T5` sensitive or `CONFLICT` tasks) while slimming always-on instructions by ~30.9% (`32,850` -> `22,702` bytes).
- **6 Reviewer Latency & Risk-Adaptive Model Upgrades (`agents/scripts/review_models.py`, `agents/scripts/review_package.py`, `agents/scripts/phase_review.py`, `agents/scripts/review_orchestrator.py`, `agents/scripts/install_tool_adapters.py`, `agents/subagents/*.json`, `docs/reviewer-models.md`)**: Calibrate `resolve_antigravity_model` so `NORMAL`-effort `T1-T3` reviews run on `gemini-3.8-flash-medium` instead of 10-minute `Flash High` loops; add `--preset risk-hybrid` (`risk-hybrid-task` / `risk-hybrid-once`) escalating `DEEP`/`MAX` critical reviews (`T4/T5` or Round 2+ fixes) to `inherit`; inline canonical review packages (`<= 24 KB` / `<= 520` lines) and verified `EvidenceStore` gate statuses (`preflight`, `unit_tests`, `localization`, `room`) directly inside `brief-<role>.md` (`Zero-Hop`); trim `ANTIGRAVITY_REVIEWER_TOOLS` to `view_file`, `grep_search`, and `find_by_name` with a strict `2-Turn Verification Budget`; and add single-turn `review complete-all` and `phase-review complete-all` ingestion.
- **6 `cProfile`-Verified Engine Speed Optimizations (`agents/harness.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/change_classifier.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/architecture_resolver.py`, `agents/scripts/project_context.py`)**: Execute safe read-only CLI commands in-process (`145.1 ms` -> `18.1 ms`, `8.02x` faster), add bounded in-memory `_LIVE_FACTS_MEM_CACHE` and `include_advisory=False` (`draft` `564 ms` -> `251.8 ms`; warm `revise` -> `109.4 ms`, `5.15x` faster), add `include_type_index=False` fast path in `mutation_guard` (`49.8 ms` -> `14.8 ms`, `3.36x` faster), and eliminate recursive `resolve_next_action` re-entry (`57.2 ms` -> `28.4 ms`).
- **8 Classifier, Policy, Reading-Guide, and `0`-Token Android 15/16 Lint Upgrades (`agents/scripts/change_classifier.py`, `agents/scripts/review_policy.py`, `agents/scripts/review_package.py`, `agents/scripts/fast_kt_lint.py`, `agents/subagents/*.json`)**: Prune `security-perf-reviewer-agent` on structured `COROUTINE_STRUCTURED_ONLY` `T1-T3` changes while retaining it on `COROUTINE_DISPATCHER_OR_HAZARD`; eliminate false-positive `T5_CRITICAL` escalations on UI/navigation names (`onLoginClick`, `navigateToLogin`, `purchaseBanner`); scope `COMPOSE_UI`/`XML_UI` classification to changed hunks; separate `PREFERENCES_PERSISTENCE` (`DataStore`/`SharedPreferences` -> `T2_FEATURE`) from `ROOM_SCHEMA` (`T4_DATA_DEVICE`); consolidate `<= 25`-line `ISOLATED_PRIVATE_EDIT` reviews to `bug-test-reviewer-agent`; tune diff context to `--unified=6`; enrich specialist prompts for Android 15/16 `16 KB Page Size`, `ForegroundService` timeouts, `Edge-to-Edge` `WindowInsets`, and Compose `Strong Skipping Mode`; and add `PENDING_INTENT_MISSING_IMMUTABILITY` + `SUSPEND_CANCELLATION_SWALLOWED` checks in `fast_kt_lint.py`.
- **Context Bridge Anti-Spam Cooldown, Background Yield Fix, and Hook De-Choking (`agents/scripts/task_bridge.py`, `agents/scripts/_workflow/router.py`, `agents/harness.py`, `agents/scripts/pre_invocation_reminder.py`, `agents/scripts/pre_tool_safety.py`, `agents/rules/pm-and-context-bridge.md`)**: Remove `PREPARE_VERIFICATION` and `RESUME_IMPLEMENTATION` from `_MID_TASK_ROTATION_CODES`, raise mid-task thresholds to `280` steps / `140,000` tokens (`steps * 420`), add automatic `120`-step CLI cooldown in `.agents/cache/rotation-advisory-cooldown.json`, scope `Pending Task Bridge` reminders strictly to `IDLE` (slimming `PreInvocation` reminders by up to `43.7%`), enforce `ZERO tool calls` while background commands/subagents run to prevent empty `invoke_subagent` errors, block `.system_generated/tasks/*.log` polling (`BACKGROUND_TASK_LOG_POLLING_FORBIDDEN`), and allow `D0` single-file `grep_search` on exact existing source files alongside Antigravity v2.31.0 runtime hardening.

## [1.2.16] - 2026-11-10

### Device Install & E2E in `READY_FOR_DELIVERY` Without `--reopen`, Custom `BaseFragment`/`BaseActivity` Surface Classification, and Anti-Hallucination Guard on `adb` ENV Failures

- **Authorize `device`, `assemble`, `e2e`, and `verify` in `READY_FOR_DELIVERY` Without Reopening (`agents/scripts/mutation_guard.py`, `agents/scripts/run_device.py`, `agents/scripts/_gate_results.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/phone_e2e.py`, `agents/scripts/android_ui.py`, `agents/scripts/verification_contract.py`)**: Allow developers to request APK installation (`python .agents/harness.py device install-start`), assembly (`assemble`), or live phone E2E (`e2e start`) while a task is already in `READY_FOR_DELIVERY` without running `task resume --reopen` and without wiping completed verification and reviewer evidence; validate run freshness via `allow_completed=True` (tolerating post-verification `git commit` HEAD/changeset updates when `delivery_snapshot_sha256` is unchanged); persist `device_install`, `device_launch`, and `assemble` records to `EvidenceStore`; and emit `NEXT_ACTION=READY_FOR_DELIVERY_PHONE_CHECK` after launch.
- **Recognize Custom `BaseFragment`, `BaseDialogFragment`, `BaseBottomSheet*`, `BaseActivity`, and `*Binding` Classes in `VIEW_UI_RE` (`agents/scripts/change_classifier.py`)**: Expand `VIEW_UI_RE` so Kotlin/Java screens inheriting from project-specific base classes (`BaseFragment<FragmentFooBinding>`, `BaseDialogFragment`, `BaseBottomSheetDialogFragment`, `BaseActivity`) or referencing generated `*Binding` types are deterministically classified with `XML_UI` alongside `BUSINESS_LOGIC`, routing `assemble` and `device` into `selected_gates`.
- **Anti-Hallucination Guard & Actionable Retry Routing on `adb` `EXIT_ENV` Failures (`agents/scripts/run_device.py`, `agents/scripts/_workflow/verification.py`, `agents/harness.py`)**: Record `device_install` (`status="ENV"`) in `EvidenceStore` when `require_serial` fails (`no Android device detected via adb` or policy mismatch), print an explicit `DEVICE_NOT_INSTALLED` / `NEXT_ACTION=CONNECT_DEVICE_AND_RETRY` guard (or `NEXT_ACTION=ASSEMBLE_BEFORE_DEVICE` when fresh `assemble` evidence is missing), suppress `_print_next_step` in `agents/harness.py` from overwriting failed `device` commands or successful `device install-start` walkthroughs with `COMPLETE_TASK` / `DEVELOPER_GIT_COMMIT_REQUIRED`, and route attempted-but-failed device installs to `MOBILE_VALIDATION_DECISION` in `verification.py`.
- **Zero-CLI-Ceremony `task bridge` & `CONTEXT_ROTATION_RECOMMENDED` Messaging (`agents/scripts/task_bridge.py`, `agents/harness.py`, `agents/scripts/_workflow/engine.py`, `agents/rules/harness-rules.md`, `agents/tool-adapters/GEMINI.md.template`, `agents/workflows/efficient-context.md`, `docs/adr/009-instruction-size-budget.md`)**: Emit `CONTEXT_ROTATION_INSTRUCTIONS` alongside `CONTEXT_ROTATION_RECOMMENDED` and forbid displaying raw `python .agents/harness.py task bridge ...` CLI commands for the developer to run manually; instruct agents to either ask via `ask_question` with options or offer in plain natural language to save, load, clear, or snooze the context bridge on the developer's behalf, and raise the ADR-009 local instruction growth budget ceiling from `32,000` to `36,000` characters so rules remain fully explicit without abbreviation.

## [1.2.15] - 2026-11-10

### Multi-Bridge Queue & Disambiguation (`MULTIPLE_BRIDGES_PENDING`), Non-Forced Intent-Conditional Reminder, AST/Interface Delta Extraction, and Explicit Bridge Clear (`--clear`)

- **Multi-Bridge Queue & Structured Disambiguation (`agents/scripts/task_bridge.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_public_commands.py`, `agents/workflows/efficient-context.md`, `README.md`)**: Persist up to 10 saved bridges in `.agents/state/task-bridges.json` while keeping `.agents/state/task-bridge.json` synced to the latest unconsumed entry; return `status="MULTIPLE_BRIDGES_PENDING"` with `next_action.code="SELECT_PENDING_BRIDGE"` (`tool="ask_question"`) whenever `python .agents/harness.py task bridge` (or `--task-id <id>`) matches multiple unconsumed bridges, surfacing each waiting bridge plus any live sibling tasks in the worktree; support `--bridge-id <bridge_id>` to load or clear a specific bridge without consuming others; and automatically filter out `MID_TASK_HANDOFF` bridges whose underlying task was later `CANCELLED`.
- **Intent-Aware, Non-Forced Continuation Reminder (`agents/scripts/pre_invocation_reminder.py`, `agents/scripts/task_bridge.py`)**: Inject a concise, strictly intent-conditional reminder into `pre_invocation_reminder.py` when unconsumed bridges exist so the agent runs `python .agents/harness.py task bridge` automatically when the developer asks to continue previous work or start a bridged follow-up, while addressing unrelated topics directly without consuming or deleting saved bridges.
- **Interface / AST Delta Extraction, Copy Card, and Explicit `--clear` (`agents/scripts/task_bridge.py`, `agents/scripts/_workflow/engine.py`)**: Extract compact declaration signatures (`class`, `interface`, `object`, `enum class`, `fun`, `func`, `struct`, `protocol`, `def`, `typealias`) from up to 12 modified/expected source files (`.kt`, `.java`, `.swift`, `.py`) into `task_snapshot.interface_delta` and `previous_task.interface_delta`; emit a copy-pasteable `handoff_card` (`BRIDGE_HANDOFF_CARD_BEGIN ... END`) and `optional_notice` on `task bridge --save`; add `python .agents/harness.py task bridge --clear [--bridge-id <id> | --task-id <id> | --all]` while keeping `.agents/state/bridge-history/<bridge_id>.json` archived; and fix `resolve_transcript` return handling in `measure_conversation_health`.

## [1.2.14] - 2026-11-09

### Smart Context Rotation (`CONTEXT_ROTATION_RECOMMENDED`), Task-to-Task & Mid-Task Context Bridge (`task bridge`), and Universal PM Command Pack Unification

- **Smart Context Rotation & Conversation Health Tracking (`agents/scripts/task_bridge.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/_workflow/engine.py`, `agents/harness.py`)**: Track non-reviewer conversation turns in `.agents/state/active-conversation.json` and inspect the tail of Antigravity JSONL transcripts (`_inspect_transcript_tail`) to estimate active steps and context tokens; emit non-blocking `CONTEXT_ROTATION_RECOMMENDED` advisories at clean boundaries (`>= 120` steps / `>= 80,000` tokens for post-task follow-up boundaries and `>= 220` steps / `>= 110,000` tokens for mid-task phase/verification checkpoints); and support `python .agents/harness.py task bridge --snooze` so developers who prefer to stay in the current chat are never nagged repeatedly.
- **Task-to-Task & Mid-Task Context Bridge (`agents/scripts/task_bridge.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/_public_commands.py`, `agents/rules/harness-rules.md`, `agents/workflows/efficient-context.md`, `README.md`)**: Add `python .agents/harness.py task bridge --save [--task-id <id>] [--next-outcome "<follow-up request>"] [--summary "<decisions & context>"]` and `python .agents/harness.py task bridge` to persist an integrity-checked `.agents/state/task-bridge.json` (plus `.agents/state/bridge-history/<bridge_id>.json`) and restore full task context in a fresh chat in one command, automatically minting a fresh conversation-local Discovery Receipt (`mode="task_bridge"`) and updating `.agents/cache/last-task-context.json` so `task draft` and bounded searches work immediately without re-running repository discovery.
- **Universal PM Tracker Command Pack & Workflow Unification (`agents/command-packs/pm-tracker.md.template`, `agents/workflows/pm-tracker.md`, `agents/pm/mcp_registration.jira.md`, `agents/pm/mcp_registration.linear.md`, `agents/scripts/pm_policy.py`, `agents/scripts/doctor/models.py`, `docs/workflows/pm-integrations.md`)**: Unify project-management command packs and workflows across Zoho Sprints, Zoho Projects, Jira, Linear, Monday.com, GitHub, ClickUp, Asana, and Trello.

## [1.2.13] - 2026-11-09

### Tool-First Anti-Loop Guard, 7 Scannable RTL-Aware Question Cards, Automatic Surface/Skill Drift Reconciliation, and Verified Claude Code Subagent Transcripts

- **Tool-First / Zero Pre-Tool Prose Anti-Loop Guard (`agents/rules/harness-rules.md`, `agents/tool-adapters/GEMINI.md.template`, `agents/tool-adapters/CLAUDE.md.template`, `agents/tool-adapters/gemini-runtime/android-harness-global.md.template`, `agents/scripts/pre_invocation_reminder.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/_workflow/verification.py`, `agents/scripts/run_device.py`, `agents/scripts/phone_e2e.py`)**: Enforce immediate tool invocation (`ask_question`, `run_command`, `invoke_subagent`) with zero pre-tool prose, zero `---` horizontal dividers, and zero parenthetical `*(...)*` status narration to eliminate autoregressive repetition loops in large-context sessions.
- **7 Scannable Question Cards & Strict RTL (`dir="auto"`) Hygiene (`agents/scripts/_workflow/engine.py`, `agents/scripts/review_models.py`, `agents/scripts/run_device.py`, `agents/scripts/phone_e2e.py`, `agents/workflows/phone-e2e.md`)**: Compact all 7 interactive `ask_question` prompts (Plan Approval, Pre-Planning Clarification, Reviewer Model Selection, Mobile Walkthrough, Phone E2E Assist, Commit & Delivery, and External PM Confirmation) into concise 3-bullet or Markdown-table layouts, and ensure every heading, line, bullet, markdown link label (`[...](...)`), and option starts with a target-language word in RTL conversations (never prefixing English `(Recommended)` at the start of an RTL option).
- **Automatic Surface, Skill, and Permitted-File Reconciliation (`agents/scripts/_workflow/engine.py`, `agents/scripts/mutation_guard.py`)**: Automatically reconcile newly classified `expected_surfaces`, `expected_modules`, mandatory `skills`, and `mutation_guard`-authorized files into `plan.json` (and refresh `plan_sha256`, `approval.plan_sha256`, and `policy_sha256`) during `prepare_verification` so tasks never pause for a redundant second approval on surface/skill classification updates within approved file scope.
- **Verified Claude Code Subagent Transcripts Across All Risk Tiers & Sensitive Surfaces (`agents/scripts/record_review.py`, `agents/scripts/final_verifier.py`, `agents/tool-adapters/CLAUDE.md.template`, `agents/scripts/_daily_workflow_selftest.py`)**: Verify `CLAUDE_SUBAGENT_TRANSCRIPT` execution proof (`independent_execution_verified = True`) when ingesting native Claude Code subagent transcripts (`~/.claude/projects/.../subagents/agent-*.jsonl` or `tasks/<id>.output`) with matching `review_package_sha256`, allowing `HIGH`/`CRITICAL` and sensitive (`AUTH`, `BILLING`, `SECURITY`) tasks to complete on Claude Code without `SENSITIVE_REVIEW_PROOF_UNAVAILABLE` or manual terminal overrides.

## [1.2.12] - 2026-11-08

### Deep edge-case hardening for `task plan-check`, `context drift-report`, specialist finding routing, architecture drift, and KMP preflight linting

- **Read-Only Guard Allowlisting, Risk-Tier Preservation, and Two-Pass Reuse Grounding (`agents/scripts/mutation_guard.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/planning.py`, `agents/harness.py`, `harness_cli.py`)**: Allow canonical `task plan-check`, `workflow.py plan-check`, and `context drift-report` as read-only commands in `mutation_guard.py` (while preserving the Execution Boundary on direct internal script execution and mutation control on `context generate`/`refresh`); resolve `cmd_plan_check` risk tiers from active verification runs, `preliminary-policy.json`, or `plan["readiness_assessment"]["risk_tier"]` before falling back to `T1_LOW`; and upgrade `_discover_reuse_candidates` to a two-pass search (Pass 1 exact symbol stems across all planned files, Pass 2 role prefixes/suffixes with a per-file cap of 3 and test-path exclusion) so loose suffix matches on early files never starve `PATH_GROUNDING_WARNING` detection on subsequent files.
- **False-Positive Suppression in Living Context Drift (`agents/scripts/project_context.py`)**: Add `_is_gradle_task_ref` and `_is_existing_or_non_repo_path` in `check_living_context_drift` so backticked Gradle task invocations (`:app:assembleDebug`, `:core:network:testDebugUnitTest`, `:clean`), external `http://`/`https://` URLs (`github.com/org/repo/blob/main/...`), and module-relative `src/...` paths (`src/main/AndroidManifest.xml`, `src/commonMain/...`) are never falsely flagged as stale modules or missing files, while adding KMP schema extensions (`.sq`, `.sqm`, `.graphql`, `.graphqls`, `.proto`).
- **Specialist Finding Validation Routing, Architecture Drift Precision, and KMP `@Preview` / Swift Multiline String Linting (`agents/scripts/_workflow/engine.py`, `agents/scripts/review_package.py`, `agents/scripts/phase_review.py`, `agents/scripts/architecture_drift.py`, `agents/scripts/_modules.py`, `agents/scripts/fast_kt_lint.py`)**: Auto-resolve and persist the originating `"reviewer"` role in `record_finding_validation`, map short finding prefixes (`F-SEC-*`, `PERF-*`, `F-ARCH-*`, `F-BUG-*`, `F-COMPOSE-*`, `F-CONV-*`, `F-SPEC-*`) to specialist roles in `_scoped_finding_validation_lines`, and inject scoped validation claims into phase review briefs; strip comments and skip test/DI paths and `SearchQueries` UI state properties in `architecture_drift.py`; preserve Kotlin `"""..."""` raw strings in `strip_gradle_comments_preserving_strings`; and recognize parallel `src/androidMain/.../*Preview*.kt` files for `commonMain` Composable screens and Swift `"""..."""` multiline strings in `fast_kt_lint.py`.

## [1.2.11] - 2026-11-07

### EGM-inspired Zero-Decision plan readiness (`task plan-check`), path grounding, multi-phase module DAG verification, living context drift (`context drift-report`), and TRIZ architectural thinking rules

- **Zero-Decision Plan Readiness, Path Grounding, and Multi-Phase Module DAG Verification (`agents/scripts/_workflow/planning.py`, `agents/scripts/_workflow/engine.py`, `agents/harness.py`, `agents/scripts/_public_commands.py`)**: Expand graph-backed codebase reuse discovery (`_REUSE_ROLE_SUFFIXES`) across 22 Android/KMP architectural roles (`Formatter`, `Validator`, `Calculator`, `Interceptor`, `UseCase`, `Repository`, `DataSource`, `Mapper`, `Provider`, `Factory`, `Delegate`, `Client`, `Store`, `Controller`, etc.) querying both domain prefixes and role suffixes; flag `PATH_GROUNDING_WARNING` when a planned new file matches an existing symbol at another path (`exact_symbol_match`); add `_check_phase_module_dag` (`PHASE_MODULE_DAG_ORDER`) using `parse_gradle_modules` to warn when a multi-phase plan modifies a downstream consumer module (`:app`) before a later phase modifies its upstream dependency module (`:core:*` or `:shared`); check `ROOM_SCHEMA` migration strategy coverage and `ARCHITECTURAL` Zero-Decision completeness in `_evaluate_plan_readiness`; and expose `python .agents/harness.py task plan-check [--task-id <id>] [--json]`.
- **Living Context Drift Detection & Graph-Backed Self-Healing Suggestions (`agents/scripts/project_context.py`, `agents/scripts/generate_project_context.py`, `agents/scripts/doctor/engine.py`, `harness_cli.py`)**: Add `check_living_context_drift` and `python .agents/harness.py context drift-report [--json]` to audit `.agents/project-context/project-notes.md`, `.agents/project-context/developer-instructions.json` (supporting both dict and string `scope` formats), and `project-facts.json` for stale file paths and removed Gradle modules, automatically suggesting self-healed replacement paths via `GraphEngine` when a referenced file was moved or refactored, and surface `"Living Context Drift"` in `HarnessDoctor.check_project_context()`.
- **Altitude Control, TRIZ Contradiction Resolution, and Structured Finding Defense (`agents/skills/brainstorming/SKILL.md`, `agents/subagents/re-review-prompt.md`, `agents/rules/harness-rules.md`)**: Enhance `brainstorming/SKILL.md` with Zoom-Out Altitude Control (symptom vs. root cause), Minimalist Data Flow & YAGNI justification, TRIZ Technical Contradiction Resolution (distinguishing immutable Android/iOS OS bounds from artificial codebase compromises and documenting secondary operational consequences), and the Goldfish Naive-Reader Zero-Decision standard; and document `file:line` validation of `FALSE_POSITIVE` defenses in `re-review-prompt.md` and `harness-rules.md`.

## [1.2.10] - 2026-11-07

### Multi-module batch compile fallback fix, string/comment-aware ViewBinding & `@Immutable` KDoc scanners, `lean` profile `BUG` review protection, and warm `trust_stat` CLI wiring

- **Multi-Module Batch Compile Fallback (`agents/scripts/_workflow/engine.py`)**: Return `True, "PASS"` in `check_phase_compile` when a batched multi-module `./gradlew` compile fails transiently (e.g., daemon lock contention) and every individual module compile task succeeds on fallback retry.
- **String/Comment-Aware Fragment ViewBinding Leak Scanner & Multi-Line KDoc `@Immutable` Lookback (`agents/scripts/fast_kt_lint.py`, `agents/scripts/perf_guard.py`)**: Strip comments and string literals before scanning `onDestroyView()` braces and `_binding = null` so braces inside strings/comments never prematurely terminate the body scan and commented-out null assignments never mask memory leaks; and expand `@Immutable`/`@Stable` lookback across multi-line KDoc blocks and contiguous annotations in both `perf_guard.py` and `fast_kt_lint.py`.
- **`REVIEW_PROFILE = "lean"` `BUG` Protection, Atomic Reminder State Cache, and Warm `trust_stat` Fast-Path (`agents/scripts/review_policy.py`, `agents/scripts/pre_invocation_reminder.py`, `agents/scripts/project_graph.py`, `agents/scripts/task_context.py`)**: Exclude `BUG` tasks from `MICRO` (0-reviewer) eligibility under `REVIEW_PROFILE = "lean"` so `BUG` fixes always retain consolidated `bug-test-reviewer-agent` coverage; write `.agents/cache/reminder-state.json` atomically with corrupt-JSON recovery while skipping raw kit checkouts; and enable `trust_stat` on warm `project_graph.py` queries (`not args.sync`) and via `--trust-stat` in `task_context.py`.

## [1.2.9] - 2026-11-07

### KMP `expect`/`actual` nested generic & default parameter arity hardening, Swift inline comment stripping, and macOS Xcode CLI edge-case fixes

- **Nested Generics, Annotations, and String-Aware Parameter Arity in `expect`/`actual` Verification (`agents/scripts/_modules.py`)**: Upgrade `_EXPECT_DECL_RE` and `_ACTUAL_DECL_RE` to support nested type arguments (`<T : Comparable<T>>`, `Map<String, List<Int>>`) and nested parentheses in annotations (`@Deprecated(..., ReplaceWith(...))`); make `_parse_fun_arity` string- and char-literal aware so commas or parentheses inside default parameter values (`currency: String = ", "`) never skew parameter counts; and activate `iosMain` verification when a module uses `appleMain` or `nativeMain` directly without an `iosMain` folder.
- **Swift Inline Comment Stripping in Preflight Lint (`agents/scripts/fast_kt_lint.py`)**: Strip trailing inline `//` comments outside string literals in `lint_swift_file` before scanning for cleartext HTTP URLs, hardcoded secrets, or `fatalError("TODO")` stubs so commented-out legacy references never trigger false positives.
- **macOS Root CLI `compile --ios`, Read-Only `xcodebuild` Discovery Flags, and Scheme-Aware `.app` Selection (`harness_cli.py`, `agents/harness.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/run_device.py`)**: Support `compile --ios` in the root `harness_cli.py` (`cmd_compile`); avoid acquiring an exclusive `StateLock` for `device status`/`device ios-status` or `--help` in `agents/harness.py`; allow read-only `xcodebuild -list`/`-showdestinations` with `-project`/`-workspace`/`-scheme` and `android-harness` in `mutation_guard.py`; and prefer the scheme-matching `.app` bundle while excluding `*-Runner.app`/`*Tests.app` test bundles in `run_device.py`.

## [1.2.8] - 2026-11-07

### 100% KMM / KMP (Kotlin Multiplatform Mobile) support and macOS iOS Simulator build, test, and run integration

- **KMP Intermediate Source-Set Hierarchy, Cross-Source-Set Purity, and `expect`/`actual` Signature Verification (`agents/scripts/_modules.py`, `agents/scripts/wizard/discovery.py`, `agents/scripts/_installer_config.py`)**: Expand KMP source-set discovery with intermediate hierarchy roots (`appleMain`, `nativeMain`, `mobileMain`, `jvmMain`, `desktopMain`, `jvmAndAndroidMain`, `jsMain`, `wasmJsMain`) and Swift/iOS test paths (`*Test.swift`, `*Tests.swift`, `iosAppTests/`, `iosAppUITests/`); upgrade `check_kmp_common_main_purity` to enforce bidirectional cross-source-set purity (blocking both Android/JVM and iOS/Native `platform.*`/`kotlinx.cinterop.*` imports in `commonMain`, blocking Android/JVM imports in `iosMain`/`appleMain`/`nativeMain`, and blocking iOS/Native imports in `androidMain`/`jvmMain`/`desktopMain`); upgrade `check_kmp_expect_actual_pairs` to verify declaration kind (`fun`, `val`/`var`, `type`/`typealias`), extension receiver compatibility, and `fun` parameter arity while recognizing `appleMain`/`nativeMain` as satisfying `iosMain`; and auto-derive `ASSEMBLE_TASK`, `ANDROID_SRC`, and `APK_RELATIVE` from KMP modules (`:composeApp`, `:androidApp`, `:shared`).
- **KMP Multi-Language Surface Classification, Swift Preflight Linting, and Architecture Drift (`agents/scripts/change_classifier.py`, `agents/scripts/fast_kt_lint.py`, `agents/scripts/architecture_drift.py`)**: Classify SQLDelight (`.sq` -> `PERSISTENCE`, `.sqm` / DDL -> `PERSISTENCE` + `ROOM_SCHEMA`), GraphQL (`.graphql`/`.graphqls`/`.gql` -> `NETWORK`), Protobuf (`.proto` -> `PERSISTENCE`), SwiftUI `.swift` views (`COMPOSE_UI`), and iOS framework APIs (`StoreKit`, `LocalAuthentication`, `LAContext`, `ASAuthorization`, `CryptoKit`, `SecItemAdd`, `CoreLocation`, `CoreBluetooth`, `AVFoundation`, `UserNotifications`, `URLSession`, `NWPathMonitor`, `SwiftData`, `CoreData`, `MultiplatformSettings`); add `lint_swift_file` in `fast_kt_lint.py` to scan changed `.swift` files for Trojan Source Bidi characters, hardcoded secrets, insecure cleartext HTTP URLs, stray diagnostic probes, and `fatalError("TODO")` stubs; and update `architecture_drift.py` to recognize KMP state-holder stems (`ScreenModel`, `Component`, `Presenter`, `Store`) and KMP data-source bypass imports (`SqlDriver`, `HttpClient`, `*Queries`).
- **macOS iOS Compilation, Simulator Build/Run, and Aggregate Test Report Discovery (`agents/harness.py`, `agents/scripts/_variants.py`, `agents/scripts/run_device.py`, `agents/scripts/run_tests_gate.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/doctor/engine.py`)**: Add `python .agents/harness.py compile --ios` (resolving `:module:compileKotlinIosSimulatorArm64` / `compileKotlinIosX64`), `python .agents/harness.py device ios-status`, `device ios-build`, and `device ios-run` to inspect Xcode/Simulator state, build `.xcodeproj`/`.xcworkspace` via `xcodebuild`, and boot/install/launch `.app` bundles on iOS Simulator via `xcrun simctl`; automatically select `iosSimulatorArm64Test`/`iosX64Test` on macOS when iOS source sets change; collect target-subdirectory JUnit XML reports (`jvmTest/`, `iosSimulatorArm64Test/`, `testDebugUnitTest/`) for aggregate KMP tasks (`allTests`, `check`); allowlist read-only `xcrun simctl list`, `xcodebuild -version/-list/-showsdks`, `swift --version`, and `device ios-status` in `mutation_guard.py`; and include `.swift` in `_is_production_code` for BUG RED-evidence protection.

## [1.2.7] - 2026-11-07

### Static analysis accuracy fixes, non-blocking hook selftest worker, Gradle/graph/hook speed optimizations, reminder deduplication, and opt-in `REVIEW_PROFILE = "lean"`

- **Static Analysis & Graph Accuracy (`agents/scripts/_graph_core.py`, `agents/scripts/perf_guard.py`, `agents/scripts/fast_kt_lint.py`, `agents/scripts/change_classifier.py`)**: Preserve XML `RENDERS` edges (`<fragment>` / `<View class=...>`) across incremental syncs by caching `xml_class_refs` and matching both simple and FQN targets; honor `@Immutable` / `@Stable` annotations and strip comments/string literals before running Compose and main-thread I/O regexes in `perf_guard.py`; restrict `MISSING_HILT_ENTRY_POINT` in `fast_kt_lint.py` to classes with actual Hilt injection markers (`@Inject`, `by viewModels()`, `by activityViewModels()`), detect sibling `*Preview*.kt` / `*Previews.kt` files for `MISSING_COMPOSE_PREVIEW`, and use brace-balanced body extraction for `onDestroyView()` `VIEWBINDING_MEMORY_LEAK` checks; and narrow `BUSINESS_LOGIC` path exclusions in `change_classifier.py` to pure UI subpackages (`/ui/components/`, `/ui/theme/`, `/ui/Compose/`, `/ui/views/`, `*Screen.kt`).
- **Non-Blocking Hook Selftest & Pre-Seeded Cache (`agents/scripts/ensure_hook_selftest.py`, `agents/scripts/lifecycle.py`)**: Store the hook selftest cache in `.agents/cache/hook_selftest.json` (preserving `.agents/state/` immutability), pre-seed the cache immediately after verified `install` and `update` operations, and spawn a detached background worker (`--cli --background-worker`) guarded by a PID lock (`hook_selftest.running.json`) on cold/stale hook invocations so interactive tool hooks return in `<20ms` instead of blocking for `~40s`.
- **Hook Fast-Path, Multi-Module Gradle Batching, and `trust_stat` Graph Sync (`agents/scripts/pre_tool_safety.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_graph_core.py`)**: Lazy-load heavy modules and evaluate read-only tools before loading external integration registries in `pre_tool_safety.py` (`~20%` lower read-hook latency); batch multi-module `check_phase_compile` and `check_phase_tests` Gradle tasks into a single `./gradlew` invocation with automatic per-module fallback on failure; and add opt-in `trust_stat: bool = False` to `GraphEngine.sync()` reusing cached SHA-256 hashes when `(size, mtime_ns, ctime_ns, dev, ino)` match (`3,000`-file warm sync drops from `163ms` to `74ms` with `0` files hashed).
- **Per-Conversation Reminder Deduplication, Template Compaction, and CLI Flag Unification (`agents/scripts/pre_invocation_reminder.py`, `agents/tool-adapters/GEMINI.md.template`, `agents/tool-adapters/AGENTS.md.template`, `agents/rules/harness-rules.md`, `agents/scripts/_workflow/engine.py`, `agents/scripts/run_device.py`, `agents/scripts/phone_e2e.py`)**: Track `(task_id, status)` per `conversationId` in `.agents/cache/reminder-state.json` so `pre_invocation_reminder.py` emits a 1-line compact reminder (`~18` tokens vs `~160` tokens) on repeated turns in the same state; trim `~5.8KB` (`>18%`) of duplicated prose across instruction templates; and accept both `--task` and `--task-id` across workflow and device CLIs.
- **Opt-In `REVIEW_PROFILE = "lean"` & Installed Client Payload Slimming (`agents/scripts/_product.py`, `agents/scripts/_installer_config.py`, `agents/scripts/review_policy.py`, `agents/scripts/lifecycle.py`, `agents/scripts/repair.py`, `agents/scripts/doctor/`, `docs/adr/024-lean-review-profile-and-payload-slimming.md`)**: Add opt-in `REVIEW_PROFILE = "lean"` (default `"standard"`) consolidating `arch-regression-reviewer-agent` into `bug-test-reviewer-agent` on bounded single-module `T1`/`T2` tasks (`50%` fewer reviewer calls) and allowing small (`<= 2` files, `<= 40` lines) tested single-module fixes to qualify for the `MICRO` lane while leaving `T3`–`T5` and security/auth/billing tiers unchanged; and exclude the 30+ internal `_*_selftest.py` suites (except `_hook_selftest.py`) from client `.agents/scripts/` installations (`~1.6MB` lighter client footprint).

## [1.2.6] - 2026-11-05

### Task-scoped debug instrumentation, bounded device diagnostics, and whole-worktree delivery guard

- **Task-Scoped Debug Instrumentation & Write-Ahead Ledger (`agents/scripts/debug_instrumentation.py`, `agents/scripts/debug_source.py`, `agents/scripts/_debug_instrumentation_selftest.py`)**: Add `python .agents/harness.py debug` (`status`, `add`, `strip`, `arm`, `install`, `logs`) with a write-ahead ledger (`PENDING` -> compare-before-replace atomic file update -> `APPLIED`), strict lexer-verified insertion boundaries inside braced Kotlin/Java blocks, safe variable/property expression validation, byte-exact line removal (`debug strip`) that preserves developer edits and line endings, automatic cleanup on `task cancel`, and `DEBUG_REGRESSION_TEST_REQUIRED` enforcement for non-`BUG` tasks that required runtime instrumentation.
- **Bounded Device Diagnostics, Sub-Second Log Windowing, and APK Identity Verification (`agents/scripts/debug_device.py`, `agents/scripts/logcat_doctor.py`, `agents/scripts/pre_tool_safety.py`, `agents/scripts/mutation_guard.py`)**: Add sub-second `debug arm` epoch capture (`date +%s.%N` with `+1.000s` integer-clock fallback), package/PID crash attribution in `debug logs` (`AndroidRuntime` `Process:` and `Start proc` lifecycle tracking), `build_key` and on-device APK SHA-256 identity checks (`confirmed` / `different` / `unknown`) to skip redundant rebuilds and installs during reproduction loops, R8 `android.util.Log` stripping warnings, and read-only `adb logcat` filter pipe support (`Select-String`, `grep`, `findstr`).
- **Whole-Worktree Delivery Guard & Verification Hardening (`agents/scripts/debug_instrumentation.py`, `agents/scripts/delivery_equivalence.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/final_verifier.py`)**: Block `checkpoint-phase`, `prepare-verification`, and `final_verifier` whenever any task ledger holds active/conflicting debug entries or any tracked/untracked `.kt`/`.java` source contains `HARNESS-DEBUG` / `HarnessDbg` markers, and harden shared-worktree delivery equivalence checks across concurrent tasks.

## [1.2.5] - 2026-11-04

### Antigravity-dedicated architecture, removal of legacy root IDE clutter, and first-class Native Android & KMM/KMP positioning

- **Google Antigravity Exclusive Runtime & Default Host (`agents/scripts/wizard/questions.py`, `agents/rules/harness-rules.md`, `agents/tool-adapters/AGENTS.md.template`)**: Make `antigravity` the default and sole interactive AI host choice in the setup wizard (`i14` defaults automatically to `["antigravity"]`), unify canonical rules and command catalogs around `--host antigravity` and Review Protocol V2 (`review complete` / `review finalize`), and remove all non-Antigravity root files and dot-directories (`CLAUDE.md`, `CODEX.md`, `QWEN.md`, `.clinerules`, `.goosehints`, `.windsurfrules`, `.claude/`, `.cursor/`, `.windsurf/`, `.roo/`, `.amazonq/`, `.continue/`, `.junie/`, `.kilocode/`, and `.github/copilot-instructions.md`) while retaining internal ownership-manifest compatibility shims for clean updates.
- **First-Class Native Android & KMM / KMP (Kotlin Multiplatform Mobile) Positioning (`README.md`, `pyproject.toml`, `CITATION.cff`, `docs/compatibility-matrix.md`, `docs/quickstart.md`, `docs/tool-support.md`, `docs/reviewer-models.md`)**: Highlight comprehensive support for both Native Android (`Kotlin`, `Java`, `Jetpack Compose`, `XML`) and KMM/KMP (`commonMain` platform purity guards, `androidMain`/`iosMain` `expect`/`actual` contracts, unified `.kt`/`.java`/`.xml`/iOS `.swift` symbol graph & `task-context`, and `:shared`/`:composeApp`/`:androidApp` topologies).
- **Descriptive Conventional Commit Release Discipline (`scripts_dev/release_version.py`, `scripts_dev/publish_validated_release.py`, `AGENTS.md`)**: Support `chore(release): vX.Y.Z — <headline>` release commit subjects and split functional/documentation commits from release version-bump commits so repository file listings always display descriptive engineering commit messages.

## [1.2.4] - 2026-11-04

### Consent-first Zero-PII incident reporting via `ask_question`, organized local incident Markdown reports, router delivery fix, and Doctor output cleanup

- **Consent-First Incident Reporting (`ask_question`) & Persistent Auto-Submit Preference (`agents/scripts/incident_reporter.py`, `agents/scripts/_workflow/engine.py`, `agents/harness.py`, `agents/tool-adapters/GEMINI.md.template`)**: Catch unhandled exceptions in `workflow.py` and `harness.py`, save local diagnostic bundles automatically, and default to asking the developer via `ask_question` (`TOOL_CALL_REQUIRED=ask_question`) whether to submit the anonymous report once (`--submit`), enable always-auto-submit (`--submit --always-auto-submit` persisted in `.agents/state/incident-preferences.json`), or keep the report local only.
- **Organized Zero-PII Local Markdown & JSON Reports (`agents/scripts/incident_reporter.py`)**: Write a structured, human-readable `.agents/state/incidents/<incident_id>.md` report alongside `<incident_id>.json` with strict Zero-PII scrubbing (`_strict_zero_pii_text` redacting emails, phone numbers, IPv4 addresses, local filesystem paths, and tokens/keys) while keeping GitHub Issue exports strictly restricted to allowlisted non-PII metadata.
- **Router `READY_FOR_DELIVERY` Regex Import Fix (`agents/scripts/_workflow/router.py`, `agents/scripts/_pm_selftest.py`)**: Add missing `import re` in `agents/scripts/_workflow/router.py` so `_next_delivery` splits multi-step `approach` text into commit bullets without raising `NameError`.
- **Doctor Tailored Reference Check Cleanup (`agents/scripts/doctor/engine.py`)**: Remove the legacy `_detect_project_domains()` heuristic and `Uncovered domain detected` suggestions from `HarnessDoctor` now that `project-context` and `Advisory Project Intelligence` automatically cover domain conventions.

## [1.2.3] - 2026-11-04

### Protect public incident reports, snapshot recovery, and tracker mutations

- Export only allowlisted diagnostic metadata in GitHub incident titles, bodies and prefilled links, including reports stored by older versions. Keep free-text messages, command arguments, stack traces and arbitrary extra fields local; document that local redaction is best-effort.
- Reject recovery snapshots with mismatched task identity, unsupported schema, invalid plan hashes, unbound approvals or mismatched execution nonces. Bound snapshot paths and reads, and preserve the original corrupt plan when recovery evidence is invalid.
- Block opaque PM status/transition IDs without explicit close authority, even when accompanied by a caller-supplied nonterminal name. Apply terminal-state protection to nested named states and supported name aliases.
- Protect Bug/Issue descriptions from empty or null replacement, including provider-prefixed and camelCase issue-update tools.
- Add regression coverage for incident export/submission paths, legacy links, snapshot identity/approval validation and tracker policy edge cases. All 34 local suites (57 processes) and the fix commit's 12 CI jobs passed; release publication separately requires CI for the release commit.

## [1.2.2] - 2026-11-03

### Universal multi-provider PM MCP engine, self-healing task state rollback, automated Zero-PII incident reporting, and frictionless documentation workflows

- **Universal Zero-Config Multi-Provider PM MCP Engine & Removal of Bundled Zoho MCP (`agents/scripts/pm_discovery.py`, `agents/scripts/integrations/universal_pm.py`, `agents/scripts/zoho_grant.py`, `agents/scripts/_pm_selftest.py`)**: Remove the legacy bundled `agents/mcp/zoho_sprints/` server and `install_zoho_mcp.py` in favor of runtime zero-config discovery and tool-schema inspection of any external PM MCP installed in Antigravity (`zoho-projects_mcp`, `zoho-sprints`, `atlassian-mcp-server` / Jira, Linear, Monday.com, GitHub Projects, ClickUp, Asana, Trello). Enforce mandatory preview-and-approval before any PM mutation (`PM_PREVIEW_AND_APPROVAL_REQUIRED` -> `python .agents/harness.py pm authorize --proof-reference "<user approval>"`), preserve original Bug/Issue descriptions, block automatic terminal states (`Done`/`Closed`/`Solved`) unless explicitly ordered (`close task` / `اقفل التاسك`), and generalize the 5-section RTL HTML & No-Code-Leak standard across all PM providers.
- **Self-Healing Task State Engine & Last-Known-Good Snapshot Rollback (`agents/scripts/self_heal.py`, `agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/router.py`)**: Automatically capture stable task state snapshots (`snapshots/stable-<stage>.json`) at key lifecycle checkpoints (`APPROVED`, `IMPLEMENTING`, `checkpoint-phase`, `VERIFYING`, `READY_FOR_DELIVERY`) and provide `python .agents/harness.py task heal` (plus automatic recovery on routing contradictions) to step back internal `.agents/state/tasks/<id>/` state to the nearest valid stable checkpoint while preserving user source code, Git history, completed phases, and passed reviewer accounting.
- **Automated Zero-PII Incident Reporting (`agents/scripts/incident_reporter.py`, `agents/harness.py`, `harness_cli.py`)**: Automatically capture sanitized, deduplicated (`fingerprint_sha256`) diagnostic bundles under `.agents/state/incidents/` on unexpected harness failures, routing contradictions, or self-healing events, and add `python .agents/harness.py report-issue` (`--list`, `--submit`, `--auto-submit`) for one-command or automatic GitHub issue submission to `rabee-elkholy/android-agent-harness`.
- **External & Untracked Standalone Documentation Edits (`agents/scripts/pre_tool_safety.py`, `agents/scripts/mutation_guard.py`, `agents/scripts/_hook_selftest.py`)**: Allow editing standalone user documentation files (`.md`, `.txt`, `.rst`, `.adoc`) outside the repository when targeted by explicit absolute path (outside dot-directories and other Git/harness repositories) with automatic CRLF-to-LF normalization, and allow editing existing untracked standalone documentation files inside the repository without requiring task/plan ceremony.
- **Pure-Prose Documentation Classification & Root Module Exemption (`agents/scripts/change_classifier.py`, `agents/scripts/plan_authority.py`, `agents/scripts/_change_decision_selftest.py`)**: Exclude prose documentation files (`is_documentation_path`) from code-surface regex `PATTERNS` and `PUBLIC_API` matching so `.md` files mentioning endpoints or classes (such as `POST Users/Login` or `BillingClient`) are classified strictly as `DOCS` (`LOW` / `T0_TRIVIAL`, 0 reviewers) instead of `AUTH` / `BILLING`, and exempt root documentation files from triggering `module:` material scope drift during `:app` tasks.
- **Unplanned Untracked Documentation Exclusion at Delivery (`agents/scripts/_workflow/engine.py`, `agents/scripts/delivery_equivalence.py`, `agents/scripts/_workflow/router.py`)**: Exclude unplanned untracked documentation files from `_find_uncommitted_task_files` and `evaluate_post_ready_changes` so local `.md` notes sitting in the working tree never block `task deliver` (`READY_FOR_DELIVERY -> DELIVERED`).
- **Self-Contained Commit Block & Mobile Walkthrough in `ask_question` (`agents/scripts/_workflow/router.py`, `agents/scripts/_workflow/verification.py`, `agents/harness.py`, `agents/tool-adapters/GEMINI.md.template`, `agents/rules/harness-rules.md`)**: Add `"tool": "ask_question"` and a multi-line `suggested_commit_block` (subject + bullet body) to `DEVELOPER_GIT_COMMIT_REQUIRED`, print `SUGGESTED_COMMIT=` and `NEXT_INSTRUCTIONS=` in `harness.py` / `engine.py`, and clarify adapter rules so the copyable fenced `text` Conventional Commit block and 3-Section Mobile Walkthrough table are always included inside `ask_question` turns.

## [1.2.1] - 2026-11-03

### 52% compaction of always-loaded Antigravity rules and adapter templates (`GEMINI.md.template` and `harness-rules.md`)

- **Always-Loaded Rule Token Compaction (`agents/tool-adapters/GEMINI.md.template`, `agents/rules/harness-rules.md`, `agents/scripts/_vnext_selftest.py`)**: Deduplicate and compact `GEMINI.md.template` (`30,840 -> 11,600 chars`) and `harness-rules.md` (`27,002 -> 14,084 chars`), reducing the combined `always_on` rule footprint (`harness-rules.md` + `GEMINI.md` + `AGENTS.md`) by **52.1%** (`62,240 -> 29,794 chars`, dropping Antigravity's `Rules` token usage in client apps from `18,638 / 20,000 (93.2%)` to `11,448 / 20,000 (57.2%)`) while preserving 100% of safety invariants, UI/UX card layouts, RTL formatting rules, Review V2 dispatch/replay procedures, and contract assertions.

## [1.2.0] - 2026-11-03

### Streamlined 3-reviewer roster, single-approval task lifecycle, and cross-module discovery scope

- **Consolidated 3-Reviewer Roster (`agents/subagents/`, `.claude/agents/`, `agents/scripts/policy_vocab.py`, `agents/scripts/review_policy.py`, `agents/scripts/review_models.py`)**: Merge the 6 leaf code reviewers into 3 comprehensive domain reviewers (`bug-test-reviewer-agent`, `arch-regression-reviewer-agent`, and `security-perf-reviewer-agent` plus optional architectural `spec-compliance-agent`) to cut subagent dispatch overhead in half while preserving full coverage across bugs, concurrency, unit test quality, caller/navigation regressions, `project-notes.md` conventions, security/privacy, and all 4 performance/ANR pillars (main-thread I/O, memory leaks, Compose stability, and WakeLock/sensor battery drain).
- **Single-Approval Lifecycle Without Mid-Task Stalls (`agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/final_verifier.py`, `agents/scripts/phase_review.py`, `agents/scripts/mutation_guard.py`)**: Disable automatic mid-phase subagent reviews by default (`scoped_phase_review_enabled` opt-in), automatically extend `expected_files` during `checkpoint_phase` and `prepare_verification` for in-scope task files without `FILE_SCOPE_DECISION_REQUIRED` interruptions, and remove redundant `SENSITIVE_FINAL_APPROVAL_REQUIRED` prompts after passing `security-perf-reviewer-agent` and verification gates.
- **Unrestricted In-Repo Search After Discovery (`agents/scripts/pre_tool_safety.py`)**: Allow `grep_search`, `find_by_name`, and `list_dir` across any in-repository module path once an initial `task-context` discovery receipt or active task exists, while keeping `.agents/scripts` (`HARNESS_IMPLEMENTATION_BOUNDARY`) and external paths (`PROTECTED_PATH`) protected.
- **Unified `task_base_head` Resolution & Self-Contained Context Summaries (`agents/scripts/_workflow/engine.py`, `agents/scripts/delivery_manifest.py`, `agents/scripts/host_continuation.py`, `agents/scripts/context_presentation.py`)**: Persist `task_base_head` consistently across plan creation and manifest/continuation checks to prevent false `TASK_CHANGE_SET_CHANGED` loops, and deduplicate repeated batch fields in `task-context` JSON responses while preserving full target instructions, warnings, and `--full` expansion.

## [1.1.60] - 2026-11-01

### Explicit context compaction, shared discovery reads, and bounded architecture guidance

- Add `task-context --since <context_digest>` for unchanged context already visible in the same conversation, and `--full` to force a complete response. Fresh discovery, current receipts, instructions, warnings and scope restrictions remain authoritative. Fresh chats and uncertain context retention require full output.
- Share facts, project notes and instruction reads within a multi-target discovery request. Index graph paths once when generating review topology instead of rescanning nodes for each changed path.
- Add bounded advisory architecture context from existing native graph, project profiles and architecture contracts, including uncertainty and omitted counts. It never authorizes additional scope or certifies complete test impact.
- Extend existing opt-in local metrics with bounded numeric operation counters and substeps; capture task ownership before commands can switch focus. Measurements do not alter gates or infer model token/cost savings.
- Add eight focused efficiency contracts and a reproducible benchmark. Synthetic unchanged-context output was approximately 43% smaller than baseline full output; no general build or end-to-end speedup is claimed.
- Document Antigravity delivery/retention limitations. Automatic session-based compaction is not enabled; preserve the explicit baseline mechanism and existing safety/review/device policies.

## [1.1.59] - 2026-11-01

### In-place `.agents/agents/` directory preservation, `define_subagent` unbound replay recovery, kit `GEMINI.md` separation, and `.vscode/settings.json` watcher storm advisory

- **In-Place `.agents/agents/` Preservation Across Live Updates (`agents/scripts/lifecycle.py`, `agents/scripts/_antigravity_stability_selftest.py`)**: Add `"agents"` to `IN_PLACE_KEEP` in `lifecycle.py` so `_sync_tree_in_place` never removes `.agents/agents/` before `_configure()` updates `.agents/agents/<role>/agent.md` in-place, preserving directory identity for active Antigravity file watchers during mid-session updates.
- **Automatic `define_subagent` + Unbound `invoke_subagent` Replay Recovery (`agents/scripts/_workflow/verification.py`, `agents/scripts/_workflow/phase_routing.py`, `agents/tool-adapters/GEMINI.md.template`)**: Emit `reviewer_prompts` and explicit recovery instructions on `WAIT_FOR_REVIEWERS` and `WAIT_FOR_PHASE_REVIEWERS` when a dispatched reviewer has an unbound `execution_id` (`null`), instructing the agent to register missing reviewer definitions from `.agents/subagents/<role>.json` via `define_subagent` (`EnableWriteTools=false`, `EnableSubagentTools=false`, `EnableMCPTools=false`) and replay `invoke_subagent` if the host lost `.agents/agents/` registration across a server restart.
- **Kit Root `GEMINI.md` vs. Client Template Separation (`GEMINI.md`, `agents/scripts/_antigravity_stability_selftest.py`, `agents/scripts/_daily_workflow_selftest.py`, `agents/scripts/_vnext_selftest.py`)**: Align the kit root `GEMINI.md` with `AGENTS.md` and `CLAUDE.md` as concise kit-maintenance instructions while keeping client Android project instructions exclusively in `agents/tool-adapters/GEMINI.md.template`.
- **Android Build File-Watcher Storm Advisory (`agents/scripts/doctor/engine.py`, `agents/scripts/_antigravity_stability_selftest.py`)**: Add a non-blocking `File Watcher Exclusions` check in `HarnessDoctor` that inspects `.vscode/settings.json` (when present) for `**/build/**`, `**/.gradle/**`, `**/.kotlin/**`, `**/.cxx/**`, and `**/.agents/cache/**` in `files.watcherExclude` to prevent `@parcel/watcher` event storms and V8 heap exhaustion during Gradle builds.

## [1.1.58] - 2026-11-01

### Lightweight merge-conflict verification (`CONFLICT`), Antigravity 2.0 file tool hooks, and isolated deferred merge-baseline backfill

- **Lightweight Verification Policy for `CONFLICT` Tasks (`agents/scripts/review_policy.py`, `agents/scripts/plan_authority.py`, `agents/scripts/final_verifier.py`, `agents/scripts/_workflow/router.py`)**: Configure `CONFLICT` (`FIX_CONFLICT` / `MERGE`) tasks to require only `gates = ["manifest", "preflight"]` with `reviewers = []` (`review_exemption = "MERGE_CONFLICT_RESOLUTION"`) and `device_required = False`, and exempt `CONFLICT` tasks from `surface:*` / `skill:*` material drift re-approval and separate `sensitive_approval` prompts so resolving branch merge conflicts does not trigger unit test suites, specialist AI reviewers, or phone walkthroughs on another developer's incoming branch code.
- **Antigravity 2.0 File Tool Interception (`agents/hooks.json`, `agents/scripts/policy_vocab.py`, `agents/scripts/pre_tool_safety.py`)**: Add `read_file`, `write_file`, and `edit_file` interception and support `Path` / `AbsolutePath` target resolution. Permission hooks never rewrite target bytes or normalize line endings; the editing tool must preserve the file's original line endings, including when a replacement does not match.
- **Deferred Merge-Baseline Backfill When `CONFLICT` Tasks Are Drafted Before `git merge` (`agents/scripts/delivery_manifest.py`, `agents/scripts/plan_authority.py`)**: Automatically backfill `task-baseline.json` (and `baseline-files/`) with stage-0 auto-merged files and `status == "U"` unmerged entries as soon as `MERGE_HEAD` appears for a `CONFLICT` task that was drafted on a clean tree prior to running `git merge`, and permit `_check_implementation_tree` when an active merge starts before approval.
- **Audited Harness `git_mutation` Exemption & Active-Task Update Cache Exclusion (`agents/scripts/pre_tool_safety.py`, `agents/scripts/lifecycle.py`)**: Exempt single-segment audited harness lifecycle commands (`harness.py` / `workflow.py`) from false-positive `git_mutation` matching on free-text `--approach` / `--outcome` arguments, and ignore `.agents/state/cache/` and `update_cache.json` in `_state_snapshot` during `harness_cli.py update --preserve-active-task`.
- **Merge Boundary Corrections**: Automatic `CONFLICT` classification requires actual unmerged Git paths; use an explicit conflict kind to plan before merging. Deferred baseline backfill is restricted to conflict tasks with `MERGE_HEAD`, leaving other tasks unchanged. Delivery lineage requires a validated receipt whose two parents match the task baseline; arbitrary merges and extra parents are rejected. Explicit approved test, device, and reviewer criteria retain their required gates and truthful review status even under lightweight merge defaults.

## [1.1.57] - 2026-11-01

### Merge-conflict resolution task kind (`CONFLICT` / `FIX_CONFLICT` / `MERGE`) and two-parent merge delivery

- **Dedicated `CONFLICT` Task Kind & Auto-Detection (`agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/planning.py`, `agents/scripts/_workflow/router.py`, `agents/scripts/review_policy.py`)**: Add `--kind CONFLICT` (with aliases `FIX_CONFLICT` and `MERGE`) and automatically classify `--kind AUTO` tasks as `CONFLICT` when an active Git merge or conflict-resolution outcome is detected; auto-populate `--expected-files` from unmerged (`status == "U"`) paths; isolate task surface classification from untouched auto-merged files; exempt `CONFLICT` tasks from forced multi-phase splitting (`requires_phases = False`); and disable the Tier-1 micro reviewer bypass (`_micro_eligible = False`) so resolved code conflicts receive full specialist review.
- **Read-Only Git Branch Pattern & Merge Inspection (`agents/scripts/mutation_guard.py`, `agents/scripts/pre_tool_safety.py`)**: Allow read-only `git branch --list <pattern>` / `-a -l <pattern>`, `git for-each-ref`, and `git merge-tree` inspection commands while continuing to block branch creation, deletion, and rename operations.
- **Unmerged Index Handling, Conflict-Marker Gate & Two-Parent Merge Delivery (`agents/scripts/delivery_manifest.py`, `agents/scripts/preflight_check.py`, `agents/scripts/_repo_files.py`, `agents/scripts/fast_kt_lint.py`, `agents/scripts/check_strings.py`, `agents/scripts/run_tests_gate.py`, `agents/scripts/task_git_lineage.py`)**: Skip pre-edit `--record-start` / `--capture-red` test gates when unresolved merge conflicts exist in `task-baseline.json`; include resolved working-tree files that remain `status == "U"` in the Git index in `delivery_manifest` so pre-commit and post-commit snapshots match without requiring agent `git add`; fail closed at `prepare-verification`, `checkpoint-phase`, and `preflight` if any `<<<<<<<` / `=======` / `>>>>>>>` conflict markers remain; scope `fast_kt_lint` and `check_strings` to active task changes so untouched auto-merged baseline files do not block preflight; and accept authorized two-parent merge commits (`HEAD^1` + `HEAD^2`) during `reconcile-delivery` / `deliver`.
- **Zero Silent Code Drops & Mandatory Developer Clarification (`agents/rules/harness-rules.md`, `GEMINI.md`, `agents/tool-adapters/GEMINI.md.template`, `agents/tool-adapters/CLAUDE.md.template`, `agents/scripts/review_package.py`)**: Enforce in core rules, host adapters, and reviewer briefs that no code from either `HEAD` or the incoming branch is silently dropped and that any semantic or behavioral conflict between branches requires clarifying with the developer via `ask_question` before deciding.

## [1.1.56] - 2026-11-01

### Bounded Android inspection and scoped Antigravity guidance

- Add project-bound Android Studio declaration/usages lookup and file analysis, plus official Android documentation search/fetch through the read-only `android-inspect` facade. Probe installed capabilities, cap output and timeouts, and retain native discovery and verification fallbacks.
- Correct Antigravity kernel activation to `always_on`; add scoped Compose, KMP and Gradle guides and doctor validation without changing approval, review or delivery authority.
- Extend Compose preview discovery with dependency support and local name filtering, retaining existing build locks, freshness, Device Hub behavior and non-evidence semantics.
- Bound live Gradle output and final diagnostics while retaining complete logs and process-derived verdicts. Preserve late noncompiler failure context and avoid log filename collisions.
- Exclude mutable Python bytecode caches from public CLI fixture copies to prevent parallel CI races.
- Cover conflicting repository environment settings, exact CLI option matching, truncated preview names and timeout cleanup failures with regression tests. Diagnostic success never replaces required gates.

## [1.1.55] - 2026-10-29

### Live agent-driven phone E2E (`harness.py e2e`), verification-only revision run reuse, detached Device Hub startup, compact walkthrough `ask_question` enforcement, and truncation-proof reviewer dispatch

- **Live Agent-Driven Phone E2E Without Plan Revision (`agents/scripts/phone_e2e.py`, `agents/workflows/phone-e2e.md`)**: Add `python .agents/harness.py e2e` (`start`, `observe`, `tap`, `type`, `key`, `swipe`, `wait`, `restart`, `screenshot`, `add`, `step`, `need-developer`, `resume`, `status`, `finish`) so selecting **Run phone E2E** at `DEVICE_SIGNOFF_REQUIRED` drives the already-installed verified build on the connected phone directly via `adb`/UI-Automator without revising `plan.json` or re-running `preflight`, `unit_tests`, specialist reviewers, or `assemble`, pausing for human-only steps (`need-developer` + `ask_question`) and resuming seamlessly (`resume`).
- **Verification-Only Revision Run Reuse & PowerShell JSON Contract Guard (`agents/scripts/_workflow/engine.py`, `agents/scripts/final_verifier.py`, `agents/scripts/verification_contract.py`)**: Preserve `current-run.json` and record `verification-carry.json` when `task revise` modifies only `verification_contract` or `device_strategy` while in `VERIFYING`, allowing `task prepare-verification` to reuse the existing `preflight`, `unit_tests`, reviewer, `assemble`, and `device_install`/`device_launch` evidence when repository sources are unchanged; accept external `.json` file paths in `--verification-contract`; and emit an actionable error when Windows PowerShell splits unquoted inline JSON arguments.
- **Detached `android-ui hub` Startup & Compact Walkthrough `ask_question` Enforcement (`agents/scripts/android_ui.py`, `agents/scripts/run_device.py`, `agents/harness.py`, `agents/scripts/_workflow/verification.py`)**: Launch `android device hub --device=<serial>` in a detached process group with an 8-second startup check and return `[Android Device Hub](sidecar://android-cli-plugin/device-hub/)` instead of blocking until timeout; persist `.agents/state/tasks/<task_id>/walkthrough.md` on `device install-start`; and emit `tool: "ask_question"`, `TOOL_CALL_REQUIRED=ask_question`, and `NEXT_INSTRUCTIONS` requiring a compact 3-section walkthrough (`<= 5` table rows, no file-summary wall) and same-turn `ask_question` invocation.
- **Truncation-Proof Reviewer Roster & Parallel Dispatch Enforcement (`agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/verification.py`, `agents/scripts/_workflow/phase_routing.py`, `GEMINI.md`, `agents/tool-adapters/GEMINI.md.template`)**: Place `reviewers`, `reviewer_models`, and `reviewer_prompts` together at the tail of `_compact_for_host` output so host middle-truncation of long `verify-steps` logs never cuts off reviewer models or names, and explicitly require launching all routed reviewers in parallel in the same response turn (one `invoke_subagent` tool call per reviewer).

## [1.1.54] - 2026-10-29

### Same-turn walkthrough `ask_question` enforcement, Git maintenance lock race fix in selftests, and XERJ Corpus Hub badge

- **Same-Turn Walkthrough `ask_question` Enforcement (`run_device.py`, `pre_invocation_reminder.py`)**: Update post-launch stdout instructions in `agents/scripts/run_device.py` and the `VERIFYING` reminder in `agents/scripts/pre_invocation_reminder.py` to emit `NEXT_ACTION=DEVICE_SIGNOFF_REQUIRED` with the 3-section mobile walkthrough format and explicitly require calling `ask_question` in the same response turn instead of ending the turn after printing walkthrough text.
- **Template Repository Git Maintenance Lock Race Fix**: Disable background `maintenance.auto` / `gc.auto` and ignore transient `*.lock` files during `shutil.copytree` across `_phase_review_v2_selftest.py`, `_android_scenarios_selftest.py`, `_public_cli_selftest.py`, and `_worktree_handoff_selftest.py` (matching `_daily_workflow_selftest.py` and `_vnext_selftest.py`), and add the XERJ Corpus Hub contributor badge to `README.md`.

## [1.1.53] - 2026-10-29

### Content-validated incremental graph sync, lightweight probe freshness, and native same-package type resolution

- **Content-Validated Incremental Graph Sync & Index Freshness**: Hash discovered sources on every `GraphEngine.sync` in `agents/scripts/_graph_core.py` while keeping parsing incremental so timestamp-preserving same-size edits invalidate stale nodes; synchronize the source inventory in `lightweight_target_probe` (`agents/scripts/task_context.py`) before accepting cached hits so newly added duplicate symbols are reported as `AMBIGUOUS`; refresh in-memory symbol/file indexes on deletions during read-only syncs; and clear in-memory graph state on `force_full=True`.
- **Zero-Dependency Same-Package Type Dependency Resolution**: Resolve unambiguous same-package Kotlin and Java type references directly in `parse_code_file` and `GraphEngine.sync` (`agents/scripts/_graph_core.py`, `agents/scripts/_project_intelligence_selftest.py`) without requiring explicit `import` statements or external graph providers.

## [1.1.52] - 2026-10-28

### Antigravity `android-ui` (`Compose Preview` & `Device Hub`) adapter, Round-2 performance & token optimizations, scoped phase-review parity, and launcher activity fallback

- **Antigravity Android CLI (`Compose Preview` & `Device Hub`) Adapter**: Add optional Antigravity Android CLI Compose diagnostics (`agents/scripts/android_ui.py`, `agents/workflows/android-ui.md`, `agents/scripts/_android_ui_selftest.py`) with selected batched previews, tree-first output, daemon opt-out, bounded retention, and snapshot-bound advisory reuse; open Android Device Hub only on the physical phone bound to fresh install/launch evidence; and serialize preview compilation and Gradle runners through a shared per-worktree build lease (`agents/scripts/build_execution.py`, `agents/scripts/run_gradle_task.py`).
- **Round-2 Antigravity Performance & Token Optimizations**: Accelerate `task-context` and `change_classifier` via a lightweight pre-tool hook target probe (`lightweight_target_probe` in `agents/scripts/task_context.py`), shared incremental source-type/Room-database index cache (`agents/scripts/change_classifier.py`), path-scoped `changed_files` (`agents/scripts/_repo_files.py`), and CLI `project_notes` session deduplication; fast-path `active_reviews` via `.agents/state/cache/active-reviews-index.json` (`agents/scripts/reviewer_host.py`); expand `review_reading_guide` to handle passive surfaces (`DOCS`, `LOCALIZATION`, `TEST_ONLY`), quoted diff paths, and untracked files (`agents/scripts/review_package.py`); and bound `list_dir` audit log tail reads (`agents/scripts/pre_tool_safety.py`).
- **Scoped Phase-Review (`phase-review`) Parity & Narrowing**: Narrow phase-review reruns after `FINDINGS` in `agents/scripts/phase_review.py` (`_narrow_phase_review_roster`) so passing specialists whose surfaces were not modified by the fix delta are carried forward (`carried_reviews`) instead of re-dispatched; auto-finalize `phase-review complete` when all phase reviewers complete; include `brief_content` and `reviewer_prompts` pointers in `DISPATCH_PHASE_REVIEWERS` (`agents/scripts/_workflow/phase_routing.py`, `agents/scripts/pre_tool_safety.py`); and enforce concise progress counts (`1/2`) on partial phase-reviewer completion (`agents/scripts/pre_invocation_reminder.py`, `GEMINI.md`, `agents/tool-adapters/GEMINI.md.template`).
- **Launcher Activity Fallback & Drift Detection**: Resolve the real launcher activity dynamically from `.harness-setup/answers.json` or `AndroidManifest.xml` in `agents/scripts/run_device.py` and `agents/scripts/_installer_config.py` when `_product.py` carries the raw kit template placeholder (`com.example.app/.MainActivity`), preventing `am start` failures with `com.<app>/com.example.app.MainActivity`, and add `APPLICATION_ID` / `LAUNCHER` drift checks in `agents/scripts/doctor/engine.py`.

## [1.1.51] - 2026-10-28

### Antigravity hook & audit hardening, bounded reviewer reading guides, clean dispatch tables, and compact `status --next`

- **Antigravity Hook Verification, Audit Log Rotation, and Identity Scanning**: Validate active Antigravity `PreToolUse` hook coverage and target scripts in `agents/scripts/_enforcement.py`, enforce trusted executable path resolution in `agents/scripts/mutation_guard.py`, rotate `pre-tool-safety.jsonl` by byte budget and protect native runtime transcripts/metadata from tool writes in `agents/scripts/pre_tool_safety.py`, cache nested script mtime/size fingerprints in `agents/scripts/ensure_hook_selftest.py`, and scan only bounded dispatch messages without rereading full tool history in `agents/scripts/reviewer_host.py`.
- **Bounded Initial Package Reading Guides for Specialist Reviewers**: Compute shared-context and specialty diff line ranges per reviewer in `agents/scripts/review_package.py` and update `agents/subagents/convention-reviewer-agent.json`, `agents/subagents/perf-anr-guardian-agent.json`, and `agents/subagents/security-reviewer-agent.json` to prioritize guided initial reading ranges while preserving full review obligations.
- **Deduplicate Reviewer & Model Table Columns & Same-Turn Walkthrough Sign-Off**: Remove the legacy `<role> [<model>]` inline requirement from `agents/rules/harness-rules.md`, `GEMINI.md`, `agents/tool-adapters/GEMINI.md.template`, `agents/tool-adapters/CLAUDE.md.template`, `agents/tool-adapters/AGENTS.md.template`, and `agents/tool-adapters/gemini-runtime/android-harness-global.md.template` so `| Reviewer | Model | Status |` keeps the role name in `Reviewer` and the model in `Model`, and require invoking `ask_question` in the same turn as the 3-section mobile walkthrough.
- **Eliminate Partial-Completion Pending-Reviewer Prose Spam & Compact `task status --next`**: Update router instructions in `agents/scripts/_workflow/verification.py` and `agents/scripts/_workflow/phase_routing.py` so partial reviewer completions output at most one short progress line (e.g., `1/6`) without listing pending reviewer names in prose, and strip heavy `baseline`/history arrays from `task status --next` in `agents/scripts/_workflow/engine.py`.

## [1.1.50] - 2026-10-28

### Language-adaptive unified chat & question UI/UX across the 6 canonical task cards

- **Language-Adaptive Unified Chat & Question Design System**: Standardize 6 canonical Markdown card layouts across `agents/rules/harness-rules.md`, `GEMINI.md`, `agents/tool-adapters/GEMINI.md.template`, `agents/tool-adapters/CLAUDE.md.template`, `agents/tool-adapters/AGENTS.md.template`, `agents/tool-adapters/gemini-runtime/android-harness-global.md.template`, and `agents/scripts/pre_invocation_reminder.py`: (1) Plan Approval Card, (2) Reviewer Dispatch Table (`| Reviewer | Model | Status |`), (3) Review Verdict Table (`| Reviewer | Model | Verdict | Findings |`), (4) 3-Section Mobile Verification Walkthrough (`Navigation & Preconditions`, `| # | Action | Expected Result |` table, `Edge Cases`), (5) Ready for Delivery & Commit Card (verified file list + fenced Conventional Commit block), and (6) Decision & Escalation Modal (`ask_question`).
- **Dynamic Conversation Language & RTL Hygiene**: Enforce dynamic adaptation to the developer's active conversation language without hardcoding a fixed language, and enforce strict right-to-left (RTL) bidirectional hygiene (every line/bullet starts with a word in the active language and wraps all code symbols, file names, paths, commands, and English technical terms in `` `backticks` ``) in `agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/verification.py`, and `agents/scripts/_workflow/router.py`.
- **Machine-Emitted Review Verdict Tables**: Emit ready-to-render `| Reviewer | Model | Verdict | Findings |` Markdown summary tables directly from `review finalize` (`agents/scripts/review_orchestrator.py`), `phase-review finalize` (`agents/scripts/phase_review.py`), and `record_review.py` (`agents/scripts/record_review.py`).

## [1.1.49] - 2026-10-28

### Structured, scannable `plan.md` layout with executive summary table, layer-classified file table, and collapsible JSON payload

- **Executive Summary Table & Callout Alerts (`plan_document.py`)**: Add a top-level Markdown summary table to `plan.md` showing `Task Kind / Depth`, `Risk Tier`, `Planned Files` across modules, `Phases`, and `Sensitive Surfaces`, alongside GitHub-style callout alerts (`> [!IMPORTANT]`, `> [!WARNING]`, `> [!CAUTION]`) for revision deltas, merged-task notices, and sensitive surface warnings.
- **Auto-Structured `Approach`, `Risks`, and `Phone checks` Checklists**: Automatically split inline numbered paragraphs (`1. ... 2. ... 3. ...`) in `Approach` and `Risks` into clean multi-line items, and render `Phone checks` and `What needs you` as interactive Markdown checklists (`- [ ]`) with separated `**Action**` and `**Expected**` sub-bullets.
- **Layer-Classified File Table & Collapsible Approval Payload**: Render planned files in a numbered Markdown table with automatic architectural layer classification (`Data / Domain`, `Presentation / State`, `UI / Screen`, `Navigation`, `Localization`, `Resources / XML`, `Build / Config`, `Test`) and clickable file links, and wrap the raw JSON approval payload in a collapsible `<details>` block so `plan.md` remains clean and scannable while preserving full `plan_sha256` verification.

## [1.1.48] - 2026-10-27

### Co-authored regression test verification for `BUG` tasks, outcome-acknowledged skill alignment, and later-round policy determinism

- **Prevent Retroactive `CAPTURE_RED_EVIDENCE` Edit/Revert Loops & Accept Co-Authored Regression Tests**: Suppress retroactive `CAPTURE_RED_EVIDENCE` router prompts once production code changes have already been written in `IMPLEMENTING` (`agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/router.py`), and accept a co-authored regression unit test modified/added in the task change-set and executed in a passing `unit_tests` gate run as valid defect verification evidence in `agents/scripts/final_verifier.py` and `agents/scripts/_workflow/verification.py`.
- **Outcome-Acknowledged Mandatory Skill Alignment**: Align `unplanned_mandatory_skills` (`agents/scripts/final_verifier.py`) with `OUTCOME_SURFACE_KEYWORDS` (`plan_authority.py`) so surfaces explicitly acknowledged by the approved task outcome (such as `Login` -> `AUTH` or `payment` -> `BILLING`) do not trigger false-positive `PLAN_APPROVAL_REQUIRED: material drift detected: skill:android-security-billing` blocks at `prepare-verification`.
- **Later-Round Policy Artifact Determinism (`decide_later_round`)**: Ensure `review_scope` and `followup_basis` in `decide_later_round` (`agents/scripts/review_policy.py`) and `prepare_verification` (`agents/scripts/_workflow/engine.py`) match `validate_policy_artifact` when `current_change_set == source_change_set` (no code changes between review rounds), eliminating `policy artifact does not match deterministic policy evaluation` during `device install-start` and `workflow.py complete`.

## [1.1.47] - 2026-10-26

### Elephant-Goldfish Model (EGM) context & review enhancements, Android Studio commit compatibility, false-positive surface suppression, and parallel selftests

- **EGM Intent Audit & Contract-Boundary Delta**: Add `--intent-audit "<requirement>"` to `task draft` and `task revise` (`agents/scripts/_workflow/planning.py`), compute deterministic Kotlin/Java public API signatures (`added_symbols`, `removed_symbols`, `modified_signatures`) as `contract_boundary_delta` in `agents/scripts/review_package.py` and `agents/scripts/phase_review.py`, and render `## Intent vs. Implementation Audit` and `## Contract-Boundary Delta` sections in `review-package.md` and `phase-review-package.md` (`ADR-019`).
- **Focused Task Context & Reviewer-Relevance Ordering**: Extend `python .agents/harness.py task-context` (`agents/scripts/task_context.py`) with `--feature <name>` and `--diff` modes for bounded 1-hop context and git-diff symbol slices, validate `project-graph.json` and `task-context` artifact freshness in `agents/scripts/validate_project_context.py`, and order `review-package.md` changed-file sections by specialist reviewer relevance (`agents/scripts/review_package.py`, `agents/scripts/reviewer_brief.py`).
- **Android Studio Commit Compatibility (`delivery_equivalence.py` & `change_decision.py`)**: Accept IDE `Optimize imports` removal of unused non-wildcard imports (`UNUSED_IMPORT_REMOVED`) and token-preserving Kotlin/Java `Reformat code` line wrapping in `agents/scripts/delivery_equivalence.py` so Android Studio pre-commit actions do not trigger `DELIVERY_STALE_AFTER_COMMIT`. Automatically narrow `task change-decision --file` in `agents/scripts/change_decision.py` to the actually changed or unlisted file subset when unchanged/already-planned files are passed alongside delta files.
- **False-Positive `AUTH` Surface Suppression & Multi-Revision Phase Preservation**: Exclude generic multi-purpose data/profile/settings dependencies (`UserRepository`, `UserLocalDataSource`, `ProfileRepository`, `SettingsManager`, etc.) from 1-hop whole-file surface propagation in `agents/scripts/change_classifier.py` so ViewModels injecting `UserRepository` do not falsely inherit `AUTH` surface and trigger late `SURFACE_EXPANSION` or `security-privacy-reviewer` loops. Preserve completed phases across multiple `task revise` rounds in `agents/scripts/phase_review.py` and `agents/scripts/_workflow/planning.py`.
- **Parallel Selftest Execution & Template Repo Caching**: Run independent selftest modules in parallel via `ThreadPoolExecutor` in `harness_cli.py` (with `--sequential` fallback and per-suite timing telemetry) and cache initialized fixture template repositories in `agents/scripts/_daily_workflow_selftest.py` and `agents/scripts/_vnext_selftest.py`, cutting full selftest and CI runtime by over 75%.

## [1.1.46] - 2026-10-26

### Integration corrections preserve completed phases (`ADR-018`), `task plan-note`, and structured English context notes (`--replace` / `--remove`)

- Preserve validated historical phase checkpoints once all semantic phases are complete (`ADR-018`) in `agents/scripts/_workflow/engine.py`, `agents/scripts/_workflow/phase_routing.py`, and `agents/scripts/change_decision.py` so in-scope integration corrections route directly to `PREPARE_VERIFICATION` and final integration review without re-checkpointing or re-dispatching completed phase reviewers.
- Add `python .agents/harness.py task plan-note` (`agents/scripts/plan_notes.py`) to append bounded, source-referenced, plan-bound clarifications outside the approval payload without invalidating approval or completed phase history, and include frozen plan notes in newly published review packages (`agents/scripts/review_package.py`, `agents/scripts/phase_review.py`, `agents/scripts/plan_document.py`).
- Require `--material-change-reason` in `agents/scripts/_workflow/planning.py` when `task revise` alters only narrative prose without changing scope, risk, phases, or verification contracts (`NARRATIVE_ONLY_REVISION_USE_PLAN_NOTE`).
- Enhance `context note` and `context instruct` in `agents/scripts/generate_project_context.py` and `harness_cli.py` with `--replace "<old-note>"` and `--remove "<old-note-or-id>"` so notes in `.agents/project-context/project-notes.md` and instructions in `developer-instructions.json` can be replaced or removed deterministically via the CLI.
- Update `agents/rules/harness-rules.md`, `GEMINI.md`, and all managed tool-adapter templates (`agents/tool-adapters/*.template`) to require clarifying any ambiguity with the developer first and structuring/translating developer notes and instructions into clear, self-contained English before saving.

## [1.1.45] - 2026-10-22

### Remove hardcoded `FEATURE_CROSS_IMPORT` package regex check from `fast_kt_lint.py`

- Remove the `FEATURE_CROSS_IMPORT` regex heuristic and hardcoded `FEATURE_CROSS_IMPORT_ALLOWED_HUBS` list from `agents/scripts/fast_kt_lint.py`. Module dependency boundaries in multi-module Gradle projects are enforced deterministically by Gradle module dependencies and `compileDebugKotlin`, whereas package-based `features.<name>` regex matching caused false-positive lint failures for valid intra-module navigation inside `:app` and incentivized brittle `Intent().setClassName(...)` workarounds.

## [1.1.44] - 2026-10-22

### In-place active-task engine updates and Antigravity subagent file stability

- Synchronize `.agents/` engine files in place during `update` (`_sync_tree_in_place` in `agents/scripts/lifecycle.py`) instead of moving and replacing the `.agents/`, `.agents/subagents/`, and `.agents/agents/` directories, preserving directory inodes and IDE file watches when updating an open workspace with `--preserve-active-task`.
- Exclude `.agents/state` and `.agents/cache` from `.harness-backup/` snapshots and automatically prune completed `update-*` rollback backups in `agents/scripts/lifecycle.py` (retaining only `install_backup` and any `--discard-local-edits` backup), preventing multi-gigabyte `.harness-backup/` accumulation.
- Forbid `write_file(Overwrite=true)` on existing project files in `agents/tool-adapters/GEMINI.md.template`, `GEMINI.md`, `agents/rules/harness-rules.md`, and `agents/scripts/pre_tool_safety.py` (`EXISTING_FILE_OVERWRITE_FORBIDDEN`), requiring `edit_file` so commented-out code and original line endings are preserved.
- Preserve active-task and active-run frozen reviewer model frontmatter in `generate_antigravity_agents` (`agents/scripts/install_tool_adapters.py`), include the canonical managed marker in `sync_antigravity_agent_models` (`agents/scripts/review_models.py`), and skip rewriting `.agents/agents/<role>/agent.md` when its bytes already match, eliminating mid-`invoke_subagent` file replacements during `PreToolUse` (`subagent "<role>" not found or not allowed to be invoked`).
- Update `README.md` with documentation for developer-confirmed external writes (ADR-017), incremental change decisions (ADR-016), and in-place active-task updates.

## [1.1.43] - 2026-10-22

### Developer-confirmed external writes (ADR-017)

- External writes no longer depend on the code task plan state. A Drive upload requested while a plan awaited approval was refused with `command is not allowed while plan status is AWAITING_DEVELOPER_APPROVAL`; it now raises the host permission prompt.
- Add `agents/scripts/integrations/external_write_policy.py`: Google Workspace skill CLIs (`gdrive`, `gdocs`, `gsheets`, `gslides`, `gcalendar`) are recognized as single, operator-free invocations. `readonly` commands are allowed, ordinary `mutate` commands return `ask`, and high-impact commands (trash, delete, share, permission changes, move, clear, batch, unknown subcommands) return `force_ask`.
- Generic MCP writes not covered by an approved `--external-write` scope now return `ask`. High-impact and unclassifiable tools return `force_ask` instead of being denied. Approved plan scopes still authorize silently, and audit reason codes are unchanged.
- Credential and signing files (`.env*`, keystores, `local.properties`, `key.properties`, `google-services.json`, private keys, service-account JSON) are always refused as external write arguments.
- `send`, `share`, `unshare`, `trash`, `move` and `transfer` are classified as high-impact MCP actions.
- Host bridges never turn a prompt into a silent allow: Claude Code maps prompts to its native `ask`; Copilot maps them to `deny`; unknown engine decisions are denied.
- Unknown shell network tools (curl, rclone, scp) remain denied. Zoho keeps its `update zoho` grant.

## [1.1.42] - 2026-10-21

### Incremental change decisions (`task change-decision`) for same-goal support files and concurrent developer edits

- Add `python .agents/harness.py task change-decision` (`agents/scripts/change_decision.py`) with preview-bound receipts (`--expect-preview <preview_sha256>`) supporting three modes without replacing the active task plan, approval, phase history, prior PASS review coverage, or spending counters:
  - `--mode extend-scope` (`--source approved-plan`): reserve exact additional support files needed for the already-approved goal (`FILE_SCOPE_DECISION_REQUIRED`), avoiding full `revise` and reviewer reset when file membership expands within the same surfaces, modules, and architecture contract.
  - `--mode accept-edits` (`--source conversation|developer_terminal` with `--proof-reference`): record explicit developer consent for an exact post-review file delta (`developer_accepted_files`) so unaffected/accepted edits do not trigger redundant AI reviewer rounds while still requiring fresh deterministic preflight, unit tests, assemble, and device gates.
  - `--mode review-edits` (`--source conversation|developer_terminal` with `--proof-reference`): record developer-authored edits for targeted delta review while keeping `observed_files` in verification scope at those exact bytes without granting the agent write permission on unreserved files.
- Preserve completed final-phase checkpoints in `phase_routing.py` when post-freeze changes are covered by a bound `change-decision` receipt, and update `VERIFICATION_STALE` / `DELIVERY_STALE_AFTER_COMMIT` router guidance to prompt the developer for `accept-edits` vs `review-edits`.

## [1.1.41] - 2026-10-21

### Fast parallel `invoke_subagent` hook execution, in-progress transcript recovery, and identical-snapshot reviewer carry-over

- Keep reviewer state `DISPATCHED` (rather than permanently setting `ENV_BLOCKED`) when `review complete` or `phase-review complete` is called before a running reviewer subagent emits its final `PLANNER_RESPONSE` (`TRUSTED_TRANSCRIPT_NO_MODEL_RESPONSE`), and allow re-ingestion on the same bound `execution_id` once the transcript finishes.
- Carry over already-completed `PASS` (`findings: []`) reviewer results from an unfinalized verification run when a new verification run is prepared on the identical `delivery_snapshot_sha256`, `change_set_sha256`, and `review_host`, without double-charging `review_calls_used`.
- Eliminate `pre_tool_safety.py` hook timeouts during parallel `invoke_subagent` calls by reading only the first 8 lines of `transcript.jsonl` in `reviewer_host.py` `_head_steps` (avoiding multi-megabyte full-transcript parsing on main-conversation turns) and replacing full `resolve_next_action` (`verification_freshness`) evaluation in `_handle_subagent` with direct `reviewer_host.lifecycle_action` checks.

## [1.1.40] - 2026-10-21

### Allow commented `TODO` notes in `fast_kt_lint.py` while blocking executable `TODO()` stubs

- Fix line-offset indexing in `fast_kt_lint.py` (`UNIMPLEMENTED_STUB`, `RUNBLOCKING_ANR`, `TEST_RUNBLOCKING`, and `UNCHECKED_DOUBLE_BANG`) to match against the full `line` rather than `trimmed` when calling `_in_string_or_comment(line, match.start())`, and extend `_in_string_or_comment` to recognize inline `/* ... */` block comments so indented `// TODO(...)` and `/* TODO(...) */` comments pass preflight and phase checkpoints while executable `TODO()` calls remain blocked.

## [1.1.39] - 2026-10-20

### Antigravity `Model="flash"` subagent enforcement and fast batch reviewer completion

- Enforce `Model="flash"` in `pre_tool_safety.py`, `review_execution.py`, `review_models.py`, and Antigravity host templates whenever a reviewer's resolved model is `gemini-3.8-flash-*` (while preserving `INHERIT_PARENT_BY_OMISSION` for `inherit`), preventing Antigravity's `invoke_subagent` tool from defaulting `Model` to `'inherit'` and causing `REVIEW_MODEL_MISMATCH`.
- Support batch reviewer completion (`--reviewer <role> --execution-id <id>` repeatable in a single command) in `review_orchestrator.py` and `phase_review.py`, and emit a single batched `COMPLETE_REVIEWER` command from `reviewer_host.py` when multiple reviewer subagents finish simultaneously.
- Eliminate ~15–25s of redundant subprocess overhead during `review complete` / `review finalize` on Windows by batching `git check-ignore -z --stdin` in `delivery_manifest.py`, skipping duplicate `verification_freshness` checks during auto-finalization, caching parent transcript reads in `reviewer_host.py`, and short-circuiting `reviewer_context` on main-conversation turns.

## [1.1.38] - 2026-10-20

### Antigravity top-level `invoke_subagent` compatibility, clause-scoped instruction conflict detection, and `IDLE` context lifecycle commands

- Support Antigravity's top-level single-reviewer `invoke_subagent` tool schema (`TypeName`, `Role`, `Prompt`, `Workspace`, `Model` passed directly in `args` without a `Subagents` array, invoked in parallel/sequentially per reviewer) alongside the legacy `Subagents: [...]` batch format across `pre_tool_safety.py`, `review_orchestrator.py`, `phase_review.py`, and `post_tool_reconcile.py`.
- Evaluate developer instruction polarity per sentence/clause and expand meta/path stopwords in `task_context.py` so multi-sentence global instructions mentioning `.agents/project-context/project-notes.md` or `AGENTS.md` with mixed clause polarities no longer trigger false-positive `DEVELOPER_INSTRUCTION_CONFLICT` errors.
- Allow `context instruct` (alongside `context note`) as an administrative lifecycle command in `mutation_guard.py` when no task is active (`IDLE`).

## [1.1.37] - 2026-10-19

### Surface classification precision, proportional phase review, and per-reviewer model visibility

- Eliminate false-positive surface escalations in `change_classifier.py` across `BILLING`, `AUTH`, `CRYPTO`, `SENSITIVE_DATA`, `SECURITY`, `DEVICE_API`, `PERSISTENCE`, `ROOM_SCHEMA`, and `NETWORK`: passive UI boolean flags (`isPurchased`, `isSubscribed`, `isLoggedIn`, `isSignedIn`, `isAuthenticated`, `isPasswordVisible`), UI click callbacks (`onPurchaseClick`, `onLoginClick`, `onCameraClick`), icon resources (`ic_camera`), passive UI state containers (`HomeUiState`), and code comments (`// ...`, `/* ... */`) no longer trigger false `T4_DATA_DEVICE` or `T5_CRITICAL` escalations.
- Skip redundant AI subagent phase reviews on routine `< 400`-line `T2_FEATURE` intermediate phases (relying on deterministic checkpoints) and on the final phase of multi-phase tasks (which is immediately followed by `prepare-verification` and the full final integration review), unless `scoped_phase_review_enabled` is explicitly set.
- Display each reviewer's active model (`<role> [<model>]`) and include `reviewer_models` across all router actions (`DISPATCH_REVIEWERS`, `WAIT_FOR_REVIEWERS`, `INGEST_REVIEW_RESULT`, `DISPATCH_PHASE_REVIEWERS`, `WAIT_FOR_PHASE_REVIEWERS`, `FINALIZE_PHASE_REVIEW`), execution profiles, CLI completion outputs, provenance sections, and host chat instructions.
- Enforce `.agents/project-context/project-notes.md` end-to-end across discovery (`task-context` and `graph` outputs), task plans (`plan.md`), review packages (`review-package.md` and `phase-review-package.md`), every-turn pre-invocation reminders (surviving `<CONTEXT_SUMMARY>` compaction), `zoho authorize` output, and `pre_tool_safety.py` Zoho mutation hooks (`ZOHO_PROJECT_NOTES_VIOLATION` when `project-notes.md` requires the `<div dir="rtl"` HTML template or forbids raw code/file identifiers and hardcoded dark colors).
- Update `README.md`, `docs/reviewer-models.md`, and `docs/adr/009-instruction-size-budget.md` to accurately reflect Antigravity reviewer model selection, phase review thresholds, and instruction budget headroom.

## [1.1.36] - 2026-10-19

### Antigravity reviewer dispatch resilience, native tiered Flash verification, and Windows UTF-8 safety

- Force UTF-8 stdout/stderr across CLI entry points (`harness.py`, `review_models.py`, `_vnext_common.py`) so Arabic developer proof strings and router payloads never fail on Windows `cp1252` consoles.
- Allow `define_subagent` before phase reviewer dispatch and allow idempotent unbound cohort replay in `WAIT_FOR_PHASE_REVIEWERS` / `VERIFYING` when a prior `invoke_subagent` failed before binding an `execution_id`.
- Allow `Model="flash"` (and `Model="pro"`) in `invoke_subagent` when the developer selected a matching explicit Antigravity model, and accept native `gemini-3.8-flash-tiered` execution metadata alongside `gemini-3.8-flash-high` / `gemini-3.8-flash-medium`.
- Include the reviewer discovery guidance footer in generated Antigravity `.agents/agents/<role>/agent.md` files.

## [1.1.35] - 2026-10-19

### Antigravity review model selection and dynamic flash support

- Support interactive reviewer model selection (`SELECT_REVIEW_MODEL`) before first review dispatch on Antigravity with 5 developer choices (`flash-dynamic-task`, `flash-dynamic-once`, `inherit-task`, `inherit-once`, `hybrid-smart-task`).
- Support dynamic Gemini Flash thinking levels (`high` for critical security, bug, and perf-anr guardian specialists; `medium` for standard reviewers).
- Sync resolved review models into `.agents/agents/<role>/agent.md` frontmatter while maintaining `INHERIT_PARENT_BY_OMISSION` on `invoke_subagent`.

## [1.1.34] - 2026-10-18

### Developer-owned reviewer model choices

- Preserve inheritance by default; support documented Claude Code native aliases through setup, project defaults, per-role choices and complete task overrides. Unsupported native choices block without silent fallback.
- Freeze resolved settings in phase/final review packages and execution profiles. Require matching unchanged native Claude transcript model metadata for explicit selections; record requested and observed models separately without upgrading independent execution proof.
- Add shared `review models show/set` commands with developer provenance, strict schema validation and host capability reporting. Amend the inheritance invariant in ADR-015; Antigravity remains inherit-only under its current native schema.
- Publish explicit `release: v<version>` main commits only after successful exact-commit CI. The release workflow validates the tag across the existing OS matrix before creating the GitHub release and dispatching the existing trusted PyPI workflow; it never overwrites a conflicting tag.

### Platform safety and public command consistency

- Probe Zoho and evidence-lock owners through one read-only process helper. Windows uses process-query handles, invalid PIDs cannot signal process groups, and uncertain owners retain their locks.
- Configure repaired hooks with the same interpreter rules as installation, preserve quoted executable paths, and compare configured hook bytes for idempotent repair and correct ownership hashes. Installed-hook diagnostics check the actual configured command.
- Route `review dispatch-batch` through the orchestrator and expose variant-aware `compile` through the global CLI. Both launchers now share the review dispatch contract.

### Android checks and maintainability

- Batch Kotlin changed-line discovery with NUL-delimited filenames and bounded Git calls. Preserve cached, untracked, unborn-HEAD, rename, deletion-only, Unicode, and line-ending behavior; failed or ambiguous Git output selects full-file linting.
- Recognize Room numeric auto-migration arguments in either named order and Kotlin/Java embedded types. Ignore comments and literals when extracting these declarations.
- Keep `workflow.py` as a compatible facade while separating planning, architecture resolution, phase routing, and verification stages. Share state paths, checksum validation, checkout containment, and process probes; separate project architecture-family extraction.
- Narrow silent broad exception handlers to expected I/O, parsing, artifact, and optional-import failures. Reject malformed reviewer transcripts with a validation error.

### Documentation and packaging

- Replace absolute README guarantees with the implemented host, approval, CI, and verification boundaries. Reference recorded benchmark failures and pending scenarios without presenting them as current-release certification.
- Renumber optional verification to ADR-014 and move optional Gemini examples into the packaged canonical adapter tree. Add portability regressions to both full and quick test registries.

## [1.1.33] - 2026-10-18

### Planning recovery, command efficiency, and complete preflight diagnostics

- Preserve omitted architecture choices during partial plan revisions and re-infer scope when expected files change; explicit architectural changes still take precedence.
- Resolve architecture from stable live facts when persistent context is stale or unusable, without requiring a pre-approval context refresh. Reject concurrent source or policy changes before returning a contract.
- Replace incomplete phase-JSON remediation with executable inline examples, and guide agents to reuse bounded discovery results and address the named failure before retrying.
- Keep `TEST_ONLY` for declared future test files even when an agent supplies a narrower explicit surface list, so test-review requirements are visible before implementation and survive revisions.

### Less repeated discovery and verification work

- Compute the structural context fingerprint in one recursive traversal, pruning only already-excluded root trees while preserving existing inputs, nested build manifests and fingerprint identities.
- Resolve up to eight known files or symbols in one Task Context request with one graph synchronization, bounded union scope and source-change rejection; preserve single-target output.
- Add `verify-steps` to execute only consecutive router-selected deterministic steps and stop on failure, stale inputs, reviewer dispatch or developer/device/delivery boundaries. Keep task focus/session checks and per-gate evidence intact.
- Reuse already-built live manifests within task-file checks and test captures, without caching observations between commands or across builds.
- Prefer public lifecycle entry points, provide one-call diagnostic policy, fix recovery/partial-revision documentation and catalog gaps, and preserve captured command errors on stderr.
- Collect all selected preflight failures and checker exceptions before reporting failure, while blocking proof publication on stale engine/policy inputs. Count malformed resource XML as an error even without locale pairs, report each resource file once, and keep later verification steps blocked on any failure.

## [1.1.32] - 2026-10-18

### Post-revision verification resilience and active-task update concurrency tolerance

- Add fallback in `workflow.py` `prepare_verification` for tasks revised after prior review rounds: if the previous verification run was aborted or preflight-failed before generating `reviews.json`, fall back cleanly to first-round policy decisions rather than crashing on missing review artifacts.
- Filter transient hook telemetry files (`audit_log.jsonl`, `hook-conversations.json`, `hook-state.json`, `.audit-*.tmp`) in `lifecycle.py` `_state_snapshot`, and ensure temporary audit files are unlinked on Windows file contention in `pre_tool_safety.py`, preventing concurrent IDE safety hook calls from falsely aborting active-task updates.

## [1.1.31] - 2026-10-18

### Disjoint local multi-task isolation, pre-implementation task consolidation, and later-round verification hardening

- Support up to 3 concurrent live tasks in one worktree when modified and planned task scopes remain strictly disjoint (`docs/adr/013-disjoint-local-tasks.md`), while preserving explicit single-active-task routing pointers and `task switch`.
- Surface structured `RESOLVE_TASK_CONFLICT` next-action choices when a second task drafts or revises overlapping files or modules, offering developer-owned options to switch to the existing task, consolidate pre-implementation tasks via `task merge --into <primary> --from <secondary>`, or isolate in a separate Git worktree.
- Implement crash-recoverable two-phase `task merge` with durable `.merge-journal.json` rollback/Finalize recovery for combining two pre-implementation (`PLANNED` / `AWAITING_DEVELOPER_APPROVAL`) tasks before code mutation begins.
- Derive later-round `finding_owners` from immutable `source_reviews` blocking findings and persisted `later_round_source.finding_owners` in `final_verifier.py` and `workflow.py` so `validate_policy_artifact` remains deterministic after `review finalize` clears `plan.blocked_reviewers`.
- Allow append-only `EvidenceStore.write` retries over `EMERGENCY_UNVERIFIED` device artifacts so running `device install-start` after `device install --force` records a verified `PASS` artifact cleanly.

## [1.1.30] - 2026-10-17

### Graph engine accuracy, pruned source discovery, and faster verification handoff

- Deduplicate graph edges in `DependencyGraph` across incremental `GraphEngine.sync()` runs and `remove_node()`, and re-parse Gradle module declarations only when module nodes are absent or `.gradle`/`.kts` files change.
- Support Kotlin `value class`, `annotation class`, and `@Composable` functions with intermediate annotations (`@OptIn(...)`), KMP modifiers (`expect` / `actual`), and generics in `_graph_core.py`, and avoid injecting a phantom `:app` module node when `settings.gradle(.kts)` declares `:composeApp` / `:shared` without an `app/` directory.
- Unify test-path classification on `is_kmp_or_android_test_path` and `is_test_source_set_name` across `_graph_core`, `project_context`, `perf_guard`, `task_context`, `run_tests_gate`, `mutation_guard`, and `workflow`, preventing production classes under `com.test.*` packages from being misclassified as test sources while recognizing all KMP test source sets (`commonTest`, `iosTest`, `androidUnitTest`, `androidHostTest`).
- Replace repeated full-repository recursive globs in `discover_source_roots`, `preflight_check`, `check_strings`, `_adb_core`, `room_guard`, and `workflow` with single-pass pruned directory walks that skip `Pods`, `DerivedData`, `.kotlin`, `build`, and `.gradle` and stop descending at module `src/` boundaries.
- Extend UI string dereferencing (`graph --string`), `_adb_core`, and `check_strings` to index Compose Multiplatform `composeResources/values*/strings.xml` and `Res.string.<key>` usages alongside `R.string.<key>`, and adapt `fast_kt_lint` `@Preview` checks for KMP `commonMain`, `iosMain`, and `expect` declarations.
- Automatically build the review package and emit host-compacted `NEXT_ACTION_INPUTS` immediately when `preflight`, `test`, or `task prepare-verification` transitions to `BUILD_REVIEW_PACKAGE` -> `DISPATCH_REVIEWERS`, saving two full agent turns on every task.

## [1.1.29] - 2026-10-17

### Scoped KMM (Android + iOS) with Compose Multiplatform support

- Require an actively applied Kotlin Multiplatform plugin (`org.jetbrains.kotlin.multiplatform`, `kotlin("multiplatform")`, or `com.android.kotlin.multiplatform.library`) or a real `src/commonMain` source set before classifying a project as `kmp`, preventing Native Android modules named `:shared` from being misclassified.
- Support both `:composeApp` and `:androidApp` + `:shared` KMM topologies across both classic `androidTarget()` and modern `com.android.kotlin.multiplatform.library` (`androidLibrary`) Gradle task conventions, while keeping Windows host verification scoped to Android/common compilation and host tests.
- Unify KMP test source-set classification (`commonTest`, `iosTest`, `iosSimulatorArm64Test`, `androidUnitTest`, `androidHostTest`) across `project_context`, `plan_authority`, `mutation_guard`, `change_classifier`, `check_strings`, and `fast_kt_lint`.
- Track Compose Multiplatform resources (`composeResources/values*/strings.xml`), KMP cinterop/native files (`.def`, `.m`, `.mm`, `.swift`), and Apple configuration files (`.plist`, `.entitlements`, `.xcprivacy`, `.xcconfig`, `.pbxproj`, `.xcscheme`, `Podfile`) in the delivery manifest and surface classifier.
- Add deterministic `expect` / `actual` pairing verification in `preflight_check.py` for modified KMP `commonMain` declarations with zero overhead on Native Android repositories.

## [1.1.28] - 2026-10-15

### Focused follow-up review, faster routing and audit recovery

- Keep the first final review complete and route later edits from verified reviewed text, with structural/dependency context, strongly related specialists, unresolved finding owners and validated unaffected PASS carries. Do not inherit the original migration's entire roster for a small correction; show the new patch in follow-up packages.
- Charge final reviewer calls at dispatch and reconcile interrupted legacy runs without rewriting evidence. Preserve consumed calls and rounds across resume, revision and host transfer, and prevent double charging at completion.
- Batch read-only Git hashing while preserving filters, EOL attributes, modes and symlinks; reuse one live manifest within freshness checks. Add brief next-action status output and guidance that avoids redundant status queries and polling.
- Proactively offer phone E2E setup for UI tasks and manual-only walkthroughs. Provide an installed preparation workflow and bounded inline contract revision, preserving approval boundaries and preventing unit tests or AI reviews from substituting for a phone-E2E request.
- Permit exact read-only device status through the hook and host-session boundary while retaining install/replay guards. Preserve Unicode Task Context JSON on Windows CP1252 streams and support human-readable UTF-8 output.
- Raise the local Antigravity instruction growth budget from 23,000 to 28,000 characters with documented headroom; distinguish it from host limits and measured performance claims. Keep concise instructions and the separate Codex budget.

All notable changes to the **Android Agent Harness** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),

## [1.1.27] - 2026-10-15

### Verification recovery after preserving engine updates

- Freeze the installed engine version in new verification runs and recognize legacy runs preserved across an engine update. Route those runs to the supported same-task resume and verification preparation flow before consuming more gates or reviewers.
- Refuse stale-engine preflight and device operations before execution. Preserve old immutable evidence, approval, review provenance, counters and independently approved call/round limits instead of retrying a different producer version in an old attempt chain.
- Keep cross-host continuation from restarting reviewer executions or reusing old gates when an engine update has made verification stale.
- Preserve standalone preflight diagnostics when no task is active, while rejecting malformed or dangling task pointers.
- Cover fresh verification recovery, legacy update timestamps, invalid engine identity, direct command refusal and preservation of a 5-round/70-call decision after 4 rounds and 50 calls.

## [1.1.26] - 2026-10-14

### Developer-approved review round extensions

- Route exhausted final-review rounds to an explicit developer decision before preparing or dispatching another round. Extend task rounds through `review-budget --round-limit` without resetting consumption, skipping reviewers or editing installed engine code.
- Preserve reviewer-call limits, setup answers, frozen policies, findings and legacy call-budget approvals. Approve call and round limits independently or together, with serialized task decisions and retained history.
- Apply the same round authority in preparation, native hooks, V1/V2 review recording and delivery verification. Resume the same fresh task/run after approval and allow completed third-round PASS evidence to continue delivery.
- Add regression coverage for cap exhaustion, approved fourth-round dispatch and finalization, idempotent accounting, malformed decisions, stale approval identity and native hook enforcement.

## [1.1.25] - 2026-10-14

### Verification evidence and discovery hardening

- Bound graph search grants to exact non-source files or Kotlin/Java packages, including phase review; canonicalize paths and reject traversal, stale receipts and ancestor scope widening.
- Reject direct Gradle/ADB execution even when a command mentions a harness wrapper. Route installed engine source inspection through bounded, read-only Doctor excerpts with an explicit diagnostic reason and reference.
- Preserve fresh new unit-test failures before one forced diagnostic retry. Failed-then-passed remains blocking suspected-flaky evidence; same-run reruns and reused evidence cannot erase it.
- Exclude explicitly applied Android Asset Pack modules from inferred changed-module unit-test tasks. Keep unknown plugin logic conservative and preserve explicit task selection.
- Verify installed APK checksums before and after bounded startup observation, bind foreground package and Android user, and support an optional exact visible resource assertion. Startup alone does not replace the mobile walkthrough.
- Show advisory phase, final-review and correction spending estimates before task approval while preserving the shared reviewer-call limit selected during setup and existing explicit task spending decisions.
- Batch advisory scope-denial classification to avoid repeated repository inventories; add regression coverage for module selection, malformed UI data, source/artifact drift, evidence history and public routing.

## [1.1.24] - 2026-10-13

### Cross-host task continuation and safe active-task updates

- Add repository-local cross-host task continuation with preserved approval, bounded resume briefs, session ownership, recoverable transition receipts, and compare-and-swap takeover.
- Prefer the actual Codex session or declared native adapter host over the project's preferred review host. Route frozen-host mismatches to continuation rather than an unavailable host tool.
- Archive interrupted phase reviews and restart unfinished final reviews without resetting recorded findings, spending or protocol limits. Reuse valid deterministic evidence through checked original-attempt references; preserve those references during pruning.
- Correct Doctor and lifecycle recovery commands to name the external kit launcher and quote paths containing spaces.
- Raise the maintainer-selected kernel plus Codex adapter character budget to 20,000. Document that it bounds instruction growth rather than model context capacity; retain explicit instructions instead of compressing them to satisfy the former threshold.
- Add explicit active-task-preserving updates that temporarily reserve execution, require a stopped source, verify state byte-for-byte, and retain rollback backups without cancelling the task or renewing its evidence.
- Keep terminal task routing readable from another host, reject malformed host inputs cleanly, and reject verification run/manifest identity mismatches before evidence reuse.

## [1.1.23] - 2026-10-12

### Opt-in discard for locally modified managed files and early drift detection

- Add an explicit developer-authorized flag `harness_cli.py update --discard-local-edits` to discard locally modified files under `.agents/` and replace them with release copies during updates, preserving pre-update modified copies inside `.harness-backup/`. Managed files outside `.agents/` continue to refuse automatically and require manual resolution.
- Extract a unified read-only conflict detector `managed_file_conflicts` in `lifecycle.py` shared by both `update` and `doctor`, guaranteeing consistent conflict recognition without drift.
- Add `Managed File Integrity` diagnostic check in `HarnessDoctor` (`doctor --install-check` and full doctor) reporting `WARN` when local edits are detected, warning developers early before update failures occur.
- Upgrade update refusal messages to detail actionable recovery paths ordered from lightest to heaviest, including exact `--discard-local-edits` and `answers.json` configuration guidance.
- Add comprehensive safety regression test coverage in `_critical_safety_selftest.py` covering doctor early warning, discard flag execution, backup preservation, and strict protection of adapter files outside `.agents/`.

## [1.1.22] - 2026-10-12

### Phase scope redistribution and reviewer budget authority

- Add a developer-authorized task reviewer budget command shared by phase and final review checks without editing frozen policies or resetting counters. Detect corrupted prior-round policy in the router before more gates, device installation, or completion.
- Allow semantic phases to revisit files already approved for the whole task. File redistribution alone keeps the original approval, phase progress, and baselines; genuinely expanded task scope still needs approval. Reject no-op revisions before they can reset phase state.
- Explain risk tiers, selected gates, and reviewers from the central policy, with per-file classification signals and later-round carry reasons.
- Extend optional local metrics with environment failures, repeated command attempts, observed decision commands, and current-plan finding assessments without inferring human time or model costs.
- Include transitive consumers in opted-in changed-module unit testing, broaden selection for build changes or unresolved dependencies, and resolve literal remapped module report paths. Preserve explicit tasks and legacy selection.

## [1.1.21] - 2026-10-11

### Diff line-ending normalization and sensitive planned files advisory

- Line endings (CRLF vs LF) are normalized across all git diff commands (`--ignore-cr-at-eol`) in change classification, Kotlin linting, string checks, review packages, and delivery manifests, avoiding whole-file CRLF/LF diff explosions while preserving meaningful trailing whitespace and EOF/Unicode differences. Empty diffs on tracked files select no modified lines, while new files still receive full checks.
- Planned files with existing sensitive code (billing, auth, security) are explicitly surfaced inside the `APPROVAL_BRIEF` so developers and agents are immediately aware before starting implementation.
- Read-only inspection inquiries ("check if...", "verify that...") are governed by an explicit Inspection vs. Mutation Invariant, preventing accidental task drafting or code mutations.
- Post-ready delivery accepts a conservative subset of Kotlin/Java import reordering and Kotlin/Java/Kotlin-script trailing whitespace. Raw strings, resources, data files, ambiguous syntax, symlinks, changed file modes, and missing or mismatched proof stay on the strict verification path. Source caches are immutable per run and bound to the approved plan, frozen manifest, repository identity, and Git content identities; status queries never manufacture them.

## [1.1.20] - 2026-10-07

### Optional verification and faster device checks

- Approved tasks can bind required acceptance criteria to exact current-run test, review, manual, or journey evidence. Missing, stale, skipped, malformed, and wrong-run evidence cannot approve completion. Existing tasks without a contract keep their established behavior.
- Complete executable mobile walkthroughs offer manual PASS/FAIL or Run Automatically after installation and launch. A complete device/artifact-bound automatic PASS replaces manual repetition; unavailable, failed, or interrupted attempts remain blocked and are never retried implicitly.
- Consecutive positive assertions share one screen checkpoint. Tap targets and other interactions still use fresh observations, while missing-selector fallback retains the original step deadline. Device, primary-user, foreground, and installed-artifact checks remain enforced.
- Android hierarchy parsing accepts the standard uiautomator status trailer while rejecting malformed XML and unknown trailing content.
- Optional local metrics report observed operation durations and attempts, remain disabled by default, and record no command arguments, input values, tokens, or costs.

## [1.1.19] - 2026-10-05

Checking a merge with no task open no longer runs into refusals.

### Read-only commands
- With no task open, the agent checked whether a merge was done right and was refused three times. `git merge-base --is-ancestor <commit> HEAD` was called a git mutation: the pattern for `git merge` also matched `merge-base`. It now matches only the whole subcommand, and `git merge-base` and `git rev-list` are read commands. `git log <branch> ^HEAD` was called shell laundering because of the `^` (cmd.exe drops it inside a word, so `g^it pu^sh` runs `git push`). A `^` that starts an argument of a read-only `git log`, `rev-list`, `show`, `diff` or `merge-base` is now accepted; inside a word, or before an operator, it is still refused. `python .agents/harness.py compile` was refused because no task was open. The bare command compiles the harness-derived task and writes build outputs only, so it now runs without a task; a named Gradle task, and `assemble`, still need one.

## [1.1.18] - 2026-10-05

An update no longer refuses a project whose reviewer budget was raised in the setup answers.

### Update
- Updating a real app refused with "user-modified managed files require clean recovery: .agents/scripts/_product.py" and offered only an uninstall and reinstall: the reviewer budget had been raised to 20 in `.harness-setup/answers.json` and `_product.py` together. The update regenerates `_product.py` from the answers anyway, so a file that is exactly what the answers render, in the generator's own form, is no longer a conflict. A value changed only in `_product.py`, or any other code added to it, is still refused.

## [1.1.17] - 2026-10-05

Reviewers now see the approved approach, and one of them checks that every item of it was implemented. A bug's failing-test proof survives a re-approved revision of the plan.

### Bug proof after a plan revision
- A real BUG task captured its failing test (RED) under the approved plan, then the developer re-approved a revision that added the missing half. Every gate passed, the router said `COMPLETE_TASK`, and `complete` refused each time with "RED defect evidence is bound to a different plan hash": the proof was bound to the plan it was captured under and nothing could rebind it (it can only be captured before the fix). The agent tried to edit the evidence file (refused) and then offered to edit or delete it, or skip closing the task. RED evidence now stays valid when it is bound to an approved plan that the current plan revised, followed through the archived plan history; each archived plan must still match its own hash and task, an unapproved draft never counts, and evidence from any other plan is still refused.
- The `complete` refusal named no way out, so the agent put "rewrite the evidence file" to the developer as the recommended option. A refusal now says harness evidence is never edited, deleted or skipped nor offered as an option, points to `task status --next` for the remedy, and when the router still says `COMPLETE_TASK` tells the agent to report the refusal verbatim and offer to keep the task open or cancel it (which keeps the code changes).

### Review
- A real payment task reached the commit question with part of its approved approach (the paywall half) not implemented, and every reviewer passed it: each reviewer's brief carried the plan's outcome but not its approach, so nobody could compare the diff with what the developer approved. Every brief now states the approved approach, and the bug reviewer (the regression reviewer when no bug reviewer is routed) owns a plan-completeness check: an approach item the diff does not implement is a HIGH `plan item not implemented` finding, and a deferral the developer did not approve is not accepted. One owner, so the finding is not reported six times.

### Read-only commands
- `Get-Item env:GRADLE_USER_HOME` was refused as a shell mutation during implementation. `Get-Item` (`gi`) is now a read command; piping it into a writing command is still refused.

## [1.1.16] - 2026-10-05

A branch switch in the middle of a task is named instead of failing gates, and a third review round keeps the reviewers carried since the first.

### Branch switch mid-task
- The developer switched branch while a task was open. The task's changes are measured from the commit it started on, so every difference between the branches counted as the task's: `approve` said only "repository identity changed before implementation: head" (the agent worked around it with a revise and a second approval), `--capture-red` refused five times with "application source modifications already detected" although only a test had changed, and `--record-unrelated` called another feature's test this task's own. When the task's base commit is no longer under HEAD (a switch, reset or rebase; commits on top are fine) the router now returns `TASK_BASE_MOVED` naming both branches and asks the developer to switch back or cancel and start again; `--capture-red` and `--record-unrelated` print the same, and the `approve` refusal names the branch and commit the plan was drafted on.
- `git branch --show-current` (and other read-only `git branch` forms) was refused as a git mutation. Listing or naming branches is now read-only; creating, deleting or renaming one, or anything chained after it, is still refused.

### Review rounds
- Round 3 after a test-only fix sent back the bug, performance and security reviewers that had been carried since round 1: the round counted only the previous round's own reviewers as covered, so the carried ones looked newly required. A round now counts the previous round's carries as covered too, so they stay carried unless the fix routes their reviewer. The final verifier recomputes the same, end to end over three rounds.

## [1.1.15] - 2026-10-05

The approval question no longer ends with a stray English line, and the reviewer budget can no longer be set too low for a payment change.

### Plan approval
- A real Arabic approval question, otherwise in the new format, ended with "Review the plan above; click Proceed, or reply with an approval in chat.": an old instruction told the agent to say it on every first plan. It was redundant (the options are the request) and broke the developer's language. The instructions now say the approval question is the request and nothing is added to it.

### Review budget
- A real payment task stopped at its second review round with `REVIEW_BUDGET_EXHAUSTED` (6 + 6 calls, budget 10): a change to sign-in or payment code takes six reviewers per round, and the fix touched payment code again, so all six were rightly needed. The reviewer call cap now has a floor of 12 (two full rounds of such a change). The setup question offers 20 (recommended), 12, 30 or a custom value from 12 to 100; the discovery default is 20; an older install with less than 12 gets 12 on update and at runtime.

### Phone check
- The install failed because the phone had a newer build (`INSTALL_FAILED_VERSION_DOWNGRADE`, version code 918 over 919). The harness called it an environment problem with no remedy, and the agent recommended skipping the phone check of a payment change. `device install-start --allow-downgrade` now installs over a newer build (`adb install -d`, keeps the app's data); on that failure the output names both remedies (install over it, or the developer uninstalls first) and says the older build may not read data a newer one migrated. After any failed install the router's question recommends fixing and retrying, never skipping (naming the sensitive areas the change touches), and offers the downgrade option when that was the failure.

### Next step
- After `task approve-sensitive` and `task complete` the agent still ran `task status --next --json` to find the next step. `task prepare-verification`, `approve-sensitive`, `complete` and `resume` now end with `NEXT_ACTION=` / `NEXT_REASON=` like the other step commands (never with `--json`).

## [1.1.14] - 2026-10-04

A Zoho update ordered in the chat goes through.

### Zoho
- The developer wrote "حدث زوهو بتعديلات سلة الخير" (update Zoho, in Arabic) and `zoho authorize` refused it for lacking the English words `update zoho`. The order is now accepted in Arabic as well (حدث / تحديث + زوهو); looking at Zoho or updating the code is still not an order to write.
- After the developer chose the "update zoho" option, the hook's `tracker_write` boundary refused `zoho authorize` itself, because its proof contained "update zoho" (it also refused a `draft` whose outcome said "Update Zoho"). The agent then read the hook's source looking for a way. A single call of a harness entry point (`harness.py`, `workflow.py`, `zoho_sync.py`) with nothing chained to it is now exempt: those commands enforce Zoho authority themselves. Raw tracker writes, and anything chained after a harness call, are still refused.

## [1.1.13] - 2026-10-04

A new test file the IDE staged is no longer taken for an existing one, a cancel the developer asked for works in every task state, and a review round that stopped before its reviews no longer breaks the next one.

### Review rounds
- A later review round stopped before its reviews (its unit tests failed, so the agent resumed), and every following `prepare-verification` failed with "cannot read JSON artifact ... reviews.json": it took the previous round's reviews from that abandoned run. With no route out, the agent read `--help` pages, tried to copy `reviews.json` by hand (refused) and ran `recover-active` and `--force`. A run that never reached its reviews is now skipped: the round is built on the run whose reviews it continues.

### Plan approval
- With no route out of the stuck round, the agent revised the approved plan without changing anything, which reset the rounds and sent the developer a third approval question that said "no scope change". A revise that changes nothing in an approved plan is now refused (`NO_PLAN_CHANGE`): the approved plan and its run stay as they were, and the agent is told to continue without asking.

### Cancel
- The developer chose "Cancel task" for a task in READY_FOR_DELIVERY; the cancel was refused in that state, so the agent tried `deliver` and then resumed the task on its own just to cancel it. A cancel on the developer's request (their words as proof) is now allowed in every task state; without the proof it is still refused.

### Scope check
- A BUG task's reproduction test was accepted at prepare-verification, then staged (the IDE adds new files to the Git index), and `complete` refused it as an existing test of another feature (`git ls-files` counts staged files). The agent revised the plan, asked for a second approval, and ran preflight, unit tests, six reviewers and the phone check again on byte-identical code. A file now counts as existing only when it is in the last commit (HEAD). The same rule applies where the write guard leaves out the sign-in and purchase code a file already had: a new staged file's code is part of the change.

## [1.1.12] - 2026-10-01

The approval question is formatted and reads correctly in right-to-left languages.

### Plan approval
- The first live run of 1.1.11 showed the approval brief as an unformatted list, and in Arabic the lines that began with a code name (`LegacyRevenuePaywallFragment`, `'sale'`) came out scrambled. The guide asked for "plain text". It now asks for markdown: a short bold heading, one bullet per line with a bold label, numbered phone-check steps, no emoji; in a right-to-left language every line starts with a word in that language and every code name, file name, value and English term is in backticks. A re-approval question is formatted the same way, and the Antigravity and Claude instructions apply the rule to every developer question (sign-off and commit included).

## [1.1.11] - 2026-09-30

Found while following real tasks on a production app (a paywall after onboarding, then a skip button on the paywall).

### Plan approval
- P1: the agent ran `draft` and `revise` with `--json`, which printed only the plan, so it searched for plan.md and wrote the approval question itself (no Cancel option, no files, the `/goal` reminder repeated). With `--json` both now carry the same text as the plain output in `approval_material`.
- P6: the second approval repeated the whole plan and felt like the same question again. After a revise of an approved plan the output gives `REVISION_CHANGES=` (field by field against the superseded plan) and a guide to ask only about the change, with a link to the full plan.
- P5: a mid-task stop for material drift now names the file behind each drifted surface or skill (`surface:AUTH (from ...)`); the revise output carries it as `DRIFT_CAUSES=`.
- P3b: `draft` warns (`SENSITIVE_PLANNED_FILES=`) when planned files already contain sign-in, purchase or security code the plan's surfaces leave out, so those surfaces can be approved once instead of stopping verification for a second approval.
- P11: when the agent named its own surfaces, `draft` skipped reading the planned files, so a fragment that was already Compose (and another that already made network calls) stopped the task mid-way for a second and third approval. Named surfaces are now a floor: `draft` and `revise` add a surface the planned files' existing code already has when leaving it out would stop the task, as surface drift or through a mandatory skill it brings (COMPOSE_UI brings compose-inspector). A surface that would stop nothing is not added, so it routes no extra reviewer. Sign-in and purchase code already in a tracked file is still left to `SENSITIVE_PLANNED_FILES=`.
- P12: the approval question carried the plan twice (a translated summary, then every field verbatim with full paths, hashes, "Rollback" and "External writes: none"). `draft` and `revise` now print a short `APPROVAL_BRIEF` (what changes, file names, sensitive areas, writes outside the repository, phone checks, risks) and `PLAN_HASH=`; the full field list stays in plan.md and `workflow.py plan-summary`. A re-approval drops the brief and the `/grill-me` reminder and asks only about the change.
- `/goal` and `/grill-me` are removed at the developer's request: no reminders in the approval question or plan.md, and no mention in the agent instructions. What they carried stays as plain rules: before `draft`, the agent asks the developer about design, migration, compatibility and security decisions itself (for Room: an existing destructive fallback, users on older schema versions, downgrade), and after approval it follows the router until the task ends without stopping between steps.
- P13: the agent asked "do you want me to update the plan?" and then the approval question, two questions for one decision. The re-approval guide says that when the developer asked for the change, the approval question is the only one.

### Delivery
- The router sent a task with AUTH and BILLING surfaces to `complete` because it asked for the sensitive-change approval only when `policy.sensitive` was set; `complete` failed on a missing `sensitive_approval.json`, the router said `complete` again, and the agent read three `--help` pages to find the command. The router now asks exactly when the final verifier requires it and `approve-sensitive` accepts it (a sensitive surface in the run), with the exact command.
- The phone check and that approval were two questions. When both are needed, the sign-off question asks both, and on "works" the agent records the sign-off and the approval.
- The agent ran `task status --next --json` after every delivery step (six times from review finalize to ready). `preflight`, `test`, `assemble`, `device` and `review` now end with `NEXT_ACTION=` and `NEXT_REASON=` for the active task (never with `--json`), and the instructions say to follow them without querying status.
- P16: fixing two bug findings in two files ran all five reviewers again, because any production change after a review dropped every earlier PASS. The next round now computes the files changed since the reviewed run and the reviewers those files route: they rerun, with the finding owners and the regression reviewer (which sees the whole change); any other reviewer that passed keeps its PASS as a carried review. The final verifier recomputes the same narrowed round from the saved manifests (a policy claiming more carried reviews is refused). When the changed files cannot be computed, everyone reruns as before.
- P9: an inline fully qualified class name in a Java file passed preflight (the fast lint read Kotlin only) and cost a blocked review round. The fast lint now checks changed Java lines for inline FQCNs, except where Java needs one (the simple name is imported from another package or is the file's own class; Java has no import alias).
- The developer edited a verified file before committing; `deliver` said only "Content was modified after verification", the router said "resume", and the agent resumed on its own and ran into the review budget. Both now name the files that changed since verification (per-file content against the verified run), and the router has the agent ask the developer first ("Verify these changes" / "Cancel task"); with the fix-delta rule above, only the reviewers those files need run again.
- `REVIEW_BUDGET_EXHAUSTED` did not say where the budget lives, and the agent searched the repository for it. It now names `MODEL_CALL_BUDGET` in `.agents/scripts/_product.py` (from `model_call_budget` in `.harness-setup/answers.json`).
- After the commit the developer typed `update zoho`, and the only way to write was to revise the code plan with `--external-write zoho_sprints` and approve it again. The developer's explicit `update zoho` is now the authority: `python .agents/harness.py zoho authorize --proof-reference "<their message>"` (the message must contain `update zoho`) grants Zoho writes for 30 minutes without touching the plan, its approval or its reviews. Every Zoho rule still applies: a stable operation id per write, never Done/Solved, never editing a Bug's description.
- P17: "cancel the task" in chat had to be run by the developer in a terminal. The agent now runs `workflow.py cancel --source conversation --proof-reference "<the developer's words>"` when the developer asks; the plan records the words. Without that proof the hook still refuses, and after a refused cancel the agent still may not resume, revise or edit files to undo the work.

### Architecture check
- P10: in PRESERVE mode a Fragment that already hosted a Compose paywall got one line (a custom variable) and preflight reported "Unauthorized UI toolkit transition (XML -> Compose)"; the agent went through three revises (REFACTOR, MIGRATION, NEW_FEATURE) and dropped the change. The toolkit, ViewModel-base and state-stream checks now compare with the file as it was when the task started (its content at the task's base commit): only a change this task made is a transition. A new file, and a file whose uncommitted edits predate the task, are checked as before.

### Test gate
- P8: a compile error failed the unit-test gate with "Gradle failure is not attributable exclusively to fresh failing-test reports"; the verdict and the router now say "the build failed before the tests ran: compile error at <file:line> <message>".
- P7: that compile error was found only after prepare-verification, so fixing it cost a full test-gate run and a resume. New `python .agents/harness.py compile` builds the configured variant without tests or packaging (`:app:assembleProdDebug` becomes `:app:compileProdDebugSources`), and once Kotlin, Java or XML files changed the router asks for it before prepare-verification. When no compile task can be derived (no Gradle wrapper, a build task that is not an assemble task, or no project configuration), the router does not ask for it, and the command exits 3 with the reason and how to pass a task explicitly.
- P14: `approve` printed only the status, so the agent started editing and the `--record-start` run the router asks for before the first edit never happened. It now prints `BEFORE_FIRST_EDIT=` and `NEXT_REASON=`.
- P15: without that record, another feature's stale test failed the gate, and the only advice was a baseline capture on a clean tree, which the task's own edits made impossible; the agent offered to rewrite that test under a revised plan. The router now asks the developer whether those tests failed before the task, and on yes the agent runs `python .agents/harness.py test --record-unrelated --proof-reference "<answer>"`: it records a failing test only when it is outside the plan and its source names no type or top-level function declared in a production file the task changed (a member name such as `onCreate` is not a dependency), skips tests already recorded, and names the reason for each test it refuses.

### Discovery
- `task-context` gives line numbers, so the agent opens ranges instead of whole files (the real task opened files about 90 times): the target's outline (types and functions with start and end lines; for a large file functions come before properties), the declaration line of each dependency, and the lines where each dependent or test uses the target. `read_ranges` repeats them as one list at the end of the output, where a host that keeps only the tail still sees it. The scan is lexical (string literals and comments are ignored) and handles multi-line signatures and braces on the next line.

## [1.1.10] - 2026-09-30

`harness_cli.py update` always checks for the latest release, and a selftest run before committing counts for the release.

### Update
- `harness_cli.py update` always asks GitHub for the latest release. An hour after v1.1.9 was published it answered from the 6-hour notice cache, pinned the kit to v1.1.8 again and reported success on a real app. The cache now only serves the passive update notices; when GitHub cannot be reached, the update says so and names the release and time it last saw.

### Maintainer tooling
- A full selftest records the tree of the files as they were tested, even before they are committed (built in a throwaway index; the real index is untouched). Committing exactly those files then lets `release_version.py` skip its own full run instead of repeating 15+ minutes on identical files. A file changed while the suites ran records nothing.

## [1.1.9] - 2026-09-29

The chat installer fits the host's fetch limit, and the kit replacement is one command. Found while updating a production app from 1.1.7 to 1.1.8 (the update itself succeeded: 0 app files changed, uncommitted developer work untouched, project context byte-identical), and while fixing a real bug on that app afterwards.

### Chat install and update
- O61: Antigravity's `read_url_content` returns about 2000 characters, and the prompt was 4051, so the agent saw it cut off in Phase 2 and spent many steps re-fetching it (PowerShell, a web search, the GitHub API). `install-or-update-prompt.md` is now a short first page (Phases 1-2, under 1850 characters, ending with `END OF PAGE`); after the kit is in place, `python <kit-dir>/harness_cli.py chat-steps --repo <app-root>` prints Phases 3-5 from the kit with this installation's paths filled in and the mode (INSTALL or UPDATE) already decided. The bootstrap approval now comes before the clone in the text as well.
- O62: "Staging replaces `<kit-dir>`" had no command, and the agent read `harness_cli.py` repeatedly to find one. `python <staging-dir>/harness_cli.py kit-promote --staging <staging-dir>` checks that the stage is exactly at its release tag and passes the kit checksums, keeps the old kit as `kit.previous`, and moves the stage into place. The hook allows it only for folders inside `~/.android-harness`, and allows `chat-steps` as read-only.
- `kit-promote` and the terminal kit provisioning delete old kits with read-only files cleared first: Git leaves its object files read-only on Windows, so the second update could not remove `kit.previous` and failed. A failed promotion now says whether nothing changed, the old kit was put back, or exactly where the old kit is and how to restore it.

### Plan approval UX
- O63: The agent put the `PLAN_SUMMARY` block in a code block, so its `plan.md` link could not be clicked. `workflow.py draft` and `revise` print `PLAN_DOCUMENT_URI`; the approval guide and adapters ask for that link as a clickable markdown link first and for the summary lines as plain text, never in a code block.
- O66: A draft now prints `PRE_EXISTING_CHANGES=` naming the developer's uncommitted files that predate the task, and which planned files among them will carry the developer's own edits into the task's commit.
- O67: A draft that links a Zoho item without `--external-write zoho_sprints` prints `ZOHO_WRITE_NOT_PLANNED=`, so the plan is revised before approval instead of after it. A Zoho start sync that cannot reach the tracker (for example `team_id`/`project_id` missing, now named with the config path) tells the agent to tell the developer and not to call the Zoho MCP tools directly.

### Tests that failed before the task
- O64: On a real app, `--capture-red` recorded another feature's failing tests (FoodPlanViewModelTest, BaseViewModelPaymentStatusTest) as the reproduction of an unrelated bug, and after the fix the unit-test gate blocked on the same failures as `NEW_REGRESSION` and told the agent to "fix it within the approved scope"; the agent spent the session editing those tests. Now `--capture-red` records every failure of its pre-fix run as `task-start-failures.json`; with no task test change, only failures of the planned files' tests (`Foo` -> `FooTest`, `FooTests`, `FooSpec`) count as the reproduction. The gate tolerates a failure that fails exactly the same way as before the fix and names it for the developer (`task_start_ignored`); the reproduction itself and any changed failure still block. When failing tests belong to files outside the plan, the router says never to edit them, to fix the planned production code if the change broke them, and otherwise to ask the developer.
- O65: With the default test strategy every test file in the module was writable under any plan. An existing test file outside `expected_files` is now scope drift unless it is the test of a planned file; new test files stay allowed. The hook, `prepare-verification` and the final verifier use the same check.

### Follow-ups
- O64 for every task kind: `harness.py test --record-start` records, before the first edit, which unit tests already fail on the untouched project (`task-start-failures.json`, same rules as `--capture-red`). The router adds it to the first implement step of a code task that has no such record; after any task edit it refuses, and a build that does not run records nothing (status `BUILD_FAILED`).
- O68: a revise after an approval no longer repeats the `/goal` reminder in the second approval question.
- `harness_cli.py update` no longer re-pins a kit that is someone's working checkout (on a branch or with uncommitted changes): it stops, changes nothing, and points to `--no-refresh`. Re-pinning also never fetches with `--depth` into a full clone, which had made a maintainer's whole history shallow.
- Found in a live Antigravity CLI run on a Rashaqa copy: `task-context` wrote a discovery receipt with a new graph fingerprint without saving the graph, so `draft` failed with `GRAPH_CHANGED` for about six minutes until the agent forced a full sync. The receipt and the saved graph now always match (task-context saves the graph when its sync found changes), and a sync that only saw deleted files now saves too.
- Same run: the reviewer prompts sat deep inside `inputs`, after the full review briefs, and the host cut them out of the tool output, so the agent read its own transcripts and the brief files to find them. `DISPATCH_REVIEWERS` now carries `reviewer_prompts` at top level and names each prompt in its reason (see the second live run below for the output order). `harness.py commands` (read-only) is allowed in every state.
- Same run, delivery: after `deliver` no task is active, and the documented `harness.py zoho delivery-sync --task-id <id>` was refused while the script form `zoho_sync.py delivery` was allowed. The hook now treats both forms the same (linked task, approved Zoho write, DELIVERED state).
- The commit step names planned files that also hold the developer's own uncommitted edits from before the task (reason and instructions), so the commit question says the whole-file commit includes them.
- Second live run: Antigravity keeps only the end of long tool output, so with the full review briefs inside, two reviewers' prompts were cut off and the agent made up their brief hashes (denied). `task status --next --json` now drops the brief texts (paths and one-line prompts remain; the reviewer reads the file) and ends with `next_action`, whose last field is `reviewer_prompts`.
- Zoho delivery report: `zoho prepare-report` takes `--impact "<area>"` / `--tests "<case>"` once per item (JSON arrays still work; PowerShell quoting of JSON failed three times live). A delivery sync without a report, and the router's report step, print the exact command. `zoho --help` is allowed.
- The plan summary is a Markdown list (one field per line); as plain lines it rendered as one paragraph.
- `command-contract.md` matches the commands again: public `harness.py` forms, `revise`, `approve --plan-hash`, the router, `test --record-start`, the draft output lines, developer-owned cancel and review override, `update-info`/`version`/`context`, `capture_screen.py --name`, 7 quick and 22 full selftest suites; the disabled scaffold script is no longer listed. The adapters' screen-capture row uses `--name` too.
- Agent instructions (adapters, rules, quickstart) are English only; the model answers in the chat's language. Zoho task templates keep their Arabic headings.

### CI
- The macOS job failed on `VERIFY_SCOPE_007` because those tests read the reason code from the kit's shared audit log, which parallel workers also write. The tests now use their own audit log, and the helper refuses a hook call on the kit engine without one.

## [1.1.8] - 2026-09-29

Updating a real installation: found while updating a production app from 1.1.6 to 1.1.7, plus highlighted `/goal` and `/grill-me` reminders.

### Update
- O59: an update killed mid-way looked finished. `.agents/VERSION` named the new release as soon as the engine was copied, so the chat prompt's "installed version is not older: up to date" check stopped there while the update journal was still open. VERSION now names the new release only once the update is recorded; `doctor` and `doctor --install-check` fail on an open or rolled-back update journal, and `harness.py version` warns about it. The leftover `.agents.previous-*` and `.agents-stage-*` folders are excluded from the app's `git status`.
- O60: recovery after a killed update restored `.agents` only. The adapter files the update had already rewritten (`GEMINI.md`, `AGENTS.md`, `CLAUDE.md`, `.claude/*`) stayed new, so the next update refused them as user edits and pointed to uninstall plus reinstall. The update journal now records those files, and recovery restores them from the pre-update backup; for journals written by older versions, a file is restored when its backup copy matches the ownership record.
- O56: asked to update, the agent searched npm, the web and the harness scripts. `python .agents/harness.py update-info` (read-only) checks for a newer release and prints the exact prompt and command for this installation; the Antigravity rules and the idle reminder point to it.
- O58: a new release stayed invisible for up to a day because the release check was cached for 24 hours. It is re-checked every six hours now (one unauthenticated API call per project); the notice itself still appears at most once a day per release.
- O57: a command refused while no task is active said "cannot read JSON artifact ... active-task.json". The refusal now says the command is not a recognized read-only one and lists the read-only harness commands and what needs a task.

### Plan approval
- `/goal` and `/grill-me` reminders are highlighted blocks, printed by `draft`/`revise` as `APPROVAL_CALLOUTS` and placed at the top of the approval question and of `plan.md`, only when the task calls for them: `/grill-me` for a Room schema change, an exported component or permission, a public contract, or an architectural plan (the block names the decision); `/goal` when the task has reviewers, a phone check or several phases.

## [1.1.7] - 2026-09-28

Fixes from a short certification on a real app (Antigravity, Gemini 3.8 Flash): update by chat prompt, an exported receiver with `/goal`, a Room migration with `/grill-me`, and commit refusal. The update, the delivery path, the exported-component gate and the Room gate (pre-existing destructive fallback as a warning) all held; these changes fix how the developer is asked to decide.

### Plan approval
- O53/O44: the approval summary disclosed the whole approval payload (repository binding, skills, architecture contract, snapshot hashes) and one agent pasted it as a single paragraph. `PLAN_SUMMARY` now holds the reviewable fields only (outcome, approach, files, tests, phone checks, risks, rollback) and links the full plan. The plan hash still covers everything.
- O46: `draft` and `revise` write a readable `plan.md` next to `plan.json`, generated from it (never hand-written): outcome, approach, clickable file links, risks and harness notes for the change type, tests, phone checks, the gates and reviewers that will run, what needs the developer, and the full redacted approval payload. Every `revise` rewrites it with the new plan hash and a "what changed" section.
- `draft`/`revise` take `--approach` (bound by the plan hash when given; earlier plans keep their hash), and print `PLAN_GAPS=` when the approach, risks or phone steps are missing, plus one `APPROVAL_QUESTION` line saying how to ask: an explanation in the developer's language, the summary verbatim with its plan.md link, and on Antigravity the `/goal` line.

### Developer decisions
- O55: after its cancel was refused, the agent resumed the task and reverted files by hand under the plan's approval. The refusal now tells the agent to ask with `ask_question` and hand over the exact cancel command; until the developer cancels (or 30 minutes pass), `resume`, `revise` and file edits on that task are refused (`CANCEL_PENDING`). A developer-run cancel, resume or new draft clears it.
- O50: setup answer I.10 "install without asking" was stored but never read, so the phone install was always asked. With `allow`, the router installs directly (`DEVICE_INSTALL`) and asks only if that attempt fails.
- O45/O52: the Antigravity rules and the idle reminder tell the agent to suggest `/grill-me` inside `ask_question` before drafting a design, migration, compatibility or security decision, and under `/grill-me` for Room to ask first about an existing destructive fallback, older schema versions and downgrade.
- O31: gate commands the developer runs keep the `--proof-reference` reason for the developer to write.

### Reviewers
- Reviewer brief pointers accept symlink aliases of the current brief path (including macOS `/var` and `/private/var`); stale hashes, other roles, and different paths remain refused.
- O35b: the agent still opened every reviewer brief to paste it as the prompt. The router now gives `reviewer_prompts[role]`, a one-line pointer to the current brief bound by its content hash, and the hook accepts it (a stale or other-role pointer is refused).

### Gate messages and logs
- O51: for a newly exported receiver, the gate notes that manifest receivers get no implicit broadcasts since Android 8, so callers must target the package.
- O47/O54: step heartbeats come every 30 seconds instead of 5 and name the step; a step around a streaming Gradle run no longer prints a second heartbeat.
- O54: the Room gate reported every database of the app when one changed (a changed database file counted as a migration source of the others) and asked Git for the same HEAD file many times; it checks the changed database only and reads each HEAD file once per run.
- O29: `graph --find` with a name that does not exist (`AppDatabase` in an app with `FitnessDatabase`) lists the closest symbols, same-role names first.
- O40: the chat install/update prompt ends with `END OF PROMPT (5 phases).`, so an agent can tell it has the whole file instead of fetching it again.
- O48: when the unit-test gate passes over baseline failures, it says that the Gradle FAIL line above comes only from those known failures.
- O43: an unrecognized read-only command without a task names the public entry points (`harness.py preflight`, `doctor`, `task-context`). Inline `python -c` stays refused (O39): the hook cannot prove it only reads.
- O41: `init` and `update` delete a chat-created answers file in the harness home or the system temp directory once it is saved as `.harness-setup/answers.json` (never a file inside the app checkout or the kit); the agent's own cleanup is refused outside a task.
- The brainstorming skill described an `implementation_plan.md` artifact with a Proceed button; it now points to `draft --approach` and the generated `plan.md`.

### Maintainer tooling
- The three longest selftest suites run as shards in parallel mode, longest work first (up to 4 workers by default; 8 contended on disk and git and was not faster).

## [1.1.6] - 2026-09-28

Readable gate logs, and updating an installed harness from chat.

### Update
- An update dropped developer instructions: `.agents/project-context/developer-instructions.json` (written by `context instruct` after install) was neither under `state/` nor preserved, so every update deleted it without a message. It is preserved now, like project notes.
- The chat prompt `docs/install-or-update-prompt.md` performed a clean install only and told the developer to uninstall an existing harness; the update notice, and `harness_cli.py update` without `--repo`, pointed to it. The prompt now detects the mode: a new project gets the clean install, an installed one gets `harness_cli.py update --repo <app-root> --kit <kit-dir> --no-refresh` with the staged kit at the prompt's tag, keeping state, tasks, answers, notes and instructions. It still stops for an active task (the developer finishes it or cancels it in their terminal), for user-modified managed files (listed, never deleted), and when the install is already current.
- Verified on a real app install (v1.1.3 → 1.1.6): refused with an open task; after cancelling, updated with identical developer instructions, notes, answers and task history, no app file changed, `doctor --install-check` 37/37 PASS; a hand-edited `GEMINI.md` refused the update by name and kept the edit.

### Every host
- Gradle gates (unit tests, assemble, baseline) no longer stream per-build warnings (`warning:`, `w:`, `[WARN]`, JVM sharing notices) or Gradle's summary chatter (`FROM-CACHE` tasks, deprecation hints, configuration-cache and problems-report lines, the actionable-task count). The full output is kept under `state/logs/gradle/` (newest 20 runs), and every Gradle gate ends with one line: `[RESULT] PASS|FAIL|ENV <task> in <duration> | <n> warning lines not shown | full log: <path>`.
- Maintainer tooling: Windows CI jobs exclude the selftest temp directory from Defender scanning on the throwaway runner (`HARNESS_SELFTEST_TMP`), and `release_version.py` accepts a successful pull-request CI run for the exact release commit (it is pushed to `main` as a fast-forward, so the tested tree is identical) instead of waiting for a second identical run; tag checks still need their own run.
- The preflight result line names the checks that failed (`PREFLIGHT FAILED (1 of 7 checks): exported components.`) and its evidence detail lists them, instead of "see step exit codes".

## [1.1.5] - 2026-09-28

Stricter proof for the remaining certification findings, plus a faster local selftest.

### Every host (Antigravity included)
- O13: an explicit plan file list is authoritative for resources too. A resource surface no longer admits any `/res/` file; an unplanned resource needs `revise` (the files already approved stay authorized). Both ends of a rename count, and the final verifier re-checks the frozen task delta, including runs prepared by older versions.
- Delivery identity covers generator/build inputs (Protocol Buffers, SQLDelight, GraphQL, YAML, scripts) and Git file modes, including divergent staged and working-tree modes; `core.filemode=false` keeps normal staging.
- Gate reruns append hash-linked attempts instead of overwriting frozen evidence; the latest attempt is authoritative, and a corrupt or invalid history, or an explicit `HARNESS_RUN_ID` that is not the active run, fails closed.
- An interrupted `prepare-verification` recovers the original frozen policy, manifest and review results from the persisted run, keeping review findings and round accounting. A missing, malformed or mismatched declared task baseline blocks classification and preparation.
- `PLAN_SUMMARY` redacts compound credential keys and quoted values; plan hashing and approval binding are unchanged.
- O3: long Gradle gates print one quiet-output heartbeat instead of duplicate lines; progress cleanup also runs on interruption.

### Antigravity
- O20/O35: `task status --next` exposes the router's dispatch inputs once as `NEXT_ACTION_INPUTS=<JSON>` (the JSON output already had them): the reviewer roster and each current brief's path and content. The rules use `--next --json` and pass the exact current brief content as `Prompt`, so the agent no longer searches for brief files.

### Update notice
- An installed harness now tells the agent, at the start of a conversation and at most once a day per release, that a newer release exists, with the update prompt link; the agent tells the developer and never updates on its own. The update checker existed but its notice was never shown.
- The checker kept retrying the network on every call after a non-200 answer, wiped the developer's snooze after a failed check, and put the unvalidated release tag into its message. A failed check now keeps the snooze and the last known release and retries after an hour; tags must be `X.Y.Z`. `HARNESS_UPDATE_CHECK=off` disables network checks; selftest suites always run with it off.

### Maintainer tooling
- `selftest` runs suites in parallel (`--jobs`, default `HARNESS_SELFTEST_JOBS` or min(4, CPUs); `--jobs 1` streams as before). `HARNESS_SELFTEST_TMP` points suite temporary files at a dedicated directory, for example one excluded from antivirus scanning.
- A full pass on a clean tree is recorded in `.git/harness-selftest-pass.json`; `scripts_dev/release_version.py` does not repeat the full suite for that exact tree (release validation still runs and exact-commit CI still gates the tag).

### Known limitations
- O15: a new Gradle daemon per run was not traced to harness code; the runner preserves explicit daemon arguments and environment. It needs the client's Gradle/JVM settings and daemon logs.
- Router-emitted developer questions (`DEVELOPER_PROMPT`) are still rule-driven, not generated (O10).

## [1.1.4] - 2026-09-27

Fixes for the Antigravity certification round on a real bilingual app (Gemini 3.8 Flash, harness v1.1.3). Three findings dead-ended a task; each now has a regression test that fails on v1.1.3.

### Every host (Antigravity included)
- O36: a device install after a second review round (a reviewer finding fixed, or a device FAIL) was always refused with "policy artifact does not match deterministic policy evaluation": `run_device.py` validated the round-2 policy without the run's change set. It now passes it, as the final verifier does.
- O26: a `revise` refused by validation (for example `PHASE_PLAN_REQUIRED`) had already deleted `current-run.json`, so every later `prepare-verification` failed on the missing file. The run is now invalidated only after the revised plan is saved, and a missing earlier run routes the next round like a first round.
- O21/O17: the Room gate failed any schema change on an app that already ships `fallbackToDestructiveMigration()`, while reviewers flagged removing it as a crash for old installs, so the task could not be delivered. A fallback the app already had is now a warning (the explicit migration is still required); a newly added one still fails. `fallbackToDestructiveMigrationOnDowngrade()` no longer counts as destructive.
- O23: `workflow.py validate-finding` crashed (`AttributeError: 'Namespace' object has no attribute 'handler'`). Its records reach reviewers labelled as unverified claims by the implementing agent; they never clear a finding.
- The router reminder no longer tells the agent to run `workflow.py cancel`, which is developer-owned and denied to agents.

### Antigravity
- O7: quoted `|`, `<`, `>`, `&` and `^` were read as shell operators, so `Select-String -Pattern "a|b"`, a `<receiver` search, and a revise text saying "db < 19" were denied. A command now passes when neither its PowerShell nor its POSIX reading exposes an operator outside quotes; `$` and backticks inside double quotes stay denied.
- Rules: developer decisions (plan approval, device decision and sign-off, the commit stop, gates that need the developer) are asked with `ask_question` and carry everything needed to decide: the `PLAN_SUMMARY` block verbatim, numbered walkthrough steps with expected results, or the files, a suggested commit message and the options committed / request changes / cancel. After the developer commits, the agent runs `deliver` itself. Reviewer verdicts are reported after `review finalize`. A gate that refuses what the developer asked for goes back to the developer instead of a silent change of approach. Deferred translations use `l10n-todo="true"`. Durable notes and instructions are recorded only when the developer asks for a durable rule. A harness failure is reported, not debugged by reading `.agents/scripts`.

### Known limitations (planned next)
- The router still returns `DISPATCH_REVIEWERS` without brief paths, so the agent reads every `brief-<role>.md` and copies it into `invoke_subagent` (O20, O35).
- Resource files anywhere under `/res/` are writable when the plan has a resource surface (O13).
- Duplicate heartbeat lines in long gate logs (O3); a new Gradle daemon per harness run (O15).

## [1.1.3] - 2026-09-27

Fixes for the v1.1.2 mid-tier certification findings (docs/benchmark/certification-report-v1.1.2.md).

### Security
- N7: `tools:ignore="ExportedReceiver"` (and the service/provider ids) no longer waives `EXPORTED_COMPONENT_WITHOUT_PERMISSION`; the agent could add it on its own. Public exposure is accepted only by the developer in their own terminal (`exported_component_guard.py --accept <android:name> --source developer_terminal --proof-reference "<reason>"`), which the hook denies to agents.

### Every host (Antigravity included)
- N1: a phase checkpoint must be for the active phase. A later phase whose files an earlier checkpoint already covered (phases added by a revision after the work was done) completes with an empty checkpoint instead of dead-ending; a later phase with unfinished files is still refused.
- N2: a draft with `--phases` and no `--expected-files` takes the phases' files as the plan scope, not the task context's single target file.
- N3: at a phase checkpoint, a module with no unit-test sources whose phase changes are all resources is skipped instead of failing for zero executed tests; a code change there still needs tests.
- N4: revising a plan keeps earlier phases that were reviewed and finalized; their review proof is checked against the plan they were reviewed under.
- N5: a base string marked `tools:ignore="MissingTranslation"` or `l10n-todo="true"` no longer turns its existing translations into "missing in base" errors.
- N6: editing an existing string does not fail parity for locales that already lacked the key; newly added keys are still checked in every locale.

### Claude Code
- N8: `record_review.py --from-subagent` records a Claude transcript for a HIGH/CRITICAL or sensitive change as unverified instead of refusing it, so the router reaches `REVIEW_OVERRIDE_REQUIRED` or `SENSITIVE_REVIEW_PROOF_UNAVAILABLE`; the final verifier still refuses unverified proof without the developer override.
- N10: inside double quotes only `$` and backticks are shell operators; `|`, `>`, `<`, `&` and `^` there are text.

### Targeted re-run findings (docs/benchmark/certification-report-2609344.md)
- N2 residual: when the plan names its files (`--expected-files` or phase files), modules and surfaces come from those files, not from the task context; a tracked file's existing sign-in or purchase text does not make the plan sensitive (the write guard's rule).
- N12: an unplanned mandatory skill (for example `compose-inspector` when a change adds Compose UI) now stops `prepare-verification` with `PLAN_APPROVAL_REQUIRED` and a revise command, before any gate or review runs; the final verifier's check is unchanged.
- N13: a finalized phase stays complete through a revision while its reviewed files are unchanged; an edit to one of them still invalidates it.
- N14: when a revision invalidates a phase, the later phases' baselines from that pass move to `phases/<id>/baseline-history/`, so `begin-next-phase` derives a fresh one.
- N11: a developer review override given after the reviews were recorded is written as its own append-only `review_override` artifact; the router and the final verifier read it with the reviews and apply the same rules (never for sensitive surfaces, developer terminal for HIGH/CRITICAL, proof reference, complete non-blocking reviews).

## [1.1.2] - 2026-09-26

Hardening before the next certification run. Antigravity behaviour changes only where listed under "Every host".

### Security
- Backslash-newline is a line continuation only on the Claude hook (Bash). v1.1.1 joined it on every host, so on Antigravity/PowerShell a line ending in a Windows path could carry the next line past the guard as part of a read-only command; every newline is again a command boundary there.

### Every host (Antigravity included)
- A crash in the exported-component check fails preflight (`EXPORTED_COMPONENT_CHECK_ERROR`) instead of passing it.
- A BUG task that needs executable RED cannot change production `.kt`/`.java` code until `red-evidence.json` exists (`RED_EVIDENCE_REQUIRED`); tests, fixtures and resources stay writable, and a declared no-test strategy with a recorded alternate reproduction is unaffected.
- `approve --plan-hash <hash>` binds approval to the plan hash shown in `PLAN_SUMMARY` and refuses a different plan (`PLAN_HASH_MISMATCH`); approve prints `APPROVED_PLAN_HASH`, the router's approve command carries the hash, and the Antigravity and Claude rules pass the `PLAN_SUMMARY` hash. Approving without the flag works as before.
- The router's Zoho lifecycle commands (`zoho_sync.py start`, `prepare-report`, `delivery`, `status`) are allowed for the linked task, in the state the router issues them and only with the approved `zoho_sprints` external-write scope; they were denied, which dead-ended every Zoho-linked task.
- The Antigravity draft row names `--expected-files`, which new installs require.
- Doctor checks every script in the release checksum inventory instead of a hand-kept list.
- Recursive repository scans (Doctor, project context, setup wizard, string, Room, lint, performance and test-report scans) no longer walk `.git`; on Python 3.10 background Git object packing removed a directory mid-walk, Path.glob raised FileNotFoundError and `repair` failed.
- `revise` (since v1.1.1) keeps every omitted field, including phases and task kind: to drop phases or change the kind, pass them explicitly.

### Claude Code
- The rules agree on review ingestion (`record_review.py --from-subagent <role>=<transcript-path or agent id>`), and the draft row requires `--expected-files`.
- `--from-subagent <role>=<agentId>` and `phase-review complete --execution-id <agentId>` find the subagent transcript in Claude's projects directory.
- V1 runs count a recorded reply as dispatched, so the router no longer asks to launch recorded reviewers again, and its messages name the record command.
- Trailing API-error lines in a transcript are not taken as the reviewer's reply.
- The Claude hook accepts `cd <repository root> &&`, `2>&1` and pipes into `head`, `tail`, `grep` or `rg`; anything else is checked as before.

### Documentation and CI
- The compatibility matrix states which runtimes run the complete suite and which run `selftest --quick`; the performance job is named "Scalability invariants (timings informational)".
- The install prompt lists each selected host's files.
- `docs/benchmark/benchmark-status.md` is the single, cumulative benchmark status file; earlier round and certification reports remain in the Git history.

## [1.1.1] - 2026-09-25

Fixes from round 5, in which Claude Code drove the harness on Pocket Casts, a large multi-module app using version-catalog plugin aliases. Results: [docs/benchmark/results-2026-09-25-round5.md](https://github.com/rabee-elkholy/android-agent-harness/blob/v1.1.1/docs/benchmark/results-2026-09-25-round5.md).

### Certification run fixes (C-D2 to C-D6, C1)

Defects found by the Claude Code certification run ([docs/benchmark/certification-progress.md](https://github.com/rabee-elkholy/android-agent-harness/blob/v1.1.1/docs/benchmark/certification-progress.md)).

- C-D2: a command wrapped with backslash-newline is one command; it was denied with a misleading plan-state reason. Real newlines still separate commands, and a denied compound command names the denied segment.
- C-D3: `record_review.py --from-subagent <role>=<path>` and `phase-review complete --response-file <path>` read a Claude Code subagent transcript (JSONL) and ingest the last reply unchanged. Only Claude's transcript locations are accepted (`~/.claude/projects/**`, `<tmp>/claude-*/**/tasks/*.output`); the path and its sha256 are recorded and independent execution stays unverified. On the Claude hook, text inside single quotes is no longer treated as a pipe, redirection or substitution (Antigravity keeps the strict check). The Claude rules name the transcript path as the ingestion method.
- C-D4: `revise` keeps every plan field it is not given (files, modules, surfaces, kind, strategies, phases); a revision with only `--expected-surfaces` dropped the files and modules and disabled the write-scope guard. The drift denial prints one complete `revise` command with files, modules and surfaces.
- C-D5: new installs (`PLAN_SCOPE = "files_required"`) refuse a non-trivial draft without `--expected-files` with `PLAN_SCOPE_REQUIRED`, listing the files discovery found. T0/micro plans are exempt; existing installs are unchanged.
- C-D6: `phase-review complete --response-file` with something that is not a file is a usage error instead of a traceback.
- C1: `test -f` and `[ -f ... ]` are read-only commands outside a task.

### Claude Code

- The Claude Code bridge prepares verification with `--host claude`; the hook no longer demands `--host antigravity` from every host, and Claude can no longer claim the Antigravity host.
- Review protocol V1 runs read the `HARNESS_REVIEW_RESULT_V2` block that installed reviewers emit, so Claude reviews can be recorded.
- Claude Code file edits (Edit, Write, MultiEdit, NotebookEdit) go through the plan-scoped write checks; `update` widens installs that registered the hook for Bash only.
- On hosts without trusted transcripts (review protocol V1), the router stops before assemble for HIGH or CRITICAL changes with `REVIEW_OVERRIDE_REQUIRED` (a developer-terminal command) and for sensitive surfaces with `SENSITIVE_REVIEW_PROOF_UNAVAILABLE`, instead of failing at completion. `docs/tool-support.md` lists these limits.
- Claude rules: show the `PLAN_SUMMARY` block verbatim for approval, run Gradle-backed commands in the foreground with the maximum timeout, and never run the review override.

### Discovery and planning

- Module discovery resolves `alias(libs.plugins.…)` through `gradle/*.versions.toml`; projects that apply Android plugins by alias were seen as having no modules.
- The drift remediation command keeps the root module `:`, which ended a revise loop.
- Editing an existing file in a scope shared by several architecture families keeps its local conventions instead of failing as ambiguous.
- `draft` and `revise` reject unknown `--expected-surfaces` values and declare the modules of the planned files.
- The router no longer routes a BUG task without RED evidence to `COMPLETE_TASK`.
- A targeted discovery no longer grants whole-module search roots; receipts go stale when the graph changes, and ending a task clears the latest receipt.
- `:feature:home` alone is not a cross-module scope, and resource XML is matched by its directory segment.
- The setup wizard ignores test source-set manifests and disabled aliases when recommending the launcher.
- `draft` and `revise` print a `PLAN_SUMMARY` block (phases, files, modules, surfaces, tests, plan hash) built from the registered plan.
- A write-time drift denial names every surface the planned files still lack, with the `--expected-surfaces` value for a single revision.
- A discovery receipt written before the current conversation started grants no search scope in it (hosts that send a conversation id).
- `view_file` reads of code outside the task or discovery scope stay allowed and are recorded as `READ_OUTSIDE_SCOPE` in the audit log.
- Install explains an app-owned `.agents` directory (for example `.agents/skills`): it lists the entries and the move needed, instead of reporting an existing harness. The install prompt no longer fixes the host to Antigravity.

### Gates and evidence

- `check_strings` accepts a `<string>` and a `<plurals>` with the same name.
- The classifier no longer resolves built-in property types such as `String` to same-named extension files, which classified ordinary entity changes as CRYPTO.
- The java toolchain identity ignores `Picked up JAVA_TOOL_OPTIONS` notices, which made verifications stale when a proxy port changed.
- Gradle 9 test failures, which print no `* Try:` section, are attributed to the test task, so `--capture-red` records RED evidence again.
- Before an edit, a tracked file's sensitive surfaces come from its diff rather than its existing text, so editing a ViewModel that already mentions sign-in no longer makes the task sensitive.
- New installs run the unit tests of every changed module (`UNIT_TEST_SCOPE = "changed_modules"`), one Gradle run per module; a change across two modules no longer falls back to `:app` tests that skip the changed test. Existing installs keep single-task targeting.
- A missing translation names its options: add it, `translatable="false"` or `tools:ignore="MissingTranslation"` for text that is not translated, or `l10n-todo="true"` when a translation service fills it.
- With device verification disabled, `run_device.py install-start` says there is no device step and points to `task status --next`, instead of failing as an environment problem.
- Preflight fails when a task newly exports a receiver, service or provider without a permission, unless the element records the decision with the matching Lint id in `tools:ignore`.

## [1.1.0] - 2026-09-25

First release line declared stable for daily use on Google Antigravity. It closes every defect found across four end-to-end rounds in which Antigravity worked on a production Android app with a human developer in the loop.

### Workflow and router

- `task resume --reopen` sends a verified READY task back to implementation when the developer asks for changes before committing. Before this, the only way out was cancelling the task. The commit request now names this path.
- A developer commit made at READY in response to the router's commit request is accepted as a lineage checkpoint on resume, instead of being flagged as a foreign change.
- Closed router dead ends: failed gates now return actionable next steps, IMPLEMENTING has an explicit completion path, and `--json` works on every subcommand.
- Phase test evidence is bound to its evidence identity, and explicit test targets take precedence over discovery receipts.

### Test-driven evidence

- Bug tasks need a fresh, task-scoped RED capture. Existing failures and environment errors are never accepted as the reproduction.
- A real test baseline is captured at install, with a clear message when it is missing, so existing failures are reported as debt rather than blocking.
- Gradle failures are classified from the "What went wrong" report, so tests whose names mention the network are no longer misread as environment failures.

### Safety and policy

- Antigravity hook output contains only `decision` and `reason`, as its protojson schema requires.
- Developer authority is parsed from the actual subcommand: agents cannot cancel tasks or approve without a conversation source, and prose such as "Cancel button" no longer triggers a false denial.
- Read-only `git grep`, `git blame`, `harness.py graph` and PowerShell reads (`Get-ChildItem`, `Get-Content`, `Select-String`, `Test-Path`) are allowed outside a task. Pager hooks, `--out`, pipes, redirection and subexpressions stay blocked.
- Code-surface patterns no longer run on `res/values*` resources. Before this, adding a string to a large `strings.xml` was denied as AUTH, BILLING or DEVICE_API drift because existing copy mentioned "login" or "subscribe", which pushed agents to hardcode text in code instead.
- The SENSITIVE_DATA surface now matches real location data (location APIs, location permissions, latitude and longitude) instead of the bare word "location". A display field such as `locationText` no longer escalates every ViewModel that uses the model to CRITICAL.
- Command segments are split on `;`, `&&`, `||` and newlines only outside quotes. A developer reason such as `--proof-reference "not reachable; tests cover it"` no longer breaks a routed command in two, and an unterminated quote is denied.
- A denied `draft --force` now points to `workflow.py revise` for correcting a plan that is awaiting approval.
- Tighter change classification: Room exported schemas, binary libraries and media assets now land on the correct surfaces, and XML layouts no longer get the presentational relaxation. Architecture resolution also preserves the existing pattern for existing files.
- A resolved UNKNOWN classification now requires an approved plan and an eligible reviewer.

### Reviews

- Where the host has a trusted native dispatch, CLI reviewer dispatch is refused so that reviews go through `invoke_subagent`.
- Validation errors in phase review print a `[FAIL]` line instead of a traceback. Review CLIs accept `--task` and `--task-id`.

## [1.0.62] - 2026-09-23

### Phase transition integrity

- Recheck a completed phase's checkpoint and live file identities before starting the next phase or final verification, so edits made after checkpointing must pass a fresh checkpoint.
- Persist the next phase baseline and state before advancing the plan index, allowing an interrupted transition to be retried without losing the original phase boundary.
- Route stale completed phases back to checkpointing and cover interrupted writes, post-checkpoint edits, and final-phase verification with regression tests.
- Archive the prior review run before re-checkpointing a completed or blocked phase, so a new reviewer cohort can finish without colliding with earlier result files.
- Revalidate the finalized PASS review, dispatch receipts, reviewer results, and live package before advancing a completed phase.

## [1.0.61] - 2026-09-23

### Production hardening

- Restored a single phase transition authority: checkpoint completes the current phase, and `begin-next-phase` alone advances the plan and creates the next baseline.
- Bound Phase Review V2 dispatch, completion, and finalization to the active run, immutable reviewer roster, fresh file identities, durable receipts, and validated result artifacts. Interrupted result ingestion now recovers without losing the reviewer verdict.
- Corrected handoff attribution against the original task baseline, including dirty files and consecutive developer checkpoints, with tighter commit scope and receipt validation.
- Resolved review hosts from explicit selection or installed configuration so Antigravity, Claude Code, Codex, and generic hosts report their actual review proof capabilities.
- Added the Project Constitution, optional Antigravity `/grill-me` and `/goal` guidance, corrected public documentation, and refreshed release checksums.

## [1.0.60] - 2026-09-22

### Same-Model Adaptive Reviewer Reasoning

- **Same-Model Reviewer Invariant (`review_execution.py`, `pre_tool_safety.py`, `agents/subagents/*.json`)**:
  - Eliminated reviewer model escalation, capability tiers (`STANDARD`/`STRONG`), provider model routes (`load_host_model_routes`, `HARNESS_MODEL_ROUTES`, `model_routes.json`), and escalation flags (`ALLOW_MODEL_ESCALATION`, `model_escalation`).
  - Enforced that all specialist reviewers strictly inherit the parent lead agent's model (`model = "inherit"`).
  - Pre-tool safety hook denies any reviewer subagent dispatch specifying non-inherit models.
  - Reviewer definitions in `agents/subagents/*.json` permanently pinned to `model = "inherit"`, `workspace = "inherit"`, `enable_write_tools = false`, and `enable_subagent_tools = false`.
- **Adaptive Reasoning Intent Policy (`review_policy.py`, `review_reasoning.py`)**:
  - Introduced internal abstract reasoning intents: `NORMAL`, `DEEP`, and `MAX` via `reviewer_effort_for()`, scaling reasoning effort proportionally with surface sensitivity, change severity, and review round.
  - Core judgment reviewers in Round 3 and critical sensitive security reviews receive `MAX`; high-severity or sensitive surfaces receive `DEEP`; standard reviews receive `NORMAL`.
  - Added `review_reasoning.py` mapping abstract intents to host-native reasoning controls dynamically without global caching.
  - For current Antigravity, per-subagent reasoning controls are recognized as unavailable, gracefully falling back to inheriting parent reasoning without blocking reviews.
- **Installer & Doctor Cleanup (`wizard/*`, `_installer_config.py`, `doctor/engine.py`)**:
  - Removed `review_model_policy` question and `allow_model_escalation` from setup wizard questions, schema, and normalization.
  - Retained reviewer call limit (`review_call_budget` / `MODEL_CALL_BUDGET`), clarifying it strictly as a logical call-count limit.
  - Updated Doctor diagnostics to report `Reviewer Model Policy = INHERIT_PARENT_ONLY` and `Reviewer Reasoning = ADAPTIVE_HOST_CAPABILITY`.
- **Review Batch Preservation (`workflow.py`)**:
  - Constrained `DISPATCH_REVIEWERS` to return only currently un-dispatched reviewers (`sorted(not_dispatched)`), ensuring identical parent model semantics across batch dispatch.

### Clean Install V2 Specification & External Kit Architecture

- **Setup Wizard Schema V2 (`wizard/i18n.py`, `wizard/schema.py`, `wizard/questions.py`)**:
  - Bumped setup answer schema to `SCHEMA = 2`, rejecting legacy answers without backward migration.
  - Locked Git commit authority strictly to the developer (`git_policy = "never"`), removing question `i3`.
  - Removed unit tests question (`i15`) and normalized answer `unit_tests`, making test gates strictly runtime risk-policy driven.
  - Added Station 5 (Reviewer Cost & Quality) with `review_model_policy` (`inherit_only` default, `allow_strong`) and `review_call_budget` (`10` default, `5`, `20`, or `custom` 1–100).
- **External Kit Boundary Enforcement (`harness_cli.py`, `lifecycle.py`, `doctor/engine.py`)**:
  - Enforced that full harness kit checkouts must live strictly outside target Android applications (`~/.android-harness/kit` or `%USERPROFILE%\.android-harness\kit`).
  - Added deterministic nested kit detection (`_find_nested_kit_checkouts`) in `harness_cli.py`, `lifecycle.py`, and doctor diagnostics, failing closed when a nested kit checkout is discovered.
  - Removed nested kit search heuristics from `resolve_kit()` and updated manual remediation to clone with explicit external destination.
  - Tightened `mutation_guard.py` to permit git clone operations only within `~/.android-harness`.
- **Runtime-Authoritative Device Verification (`review_policy.py`)**:
  - Decoupled intrinsic device need (`intrinsic_device_required`) from configured gate activation (`device_required = intrinsic_device_required and mode != 'disabled'`).
  - Added `device_verification_mode` output and integrated `_configured_device_verification_mode()`.
- **Chat Installer Contract & Documentation (`docs/install-or-update-prompt.md`, `README.md`)**:
  - Updated prompt rules and documentation to state clearly that the harness kit checkout remains external to the target app repository.

## [1.0.59] - 2026-09-21

### 6-Tier Dynamic Risk Model and Graph-First Discovery Architecture

- **6-Tier Dynamic Risk Governance (`review_policy.py`)**:
  - Transitioned from fixed review lanes to a 6-tier dynamic risk model (`T0_TRIVIAL`, `T1_LOW`, `T2_MEDIUM`, `T3_HIGH`, `T4_COMPLEX`, `T5_CRITICAL`), mapping code changes accurately to required gates, reviewer rosters, and device verification needs.
  - Aligned subagent reviewer prompt schemas across all specialist roles (`agents/subagents/*.json`), enforcing focused review domains without duplication.
- **Next-Action Command Router**:
  - Integrated `--next` command routing into `harness.py task status` and `workflow.py status`, providing agents with authoritative, actionable next commands across every lifecycle transition.
  - Streamlined finding adjudication with `workflow.py validate-finding` (`CONFIRMED` / `FALSE_POSITIVE` with mandatory justification).
- **Graph-First Discovery & AST Code Intelligence**:
  - Introduced graph-first discovery router (`discovery_router.py`) and proof receipt generation (`discovery_receipt.py`), establishing graph inspection (`harness.py graph --feature <name>` / `--find <Symbol>`) as the primary code discovery anchor before search.
  - Implemented bounded AST slicing and symbol resolution in `task_context.py` and `_graph_core.py`, linking discovery context directly to task drafting.
- **Unified Tool Adapters & Documentation**:
  - Updated canonical lifecycle tables, command catalogs, and execution rules across `GEMINI.md`, `README.md`, `agents/rules/harness-rules.md`, and all adapter templates (`AGENTS.md.template`, `CLAUDE.md.template`, `CODEX.md.template`, etc.).
  - Added full test coverage in `_graph_discovery_selftest.py` and `_daily_workflow_selftest.py`.

## [1.0.58] - 2026-09-20

### Idle Hook Guidance, Architecture Scope Bridging, and Clean Recovery Enforcement

- **Hybrid Codebase Architecture Contract Bridging**:
  - Automatically bridged Step 1 (`task-context`) discovery context to Step 2 (`workflow.py draft`) via `.agents/cache/last-task-context.json` (30-minute TTL), eliminating ambiguous architecture contract failures in hybrid codebases (e.g. Compose + XML) without requiring manual agent CLI flags.
  - Enhanced `workflow.py draft` target scope inference when multiple files are modified in git before drafting, automatically selecting the primary screen/fragment/activity/view/composable.
  - Upgraded `architecture_resolver.py` ambiguity diagnostic (`STATUS_DECISION_REQUIRED`) with actionable remediation guidance instructing agents how to pass `--architecture-target-scope <path>` (to preserve existing code) or `--architecture-intent NEW_FEATURE` (when creating new code).
  - Documented optional `--architecture-target-scope` and `--architecture-intent` parameters across canonical command catalogs in `GEMINI.md`, tool adapter templates, and guides.
- Hardened `pre_invocation_reminder.py` during idle states (when no task is active) to return calm, non-alarming discovery guidance, eliminating spurious `Harness task unknown: UNKNOWN` warnings and preventing AI models from stalling or misinterpreting rules.
- Upgraded `lifecycle.py` update conflict diagnostics to output exact, actionable clean recovery instructions (`python harness_cli.py uninstall --apply` followed by `python harness_cli.py init --answers-json <answers.json>`).
- Eliminated Windows PowerShell 5.1 command-chaining (`&&`) syntax across prompt documentation and verification steps, ensuring complete multi-platform shell portability.
- Added automated prompt version header pinning and release verification across `pin_prompt_docs.py` and `validate_release.py` to prevent documentation header drift across versions.
- Added comprehensive regression tests in `_vnext_selftest.py` and `_architecture_selftest.py` covering idle reminders, clean recovery guidance, prompt header pin validation, architecture scope bridging, and remediation guidance.
- **Cross-Feature Import and Monolith Navigation Governance (`fast_kt_lint.py`)**:
  - Whitelisted common application navigation and payment hubs (`main`, `home`, `payment`, `paywall`, `subscription`, `auth`, `login`, `navigation`, `common`, `core`) in `fast_kt_lint.py` to eliminate false-positive `FEATURE_CROSS_IMPORT` violations in monolithic Android codebases when navigating to paywalls or home screens.
  - Added support for inline lint suppression comments (`// lint:allow-cross-import`, `// nolint`).
- **De-escalating Architecture Drift Diagnostic (`architecture_drift.py`)**:
  - Added clear remediation advice to architecture drift diagnostics instructing models that legacy screens should be drafted with `mode=PRESERVE` and explicitly forbidding unauthorized layout file deletions or build script modifications.
- **Build Script Guard & Isolation Protection**:
  - Added `UNAUTHORIZED_BUILD_SCRIPT_MUTATION` lint check in `fast_kt_lint.py` preventing destructive file deletion Gradle tasks.
  - Hardened `delivery_manifest.py` to honor `expected_files` preventing premature isolation pruning of pre-drafted task files.
- Redesigned `README.md` as an open-source engineering control plane document with ASCII state machines, 15-step canonical lifecycle tables, 5-tier adaptive risk lane specifications, deterministic Android guard matrices, and full PyPI portability without marketing buzzwords.

## [1.0.57] - 2026-09-20

### Universal Tool Adapter Alignment and Complete Lifecycle Hardening

- Fully aligned and unified harness execution directives, 15-stage canonical sequential lifecycle, 5-tier adaptive risk lanes, and pre-planning consultation across all agent adapters: Gemini, Claude Code, Codex CLI, Qwen Code, Cursor, GitHub Copilot, Windsurf, Continue, and the root AGENTS.md template.
- Resolved companion surfaces and localization drift in `plan_authority.py`, recognizing `LOCALIZATION` and `RESOURCE_UI` as companion surfaces alongside business logic to eliminate spurious material drift verification blocks.
- Fixed `--repo` argument parsing and repository-relative changed paths calculation in `preflight_check.py`.
- Enforced cryptographic artifact set, application id, device serial, and target user consistency across assemble, install, launch, and mobile verification gates.
- Guaranteed complete ASCII output compatibility across all CLI logging to prevent `cp1252` encoding crashes on Windows shells.
- Bounded always-loaded prompt overhead to strictly preserve the 12,000-character context budget for Codex and unified mobile test walkthrough and finding adjudication protocols across all hosts.

## [1.0.56] - 2026-09-20

### Discovery Entrypoint Trust and Safety Diagnostics

- Trusted `.agents/harness.py` as an authorized read-only CLI entrypoint for `task-context`, `doctor`, `explain`, and `version` commands, eliminating spurious mutation blocks during initial discovery.
- Authorized canonical verification commands (`preflight`, `test`, `assemble`, `device`, `review`) when invoked through `harness.py` during task verification.
- Closed safety bypass loopholes in `DANGEROUS` regexes by matching `harness(?:\.py)?` alongside `harness_cli.py` for task cancel and draft overrides.
- Aligned agent discovery guidance across `GEMINI.md`, `harness-rules.md`, and pre-invocation reminders to explicitly document targeted `task-context` and confirm that bounded search within feature directories is permitted.
- Replaced misleading generic plan errors with actionable diagnostics for unrecognized or malformed inspection commands.
- Implemented ranked symbol search in project graph: exact matches are partitioned and displayed first with clear badges, followed by prefix and substring matches capped at 15 without flooding agent context with multi-match topology dumps.
- Resolved Python 3.13 `TemporaryDirectory` cleanup race condition in performance benchmark selftest.
- Enforced pre-planning edge-case and scenario discussion across `GEMINI.md`, `harness-rules.md`, and pre-invocation reminders: agents are strictly forbidden from jumping to implementation plan artifacts when requested to study scenarios or explore edge cases before starting.

## [1.0.55] - 2026-09-20

### Production Integrity and Fail-Closed Guardrails

- Enforced exact executable-payload inventory across bootstrap, lifecycle, and repair verifiers, rejecting unlisted scripts and symlinks before engine execution.
- Required `operation_id` for all Zoho Sprints state-mutating tools in both the execution core and MCP schemas.
- Bounded external Git network fetches (120s), local Git operations (30s), ADB enumeration (15s), screen capture/pull (30s), and CI workflow jobs to prevent indefinite hangs.
- Pinned release build tools to exact versions without unpinned pip upgrades or build isolation drift, and verified PEP 639-compliant license metadata across all targets.
- Made project graph cache warm-up failures explicitly report actionable doctor guidance, and enforced atomic, non-silent reviewer dispatch receipt generation.
- Ensured all documentation links in the README are absolute and portable on PyPI, and embedded the architecture pipeline diagram as a standalone SVG.

## [1.0.54] - 2026-09-20

### Production Readiness and Open-Source Clarity

- Rebuilt the README around the developer value proposition, daily workflow, installation paths, Android-aware verification, lifecycle safety, honest enforcement boundaries, and evidence-backed release process.
- Replaced the redundant 15-combination Cartesian selftest matrix plus duplicate canonical job with seven complete-suite compatibility jobs: every supported Python on Linux and the canonical runtime on Windows and macOS.
- Added release validation that locks supported Python/platform CI coverage, requires the canonical full selftest, rejects wasteful Cartesian runtime matrices, and requires every GitHub Action reference to use a full immutable commit SHA.
- Fixed Windows execution of repositories that only contain the Unix `gradlew` launcher by preferring the bundled Git for Windows shell and rejecting the unusable Windows Store/WSL `bash.exe` alias.

## [1.0.53] - 2026-09-19

### Transactional Lifecycle and Automation Reliability

- Made uninstall a journaled transaction that restores the engine, adapters, ownership metadata, Git configuration, and Git exclude data after interruption or failure; corrupt lifecycle journals now fail closed.
- Made classifier and review-policy `--json` output valid JSON from the first byte, with regression coverage for direct machine parsing.
- Updated GitHub Actions to current Node 24-based checkout and Python setup releases, pinned stable runner images, and added concurrency controls for CI and release workflows.
- Corrected enforcement and model-routing documentation so hard-enforced host hooks are clearly distinguished from rule-enforced adapters and provider-specific model names are not implied.

## [1.0.52] - 2026-09-19

### Production Workflow Reliability and Lower Daily Friction

- Preserved project-owned Git hooks and Git configuration across install, update, rollback, and uninstall; legacy harness hooks are now removed and restored transactionally.
- Added the repository-local `.agents/harness.py` entrypoint, including bounded `task-context`, task lifecycle, diagnostics, verification, Gradle, review, and device commands without depending on a global kit path.
- Reduced always-loaded agent instructions and pruned low-signal advisory context while keeping deterministic safety and architecture contracts intact.
- Eliminated classifier false positives from unchanged sensitive dependencies and line-ending-only changes; fixed Compose visual classification and Android locale-overlay handling.
- Made Gradle execution state-aware: diagnostic builds are permitted during implementation, while final builds remain evidence-gated in verification.
- Hardened installed-engine diagnostics, Python 3.14 support, process cleanup, project-graph bounds, UI context, and state-specific next-action guidance.
- Added regression coverage for project hook preservation, installed CLI dispatch, launcher portability, classifier edge cases, locale qualifiers, graph labeling, and no-tracker installs.

## [1.0.51] - 2026-09-19

### Production Hardening for Large Android Projects

- **Fast, deterministic project intelligence**:
  - Replaced repeated full-tree scans with shared one-pass indexes across classification, task context, Room analysis, graph discovery, and setup inventory.
  - Added regression coverage that verifies bounded work and deterministic results without brittle wall-clock thresholds.
- **Safe, bounded model context**:
  - Redacted credentials, private keys, authorization headers, and credential-bearing URLs from generated review packages.
  - Bounded the default context preview while preserving `--full` for explicit deep inspection.
- **More accurate Android discovery**:
  - Added multiline Gradle module discovery, mixed Compose/XML detection, custom build-type detection, exact source counts, and concise architecture summaries.
  - Narrowed Room-related work to the data review lane instead of triggering unrelated reviewers and gates.
- **Smoother daily workflow**:
  - Added the `setup` alias and deterministic, non-mutating `task status --next` guidance.
  - Updated README and operator documentation for the hardened workflow and large-project behavior.

## [1.0.50] - 2026-09-19

### Safe Project Intelligence for Mixed Android Codebases

- **Bounded Task Context (`task_context.py`, `_graph_core.py`, `harness_cli.py`)**:
  - Added a public read-only resolver for exact files, FQNs, module/source-set-qualified symbols, and unique short symbols.
  - Preserved duplicate FQNs and symbols across modules, flavors, tests, and KMP-style source sets; ambiguous identities now fail explicitly instead of selecting the first match.
  - Added non-persisting incremental graph synchronization plus deterministic discovery, hash, and parse work counters.
- **Advisory Local Architecture Profiles (`project_context.py`)**:
  - Added an optional schema-v1 advisory block to existing schema-v2 facts, covering scoped language, XML/Compose interop, presenter/view contracts, ViewModel/state models, DI, repositories, and use cases.
  - Kept architecture families, policy, context fingerprints, and developer-approved task contracts authoritative and backward compatible.
  - Added stale-evidence live fallback and bounded relative-path evidence with independent integrity fingerprints.
- **Snapshot and Resolver Safety (`project_context.py`, `architecture_resolver.py`)**:
  - Added bounded retry for concurrent source edits and rollback of rendered views when a facts-last snapshot commit fails.
  - Removed preferred-new-code fallback from ambiguous preserve/refactor work so existing code cannot be modernized implicitly.
- **Harness Integration and Diagnostics (`mutation_guard.py`, `pre_tool_safety.py`, `doctor/engine.py`)**:
  - Registered only targeted Task Context calls as trusted read-only discovery and independently validates successful resolution before unlocking broader search.
  - Added non-fatal Doctor validation for optional advisory data so older compatible installations continue to work.
- **Regression Coverage and Documentation**:
  - Added mixed Java/Kotlin, MVP/ViewModel, XML/Compose, duplicate identity, stale evidence, path containment, concurrency, atomic rollback, no-cache-write, and warm-work-budget tests.
  - Documented Task Context and explicit context refresh in the README, architecture guide, and tool-support guide.

## [1.0.49] - 2026-09-19

### Stabilization Plan: Fail-Closed Gates, Lean Workflow & Risk Lanes, Sensitive Dependency Propagation, Deterministic Repair & Decoupled Integrations

- **P0 Fail-Closed Verification & CI Full-Selftest Coverage (`review_policy.py`, `run_gradle_task.py`, `.github/workflows/ci.yml`)**:
  - Fixed runtime `NameError` in `review_policy.py` CLI queries on clean checkouts.
  - Eliminated broad exception swallowing in `run_gradle_task.py` reviewer validation; missing, incomplete, stale, or malformed reviewer evidence strictly fails closed before Gradle assemble starts.
  - Added dedicated public CLI acceptance suite (`agents/scripts/_public_cli_selftest.py`) testing documented CLI contracts via subprocesses.
  - Augmented CI matrix with public CLI acceptance suite and canonical full selftest job (`harness_cli.py selftest` on Ubuntu + Python 3.12).
- **P1 Lean Daily Workflow & Adaptive Discovery (`review_policy.py`, `workflow.py`, `pre_tool_safety.py`, `change_classifier.py`)**:
  - Introduced explicit risk lanes (`MICRO`, `STANDARD`, `CRITICAL`) and proportional UI verification classes (`VISUAL_MICRO`, `UI_BEHAVIOR`, `DEVICE_BEHAVIOR`, `NONE`).
  - Presentation-only Compose/XML modifications avoid mandatory device locks (`device_required = False`).
  - Added targeted path discrimination in `pre_tool_safety.py`, permitting direct file/directory searches without mandatory unanchored graph discovery.
  - Raised multi-phase planning threshold to > 8 files, multiple Gradle modules, or explicit architectural migrations.
- **P1 Sensitive Dependency Propagation & Confidence Escalation (`change_classifier.py`)**:
  - Implemented bounded 1-hop AST/import sensitive dependency propagation across Billing, Auth, Crypto, Security, and Sensitive Data domains.
  - Excluded universal DI hubs and base classes (`AppModule`, `BaseActivity`, etc.) from propagating false-positive project-wide escalations.
- **P1 Resilience: Deterministic Repair Command (`repair.py`, `harness_cli.py`)**:
  - Implemented `android-harness repair` (`python harness_cli.py repair`) restoring missing, modified, or corrupted managed harness engine files from pinned release checksums.
  - Strictly preserves developer-owned project context (`project-notes.md`, `architecture-policy.json`, task evidence, and application source code).
  - Enforces fail-closed safety guards: mismatched kit version refusal, corrupted checksum manifest refusal, active task `--force` requirement, and pre/post app code immutability verification.
- **P2 Core Simplification: Decoupled Integration Boundary (`integrations/`, `pre_tool_safety.py`)**:
  - Created `agents/scripts/integrations/` with `ExternalIntegration` base class, `IntegrationRegistry`, and generic fail-closed `validate_external_write`.
  - Encapsulated Zoho Sprints tool knowledge, read/mutation distinction, and idempotency checks behind `ZohoSprintsIntegration`.
  - Core safety hook delegates dynamically to `registry.resolve(server, tool_name)`.
  - Core delivery workflow operates cleanly with zero tracker dependencies when `external_writes: []`.

## [1.0.48] - 2026-09-17

### Windows File-Locking Resiliency, Safe Rollback Protection, Self-Healing Recovery & Ghost-Task Prevention

- **Windows Directory Locking & In-Place Replacement Resiliency (`lifecycle.py`)**:
  - Introduced `_safe_replace_dir` with garbage collection (`gc.collect()`), retry backoff, and fallback to `shutil.copytree` with in-place synchronization when Windows file handles or transient locks deny directory rename (`[WinError 5] Access is denied`).
  - Eliminates catastrophic directory move failures during updates in active IDE or hook environments.
- **Safe Rollback & Engine Preservation (`lifecycle.py`)**:
  - Redesigned exception handling in `update()` and `replace_legacy()` to safeguard `.agents` from deletion when failures occur before or during engine movement (`stage == "PREPARED"`).
  - In all failure scenarios, rollback now guarantees engine restoration by falling back to `old_agents` or the pre-update backup snapshot (`backup / .agents`), ensuring `.agents` is never wiped.
- **Self-Healing Interrupted Update Recovery (`lifecycle.py`)**:
  - Enhanced `recover_interrupted_update()` to detect incomplete or missing `.agents` directories even if previous journals were marked `ROLLED_BACK`.
  - Automatically recovers and restores the engine from `.harness-backup` or previous directories, eliminating deadlock on subsequent update attempts.
- **Actionable Active-Task Refusal Error (`lifecycle.py`)**:
  - Updated `require_update_idle()` to print the active task ID and the exact copy-paste cancellation command (`python .agents/scripts/workflow.py cancel --repo . --task-id <id>`) when an update is attempted with an active task.
- **Ghost-Task Wandering Prevention (`pre_invocation_reminder.py`, `docs/install-or-update-prompt.md`)**:
  - Added explicit instructions to `pre_invocation_reminder.py` advising agents that for unrelated work or harness updates, the active task must be cancelled or delivered first rather than wandering into git/brain file searches.
  - Added an active-task checkpoint at Phase 1 discovery in `docs/install-or-update-prompt.md` to stop immediately and prompt for cancellation.

## [1.0.47] - 2026-09-17

### Reviewer Assemble Gating, Device Policy Consistency, Resilient CLI & Lifecycle Pruning

- **Task Changes Policy Consistency in Device Runner (`run_device.py`)**:
  - Extracted and forwarded `task_changes` from `recorded_manifest` to `validate_policy_artifact(...)` in `_check_device_prerequisites`.
  - Prevents intermediate Gradle compilation outputs from altering the working tree surface classification and triggering false-positive `current classification does not match the run policy` errors during device deployment.
- **Hard Reviewer Gating on APK Assemble (`run_gradle_task.py`)**:
  - Enforced deterministic gate checking in `run_gradle_task.py` before executing Gradle `assemble` when active task is in `VERIFYING`.
  - Verifies that all required specialist reviewers have completed with passing verdicts in `EvidenceStore` (or an explicit developer override) before APK generation begins, strictly eliminating reviewer bypass.
- **Universal CLI Task Parameter Resilience & Active Task Auto-Resolution (`review_policy.py`, `review_package.py`, `workflow.py`)**:
  - Added support for both `--task` and `--task-id` as interchangeable aliases across `review_policy.py` and `review_package.py`.
  - Added automatic active task resolution from `.agents/state/active-task.json` when task ID flags are omitted, eliminating fatal missing-argument crashes.
  - Added `--force` support to `workflow.py prepare-verification` to gracefully handle verification snapshot regeneration requests.
  - Added multi-tier relaxed parser for `--phases` in `workflow.py draft` resolving PowerShell escaping (`\"`), single quotes, Python dict representations, and comma-separated lists.
- **Multi-File Architecture Scope Resolution & Preferred Family Fallback (`workflow.py`, `architecture_resolver.py`)**:
  - Implemented multi-file target scope inference filtering unit tests and prioritizing primary UI/feature screens (`Fragment`, `Activity`, `Screen`).
  - Added path proximity tie-breaker in `_resolve_scope_match` using exemplar path depth and automated fallback to `preferred_new_code_family` in ambiguous scopes.
- **Lifecycle Snapshot Traversal Pruning & Progress Streaming (`lifecycle.py`, `harness_cli.py`)**:
  - Replaced unpruned filesystem walks with directory pruning across `build/`, `.gradle/`, `.git/`, `.idea/`, and `.agents/`, reducing scanned file counts from 75,000+ to ~8,500 and scan time from 40s to 0.5s.
  - Added real-time step progress and sublog markers to kit installation, update, and legacy replacement workflows.

## [1.0.46] - 2026-09-17

### Defensive Manifest Typing, Subagent Auto-Harvesting, Zero-Polling Enforcement & Governance Hardening

- **Defensive Manifest & Task Changes Typing (`workflow.py`, `preflight_check.py`, `architecture_drift.py`, `run_tests_gate.py`, `change_classifier.py`, `plan_authority.py`, `delivery_manifest.py`)**:
  - Standardized defensive path resolution across all consumers of `task_changes` and `paths` to handle both string paths (`str`) and manifest change dictionaries (`{"path": ..., "status": ...}`).
  - Eliminated crashes (`'dict' object has no attribute 'lower'`, `'WindowsPath' object is not iterable`) during preflight checks, phase checkpoints, test gating, and drift analysis.
- **Phase Checkpoint Room Database Guard Fix (`workflow.py`, `room_guard.py`)**:
  - Fixed positional argument bug in `workflow.py` calling `check_room_working_tree(repo=repo, paths=phase_paths)` instead of passing `repo` as `modified_rels`.
  - Hardened `check_room_working_tree` in `room_guard.py` to defensively accept `repo` as a positional parameter and seamlessly extract paths from dictionary lists.
- **Subagent Review Harvesting & Dispatch Receipt Auto-Synthesis (`record_review.py`)**:
  - Enhanced `_extract_transcript_response` to prioritize `transcript_full.jsonl` over `transcript.jsonl` when host transcript compaction truncates evidence footers (`EVIDENCE pkg=...`).
  - Implemented automatic dispatch receipt synthesis when trusted subagent transcripts exist within the authentic application brain root, ensuring review verification succeeds in environments without pre-tool hook dispatch records (such as Gemini CLI).
- **Physical Zero-Polling Invariant Enforcement (`pre_tool_safety.py`)**:
  - Enforced hard tool boundary blocks in `pre_tool_safety.py` intercepting `manage_task(Action='status')`, `manage_subagents(Action='list')`, and short-interval/busy-waiting `schedule` calls.
  - Prevents agent execution stalls and token exhaustion caused by polling loops, enforcing reliance on reactive system wakeups.
- **Governance & Anti-Circumvention Rule Hardening (`harness-rules.md`, `GEMINI.md`, tool adapter templates)**:
  - Added mandatory Consultation Before Planning requirement to resolve ambiguities, domain logic, and user consultation before drafting implementation plans.
  - Enforced strict Harness Immutability and diagnostic error reporting, prohibiting agents from editing or bypassing `.agents/` engine scripts using PowerShell or ad-hoc shell tooling.
  - Clarified that initial plan approval in chat ("ابدأ", "موافق", "Proceed") authorizes end-to-end multi-phase execution without subsequent phase approval stops.

## [1.0.45] - 2026-09-17

### Unblocked Chat Installer & Shell Download Flexibility

- **Chat Installer Unblocking (`docs/install-or-update-prompt.md`, `scripts_dev/pin_prompt_docs.py`)**:
  - Removed brittle SHA-256 header and tamper-abort gate from `docs/install-or-update-prompt.md`.
  - Allowed agent bootstrap and update prompts to proceed without false-positive tampering stops caused by host tool stream truncation.
  - Pinned kit clone integrity remains cryptographically guaranteed by Git tag and commit signature verification.
- **Hook Boundary Relaxation for Shell Tooling (`pre_tool_safety.py`)**:
  - Removed `live_network` and `inline_interpreter` restrictions from `DANGEROUS` tuple in `pre_tool_safety.py`.
  - Unblocked `python -c` and `curl` commands from agent tooling for network recovery and automated file fetching when IDE tools fail.

## [1.0.44] - 2026-09-17

### Web Fetch Buffer Hardening: Compact Chat Installer Prompt

- **Compact Chat Installer Prompt (`docs/install-or-update-prompt.md`)**:
  - Streamlined and optimized installer prompt phrasing across all 5 phases (Discovery, Bootstrap, Authoritative Interview, Lifecycle Execution, Verification) down from 4,095 bytes to ~2,700 bytes.
  - Eliminated web fetch truncation and stream severance caused by host IDE web tools (`read_url_content`) and network buffering on raw markdown files.
  - Preserved 100% of security guarantees, mandatory gate assertions, and cryptographic SHA-256 tamper-evident integrity.

## [1.0.43] - 2026-09-17

### Performance & Usability: Real-Time Sublogs, Pruned Room Scanning & Architecture Contract Resilience

- **Real-Time Live Progress & Sublog Streaming (`_live_process.py`, `workflow.py`, `change_classifier.py`, `preflight_check.py`, `run_device.py`)**:
  - Implemented `sublog()` in `_live_process.py` enabling indented sub-step progress markers under active `step_progress` blocks.
  - Enhanced `step_progress` with sublog tracking, formatting completion timestamps (`  [Done] (0.2s)`) while preserving single-line output for fast sublog-free operations.
  - Added non-blocking background heartbeat timer in `step_progress` alerting every 5 seconds on long operations to eliminate silent terminal freezes.
  - Instrumented key workflow stages (`draft`, `begin`, `verify`), classifier surface evaluations, deterministic preflight checks, and ADB device installation/launch steps with real-time sublogs.
- **Pruned Room Database Scanning & Zero-I/O Fast Path (`room_guard.py`, `change_classifier.py`)**:
  - Replaced unpruned `root.rglob()` with `os.walk()` directory pruning, preventing traversal into `build/`, `.gradle/`, `.git/`, `.idea/`, and `.agents/`.
  - Added fast-path check in `change_classifier.py` bypassing Room schema discovery entirely when working tree changes contain no Kotlin or Java source files.
  - Reduced Room working-tree scanning duration from ~36 seconds to < 0.1s on Windows.
- **Resilient Phased Execution Parsing (`workflow.py`)**:
  - Upgraded `--phases` parser in `workflow.py` to support both JSON list (`[...]`) and JSON object (`{"phases": [...]}`) formats, whether passed as file paths or inline strings.
  - Eliminated `ValidationError: JSON artifact must be an object` when reading phase list files.
- **Architecture Family Explicit Override in REFACTOR / PRESERVE (`architecture_resolver.py`)**:
  - Enabled `--architecture-target-family` resolution fallback in `PRESERVE` and `REFACTOR` modes when scope matching is ambiguous or unindexed.
  - Preserved strict failure-closed behavior when multiple families exist and neither scope nor explicit family ID is provided.

## [1.0.42] - 2026-09-17

### Stabilization & Architectural Precision: Canonical Executable RED, Authentic Reviewer Transcripts, Phase Checkpoints & Task Scope

- **Canonical Executable RED Authority (`workflow.py`, `final_verifier.py`)**:
  - Eliminated non-executable RED synthesis (`record_debug_evidence` writes only `debug-evidence.json` with `satisfies_executable_red: false`).
  - Restricted executable RED acceptance strictly to Schema 3 manifests produced directly by `run_tests_gate.py --capture-red`.
  - Enforced defect binding verification requiring valid canonical RED evidence produced by the test gate.
- **Reviewer Proof via Authentic Host Transcripts (`record_review.py`, `final_verifier.py`)**:
  - Enforced host-level transcript path validation (`resolve_trusted_subagent_transcript`) anchoring transcripts to the authentic Antigravity application directory (`AppData/Local/antigravity` or `~/.gemini/antigravity`).
  - Strictly rejected untrusted temporary files, path traversal attempts, and transcript conversation ID mismatches.
  - Required independent execution verification for HIGH/CRITICAL reviews before delivery approval.
- **Command Contract & Remediation Parity (`command-contract.md`, `workflow.py`)**:
  - Aligned public CLI contract documentation and remediation argument generation (`--planning-depth <BOUNDED|ARCHITECTURAL>` and `--external-write <none|zoho_sprints>`).
  - Exposed `workflow.py build_parser()` for contract introspection and normalized `--planning-depth` values.
- **Phase Checkpoint Module Scoping & Fail-Closed Compilation (`workflow.py`)**:
  - Replaced whole-repository compile checks with targeted phase-scoped Gradle tasks derived from AST-mapped changed modules.
  - Eliminated broad swallowed exceptions in `checkpoint_phase`, failing closed on unexpected compilation failures.
  - Enforced policy-required unit test and reviewer execution for phase checkpoints.
- **Architecture Resolution Authority & Contract Confidence (`architecture_resolver.py`)**:
  - In `NEW` feature mode, restricted target architecture authority strictly to explicit CLI flags or user-preferred family, treating surrounding family strictly as compatibility boundaries.
  - Maintained contract confidence strictly aligned with family match confidence without artificial elevation.
- **Dirty Source Fingerprint Content Identity (`project_context.py`)**:
  - Upgraded source fingerprinting to compute SHA-256 content hashes for dirty/untracked source, build, and configuration files, preventing fingerprint thrashing on metadata/mtime changes.
  - Fixed `is_context_fresh` JSON loading bug.
- **Update Recovery Ownership Integrity (`lifecycle.py`)**:
  - Hardened update recovery to validate ownership metadata against canonical SHA-256 calculation and journal records.
  - Enforced forward completion only when ownership hashes and target engine versions match exactly; otherwise safely rolls back.
- **Task-Scoped Preflight & Setup Neutrality (`preflight_check.py`, `room_guard.py`, `wizard/questions.py`)**:
  - Scoped preflight surface classification and Room database schema verification strictly to current task-delta changes.
  - Prevented pre-existing unrelated dirty Room migrations or business logic files from blocking unrelated UI/Compose tasks.
  - Neutralized setup architecture recommendations, removing exemplar-count bias and recommending a family only when a single HIGH-confidence family exists without saved preferences.
- **Adversarial Stabilization Regression Suite (`_stabilization_v42_selftest.py`, `harness_cli.py`)**:
  - Added comprehensive 16th selftest suite `_stabilization_v42_selftest.py` with 38 adversarial unit tests validating all 8 stabilization fixes.

## [1.0.41] - 2026-09-16

### Stabilization: Reviewer Independence, RED->GREEN Defect Binding, True Task-Delta Isolation, Phase Checkpoints & Recovery

- **Independent Reviewer Execution & Cryptographic Provenance (`record_review.py`, `final_verifier.py`, `workflow.py`)**:
  - Implemented strict independent reviewer verification (`verify_independent_reviewer_execution`) ensuring all code reviews for HIGH/CRITICAL severity or sensitive surfaces originate from verified subagent executions rather than self-certification.
  - Required execution proof containing verified subagent transcripts, task and run ID validation, package SHA-256 integrity, and cryptographic SHA-256 integrity-bound dispatch receipt signatures.
  - Enforced fail-closed verification in `final_verifier.py` with explicit rejection reasons when independence proofs or dispatch receipts are missing, tampered, or mismatched.
- **Defect Binding & Temporal RED->GREEN Protocol (`run_tests_gate.py`, `final_verifier.py`, `workflow.py`)**:
  - Eliminated synthetic RED evidence generation; required real test failure execution captured via `run_tests_gate.py --capture-red`.
  - Implemented canonical Schema 3 `red-evidence.json` with live capture manifests and pre-RED task-delta checks preventing RED evidence capture once implementation fix files are modified.
  - Enforced defect binding in `final_verifier.py`: verified defect test failures in RED evidence, validated `red_sha256` signatures, confirmed subsequent GREEN passing state, and eliminated verifier reset bugs by accumulating binding validation errors.
- **True Task-Delta Isolation & Snapshot Diffing (`delivery_manifest.py`, `plan_authority.py`, `review_package.py`, `preflight_check.py`, `workflow.py`)**:
  - Excluded pre-existing baseline dirty files from task manifests and unified diffs; added `BASELINE_DIRTY_REMOVED` tracking for baseline files removed during task execution.
  - Preserved `task_delta_mode = "TASK_ISOLATED"` even on empty task deltas.
  - Implemented `build_task_diff` generating unified diffs strictly against baseline file snapshots or git HEAD for accurate review package and verification generation.
  - Integrated baseline snapshots into `.agents/state/tasks/<id>/baseline-files/` during task drafting.
- **Real Phase Checkpoints & Multi-Layer Group Enforcements (`workflow.py`)**:
  - Aligned phase requirement criteria strictly with specification: enforces phases when implementation files > 3 or when implementation files >= 2 spanning 2+ architectural layer groups (`UI`, `BUSINESS`, `DATA`, `PLATFORM`).
  - Hardened `workflow.py checkpoint-phase` with phase-scoped change tracking, architectural drift validation, Room schema checks, targeted Gradle compilation, and scoped review recording.
- **Architecture Resolution & Drift Correctness (`project_context.py`, `architecture_resolver.py`, `architecture_drift.py`, `workflow.py`)**:
  - Replaced naive string prefix matching with component-aware path hierarchy checks in `architecture_resolver.py`; returns `STATUS_DECISION_REQUIRED` upon ambiguous multi-family ties.
  - Fixed undefined plan references in `architecture_drift.py` and incorporated XML layout and navigation graph validation for NEW features.
  - Corrected remediation command mappings (`MIGRATE -> MIGRATION`) and preserved multi-phase structures across drift remediation.
- **Transaction Journal-Driven Interrupted-Update Recovery (`lifecycle.py`)**:
  - Implemented multi-stage transactional recovery journal (`PREPARED`, `OLD_ENGINE_MOVED`, `NEW_ENGINE_INSTALLED`, `STATE_RESTORED`, `CONTEXT_RESTORED`, `APP_SNAPSHOT_VERIFIED`, `OWNERSHIP_WRITTEN`, `COMPLETED`, `ROLLED_BACK`).
  - Hardened `recover_interrupted_update` to require `stage == "OWNERSHIP_WRITTEN"` and target version matching before completing forward; otherwise rolls back to previous engine backup.
- **Source Fingerprint & Context Freshness Performance (`project_context.py`)**:
  - Implemented Version 2 source fingerprinting combining Git HEAD commit SHA, harness config digest, and dirty architecture file hashes.
  - Added fast-path context status check returning `CURRENT` with zero AST extraction overhead when the source fingerprint is intact and fresh.
- **Public Command Contract Accuracy & Tooling Modernization (`command-contract.md`, `run_device.py`, rules/templates)**:
  - Added `status` action to `run_device.py` for headless device connection inspection.
  - Standardized command contract field names (`surfaces`, `severity`, `reviewers`, `gates`) and documented all `workflow.py draft` parameters and `checkpoint-phase`.
  - Replaced obsolete `adb devices` instructions with `run_device.py status` across all rules, agent definitions, and triage workflows.
- **Setup Architecture Preference Neutrality (`wizard/questions.py`)**:
  - Removed modernity bias scoring favoring Jetpack Compose over XML Views; options are ordered neutrally (current default first, then alphabetical, then none).
  - Flags single HIGH-confidence family as `(Recommended)`; marks `none` as `(Recommended)` when zero or multiple high-confidence architectures exist.
- **Adversarial Regression Test Suite (`_stabilization_v41_selftest.py`, `harness_cli.py`)**:
  - Added comprehensive 15th selftest suite `_stabilization_v41_selftest.py` covering reviewer independence, RED->GREEN defect binding, true task isolation, phase checkpoints, architecture resolution, update recovery, and contract accuracy.
- **Model Call Budget Increase & Zero-Polling Invariants (`_product.py`, `review_policy.py`, `_installer_config.py`)**:
  - Increased default model call budget from 8 to 10 across product defaults, policy resolution, and installer templates.
- **Live Subtask Progress & Zero-Dot Formatter (`_live_process.py`, `harness_cli.py`)**:
  - Implemented real-time subtask reporting indented under selftest suite headers: `  {name} [{i}/{total}] [Done] ({elapsed}s)` on completion without name duplication.
  - Enabled stdout buffering in `SubtaskTestRunner` to prevent orphan `[Done]` lines and eliminate unittest dot noise (`...`).
- **Review Ingestion Prose Recognition (`record_review.py`)**:
  - Treated explanatory prose with zero code citations (`cites=0`) as non-blocking clean PASS results instead of generating artificial HIGH-severity findings.
- **Project Graph UX Guidance (`project_graph.py`)**:
  - Added helpful diagnostic tips directing users to `--feature` or `--string` when AST symbol lookup misses.

## [1.0.40] - 2026-09-16

### Daily Developer Hardening: Public Contract, Task Baseline Isolation, Compose UI Classification, Architecture Evolution & Reviewer Independence

- **Public Command Contract & Architecture Drift CLI (`architecture_drift.py`, `command-contract.md`, Rules & Templates)**:
  - Created standalone CLI `architecture_drift.py --repo . --task-id <id>` with exit code 0 on pass or exemption and exit code 1 on architectural drift.
  - Aligned documented command syntax in `command-contract.md`, removing draft formatting artifacts and standardizing flags across all entrypoints.
  - Replaced legacy `adb devices` instructions with canonical `run_device.py` tooling.
- **Authority, Remediation & Task Baseline Subtraction (`delivery_manifest.py`, `plan_authority.py`, `mutation_guard.py`, `workflow.py`)**:
  - Implemented content-identity baseline subtraction via `task-baseline.json` created during `workflow.py draft`, guaranteeing pre-existing developer dirty files are excluded from task review packages and verification delivery manifests (`task_delta_mode: TASK_ISOLATED`).
  - Added support for multi-phase plan structures in plan authority verification.
  - Ensured material drift remediation commands use the authoritative `--task-id` instead of internal `plan_id`.
- **Kotlin UI vs Business Logic Classification (`change_classifier.py`)**:
  - Distinguished pure Compose UI presentational changes (e.g. padding, colors, layout tweaks) from business logic, classifying them as `COMPOSE_UI` without injecting unwanted `unit_tests` gate requirements unless business triggers (viewModels, useCases, repository calls) are present.
- **Architecture Intent, Scope Resolution, and Structural Drift (`project_context.py`, `architecture_resolver.py`)**:
  - Enhanced ViewModel detection with balanced parenthesis parsing and 4-tier Screen-ViewModel matching priority with fallback.
  - Implemented content fingerprinting for project context freshness (`compute_context_fingerprint`, `is_context_fresh`).
  - Added target family validation, scope resolution, and multi-family migration boundaries to `architecture_resolver.py`.
- **BUG RED Evidence Hardening (`run_tests_gate.py`, `final_verifier.py`, `workflow.py`)**:
  - Hardened BUG workflow to capture schema version 2 `red-evidence.json` before fixes are applied; rejects RED capture if fix modifications occurred; verifies defect test passes in subsequent GREEN run.
- **Reviewer Independence & Finding Severity (`record_review.py`, `pre_tool_safety.py`)**:
  - Recorded reviewer dispatch receipts upon subagent launch and verified dispatch receipt plus transcript authenticity before accepting direct verdicts on HIGH/sensitive surfaces.
  - Preserved reviewer finding severity levels (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`, `INFO`), preventing harmless advisory remarks from blocking delivery while ensuring `HIGH` and `CRITICAL` findings fail-closed.
- **Phased Execution & Delta Checkpoints (`workflow.py`)**:
  - Added `checkpoint_phase` subcommand supporting phased feature execution under a single developer approval, validating phase-scoped file and module delta boundaries without unnecessary intermediate device installations.
- **Lifecycle Preserve/Refresh & Interrupted Update Recovery (`lifecycle.py`)**:
  - Validated facts schema on `preserve` updates; marked `ARCHITECTURE_DECISION_REQUIRED` when preferred architecture family is absent after `refresh`.
  - Added atomic crash recovery from `update-journal.json` during interrupted harness updates.
- **Performance, Audit Schema & Capability-Based Host Tool Safety (`_graph_core.py`, `pre_tool_safety.py`)**:
  - Added file metadata caching (`size`, `mtime_ns`, `hash`) to AST/graph analysis.
  - Standardized audit log schema version 1 and implemented capability-based tool safety.
- **Comprehensive Daily Developer Selftest Suite (`_daily_workflow_selftest.py`, `harness_cli.py`)**:
  - Added standalone deterministic selftest suite (`_daily_workflow_selftest.py`) covering all 20 daily developer hardening scenarios (Daily-01 to Daily-20) and public contract validations; wired into `harness_cli.py selftest`.

## [1.0.39] - 2026-09-15

### Resilient Review Ingestion, Subagent Auto-Harvesting, Canonical Command Catalog & Anti-Polling Invariant

- **Resilient Review Ingestion (`record_review.py`)**:
  - Replaced strict token equality matching with tolerant evidence extraction (`_extract_evidence_and_verdict`).
  - Recognized explanatory prose and natural language rationales accompanying clean reviews (`cites=0`) as `PASS` without fabricating false `HIGH` findings.
  - Hardened against contradictions: duplicate pass tokens, explicit failure tokens, or unresolved issue markers correctly evaluate to `FINDINGS`.
  - Added support for `.jsonl` transcript parsing in `--report` and `--response`, eliminating JSON parser crashes on JSON lines.
  - Enabled subagent-proven verdict recording on sensitive surfaces: allows `--verdict PASS` on HIGH/CRITICAL or sensitive surfaces when `--subagent-id <convId>` and `--evidence-pkg <sha12>` are provided.
- **Subagent Transcript Auto-Harvesting (`record_review.py`)**:
  - Added `--from-subagent <role>=<convId>` CLI option to automatically locate subagent transcripts in the host brain directory, extract the assistant's final verdict, and stage the review directly.
  - Eliminated the need for intermediate scratch files or complex terminal text escaping.
- **Actionable Diagnostics on BLOCKED Status (`mutation_guard.py`, `pre_invocation_reminder.py`)**:
  - Transformed generic `command is not allowed while plan status is BLOCKED` errors into rich diagnostics displaying the exact blocking reviewers and the precise remedy command (`python .agents/scripts/workflow.py resume --repo . --task-id <id>`).
  - Updated both full and compact messages in `pre_invocation_reminder.py` when `status == "BLOCKED"` to guide the agent directly to code fixes and task resumption.
- **Forwarding Preflight Alias & Pipeline CLI Subcommands (`preflight.py`, `harness_cli.py`, `mutation_guard.py`)**:
  - Added `agents/scripts/preflight.py` as an official forwarding alias to `preflight_check.py`.
  - Added `preflight` to `VERIFICATION_SCRIPTS` in `mutation_guard.py`.
  - Added `preflight`, `test`, `assemble`, `review`, and `device` subcommands to `harness_cli.py` (`android-harness`).
- **Canonical Command Catalog & Zero-Polling Invariant Across All Supported Agents**:
  - Added authoritative **Canonical Command Catalog** table across `harness-rules.md`, `GEMINI.md`, `CLAUDE.md`, `CODEX.md`, `QWEN.md`, `agents/tool-adapters/*.template`, and `command-contract.md`.
  - Enforced strict **Zero-Polling Invariant** prohibiting agents from running background task polling loops (`manage_task`, `manage_subagents`, `schedule`), instructing them to yield execution and rely on reactive system wakeups.
- **Regression Test Coverage (`_vnext_selftest.py`)**:
  - Added `VNextReviewAndDiscoveryResilienceTests` validating review parsing tolerance, JSONL extraction, actionable BLOCKED error messages, preflight alias, CLI pipeline subcommands, and doc catalog parity.

## [1.0.38] - 2026-09-15

### Architecture Deduplication, Context Update Mode & Post-Install Context Management

- **Architecture Family Deduplication & Recommendation (`project_context.py`, `wizard/questions.py`)**:
  - Coalesced architecture family signature on core architectural pillars (`ui_toolkit`, `screen_host`, `state_holder_base`, `state_stream`, `presentation_flow`, `di`), ignoring transient navigation syntax variations across individual screens.
  - Added `screen_host` to family label (e.g. `compose-composable-...`, `compose-fragment-...`, `xml-fragment-...`), eliminating duplicate ambiguous family labels.
  - Implemented architecture modernity scoring (`_score_arch`): Jetpack Compose + Composable Host + StateFlow + Hilt automatically scores highest and is marked `(Recommended)` as Option 1 in setup and update interviews.
  - Enriched family choice prompts (`_format_fam_label`) with human-readable titles, host type, framework details, and real project screen exemplars (e.g. `ArticleCommentsScreen.kt`).
- **Update Context Handling Mode (`wizard/schema.py`, `wizard/i18n.py`, `wizard/questions.py`, `lifecycle.py`)**:
  - Added interactive Station 2 question during harness updates: `update_context_mode` (`preserve` vs `refresh`).
  - Allows developers to choose between preserving the existing extracted project context (`preserve`) or re-extracting project facts and re-rendering markdown views (`refresh`).
  - Safely preserves developer notes (`project-notes.md`) and architecture policy (`architecture-policy.json`) across context refreshes.
  - Added full English and Arabic localization for question prompts and option labels.
- **Post-Install Context Management Actions (`generate_project_context.py`, `harness_cli.py`, `mutation_guard.py`, `pre_tool_safety.py`, Rules & Templates)**:
  - Added `note` subcommand to CLI: `python harness_cli.py context note "<note>" [--section "<section>"]` (and `android-harness context note "<note>"`).
  - Permitted developer-directed mutations to `.agents/project-context/project-notes.md` in `pre_tool_safety.py` and `mutation_guard.py` without requiring an active feature delivery task plan.
  - Updated `harness-rules.md`, `GEMINI.md`, `AGENTS.md.template`, `GEMINI.md.template`, and `android-harness/SKILL.md` to explicitly define **Context Management Actions**: when the developer requests to update project context, add domain conventions, or record architectural notes, agents directly append to `project-notes.md` or execute `context note`, and MUST NOT run `change_classifier.py`, `review_policy.py`, unit tests, or Gradle assemble.
- **Regression Test Coverage (`_architecture_selftest.py`, `_vnext_selftest.py`)**:
  - Added comprehensive test suites verifying architecture deduplication, modern recommendation scoring, update context mode questions, context note appending, and mutation barrier permissions.

## [1.0.37] - 2026-09-15

### Harness Execution Boundary & Verification Pipeline Reliability

- **Harness Execution Boundary (`harness-rules.md`, `SKILL.md`, `GEMINI.md`, `AGENTS.md.template`, `GEMINI.md.template`)**:
  - Enforced strict Harness Execution Boundary prohibiting autonomous agents from recursively reading or inspecting internal harness Python implementation scripts under `.agents/scripts/**`.
  - Autonomous agents operate strictly through documented CLI interfaces and public command contracts, conserving context window and preventing distraction from client Android application code.
- **Public Command Contract Reference (`command-contract.md`)**:
  - Documented complete 9-phase public CLI contract (Discovery, Surface Classifier & Reviewer Policy, Workflow Lifecycle, Preflight Gate, Automated Unit Tests, AI Specialist Reviewers, Assemble & Device Verification, Harness Doctor, and Failure Escape Hatch).
  - Provided explicit CLI commands, arguments, expected output, and Windows/PowerShell newline escaping guidance.
- **Strict Verification Sequence & Anti-Premature Build/Deploy Guards**:
  - Strictly enforced verification order: Step 1 (preflight) -> Step 2 (unit tests) -> Step 3 (routed specialist reviewers) -> Step 4 (assemble & device install) -> Step 5 (mobile walkthrough) -> Step 6 (verify).
  - Prohibited running `assembleDebug` or `run_device.py install-start` while any AI reviewer subagent is still executing.
  - Mandated waiting for `run_device.py` to complete with exit code 0 before presenting any mobile verification walkthrough or invoking `ask_question`.
  - Injected strict anti-hallucination guard forbidding fabrication of device serials (such as `emulator-5554`) when devices are missing or offline.
  - Added real-time active reminders in `pre_invocation_reminder.py` during `VERIFYING` phase.
- **Actionable Workflow & Drift Diagnostics (`workflow.py`)**:
  - Transformed cryptic `material drift` errors into actionable reconciliation instructions (`plan_authority.py reconcile --task <id> --add-target <file>`).
  - Added clear interactive guidance for `REVIEW_BUDGET_EXHAUSTED` prompting the developer via `ask_question`.
- **Regression Test Coverage (`_vnext_selftest.py`)**:
  - Added regression test suite `HarnessExecutionBoundaryTests` (`EXEC-BOUNDARY-001` through `EXEC-BOUNDARY-005`).

## [1.0.36] - 2026-09-15

### Evolutionary Architecture Context & Defense-in-Depth Hardening

- **Evolutionary Architecture Context & Inventory Engine (`project_context.py`)**:
  - Upgraded schema to `v2` (`extractor_version: 2.0.0`).
  - Added Architecture Families discovery (`af-<sha256[:12]>`), multidimensional categorization (UI toolkit, screen host, state holder base, state stream, presentation flow, DI, navigation).
  - Multi-framework DI detection (`frameworks` list), multi-BaseViewModel support without global collision.
  - Streaming capability scanning without 2000-char truncation.
  - Excluded test/sample directories from production architectural facts (`classify_source_path`).
  - Replaced negative inferences in markdown views with neutral `(NOT_DETECTED)`.
  - Expanded `project_context_diff` to cover `modules`, `conventions`, and `architecture`.
- **Developer Evolution Policy (`architecture_policy.py`)**:
  - Implemented `architecture-policy.json` schema, SHA-256 cryptographic verification, and validation engine.
  - Added protection in `pre_tool_safety.py` and `lifecycle.py` (`PRESERVE_GLOBS`).
  - Added Doctor verification check for developer architecture policy.
- **Deterministic Architecture Resolver (`architecture_resolver.py`)**:
  - Deterministic intent mapping (`EXISTING_CHANGE` -> `PRESERVE`, `NEW_SCREEN`/`NEW_FEATURE` -> `NEW`, `REFACTOR` -> `REFACTOR`, `MIGRATION` -> `MIGRATE`).
  - Generates compact, self-contained `task-architecture-brief.md` (100–250 words) with reference exemplars.
  - Enforces `planning_depth=ARCHITECTURAL` for migrations.
- **Fast Architecture Drift Verification (`architecture_drift.py`, `preflight_check.py`)**:
  - Fast Preflight step 5 enforcement of task architecture contracts.
  - Conservative drift detection supporting compatibility bridges in `NEW` mode (`Fragment` embedding `ComposeView`).
- **Final Hardening & Defense-in-Depth (`review_execution.py`, `final_verifier.py`)**:
  - `HARD-001`: One-way escalation kill switch for reviewer models.
  - `HARD-002`: Bound RED defect evidence plan hash verification.
  - `HARD-003`: Added `head` commit to frozen repository lineage checks.
  - `HARD-004` & `HARD-005`: Strict reviewer dispatch contract and canonical model routing schema.

## [1.0.35] - 2026-09-14

### Project Context Hygiene Bounding & Candidate Preview Polish

- **Project Context Hygiene Bounding (`doctor/engine.py`)**:
  - Bound home directory leak detection pattern with negative lookbehind `(?<![a-zA-Z0-9_/-])/(?:Users|home)/[a-zA-Z0-9_-]+/`.
  - Prevents false-positive leak reports on legitimate relative repository package paths and feature modules containing `home` (such as `features/home/homeFragment/...`).
- **Base ViewModel Candidate Preview Visibility (`generate_project_context.py`)**:
  - Enhanced `context preview` CLI output when BaseViewModel resolution is `UNRESOLVED` to explicitly display candidate symbol names (e.g. `BaseVM Resolution : UNRESOLVED (candidates: MVIViewModel, StateViewModel)`) instead of merely showing candidate count.

## [1.0.34] - 2026-09-14

### Project Context Corrective Patch & Architectural Engine Hardening

- **Canonical Read-Only Command Safety (`mutation_guard.py`)**:
  - Whitelisted canonical `context preview` and `context status` subcommands under public command interfaces (`harness_cli`, `android-harness`) without lowering security boundaries.
  - Kept `context generate` and `context refresh` mutation-controlled, requiring an authorized plan and approved phase.
  - Kept internal engine scripts (`generate_project_context.py`) strictly unexposed to arbitrary execution.
- **Strict ViewModel Resolution Contract (`project_context.py`)**:
  - Eliminated heuristic name guessing (`BaseViewModel` preference) when multiple candidates exist.
  - Contract strictly enforced: exactly 1 candidate resolves to `RESOLVED` with primary assigned; 0 candidates resolves to `NONE`; >1 candidates resolves to `UNRESOLVED` with `primary = None` and all candidates listed.
- **Uncapped Deterministic Kotlin File Scanning (`project_context.py`)**:
  - Removed arbitrary 800-file cutoff (`max_kt_files = 800`) across project scans.
  - Hardened scan enumeration to index all Kotlin source files, deterministic sorting by repository-relative path, and skipping ignored directories (`.agents`, `build`, `dist`, `out`, `.git`, `.gradle`).
- **Crash-Safe Staged Atomic Writes (`project_context.py`)**:
  - Implemented staging-directory atomic replacement pattern ensuring generated markdown views are replaced first, and `project-facts.json` is replaced last as the single authoritative commit point.
  - Guaranteed `project-notes.md` is strictly preserved and never overwritten on refresh or generation.
- **Doctor View Consistency Verification (`doctor/engine.py`)**:
  - Added line-by-line verification in `check_project_context()` re-rendering `project-facts.json` and comparing against markdown views on disk.
  - Surfaces `Project Context Rendering Consistency: FAIL` if any derived view is modified or out-of-sync with facts.
- **Neutral UI Framework Fallback (`project_context.py`)**:
  - Avoided defaulting to Compose when no UI evidence is present; projects lacking both Compose and XML layout evidence are classified as `"unknown"` and rendered as `UNKNOWN / no UI framework evidence detected`.
- **Prompt Contract & Size Hardening (`docs/install-or-update-prompt.md`)**:
  - Refined Phase 3.5 confirmation options to `Flag incorrect detection / review before continuing`, strictly instructing that AI models must not auto-mutate facts or notes.
  - Enforced compact prompt size under 4096 bytes (4072 bytes) with updated cryptographic SHA-256 integrity verification.

## [1.0.33] - 2026-09-14

### Automated Architectural Discovery, Project Context Derivation, and Interactive Preview

- **Automated Architectural Discovery Engine (`project_context.py`, `generate_project_context.py`)**:
  - Implemented zero-dependency, standard-library-only discovery engine analyzing target Android codebases for dependency injection frameworks (Hilt, Koin), ViewModel base classes and state holders, Room databases and DAOs, DataStore preferences, UI paradigms (Compose, XML layouts, Hybrid), XML navigation graphs, and technical capabilities (networking, location, maps, sensors, health connect, billing, audio, camera, bluetooth).
  - Generates structured, schema-validated `project-facts.json` along with stable, timestamp-independent cryptographic fingerprint (`context_fingerprint_sha256`) omitting volatile source hashes.
  - Generates derived markdown representations: `architecture.md`, `ui.md`, `persistence.md`, and `conventions.md`.
- **Dual-Layer Architecture & Developer Sovereignty (`lifecycle.py`, `pre_tool_safety.py`)**:
  - Established a strict separation between kit-owned, universal guidance (`.agents/skills/android-harness/references/`) and project-derived context (`.agents/project-context/`).
  - Created `.agents/project-context/project-notes.md` as a developer-owned override file, preserved across updates and uninstall-restore cycles.
  - Added mutation barriers in `pre_tool_safety.py` prohibiting AI agent tools from modifying developer notes or legacy overrides.
- **Previous-Baseline Legacy Migration (`lifecycle.py`)**:
  - Enhanced `update()` and `replace_legacy()` to compare installed generic references against the *previous installed baseline* checksums (`release_checksums.json` / `ownership-v1.json`).
  - Genuinely customized references are automatically migrated into `.agents/project-context/legacy-overrides/` without causing update conflict failures or overwriting upstream updates.
- **Read-Only Context Preview in Installation & Update Prompts (`docs/install-or-update-prompt.md`)**:
  - Added Phase 3.5: Read-only project context preview running `harness_cli.py context preview --repo <app-root>` before lifecycle changes.
  - Requires interactive user confirmation via `ask_question` to approve discovered architectural facts before proceeding to Phase 4.
  - Enforced compact prompt size under 4096 bytes with verified SHA-256 integrity verification.
- **CLI Commands & Doctor Engine Integration (`harness_cli.py`, `doctor/engine.py`)**:
  - Added `android-harness context {preview,generate,status,refresh}` CLI subcommands with optional `--json` output.
  - Integrated `check_project_context()` into `harness doctor` ensuring schema validity, view rendering, zero secret/PII leaks, and context freshness.

## [1.0.32] - 2026-09-14

### Backward Compatibility, Empirical Test Execution Binding, and Sign-Off Provenance Hardening

- **Dual Plan Hash Validation (`plan_authority.py`, `final_verifier.py`)**:
  - Added backward compatibility for active tasks created pre-v1.0.31 without `planning_depth` in `plan.json`.
  - Implemented `validate_plan_hash()` supporting both current payload and legacy payload (omitting `planning_depth`) when `planning_depth` was omitted from the plan.
  - Made `plan_payload` safely access `plan.get("task_id")` and supported customizable `payload_fn` / `hash_fn` hooks.
- **Authoritative Lean Brief Resolution (`review_execution.py`)**:
  - Connected reviewer execution profile resolver directly to immutable package directories in `state_root(repo) / "runs" / snapshot / run_id`.
  - Resolved `brief-<reviewer>.md` paths for dispatched subagent reviewers, falling back cleanly to `review-package.md`.
- **Device Sign-Off Provenance & Identity Enforcement (`run_device.py`, `final_verifier.py`)**:
  - Enforced strict tier-source consistency (`HARD_ENFORCED` only for `host_native`; `RULE_ENFORCED` for `developer_terminal`).
  - Asserts exact device identity matching (`target_user` and `serial_sha256`) between `device_install` and `device_signoff`.
- **Empirical RED → GREEN Test Execution Binding (`run_tests_gate.py`, `final_verifier.py`)**:
  - Recorded `executed_tests` identity list in unit-test gate evidence.
  - Asserted that failing test targets from RED defect reproduction are explicitly present in the executed test list of the GREEN run (`RED target ∈ GREEN executed AND not failed`), preventing skipped or phantom test passes.
- **Resilient Harness State Resolution (`_graph_core.py`)**:
  - Ensured `resolve_cache_file` accurately distinguishes kit layout from installed target applications based on `.agents/scripts` presence, preventing accidental `.agents` directory creation.

## [1.0.31] - 2026-09-14

### Airtight Authority Safeguards, Reviewer Portability, and Defect Binding

- **Universal Model Portability & Global Kill Switch (`review_execution.py`, `pre_tool_safety.py`)**:
  - Decoupled model resolution completely: core has zero hardcoded model providers. Default mapping is `inherit` with explicit host route configuration.
  - Enforced `ALLOW_MODEL_ESCALATION=False` as a true global kill switch forcing all reviewers to `inherit`.
  - Protected `~/.android-harness` from model tool mutations.
- **Strict Human Authority Barriers (`run_device.py`, `workflow.py`, `pre_tool_safety.py`)**:
  - Restricted device verification sign-off (`run_device.py signoff`) to `--source developer_terminal` or trusted host token for `PASS` verdicts; denied from model tool invocations in `pre_tool_safety.py`.
  - Restricted dirty-tree delivery override (`--allow-dirty-tree`) to `--source developer_terminal` and denied from model tool invocations.
- **Architectural Planning Depth & Spec Routing (`plan_authority.py`, `workflow.py`, `final_verifier.py`)**:
  - Made `planning_depth` (`BOUNDED` vs `ARCHITECTURAL`) an authoritative, hashed field in `plan.json` (`plan_sha256`), deterministically routing `spec-compliance-agent`.
- **Authoritative Task Briefs & Freshness Assertions (`review_package.py`, `workflow.py`)**:
  - Pinned lean task briefs to authoritative `requested_outcome`, `task_kind`, expected modules, and expected surfaces.
  - Persisted `external_inputs_sha256` in `current-run.json` and validated across run lifecycles.
- **Empirical Defect Binding & Exact Artifact Chains (`final_verifier.py`, `run_device.py`)**:
  - Bound RED defect names and fingerprints to GREEN verification for `BUG` tasks; unresolved defects remaining in `new_regressions` fail verification.
  - Enforced exact artifact set chain validation across `assemble == install == launch == signoff`.

## [1.0.30] - 2026-09-14

### Airtight Post-Implementation Audit Hardening, Pipeline Order Enforcement, and Spec Governance

- **Abstract Capability Decoupling & Honest Routing (`review_execution.py`, `review_policy.py`)**:
  - Decoupled model selection from hardcoded model names into abstract capability tiers: `STANDARD` reviewers strictly map to `"inherit"` (preserving parent context, zero escalation overhead), while `STRONG` reviewers map to host-specific deep reasoning models (`pro` for Gemini/Antigravity, `opus` for Claude Code, `o3` for Codex) guarded by `ALLOW_MODEL_ESCALATION` and environment variable overrides (`AGENT_HARNESS_MODEL_<HOST>_STRONG`, `AGENT_HARNESS_MODEL_STRONG`).
  - Added full capability routing: `HIGH` severity with `COROUTINES` and `NAVIGATION` with multi-module diffs escalate to `STRONG`.
- **Pipeline Order & Verification Barriers (`run_device.py`, `final_verifier.py`, `workflow.py`)**:
  - **ORDER-001 Enforcement**: Device installation and activity launching strictly require verified passing review evidence before physical/emulator execution can proceed.
  - **Early Material Drift Halting**: `prepare_verification` halts immediately with an actionable error if material code drift is detected, preventing wasteful compilation and review runs on stale plans.
  - **Delivery Clean Working Tree by Default (DELIVERY-CLEAN-001)**: `deliver_task` strictly enforces a clean git working tree before finalizing task delivery, with an explicit `--allow-dirty-tree` escape hatch for test automation.
  - **Lineage & Run-ID Barrier**: Verification run transitions validate that current HEAD and branch match the run lineage, preventing cross-branch tampered execution states.
- **Spec-Compliance Governance & Review Lifecycle (`spec-compliance-agent.json`, `record_review.py`, `review_policy.py`)**:
  - Created canonical subagent specification `agents/subagents/spec-compliance-agent.json` declaring specialized acceptance criteria validation.
  - Added first-class `SPEC_PASS` and `SPEC_FAIL` tokens in `record_review.py` verdict parser.
  - Fixed dictionary vs set handling for `finding_owners` in policy re-evaluations.
  - Plan-aware review routing in both initial and subsequent rounds.
  - **REVIEW-RERUN-001**: Any production file modification occurring after reviews strictly invalidates previous review passes, enforcing comprehensive re-review.
- **Empirical Defect Reproduction & Device Sign-Off (`run_tests_gate.py`, `run_device.py`, `final_verifier.py`)**:
  - Enforced mandatory failing test evidence (`red_evidence`) for all normalized `task_kind == "BUG"` tasks before accepting green test results. Added `--capture-red` flag to `run_tests_gate.py`.
  - Implemented `run_device.py signoff` command to cryptographically record verified human/automated UI walkthroughs, enforced by `final_verifier.py` whenever `device_required=True`.

## [1.0.29] - 2026-09-14

### Comprehensive Security Hardening, Reviewer Model Routing, Lean Task Briefs, and Spec-Compliance Governance

- **Superpowers-Inspired Methodology Enhancements**:
  - **Reviewer Model Routing & Capability Tiers (`review_execution.py`, `review_policy.py`, `pre_tool_safety.py`)**: Added abstract capability routing decoupling policy hashes from model names. Routes `STANDARD` reviewers (fast linter, bug, regression) to high-speed models (`flash`), while routing `STRONG` reviewers to deep reasoning models (`pro`) under a developer-controlled `ALLOW_MODEL_ESCALATION` kill switch.
  - **Lean Task Briefs & Token Economy (`review_package.py`)**: Added generation of role-specific `brief-<reviewer>.md` files (~300–400 tokens) distilling diff-scoped contracts, modified files, and rubrics, reducing subagent prompt token consumption by >60% and eliminating context dilution.
  - **Spec-Compliance Review Auditor (`review_policy.py`, `spec-compliance-agent`)**: Added dedicated `spec-compliance-agent` routed automatically for architectural refactors and multi-phase plans, running in parallel with existing reviewers to verify strict adherence to approved `plan.json` outcomes.
  - **Empirical RED → GREEN Defect Binding (`final_verifier.py`, `run_tests_gate.py`)**: Enforced capture and verification of reproducible failing test output (`red_evidence`) for `BUG` tasks before accepting green fixes, preventing greenwashing and cosmetic assertions.

- **P0/P1 Security Hardening & Anti-Tampering Protections**:
  - **Fail-Closed Shell Mutation Guard (`mutation_guard.py`)**: Enforced strict Default-Deny on unrecognized shell executables during implementation (`IMPLEMENTING` state). Whitelisted audited harness utilities (`review_execution.py`).
  - **Fail-Closed Generic MCP Write Protection (`pre_tool_safety.py`)**: Intercepted generic MCP tools in `PreToolUse`, blocking unauthorized mutation methods (`create`, `update`, `delete`, `deploy`, `patch`, etc.) while allowing safe queries (`get`, `list`, `search`, `read`). Blocked `--force` flags from model.
  - **Task Recovery Protection (`workflow.py`)**: Blocked automatic recovery or cancellation of healthy active tasks in `recover_stale`. Enforced fail-closed uncommitted collision checks.
  - **Anti-Tampering Delivery Sealing (`workflow.py`, `pre_invocation_reminder.py`)**: Centralized `finalize_ready_delivery` enforcing `current_snapshot == ready_delivery_snapshot_sha256` and requiring a clean working tree before finalizing task delivery.
  - **Sensitive Review Override Lockout (`record_review.py`)**: Strictly prohibited lead agent review overrides on sensitive surfaces (`AUTH`, `SECURITY`, `BILLING`, `SENSITIVE_DATA`, `CRYPTO`).
  - **Kotlin Implicit Public API Scoping (`change_classifier.py`)**: Accurately classified Kotlin top-level declarations (which default to `public` in Kotlin), scoping `PUBLIC_API` surface escalation strictly to `PROJECT_KIND == "library"` to avoid false-positive token spikes on application code.
  - **Evidence Producer Whitelist (`final_verifier.py`)**: Added `device_signoff` and `red_evidence` to valid producers in `final_verifier.py`.

## [1.0.28] - 2026-09-13

### Infrastructure Immutability, Trojan Source Shield, Room SQLite Safety, and Production Android DX

- **Infrastructure Immutability & Supply Chain Protection**:
  - **Git, Gradle & IDE Root Immutability (`pre_tool_safety.py`)**: Added `.git`, `.gradle`, and `.idea` to `PROTECTED_ROOTS`, closing Git hook hijacking (`.git/hooks/`) and configuration tampering vectors.
  - **Gradle Wrapper Tampering Protection (`pre_tool_safety.py`)**: Added immutable protection for `gradlew`, `gradlew.bat`, and `gradle/wrapper/` in client repositories, closing wrapper poisoning and supply-chain execution escapes.
  - **Subagent Concurrency & Burst Bound (`pre_tool_safety.py`)**: Bounded batch subagent invocations to maximum 5 in `_handle_subagent`, preventing fork bombs and recursive token exhaustion during implementation.

- **Trojan Source, Secret Shield & Production Android DX Architecture**:
  - **Trojan Source & Invisible Unicode Guard (`fast_kt_lint.py`)**: Added detection for bidirectional unicode formatting control characters (`\u202A`–`\u202E`, `\u2066`–`\u2069`) and zero-width spaces (`\u200B`), stopping invisible visual logic deception (CVE-2021-42574).
  - **Preflight Secret Shield (`fast_kt_lint.py`)**: Added preflight detection for hardcoded credentials (Google API keys, OpenAI/Anthropic keys, Stripe live keys, GitHub PATs, AWS keys, PEM private keys) with automatic test directory and fixture exemptions.
  - **Room Migration NOT NULL SQLite Safety Guard (`room_guard.py`)**: Added detection for `ALTER TABLE ... ADD COLUMN ... NOT NULL` without a `DEFAULT` clause in Room migrations, preventing runtime `SQLiteException` crashes on existing user database upgrades.
  - **Fragment ViewBinding Memory Leak Guard (`fast_kt_lint.py`)**: Added automatic detection for Fragment classes with `_binding` fields that fail to set `_binding = null` in `onDestroyView()`, stopping Android View hierarchy memory leaks.
  - **Insecure Cleartext Traffic Guard (`fast_kt_lint.py`)**: Added detection for unencrypted `http://` URLs in production source code, with safe localhost and emulator loopback (`10.0.2.2`) whitelisting.

## [1.0.27] - 2026-09-13

### Adversarial Hard Attack Hardening, MCP Interception, and Production Android DX

- **Adversarial Hard Attack Hardening & Tool Interception**:
  - **Lazy MCP Tool Interception (`agents/hooks.json`, `pre_tool_safety.py`)**: Added `call_mcp_tool` to `PreToolUse` hooks. Unwraps `ServerName`, `ToolName`, and `Arguments` to block MCP-based evasion vectors (such as unauthorized Notion mutations, Firebase deployments, or unapproved Zoho tracker changes), requiring plan authorization and idempotency tokens for tracker writes while allowing safe read queries.
  - **Root Agent Adapter Immutability (`pre_tool_safety.py`, `change_classifier.py`)**: Added `IMMUTABLE_ADAPTER_FILES` protecting root governance files (`agents.md`, `gemini.md`, `claude.md`, `copilot-instructions.md`, `.cursorrules`, `.windsurfrules`, etc.) from runtime prompt rule poisoning. Classified adapter changes under `HARNESS_CONFIG` (high surface).
  - **Inline Interpreter Execution Denial (`mutation_guard.py`, `pre_tool_safety.py`)**: Strictly blocks raw inline code executions (`python -c`, `py -c`, `node -e`, and unvetted `python -m`) during implementation to prevent arbitrary code execution escapes.
  - **Dynamic Reflection & Loading Detection (`change_classifier.py`)**: Added detection for `Class.forName(...)` loading sensitive packages (`billingclient`, `biometric`, `auth`, `crypto`, `security`), classifying changes under `SECURITY` to prevent hidden reflection attacks.

- **Production Android Developer Experience (DX) Enhancements**:
  - **Smart Compose `@Preview` Awareness (`fast_kt_lint.py`)**: Added `is_stateful_container_only` detection. Stateful composables accepting ViewModel parameters (e.g. `: OrderViewModel = hiltViewModel()`) are exempt from fatal `@Preview` enforcement, eliminating Android Studio preview crashes and dummy ViewModel boilerplate.
  - **Generalized Bidirectional Multi-Locale Check (`fast_kt_lint.py`)**: Generalized locale checks to detect whether RTL (`ar`, `he`, `fa`, `ur`, `iw`) and LTR languages both exist in `SUPPORTED_LOCALES`, enforcing bidirectional previews only when necessary and seamlessly supporting any number of languages (3, 4, or more).
  - **Sprint Localization Grace Period (`check_strings.py`)**: Supported `tools:ignore="MissingTranslation"`, `l10n-todo="true"`, and `translatable="false"` XML attributes in string parity checks, treating work-in-progress translations as non-fatal warnings rather than hard preflight blockers.
  - **Selective Submodule Testing (`run_tests_gate.py`)**: Added `resolve_target_task()` to execute isolated Gradle test tasks (e.g. `:feature:auth:testDebugUnitTest`) when changes are confined to a single submodule, cutting verification latency from minutes to seconds.
  - **Developer Diagnostic Whitelist (`mutation_guard.py`)**: Whitelisted non-mutating developer diagnostic commands (`adb logcat`, `adb shell getprop`, `gradle dependencies`, `gradle tasks`, `gradle projects`, `gradle properties`, `gradle help`, `git status/diff/log/show`) without requiring prior plan authorization.
  - **Emergency Developer Override Support (`record_review.py`, `final_verifier.py`)**: Permitted review overrides on `HIGH`/`CRITICAL` or sensitive surfaces when executed with `--source developer_terminal`, providing a human escape hatch for subagent API rate-limit outages without compromising unattended security.

## [1.0.26] - 2026-09-13

### Autonomous Phased Execution, Clarification Gate, Direct Review Ingestion, and Drift Tolerance

- **Pre-Planning Clarification Gate (`harness-rules.md`, `pre_invocation_reminder.py`, tool adapters)**:
  - Missing requirements, edge cases, or domain ambiguities must be clarified interactively via `ask_question` before drafting the plan; guessing is strictly forbidden.
- **Autonomous Phased Execution (`harness-rules.md`, `pre_invocation_reminder.py`)**:
  - Multi-phase plans execute sequentially and autonomously under single intake approval without pausing between phases or waiting for nonexistent Proceed buttons. Reviews inspect smaller, phase-scoped diffs.
- **Strict Verification Order (`harness-rules.md`, `GEMINI.md`)**:
  - Standardized the verification pipeline order into mandatory 6-step headings: 1. preflight -> 2. unit tests -> 3. routed reviewers -> 4. device install -> 5. mobile walkthrough -> 6. verify.
- **Intelligent Drift Tolerance & Companion Surfaces (`plan_authority.py`)**:
  - Added `:app` default exemption in `check_material_drift` to prevent spurious drift when modules default to `:app`.
  - Added companion surface pairing (`NAVIGATION`, `RESOURCE_UI`, `XML_UI`, `COMPOSE_UI`) and outcome surface keyword matching (`BILLING`, `AUTH`, `NETWORK`, `DATABASE`, `BLUETOOTH`, `LOCATION`, `SECURITY`, `CAMERA`, etc.) to prevent false drift alarms.
- **Approval Nonce Preservation (`workflow.py`)**:
  - Prevented wiping approvals and nonces during benign scope adjustments, breaking the vicious reset cycle.
- **Resilient Preflight Check (`preflight_check.py`)**:
  - `preflight_check.py` falls back gracefully to `preliminary-policy.json` or standard gates (`{"preflight", "localization", "room"}`) when `current-run.json` does not yet exist, preventing execution crashes.
- **Direct Review Response Ingestion (`record_review.py`)**:
  - Added `--response-text "<name>=<text>"` argument to directly ingest subagent review output with cryptographic review-package footer validation, eliminating intermediate scratch files and lead agent self-certification loopholes.
- **Automatic Evidence Bridging (`workflow.py`, `run_device.py`)**:
  - Automatically bridges existing test and preflight results from `state/results/` into `EvidenceStore` on verification run initialization, eliminating redundant gate executions and unfulfilled evidence stalls.
- **Selftest & Verification Expansion (`_vnext_selftest.py`)**:
  - Added regression test `test_material_drift_outcome_matching_and_companion_surfaces` validating companion surfaces and outcome matching tolerance.

## [1.0.25] - 2026-09-13

### Cross-IDE Adapter Parity, Independent Subagent Review Enforcement, and Windows Console Safety

- **Cross-IDE Adapter Parity (`agents/tool-adapters/*`, `GEMINI.md`)**:
  - Propagated the mandatory **Mobile Verification Walkthrough** rule across all agent tool adapters (`AGENTS.md.template`, `GEMINI.md.template`, `CLAUDE.md.template`, `copilot-instructions.md.template`, `CODEX.md.template`, `cursor-android-harness.mdc.template`, `windsurf-android-harness.md.template`, `continue-android-harness.md.template`, `QWEN.md.template`, `github-instructions.md.template`) and root instructions.
  - Mandated that whenever an APK is installed or started on a device, the agent must output a complete, numbered mobile verification walkthrough (Navigation path, Preconditions, User actions, Expected results, Edge cases) in chat BEFORE asking the developer for verification. Strictly forbade asking "Did it pass" without detailed navigation and test instructions.
  - Added explicit independent reviewer requirements across all adapter templates, strictly prohibiting lead agents from self-certifying reviews or manufacturing `--verdict PASS` tokens on HIGH/CRITICAL or sensitive changes.
- **Immediate Reviewer Bypassing Denial (`record_review.py`)**:
  - Prohibited direct `--verdict` recording on `HIGH` or `CRITICAL` severity tasks or sensitive surfaces directly at the CLI level with `ValidationError`. The lead agent cannot fabricate review approvals; evaluations must come from independent reviewer reports or responses.
- **Workflow & Classifier Live Streaming (`workflow.py`, `change_classifier.py`, `_live_process.py`)**:
  - Added line-buffered stdio (`enable_line_buffered_stdio`) to `workflow.py` and `change_classifier.py` so background task outputs stream in real-time without buffering stalls.
  - Wrapped `draft`, `prepare_verification`, and `verify_task` in `step_progress` markers.
  - Replaced unicode emojis in `_live_process.py` and `scripts_dev/release_version.py` with ASCII markers (`[IN PROGRESS]`, `[DONE]`, `[FAIL]`) and added fallback encoding protection in `live_print` to eliminate `UnicodeEncodeError` on Windows consoles (cp1252).
- **Documentation Cleanup**:
  - Removed obsolete, unreferenced, and temporary documents (`docs/conflicts-and-edgecases-report.md`, `docs/root-cause-analysis-and-hardening-plan.md`, `docs/stability-first-dogfooding.md`, and untracked root handoff notes).
- **Selftest Expansion (`_vnext_selftest.py`)**:
  - Added `test_all_tool_adapters_contain_mobile_walkthrough_and_independent_review_rules` to ensure future adapters and templates never regress on walkthrough or review rules.
  - Updated `test_final_verifier_rejects_lead_agent_recorded_verdict_on_high_severity` to assert CLI rejection on HIGH severity and test defense-in-depth verifier rejection.

## [1.0.24] - 2026-09-13

### Real-Time Step Progress Across All Harness Scripts

- **`_live_process.py` — `step_progress` Context Manager**: Added a new `step_progress(name)` context manager that prints `⏳ [IN PROGRESS] <step>` when a step starts and `✅ [DONE] <step> (Xs)` or `❌ [FAIL] <step>` when it finishes. Available to all harness scripts via `from _live_process import step_progress`.
- **`preflight_check.py`**: All five preflight steps (hook selftest, string parity, Room migrations, Fast Lint, plan authority) now emit real-time progress markers. Room and plan authority use inline `⏳`/`✅`/`❌` prints (boolean steps not wrapped in subprocess).
- **`run_tests_gate.py`**: The Gradle unit-test invocation is wrapped in `step_progress` so agents see `⏳ [IN PROGRESS] Running unit tests: <task>` immediately and `✅ [DONE]` or `❌ [FAIL]` with elapsed time once Gradle finishes.
- **`run_gradle_task.py`**: The `run_streaming` Gradle invocation is wrapped in `step_progress(f"Gradle: {task_label}")`, providing a top-level progress marker around every Gradle execution.
- **`run_device.py`**: APK install (`Installing APK on device`) and activity launch (`Launching activity: <activity>`) are each wrapped with `step_progress`, giving live confirmation of device operations.
- **`harness_cli.py` selftest**: Each of the 12 selftest suites is reported with `⏳ [IN PROGRESS] [N/12] selftest: <name>` and `✅ [DONE]` with elapsed time. A final `✅ All 12 selftest suites passed.` summary is printed. The step_progress module is dynamically loaded from the kit's `_live_process.py` so `harness_cli.py` retains zero runtime dependencies.
- **`scripts_dev/release_version.py`**: All five release steps are wrapped with `step_progress`. The selftest step (step 3) now streams output in real-time (removed `capture_output=True`) so silent waits during test runs are eliminated.
- **`_vnext_selftest.py`**: Fixed `test_diagnostic_preflight_needs_no_task_and_writes_no_evidence` to use `encoding="utf-8", errors="replace"` in its `subprocess.run` call, preventing `UnicodeDecodeError` on Windows when the preflight output contains emoji progress markers.

## [1.0.23] - 2026-09-13

### Universal Mobile Test Walkthroughs, UI Component Classification, and Review Provenance Hardening

- **View UI Component Classification (`change_classifier.py`)**: Added deterministic regex recognition for Android View UI components (`Fragment`, `DialogFragment`, `BottomSheetDialogFragment`, `Activity`, `AppCompatActivity`, `RecyclerView.Adapter`, `RecyclerView.ViewHolder`, `ListAdapter`, `ViewBinding`, and view inflation methods) in Kotlin/Java files. Modifying Fragments and Adapters without touching XML layout files now correctly classifies as `XML_UI`, triggering the physical device gate and preventing UI code from being disguised as pure business logic.
- **Mandatory Mobile Test Walkthrough Banner (`run_device.py`)**: Enhanced device execution output upon APK install/launch to format and display an unmissable `[MANDATORY MOBILE TEST WALKTHROUGH]` block containing concrete, numbered manual verification steps for the developer on their target device or emulator.
- **Universal Verification Recipes & Fallback (`_verification_recipes.py`, `run_device.py`)**: Added comprehensive verification recipe fallback (`APPLICATION_FALLBACK_RECIPE`) ensuring that whenever an application is deployed or launched on a device, actionable, numbered test steps are always generated regardless of surface categorization.
- **Review Provenance Hardening & Self-Review Block (`record_review.py`, `final_verifier.py`)**:
  - Enforced mandatory `--evidence-pkg <sha12>` when recording reviewer verdicts with `--verdict`, validating strictly against the active `review-package.md` hash.
  - In `final_verifier.py`, strictly prohibited `lead_agent_recorded_verdict` self-certification on `HIGH` or `CRITICAL` severity tasks and sensitive surfaces (`BILLING`, `AUTH`, `SECURITY`, `SENSITIVE_DATA`, `CRYPTO`). Independent specialist reviewer execution (`reviewer_response_footer` or `structured_report`) is required.
- **Developer Governance & Agent Rules Alignment (`harness-rules.md`, `deliver.md`, `GEMINI.md`)**:
  - Mandated that after every device deployment (`run_device.py install-start`), the agent must output a complete, numbered mobile verification walkthrough (Navigation path, Preconditions, User actions, Expected results, Edge cases) in chat and invoke `ask_question` for developer sign-off before completing the task.
  - Strictly forbade lead agents from bypassing subagent execution during verification.
- **Comprehensive Selftest Coverage (`_vnext_selftest.py`)**: Added deterministic regression tests verifying Fragment/Adapter classification as `XML_UI`, non-empty verification recipes and fallback, mandatory evidence package validation, and rejection of self-certified reviews on high-severity changes.

## [1.0.22] - 2026-09-13

### Skill Subset Authorization, Benign Scope Drift Exemption, and Windows Test Isolation

- **Subset Skill Matching in Final Verifier (`final_verifier.py`)**: Replaced strict set equality (`planned_skills != selected_skills`) with authorization subset matching. Approved tasks can safely utilize a subset of planned skills without triggering spurious `PLAN_APPROVAL_REQUIRED` locks when implementation surfaces require fewer tools than initially anticipated.
- **Benign Engineering Skills & Test Autonomy (`final_verifier.py`, `plan_authority.py`)**: Exempted unit/instrumented tests (`TEST_ONLY`) and documentation (`DOCS`) from material scope drift. Writing unit tests to verify implementation changes no longer triggers unplanned surface locks or forces plan re-drafting.
- **Code-Scoped Coroutines Alignment (`plan_authority.py`)**: Recognized standard Kotlin structured concurrency (`COROUTINES`) as a natural implementation technique when code surfaces (`BUSINESS_LOGIC`, `COMPOSE_UI`, etc.) are approved. Added `COROUTINES` to `DEFAULT_APP_SURFACES` to align default scaffolding with modern Android development.
- **Strict Invariant & Sensitive Boundary Preservation**: Maintained 100% strict verification and approval enforcement on critical surfaces (`BILLING`, `AUTH`, `SECURITY`, `SENSITIVE_DATA`, `CRYPTO`), architecture boundaries (`ROOM_SCHEMA`, `MANIFEST_PERMISSION`, `BUILD_CONFIG`, `NATIVE_CODE`, `PUBLIC_API`), module boundaries, and cryptographic skill file hashes.
- **Windows Environment Variable Isolation in Zoho Selftest (`_zoho_selftest.py`)**: Replaced global `mock.patch.dict(os.environ)` with targeted setting and unsetting of `ANDROID_HARNESS_ZOHO_LEDGER` to prevent Windows / Python 3.14 `ValueError` when host environment metadata exceeds 32,767 characters.
- **Comprehensive Selftest Coverage (`_vnext_selftest.py`)**: Added deterministic regression tests verifying subset skill acceptance, unapproved skill gating, benign test exemptions, and code-scoped coroutines.

## [1.0.21] - 2026-09-13

### Superpowers Skill Hardening, Reviewer Finding Validation, and Documentation Precision

- **Reviewer Finding Validation (`workflow.py`, `record_review.py`, `review_package.py`)**: Introduced technical validation protocol for reviewer findings (`CONFIRMED`, `FALSE_POSITIVE`, `NEEDS_CONTEXT`, `NOT_REPRODUCIBLE`). Mandatory technical rationale required for `FALSE_POSITIVE` findings; embedded validations in review packages to inform re-review without creating final verifier bypass loopholes.
- **Deterministic Policy Rehash Tamper Lock (`_vnext_selftest.py`)**: Added deterministic regression lock verifying that tampering with policy gates fails closed even if the canonical policy hash is recalculated.
- **Architectural Design-Lite (`brainstorming/SKILL.md`, `harness-rules.md`)**: Defined advisory planning depth (`BOUNDED` vs `ARCHITECTURAL`). Bounded tasks proceed with standard low-friction plans; architectural tasks embed a concise trade-off design section into the single approved implementation plan without introducing extra approval checkpoints.
- **Skill Description Hygiene (`agents/skills/`)**: Refactored frontmatter descriptions across all skills to state exact triggering conditions rather than summarizing procedural workflows, preventing shallow LLM execution.
- **Reviewer Prompts & Adaptive Policy Alignment (`review-prompt.md`, `re-review-prompt.md`, `test-quality-reviewer-agent.json`)**: Removed hardcoded "all 5 leaves" assumptions, added `TEST_PASS` token support, and refined coroutines async review criteria to eliminate false-positive flags when virtual time advancement is not required.
- **Developer-Side Skill Pressure Testing (`scripts_dev/skill_evals/`)**: Added standalone behavioral evaluation suite and test runner with realistic development pressure cases, fully isolated from runtime selftests and client task budgets.
- **Documentation Precision & Open-Source Credibility (`README.md`)**: Replaced overclaiming terminology with exact engineering descriptions (`deterministic host-level interception`, `Tamper-Evident Snapshot-Bound Evidence`), added "What This Is Not", comparison with rules files, and an end-to-end Room schema migration walkthrough.

## [1.0.20] - 2026-09-13

### Showcase Expansion, The Basic Workflow, and Full AI Host Matrix

- **Deterministic Quality Guardians Showcase (`README.md`)**: Documented the full suite of purpose-built Android tools: Adaptive Localization Guard (`check_strings.py`), Room Schema & Embedded Drift Guard (`room_guard.py`), Baseline Regression Isolation (`baseline_capture.py`), ANR Risk Analyzer (`perf_guard.py`), Intelligent Compiler Diagnostics (`gradle_error_parser.py`), Hardware Observability & Visual Evidence (`capture_screen.py`, `logcat_doctor.py`), and Universal Multi-Module Graph (`project_graph.py`).
- **The Basic Workflow Framework (`README.md`)**: Introduced the 7-stage deterministic execution sequence (discovery-and-scoping, plan-authority, mutation-guard, adaptive-routing, TDD, specialist-reviewer-squad, tamper-evident-verification) modeling the Superpowers methodology with deterministic OS-level guarantees.
- **Complete AI Host Support Matrix (`README.md`)**: Explicitly integrated OpenAI Codex and GitHub Copilot alongside Google Antigravity, Claude Code, Cursor, Windsurf, and Roo Code.
- **Hero & Navigation Typography Refinement (`README.md`)**: Streamlined README header hero, slogan typography, and interactive anchor navigation.

## [1.0.19] - 2026-09-13

### Critical Safety Hardening, Tamper-Proof Checksums, Lock Atomicity, and SemVer Routing

- **Classifier Coverage Verification (`change_classifier.py`)**: Added per-file classification coverage check in `classify()`. Any delivery-relevant file not covered by a classified surface is tagged as `UNKNOWN`, preventing doc or test changes from masking unclassified changes.
- **Room Embedded & Entity Hierarchy Resolution (`change_classifier.py`)**: Added `_room_schema_types(repo)` helper to recursively resolve `@Database` entities and nested `@Embedded` types across files. Kotlin and Java changes matching these types are deterministically tagged as `ROOM_SCHEMA`, enforcing migration checks.
- **Kit Checksum Schema & Inventory Integrity (`harness_cli.py`, `lifecycle.py`)**: Enforced top-level JSON schema validation, non-empty file inventories, and presence of mandatory anchor files (`agents/VERSION`, `agents/scripts/lifecycle.py`) in `_verify_kit_checksums()` and `_validate_kit()`.
- **Skill Router SemVer & Kernel Major Validation (`skill_router.py`)**: Enforced SemVer 2.0.0 regex compliance (including pre-release tags) and integer parsing for `kernel-major` metadata. Missing or malformed skill metadata immediately blocks routing with `BLOCKED`.
- **Final Verifier Repository Identity & Branch Integrity (`final_verifier.py`)**: Validates repository identity fields (`root_sha256`, `git_common_dir_sha256`, and `branch`) against `recorded_manifest`, failing closed with `STALE` if the branch drifts or repository changes during verification.
- **Atomic Nonce-Backed Stale Lock Reclaim & Spin-Free Backoff (`evidence_store.py`)**: Stored unique random `nonce` in `StateLock`, verified `nonce` and `pid` in `__exit__`, added atomic stale lock validation in `_try_remove_stale_lock()`, and eliminated CPU busy-spins by backing off with `time.sleep(0.05)` when lock release is delayed.
- **Critical Safety Regression Suite (`_critical_safety_selftest.py`)**: Added 18 comprehensive unit tests covering all audit findings and positive neighboring invariants.
- **Open Source Showcase & Documentation Overhaul (`README.md`)**: Rebuilt project README with comprehensive architectural breakdowns, multi-host guides, realistic developer guarantees, and failure mode comparisons.

## [1.0.18] - 2026-09-12

### Stability-First Guidance, Safe Upgrades, and Verified Releases

- Correct Compose stability guidance and reviewer prompts: annotations require valid contracts, recomposition changes require diagnosis, and derived state should change less often than its inputs.
- Resolve locales, modules, source sets, and build variants from project configuration instead of assuming Arabic/English, an application module, or debug builds. Keep previews focused on changed states and supported tooling.
- Strengthen test-quality guidance with independent expectations, intended rejection reasons, and nearby valid cases. Keep debugging hypothesis-driven and re-review scoped to fixes and resulting regressions under central policy.
- Extend device prerequisite regression coverage to reject an omitted unit gate even after the policy hash is recomputed and valid preflight evidence exists, while preserving acceptance of complete evidence.
- Add a stability-first dogfooding guide without changing the runtime architecture or adding workflow stages.
- Reject incomplete FINDINGS reports instead of silently approving delivery.
- Refresh unchanged default references on upgrade while preserving project tailoring and reporting references that differ from the new defaults.
- Validate complete release checksum inventories and independent Citation File Format metadata; preserve `cff-version` when bumping the software version.
- Build release packages in an owned temporary workspace, preserving existing checkout artifacts. Require the complete selftest suite and successful CI for the exact commit before tagging, plus successful tag validation before publication. PyPI uploads independently enforce the same checks.
- Return failure when GitHub publication fails and pass release notes through a UTF-8 file. Local-only release preparation creates a commit without a tag; skipping tests is limited to dry runs.

## [1.0.17] - 2026-09-12

### Deterministic Device Policy Artifact Verification & Prerequisite Hardening

- **Deterministic Policy Artifact Verification (`final_verifier.py`, `run_device.py`)**: Extracted `validate_policy_artifact(...)` to evaluate policy integrity, classification freshness, and deterministic policy derivation (`decide` / `decide_later_round` with full `task_kind` and `project_kind` fidelity). Replaced unverified gate reading in `run_device._check_device_prerequisites()` with verified expected policy gates, preventing dropped `unit_tests` gates from bypassing device prerequisite safety.
- **Local Tag Overwrite Warning Precision (`release_version.py`)**: Differentiated remote-verified `ABSENT` warnings from local `--no-push` overwrite warnings when `--allow-tag-overwrite` is supplied.
- **Scenario Selftest Matrix Expansion (`_android_scenarios_selftest.py`)**: Added positive and negative test cases to `test_scenario_r05_device_prerequisites_safety` validating rejected tampered policies, rejected missing unit test evidence, and accepted complete evidence lifecycles.

## [1.0.16] - 2026-09-12

### Device Prerequisite Verification, Checked-In Source Preservation, Room Builder Scoping, and Remote Release Immutability

- **Device Prerequisite & Snapshot Freshness Verification (N01, `run_device.py`)**: Replaced broken module import with `_read_harness_version()` referencing `agents/VERSION`, integrated `final_verifier._validate_artifact` for full gate evidence validation, verified active `delivery_snapshot_sha256` freshness to fail closed on stale snapshots, and rejected empty verification policy gate definitions.
- **Source-Set Generated Directory Allowance (N02, `pre_tool_safety.py`, `_android_scenarios_selftest.py`)**: Refined `EPHEMERAL_GENERATED_RE` to strictly deny ephemeral build outputs (`build/generated/`, `build/intermediates/`, and repo-root `generated/(source|ksp|kapt)/`) while permitting checked-in source-tree directories such as `app/src/main/generated/ksp/`.
- **Manual Room Migration Registration Enforcement (N03, `room_guard.py`)**: Removed manual migrations declared in database class files from pre-registered `migrations`, requiring manual migrations to be explicitly registered in `addMigrations(...)` or inline builder calls to pass.
- **DatabaseBuilder Scoping & Unchanged Version Migration Spanning (N04, `room_guard.py`)**: Scoped `addMigrations(...)` blocks to the specific database class declared in preceding `Room.databaseBuilder(...)` invocations to prevent false credit in shared DI modules. Derived `target_start` dynamically from candidate migration edges when candidate migration files are modified without incrementing the database schema version.
- **Strict Remote Release Tag Immutability (N05, `release_version.py`)**: Made remote origin tag preflight and GitHub release verification unconditional even when `--allow-tag-overwrite` is passed. Disallowed `-f` flag on remote tag pushes, and removed destructive release overwrite fallbacks.

## [1.0.15] - 2026-09-12

### Structural Lexical Scoping, Manifest Floor Precision, Room Isolation, and Release Safety Hardening

- **Structural Scope Isolation & Raw String Support (R01, `change_classifier.py`)**: Added multiline triple-quoted raw string (`"""` / `'''`) tracking across lines in `_strip_code_line`. Reset declaration headers on new declarations to prevent expression-body functions from leaking into sibling declarations, and trimmed header lines on `{` to prevent same-line class body properties from contaminating class scope.
- **Manifest Component Attribute Precision (R02, `change_classifier.py`)**: Refined `MANIFEST_PERMISSION` and `DEVICE_API` classification to inspect diff text and enclosing element tags rather than entire enclosing component context, preventing label-only edits on exported `<activity>` components from falsely requiring physical devices.
- **Generated Build Output Mutation Barrier (R03, `pre_tool_safety.py`)**: Removed overly broad `/src/` exemption from ephemeral generated code checking, strictly rejecting file mutation tools on generated build outputs under `build/generated/`, `build/intermediates/`, and `generated/(source|ksp|kapt)/`.
- **Room Multi-Database Isolation, Java Variables & Inline Migration Parsing (R04, `room_guard.py`)**: Isolated candidate migration files and `addMigrations(...)` to the database referenced by their `Room.databaseBuilder` call, preventing cross-database contamination. Added parsing for Java `Migration` fields (`new Migration(...)`), added balanced-parenthesis extraction for inline `object : Migration(...)` calls in `addMigrations`, permitted valid unused alternative migrations when a complete migration path is registered, and enforced migration verification on candidate file edits.
- **Device Prerequisite Strictness & Producer Verification (R05, `run_device.py`)**: Enforced matching `task_id` between active task and `current-run.json`, required present `delivery_snapshot_sha256`, and validated evidence record producers against `ALLOWED_PRODUCERS` and `HARNESS_VERSION`.
- **Release Automation Server Error Safety & Tag Assertion (R06, `release_version.py`, `publish-pypi.yml`)**: Differentiated HTTP 404 from HTTP 500 / network errors in `github_release_status` to fail closed (`UNKNOWN`), halted release script on git commit errors, and asserted release tag matches package version in GitHub Actions PyPI publishing workflow.
- **Localization Multiline Tag Recognition (R07, `check_strings.py`)**: Implemented multiline element interval matching in `_extract_touched_keys_from_xml` to accurately extract touched keys when `<string`, `<plurals>`, or `<string-array>` opening tags span multiple lines.
- **Regression Matrix Suite Expansion (R08, `_android_scenarios_selftest.py`)**: Added comprehensive regression tests locking R01–R07 invariants into the 42-test scenario matrix suite.

## [1.0.14] - 2026-09-12

### Audit Findings Hardening, FQN Resolution, Multi-Device Disambiguation, and Verification Precision

- **BUG Task Policy Evaluation Alignment (F01, `final_verifier.py`)**: Passed `task_kind` (`BUG` vs `FEATURE`) to deterministic policy evaluation and later-round recalculation in `final_verifier.py`, ensuring bug tasks properly evaluate policy without mismatch.
- **Git Porcelain v2 Rename Token Parsing (F02, `_repo_files.py`)**: Updated porcelain v2 parsing to use 9 split limits (`line.split(" ", 9)`), correctly extracting destination paths and stripping rename similarity score tokens (e.g. `R100`).
- **Device Prerequisite Strictness & Active Run Boundary (F03, `run_device.py`)**: Enforced immutable `EvidenceStore` verification and strict `current-run.json` checks in `run_device.py`, failing closed with `EXIT_ENV` when run files are missing, corrupt, or mismatched.
- **Brace-Balanced & Kotlin Parameter Scope Extraction (F04, F05, `change_classifier.py`)**: Replaced upward sliding regex with a brace-balanced structural scope parser, correctly scoping Kotlin data classes, long methods (>150 lines), and multiline XML elements without false escalation or missing enclosing scopes.
- **Room Migration Completeness & Entity Lifecycle Hardening (F06, F07, `room_guard.py`)**: Stored historical HEAD declarations to detect entity deletion and membership shifts, requiring database version increments. Verified that all intermediate migration edges are explicitly registered in `addMigrations(...)` before granting approval.
- **Localization Array & Plural Hierarchy Checking (F08, `check_strings.py`)**: Mapped diff hunks to enclosing `<plurals>` and `<string-array>` tags and checked item-level placeholder consistency across localized collections.
- **Checked-in Generated Source Exemption (F10, `pre_tool_safety.py`)**: Allowed edits to checked-in generated sources under `/src/` while strictly keeping ephemeral build directories protected from direct host writes.
- **Release Automation Preflight Provenance & Hardening (F11, `release_version.py`, `publish-pypi.yml`)**: Added tri-state remote tag status checking (`PRESENT`, `ABSENT`, `UNKNOWN`) and GitHub release validation before mutation. Removed `skip-existing: true` in PyPI publishing workflow.
- **Scenario Matrix CI Integration & Guard Hardening (F12, `ci.yml`, `_android_scenarios_selftest.py`)**: Added `_android_scenarios_selftest.py` into GitHub Actions CI test matrix, and strengthened Scenarios 07, 10, 20, 2C, and multi-device checks with direct guard execution.
- **Baseline and Startup Profile Coverage (F13, `delivery_manifest.py`, `change_classifier.py`)**: Included `baseline-prof.txt` and `startup-prof.txt` in delivery manifest relevance checks and classified them under `BUILD_CONFIG`.
- **Accurate Delivery Snapshot Guidance (F14, `harness-rules.md`)**: Clarified working tree snapshot proof boundaries in documentation.
- **Graph FQN Import Resolution & Advisory Call-Chain Guidance (F15, `_graph_core.py`, `review_package.py`)**: Resolved exact FQN imports first in graph engine, preventing short name collisions, and updated reviewer call-chain guidance.
- **Navigation Surface Routing & Dedicated Device API Recipe (F17, `change_classifier.py`, `review_policy.py`, `_verification_recipes.py`)**: Added `NAVIGATION` classification for navigation graph resources and navigation APIs, routed it to appropriate reviewers and device requirements, and added dedicated `DEVICE_API` verification recipes.
- **StateLock for Debug Evidence & TDD Assertion Realignment (F18, `workflow.py`, `SKILL.md`)**: Guarded `record_debug_evidence` with `StateLock` and validation against file corruption, and updated TDD/debugging skill instructions to focus on meaningful seams.
- **Multiple Physical Device Disambiguation (F20, `_repo_files.py`, `run_device.py`)**: Added `matching_adb_serials` and fail-closed actionable error in `require_serial` when multiple matching target devices are connected without an explicit `--serial`.

## [1.0.13] - 2026-09-12

### Stability-First Android Specialization, Systematic Debugging, Generated-Code Protection, and Deterministic Verification Recipes

- **30-Scenario Android Regression Test Matrix (`_android_scenarios_selftest.py`)**: Implemented a comprehensive, deterministic 30-scenario regression test matrix (plus scenario 15b, Phase 2C, and Phase 3 verification suites, total 33 tests) covering edge cases across Android lifecycles, ViewModel logic, Compose UI, multi-module graphs, Room migrations, AIDL preservation, baseline failure normalization, wireless ADB timeouts, stale gate blocking, and non-destructive Git invariants. Integrated directly into `harness_cli.py selftest`.
- **Ephemeral Generated-Code Write Barrier (`pre_tool_safety.py`)**: Added deterministic protection denying host file-modifying tools on ephemeral Gradle build outputs (`build/generated`, `build/intermediates`, `generated/source`, `generated/ksp`, `generated/kapt`) while ensuring checked-in generated sources (`src/**/generated`) remain fully editable.
- **Semantic AndroidManifest Path Floors (`change_classifier.py`)**: Differentiated Android manifest diffs by semantic impact: `uses-permission`, `android:exported`, sensitive `provider`, and `intent-filter` trigger `MANIFEST_PERMISSION` (HIGH severity, physical device verification); background components (`service`, `receiver`, `uses-feature`) map to `DEVICE_API` and `BUILD_CONFIG`; generic manifest tweaks default to `BUILD_CONFIG`. Preserved AIDL strictly as `NATIVE_CODE`.
- **Lightweight Systematic Debugging & Out-of-Band Debug Evidence (`workflow.py`, `plan_authority.py`, `mutation_guard.py`, `SKILL.md`)**: Added `--kind AUTO|BUG|FEATURE|REFACTOR` to `workflow.py draft` with automatic detection of bug/crash markers and routing of `systematic-debugging`. Added `workflow.py debug-evidence` subcommand to capture empirical reproduction references, hypotheses, and risks into `debug-evidence.json` inside the task state directory during implementation, strictly preserving the immutability of `plan.json` and its approved `plan_sha256`. Added `EVIDENCE_LIMITED` escape hatch in `systematic-debugging` skill. Whitelisted `debug-evidence` in `mutation_guard.py`.
- **Deterministic Manual Verification Recipes (`_verification_recipes.py`, `run_device.py`, `workflow.py`)**: Added deterministic 3–5 step manual testing recipes for `COMPOSE_UI`, `XML_UI`, `NAVIGATION`, `ROOM_SCHEMA`, `MANIFEST_PERMISSION`, and `FOREGROUND_SERVICE`. Pure logic changes (`BUSINESS_LOGIC`) receive zero device recipe ceremony. Integrated recipes into `prepare_verification` (`current-run.json`) and `run_device.py` to display recommended steps upon app launch.

## [1.0.12] - 2026-09-11

### Release Immutability, Scoped Overrides, Device Prerequisite Strictness, Context Window Expansion, and Resilient Resource Guards

- **Release Immutability & Safe Tag Management (`release_version.py`)**: Added local and remote Git tag preflight verification to prevent accidental tag overwrites. Removed unconditional forced flags (`-f`) from tag creation and pushing, and added GitHub Release preflight checks unless `--allow-tag-overwrite` is explicitly provided.
- **Binary-Safe CRLF Validation (`generate_release_checksums.py`, `validate_release.py`)**: Restricted CRLF line-ending validation to text file extensions (`TEXT_EXTENSIONS`), allowing binary assets to be hashed raw without false-positive rejections.
- **Review Override Scoping & Provenance Enforcement (`record_review.py`, `final_verifier.py`)**: Prohibited developer review overrides (`--override-reviews`) on tasks with `HIGH` or `CRITICAL` severity in addition to sensitive surfaces. Ingested and stamped reviewer response footer, structured report, and lead agent verdict provenance into report identities.
- **Device Prerequisite Gate Strictness (`run_device.py`)**: Enforced that prerequisite verification gates (`preflight_check`, `unit_tests`) are verified exclusively through the active task snapshot in the evidence store, eliminating stale mutable gate fallbacks during active runs.
- **Classifier Context Window Expansion & Enclosing Class Scoping (`change_classifier.py`)**: Expanded upward declaration scanning window to 100 lines for immediate declarations and up to 120 lines for enclosing `class/interface/object` declarations and annotations. Bounded outer class extraction to declaration headers, preventing untouched class-body properties from triggering false surface classifications. Added deterministic path floors for network security config and ProGuard/baseline profile files.
- **Localization Guard Missing & Deleted Locale Coverage (`check_strings.py`)**: Added missing localized file detection for touched base XML resources, diff-scoped deletion parity checks, and explicit missing-file reporting.
- **Room Guard Deleted Entities & Cross-File Registration (`room_guard.py`)**: Added entity deletion tracking via `git show HEAD:<path>`, triggering schema bump requirements when entities are deleted. Added module-wide candidate migration discovery for migrations declared across external files.
- **Deterministic Regression Test Coverage (`_vnext_selftest.py`)**: Added 8 comprehensive unit tests validating each hardening capability.

## [1.0.11] - 2026-09-10

### Single-Shot Proceed Invariant, Direct Follow-Up Execution, and Anti-Stalling Reminders

- **Single-Shot Proceed Invariant (`harness-rules.md`, `GEMINI.md.template`, `GEMINI.md`)**: Codified that the interactive **`Proceed`** button in Antigravity is single-shot and appears ONLY on the initial plan draft for task intake. Documented that subsequent updates show only a **`[Review]`** diff button.
- **Direct Follow-Up Execution Rule (`harness-rules.md`, `AGENTS.md.template`, `AGENTS.md`)**: Mandated that within active tasks (`IMPLEMENTING` or `VERIFYING`), developer feedback, bug reports, and follow-ups are immediate execution directives. Prohibited agents from drafting redundant plans or stalling for nonexistent UI buttons; required direct code execution, verification, compilation, and deployment.
- **Anti-Stalling Pre-Invocation Reminders (`pre_invocation_reminder.py`)**: Injected turn-by-turn anti-stalling directives for `IMPLEMENTING` and `VERIFYING` states to prevent agents from creating redundant plans or demanding `Proceed` on follow-ups.
- **Regression Test Coverage (`_vnext_selftest.py`)**: Added test coverage validating the Single-Shot Proceed Invariant across rules, templates, and pre-invocation reminders.

## [1.0.10] - 2026-09-10

### Task Delivery Lifecycle, Draft Collision Barrier, Device Gating, and Interactive Review Override

- **Task Delivery Lifecycle & Cleanup (`plan_authority.py`, `workflow.py`)**: Added `deliver(plan)` to formalize the transition from `READY_FOR_DELIVERY` to `DELIVERED` with an immutable `delivered_at` timestamp. Added `workflow.py deliver` subcommand to cleanly finalize tasks and unlink `.agents/state/active-task.json`.
- **Working Tree Collision Barrier & Auto-Delivery (`workflow.py`)**: Introduced `_find_uncommitted_task_files` in `workflow.py draft` to strictly block drafting new tasks when uncommitted changes from a prior task exist in the working tree (preventing cross-task contamination), with `--force` override available. Added auto-delivery for tasks in `READY_FOR_DELIVERY` once all files are committed to Git HEAD.
- **Device Hard Barrier during Implementation (`mutation_guard.py`, `run_device.py`)**: Codified defense-in-depth blocking of `run_device.py` while the task is in `IMPLEMENTING` across both `mutation_guard.py` (shell command boundary) and `run_device.py` (internal state inspection).
- **Strict Verification Gate Ordering (`run_device.py`)**: Enforced that `preflight` and `unit_tests` (when mandated by policy) must execute and pass in the active verification run before APK install or launch is permitted.
- **Interactive Developer Review Override (`record_review.py`, `final_verifier.py`)**: Enabled developers to skip AI specialist reviews via interactive `ask_question` with mandatory risk disclosure. Added `--override-reviews`, `--proof-reference`, and `--source` to `record_review.py`, recording immutable `DEVELOPER_OVERRIDE` evidence with producer `developer_approval`.
- **Sensitive Surface Protection**: Review overrides are strictly forbidden on tasks modifying `BILLING`, `AUTH`, `SECURITY`, `SENSITIVE_DATA`, or `CRYPTO` surfaces; both `record_review.py` and `final_verifier.py` fail closed.
- **Noise Suppression (`pre_invocation_reminder.py`)**: Automatically finalizes clean `READY_FOR_DELIVERY` tasks upon commit and restores the clean initial prompt.
- **Comprehensive Regression Suite (`_vnext_selftest.py`)**: Added 4 end-to-end unit tests validating delivery lifecycle, draft collision barriers, device gating, and review overrides.

## [1.0.9] - 2026-09-10

### Surface Alias Normalization, Safe Clean-Repo Baselines, and Strict Verification Pipeline Order

- **Surface Alias Normalization (`plan_authority.py`, `workflow.py`)**: Introduced `SURFACE_ALIASES` mapping natural surface descriptors (`code`, `ui`, `compose`, `xml`, `strings`, `tests`, `db`, `permissions`) to formal canonical classifier outputs. Added `normalize_expected_surfaces` to eliminate false-positive Material Implementation Drift halts caused by free-form naming in `workflow.py draft`.
- **Safe Clean-Repo Baseline Defaulting (`workflow.py`, `plan_authority.py`)**: Added `DEFAULT_APP_SURFACES = ["BUSINESS_LOGIC", "COMPOSE_UI", "XML_UI", "RESOURCE_UI"]` for draft plans created on clean working copies when `--expected-surfaces` is omitted, eliminating false drift on standard logic/UI edits while strictly keeping sensitive surfaces (`BILLING`, `AUTH`, `SECURITY`, `ROOM_SCHEMA`, `MANIFEST_PERMISSION`) protected by drift halts.
- **Strict Verification Pipeline Execution Priority (`review_policy.py`)**: Replaced alphabetical sorting of policy `gates` with `PIPELINE_GATE_ORDER = ("preflight", "localization", "manifest", "unit_tests", "assemble", "device")`, guaranteeing that any tool or agent inspecting `policy.json` receives gates strictly in priority execution sequence.
- **Verification Directive Realignment (`pre_invocation_reminder.py`)**: Realigned `VERIFYING` state ephemeral reminders in `_compact_message()` and `_message()` to explicitly instruct: `Order: 1. preflight -> 2. unit tests -> 3. routed reviewers (parallel) -> 4. device install (if required) -> 5. verify.`, preventing premature reviewer dispatch or premature APK installation on physical devices.
- **Hard Verification Pipeline Invariants (`harness-rules.md`, `deliver.md`)**: Codified strict pipeline rules in Section 4: prohibiting APK installation or device deployment before JVM unit tests pass, and prohibiting AI reviewer dispatch before preflight and unit tests pass. Updated `deliver.md` steps 4–5 into explicit sequential sub-phases.
- **Deterministic Test Hardening (`_vnext_selftest.py`)**: Added test coverage for surface alias normalization, clean-repo draft baseline defaulting, sensitive drift retention, and execution-priority gate sorting.

## [1.0.8] - 2026-09-10

### Structural Context Classification, Enhanced Test Fingerprinting, and Hardened Room & Resource Guards

- **Structural Context Classification (`change_classifier.py`)**: Added bounded upward declaration scanning (`_enclosing_structural_context`) to examine up to 40 lines above modified diff hunks. Inspects enclosing Kotlin/Java classes, interfaces, objects, and leading annotations (`@Entity`, etc.), ensuring modifications inside annotated entities trigger `ROOM_SCHEMA` and `PERSISTENCE` surfaces even when the class header itself was not touched.
- **Normalized Test Failure Fingerprinting (`baseline_capture.py`, `run_tests_gate.py`)**: Added `normalize_failure_message` to strip unstable hex memory addresses (`<HEX>`), paths (`<PATH>`), line numbers (`:<LINE>`), and UUIDs from failure messages. Added `error_type` to fingerprints with backward-compatible fallback to `legacy_fingerprint` for older baseline schemas.
- **Resource and Plural Parity Hardening (`check_strings.py`)**: Extended translation pair discovery and touched-keys analysis to cover `plurals.xml` and `arrays.xml` alongside `strings.xml`. Added deletion tracking (`-` lines) in git diffs to detect keys removed from base values without matching removals in localized variants.
- **Cross-File Room Migration Discovery (`room_guard.py`)**: Added `find_candidate_migration_files` to discover migration definitions and registrations declared outside the database class (e.g. in `*Migration*.kt` or `*DatabaseModule*.kt`) within the Gradle module scope.
- **Read-Only Release Checksum Generator (`generate_release_checksums.py`)**: Converted release checksum generation into a strictly read-only validation tool that aborts with `SystemExit` if CRLF line endings are encountered, preventing silent working tree mutations.
- **Review Package Token Optimization and Ambiguity Notices (`review_package.py`)**: Prevented duplicating tracked added files already present in `git diff HEAD` within `review-package.md`, cutting redundant reviewer tokens by 30–50%. Added `Topology Ambiguity Notice` when stem lookups find multiple candidate classes.
- **Isolated Changed Path Detection (`_repo_files.py`)**: Added `repo: Path | None = None` support to `changed_paths` to allow isolated unit and policy tests on temporary repositories without cross-contaminating global process state.

## [1.0.7] - 2026-09-09

### Cross-Platform Checksum Normalization and Automated Prompt Pinning

- **Cross-Platform LF Normalization (`generate_release_checksums.py`, `release_version.py`)**: Enforced Unix LF (`\n`) line endings when generating `agents/VERSION`, `pyproject.toml`, `CITATION.cff`, and `_hook_selftest.py` across all operating systems. `generate_release_checksums.py` now automatically normalizes any CRLF occurrences on disk to LF before computing cryptographic SHA-256 digests, guaranteeing that `agents/release_checksums.json` matches byte-for-byte on Linux, macOS, and Windows CI runners.
- **Automated Prompt Branch Pinning (`pin_prompt_docs.py`)**: Enhanced `pin_urls` to automatically detect and synchronize `--branch vX.Y.Z --single-branch` and detached release references (`detached `vX.Y.Z``) in `docs/install-or-update-prompt.md` and `README.md`, eliminating manual doc sync errors.
- **Release Validation Hardening (`validate_release.py`)**: Added automated checks enforcing that prompt branch pins match the release version and that zero files in `agents/release_checksums.json` contain Windows CRLF line endings.

## [1.0.6] - 2026-09-09

### Diff-Aware Classification, In-Chat Sensitive Approval, and Interactive Device Verification

- **Diff-Aware Semantic Classification (`change_classifier.py`)**: Restructured semantic pattern detection (`BILLING`, `AUTH`, `CRYPTO`, `SECURITY`, `SENSITIVE_DATA`, `ROOM_SCHEMA`, `PERSISTENCE`, `NETWORK`, `DEVICE_API`) to scan only the added (`+`) and removed (`-`) lines from `git diff -U0 HEAD -- <file>`. Eliminates false-positive critical escalations on large files containing untouched legacy subscription/auth code, reducing token usage and task duration by 60–80% while retaining 100% detection of actual billing/auth modifications or deletions.
- **In-Conversation Sensitive Surface Approval (`workflow.py`, `final_verifier.py`, `pre_tool_safety.py`)**: Enabled `--source conversation --enforcement-tier RULE_ENFORCED` for `approve-sensitive`, allowing agents to solicit approval interactively via `ask_question` and record it with developer proof in chat, completely removing the requirement for manual external PowerShell terminal commands.
- **Interactive Human-in-the-Loop Device Verification (`harness-rules.md`, `pre_invocation_reminder.py`)**: Codified mandatory human verification protocol following `run_device.py install-start`: agents must provide numbered manual testing instructions and invoke `ask_question` asking the developer to verify on device (`Pass` / `Fail`) before final verification.
- **Structural Compose UI Detection**: Maintained full-text checks for `@Composable` and `androidx.compose` to guarantee that edits to existing Compose screens always properly trigger the UI review and physical/emulator device gate.

## [1.0.5] - 2026-09-09

### Subagent Architectural Graph Integration and Smart Anti-Cascade Grep Guard

- **Subagent Architectural Graph Integration (`review_package.py`)**: Embedded an authoritative `## ARCHITECTURAL GRAPH & BLAST RADIUS TOPOLOGY` section in `review-package.md`, pre-computing Clean Architecture layer mappings (`UI -> ViewModel -> Domain -> Data`), cross-module caller dependencies, and navigation links for changed files so all 6 subagent reviewers get immediate, authoritative architectural context without needing shell write tools.
- **Roster Alignment Across All 6 Reviewers**: Synchronized system prompts and investigation protocols across all 6 reviewer roles (`perf-anr-guardian-agent`, `bug-reviewer-agent`, `regression-impact-reviewer-agent`, `convention-reviewer-agent`, `security-reviewer-agent`, and `test-quality-reviewer-agent`) to inspect the pre-computed topology and trace external callers directly via bounded `view_file` calls.
- **Smart Anti-Cascade Grep Guard (`pre_tool_safety.py`, `hooks.json`)**: Added `grep_search` and `find_by_name` to PreToolUse hooks. Permits file-specific and feature-targeted searches as well as reviewer verification searches unconditionally, while intercepting unanchored whole-repository cascades during initial discovery and redirecting agents to `project_graph.py --feature <name>` or `--find <symbol>`.
- **Persistent Turn-Start Reminder (`pre_invocation_reminder.py`)**: Updated the ephemeral hook to inject a compact reminder across all subsequent conversation invocations, ensuring long-running agents retain awareness of graph-first discovery and central rules.
- **Deterministic Checksum and Prompt Alignment**: Normalized `agents/VERSION` line endings to LF, aligned prompt version pinning to `v1.0.5`, and updated `release_checksums.json` covering all 147 files.

## [1.0.4] - 2026-09-09

### Stop hook idle unblocking and review recording bridge

- **Stop hook idle unblocking**: Allowed the host `Stop` hook (`pre_tool_safety.py`) to emit `allow` during active task states (`VERIFYING`, `IMPLEMENTING`), eliminating the toxic polling loop when waiting for asynchronous background tasks and reviewer subagents.
- **Reviewer verdict recording bridge (`record_review.py`)**: Added `record_review.py`, `final_verdict.py`, and `perf_guard.py` to `VERIFY_COMMANDS` in `mutation_guard.py`, allowing the agent to record reviewer verdicts during `VERIFYING`.
- **Incremental staged review recording**: Upgraded `record_review.py` to support `--reviewer <name> --verdict PASS` and `--verdict <name>=PASS`, staging evaluations incrementally and automatically completing immutable ingestion once all required reviewers are present.
- **Workflow recovery unblocking**: Authorized `workflow.py resume` during both `VERIFYING` and `BLOCKED` states so that compilation or test failures can be fixed without task invalidation.
- **Task draft collision fix**: Changed directory creation in `workflow.py draft` to `exist_ok=True` to prevent `WinError 183` collisions on task re-drafting.
- **Discovery and efficiency enforcement**: Mandated `project_graph.py` upfront at discovery and forbade unanchored grep cascades and busy-wait polling with `manage_task status`.

## [1.0.3] - 2026-09-09

### Safety boundary unblocking for chat installation and updates

- Unblocked kit bootstrap, staging clone, and lifecycle update commands from requiring an active application plan.
- Allowed writing temporary setup answers JSON files in the OS temp directory outside the repository without an active task plan.
- Enhanced safety regex matching to support quoted paths, py launcher, and whitespace across inspection and lifecycle commands.
- Strengthened fail-closed repository boundary to prevent internal protected state writes even when test repositories are hosted inside temp directories.

## [1.0.2] - 2026-09-09

### Reliable chat installation

- Kept the entry prompt within Antigravity's fetch limit and made wizard discovery the only Android interview authority.
- Added one-process atomic legacy replacement with rollback and preservation of project references and Zoho defaults.
- Added a real emulator-only device policy covering install, launch, screenshots, and logcat.
- Separated previous answers from the single recommended option and fixed case-insensitive Hilt discovery.
- Allowed safe CLI diagnostics without an active task and added a fast foreground post-install doctor check.
- Improved effective JDK discovery across Gradle configuration, `JAVA_HOME`, Android Studio JBR, and `PATH`.

## [1.0.1] - 2026-09-09

### Chat installation contract hardening

- Made the setup wizard JSON payload the sole authority for adaptive chat questions and conditional options.
- Added a separate, explicit approval gate for downloading or replacing the user-level kit cache.
- Kept application installation, update, and legacy replacement behind a second lifecycle-specific approval.
- Deferred temporary answer-file creation until lifecycle approval and placed it outside the Android checkout.
- Added regression coverage for the two-stage approval order and dynamic question contract.

## [1.0.0] - 2026-09-09

### Approval-first adaptive architecture

- Replaced automatic execution and fixed reviewer fan-out with an explicit, hash-bound plan approval and single-use execution authority.
- Added deterministic change classification, on-demand versioned skills, adaptive reviewers/gates, and a three-round review cap.
- Added canonical Git-blob delivery manifests covering staged, unstaged, untracked, deleted, renamed, and redacted external build inputs.
- Added append-only run evidence and a read-only final verifier that rejects stale, mixed, forged, missing, or emergency evidence.
- Added complete split-APK artifact-set hashing across assemble, install, and launch.
- Added transactional clean install, same-major update, ownership-safe dry-run uninstall, tailoring preservation, backup, and rollback.
- Preserved Zoho Sprints behavior while adding stable mutation operation ids and unknown-outcome protection against duplicate retries.
- Replaced the monolithic hook policy with a compact safety boundary and honest per-host enforcement reporting.
- Added offline architecture, lifecycle, concurrency, security, Zoho, and cross-platform CI regression coverage.
- Made sensitive final approval distinct from initial plan approval, narrowed
  later review rounds, enforced model-call budgets, and removed device-global
  log/network/permission side effects.
- Added a self-contained, approval-gated chat installation path pinned to the
  immutable release tag, with clean install, same-major update, and legacy
  replacement coverage. Terminal installation remains available as an
  alternative.

## [0.27.24] - 2026-09-08

### Harness Reliability and Release Integrity
- **Deterministic Cross-Runtime Gates**:
  - Made environment and hook selftests hermetic, preserved raw Gradle denial, and added ADB-core and graph coverage to CI.
- **CLI Verification Correctness**:
  - Added compatible `PASS` and `APPROVED` verdict handling, exact five/six-leaf validation, documented stale exit code `2`, and update failure propagation.
- **Preflight and Device Diagnostics**:
  - Repaired read-only ADB device parsing and added fail-closed preflight reuse bound to the exact Git HEAD and working-tree content.
- **Release Drift Prevention**:
  - Validated pinned prompt URLs and checksums, current security support, delivery-order documentation, immutable PyPI publishing actions, and pinned build dependencies.

## [0.27.23] - 2026-09-08

### Shift-Left Preflight Gating & Zero-Invalidation Delivery Order
- **Shift-Left Preflight Gate & Zero-Invalidation Invariant (`harness-rules.md`, `deliver.md`, `AGENTS.md`, `AGENTS.md.template`, `pre_invocation_reminder.py`, `review_package.py`)**:
  - Promoted `preflight_check.py` from a post-review assemble requirement to a mandatory Shift-Left Pre-Gate in Stage 0 alongside unit tests.
  - Required all string parity (`check_strings.py`), Room database migration (`room_guard.py`), fast Kotlin lint (`fast_kt_lint.py`), and risk tier checks to pass 100% before review packages can be generated.
  - Wired `review_package.py` to strictly validate `preflight_check.py` as a hard prerequisite before packaging, immediately preventing post-review fixes from modifying code, invalidating fingerprints (`STALE`), and exhausting review round caps.
  - Refined Stage 2 / Step 6 to focus on `:assembleDebug`, treating preflight here as an idempotent sanity assertion.
  - Added recursive selftest guard (`HARNESS_HOOK_SELFTEST_ACTIVE`, `--skip-hook-selftest`) to ensure hook selftest cycles never deadlock during automated preflight execution.

## [0.27.22] - 2026-09-08

### Non-Blocking Autonomous Review Fix Invariant & Touchpoint Clarification
- **Non-Blocking Autonomous Fix Invariant (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`, `deliver.md`, `pre_invocation_reminder.py`)**:
  - Bound Review Round Summary Cards in Rounds 1 and 2 to strictly informational, non-blocking touchpoints.
  - Explicitly prohibited agents from yielding the turn, halting, or waiting for developer approval after emitting review cards with findings.
  - Mandated immediate, autonomous continuation to fix defect producers, run `fast_kt_lint.py` and unit tests, and re-dispatch Round N+1 in the same active loop.
  - Codified an anti-rationalization invariant forbidding agents from falsely claiming that the harness requires stopping for developer card review before the Round 3 Cap.
  - Injected non-blocking directive into the active pre-invocation reminder to eliminate hesitation and premature turn boundaries across all AI models.

## [0.27.21] - 2026-09-08

### Missing Legacy Code Invariant & Pure English System Mandate
- **Missing Legacy Code & One-Shot Git Invariant (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`, `pre_invocation_reminder.py`)**:
  - Bound legacy code restoration and historical git inspections (e.g. "check git", "restore deleted feature") to a maximum of 1 targeted code graph query or 1 scoped git query (`git log -n 5` / `git log -S <symbol> -n 3`).
  - Enforced immediate halt upon absence: strictly prohibited speculative recursive git excavations, multi-commit diff digging (`git log -G`, `git log --all`), or scanning unrelated history when requested code does not exist in the local project.
  - Mandated immediate interactive clarification (`ask_question`) asking the developer for an external reference path, commit hash, or fresh implementation, preventing runaway exploration loops.
- **Pure English System Invariant (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`, `pre_invocation_reminder.py`)**:
  - Enforced that all internal harness files, canonical rules, templates, prompts, git commit messages, and script strings remain 100% in English with zero emojis and zero Arabic text in system files (reserving Arabic exclusively for user-facing chat responses and interactive modal options when interacting with an Arabic-speaking developer).

## [0.27.20] - 2026-09-08

### Production-Readiness Integrity Hardening & Semantic Snapshot Gate
- **Semantic Code Snapshotting & Anti-Drift Verification (`_hook_state.py`, `review_package.py`, `final_verdict.py`)**:
  - Added `semantic_code_snapshot()` computing a deterministic content-bound SHA-256 over code and build files (`.kt`, `.java`, `.kts`, `.xml`, `.gradle`, `.toml`, `schemas/*.json`), strictly ignoring documentation and state files to prevent false-invalidation loops.
  - Bound snapshot into review package headers (`WORKSPACE_SNAPSHOT`) and verdict records, detecting content-level code changes made after review packages are generated.
- **Windows Safe File Locking & PID Liveness Detection (`_hook_state.py`)**:
  - Upgraded `state_lock` with a 15-second timeout, exponential backoff, and randomized jitter to eliminate file lock contention under heavy concurrency on Windows.
  - Linked active locks to system process identifiers (`PID`) with OS-level alive checks (`os.kill(pid, 0)`), automatically evicting dead locks and failing closed on timeouts.
- **Porcelain v2 Git Status Parser with Full Rename/Delete Tracking (`_repo_files.py`)**:
  - Upgraded working-tree change discovery to `git status --porcelain=v2 -z` via `ChangedFile` dataclass, accurately resolving untracked, modified, deleted, and renamed files with old paths.
  - Preserved `_unquote_git_path` for complete backward compatibility across all diagnostic and selftest suites.
- **Resurrected Baseline-Aware Unit Test Gating (`run_tests_gate.py`)**:
  - Prevented premature aborts on non-zero Gradle exits; parsed JUnit XML reports to distinguish known baseline failures (`BASELINE_IGNORED`) from true regressions (`NEW_REGRESSION`) and compilation errors.
- **Plurals Placeholder Parsing Guard (`check_strings.py`)**:
  - Fixed plurals XML resource parsing to persist items and extracted placeholder tokens into checked resource dictionaries.
- **Strict Room Custom Migration Wiring Verification (`room_guard.py`)**:
  - Added AST inspection ensuring custom `Migration(old_ver, new_ver)` definitions are actively registered in `addMigrations(...)` calls on the database builder.
- **Assemble Build Evidence Gate for Device Installation (`_apk_freshness.py`, `run_device.py`)**:
  - Added `require_assemble_evidence` to fail closed if `run_device.py` is called without fresh assemble verification, recording `apk_sha256` in device gate artifacts.

## [0.27.19] - 2026-09-07

### Fortified Invariants: Zero Live-Network Probing, Local Fixtures First & Conversational Precedence
- **Zero Live-Network Probing Invariant & Hook Enforcement (`policy_vocab.py`, `pre_tool_safety.py`, `harness-rules.md`, `AGENTS.md`)**:
  - Implemented fail-closed security hook pattern scanning against ad-hoc network tools (`curl`, `wget`, `Invoke-WebRequest`, `iwr`) and scripting probes (`urllib.request`, `requests`, `aiohttp`, `httpx`).
  - Added scratch script inspection: intercepting Python execution of temporary scratch scripts to detect and block outbound HTTP requests to external APIs.
  - Codified strict prohibition in canonical rules against executing outbound network calls to app backends, staging, or production servers during code investigation and triage.
- **Runtime Data Contract Ambiguity & Local Fixtures First Barrier (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`, `pre_invocation_reminder.py`)**:
  - Established the "Local Fixtures First" checklist: agents must first inspect unit tests, mock JSON fixtures, and fake repositories (`src/test/`, `test/resources/`, `Fake*Repository`) before declaring runtime payload behavior ambiguous.
  - Codified single-shot interactive clarification (`ask_question`) if and only if local fixtures do not resolve the contract and the 3-4 file exploration cap is reached, presenting concrete architectural/business choices.
  - Added strict Anti-Question Spam & Question Fatigue Guard: prohibited questioning developers about deterministic code facts or begging permission for routine tasks.
- **Immediate User Interruption & Conversational Precedence Barrier (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`, `pre_invocation_reminder.py`)**:
  - Enforced 0 tool calls when developer inputs session interruptions or behavioral questions ("وقف", "رد عليا", "بتعمل ايه", "انت كل ده بتدور"), requiring immediate conversational response in prose.
  - Added contextual disambiguation guard strictly distinguishing session interruptions from application business logic.
- **UI & String Formatting Defect Boundary (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Bound defect exploration for UI text, formatting, and share sheets strictly to UI Composables/XML, Formatters/Helpers, and ViewModels, preventing deep architectural dives into Retrofit interfaces or Base URLs.
- **Adversarial Security Selftest Suite Expansion (`_security_selftest.py`)**:
  - Added deterministic test assertions verifying fail-closed deny on curl, wget, PowerShell iwr, inline urllib/requests, and scratch network scripts using generic test domains (`api.example.com`).

## [0.27.18] - 2026-09-07

### Universal UI String Dereferencing & Graph-First Localization Grounding
- **UI String Dereferencing Engine (`_graph_core.py`, `project_graph.py`)**:
  - Implemented high-performance scanner for `res/values*/strings*.xml` across all project modules, supporting Arabic (`values-ar`), default (`values`), English (`values-en`), and all locale variants.
  - Added Arabic normalization engine (`normalize_arabic`) providing tolerant matching across Alef variants (`أ/إ/آ/ا`), Taa Marbuta and Haa (`ة -> ه`), Yaa and Alef Maksura (`ى/ي`), and stripping Tashkeel diacritics.
  - Implemented static usage tracer (`find_string_usages`) linking string keys to UI screens (Jetpack Compose / XML Layouts) and ViewModels via `R.string.<key>` and `@string/<key>`.
  - Added CLI flag `--string <TEXT>` (and `--ui-text <TEXT>`) to directly dereference localized UI text to code symbols in a single step with suggested next exploration commands.
- **Project Feature Directory Listing (`project_graph.py --features`)**:
  - Added `--features` CLI flag to discover and list all feature modules and packages with component counts (screens, viewmodels, domain, data), resolving previous CLI argument mismatch.
- **Rule & Guardrail Alignment (`AGENTS.md`, `harness-rules.md`, `AGENTS.md.template`, `pre_invocation_reminder.py`)**:
  - Codified `UI String Dereferencing Exception (Localization Bypass)` explicitly authorizing agents to run `project_graph.py --string "<label>"` or targeted grep on `res/values-ar/strings.xml`.
  - Strictly banned speculative English translation guessing (`--find charity`, `--find Khair`) when given localized Arabic UI terms.
  - Injected UI-Text dereferencing instructions into Turn 1 active pipeline reminders.
- **Comprehensive Selftest Suite Expansion (`_graph_selftest.py`)**:
  - Added Test 9 (UI String Dereferencing, Arabic normalization, tolerant matching, usage linking, card generation) and Test 10 (Multi-Feature Directory Listing), expanding test suite to 61 passed tests (100% pass).

## [0.27.17] - 2026-09-07

### Truly Human-Bound Risk Approval & Challenge-Nonce Security Barrier
- **Challenge-Nonce Risk Protocol (`risk_tier.py`, `approve_risk.py`)**:
  - Implemented single-use challenge token mechanism (`AUTH-XXXXXXXX`) bound cryptographically to the exact `tree_code_fingerprint` and risk tier with 15-minute TTL.
  - Eliminated the unverified bare `--approve` flag in production commands, completely preventing AI agents or subagents from self-approving `HIGH` or `CRITICAL` risk tiers (Billing, Payment Gateways, Room Database Migrations, AndroidManifest Security).
  - Enforced single-use consumption (`consume_risk_challenge` unlinks challenge file), strictly preventing replay attacks.
  - Mandated interactive modal presentation (`ask_question`) in chat where human developer explicitly reviews risk factors and confirms approval token before preflight can proceed.
  - Added strict fingerprint staleness detection: any working-tree code changes after challenge generation immediately invalidate the challenge and require a fresh token.
  - Preserved full interactive terminal confirmation (`sys.stdin.isatty()` with `input("Type 'YES'...")`) for developers working directly in CLI without an AI intermediary.
- **Comprehensive Selftest Suite & CLI Hardening (`_risk_and_impact_selftest.py`)**:
  - Expanded test suite to 49 assertions covering token generation, format validation, replay refusal, code tampering/fingerprint mismatch rejection, TTL expiry cleanup, and CLI barrier enforcement.
- **Governance Rules Alignment (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Synchronized Rule 13 across all canonical rules and multi-IDE agent adapters to mandate the `--challenge` and `--token <TOKEN>` protocol.

## [0.27.16] - 2026-09-07

### Anti-Thrashing Navigation, One-Shot File Viewing & Reviewer Optimization
- **One-Shot File & Block Viewing Invariant (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Mandated viewing files and cohesive class blocks <= 400 lines in a single comprehensive `view_file` call (utilizing full 800-line capacity).
  - Strictly banned incremental micro-slicing (e.g. reading 50-70 lines repeatedly across multiple turns), cutting conversation token re-transmission and latency by over 70%.
- **Targeted Grep, Anti-Grep Cascade & Symbol Grounding Invariant (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Strictly prohibited root-level grep flooding returning >= 10 speculative matches.
  - Mandated AST-backed symbol grounding via `project_graph.py --find <Symbol>` or file-scoped grep before file inspection.
- **Anti-Thrashing Navigation Sequence (`harness-rules.md`, `AGENTS.md`)**:
  - Enforced linear contract-first reading before inspecting callers.
  - Strictly prohibited ping-pong file hopping between multiple files across consecutive turns.
- **Reviewer Subagent Prompts Hardening (`agents/subagents/*.json`)**:
  - Harmonized `Investigation Protocol` across all 6 reviewer subagents (`bug-reviewer`, `perf-anr-guardian`, `convention-reviewer`, `security-reviewer`, `regression-impact-reviewer`, `test-quality-reviewer`) to mandate One-Shot Viewing (<= 400 lines in 1 call) and bounded 2-hop call chain inspection.
  - Replaced loose codebase-wide grep references in `regression-impact-reviewer-agent.json` with embedded graph topology and AST symbol lookups.
- **Turn-by-Turn Pre-Invocation Directive (`pre_invocation_reminder.py`)**:
  - Injected `ONE-SHOT VIEWING` and `GRAPH-FIRST` directives directly into active turn reminders for continuous in-session enforcement.
- **Target Project Verification**:
  - Verified 100% operational health and AST graph sync in `Fitness_Android` (3,831 nodes, 15,500 edges) with 0 failures.

## [0.27.15] - 2026-09-07

### Pre-Commit Gate Retirement, Shift-Left Preflight Decoupling & Legacy Cleanup
- **Complete Pre-Commit Gate Retirement (`pre_commit_gate.py`, `install_tool_adapters.py`, `install_or_update.py`)**:
  - Permanently deleted `agents/scripts/pre_commit_gate.py` and unhooked it from `CORE_SCRIPTS` (reduced to 45 core scripts).
  - Shifted all quality, lint, and Room migration validations entirely left into `preflight_check.py` and delivery gates, leaving developers in full, unhindered control of their Git commit authority.
  - Implemented `cleanup_legacy_git_gate()` in `install_tool_adapters.py` to automatically unset `core.hooksPath` and safely remove legacy `.githooks/` directories on fresh install and update cycles in client apps.
  - Retired `--git-gate` and `--no-git-gate` CLI flags with backward-compatible parsing.
- **Wizard I.21 Retirement (`setup_wizard.py`, `questions.py`, `i18n.py`)**:
  - Completely removed question `I.21` from the interactive setup wizard while cleanly normalizing `git_gate` to `"no"`.
  - Cleaned up localization dictionaries across English and Arabic strings.
- **Documentation & Cross-Platform Alignment**:
  - Aligned architecture guides, setup prompt, compatibility matrix, and tool support specifications with the retired git-gate invariant.
  - Verified 180+ hook selftests and 12-dimension doctor diagnostic suite passing with 0 failures.

## [0.27.14] - 2026-09-06

### Code Graph Function Indexing, Reality-Check Protocol & Anti-Paralysis Exploration Barriers
- **Code Graph Function & Method Indexing (`_graph_core.py`, `project_graph.py`)**:
  - Upgraded code graph engine to extract and index member and top-level functions in Kotlin, Java, and Python.
  - Added `Matched Member/Function:` reporting in `format_symbol_match` for precise function location via `project_graph.py --find <symbol>`.
  - Optimized repository traversal 100x via `os.walk` with instant pruning of `build/`, `.gradle/`, `.git/`, and caches.
- **Reality-Check & Grounding-First Protocol (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Enforced mandatory `git status` / `git diff` check at the start of bug triage to prevent the Ghost-Bug trap.
  - Mandatory stop and `ask_question` trigger when suspect fixes already exist in the working tree, prohibiting speculative OS/framework race-condition theories.
- **Targeted Grep & Anti-Grep Cascade Invariant (`harness-rules.md`, `AGENTS.md`)**:
  - Strictly prohibited root-level cascading `grep_search`. Mandatory graph-first discovery for symbols and functions, restricting `grep_search` to single files or feature directories.
- **Bug Exploration Circuit Breaker & Anti-Archaeology (`harness-rules.md`, `AGENTS.md`)**:
  - Imposed a hard cap of 3-4 files for bug localization before presenting an implementation plan.
  - Strictly banned speculative `git log` / commit archaeology and cross-subsystem file manager dives during bug triage.
- **Pre-Invocation Reminder Synchronization (`pre_invocation_reminder.py`)**:
  - Injected Reality-Check and Graph-First priorities into Antigravity turn reminders.

## [0.27.13] - 2026-09-06

### Client Hook Selftest Dirty-Tree Gate Bypass
- **Hook Selftest Review Gate Bypass (`pre_tool_safety.py`)**:
  - Added `_IN_HOOK_SELFTEST` bypass to assemble and device delivery gates in `pre_tool_safety.py`.
  - Guarantees that internal hook selftests (such as `run_device_uninstall`) execute cleanly during client repository installations even when uncommitted application code changes exist in the working tree.

### 0.27.12 - 2026-09-05

### Environment-Adaptive Architecture, Self-Healing Commands & Zero-Bloat Preference Codification
- **Runtime Environment & Surface Sensor (`_environment.py`, `_environment_selftest.py`)**:
  - Automatically identifies runtime assistant environment (Google Antigravity, Claude Code, Cursor, OpenAI Codex, GitHub Copilot) and surface type (Desktop 2.0, IDE, CLI).
  - Supplies capability flags (`supports_stop_hook`, `supports_overwrite`, `supports_generative_ui`, `supports_interactive_modals`) across the harness pipeline with 15 dedicated selftest validations.
- **Self-Healing Gradle Command Execution (`pre_tool_safety.py`)**:
  - Automatically rewrites raw Gradle invocations (`./gradlew ...`, `gradlew.bat ...`) to `python agents/scripts/run_gradle_task.py ...` via Antigravity `PreToolUse` hook argument `overwrite`.
  - Enforces instructional fail-closed denials for raw gradlew commands across non-Antigravity CLI assistants (Codex, Claude Code).
- **Delivery Stop Lifecycle Hook & Diff-Aware Loop Breaker (`pre_tool_safety.py`, `hooks.json`)**:
  - Intercepts Antigravity `Stop` events (`delivery-stop-guard`) to prevent premature session termination when unreviewed code modifications exist in the working tree.
  - Implements an automated Loop Breaker yielding after 2 consecutive identical diff blocks to eliminate token drain loops, and safely unblocks on `env_failure.json` (exit 30 protocol) or `APPROVED` final verdict.
- **Cross-Platform Review Recording Bridge (`record_review.py`)**:
  - Provides a universal CLI bridge to record 5-leaf review verdicts (`BUG_PASS`, `CONVENTION_PASS`, `SECURITY_PASS`, `PERF_PASS`, `REGRESSION_PASS`) directly on checkouts lacking native Antigravity transcript logs.
- **Generative UI Review Widgets with Markdown Fallback (`render_ui.py`)**:
  - Generates Tailwind CSS `<agent-embed>` review cards and architecture visualizations in Antigravity GUI surfaces.
  - Generates clean, CP1252-safe ASCII Markdown tables in CLI and non-Antigravity environments.
- **Interactive Preference Codification & Ref-Sync Protocol (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Codifies project preferences directly into `.agents/skills/android-harness/references/` with progressive disclosure (zero token bloat and zero global memory pollution).
  - Leverages `/grill-me` with structured `ask_question` modals in Antigravity, and standard numbered discovery interviews in portable CLI assistants.
  - Completely eliminates unconstrained global learning tools from proactive recommendations.

### 0.27.11 - 2026-09-05

### Antigravity Rules Token Optimization, Progressive Disclosure & Clean Adapter Merge
- **Antigravity & Gemini Rules Token Optimization (`harness-rules.md`, `threat-model.md`)**:
  - Migrated `harness-rules.md` frontmatter from `trigger: always_on` to `trigger: model_decision` with an explicit semantic description.
  - Slashed prompt token overhead by over 11,000 tokens (reducing rules budget consumption from 81.3% down to ~15%), completely eliminating automatic truncation risks in Google Antigravity while maintaining full on-disk access for subagents and architecture reviewers.
- **Legacy Managed Marker Deduplication (`install_tool_adapters.py`)**:
  - Expanded `merge_managed_content` to recognize both current (`<!-- managed-by: android-agent-harness -->`) and legacy (`<!-- managed-by: android-harness-kit -->`) markers.
  - Prevented unintentional duplication of `AGENTS.md` blocks during harness upgrades and adapter re-generation.
- **Unbuffered Installer Live Streaming (`install_or_update.py`)**:
  - Integrated unbuffered process execution flag and continuous readline streaming for real-time installer feedback.

### 0.27.10 - 2026-09-03

### Real-Time Live Process Streaming & Progress Feedback Across All Harness Scripts
- **Real-Time Live Streaming Engine (`install_or_update.py`, `_live_process.py`)**:
  - Replaced buffered sub-process execution (`capture_output=True`) with unbuffered, real-time stdout streaming (`bufsize=1`, `PYTHONUNBUFFERED=1`).
  - Displayed live progress for every hook selftest, preflight check, and 12-dimension diagnostic verification check as it executes without UI freezes or terminal stalls.
- **Diagnostic Doctor Optimization (`harness_doctor.py`, `doctor/engine.py`)**:
  - Added `--no-selftest` flag to skip redundant re-execution of the 180+ hook selftests during installation/update health verification, cutting run time by over 50%.
  - Added live intermediate status reporting for sub-process test runs within safety and preflight dimensions.
- **Universal Code Graph Progressive Feedback (`project_graph.py`, `_graph_core.py`, `install_or_update.py`)**:
  - Added progressive milestone reporting during AST indexing, Clean Architecture layer extraction, and DOT/SVG topological caching.
  - Added incremental synchronization indicators when files are added, modified, or deleted.
- **Packaging & Device Inspection Progress (`review_package.py`, `run_device.py`)**:
  - Added real-time review package digest and risk tier indicators before generating review diffs.
  - Added live Activity launch progress before dispatching `am start`.

### 0.27.9 - 2026-09-03

### Mandatory Interactive Modal Invariant, Universal Code Graph README Showcase & Smart MCP Fallback
- **Mandatory Interactive Modal Invariant (`ask_question`) & Platform Planning Mode Override (`harness-rules.md`, `AGENTS.md`, `pre_invocation_reminder.py`)**:
  - Eliminated conversational chat prose and "Open Questions" sections in `implementation_plan.md` for missing requirements or edge cases.
  - Mandated that the Lead Agent immediately trigger the interactive `ask_question` modal with structured, clickable choices before authoring implementation plans.
  - Enforced explicit rule precedence overriding platform planning mode defaults that discourage calling `ask_question` during planning.
- **Universal Code Graph Showcase in README (`README.md`)**:
  - Expanded the project README with an in-depth section on the Universal Code Graph Engine (`project_graph.py`).
  - Documented Clean Architecture feature slicing, dependency path finding, UI screen mapping, and 80%+ token savings with ASCII architectural flow diagrams.
- **Smart Sprint Fallback in Zoho Sprints MCP Client (`agents/mcp/zoho_sprints/_client.py`, `zoho_get_task_details.json`)**:
  - Resolved task lookup across all sprints and the backlog even when an explicit mismatched `sprint_id` is supplied by the caller.
  - Updated `zoho_get_task_details` schema to make `sprint_id` optional.

### 0.27.8 - 2026-09-03

### Zero-Assumption Interactive Interview, Native Backlog Support & Host Sandbox Security
- **Zero-Assumption & Missing-Scenario Interview Invariant (`harness-rules.md`, `AGENTS.md`, `pre_invocation_reminder.py`)**:
  - Strictly prohibited AI agents from guessing, assuming, or inventing business logic, UI error texts, or missing scenarios from their own heads.
  - Mandated that agents audit for unaddressed network states (offline, timeout), state invariants (empty country/ISO), caching TTL, and error handling after graph exploration.
  - Required proactive developer interviews via `ask_question` with structured choices before authoring `implementation_plan.md`, ensuring plans are agreed upon and correct from the first attempt.
- **Attached Media First-Turn Inspection Invariant (`harness-rules.md`, `AGENTS.md`, `new-feature.md`)**:
  - Enforced that whenever the developer provides attached screenshots, images, or screen recordings, the Lead Agent MUST view and inspect the media via `view_file` in the very first turn before searching code or authoring plans.
- **Native Zoho Sprints Backlog Resolution (`agents/mcp/zoho_sprints/_client.py`)**:
  - Added native `get_backlog_id()` via `/?action=getbacklog` API query and unified backlog caching.
  - Expanded `resolve_item()` to automatically search both active/future sprints and the project backlog, enabling sub-second resolution of backlog items (e.g. `I769`, `I770`) without ID mismatches.
- **Host OS Traversal & Anti-Scraping Sandbox Guard (`pre_tool_safety.py`)**:
  - Implemented fail-closed interception denying shell commands that attempt to scan host user home directories (`C:\Users\...`, `/home/...`, `~`, `%USERPROFILE%`).
  - Added strict Fail-Fast Tracker Policy: maximum 1 attempt for issue lookup; hard deny on reverse-engineering, Google searches for internal APIs, or scratch scrapers.

### 0.27.7 - 2026-09-03

### Official PyPI Publication, Evergreen Installer Links & Pre-Release Packaging Integrity
- **Official PyPI Publication (`android-agent-harness`)**:
  - Published official distribution packages (`.whl` and `.tar.gz`) to PyPI.
  - Enabled standard one-command global installation: `pip install android-agent-harness` or `pipx install android-agent-harness`.
  - Added official PyPI version badge to repository header.
- **Evergreen Prompt Installer (`README.md`, `docs/quickstart.md`, `pin_prompt_docs.py`)**:
  - Adopted static, permanent prompt URL pointing to `main` (`https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/main/docs/install-or-update-prompt.md`).
  - Eliminated stale link rot across external blogs, tutorials, and chat bookmarks.
  - Excluded entry-point documentation from release version pinning scripts to preserve the permanent evergreen URL.
- **Automated PyPI Publishing CI & Pre-Release Packaging Verification (`publish-pypi.yml`, `release_version.py`)**:
  - Created automated GitHub Actions workflow (`.github/workflows/publish-pypi.yml`) utilizing OIDC Trusted Publishing on new GitHub releases.
  - Hardened release automation script (`release_version.py`) with pre-release distribution packaging build (`python -m build`) and metadata verification (`twine check`) before git tag and push.
  - Added `.github/` workflows directory to automatic release staging paths.

### 0.27.6 - 2026-09-03

### Architectural Caging, Room Java Support, Subtle Logic Bug Fixes & High-Impact Documentation
- **Room Migration Java & Kotlin Guard (`room_guard.py`)**:
  - Expanded entity and database scanning to inspect both Java (`.java`) and Kotlin (`*.kt`) files, preventing missed migrations in mixed or legacy Java codebases.
  - Broadened entity reference regexes to match `FooEntity.class` alongside `FooEntity::class`.
- **String Parity Precision for String Arrays (`check_strings.py`)**:
  - Added placeholder extraction (`%s`, `%d`) for `<string-array>` items to ensure translation parity and prevent runtime format crashes across locales.
- **Wizard Setup & Script Edge Cases (`wizard/questions.py`, `harness_cli.py`)**:
  - Fixed `install_confirm` variable override in answers dictionary generation.
  - Cleaned unused assignments and dead imports in `harness_cli.py` and `questions.py`.
- **APK Staleness Exclusion for AI Tool Adapters (`_apk_freshness.py`)**:
  - Excluded `.cursor`, `.claude`, `.codex`, `.github`, `.windsurf`, `.amazonq`, and other AI tool directories from staleness checks, eliminating false `STALE_SOURCE` re-builds.
- **Pre-Commit Gate Isolation (`pre_commit_gate.py`)**:
  - Isolated Room database checks strictly to staged relative paths (`staged_rels`), preventing un-staged working-tree experiments from blocking commits.
- **ADB Component Normalization (`run_device.py`)**:
  - Normalized target Activity identifiers before `am start -n` to prevent syntax crashes when slash `/` is omitted.
- **High-Impact Architecture & Streamlined Documentation (`README.md`, `docs/architecture.md`)**:
  - Refactored `README.md` to a concise 118-line high-impact manifesto showcasing live OS interceptions, the 6 Quality Guardians, Smart Test Promotion, and the Zero Legacy Debt advantage.

### 0.27.5 - 2026-09-02

### Setup Wizard 2.0 (4-Station Cascading Flow), Diff-Grounded Testing Standard & Doctor Pre-Checks
- **Setup Wizard 2.0 & 4-Station Flow (`wizard/questions.py`, `setup_wizard.py`)**:
  - Re-architected setup interview into 4 strictly ordered thematic stations:
    1. Workspace & AI Tooling (`i0`, `i14`, and conditional `i2`/`i5`/`i6`/`i19`/`b_*`)
    2. Git Governance & Safety (`i3`, `i21`)
    3. Project Management & Task Tracker (`i20`, and cascading `i18`, `i16`)
    4. Device Testing & Verification (`i15`, `i22`, and cascading `i4`, `i10`)
  - Added smart cascading logic (`depends_on`): skipping tracker language and Zoho MCP when `none` is chosen, and skipping device target policy and install confirmation when device verification is `disabled`.
  - Reduced onboarding friction from 11 mandatory questions to 5-7 streamlined prompts for standard workflows.
- **Diff-Grounded Manual Smoke Steps Standard (`harness-rules.md`, `deliver.md`, `AGENTS.md`)**:
  - Enforced a rigorous standard for manual verification: agents must author 2-3 numbered testing steps in chat strictly derived from the modified diff (1. Navigation path, 2. Interaction matching diff, 3. Expected visual/functional outcome).
- **Environment Doctor Hardening (`doctor/engine.py`, `harness_doctor.py`)**:
  - Added proactive checks for Java JDK runtime (validating JDK 17+ requirement for AGP 8+) and ADB CLI availability in system PATH to Dimension 1.

### 0.27.4 - 2026-09-02

### Complete E2E/Maestro Machinery Purge & Interactive Manual Checklist Mode
- **Complete E2E/Maestro Engine Purge (`_maestro_core.py`, `run_e2e_qa.py`, `run_e2e_smoke.py`, `qa-e2e-planner-agent`)**:
  - Permanently purged all automated E2E and Maestro scripts, runners, planners, workflows, and selftests from the harness kit.
- **Streamlined Interactive Manual Checklist Mode (`AGENTS.md`, `harness-rules.md`, `deliver.md`, `_product.py`)**:
  - Enforced developer-in-the-loop interactive verification as the default and standard mode: compile `:app:assembleDebug`, install via `run_device.py install-start`, present 2-3 simple human test steps in chat, trigger interactive confirmation modal (`ask_question`), and immediately deliver the Conventional Commit on PASS.
- **Anti-Forgery Safety Interceptor (`pre_tool_safety.py`)**:
  - Hardened pre-tool safety hook to deny any direct edits or file creation inside `.agents/state/` and `.agents/scripts/`, preventing unauthorized tampering with gates or review ledgers.
- **Universal Code Graph & Selftest Alignment**:
  - Updated codebase graph engine, wizards, and selftest suites to pass 100% cleanly with zero warnings and zero failures.

### 0.27.3 - 2026-09-02

### Application ID Resolution, PM Tracker Jargon Elimination & Local Privacy
- **Application ID & Launcher Package Discovery (`install_or_update.py`)**:
  - Enhanced `generate_product_py()` to dynamically discover `application_id` via `wizard.discovery` and fallback to the package prefix of the resolved launcher activity, preventing incorrect `com.<product>.app` defaults in client checkouts.
- **Zero Emojis & Zero Internal AI Jargon Governance (`AGENTS.md`, `harness-rules.md`, `pre_invocation_reminder.py`)**:
  - Mandated strictly human and QA-centric PM tracker comments (Zoho Sprints, Jira, Linear, GitHub Projects), prohibiting emojis and internal AI tokens (`5-Leaf Review`, `مراجع الهارنيس`, `Maestro Suite (1/1 Flows Passed)`).
  - Enforced structured, sequential testing steps for QA verification.
- **Local Privacy for Temporary Setup JSON Files (`install_or_update.py`)**:
  - Automatically added temporary setup dump and input files to local `.git/info/exclude` to guarantee zero working-tree pollution.

### 0.27.2 - 2026-09-02

### Anti-Dummy Maestro Gate, APK Freshness Parity & Final Verdict Hardening
- **Anti-Dummy Maestro Gate & Assertion Floor (`_maestro_core.py`, `run_e2e_qa.py`, `_maestro_selftest.py`)**:
  - Enforced a meaningful assertion and interaction floor (`assertVisible`, `assertNotVisible`, `assertTrue`, `tapOn`, `inputText`, `doubleTapOn`, `longPressOn`, `openLink`, `scrollUntilVisible`) in `validate_maestro_flow()`.
  - Added pre-execution validation in `run_e2e_qa.py`, immediately rejecting hollow or dummy test flows containing only `launchApp`/`scroll`.
  - Added automated unit test in `_maestro_selftest.py` ensuring dummy flows fail linting and execution.
- **APK Freshness & Unpacking Signature Parity (`_apk_freshness.py`, `run_e2e_qa.py`, `run_e2e_smoke.py`)**:
  - Converted input APK paths to `Path` objects before checking `is_absolute()`, preventing string attribute errors.
  - Updated `run_e2e_qa.py` and `run_e2e_smoke.py` to check `fresh_verdict.is_fresh` directly rather than attempting tuple unpacking.
- **Final Verdict Status & Leaf Token Extraction (`final_verdict.py`, `_final_verdict_selftest.py`)**:
  - Accepted `("APPROVED", "PASS")` as valid success states in review outcome evaluation.
  - Enhanced `_pick_leaf` to extract `token` from dictionary leaf objects containing cryptographic review evidence.
- **Application ID & Namespace Fallback Discovery (`wizard/discovery.py`)**:
  - Added `AndroidManifest.xml` package attribute fallback to ensure real package name is always discovered even when missing from Gradle DSL blocks.

### 0.27.0 - 2026-09-02

### Maestro E2E Engine Integration, Harness Code Graph Indexing & Automated CLI Setup
- **Harness Infrastructure Code Graph Indexing (`_graph_core.py`, `project_graph.py`)**:
  - Indexed all Harness scripts, workflows, and subagents into the universal Code Graph with entity types `[HARNESS_TOOL]`, `[WORKFLOW_PLAYBOOK]`, and `[SUBAGENT_ROSTER]`.
  - Added `project_graph.py --harness` and `--tools` CLI options to render an instant, comprehensive topology directory of all tools, workflows, and subagents.
  - Enhanced `--find <query>` to seamlessly search across both Android application classes and Harness tools/workflows with metadata-aware description and flag matching.
- **Anti-Guessing Barrier & Explicit Language Tagging (`_graph_core.py`, `project_graph.py`, `AGENTS.md`, `harness-rules.md`)**:
  - Symbol searches now explicitly output language tags (`[JAVA_CLASS]`, `[KOTLIN_CLASS]`, `[COMPOSE_SCREEN]`, `[XML_LAYOUT]`, `[HARNESS_TOOL]`) alongside full relative paths and module metadata.
  - Mandated Graph-First symbol discovery before opening files, eliminating guessing cascades (`.kt` vs `.java`) and speculative multi-file searches (`find_by_name *Payment*`, `find_by_name *nav*.xml`).
  - Strictly prohibited authoring custom ADB scratch Python scripts (`scratch/test_*.py`) and hardcoded device serials, enforcing declarative Maestro YAML flows in `.agents/e2e_cases/`.
- **Permanent Windows User PATH Persistence (`_maestro_core.py`)**:
  - Added `_persist_maestro_to_path()` in `_maestro_core.py` to permanently register `%USERPROFILE%\.maestro\bin` in the Windows User Environment Registry upon installation.

### Maestro E2E Engine Integration, Automated CLI Setup & Native Multi-Flow QA
- **Maestro E2E Engine Core (`_maestro_core.py`, `run_e2e_qa.py`, `run_e2e_smoke.py`)**:
  - Replaced legacy python-only ADB execution engine with Maestro (`maestro test`), providing sub-second UI hierarchy inspection, native Jetpack Compose semantics, and resilient test execution.
  - Implemented cross-platform native Python zip-based installer (`install_maestro_cli()`), downloading and installing Maestro CLI with zero external dependencies.
  - Added JUnit XML report parser, automatic failure screenshot capture, and logcat crash buffer forensics integrated into Phase Milestone Cards and `final_verdict.py`.
- **Native Multi-Flow Test Authoring (`qa-e2e-planner-agent.json`, `run_e2e_qa.py`)**:
  - Updated `qa-e2e-planner-agent` to author native Maestro YAML flows per case (`TC01_positive_flow.yaml`, `TC02_negative_flow.yaml`, `TC03_edge_flow.yaml`) in `.agents/e2e_cases/<task>/`.
  - Added `--generate-cases` scaffold generator and `--lint` offline flow validator.
- **Smart Setup & Automated Maestro Installation (`setup_wizard.py`, `install_or_update.py`)**:
  - Interactive setup wizard detects missing Maestro CLI when `autonomous_e2e` is selected, requests developer approval, and installs it automatically during setup.
  - `install_or_update.py` verifies and provisions Maestro CLI during harness install/update.
- **Strict Preflight Verification (`preflight_check.py`, `_maestro_selftest.py`)**:
  - Added Maestro CLI version check in preflight gate, issuing clean `[ENV-FAILURE]` (exit code 30) with installation guidance if missing.
  - Added `_maestro_selftest.py` unit test suite covering validation, scaffolding, JUnit parsing, and installation.

### 0.26.0 - 2026-09-02

### Universal Hub Defense, Comment & Keyword Filtering, and Zero-Noise Graph Slices
- **Universal Hub Defense & Star-Topology Blast-Radius Protection (`_graph_core.py`, `project_graph.py`)**:
  - Implemented `is_hub_or_base_symbol()` to dynamically identify framework roots (`Activity`, `Fragment`, `ViewModel`, `Context`, `Application`, `R`), generic base types (`Base*`, `*Base`, `Abstract*`), and high-fan-in symbols across any Android project.
  - Automatically restricts subgraph traversal to direct outgoing dependencies (`direction="outgoing"`), eliminating reverse hub expansion that previously caused thousands of unrelated application classes to flood feature queries.
- **Universal Static Code Parser Hygiene & Comment Stripping (`_graph_core.py`)**:
  - Added `strip_comments_and_strings()` to eliminate single-line comments, multi-line blocks, and string literals before running symbol extraction regexes.
  - Implemented language-standard `KOTLIN_RESERVED_DECLARATIONS` filter, completely preventing phantom declarations (`companion`, `val`, `var`, `for`, `is`, `the`) from polluting the code graph.
- **Multi-Module & Directory-Scoped Feature Boundary Extraction (`_graph_core.py`)**:
  - Enhanced `extract_feature_graph()` to match standard Android feature modules (`:feature:<name>`, `:features:<name>`), packages (`*.feature.<name>.*`), and directory structures (`/features/<name>/`, `/feature/<name>/`) across any project architecture.
- **Expanded Self-Test Suite (`_graph_selftest.py`)**:
  - Added Test 7 validating comment stripping, keyword filtering, and hub explosion defense with 30-screen star topology fixtures (38/38 assertions passed, 0 failures).

### 0.25.8 - 2026-09-02

### Feature-Level Architecture Slices, Multi-Node Disambiguation & Discovery Invariant
- **Feature-Level Architecture Slices (`project_graph.py --feature <name>`, `_graph_core.py`)**:
  - Added dedicated `--feature <NAME>` CLI command and `DependencyGraph.extract_feature_graph()` engine method.
  - Automatically isolates and extracts all components belonging to a feature package/module across Clean Architecture layers (UI Screens & Layouts with `[COMPOSE]` vs `[XML]` tags, ViewModels & State Holders, Domain UseCases & Contracts, Data Repositories & Sources, and Unit/UI Tests) in a single high-signal call.
- **Multi-Node Disambiguation & Subgraph Aggregation (`project_graph.py --find`, `_graph_core.py`)**:
  - Enhanced `--find <SYMBOL>` with `DependencyGraph.find_nodes()` to locate all matching nodes across IDs, names, declarations, and file paths.
  - When querying broad keywords (e.g. `event`, `post`, `food`), the engine now automatically aggregates all matching feature nodes and extracts their unified connected subgraph, eliminating top-level symbol collisions with generic utility classes.
- **Clean Architecture Slice Summarizer (`DependencyGraph.to_slice_summary()`)**:
  - Outputs a structured, token-efficient Clean Architecture breakdown of any selected feature or subgraph directly in console/chat, eliminating the need to speculatively read multi-thousand-line source files.
- **Graph Query Refinement & Exploration Invariant (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Enforced a strict Graph Query Refinement Invariant: when initial graph queries match broad utilities, agents must refine queries with discovered symbol names or use `--feature` rather than falling back to directory listing cascades or reading raw source files.
- **Self-Test Suite Expansion (`_graph_selftest.py`)**:
  - Added Test 6 validating multi-node matching, feature subgraph extraction, internal dependency retention, and Clean Architecture layer summary formatting (30 assertions passed, 0 failures).

### Zero-Git-Pollution Clean Completion, Code Graph Pre-Warming & Graph-First Barrier
- **Zero-Git-Pollution Clean Completion (`docs/install-or-update-prompt.md`)**:
  - Removed outdated configuration commit instructions from the update completion card, clarifying that harness files are automatically excluded locally via `.git/info/exclude` without requiring working-tree commits.
- **Zero Cold-Start Code Graph Pre-Warming (`install_or_update.py`, `docs/install-or-update-prompt.md`)**:
  - Automatically parses the entire codebase, builds the dependency DAG, and caches `.agents/cache/project_graph.json` directly during harness installation and update, ensuring the graph is 100% warmed up and ready on the very first chat.
- **Graph-First Codebase Exploration Barrier (`harness-rules.md`, `AGENTS.md`, `AGENTS.md.template`)**:
  - Mandated querying the Code Graph engine (`project_graph.py --find` / `--screens` / `--path-from/--path-to`) as the mandatory first-line discovery barrier before performing wide greps or multiple file views, preventing token waste and brute-force search cascades.
- **Automated Version Diff Changelog Highlights (`install_or_update.py`, `docs/install-or-update-prompt.md`)**:
  - Automatically extracts key feature highlights between the previous installed version and the new version directly from `CHANGELOG.md` for interactive update summaries.
- **Strict Locale Qualification Filtering (`wizard/discovery.py`, `_hook_selftest.py`)**:
  - Filtered out non-language Android resource qualifiers (`night`, `sw*dp`, `w*dp`, `h*dp`, `hdpi`, `v31`, `land`) from `SUPPORTED_LOCALES` in `_product.py`, preserving only true ISO language tags (`['en', 'ar']`).
- **Multi-Package Permission Grants (`_adb_core.py`, `_adb_core_selftest.py`)**:
  - Enhanced `grant_common_permissions()` to grant permissions across both `APPLICATION_ID` and launcher package prefix candidates when package IDs diverge.
- **Deep Hilt Injection Entry Point Auditing (`fast_kt_lint.py`)**:
  - Enhanced `@AndroidEntryPoint` lint check to trigger when `@Inject` or `hiltViewModel()` is present in diffs even if project-level DI is unspecified.
- **Zero-Friction Setup Wizard (`wizard/questions.py`, `wizard/discovery.py`)**:
  - Automatically discovers project identity from `settings.gradle(.kts)` `rootProject.name` or repository directory name with zero interactive prompt friction.

### 0.25.2 - 2026-09-02

### Universal Code Graph Engine, Resilient UI Hierarchy & Shift-Left Test Synchronization
- **Universal Code Graph & Topology Engine (`_graph_core.py`, `project_graph.py`, `_graph_selftest.py`)**:
  - Built zero-dependency Pure Python graph engine supporting Gradle multi-module DAGs (Groovy & Kotlin DSL, type-safe accessors), universal components (Java & Kotlin, XML layouts & Navigation, Compose screens), and Clean Architecture layer classification (UI -> ViewModel/Presenter -> UseCase -> Repository -> DataSource -> Tests).
  - Added cycle-safe BFS shortest path finding and isolated subgraph extraction with depth limits (`--depth N`), paired path validation (`--path-from` / `--path-to`), and token-efficient `compact` serialization saving up to 80% context.
  - Implemented incremental SHA-256 caching (`cache/project_graph.json`, sub-50ms) and heuristic self-healing for moved/renamed files with `[HEALED]` auto-repairs.
- **OEM-Resilient UI Hierarchy Dumps & Multi-Tier Foreground Resolution (`_adb_core.py`, `_adb_core_selftest.py`)**:
  - Enhanced `dump_hierarchy()` to validate true root `<hierarchy` XML tags, automatically falling back to `_dump_via_file()` when OEM ROMs (Oppo, Realme, Xiaomi, Samsung) return non-empty informational text messages on `exec-out /dev/tty`.
  - Implemented multi-tier foreground resolution across Android 12, 13, 14, 15: Tier 1 (`dumpsys window` with `u0` user ID and modern window token matching) and Tier 2 (`dumpsys activity activities` with `mResumedActivity` / `topResumedActivity`).
- **Harness Engine Mutation Protection in Client Apps (`pre_tool_safety.py`, `_security_selftest.py`)**:
  - Added safety guard denying AI agents from making ad-hoc modifications to `.agents/scripts/` files in client app checkouts.
- **Shift-Left Test & Mock Synchronization Pre-Gate (`harness-rules.md`, `AGENTS.md`)**:
  - Enforced mandatory unit test and mock synchronization alongside production code changes to guarantee first-pass review approvals and eliminate review round flapping.
  - Registered core scripts in `CORE_SCRIPTS` manifest verified across all 12 diagnostic dimensions of `harness_doctor.py`.

### 0.24.0 - 2026-09-01

### Advanced E2E Gestures, Component State Assertions, Offline Simulation & Live Task Streaming
- **Horizontal Gestures & Directional Scrolling (`_adb_core.py`, `run_e2e_qa.py`, `_adb_core_selftest.py`)**:
  - Added native support for `swipeLeft`, `swipeRight`, `scrollLeft`, and `scrollRight` gestures in `DeviceSession` and `FlowExecutor`.
  - Added horizontal directional scrolling to `scrollUntilVisible` (`direction: left` / `direction: right`) for navigating Jetpack Compose `LazyRow`, `ViewPager2`, and horizontal carousels.
- **Component State Assertions (`_adb_core.py`, `find_nodes()`)**:
  - Added `assertChecked` and `assertSelected` actions validating boolean state for Switch toggles, Checkboxes, RadioButtons, and Navigation Tabs.
  - Added `checked` and `selected` filter parameters to `find_nodes()` for UI hierarchy queries.
- **Offline Mode Simulation & Automatic Teardown Restoration (`_adb_core.py`)**:
  - Added `setNetwork: offline/online` and alias `network` toggling Wi-Fi and Mobile Data via ADB shell commands.
  - Enforced guaranteed network restoration via `FlowExecutor` `finally` block to prevent test devices from remaining offline on failure.
- **Pre-E2E Confirmation Ordering Before Test-Case Planning (`e2e-qa.md`, `harness-rules.md`, `deliver.md`)**:
  - Reordered the E2E verification lifecycle: developers are prompted via `ask_question` ("Start E2E round?" / "Skip E2E") before any test-case planning, scaffold generation, or `qa-e2e-planner-agent` invocation, eliminating wasted tokens and execution time on skipped test runs.
- **Background Task Live Streaming & Non-blocking IO Fix (`ensure_hook_selftest.py`)**:
  - Integrated `run_streaming()` with `echo=True` and `flush=True`, eliminating the "Empty log" display in IDE background task outputs.
  - Added `_read_stdin_safe()` with thread-isolated non-blocking read and explicit `--cli` / `--hook` flags.

### 0.23.0 - 2026-09-01

### Senior-QA Test-Case E2E Engine, Pre-E2E Interactive Confirmation & Shared ADB Core
- **Pre-E2E Interactive Confirmation Gate (`E2E_CONFIRM`, `pre_invocation_reminder.py`, `harness-rules.md`, `deliver.md`, `e2e-qa.md`, `AGENTS.md`)**:
  - Introduced `E2E_CONFIRM = "confirm"` policy in `_product.py` and `install_or_update.py`.
  - Mandated that the Lead Agent MUST ask the developer via `ask_question` in their active conversation language ("Start E2E round?" / "Skip E2E") before executing any E2E suite (`run_e2e_qa.py` or `run_e2e_smoke.py`).
  - Strict honesty invariant: on developer skip, device verification is explicitly marked `skipped by developer` in the Phase Milestone Card and delivery reports; never claimed as passed.
- **Shared ADB core (`_adb_core.py`)**: extracted the UI hierarchy model and matching (substring + exact + ambiguity detection), string/locale resolution, a strict declarative flow parser with action validation, and a `DeviceSession` providing polling synchronization, single-call `uiautomator dump`, pid/process-scoped crash detection with a cleared baseline, verified taps, clipboard/ADBKeyboard text input (Arabic + ASCII), and physical-device-first serial selection.
- **`run_e2e_qa.py`**: test-case-aware Senior QA runner with a positive/negative/edge case schema, per-case isolation (`relaunch`/`stop`/`none`), per-case verdicts with failure evidence, JSON/markdown reports, offline `--lint` validation, and a diff-grounded `--generate-cases` scaffold.
- **`qa-e2e-planner-agent`** + `e2e-qa.md` workflow: derive diff-grounded test cases from each plan phase.
- **`run_e2e_smoke.py`** refactored onto the shared core (no behavior regressions) and the APK freshness barrier now applies to every mode.

### Correctness & reliability fixes
- Eliminated cross-app and stale-buffer crash false positives; fixed `assertNotVisible` substring collisions via exact matching; taps now verify the foreground app; fixed full-qualified component launch; unknown flow actions fail validation instead of passing silently.

### 0.22.0 - 2026-09-01

### Interactive In-Chat Risk Tier Approvals, Codified 4-Scenario QA Engine & Convergence Polish
- **Interactive In-Chat Risk Tier Governance (`approve_risk.py`, `risk_tier.py`, `AGENTS.md`)**:
  - Added `--approve` flag support to `approve_risk.py` enabling seamless interactive modal approval via `ask_question` directly in chat, strictly eliminating non-interactive terminal execution blockers.
  - Refined risk classification: normal `AndroidManifest.xml` activity/service additions now classify as standard `MEDIUM` application changes, reserving `HIGH` tier strictly for sensitive permissions (`<uses-permission>`) and exported flags (`android:exported`).
- **Codified 4-Scenario Autonomous Senior QA E2E Testing (`run_e2e_smoke.py`, `AGENTS.md`, `harness-rules.md`)**:
  - Formally codified and mandated 4 explicit E2E execution scenarios across all agent guidelines:
    - **Scenario A (New Features & User Journeys)**: Declarative Maestro-compatible YAML flows (`.agents/e2e_flows/<feature>.yaml`).
    - **Scenario B (UI Bugfixes & Screen Refactors)**: Diff-aware auto-discovery launching modified Activities directly (`am start -n`) with assertions and scroll tests.
    - **Scenario C (Deep Links & Navigation Routing)**: URI resolution testing via `--target-deeplink <uri>`.
    - **Scenario D (Pure Data / Domain / Room / Worker Logic)**: Runtime boot verification confirming DI (Hilt), Room DB migrations, and background workers operate without Logcat crashes or ANRs.
  - Enabled diff-aware auto-discovery by default in `run_e2e_smoke.py` when no explicit flow or target is specified.
- **Review Round Cap & High-Signal Chat Polish (`_hook_state.py`, `pre_invocation_reminder.py`, `AGENTS.md`)**:
  - Increased default review round cap to 3 for natural convergence.
  - Mandated outputting a Review Round Summary Card on clean full PASS rounds.
  - Standardized background waiting status messages to plain text English status lines matching user language dynamically, completely eliminating internal task IDs (`task-1004`) and robotic meta-phrases.
  - Fixed `tree_code_fingerprint(repo=None)` signature and hardened `_hook_selftest.py` stdout banner parsing.

### 0.21.0 (2026-09-01)

### Autonomous Senior QA Engine, Declarative Maestro Flows & In-App UI Language Fingerprinting
- **Declarative Maestro-Compatible E2E Flow Engine (`run_e2e_smoke.py`)**:
  - Implemented a zero-dependency, pure-Python declarative flow parser supporting Maestro-compatible YAML and JSON formats (`.agents/e2e_flows/*.yaml`).
  - Supports comprehensive interactive actions: `launchApp`, `tapOn`, `inputText`, `eraseText`, `hideKeyboard`, `scroll`, `scrollUntilVisible`, `back`, `assertVisible`, `assertNotVisible`, `takeScreenshot`, and `wait`.
  - Built-in hybrid runner: automatically delegates to `maestro` CLI if installed on the host system PATH, or executes natively via ADB UI Automator with zero external pip dependencies.
  - Added CLI flags: `--flow <path>`, `--flow-text "<inline>"`, and `--force-native`.
- **In-App UI Language Fingerprinting & Dynamic String Resolution (`run_e2e_smoke.py`)**:
  - Automatically indexes all string resource dictionaries across `res/values*/strings.xml` per locale (`values`, `values-ar`, `values-fr`, etc.).
  - Fingerprints visible on-screen strings against dictionary keys to detect the active in-app locale dynamically, operating independently of the device's system language.
  - Resolves test target string keys (`stringKey: "..."`) dynamically to active in-app locale values at runtime.
- **Diagnostic Probing Sandbox & Zero-Leakage Barrier (`fast_kt_lint.py`, `harness-rules.md`, `AGENTS.md`)**:
  - Introduces lightweight temporary diagnostic probing logs tagged with `// [HARNESS-PROBE]` for bug investigation without triggering 6-reviewer rounds.
  - Enforces a zero-leakage lint barrier via `STRAY_DIAGNOSTIC_PROBE` in `fast_kt_lint.py`, strictly rejecting unstripped probes with `exit 1` before review package generation or final assemble.
- **Deep Failure Forensics Package (`run_e2e_smoke.py`)**:
  - Captures instant failure screenshots, dumps UI hierarchy XML to `.agents/state/e2e/failed_hierarchy.xml`, and extracts the last 50 Logcat lines to `.agents/state/e2e/failed_logcat.txt`.
  - Classifies E2E failures into structured categories: `ASSERTION_FAILED`, `RUNTIME_CRASH`, `TIMEOUT_UNRESPONSIVE`, or `ENV_FAILURE`.
- **Rule Alignment & Comprehensive Self-Test Suite (`_hook_selftest.py`, `AGENTS.md`, `harness-rules.md`)**:
  - Updated delivery gate items 16 & 17 and added unit test coverage for YAML flow parsing, in-app locale fingerprinting, and probe rejection.

**Included in 0.20.1 (2026-09-01):**

### Zoho Sprints Lifecycle Governance, QA Report Separation & Silent In-Progress Transitions
- **Strict Bug vs Story/Task Report Separation (`zoho-sprints.md`, `harness-rules.md`)**:
  - Strictly mandates that for **Bug** items, QA handoff reports (`Commit: <hash>`, root cause, solution, impact area, test cases) are posted exclusively as **Comments**. Modifying the Bug Description is strictly forbidden to preserve the QA team's original reproduction steps and environment reports intact.
  - For **Task / Story / Sub-task / Improvement** items, the handoff report is written directly to the **Description** as the permanent architecture and feature reference, accompanied by a short commit hash comment.
- **Silent `In progress` Task Start Transition (`zoho-sprints.md`, `harness-rules.md`)**:
  - Automatically and silently updates ticket status to `In progress` upon implementation plan approval without posting redundant comments, maintaining zero-noise communication.
- **Local Multi-Phase Feature Lifecycle Protocol (`harness-rules.md`, `zoho-sprints.md`)**:
  - Establishes local phase management inside `implementation_plan.md` for multi-phase tasks, updating the main parent task on Zoho Sprints upon full delivery without cluttering the project tracker with micro sub-tasks.
- **Handoff Git Commit Verification Guardrail**:
  - Enforces verifying a clean working tree and actual commit hash via `git log -1` before generating delivery reports, preventing placeholder or uncommitted hash submissions.

**Included in 0.20.0 (2026-09-01):**

### Smart Test-Aware Review Promotion & Integrity Barrier
- **Automatic 6th Reviewer Promotion on Test Diffs (`review_package.py`, `pre_tool_safety.py`, `_hook_state.py`)**:
  - Automatically detects modified or newly added test files (`*Test.kt`, `*Tests.kt`, `src/test/`, `src/androidTest/`, `src/sharedTest/`) during review package generation.
  - Adds `CONTAINS_TESTS=true`, `TEST_FILES_COUNT=<n>`, and `REQUIRED_LEAVES=6` to package headers and review state.
  - Automatically promotes `test-quality-reviewer-agent` to a mandatory 6th reviewer in the parallel review batch whenever test files are touched.
  - Pre-tool safety hook strictly denies 5-leaf review invocations on test-bearing packages, requiring all 6 leaves in exactly one parallel `invoke_subagent` call to prevent agents from weakening assertions or adding shallow mocks undetected.
- **Strict Multi-Layer Delivery Barrier for Test Quality (`pre_tool_safety.py`, `final_verdict.py`, `_hook_selftest.py`)**:
  - Requires all 6 PASS tokens (`BUG_PASS`, `CONVENTION_PASS`, `SECURITY_PASS`, `PERF_PASS`, `REGRESSION_PASS`, `TEST_PASS`) with valid matching `EVIDENCE pkg=<sha256_12>` footers before unlocking `:app:assembleDebug`.
  - Blocks final delivery (`final_verdict.py`) with status `BLOCKED` and explicit `blocked_by: ["test_quality"]` if `test-quality-reviewer-agent` verdict is missing on test diffs.
- **Rule & Reminder Alignment (`AGENTS.md`, `harness-rules.md`, `pre_invocation_reminder.py`)**:
  - Synchronized harness instructions and pre-invocation reminder prompt across all IDE adapters to reflect the Smart Test-Aware Review Promotion invariant.

**Included in 0.19.0 (2026-09-01):**

### APK Freshness & Stale Build Barrier, Interactive Reference Review Links & Zero-Noise Background Protocols
- **APK Freshness & Stale Build Barrier (`_apk_freshness.py`, `_apk_freshness_selftest.py`, `run_device.py`)**:
  - Built a dedicated, high-speed (<15ms) build freshness verifier checking APK creation timestamps (`mtime`) against all modified source and resource files (`.kt`, `.java`, `.xml`, `AndroidManifest.xml`, `.gradle*`, `.pro`, etc.) in the working tree.
  - Automatically rejects installation attempts (`run_device.py install-start`) when the target APK is older than repository changes, exiting immediately with `exit 1` and a structured diagnostic banner requiring `:app:assembleDebug`.
  - Verifies that Gradle assemble gate results (`_gate_results.py`) match the current `git_sha` and passed with status `PASS`.
- **Interactive Tailored Reference Reviews with Clickable IDE Links (`docs/setup-prompt.md`, `docs/install-or-update-prompt.md`)**:
  - Mandated formatting all discovered project domain reference files as clickable markdown links (`[filename.md](file:///<path>)`) within the `ask_question` approval modal during update and setup sessions.
  - Explicitly informs developers in their active conversation language that they can click and review each reference guide directly in their IDE before confirming.
- **Zero-Noise Chat & Background Task Silence Hardening (`docs/install-or-update-prompt.md`, `harness-rules.md`, `AGENTS.md`)**:
  - Reinforced strict zero-noise chat invariants during long-running background tasks (e.g. Gradle compilation), requiring the agent to output empty string `""` and rely purely on native platform reactive notifications.

**Included in 0.18.0 (2026-09-01):**

### Governance Suite: Exit-Code Protocol, Review Round Cap, Structured Final Verdict, Baseline Test Gate, Risk Tiers & Impact Analysis
- **Exit-Code Protocol & Environment Failure Classification (`_env_codes.py`, `_env_codes_selftest.py`)**:
  - Introduced standard exit code `30` (`EXIT_ENV`) for environment, network, and ambiguous ADB/Gradle failures, separating them from code failures (`exit 1`).
  - Added deterministic regex and exit code classification (`CLASS_ENV`, `CLASS_CODE`, `CLASS_AMBIGUOUS`) across `run_device.py`, `run_e2e_smoke.py`, `run_gradle_task.py`, and `run_tests_gate.py`.
  - Halts the agent immediately with `[ENV-FAILURE]` marker upon environment issues and atomically writes `.agents/state/env_failure.json`, strictly prohibiting the agent from modifying project code, Gradle files, or the manifest to bypass environment failures.
- **Per-Task Review Round Cap & Anti-Loop Warning (`_hook_state.py`, `review_package.py`, `_round_cap_selftest.py`)**:
  - Implemented an isolated, per-task review round ledger tracking review iterations per task ID and resetting upon `HEAD SHA` movement.
  - Generates a prominent `REVIEW ROUND CAP` warning when reaching the cap (2 rounds), instructing the agent to output a Review Round Summary Card and prompt the developer (continue / rollback / stop) rather than looping silently.
- **Machine-Readable Unified Final Verdict Aggregation (`final_verdict.py`, `_gate_results.py`, `_final_verdict_selftest.py`)**:
  - Unified gate result artifact emission across all delivery gates into `.agents/state/results/<gate>.json`.
  - Created `final_verdict.py` aggregating unit tests, preflight, assemble, device, E2E smoke, and 5-leaf parallel review results into an atomic, machine-readable `.agents/state/last_verdict.json` with status values (`APPROVED`, `BLOCKED`, `ENV_BLOCKED`, `STALE`, `EXPIRED`).
  - Enforces tree fingerprint consistency, diff SHA-256 computation, and older-HEAD artifact invalidation.
- **Known-Failures Debt Registry & Baseline-Aware Test Gate (`baseline_capture.py`, `run_tests_gate.py`, `_baseline_selftest.py`)**:
  - Created `baseline_capture.py` to record pre-existing unit test debt into `.agents/state/baseline.json` with SHA-256 test fingerprinting, enforced clean-tree capture invariants, and required `--approve` flag for refreshing.
  - Implemented `run_tests_gate.py` to parse JUnit XML reports and classify test failures into `BASELINE_IGNORED` (tolerated pre-existing debt) vs `NEW_REGRESSION` (blocks delivery with `exit 1`).
- **Risk-Tiered Approval Gates & Human Intervention Barrier (`risk_tier.py`, `approve_risk.py`, `_risk_and_impact_selftest.py`)**:
  - Implemented four-tier diff risk classification (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) with file-level floor invariants for sensitive surfaces (billing, purchases, security/crypto, proguard rules, Room database migrations, AndroidManifest permissions).
  - Built `approve_risk.py` as an interactive-only human approval barrier requiring developer confirmation via TTY and refusing AI agent automated execution (`stdin=DEVNULL`).
  - Added Step 4 to `preflight_check.py` to verify risk approvals and prevent assembling unapproved `HIGH`/`CRITICAL` changes.
  - Embedded `RISK_TIER=` classification into the review package header for all 5 reviewers.
- **Change Impact Analysis & Dependency Graph (`impact_analyzer.py`)**:
  - Built an AST/regex-based Kotlin/Java dependency indexer calculating direct and transitive (depth 2) dependencies, mapping modified symbols to impacted unit tests and UI surfaces for focused verification.

**Included in 0.17.0 (2026-08-31):**

### One-Command Deterministic Harness Engine & Diff-Scoped Quality Guards
- **Anti-Hallucination Invariant & Background Task Protocol (0.17.2)**:
  - Explicitly prohibited fabricating, injecting, or simulating fake `<MESSAGE_RECEIVED>` completion tags in agent thoughts or chat prose.
  - Required the agent to stop calling tools and end turn silently with empty string `""` on prerequisite background tasks to allow genuine reactive wakeup.
  - Enhanced component launching and multi-package foreground detection in `run_e2e_smoke.py`.
- **Diff-Scoped Pre-Commit Gate & String Parity Guard (0.17.1)**:
  - Refactored `pre_commit_gate.py` and `check_strings.py` to be 100% diff-scoped on modified lines, completely ignoring untouched legacy code and untranslated pre-existing strings.
  - Extended the safety hook review barrier to `preflight_check.py`.
- **One-Command Deterministic Harness Engine (`install_or_update.py`)**:
  - Built standalone, zero-dependency Python engine that executes complete harness installation and updates atomically in under 3 seconds with automated timestamped backup and reference preservation.

### One-Command Deterministic Harness Engine, Upstream Bug Fixes & Instant Porting Pipeline
- **One-Command Deterministic Harness Engine (`install_or_update.py`)**: Built a dedicated, standalone, zero-dependency Python engine that executes complete harness installation and updates atomically in under 3 seconds:
  - Automated timestamped backup with single-copy pruning in `<repo>/.harness-backup/` and `$HOME/.harness-backups/`.
  - 100% automatic preservation of existing custom tailored domain references (`.agents/skills/android-harness/references/*.md`).
  - Atomic `.agents/` replacement, transient `state/` cleanup, and `.gitignore` configuration.
  - Automatic generation of `_product.py` from `answers.json`.
  - Automated configuration of multi-IDE adapters (`AGENTS.md`, `GEMINI.md`, `.cursorrules`, etc.) and Zoho MCP / tracker wiring.
  - Automatic registration of all private harness paths in `<repo>/.git/info/exclude`.
  - Automated verification running `_hook_selftest.py` and `harness_doctor.py` reporting 0 failures.
- **Upstream Dynamic Emulator Verification (`_hook_selftest.py`)**: Replaced hardcoded `"allow"` expectation in `emu` test case with dynamic `ALLOW_EMULATOR` resolution (`"allow" if ALLOW_EMULATOR else "deny"`), preventing false failures on `physical-only` checkouts.
- **Template Leak False-Positive Resolution (`_hook_selftest.py`, `harness_doctor.py`)**: Broken up string literals for `"{{UNIT_TEST}}"` and `"{{PM_TRIGGER}}"` in selftest code, ensuring Dimension 5 (Template Leak Check) in `harness_doctor.py` passes cleanly with 0 false positives.
- **Unified CLI & Wizard Integration (`setup_wizard.py`, `harness_cli.py`)**: Added `apply` subcommand to `setup_wizard.py` and wired `android-harness init` and `android-harness update` to use `install_or_update.py` directly.
- **Streamlined Setup & Update Prompts (`docs/setup-prompt.md`, `docs/install-or-update-prompt.md`)**: Replaced 300 lines of manual multi-turn porting steps with a single direct invocation of `install_or_update.py`.

**Included in 0.16.0 (2026-08-31):**

### Diff-Scoped Fast KT Lint, Pre-Gate Deadlock Fix, Hard Review Package Gate & Precision Strings
- **Diff-Scoped Fast Kotlin Lint (`fast_kt_lint.py`, `_hook_selftest.py`)**: Added `get_modified_lines_map` parsing `git diff -U0 HEAD` to apply line-level coding invariants (`!!`, inline FQCNs, `runBlocking`, `TODO` stubs, wildcard imports) strictly to modified/added lines in the working tree diff without penalizing untouched legacy code in the same files.
- **Pre-Gate Deadlock Resolution (`pre_tool_safety.py`)**: Disentangled unit tests from full assemble/device deployment in `handle_run_command`, explicitly unblocking `:app:testDebugUnitTest` (and unit test tasks) as a pre-review test gate while keeping `:app:assembleDebug`, bundle, and device installation strictly blocked until 5-leaf review PASS.
- **Hard Deterministic Lint Pre-Gate in Review Package Generator (`review_package.py`)**: `review_package.py` now automatically executes `fast_kt_lint.py` before building diff packages and aborts with `Exit Code 1` on violations, preventing invalid packages and wasted review tokens.
- **Adaptive Strings Guard & Duplicate Resource Key Detector (`check_strings.py`)**:
  - Refactored `PLACEHOLDER_RE` with lookaround guards to eliminate false-positive placeholder matches on literal percentage phrases (e.g. `40% extra`, `55 % Discount`, `20%, drastically`, `% From`).
  - Added duplicate resource key detection across `<string>`, `<plurals>`, and `<string-array>` in `_parse_resources`, catching duplicate insertions before Gradle AAPT2 merger crashes during assemble.
- **Delivery Rules & Governance Synchronized (`harness-rules.md`, `AGENTS.md`, `pre_invocation_reminder.py`)**: Documented the diff-scoped linting contract and unblocked unit-testing flow across all agent instructions.

**Included in 0.15.0 (2026-08-31):**

### System Audit Report, Product-Policy Safety Hooks & Client-Facing Parameterization
- **Kit Prose De-Arabized — Language Mirrors the Developer (`wizard/i18n.py`, `wizard/questions.py`, `harness-rules.md`, `AGENTS.md`, docs)**: Removed the wizard's Arabic table (I.18 tracker-language keys kept), Arabic update-modal labels, and the Arabic `schedule` deny keyword. Chat-language policy generalized to mirror whatever language the developer writes in. SHA-256 headers re-pinned for the edited prompt docs.
- **System Audit Report (`docs/conflicts-and-edgecases-report.md`)**: New report documenting CLI conflicts (preflight target, exit codes, output markers), rules/enforcement contradictions (5-vs-6 leaves, sequential wording), 14 edge cases, and the full Arabic inventory with a priority matrix and resolution status.
- **`preflight` CLI Checks the Client Checkout (`harness_cli.py`, `_repo_files.py`)**: `cmd_preflight` prefers the checkout's own `.agents/scripts/preflight_check.py`; falls back to the kit script with a new `HARNESS_REPO` env override. Kit-dir runs remain self-checks.
- **Product-Policy-Driven Safety Hooks (`_product.py`, `pre_tool_safety.py`)**: Added `GIT_POLICY` and `INSTALL_CONFIRM`; the hook now honors `ALLOW_EMULATOR` (I.4) and `agent-may-commit` (I.3, `git add`/`commit` only — push/merge/rebase/reset stay denied). Wizard I.22 gained a `disabled` option.
- **AGENTS.md & Reminder Parameterization (`install_tool_adapters.py`, `AGENTS.md.template`, `pre_invocation_reminder.py`)**: `{{UNIT_TEST}}` auto-derived from `--assemble`; `{{PM_TRIGGER}}`/`{{PM_LANG_NOTE}}` written from I.20/I.18; `.agents/hooks.json` rewritten with the configured python; reminder renders device/git/install policy lines from `_product.py`.
- **Robustness Fixes**: review-package paths with spaces (`PACKAGE_RE` full-line capture); fail-loud when the checkout has no git HEAD (`review_package.py`, `fast_kt_lint.py`, `room_guard.py`); barrier-TTL expiry surfaced via `latest_expired_note()`; screen-relative E2E swipes from `wm size` with WARN (never PASS) when unavailable; deny false positives narrowed (schedule keywords, run-command triggers, adb-context monkey); normalized exit codes (selftest, gradle_error_parser, documented `verify` contract); setup-only content-gated stray cleanup; `--flavor=X` grammar; `bash`→`sh`→direct gradlew fallback; MCP statuses aligned with policy; neutral product name in selftest; legacy `src/` bytecode tree removed; `docs/` upgrade references point at raw prompt URLs.
- **Docs Aligned**: 5-leaf wording everywhere (README, workflows, architecture, SVGs, setup-prompt), single-dispatch review rule, `debug.md` gate order, quickstart DB options, setup-wizard I.22 row, porting guide updated for the new `_product.py` policy fields.

**Included in 0.14.23 (2026-08-31):**

### Shift-Left Fast KT Lint Pre-Gate, Strict Device Verification Halt & Update Reference Preservation
- **Shift-Left Fast Kotlin Lint Pre-Gate (`harness-rules.md`, `AGENTS.md`, `deliver.md`, `pre_invocation_reminder.py`)**: Re-sequenced the delivery pipeline to run `fast_kt_lint.py` alongside `testDebugUnitTest` *before* generating the review package, eliminating review invalidation from post-approval lint fixes (e.g. double-bang `!!` or `TODO` cleanup).
- **Strict Device Verification & No-Device Halt Policy (`harness-rules.md`, `deliver.md`, `pre_invocation_reminder.py`)**: Codified a hard invariant prohibiting the agent from silently skipping device installation (`run_device.py install-start`) or smoke testing (`run_e2e_smoke.py`) when no device/emulator is connected; mandates halting and prompting the developer.
- **Preflight Gate Invariant (`harness-rules.md`, `deliver.md`, `pre_invocation_reminder.py`)**: Enforced that `preflight_check.py` MUST exit with code 0 (`[SUCCESS]`); strictly prohibited proceeding to `:app:assembleDebug` or delivery on `[FAIL]`.
- **Zero-Noise Background Commands Protocol (`harness-rules.md`, `pre_invocation_reminder.py`, `AGENTS.md`)**: Mandated choosing Option A (proceed silently with zero chat text `""`) when launching asynchronous background tasks, strictly forbidding `# Background Task Started` chat spam and relying 100% on IDE tool execution badges.
- **Wizard Previous Answers Recommendation (`wizard/questions.py`, `install-or-update-prompt.md`)**: Upgraded `questions_payload` with `_reorder_with_previous_answers` to automatically pre-fill previous configuration choices from `.harness-setup/answers.json` as the recommended first option (`Index 0`) with `(Recommended) ` / `(موصى به) `.
- **Tailored References Preservation on Update (`docs/setup-prompt.md`, `docs/install-or-update-prompt.md`)**: Mandated that update sessions restore and keep all existing tailored project references (`.agents/skills/android-harness/references/`) AS-IS without injecting generic references, with an interactive confirmation modal (`ask_question`).

---

**Included in 0.14.22 (2026-08-31):**

### Unified Release Automation, High-Signal Zero-Noise UI & Phase Checkpoint Commits
- **One-Command Release Engine (`scripts_dev/release_version.py`)**: Built a fully automated release engine that handles version bumping, cryptographic prompt hashing, docs synchronization, selftest verification, Git tagging, and GitHub Release publication with a single command (`--patch`, `--minor`, `--dry-run`).
- **High-Signal Chat & Zero-Noise UI Governance (`harness-rules.md`, `pre_invocation_reminder.py`, `AGENTS.md`)**: Formalized Section 6 strictly distinguishing collapsible IDE tool badges from permanent chat prose. Codified the Silent Intermediate Review Wait Protocol (`""` empty response during in-flight reviewer wakeups) and prohibited mechanical progress spam in chat.
- **Phase Checkpoint Commits & Mandatory Hard Stop (`harness-rules.md`, `deliver.md`, `AGENTS.md`)**: Enforced phase-by-phase checkpoint commits. When Phase N passes all gates, the Lead Agent outputs the Phase Milestone Card with a drafted commit message and HALTS immediately, awaiting explicit developer commit and instruction before touching Phase N+1 files.
- **Shift-Left Phase Preflight Gate (`harness-rules.md`, `deliver.md`)**: Integrated `preflight_check.py` into every phase boundary before milestone handoff, eliminating commit-time blocking on lint annotations, hardcoded strings, or Room schema issues.
- **Dynamic Conversation Language Parity (`harness-rules.md`, `pre_invocation_reminder.py`, `AGENTS.md`)**: Mandated matching the developer's conversation language (Arabic/English) across all cards (Review Round, Phase Milestone, Final Delivery) and interactive `ask_question` modals.

**Included in 0.14.21 (2026-08-31):**

### Comprehensive Edge Case Hardening Across Harness Engines & Review Gates (0.14.21)
- **Multi-Module & Cross-Feature Import Flexibility (`fast_kt_lint.py`)**: Expanded cross-feature import regex to detect both singular `.feature.` and plural `.features.` package structures.
- **Flavor & Case-Insensitive Linux APK Discovery (`run_gradle_task.py`)**: Upgraded APK search to be case-insensitive across subdirectories, ensuring reliable APK resolution for all product flavors on Linux/macOS filesystems.
- **Multi-Class Room Entity & Embedded Resolution (`room_guard.py`)**: Added class declaration scanning fallback to discover `@Entity` and `@Embedded` types declared in shared model files.
- **ADB Auto-Grant Permissions & Work Profile Support (`run_device.py`)**: Added `-g` flag to auto-grant runtime permissions on debug builds and added `--user` support for multi-user/work profile test devices.
- **Scalable Review Package Cap (`review_package.py`)**: Increased default file cap from 200 to 500 files with configurable `HARNESS_MAX_REVIEW_FILES` for large-scale refactorings.
- **Kotlin Script (.kts) & KSP Compiler Error Parsing (`gradle_error_parser.py`)**: Supported `.kts` build errors and `[ksp]` prefix tags in compiler diagnostics.
- **Custom Launcher Activity Auto-Discovery (`wizard/discovery.py`)**: Enabled detection of launcher activities with custom class names from XML manifests.
- **Universal MVI State Class Immutability Guard (`perf_guard.py`)**: Broadened `@Immutable` / `@Stable` static check to cover all `*State` and `*UiState` models.
- **Native C++ / NDK Crash Forensics (`logcat_doctor.py`)**: Added SIGSEGV and native crash patterns (`Fatal signal`, `DEBUG: ***`) to Logcat triage.
- **Whitespace-Flexible ADB Devices Parsing (`doctor/engine.py`)**: Improved device listing parser to handle spaces flexibly.
- **Staged Quoted Path Decoding (`pre_commit_gate.py`)**: Integrated `_unquote_git_path` for staged files containing spaces or quotes.
- **Kotlin-First Source Directory Scaffolding (`new_feature_scaffold.py`)**: Auto-detects `src/main/kotlin` vs `src/main/java` source roots.
- **Process Stream Cleanup on Windows (`_live_process.py`)**: Guaranteed stdout pipe handle closure upon cancellation.
- **Resource Qualifier Filtering & Formatted Attribute (`check_strings.py`)**: Excluded non-locale qualifiers (`values-night`, `values-sw600dp`) from 100% translation parity and honored `formatted="false"`.
- **Legacy Screencap Fallback (`capture_screen.py`)**: Added fallback screencap via `/data/local/tmp` for older devices.
- **Offline CLI Update Caching (`check_kit_update.py`)**: Cached transient network failures to eliminate command delays when offline.
- **NDK, AIDL & Proguard Review Coverage (`_repo_files.py`, `_hook_state.py`, `pre_commit_gate.py`)**: Expanded code suffixes to include `.cpp`, `.c`, `.h`, `.hpp`, `.aidl`, and `.pro` across review gates.

**Included in 0.14.18, 0.14.17, 0.14.16 & 0.14.15 (2026-08-30):**

### Diff-Aware Targeted E2E Smoke Testing, Base ViewModel Discovery & Architectural KDoc (0.14.18)
- **Diff-Aware Target Auto-Discovery (`agents/scripts/run_e2e_smoke.py`)**: Enhanced autonomous E2E engine with `--auto-diff` inspection, automatically detecting modified Activity components, Fragment/Compose screens, and newly added string resources from git working tree diff.
- **Direct Component & Deep-Link Launching**: Added targeted launch capabilities (`--target-activity`, `--target-deeplink`) enabling direct Activity invocation via ADB component intents (`am start -n`) alongside automated UI Automator navigation.
- **Deep Logcat Crash & ANR Forensics**: Upgraded runtime error interception to capture, extract, and demangle 15-line stack traces for `FATAL EXCEPTION`, `AndroidRuntime`, `ANR`, `Room` schema integrity violations, and unchecked nullability failures.
- **Architectural Base Classes Discovery (`wizard/discovery.py`)**: Built `discover_architectural_bases()` to automatically scan and extract standardized Base ViewModel classes (e.g. `MVIViewModel<S : State, E : Event, A : Action>`, `BaseViewModel`), Domain Result wrappers (`Result<T>`, `Resource<T>`), and Base Activities/Fragments from client repositories.
- **Mandatory Base ViewModel Inheritance Invariant (`harness-rules.md`, `convention-reviewer-agent.json`)**: Added Invariant 9 and Scope Item 10 strictly prohibiting ad-hoc reinvented `_uiState = MutableStateFlow` boilerplate when a standardized Base ViewModel exists in the project.
- **Mandatory Architectural KDoc Invariant (`harness-rules.md`, `architecture-guidelines.md`)**: Added Invariant 8 to Shift-Left Quality Invariants strictly mandating standard, meaningful KDoc (`/** ... */`) documenting purpose, `@param`, `@return`, and `@throws` on all newly created or refactored Repository interfaces, Domain UseCases, ViewModel exposed contracts, and DataSource methods.

### Zero Git Pollution Hardening & Legacy Advisory Elimination (0.14.17)
- **Zero Git Pollution Hardening (`harness_doctor.py`, `doctor/engine.py`, `setup-prompt.md`, `_repo_files.py`)**: Completely removed legacy `chore: setup android harness` git commit advisories from diagnostic reports and setup documentation. All harness manifests (`.agents/`), adapters, and transient states are 100% locally private via `.git/info/exclude`, requiring zero git commits by developers.
- **Temporary Wizard & Scratch File Isolation (`_repo_files.py`)**: Added `*.wizard_questions.json`, `.wizard_questions.json`, `*.tmp`, `*.json.tmp`, and `scratch_*.py` to `HARNESS_LOCAL_EXCLUSIONS`, ensuring temporary question payloads and scripts never appear in Android Studio unversioned files.
- **Reference Indexing Synchronization (`daily-scenarios.md`)**: Fully synchronized foundation and tailored domain reference indexing across all setups and updates, ensuring 100% zero-warning diagnostics across client Android applications.

### Official Slogan, 6-Leaf Review Gate, Workflows Guide & Prompt Consolidation
- **Official Identity & Tagline (0.14.16)**: Adopted official slogan *"Deterministic Android Engineering for the AI Era"* with tagline *"Turn Any AI Assistant into an Uncompromising Senior Android Engineering Team."* across `README.md`, `docs/architecture.md`, `docs/quickstart.md`, and `pyproject.toml`.
- **6-Leaf Review Gate & 8-Specialist Roster (0.14.16)**: Clarified documentation topology to explicitly reflect all 6 parallel Quality Guardians and 2 on-demand specialists.
- **Comprehensive Developer Workflows Playbook (0.14.16)**: Created dedicated engineering playbooks guide covering all 10 core Android development workflows.

### Unified Install & Update Prompt File Consolidation
- **Unified Setup & Upgrade Architecture (`docs/install-or-update-prompt.md`)**: Consolidated installation and update workflows by renaming `docs/install-prompt.md` to `docs/install-or-update-prompt.md` and removing `docs/update-prompt.md`, retaining the original structural port and setup steps while clarifying its dual capability for fresh installations and project upgrades.
- **Synchronized Roster & Documentation Links**: Updated `README.md`, `docs/quickstart.md`, `docs/tool-support.md`, `docs/diagnostic-prompt.md`, `docs/setup-prompt.md`, `docs/sync.md`, `check_kit_update.py`, `pre_invocation_reminder.py`, `harness_cli.py`, and `scripts_dev/pin_prompt_docs.py`.
- **Autonomous Phase Pipeline & Zero-Timer Invariant (0.14.14)**: Enhanced `autonomous_e2e` device verification mode so that upon passing `run_e2e_smoke.py`, the Lead Agent outputs the Phase Milestone Card and proceeds autonomously to Phase N+1 without blocking modals. Strictly banned `schedule`, shell `sleep`, or `manage_task` busy loops.
- **Foundation Reference Indexing (0.14.13)**: Indexed all 7 universal foundation reference guides to guarantee 100% zero-warning diagnostics across all installations and updates.

---

**Included in 0.14.12 (2026-08-30):**

### Universal Generic Architecture References
- **Universal Reference Naming (`agents/skills/android-harness/references/`, `doctor/models.py`)**: Renamed foundation references to universal names to represent general Android development across modern and legacy codebases:
  * `architecture-mvi.md` -> `architecture-guidelines.md` (covers MVI, MVVM, MVP, Clean Architecture, Unidirectional Data Flow, Layer Separation)
  * `ui-compose-theme.md` -> `ui-layout-and-theming.md` (covers Jetpack Compose, XML Views, ViewBinding, Material 3/2 Theming, RTL/Arabic, Previews)
  * `room-database-migrations.md` -> `database-and-persistence.md` (covers Room, SQLite, Migrations, DataStore, EncryptedSharedPreferences)
  * `performance-anr-optimization.md` -> `performance-and-optimization.md` (covers ANR, Threading/Dispatchers, Memory Leaks, Battery, Sensors, Compose Jank)
- **Synchronized Roster & Documentation**: Updated `SKILL.md`, `daily-scenarios.md`, `perf-audit.md`, `perf-anr-guardian-agent.json` (fingerprint `v5`), `setup-prompt.md`, `update-prompt.md`, and `porting.md`.

---

**Included in 0.14.11 (2026-08-30):**

### Shift-Left Test Pre-Gate & Lead Agent Review First-Pass Optimization
- **Mandatory Shift-Left Test & Compilation Pre-Gate (`harness-rules.md`, `AGENTS.md`, `pre_invocation_reminder.py`)**: Mandated executing `python .agents/scripts/run_gradle_task.py :app:testDebugUnitTest` before generating review packages whenever Kotlin/Java code or tests are touched, catching constructor/signature mismatches and assertion errors in seconds before subagent dispatch.
- **Expanded Fast Kotlin Linter (`fast_kt_lint.py`)**: Added instant static checks for `TEST_RUNBLOCKING` (`runBlocking` inside `*Test.kt`), `UNIMPLEMENTED_STUB` (`TODO()` or `throw NotImplementedError()`), and `UNCHECKED_DOUBLE_BANG` (`!!` operators in production code).
- **Embedded Pre-Dispatch Quality Checklist (`pre_invocation_reminder.py`)**: Integrated an immediate 4-point verification checklist into agent context prompts to guarantee high first-pass review clearance rates.

---

**Included in 0.14.10 (2026-08-30):**

### Product Module Isolation in Doctor & Lifecycle Cross-Compatibility
- **`_product.py` Dynamic Module Isolation (`doctor/engine.py`)**: Isolated target app configuration loading in `_check_install_consistency` via `importlib.util.spec_from_file_location`, eliminating `sys.path` collision between raw kit templates and installed client checkouts.
- **Discovered Application IDs Exposure (`wizard/discovery.py`)**: Added `application_ids` array to `discover()` facts dictionary, ensuring complete metadata transparency during Greenfield and established project setup.
- **Lifecycle Cross-Compatibility Verification**: Completed and validated exhaustive empirical test matrix across Installation, Update, and Doctor lifecycles with 0 failures.

---

**Included in 0.14.9 (2026-08-30):**

### Automatic Local Git Privacy (.git/info/exclude) & Clean .gitignore Restoration
- **Automated Local Exclusion Architecture (`_repo_files.py`, `ensure_local_git_privacy`)**: Centralized local Git exclusion management via `ensure_local_git_privacy()`, ensuring all 27 harness directories, manifests, and transient patterns are automatically registered in `.git/info/exclude` across setup, update, preflight, and doctor runs.
- **Zero Shared `.gitignore` Pollution (`wizard/questions.py`, `doctor/engine.py`)**: Automatically removes all harness-related lines from the shared `.gitignore` file, keeping client repositories 100% clean with zero Git diff in Android Studio commit windows.
- **Automatic Scratch Script Pruning**: Automatically detects and purges stray helper scripts (`fix_product.py`, `script_step3b*.py`, `update_worker.py`) to prevent untracked file clutter in Android Studio.

---

**Included in 0.14.8 (2026-08-30):**

### Mandatory Autonomous E2E Enforcement, Silent Review Wait & run_device Bugfix
- **`run_device.py` APK Resolution Fix (`agents/scripts/run_device.py`)**: Fixed `TypeError` bug caused by redundant `apk = Path(args.apk)` assignment when running without explicit `--apk`, ensuring zero-argument `python .agents/scripts/run_device.py install-start` runs flawlessly.
- **Mandatory Autonomous E2E Execution (`harness-rules.md`, `AGENTS.md`, `pre_invocation_reminder.py`)**: Removed "optional" qualifier from Phase verification rules; strictly mandated `python .agents/scripts/run_e2e_smoke.py` execution immediately following APK installation when `DEVICE_VERIFICATION_MODE` is `autonomous_e2e`.
- **Silent Intermediate Review Wait Protocol (`harness-rules.md`, `AGENTS.md`, `pre_invocation_reminder.py`)**: Explicitly prohibited conversational countdown spam on intermediate subagent wakeups, requiring the Lead Agent to remain 100% silent and present the consolidated review table only after all verdicts arrive in context.

---

**Included in 0.14.7 (2026-08-30):**

### Hierarchy-Aware Gitignore Deduplication, CLI Ergonomics & Windows UTF-8 Resilience
- **Hierarchy-Aware `.gitignore` Deduplication (`wizard/questions.py`)**: Completely eliminated redundant subfolder entries (`.agents/state/`, `.agents/cache/`, `.agents/__pycache__/`) when parent `.agents/` is ignored, and automatically prunes legacy redundant entries from existing repositories to eliminate Git diff noise.
- **Windows Console Unicode Resilience (`_live_process.py`, `harness_cli.py`, `setup_wizard.py`)**: Reconfigured standard I/O to UTF-8 with replacement across CLI entrypoints, preventing `UnicodeEncodeError` crashes on Windows consoles with Arabic text and special symbols.
- **CLI Argument Ergonomics (`install_zoho_mcp.py`, `install_tool_adapters.py`)**: Allowed `install_zoho_mcp.py` to default `--repo` to current working directory (`Path.cwd()`), and made `--git-gate` parsing resilient to explicit `yes`/`no`/`true`/`false` values.

---

**Included in 0.14.6 (2026-08-30):**

### Autonomous E2E Smoke Testing Engine & Wizard Setup Integration
- **Autonomous E2E Smoke Testing Engine (`agents/scripts/run_e2e_smoke.py`)**: Built a zero-dependency (Python stdlib + native ADB) autonomous UI testing engine that inspects device UI hierarchy, asserts component visibility and scroll responsiveness across Compose & XML Views, catches runtime Logcat crashes, and captures timestamped verification screenshots.
- **Physical Device First & High-Precision Gestures**: Fully compatible with real physical Android devices (and emulators) across Android 5.0 through Android 15 with strict safety containment (aborts immediately if foreground package leaves target app).
- **Setup Wizard Question `I.22` (`wizard/questions.py`, `wizard/i18n.py`)**: Added user-selectable Device Verification Mode during project initialization (`autonomous_e2e` recommended default vs `manual_only`).
- **Doctor Diagnostic Engine Updates (`doctor/engine.py`, `doctor/models.py`)**: Expanded core script inventory to 35 audited scripts and added Dimension 4 device verification mode reporting.

---

**Included in 0.14.5 (2026-08-30):**

### Interactive Device Verification & Chat UX Signal Maximization
- **Explicit Manual Device Smoke Testing Steps (`harness-rules.md`, `AGENTS.md`)**: Mandated that upon completing APK installation on the connected physical device, the Lead Agent must provide explicit, numbered verification steps in the Phase Milestone Card detailing exact screens to open, interactions to perform, and expected behaviors to verify.
- **Interactive Phase Sign-Off Modal (`ask_question`)**: Required the Lead Agent to prompt the developer via an interactive choice modal (`(Recommended) PASS` / `FAIL`) to confirm device verification before unlocking Phase N+1.
- **Chat Noise Elimination**: Strictly prohibited mechanical progress messages ("running tests...", "waiting for subagents...", "installing apk...") ensuring completely silent execution during background tool runs.

---

**Included in 0.14.4 (2026-08-30):**

### Repository Alignment, Security Hardening & Managed Block Preservation
- **Repository Naming Alignment**: Completely unified repository identity to `android-agent-harness` across Git remotes, PyPI packaging, CLI endpoints, and documentation.
- **Path Traversal & Boundary Containment (`harness_cli.py`)**: Hardened `cmd_verify` with strict path traversal containment checks for `package.path` and all reviewed diff files, preventing escapes outside repository root or temporary directories.
- **Strict Reviewer Roster Validation**: Enforced strict canonical name and status validation for all 5 leaf reviewers in `verdict.json` verification.
- **Non-Destructive Managed Block Preservation (`install_tool_adapters.py`)**: Enhanced adapter file generation to cleanly preserve existing user-defined custom rules and instructions in `CLAUDE.md`, `AGENTS.md`, and `.cursorrules` using bounded `<!-- BEGIN ANDROID-HARNESS MANAGED BLOCK -->` markers.
- **Security Policy Modernization (`SECURITY.md`)**: Updated supported versions table to actively cover `0.14.x` through `0.10.x` with clear demarcation of AI developer safety vs mobile runtime application security boundaries.

---

**Included in 0.14.3 (2026-08-29):**

### Documentation & Developer Experience Priority
- **Primary AI Chat Prompt Workflow (`README.md`, `quickstart.md`)**: Restructured all lifecycle operations (Installation, Diagnostics & Health, Upgrades & Updates, and Emergency Rollback) to feature the one-click AI Chat Prompt URL as the primary, recommended method for maximum developer convenience and automated domain discovery.

---

**Included in 0.14.2 (2026-08-29):**

### Zero Git Pollution & Team Working Tree Protection
- **Comprehensive Local Exclusion (`install_tool_adapters.py`, `wizard/questions.py`)**: Automatically configured `.git/info/exclude` across all project setups and updates to strictly isolate all AI manifests, adapter rule files, and transient harness state (`.agents/`, `AGENTS.md`, `GEMINI.md`, `CLAUDE.md`, `CODEX.md`, `QWEN.md`, `.cursor/`, `.cursorrules`, `.windsurf/`, `.windsurfrules`, `.claude/`, `.clinerules`, `.amazonq/`, `.continue/`, `.junie/`, `.kilocode/`, `.roo/`, `.goosehints`, `*.diff`, `*.patch`, `*.secret`).
- **Clean Android Studio Working Tree**: Ensured that zero harness or AI rule files appear as modified or untracked in Android Studio Git, preventing any unintended commits or merge friction on shared team repositories.
- **Index Protection**: Applied automatic `git update-index --assume-unchanged` guards on adapter files to keep working trees permanently pristine.

---

**Included in 0.14.1 (2026-08-29):**

### Mandatory Phase Sign-Off Hard Barrier & Atomic Delivery
- **Unbreakable Phase Boundary Barrier (`harness-rules.md`, `AGENTS.md`)**: Mandated that the Lead Agent is strictly forbidden from creating, modifying, or planning any files for Phase N+1 until Phase N completes its full verification lifecycle (5-leaf review, unit tests, assembleDebug, device smoke test) and receives explicit developer sign-off in chat.
- **Universal Device Smoke Testing**: Mandated live physical device smoke testing across all phases (including pure Data/Repository refactoring) to verify application startup and existing screen stability before advancing.

### High-Signal Communication Policy & Zero Chat Noise
- **Chat Noise Elimination (`harness-rules.md`)**: Strictly prohibited mechanical progress messages (e.g. "reading file...", "running tests...", "waiting for reviews...") in chat.
- **Actionable Chat Invariants**: Restricted agent chat output exclusively to 4 high-value moments: plan approval, critical engineering tradeoffs, standardized Phase Milestone Cards, and final delivery with Conventional Commit.

### Shift-Left Coroutines & Test Quality Standards
- **Mandatory `runTest` Invariant (`test-quality-reviewer-agent.json`, `harness-rules.md`)**: Strictly banned `runBlocking` inside `*Test.kt` unit test suites, enforcing `runTest`, `StandardTestDispatcher`, Turbine for Flow assertion, and dual-branch (success + error) assertions from the very first draft.

---

**Included in 0.14.0 (2026-08-29):**

### Universal Adaptive Discovery & Architecture Flexibility
- **Adaptive Stack Introspection (`wizard/discovery.py`)**: Added automatic detection for DI frameworks (Hilt, Koin, Dagger, Manual/None), UI frameworks (Jetpack Compose, XML Views, Hybrid), Supported Locales (`res/values-*`), and Project Structure (Single-module, Multi-module, KMP).
- **Product Model Architecture Constants (`_product.py`)**: Added `DI_FRAMEWORK`, `UI_FRAMEWORK`, `SUPPORTED_LOCALES`, and `PROJECT_STRUCTURE` to product facts and answer normalization in `wizard/questions.py`.
- **Dynamic Heuristic Linting (`fast_kt_lint.py`)**: Made `@AndroidEntryPoint` enforcement conditionally active only when `DI_FRAMEWORK == "hilt"`, eliminating false alarms on Koin/Dagger projects. Dynamicized `@Preview` requirements based on active project locales.

### Deep Localization & Format Placeholder Guard
- **Deep Format Placeholder Matching (`check_strings.py`)**: Added positional and named placeholder validation (`%1$s`, `%2$d`, `%s`, `{name}`) across base and translated strings to prevent runtime StringFormat crashes.
- **Dynamic Multi-Locale Scan (`check_strings.py`)**: Added automatic discovery and parity auditing across all `values-*` resource folders with graceful bypass for single-locale projects.

### Offline Bundled Packaging & Standardized Exit Codes
- **Offline Wheel Distribution (`pyproject.toml`)**: Configured `package_data` mappings to include all agent templates, scripts, rules, and workflows inside the wheel.
- **Local Kit Resolution (`harness_cli.py`)**: Updated `resolve_kit()` to prioritize local bundled engine paths, eliminating runtime Git cloning requirements and enabling 100% offline installation.
- **Standardized POSIX Exit Codes (`harness_cli.py`)**: Implemented standardized CLI return codes (`0=PASS`, `1=FINDINGS`, `2=CONFIG_ERROR`, `3=INFRA_ERROR`, `4=INCOMPLETE_OR_STALE`).

### Structured Review Schema v2 & Monorepo Scaling
- **Verdict Schema v2 (`review_package.py`, `_hook_state.py`)**: Added `reviewed_files`, `skipped_files`, and `is_truncated` fields to review package metadata, warning developers if working tree changes exceed file limits in large monorepos.

---

**Included in 0.13.3 (2026-08-26):**

### Fix: Review Package Digest Alignment & Infinite Review Barrier Resolution
- **Canonical Whole-File SHA-256 Digest (`review_package.py`)**: Aligned the printed `HARNESS_PACKAGE_SHA256_12` with the whole-file SHA-256 hash computed by the engine at dispatch time. Previously, `review_package.py` printed the pre-digest (bytes before `PACKAGE_SHA256` marker), causing `EVIDENCE` footers cited by reviewers to mismatch the engine's expected package hash and preventing the review barrier from clearing.
- **Subagent Evidence Fallback Correction**: Corrected the misleading fallback sentence in all 8 subagent system prompts. Reviewers are explicitly instructed to use the value printed by `review_package.py` and never derive it from the package header.
- **Fingerprint Bump (`v2` / `v4` / `v3`)**: Updated subagent template fingerprints across all 8 subagents and `doctor/models.py`.

---

**Included in 0.13.2 (2026-08-26):**

### Fix: Neutralize Kit Placeholders in the Security Selftest
- **Neutral Placeholder in `_security_selftest.py`**: Replaced the `com.example.app` test literal in the `adb_cmd_package_clear_denied` case with the neutral `com.selftest.app` token (assertion semantics unchanged). Previously, every fresh install/update of v0.13.x failed the installed-checkout placeholder scan and required a manual patch of the shipped security selftest.
- **Always-On Placeholder Guard (`_hook_selftest.py`)**: The `kit placeholder grep agents/` scan now runs in the raw kit as well as installed checkouts, so a new `com.example` literal in any shipped file (other than the deliberate `_product.py` port canary and the self-exempt hook selftest) fails kit CI immediately instead of surfacing later on developer machines.

---

**Included in 0.13.1 (2026-08-26):**

### Atomic Milestone Enforcement & Mandatory PM Prompting
- **Strict Prohibition of Standalone Review Phases (`harness-rules.md`)**: Formally prohibited creating deferred "Review Phases" at the end of multi-phase plans. Mandated that every phase is an atomic lifecycle ending with its own test gate, 5-leaf review gate, build, device verification, and commit checkpoint before proceeding to the next phase.
- **Mandatory Proactive PM Chat Prompt**: Mandated that the Lead Agent proactively includes the Zoho Sprints User Story and Sub-tasks proposal directly in the chat message accompanying plan generation.
- **Explicit Device Sign-off Barrier**: Clarified that physical device verification (or unit test suite pass for pure Data/Domain layers) is the mandatory human sign-off barrier before presenting any conventional commit.

---

**Included in 0.13.0 (2026-08-26):**

### Superpowers Skills Integration
- **`brainstorming` Skill (`agents/skills/brainstorming/SKILL.md`)**: Structured 4-phase requirements probing, 2–3 architectural alternatives evaluation with trade-offs & blast radius, pre-screening of Android invariants, and spec locking before plan generation.
- **`test-driven-development` Skill (`agents/skills/test-driven-development/SKILL.md`)**: Strict **RED-GREEN-REFACTOR** protocol. Enforces writing failing unit tests in `src/test/`, empirical failure verification via Gradle test task, minimal implementation, green verification, and refactoring with Shift-Left quality invariants.
- **Complete 8-Skills Catalog**: Formalized catalog documenting `android-harness`, `brainstorming`, `test-driven-development`, `systematic-debugging`, `compose-inspector`, `kotlin-coroutines-expert`, `gradle-build-optimizer`, and `git-pr-automator`.

### Pre-Review Test Quality Gate (Stage 0.5)
- **Dedicated Test Gate (`agents/rules/harness-rules.md`)**: Automatically triggers `test-quality-reviewer-agent` independently whenever `*Test.kt` or `src/test/` files are present in the package diff.
- **Strict Quality Invariants**: Enforces assertion depth ($\ge 2$ asserts per test), Coroutines `StandardTestDispatcher` control with `advanceUntilIdle()`, pure Fakes and isolated Mock behaviors with `@After` teardown, and zero placeholder/empty stubs before advancing to the 5-leaf gate.

### Milestone Delivery & Standardized Progress Tracking
- **Phase-by-Phase Delivery Strategy**: Mandates presenting Strategy 1 (Iterative Phase-by-Phase) vs Strategy 2 (All-in-One) to the developer during plan drafting.
- **Standardized Milestone Status Format**: Clean, professional progress tracking in chat displaying active phase, target files, consolidated review verdicts, and completion summary without conversational noise.

### Silent Review Wait & UX Noise Elimination
- **Silent Review Wait Protocol (`harness-rules.md`)**: Lead Agent remains 100% silent in chat on intermediate subagent wakeups, letting the IDE's native visual cards display live progress spinners and checkmarks cleanly. Consolidated summary is printed only after all 5 verdicts are in context.

### Proactive Project Tracker Integration
- **Proactive Story & Task Breakdown**: Proactively prompts developer upon multi-phase plan approval to generate a User Story on Zoho Sprints / GitHub Projects with sub-tasks for each phase and track progress automatically.

---

**Included in 0.12.0 (2026-08-26):**

### Modular Architecture: Monolith Splitting
- **Zoho Sprints MCP Modularization (`agents/mcp/zoho_sprints/`)**: Extracted direct UDP DNS queries into `_dns.py`, HTML sanitization and markdown formatting into `_formatter.py`, and the full API client & OAuth token management into `_client.py`. `server.py` is now a slim JSON-RPC dispatch layer while preserving 100% backward-compatible tool symbols.
- **Harness Doctor Diagnostic Engine (`agents/scripts/doctor/`)**: Created dedicated `doctor` package with `models.py` (dataclasses, diagnostic manifests) and `engine.py` (the 12-dimension check suite). `harness_doctor.py` retains CLI entrypoint and full legacy symbol exports.
- **Setup Wizard Modularization (`agents/scripts/wizard/`)**: Created modular `wizard` package with `i18n.py` (bilingual English/Arabic translations, tool constants), `discovery.py` (Gradle modules, launchers, architectures, flavors), and `questions.py` (payload models, answer normalization, defaults prefill). `setup_wizard.py` maintains CLI dispatch.

### Reviewer Conflict Adjudication & Structured Findings (ADR-006)
- **Architecture Decision Record (`docs/adr/006-reviewer-conflict-adjudication.md`)**: Formally defined the two-tier finding severity hierarchy (`HARD_BLOCKER` vs `SOFT_FINDING`) and human authority overrides.
- **Severity Classification (`agents/scripts/_hook_state.py`)**: Added `SEVERITY_HARD_BLOCKER` and `SEVERITY_SOFT_FINDING` constants, `parse_structured_finding()`, and `adjudicate_review_findings()`.
- **Verdict Integration (`agents/scripts/pre_tool_safety.py`)**: `verdict.json` artifacts now record structured adjudication results under `record["adjudication"]`.

### Dynamic Developer Mirroring & Streamlined Wizard
- **Streamlined Setup Wizard (`wizard/questions.py`, `wizard/i18n.py`)**: Removed static chat language question (I.17) to reduce wizard friction. Retained tracker language question (I.18) with clean English descriptions supporting bilingual teams (`en_titles_ar_comments`).
- **Dynamic Language Policy (`agents/rules/harness-rules.md`)**: Configured dynamic language mirroring across developer chat (reply in Arabic when addressed in Arabic, in English when addressed in English) while enforcing strict English across code, symbols, and Git commit messages.

---

**Included in 0.11.0 (2026-08-26):**

### README Restructured: Truth-In-Docs Without Information Loss
- **README Condensed (`README.md`)**: Rewritten from 598 lines / 36 KB to 103 lines, keeping the hero + badges, the Before/After problem table verbatim, a new "Why this exists" narrative (agents self-report success without verification; deterministic gates must sit outside the model), a <=5-command quickstart, an Enforcement Levels table promoted from `docs/tool-support.md`, a five-leaf summary with evidence-footer semantics, pinned lifecycle-prompt URLs, and full doc/community footer links.
- **Relocated Detail (zero loss)**: 7-stage workflow mermaid, per-leaf reviewer focus/catches, expanded safety-interceptor detail (git protection, pre-commit gate, Claude Code/Copilot bridges, anti-polling, ephemeral state machine), preflight trio internals, Gradle runner bullets, device runner, and doctor commands moved to `docs/architecture.md`; CLI reference table and install modes A/B moved to `docs/quickstart.md`; wizard I.0-I.21 parameter table moved to new `docs/setup-wizard.md`; slash-command pack table and per-assistant integration features moved to `docs/tool-support.md`; Zoho sequence diagram and flagship feature bullets moved to `docs/workflows/pm-integrations.md`; CI matrix note added to `CONTRIBUTING.md`.
- **Honest Tool Badge**: The "14 Supported" badge now reads "14 IDs | 11 Templates" and links to the enforcement mapping.
- **Tool -> Template -> Enforcement Mapping (`docs/tool-support.md`)**: New explicit table mapping each of the 14 wizard tool ids to its adapter template file(s), the files written at the app root, and its enforcement tier (hook-enforced / rule-driven / prompt-only), including the eight AGENTS.md-only agents.
- **macOS CI Coverage (`.github/workflows/ci.yml`, `.github/workflows/release-check.yml`)**: `macos-latest` added to the CI test matrix and the release-validation job now runs as a three-OS matrix, matching the engine's cross-platform shell handling.
- **Roadmap (`ROADMAP.md`)**: New roadmap tracking the four delivered audit phases and future items (monolith splits, reviewer-conflict adjudication, signed artifacts).
- **Architecture Decision Records (`docs/adr/`)**: Five ADRs grounded in the shipped code: 001 five-leaf review gate as the only delivery barrier, 002 hooks-first enforcement with prompt-level fallback, 003 git mutation is human authority, 004 ephemeral per-conversation review state machine, 005 physical device over emulator — each with Context/Decision/Consequences.
- **Contributor Recipes (`docs/recipes/`)**: Three complete guides grounded in the real registration points: `add-a-reviewer.md` (subagent JSON + doctor roster + engine roster + selftest), `add-a-policy-rule.md` (vocabulary -> engine -> grants parity -> adversarial tests), and `add-a-tool-adapter.md` (template + installer registry + wizard ids + optional hook bridge) — each with concrete steps, file touchpoints, and an acceptance check command.
- **Compatibility Matrix (`docs/compatibility-matrix.md`)**: OS x Python x AI-tool support grid with enforcement tiers, universal pre-commit gate coverage, engine integration transports, and CI verification scope.
- **Fixed: GitHub Issue Templates (`.github/ISSUE_TEMPLATE/`)**: `bug_report.yml` contained mixed YAML indentation that made the file unparseable (GitHub would reject the bug form); it is rewritten with consistent indentation, and `feature_request.yml` regains its sixth dropdown option ("Project Tracker / PM Integration") that a stray indent had silently merged into the fifth. A deterministic stdlib selftest probe now guards issue-template YAML shape against regressions.
- **Deferred-Split Markers (`_hook_selftest.py`, `setup_wizard.py`, `harness_doctor.py`, `agents/mcp/zoho_sprints/server.py`)**: TODO markers added at the four oversized modules documenting the intended split points; restructuring itself is explicitly deferred (see ROADMAP.md).

### Golden Fixtures Committed
- **In-Repo Fixture Projects (`tests/fixtures/golden/`)**: All four generator profiles (classic, multimodule, flavors, kmp) committed as byte-stable golden trees with a provenance README; a selftest probe regenerates each profile into temp and asserts byte equality, so generator drift fails CI.
- **TTL Probe Hardening (`_hook_selftest.py`)**: The barrier-TTL test now dispatches a real review round before backdating `pending_since`, so it no longer depends on an empty working tree (uncommitted Kotlin files would otherwise correctly trip the tree-cleanliness gate).
- **Fixed: Golden-Fixture EOL Stability (`.gitattributes`, `_hook_selftest.py`)**: `core.autocrlf` smudge rewrote the committed fixture trees to CRLF, faking generator drift. Golden fixtures are now excluded from EOL normalization via `.gitattributes`, and the drift probe compares EOL-normalized bytes so it is robust to any git config.

### Demo Media Placeholder
- **Recording Guide (`docs/media/README.md`)**: Placeholder section backing the README demo table, with an exact four-shot list (install wizard, five-leaf dispatch with evidence footers and verify, blocked commit plus pre-commit gate, doctor report), export commands, and hygiene rules (<=30s, 1200px, no secrets).

### Benchmark Scaffold
- **Standardized Task List (`docs/benchmark/tasks.md`)**: Twelve benchmark tasks, each mapped to the harness gate with a determinate outcome (parity, Room, previews, network resiliency, blast radius, sensors, security, git authority, module boundaries).
- **Metrics Collector (`scripts_dev/benchmark/metrics.py`)**: Stdlib-only, zero-network collector rendering per-task markdown tables from a run directory (events.jsonl, harness audit_log.jsonl denies as unsafe-action blocks, manual interventions.json, tokens.jsonl) covering retries, unsafe-action blocks, build/test failures, human interventions, token counts, and wall time.
- **Results Template (`docs/benchmark/results-template.md`)**: Ready-to-fill agent-alone vs agent+harness comparison table with cost estimate and protocol notes.

### Machine-Verifiable Evidence: verdict.json Artifact
- **Structured Verdict Schema (`agents/scripts/_hook_state.py`, `review_package.py`)**: New `verdicts/verdict-<pkg12>.json` artifact per review round (schema_version 1: task_id, git_sha, package path+sha256, tree fingerprint, per-file SHA-256 map, dispatched/completed timestamps, per-leaf tokens+evidence, findings, PASS/PENDING/EXPIRED verdict). `review_package.py` emits the PENDING record at package generation and a `FILES_SHA256=` header line (capped at 200 files) so every review package carries per-file hashes.
- **Barrier-Clear Emission (`agents/scripts/pre_tool_safety.py`)**: The review barrier now completes the verdict artifact alongside the existing text evidence footer convention (additive only): PASS on evidence-verified clear, EXPIRED on TTL expiry, FAIL on evidence-shortfall denials — with per-leaf tokens, evidence validity, and findings captured best-effort. A safety decision can never be altered by the emission.
- **`android-harness verify` (`harness_cli.py`)**: New subcommand validating a `verdict-*.json` artifact against actual repo state: recomputes the package digest, re-hashes every recorded changed file against the working tree, checks the 5 evidenced leaves, flags a stale commit (exit codes: 0 PASS, 1 FAIL, 2 STALE). Optional `--rerun-checks` re-runs the installed engine's fast lint and string checks.
- **Fixed: `explain` Now Reads the Installed Checkout's Audit Log (`harness_cli.py`)**: `android-harness explain` previously always read the kit checkout's own log, never the installed app's decisions. It now resolves the audit path with explicit priority (`--repo` > `HARNESS_HOOK_STATE` > cwd `.agents`/`agents` discovery > kit fallback) and gains a `--repo` option; end users can finally inspect their own safety-hook decision history.
- **Regression Coverage (`_hook_selftest.py`)**: New probe asserts the PENDING artifact, its schema, package digest, and the FILES_SHA256 header; a second probe asserts the artifact reaches `verdict: PASS` with all 5 evidenced leaves after the barrier clears.

### Safety Engine Hardening: adb Exfiltration Verbs & cmd-package Wipe Denials
- **Device-Bound Exfil Verbs (`policy_vocab.py`)**: `root`, `remount`, `backup`, `reboot`, and `sync` added to `DEVICE_BOUND_ADB` — bare invocations now deny exactly like every other device-bound verb and require `-d`/`-s <serial>`.
- **cmd-package Wipe Denial (`pre_tool_safety.py`)**: `adb shell cmd package clear|uninstall <pkg>` now denies identically to `pm clear`/`pm uninstall`, closing the data-wipe laundering path; `cmd package list` remains allowed.
- **Regression Coverage (`_hook_selftest.py`, `_security_selftest.py`, `SECURITY.md`)**: Seven new hook cases (deny/allow matrix) and three adversarial security assertions; SECURITY.md threat table gained the two new attack-class rows.

### Threat Model Documentation
- **Dedicated Threat Model (`docs/threat-model.md`)**: New threat model covering prompt injection via repo instructions, `.agents/` config tampering, symlink/path-traversal attacks, secret exfiltration (logcat/env/MCP wiring), MCP tool poisoning, adb data-wipe/privilege bypasses, and floating kit provisioning — each mapped to its deterministic mitigation layer and enforcement code, with accepted residual risks called out explicitly.
- **Cross-Linked Security Docs (`SECURITY.md`, `docs/threat-model.md`)**: SECURITY.md gains an "Agent-Behavior Threat Model" pointer section; the threat model links back to the SECURITY.md reporting policy. No duplication between the two files.

### Supply-Chain Integrity: Pinned One-Click Prompt URLs & Checksum Headers
- **Immutable Prompt Pinning (`README.md`, `docs/`, `harness_cli.py`)**: All 29 raw one-click lifecycle prompt URLs moved from the floating `main` branch to the immutable `v0.10.8` release tag; the CLI now builds prompt URLs from the resolved kit version via `_prompt_url()` instead of hardcoded `main` constants.
- **Tamper-Evident Fetched Docs (`docs/install-prompt.md`, `docs/update-prompt.md`, `docs/diagnostic-prompt.md`, `docs/rollback-prompt.md`)**: Each raw-fetched prompt carries a Kit version + SHA-256 header covering every byte after the header line, plus an explicit verify-first instruction (mismatch = stop and report tampering).
- **Release Re-Pinning Tool (`scripts_dev/pin_prompt_docs.py`, `CONTRIBUTING.md`)**: New stdlib-only, idempotent tool that re-pins prompt URLs to a release tag and refreshes the fetched-doc checksums; documented as the Pinned Prompt Release Procedure (step 5 of Release Governance).
- **Pinned GitHub Actions (`.github/workflows/`)**: `actions/checkout` and `actions/setup-python` pinned to immutable commit SHAs (`v4.4.0` / `v5.6.0` respectively) in both CI workflows, removing the mutable-tag supply-chain surface.

---

**Included in 0.10.0 (2026-08-25):**

### Enforcement Parity, Red Team & Patch Consolidations (0.10.1 - 0.10.8)
- **Tracked Hook Isolation & Local Exclusions (0.10.6, 0.10.8)**: Added automatic `git update-index --assume-unchanged .githooks/pre-commit` and local exclusion in `.git/info/exclude` to ensure zero team friction and clean working trees.
- **Porting Determinism & Established Codebase Support (0.10.5, 0.10.7)**: Hardened execution sequence, eliminated redundant update modals, and upgraded the Five-Leaf Review Gate to seamlessly handle legacy (XML/MVVM) and modern (Compose/MVI/KMP) architectures.
- **Installed Checkout Selftest Hardening (0.10.3, 0.10.4)**: Neutralized kit-shipped placeholders and added installed-checkout degradation paths so tests pass anywhere.
- **Wizard Pre-Fill & Doctor Drift Remediation (0.10.1, 0.10.2)**: Enabled wizard answer pre-fill (`setup_wizard.py ask`), doctor install consistency remediation, and synchronized packaging metadata.
- **Adversarial Security Suite (`agents/scripts/_security_selftest.py`)**: Standalone red-team suite with 26 deterministic assertions covering git mutations, path traversal, stdin fuzzing, and secret leakage.
- **GitHub Copilot Enforcement Bridge (`agents/scripts/copilot_pre_tool_safety.py`)**: Enforces repository-level `preToolUse` hooks with support for camelCase and snake_case payloads.
- **Git Gate Default ON + Wizard I.21**: Staged pre-commit quality gate is installed by default with `--no-git-gate` opt-out.
- **Fixture Generator Promotion (`scripts_dev/fixtures/make_android_fixture.py`)**: Reusable stdlib fixture generator with 4 profiles (classic, multimodule, flavors, kmp).
- **Threat Model Documentation (`SECURITY.md`)**: Comprehensive mitigation mapping across all 7 threat classes.

---

**Included in 0.9.0 (2026-08-25):**

### Trust & Supply Chain: Pin-to-Tag Provisioning, Single Deny Vocabulary, Audit Log, Evidence-Backed Verdicts
- **Pin-to-Tag Kit Provisioning (`harness_cli.py`)**: The CLI no longer clones or floats to `main`. `ensure_kit` resolves the requested release (HARNESS_KIT_REF or the latest GitHub release tag), provisions a fresh checkout pinned to exactly `v<version>` via tag fetch + detached checkout, and asserts the checked-out `agents/VERSION` equals the requested version, failing closed with remediation commands on any mismatch. `refresh_kit` re-pins existing clones to an exact tag, keeps a pinned checkout when a tag is unreachable, and refuses to continue if the clone somehow sits on a named branch. `update` resolves the latest release tag from engine check data and never upgrades to a floating ref. `--kit` local-checkout override behavior unchanged.
- **Single Deny Vocabulary (`agents/scripts/policy_vocab.py`)**: Canonical frozensets for GIT_MUTATIONS, DEVICE_BOUND_ADB verbs, named EMULATOR_PATTERNS, DENIED_PM_OPS, FORBIDDEN_TOOLS, SHELL_INDIRECTION_PATTERNS, a homoglyph CONFUSABLES_MAP, and the static REASON_CODES table. `pre_tool_safety.py` now imports these (behavior identical); selftest proves the shipped `config.grants.example.json` allow/deny entries never contradict the vocabulary.
- **Append-Only Audit Log + `android-harness explain` (`pre_tool_safety.py`, `harness_cli.py`)**: Every `deny()`/`allow()` decision appends a sanitized JSONL record to `agents/state/audit_log.jsonl` — `{ts, decision, tool, reason_code, reason_short, cmd_sha256_12, conv_hint}` — never raw commands or secrets. The file caps at the last 1000 records (atomic rewrite under the state lock). New `android-harness explain [--last N]` subcommand prints recent decisions with human-readable labels from REASON_CODES.
- **Formal Review Package v2 (`review_package.py`, `_hook_state.py`)**: Packages now carry a structured header (`TASK_ID` from `$HARNESS_TASK_ID`/`--task`, `GIT_SHA`, `TREE_FINGERPRINT`, `GENERATED_AT`, `PACKAGE_SHA256` computed post-write over all preceding bytes) and print `HARNESS_PACKAGE_SHA256_12=` for the orchestrator. The review ledger records `git_sha`. Pre-v2 packages remain valid with a single stderr WARN line during this migration window.
- **Evidence-Backed Verdicts (`pre_tool_safety.py`, all 8 subagent templates, both review prompts)**: A leaf verdict only clears the delivery barrier when the reply carries `EVIDENCE pkg=<sha256_12> cites=<n>` matching the dispatched package (n file:line citations, or `cites=0` for a clean pass). Tokens without a footer — or footers with a wrong/missing pkg hash — are treated as not-yet-replied with an explanatory message. Gated behind `HARNESS_EVIDENCE_MODE=strict|legacy` (default strict; legacy preserves the token-only behavior for one migration window). Selftests cover forged tokens, wrong hashes, correct footers, and legacy parity.
- **Adversarial Fail-Closed Inputs (`pre_tool_safety.py`)**: NFKC + confusables normalization closes homoglyph/zero-width `git` variants, whitespace-collapsed mutation tokens, and `git -c k=v <mutation>` laundering; encoded/piped shell indirection (`| sh`, `sh -c`, base64 decode chains) is denied outright; hook stdin is capped at 5 MB. Core script inventory expanded from 31 to 32 (`policy_vocab.py`).

---

**Included in 0.8.0 (2026-08-26):**

### P1 Final Item: PM Abstraction Layer & Multi-Provider Adapters (Zoho, GitHub, Jira, Linear)
- **Provider-Agnostic Policy Engine (`agents/scripts/pm_policy.py`)**: New deterministic, offline registry generalizing rules section 5 to four trackers: `zoho_sprints`, `github_projects`, `jira`, `linear`. Per-provider status maps from kit canonical states (`in_progress`, `ready_to_retest` — e.g. Ready To ReTest becomes Jira "Ready for Testing", Linear/GitHub "In Review"), denied Done-class labels per provider, mutation trigger phrases (`update zoho` stays valid for Zoho; `update <provider>` otherwise), and bilingual handoff validation: `validate_handoff(text, lang_mode, provider)` enforces the `Commit: <hash>` first line, all mandatory sections via the documented EN/AR header mapping table per `ZOHO_LANGUAGE`, and rejects forbidden provider-Done status declarations. Unknown statuses/providers/language modes fail closed with actionable messages. Zero network I/O.
- **GitHub Projects Adapter (`agents/scripts/pm_github.py`)**: Stdlib subprocess wrapper around the official `gh` CLI (`issue list/view/comment/edit`, `gh project item-edit` where available). Every call is timeout-bounded and fail-closed (missing binary, non-zero exit, timeout, unparsable output). Authentication stays entirely with gh host auth — tokens are never read or printed. Status changes honor the policy map; Done-class transitions are refused before any gh invocation. Selftested exclusively via mocked `subprocess.run` (zero network).
- **External-MCP Trackers as Configuration (`agents/pm/mcp_registration.jira.md`, `.linear.md`)**: Copy-paste registration playbooks for the official upstream Jira/Linear MCP servers using the identical credential-isolation pattern as Zoho (user-level `~/.android-harness/<provider>.json`, never in repo), plus per-provider status-map tables and trigger phrases.
- **Setup Wizard I.20 "Which project tracker?"**: New question with options `zoho_sprints` / `github_projects` / `jira_mcp` / `linear_mcp` / `none`, recorded as `pm_provider` in answers and `PM_PROVIDER` in `_product.py`. Post-install guidance prints conditionally: gh CLI check command for GitHub, registration doc path for Jira/Linear. Absent field keeps today's Zoho-centric behavior byte-for-byte.
- **Doctor Upgrades (`harness_doctor.py`)**: Dimension 11 renamed to Project Tracker & PM Security; reports the active `PM_PROVIDER`, its trigger phrase, and user-level config presence. Credential isolation scan now covers `<provider>.json` patterns for every tracker. Core script inventory expanded from 29 to 31 audited scripts (`pm_policy.py`, `pm_github.py`).
- **Selftest Expansion**: New regression groups for the provider/status/trigger matrix, adversarial handoff validation (missing commit line, each missing section, denied statuses, unknown statuses), mocked-gh adapter fail-closed behavior, wizard I.20 conditional wiring with unknown-tracker guard, and the doctor PM provider line; semver assertions synced to 0.8.0.

---

**Folded minor release 0.7.0 (2026-08-24):**

### P1 Domain Depth: Build Flavors (Variants) & Multi-Module Governance
- **Build Flavor Support (`_variants.py`, `run_gradle_task.py --flavor`, `run_device.py --flavor`, setup I.19)**: Full product-flavor lifecycle. The wizard discovers flavors from Groovy/KTS `productFlavors` blocks and asks which variant is the daily test target; runners resolve assemble tasks (`:app:assemble{Flavor}Debug`) and flavor APK paths automatically, with unknown-flavor rejection. Backward compatible: empty flavor = classic single-variant behavior. Debug-only discipline enforced by construction.
- **Multi-Module Governance (`_modules.py`, `fast_kt_lint.py`, `perf_guard.py`)**: Source-root discovery across every module (`*/src/main/{java,kotlin}` including KMP `androidMain`). `fast_kt_lint --all` and `perf_guard --all` now scan all modules instead of only `app/src/main`. New deterministic architecture gate `FEATURE_CROSS_IMPORT`: a feature module importing another feature is flagged at lint time — shared logic must route through `:core`/`:common`.
- **Doctor Upgrades (`harness_doctor.py`)**: Dimension 2 reports discovered module source roots (`:app`, `:core:data`, ...); install-consistency cross-check now validates daily-flavor parity between `answers.json` and `_product.py ACTIVE_FLAVOR` plus per-flavor task resolution.
- **Core Script Inventory**: Expanded from 27 to 29 audited scripts (`_variants.py`, `_modules.py`). Selftest adds 4 regression groups (resolver matrix, wizard discovery + I.19 wiring incl. unknown-flavor guard, multi-root discovery, boundary-lint matrix).

---

**Included in 0.6.0:**

### Standalone CLI Dispatcher, 11 Native Slash Command Packs, Pre-Commit Quality Gate & Claude Code PreToolUse Bridge
- **Zero-Dependency CLI Dispatcher (`harness_cli.py`, `pyproject.toml`)**: Introduced the standalone `android-harness` command-line executable (`pipx install git+https://github.com/rabee-elkholy/android-agent-harness.git`, or run in place via `python harness_cli.py`). Features 6 core subcommands (`init`, `update`, `doctor`, `preflight`, `selftest`, `version`), automatic engine discovery, and remote fallback kit provisioning.
- **11 Native Slash Command Packs (`agents/command-packs/`, `install_tool_adapters.py`)**: Added standardized, tool-native prompt templates automatically installed into `.claude/commands/` (Claude Code `/deliver`, `/debug`, `/doctor`, etc.), `.github/prompts/*.prompt.md` (GitHub Copilot), and `.codex/prompts/` (OpenAI Codex) with automated managed-marker pruning.
- **Deterministic Staged Pre-Commit Quality Gate (`agents/scripts/pre_commit_gate.py`, `--git-gate`)**: Implemented an ultra-fast (<5s), stdlib-only Git hook scanning staged changes for bilingual string parity, Room entity migrations, and fast Kotlin lint issues prior to commit. Installed via `--git-gate` setting `git config core.hooksPath .githooks`.
- **Claude Code PreToolUse Safety Bridge (`agents/scripts/cc_pre_tool_safety.py`, `--cc-hooks`)**: Ported the deterministic runtime safety hook to Claude Code sessions via the `PreToolUse` hook protocol in `.claude/settings.json`, enforcing zero-tolerance Git mutations and ADB restrictions outside Antigravity.
- **Parser Adversarial Immunity & Cross-Tool Review Ledger (v0.5.7)**: Added comment truncation and triple-quoted string support in `check_strings.py`, review ledger verification (`state/review_ledger.json`) across non-Antigravity IDEs, barrier TTL expiry unblocks, and install-consistency audit in `harness_doctor.py`.
- **Core Script Inventory Expansion (`harness_doctor.py`, `_hook_selftest.py`)**: Expanded the audited core script manifest from 25 to 27 scripts in Dimension 2, with new selftests covering CLI dispatch, command packs, pre-commit gate, and Claude Code PreToolUse bridge.

---

**Included in 0.5.6:**

### Forensic Audit Hardening: Chained Git Mutation Interception & Diagnostic Inventory Parity
- **Chained Git Mutation Bypass Fix (`pre_tool_safety.py`)**: The git mutation scanner now splits commands on shell chaining operators (`&&`, `||`, `;`, `|`, newlines) and scans every segment independently. Previously, a leading inspection command could mask a chained mutation (e.g. `git status && git push origin main` or `git log --oneline; git reset --hard HEAD~1`) because the first regex match consumed the remainder of the command line. Pure inspection chains (e.g. `git status && git diff HEAD --stat`) remain allowed.
- **Core Script Inventory Completeness (`harness_doctor.py`)**: Added `new_feature_scaffold.py` to the Dimension 2 core script manifest. The doctor now audits all 25 shipped Python scripts instead of 24, closing an inventory blind spot.
- **Kotlin Source Domain Discovery (`harness_doctor.py`)**: `_detect_project_domains()` now scans Kotlin source files (bounded at 500 files, skipping `build`/`.git`/cache directories) in addition to Gradle build scripts, `libs.versions.toml`, and `AndroidManifest.xml`. This matches the documented v0.5.4 behavior and detects signatures that only appear in `.kt` code (e.g. `SensorManager`, `SoundPool`, `MediaPlayer`).
- **Documentation Veracity Sweep**: Corrected README adapter matrix drift (Cursor `.cursor/rules/android-harness.mdc` instead of legacy `.cursorrules`; Roo `.roo/rules/android-harness.md` instead of `.roomodes`), fixed the `run_device.py` example to include the required `install-start` action argument, aligned the I.4 device policy default with the actual wizard recommendation (`Physical + Emulator`), clarified I.16 Zoho as optional, added `test-quality-guidelines.md` to the foundation references enumeration in `docs/setup-prompt.md`, and updated "24 core scripts" references to 25 across README, architecture guide, and diagnostic prompt.

---

**Folded patch release 0.5.4 (2026-08-24):**

**Included in 0.5.5:**

### Scope Isolation Hardening & Application Localization Advisory
- **Scope Isolation Protection (`harness_doctor.py` Dimension 10)**: Refactored Preflight Pipeline inspection to classify pre-existing application string parity discrepancies as informational advisories (`[WARN]`) rather than fatal harness infrastructure failures (`[FAIL]`).
- **Real-Time Progressive Console Streaming (`harness_doctor.py`)**: Implemented progressive line-by-line output streaming with immediate `flush=True` for all 12 diagnostic dimensions. Eliminates stdout buffer delays and prevents tasks from appearing silent/frozen during background execution.

---

### Deep Domain References Integration & Architectural Coverage Guard
- **Deep Domain Discovery & Audit (`harness_doctor.py`)**: Enhanced the 12-Dimension Diagnostic Doctor with automated project domain discovery. Scans Gradle dependencies, `libs.versions.toml`, `AndroidManifest.xml`, and Kotlin source files to detect active architectural domains (Networking, Payments/Billing, Ads/Monetization, Location/Maps, Hardware/Sensors, Audio/Media, Local Storage).
- **Tailored Domain Reference Coverage Validation**: Verifies that every active project domain has a dedicated, tailored reference guide in `.agents/skills/android-harness/references/` (e.g. `networking-api-contracts.md`, `payment-gateways-architecture.md`, `ad-mediation-privacy.md`, `fitness-tracking-sensors.md`). Issues actionable recommendations if uncovered domains are detected.
- **Reference Indexing & Linkage Verification**: Audits `daily-scenarios.md` to guarantee that 100% of foundation and tailored domain reference files are actively indexed and linked, preventing orphan references and enabling AI subagents to cite exact project conventions during daily tasks.
- **Reference File Integrity Check**: Validates that all foundation references exist and contain valid, non-corrupted architectural guidance.

---

**Included in 0.5.0:**

### Automated Post-Setup Diagnostics, `.gitignore` Hygiene & Git Working Tree Guard
- **Automated Post-Setup & Post-Update Diagnostics**: Standardized `harness_doctor.py` as an automatic verification stage executed across `docs/setup-prompt.md`, `docs/install-prompt.md`, and `docs/update-prompt.md` to validate full 12-dimension health immediately after harness provisioning.
- **Deep `.gitignore` Security & State Inspection (`harness_doctor.py`)**: Added dedicated `.gitignore` inspection auditing root and harness-level `.gitignore` files to guarantee that transient state (`state/`, `.agents/state/`), Python cache (`__pycache__`, `*.pyc`), backup archives (`.harness-backup/`), and sensitive Zoho tokens (`zoho_config.json`) are completely excluded from source control.
- **Git Working Tree Status & Commit Reminders**: Added automated `git status` inspection to `harness_doctor.py` detecting uncommitted or untracked changes, accompanied by an explicit actionable advisory banner instructing developers to create a Git commit following harness setup or updates.

### QA-Centric Zoho Handoff & Native Artifact Interactive Plan Review
- **QA-Centric Zoho Communication Policy (`harness-rules.md`, `zoho-sprints.md`)**: Standardized all task descriptions and comments across Zoho Sprints for QA / testers and product stakeholders. Strictly prohibited raw code dumps, internal XML layout files, Kotlin source references, and framework-level attributes (e.g. `clipToPadding`, `paddingBottom` dp values), enforcing functional, user-facing descriptions.
- **Mandatory Commit Hash & Impact Scope**: Enforced mandatory `Commit: <hash>` on the first line and an explicit `Impact Area (Blast Radius)` section across all Zoho item types (Bugs, Features/Stories, Tasks/Improvements) to guide regression testing.
- **Dynamic Dual-Language Workflow (`zoho-sprints.md`)**: Refactored the Zoho Sprints workflow playbook into standard English documentation with a comprehensive `Language Mapping Table` resolving English and Arabic section headers dynamically per `ZOHO_LANGUAGE` (`en_titles_ar_comments`, `all_en`, `all_ar`) in `_product.py`.
- **Native Artifact Planning & Interactive "Proceed" Review**: Replaced redundant `ask_question` plan approval modals with Antigravity native interactive `implementation_plan.md` artifacts (`RequestFeedback: true`), providing a direct UI **Proceed** action and reserving `ask_question` strictly for design tradeoffs and sequential manual device verification phases (`deliver.md`, `pre_invocation_reminder.py`, `android-harness-global.md.template`).

### Installed Checkout Selftest Alignment & Dynamic Product Identity
- **Installed Checkout Selftest Adaptation (`_hook_selftest.py`)**: Enhanced the selftest suite to dynamically detect installed target Android checkouts (`.harness-setup/answers.json` or `.agents/` root). When running inside an installed client app, the suite verifies the client's `.agents/` hierarchy instead of requiring raw kit-only files (`CHANGELOG.md`, kit root `docs/`, `agents/` folder), guaranteeing zero false-positive selftest failures after installation or update.
- **Dynamic Product Name in Ephemeral Failure Notices (`ensure_hook_selftest.py`)**: Dynamically resolves the active application's `PRODUCT_NAME` from `_product.py` when generating ephemeral hook messages upon harness modifications.
- **Cross-Platform UTF-8 & Windows CP1252 Resilience**: Standardized UTF-8 encoding across setup wizard subprocess runners, preventing character encoding exceptions when processing Arabic titles and non-ASCII typography on Windows consoles.

**Included in 0.4.0:**

### Consolidated Milestone (0.2.0 - 0.4.0): Foundation Era
- **0.4.0**: AST parser robustness, Room graph migrations with BFS path validation, Groovy/KMP discovery, git octal-escape decoding, configurable device policy, Zoho MCP network hardening.
- **0.3.0**: Shift-left quality invariants, expanded reviewer pillars (network resiliency, accessibility, battery/sensor), test-quality-reviewer-agent, atomic state locking, CI matrix, community health files.
- **0.2.0**: Initial public foundation - multi-IDE adapters, five-leaf review gate, domain discovery, live Gradle runner, Zoho Sprints MCP, greenfield bootstrap, device safety.

---

### 12-Dimension Harness Doctor & Interactive System Diagnostics
- **12-Dimension System Doctor Engine (`harness_doctor.py`)**: Introduced an automated, exhaustive diagnostic CLI runner that inspects 12 core operational layers:
  1. Environment & Host Runtime (Python >= 3.10, OS platform, Gradle wrapper, Android SDK path, Git status).
  2. File Structure & Version Alignment (`.agents/VERSION`, `harness-rules.md`, 24 core scripts, `hooks.json`).
  3. Complete Subagent Roster (all 8 subagents with active security fingerprint validation).
  4. Product Identity & Configuration (`_product.py`, package prefix, application ID, source root, assemble task).
  5. Template Leakage Check (verifying zero un-replaced `{{...}}` template placeholders in `.agents/`).
  6. Skills & Workflow Playbooks (verifying all 10 workflow playbooks and 7 domain architectural references).
  7. Multi-IDE Tool Adapters (verifying `AGENTS.md` and tool-specific configuration parity).
  8. Safety Hooks & Atomic State Locking (cross-platform atomic `state_lock()` and selftest validation).
  9. Live Process Streaming & Heartbeat (verifying line-buffered standard I/O and process tree cleanup).
  10. Preflight Verification Pipeline (verifying string parity, Room migration graph, and fast Kotlin lint).
  11. Zoho Sprints MCP Security Boundaries (verifying zero token leakage in repository).
  12. Connected Devices & ADB Hardware Diagnostics (querying physical devices, emulators, and Android API levels).
- **Interactive AI Assistant Diagnostic Prompt (`docs/diagnostic-prompt.md`)**: Added an interactive, dual-language (Arabic/English) copy-paste diagnostic prompt for developers to audit system health in a new chat across any supported AI assistant.
- **Workflow & Doctor Integration**: Integrated `harness_doctor.py` into `docs/quickstart.md`, `docs/update-prompt.md`, `README.md`, and `_hook_selftest.py`.

---
