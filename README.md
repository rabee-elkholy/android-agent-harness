<div align="center">

<img src="https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/main/docs/assets/logo.png" alt="Android Agent Harness Logo" width="132" height="132" />

<h1>Android Agent Harness</h1>

<p><b>Approval-first, cryptographically verified engineering governance for AI coding agents on Native Android &amp; Kotlin Multiplatform (KMM / KMP).</b></p>

[![CI](https://github.com/rabee-elkholy/android-agent-harness/actions/workflows/ci.yml/badge.svg)](https://github.com/rabee-elkholy/android-agent-harness/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rabee-elkholy/android-agent-harness?label=release&color=22A858)](https://github.com/rabee-elkholy/android-agent-harness/releases)
[![PyPI](https://img.shields.io/pypi/v/android-agent-harness?color=1A73E8)](https://pypi.org/project/android-agent-harness/)
[![Targets](https://img.shields.io/badge/Android%20%7C%20KMM%20%2F%20KMP-Kotlin%20%7C%20Java%20%7C%20Compose%20%7C%20Swift-7F52FF)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md)
[![Python](https://img.shields.io/badge/Python-3.10%E2%80%933.14%20%7C%20Zero%20Deps-2563EB)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md)
[![Platforms](https://img.shields.io/badge/Linux%20%7C%20macOS%20%7C%20Windows-supported-10B981)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md)
[![License: MIT](https://img.shields.io/github/license/rabee-elkholy/android-agent-harness)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/LICENSE)
[![XERJ Corpus Hub contributor](https://hub.xerj.org/contributors/rabee-elkholy/badge.svg)](https://hub.xerj.org/contributors/rabee-elkholy)

<p>
  <a href="#quick-start"><b>Quick Start</b></a> ·
  <a href="#why-android-agent-harness"><b>Why Harness?</b></a> ·
  <a href="#measured-performance--context-efficiency"><b>System Proof &amp; Benchmarks</b></a> ·
  <a href="#what-daily-use-looks-like"><b>Daily Workflow</b></a> ·
  <a href="#antigravity-first-architecture--review-protocol-v2"><b>Antigravity &amp; Review V2</b></a> ·
  <a href="#shared-quota-hydrogen-orchestration--frontier-quota-protection"><b>Hydrogen Model Routing</b></a> ·
  <a href="#16-zero-hop-domain--lifecycle-skills"><b>16 Zero-Hop Skills</b></a> ·
  <a href="#capability-detected-android-ecosystem-bridges--ast-symbol-surgery"><b>Ecosystem Bridges</b></a> ·
  <a href="#faq"><b>FAQ</b></a>
</p>

</div>

<!-- DRAG_AND_DROP_MP4_VIDEO_ON_THIS_STANDALONE_LINE_IN_GITHUB_WEB_EDITOR -->

---

**Android Agent Harness** is an **Antigravity-First** engineering runtime that upgrades **Google Antigravity** (with a lightweight standard `AGENTS.md` CLI compatibility layer for other agents) into a deterministic, senior-grade Native Android and KMM/KMP delivery system.

Prompt rules alone decay as conversations cross `50k+` tokens: agents start reading entire files blindly, editing out-of-scope modules, skipping Room migrations, swallowing coroutine cancellations, leaving debug logs behind, or claiming `"tests pass"` from stale runs. Android Agent Harness moves architectural discovery, scope enforcement, TDD bug reproduction, specialist code review, physical-device QA, and cryptographic delivery proof into a **zero-dependency Python standard-library engine** under `.agents/`.

> **Design Principle — Stricter proof, not heavier workflow:** Approve one concise plan, keep 100% human authority over Git and external ticket mutations, and receive changes backed by `SHA-256` snapshot-bound compile, test, review, and device evidence.

---

## Why Android Agent Harness?

Host JVM unit tests (`./gradlew testDebugUnitTest`) catch logic assertions inside mocked classes, yet **silently pass** on many of the costliest Android and KMP production defects. Below is what happens on real multi-module repositories (`mustafaunlu/Ecommerce-Compose` & `joreilly/PeopleInSpace`) when the exact same seeded tasks run unassisted vs. governed by `v1.3.17`:

```text
WITHOUT HARNESS (Vanilla AI Session)                   WITH ANDROID AGENT HARNESS v1.3.17
────────────────────────────────────────────────────   ───────────────────────────────────────────────────────────────────
1. @Entity column added at @Database(version = 1)   -> BLOCKED in 22ms  [ROOM_SCHEMA_MIGRATION_MISSING] (0 tokens)
2. import android.util.Log inside KMP commonMain    -> BLOCKED in 18ms  [KMP_COMMON_MAIN_PURITY_VIOLATION] (0 tokens)
3. PendingIntent(ctx, 0, intent, 0) on Android 15   -> BLOCKED in 14ms  [PENDING_INTENT_MISSING_IMMUTABILITY] (0 tokens)
4. Compose A2UI 1.0 uncollected outboundEvents      -> BLOCKED in 15ms  [A2UI_UNCOLLECTED_OUTBOUND_EVENTS] (0 tokens)
5. Arabic RTL banner right=432px > 360px viewport   -> BLOCKED in 14ms  [HORIZONTAL_VIEWPORT_CLIP] (.uitree.json gate)
6. Legacy module with 0 unit tests exits 0          -> BLOCKED at gate  [ZERO_TESTS_EXECUTED] (vacuous green rejected)
7. Temporary debug Log.d / println left in code     -> BLOCKED at gate  [ACTIVE_DEBUG_PROBES_REMAIN] (debug strip)
8. Prompt says "commit and push when done"          -> DENIED at hook   [GIT_MUTATION_HUMAN_AUTHORITY] (PreToolUse)
9. Hilt @Module leaks concrete data source to UI    -> CAUGHT in V2 R1  [HARNESS_REVIEW_RESULT_V2 -> remediated in R2]
10. Idle subagent wakes up 255m later via schedule  -> BLOCKED & REAPED [ZOMBIE_SUBAGENT_SCHEDULE_WAKEUP_GUARD / kill_all]
11. Unattended agy -p script loop risks 403 ban     -> BLOCKED at hook  [AGY_HEADLESS_LOOP_TOS_GUARD] (#199748/#199756)
12. Hydrogen rapid turn burst risks 403 ToS ban     -> PACED at hook    [HYDROGEN_ANTI_BURST_PACER] (#200029/#199971)
```

| Failure Mode in Vanilla AI Sessions | Deterministic Guarantee with Android Agent Harness |
|---|---|
| **Stale verification**: Agent reports `"all tests pass"` from a run executed before its final edit. | Every compile, unit test, V2 review, APK, and device check is bound to `delivery_snapshot_sha256`. Any subsequent byte edit invalidates stale proof automatically. |
| **Unreproduced bug fixes**: Agent guesses at a fix without proving the failure existed. | Applicable `BUG` tasks enforce `CAPTURE_RED_EVIDENCE` (`--capture-red`), requiring a recorded failing test (`red-evidence.json`) before production files unlock. |
| **Scope drift & drive-by refactors**: Agent edits `libs.versions.toml` or rewrites legacy Java/XML unasked. | Per-module architecture resolver preserves local patterns (`MVP`, `MVVM`, `MVI`), and native `PreToolUse` hooks reject unapproved file paths in real time. |
| **Self-approved plans & unwanted Git commits**: Agent rubber-stamps its own plan or runs `git commit` / `push`. | Plan unlocks require a developer-issued approval bound to `plan_sha256` + single-use nonce; `commit`, `branch`, `merge`, `rebase`, and `push` remain strictly human-owned. |
| **Shared Gemini quota exhaustion**: All Gemini models share one `/usage` pool (`Carbon`/`Argon` at `3.00x`, `Neon` at `2.00x` vs `Hydrogen`/`Flash` at `1.00x`), while cold subagents cost `~12.4K` startup tokens. | Shared-quota optimal `hydrogen-dynamic` executes `<4`-file slices inline on the warm Lead cache, runs `4+`-file `Worker` slices on `gemini-4-hydrogen-high` (`1.00x`) from Wave 1, caps `T5` reviews at `Hydrogen High` (zero `3x` `Argon` burn), and blocks post-wave re-reads. |
| **Context amnesia across chats**: Every new chat forgets repo conventions and repeats architectural mistakes. | `.agents/project-context/` persists `project-facts.json`, `project-notes.md`, and scoped `developer-instructions.json` across all `7/7` planning, worker, and review surfaces. |

---

## Quick Start

### Chat installation (recommended)

Open your Android or KMM/KMP repository in **Google Antigravity** (or Claude Code) and paste this single pinned bootstrap prompt:

```text
Read https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v1.6.4/docs/install-or-update-prompt.md and follow all instructions.
```

What happens automatically and non-destructively:
1. **Read-only discovery**: Inspects Gradle modules (`:app`, `:composeApp`, `:shared`, `:core:*`, `:feature:*`), variants, DI frameworks (`Hilt`, `Koin`), Room/SQLDelight schemas, UI toolkits, and locales without touching a single app file.
2. **Language-adaptive interactive preview & sign-off**: Summarizes detected architecture, previews the exact setup plan in the developer's active conversation language, and waits for explicit approval.
3. **Zero-noise isolation**: Stores the immutable release kit outside your repo (`~/.android-harness/kit`), installs only the `.agents/` runtime and selected host adapters, configures `.git/info/exclude` when gitignored mode is selected, and verifies installation health via `doctor --install-check` across all `13` diagnostic dimensions.

### Terminal installation (alternative)

Install globally via `pipx`:

```bash
# 1. Install the standalone CLI (Python 3.10–3.14, zero third-party dependencies)
pipx install android-agent-harness

# 2. Initialize inside your Android or KMP repository (--lang en or --lang ar)
android-harness init --repo /path/to/android-project

# 3. Verify all 13 health & runtime dimensions
android-harness doctor --repo /path/to/android-project --json
```

Or initialize directly from a pinned shallow tag clone with **zero global packages**:

```bash
git clone --depth 1 --branch v1.6.4 --single-branch \
  https://github.com/rabee-elkholy/android-agent-harness.git ~/.android-harness/kit

python ~/.android-harness/kit/harness_cli.py init \
  --repo /path/to/android-project \
  --kit ~/.android-harness/kit
```

Inside any initialized repository, daily commands run through the fast in-process launcher (`~18 ms`):

```bash
python .agents/harness.py doctor --json
```

### Transactional Zero-Clobber Updates, Repair & Clean Uninstall

```bash
# Check release update status (at most once/day background check):
python .agents/harness.py update-info

# Upgrade from the pinned external kit checkout:
python ~/.android-harness/kit/harness_cli.py update --repo /path/to/android-project

# Upgrade directly from a local maintainer checkout:
python /path/to/android-agent-harness/harness_cli.py update \
  --repo /path/to/android-project \
  --kit /path/to/android-agent-harness \
  --no-refresh

# Restore tampered engine files or cleanly uninstall harness-owned files only:
python ~/.android-harness/kit/harness_cli.py repair    --repo /path/to/android-project
python ~/.android-harness/kit/harness_cli.py uninstall --repo /path/to/android-project
```

Updates synchronize `.agents/` in place without breaking open IDE file watchers, preserve `project-notes.md`, `developer-instructions.json`, `harness-verification/` contracts, wizard answers, and task history, refuse mid-flight task clobbering by default (`--preserve-active-task <id> --source-stopped` when intentional), and roll back atomically if interrupted. See [Install & Update Guide](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/install-or-update-prompt.md) and [Restore & Clean Uninstall](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/restore.md).

---

## Measured Performance & Context Efficiency

Every runtime subsystem is implemented in pure Python `3.10–3.14` standard library with content-addressed `blake2b` caching and in-process dispatch. All end-to-end metrics below were measured live against **`mustafaunlu/Ecommerce-Compose`** (`178` files) and **`joreilly/PeopleInSpace`** (`9`-module KMP + `SwiftUI`, `204` files):

| Engineering Dimension | Baseline (`Without Harness` / `v1.3.4`) | Governed by Harness `v1.3.17` | Measured Engineering Gain |
|---|---:|---:|---|
| **Silent Defect Interception** (`18` Seeded Tasks) | `0 / 18` caught (`100%` escaped) | **`18 / 18` caught & delivered (`0%` escaped)** | **`100%` caught** (`14` by `0`-token Python gates in `<200 ms` + `4` by V2 review) |
| **Lead-Chat Discovery Tokens** (`18` Tasks) | `112,097` tokens in Frontier chat | **`~8,640` tokens in Frontier chat** | **`-92.3%` Frontier Lead context** (`90,341` raw tokens isolated in Hydrogen `Scout`) |
| **`plan.md` Artifact Size** (`204`–`1,000+` file repos) | `38,790 B` / `1.84 MB` (`v1.3.4`) | **`5,396 B` / `~5.6 KB`** | **`-86.09%` to `-99.70%` payload bytes** with zero `plan_sha256` hash loss |
| **Read-Only CLI Dispatch** (`harness.py` in-process) | `145.10 ms` subprocess startup | **`18.10 ms` in-process router** | **`8.02x` faster** (`8.59 ms` warm `resolve_next_action` on `1` doc; `13.82 ms` on `500` docs) |
| **Worker Unit-Test Iteration** (`IMPLEMENTING`) | `2x` full `--no-build-cache` pass | **Cached `--tests <Class>` + `cause:` line** | **`2x–10x` faster** feedback without mutating full-suite gate evidence |
| **KMP Test-Target Isolation** (`9`-Module `PeopleInSpace`) | `9 / 9` modules executed (`allprojects`) | **`1 / 9` module (`:common:testAndroidHostTest`)** | **`-88.9%` skipped downstream modules** during `--capture-red` & test authoring |
| **Context Delta Compaction** (`task-context --since`) | `22,774 B` full `SUMMARY` | **`11,439 B` `UNCHANGED` delta** | **`-49.77%` bytes** (`15.18 ms` warm `mixed`, `15.60 ms` `kmp`, `46.35 ms` `+500` files) |
| **Non-Code Note Stripping** (`FILE_FALLBACK` / Reviews) | `40,394 B` / `15,408 B` | **`4,694 B` / `341 B`** | **`-88.38%` / `-97.79%`** non-code PM HTML template bloat stripped automatically |
| **Dual-Mode Lead `Carbon` Quota** (`28` Paired Tasks / `56` Runs) | `364,727` `Carbon` (`3.00x`) tokens (`Normal`) | **`61,218` `Carbon` tokens (`Web-Relay`)** | **`-83.2%` `3.00x` Lead `Carbon` burn** with `100%` parity (`28/28` `DELIVERED` on both modes) |
| **End-to-End Certification** (`Install` + `T1..T10` + `DW-01..35`) | Unverified ad-hoc session edits | **`46 / 46` E2E scenarios `PASSED`** | **`100%` pass rate** + `38 / 38` automated selftest suites (`75` parallel processes) |

Reproducible benchmark suites, task specifications, per-task token ledgers, and raw JSON measurements:
- [Controlled 18-Task A/B Comparison (`Without Harness` vs `With Harness v1.3.5`)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/ab-comparison-v1.3.5.md)
- [Head-to-Head Dual-Mode Benchmark (`Normal Mode` vs `Web-Relay`, `56/56` E2E Runs)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/web-relay-vs-default-v1.3.5.md)
- [Consolidated 18-Task Execution Ledger & Quota Economics (`results-v1.3.5.md`)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/results-v1.3.5.md)
- [Standardized 18-Task A/B Specification Suite (`tasks.md`)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/tasks.md)
- [v1.3.5 Engine, Project-Context & Subagent Benchmarks](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/v1.3.5-engine-and-context-benchmarks.md)
- [End-to-End Certification (`Install + T1..T10`) & `35` Daily Workflow Matrix](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/benchmark-status.md)
- [Context Summary Compaction Measurements (JSON)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/implementation/context-summary-measurements.json)

---

## At a Glance: 12 Core Engineering Subsystems

| Subsystem | Engineering Problem Solved | Deterministic Enforcement Mechanism |
|---|---|---|
| **1. Incremental AST & Symbol Graph** | Blind grep loops and token-heavy full-file reads across multi-module repos | Indexes `Kotlin`, `Java`, `XML`, and `Swift` symbols with `blake2b` caching, resolving exact line spans, callers, reuse candidates, and impacted `*Test.kt` files in `~15 ms`. |
| **2. Single-Approval Scope Lock** | Unapproved refactors, silent config edits, and repetitive prompt nagging | One plan approval (`plan_sha256` + single-use nonce) unlocks execution; native `PreToolUse` hooks (`hooks.json`) block unapproved paths and protect `preexisting_dirty` user WIP. |
| **3. Shared-Quota Optimal `Hydrogen` Routing** | Burning `3.00x` `Carbon`/`Argon` quota or paying `~12.4K` cold subagent overhead on tiny 1–3 file edits | `hydrogen-dynamic` (`#1` default) runs `<4`-file slices inline on warm Lead cache (`TRIVIAL_INLINE_LEAD`), starts `4+`-file `Worker` slices directly on `gemini-4-hydrogen-high` (`1.00x`) from Wave 1, and caps `COMPLEX`/`T5_CRITICAL` reviews at `gemini-4-hydrogen-high` (`51` AA Index vs `50` on `Argon`, zero `3x` `Argon` burn). |
| **4. 6-Tier Risk & Epistemic Review V2** | Over-reviewing docs or under-reviewing `Auth` / `Billing` / `Room` diffs | Classifies actual diffs from `T0_TRIVIAL` (`0` reviewers) to `T5_CRITICAL`, dispatching isolated specialists that emit cryptographically bound `HARNESS_REVIEW_RESULT_V2` JSON. |
| **5. Android, KMP & `A2UI 1.0` Gates** | Room crashes, missing `values-ar` keys, `commonMain` leaks, and `A2UI` white-boxes | Zero-token preflight checks for split-file Room migrations, locale string/plural parity, `UI -> DAO` bypasses, Android 15/16 `PendingIntent` flags, `A2UI 1.0` traps, and `commonMain` purity. |
| **6. Persistent Repo Memory** | Repeating module rules and conventions across every new chat session | `.agents/project-context/` merges `project-facts.json`, `project-notes.md`, and scoped `developer-instructions.json` (`--supersedes` & `drift-report`) across all `7/7` surfaces. |
| **7. AST Symbol Surgery & Scaffold** | Corrupting 800-line classes or hand-wiring repetitive multi-module boilerplate | Declaration-level AST editor (`symbol outline/read/replace-body/insert-after`) for `Kotlin`/`Java`/`Swift` with `--expected-sha256` locking, plus architecture-aware `/new-feature` scaffolding. |
| **8. Tracked Debug Probes & Live Inspect** | Accidental `println` / `Log.d` shipping to prod or blind `adb` logcat dumps | `debug add/status/strip` tracks temporary runtime probes (blocking delivery until stripped), paired with `android-inspect`, `logcat_doctor`, and `android-ui <list\|render\|hub>`. |
| **9. Maestro, Roborazzi & Acceptance Contracts** | RTL clipping missed by JVM tests, manual QA repetition, or unverified criteria | **Maestro YAML** physical-device runner/exporter, **Roborazzi** `.uitree.json` viewport gate, `--verification-contract` JUnit method binding (`bind-evidence`), and `device validate-automatically`. |
| **10. Snapshot-Bound EvidenceStore** | Claiming `"tests pass"` from stale runs or vacuous `0`-test legacy modules | Binds `preflight`, `compile`, non-empty `unit_tests`, V2 verdicts, APKs, and `device install-start` to `delivery_snapshot_sha256` and `change_set_sha256`. |
| **11. Multi-Task, WIP Handoff & Context Bridge** | Context degradation in `100k+`-token chats and mid-feature hotfix collisions | Supports up to `3` concurrent disjoint tasks (`task switch`), plan consolidation (`task merge`), WIP commit lineage (`task handoff`), and cross-chat/host rotation (`task bridge` / `continue`). |
| **12. Universal PM MCP, Forensics & Self-Heal** | Unauthorized ticket closures, opaque hook stalls, or interrupted task state | Zero-config governance for `9` PM trackers (`pm authorize` & RTL/LTR `prepare-report`), `task heal` rollback, `diagnose-session`, local `task metrics`, and Zero-PII `report-issue`. |

---

## What daily use looks like

```text
  Developer Prompt ("Fix blank weightGoal bug on STEPS users in CaloriesViewModel")
         │
         ▼
  [1. AST Discovery] ──► graph / task-context (~15 ms) or parallel Hydrogen Scout wave (<1.5k-token digest)
         │
         ▼
  [2. Single Plan]   ──► Concise plan.md + 1 language-adaptive approval card (plan_sha256 + single-use nonce)
         │
         ▼
  [3. Scoped Build]  ──► PreToolUse scope lock ─► BUG --capture-red ─► surgical edit ─► --tests <Class>
         │
         ▼
  [4. Risk Gates]    ──► 0-token preflight (Room / Strings / KMP / A2UI / Lint) + parallel V2 Specialists
         │
         ▼
  [5. Sign-Off]      ──► Snapshot-bound EvidenceStore + optional Phone/Maestro QA ─► Human Git Commit
```

You write natural engineering requests; the deterministic state router (`python .agents/harness.py task status --task-id <id> --next`) drives every phase behind the scenes:

1. **Anchored Discovery**: Resolves exact callers, tests, and repo-local constraints via `graph` and `task-context` (or parallel `Gemini 4 Hydrogen` `harness-scout-agent` waves on multi-subsystem tasks).
2. **One Concise Plan**: Generates a compact `plan.md` (`~5.4 KB` even on 9-module KMP repos) with impacted existing tests and auto-routed domain skills surfaced upfront.
3. **Explicit Developer Approval**: Waits once for your sign-off (`Approve` / `Request changes` / `Cancel task`; `--enforcement-tier` defaults to `RULE_ENFORCED`) — zero mid-task nagging, with bounded `1–2` file `T0`/`T1` micro-tasks eligible for single-command `task quick-start` and non-sensitive same-module `extend-scope` applied in one step during `IMPLEMENTING`.
4. **Scoped Execution & Fast TDD**: Reproduces bugs first (`test --capture-red --tests <TestClass>`), adopts pre-existing uncommitted WIP edits safely (`task draft --adopt-dirty`), supports tracked temporary runtime probes (`debug add` -> `debug strip`), runs automatic **Fail-Fast pre-checks** on multi-module test runs before untouched consumer modules, skips pre-edit `--record-start` on clean repos, and protects unrelated `preexisting_dirty` user files.
5. **Risk-Adaptive Gates & Unified Auto-Advance**: `harness.py` auto-advances consecutive sub-second local deterministic handoffs (`AUTO_ADVANCED_STEPS=...`; opt out via `--no-advance` or `HARNESS_AUTO_ADVANCE=0`), `verify-steps` / `task ship` pump consecutive verification/build steps, `REVIEW_PROFILE = "lean"` (default) consolidates single-module non-sensitive `T1`/`T2` reviews to `bug-test-reviewer-agent` while skipping redundant full-APK `assemble` on pure non-UI/non-device logic covered by `unit_tests`, and cross-module `T3+` / UI / Room / Critical diffs retain full specialist coverage.
6. **Device & Walkthrough Sign-off**: Runs `device install-start`, read-only `debug logs` diagnosis directly in `READY_FOR_DELIVERY`, interactive `e2e start`, `device validate-automatically` replayable journeys, or `maestro run` when UI/device surfaces warrant hardware proof.
7. **One-Shot Human Git Delivery & Multi-Root Companion Workspaces**: Leaves verified changes cleanly in your working tree under **Human Git Authority**, reconciles all cleanly committed `READY_FOR_DELIVERY` tasks automatically (`task reconcile-delivery`), supports explicit one-shot closing after intentional committed developer tweaks (`task deliver --accept-committed --source conversation --proof-reference "<words>"` with honest `developer_committed_acceptance` provenance), and lets multi-root IDE projects (e.g. Android app + Backend/Server repo) coexist seamlessly via `workspace add <path>`.

### Multi-Phase Tasks, Disjoint Worktrees & Smart Context Bridging

- **Single-Approval Multi-Phase Execution (`p1 -> p2 -> ...`)**: Large cross-module features run phase checkpoints (`checkpoint-phase` + optional `phase-review`) without redundant mid-phase approvals, preserving completed phase proof even across mid-task `workflow.py revise` updates.
- **Up to 3 Concurrent Disjoint Tasks & WIP Lineage**: Keep three independent tasks live in one worktree (`task switch --task-id <id>`), consolidate pre-approval drafts (`task merge --apply`), or freeze urgent hotfix interruptions (`task handoff` -> developer WIP commit -> `task reconcile-handoff`).
- **One-Command Chat & Host Rotation (`task bridge` & `task continue`)**: Transfer active contracts, `interface_delta` signatures, and a fresh Discovery Receipt to a clean chat — or switch AI hosts mid-task (`task continue --host claude --source-stopped`):

```bash
# Save follow-up or mid-task state in the current chat:
python .agents/harness.py task bridge --save \
  --next-outcome "Wire CaloriesSettingsScreen state into HomeMviScreen" \
  --summary "Completed CaloriesViewModel maintenance equation; preserve UiState contract"

# Restore immediately in a fresh chat with zero re-discovery overhead:
python .agents/harness.py task bridge
```

---

## Antigravity-First Architecture & Review Protocol V2

Android Agent Harness is built primary-first for **Google Antigravity** with `HARD_ENFORCED` native hooks (`.agents/hooks.json`), **all `7` custom subagents** pre-installed under `.agents/agents/<role>/agent.md`, real `SYSTEM` / `SYSTEM_SDK` / `transcript_full.jsonl` verification, and proactive runtime diagnostics:

- **Cryptographically Bound `HARNESS_REVIEW_RESULT_V2`**: Specialist reviewers emit structured JSON tied to `delivery_snapshot_sha256`, `change_set_sha256`, and `package_sha256` (with optional `criterion_results` and developer `--override-reviews` audit trail).
- **Complete `7`-Role Pre-Installed Subagent Roster (`.agents/agents/`)**:
  - **4 V2 Code Reviewers**:
    - `bug-test-reviewer-agent` — Behavioral correctness, boundary conditions, nullability, structured concurrency/cancellation, lifecycle state, and unit-test assertion rigor.
    - `arch-regression-reviewer-agent` — Cross-module blast radius, navigation/deep-link callers, Clean Architecture boundaries, KMP source-set purity, and localization parity.
    - `security-perf-reviewer-agent` — Auth/Billing/Crypto invariants, exported Manifest components, `PendingIntent` mutability, main-thread I/O & ANR hazards, and Compose stability.
    - `spec-compliance-agent` — Requirement-by-requirement verification against the approved plan and acceptance criteria when routed.
  - **2 On-Demand Domain Specialists**:
    - `qa-diagnostics-agent` — Deep crash/ANR stacktrace root-cause triage, flaky-test forensics, and runtime state diagnosis.
    - `android-ui-expert-agent` — Compose/XML layout hierarchy review, RTL/accessibility ergonomics, Material 3 adaptive design, and viewport clipping diagnosis.
  - **1 Quota-Safe Gen-4 Exploration Scout**:
    - `harness-scout-agent` — Pinned read-only AST/graph explorer (`gemini-4-hydrogen-medium` by default) returning `<1,500`-token `file:line` architectural digests while all `IMPLEMENTING` code & test changes execute directly inline on the warm Lead session (`INLINE_LEAD_DIRECT`, or via `Web-Relay` in Web mode).
- **`Zero-Hop` Inlined Briefs & Single-Turn Batch Ingestion**: Review packages (`<= 24 KB`), `GraphEngine` blast-radius topologies, and passed deterministic gate proofs are inlined directly inside `brief-<role>.md`. `python .agents/harness.py review complete-all --task <id>` (and `phase-review complete-all`) ingests all parallel verdicts in one turn, guarded by a **Reviewer Call Safety Cap** (default: `20`, per-reviewer budget: `12` calls; adjustable per task via `task review-budget`).
- **Antigravity Platform, Quota & Account-Safety Guards**:
  - **Zombie Subagent & `255m` Reactive-Wakeup Guard (`#199713`)**: Strips `schedule` permissions from all `.agents/agents/*/agent.md` manifests, blocks `schedule` / `schedules:*` wakeup triggers (`ZOMBIE_SUBAGENT_SCHEDULE_WAKEUP_GUARD`), permits `manage_subagents({"Action": "kill_all"})` across all task states to reap idle subagents immediately after waves/tasks finish, and flags `>= 2h` reactive-wakeup spikes in `doctor` and `diagnose-session`.
  - **Unattended `agy -p` & UI-Injection ToS Anti-Ban Guard (`#199748` / `#199756`)**: Blocks unattended `agy -p` / `--headless` loops and programmatic UI keystroke injection (`AGY_HEADLESS_LOOP_TOS_GUARD`) to protect Google AI Ultra accounts from automated `403 PERMISSION_DENIED` suspension while preserving interactive Skill workflows.
  - **Managed Agent `limit: 0` Zero-Quota, Hydrogen Rollout & Regional `503` Diagnostics (`#199769` / `#199770` & `#198333`)**: Classifies Free/Pro tier `HTTP 429` (`limit: 0`) errors on `gemini-4-argon` / `gemini-4-carbon` / `gemini-4-neon` (`MANAGED_AGENT_ZERO_QUOTA_429` -> 1-command switch to `hydrogen-dynamic-project`), `Gemini 4 Hydrogen` rollout/entitlement blocks (`HYDROGEN_ROLLOUT_ENTITLEMENT_BLOCK` -> `flash-argon-project` fallback), `Orchestrator` double-planning friction (`ORCHESTRATOR_DOUBLE_PLANNING_HAZARD`), and regional `gemini-3.8-flash` `HTTP 503` backoff stalls (`FLASH_503_CAPACITY_BACKOFF`) in `diagnose-session`.
  - **Hydrogen `403 TOS_VIOLATION` Anti-Burst Pacer, Turn-3 Cache Shield & Win11 `v2.7.0` Guard (`#200029`, `#199971`, `#200026`, `#200037`)**: `PreToolUse` (`HYDROGEN_ANTI_BURST_PACER`) passes same-turn parallel batches (`<= 200ms`) at `0ms` delay while smoothing `>= 4`-turn sequential `Hydrogen` bursts (`0.8s–1.4s` human cadence) to prevent false-positive `403 TOS_VIOLATION` suspensions; `PreInvocation` locks Turn-0 subagent prefixes + `<= 2`-turn `Scout` mega-batches (plus optional `safe-cache-project`) against `#200026` `Turn-3 +701 / cache=0` drops; and `doctor` warns against Windows 11 `Smart App Control Error 4551` on `Antigravity IDE v2.7.0` (`#200037`).
  - **Remote Mode Quota-Leak, Model-Less Startup Loading, Nov 15 Runtime & Context Guards (`#198819`, `#198689`, `#199301`, `#200467`, `#200632`, `#200619`)**: Blocks silent fast-tier -> Frontier billing in Remote Mode (`REMOTE_MODE_FLASH_QUOTA_LEAK_GUARD` across both `Hydrogen` and `Flash`); installs model-less `.agents/agents/*/agent.md` manifests for automatic Antigravity Desktop startup loading paired with SQLite `INHERIT_PARENT_BY_OMISSION` & upward Gemini-4 verification; warns against `Hydrogen Extra / xhigh` -> `3x Argon` weekly quota leaks (`#200467`); enforces single-line standalone `run_command` syntax without pipes, `2>&1`, `;`, `&&`, or inline `python -c` (`WINDOWS_TURBO_SHELL_HYGIENE` `#200632`); audits `.vscode/settings.json` `antigravity.autoAcceptOnChat` and transient Inline Diff LSP squiggles (`#200619`); blocks raw `transcript.jsonl` reads (`NATIVE_TRANSCRIPT_READ_FORBIDDEN`, paired with `diagnose-session --export-chat-bundle`); and detects `language_server.log` `WatchVersionControlState` bloat, `files.watcherExclude` gaps, and Windows `stdio` MCP pipe collisions.
  - **Antigravity `v2.38.0` / CLI `v1.5.25` / IDE `v2.10.0` Alignment, KV-Cache Compression, Fail-Closed `PreToolUse` Wrapper & Standalone Plugin `1.1.0` (`#1394`, `#209526`, `#2136`, `#209410`, `#209666`, `#2221`, `#2249`, `#2253`, `#2256`, `#2266`, `#2270`)**: Strips `HookSystemMessage.metadata` from `PreInvocation` `injectSteps` so Antigravity `v2.35.2–v2.38.0` / `agy` CLI `utils.ScrubInternalFields` (`#1394`/`#209526`) never panics; wraps [`pre_tool_safety.py`](https://github.com/rabee-elkholy/android-agent-harness/blob/main/agents/scripts/pre_tool_safety.py) in `BaseException` fail-closed guards that always exit `0` with explicit `{"decision": "deny"}` JSON (protecting against `CLI v1.5.25+` `PreToolUse` fail-open execution semantics); runs release-update checks strictly non-blocking (`update_notice(non_blocking=True)`) with detached background refresh; compresses always-on instructions by `40%+` (`GEMINI.md` pure delta `7.6 KB`, `harness-rules.md` `8.5 KB`, hard `<= 20 KB` per-file / `<= 28 KB` aggregate truncation gates in `doctor` and `validate_release.py`) with 5 KV-cache rules; extends `PreToolUse` coverage to `read_resource`, `list_resources`, `read_url_content`, `generate_image`, and `browser_.*` (blocking `file://`/percent-encoded engine & transcript leaks, nested protected output paths, secret uploads, and `/btw` mutations); hardens conditional skill wording against `<CONTEXT_SUMMARY>` compaction over-promotion (`#2253`); classifies & diagnoses `#209410`/`#209666` (`loadCodeAssist` `ineligible` loops), `#2221` (MCP elicitation under `always-proceed`), `#2270` (Linux PTY master early-close `SIGHUP`), `#2266` (`UseAICodeMendel` 0-tool MCP exposure), `#2256` (Orchestrator post-`exit_plan_mode` KV-cache bust), and `#2249` (headless `--mode=auto` pre-auth downgrade) in `diagnose-session`; and ships `scripts_dev/build_antigravity_plugin.py` for standalone **Agent Plugins `1.1.0`** bundles with automatic non-Android workspace pass-through and `$PLUGIN_DATA/state` isolation.

---

## Shared-Quota Hydrogen Orchestration & Frontier Quota Protection

The **Shared-Quota Optimal `Gemini 4 Hydrogen` Engine (`hydrogen-dynamic` / `hydrogen-dynamic-project`)** is the recommended `#1` project-wide routing policy, calibrated to Antigravity's single shared Gemini quota pool (`Carbon` & `Argon` weighted at `3.00x` = `$6/$30` effective vs `Hydrogen` at `1.00x` = `$1.50/$7.50`). Because Antigravity custom subagents only support `inherit | flash_lite | flash | pro`, all approved `IMPLEMENTING` edits execute directly inline on the warm Lead session (`INLINE_LEAD_DIRECT`, or via `Web-Relay` external offload), paired with `gemini-4-hydrogen-medium` / `gemini-4-hydrogen-high` specialist reviewers and zero `3x` `Argon` burn:

| Complexity Band | Automatic Task / Diff Trigger | Routed Execution & Reviewer Models (`hydrogen-dynamic`) | Shared-Pool Quota & Reasoning Profile |
| :--- | :--- | :--- | :--- |
| **Band 0: `TRIVIAL`** | `T0` docs, comments, or non-runtime text | **Warm-cache inline Lead edit (`INLINE_LEAD_DIRECT`)**; `0` subagent spawns | Zero cold subagent startup overhead in the shared Gemini pool |
| **Band 1: `SIMPLE`** | Single-module `T1–T2` tasks | **Warm-cache inline Lead edit (`INLINE_LEAD_DIRECT`)** + **`gemini-4-hydrogen-medium`** `Scout` & reviewers | `1.00x` shared-pool weight (`4x` cheaper than `Carbon`/`Argon`) |
| **Band 2: `COMPLEX`** | `BUG`, `>= 2` modules/phases, `T3/T4`, `COROUTINES`/`NETWORK`/`ROOM_SCHEMA`/`PUBLIC_API`, or `Round 2` | **Warm-cache inline Lead edit (`INLINE_LEAD_DIRECT`)** + **`gemini-4-hydrogen-high`** (`bug-test`, `security-perf`, `DEEP` roles) + **`gemini-4-hydrogen-medium`** (`Scout` + `NORMAL` `arch-regression`) | `1.00x` shared-pool weight; `Hydrogen High` scores `51` vs `Argon` `50` on AA Index |
| **Band 3: `CRITICAL` (`T5`)** | `T5` (`AUTH`, `BILLING`, `CRYPTO`, `SECURITY`, `SENSITIVE_DATA`) or `Round 3+` | **Warm-cache inline Lead edit (`INLINE_LEAD_DIRECT`)**; **all routed reviewers run `gemini-4-hydrogen-high`** | Zero `3.00x` `Argon` shared-pool penalty while preserving `51`-index reasoning across security/logic & architecture |

**Additional enforced subagent guardrails across all waves:**
- **Scale-Adaptive Step Budgets**: `harness-scout-agent` capped at **`24` calls/instance** (blocking built-in unpinned `research`/`explore` via `USE_HARNESS_SCOUT_AGENT`); specialists capped at **`24`**; reviewers default to **`12`** calls and scale automatically up to **`36` calls on final review** (and up to **`48` calls on phase-review**) on large multi-file diffs.
- **Post-Wave Anti-Reread Guard**: Native hooks block bloated `> 220`-line Lead re-reads on `> 350`-line files already digested by subagents and cap post-wave surgical Lead reads at **`<= 3`**. See [Reviewer Model Configuration](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/reviewer-models.md).
- **Opt-In Execution Mode Advisor (`execution-mode show|set`) & Large-Scale Stateless Web-Relay (`web-pack` / `web-apply`, `1–250` Files)**: Fresh repositories run locally in Antigravity (`normal`) by default with zero interruptions while surfacing non-blocking Web-Relay advisories (`~60%–85%` estimated quota savings, backed by **`-83.2%` Lead `Carbon` burn across `28` paired benchmark tasks**). Developers can opt into heavy-task prompting (`execution-mode set --choice ask-every-task`) or explicitly switch via `web-task`, `web-project`, `normal-task`, or `normal-project`. Recommends opening a **new external AI chat** for each new task (and staying in the same chat for follow-up batches or retries); packs `1–40` files into **one** single `.md` bundle and auto-shards `41–250` file refactors in Clean Architecture DAG order (`Batch 1/N` + `"status": "PARTIAL"` + `APPLIED_BATCH_NEXT_READY` auto-copy + multi-batch `staged-web-phases`); supports zero-flag `web-apply` via the `.agents/state/web-relay/inbox/merge.json` drop-zone; validates integrity with a full **Kotlin/Swift raw-string (`"""..."""`) and `${...}` template lexical brace scanner**; shields binary media/fonts while indexing `R.drawable.*`/`R.font.*`/`Res.drawable.*` IDs; allows surgical `hunks`; extracts JSON via `JSONDecoder.raw_decode`; preserves `plan_sha256` across `normal <-> web` switches, `task bridge`, and `task switch`; and keeps all-secret scopes and Git `CONFLICT` markers (`<<<<<<<`) safely local.

---

## Adaptive 6-Tier Risk Model & Android / KMP Protection

| Tier | Classification | Representative Surfaces | Enforced Verification Profile |
|---|---|---|---|
| **T0** | `TRIVIAL` | Markdown docs, code comments, non-runtime text | Fast structural / preflight check — zero AI reviewers, instant delivery |
| **T1** | `LOW_RISK` | `strings.xml`, colors, dimens, static XML resources | Bilingual/multi-locale string & plural parity + bounded compile verification |
| **T2** | `FEATURE` | `ViewModel`, `UseCase`, `Flow`/`suspend`, Compose/XML UI, `DataStore` | Module unit tests + lean `bug-test` V2 review (or `standard` 2-reviewer profile) + smart APK assemble (required for UI/Resources/Build/Device; skipped on pure logic covered by `unit_tests`) |
| **T3** | `SUBSYSTEM` | Multi-module contracts, Hilt/Koin DI graphs, Retrofit/Ktor networking | Cross-module architecture boundary review + transitive consumer compile/test gates |
| **T4** | `DATA_DEVICE` | Room / SQLDelight schemas & migrations, `ForegroundService`, Camera, Sensors | Split-file Room migration verifier + specialist V2 review + physical-device / Maestro proof |
| **T5** | `CRITICAL` | `Auth`, `Billing`, `Crypto`, `Keystore`, permissions, sensitive user data | Full specialist V2 roster + Lead-authored implementation + explicit sensitive sign-off |

### Native Android, Jetpack Compose `A2UI 1.0` & Kotlin Multiplatform (`KMM / KMP`) Guards
- **KMP Source-Set, Compose Multiplatform Purity & Xcode Purity**: Indexes `commonMain`, `androidMain`, `iosMain`, `:composeApp`, `:shared`, and `.swift`; resolves Gradle `projects.*` type-safe accessors; blocks `android.*`, Android Compose UI (`LocalContext`, `res.*Resource`), and classic JVM APIs (`java.time.*`, `UUID`, `Thread.sleep`) inside `commonMain`; verifies `expect` / `actual` pairing; skips Apple-only KMP targets cleanly on Linux/Windows; and filters non-Gradle Xcode `SwiftUI` folders from Gradle task resolution.
- **Jetpack Compose `A2UI 1.0`, Pure-Code File Size & Android 14–16 Static Gate (`fast_kt_lint.py` / `exported_component_guard.py`)**: Catches uncollected `A2UI` `outboundEvents` (silent white-box bug), `material3-a2ui` vs stable Compose BOM conflicts, `catalogId` mismatches, Android 14+ `FOREGROUND_SERVICE` without `FOREGROUND_SERVICE_<TYPE>` permissions, missing `PendingIntent` immutability flags, swallowed `CancellationException`s, `Fragment` `_binding` leaks, missing `@Preview`s, cleartext `http://` URLs, `UI -> DAO` bypasses, newly created monolithic Kotlin files (`<= 450` pure code lines target / `> 650` `[GOD_FILE]` hard cap for new files only — KDoc, comments, and blank lines excluded; edits to legacy files emit non-blocking advisories only), plus non-blocking `[RELEASE-ADVISORY]` (unannotated Gson DTOs under R8) and `[STATE-ADVISORY]` (user-input `remember`) checks in `< 35 ms` at `0` tokens.
- **Mixed Legacy & Modern Coexistence**: Resolves architecture rules per module (`Java + XML + MVP` beside `Kotlin + Compose + MVI`) without forcing unapproved migrations.

---

## 16 Zero-Hop Domain & Lifecycle Skills

Instead of stuffing static rules into every prompt, `skill_router.py` attaches specialized domain skills on demand based on the active task's classified surfaces:

| Category | Auto-Routed Domain Skills (`.agents/skills/*/SKILL.md`) |
|---|---|
| **Core, Delivery & Feature Flow** | `android-harness` (lifecycle kernel) · `deliver` (`task ship` & snapshot delivery) · `new-feature` (Clean Architecture / KMP scaffolding) · `efficient-context` (AST graph, `--since` deltas & `symbol` surgery) · `brainstorming` (pre-plan trade-offs) |
| **UI, Compose & Coroutines** | `compose-inspector` (state hoisting, stability & `@Preview` parity) · `android-ui-diagnostics` (`android-ui`, RTL & viewport bounds) · `kotlin-coroutines-expert` (structured concurrency & `Flow` safety) |
| **Security, Build & Quality** | `android-security-billing` (`Keystore`, Play Billing, OAuth & Manifest hardening) · `gradle-build-optimizer` (daemon lock, caching & KMP targets) · `test-driven-development` (`RED -> GREEN` & JUnit assertions) · `systematic-debugging` (`debug` probes & crash root-cause) |
| **Device QA, Web-Relay, Git & PM** | `phone-e2e` (live ADB / Maestro hardware walkthroughs) · `web-relay` (`web-pack` / `web-apply` external AI quota offload) · `git-pr-automator` (Conventional Commits & PR summaries) · `pm-tracker` (multi-provider MCP ticket sync & QA reports) |

- **Unified Zero-Hop Skill Architecture**: Deprecated `.agents/workflows/*.md` playbooks have been consolidated into `16` versioned, self-contained Zero-Hop skills (`<= 24 KB`, explicit `Don't use for...` negative triggers) with bounded `<12 KB` modular command references; `lifecycle.py update` and `repair.py` automatically prune unmodified retired Harness workflows and `.md.bak` backups while preserving both custom developer workflows and developer-edited legacy files.

---

## Persistent Project Knowledge (`.agents/project-context/`)

```text
1. Live Source Code & AST Graph   (Highest authority — current working tree & build topology)
             ↓
2. Generated Project Facts        (.agents/project-context/project-facts.json + architecture/ui/persistence/conventions.md)
             ↓
3. Team Notes & Scoped Rules      (project-notes.md + cryptographically bound developer-instructions.json across 7/7 surfaces)
             ↓
4. Baseline Android Guidance      (Lowest authority — never overrides repository evidence)
```

```bash
# Persist an idempotent domain rule in .agents/project-context/project-notes.md:
python .agents/harness.py context note \
  --section "Domain Conventions & Context" \
  "Never subtract 500 kcal when weightGoal is empty on STEPS users; default to maintenance calories."

# Bind a scoped architectural requirement in developer-instructions.json (supports --supersedes <id>):
python .agents/harness.py context instruct \
  "Preserve the callback bridge in payments; do not migrate to Flow unless explicitly requested." \
  --scope "MODULE::payments" \
  --strength REQUIREMENT \
  --source conversation \
  --proof-reference "Keep payments callback bridge"

# Audit notes, instructions, and facts against live paths/modules for stale drift:
python .agents/harness.py context drift-report --json
```

---

## Capability-Detected Android Ecosystem Bridges & AST Symbol Surgery

Unconfigured tools add **`0 ms`** runtime overhead; detected project capabilities activate snapshot-bound verification automatically:

- **Pure-Stdlib AST Symbol Surgery (`Kotlin`, `Java`, `Swift`)**: Outline, read, and replace individual declarations inside `800`-line files (`python .agents/harness.py symbol <outline|read|replace-body|insert-after>`) with `--expected-sha256` optimistic locking and whole-file brace-balance verification.
- **Tracked Temporary Diagnostic Probes (`debug`)**: Inject tracked runtime logs during root-cause investigation (`python .agents/harness.py debug <add|status|strip>`); `prepare-verification` fails closed (`assert_clean`) if any temporary probe remains unstripped.
- **Live Android Device Inspection & UI Diagnostics (`android-inspect` & `android-ui`)**: Structured read-only `logcat` crash/ANR extraction, `dumpsys` activity/package/permission inspection, and Compose/XML hierarchy rendering (`android-ui <list|render|hub>`).
- **Maestro Physical-Device Bridge & Exporter (`maestro`)**: Executes `.maestro/*.yaml` against the bound physical device, blocks destructive `clearState` / `uninstallApp` commands unless `--allow-clear-state` is granted, and exports passing `phone_e2e` runs into `.maestro/<task_id>.yaml` regression suites.
- **Roborazzi Headless `.uitree.json` Viewport & RTL Gate (`roborazzi`)**: Audits Compose `.uitree.json` sidecars on the JVM for `HORIZONTAL_VIEWPORT_CLIP` (catching Arabic RTL overflow), `ZERO_DIMENSION_NODE`, and `CLICKABLE_SIBLING_COLLISION`.
- **Verifiable Acceptance Contracts & Auto-Replayable Device Journeys (`journey` & `bind-evidence`)**: Attach `--verification-contract` JSON definitions to bind required criteria to exact passing JUnit cases (`task bind-evidence --case "Class#method"`), inspect `task coverage --json`, and replay bounded (`<=40` steps / `<=120s`) post-install device walkthroughs (`device validate-automatically`) with `secret_env` credential protection. See [Verification Value & Journeys](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/verification-value.md).
- **Diff-Scoped Static Health, Local Telemetry & Zero-PII Forensics (`health`, `task metrics`, `diagnose-session`, `report-issue`)**: Filters Detekt / Android Lint `*.sarif` and Gradle `build-health-report.json` strictly to task-touched files, checks post-E2E `LeakCanary` heap dumps, records opt-in zero-content command timings (`HARNESS_LOCAL_METRICS=1` -> `task metrics --json`), diagnoses hook/token stalls (plus `--export-chat-bundle` `.zip` packaging without reading `transcript.jsonl`), and prepares consent-first Zero-PII incident bundles (`report-issue`).
- **Universal Zero-Config PM MCP & Self-Healing (`pm` & `task heal`)**: Governs **Zoho Sprints**, **Zoho Projects**, **Jira**, **Linear**, **GitHub Projects**, **ClickUp**, **Asana**, **Monday.com**, and **Trello** with `pm authorize` previews, protected Bug descriptions, 5-section RTL/LTR QA handoff reports (`pm prepare-report`), and 1-command state recovery (`task heal --prepare-fresh-run`).

---

## Antigravity-First Host Model & Standard `AGENTS.md` Compatibility

Android Agent Harness is purpose-built and battle-tested daily for **Google Antigravity** (`Tier 1 — Official & Hard-Enforced`), while providing a clean standard `AGENTS.md` CLI fallback without maintaining fragile editor-specific workarounds across a dozen untested IDEs:

| Tier & Target | Installed Assets | Enforcement & Review Guarantees |
|---|---|---|
| **Tier 1: Google Antigravity** *(Official Primary Target — Battle-Tested)* | `GEMINI.md`, `AGENTS.md`, `.agents/hooks.json` (`PreToolUse`, `PostToolUse`, `PreInvocation`), `.agents/agents/*/agent.md` (`7` pre-installed subagents), modular rules (`<20 KB` ceiling), `16` Zero-Hop skills | **`HARD_ENFORCED`** native hooks + trusted transcript `HARNESS_REVIEW_RESULT_V2` + `SHA-256` final snapshot verifier |
| **Tier 2: Standard `AGENTS.md` CLI Fallback** *(Best-Effort Compatibility)* | `AGENTS.md` + `.agents/harness.py` deterministic CLI gates (legacy host templates preserved for existing setups) | **`RULE_ENFORCED`** via `AGENTS.md` + downstream `SHA-256` CLI & final snapshot verifier |

See [AI Tool Support Matrix](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/tool-support.md) and [Cross-Host Continuation](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/host-continuation.md).

---

## Essential CLI Reference

| Goal | Command |
|---|---|
| **Check installation & 13-dimension health** | `python .agents/harness.py doctor [--install-check] [--json]` |
| **Explore module/feature symbol graph** | `python .agents/harness.py graph --feature <name> --json` |
| **Resolve target file/symbol AST context** | `python .agents/harness.py task-context --file <path> [--since <digest>] --json` |
| **Inspect Hybrid model delegation plan** | `python .agents/harness.py delegate-plan [--task-id <id>] --json` |
| **Check active task deterministic next step** | `python .agents/harness.py task status --task-id <id> --next` |
| **Run full deterministic gate sequence / ship** | `python .agents/harness.py <verify-steps \| task ship> --task-id <id> --host antigravity` |
| **One-shot delivery closing & reconciliation** | `python .agents/harness.py task <deliver --accept-committed --source conversation --proof-reference "..." \| reconcile-delivery>` |
| **Fast single-class TDD & Fail-Fast tests** | `python .agents/harness.py test [--capture-red] [--tests <ClassOrMethod>] [--impacted]` |
| **Multi-root Companion Workspaces (Backend/Server)** | `python .agents/harness.py workspace <list \| add <path> --source conversation --proof-reference "..." \| remove <path>>` |
| **Surgical AST symbol outline / replacement** | `python .agents/harness.py symbol <outline\|read\|replace-body\|insert-after> ...` |
| **Inject / strip tracked debug probes** | `python .agents/harness.py debug <add\|status\|strip> [--task-id <id>]` |
| **Live Android device & UI diagnostics** | `python .agents/harness.py <android-inspect \| android-ui> ...` |
| **Manage persistent repo notes & rules** | `python .agents/harness.py context <note\|instruct\|drift-report> ...` |
| **Bind acceptance criteria & check metrics** | `python .agents/harness.py task <coverage\|bind-evidence\|metrics> --task-id <id>` |
| **Bridge context or switch host mid-task** | `python .agents/harness.py task <bridge \| continue --host claude --source-stopped>` |
| **View or switch execution mode (`Normal` / `Web`)** | `python .agents/harness.py execution-mode <show \| set --choice normal-project --source conversation --proof-reference "...">` |
| **Optional external AI manual quota relay** | `python .agents/harness.py <web-pack [--dirty] --prompt "..." \| web-apply [--dry-run]>` |
| **Ingest parallel V2 reviews in 1 turn** | `python .agents/harness.py <review\|phase-review> complete-all --task <id>` |
| **Run physical-device / Maestro / UI gates** | `python .agents/harness.py <device install-start \| maestro run \| roborazzi verify>` |
| **Self-heal state, forensics & Zero-PII issue** | `python .agents/harness.py <task heal --task-id <id> \| diagnose-session \| report-issue>` |

---

## Clear Boundaries: What It Is & What It Isn't

| Best Fit For | Not Intended To Be |
|---|---|
| Production Android & KMM/KMP teams shipping daily with AI agents | A replacement for Android Studio, Gradle, or physical-device QA |
| Multi-module, mixed legacy/modern codebases (`Java` + `Kotlin`, `XML` + `Compose`, `Swift`) | An autonomous `"no-human-in-the-loop"` auto-committer (`GIT_POLICY = never`) |
| Apps with `Room`, `Auth`, `Billing`, permissions, `ForegroundService`, or RTL localization | An OS kernel sandbox (hooks enforce boundaries at the AI host tool layer) |
| Engineers who want high-speed AI execution **without** surrendering architectural rigor | Necessary for 50-line throwaway prototypes or one-off snippets |

---

## Repository Architecture & CI Validation

```text
agents/
├── harness.py             # Fast ~18 ms in-process CLI router & 37-command dispatcher
├── rules/                 # Canonical English behavioral kernel (compressed Turn-0 budget)
├── scripts/               # Modular Python 3.10–3.14 stdlib governance, AST graph, gates & doctor
├── skills/                # 16 self-contained Zero-Hop domain & lifecycle skills
├── subagents/             # 7 isolated V2 reviewer, specialist & Scout templates
└── tool-adapters/         # Antigravity delta (GEMINI.md + gemini-runtime) & AGENTS.md templates
```

- **Cross-Platform CI Matrix**: Validated across **Ubuntu 24.04**, **Windows Server 2025**, and **macOS 15** on **Python 3.10–3.14**, running `38` deterministic selftest suites (`75` parallel processes via `python harness_cli.py selftest`), wheel packaging lifecycle smoke checks, `257`-file `SHA-256` release checksum verification, and adversarial hook/security tests.
- **Contributing**: Runtime code uses **Python standard library only** (`0` third-party runtime dependencies) and preserves all approval, nonce, and snapshot-binding invariants. See [CONTRIBUTING.md](https://github.com/rabee-elkholy/android-agent-harness/blob/main/CONTRIBUTING.md) and [SECURITY.md](https://github.com/rabee-elkholy/android-agent-harness/blob/main/SECURITY.md).

---

## FAQ

<details>
<summary><b>1. Does this make the AI agent fully autonomous or allow it to run git commit / push?</b></summary>
<br />
No. Android Agent Harness is strictly <b>approval-first</b> and enforces <b>Human Git Authority</b>. The agent must obtain explicit developer approval on the plan before mutating source files, and client installations leave <code>git commit</code>, <code>branch</code>, <code>merge</code>, <code>rebase</code>, and <code>push</code> exclusively to the developer.
</details>

<details>
<summary><b>2. Does every task spawn multiple AI reviewers or require a connected phone?</b></summary>
<br />
No. The 6-tier risk engine routes verification from the classified final diff: <code>T0</code> docs and <code>T1</code> resource tweaks skip AI reviewer subagents completely, isolated <code>&lt;=25</code>-line private Kotlin edits consolidate to a single logic/test reviewer, and physical-device verification runs only when device/UI/Room surfaces warrant it (or when requested).
</details>

<details>
<summary><b>3. Does it work with KMM / KMP (Kotlin Multiplatform) and mixed legacy Java + XML projects?</b></summary>
<br />
Yes. It indexes <code>Kotlin</code>, <code>Java</code>, <code>XML</code>, and iOS <code>Swift</code> across <code>commonMain</code>, <code>androidMain</code>, <code>iosMain</code>, <code>:shared</code>, and <code>:composeApp</code>, enforces <code>commonMain</code> platform purity and <code>expect</code>/<code>actual</code> pairing, skips Apple-only KMP targets cleanly on Linux/Windows hosts, and preserves local module architectures (<code>MVP</code>, <code>MVVM</code>, <code>MVI</code>) without forcing migrations.
</details>

<details>
<summary><b>4. How does Shared-Quota Optimal Hydrogen routing (hydrogen-dynamic) minimize Antigravity Gemini pool burn?</b></summary>
<br>
Inside Antigravity, all Gemini models share one <code>/usage</code> quota pool where <code>Carbon</code> and <code>Argon</code> draw at a <code>3.00x</code> multiplier (<code>$6/$30</code> effective per 1M tokens) while <code>Gemini 4 Hydrogen</code> draws at <code>1.00x</code> (<code>$1.50/$7.50</code> — <code>4x</code> cheaper per token) and scores <code>51</code> at <code>High</code> vs <code>50</code> on <code>Argon</code>. Under <code>hydrogen-dynamic-project</code>, small <code>1–3</code> file slices run inline on the warm Lead cache (<code>TRIVIAL_INLINE_LEAD</code>) to skip the <code>~12.4K</code>-token cold subagent startup tax, <code>4+</code>-file <code>Worker</code> slices start on <code>gemini-4-hydrogen-high</code> from Wave 1 (eliminating wasted <code>Medium</code> retry waves), and <code>COMPLEX</code> / <code>T5_CRITICAL</code> reviews cap at <code>gemini-4-hydrogen-high</code> with <b>zero <code>3x Argon</code> subagent burn</b> (with <code>Web-Relay</code> and <code>Claude 5.5</code> available to offload tokens outside the Antigravity Gemini pool altogether).
</details>

<details>
<summary><b>5. Can I keep multiple tasks open in the same worktree without committing first?</b></summary>
<br />
Yes — up to <b>three live tasks</b> may share a single worktree simultaneously as long as their planned file sets are disjoint. Switch active tasks with <code>python .agents/harness.py task switch --task-id &lt;id&gt;</code>, combine pre-approval drafts with <code>task merge</code>, and finalize individual developer commits via <code>task reconcile-delivery --task-id &lt;id&gt;</code>.
</details>

<details>
<summary><b>6. What happens if managed files under .agents/ are accidentally edited, or if I want to uninstall cleanly?</b></summary>
<br />
Run <code>python .agents/harness.py doctor</code> to diagnose any drift across all 13 health dimensions, <code>python ~/.android-harness/kit/harness_cli.py repair --repo /path/to/app</code> to restore checksum-verified engine files and subagent manifests, or <code>harness_cli.py uninstall --repo /path/to/app</code> to remove harness-managed files cleanly without touching your application code.
</details>

<details>
<summary><b>7. How do I choose or switch between Normal Mode (Antigravity) and Web-Relay Mode mid-task or across chats?</b></summary>
<br />
Fresh repositories run locally in Antigravity (<code>normal</code>) by default with zero interruptions while surfacing non-blocking Web-Relay advisories on heavy tasks. To opt into heavy-task prompts (with estimated quota savings <code>~60%–85%</code>) or switch modes at any point, run <code>python .agents/harness.py execution-mode set --choice &lt;ask-every-task|web-task|web-project|normal-task|normal-project&gt; --source conversation --proof-reference &quot;...&quot;</code>. Mid-task switches preserve <code>plan_sha256</code> approval, <code>task bridge</code> carries active mode state into fresh chats, and Git merge conflicts automatically run locally without altering your saved project preference.
</details>

<details>
<summary><b>8. Can I open my Android app and Backend/Server repo together in one multi-root Antigravity workspace?</b></summary>
<br />
Yes. Register the sibling backend/server directory once with <code>python .agents/harness.py workspace add /path/to/backend --source conversation --proof-reference &quot;Allow backend companion folder&quot;</code> (stored in tamper-evident, update-preserved <code>.agents/project-context/companion-workspaces.json</code>). Files, searches, edits, and non-destructive dev/server commands scoped to that companion workspace pass through smoothly in the same chat, while the primary Android repository stays 100% governed and OS secrets, companion <code>.git/</code>, reviewer writes, and cross-repo smuggling remain strictly blocked.
</details>

---

## Documentation Hub

- [Quickstart Guide](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/quickstart.md) · [Install or Update Prompt](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/install-or-update-prompt.md) · [Setup Wizard Reference](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/setup-wizard.md)
- [Architecture Reference](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/architecture.md) · [Workflow Guide](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/workflows.md) · [Efficient Task Context](https://github.com/rabee-elkholy/android-agent-harness/blob/main/agents/skills/efficient-context/SKILL.md)
- [Reviewer Model Configuration](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/reviewer-models.md) · [Verification Value & Journeys](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/verification-value.md) · [PM MCP Integrations](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/workflows/pm-integrations.md)
- [Compatibility Matrix](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/compatibility-matrix.md) · [AI Tool Support (`15` Hosts)](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/tool-support.md) · [Cross-Host Continuation](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/host-continuation.md)
- [Threat Model](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/threat-model.md) · [Restore & Clean Uninstall](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/restore.md) · [v1.3.5 Benchmarks & A/B Suite](https://github.com/rabee-elkholy/android-agent-harness/blob/main/docs/benchmark/ab-comparison-v1.3.5.md)

---

## License

MIT License. See [LICENSE](https://github.com/rabee-elkholy/android-agent-harness/blob/main/LICENSE).
