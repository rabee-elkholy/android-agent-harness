---
name: test-driven-development
description: Enforces Red-Green-Refactor unit and Robolectric/Compose UI testing, `test --capture-red` defect proof, fake-over-mock boundaries, and test-suite quality audits. Don't use to fabricate meaningless tautological assertions or edit out-of-scope failing tests.
version: 1.6.0
kernel-major: 1
disable-slash-command: true
---

# Test-Driven Development & Test Quality Skill

## 1. Four-Phase Red-Green-Refactor Protocol
1. **RED**: Author a focused test in the module's existing test source set naming scenario and outcome (`viewModel_expiredToken_emitsReauthState`). Cover happy paths, boundary inputs, and error/RTL states.
2. **PROVE FAILURE**: On `BUG` tasks, run `python .agents/harness.py test --capture-red` **before** touching production files (`red-evidence.json` rejects clean passes, compile errors, or unrelated baseline failures). If untouched tests already fail before edits, record `python .agents/harness.py test --record-start` first.
3. **GREEN**: Write minimal production code satisfying the test and run `python .agents/harness.py test` via `run_gradle_task.py`.
4. **REFACTOR & AUDIT**: Eliminate duplication, use `runTest` (never `runBlocking`), prefer lightweight fakes over brittle deep mocks, and audit modified `*Test.kt` suites with `bug-test-reviewer-agent` when routed. When `EVIDENCE_LIMITED` applies on untestable platform wiring, document exact risk boundaries instead of stubbing fake passes.
