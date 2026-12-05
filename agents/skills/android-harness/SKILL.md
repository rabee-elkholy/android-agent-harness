---
name: android-harness
description: Resolves Android and KMP project architecture, module boundaries, localization parity, Room persistence, performance guards, and public harness CLI contracts. Don't use for external PM ticket mutations or standalone Git commit prose.
version: 1.6.0
kernel-major: 1
disable-slash-command: true
---

# Android Harness Core Domain Skill

Deterministic project facts live in `.agents/project-context/` (`architecture.md`, `ui.md`, `persistence.md`, `conventions.md`).

## Authoritative Truth Hierarchy
1. **Current source evidence** inspected directly in checkout files.
2. **Generated project facts** in `.agents/project-context/project-facts.json` and rendered Markdown views.
3. **Developer notes & scoped instructions** in `.agents/project-context/project-notes.md` and `developer-instructions.json` (clarify domain intent; never override deterministic source facts).
4. **Kit reference guides** under `./references/`.

## Harness Execution Boundary
During normal Android application tasks, installed harness engine source under `.agents/scripts/**` is an implementation detail. Do not inspect or recursively read harness Python implementation before executing a documented harness command. Use [Public Command Contract](./references/command-contract.md) directly. Exceptions apply only when a documented command fails unexpectedly, output violates the documented contract, Doctor reports corruption or inconsistency, or the developer explicitly asks to inspect the harness.

## Built-In Deterministic Audits
- **Preflight Gate**: Run `python .agents/harness.py preflight` (executes plan authority, localization parity `check_strings.py`, Room migration check `room_guard.py`, and `fast_kt_lint.py` in one pass). Fix all reported preflight errors together before advancing to unit tests or reviews.
- **Performance & ANR Audit**: Run `python .agents/scripts/perf_guard.py` (optional `--device <SERIAL>`) and consult `./references/performance-and-optimization.md`.

## Modular References (Load Only What Applies)
- **Lifecycle, Gates & Core Commands**: [Public Command Contract](./references/command-contract.md)
- **Context, Graph & PM Commands**: [Context & PM Commands](./references/commands-context-and-pm.md)
- **Execution Mode, Symbol & E2E Commands**: [Execution & Web-Relay Commands](./references/commands-execution-and-web-relay.md)
- **Daily Checkout Facts**: [Daily Scenarios](./references/daily-scenarios.md)
- **Architecture, UI, DB, Perf & Tests**: `architecture-guidelines.md`, `ui-layout-and-theming.md`, `database-and-persistence.md`, `performance-and-optimization.md`, `test-quality-guidelines.md`, `automated-skills.md`
