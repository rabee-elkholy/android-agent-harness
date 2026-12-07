<!-- managed-by: android-agent-harness -->
# Android Agent Harness repository instructions

Read `PROJECT_CONSTITUTION.md` before changing this repository. The compact runtime source of truth is `agents/rules/harness-rules.md`.

This checkout is the harness kit itself (`v2.0.0` lean, guard-only Orchestrator-native architecture), not a client Android application:

- use `python harness_cli.py selftest` for the complete deterministic suite (and `--quick` for the fast developer loop);
- use `python -m compileall -q harness_cli.py agents/harness.py agents/harness_shared agents/scripts scripts_dev` for syntax validation;
- do not run Android Gradle or ADB gates against this repository;
- keep runtime code Python 3.10+ standard-library only;
- keep code, rules, prompts, documentation, and commit messages in English;
- never block or slow native host Orchestrator subagents or MCP batching with custom state machines or Stop hooks;
- leave changes unstaged unless the maintainer explicitly asks for Git operations;
- when committing and releasing, always commit functional/code/documentation changes first with a descriptive Conventional Commit subject (`feat(...)`, `fix(...)`, `docs(...)`), and then create a separate release metadata commit (`chore(release): vX.Y.Z — <headline>`) so repository directory listings never display bare version tags;
- do not publish or tag a release until release validation and CI pass.
