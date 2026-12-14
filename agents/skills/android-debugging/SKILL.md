---
name: android-debugging
description: Diagnoses Android/KMP crashes, ANRs, regressions, race conditions, and cross-stack state bugs using evidence-first hypotheses, boundary tracing, logcat/debug instrumentation, condition-based waiting, pre-fix RED reproduction tests, and 3-strike architectural escalation. Don't use to guess blind patches or suppress exceptions with empty catches.
version: 2.1.0
kernel-major: 2
disable-slash-command: true
---

# Android & KMP Systematic Debugging

## Iron Law

```
NO FIXES WITHOUT ROOT-CAUSE EVIDENCE FIRST
```

Symptom patches, blind retries, and empty `catch {}` blocks mask defects and compound regressions. Complete Phase 1 before proposing any code edit.

## 1. Collect Evidence & Trace Multi-Component Boundaries

1. **Read Full Errors & Recent Diffs**: Inspect complete stack traces, exception causes, warning lines, and recent `git diff` changes before assuming the fault location.
2. **Device / Logcat & Symbol Context**:
   - Crashes or ANRs: verify connection via `python .agents/harness.py device status`, capture targeted traces via `python .agents/harness.py debug logs [--device <serial>]`.
   - Call chains: inspect upstream/downstream callers via `python .agents/harness.py graph callers <symbol>` and `python .agents/harness.py symbol read --file <path> --symbol <name>`.
3. **Multi-Component Boundary Tracing**: For cross-stack bugs (Backend API/Worker -> DTO/Serialization -> KMP Repository -> ViewModel `StateFlow` -> Compose UI), inspect or instrument inputs and outputs at **each boundary** once to pinpoint exactly which layer breaks before editing code.
4. **Pattern Comparison**: Locate a working sibling screen, repository, or endpoint in the same codebase and list every concrete difference from the broken path.

## 2. Backward Producer Tracing & Single Hypothesis

1. **Trace Backward to the Producer**: Follow invalid state, null values, lifecycle mismatches, dispatcher races, or schema drift backward through callers until you reach the producer that created the bad state. Fix at the producer, not the consumer.
2. **Form One Falsifiable Hypothesis**: State explicitly *"I think X causes Y because Z"* and test **one variable at a time** — never stack multiple speculative edits across files.

## 3. Deterministic Reproduction & Condition-Based Waiting

1. **Prove Failure Before Fixing (RED Test)**: Author a minimal failing unit or Robolectric test and verify it fails for the **expected reason** via `python .agents/harness.py test --impacted` before editing production files. For runtime-only device bugs, use `python .agents/harness.py debug add/install/logs/strip` and strip all probes before final verification.
2. **Condition-Based Waiting**: Never mask timing/race bugs with arbitrary `Thread.sleep(...)` or `delay(...)`. Use deterministic synchronization (`kotlinx.coroutines.test.runTest` + `advanceUntilIdle()`, Turbine `awaitItem()`, or Compose `waitUntil`).

## 4. Minimal Root-Cause Fix & Defense-in-Depth

1. **Minimal Producer Fix**: Implement the smallest clean fix at the root cause with no empty `catch` blocks, silent dummy fallbacks, or bundled unrelated refactoring.
2. **Defense-in-Depth**: Where bad state crossed a module/API/persistence boundary, add structural validation at the boundary so the defect cannot silently recur.
3. **Fresh Verification Evidence**: Run `python .agents/harness.py check` and `python .agents/harness.py test --impacted` in the same turn and verify exit `0` + clean output before claiming the bug is resolved.

## 5. 3-Strike Architectural Stop (Anti-Thrashing)

- If **2 fix attempts** on the same root bug fail — or each fix reveals a new coupling/symptom in a different component — **STOP before attempting Fix #3**.
- Do not guess another patch. Re-evaluate the underlying architecture/assumptions and escalate to the developer (or run a targeted research spike) with the evidence collected so far.
