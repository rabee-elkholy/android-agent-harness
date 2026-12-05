---
name: systematic-debugging
description: Diagnoses Android crashes, ANRs, regressions, race conditions, and state bugs using evidence-first hypotheses, `logcat_doctor.py`, bounded debug instrumentation, and pre-fix RED reproduction tests. Don't use to guess blind patches or suppress exceptions with empty catches.
version: 1.6.0
kernel-major: 1
disable-slash-command: true
---

# Systematic Debugging & Crash Triage

## 1. Evidence-First Root-Cause Protocol
1. **Collect Concrete Evidence** (strictly read-only before plan approval):
   - Device/Logcat crashes or ANRs: verify connection via `python .agents/scripts/run_device.py status`, run `python .agents/scripts/logcat_doctor.py [--device <serial>]`, and delegate deep native/sensor traces to `qa-diagnostics-agent` when needed.
   - Ticket/Code context: fetch linked Zoho/PM items read-only and inspect call chains via `task-context` / `graph`.
2. **Formulate 2–3 Producer-Level Hypotheses**: Trace invalid state, lifecycle mismatch, dispatcher race, or schema drift to its producer rather than masking symptoms at the consumer.
3. **Prove RED Before Fixing (`BUG` Tasks)**: After plan approval, author a deterministic failing unit/Robolectric test and capture `python .agents/harness.py test --capture-red` before editing production files (or use `harness.py debug add/install/logs/strip` for runtime-only hypotheses, stripping all probes before verification).
4. **Minimal Root-Cause Fix & Full Gate Verification**: Fix the producer defect without empty `catch` blocks or silent fallbacks, then run `verify-steps`.
