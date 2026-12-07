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
  <a href="#8-domain-skills"><b>8 Domain Skills</b></a> ·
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
| **Security Boundary** | Single stateless `PreToolUse` hook (`pre_tool_safety.py` via `.agents/hooks.json`) blocking secrets, path traversals, mixed CRLF, protected paths, and destructive `rm`/`git`/`adb` calls | Single subprocess check, exit `0` protojson |
| **Deterministic Gates** | `python .agents/harness.py check` (lint, Compose modularization, strings, Room, KMP purity, exported components, architecture drift), `test`, `compile`, `assemble`, `device`, `debug`, `e2e`, `pre-commit` | `0` LLM tokens |
| **Always-On Context** | Lean `harness-rules.md`, `AGENTS.md`, `GEMINI.md` (~3.5 KB combined vs 28 KB ceiling) + 7 focused Android/KMP domain skills | Minimal prompt footprint |

See [ADR-025](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/adr/025-v2-lean-orchestrator-native-architecture.md) and [Architecture Overview](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/architecture.md).

---

## Deterministic Android KMP Gates

Run checks directly from any client repository via `.agents/harness.py`:

```bash
# Fast static gate on changed or staged files (0 LLM tokens)
python .agents/harness.py check
python .agents/harness.py check --staged --json
python .agents/harness.py check --all

# Serialized Gradle compilation, impacted tests, and debug APK builds
python .agents/harness.py compile
python .agents/harness.py test --impacted
python .agents/harness.py assemble

# Device & UI diagnostics
python .agents/harness.py device install-start --build
python .agents/harness.py debug logs --lines 200
python .agents/harness.py e2e --help
python .agents/harness.py roborazzi --help

# Optional Git pre-commit hook (runs `check --staged`)
python .agents/harness.py pre-commit --install

# Health & self-repair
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

## 8 Domain Skills

1. `android-code-review` — High-signal on-demand review checklist (bugs, concurrency, blast-radius, security, 4-pillar ANR/16 KB performance, RTL/Edge-to-Edge UI, spec & tests)
2. `android-security-billing` — Auth, crypto, Keystore, BillingClient, and exported component safety
3. `android-ui-diagnostics` — Headless `android-ui` Compose previews, indexed `android-inspect`, and Roborazzi checks
4. `compose-inspector` — Recomposition stability, modifier order, state hoisting, and modular Compose screens
5. `gradle-build-optimizer` — Variant resolution, Gradle daemon hygiene, and compiler/test diagnostics
6. `kotlin-coroutines-expert` — Structured concurrency, `CancellationException` propagation, and `Flow` lifecycles
7. `phone-e2e` — Physical device and Maestro end-to-end UI verification workflows
8. `systematic-debugging` — Hypothesis-driven ADB/logcat/JVM root-cause analysis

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
