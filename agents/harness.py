"""Android Agent Harness v2 — stateless CLI dispatcher for client repositories."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

AGENTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = AGENTS_DIR / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))

SCRIPT_MAP: dict[str, str] = {
    "check": "preflight_check.py",
    "preflight": "preflight_check.py",
    "test": "run_tests_gate.py",
    "gradle": "run_gradle_task.py",
    "device": "run_device.py",
    "debug": "debug_instrumentation.py",
    "e2e": "phone_e2e.py",
    "qa": "qa_ledger.py",
    "maestro": "maestro_bridge.py",
    "android-ui": "android_ui.py",
    "android-inspect": "android_inspect.py",
    "roborazzi": "roborazzi_gate.py",
    "ui-map": "ui_map.py",
    "health": "static_health_bridge.py",
    "graph": "project_graph.py",
    "dep-inspect": "dep_inspect.py",
    "symbol": "symbol_edit.py",
    "context": "generate_project_context.py",
    "workspace": "companion_workspaces.py",
    "baseline": "baseline_capture.py",
    "doctor": "harness_doctor.py",
    "repair": "repair.py",
}


def _default_repo() -> Path:
    env_repo = os.environ.get("HARNESS_REPO", "").strip()
    if env_repo:
        return Path(env_repo).resolve()
    return AGENTS_DIR.parent.resolve()


def _read_version() -> str:
    version_file = AGENTS_DIR / "VERSION"
    if version_file.is_file():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text
    return "2.0.0"


def _print_help() -> None:
    from _public_commands import get_public_commands

    print("Android Agent Harness v2 (stateless guard + Android/KMP checks)")
    print("Usage: python .agents/harness.py [--repo PATH] <command> [args...]\n")
    print("Commands:")
    for row in get_public_commands():
        print(f"  {row['command']:<16} {row['description']}")


def _run_script(script_name: str, args: list[str], repo: Path) -> int:
    script_path = SCRIPTS_DIR / script_name
    if not script_path.is_file():
        print(f"[FAIL] Missing harness script: {script_path}", file=sys.stderr)
        return 1
    env = dict(os.environ)
    env["HARNESS_REPO"] = str(repo)
    env["PYTHONUNBUFFERED"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    proc = subprocess.run([sys.executable, "-u", str(script_path), *args], cwd=str(repo), env=env)
    return int(proc.returncode)


def _extract_flavor(args: list[str]) -> str | None:
    for idx, tok in enumerate(args):
        if tok == "--flavor" and idx + 1 < len(args):
            return args[idx + 1]
        if tok.startswith("--flavor="):
            return tok.split("=", 1)[1].strip() or None
    return None


def _run_gradle_subcommand(mode: str, rest: list[str], repo: Path) -> int:
    if any(tok in ("-h", "--help") for tok in rest):
        return _run_script("run_gradle_task.py", rest, repo)
    forwarded = list(rest)
    non_flag = [
        tok for idx, tok in enumerate(forwarded)
        if not tok.startswith("-")
        and not (idx > 0 and forwarded[idx - 1] == "--flavor")
    ]
    if not non_flag:
        if mode == "assemble":
            try:
                from _variants import resolve_or_raise
                _, task = resolve_or_raise(_extract_flavor(forwarded))
            except Exception:
                try:
                    from _product import ASSEMBLE_TASK
                    task = ASSEMBLE_TASK
                except Exception:
                    task = "assembleDebug"
            forwarded.append(task)
        else:
            try:
                from _variants import resolve_compile_task
                task, _note = resolve_compile_task(repo)
            except Exception:
                task = ""
            if not task:
                try:
                    import _product
                    task = str(getattr(_product, "COMPILE_TASK", "") or "").strip()
                    if not task:
                        assemble = str(getattr(_product, "ASSEMBLE_TASK", "assembleDebug") or "assembleDebug")
                        task = assemble.replace("assemble", "compile", 1) + "Kotlin"
                except Exception:
                    task = "compileDebugUnitTestKotlin"
            forwarded.append(task)
    return _run_script("run_gradle_task.py", forwarded, repo)


def _handle_pre_commit(rest: list[str], repo: Path) -> int:
    if any(tok in ("-h", "--help") for tok in rest):
        print("Usage: python .agents/harness.py pre-commit [--install | --uninstall | --status] [--force] [--json]")
        return 0
    import lifecycle

    as_json = "--json" in rest
    force = "--force" in rest
    if "--install" in rest:
        result = lifecycle.install_pre_commit_hook(repo, force=force)
        rc = 0 if result.get("ok", False) else 1
    elif "--uninstall" in rest:
        result = lifecycle.uninstall_pre_commit_hook(repo)
        rc = 0 if result.get("ok", False) else 1
    else:
        result = lifecycle.pre_commit_status(repo)
        rc = 0
    if as_json:
        print(json.dumps(result, indent=2))
    else:
        status_label = "[+]" if rc == 0 else "[!]"
        print(f"{status_label} pre-commit: {result.get('message') or result.get('status', 'ok')}")
    return rc


def _handle_update_info(rest: list[str], repo: Path) -> int:
    as_json = "--json" in rest
    version = _read_version()
    payload = {
        "harness_version": version,
        "architecture_major": 2,
        "repo": str(repo),
        "install_prompt": "docs/install-or-update-prompt.md",
        "command": "python -m harness_cli update --repo <path>",
    }
    if as_json:
        print(json.dumps(payload, indent=2))
    else:
        print(f"Android Agent Harness v{version}")
        print(f"Update from a kit checkout with: {payload['command']}")
        print("Setup / upgrade guide: docs/install-or-update-prompt.md")
    return 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        reconfig = getattr(stream, "reconfigure", None)
        if callable(reconfig):
            try:
                reconfig(line_buffering=True)
            except Exception:
                pass

    args = list(sys.argv[1:] if argv is None else argv)
    repo = _default_repo()

    if len(args) >= 2 and args[0] == "--repo":
        repo = Path(args[1]).resolve()
        os.environ["HARNESS_REPO"] = str(repo)
        args = args[2:]
    elif args and args[0].startswith("--repo="):
        raw_repo = args[0].split("=", 1)[1].strip()
        if raw_repo:
            repo = Path(raw_repo).resolve()
            os.environ["HARNESS_REPO"] = str(repo)
        args = args[1:]

    if not args or args[0] in ("-h", "--help", "help"):
        _print_help()
        return 0

    cmd, rest = args[0], args[1:]

    if cmd == "version":
        ver = _read_version()
        if "--json" in rest:
            print(json.dumps({"version": ver, "architecture_major": 2}))
        else:
            print(f"android-agent-harness v{ver}")
        return 0

    if cmd == "commands":
        from _public_commands import get_public_commands
        cmds = get_public_commands()
        if "--json" in rest:
            print(json.dumps(cmds, indent=2))
        else:
            for row in cmds:
                print(f"{row['command']:<16} {row['description']}")
        return 0

    if cmd == "pre-commit":
        return _handle_pre_commit(rest, repo)

    if cmd == "update-info":
        return _handle_update_info(rest, repo)

    if cmd in ("assemble", "compile"):
        return _run_gradle_subcommand(cmd, rest, repo)

    if cmd == "device" and rest and rest[0] == "debug":
        return _run_script("debug_instrumentation.py", rest[1:], repo)

    script_name = SCRIPT_MAP.get(cmd)
    if not script_name:
        print(f"[FAIL] Unknown harness v2 command: {cmd}", file=sys.stderr)
        print("Run `python .agents/harness.py commands` to list supported commands.", file=sys.stderr)
        return 2

    return _run_script(script_name, rest, repo)


if __name__ == "__main__":
    sys.exit(main())
