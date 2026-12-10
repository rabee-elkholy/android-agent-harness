"""Standalone deterministic diagnostic script for Android Agent Harness v2."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
AGENTS_DIR = SCRIPTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

from _repo_files import REPO, matching_adb_serials  # noqa: E402
from harness_shared.commands import split_command  # noqa: E402


def _resolve_kit_root(repo: Path) -> tuple[Path, bool]:
    """Return (kit_root, is_kit_checkout)."""
    dot_agents = repo / ".agents"
    if (dot_agents / "VERSION").is_file():
        return dot_agents, False
    kit_agents = repo / "agents"
    if (kit_agents / "VERSION").is_file():
        return kit_agents, True
    return dot_agents, False


def _add_check(checks: list[dict], name: str, status: str, detail: str) -> None:
    checks.append({"name": name, "status": status, "detail": detail})


def _check_version(kit_root: Path, checks: list[dict]) -> str:
    version_file = kit_root / "VERSION"
    if not version_file.is_file():
        _add_check(checks, "version", "FAIL", f"Missing VERSION file: {version_file}")
        return ""
    ver = version_file.read_text(encoding="utf-8").strip()
    if not ver:
        _add_check(checks, "version", "FAIL", f"Empty VERSION file: {version_file}")
        return ""
    _add_check(checks, "version", "PASS", f"v{ver}")
    return ver


def _check_checksums(kit_root: Path, is_kit: bool, checks: list[dict]) -> None:
    checksums_file = kit_root / "release_checksums.json"
    if not checksums_file.is_file():
        _add_check(checks, "checksums", "WARN", "release_checksums.json not present")
        return
    try:
        payload = json.loads(checksums_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _add_check(checks, "checksums", "FAIL", f"Invalid release_checksums.json: {exc}")
        return
    files = payload.get("files") if isinstance(payload, dict) else None
    if not isinstance(files, dict) or not files:
        _add_check(checks, "checksums", "FAIL", "release_checksums.json has no file inventory")
        return

    client_customized = {
        "scripts/_product.py",
        "hooks.json",
        "mcp_config.json",
        "rules/harness-rules.md",
    }
    mismatches: list[str] = []
    missing: list[str] = []
    checked = 0
    for key, expected_sha in files.items():
        rel_path = str(key).replace("\\", "/")
        if rel_path.startswith("agents/"):
            rel_path = rel_path[len("agents/"):]
        if not is_kit:
            if rel_path in client_customized:
                continue
            name = Path(rel_path).name
            if name.startswith("_") and name.endswith("_selftest.py") and name != "_hook_selftest.py":
                continue
        target = kit_root / rel_path
        if not target.is_file():
            missing.append(rel_path)
            continue
        actual_sha = hashlib.sha256(target.read_bytes()).hexdigest()
        checked += 1
        if actual_sha != expected_sha:
            mismatches.append(rel_path)

    if mismatches or missing:
        detail_parts = []
        if mismatches:
            detail_parts.append(f"mismatched: {', '.join(mismatches[:5])}")
        if missing:
            detail_parts.append(f"missing: {', '.join(missing[:5])}")
        _add_check(checks, "checksums", "FAIL", "; ".join(detail_parts))
    else:
        _add_check(checks, "checksums", "PASS", f"{checked} file(s) verified")


def _check_hooks_and_python(repo: Path, kit_root: Path, checks: list[dict]) -> list[str] | None:
    hooks_path = kit_root / "hooks.json"
    if not hooks_path.is_file():
        _add_check(checks, "hooks_json", "FAIL", f"Missing hooks.json: {hooks_path}")
        return None
    try:
        data = json.loads(hooks_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        _add_check(checks, "hooks_json", "FAIL", f"Invalid hooks.json: {exc}")
        return None
    if not isinstance(data, dict) or not data:
        _add_check(checks, "hooks_json", "FAIL", "hooks.json must be a named-group JSON object")
        return None

    found_pre_tool = False
    hook_cmd = ""
    for group_name, group_cfg in data.items():
        if not isinstance(group_cfg, dict):
            continue
        entries = group_cfg.get("PreToolUse")
        if isinstance(entries, list) and entries:
            for item in entries:
                if not isinstance(item, dict):
                    continue
                for h in item.get("hooks") or []:
                    if isinstance(h, dict) and "pre_tool_safety.py" in str(h.get("command") or ""):
                        found_pre_tool = True
                        hook_cmd = str(h.get("command") or "")
                        break
        if "Stop" in group_cfg:
            _add_check(checks, "hooks_schema", "FAIL", f"hooks.json group '{group_name}' still contains legacy Stop hook")
            return None

    if not found_pre_tool:
        _add_check(checks, "hooks_json", "FAIL", "hooks.json is missing a PreToolUse pre_tool_safety.py entry")
        return None
    _add_check(checks, "hooks_json", "PASS", f"Named-group PreToolUse configured ({hook_cmd})")

    try:
        hook_parts = split_command(hook_cmd) if hook_cmd else []
    except ValueError:
        hook_parts = []
    raw_py = hook_parts[0] if hook_parts else ""
    resolved_py = (shutil.which(raw_py) or (raw_py if Path(raw_py).is_file() else None)) if raw_py else None
    if resolved_py:
        _add_check(checks, "python", "PASS", f"configured='{raw_py}', resolved='{resolved_py}', active='{sys.executable}'")
    else:
        _add_check(checks, "python", "FAIL", f"Configured Python executable '{raw_py or hook_cmd}' not found")
    return hook_parts or None


def _check_pre_tool_safety(repo: Path, kit_root: Path, checks: list[dict], hook_parts: list[str] | None = None) -> None:
    if os.environ.get("_IN_HOOK_SELFTEST") == "1":
        _add_check(checks, "pre_tool_safety", "PASS", "Skipped live hook probe (_IN_HOOK_SELFTEST=1)")
        return
    safety_script = kit_root / "scripts" / "pre_tool_safety.py"
    if not safety_script.is_file():
        _add_check(checks, "pre_tool_safety", "FAIL", f"Missing {safety_script}")
        return
    probes = (
        (
            "allow",
            {
                "toolCall": {"id": "doctor-allow", "name": "run_command", "args": {"CommandLine": "git status"}},
                "cwd": str(repo),
                "workspacePaths": [str(repo)],
                "hookEventName": "PreToolUse",
            },
        ),
        (
            "deny",
            {
                "toolCall": {"id": "doctor-deny", "name": "run_command", "args": {"CommandLine": "git reset --hard"}},
                "cwd": str(repo),
                "workspacePaths": [str(repo)],
                "hookEventName": "PreToolUse",
            },
        ),
    )
    env = dict(os.environ)
    env["HARNESS_REPO"] = str(repo)
    cmd = list(hook_parts) if hook_parts else [sys.executable, str(safety_script)]
    for expected_decision, payload_obj in probes:
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(kit_root),
                input=json.dumps(payload_obj),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=8,
                env=env,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            _add_check(checks, "pre_tool_safety", "FAIL", f"Hook execution error ({expected_decision} probe): {exc}")
            return
        if proc.returncode != 0 or (proc.stderr or "").strip():
            _add_check(checks, "pre_tool_safety", "FAIL", f"rc={proc.returncode}, stderr={proc.stderr!r}")
            return
        try:
            out = json.loads((proc.stdout or "").strip())
        except ValueError as exc:
            _add_check(checks, "pre_tool_safety", "FAIL", f"Non-JSON hook stdout: {exc}")
            return
        if set(out.keys()) != {"decision", "reason"} or out.get("decision") != expected_decision:
            _add_check(checks, "pre_tool_safety", "FAIL", f"Unexpected hook output on {expected_decision} probe: {out}")
            return
    _add_check(checks, "pre_tool_safety", "PASS", "PreToolUse guard verified allow+deny in Antigravity toolCall protojson")


def _check_session_start(repo: Path, kit_root: Path, checks: list[dict]) -> None:
    if os.environ.get("_IN_HOOK_SELFTEST") == "1":
        _add_check(checks, "session_start", "PASS", "Skipped live SessionStart probe (_IN_HOOK_SELFTEST=1)")
        return
    hooks_path = kit_root / "hooks.json"
    session_cmd = ""
    if hooks_path.is_file():
        try:
            data = json.loads(hooks_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                for group_cfg in data.values():
                    if not isinstance(group_cfg, dict):
                        continue
                    for item in group_cfg.get("SessionStart") or []:
                        if isinstance(item, dict) and "session_start_context.py" in str(item.get("command") or ""):
                            session_cmd = str(item.get("command") or "")
                            break
        except (OSError, ValueError):
            session_cmd = ""
    script_path = kit_root / "scripts" / "session_start_context.py"
    if not session_cmd or not script_path.is_file():
        _add_check(checks, "session_start", "INFO", "SessionStart context hook not configured")
        return
    try:
        cmd_parts = split_command(session_cmd)
    except ValueError:
        cmd_parts = [sys.executable, "-X", "utf8", str(script_path)]
    env = dict(os.environ)
    env["HARNESS_REPO"] = str(repo)
    try:
        proc = subprocess.run(
            cmd_parts,
            cwd=str(kit_root),
            input=json.dumps({"cwd": str(repo), "workspacePaths": [str(repo)], "hookEventName": "SessionStart"}),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        _add_check(checks, "session_start", "FAIL", f"SessionStart execution error: {exc}")
        return
    if proc.returncode != 0 or (proc.stderr or "").strip():
        _add_check(checks, "session_start", "FAIL", f"rc={proc.returncode}, stderr={proc.stderr!r}")
        return
    try:
        out = json.loads((proc.stdout or "").strip())
    except ValueError as exc:
        _add_check(checks, "session_start", "FAIL", f"Non-JSON SessionStart stdout: {exc}")
        return
    if not isinstance(out, dict):
        _add_check(checks, "session_start", "FAIL", f"Unexpected SessionStart payload type: {type(out).__name__}")
        return
    steps = out.get("injectSteps") or []
    msg = ""
    if steps and isinstance(steps[0], dict):
        sm = steps[0].get("systemMessage")
        if isinstance(sm, dict):
            msg = str(sm.get("systemMessage") or "")
    if len(msg) > 8000:
        _add_check(checks, "session_start", "FAIL", f"Injected SessionStart message too long ({len(msg)} chars)")
        return
    try:
        fast_proc = subprocess.run(
            cmd_parts,
            cwd=str(kit_root),
            input=json.dumps(
                {
                    "cwd": str(repo),
                    "workspacePaths": [str(repo)],
                    "hookEventName": "PreInvocation",
                    "invocationNum": 1,
                }
            ),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=8,
            env=env,
        )
        if fast_proc.returncode != 0 or (fast_proc.stderr or "").strip() or json.loads((fast_proc.stdout or "").strip()) != {}:
            _add_check(checks, "session_start", "FAIL", "PreInvocation fast-path contract failed")
            return
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        _add_check(checks, "session_start", "FAIL", f"PreInvocation probe error: {exc}")
        return
    _add_check(checks, "session_start", "PASS", f"SessionStart & PreInvocation healthy ({len(msg)} chars)")


def _check_instruction_budget(repo: Path, kit_root: Path, is_kit: bool, checks: list[dict]) -> None:
    rules_path = kit_root / "rules" / "harness-rules.md"
    agents_path = (kit_root / "tool-adapters" / "AGENTS.md.template") if is_kit else (repo / "AGENTS.md")
    gemini_path = (kit_root / "tool-adapters" / "GEMINI.md.template") if is_kit else (repo / "GEMINI.md")
    sizes: dict[str, int] = {}
    oversized: list[str] = []
    for label, path in (("harness-rules.md", rules_path), ("AGENTS.md", agents_path), ("GEMINI.md", gemini_path)):
        if path.is_file():
            sz = path.stat().st_size
            sizes[label] = sz
            if sz > 4000:
                oversized.append(f"{label}={sz}B>4000B")
    total = sum(sizes.values())
    if total > 8000 or oversized:
        _add_check(checks, "instruction_budget", "FAIL", f"Budget exceeded ({total}B / 8000B): {oversized or sizes}")
    else:
        _add_check(checks, "instruction_budget", "PASS", f"{total}B total across {len(sizes)} always-on files")


def _check_toolchain_and_state(
    repo: Path,
    kit_root: Path,
    is_kit: bool,
    checks: list[dict],
    *,
    include_device: bool = False,
) -> None:
    for tool in ("git", "adb"):
        loc = shutil.which(tool)
        _add_check(checks, f"tool_{tool}", "PASS" if loc else "INFO", loc or "not found on PATH")
    try:
        import maestro_bridge
        maestro_loc = maestro_bridge.maestro_executable()
    except ImportError:
        maestro_loc = shutil.which("maestro")
    _add_check(
        checks,
        "tool_maestro",
        "PASS" if maestro_loc else "INFO",
        maestro_loc or "not installed (optional; run 'python .agents/harness.py maestro install-help' for setup)",
    )
    gradlew = repo / ("gradlew.bat" if os.name == "nt" else "gradlew")
    _add_check(checks, "gradlew", "PASS" if gradlew.is_file() else "INFO", str(gradlew) if gradlew.is_file() else "not present (expected for non-Gradle root)")

    if include_device:
        serials = matching_adb_serials(policy="allow")
        _add_check(checks, "adb_devices", "INFO" if not serials else "PASS", ", ".join(serials) if serials else "no devices connected")

    from lifecycle import _pre_commit_hook_path

    pre_commit = _pre_commit_hook_path(repo) or (repo / ".git" / "hooks" / "pre-commit")
    if pre_commit.is_file():
        txt = pre_commit.read_text(encoding="utf-8", errors="ignore")
        managed = "managed-by: android-agent-harness" in txt
        _add_check(checks, "pre_commit", "PASS", "managed pre-commit hook installed" if managed else "custom pre-commit hook present")
    else:
        _add_check(checks, "pre_commit", "INFO", "optional pre-commit hook not installed")

    legacy_markers = [
        kit_root / "scripts" / "workflow.py",
        kit_root / "pm",
        kit_root / "subagents",
    ]
    found_legacy = [str(p.relative_to(repo)) for p in legacy_markers if p.exists()]
    if found_legacy and not is_kit:
        _add_check(checks, "legacy_v1_cleanup", "WARN", f"Legacy v1 files present ({', '.join(found_legacy)}); run repair")
    else:
        _add_check(checks, "legacy_v1_cleanup", "PASS", "clean v2 layout")


def run_doctor(
    repo: Path,
    *,
    include_device: bool = False,
    install_check: bool = False,
) -> dict:
    repo = repo.resolve()
    kit_root, is_kit = _resolve_kit_root(repo)
    checks: list[dict] = []
    version = _check_version(kit_root, checks)
    _check_checksums(kit_root, is_kit, checks)
    hook_parts = _check_hooks_and_python(repo, kit_root, checks)
    if not install_check:
        _check_pre_tool_safety(repo, kit_root, checks, hook_parts=hook_parts)
        _check_session_start(repo, kit_root, checks)
    _check_instruction_budget(repo, kit_root, is_kit, checks)
    _check_toolchain_and_state(repo, kit_root, is_kit, checks, include_device=include_device)

    has_fail = any(c["status"] == "FAIL" for c in checks)
    has_warn = any(c["status"] == "WARN" for c in checks)
    overall = "FAIL" if has_fail else "WARN" if has_warn else "PASS"
    return {
        "status": overall,
        "version": version,
        "kit_root": str(kit_root),
        "is_kit_checkout": is_kit,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Diagnose Android Agent Harness v2 installation")
    parser.add_argument("--repo", default=str(REPO), help="Target repository path")
    parser.add_argument("--json", action="store_true", help="Emit JSON output")
    parser.add_argument("--device", action="store_true", help="Include connected ADB device discovery")
    parser.add_argument("--install-check", action="store_true", help="Fast structural check skipping live hook subprocess probe")
    parser.add_argument("--quirks", action="store_true", help="Accepted for CLI compatibility (no v1 quirks layer in v2)")
    args = parser.parse_args(argv)

    report = run_doctor(
        Path(args.repo),
        include_device=args.device,
        install_check=args.install_check,
    )
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"Android Agent Harness Doctor ({report['status']}) — v{report['version'] or 'unknown'}")
        for item in report["checks"]:
            print(f"  [{item['status']:4}] {item['name']}: {item['detail']}")
    return 1 if report["status"] == "FAIL" else 0


if __name__ == "__main__":
    sys.exit(main())
