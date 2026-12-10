"""Stateless Maestro YAML runner and `phone_e2e` -> `.maestro/*.yaml` exporter.

Validates safety (blocks `clearState`, `clearKeychain`, `uninstallApp` unless authorized
by the developer), checks LeakCanary after flow runs, provides OS-aware setup/JDK
diagnostics (`install-help`), and exports recorded E2E sessions into repeatable
`.maestro/<session>.yaml` regression suites.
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
_QUOTED_LABEL_RE = re.compile(r"""["']([^"'\r\n]{2,60})["']""")
_SENSITIVE_OR_UNSAFE_ASSERT_RE = re.compile(
    r"(?:pass|token|secret|key|otp|pin|cvv|https?://|[\\/])",
    re.I,
)


def _current_head_sha(repo: Path) -> str:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True, check=False)
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except OSError:
        return ""


def _maestro_shims(is_windows: bool) -> tuple[str, ...]:
    return ("maestro.bat", "maestro.cmd", "maestro.exe", "maestro") if is_windows else ("maestro",)


def maestro_executable(
    *,
    platform_name: str | None = None,
    env: dict[str, str] | None = None,
    home: Path | None = None,
) -> str | None:
    is_win = (platform_name or os.name) == "nt"
    shims = _maestro_shims(is_win)
    env_map = os.environ if env is None else env
    home_dir = Path.home() if home is None else home

    env_bin = str(env_map.get("HARNESS_MAESTRO_BIN") or "").strip()
    if env_bin:
        env_path = Path(env_bin)
        if env_path.is_file():
            return str(env_path)
        if env_path.is_dir():
            for shim in shims:
                cand = env_path / shim
                if cand.is_file():
                    return str(cand)

    which_path = env_map.get("PATH") if env is not None else None
    for shim in shims:
        found = shutil.which(shim, path=which_path) if env is not None else shutil.which(shim)
        if found:
            return found

    cand_dirs: list[Path] = [home_dir / ".maestro" / "bin"]
    if is_win:
        cand_dirs.append(home_dir / "maestro" / "bin")
        local_app = str(env_map.get("LOCALAPPDATA") or "").strip()
        if local_app:
            cand_dirs.append(Path(local_app) / "maestro" / "bin")
        # Also detect nested extraction layout `%USERPROFILE%\.maestro\maestro-*\bin`
        maestro_root = home_dir / ".maestro"
        if maestro_root.is_dir():
            for sub in sorted(maestro_root.glob("maestro*/bin"))[:4]:
                cand_dirs.append(sub)

    for bin_dir in cand_dirs:
        if not bin_dir.is_dir():
            continue
        for shim in shims:
            cand = bin_dir / shim
            if cand.is_file():
                return str(cand)
    return None


def detect_java_version(
    *,
    env: dict[str, str] | None = None,
    platform_name: str | None = None,
) -> dict[str, Any]:
    is_win = (platform_name or os.name) == "nt"
    env_map = os.environ if env is None else env
    java_exe = ""
    java_home = str(env_map.get("JAVA_HOME") or "").strip()
    if java_home:
        cand = Path(java_home) / "bin" / ("java.exe" if is_win else "java")
        if cand.is_file():
            java_exe = str(cand)
    if not java_exe:
        which_path = env_map.get("PATH") if env is not None else None
        java_exe = (shutil.which("java", path=which_path) if env is not None else shutil.which("java")) or ""
    if not java_exe:
        return {"available": False, "executable": "", "version_raw": "", "major": None, "jdk_17_plus": False}

    try:
        proc = subprocess.run(
            [java_exe, "-version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
        out = ((proc.stderr or "") + "\n" + (proc.stdout or "")).strip()
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "executable": java_exe, "version_raw": "", "major": None, "jdk_17_plus": False}

    m = re.search(r'version\s+"([^"]+)"', out) or re.search(r"\b(\d+(?:\.\d+)*)\b", out)
    ver_raw = m.group(1) if m else ""
    major: int | None = None
    if ver_raw:
        parts = ver_raw.split(".")
        try:
            first = int(re.match(r"\d+", parts[0]).group(0))  # type: ignore[union-attr]
            if first == 1 and len(parts) > 1:
                major = int(re.match(r"\d+", parts[1]).group(0))  # type: ignore[union-attr]
            else:
                major = first
        except (AttributeError, ValueError):
            major = None
    return {
        "available": bool(ver_raw or proc.returncode == 0),
        "executable": java_exe,
        "version_raw": ver_raw,
        "major": major,
        "jdk_17_plus": bool(major is not None and major >= 17),
    }


def build_install_help(
    repo: Path,
    *,
    platform_name: str | None = None,
    sys_platform: str | None = None,
    env: dict[str, str] | None = None,
    home: Path | None = None,
) -> dict[str, Any]:
    del repo
    is_win = (platform_name or os.name) == "nt"
    plat = (sys_platform or sys.platform).lower()
    os_name = "windows" if (is_win or plat.startswith("win")) else ("macos" if plat == "darwin" else "linux")
    exe = maestro_executable(platform_name=platform_name, env=env, home=home)
    java = detect_java_version(env=env, platform_name=platform_name)
    home_dir = Path.home() if home is None else home

    checked = [
        "env:HARNESS_MAESTRO_BIN",
        "PATH (maestro.bat/maestro.cmd/maestro.exe/maestro)" if os_name == "windows" else "PATH (maestro)",
        str(home_dir / ".maestro" / "bin"),
    ]
    if os_name == "windows":
        checked.append(str(home_dir / "maestro" / "bin"))
        env_map = os.environ if env is None else env
        if env_map.get("LOCALAPPDATA"):
            checked.append(str(Path(str(env_map["LOCALAPPDATA"])) / "maestro" / "bin"))

    steps: list[dict[str, str]] = []
    if os_name == "windows":
        if not java.get("jdk_17_plus"):
            steps.append({
                "title": "Install JDK 17+ (required by Maestro CLI)",
                "command": "winget install Microsoft.OpenJDK.17",
            })
        steps.extend([
            {
                "title": "Download & extract Maestro CLI in PowerShell 5.1",
                "command": (
                    'Invoke-WebRequest -Uri "https://github.com/mobile-dev-inc/maestro/releases/latest/download/maestro.zip" '
                    '-OutFile "$env:TEMP\\maestro.zip"; '
                    'Expand-Archive -Path "$env:TEMP\\maestro.zip" -DestinationPath "$env:USERPROFILE\\.maestro" -Force'
                ),
            },
            {
                "title": "Register HARNESS_MAESTRO_BIN (or add bin folder to User PATH)",
                "command": (
                    '$bin = (Get-ChildItem "$env:USERPROFILE\\.maestro" -Filter "maestro.bat" -Recurse | '
                    'Select-Object -First 1).DirectoryName; '
                    '[Environment]::SetEnvironmentVariable("HARNESS_MAESTRO_BIN", (Join-Path $bin "maestro.bat"), "User")'
                ),
            },
            {
                "title": "Verify Maestro discovery in a new shell",
                "command": "python .agents/harness.py maestro capabilities --json",
            },
        ])
    else:
        if not java.get("jdk_17_plus"):
            jdk_cmd = "brew install openjdk@17" if os_name == "macos" else "sudo apt-get update && sudo apt-get install -y openjdk-17-jre"
            steps.append({"title": "Install JDK 17+ (required by Maestro CLI)", "command": jdk_cmd})
        steps.extend([
            {
                "title": "Install Maestro CLI",
                "command": 'curl -fsSL "https://get.maestro.mobile.dev" | bash',
            },
            {
                "title": "Add ~/.maestro/bin to PATH (or set HARNESS_MAESTRO_BIN)",
                "command": 'export PATH="$PATH:$HOME/.maestro/bin"',
            },
            {
                "title": "Verify Maestro discovery",
                "command": "python .agents/harness.py maestro capabilities --json",
            },
        ])

    return {
        "status": "READY" if exe else "NOT_INSTALLED",
        "os": os_name,
        "maestro_cli_available": bool(exe),
        "maestro_executable": exe or "",
        "java": java,
        "env_var": "HARNESS_MAESTRO_BIN",
        "checked_locations": checked,
        "steps": steps,
    }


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


def _safe_assert_labels_from_scenario(scen: dict[str, Any]) -> list[str]:
    labels: list[str] = []
    explicit = scen.get("assert_visible")
    candidates: list[str] = []
    if isinstance(explicit, str):
        candidates.append(explicit)
    elif isinstance(explicit, list):
        candidates.extend(str(x) for x in explicit if isinstance(x, str))
    observed = str(scen.get("observed") or "")
    candidates.extend(_QUOTED_LABEL_RE.findall(observed))
    for cand in candidates:
        cleaned = " ".join(cand.split()).strip()
        if not (2 <= len(cleaned) <= 60):
            continue
        if _SENSITIVE_OR_UNSAFE_ASSERT_RE.search(cleaned):
            continue
        if cleaned not in labels:
            labels.append(cleaned)
    return labels


def render_maestro_yaml_from_session(session: dict[str, Any], *, include_assertions: bool = True) -> str:
    """Convert recorded `phone_e2e` actions into a deterministic `.maestro/<session>.yaml` flow."""
    app_id = str(session.get("application_id") or "com.example.app")
    lines = [
        f"appId: {app_id}",
        f"# Exported from phone_e2e session ({session.get('session_id') or 'default'})",
    ]
    profiles_tested = session.get("profiles_tested") or []
    if profiles_tested:
        lines.append(f"# Profiles tested: {', '.join(str(p) for p in profiles_tested)}")
    lines.extend([
        "---",
        "- launchApp:",
        "    stopApp: false",
    ])
    emitted_assert_texts: set[str] = set()
    emitted_assert_ids: set[str] = set()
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
                txt = str(q["text"])
                lines.extend(["- extendedWaitUntil:", "    visible:", f"      text: {_yaml_quote(txt)}", "    timeout: 5000"])
                if include_assertions and ev.get("found") and txt not in emitted_assert_texts:
                    lines.extend(["- assertVisible:", f"    text: {_yaml_quote(txt)}"])
                    emitted_assert_texts.add(txt)
            elif q.get("resource_id"):
                rid = str(q["resource_id"]).split("/")[-1]
                lines.extend(["- extendedWaitUntil:", "    visible:", f"      id: {_yaml_quote(rid)}", "    timeout: 5000"])
                if include_assertions and ev.get("found") and rid not in emitted_assert_ids:
                    lines.extend(["- assertVisible:", f"    id: {_yaml_quote(rid)}"])
                    emitted_assert_ids.add(rid)
            else:
                lines.append("- waitForAnimationToEnd")
        elif act == "restart":
            lines.extend(["- stopApp", "- launchApp:", "    stopApp: false"])

    for scen in session.get("scenarios") or []:
        if isinstance(scen, dict) and scen.get("status") == "PASS":
            lines.append(f"# Verified scenario {scen.get('id')}: {str(scen.get('title') or '')[:120]}")
            if include_assertions:
                for lbl in _safe_assert_labels_from_scenario(scen):
                    if lbl not in emitted_assert_texts:
                        lines.extend(["- assertVisible:", f"    text: {_yaml_quote(lbl)}"])
                        emitted_assert_texts.add(lbl)

    rendered = "\n".join(lines) + "\n"
    if DESTRUCTIVE_MAESTRO_RE.search(rendered):
        raise ValidationError("MAESTRO_DESTRUCTIVE_BLOCKED: exported YAML contained forbidden destructive Maestro action.")
    return rendered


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
    include_assertions = not bool(getattr(args, "no_assertions", False))
    yaml_text = render_maestro_yaml_from_session(session, include_assertions=include_assertions)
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
        "assertions_included": include_assertions,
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
        raise ValidationError(
            "ENV_BLOCKED: `maestro` CLI is not installed on PATH, HARNESS_MAESTRO_BIN, or ~/.maestro/bin. "
            "Run `python .agents/harness.py maestro install-help` for OS-specific setup."
        )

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


CI_WORKFLOW_SNIPPET = """name: Android Agent Harness CI
on:
  pull_request:
  push:
    branches: [main]
jobs:
  verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4
        with:
          distribution: temurin
          java-version: 17
      - uses: actions/setup-python@v5
        with:
          python-version: '3.12'
      - name: Setup Gradle
        uses: gradle/actions/setup-gradle@v4
      - name: Harness Static Checks
        run: python .agents/harness.py check --all --json
      - name: Harness Unit Tests (All Modules)
        run: python .agents/harness.py test --all
      - name: Roborazzi Visual & UITree Bounds Gate
        run: python .agents/harness.py roborazzi run
"""


def _read_app_id(repo: Path) -> str:
    try:
        import _product
        app_id = str(getattr(_product, "APPLICATION_ID", "") or "").strip()
        if app_id:
            return app_id
    except Exception:
        pass
    return "com.example.app"


def cmd_init(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    """Scaffold starter non-destructive Maestro QA smoke flows + optional CI snippet."""
    from pre_tool_safety import check_write_safety

    app_id = _read_app_id(repo)
    maestro_dir = repo / ".maestro"
    maestro_dir.mkdir(parents=True, exist_ok=True)
    force = bool(getattr(args, "force", False))

    starters = {
        ".maestro/smoke-launch-and-tabs.yaml": (
            f"appId: {app_id}\n"
            "---\n"
            "- launchApp:\n"
            "    stopApp: false\n"
            "- waitForAnimationToEnd\n"
            "# Add your app's top-level tab/screen assertions below:\n"
            "# - tapOn: \"Home\"\n"
            "# - assertVisible: \"Dashboard\"\n"
            "- pressKey: back\n"
        ),
        ".maestro/smoke-rtl-dark.yaml": (
            f"appId: {app_id}\n"
            "---\n"
            "# Run after switching profile: python .agents/harness.py e2e profile set --locale ar --theme dark\n"
            "- launchApp:\n"
            "    stopApp: false\n"
            "- waitForAnimationToEnd\n"
            "- scroll\n"
            "- waitForAnimationToEnd\n"
            "- back\n"
        ),
    }

    created: list[str] = []
    skipped: list[str] = []
    for rel, content in starters.items():
        if DESTRUCTIVE_MAESTRO_RE.search(content):
            raise ValidationError(f"MAESTRO_DESTRUCTIVE_BLOCKED in starter template {rel}")
        safety = check_write_safety(repo, rel, tool_name="maestro_init")
        if safety.get("decision") != "ALLOW":
            raise ValidationError(f"PROTECTED_PATH: {safety.get('reason')}")
        target = repo / rel
        if target.exists() and not force:
            skipped.append(rel)
            continue
        atomic_write_bytes(target, content.encode("utf-8"))
        created.append(rel)

    if getattr(args, "with_ci", False):
        ci_rel = ".github/workflows/android-harness-ci.yml"
        safety = check_write_safety(repo, ci_rel, tool_name="maestro_init")
        if safety.get("decision") != "ALLOW":
            raise ValidationError(f"PROTECTED_PATH: {safety.get('reason')}")
        ci_path = repo / ci_rel
        ci_path.parent.mkdir(parents=True, exist_ok=True)
        if not ci_path.exists() or force:
            atomic_write_bytes(ci_path, CI_WORKFLOW_SNIPPET.encode("utf-8"))
            created.append(ci_rel)
        else:
            skipped.append(ci_rel)

    return {
        "status": "PASS",
        "application_id": app_id,
        "created": created,
        "skipped": skipped,
        "ci_snippet": CI_WORKFLOW_SNIPPET,
    }


def _print_install_help_text(info: dict[str, Any]) -> None:
    print(f"Maestro CLI Setup ({info['os']}) — status: {info['status']}")
    if info["maestro_executable"]:
        print(f"  Executable: {info['maestro_executable']}")
    java = info["java"]
    java_desc = (
        f"JDK {java['version_raw']} ({java['executable']})"
        if java.get("available")
        else "not found (JDK 17+ required)"
    )
    print(f"  Java: {java_desc}")
    print(f"  Override env var: {info['env_var']}")
    print("  Steps:")
    for idx, step in enumerate(info["steps"], start=1):
        print(f"    {idx}. {step['title']}")
        print(f"       {step['command']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capabilities", "list", "run", "export-e2e", "install-help", "init"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
    parser.add_argument("--session", default="default", help="phone_e2e session name")
    parser.add_argument("--task-id", "--task", dest="task_id", default="")
    parser.add_argument("--flow", help="Path to `.maestro/<name>.yaml` flow for `run`")
    parser.add_argument("--out", help="Output `.yaml` path for `export-e2e`")
    parser.add_argument("--no-assertions", action="store_true", help="export-e2e: omit assertVisible checks")
    parser.add_argument("--with-assertions", action="store_true", help="export-e2e: include safe assertVisible checks (default)")
    parser.add_argument("--with-ci", action="store_true", help="init: also write .github/workflows/android-harness-ci.yml")
    parser.add_argument("--force", action="store_true", help="init: overwrite existing starter files")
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
        if args.action == "install-help":
            info = build_install_help(repo)
            if args.json:
                print(json.dumps(info, ensure_ascii=False, indent=2))
            else:
                _print_install_help_text(info)
            return 0
        if args.action == "init":
            print(json.dumps(cmd_init(repo, args), ensure_ascii=False, indent=2))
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
