# Architecture (v2.0.0)

Android Agent Harness v2 separates **security and deterministic static/Gradle verification** from **host orchestration**. Host runtimes such as Google Antigravity native `Orchestrator`, single-model agents (`Neon`, Gemini CLI), and standard `AGENTS.md` hosts plan, spawn subagents, and batch MCP calls natively while the harness runs strictly on demand.

## 1. Control Surfaces

1. **Always-On Rule Budget (~3.5 KB total)**:
   - `.agents/rules/harness-rules.md` (runtime rules)
   - `GEMINI.md` and `AGENTS.md` (thin entry adapters)
   - Guarded by `validate_release.py` (`<= 4,000` bytes each, `<= 8,000` bytes combined).
2. **Domain Context Rules & Skills**:
   - Glob-scoped rules (`compose-context.md`, `gradle-context.md`, `kmp-context.md`)
   - 12 high-signal Android/KMP domain skills (`android-code-review`, `android-cleanup`, `android-debugging`, `android-security-billing`, `android-ui-diagnostics`, `compose-inspector`, `gradle-build-optimizer`, `kotlin-coroutines-expert`, `phone-e2e`, `phone-qa-audit`, `session-handoff`, `ui-neural-map`).
3. **Single Stateless `PreToolUse` Hook (`agents/hooks.json` -> `pre_tool_safety.py`)**:
   - Invoked synchronously on `PreToolUse` with no `Stop` hooks, no mutex lockfiles, and no `time.sleep` pacing.
   - Emits exit `0` protojson (`{"decision": "allow" | "deny" | "ask", "reason": "..."}`) with empty `stderr`, failing closed on unexpected exceptions.
   - Enforces secret blocking (`.env*`, keystores, `local.properties`, `google-services.json`, inline credentials), protected kit files, `apply_patch` unwrapping, mixed CRLF rejection, symlink/path-traversal protection, token-based destructive `rm`/`git`/`adb` denials, and secret-free MCP pass-through so Orchestrator can freely batch reads and clean `create_*`/`update_*`/`comment_*` tool calls.
4. **Stateless Deterministic CLI (`agents/harness.py` & `harness_cli.py`)**:
   - `check` (`preflight_check.py`): empty-diff fast path, `TEST_ONLY` cache, `fast_kt_lint.py` (Kotlin/Compose lint, God File checks), `test_tampering_guard.py` (deleted/skipped tests, assertion drops, tautologies, baseline tampering), `slop_guard.py` (unused private vals, commented-out code blocks, duplicate function bodies), `check_strings.py` (Arabic/English parity), `room_guard.py`, `exported_component_guard.py`, `architecture_drift.py`, and KMP `commonMain` purity.
   - `compile` / `assemble` (`run_gradle_task.py`) and `test` (`run_tests_gate.py --impacted`): serialized Gradle execution with structured error/regression extraction.
   - `device` (`run_device.py`), `debug` (`debug_device.py`), `e2e` (`phone_e2e.py`, incl. `perf` `gfxinfo`), `qa` (`qa_ledger.py`: feature QA dossier packer + optional `repomix`, persistent impact-aware `qa-ledger.json`, 7-axis UX critique & dual reports), `maestro`, `roborazzi`, `ui-map` (`ui_map.py`: Roborazzi full-height screen & neural UI map with incremental sync, orphan pruning, delta montage diff, and zero-CDN interactive HTML viewer), `android-ui`, `android-inspect`, `graph`, `symbol`, `context`, `dep-inspect`, `health` (`static_health_bridge.py` + `repo_health_score.py` 0-token repo health score & top-N remediation queue), `workspace`, `baseline`.
   - `pre-commit` (`lifecycle.py`): optional `.git/hooks/pre-commit` runner executing `harness.py check --staged`.

## 2. Lifecycle & Ownership (`ownership-v2.json`)

Install, update, repair, and uninstall run atomically through `lifecycle.py` (`ARCHITECTURE_MAJOR = 2`, `.harness-setup/ownership-v2.json`), verifying release SHA-256 checksums (`agents/release_checksums.json`), preserving all application files, backing up modified files, and automatically pruning retired `v1.x` directories (`.agents/{pm,subagents,agents,workflows,command-packs}`).
