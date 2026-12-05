---
name: deliver
description: Executes the end-to-end approved Android delivery lifecycle from plan approval through implementation, preflight, unit tests, Review Protocol V2, APK verification, and developer-owned commit handoff. Don't use for read-only codebase questions or unapproved exploratory edits.
version: 1.6.0
kernel-major: 1
disable-model-invocation: true
---

# End-to-End Android Change Delivery (`/deliver`)

Follow `.agents/rules/harness-rules.md`. Analysis and planning are strictly read-only until explicit developer plan approval.

## 1. Plan & Approve
1. Anchor scope via `python .agents/harness.py task-context --file <path> --json` or `graph --feature <name> --json`.
2. Draft the bounded plan via `python .agents/harness.py task draft --repo . --task-id <id> --outcome "..." --kind <AUTO|BUG|FEATURE|REFACTOR|CONFLICT> --expected-files <paths>` and present `[plan.md](<PLAN_DOCUMENT_URI>)` + translated `APPROVAL_BRIEF` via `ask_question`.
3. Record explicit chat approval via `python .agents/harness.py task approve --repo . --task-id <id> --source conversation --proof-reference "<phrase>" --enforcement-tier RULE_ENFORCED --plan-hash <hash from PLAN_HASH>` (transitions directly to `IMPLEMENTING`; `begin` is legacy idempotent compatibility only).

## 2. Implement (`INLINE_LEAD_DIRECT`)
- Sync linked Zoho start when planned (`zoho start-sync --task-id <id>`), capture `test --capture-red` first on `BUG` tasks, implement code + tests inline on the warm Lead session, and run `compile` or `checkpoint-phase --advance-all-ready`.

## 3. Immutable Verification & Handoff
1. Run `python .agents/harness.py verify-steps --task-id <id> --host antigravity` (freezes snapshot, runs `preflight`, runs `test`, and builds the V2 review package).
2. Dispatch all routed reviewers in parallel via `invoke_subagent`, yield with zero tool calls, then finalize via `python .agents/harness.py review complete-all --task <id>`.
3. After all reviewers pass, run `device install-start --build` (or `device skip-validation` when requested), present the 3-section **Mobile Verification Walkthrough** via `ask_question`, record `device signoff`, and run `task complete` -> present the **Ready for Delivery & Commit** card (Git commit stays developer-owned).
