# Workflows (v2.0.0)

In Android Agent Harness v2, planning, task decomposition, subagent delegation, and MCP tool batching happen natively inside the host runtime (`Orchestrator` or single-model session) with zero custom state-machine locks. Deterministic engineering checks run on demand via `python .agents/harness.py`.

## 1. Daily Development Loop

1. **Analyze & Plan (Host Native)**: Inspect the repository or query the AST graph (`python .agents/harness.py graph --module :app`) natively.
2. **Edit Safely**: Host edits pass through `.agents/hooks.json` (`PreToolUse` guard `pre_tool_safety.py`), preventing secret reads/writes, symlink escapes, mixed CRLF writes, protected-path edits, and destructive shell/`git`/`adb` actions while letting MCP batches run cleanly.
3. **Fast Static Gate (`harness.py check`)**:
   ```bash
   python .agents/harness.py check            # changed files (git diff + untracked)
   python .agents/harness.py check --staged   # staged files only (used by pre-commit)
   python .agents/harness.py check --all      # full repository scan
   ```
4. **Impacted Unit Tests & Compilation (`harness.py test`, `compile`, `assemble`)**:
   ```bash
   python .agents/harness.py test --impacted
   python .agents/harness.py compile
   python .agents/harness.py assemble
   ```
5. **Device & UI Verification (Optional / When Device Connected)**:
   ```bash
   python .agents/harness.py device install-start --build
   python .agents/harness.py debug logs --lines 200
   python .agents/harness.py e2e --help
   python .agents/harness.py roborazzi --help
   python .agents/harness.py ui-map sync          # incremental full-height neural UI map + orphan prune
   python .agents/harness.py ui-map diff --montage # inspect ONLY updated designs in one PNG
   python .agents/harness.py ui-map open          # browse interactive ui-map.html offline
   ```
6. **Optional Local Git `pre-commit` Hook**:
   ```bash
   python .agents/harness.py pre-commit --install
   python .agents/harness.py pre-commit --status
   python .agents/harness.py pre-commit --uninstall
   ```
7. **On-Demand Code Review (PRs / Diffs / Orchestrator Review Pass)**:
   - Load `.agents/skills/android-code-review/SKILL.md` on demand for the 5 specialist review lenses (`BLOCKER`/`MAJOR` only, zero workflow locks), alongside `python .agents/harness.py graph --blast-radius <file>`.

## 2. Health Score, Bounded Cleanup, Repair & Upgrades

- **Repo Health Score (0 tokens):** `python .agents/harness.py health score --module :app --top 5 --record` (or `--score --json`); load `.agents/skills/android-cleanup/SKILL.md` on demand for max-3 bounded module cleanups.
- **Diagnostics**: `python .agents/harness.py doctor --json`
- **Self-repair**: `python .agents/harness.py repair`
- **Upgrade from kit**: `python ~/.android-harness/kit/harness_cli.py update --repo .` (or `--replace-legacy` from v1.x)
