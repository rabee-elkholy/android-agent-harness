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
import shutil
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
except ImportError:
    DEVICE_TARGET_POLICY = "allow" if ALLOW_EMULATOR else "physical-only"
from _repo_files import REPO, adb_serial_is_emulator, first_adb_serial, matching_adb_serials  # noqa: E402
from _variants import apk_relative, resolve_or_raise  # noqa: E402
from _vnext_common import HarnessError, ValidationError, read_json  # noqa: E402


def _current_head_sha(repo: Path | None = None) -> str:
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo or REPO), capture_output=True, text=True, check=False)
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except OSError:
        return ""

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
    """Stateless v2 no-op hook for preserving internal call signature compatibility."""
    _ = (action, status, exit_code, serial, env_class, detail, artifact_set_sha, install_reference, application_id, target_user, preexisting_package, startup_probe)


def _emit_device_not_installed_guidance(reason: str) -> None:
    live_print(
        f"[!] DEVICE_NOT_INSTALLED: The APK was NOT installed or launched ({reason}).",
        err=True,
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


def probe_startup(serial: str, application_id: str, target_user: str, expected_resource_id: str | None, timeout: float) -> dict:
    """Observe startup foreground activity and optional visible resource ID over ADB."""
    from _adb_core import find_nodes, parse_ui_hierarchy

    adb_bin = shutil.which("adb")
    if not adb_bin:
        for env_k in ("ANDROID_HOME", "ANDROID_SDK_ROOT"):
            sdk = os.environ.get(env_k, "")
            if sdk:
                cand = Path(sdk) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
                if cand.is_file():
                    adb_bin = str(cand)
                    break
    if not adb_bin:
        return {"schema_version": 2, "status": "ENV", "detail": "adb executable not available"}

    result = {
        "schema_version": 2,
        "status": "ENV",
        "foreground": "UNAVAILABLE",
        "hierarchy": "UNAVAILABLE",
        "screen_assertion": "NOT_REQUESTED" if not expected_resource_id else "UNAVAILABLE",
        "detail": "Target application did not reach the foreground",
    }
    deadline = time.monotonic() + max(1.0, float(timeout or 15.0))
    while True:
        try:
            fg_proc = subprocess.run(
                [adb_bin, "-s", serial, "shell", "dumpsys", "activity", "activities"],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8.0, check=False,
            )
            fg_out = fg_proc.stdout or ""
            in_fg = bool(
                re.search(rf"(?:topResumedActivity|mResumedActivity|mCurrentFocus).*\b{re.escape(application_id)}/", fg_out)
            )
            if in_fg:
                result["foreground"] = "PASS"
                if not expected_resource_id:
                    result.update(status="PASS", detail="Installed APK and foreground activity verified")
                    return result
                ui_proc = subprocess.run(
                    [adb_bin, "-s", serial, "exec-out", "uiautomator", "dump", "/dev/tty"],
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8.0, check=False,
                )
                nodes = parse_ui_hierarchy(ui_proc.stdout or "")
                result["hierarchy"] = "OBSERVED" if nodes else "UNAVAILABLE"
                matches = [
                    n for n in find_nodes(nodes, resource_id=expected_resource_id, exact=True)
                    if n.width > 0 and n.height > 0
                ]
                if len(matches) == 1:
                    result.update(status="PASS", screen_assertion="PASS", detail="Expected startup element observed")
                    return result
        except (OSError, subprocess.TimeoutExpired):
            pass
        if time.monotonic() >= deadline:
            if result["foreground"] == "PASS" and expected_resource_id:
                result.update(status="FAIL", screen_assertion="FAIL", detail="Expected startup element is missing or ambiguous")
            else:
                result.update(status="FAIL", foreground="FAIL", detail="Target application did not reach foreground in time")
            return result
        time.sleep(min(0.25, max(0.05, deadline - time.monotonic())))


def check_startup(serial, application_id, target_user, artifact_set, expected_resource_id, timeout):
    _ = artifact_set
    return probe_startup(serial, application_id, target_user, expected_resource_id, timeout)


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


def _resolve_default_apks(repo: Path, flavor: str | None = None) -> tuple[list[Path], str]:
    """Resolve built APK artifact(s), supporting wildcard patterns and sibling fallback."""
    rel = apk_relative(flavor)
    has_glob = any(ch in rel for ch in "*?[")
    display_target = str(repo / rel) if has_glob else str((repo / rel).resolve())
    candidates: list[Path] = []
    if has_glob:
        candidates = sorted(p.resolve() for p in repo.glob(rel) if p.is_file())
    else:
        literal = repo / rel
        if literal.is_file():
            candidates = [literal.resolve()]
        elif literal.parent.is_dir():
            candidates = sorted(p.resolve() for p in literal.parent.glob("*.apk") if p.is_file())
    preferred = [
        p for p in candidates
        if not p.name.endswith("-androidTest.apk") and not p.name.endswith("-unsigned.apk")
    ]
    return (preferred or candidates), display_target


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
            "status",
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
    parser.add_argument("--expect-resource-id", default=None, help="Exact visible startup resource ID to assert")
    parser.add_argument("--startup-timeout", type=float, default=15, help="Startup observation budget in seconds (1..30; default: 15)")
    parser.add_argument(
        "--build",
        action="store_true",
        help="Run Gradle assemble before installing (uses Gradle incremental cache).",
    )
    parser.add_argument("--force", action="store_true", help="Proceed even when device verification mode is disabled")
    parser.add_argument("--grant-runtime-permissions", action="store_true", help="Explicitly grant requested runtime permissions during install")
    parser.add_argument(
        "--allow-downgrade", action="store_true",
        help="Install over a newer build on the phone (adb install -d, debug builds); keeps the app's data",
    )
    parser.add_argument("--confirm-destructive", action="store_true", help="Required for uninstall")
    parser.add_argument("--json", action="store_true", help="Accepted for CLI flag uniformity across harness commands")
    args = parser.parse_args()
    if not math.isfinite(args.startup_timeout) or not 1 <= args.startup_timeout <= 30:
        parser.error("--startup-timeout must be between 1 and 30 seconds")
    if args.expect_resource_id and (len(args.expect_resource_id) > 300 or not re.fullmatch(
        r"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+:id/[A-Za-z_][A-Za-z0-9_]*", args.expect_resource_id)):
        parser.error("--expect-resource-id must be one fully qualified Android resource ID")
    if args.expect_resource_id and args.action not in ("start", "install-start"):
        parser.error("--expect-resource-id requires start or install-start")
    if getattr(args, "build", False) and args.action not in ("install", "install-start"):
        parser.error("--build requires install or install-start")
    if getattr(args, "build", False) and args.apk:
        parser.error("--build cannot be combined with --apk")

    if args.action in ("install", "start", "install-start") and not args.force and _device_verification_disabled():
        live_print(
            "[SKIP] Device verification is disabled for this project (DEVICE_VERIFICATION_MODE = \"disabled\"). "
            "Nothing was installed or launched."
        )
        return 0

    if args.action == "status":
        return _handle_status(args)

    if args.action == "ios-status":
        return _handle_ios_status(args)

    if args.action == "ios-build":
        code, _app, _sim = _run_ios_build(args)
        return code

    if args.action == "ios-run":
        return _handle_ios_run(args)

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
            emit_env_failure(verdict, "run_device.py", serial=serial)
            return exit_for(verdict)
        live_print(f"[+] Uninstall finished for {args.package}")
        return 0

    apk_paths: list[Path] = []
    if args.action in ("install", "install-start"):
        if args.apk:
            apk_paths = [
                Path(item).resolve() if Path(item).is_absolute() else (REPO / item).resolve()
                for item in args.apk
            ]
        else:
            apk_paths, expected_label = _resolve_default_apks(REPO, active_flavor)
            if args.build or not apk_paths:
                if not args.build:
                    live_print(
                        f"[!] DEVICE_NOT_INSTALLED: APK artifact missing at {expected_label}.",
                        err=True,
                    )
                    live_print(f"[i] Build first (`python .agents/harness.py assemble {_task}`) or pass `--build`.", err=True)
                    return EXIT_ENV
                live_print(f"[*] Building {_task} before installing...")
                import run_gradle_task
                build_code = run_gradle_task.run_gradle([_task], cwd=REPO)
                if build_code != 0:
                    live_print(
                        f"[!] DEVICE_NOT_INSTALLED: Automatic APK build ({_task}) failed with exit {build_code}.",
                        err=True,
                    )
                    return build_code
                apk_paths, expected_label = _resolve_default_apks(REPO, active_flavor)

    actual_application_id = APPLICATION_ID
    try:
        target_user = resolve_target_user(serial, args.user)
    except HarnessError as exc:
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

    if args.action in ("install", "install-start"):
        if not apk_paths or any(not apk.is_file() for apk in apk_paths):
            missing = [str(apk) for apk in apk_paths if not apk.is_file()] or [str(apk_relative(active_flavor))]
            live_print(f"[ERROR] APK artifact(s) missing: {', '.join(missing)}", err=True)
            live_print(f"Assemble debug first: python .agents/scripts/run_gradle_task.py {ASSEMBLE_TASK}", err=True)
            verdict = FailureVerdict(CLASS_ENV, "APK artifact set is incomplete")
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
                live_print(
                    "[i] The phone has a newer build of the app than this one. Either "
                    "(1) install over it keeping the app's data: `python .agents/harness.py device install-start --allow-downgrade`, or "
                    "(2) uninstall the app from the phone and retry `python .agents/harness.py device install-start`.",
                    err=True,
                )
            emit_env_failure(verdict, "run_device.py", serial=serial)
            _emit_device_not_installed_guidance(verdict.reason)
            return exit_for(verdict)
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
            emit_env_failure(verdict, "run_device.py", serial=serial)
            _emit_device_not_installed_guidance(verdict.reason)
            return exit_for(verdict)
        with step_progress("Checking foreground and startup UI"):
            startup = check_startup(
                serial, actual_application_id, target_user, None,
                args.expect_resource_id, args.startup_timeout,
            )
        status = str(startup.get("status") or "ENV")
        exit_code = 0 if status == "PASS" else 1 if status == "FAIL" else EXIT_ENV
        live_print(("[+] " if exit_code == 0 else "[FAIL] ") + startup["detail"], err=exit_code != 0)
        if exit_code:
            if exit_code == EXIT_ENV:
                emit_env_failure(FailureVerdict(CLASS_ENV, startup["detail"]), "run_device.py", serial=serial)
            _emit_device_not_installed_guidance(str(startup.get("detail") or "startup verification failed"))
            return exit_code
        live_print(f"[+] Launched {target_activity}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
