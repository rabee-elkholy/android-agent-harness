# Tool support

Android Agent Harness is purpose-built for **Google Antigravity**, with one deterministic engine (`harness-rules.md` + `review_policy.py`) and optional backward-compatible templates for legacy `AGENTS.md` readers.

## Capability matrix

| Host | Installed entry points | Effective enforcement |
|---|---|---|
| **Google Antigravity** (Dedicated Primary Runtime) | `GEMINI.md`, `AGENTS.md`, `.agents/hooks.json`, `.agents/agents/` | `HARD_ENFORCED`: Dedicated production host; native hooks intercept tool write mutations (`write_file`, `edit_file`, `write_to_file`, `replace_file_content`, `multi_replace_file_content`, `generate_image`, `browser_.*`, `read_resource`) and `invoke_subagent` pre/post calls; Review Protocol V2 with custom reviewer subagents |
| **Standard `AGENTS.md` CLI Fallback** (`generic`) | `AGENTS.md` | `RULE_ENFORCED`: Standard CLI workflow over `.agents/harness.py` without vendor-specific hook bridges |

`HARD_ENFORCED` describes only mutation classes actually intercepted by a
host-native hook. It never means an OS sandbox or cryptographic proof of who
typed an approval. Doctor reports approval trust and mutation interception
separately.

## Generated files

Setup writes adapters only for selected tools and records every managed path in
`.harness-setup/ownership-v1.json`. It does not overwrite unrelated host
configuration. Existing managed files are backed up; uninstall previews its
exact targets and restores pre-install content when applied.

External PM MCP servers (`zoho-projects_mcp`, `zoho-sprints`, `atlassian-mcp-server`, Linear, Monday.com, GitHub, ClickUp, Asana, Trello) are discovered dynamically at runtime (`python .agents/harness.py pm discover`). Tokens remain in the host/user profile and are never copied to the repository or review evidence.

## Commands

```bash
python harness_cli.py init --repo /path/to/project
python harness_cli.py setup --repo /path/to/project
python harness_cli.py task draft --repo /path/to/project --task-id feature-1 --outcome "..." --expected-surfaces BUSINESS_LOGIC --expected-modules :app
python harness_cli.py task approve --repo /path/to/project --task-id feature-1 --source conversation --proof-reference <host-message-id> --enforcement-tier RULE_ENFORCED
python harness_cli.py task begin --repo /path/to/project --task-id feature-1
python harness_cli.py doctor --repo /path/to/project --json
python harness_cli.py task-context --repo /path/to/project --file app/src/main/kotlin/com/example/ProfileScreen.kt --json
python harness_cli.py task-context --repo /path/to/project --symbol ProfileViewModel --module :feature:profile --source-set main --json
python harness_cli.py context refresh --repo /path/to/project
python harness_cli.py context preview --repo /path/to/project --json
python harness_cli.py context preview --repo /path/to/project --json --full
python harness_cli.py task status --repo /path/to/project --task-id feature-1 --next
python harness_cli.py repair --repo /path/to/project --kit /path/to/pinned/kit
python harness_cli.py update --repo /path/to/project
python harness_cli.py uninstall --repo /path/to/project
python harness_cli.py uninstall --repo /path/to/project --apply
python .agents/harness.py task heal --task-id feature-1 --prepare-fresh-run
python .agents/harness.py pm discover --json
python .agents/harness.py pm authorize --proof-reference "update pm"
python .agents/harness.py report-issue --list
python .agents/harness.py report-issue --submit --incident-id <id>
```

`task-context` is a trusted read-only inspection command. It performs a live,
bounded resolution without writing the persistent graph cache or project
context. Only a target that independently resolves or is genuinely ambiguous
can satisfy the initial discovery anchor; missing and invalid targets do not
unlock broad repository search.

For an approved plan that includes tracker mutation, add
`--external-write zoho_sprints` while drafting. Every Zoho write also requires
a stable `operation_id`; terminal states such as Done remain developer-owned.

## Review behavior

The final change classification selects the smallest valid reviewer set from the adaptive 6-tier risk policy. Eligible micro-changes use `REVIEW_NOT_REQUIRED_BY_POLICY`. Normal business logic, UI, coroutine, network, persistence, and build changes select their relevant specialist roles. Critical security, billing, authentication, cryptography, or sensitive-data changes select all applicable specialist roles.

On **Google Antigravity**:
- Custom reviewer subagents are provisioned under `.agents/agents/<reviewer>/agent.md` (`bug-test-reviewer-agent`, `security-perf-reviewer-agent`, `arch-regression-reviewer-agent`, `spec-compliance-agent`).
- Routed reviewers execute concurrently in parallel via `invoke_subagent`.
- Reviewer subagents inherit the parent agent's model by omission (no model override).
- Review Protocol V2 enforces structured JSON output (`HARNESS_REVIEW_RESULT_V2`). Clean reviews report `findings: []` and `verdict: "PASS"`.
- Initial malformed replies receive an exact `send_message` protocol retry within the same subagent execution without launching a new dispatch.
- Review results are ingested from trusted conversation transcripts via `review complete` and aggregated via `review finalize`.
- Total reviewer calls are bounded by the **Reviewer Call Safety Cap** (recommended: 20), shared by phases and final review. Final review defaults to 3 rounds. At the round cap, ask for an explicit developer-approved task round limit and record it through `task review-budget --round-limit <approved limit> --source conversation --proof-reference "<answer>"`. The existing `--limit` controls calls; neither option resets consumption or changes setup answers, frozen policies or reviewer requirements. Both limits can be approved in one command.

On **Standard `AGENTS.md` CLI Fallback (`--host generic`)**, the final run freezes Review Protocol V1 (`record_review.py --response <role>=<path>` and `phase-review complete --host generic --response-file <path>`). Independent execution is recorded as unverified (`RULE_ENFORCED`):

| Change | What completes it on a V1 host |
|---|---|
| LOW or MEDIUM severity, no sensitive surface | Recorded reviews are enough |
| HIGH or CRITICAL severity, no sensitive surface | After the reviews pass, the router returns `REVIEW_OVERRIDE_REQUIRED`: the developer runs `record_review.py --override-reviews --source developer_terminal --proof-reference "<reason>"` in their own terminal. The agent cannot run it; the hook denies it |
| AUTH, BILLING, SECURITY, SENSITIVE_DATA or CRYPTO surface | Not deliverable. The router returns `SENSITIVE_REVIEW_PROOF_UNAVAILABLE`: run the review on Antigravity, or cancel and split the sensitive part into its own task |

On every host, a component the task newly exports without a permission fails preflight with `EXPORTED_COMPONENT_WITHOUT_PERMISSION`. If public access is intended, the developer accepts it in their own terminal with `exported_component_guard.py --accept <android:name> --source developer_terminal --proof-reference "<reason>"`; the hook denies that command to the agent, and `tools:ignore` on the element does not waive the check.

## Changing setup answers

Edit or regenerate `.harness-setup/answers.json`, then run a compatible update.
The updater refuses modified managed engine files, preserves documented
project-tailored references and Zoho defaults, stages the replacement, and
rolls back on failure. A pre-v1 installation must be uninstalled and installed
cleanly; it is never migrated in place.

Pinned operator prompts are in `docs/install-or-update-prompt.md`,
`docs/diagnostic-prompt.md`, and `docs/rollback-prompt.md`.
