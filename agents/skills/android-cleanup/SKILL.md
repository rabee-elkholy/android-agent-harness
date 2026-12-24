---
name: android-cleanup
description: On-demand bounded Android/KMP technical-debt and AI-slop cleanup workflow driven by the 0-token `harness.py health score` remediation queue. Load ONLY when the developer explicitly asks to clean up, deslop, or reduce tech debt in a module or feature (e.g., `/android-cleanup`, "clean up module X", "deslop feature Y"). Never load during routine feature or bugfix tasks.
version: 2.0.0
kernel-major: 2
disable-slash-command: false
---

# Android & KMP Bounded Cleanup (Zero-Token Score Driven)

Reduces structural AI slop (God-files, dead private code, commented-out blocks, duplicate helper bodies, performance/architecture drift) in small, behavior-preserving batches without runaway PRs or test weakening.

## Non-Negotiable Safety Guardrails

1. **Scope Lock (One Module / Feature Only):** Never run an unbounded repository-wide refactor. Require a concrete `--module <module-or-dir>` scope (e.g., `:feature:workout` or `app/src/main/kotlin/com/app/workout`). If the user did not specify one, run `python .agents/harness.py health score --top 5` first and ask which module/feature to target.
2. **Max-3 Items Per Pass:** Fix at most **3** items from the impact-sorted queue per pass. Stop and report before starting another batch.
3. **Zero Behavior Changes & Zero Test Weakening:** Every refactor must preserve existing behavior. Never delete tests, add `@Ignore`/`@Disabled`, reduce assertions, or modify lint/snapshot baselines (`harness.py check` enforces `test_tampering_guard` automatically).
4. **2-Strike Escalation:** If an item fails `check` or `test --impacted` twice after attempted fixes, revert that item's edit cleanly and report it as a manual follow-up instead of spiraling.

---

## 6-Step Bounded Cleanup Protocol

### Step 1 — Capture Baseline Score & Top-3 Queue (0 Tokens)

```bash
python .agents/harness.py health score --module <target> --top 3 --record --json
```

Record:
- `overall_score` (before)
- `dimensions` breakdown
- Exact `queue[:3]` entries (`rank`, `rule`, `file`, `line`, `estimated_gain`)

If `queue` is empty or `overall_score >= 98.0`, report that the target scope is already clean and stop.

### Step 2 — Inspect Callers & Blast Radius Before Editing

For each selected item (one at a time):
- Run `python .agents/harness.py graph --find <SymbolName>` to verify upstream callers and downstream consumers before moving, extracting, or deleting any symbol.
- For large files (`> 350` lines), inspect structure with `python .agents/harness.py symbol outline --file <path>` before reading targeted slices.

### Step 3 — Apply Behavior-Preserving Cleanup (1–3 Items Max)

Match the remediation to the queue rule:
- **`GOD_FILE` / `OVERSIZED_FILE`**: Split along cohesive responsibilities (e.g., extract screen sections, dialog/sheet components, state mappers, or preview helpers into sibling files in the same package; keep public entry-point signatures identical).
- **`DUPLICATE_FUNCTION_BODY`**: Extract a single shared helper/extension in the nearest common package (`Rule of 3` / exact-duplicate consolidation) and update both call sites.
- **`UNUSED_PRIVATE_VAL` / `UNUSED_PRIVATE_FUNCTION` / `UNUSED_PRIVATE_CLASS` / `DEAD_CODE_WORKAROUND`**: Confirm zero references (including string templates and reflection/annotations) and remove cleanly.
- **`COMMENTED_OUT_CODE`**: Delete stale commented-out code blocks (Git preserves history).
- **`PERF_GUARD` / `ARCHITECTURE_DRIFT` / `KMP_COMMON_MAIN_PURITY`**: Apply the targeted fix without expanding scope to unrelated screens.

### Step 4 — Verify Static Gates & Impacted Unit Tests (0 Tokens)

Run after completing the batch (or after each risky split):

```bash
python .agents/harness.py check --strict-slop
python .agents/harness.py test --impacted
```

- `check --strict-slop` enforces `fast_kt_lint`, `test_tampering_guard`, `slop_guard`, `room_guard`, `architecture_drift`, `perf_guard`, and `custom-lint-rules.json`.
- If Compose UI files were split or changed, render affected `@Preview` PNGs via `android-ui` to confirm visual parity.

### Step 5 — Re-Score & Record Delta (0 Tokens)

```bash
python .agents/harness.py health score --module <target> --top 3 --record --json
```

Verify that `overall_score` improved (`delta_vs_previous > 0`) and that none of the fixed items remain in `queue`.

### Step 6 — Concise Cleanup Report & Hard Stop

Present a short summary table and stop:
- **Scope:** `<target>`
- **Health Score:** `<before> -> <after> (+<delta>)`
- **Resolved Items (max 3):** `file:line` + `rule` + what changed
- **Verification:** Fresh exit-0 `check --strict-slop` and `test --impacted`
- **Next Queue Preview:** Top remaining item (ask the developer before starting another batch)
