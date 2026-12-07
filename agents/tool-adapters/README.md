# Tool Adapters

Repository adapter templates installed into client Android/KMP repos:

- `AGENTS.md.template`: Root `AGENTS.md` instructions pointing agents to `.agents/rules/harness-rules.md` and `python .agents/harness.py`.
- `GEMINI.md.template`: Root `GEMINI.md` instructions for Antigravity / Gemini CLI / native Orchestrator.
- `gemini-runtime/`: Reference CLI settings example (`antigravity-cli-settings.example.json`).

In harness v2, subagent delegation and planning are handled natively by the host runtime rather than `.agents/agents/*/agent.md` definitions, and `.agents/hooks.json` runs the stateless `PreToolUse` guard directly.
