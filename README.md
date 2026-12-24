<div align="center">

<img src="https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/main/docs/assets/logo.png" alt="Android Agent Harness Logo" width="132" height="132" />

<h1>Android Agent Harness v2</h1>

<p><b>Lean, guard-only Orchestrator-native security hook and zero-token Android &amp; KMP engineering gates.</b></p>

[![CI](https://github.com/rabee-elkholy/android-agent-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/rabee-elkholy/android-agent-harness/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rabee-elkholy/android-agent-harness?label=release&color=22A858)](https://github.com/rabee-elkholy/android-agent-harness/releases)
[![PyPI](https://img.shields.io/pypi/v/android-agent-harness?color=1A73E8)](https://pypi.org/project/android-agent-harness/)
[![Targets](https://img.shields.io/badge/Android%20%7C%20KMM%20%2F%20KMP-Kotlin%20%7C%20Java%20%7C%20Compose%20%7C%20Swift-7F52FF)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.14%20%7C%20Zero%20Deps-2563EB)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md)
[![Platforms](https://img.shields.io/badge/Linux%20%7C%20macOS%20%7C%20Windows-supported-10B981)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md)
[![License: MIT](https://img.shields.io/github/license/rabee-elkholy/android-agent-harness)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/LICENSE)

<p>
  <a href="#quick-start"><b>Quick Start</b></a> ·
  <a href="#best-way-to-work-with-the-harness"><b>Best Way to Work</b></a> ·
  <a href="#v2-architecture"><b>v2 Architecture</b></a> ·
  <a href="#cli-reference"><b>CLI Reference</b></a> ·
  <a href="#11-domain-skills"><b>11 Domain Skills</b></a> ·
  <a href="#docs"><b>Docs</b></a>
</p>

</div>

---

**Android Agent Harness v2** keeps AI coding agents fast, honest, and project-aware on real Native Android and Kotlin Multiplatform (KMM / KMP) codebases—using **Python 3.10+ stdlib only** (`0` third-party dependencies).

Unlike heavy v1 wrappers that slowed down agents with state machines and `Stop` hooks, **v2 lets your IDE agent / Orchestrator run at full native speed** (`0 ms` overhead on reads, MCP calls, and browser tools), while giving you deterministic 0-token static lint, multi-module KMP tests, Roborazzi layout bounds, repo memory handoffs, and structured real-phone QA.

---

## Quick Start

### Chat installation (recommended)

Open your Android or KMM/KMP repository root and paste:

```text
Read https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.14/docs/install-or-update-prompt.md and follow all instructions.
```

### Terminal installation & upgrades

```bash
# 1. Install CLI (Python 3.10-3.14, zero third-party dependencies)
pipx install android-agent-harness

# 2. Initialize inside your Android/KMP repository
android-harness init --repo /path/to/android-project
android-harness doctor --install-check --repo /path/to/android-project --json

# Upgrading an existing installation (preserves rules, notes, memory bank, & custom lint)
android-harness update --repo /path/to/android-project

# Upgrading from a legacy v1.x checkout
android-harness init --repo /path/to/android-project --replace-legacy
```

---

## Best Way to Work With the Harness

Follow this workflow to get maximum code quality with minimum tokens and zero repeated mistakes across chats:

### 1. One-Time Repo Setup (5 Minutes)

Run these once after installing the harness into your Android/KMP repository:

```bash
# Refresh project facts (DI modules, BaseViewModel, KMP modules) & pick HIGH-confidence architecture policy
python .agents/harness.py context refresh --update-policy --json

# Create the persistent Repo Memory Bank (HANDOFF.md, current-status.md, decision-log.md)
python .agents/harness.py context memory-init

# Scaffold project-local 0-token lint rules (.agents/project-context/custom-lint-rules.json)
python .agents/harness.py check --init-custom-rules

# Optional QA scaffolding (headless preview bounds baseline + Maestro smoke templates)
python .agents/harness.py roborazzi init
python .agents/harness.py maestro init
```

- **Keep permanent rules sharp (`--summary`):** Record permanent architectural rules with `context instruct --summary "<1-line invariant>"` so `SessionStart` never clips or drops them (up to `7,500` chars with **zero dropped active rules**). Run `context prune-instructions` periodically to archive superseded rules cleanly.
- **Move deep domain checklists into glob rules:** Put feature/design-system/copy guidelines in `.agents/rules/<topic>.md` (`trigger: glob`, e.g. `context glob-rule --name design-system --glob "**/ui/**"`) so they inject only when touching matching files.
- **Encode mechanical bans in `custom-lint-rules.json`:** Move banned APIs (e.g., raw Material3 `Surface`, hardcoded hex colors outside design system, horizontal `feature.A -> feature.B` imports, `%%` in Compose resources) into `.agents/project-context/custom-lint-rules.json` so `check` catches them at **0 tokens**.
- **Branch-isolated rules & handoffs (`BRANCH` / `--branch-scoped` / `BRANCH_ONLY`):**
  - Bind rules to the current commit via `--scope BRANCH` or `--branch-scoped` so child branches inherit them automatically, unrelated branches stay clean before merge, and normal merges promote them to `main` automatically (`context instruct --promote <id>` handles squash-merged branches). Use `--scope BRANCH_ONLY` for temporary single-branch overrides.
  - Keep unmerged branches isolated with `python .agents/harness.py context memory-write --file HANDOFF.md --branch ...` (`branches/<slug>/HANDOFF.md`), while `HANDOFF.md` / `current-status.md` continue injecting automatically per branch.

### 2. Daily Feature & Bug-Fix Flow (Default Loop)

You do **not** need to micromanage the checks—just ask for your feature or fix. The harness automatically guides your agent through the delta-scoped pipeline:

1. **Static gate first (`0` tokens):** `python .agents/harness.py check` (checks Kotlin lint, `test_tampering_guard`, `slop_guard` dead-code & duplicate-body advisories, file modularization, `perf_guard`, `custom-lint-rules.json`, EN/AR strings, Room migrations, KMP `commonMain` purity, exported components, Roborazzi `.uitree.json` bounds).
2. **Compile & impacted unit tests (`0` tokens):** `python .agents/harness.py test --impacted` (auto-detects KMP multi-module repos, runs both `:shared:testAndroidHostTest`/`jvmTest` and `:app:testDebugUnitTest`, and skips `:baselineprofile`).
3. **Parallel review + preview check:** For `3+` changed files, the agent runs independent `research` subagent review (`2` reviewers for `>10` files) and renders changed `@Preview` PNGs via `android-ui` in parallel.
4. **Device install on connected phone:** When a physical phone is connected via ADB, runs `device install-start --build` + `debug`. *(Live phone E2E/QA only runs when you explicitly ask.)*

### 3. Multi-Chat Memory Bank (Stop Starting From Scratch)

| File | Automatically Injected? | Who Updates It & When | Purpose |
|---|---|---|---|
| `HANDOFF.md` | **Yes** (`SessionStart` & compaction `CHECKPOINT`) | Agent via `context memory-write` (or direct edit) at end of multi-step sessions | Achieved work, dead ends not to repeat, last verified gates, exact next step |
| `current-status.md` | **Yes** (`SessionStart` & compaction `CHECKPOINT`) | Agent when finishing a milestone/epic or tracking open QA bugs | Active feature status and open bug/blocker snapshot |
| `decision-log.md` | Referenced on demand (`0` per-turn overhead) | Developer request (`"Record this in decision-log.md"`) | Permanent ADRs and explicitly rejected alternatives |

> **Tip (`end chat` / `refresh memory`):** Before closing a long chat, say **`end chat`** or **`refresh memory`** (powered by the `session-handoff` skill + `context memory-audit`). The agent audits placeholders/stale paths/duplicates/conflicts, shows you a clean preview of `HANDOFF.md`, `current-status.md`, and optional `decision-log.md` updates, and writes only after your approval.

### 4. On-Demand Real-Phone QA & Batch Triage

When you want end-to-end verification on a physical phone, ask for **`/phone-qa-audit`** or **`/phone-e2e`**:

- **Non-rooted multi-profile matrix:** `e2e profile set` snapshots your phone's settings and switches per-app locale (`ar`/`en` on API 33+), dark mode, high contrast, and font scale (`0.85..2.0`)—then **auto-restores** everything in `e2e finish`.
- **Low-token visual QA:** Navigation runs **XML-first** (`e2e observe` with zero-token accessibility checks: `< 48dp` targets, missing labels, overlap, clipping, untranslated strings, `FLAG_SECURE` detection), merges checkpoint screenshots with `e2e montage`, and delegates visual inspection to a `research` subagent.
- **Batch Triage -> Sign-Off -> Delta Re-Test:** The agent finishes the full planned QA run first (`report.md` + `issues.json`), presents grouped issues (`BLOCKER` -> `MAJOR` -> `MINOR`) for your approval before filing tickets, fixes `BLOCKER`/`MAJOR` in a batch, and re-tests **only the failed scenarios** + exported `.maestro/*.yaml` flows on follow-up passes.

### 5. Working With a Companion Backend Repo

If your mobile repo talks to a sibling backend repository (e.g., Cloudflare Workers / Node / FastAPI) in the same multi-root workspace:

```bash
# Run from developer terminal to authorize the sibling workspace
python .agents/harness.py workspace add ../my-backend --label backend --git-policy ask --source developer_terminal --proof-reference "approved"
```

- Pure read-only cross-workspace inspections (`Get-ChildItem`, `rg`, `grep`, `cat`, `diff`) spanning both repos work seamlessly without friction.
- Builds, writes, `.agents/`, `.env*`, `.git`, and git mutations remain strictly isolated per repository.

---

## v2 Architecture

| Layer | What Runs | Latency / Cost |
|---|---|---|
| **Host Orchestration** | Native `Orchestrator`, host subagents, single-model loops, batched MCP calls (`Linear`, `GitHub`, `Jira`, `Zoho`) | 100% native host speed — zero `Stop` hooks, zero state locks |
| **Rules & Memory Anchor** | Zero-drop `SessionStart` (`<= 7,500` chars) + compaction-aware mid-turn `PreInvocation` drift guard (`35` steps, `session_start_context.py`) + `HANDOFF.md` / `current-status.md` digests + `.agents/rules/*.md` discovery | `0` extra tokens on cached turns; prevents long-chat drift & cross-chat amnesia |
| **Security Boundary** | Scoped stateless `PreToolUse` (`pre_tool_safety.py` via `.agents/hooks.json`) on shell & file-mutation tools only: blocks secrets, traversals, mixed CRLF, destructive `rm`/`git`/`adb`; permits user-owned memory/glob-rule/custom-lint files & pure read-only cross-workspace reads | Single fast check, exit `0` protojson; `0 ms` on reads, MCP, & browser calls |
| **Deterministic Gates** | `check` (lint, `test_tampering`, `slop_guard`, Compose modularization, `perf_guard`, `custom-lint-rules.json`, EN/AR strings, git-HEAD-aware `room_guard`, KMP purity, exported components, architecture drift), `test --impacted`/`--all`, `compile`, `gradle`, `assemble`, `android-ui`, `roborazzi`, `health score`, `device`, `debug`, `e2e`, `maestro` | `0` LLM tokens |
| **Always-On Context** | Lean `harness-rules.md`, `AGENTS.md`, `GEMINI.md` (~5.2 KB combined vs 8 KB ceiling) + 11 on-demand Android/KMP domain skills + batch session-handoff discipline | Minimal prompt footprint |

See [ADR-025](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/adr/025-v2-lean-orchestrator-native-architecture.md) and [Architecture Overview](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/architecture.md).

---

## Deterministic Android KMP Gates

Run checks directly from any client repository via `.agents/harness.py`:

```bash
# Fast static gate on changed, staged, or all files + custom project rules (0 LLM tokens)
python .agents/harness.py check
python .agents/harness.py check --staged --json
python .agents/harness.py check --all
python .agents/harness.py check --init-custom-rules

# Serialized Gradle compilation, impacted/all KMP tests, passthrough tasks, and debug APK builds
python .agents/harness.py compile
python .agents/harness.py test --impacted
python .agents/harness.py test --all
python .agents/harness.py gradle :app:compileDebugKotlin
python .agents/harness.py assemble

# Headless Compose previews, Roborazzi layout bounds & real-phone QA / Maestro
python .agents/harness.py android-ui list
python .agents/harness.py roborazzi init
python .agents/harness.py roborazzi baseline
python .agents/harness.py roborazzi run
python .agents/harness.py device install-start --build
python .agents/harness.py debug logs --lines 200
python .agents/harness.py e2e profile set --locale ar --theme dark --font-scale 1.5
python .agents/harness.py e2e observe --screenshot --label home
python .agents/harness.py e2e montage --session qa-audit
python .agents/harness.py e2e perf reset
python .agents/harness.py e2e perf capture --session qa-audit --label home --record-ledger
python .agents/harness.py e2e finish --session qa-audit
python .agents/harness.py qa pack --list-features --json
python .agents/harness.py qa pack --feature workout --json
python .agents/harness.py qa plan --feature workout --include-ux --json
python .agents/harness.py qa report --json
python .agents/harness.py maestro init
python .agents/harness.py maestro install-help
python .agents/harness.py maestro export-e2e --session qa-audit

# Repo memory bank, instruction pruning, context refresh & diagnostics
python .agents/harness.py context memory-init
python .agents/harness.py context memory-audit --json
python .agents/harness.py context memory-write --file HANDOFF.md --branch --content-file handoff.md
python .agents/harness.py context instruct "Temp branch rule" --scope BRANCH --source developer_terminal --proof-reference "approved"
python .agents/harness.py context instruct --promote pi-xxxxxxxx --source developer_terminal --proof-reference "squash merged"
python .agents/harness.py context glob-rule --name design-system --glob "**/ui/**" --content-file ds.md
python .agents/harness.py context prune-instructions
python .agents/harness.py context refresh --update-policy --json
python .agents/harness.py pre-commit --install
python .agents/harness.py health score --top 5
python .agents/harness.py health score --module :app --top 3 --record --json
python .agents/harness.py doctor --json
python .agents/harness.py repair
```

---

## 11 Domain Skills

1. `android-code-review` — High-signal on-demand review checklist & parallel split guide (bugs, concurrency, blast-radius, security, 4-pillar ANR/16 KB performance, Design System parity, `@Preview` coverage, Compose Multiplatform `%` & EN/AR parity, RTL/Edge-to-Edge UI, spec & tests)
2. `android-cleanup` — On-demand bounded tech-debt & AI-slop cleanup workflow driven by `harness.py health score` (single-module lock, max-3 remediation queue, caller blast-radius check, anti-tampering `check --strict-slop` + `test --impacted`, before/after score delta)
3. `android-security-billing` — Auth, crypto, Keystore, BillingClient, and exported component safety
4. `android-ui-diagnostics` — Headless `android-ui` Compose previews, indexed `android-inspect`, and Roborazzi checks
5. `compose-inspector` — Recomposition stability, modifier order, state hoisting, and modular Compose screens
6. `gradle-build-optimizer` — Variant resolution, Gradle daemon hygiene, and compiler/test diagnostics
7. `kotlin-coroutines-expert` — Structured concurrency, `CancellationException` propagation, and `Flow` lifecycles
8. `phone-e2e` — Physical device QA profiles (per-app locale/dark/font-scale snapshot & restore), XML-first `montage`, `ADBKeyboard`/`FLAG_SECURE` handling, issue/logcat reporting, Maestro flows, and batch triage
9. `phone-qa-audit` — On-request multi-profile real-phone QA matrix, zero-token A11Y/RTL audit, batch triage & delta re-testing, logcat/LeakCanary verification, and regression export
10. `session-handoff` — Interactive `end chat` / `refresh memory` workflow with 0-token `context memory-audit`, conflict & duplicate checks, preview-before-write confirmation, and clean memory-bank persistence
11. `android-debugging` — Evidence-first ADB/logcat/JVM root-cause analysis, multi-component boundary tracing, condition-based waiting, and 3-strike architectural escalation

---

## Docs

- [Quickstart](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/quickstart.md)
- [Architecture](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/architecture.md)
- [Workflows](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/workflows.md)
- [Tool Support](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/tool-support.md)
- [Security Policy](https://github.com/rabee-elkholy/android-agent-harness/blob/main/SECURITY.md)
- [Changelog](https://github.com/rabee-elkholy/android-agent-harness/blob/main/CHANGELOG.md)

## License

MIT License.
