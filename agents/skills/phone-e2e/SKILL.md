---
name: phone-e2e
description: Drives live interactive Android phone E2E verification over ADB (`e2e start/observe/tap/type/swipe/finish`) and optional Maestro YAML regression flows on an installed build. Don't use before `device install-start` succeeds or to bypass developer sign-off.
version: 1.6.0
kernel-major: 1
---

# Live Phone E2E & Maestro Verification (`/phone-e2e`)

Run immediately on the already-installed build when the developer selects **Run phone E2E** or requests live phone testing — **never revise the plan or re-run preflight, unit tests, reviewers, or assemble for it**.

## 1. Live ADB E2E Session (`harness.py e2e`)
1. Start session and bind installed build: `python .agents/harness.py e2e start --task-id <id>` (surface the Antigravity Device Hub pill once when returned).
2. Add code-derived scenarios (`happy path`, `back navigation`, `empty/invalid input`, `re-entry`, `process restart`): `python .agents/harness.py e2e add --title "..."`.
3. Execute each scenario: `e2e observe [--screenshot]`, act (`e2e tap --text|--resource-id|--desc|--x --y`, `e2e type --value "..."`, `e2e key --name BACK|ENTER`, `e2e swipe --direction up|down|left|right`, `e2e wait --until-text "..."`, `e2e restart`), re-observe, and record `e2e result --scenario <id> --verdict PASS|FAIL --evidence "..."`.
4. Pause on OTP/login/2FA/biometric/real-payment boundaries via `e2e need-developer --reason "..."` + `ask_question` (never enter real payment credentials automatically; clear app data only after explicit developer confirmation), then `e2e resume`.
5. Finish with `python .agents/harness.py e2e finish --task-id <id>` and present plain bullet outcomes inside `ask_question` (zero `|` pipe tables inside `ask_question`) for developer `device signoff`.

## 2. Maestro Flows & LeakCanary
- Probe `.maestro/*.yaml` via `python .agents/harness.py maestro capabilities --json`, run via `maestro run --flow <path.yaml> --task-id <id>`, or export a passing session via `maestro export-e2e --task-id <id>`.
