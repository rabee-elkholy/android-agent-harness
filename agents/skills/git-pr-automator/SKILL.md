---
name: git-pr-automator
description: Drafts copyable Conventional Commit messages, Android Studio diff hotspot summaries, and pull-request release notes while keeping Git mutations developer-owned. Don't use to run `git add`, `git commit`, `git push`, or branch/worktree mutations unless explicitly authorized by `GIT_POLICY`.
version: 1.6.0
kernel-major: 1
disable-slash-command: true
---

# Developer-Owned Git & Commit Card Drafting

Leave primary-repo changes unstaged (`git status --short --branch` and `git diff HEAD --stat` read-only by default). Run `git add` / `commit` / `push` or create Git worktrees only when `GIT_POLICY` and an explicit in-chat developer instruction authorize the exact Git action.

## Canonical Commit & PR Format
Keep Ready-for-Delivery prose to `<= 5` lines above the fenced commit block (`1–2` line summary + `2–3` Android Studio Git Diff Hotspots `<= 14` words each):

```text
<feat|fix|refactor|test|perf>(<module/feature>): <concise imperative summary>

- What changed:
  * <concrete behavior or contract change>
- Modules affected: :app, :feature:...
- Verification: Unit tests passed / Device verified
```
