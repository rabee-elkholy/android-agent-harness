<!-- managed-by: android-agent-harness -->
# Android Agent Harness repository instructions (Gemini CLI / Antigravity)

Before modifying this repository, read:

1. `PROJECT_CONSTITUTION.md`
2. `AGENTS.md`
3. Relevant ADR (`docs/adr/025-v2-lean-orchestrator-native-architecture.md`) and architecture docs

This checkout is the `android-agent-harness` v2 kit itself, not a client Android application:

- Use `python harness_cli.py selftest` for the complete deterministic suite;
- Use `python -m compileall -q harness_cli.py agents/harness.py agents/harness_shared agents/scripts scripts_dev` for syntax validation;
- Do not run Android Gradle or ADB gates against this repository;
- Client Android project adapter instructions live in `agents/tool-adapters/GEMINI.md.template` (never mix client `.agents/harness.py` app workflows into kit repository maintenance);
- Never poll background tasks or subagents in a loop (Zero-Polling invariant).

Do not duplicate `PROJECT_CONSTITUTION.md` or `AGENTS.md` rules here.
