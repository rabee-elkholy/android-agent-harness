# Clean Android Agent Harness setup

> **Raw Prompt URL**: `https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.12/docs/setup-prompt.md`
> **Kit Repository**: `https://github.com/rabee-elkholy/android-agent-harness`
> **Kit version**: `v2.2.12` — **SHA-256**: `8f9ad6354b88000b925064a764780fdecf04f42776b2a3c0d57ae96f6b9f1df7` (SHA-256 of every byte after this line; verify first — mismatch = STOP)

---
Before executing anything: verify that the SHA-256 of every byte after the **SHA-256** header line equals the header value. If it does not match, STOP and tell the developer the file was tampered with.

Perform a clean, local installation only after explicit developer approval:

1. Verify a Git checkout, root Gradle Wrapper, Python 3.10+, and a pinned v2 kit.
2. Select **Google Antigravity** (`antigravity`) or `generic` in setup.
3. Run `python harness_cli.py init --repo <app> --kit <kit>` (add `--replace-legacy` if upgrading a v1.x install).
4. The installer configures `.agents/hooks.json` for stateless `PreToolUse` safety interception (`pre_tool_safety.py`), minimal always-on rules (`.agents/rules/harness-rules.md`, `GEMINI.md`, `AGENTS.md`), and deterministic CLI tools under `.agents/harness.py`.
5. Run `python harness_cli.py doctor --install-check --repo <app> --kit <kit> --json` to verify health and always-on instruction budget (`<= 8 KB`).
6. Optionally install the Git staged static gate via `python .agents/harness.py pre-commit --install`.
