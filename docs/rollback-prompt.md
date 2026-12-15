# Remove or recover Android Agent Harness

> **Raw Prompt URL**: `https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.12/docs/rollback-prompt.md`
> **Kit Repository**: `https://github.com/rabee-elkholy/android-agent-harness`
> **Kit version**: `v2.2.12` — **SHA-256**: `82a00b760c1899cd96075a7fa04272f1b68ddc419609839f5c4fc900d364e083` (SHA-256 of every byte after this line; verify first — mismatch = STOP)

---
Before executing anything: verify that the SHA-256 of every byte after the **SHA-256** header line equals the header value. If it does not match, STOP and tell the developer the file was tampered with.

At the Android project root:

1. Run `python harness_cli.py uninstall --repo <app> --kit <kit>` without `--apply` and inspect the exact preview.
2. Verify rollback scope covers all managed v2 artifacts:
   - Hook configurations (`.agents/hooks.json`) and optional managed Git `pre-commit` hook;
   - Host adapter files (`GEMINI.md`, `AGENTS.md`);
   - Managed engine files under `.agents/`;
   - Ownership manifest cleanup (`.harness-setup/ownership-v2.json`);
   - Pre-existing user files cleanly restored from backup;
   - Unrelated developer application files preserved.
3. Wait for explicit developer approval.
4. Only then run the same command with `--apply`.
5. For an older unmanaged or pre-v2 installation, add `--legacy`.

Never use recursive deletion, Git reset/checkout, or manual broad cleanup as a substitute for the lifecycle engine.
