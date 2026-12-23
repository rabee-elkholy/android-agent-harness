---
name: phone-qa-audit
description: On-request Senior QA & UI/UX Reviewer for connected Android devices — full-app or feature exploratory testing, branching edge-case matrices, screen goal-fulfillment & 7-axis UI/UX design critique, dumpsys gfxinfo frame smoothness, locale/dark/font-scale/A11Y audits, and persistent impact-aware QA ledger (harness.py qa pack/plan/import/record/ux-record/report). Never auto-run in the default delivery pipeline.
version: 2.2.5
kernel-major: 2
---

# Real-Phone QA & Regression Audit (`/phone-qa-audit`)

Run strictly on demand when the developer asks for real-phone QA, RTL/dark-mode/font-scale testing, full-app/feature exploratory testing, UI/UX design critique, or a pre-release device audit. Never auto-run inside the default delivery pipeline, and never rebuild unnecessarily if the target APK is already installed.

## Automatic Mode Selection (No Explicit CLI Instructions Needed)
- **Quick Delta Mode (Sections 1–6):** Use for a quick smoke/RTL/dark check on a small change or single screen.
- **Deep Senior QA + UX Reviewer Mode (Section 7 — Automatic):** Automatically activate whenever the developer asks to test like a real QA tester, audit a full feature or app, cover all edge cases, critique UI/UX comfort/design, or check whether screens fulfill their goal. Execute the full 5-phase `qa pack` -> `qa plan` -> `qa import` -> `e2e`/`e2e perf`/`qa record` -> 7-axis UX `research` judge (`qa ux-record`) -> `qa report` workflow automatically without waiting for the developer to name individual commands.

## 1. Orchestrator-Native Token-Saving Protocol (Default)
- **XML-first navigation (0 vision tokens):** Run `e2e observe --compact` **without `--screenshot`** during navigation, typing, scrolling, and wait steps (~80% fewer tokens, UTF-8 safe on Windows PowerShell, keeping only interactive/text/desc elements plus `a11y_warnings`; add `--json` for compact single-line JSON). Rely on `elements`, `ui_hash`/`ui_changed`/`ui_freeze_hint`, and zero-token `a11y_warnings` (`SMALL_TOUCH_TARGET`, `MISSING_A11Y_LABEL`, `BOUNDS_ANOMALY`, `TEXT_OVERLAP`, `UNTRANSLATED_TEXT`, `EMPTY_UI_TREE`).
- **Checkpoint screenshots only:** Pass `--screenshot --label <screen>` only at final visual checkpoints of each screen/profile (e.g. `e2e observe --session qa-audit --compact --screenshot --label home`). **Do not** open raw full-resolution screenshots via `read_file` in the main Orchestrator context.
- **Zero-token montage compression:** After collecting checkpoints across profiles, run:
  `python .agents/harness.py e2e montage --session qa-audit` (or pass `--files <f1> <f2> ...`, `--exclude <substr>`, and `--cols 4 --tile-width 425` for deterministic `1×4` strips excluding accidental splash/transition frames).
  This merges up to 4 profiles per `--label` into a single labeled, downscaled contact-sheet PNG (`montages/montage-<label>.png`) with zero LLM tokens.
- **Isolated Visual Judge (Orchestrator mode):** Delegate visual inspection of `montage-*.png` to a read-only `research` subagent (let the main model select the subagent model and effort level prioritizing visual accuracy). Multiple montages can be inspected in parallel by separate `research` subagents (Zero-Polling invariant — do not poll), while all ADB device commands (`e2e ...`) remain strictly sequential against the single physical phone. The subagent returns concise text defect bullets only, keeping the main Orchestrator context free of image tokens.
- **Single-model fallback:** When running without subagent delegation, inspect only the generated `montage-*.png` via `read_file` (or raw screenshots only on failing/suspicious screens).

## 2. Pre-Check & Session Setup
1. Verify physical device connectivity:
   `python .agents/harness.py device status`
   Only run `device install-start --build` if the target app is not installed or the developer explicitly asked for a fresh build.
2. Start a QA session:
   `python .agents/harness.py e2e start --session qa-audit --restart`
3. Register concise test scenarios (`e2e add --title "..."`) covering the requested scope or feature delta:
   - Core happy path & multi-entry back-stack (`e2e key --name BACK`)
   - Empty/invalid input replacement (`e2e type --clear --value "..."`) & soft-keyboard dismissal (`e2e key --name ESCAPE`)
   - Background/foreground re-entry (`e2e key --name HOME` -> resume; verify `app_backgrounded`) & process death (`e2e restart`)
   - Offline/error states (pause via `e2e need-developer` if toggling airplane mode/network is required — never toggle global Wi-Fi automatically)
   - RTL mirroring (`ar`), dark mode (`dark`), and 200% font scale (`2.0`)

## 3. Configurable Real-Phone QA Matrix
Run the full 4-profile matrix by default (or the developer-selected subset). `e2e profile set` snapshots original phone settings immediately before mutating, handles OEM `SecurityException` gracefully without aborting, supports `--settle-ms 2000 --wait-stable` so Activity recreation finishes cleanly before checkpoint screenshots, and `e2e finish` restores them automatically (if disconnected during `finish`, `e2e profile restore` works even after `finish`):
1. **Baseline (`en / light / 1.0`)**:
   `python .agents/harness.py e2e profile set --session qa-audit --locale en --theme light --font-scale 1.0`
   Verify core happy path, navigation, back-stack, and state retention across `e2e restart`.
2. **Arabic RTL (`ar / light / 1.0`)**:
   `python .agents/harness.py e2e profile set --session qa-audit --locale ar --theme light --font-scale 1.0`
   Check RTL mirroring, directional icons, clipped/overlapping labels, and `UNTRANSLATED_TEXT` warnings.
   *(If device API < 33, `e2e profile set` returns `UNSUPPORTED_API_LEVEL` safely; note it and test in-app language settings or skip OS per-app locale without mutating system zygote. For Arabic text entry without `ADBKeyboard`, use Maestro `inputText` or `e2e need-developer`.)*
3. **Dark Mode + RTL (`ar / dark / 1.0`)**:
   `python .agents/harness.py e2e profile set --session qa-audit --locale ar --theme dark --font-scale 1.0`
   Check surface contrast, readable text/icons, translucent/glass overlays, and status/navigation bar legibility.
4. **Accessibility Font Scale (`en / light / 2.0`)**:
   `python .agents/harness.py e2e profile set --session qa-audit --locale en --theme light --font-scale 2.0`
   Check `TEXT_OVERLAP` warnings, truncated buttons, overlapping cards, and `< 48dp` touch targets.

## 4. Human-Only Boundaries & Defect Logging
- **Never bypass security or wipe app data**: On OTP, OAuth, biometrics, or real payment screens, pause cleanly via `python .agents/harness.py e2e need-developer --session qa-audit --scenario <S#> --ask "..."`, wait for the developer, then run `e2e resume`. Never run `pm clear`, `uninstall`, or `clearState` without explicit developer approval.
- Record each scenario verdict:
  `python .agents/harness.py e2e step --session qa-audit --scenario <S#> --status PASS|FAIL|BLOCKED|SKIPPED --observed "..." --screenshot <path>`
- Log every confirmed defect immediately:
  `python .agents/harness.py e2e issue --session qa-audit --severity BLOCKER|MAJOR|MINOR --category CRASH|RTL|LAYOUT|A11Y|FLOW|LOGIC|PERF --title "..." --repro "..." --expected "..." --actual "..." --screenshot <path> --scenario <S#>`

## 5. Finish, Restore & Regression Export
1. Complete the session:
   `python .agents/harness.py e2e finish --session qa-audit`
   This automatically restores the phone's original locale/theme/font-scale/high-contrast, runs a session-window Logcat crash/ANR scan + LeakCanary check, and generates `.agents/state/e2e/qa-audit/report.md` and `issues.json`.
2. Present the structured QA summary, link `report.md`, list logged issues grouped by `BLOCKER` -> `MAJOR` -> `MINOR`, and offer to export passing flows into a repeatable Maestro regression suite (0 tokens on future runs) via:
   `python .agents/harness.py maestro export-e2e --session qa-audit`

## 6. Batch Triage & Delta Re-Testing
1. Complete the full planned QA matrix first and write `report.md` + `issues.json` without interrupting the batch to fix individual bugs one by one.
2. Present the consolidated defect list (`BLOCKER` -> `MAJOR` -> `MINOR`) to the developer for confirmation before filing tickets in the project's configured issue tracker.
3. After developer sign-off, fix `BLOCKER`/`MAJOR` defects as a focused batch, then re-verify only the failed scenarios before closing their tickets.
4. On follow-up QA passes, inspect `git diff` across the primary repo and any configured companion workspaces to avoid re-running manual E2E scenarios for untouched code; run exported `.maestro/*.yaml` flows for fast regressions and record the verified scope + commit hash in `.agents/project-context/HANDOFF.md` (and `current-status.md` on milestone completion).

---

## 7. Deep Senior QA + UX Reviewer Mode (Full-App / Feature `/goal` Audit)

Use this mode when the developer asks for a **deep, human-like full-app or feature QA + UI/UX audit**, branching edge-case coverage, screen goal-fulfillment critique, or persistent impact-tracked QA across multiple chats:

### Phase 1 — Understand the Product & Screen Goals Before Touching the Phone (`qa pack`)
1. Discover features, screens, ViewModels, and visual design studio references:
   `python .agents/harness.py qa pack --list-features --json`
2. Pack each target feature into a self-contained dossier (pass `--with-repomix` if `repomix` is installed and raw XML compression is desired):
   `python .agents/harness.py qa pack --feature <name> --json`
3. Read the generated `.agents/state/qa/packs/<name>.md` via `read_file` to understand:
   - What **user goal** each screen is designed to accomplish (`screen_goal`),
   - All `UiState` / `UiIntent` / `UiEffect` contracts, dialogs, sheets, and EN/AR copy,
   - Companion backend endpoints, the repository's embedded `DESIGN.md` SSOT (if present), and matching visual design mocks (e.g., `curafit-design-studio/`).

### Phase 2 — Persistent Impact-Aware QA Planning (`qa plan` — 0 LLM Tokens)
1. Query the persistent ledger (`.agents/project-context/qa-ledger.json`):
   `python .agents/harness.py qa plan --feature <name> --include-ux --json`
2. **Never re-run `skip_verified` cases** — those already passed and zero covered files or 1-hop graph dependencies changed!
3. For every `uncovered_screen`, design a comprehensive **branching Test Matrix** covering:
   - `GOAL` (does a first-time user achieve the screen's core purpose smoothly?),
   - `HAPPY`, `EDGE` (empty/max/Arabic-Indic numerals/rapid double-tap), `INTERRUPTION` (`BACK` mid-load, `HOME` resume, `e2e restart` process death),
   - `ERROR` (offline/retry/402/409/422), `CROSS_TAB` (mutation in Screen A reflected in Screen B), `ROLE` (free/trial/pro/persona), `RTL`, `DARK`, `A11Y`, `PERF`, and `UX`.
4. Bulk-register the designed cases in one command:
   `python .agents/harness.py qa import --file <cases.json> --json`

### Phase 3 — Sequential Live Phone Execution, `e2e perf` & Immediate Persistence
1. Execute each `must_run` case sequentially over ADB (`e2e observe/tap/type/swipe/key/restart`).
2. On scrollable or animation-heavy screens, measure frame smoothness quantitatively:
   - `python .agents/harness.py e2e perf reset`
   - Scroll/interact naturally on the screen
   - `python .agents/harness.py e2e perf capture --session qa-audit --label <screen> --record-ledger`
3. **Persist every verdict immediately** via `qa record` (snapshots exact file + 1-hop dependency SHA-256 hashes so progress survives compactions or multi-chat splits):
   `python .agents/harness.py qa record --id <QA-ID> --status PASS|FAIL|BLOCKED|SKIPPED --observed "..." --session qa-audit`
4. Log confirmed defects with `e2e issue` (categories include `UX` and `GOAL` alongside `CRASH|RTL|LAYOUT|A11Y|FLOW|LOGIC|PERF`).

### Phase 4 — Independent Dual Judge (Goal-Fulfillment + 7-Axis UI/UX Critique)
1. Generate `e2e montage --session qa-audit` and dispatch a read-only `research` subagent per screen/montage with the screen's `screen_goal`, the embedded `DESIGN.md` SSOT (if present), visual design studio mocks, and the **Mobile Craft & Anti-Slop Checklist** below.
2. Score each screen (`1..10`) across **7 UX Ergonomics Axes**:
   - `hierarchy` (Visual calm, scannability, cognitive load)
   - `thumb_and_friction` (One-hand thumb reach, primary CTA clarity, unnecessary taps)
   - `spacing_alignment` (Padding rhythm, card balance, visual grouping)
   - `contrast_glass` (Light/Dark legibility over glass/surfaces)
   - `rtl_arabic` (Natural Arabic copy, RTL mirroring, numeral/unit clarity)
   - `feedback_recovery` (Loading/empty/error clarity and safe recovery)
   - `consistency` (Alignment with design system & sibling screens)
3. Apply the **Mobile Craft & Anti-Slop Checklist (Judge Standard)**:
   - **`DESIGN.md` Fidelity**: Verify adherence to declared color roles, typography scale, spacing rhythm, and every banned anti-pattern/brand-voice lock in `DESIGN.md`.
   - **Focal Anchor & CTA Restraint**: Expect one unmistakable primary CTA per screen/sheet and a clear visual anchor — flag flat "same-weight card walls" or competing CTAs.
   - **Anti-Slop Visual Restraint**: Flag pure `#000000` black, neon outer glows, oversaturated accents, generic AI filler copy/clichés, or decorative clutter that obscures clinical/product clarity.
   - **Motion Timing & Smoothness**: Routine UI transitions must stay `150–250ms` (never `> 300ms`), exits faster than enters, no `scale(0)` entrances (start `>= 0.92` + fade), interruptible springs, Reduced Motion honored, and `e2e perf` within `janky_pct <= 5%` & `p95_ms <= 16.6ms`.
   - **Thumb Ergonomics & `360dp`/RTL Safety**: Primary CTAs reachable one-handed, `>= 48dp` targets (`>= 52dp` senior), zero truncation/overlap at `360dp`, natural Arabic phrasing + LTR-isolated numerals/timers, and dimension-matched skeletons / composed empty / inline error recovery states.
4. Explicitly answer `goal_fulfilled` (`YES | PARTIAL | NO`) and persist the critique:
   `python .agents/harness.py qa ux-record --screen <Screen> --feature <name> --goal "..." --goal-fulfilled YES|PARTIAL|NO --score <1..10> --axes-json '{...}' --strengths "..." --pain-points "..." --recommendations "..." --files <screen.kt> --montage <path>`

### Phase 5 — Executive Dual Report & Regression Export
1. Generate the consolidated dual-part Markdown report:
   `python .agents/harness.py qa report --feature <name> [--out <path>] --json`
2. Finish the E2E session (`e2e finish --session qa-audit`) to auto-restore phone settings and scan Logcat/LeakCanary, then offer `maestro export-e2e --session qa-audit`. If the Phase 4 UX Judge flags missing or visually weak icons, illustrations, medallions, or empty states, include a PO-approval visual upgrade proposal (via `company-visual-craft`) in the report rather than generating assets unprompted.
