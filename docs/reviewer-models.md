# Reviewer model configuration

Inheritance is the default and existing installations need no migration.
Model choices do not alter the policy-selected reviewer roster, risk, budgets,
or the requirement for independent review proof.

| Host | Supported choices | Enforcement |
|---|---|---|
| **Google Antigravity** (Primary Runtime) | `inherit`, `hydrogen-argon-hybrid`, `hydrogen-dynamic`, `hydrogen-risk-hybrid`, `flash-argon-hybrid`, `risk-hybrid`, `flash-dynamic`, `argon-dynamic`, `hybrid-smart`, `gemini-4-hydrogen-low`, `gemini-4-hydrogen-medium`, `gemini-4-hydrogen-high`, `gemini-4-hydrogen-xhigh` (`extra`), `gemini-4-argon-low`, `gemini-4-argon-medium`, `gemini-4-argon-high`, `carbon-dynamic`, `gemini-4-carbon-low`, `gemini-4-carbon-medium`, `gemini-4-carbon-high`, `neon-dynamic`, `gemini-4-neon-low`, `gemini-4-neon-medium`, `gemini-4-neon-high`, `gemini-4-neon-xhigh` (`extra`), `gemini-3.8-flash-fast`, `gemini-3.8-flash-low`, `gemini-3.8-flash-medium`, `gemini-3.8-flash-high`, `gemini-3.1-pro-low`, `gemini-3.1-pro-high` (or `<model>@<fast\|low\|medium\|high\|xhigh\|extra\|hybrid\|dynamic>`) | All `hydrogen-*`/`flash-*` reviewers, `harness-scout-agent`, and default read-only specialists always pass `Model="flash"` (natively routed by Antigravity to `gemini-4-hydrogen-tiered-high` `1.00x` regardless of main-chat model); explicit `inherit` omits `Model` (`INHERIT_PARENT_BY_OMISSION`); native SQLite `actual_model` verified and printed honestly |
| **Standard `AGENTS.md` CLI Fallback** (`generic`) | `inherit` | Inherits active CLI host model (`RULE_ENFORCED`) |

## Antigravity pre-review interactive choices (`SELECT_REVIEW_MODEL`)

When a task or phase review on Antigravity reaches `DISPATCH_REVIEWERS` / `DISPATCH_PHASE_REVIEWERS` with no explicit model bound (`source == "default"`), the router emits `before_first_dispatch` (`code = "SELECT_REVIEW_MODEL"`) with 5 streamlined developer choices (while keeping `-once`, `flash-argon-*`, `risk-hybrid-*`, `flash-dynamic-*`, and `hybrid-smart-*` aliases available via `--choice`):

1. `hydrogen-dynamic-project` (`--default hydrogen-dynamic --scope project` / `--preset hydrogen-dynamic`): **Shared-Quota Optimal `Gemini 4 Hydrogen` for Entire Project (Recommended #1)** — calibrated for Antigravity's single shared Gemini quota pool (`1.00x` `Hydrogen` weight = `4x` cheaper than `3.00x` `Argon`/`Carbon`):
   - **Warm-Cache Inline Lead Execution (`INLINE_LEAD_DIRECT`)**: Approved implementation and unit-test edits execute directly on the warm Lead session (eliminating cold-cache worker subagent duplication).
   - **Band 1 (`SIMPLE` — single-module `T1–T2`)**: `harness-scout-agent` and routed reviewers run on **`gemini-4-hydrogen-medium`**.
   - **Band 2 (`COMPLEX` — `BUG`, multi-module/phase `>= 2`, `T3/T4`, `COROUTINES`/`NETWORK`/`ROOM_SCHEMA`/`PUBLIC_API`, or `Round 2`)**: `bug-test-reviewer-agent`, `security-perf-reviewer-agent`, and `DEEP` specialists run **`gemini-4-hydrogen-high`** (`51` AA Index vs `50` on `Argon`), while `Scout` and `NORMAL` structural reviewers stay on **`gemini-4-hydrogen-medium`**.
   - **Band 3 (`CRITICAL` — `T5` `AUTH` / `BILLING` / `CRYPTO` / `SECURITY` / `SENSITIVE_DATA`, or `Round 3+`)**: Lead Architect writes core production & test files directly, and **all** routed specialists run **`gemini-4-hydrogen-high`** (zero `3.00x` `Argon` shared-pool penalty).
2. `hydrogen-dynamic-task` (`--default hydrogen-dynamic --scope task`): Same Shared-Quota Optimal `Gemini 4 Hydrogen` profile scoped to the current task only.
3. `safe-cache-project` (`--default safe-cache-hybrid --scope project`): `#200026` Cache-Shield (`1.00x` `Gemini 4 Hydrogen` `Medium`/`High` `Scout` & reviewers with `INLINE_LEAD_DIRECT`, zero `3x` `Argon` burn; legacy `gemini-3.8-flash-*` retained for Enterprise compatibility). Legacy `hydrogen-argon-project` / `hydrogen-argon-task` remain valid compatibility aliases capped at `gemini-4-hydrogen-high`.
4. `hydrogen-risk-project` (`--default hydrogen-risk-hybrid --scope project`): Risk-Adaptive Hydrogen + Chat Hybrid across the project (`gemini-4-hydrogen-medium` on `NORMAL` `T1–T3` reviews; main chat model `Inherit` automatically on `DEEP`/`MAX` `T4/T5` reviews).
5. `inherit-task` (`--default inherit --scope task`): Current chat model (`Inherit`) for all reviewers on the current task.

> **Rollout Fallback (`flash-argon-project` / `flash-project`)**: Existing `flash-argon-hybrid` (`flash-argon-project`, `flash-argon-task`) and `flash-dynamic` (`flash-project`, `flash-dynamic-task`) presets remain 100% supported for accounts or regions awaiting `Gemini 4 Hydrogen` rollout, and all in-flight tasks with frozen `flash-argon-hybrid` SHA-256 digests continue seamlessly without migration errors.

The plan displays the current model setting and its source, and every router dispatch, wait, status, and completion output includes `reviewer_models` and formats each specialist as `<role> [<model>]` in both CLI output and chat updates. Approving the plan
does not answer the model question. Keep an unanswered question pending when the
developer sends an unrelated message. Newly prepared Antigravity runs require a
recorded choice before dispatch; existing frozen runs retain their recorded policy.

You can also pass `--choice <id>` directly:

```bash
python .agents/harness.py review models set --host antigravity --choice hydrogen-dynamic-project --source conversation --proof-reference "Developer chose hydrogen-dynamic-project"
```

Or configure per-reviewer overrides and thinking levels (`low`, `medium`, `high`, `xhigh`/`extra`) explicitly:

```bash
python .agents/harness.py review models set --host antigravity --task-id <id> --default hydrogen@medium --reviewer security-perf-reviewer-agent=argon@low --scope task --source conversation --proof-reference "Use Hydrogen Medium by default and Argon Low for security"
```

Precedence: run-scoped decision (`--scope run`, bound to current `run_id`), task decision (`--scope task`), project decision, setup answer, inheritance.

## Interrupted updates and concurrent tasks

A model change refreshes an undispatched phase or final run, its package and all
briefs under the repository state lock. It preserves the run identity, review
budget, checkpoint and reviewer roster. Phase paths come from the phase-review
owner. A durable `review-model-update.json` marker blocks dispatch if publication
is interrupted. Repeat the same authorized command to complete it; do not edit
state or reset counters. Repeating an already applied choice after dispatch
returns the existing decision without rewriting evidence.

Only selected reviewer files are synchronized. Another task cannot overwrite a
reviewer's native model while its launch is pending execution binding. Once the
host has identified the execution, later configuration changes cannot alter its
recorded model proof. CLI output uses UTF-8, including under Windows legacy
codepages; advisory next-step output does not change a completed command's exit code.

## Model proof and reviewer lifecycle

`requested_model` is the developer's policy; `resolved_model` and frontmatter are
configuration. They are not an observed model. For explicit Antigravity selection,
the harness reads the execution's native database in read-only mode, recording
`host_configured_model`, `host_reported_models`, `actual_model` and a metadata
digest (stripping optional `models/` prefixes and validating all four `Hydrogen`
thinking levels including `xhigh`/`extra` while rejecting cross-family quota leaks).
Missing or unsupported native metadata blocks explicit selection as
`REVIEW_MODEL_UNVERIFIED`. Legacy inheritance can remain honestly `UNOBSERVED`.
Reviewer prose cannot supply native model proof.
Review ingestion accepts an actual assistant reply; system briefs, example PASS
templates and tool output cannot become a reviewer verdict.

Reviewer executions are bound from canonical host messages matching the current
brief. Native cancellation routes to `REVIEWER_CANCELLED`, separate from launch
failure, tool rejection and a completed verdict. After an explicit developer
resume request, record it with:

```bash
python .agents/harness.py review resume --task-id <id> --phase-id <phase> --reviewer <role> --source conversation --proof-reference "Continue the cancelled reviewer"
```

Omit `--phase-id` for final review. Follow the routed `send_message` to the same
execution. This spends no extra call and grants no PASS. Finished native replies
route to the normal completion command for validation and ingestion.

## Carbon / Neon Primary + Hydrogen & Argon Utility/Reviewer Subagents (Google AI Pro & Ultra)

- **Primary Chat Model**: Select explicit **`Gemini 4 Carbon (Medium)`** (Ultra) or **`Gemini 4 Neon (High)`** (Pro/Ultra) — do **not** select Antigravity's built-in `Orchestrator` mode over the harness, because `Orchestrator` injects its own internal planning/handoff loop that collides with deterministic `PreToolUse` gates.
- **Universal Hydrogen Subagent Offload & Separate Pool Rotation**: Regardless of the active main-chat model (`Carbon`, `Neon`, `Argon`, `Hydrogen`, `Claude`, or any future model), `PreToolUse` and the router require `Model="flash"` on `harness-scout-agent`, default read-only specialists, and all `hydrogen-*`/`flash-*` reviewers so Antigravity routes subagent turns natively to `gemini-4-hydrogen-tiered-high` (`1.00x`) with zero per-model allowlist maintenance, while implementation stays inline on the warm Lead session (`INLINE_LEAD_DIRECT`). Switch the main Antigravity chat selector to `Claude Sonnet 5.5 (Thinking)` or `Claude Opus 5.5 (Thinking)` when `/usage` shows the Gemini weekly bar near `50%` (and select `--choice inherit-project` only if the Gemini quota pool is completely exhausted).
- **Delegation & Mode Inspection**: Inspect `python .agents/harness.py delegate-plan --json` to verify whether the current task uses `INLINE_LEAD_DIRECT`, `CAPTURE_RED_INLINE_LEAD`, `CONFLICT_INLINE_LEAD`, or `WEB_RELAY_ACTIVE`.
