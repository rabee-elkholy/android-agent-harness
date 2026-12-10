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
  <a href="#v2-architecture"><b>v2 Architecture</b></a> ·
  <a href="#deterministic-android-kmp-gates"><b>Static &amp; Gradle Gates</b></a> ·
  <a href="#9-domain-skills"><b>9 Domain Skills</b></a> ·
  <a href="#docs"><b>Docs</b></a>
</p>

</div>

---

**Android Agent Harness v2** pairs a **stateless, zero-lock `PreToolUse` security guard** with **deterministic Python stdlib engineering checks** for Native Android and Kotlin Multiplatform (KMM / KMP).

Unlike heavy v1 harnesses that competed with the host runtime using custom task state machines, `Stop` hooks, and reviewer subagent wrappers, **v2 lets Antigravity native `Orchestrator` and fast single-model agents run at full native speed with unrestricted parallel MCP batching**, while keeping 0-token static lint, Room migration verification, KMP `commonMain` purity, Arabic/English string parity, AST symbol lookup, and serialized Gradle/ADB tools one fast CLI command away.

---

## v2 Architecture

| Layer | What Runs | Latency / Cost |
|---|---|---|
| **Host Orchestration** | Native `Orchestrator`, host subagents, single-model loops, batched MCP calls (`Linear`, `GitHub`, `Jira`, `Zoho`) | 100% native host speed — zero `Stop` hooks, zero state locks |
| **Rules & Memory Anchor** | One-shot zero-drop `SessionStart` (`<= 7,500` chars) + compaction-aware mid-turn `PreInvocation` drift guard (`35` steps, `session_start_context.py`) + repo memory bank (`HANDOFF.md`, `current-status.md`, `decision-log.md`) + scoped `.agents/rules/*.md` discovery | `0` extra tokens on cached turns; auto re-anchors after compaction, rule edits, or drift |
| **Security Boundary** | Scoped stateless `PreToolUse` (`pre_tool_safety.py` via `.agents/hooks.json`) on shell & file-mutation tools only: blocks secrets, path traversals, mixed CRLF, destructive `rm`/`git`/`adb`, allows user-owned memory/glob-rules/custom-lint files & pure read-only cross-workspace inspection, enforces mobile `git commit`/`push` confirmation (`ask` -> `force_ask`), and honors per-companion `git_policy` | Single subprocess check, exit `0` protojson; `0 ms` on reads, MCP, & browser calls |
| **Deterministic Gates** | `python .agents/harness.py check` (lint, Compose modularization, `perf_guard`, project-local `custom-lint-rules.json`, strings, git-HEAD-aware `room_guard`, KMP purity, exported components, architecture drift), `test --impacted` (multi-module KMP `testAndroidHostTest`/`jvmTest` + `:baselineprofile` exclusion) / `test --all`, `compile`, `gradle <tasks...>`, `assemble`, `android-ui`, `roborazzi`, `health`, `device`, `debug`, `e2e`, `maestro`, `pre-commit` | `0` LLM tokens |
| **Always-On Context** | Lean `harness-rules.md`, `AGENTS.md`, `GEMINI.md` (~5.2 KB combined vs 8 KB ceiling) + 9 focused Android/KMP domain skills + batch session-handoff discipline | Minimal prompt footprint |

### Ordered Delivery Pipeline (Delta-Scoped)

Skipped automatically for Q&A, research, docs-only, or companion-backend-only edits; file-count tiers and verification scope strictly to **this task's delta**:

1. **Static gate (0 tokens):** `python .agents/harness.py check` (`--staged` or `--all`).
2. **Compile & unit tests (0 tokens):** `python .agents/harness.py test --impacted` (or `test --all` / `compile` / `gradle <tasks...>`) before any review.
3. **Parallel Quality Audit (after compile & tests pass):**
   - **Independent Diff Review** against `.agents/project-context/developer-instructions.json`, `project-notes.md`, and `android-code-review`: `1–2` delta files (focused self-review), `3–10` delta files (1 mandatory read-only `research` subagent across all 5 lenses), `>10` delta files or clinical/security/contract edits (2 parallel `research` subagents).
   - **Visual UI Check (in parallel on Compose UI delta):** Render affected `@Preview` PNGs (`android-ui list` -> `render --fqn <PreviewFqn>`, Light/Dark & RTL) and inspect before delivery.
4. **Fix, Re-verify & Physical Device:** Fix `BLOCKER`/`MAJOR` findings, re-run `check` + `test --impacted` (re-rendering changed `@Preview`s if Compose UI changed), then run `device install-start --build` + `debug` when a physical device is connected (`e2e`/`maestro` on request only).

See [ADR-025](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/adr/025-v2-lean-orchestrator-native-architecture.md) and [Architecture Overview](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/architecture.md).

---

## Deterministic Android KMP Gates

Run checks directly from any client repository via `.agents/harness.py`:

```bash
# Fast static gate on changed, staged, or all files + custom project lint scaffold (0 LLM tokens)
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

# Device, Roborazzi matrix, Real-Phone QA & Maestro automation
python .agents/harness.py android-ui list
python .agents/harness.py device install-start --build
python .agents/harness.py debug logs --lines 200
python .agents/harness.py roborazzi init
python .agents/harness.py roborazzi baseline
python .agents/harness.py roborazzi run
python .agents/harness.py e2e profile set --locale ar --theme dark --font-scale 1.5
python .agents/harness.py e2e observe --screenshot --label home
python .agents/harness.py e2e montage --session qa-audit
python .agents/harness.py e2e finish --session qa-audit
python .agents/harness.py maestro init
python .agents/harness.py maestro install-help
python .agents/harness.py maestro export-e2e --session qa-audit

# Repo memory bank, instruction pruning & architecture context refresh
python .agents/harness.py context memory-init
python .agents/harness.py context memory-write --file HANDOFF.md --content-file handoff.md
python .agents/harness.py context prune-instructions
python .agents/harness.py context refresh --update-policy --json

# Optional Git pre-commit hook (runs `check --staged`)
python .agents/harness.py pre-commit --install

# Health, lint & self-repair
python .agents/harness.py health
python .agents/harness.py doctor --json
python .agents/harness.py repair
```

---

## Quick Start

### Chat installation (recommended)

Open your Android or KMM/KMP repository root and paste:

```text
Read https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.0.2/docs/install-or-update-prompt.md and follow all instructions.
```

### Terminal installation

```bash
# 1. Install CLI (Python 3.10-3.14, zero third-party dependencies)
pipx install android-agent-harness

# 2. Initialize inside your Android/KMP repository
android-harness init --repo /path/to/android-project
android-harness doctor --install-check --repo /path/to/android-project --json

# Upgrading from a pre-v2 (v1.x) checkout
android-harness init --repo /path/to/android-project --replace-legacy
```

---

## 9 Domain Skills

1. `android-code-review` — High-signal on-demand review checklist & parallel split guide (bugs, concurrency, blast-radius, security, 4-pillar ANR/16 KB performance, Design System parity, `@Preview` coverage, Compose Multiplatform `%` & EN/AR parity, RTL/Edge-to-Edge UI, spec & tests)
2. `android-security-billing` — Auth, crypto, Keystore, BillingClient, and exported component safety
3. `android-ui-diagnostics` — Headless `android-ui` Compose previews, indexed `android-inspect`, and Roborazzi checks
4. `compose-inspector` — Recomposition stability, modifier order, state hoisting, and modular Compose screens
5. `gradle-build-optimizer` — Variant resolution, Gradle daemon hygiene, and compiler/test diagnostics
6. `kotlin-coroutines-expert` — Structured concurrency, `CancellationException` propagation, and `Flow` lifecycles
7. `phone-e2e` — Physical device QA profiles (per-app locale/dark/font-scale snapshot & restore), XML-first `montage`, `ADBKeyboard`/`FLAG_SECURE` handling, issue/logcat reporting, Maestro flows, and batch triage
8. `phone-qa-audit` — On-request multi-profile real-phone QA matrix, zero-token A11Y/RTL audit, batch triage & delta re-testing, logcat/LeakCanary verification, and regression export
9. `systematic-debugging` — Hypothesis-driven ADB/logcat/JVM root-cause analysis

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
