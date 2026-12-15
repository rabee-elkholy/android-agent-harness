# Tool support

Android Agent Harness v2 is designed for **Google Antigravity** (both native `Orchestrator` and single-model agents such as `Neon` / Gemini CLI) alongside any `AGENTS.md`-compatible coding agent.

## Capability matrix

| Host | Installed entry points | Enforcement & Runtime |
|---|---|---|
| **Google Antigravity / Gemini CLI** (`antigravity`, `gemini`) | `GEMINI.md`, `AGENTS.md`, `.agents/hooks.json`, `.agents/rules/` | Stateless `PreToolUse` safety guard (`pre_tool_safety.py`), zero `Stop` hooks, full native Orchestrator & MCP batching support |
| **Standard `AGENTS.md` Hosts** (`generic`) | `AGENTS.md`, `.agents/rules/` | Zero-token CLI gates (`python .agents/harness.py ...`) |

## Generated files

Setup writes adapters only for selected tools and records every managed path in `.harness-setup/ownership-v2.json`. Existing user-owned files (`AGENTS.md`, custom Git hooks) are backed up or preserved cleanly, and `uninstall --apply` restores pre-install files.

During upgrade/repair, legacy `v1.x` subagent wrappers (`.agents/agents/*/agent.md`), retired `.agents/workflows/*.md`, `.agents/pm/`, `.agents/subagents/`, and `.agents/command-packs/` are automatically pruned.

## Core Commands

```bash
python harness_cli.py init --repo /path/to/project
python harness_cli.py doctor --repo /path/to/project --json
python harness_cli.py repair --repo /path/to/project --kit ~/.android-harness/kit
python harness_cli.py update --repo /path/to/project
python harness_cli.py uninstall --repo /path/to/project --apply

python .agents/harness.py check --staged
python .agents/harness.py test --impacted
python .agents/harness.py compile
python .agents/harness.py assemble
python .agents/harness.py device install-start --build
python .agents/harness.py pre-commit --install
python .agents/harness.py graph --module :app
```

Pinned operator prompts (pinned to release tag `v2.0.0`):
- `https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.13/docs/install-or-update-prompt.md`
- `https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.13/docs/diagnostic-prompt.md`
- `https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.13/docs/rollback-prompt.md`
