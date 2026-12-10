---
name: session-handoff
description: Interactive end-of-chat & memory-bank refresh workflow (`end chat`, `refresh memory`, `/session-handoff`). Audits HANDOFF.md, current-status.md, decision-log.md, checks for duplicates/conflicts/stale paths, previews proposed updates for developer approval, and writes cleanly.
version: 2.1.0
kernel-major: 2
---

# Session Handoff & Memory Refresh (`/session-handoff`)

Trigger this workflow when the developer says **`end chat`**, **`refresh memory`**, **`/session-handoff`**, or asks to save session handoff notes/memory before ending or compacting a conversation.

Never mutate memory files silently before previewing changes and receiving explicit developer confirmation (`ok` / `yes` / edits).

## 1. Zero-Token Audit & Read-Only Gather
1. Run the deterministic memory-bank audit first (0 LLM tokens):
   `python .agents/harness.py context memory-audit --json`
   Inspect unfilled placeholders, stale repo file paths, exact/near duplicates, and current Git status (`branch`, `head_sha`, `uncommitted_count`).
2. Read the existing memory files under `.agents/project-context/` using **absolute paths**:
   - Active `HANDOFF.md` (`branches/<branch-slug>/HANDOFF.md` if reported by `memory-audit`, else root `HANDOFF.md` — use branch-isolated paths when working on concurrent unmerged branches)
   - `current-status.md`
   - `decision-log.md`
   *(Skip re-reading `developer-instructions.json` when its active rules are already anchored in context unless you need full text to verify a specific conflict.)*
3. If `uncommitted_count > 0`, note cleanly in the preview whether edits are committed or still in the working tree.

## 2. Check Duplicates, Conflicts & Separation of Concerns
Before drafting edits, enforce these hygiene rules:
- **No duplicates:** Do not copy rules already present in `developer-instructions.json`, `project-notes.md`, or `decision-log.md`.
- **Conflict detection (surface, never hide):** Flag any conflict between observed code/decisions and:
  - an `ACTIVE` instruction in `developer-instructions.json`
  - a locked decision in `decision-log.md`
  - an item in `current-status.md` (e.g., an open bug that was fixed in this session)
  For each conflict, ask the developer explicitly whether to update code, supersede the rule (`context instruct --supersedes <id>`), or record it as a follow-up item.
- **Branch-ancestry & squash-merged rules (`ORPHANED_BRANCH_RULE`):**
  - If `memory-audit` reports `ORPHANED_BRANCH_RULE` (a branch-scoped rule whose commit is not in `HEAD` and whose original branch was deleted/squash-merged), surface it explicitly and ask whether to promote it (`context instruct --promote <id>`) or archive it (`context instruct --remove <id>`).
  - Remind when proposing new permanent rules whether the rule belongs everywhere (`GLOBAL`), follows commit history (`--scope BRANCH` / `--branch-scoped` — inherited by child branches and `main` on merge), or stays strictly isolated to one temporary branch (`--scope BRANCH_ONLY`).
- **Strict separation of concerns (no artificial file size caps):**
  - `HANDOFF.md`: rolling state for the next chat (`## Achieved` with branch/commit hash or uncommitted status, `## Dead Ends / Do Not Repeat`, `## Last Verification`, `## Next Action`).
  - `current-status.md`: active milestone/epic + open QA bugs/blockers only (remove fixed bugs cleanly).
  - `decision-log.md` (**append/merge only — NEVER overwrite existing history**): permanent architectural/product ADRs and rejected alternatives confirmed by the developer (skip temporary workarounds or test helpers unless explicitly requested).
  *(No fixed byte ceiling on disk—`SessionStart` automatically injects a bounded compact digest into new sessions.)*

## 3. Preview & Developer Confirmation
Present a concise structured preview in chat **before writing**:
1. **Proposed `HANDOFF.md`** (concise diff/bullets)
2. **Proposed `current-status.md`** *(only if milestone or open bugs changed)*
3. **Proposed `decision-log.md` additions** *(only if permanent ADRs emerged — otherwise state `No permanent architectural decisions to add.`)*
4. **Audit & Conflict Check:** Report `No conflicts or duplicates detected.` or list every `memory-audit` warning / duplicate / rule conflict with a recommended resolution.

Ask the developer to confirm (e.g., *"Approve these updates, or let me know what to adjust?"*).

## 4. Direct Clean Write (After Confirmation)
Once approved:
- Prefer direct file tools (`write_file` / `edit_file`) with **absolute paths** on `HANDOFF.md` (or `.agents/project-context/branches/<slug>/HANDOFF.md` — or `context memory-write --file HANDOFF.md --branch`), `current-status.md`, and `decision-log.md` (user-owned `.agents/project-context/` paths are allowlisted in `pre_tool_safety.py`, avoiding temporary scratch files and `--help` probes).
- Never use `context memory-write` without `--append` on `decision-log.md`.
- Keep line endings LF (`\n`), report updated clickable links, and confirm final `memory-audit` status (`CLEAN` or resolved warnings).
