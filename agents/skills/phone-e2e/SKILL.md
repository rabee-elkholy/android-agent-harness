---
name: phone-e2e
description: Drives live interactive Android phone E2E verification over ADB (`e2e start/profile/observe/tap/type/swipe/montage/issue/finish`) and optional Maestro YAML regression flows on an installed build. Don't use before `device install-start` succeeds or in place of unit tests.
version: 2.0.0
kernel-major: 2
---

# Live Phone E2E & Maestro Verification (`/phone-e2e`)

Run when requested OR when a project's `[PINNED PO LOCK]` / spec mandates live phone UI/UX parity verification (in Company OS Gear 2, delegate to `qa-tester`; in single-model Neon mode, run directly on the already-installed build after `device install-start` without forcing unnecessary rebuilds).

## 1. Live ADB E2E Session (`harness.py e2e`)
1. Start session and bind installed build: `python .agents/harness.py e2e start` (pass `--session <id>` when needed).
2. Optionally switch device QA profile (snapshot/auto-restore on finish, non-rooted safe):
   `python .agents/harness.py e2e profile set --locale ar|en|default --theme light|dark|auto --font-scale 1.0|1.5|2.0 --high-contrast on|off`
   (Per-app `--locale` requires Android 13+ / API 33+; API < 33 reports `UNSUPPORTED_API_LEVEL` without mutating system locale. Restore anytime with `e2e profile restore`.)
3. Add code-derived scenarios (`happy path`, `back navigation`, `empty/invalid input`, `re-entry`, `process restart`): `python .agents/harness.py e2e add --title "..."`.
4. Execute each scenario **XML-first** (no `--screenshot` during navigation):
   - Observe UI + `ui_hash`/`ui_changed` + zero-token `a11y_warnings` (`SMALL_TOUCH_TARGET`, `MISSING_A11Y_LABEL`, `BOUNDS_ANOMALY`, `TEXT_OVERLAP`, `UNTRANSLATED_TEXT`, `EMPTY_UI_TREE`): `python .agents/harness.py e2e observe`
   - Capture screenshots only at visual checkpoints with `--label <screen>`: `python .agents/harness.py e2e observe --screenshot --label home`
   - Act: `e2e tap --text|--resource-id|--desc|--x --y`, `e2e type --value "..."`, `e2e key --name BACK|ENTER`, `e2e swipe --direction up|down|left|right`, `e2e wait --until-text "..."`, `e2e restart`
   - Unicode / Arabic input: `e2e type` accepts ASCII `[A-Za-z0-9 @._+-]` natively and automatically uses `ADBKeyboard` (`ADB_INPUT_B64`) for Arabic/Unicode if installed; otherwise use a Maestro `inputText` flow or pause via `e2e need-developer`.
   - Record result: `python .agents/harness.py e2e step --scenario <S#> --status PASS|FAIL|BLOCKED|SKIPPED --observed "..."` (`e2e result --verdict ... --evidence "..."` is also accepted as a backwards-compatible alias).
5. Combine checkpoint screenshots into compact contact sheets (`e2e montage --session <id>`) and **delegate visual inspection (`read_file` on montage + `MediaResolution: "high"` on any full-res checkpoint PNG needing fine text/RTL/contrast zoom) to a short-lived `research` or `qa-tester` subagent** returning concise text findings — never call `read_file` on raw phone PNGs (`~2 MB` each) directly inside a long-lived main session (prevents Base64 re-upload bloat on every subsequent turn; keep all ADB calls strictly sequential).
6. Log any defects found: `python .agents/harness.py e2e issue --severity BLOCKER|MAJOR|MINOR --category CRASH|RTL|LAYOUT|A11Y|FLOW|LOGIC|PERF --title "..." --repro "..." --expected "..." --actual "..." --screenshot <path> --scenario <S#>`.
7. Pause on OTP/login/2FA/biometric/real-payment boundaries via `e2e need-developer --scenario <S#> --ask "..."` and ask the developer cleanly to perform the human-only action (never bypass security gates or clear app data without explicit developer confirmation).
8. Finish with `python .agents/harness.py e2e finish` (auto-restores phone profile unless `--keep-profile`, runs session-window Logcat crash/ANR + LeakCanary checks, and writes `report.md` + `issues.json`).

## 2. Maestro Flows & Windows Setup
- Probe `.maestro/*.yaml` via `python .agents/harness.py maestro capabilities --json` (or `maestro install-help` for Windows PowerShell / JDK 17+ setup).
- Run a flow via `python .agents/harness.py maestro run --flow <path.yaml>` or export passing scenarios via `python .agents/harness.py maestro export-e2e --session <id>`.

## 3. Batch Triage & Delta Re-Testing
- Finish the planned QA batch first and produce `report.md` + `issues.json` without stopping mid-run to fix individual bugs.
- Present the consolidated defect list (`BLOCKER` -> `MAJOR` -> `MINOR`) to the developer for review before filing confirmed defects to the project's configured issue tracker.
- After developer sign-off, fix `BLOCKER`/`MAJOR` defects in a focused batch, then re-test only the failed scenarios before closing their tickets.
- On follow-up QA passes, check `git diff` across the primary repo and any configured companion workspaces to skip manual E2E scenarios whose logic is untouched; use exported `.maestro/*.yaml` flows for fast regressions and record verified scope + commit hash in repo memory.
