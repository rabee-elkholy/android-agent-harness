"""Android Agent Harness System Diagnostic & Health Check Engine.

Comprehensive 13-Dimension diagnostic suite inspecting every layer of the
installed harness: Host & Environment, File Structure, Subagent Roster,
Product Configuration, Template Leakage, Domain Skills & Workflows, Multi-IDE
Adapters, Safety Hooks & State Locking, Live Process Streaming, Preflight
Pipeline, Project Tracker & PM Security, and Connected Android Devices.

Usage:
    python .agents/scripts/harness_doctor.py
    python .agents/scripts/harness_doctor.py --json
    python .agents/scripts/harness_doctor.py --device
    python .agents/scripts/harness_doctor.py --repo /path/to/app
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _live_process import enable_line_buffered_stdio  # noqa: E402
from _repo_files import REPO  # noqa: E402
from doctor.engine import AGENTS_DIR, HarnessDoctor  # noqa: E402
from doctor.models import (  # noqa: E402
    CORE_REFERENCES,
    CORE_SCRIPTS,
    CORE_SUBAGENTS,
    CORE_SKILLS,
    CORE_WORKFLOWS,
    RETIRED_HARNESS_WORKFLOWS,
    KNOWN_DOMAINS,
    CheckResult,
)

enable_line_buffered_stdio()

__all__ = [
    "AGENTS_DIR",
    "CORE_SUBAGENTS",
    "CORE_SCRIPTS",
    "CORE_SKILLS",
    "CORE_WORKFLOWS",
    "RETIRED_HARNESS_WORKFLOWS",
    "CORE_REFERENCES",
    "KNOWN_DOMAINS",
    "CheckResult",
    "HarnessDoctor",
    "print_report",
    "main",
]


def print_report(results: list[CheckResult], already_streamed: bool = False) -> int:
    if not already_streamed:
        print("==================================================", flush=True)
        print("  Android Agent Harness: 13-Dimension Diagnostic Report", flush=True)
        print("==================================================", flush=True)

        current_cat = ""
        for r in results:
            if r.category != current_cat:
                current_cat = r.category
                print(f"\n[*] {current_cat}", flush=True)

            badge = f"[{r.status}]"
            print(f"  {badge:<6} {r.name}: {r.message}", flush=True)
            if r.details:
                for d in r.details:
                    print(f"         - {d}", flush=True)

    pass_count = sum(1 for r in results if r.status == "PASS")
    warn_count = sum(1 for r in results if r.status == "WARN")
    fail_count = sum(1 for r in results if r.status == "FAIL")

    print("\n==================================================", flush=True)
    print(f"  Diagnostic Summary: {pass_count} Passed, {warn_count} Warnings, {fail_count} Failures", flush=True)
    print("==================================================", flush=True)

    if fail_count == 0:
        print("\n[SUCCESS] All core systems operational. Harness is 100% healthy and ready for active delivery.", flush=True)
        return 0
    else:
        print(f"\n[FAIL] {fail_count} critical failure(s) detected. Please remediate the issues above.", flush=True)
        return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Android Agent Harness 13-Dimension Diagnostic Engine")
    parser.add_argument("--repo", default=str(REPO), help="Path to Android project root")
    parser.add_argument("--json", action="store_true", help="Output machine-readable JSON report")
    parser.add_argument("--device", action="store_true", help="Include connected ADB device diagnostics")
    parser.add_argument("--no-selftest", action="store_true", help="Skip re-running full hook selftest suite")
    parser.add_argument("--install-check", action="store_true", help="Run a fast post-install structural check")
    parser.add_argument("--quirks", action="store_true", help="List isolated Antigravity/Windows platform quirks and their active/disabled status")
    parser.add_argument("--inspect-file", help="Inspect one exact engine Python file relative to the engine root")
    parser.add_argument("--inspection-reason", choices=("unexpected_failure", "contract_violation", "doctor_issue", "developer_request"))
    parser.add_argument("--reference", help="Concrete failed-command/Doctor output or developer request for inspection")
    parser.add_argument("--inspect-start-line", type=int, default=1)
    parser.add_argument("--inspect-lines", type=int, default=120, help="Source excerpt length (1-200 lines)")
    args = parser.parse_args(argv)

    repo_path = Path(args.repo).resolve()
    if args.quirks:
        from platform_quirks import main as quirks_main
        q_argv = ["--repo", str(repo_path)] + (["--json"] if args.json else [])
        return quirks_main(q_argv)
    if args.inspect_file:
        if not args.inspection_reason or not str(args.reference or "").strip():
            parser.error("engine inspection needs --inspection-reason and --reference; ordinary gate FAIL is not permission to browse the engine")
        if not 1 <= args.inspect_lines <= 200 or args.inspect_start_line < 1:
            parser.error("engine inspection requires a positive start line and 1-200 lines")
        engine = HarnessDoctor(repo_path, run_selftest=False).agents_dir.resolve()
        try:
            raw = Path(args.inspect_file.replace("\\", "/"))
            target = (engine / raw).resolve()
            relative = target.relative_to(engine)
            if raw.is_absolute() or target.suffix != ".py" or not target.is_file() or not (
                    relative.parts[0] in {"scripts", "mcp"} or relative.as_posix() == "harness.py"):
                raise ValueError("expected one engine-relative Python source file")
            if target.stat().st_size > 512 * 1024:
                raise ValueError("engine source exceeds the 512 KiB inspection limit")
            lines = target.read_text(encoding="utf-8").splitlines()
            start = args.inspect_start_line - 1
            if start >= len(lines):
                raise ValueError("start line exceeds source length")
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        print(json.dumps({"status": "DIAGNOSTIC_ONLY", "file": relative.as_posix(),
            "inspection_reason": args.inspection_reason, "total_lines": len(lines),
            "lines": [f"{index + 1}: {line}" for index, line in enumerate(lines[start:start + args.inspect_lines], start)]}))
        return 0
    if args.inspection_reason or args.reference or args.inspect_start_line != 1 or args.inspect_lines != 120:
        parser.error("inspection arguments require --inspect-file")
    live_stream = not args.json
    doctor = HarnessDoctor(repo_path, check_device=args.device, run_selftest=not args.no_selftest, live_stream=live_stream)
    results = doctor.run_install_check() if args.install_check else doctor.run_all()

    if args.json:
        version_file = doctor.agents_dir / "VERSION"
        report_data = {
            "engine_path": str(doctor.agents_dir.resolve()),
            "engine_version": version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else "unknown",
            "config_path": str((doctor.agents_dir / "scripts" / "_product.py").resolve()),
            "repository": str(repo_path),
            "passed": sum(1 for r in results if r.status == "PASS"),
            "warnings": sum(1 for r in results if r.status == "WARN"),
            "failures": sum(1 for r in results if r.status == "FAIL"),
            "checks": [asdict(r) for r in results],
        }
        print(json.dumps(report_data, indent=2), flush=True)
        return 0 if report_data["failures"] == 0 else 1

    return print_report(results, already_streamed=live_stream)


if __name__ == "__main__":
    sys.exit(main())
