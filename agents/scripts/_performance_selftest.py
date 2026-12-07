"""Informational performance benchmark plus deterministic v2 scalability checks.

Wall-clock timing is informational only; assertions enforce deterministic
accuracy and empty-diff fast-path behavior across large Android fixtures.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _repo_files import changed_paths  # noqa: E402
import pre_tool_safety as pts  # noqa: E402
import preflight_check  # noqa: E402


def _git(repo: Path, *args: str) -> None:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, check=False)
    if proc.returncode:
        raise RuntimeError(proc.stderr.decode(errors="replace"))


def main() -> int:
    count = int(os.environ.get("HARNESS_BENCH_FILES", "1000"))
    kwargs = {"ignore_cleanup_errors": True} if sys.version_info >= (3, 10) else {}
    with tempfile.TemporaryDirectory(**kwargs) as temp:
        repo = Path(temp)
        _git(repo, "init", "-q")
        _git(repo, "config", "user.name", "Harness Benchmark")
        _git(repo, "config", "user.email", "benchmark@example.invalid")
        (repo / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
        source = repo / "app" / "src" / "main" / "kotlin" / "bench"
        source.mkdir(parents=True)
        for index in range(count):
            (source / f"F{index:06d}.kt").write_text(f"internal const val F{index:06d} = {index}\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", "fixture")

        # 1. Clean-tree diff & empty-diff preflight fast path
        t0 = time.perf_counter()
        rel_clean = changed_paths(repo=repo)
        changed_ms = (time.perf_counter() - t0) * 1000.0
        if rel_clean:
            raise AssertionError(f"Expected empty changed_paths on clean tree, got {rel_clean[:5]}")

        t1 = time.perf_counter()
        pf_clean = preflight_check.run_checks(repo, verbose=False)
        preflight_empty_ms = (time.perf_counter() - t1) * 1000.0
        if not pf_clean.get("empty_diff") or pf_clean.get("exit_code") != 0:
            raise AssertionError(f"Expected clean empty-diff pass, got {pf_clean}")

        # 2. Stateless PreToolUse hook evaluation throughput
        sample_payloads = [
            {"tool_name": "read_file", "tool_input": {"path": "app/src/main/kotlin/bench/F000000.kt"}},
            {"tool_name": "write_to_file", "tool_input": {"TargetFile": "app/src/main/kotlin/bench/F000000.kt", "CodeContent": "val x = 1\n"}},
            {"tool_name": "mcp_linear_create_issue", "tool_input": {"title": "Story 1", "description": "Fast batch"}},
            {"tool_name": "run_command", "tool_input": {"CommandLine": "python .agents/harness.py check > /tmp/out.txt"}},
            {"tool_name": "write_to_file", "tool_input": {"TargetFile": ".agents/hooks.json", "CodeContent": "{}"}},
        ]
        expected_decisions = ["ALLOW", "ALLOW", "ALLOW", "ALLOW", "BLOCK"]
        iterations = 200
        t2 = time.perf_counter()
        for i in range(iterations):
            idx = i % len(sample_payloads)
            res = pts.evaluate_payload(sample_payloads[idx], cwd=repo)
            if res["decision"] != expected_decisions[idx]:
                raise AssertionError(f"Unexpected decision for sample {idx}: {res}")
        eval_avg_ms = ((time.perf_counter() - t2) / iterations) * 1000.0

        print(f"repo_files={count} changed_paths_ms={changed_ms:.2f}")
        print(f"preflight_empty_diff_ms={preflight_empty_ms:.2f}")
        print(f"safety_eval_avg_ms={eval_avg_ms:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
