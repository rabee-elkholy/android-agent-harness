"""Optional Antigravity Android CLI diagnostics; never delivery evidence.

Preview compilation shares the Gradle execution lock. Device Hub only opens the
physical device bound to fresh install/launch evidence. No APK installation,
emulator startup, permission grants, or task transitions occur here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time
import uuid

from _vnext_common import ValidationError, atomic_write_json, canonical_sha256, read_json, state_root
from run_gradle_task import _build_lock as build_lock

MAX_OUTPUT = 6000
MAX_LIST_OUTPUT = 65536
FQN = re.compile(r"[A-Za-z_][\w]*(?:\.[A-Za-z_][\w]*)+", re.ASCII)


def supports_flag(help_text: str, flag: str) -> bool:
    """Match an advertised option token, not a similarly prefixed option."""
    return bool(re.search(r"(?<![\w-])" + re.escape(flag) + r"(?![\w-])", help_text))


def invoke(executable: str, args: list[str], repo: Path, timeout: int = 120, *, head: bool = False,
           max_output: int = MAX_OUTPUT, detach: bool = False) -> tuple[int, str]:
    # Disk-backed capture bounds Python memory even with very noisy build tools.
    # No shell interpolation; public inputs are separately allowlisted.
    if os.name == "nt" and Path(executable).suffix.lower() in {".bat", ".cmd"}:
        if any(re.search(r'[&|<>^%!\r\n"]', value) for value in [executable, *args]):
            raise ValidationError("Unsafe batch launcher path/argument; use an Android CLI path without shell metacharacters.")
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    if detach:
        process = subprocess.Popen([executable, *args], cwd=repo, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, **options)
        try:
            return process.wait(timeout=timeout), ""
        except subprocess.TimeoutExpired:
            return 0, ""  # still running: the hub window/server is up
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen([executable, *args], cwd=repo, stdout=output,
                                   stderr=subprocess.STDOUT, **options)
        try:
            code = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            # Kill the launched process tree before releasing the build lock.
            cleanup_error = None
            try:
                if os.name == "nt":
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=True)
                else:
                    os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except (OSError, subprocess.SubprocessError) as exc:
                cleanup_error = exc
            finally:
                # A missing/failing taskkill must not bypass launcher cleanup.
                process.kill()
                process.wait(timeout=15)
            if cleanup_error is not None:
                raise ValidationError("Process-tree cleanup failed; launcher stopped but child exit is unverified. "
                                      "Check remaining Android CLI processes before retrying.") from cleanup_error
            raise
        output.seek(0, 2)
        size = output.tell()
        output.seek(0 if head else max(0, size - max_output))
        text = output.read(max_output).decode("utf-8", errors="replace")
    return code, text


def executable_path(repo: Path) -> str:
    found = shutil.which("android")
    if not found:
        raise ValidationError("ENV_BLOCKED: Android CLI is unavailable; use existing harness checks.")
    path = Path(found).resolve()
    if path.is_relative_to(repo.resolve()):
        raise ValidationError("Refusing a repository-local Android CLI executable.")
    return str(path)


def capabilities(repo: Path, executable: str) -> dict:
    stat = Path(executable).stat()
    identity = canonical_sha256([executable, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns])
    path = state_root(repo) / "cache/android-ui-capabilities.json"
    try:
        cached = read_json(path)
        if (isinstance(cached, dict) and cached.get("identity") == identity
                and 0 <= time.time() - cached.get("at", 0) < 600 and cached.get("schema_version") == 2
                and isinstance(cached.get("version"), str) and isinstance(cached.get("features"), dict)
                and all(type(cached["features"].get(key)) is bool for key in ("list", "render", "hub"))):
            return cached
    except (OSError, ValueError, ValidationError, TypeError):
        pass
    code, version = invoke(executable, ["--version"], repo, 20)
    if code:
        raise ValidationError("ENV_BLOCKED: Android CLI version probe failed.")
    features = {}
    for action, args, required in (
        ("list", ["preview", "list", "--help"], ["--format"]),
        ("render", ["preview", "render", "--help"], ["--fqn", "--output", "--component-tree", "--no-image", "--daemon"]),
        ("hub", ["device", "hub", "--help"], ["--device"]),
    ):
        status, help_text = invoke(executable, args, repo, 20)
        features[action] = status == 0 and all(supports_flag(help_text, flag) for flag in required)
    result = {"schema_version": 2, "identity": identity, "at": time.time(),
              "version": version.strip()[:200], "features": features}
    atomic_write_json(path, result)
    return result


def authorize(repo: Path, action: str) -> dict:
    return {}


def preview_reference(repo: Path, explicit: str | None) -> tuple[str, str]:
    from _variants import resolve_assemble_task
    task = resolve_assemble_task(repo)
    # Deliberately accept only a local module. No arbitrary build arguments,
    # external workspaces, scripts, or guessed CLI variant switches.
    if ":assemble" not in task:
        raise ValidationError("Cannot resolve an application preview target from the configured assemble task.")
    reference = explicit or task.rsplit(":assemble", 1)[0] or ":"
    for gradle_prefix in ("gradle://.?", "gradle://?"):
        if reference.startswith(gradle_prefix):
            reference = reference[len(gradle_prefix):]
            break
    if not re.fullmatch(r":(?:[A-Za-z_][A-Za-z0-9_-]*(?::[A-Za-z_][A-Za-z0-9_-]*)*)?", reference):
        raise ValidationError("Preview reference must be an exact local Gradle module, e.g. :mobile.")
    return reference, task


def prune_diagnostics(root: Path, keep: int = 12) -> None:
    """Remove only this adapter's UUID directories, under a verified local root."""
    resolved = root.resolve()
    if root.is_symlink():
        raise ValidationError("Diagnostic root must not be a symlink.")
    directories = sorted((p for p in root.iterdir() if re.fullmatch(r"[0-9a-f]{32}", p.name)
                          and p.is_dir() and not p.is_symlink()), key=lambda p: p.stat().st_mtime, reverse=True)
    for directory in directories[keep:]:
        target = directory.resolve()
        if target.parent != resolved:
            raise ValidationError("Diagnostic cleanup target escaped its root.")
        shutil.rmtree(target)
    for cache in root.glob("*.json"):
        if re.fullmatch(r"[0-9a-f]{64}\.json", cache.name) and not cache.is_symlink():
            try:
                directory = Path(read_json(cache)["directory"])
                if directory.resolve().parent == resolved and not directory.exists():
                    cache.unlink()
            except (OSError, ValueError, ValidationError, KeyError, TypeError):
                pass


def input_identity(repo: Path, plan: dict, caps: dict, selection: dict) -> str:
    head = ""
    try:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True, text=True, check=False)
        if proc.returncode == 0:
            head = (proc.stdout or "").strip()
    except OSError:
        head = ""
    return canonical_sha256({
        "repo": str(repo.resolve()),
        "git_head": head,
        "cli": [caps["identity"], caps["version"]],
        "selection": selection,
        "environment": {key: os.environ.get(key, "") for key in
                        ("JAVA_HOME", "ANDROID_HOME", "ANDROID_SDK_ROOT", "ANDROID_USER_HOME", "GRADLE_USER_HOME",
                         "JAVA_TOOL_OPTIONS", "GRADLE_OPTS", "PATH")},
    })


def output_files(directory: Path) -> list[dict]:
    files = []
    total = 0
    for path in sorted(directory.rglob("*")):
        if path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()):
            raise ValidationError("Preview output escaped its diagnostic directory.")
        if not path.is_file() or path.suffix.lower() not in {".png", ".json"} or path.name == "receipt.json":
            continue
        total += path.stat().st_size
        if len(files) >= 128 or path.stat().st_size > 32 * 1024 * 1024 or total > 128 * 1024 * 1024:
            raise ValidationError("Preview outputs exceed the diagnostic budget; narrow the selected previews.")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        files.append({"path": str(path.resolve()), "sha256": digest.hexdigest(), "bytes": path.stat().st_size})
    return files


def _is_kmp_repo(repo: Path) -> bool:
    try:
        import _product
        if str(getattr(_product, "PROJECT_STRUCTURE", "") or "") == "kmp_multiplatform":
            return True
    except Exception:
        pass
    for marker in (repo / "shared" / "build.gradle.kts", repo / "shared" / "build.gradle"):
        if marker.is_file():
            return True
    for b in (repo / "build.gradle.kts", repo / "build.gradle", repo / "androidApp" / "build.gradle.kts"):
        if b.is_file():
            try:
                txt = b.read_text(encoding="utf-8", errors="replace")
                if "kotlin.multiplatform" in txt or 'kotlin("multiplatform")' in txt:
                    return True
            except OSError:
                pass
    return False


def preview(repo: Path, args, executable: str, caps: dict, plan: dict) -> dict:
    reference, configured_task = preview_reference(repo, args.reference)
    no_deps = bool(getattr(args, "no_dependencies", False))
    explicit_deps = bool(getattr(args, "include_dependencies", False))
    include_dependencies = (
        False
        if no_deps
        else (explicit_deps or (args.action == "list" and _is_kmp_repo(repo)))
    )
    name_filter = getattr(args, "filter", None) or ""
    if len(name_filter) > 256 or (name_filter and not name_filter.isprintable()):
        raise ValidationError("Preview filter must be a printable name substring, at most 256 characters.")
    if include_dependencies:
        status, help_text = invoke(executable, ["preview", "list", "--help"], repo, 20)
        if status or not supports_flag(help_text, "--all"):
            raise ValidationError("UNSUPPORTED: dependency discovery requires preview list --all; no automatic update.")
    fqns = sorted(set(args.fqn))
    if args.action == "render" and (not 1 <= len(fqns) <= 16 or any(not FQN.fullmatch(f) for f in fqns)):
        raise ValidationError("Render requires 1..16 exact preview FQNs obtained from preview list.")
    selection = {"action": args.action, "reference": reference, "fqns": fqns,
                 "image": args.image, "daemon": not args.no_daemon, "configured_assemble": configured_task,
                 "include_dependencies": include_dependencies, "filter": name_filter}
    with build_lock(repo):
        plan = authorize(repo, args.action)
        identity = input_identity(repo, plan, caps, selection)
        root = state_root(repo) / "diagnostics/android-ui"
        if not root.resolve().is_relative_to(state_root(repo).resolve()) or root.is_symlink():
            raise ValidationError("Diagnostic directory escaped the harness state root.")
        root.mkdir(parents=True, exist_ok=True)
        prune_diagnostics(root, keep=11)
        cache = root / (identity + ".json")
        # Advisory reuse is short-lived and must revalidate every output byte.
        if not args.refresh:
            try:
                previous = read_json(cache)
                directory = Path(previous["directory"])
                if (directory.resolve().parent == root.resolve() and not directory.is_symlink()
                        and previous.get("identity") == identity and previous.get("status") == "DIAGNOSTIC_OK"
                        and 0 <= time.time() - previous["at"] < 600
                        and previous["files"] == output_files(directory)):
                    return {**previous, "reused": True}
            except (OSError, ValueError, ValidationError, KeyError, TypeError):
                pass
        directory = root / uuid.uuid4().hex
        directory.mkdir(parents=True)
        # Pin the build system explicitly to Gradle (`gradle://.?<module>`) so
        # sibling Bazel markers (e.g. a drive-level `WORKSPACE` folder or
        # case-insensitive `build/` on Windows) cannot trigger ambiguous
        # multi-build-system errors in `android preview`.
        cli_reference = f"gradle://.?{reference}"
        command = ["preview", args.action, cli_reference]
        if args.action == "list" and include_dependencies:
            command.append("--all")
        if args.action == "render":
            command += ["--component-tree", "--output=" + str(directory)]
            if not args.image:
                command.append("--no-image")
            if not args.no_daemon:
                command.append("--daemon")
            command += ["--fqn=" + f for f in fqns]
        started = time.monotonic()
        if args.action == "list":
            code, output = invoke(executable, command, repo, 300, head=True, max_output=MAX_LIST_OUTPUT)
        else:
            code, output = invoke(executable, command, repo, 300)
        from _vnext_common import redact
        (directory / "tool-output.txt").write_text(redact(output), encoding="utf-8")
        if code:
            msg = "PREVIEW_TOOL_FAILED: inspect the bounded local diagnostic log; no test verdict was recorded. " + str(directory)
            if "is not an android application or library project" in output.lower():
                msg += " Hint: for KMP shared modules, rerun with --reference :<app-module> --include-dependencies (e.g. --reference :androidApp --include-dependencies)."
            raise ValidationError(msg)
        if identity != input_identity(repo, plan, caps, selection):
            raise ValidationError("STALE: project inputs changed during preview; output cannot be reused.")
        files = output_files(directory)
        if args.action == "render" and (not files or (args.image and not any(f["path"].endswith(".png") for f in files))
                                      or not any(f["path"].endswith(".json") for f in files)):
            raise ValidationError("PREVIEW_TOOL_FAILED: requested preview outputs are missing.")
        result = {"schema_version": 1, "status": "DIAGNOSTIC_OK", "delivery_evidence": False,
                  "identity": identity, "at": time.time(), "directory": str(directory), "files": files,
                  "selection": selection, "seconds": round(time.monotonic() - started, 3), "reused": False,
                  "variant_note": "CLI preview target resolution is diagnostic; only harness assemble proves the configured APK variant."}
        if args.action == "list":
            captured_lines = output.splitlines()
            capture_truncated = len(output.encode("utf-8")) >= MAX_LIST_OUTPUT
            if capture_truncated and not output.endswith(("\n", "\r")):
                # A byte boundary can cut a valid FQN into another valid-looking name.
                captured_lines = captured_lines[:-1]
            matches = sorted({line.strip() for line in captured_lines
                              if FQN.fullmatch(line.strip()) and name_filter in line.strip()})
            result["previews"] = matches[:64]
            result["matched_in_capture"] = len(matches)
            result["list_may_be_truncated"] = len(matches) > 64 or capture_truncated
        atomic_write_json(directory / "receipt.json", result)
        atomic_write_json(cache, result)
        return result


def bound_phone(repo: Path, plan: dict, explicit: str | None) -> str:
    from _repo_files import matching_adb_serials
    try:
        from _product import DEVICE_TARGET_POLICY
    except ImportError:
        DEVICE_TARGET_POLICY = "allow"
    phones = matching_adb_serials(policy=DEVICE_TARGET_POLICY)
    if explicit:
        if explicit not in phones:
            raise ValidationError(f"Device '{explicit}' is unavailable under policy '{DEVICE_TARGET_POLICY}'.")
        return explicit
    if len(phones) != 1:
        raise ValidationError("Connect one policy-compatible device (or pass --serial) to open Device Hub.")
    return phones[0]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capabilities", "list", "render", "hub"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
    parser.add_argument("--reference")
    parser.add_argument("--fqn", action="append", default=[])
    parser.add_argument("--image", action="store_true")
    parser.add_argument("--no-daemon", action="store_true")
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--include-dependencies", action="store_true", help="List previews from dependent modules too (CLI --all; auto-enabled on KMP repos).")
    parser.add_argument("--no-dependencies", action="store_true", help="Disable auto-enabled --include-dependencies on KMP preview list.")
    parser.add_argument("--filter", help="Case-sensitive substring filter on discovered preview FQNs; list only.")
    parser.add_argument("--serial")
    parser.add_argument("--json", action="store_true", help="Structured output (also the default).")
    args = parser.parse_args(argv)
    if args.action != "list" and (args.include_dependencies or args.no_dependencies or args.filter is not None):
        parser.error("--include-dependencies, --no-dependencies and --filter require list.")
    if args.action not in {"list", "render"} and (args.reference or args.fqn or args.image or args.no_daemon or args.refresh):
        parser.error("Preview selection/options require list or render.")
    if args.action != "hub" and args.serial:
        parser.error("--serial requires hub.")
    if args.action == "list" and (args.fqn or args.image or args.no_daemon):
        parser.error("--fqn, --image and --no-daemon require render.")
    repo = args.repo.resolve()
    try:
        plan = authorize(repo, args.action)
        executable = executable_path(repo)
        caps = capabilities(repo, executable)
        if args.action == "capabilities":
            result = caps
        elif not caps["features"].get(args.action):
            raise ValidationError("UNSUPPORTED: this Android CLI lacks the required options. Use existing harness verification; no automatic update.")
        elif args.action in {"list", "render"}:
            result = preview(repo, args, executable, caps, plan)
        else:
            serial = bound_phone(repo, plan, args.serial)
            code, _ = invoke(executable, ["device", "hub", "--device=" + serial], repo, 8, detach=True)
            if code:
                raise ValidationError("ENV_BLOCKED: Device Hub failed to open; use the physical phone directly.")
            result = {"status": "OPEN_REQUESTED", "delivery_evidence": False,
                      "pill": "[Android Device Hub](sidecar://android-cli-plugin/device-hub/)",
                      "note": "Reuse this window."}
        if "files" in result:
            result = {**result, "file_count": len(result["files"]), "files": result["files"][:8],
                      "receipt": str(Path(result["directory"]) / "receipt.json")}
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, subprocess.TimeoutExpired, ValidationError) as exc:
        print(json.dumps({"status": "BLOCKED", "delivery_evidence": False, "reason": str(exc)}, ensure_ascii=False))
        return 30


if __name__ == "__main__":
    raise SystemExit(main())
