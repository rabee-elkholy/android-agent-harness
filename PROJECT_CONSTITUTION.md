<!-- managed-by: android-agent-harness -->
# Project Constitution

This constitution defines the non-negotiable engineering invariants of **Android Agent Harness v2** — a lean, guard-only Orchestrator-native engineering harness for Native Android and KMM/KMP projects.

## 1. Host-Native Orchestration First

- Host runtimes (Google Antigravity native `Orchestrator`, single-model agents such as `Neon`, Gemini CLI, and `AGENTS.md` hosts) own planning, subagent delegation, multi-call MCP batching, and conversational UX natively.
- The harness never imposes a parallel state machine (`ACTIVE`/`IMPLEMENTING`/`VERIFYING`), custom reviewer subagent envelopes, or blocking `Stop` hooks that stall native orchestration or serializes MCP tool batches.

## 2. Fail-Closed, Zero-Lock Security Boundary

- A single stateless `PreToolUse` hook (`agents/scripts/pre_tool_safety.py` invoked from `agents/hooks.json`) provides fail-closed runtime protection without state locks, mutex files, or artificial sleeps.
- The hook blocks secret exfiltration (`.env*`, keystores, `local.properties`, `google-services.json`, embedded tokens), protected kit mutations, symlink/path traversal escapes, mixed CRLF writes, destructive shell/`rm`/`git`/`adb` actions, and unsafe secret-bearing MCP arguments while allowing fast read-only and secret-free MCP operations (`create_*`, `update_*`, `comment_*`).

## 3. Zero-Token Deterministic Android & KMP Gates

- Code verification runs deterministically outside model context through `python .agents/harness.py`:
  - `check` / `preflight`: fast static checks (Kotlin lint, Compose god-file / preview guards, string resource parity, Room migration checks, KMP `commonMain` purity, exported component safety, architecture drift).
  - `compile` / `assemble` / `test`: serialized Gradle execution with structured compiler/test failure diagnostics.
  - `device` / `debug` / `e2e` / `maestro` / `roborazzi` / `android-ui` / `android-inspect`: stateless device, UI, and symbol utilities.
  - `pre-commit`: optional Git hook invoking `check --staged`.

## 4. Runtime Purity, Token Budget & Safe Lifecycle

- **Zero runtime dependencies**: `harness_cli.py`, `agents/harness.py`, `agents/harness_shared/`, and `agents/scripts/` use Python 3.10+ standard library only.
- **Minimal always-on prompt budget**: `AGENTS.md.template`, `GEMINI.md.template`, and `agents/rules/harness-rules.md` stay compact (`<= 4,000` bytes each, `<= 8,000` bytes combined).
- **Ownership-safe lifecycle**: Install, upgrade, repair, and uninstall preserve all application code and user-owned files cleanly via `ownership-v2.json` and automatic legacy v1 cleanup.
- **English-only kit internals**: Code, rules, skills, docs, tests, and commit messages are written strictly in English with POSIX LF (`\n`) line endings.
