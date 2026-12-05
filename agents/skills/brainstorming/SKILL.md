---
name: brainstorming
description: Structures pre-plan architectural exploration, trade-off analysis, and Design-Lite specifications (`--planning-depth ARCHITECTURAL`) for multi-module refactors or major integrations. Don't use for bounded single-screen bug fixes or minor UI tweaks.
version: 1.6.0
kernel-major: 1
disable-slash-command: true
---

# Brainstorming & Architectural Exploration (`Design-Lite`)

## 1. Planning Depth (`BOUNDED` vs `ARCHITECTURAL`)
- **`BOUNDED` (Default)**: Bug fixes, single-screen features, localized ViewModel/Repository updates, or isolated Room migrations. Skip extra design ceremony and draft directly.
- **`ARCHITECTURAL`**: Multi-module restructuring, public contract redesigns, persistence/network swaps, or app-wide state migrations.

## 2. Zero-Extra-Round Design-Lite Protocol
1. Inspect module boundaries and existing conventions via `python .agents/harness.py graph --arch --json` and `.agents/project-context/architecture.md`.
2. Compare 2–3 concrete approaches (blast radius, migration seam, testability, rollback) and clarify any unresolved product/schema trade-off with the developer via `ask_question` **before** drafting.
3. Fold the chosen design directly into `python .agents/harness.py task draft --planning-depth ARCHITECTURAL --approach "..." --risks "..."` — never add a separate pre-plan approval gate beyond the single hash-bound plan approval.
