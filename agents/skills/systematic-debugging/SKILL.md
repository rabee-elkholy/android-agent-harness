---
name: systematic-debugging
description: Diagnoses Android crashes, ANRs, regressions, race conditions, and state bugs using evidence-first hypotheses, `logcat_doctor.py`, bounded debug instrumentation, and pre-fix RED reproduction tests. Don't use to guess blind patches or suppress exceptions with empty catches.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---

# Systematic Debugging & Crash Triage

## 1. Evidence-First Root-Cause Protocol
1. **Collect Concrete Evidence** before changing code:
   - Device/Logcat crashes or ANRs: verify connection via `python .agents/harness.py device status`, run `python .agents/harness.py debug logs [--device <serial>]`, and capture targeted Logcat/tombstone traces before guessing fixes.
   - Code context: inspect call chains via `python .agents/harness.py graph callers <symbol>` and `python .agents/harness.py symbol read --file <path> --symbol <name>`.
2. **Formulate 2–3 Producer-Level Hypotheses**: Trace invalid state, lifecycle mismatch, dispatcher race, or schema drift to its producer rather than masking symptoms at the consumer.
3. **Prove Failure Before Fixing (Bug Fixes)**: Author a deterministic failing unit/Robolectric test and verify failure via `python .agents/harness.py test --impacted` before editing production files (or use `harness.py debug add/install/logs/strip` for runtime-only hypotheses, stripping all probes before final checks).
4. **Minimal Root-Cause Fix & Gate Verification**: Fix the producer defect without empty `catch` blocks or silent fallbacks, then run `python .agents/harness.py check` and `python .agents/harness.py test --impacted`.
