---
name: new-feature
description: Plans and implements new Android or KMP screens, features, and end-to-end slices aligned with local repository architecture, localization parity, KDoc contracts, and adaptive verification gates. Don't use for read-only inquiries or standalone crash log triage.
version: 1.6.0
kernel-major: 1
---

# New Android / KMP Feature Playbook (`/new-feature`)

1. **Ground Architecture & Clarify**: Run `python .agents/harness.py graph --feature <name> --json` and inspect `.agents/project-context/{architecture,ui,persistence,conventions}.md` plus any attached design assets. Clarify material product, navigation, or schema questions via `ask_question` before drafting.
2. **Draft Bounded Modular Plan**: Plan cohesive files (`<= 450` pure code lines target per new Kotlin file; split `components/` and helpers upfront so new files never trip the `> 650`-line `[GOD_FILE]` block). Draft once via `python .agents/harness.py task draft --kind FEATURE --expected-files <paths> [--phase "p1:..." --phase "p2:..."]` (`new_feature_scaffold.py` is disabled; author files using local project conventions).
3. **Implement After Approval**: Record chat approval with `--plan-hash`, implement inline (`INLINE_LEAD_DIRECT`) with concise English KDoc (`/** ... */`), parity across `values/strings.xml` + `values-ar/strings.xml`, and unit/Robolectric tests.
4. **Recover Smoothly & Verify**: Use `task plan-note` for in-scope clarifications and `task revise` only if actual scope materially expands; complete verification via `verify-steps --task-id <id> --host antigravity` -> routed reviewers -> device walkthrough.
