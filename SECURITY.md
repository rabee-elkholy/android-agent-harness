# Security policy

## Supported versions

| Version line | Supported |
|---|---|
| **v2.2.x** | Yes |
| **v2.1.x** | Security fixes / upgrade to v2.2.x |
| **v2.0.x** | No, upgrade to v2.2.x |
| v1.6.x | Security fixes / upgrade to v2.0.x |
| v1.5.x | No, upgrade to v2.0.x |
| v1.4.x | No, upgrade to v2.0.x |
| < v1.4.0 | No |

## Security boundary

Android Agent Harness v2 is a stateless local engineering guard and deterministic
CLI toolkit, not an OS sandbox or remote-attestation system. Its guarantees are
deliberately bounded:

- a single zero-lock, zero-sleep `PreToolUse` hook (`pre_tool_safety.py`)
  runs fail-closed to block secret file reads/writes, protected configuration
  mutations, symlink/path traversal escapes, mixed CRLF writes, destructive
  shell/`rm`/`git`/`adb` actions, and unsafe secret-bearing MCP arguments;
- read-only MCP lookups and clean project-management MCP writes (`create_*`,
  `update_*`, `comment_*` without embedded credentials or local secrets) pass
  without throttling native Orchestrator batching;
- deterministic static gates (`check`), serialized Gradle runners (`compile`,
  `assemble`, `test`), and optional local Git `pre-commit` hooks validate
  Android/KMP invariants without trusting model self-reports;
- release payload checksums, ownership manifests (`ownership-v2.json`), staged
  replacement, backup, and rollback protect `install`, `update`, and `uninstall`.

See [the threat model](docs/threat-model.md) for residual risks and non-claims.

## Reporting a vulnerability

Do not open a public issue. Use
[GitHub Private Vulnerability Reporting](https://github.com/rabee-elkholy/android-agent-harness/security/advisories/new)
and include reproduction steps, operating system, Python version, host runtime,
and sanitized logs.
