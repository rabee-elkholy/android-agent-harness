"""Stateless Maestro YAML runner and `phone_e2e` -> `.maestro/*.yaml` exporter.

Validates safety (blocks `clearState`, `clearKeychain`, `uninstallApp` unless authorized
by the developer), checks LeakCanary after flow runs, and exports recorded E2E sessions
into repeatable `.maestro/<session>.yaml` suites.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _vnext_common import ValidationError, atomic_write_bytes, read_json, state_root, utc_now, validate_id  # noqa: E402

DESTRUCTIVE_MAESTRO_RE = re.compile(
    r"^\s*-\s*(?:clearState|clearKeychain|uninstallApp)\b|clearState\s*:\s*true",
    re.I | re.M,
)


def _current_head_sha(repo: Path) -> str:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True, check=False)
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except OSError:
        return ""


def maestro_executable() -> str | None:
    env_bin = os.environ.get("HARNESS_MAESTRO_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("maestro")
    if found:
        return found
    home_cand = Path.home() / ".maestro" / "bin" / ("maestro.bat" if os.name == "nt" else "maestro")
    if home_cand.is_file():
        return str(home_cand)
    return None


def discover_flows(repo: Path) -> list[str]:
    flows: list[str] = []
    for folder in (".maestro", "maestro", "e2e/maestro"):
        root = repo / folder
        if root.is_dir():
            for ext in ("*.yaml", "*.yml"):
                for fp in sorted(root.rglob(ext)):
                    if fp.is_file() and fp.name.lower() not in {"config.yaml", "config.yml"}:
                        flows.append(fp.relative_to(repo).as_posix())
    return flows[:60]


def probe_capabilities(repo: Path) -> dict[str, Any]:
    exe = maestro_executable()
    flows = discover_flows(repo)
    return {
        "maestro_cli_available": bool(exe),
        "maestro_executable": exe or "",
        "flows": flows,
        "flow_count": len(flows),
    }


def validate_maestro_yaml_safety(
    flow_path: Path,
    *,
    allow_clear_state: bool = False,
    source: str = "",
    proof_reference: str = "",
) -> None:
    """Enforce zero-destructive device data rules on Maestro YAML flows."""
    if not flow_path.is_file():
        raise ValidationError(f"Maestro flow file not found: {flow_path}")
    text = flow_path.read_text(encoding="utf-8", errors="replace")
    if DESTRUCTIVE_MAESTRO_RE.search(text):
        if not (allow_clear_state and source in {"conversation", "developer_terminal"} and len(proof_reference.strip()) >= 2):
            raise ValidationError(
                "MAESTRO_DESTRUCTIVE_BLOCKED: Maestro flow contains clearState/clearKeychain/uninstallApp. "
                "Remove destructive steps or pass `--allow-clear-state --source conversation --proof-reference \"<approval>\"`."
            )


def _yaml_quote(value: Any) -> str:
    s = str(value or "")
    return json.dumps(s, ensure_ascii=False)


def render_maestro_yaml_from_session(session: dict[str, Any]) -> str:
    """Convert recorded `phone_e2e` actions into a deterministic `.maestro/<session>.yaml` flow."""
    app_id = str(session.get("application_id") or "com.example.app")
    lines = [
        f"appId: {app_id}",
        f"# Exported from phone_e2e session ({session.get('session_id') or 'default'})",
        "---",
        "- launchApp:",
        "    stopApp: false",
    ]
    for ev in session.get("actions") or []:
        act = str(ev.get("action") or "")
        if act == "tap":
            tgt = ev.get("target") or {}
            if isinstance(tgt, dict):
                if tgt.get("id"):
                    rid = str(tgt["id"]).split("/")[-1]
                    lines.extend(["- tapOn:", f"    id: {_yaml_quote(rid)}"])
                elif tgt.get("text"):
                    lines.extend(["- tapOn:", f"    text: {_yaml_quote(tgt['text'])}"])
                elif tgt.get("desc"):
                    lines.extend(["- tapOn:", f"    text: {_yaml_quote(tgt['desc'])}"])
        elif act == "type":
            if ev.get("text_preview"):
                lines.append(f"- inputText: {_yaml_quote(ev['text_preview'])}")
        elif act == "key":
            kname = str(ev.get("name") or "")
            if kname == "BACK":
                lines.append("- back")
            elif kname == "ENTER":
                lines.append("- pressKey: Enter")
        elif act == "swipe":
            direction = str(ev.get("direction") or "up").upper()
            lines.extend(["- swipe:", f"    direction: {direction}"])
        elif act == "wait":
            q = ev.get("query") or {}
            if q.get("text"):
                lines.extend(["- extendedWaitUntil:", "    visible:", f"      text: {_yaml_quote(q['text'])}", "    timeout: 5000"])
            elif q.get("resource_id"):
                rid = str(q["resource_id"]).split("/")[-1]
                lines.extend(["- extendedWaitUntil:", "    visible:", f"      id: {_yaml_quote(rid)}", "    timeout: 5000"])
            else:
                lines.append("- waitForAnimationToEnd")
        elif act == "restart":
            lines.extend(["- stopApp", "- launchApp:", "    stopApp: false"])

    for scen in session.get("scenarios") or []:
        if isinstance(scen, dict) and scen.get("status") == "PASS":
            lines.append(f"# Verified scenario {scen.get('id')}: {str(scen.get('title') or '')[:120]}")

    return "\n".join(lines) + "\n"


def _load_recorded_e2e_session(repo: Path, session_id: str | None) -> tuple[str, dict[str, Any]]:
    sid = validate_id(str(session_id or "default"), "session_id")
    s_file = state_root(repo) / "e2e" / sid / "session.json"
    if s_file.is_file():
        return sid, read_json(s_file)
    e2e_root = state_root(repo) / "e2e"
    if e2e_root.is_dir():
        found = sorted(e2e_root.glob("*/session.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True)
        if found:
            return found[0].parent.name, read_json(found[0])
    raise ValidationError(f"No recorded phone E2E session '{sid}' found under .agents/state/e2e/.")


def cmd_export_e2e(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    sid, session = _load_recorded_e2e_session(repo, args.session or args.task_id)
    safe_sid = validate_id(sid, "session_id")
    yaml_text = render_maestro_yaml_from_session(session)
    if args.out:
        out_path = Path(args.out) if Path(args.out).is_absolute() else (repo / args.out)
        try:
            rel = out_path.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError as exc:
            raise ValidationError(f"Output path '{out_path}' must stay inside the repository.") from exc
    else:
        out_path = repo / ".maestro" / f"{safe_sid}.yaml"
        rel = out_path.resolve().relative_to(repo.resolve()).as_posix()

    from pre_tool_safety import check_write_safety
    safety = check_write_safety(repo, rel, tool_name="maestro_export")
    if safety.get("decision") != "ALLOW":
        raise ValidationError(f"PROTECTED_PATH: {safety.get('reason')}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(out_path, yaml_text.encode("utf-8"))
    return {
        "status": "EXPORTED",
        "session_id": safe_sid,
        "flow_file": rel,
        "flow_sha256": hashlib.sha256(yaml_text.encode("utf-8")).hexdigest()[:12],
        "action_count": len(session.get("actions") or []),
    }


def cmd_run(repo: Path, args: argparse.Namespace) -> tuple[int, dict[str, Any]]:
    from phone_e2e import _bound_device
    raw_flow = Path(args.flow)
    flow_path = (raw_flow if raw_flow.is_absolute() else (repo / raw_flow)).resolve()
    validate_maestro_yaml_safety(
        flow_path,
        allow_clear_state=bool(args.allow_clear_state),
        source=str(args.source or ""),
        proof_reference=str(args.proof_reference or ""),
    )
    exe = maestro_executable()
    if not exe:
        raise ValidationError("ENV_BLOCKED: `maestro` CLI is not installed on PATH or ~/.maestro/bin/maestro.")

    serial, app = _bound_device(repo)
    out_dir = state_root(repo) / "maestro"
    out_dir.mkdir(parents=True, exist_ok=True)
    junit_out = out_dir / f"{flow_path.stem}-junit.xml"

    proc = subprocess.run(
        [exe, "--device", serial, "test", str(flow_path), "--format", "junit", "--output", str(junit_out)],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=300,
        check=False,
    )

    from static_health_bridge import check_device_leaks
    leak_res = check_device_leaks(repo, serial=serial, application_id=str(app.get("application_id") or ""))

    flow_rel = flow_path.relative_to(repo).as_posix() if flow_path.is_relative_to(repo) else flow_path.name
    ok = (proc.returncode == 0) and (leak_res.get("status") != "LEAK_DETECTED")
    payload = {
        "schema_version": 2,
        "producer": "maestro_bridge",
        "status": "PASS" if ok else "FAIL",
        "exit_code": 0 if ok else 1,
        "git_sha": _current_head_sha(repo),
        "serial_sha256": hashlib.sha256(serial.encode("utf-8")).hexdigest(),
        "flow": flow_rel,
        "flow_sha256": hashlib.sha256(flow_path.read_bytes()).hexdigest(),
        "junit_report": str(junit_out) if junit_out.is_file() else "",
        "leak_check": leak_res,
        "recorded_at": utc_now(),
        "detail": (
            f"Maestro flow '{flow_rel}' passed on connected device ({leak_res.get('status')})"
            if ok else f"Maestro flow '{flow_rel}' failed (rc={proc.returncode}, leak={leak_res.get('status')})"
        ),
    }
    return (0 if ok else 1), payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capabilities", "list", "run", "export-e2e"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
    parser.add_argument("--session", default="default", help="phone_e2e session name")
    parser.add_argument("--task-id", "--task", dest="task_id", default="")
    parser.add_argument("--flow", help="Path to `.maestro/<name>.yaml` flow for `run`")
    parser.add_argument("--out", help="Output `.yaml` path for `export-e2e`")
    parser.add_argument("--allow-clear-state", action="store_true")
    parser.add_argument("--source", default="")
    parser.add_argument("--proof-reference", dest="proof_reference", default="")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.action == "run" and not args.flow:
        parser.error("run requires --flow <path.yaml>")

    repo = args.repo.resolve()
    try:
        if args.action in {"capabilities", "list"}:
            print(json.dumps(probe_capabilities(repo), ensure_ascii=False, indent=2))
            return 0
        if args.action == "export-e2e":
            res = cmd_export_e2e(repo, args)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        rc, res = cmd_run(repo, args)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return rc
    except (OSError, ValueError, subprocess.TimeoutExpired, ValidationError) as exc:
        msg = str(exc)
        is_env = msg.startswith("ENV_BLOCKED")
        print(json.dumps({"status": "ENV_BLOCKED" if is_env else "ERROR", "reason": msg}, ensure_ascii=False))
        return 30 if is_env else 1


if __name__ == "__main__":
    raise SystemExit(main())
