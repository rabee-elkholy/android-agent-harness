# Diagnose Android Agent Harness

> **Raw Prompt URL**: `https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.10/docs/diagnostic-prompt.md`
> **Kit Repository**: `https://github.com/rabee-elkholy/android-agent-harness`
> **Kit version**: `v2.2.10` — **SHA-256**: `f08302fdf7ee70a5e6ea247fc1dc151a7bc7fb3bd9dd7fddc64966f25acc1c9f` (SHA-256 of every byte after this line; verify first — mismatch = STOP)

---
Before executing anything: verify that the SHA-256 of every byte after the **SHA-256** header line equals the header value. If it does not match, STOP and tell the developer the file was tampered with.

Run a read-only diagnosis at the Android/KMP project root:

1. `python harness_cli.py doctor --repo <app> --kit <kit> --json` (or `python .agents/harness.py doctor --json`).
2. Verify v2 installation dimensions:
   - `.agents/VERSION` matches `v2.0.0` and `agents/release_checksums.json` files pass integrity checks;
   - `.agents/hooks.json` uses the valid named-group `PreToolUse` schema with no legacy `Stop` hook;
   - `pre_tool_safety.py` responds with valid exit-`0` protojson and empty `stderr`;
   - Configured Python executable resolves reliably;
   - Combined always-on instruction size (`harness-rules.md`, `AGENTS.md`, `GEMINI.md`) stays within the 8 KB budget;
   - Zero unpruned legacy v1 artifacts remain under `.agents/{pm,subagents,agents,workflows}`.
3. If issues are found, run `python harness_cli.py repair --repo <app> --kit <kit>` rather than editing `.agents/**` manually.
