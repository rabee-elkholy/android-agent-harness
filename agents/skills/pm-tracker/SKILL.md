---
name: pm-tracker
description: Synchronizes external PM trackers (Zoho Sprints, Zoho Projects, Jira, Linear, GitHub Projects, ClickUp, Asana, Trello) with preview-first developer authorization, zero-pagination item lookup, and original bug-description protection. Don't use without explicit developer confirmation before any ticket mutation.
version: 1.6.0
kernel-major: 1
---

# Universal PM Tracker Playbook (`/pm-tracker`)

Governs all external PM MCP servers (`zoho-sprints`, `zoho-projects_mcp`, Jira, Linear, GitHub Projects, ClickUp, Asana, Trello) alongside `.agents/rules/pm-and-context-bridge.md`.

## 1. Read-Only Discovery & Zero-Pagination Lookup
- Inspect configured servers/tools via `python .agents/harness.py pm discover --json` or `pm status` (read/search calls need no grant).
- **Zoho Sprints Fast Lookup**: Check active sprints (`sprintType == 2`) before Backlog (`sprintType == 5`), filtering with `query_params={"itemsearchby": "{\"itemNo\":\"1454\"}"}` (never `searchby="itemNo"`, error `7600`). When any PM tool writes a large dump to `.system_generated/steps/*/output.txt`, extract items in `< 20ms` via `python .agents/harness.py pm find-item --item <I1454|1454> --file "<output.txt>" --json` — never paginate `output.txt` with `ByteOffset`.

## 2. Preview-First Mutation & Ticket Safety
1. Present the exact target item ID, status/fields, and formatted comment/description preview to the developer in chat first.
2. After explicit developer confirmation, mint a scoped grant via `python .agents/harness.py pm authorize --provider <provider> --source conversation --proof-reference "<developer words>"` (or `zoho start-sync` / `zoho delivery-sync` for plan-linked Zoho items).
3. **Hard Invariants & Developer-Gated Transitions**: Never overwrite or blank an existing Bug/Issue description (post root-cause/fix reports as comments using `pm prepare-report`). Transition items to `Done`/`Closed` only when explicitly instructed by the developer in chat.
