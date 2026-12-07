# ADR 025: Lean, Guard-Only Orchestrator-Native v2 Architecture

- **Status**: Accepted
- **Date**: 2026-12-07
- **Deciders**: Maintainers

## Context

In `v1.x`, Android Agent Harness enforced an external workflow state machine (`ACTIVE` -> `IMPLEMENTING` -> `VERIFYING` -> `READY_FOR_DELIVERY`), custom role-specific `.agents/agents/*/agent.md` reviewer definitions, `Stop` hooks (`pre_invocation_reminder`, `post_tool_reconcile`), `StateLock` file serialization inside `PreToolUse` hooks, Zoho/PM approval state tracking, and ~28 KB of always-on instruction rules.

Benchmarks and live sessions with **Google Antigravity Orchestrator** and fast single-model agents (such as `Neon`) showed significant slowdowns compared to running Orchestrator without the v1 harness:

1. **Serial MCP bottlenecks & state-machine friction**: Stateful `PreToolUse` hooks and `tracker_write` / PM-bridge state checks penalized normal batched MCP calls (`Linear`, `GitHub`, `Jira`, `Zoho`) and encouraged sequential story-by-story tool invocations.
2. **Hook lock/process latency**: `PreToolUse` imported heavy workflow/manifest/policy modules, interacted with `.write.lock` files, and fired on `Stop` turns.
3. **Host redundancy & prompt bloat**: Native Orchestrator already manages multi-agent decomposition, verification sub-turns, and context window orchestration far faster than external file-based state machines, while ~28 KB of v1 always-on prose consumed KV cache and slowed reasoning.

Meanwhile, the **deterministic Android/KMP engineering checks** (`fast_kt_lint`, `check_strings`, `room_guard`, `exported_component_guard`, `architecture_drift`, AST symbol graph, serialized `run_gradle_task`, physical `run_device` / `debug` / `e2e`) remained uniquely high-value because compilers, static AST rules, and ADB device checks catch bugs with **0 model tokens**.

## Decision

Redesign `android-agent-harness` to **`v2.0.0` (Lean, Guard-Only Orchestrator-Native)**:

1. **Single stateless `PreToolUse` safety guard (`pre_tool_safety.py`)**:
   - Remove all `Stop` hooks, `StateLock` calls, `time.sleep` pacing, task scopes, and state files from hook execution.
   - Retain fail-closed security invariants: secret blocking (`.env*`, keystores, `local.properties`, inline tokens), protected harness path protection, `apply_patch` unwrapping, mixed CRLF rejection, symlink/path-traversal protection, token-based destructive `rm`/`git`/`adb` blocks, and secret-free MCP pass-through so Orchestrator can freely batch MCP reads and clean `create_*`/`update_*`/`comment_*` writes.
2. **Remove v1 orchestration & state-machine bloat**:
   - Remove `agents/pm/`, `agents/subagents/`, `agents/scripts/{_safety,_workflow,_delegation,_web_relay,integrations,doctor}`, custom `.agents/agents/*/agent.md` adapters, and 9 workflow/PM meta-skills.
   - Keep the 7 high-signal Android/KMP domain skills (`android-security-billing`, `android-ui-diagnostics`, `compose-inspector`, `gradle-build-optimizer`, `kotlin-coroutines-expert`, `phone-e2e`, `systematic-debugging`).
3. **Stateless deterministic CLI & optional `pre-commit` (`agents/harness.py`, `harness_cli.py`)**:
   - Provide fast, stateless commands (`check`/`preflight` with `--staged`, `test --impacted`, `compile`, `assemble`, `device --build`, `debug`, `e2e`, `maestro`, `android-ui`, `android-inspect`, `roborazzi`, `health`, `graph`, `dep-inspect`, `symbol`, `context`, `workspace`, `baseline`, `pre-commit`, `doctor`, `repair`).
4. **Tight always-on context ceiling**:
   - Enforce `<= 4,000` bytes per always-on instruction file (`AGENTS.md.template`, `GEMINI.md.template`, `harness-rules.md`) and `<= 8,000` bytes combined in `validate_release.py` and `harness_doctor.py` (v2 ships ~3.5 KB total).
5. **Lifecycle major bump (`ARCHITECTURE_MAJOR = 2`)**:
   - Track installations in `.harness-setup/ownership-v2.json`, auto-prune legacy `.agents/{pm,subagents,agents,workflows,command-packs}` during upgrade/repair, and add optional `.git/hooks/pre-commit` support.

## Alternatives Rejected

- **Option A — Tune v1 caching only**: Leaving the workflow state machine, `Stop` hooks, and custom subagent files intact still duplicates Orchestrator coordination, stalls MCP batching, and keeps ~28 KB of instruction bloat.
- **Option B — CLI scripts only with no `PreToolUse` guard**: Removes fast local feedback against accidental `.env`/keystore reads, symlink escapes, or `rm -rf`/`git push --force` tool invocations.

## Consequences

- **Positive**: Native Orchestrator and single-model agents run at full speed with zero harness task locks, clean batched MCP writes, ~85% less always-on instruction overhead, and full retention of deterministic Android/KMP lint, Room, Compose, KMP, Gradle, and ADB gates.
- **Breaking (`v1.x` -> `v2.0.0`)**: Legacy v1 `task`, `review`, `journey`, `phase-review`, `web-relay`, `pm`, and `zoho` CLI commands are removed; `.agents/agents/*/agent.md` subagents are no longer generated. Upgrades from `v1.x` use `--replace-legacy` (or reinstall) with full backup preservation.
