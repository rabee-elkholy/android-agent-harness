"""Physical-device install/launch with a live adb task log.

Usage:
  python .agents/scripts/run_device.py install
  python .agents/scripts/run_device.py start
  python .agents/scripts/run_device.py install-start
  python .agents/scripts/run_device.py uninstall
"""
from __future__ import annotations

import argparse
import os
import math
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env_codes import (  # noqa: E402
    CLASS_ENV,
    EXIT_ENV,
    FailureVerdict,
    classify_adb_failure,
    emit_env_failure,
    exit_for,
    no_device_verdict,
)
from _gate_results import current_head_sha, gate_artifact_name, read_gate_result, write_gate_result  # noqa: E402
from _live_process import enable_line_buffered_stdio, live_print, run_streaming, step_progress, sublog  # noqa: E402
from _product import (  # noqa: E402
    ALLOW_EMULATOR,
    APPLICATION_ID,
    ASSEMBLE_TASK,
    LAUNCHER,
    PRODUCT_NAME,
)
try:
    from _product import DEVICE_TARGET_POLICY  # type: ignore[attr-defined]  # noqa: E402
except ImportError:  # Backward compatibility with pre-v1.0.2 installations.
    DEVICE_TARGET_POLICY = "allow" if ALLOW_EMULATOR else "physical-only"
from _repo_files import REPO, adb_serial_is_emulator, first_adb_serial, matching_adb_serials  # noqa: E402
from _variants import apk_relative, resolve_or_raise  # noqa: E402
from artifact_set import build_artifact_set, verify_artifact_set  # noqa: E402
from delivery_manifest import build_manifest  # noqa: E402
from _vnext_common import HarnessError, ValidationError, canonical_sha256, read_json, sha256_bytes  # noqa: E402
from _verification_recipes import (  # noqa: E402
    VERIFICATION_RECIPES,
    generate_bounded_walkthrough,
    get_verification_recipes,
)

DEFAULT_ACTIVITY = LAUNCHER
TEMPLATE_PLACEHOLDER_ACTIVITY = "com.example.app/.MainActivity"
ADB_ERROR_MARKERS = (
    "error type", "activity class", "does not exist", "securityexception",
    "exception occurred", "failure [",
)


def _resolve_repo_launcher_activity(repo: Path, actual_application_id: str) -> str:
    """Resolve the real launcher component from setup answers or AndroidManifest.xml when _product.py is unconfigured."""
    answers_file = repo / ".harness-setup" / "answers.json"
    if answers_file.is_file():
        try:
            answers = read_json(answers_file)
            ans_launcher = str((answers or {}).get("launcher") or "").strip()
            if ans_launcher and ans_launcher != TEMPLATE_PLACEHOLDER_ACTIVITY:
                return ans_launcher
        except (OSError, ValueError, ValidationError):
            pass
    try:
        from wizard.discovery import discover_launchers

        app_ids = [actual_application_id] if actual_application_id and actual_application_id != "com.example.app" else None
        discovered = discover_launchers(repo, application_ids=app_ids)
        if discovered:
            return discovered[0]
    except (OSError, ValueError, ImportError):
        pass
    return ""


def adb_result_ok(code: int, log: str) -> bool:
    lowered = str(log or "").lower()
    return code == 0 and not any(marker in lowered for marker in ADB_ERROR_MARKERS)


def _active_install_context() -> tuple[str, str]:
    """Return (active_status, active_mobile_skip_sha256) for causal skip/install tracking."""
    try:
        from mutation_guard import active_plan
        active = active_plan(REPO) or {}
    except Exception:
        return "", ""
    status = str(active.get("status") or "").upper()
    if status != "VERIFYING":
        return status, ""
    task_id = str(active.get("task_id") or "")
    if not task_id:
        return status, ""
    state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
    current_path = state / "tasks" / task_id / "current-run.json"
    if not current_path.is_file():
        return status, ""
    try:
        from evidence_store import EvidenceStore
        current_run = read_json(current_path)
        snapshot = str(current_run.get("delivery_snapshot_sha256") or "")
        run_id = str(current_run.get("run_id") or "")
        if not snapshot or not run_id:
            return status, ""
        skip_rec = EvidenceStore(state).read(snapshot, run_id, "mobile_validation_skip")
        if str(skip_rec.get("status") or "").upper() == "SKIPPED":
            return status, str(skip_rec.get("artifact_sha256") or "")
    except (OSError, ValueError, ValidationError):
        return status, ""
    return status, ""


def record_device(
    action: str,
    status: str,
    exit_code: int,
    serial: str | None,
    env_class: str = "",
    detail: str = "",
    artifact_set_sha: str = "",
    install_reference: str = "",
    application_id: str = "",
    target_user: str = "",
    preexisting_package: bool | None = None,
    startup_probe: dict | None = None,
) -> None:
    payload = {
        "schema_version": 2,
        "action": action,
        "status": status,
        "exit_code": exit_code,
        "env_class": env_class,
        "serial_sha256": sha256_bytes(serial.encode("utf-8")) if serial else None,
        "git_sha": current_head_sha(),
        "detail": detail,
    }
    if artifact_set_sha:
        payload["artifact_set_sha256"] = artifact_set_sha
    if install_reference:
        payload["install_reference"] = install_reference
    if application_id:
        payload["application_id"] = application_id
    if target_user:
        payload["target_user"] = target_user
    if preexisting_package is not None:
        payload["preexisting_package"] = preexisting_package
    if startup_probe is not None:
        payload['startup_probe'] = startup_probe
    if action in ("install", "install-start"):
        active_status, skip_sha = _active_install_context()
        if active_status == "READY_FOR_DELIVERY":
            payload["post_ready_check"] = True
        elif skip_sha:
            payload["supersedes_mobile_skip_sha256"] = skip_sha
    name = "device_install" if action in ("install", "install-start") else "device_launch" if action == "start" else "device"
    write_gate_result(name, payload)
    write_gate_result("device", payload)


def _emit_device_not_installed_guidance(reason: str) -> None:
    live_print(
        f"[!] DEVICE_NOT_INSTALLED: The APK was NOT installed or launched on any device ({reason}).",
        err=True,
    )
    live_print(
        "[!] DO NOT present the Mobile Verification Walkthrough or claim the build is installed!",
        err=True,
    )
    live_print("NEXT_ACTION=CONNECT_DEVICE_AND_RETRY: invoke ask_question tool in this turn (DEVELOPER_ACTION)")
    live_print("TOOL_CALL_REQUIRED=ask_question")
    live_print(
        "NEXT_INSTRUCTIONS=The APK could NOT be installed on the phone ("
        + reason
        + "). Invoke `ask_question` immediately (ZERO chat prose before the tool call) to inform the developer and offer: "
        "(1) 'Connected phone — retry install now' (`python .agents/harness.py device install-start`), or "
        "(2) 'Skip phone installation'. NEVER present the 3-section Mobile Verification Walkthrough until `device install-start` succeeds with `[+] Launched`."
    )


def require_serial(explicit: str | None, action: str = "install") -> str:
    policy = str(DEVICE_TARGET_POLICY or ("allow" if ALLOW_EMULATOR else "physical-only"))
    if explicit:
        serial = explicit
    else:
        matches = matching_adb_serials(policy=policy)
        if not matches:
            verdict = no_device_verdict()
            record_device(action, "ENV", EXIT_ENV, None, verdict.env_class, verdict.reason)
            emit_env_failure(verdict, "run_device.py")
            _emit_device_not_installed_guidance(verdict.reason)
            sys.exit(EXIT_ENV)
        if len(matches) > 1:
            verdict = FailureVerdict(
                CLASS_ENV,
                f"Multiple matching target devices detected ({', '.join(matches)}). Specify device explicitly via --serial <serial>.",
            )
            record_device(action, "ENV", EXIT_ENV, None, verdict.env_class, verdict.reason)
            emit_env_failure(verdict, "run_device.py")
            _emit_device_not_installed_guidance(verdict.reason)
            sys.exit(EXIT_ENV)
        serial = matches[0]
    is_emulator = adb_serial_is_emulator(serial)
    if policy == "physical-only" and is_emulator:
        verdict = FailureVerdict(
            CLASS_ENV,
            "Emulator targeting is forbidden by project policy. Connect a physical device.",
        )
        record_device(action, "ENV", EXIT_ENV, serial, verdict.env_class, verdict.reason)
        emit_env_failure(verdict, "run_device.py", serial=serial)
        _emit_device_not_installed_guidance(verdict.reason)
        sys.exit(EXIT_ENV)
    if policy == "emulator-only" and not is_emulator:
        verdict = FailureVerdict(CLASS_ENV, "Physical-device targeting is forbidden by project policy. Start an emulator.")
        record_device(action, "ENV", EXIT_ENV, serial, verdict.env_class, verdict.reason)
        emit_env_failure(verdict, "run_device.py", serial=serial)
        _emit_device_not_installed_guidance(verdict.reason)
        sys.exit(EXIT_ENV)
    return serial



def run_adb(serial: str, adb_args: list[str], label: str) -> tuple[int, str]:
    live_print(f"[*] adb -s {serial} {' '.join(adb_args)}")
    code, log, _ = run_streaming(
        ["adb", "-s", serial, *adb_args],
        cwd=str(REPO),
        heartbeat_sec=10.0,
        should_echo=lambda line: bool(line.strip()),
        label=label,
    )
    return code, log


def resolve_target_user(serial: str, requested: str | None) -> str:
    value = str(requested) if requested is not None else "current"
    if value == "current":
        try:
            result = subprocess.run(
                ["adb", "-s", serial, "shell", "am", "get-current-user"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=10.0,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise HarnessError("cannot resolve the current Android user") from exc
        if result.returncode != 0:
            raise HarnessError("cannot resolve the current Android user")
        value = result.stdout.strip()
    if not value.isascii() or not value.isdecimal():
        raise HarnessError("target user must resolve to one numeric Android user id")
    return str(int(value))


def probe_startup(transport, expected_resource_id: str | None, timeout: float) -> dict:
    """Observe startup without UI actions or raw hierarchy/log persistence.

    Foreground + installed APK identity is mandatory. A hierarchy alone makes no
    visual claim; only a supplied exact resource ID can establish a screen assertion.
    """
    from _adb_core import parse_ui_hierarchy, find_nodes
    from journey_runner import ForegroundMismatch
    result = {'schema_version': 1, 'status': 'ENV', 'foreground': 'UNAVAILABLE',
              'hierarchy': 'UNAVAILABLE', 'screen_assertion': 'NOT_REQUESTED',
              'detail': 'Startup device or installed artifact evidence is unavailable'}
    if expected_resource_id:
        result['expected_resource_id_sha256'] = sha256_bytes(expected_resource_id.encode('utf-8'))
        result['screen_assertion'] = 'UNAVAILABLE'
    deadline = time.monotonic() + timeout
    transport.deadline = min(transport.deadline, deadline)
    try:
        while True:
            try:
                transport.check_identity()
            except ForegroundMismatch:
                if time.monotonic() >= deadline:
                    result.update(status='FAIL', foreground='FAIL', detail='Target application/user did not reach the foreground')
                    return result
                time.sleep(min(0.2, max(0, deadline - time.monotonic())))
                continue
            result['foreground'] = 'PASS'
            result['installed_artifact'] = 'PASS'
            try:
                raw = transport.call(['exec-out', 'uiautomator', 'dump', '/dev/tty'], min(3, max(0.01, deadline - time.monotonic())))
                nodes = parse_ui_hierarchy(raw)
            except (OSError, TimeoutError, subprocess.TimeoutExpired):
                nodes = []
            # A disconnect, foreground switch or user switch during the dump cannot pass.
            transport.check_identity()
            result['hierarchy'] = 'OBSERVED' if nodes else 'UNAVAILABLE'
            if not expected_resource_id:
                transport.verify_installed_artifact()
                result.update(status='PASS', detail='Installed APK and foreground verified; screen content still needs the walkthrough')
                return result
            if not nodes:
                result['detail'] = 'Expected startup element cannot be checked because the UI hierarchy is unavailable'
                return result
            matches = [node for node in find_nodes(nodes, resource_id=expected_resource_id, exact=True)
                       if node.resource_id == expected_resource_id and node.package == transport.package
                       and node.width > 0 and node.height > 0]
            if len(matches) == 1:
                transport.verify_installed_artifact()
                result.update(status='PASS', screen_assertion='PASS', detail='Expected startup element observed in the verified application')
                return result
            if len(matches) > 1 or time.monotonic() >= deadline:
                result.update(status='FAIL', screen_assertion='FAIL', detail='Expected startup element is missing, invisible or ambiguous')
                return result
            time.sleep(min(0.2, max(0, deadline - time.monotonic())))
    except (OSError, TimeoutError, subprocess.TimeoutExpired, ValidationError):
        return result


def check_startup(serial, application_id, target_user, artifact_set, expected_resource_id, timeout):
    from journey_runner import AdbTransport
    hashes = [item.get('sha256') for item in (artifact_set or {}).get('members', [])]
    if not hashes or any(not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value) for value in hashes):
        return {'schema_version': 1, 'status': 'ENV', 'detail': 'Assembled APK member checksums are unavailable'}
    try:
        transport = AdbTransport(serial, application_id, hashes, target_user=target_user)
    except ValidationError:
        return {'schema_version': 1, 'status': 'ENV', 'detail': 'Selected startup device/user identity is invalid'}
    return probe_startup(transport, expected_resource_id, timeout)


def _read_harness_version(repo: Path) -> str:
    for candidate in (
        repo / ".agents" / "VERSION",
        repo / "agents" / "VERSION",
        Path(__file__).resolve().parent.parent / "VERSION",
    ):
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8").strip()
    return "1.0.0"


def _gate_passed(state_root: Path, current_run: dict, gate_name: str) -> bool:
    snapshot = str(current_run.get("delivery_snapshot_sha256") or "")
    run_id = str(current_run.get("run_id") or "")
    change_set = str(current_run.get("change_set_sha256") or "")
    if not change_set and current_run.get("manifest"):
        try:
            from _vnext_common import read_json
            manifest_p = Path(str(current_run["manifest"]))
            if manifest_p.is_file():
                change_set = str(read_json(manifest_p).get("change_set_sha256") or "")
        except (OSError, ValueError, ImportError, ValidationError):
            pass
    if snapshot and run_id and change_set:
        try:
            from evidence_store import EvidenceStore
            from final_verifier import _validate_artifact
            store = EvidenceStore(state_root)
            harness_version = _read_harness_version(REPO)
            record, error = _validate_artifact(store, snapshot, change_set, run_id, gate_name, harness_version)
            if error is None:
                return True
            res_path = state_root / "results" / f"{gate_name}.json"
            if res_path.is_file():
                from _vnext_common import read_json
                res_data = read_json(res_path)
                if (
                    res_data.get("delivery_snapshot_sha256") == snapshot
                    and res_data.get("change_set_sha256") == change_set
                    and str(res_data.get("status") or "").upper() == "PASS"
                ):
                    producer_defaults = {
                        "assemble": "run_gradle_task",
                        "preflight": "preflight_check",
                        "localization": "check_strings",
                        "room": "room_guard",
                        "unit_tests": "run_tests_gate",
                        "device_install": "run_device",
                        "device_launch": "run_device",
                    }
                    producer = str(res_data.get("producer") or producer_defaults.get(gate_name) or gate_name).replace(".py", "").replace("-", "_")
                    store.write(
                        snapshot=snapshot,
                        run_id=run_id,
                        name=gate_name,
                        producer=producer,
                        harness_version=str(res_data.get("harness_version") or harness_version),
                        change_set=change_set,
                        status="PASS",
                        exit_code=int(res_data.get("exit_code") or 0),
                        detail=str(res_data.get("detail") or "bridged on-the-fly from results cache"),
                    )
                    record, err2 = _validate_artifact(store, snapshot, change_set, run_id, gate_name, harness_version)
                    return err2 is None
            return False
        except Exception:
            return False
    return False


def _handle_status(args: argparse.Namespace) -> int:
    policy = str(DEVICE_TARGET_POLICY or ("allow" if ALLOW_EMULATOR else "physical-only"))
    all_devices = matching_adb_serials(policy="allow")
    policy_devices = matching_adb_serials(policy=policy)
    live_print(f"[*] Target policy: {policy}")
    if not all_devices:
        live_print("[-] No connected Android devices or emulators detected via adb.")
        return 0
    live_print(f"[+] Detected devices ({len(all_devices)}):")
    for s in all_devices:
        kind = "emulator" if adb_serial_is_emulator(s) else "physical"
        eligible = "eligible" if s in policy_devices else "ineligible (policy)"
        live_print(f"    - {s} ({kind}, {eligible})")
    if policy_devices:
        live_print(f"[*] Default resolved target: {policy_devices[0]}")
    else:
        live_print(f"[!] No devices match current policy ({policy})")
    return 0


def _discover_ios_xcode_project(repo: Path) -> tuple[str, Path | None, str]:
    """Discover .xcworkspace or .xcodeproj in iosApp/, ios/, appleApp/, or repo root."""
    search_dirs = [repo / "iosApp", repo / "ios", repo / "appleApp", repo]
    for base in search_dirs:
        if not base.is_dir():
            continue
        workspaces = sorted(
            p for p in base.glob("*.xcworkspace")
            if p.is_dir() and not p.parent.name.endswith(".xcodeproj")
        )
        if workspaces:
            ws = workspaces[0]
            return "-workspace", ws, ws.stem
        projects = sorted(p for p in base.glob("*.xcodeproj") if p.is_dir())
        if projects:
            proj = projects[0]
            return "-project", proj, proj.stem
    return "", None, ""


def _list_ios_simulators() -> list[dict]:
    """Return available iOS simulators from `xcrun simctl list devices available -j`."""
    import json

    try:
        proc = subprocess.run(
            ["xcrun", "simctl", "list", "devices", "available", "-j"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=15.0,
        )
        if proc.returncode != 0:
            return []
        data = json.loads(proc.stdout or "{}")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return []
    devices_map = data.get("devices") or {}
    sims: list[dict] = []
    for runtime, dev_list in devices_map.items():
        if "ios" not in runtime.lower() or not isinstance(dev_list, list):
            continue
        for d in dev_list:
            if not isinstance(d, dict) or not d.get("isAvailable", True):
                continue
            udid = str(d.get("udid") or "").strip()
            name = str(d.get("name") or "").strip()
            state = str(d.get("state") or "").strip()
            if udid and name:
                sims.append({"udid": udid, "name": name, "state": state, "runtime": runtime})
    sims.sort(
        key=lambda item: (
            0 if item["state"].lower() == "booted" else 1,
            0 if "iphone" in item["name"].lower() else 1,
            item["name"],
        )
    )
    return sims


def _handle_ios_status(args: argparse.Namespace) -> int:
    flag, xc_path, scheme = _discover_ios_xcode_project(REPO)
    if xc_path is not None:
        rel_xc = xc_path.relative_to(REPO).as_posix()
        live_print(f"[+] Discovered iOS Xcode target: {rel_xc} (flag: {flag}, default scheme: {scheme})")
    else:
        live_print("[-] No iOS Xcode project (.xcodeproj / .xcworkspace) found under iosApp/ or repo root.")

    if sys.platform != "darwin":
        live_print(f"[-] Host OS is '{sys.platform}'; iOS Simulator and Xcode builds require macOS (darwin).")
        return 0

    try:
        xc_proc = subprocess.run(
            ["xcodebuild", "-version"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=10.0,
        )
        if xc_proc.returncode == 0 and xc_proc.stdout.strip():
            ver_line = " | ".join(line.strip() for line in xc_proc.stdout.strip().splitlines() if line.strip())
            live_print(f"[+] Xcode: {ver_line}")
        else:
            live_print("[!] xcodebuild is not available or Xcode command-line tools are not configured.")
    except (OSError, subprocess.TimeoutExpired):
        live_print("[!] xcodebuild executable not found on PATH.")

    sims = _list_ios_simulators()
    if not sims:
        live_print("[-] No available iOS Simulators reported by `xcrun simctl`.")
        return 0
    live_print(f"[+] Available iOS Simulators ({len(sims)}):")
    for s in sims[:10]:
        live_print(f"    - {s['name']} [{s['udid']}] ({s['state']})")
    live_print(f"[*] Default resolved iOS Simulator: {sims[0]['name']} ({sims[0]['udid']})")
    return 0


def _select_ios_simulator(requested: str | None) -> dict | None:
    sims = _list_ios_simulators()
    if not sims:
        return None
    if not requested:
        return sims[0]
    req = requested.strip().lower()
    for s in sims:
        if s["udid"].lower() == req or s["name"].lower() == req:
            return s
    for s in sims:
        if req in s["name"].lower():
            return s
    return None


def _run_ios_build(args: argparse.Namespace) -> tuple[int, Path | None, dict | None]:
    if sys.platform != "darwin":
        live_print(f"[FAIL] iOS builds require macOS (current host: {sys.platform}).", err=True)
        return EXIT_ENV, None, None
    flag, xc_path, default_scheme = _discover_ios_xcode_project(REPO)
    if xc_path is None:
        live_print("[FAIL] No iOS Xcode project (.xcodeproj or .xcworkspace) found under iosApp/ or repo root.", err=True)
        return 1, None, None
    scheme = str(getattr(args, "scheme", None) or default_scheme).strip()
    sim = _select_ios_simulator(getattr(args, "simulator", None))
    if sim is None:
        live_print("[FAIL] No available iOS Simulator found via `xcrun simctl list devices available`.", err=True)
        return EXIT_ENV, None, None
    derived_data = (REPO / ".agents" / "state" / "ios-derived-data") if (REPO / ".agents").is_dir() else (REPO / "build" / "ios-derived-data")
    derived_data.mkdir(parents=True, exist_ok=True)
    cmd = [
        "xcodebuild",
        flag,
        str(xc_path),
        "-scheme",
        scheme,
        "-configuration",
        "Debug",
        "-sdk",
        "iphonesimulator",
        "-destination",
        f"id={sim['udid']}",
        "-derivedDataPath",
        str(derived_data),
        "build",
    ]
    live_print(f"[*] Building iOS scheme '{scheme}' for simulator {sim['name']} ({sim['udid']})...")
    with step_progress(f"Building iOS app ({scheme})"):
        code, _log, _ = run_streaming(
            cmd,
            cwd=str(REPO),
            heartbeat_sec=10.0,
            should_echo=lambda line: any(tok in line for tok in ("error:", "warning:", "BUILD ", "Compiling", "Linking")),
            label="xcodebuild",
        )
    if code != 0:
        live_print(f"[FAIL] xcodebuild failed with exit code {code}.", err=True)
        return 1, None, sim
    products_dir = derived_data / "Build" / "Products" / "Debug-iphonesimulator"
    all_apps = sorted(p for p in products_dir.glob("*.app") if p.is_dir()) if products_dir.is_dir() else []
    apps = [
        p for p in all_apps
        if not p.stem.lower().endswith(("-runner", "tests", "uitests"))
    ] or all_apps
    if not apps:
        live_print(f"[FAIL] Build succeeded but no .app bundle was found in {products_dir}.", err=True)
        return 1, None, sim
    apps.sort(key=lambda p: (0 if p.stem.lower() == scheme.lower() else 1, p.name))
    live_print(f"[+] Built iOS app bundle: {apps[0]}")
    return 0, apps[0], sim


def _extract_ios_bundle_id(app_path: Path) -> str:
    info_plist = app_path / "Info.plist"
    if not info_plist.is_file():
        return ""
    for cmd in (
        ["plutil", "-extract", "CFBundleIdentifier", "raw", "-o", "-", str(info_plist)],
        ["/usr/libexec/PlistBuddy", "-c", "Print :CFBundleIdentifier", str(info_plist)],
    ):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=5.0)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            continue
    return ""


def _handle_ios_run(args: argparse.Namespace) -> int:
    code, app_path, sim = _run_ios_build(args)
    if code != 0 or app_path is None or sim is None:
        return code or 1
    udid = sim["udid"]
    if sim["state"].lower() != "booted":
        live_print(f"[*] Booting iOS Simulator {sim['name']} ({udid})...")
        subprocess.run(["xcrun", "simctl", "boot", udid], capture_output=True, check=False, timeout=30.0)
    subprocess.run(["open", "-a", "Simulator"], capture_output=True, check=False, timeout=10.0)
    live_print(f"[*] Installing {app_path.name} on simulator {udid}...")
    inst = subprocess.run(
        ["xcrun", "simctl", "install", udid, str(app_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=60.0,
    )
    if inst.returncode != 0:
        live_print(f"[FAIL] xcrun simctl install failed: {inst.stderr.strip() or inst.stdout.strip()}", err=True)
        return 1
    bundle_id = _extract_ios_bundle_id(app_path) or APPLICATION_ID
    live_print(f"[*] Launching {bundle_id} on simulator {udid}...")
    launch = subprocess.run(
        ["xcrun", "simctl", "launch", udid, bundle_id],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=30.0,
    )
    if launch.returncode != 0:
        live_print(f"[FAIL] xcrun simctl launch failed: {launch.stderr.strip() or launch.stdout.strip()}", err=True)
        return 1
    live_print(f"[+] Launched iOS app '{bundle_id}' on {sim['name']} ({udid}): {launch.stdout.strip()}")
    return 0


def _device_verification_disabled() -> bool:
    try:
        import _product
        return str(getattr(_product, "DEVICE_VERIFICATION_MODE", "") or "").strip().lower() == "disabled"
    except Exception:
        return False


def _check_device_prerequisites(args: argparse.Namespace) -> int | None:
    if getattr(args, "force", False) or args.action in (
        "uninstall", "signoff", "skip-validation", "status", "ios-status", "ios-build", "ios-run"
    ):
        return None
    try:
        from mutation_guard import active_plan
        from _vnext_common import read_json
        active = active_plan(REPO)
    except Exception:
        return None
    status = str(active.get("status") or "")
    if status == "IMPLEMENTING":
        live_print(
            "[FAIL] Device operation is blocked during IMPLEMENTING. For diagnostic/debug builds without reviewers, "
            "run 'python .agents/harness.py debug install' (and 'python .agents/harness.py debug logs' to read logcat). "
            "For final verification, transition via 'python .agents/scripts/workflow.py prepare-verification' first.",
            err=True,
        )
        return EXIT_ENV
    if status == "READY_FOR_DELIVERY" and args.action in ("install", "start", "install-start"):
        task_id = str(active.get("task_id") or "")
        expected_run_id = str(active.get("ready_run_id") or active.get("verification_run_id") or "")
        try:
            from workflow import assert_active_run_fresh
            assert_active_run_fresh(REPO, task_id, expected_run_id or None, allow_completed=True)
        except Exception as exc:
            live_print(f"[FAIL] {exc}", err=True)
            return EXIT_ENV
        return None
    if status == "VERIFYING" and args.action in ("install", "start", "install-start"):
        task_id = str(active.get("task_id") or "")
        state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
        current_path = state / "tasks" / task_id / "current-run.json"
        if not current_path.is_file():
            live_print(
                "[FAIL] Verification run is not initialized. Run 'python .agents/scripts/workflow.py prepare-verification' first.",
                err=True,
            )
            return EXIT_ENV
        try:
            from _vnext_common import read_json
            current_run = read_json(current_path)
            from workflow import verification_engine_freshness
            engine = verification_engine_freshness(REPO, task_id, current_run)
            if not engine["fresh"]:
                live_print(f"[FAIL] {engine['reason']}", err=True)
                return EXIT_ENV
            current_task_id = str(current_run.get("task_id") or "")
            if not current_task_id or current_task_id != task_id:
                live_print(
                    f"[FAIL] Verification run task mismatch: active task expects '{task_id}', but current-run is '{current_task_id}'.",
                    err=True,
                )
                return EXIT_ENV
            snapshot = str(current_run.get("delivery_snapshot_sha256") or "")
            if not snapshot:
                live_print(
                    "[FAIL] Verification run is missing delivery_snapshot_sha256.",
                    err=True,
                )
                return EXIT_ENV
            from delivery_manifest import build_manifest
            current_snapshot = str(build_manifest(REPO).get("delivery_snapshot_sha256") or "")
            if not current_snapshot or current_snapshot != snapshot:
                live_print(
                    f"[FAIL] Stale delivery snapshot in current-run ({snapshot} != active {current_snapshot}).",
                    err=True,
                )
                return EXIT_ENV
            run_id = str(current_run.get("run_id") or "")
            expected_run_id = str(active.get("verification_run_id") or "")
            if not run_id or (expected_run_id and run_id != expected_run_id):
                live_print(
                    f"[FAIL] Verification run mismatch: active task expects run '{expected_run_id}', but current-run is '{run_id}'.",
                    err=True,
                )
                return EXIT_ENV
            policy_path = Path(str(current_run.get("policy") or ""))
            if not policy_path.is_file():
                live_print(
                    f"[FAIL] Verification policy artifact is missing: {policy_path}.",
                    err=True,
                )
                return EXIT_ENV
            policy = read_json(policy_path)
            manifest_path = Path(str(current_run.get("manifest") or ""))
            recorded_manifest = read_json(manifest_path) if manifest_path.is_file() else {}
            task_changes = recorded_manifest.get("task_changes") if "task_changes" in recorded_manifest else None
            from final_verifier import validate_policy_artifact
            # A later review round binds its policy to the current change set; without it the
            # re-derived policy never matches and every round-2 install is refused (certification O36).
            expected_policy, policy_error, _ = validate_policy_artifact(
                REPO, active, policy, state, policy_path,
                current_change_set=str(current_run.get("change_set_sha256") or recorded_manifest.get("change_set_sha256") or "") or None,
                task_changes=task_changes,
            )
            if policy_error:
                live_print(f"[FAIL] Invalid verification policy: {policy_error}.", err=True)
                return EXIT_ENV
            required_gates = set(expected_policy.get("gates") or [])
            if not required_gates:
                live_print("[FAIL] Verification policy defines no required gates.", err=True)
                return EXIT_ENV
            if "preflight" in required_gates and not _gate_passed(state, current_run, "preflight"):
                live_print("[FAIL] Pipeline order violation: preflight_check must pass before device deployment.", err=True)
                return EXIT_ENV
            if "unit_tests" in required_gates and not _gate_passed(state, current_run, "unit_tests"):
                live_print("[FAIL] Pipeline order violation: run_tests_gate must pass before device deployment.", err=True)
                return EXIT_ENV
            reviewers = list(expected_policy.get("reviewers") or [])
            if reviewers:
                try:
                    from evidence_store import EvidenceStore
                    from final_verifier import _validate_artifact
                    store = EvidenceStore(state)
                    harness_version = _read_harness_version(REPO)
                    change_set = str(current_run.get("change_set_sha256") or "")
                    rev_record, rev_error = _validate_artifact(store, snapshot, change_set, run_id, "reviews", harness_version)
                    if rev_error is not None:
                        live_print(f"[FAIL] Pipeline order violation: required reviews must pass before device deployment ({rev_error}).", err=True)
                        return EXIT_ENV
                    rev_ev = rev_record.get("evidence") or {}
                    if not rev_ev.get("developer_override"):
                        covered = set(rev_ev.get("reviewers") or [])
                        if not set(reviewers) <= covered:
                            live_print("[FAIL] Pipeline order violation: required reviewer coverage is incomplete before device deployment.", err=True)
                            return EXIT_ENV
                        if rev_ev.get("blocking_findings"):
                            live_print("[FAIL] Pipeline order violation: reviews contain unresolved blocking findings before device deployment.", err=True)
                            return EXIT_ENV
                except Exception as exc:
                    live_print(f"[FAIL] Pipeline order violation: required reviews check failed: {exc}", err=True)
                    return EXIT_ENV
        except Exception as exc:
            live_print(f"[FAIL] Failed to verify device prerequisites: {exc}", err=True)
            return EXIT_ENV
    return None


def _handle_signoff(args: argparse.Namespace) -> int:
    # Mode changes cannot race with a live complete-walkthrough replay. Acquire
    # this lock before any central state lock, matching the automatic runner.
    from mutation_guard import active_plan
    from evidence_store import StateLock
    try:
        task_id = args.task_id or str((active_plan(REPO) or {}).get("task_id") or "")
    except Exception:
        return _record_signoff(args)
    state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
    plan_path = state / "tasks" / task_id / "plan.json"
    try:
        plan = read_json(plan_path) if task_id and plan_path.is_file() else {}
        if (plan.get("verification_contract") or {}).get("device_validation") == "manual_or_automatic":
            with StateLock(state / "device-validation-execution"):
                return _record_signoff(args)
        return _record_signoff(args)
    except HarnessError as exc:
        live_print(f"[FAIL] Device validation choice could not be recorded: {exc}", err=True)
        return 1


def _record_signoff(args: argparse.Namespace) -> int:
    import os
    from mutation_guard import active_plan
    from _vnext_common import read_json, canonical_sha256, ValidationError
    from workflow import assert_active_run_fresh
    task_id = args.task_id
    if not task_id:
        try:
            active = active_plan(REPO)
            task_id = str(active.get("task_id") or "")
        except Exception:
            task_id = ""
    if not task_id:
        live_print("[FAIL] --task-id is required for device sign-off.", err=True)
        return 1

    # Invariant: human device sign-off must not be self-certified by the implementation agent
    verdict = str(args.verdict or "PASS").upper()
    source = getattr(args, "source", None) or os.environ.get("HARNESS_AUTHORITY_SOURCE")
    if verdict == "PASS":
        if not source or source not in ("developer_terminal", "host_native", "conversation"):
            live_print(
                "[FAIL] Device sign-off with verdict PASS requires explicit developer authority via "
                "--source developer_terminal, host_native, or conversation.",
                err=True,
            )
            return 1
        if source == "host_native":
            token = getattr(args, "approval_token", None) or os.environ.get("HARNESS_APPROVAL_TOKEN")
            if not token:
                live_print("[FAIL] host_native device sign-off requires verified host primitive/token.", err=True)
                return 1

    proof_ref = str(args.proof_reference or "").strip()
    if not proof_ref:
        live_print("[FAIL] --proof-reference is required for device sign-off.", err=True)
        return 1

    state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
    try:
        current_run = assert_active_run_fresh(REPO, task_id, allow_completed=True)
    except Exception as exc:
        live_print(f"[FAIL] Active run freshness check failed for device sign-off: {exc}", err=True)
        return 1

    snapshot = str(current_run.get("delivery_snapshot_sha256") or "")
    run_id = str(current_run.get("run_id") or "")
    change_set = str(current_run.get("change_set_sha256") or "")
    plan_path = state / "tasks" / task_id / "plan.json"
    plan = read_json(plan_path) if plan_path.is_file() else {}
    criterion_ids = sorted(set(getattr(args, "criterion_id", None) or []))
    if criterion_ids:
        from verification_contract import validate_contract
        try:
            contract = validate_contract(plan.get("verification_contract") or {})
            allowed_ids = {c["id"] for c in contract["criteria"] if c["method"] == "manual"
                           or (contract.get("device_validation") == "manual_or_automatic" and c["method"] == "journey")}
            if not set(criterion_ids) <= allowed_ids:
                raise ValidationError("sign-off criteria must be approved manual or alternative walkthrough criteria")
        except ValidationError as exc:
            live_print(f"[FAIL] {exc}", err=True)
            return 1

    from evidence_store import EvidenceStore
    store = EvidenceStore(state)
    harness_version = _read_harness_version(REPO)

    # Idempotency check: repeated identical signoff returns 0 without corrupting store
    try:
        existing = store.read(snapshot, run_id, "device_signoff")
        existing_ev = existing.get("evidence") or {}
        if (
            str(existing.get("status") or "").upper() == verdict
            and existing_ev.get("proof_reference") == proof_ref
            and existing_ev.get("criterion_ids", []) == criterion_ids
        ):
            if (plan.get("verification_contract") or {}).get("device_validation") != "manual_or_automatic":
                live_print(f"[SUCCESS] Device sign-off already recorded (idempotent): verdict={verdict} for task {task_id}")
                return 0
    except (OSError, ValueError, ValidationError):
        pass

    install_sha = ""
    install_ev = {}
    if verdict == "PASS":
        try:
            rec_inst = store.read(snapshot, run_id, "device_install")
            install_ev = rec_inst.get("evidence") or {}
            if str(rec_inst.get("status") or "").upper() == "PASS":
                install_sha = str(install_ev.get("artifact_set_sha256") or "") or "PASS"
        except (OSError, ValueError, ValidationError):
            pass

        if not install_sha:
            live_print(f"[FAIL] Device sign-off requires prior successful device_install evidence for run {run_id[:12]}.", err=True)
            return 1

        launch_sha = ""
        launch_ev = {}
        try:
            rec_launch = store.read(snapshot, run_id, "device_launch")
            launch_ev = rec_launch.get("evidence") or {}
            if str(rec_launch.get("status") or "").upper() == "PASS":
                launch_sha = str(launch_ev.get("artifact_set_sha256") or "") or "PASS"
        except (OSError, ValueError, ValidationError):
            pass

        if not launch_sha:
            live_print(f"[FAIL] Device sign-off requires prior successful device_launch evidence for run {run_id[:12]}.", err=True)
            return 1

        assemble_sha = ""
        try:
            rec_asm = store.read(snapshot, run_id, "assemble")
            assemble_ev = rec_asm.get("evidence") or {}
            assemble_sha = str(assemble_ev.get("artifact_set_sha256") or (assemble_ev.get("artifact_set") or {}).get("artifact_set_sha256") or "")
        except (OSError, ValueError, ValidationError):
            pass

        if assemble_sha and install_sha and install_sha != "PASS" and assemble_sha != install_sha:
            live_print(
                f"[FAIL] Device sign-off artifact set mismatch: assemble ({assemble_sha[:12]}) != device_install ({install_sha[:12]}).",
                err=True,
            )
            return 1

        if launch_sha and launch_sha != "PASS" and install_sha and install_sha != "PASS" and launch_sha != install_sha:
            live_print(
                f"[FAIL] Device sign-off artifact set mismatch: device_launch ({launch_sha[:12]}) != device_install ({install_sha[:12]}).",
                err=True,
            )
            return 1

    final_art_sha = install_sha if (install_sha and install_sha != "PASS") else (install_ev.get("artifact_set_sha256") or "")
    tier = "HARD_ENFORCED" if source == "host_native" else "RULE_ENFORCED"
    store.write(
        snapshot=snapshot,
        run_id=run_id,
        name="device_signoff",
        producer="developer_approval",
        harness_version=harness_version,
        change_set=change_set,
        status=verdict,
        evidence={
            "task_id": task_id,
            "plan_sha256": plan.get("plan_sha256") or "",
            "run_id": run_id,
            "delivery_snapshot_sha256": snapshot,
            "change_set_sha256": change_set,
            "artifact_set_sha256": final_art_sha,
            "approval_source": source or "developer_terminal",
            "enforcement_tier": tier,
            "proof_reference": proof_ref,
            "proof_reference_sha256": canonical_sha256(proof_ref),
            "verdict": verdict,
            "criterion_ids": criterion_ids,
            "target_user": str(install_ev.get("target_user") or install_ev.get("user") or getattr(args, "user", None) or "0"),
            "serial_sha256": str(install_ev.get("serial_sha256") or install_ev.get("serial_hash") or ""),
            "serial_hash": str(install_ev.get("serial_sha256") or install_ev.get("serial_hash") or ""),
            "application_id": str(install_ev.get("application_id") or APPLICATION_ID),
            "signer": os.environ.get("USERNAME") or os.environ.get("USER") or "developer",
        },
        allow_pass_retry=True,
    )
    if (plan.get("verification_contract") or {}).get("device_validation") == "manual_or_automatic":
        from verification_contract import bind_evidence
        from evidence_store import StateLock
        with StateLock(state):
            assert_active_run_fresh(REPO, task_id, allow_completed=True)
            signoff = store.read(snapshot, run_id, "device_signoff")
            store.write(snapshot=snapshot, run_id=run_id, name="device_validation_result", producer="device_validation",
                        harness_version=harness_version, change_set=change_set, status=verdict,
                        evidence={"mode": "manual", "signoff_sha256": signoff["artifact_sha256"]},
                        lock=False, allow_pass_retry=True)
            if verdict == "PASS":
                for identity in criterion_ids:
                    bind_evidence(plan, current_run, store, identity, "device_signoff", lock=False)
    live_print(f"[SUCCESS] Device sign-off recorded: verdict={verdict} for task {task_id} (run {run_id[:12]})")
    return 0


def _handle_skip_validation(args: argparse.Namespace) -> int:
    task_id = args.task_id
    if not task_id:
        try:
            from mutation_guard import active_plan
            active = active_plan(REPO)
            task_id = str(active.get("task_id") or "")
        except Exception:
            task_id = ""
    if not task_id:
        live_print("[FAIL] --task-id is required for skip-validation.", err=True)
        return 1

    source = getattr(args, "source", None) or os.environ.get("HARNESS_AUTHORITY_SOURCE")
    if not source or source not in ("developer_terminal", "host_native", "conversation"):
        live_print(
            "[FAIL] skip-validation requires explicit developer authority via "
            "--source developer_terminal, host_native, or conversation.",
            err=True,
        )
        return 1

    proof_ref = str(args.proof_reference or "").strip()
    if not proof_ref:
        live_print("[FAIL] --proof-reference is required for skip-validation.", err=True)
        return 1

    from workflow import assert_active_run_fresh
    state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
    try:
        current_run = assert_active_run_fresh(REPO, task_id, allow_completed=True)
    except Exception as exc:
        live_print(f"[FAIL] Active run freshness check failed for skip-validation: {exc}", err=True)
        return 1

    policy_path = Path(str(current_run.get("policy") or ""))
    policy = read_json(policy_path) if policy_path.is_file() else {}
    device_required = (
        bool(policy.get("device_required"))
        or "device" in (policy.get("gates") or [])
    )
    snapshot = str(current_run.get("delivery_snapshot_sha256") or "")
    run_id = str(current_run.get("run_id") or "")
    change_set = str(current_run.get("change_set_sha256") or "")
    plan_path = state / "tasks" / task_id / "plan.json"
    plan = read_json(plan_path) if plan_path.is_file() else {}

    from evidence_store import EvidenceStore
    store = EvidenceStore(state)
    if not device_required:
        try:
            rec_inst = store.read(snapshot, run_id, "device_install")
            device_required = str(rec_inst.get("status") or "").upper() != "PASS"
        except (OSError, ValueError, ValidationError):
            pass
    if not device_required:
        live_print("[FAIL] MOBILE_VALIDATION_NOT_REQUIRED: device validation is not required for this task.", err=True)
        return 1
    harness_version = _read_harness_version(REPO)

    existing_skip = None
    try:
        existing_skip = store.read(snapshot, run_id, "mobile_validation_skip")
    except (OSError, ValueError, ValidationError):
        existing_skip = None
    if existing_skip is not None:
        from final_verifier import effective_mobile_validation_skip
        if effective_mobile_validation_skip(store, snapshot, run_id, existing_skip):
            live_print(
                f"[SUCCESS] Mobile validation skip already recorded (idempotent): status=SKIPPED for task {task_id} (run {run_id[:12]})"
            )
            return 0

    existing_install_sha = ""
    try:
        existing_install = store.read(snapshot, run_id, "device_install")
        existing_install_sha = str(existing_install.get("artifact_sha256") or "")
    except (OSError, ValueError, ValidationError):
        existing_install_sha = ""

    evidence = {
        "task_id": task_id,
        "plan_sha256": plan.get("plan_sha256") or "",
        "run_id": run_id,
        "delivery_snapshot_sha256": snapshot,
        "change_set_sha256": change_set,
        "approval_source": source,
        "enforcement_tier": "HARD_ENFORCED" if source == "host_native" else "RULE_ENFORCED",
        "proof_reference_sha256": canonical_sha256(proof_ref),
        "reason": "developer explicitly skipped manual mobile validation",
        "skips_assemble": True,
    }
    if existing_install_sha:
        evidence["supersedes_device_install_sha256"] = existing_install_sha

    store.write(
        snapshot=snapshot,
        run_id=run_id,
        name="mobile_validation_skip",
        producer="developer_approval",
        harness_version=harness_version,
        change_set=change_set,
        status="SKIPPED",
        evidence=evidence,
        allow_pass_retry=True,
    )
    live_print(f"[SUCCESS] Mobile validation & APK build skip recorded: status=SKIPPED for task {task_id} (run {run_id[:12]})")
    return 0


def main() -> int:
    enable_line_buffered_stdio()
    parser = argparse.ArgumentParser(description=f"Live adb / iOS Simulator install/start for {PRODUCT_NAME}")
    parser.add_argument(
        "action",
        choices=[
            "install",
            "start",
            "install-start",
            "uninstall",
            "signoff",
            "skip-validation",
            "status",
            "validate-automatically",
            "ios-status",
            "ios-build",
            "ios-run",
        ],
    )
    parser.add_argument("-s", "--serial", default=None, help="Physical device serial")
    parser.add_argument("--simulator", default=None, help="iOS Simulator UDID or device name (macOS only)")
    parser.add_argument("--scheme", default=None, help="Xcode scheme for ios-build / ios-run (default: discovered project stem)")
    parser.add_argument(
        "--flavor",
        default=None,
        help="Build flavor for APK resolution (default: ACTIVE_FLAVOR in _product.py).",
    )
    parser.add_argument("--apk", action="append", default=None, help="APK path; repeat for split APK sets")
    parser.add_argument("--activity", default=DEFAULT_ACTIVITY, help="Launch activity")
    parser.add_argument("--package", default=APPLICATION_ID, help="Package name to uninstall")
    parser.add_argument("--user", default=None, help="Target user ID for multi-user / work profile devices (e.g. 0)")
    parser.add_argument('--expect-resource-id', default=None, help='Exact visible startup resource ID to assert; no visual PASS is claimed without it')
    parser.add_argument('--startup-timeout', type=float, default=15, help='Startup observation budget in seconds (1..30; default: 15)')
    parser.add_argument(
        "--build",
        action="store_true",
        help="Automatically run Gradle assemble before installing if fresh APK evidence is missing or stale.",
    )
    parser.add_argument("--force", action="store_true", help="Bypass APK freshness check (emergency manual use only)")
    parser.add_argument("--grant-runtime-permissions", action="store_true", help="Explicitly grant requested runtime permissions during install")
    parser.add_argument(
        "--allow-downgrade", action="store_true",
        help="Install over a newer build on the phone (adb install -d, debug builds); keeps the app's data",
    )
    parser.add_argument("--confirm-destructive", action="store_true", help="Required for uninstall")
    parser.add_argument("--task-id", "--task", dest="task_id", default=None, help="Task ID for signoff")
    parser.add_argument("--criterion-id", action="append", default=[], help="Manual criterion explicitly verified by the developer; repeat per criterion")
    parser.add_argument("--proof-reference", default=None, help="Proof reference / reason for signoff")
    parser.add_argument("--verdict", choices=["PASS", "FAIL"], default="PASS", help="Signoff verdict")
    parser.add_argument("--source", choices=["developer_terminal", "host_native", "conversation"], default=None, help="Authority source for signoff")
    parser.add_argument("--approval-token", default=None, help="Trusted approval token from developer prompt")
    parser.add_argument("--json", action="store_true", help="Accepted for CLI flag uniformity across harness commands")
    args = parser.parse_args()
    if not math.isfinite(args.startup_timeout) or not 1 <= args.startup_timeout <= 30:
        parser.error('--startup-timeout must be between 1 and 30 seconds')
    if args.expect_resource_id and (len(args.expect_resource_id) > 300 or not re.fullmatch(
        r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+:id/[A-Za-z_][A-Za-z0-9_]*', args.expect_resource_id)):
        parser.error('--expect-resource-id must be one fully qualified Android resource ID')
    if args.expect_resource_id and args.action not in ('start', 'install-start'):
        parser.error('--expect-resource-id requires start or install-start')
    if getattr(args, "build", False) and args.action not in ("install", "install-start"):
        parser.error("--build requires install or install-start")
    if getattr(args, "build", False) and args.apk:
        parser.error("--build cannot be combined with --apk")

    if args.action in ("install", "start", "install-start") and not args.force and _device_verification_disabled():
        live_print(
            "[SKIP] Device verification is disabled for this project (DEVICE_VERIFICATION_MODE = \"disabled\"). "
            "Nothing was installed or launched; do not describe the app as running. "
            "Get the next step from: python .agents/harness.py task status --next"
        )
        return 0

    prereq_err = _check_device_prerequisites(args)
    if prereq_err is not None:
        return prereq_err

    if args.action == "status":
        return _handle_status(args)

    if args.action == "ios-status":
        return _handle_ios_status(args)

    if args.action == "ios-build":
        code, _app, _sim = _run_ios_build(args)
        return code

    if args.action == "ios-run":
        return _handle_ios_run(args)

    if args.action == "signoff":
        return _handle_signoff(args)

    if args.action == "skip-validation":
        return _handle_skip_validation(args)

    if args.action == "validate-automatically":
        from journey_runner import run_device_validation
        import json
        try:
            if not args.task_id or not args.serial:
                raise HarnessError("--task-id and the installed --serial are required")
            result = run_device_validation(REPO, args.task_id, args.serial, args.source, args.proof_reference, args.approval_token)
            live_print(json.dumps(result, indent=2))
            return 0 if result["status"] == "PASS" else EXIT_ENV if result["status"] == "ENV" else 1
        except HarnessError as exc:
            live_print(f"[FAIL] {exc}", err=True)
            return 1

    try:
        active_flavor, _task = resolve_or_raise(args.flavor)
    except SystemExit as exc:
        live_print(str(exc), err=True)
        return 1

    variant_note = f" (variant: {active_flavor})" if active_flavor else ""
    serial = require_serial(args.serial, action=args.action)
    live_print(f"[*] Physical device{variant_note}: {serial}")

    if args.action == "uninstall":
        if not args.confirm_destructive:
            live_print("[FAIL] Uninstall requires --confirm-destructive and explicit developer authorization.", err=True)
            return 1
        live_print(f"[*] Uninstalling {args.package} from {serial}")
        code, log = run_adb(serial, ["uninstall", args.package], "adb uninstall")
        if not adb_result_ok(code, log):
            code = code or 1
            verdict = classify_adb_failure(code, log)
            live_print(f"[!] adb uninstall failed (exit {code})", err=True)
            record_device(args.action, "ENV" if verdict.env_class != "CODE" else "FAIL", exit_for(verdict), serial, verdict.env_class, verdict.reason)
            emit_env_failure(verdict, "run_device.py", serial=serial)
            return exit_for(verdict)
        record_device(args.action, "PASS", 0, serial)
        live_print(f"[+] Uninstall finished for {args.package}")
        return 0

    active_status = ""
    try:
        from mutation_guard import active_plan
        active_status = str((active_plan(REPO) or {}).get("status") or "")
    except Exception:
        active_status = ""
    manifest_fields = (
        ("delivery_snapshot_sha256", "external_inputs_sha256")
        if active_status == "READY_FOR_DELIVERY"
        else ("delivery_snapshot_sha256", "change_set_sha256", "external_inputs_sha256")
    )

    assemble_record: dict = {}
    artifact_set = None
    apk_paths: list[Path] = []
    if args.action in ("install", "install-start", "start"):
        def _resolve_verified_assemble() -> tuple[dict, dict, list[Path], dict]:
            rec = read_gate_result(gate_artifact_name(_task)) or {}
            rec_art = rec.get("artifact_set")
            if rec.get("status") != "PASS" or not isinstance(rec_art, dict):
                raise HarnessError(f"passing assemble evidence is missing for {_task}")
            paths = verify_artifact_set(REPO, rec_art)
            if args.apk:
                requested_paths = [Path(item).resolve() if Path(item).is_absolute() else (REPO / item).resolve() for item in args.apk]
                requested = build_artifact_set(REPO, _task, requested_paths, application_id=str(rec_art.get("application_id") or APPLICATION_ID))
                if requested["artifact_set_sha256"] != rec_art.get("artifact_set_sha256"):
                    raise HarnessError("explicit APK paths do not match the active assemble artifact set")
            cur_man = build_manifest(REPO)
            for field in manifest_fields:
                if rec.get(field) != cur_man.get(field):
                    raise HarnessError(f"assemble evidence is stale: {field}")
            return rec, rec_art, paths, cur_man

        try:
            if args.force and args.apk:
                assemble_record = read_gate_result(gate_artifact_name(_task)) or {}
                apk_paths = [Path(item).resolve() if Path(item).is_absolute() else (REPO / item).resolve() for item in args.apk]
                artifact_set = build_artifact_set(REPO, _task, apk_paths, application_id=APPLICATION_ID)
            elif args.force:
                assemble_record = read_gate_result(gate_artifact_name(_task)) or {}
                recorded = assemble_record.get("artifact_set")
                if isinstance(recorded, dict):
                    artifact_set = recorded
                    apk_paths = verify_artifact_set(REPO, recorded)
                else:
                    fallback = REPO / apk_relative()
                    artifact_set = build_artifact_set(REPO, _task, [fallback], application_id=APPLICATION_ID)
                    apk_paths = [fallback]
            else:
                try:
                    assemble_record, artifact_set, apk_paths, current_manifest = _resolve_verified_assemble()
                except HarnessError as missing_exc:
                    can_auto_build = (
                        args.action in ("install", "install-start")
                        and not args.apk
                        and (getattr(args, "build", False) or active_status in ("VERIFYING", "READY_FOR_DELIVERY"))
                    )
                    if not can_auto_build:
                        raise
                    live_print(f"[*] Fresh APK evidence not available ({missing_exc}); building {_task} before installing...")
                    import run_gradle_task
                    build_code = run_gradle_task.run_gradle([_task], cwd=REPO)
                    if build_code != 0:
                        live_print(
                            f"[!] DEVICE_NOT_INSTALLED: Automatic APK build ({_task}) failed with exit {build_code}.",
                            err=True,
                        )
                        return build_code
                    assemble_record, artifact_set, apk_paths, current_manifest = _resolve_verified_assemble()
        except HarnessError as exc:
            verdict = FailureVerdict(CLASS_ENV, str(exc))
            record_device("install", "ENV", EXIT_ENV, serial, verdict.env_class, verdict.reason)
            emit_env_failure(verdict, "run_device.py", serial=serial)
            if "assemble evidence" in str(exc):
                live_print(
                    f"[!] DEVICE_NOT_INSTALLED: Fresh assemble evidence is required before installing on device ({exc}).",
                    err=True,
                )
                live_print(f"NEXT_ACTION=ASSEMBLE_BEFORE_DEVICE: python .agents/harness.py assemble {_task}")
                live_print(
                    f"NEXT_REASON=Run `python .agents/harness.py assemble {_task}` first, then re-run `python .agents/harness.py device {args.action}`."
                )
            else:
                _emit_device_not_installed_guidance(verdict.reason)
            return EXIT_ENV
    artifact_set_sha = str((artifact_set or {}).get("artifact_set_sha256") or "")
    actual_application_id = str((artifact_set or {}).get("application_id") or APPLICATION_ID)
    try:
        target_user = resolve_target_user(serial, args.user)
    except HarnessError as exc:
        record_device(args.action, "ENV", EXIT_ENV, serial, "ENV", str(exc))
        live_print(f"[FAIL] {exc}", err=True)
        return EXIT_ENV
    target_activity = ""
    if args.action in ("start", "install-start"):
        target_activity = args.activity
        effective_default = DEFAULT_ACTIVITY
        if target_activity == DEFAULT_ACTIVITY and (
            DEFAULT_ACTIVITY == TEMPLATE_PLACEHOLDER_ACTIVITY
            or (
                DEFAULT_ACTIVITY.startswith("com.example.app/")
                and actual_application_id
                and actual_application_id != "com.example.app"
            )
        ):
            discovered_launcher = _resolve_repo_launcher_activity(REPO, actual_application_id)
            if discovered_launcher:
                target_activity = discovered_launcher
                effective_default = discovered_launcher
        if target_activity == effective_default and "/" in target_activity:
            original_package, activity_class = target_activity.split("/", 1)
            if activity_class.startswith("."):
                activity_class = original_package + activity_class
            target_activity = actual_application_id + "/" + activity_class
        elif "/" not in target_activity:
            activity_class = target_activity if target_activity.startswith(".") or "." in target_activity else "." + target_activity
            target_activity = actual_application_id + "/" + activity_class
        if target_activity.split("/", 1)[0] != actual_application_id:
            record_device("start", "FAIL", 1, serial, "CODE", "activity package differs from assembled application id")
            return 1
    preexisting_package: bool | None = None
    if args.action in ("install", "install-start"):
        probe_args = ["adb", "-s", serial, "shell", "pm", "path"]
        probe_args.extend(["--user", target_user])
        probe_args.append(actual_application_id)
        try:
            probe = subprocess.run(
                probe_args, capture_output=True, text=True, encoding="utf-8",
                errors="replace", check=False, timeout=10.0,
            )
            preexisting_package = probe.returncode == 0 and "package:" in (probe.stdout or "")
        except (OSError, subprocess.TimeoutExpired):
            preexisting_package = None
    if args.action == "start":
        prior_install = read_gate_result("device_install") or {}
        expected = {
            "status": "PASS", "artifact_set_sha256": artifact_set_sha,
            "application_id": actual_application_id, "target_user": target_user,
            "serial_sha256": sha256_bytes(serial.encode("utf-8")),
            **{field: assemble_record.get(field) for field in ("delivery_snapshot_sha256", "change_set_sha256", "external_inputs_sha256")},
        }
        if not artifact_set_sha or any(not value or prior_install.get(field) != value for field, value in expected.items()):
            live_print("[FAIL] Start requires passing install evidence for the same artifact, device, user, application and snapshot.", err=True)
            record_device("start", "FAIL", 1, serial, "CODE", "install identity mismatch")
            return 1

    if args.action in ("install", "install-start"):
        if not apk_paths or any(not apk.is_file() for apk in apk_paths):
            live_print("[ERROR] One or more APK artifacts are missing.", err=True)
            live_print(f"Assemble debug first: python .agents/scripts/run_gradle_task.py {ASSEMBLE_TASK}", err=True)
            verdict = FailureVerdict(
                CLASS_ENV,
                "APK artifact set is incomplete (pipeline order: assemble before install)",
            )
            record_device("install", "ENV", EXIT_ENV, serial, verdict.env_class, verdict.reason, artifact_set_sha=artifact_set_sha, application_id=actual_application_id, target_user=target_user, preexisting_package=preexisting_package)
            emit_env_failure(verdict, "run_device.py", serial=serial)
            return EXIT_ENV
        total_mb = sum(apk.stat().st_size for apk in apk_paths) / (1024 * 1024)
        live_print(f"[*] Installing {len(apk_paths)} APK artifact(s) ({total_mb:.1f} MB)")
        install_cmd = ["install-multiple" if len(apk_paths) > 1 else "install", "-r"]
        if args.grant_runtime_permissions:
            install_cmd.append("-g")
        if getattr(args, "allow_downgrade", False):
            install_cmd.append("-d")
        install_cmd.extend(["--user", target_user])
        install_cmd.extend(str(apk) for apk in apk_paths)
        with step_progress("Installing APK on device"):
            sublog(f"Target device: {serial}, user: {target_user}")
            sublog(f"Installing {len(apk_paths)} APK(s)...")
            code, log = run_adb(serial, install_cmd, "adb install")
        if not adb_result_ok(code, log):
            code = code or 1
            verdict = classify_adb_failure(code, log)
            live_print(f"[!] adb install failed (exit {code})", err=True)
            if "INSTALL_FAILED_VERSION_DOWNGRADE" in log and not getattr(args, "allow_downgrade", False):
                # Real app: a newer build was on the phone; the only offers were "skip the phone check" or
                # "delete the app". Name both real remedies; the developer chooses (a downgrade keeps the
                # data, which an older build may not read if the newer one changed the database).
                live_print(
                    "[i] The phone has a newer build of the app than this one. Ask the developer which to do: "
                    "(1) install over it keeping the app's data: `python .agents/harness.py device install-start "
                    "--allow-downgrade` (an older build can crash on data a newer build migrated); or (2) start "
                    "clean: the developer uninstalls the app from the phone, then `python .agents/harness.py device "
                    "install-start`. Do not recommend skipping the phone check for this.",
                    err=True,
                )
            record_device("install", "ENV" if verdict.env_class != "CODE" else "FAIL", exit_for(verdict), serial, verdict.env_class, verdict.reason, artifact_set_sha=artifact_set_sha, application_id=actual_application_id, target_user=target_user, preexisting_package=preexisting_package)
            emit_env_failure(verdict, "run_device.py", serial=serial)
            _emit_device_not_installed_guidance(verdict.reason)
            return exit_for(verdict)
        install_status = "EMERGENCY_UNVERIFIED" if args.force else "PASS"
        detail = "runtime permissions granted by explicit flag" if args.grant_runtime_permissions else ""
        record_device("install", install_status, 0, serial, detail=detail, artifact_set_sha=artifact_set_sha, application_id=actual_application_id, target_user=target_user, preexisting_package=preexisting_package)
        live_print("[+] Install finished")

    if args.action in ("start", "install-start"):
        live_print(f"[*] Launching target Activity: {target_activity}")
        with step_progress(f"Launching activity: {target_activity}"):
            sublog(f"Sending am start to device {serial}...")
            code, log = run_adb(
                serial,
                ["shell", "am", "start", "--user", target_user, "-n", target_activity],
                "am start",
            )
        if not adb_result_ok(code, log):
            code = code or 1
            verdict = classify_adb_failure(code, log)
            live_print(f"[!] am start failed (exit {code})", err=True)
            record_device("start", "ENV" if verdict.env_class != "CODE" else "FAIL", exit_for(verdict), serial, verdict.env_class, verdict.reason, artifact_set_sha=artifact_set_sha, install_reference=artifact_set_sha, application_id=actual_application_id, target_user=target_user)
            emit_env_failure(verdict, "run_device.py", serial=serial)
            _emit_device_not_installed_guidance(verdict.reason)
            return exit_for(verdict)
        with step_progress('Checking installed APK, foreground and startup UI'):
            startup = check_startup(serial, actual_application_id, target_user, artifact_set,
                                    args.expect_resource_id, args.startup_timeout)
        if startup.get('status') == 'PASS':
            try:
                verify_artifact_set(REPO, artifact_set)
                if not args.force:
                    after_startup = build_manifest(REPO)
                    if any(after_startup.get(key) != current_manifest.get(key) for key in manifest_fields):
                        raise HarnessError('delivery inputs changed during startup')
            except (HarnessError, OSError):
                startup = {**startup, 'status': 'ENV', 'detail': 'Assemble inputs or APK artifacts changed during startup'}
        status = str(startup.get('status') or 'ENV')
        exit_code = 0 if status == 'PASS' else 1 if status == 'FAIL' else EXIT_ENV
        record_device('start', 'EMERGENCY_UNVERIFIED' if args.force and status == 'PASS' else status, exit_code, serial,
                      env_class=CLASS_ENV if exit_code == EXIT_ENV else '',
                      detail=startup['detail'], artifact_set_sha=artifact_set_sha, install_reference=artifact_set_sha,
                      application_id=actual_application_id, target_user=target_user, startup_probe=startup)
        live_print(('[+] ' if exit_code == 0 else '[FAIL] ') + startup['detail'], err=exit_code != 0)
        if exit_code:
            if exit_code == EXIT_ENV:
                emit_env_failure(FailureVerdict(CLASS_ENV, startup['detail']), 'run_device.py', serial=serial)
            _emit_device_not_installed_guidance(str(startup.get('detail') or 'startup verification failed'))
            return exit_code
        live_print(f"[+] Launched {target_activity}")
        try:
            state = REPO / ".agents/state" if (REPO / ".agents").is_dir() else REPO / "agents/state"
            from mutation_guard import active_plan
            from _vnext_common import read_json
            active = active_plan(REPO) or {}
            task_id = str(active.get("task_id") or "")
            current_path = state / "tasks" / task_id / "current-run.json"
            policy_surfaces: list[str] = []
            requested_outcome = str(active.get("requested_outcome") or "")
            if current_path.is_file():
                current_run = read_json(current_path)
                policy_path = Path(str(current_run.get("policy") or ""))
                if policy_path.is_file():
                    policy = read_json(policy_path)
                    policy_surfaces = list(policy.get("surfaces") or [])

            walkthrough = generate_bounded_walkthrough(
                requested_outcome=requested_outcome,
                surfaces=policy_surfaces,
                activity=target_activity,
            )

            walkthrough_uri = ""
            if task_id:
                try:
                    task_dir = state / "tasks" / task_id
                    if task_dir.is_dir():
                        wt_path = task_dir / "walkthrough.md"
                        wt_lines = [
                            f"# Mobile Verification Walkthrough — `{task_id}`",
                            "",
                            f"- **Launched Activity**: `{target_activity}`",
                            f"- **Requested Outcome**: {requested_outcome or 'N/A'}",
                            "",
                            "## 1. Navigation & Preconditions",
                            *[f"- {p}" for p in walkthrough["preconditions"]],
                            "",
                            "## 2. Walkthrough Steps",
                            *[f"{idx}. {h}" for idx, h in enumerate(walkthrough["happy_path"], 1)],
                        ]
                        device_strategy = str((active.get("device_strategy") or "")).strip()
                        if device_strategy:
                            wt_lines.extend(["", "## Planned Phone Checks (`device_strategy`)", device_strategy])
                        wt_lines.extend([
                            "",
                            "## 3. Edge Cases & Regression Checks",
                            *[f"- {e}" for e in walkthrough["edge_cases"] + walkthrough["regression_checks"]],
                            "",
                        ])
                        wt_path.write_text("\n".join(wt_lines), encoding="utf-8")
                        walkthrough_uri = wt_path.resolve().as_uri()
                except OSError:
                    pass

            live_print("\n" + "=" * 60)
            live_print("[MANDATORY MOBILE TEST WALKTHROUGH INSIDE ASK_QUESTION — ZERO PRE-TOOL PROSE]")
            if walkthrough_uri:
                live_print(f"WALKTHROUGH_URI={walkthrough_uri}")
            live_print("Invoke `ask_question` IMMEDIATELY as your very first action in this turn (output ZERO chat prose before the tool call) and put this COMPACT 3-section mobile walkthrough (in the developer's active conversation language; <= 5 numbered steps, each on its own line; NEVER use a `| ... |` pipe table inside `ask_question`; NO file-summary wall) directly inside the `ask_question` `question` parameter:")
            live_print("1. Navigation & Preconditions:")
            for p in walkthrough["preconditions"]:
                live_print(f"   - {p}")
            live_print("2. Walkthrough Steps (1-5 numbered lines `1. **<Action>**: <Expected result>`, each on its own line — NEVER a pipe table):")
            for h in walkthrough["happy_path"]:
                live_print(f"   - {h}")
            live_print("3. Edge Cases & Regression Checks:")
            for e in walkthrough["edge_cases"] + walkthrough["regression_checks"]:
                live_print(f"   - {e}")
            live_print("=" * 60)
            if str(active.get("status") or "") == "READY_FOR_DELIVERY":
                live_print("NEXT_ACTION=READY_FOR_DELIVERY_PHONE_CHECK: invoke ask_question tool in this turn (DEVELOPER_ACTION)")
                live_print("TOOL_CALL_REQUIRED=ask_question")
                live_print(
                    "[!] CRITICAL: The task is ALREADY verified in `READY_FOR_DELIVERY` (do NOT run `device signoff`; if the developer reports unexpected phone behavior or asks to inspect `logcat`, run read-only `python .agents/harness.py debug logs --lines 400 --filter \"<tag|url>\"` and inspect source files FIRST while staying in `READY_FOR_DELIVERY`, and ONLY run `task resume --reopen` after confirming an actual code modification is needed in this task). "
                    "Invoke `ask_question` immediately with ZERO chat text before the tool call, placing the 3-section walkthrough above inside `question` "
                    "(options: 'Verified on phone & committed — finalize delivery' -> run `python .agents/harness.py task deliver --task-id "
                    + task_id
                    + "`, 'Verified on phone — show git commit card', 'Run phone E2E (agent tests on the phone)' -> run `python .agents/harness.py e2e start`, "
                    "'Found an issue — inspect logcat or request code changes' -> inspect `debug logs` in `READY_FOR_DELIVERY` first, then run `python .agents/harness.py task resume --task-id "
                    + task_id
                    + " --reopen` only when editing code; translate all lines and options into the developer's language, starting every line and option with a word in that language).\n"
                )
            else:
                live_print("NEXT_ACTION=DEVICE_SIGNOFF_REQUIRED: invoke ask_question tool in this turn (DEVELOPER_ACTION)")
                live_print("TOOL_CALL_REQUIRED=ask_question")
                live_print(
                    "[!] CRITICAL: Do NOT write any chat text (`content`), horizontal rules (`---`), or parenthetical notes (`*(...)*`) before calling `ask_question`! "
                    "Emit the `ask_question` tool call immediately and place the entire 3-section walkthrough (using numbered lines for steps, NEVER a `| ... |` pipe table) inside the `question` field "
                    "(options: 'PASS - I tested manually', 'FAIL - Manual validation failed', 'Run phone E2E (agent tests on the phone)' -> run `python .agents/harness.py e2e start` immediately, no revise; "
                    "translate all lines, table headers, and options into the developer's language, and in an RTL language start every line and every option with a native word in that language, never starting with English 'PASS'/'FAIL').\n"
                )
                if (active.get("verification_contract") or {}).get("device_validation") == "manual_or_automatic":
                    live_print("[CHOICE] Present the complete approved executable walkthrough from task status --next, with manual PASS/FAIL and Run Automatically in `ask_question`. Wait for selection; automatic PASS replaces manual repetition. Sensitive approval remains separate.")
                try:
                    from maestro_bridge import walkthrough_maestro_hint
                    m_hint = walkthrough_maestro_hint(REPO, task_id)
                    if m_hint:
                        live_print(m_hint)
                except (ImportError, OSError, ValueError):
                    pass
        except (OSError, ValueError, ImportError, ValidationError):
            pass

    return 0


if __name__ == "__main__":
    sys.exit(main())
