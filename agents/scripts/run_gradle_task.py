"""Synchronous Gradle runner for this Android app with a live task log.

Streams executing tasks and a 10s heartbeat. Suppresses UP-TO-DATE noise and
Kotlin `w:` deprecation floods. Full raw log is kept for failure parsing.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from contextlib import contextmanager
import threading
from _env_codes import (  # noqa: E402
    CLASS_CODE,
    CLASS_ENV,
    EXIT_ENV,
    FailureVerdict,
    classify_gradle_failure,
    emit_env_failure,
)
from _live_process import (  # noqa: E402
    enable_line_buffered_stdio,
    find_live_windows_gradle_daemon_pids,
    live_print,
    run_streaming,
    step_progress,
)
from _variants import resolve_or_raise  # noqa: E402
from gradle_error_parser import format_errors, parse_compiler_errors  # noqa: E402
from _vnext_common import ValidationError as _ExpectedArtifactError

_THREAD_BUILD_LOCK = threading.RLock()


def _current_head_sha(repo: Path | None = None) -> str:
    root = Path(repo) if repo else _resolve_repo_root()
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except OSError:
        return ""


@contextmanager
def _build_lock(repo: Path):
    """Single-flight Gradle lock per repository without coupling to deleted workflow state."""
    root = Path(repo).resolve()
    lock_dir = (root / ".agents" / "cache") if (root / ".agents").is_dir() else (root / ".gradle")
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_file = lock_dir / "gradle-build.lock"
    timeout_sec = float(os.environ.get("HARNESS_BUILD_LOCK_TIMEOUT_SEC", "1800") or "1800")
    deadline = time.monotonic() + max(0.0, timeout_sec)
    with _THREAD_BUILD_LOCK:
        with open(lock_file, "a+", encoding="utf-8") as fh:
            if os.name == "nt":
                import msvcrt

                while True:
                    fh.seek(0)
                    try:
                        msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                        break
                    except OSError as exc:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise _ExpectedArtifactError(
                                f"Timed out waiting for Gradle build lock after {timeout_sec:.0f}s ({lock_file})"
                            ) from exc
                        time.sleep(min(0.2, max(0.01, remaining)))
                try:
                    yield
                finally:
                    try:
                        fh.seek(0)
                        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                    except OSError:
                        pass
            else:
                import errno
                import fcntl

                while True:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                        break
                    except OSError as exc:
                        if not isinstance(exc, BlockingIOError) and exc.errno not in (
                            errno.EACCES,
                            errno.EAGAIN,
                            errno.EWOULDBLOCK,
                        ):
                            raise
                        remaining = deadline - time.monotonic()
                        if remaining <= 0:
                            raise _ExpectedArtifactError(
                                f"Timed out waiting for Gradle build lock after {timeout_sec:.0f}s ({lock_file})"
                            ) from exc
                        time.sleep(min(0.2, max(0.01, remaining)))
                try:
                    yield
                finally:
                    try:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                    except OSError:
                        pass

_env_repo = os.environ.get("HARNESS_REPO", "").strip()


def _resolve_repo_root() -> Path:
    if _env_repo:
        return Path(_env_repo).resolve()
    cwd = Path.cwd().resolve()
    if (
        (cwd / "gradlew").is_file()
        or (cwd / "gradlew.bat").is_file()
        or (cwd / "settings.gradle.kts").is_file()
        or (cwd / "settings.gradle").is_file()
    ):
        return cwd
    return Path(__file__).resolve().parent.parent.parent


REPO_ROOT = _resolve_repo_root()

SUPPRESSED_PATTERNS = [
    re.compile(r"^> Task :.*UP-TO-DATE"),
    re.compile(r"^> Task :.*NO-SOURCE"),
    re.compile(r"^> Task :.*SKIPPED"),
    re.compile(r"^Configuration on demand is an incubating feature"),
    re.compile(r"^Reusing configuration cache"),
    re.compile(r"^Calculating task graph"),
    re.compile(r"^Configure project :.*WARNING: Using flatDir"),
    re.compile(r"^Note: Some input files use or override a deprecated API"),
    re.compile(r"^Note: Recompile with -Xlint"),
    re.compile(r"^Note: Some input files use unchecked"),
]
KOTLIN_WARNING = re.compile(r"^w:\s")
# Warnings the build reports on every run; hidden from the live log, counted, and kept in the full log.
WARNING_PATTERNS = [
    KOTLIN_WARNING,
    re.compile(r"^warning:\s", re.IGNORECASE),
    re.compile(r"^\[WARN\]\s"),
    re.compile(r"^OpenJDK 64-Bit Server VM warning:"),
]
# Gradle summary chatter with no task-specific information.
NOISE_PATTERNS = [
    re.compile(r"^> Task :.*FROM-CACHE"),
    re.compile(r"^Deprecated Gradle features were used"),
    re.compile(r"^You can use '--warning-mode all'"),
    re.compile(r"^For more on this, please refer to"),
    re.compile(r"^Configuration cache entry (stored|reused)"),
    re.compile(r"^\[Incubating\] Problems report is available"),
    re.compile(r"^\d+ actionable tasks?:"),
]
RAW_LOG_KEEP = 20
DISPLAY_LINE_LIMIT = 600


def display_line(line: str) -> str:
    """Bound terminal output only; classification and retained logs use original bytes."""
    from _vnext_common import redact
    clean = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", line)
    clean = "".join(c for c in clean if c.isprintable() or c == "\t")
    clean = redact(clean)
    return clean if len(clean) <= DISPLAY_LINE_LIMIT else clean[:DISPLAY_LINE_LIMIT - 3] + "..."


class GradleOutputBudget:
    """Separate ordinary/error quotas keep late diagnostics visible after task noise."""
    def __init__(self):
        self.remaining = {"ordinary": 40, "diagnostic": 40}
        self.hidden = 0

    def __call__(self, line: str) -> bool:
        if not should_echo_gradle(line):
            return False
        category = "diagnostic" if re.search(r"(^e:|error:|FAILED|FAILURE:|BUILD SUCCESSFUL|What went wrong)", line) else "ordinary"
        if self.remaining[category] <= 0:
            self.hidden += 1
            return False
        self.remaining[category] -= 1
        return True


def bounded_summary(text: str, limit: int = 24) -> str:
    lines = text.splitlines()
    summary = "\n".join(display_line(line) for line in lines[:limit])
    if len(lines) > limit:
        summary += "\n[... additional diagnostics retained in the full log]"
    return summary


def is_boilerplate(line: str) -> bool:
    s = line.strip()
    if not s:
        return True
    return any(p.search(s) for p in SUPPRESSED_PATTERNS)


def is_warning(line: str) -> bool:
    s = line.strip()
    return any(p.match(s) for p in WARNING_PATTERNS)


def should_echo_gradle(line: str) -> bool:
    s = line.strip()
    if not s or is_boilerplate(s) or is_warning(s):
        return False
    return not any(p.match(s) for p in NOISE_PATTERNS)


def save_raw_log(repo: Path, task_label: str, raw_log: str) -> Path | None:
    """Full Gradle output under the state directory; the newest RAW_LOG_KEEP files are kept."""
    try:
        from _vnext_common import state_root

        log_dir = state_root(repo) / "logs" / "gradle"
        log_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]+", "_", task_label).strip("_") or "gradle"
        path = log_dir / f"{time.strftime('%Y%m%d-%H%M%S')}-{safe}-{uuid.uuid4().hex[:12]}.log"
        path.write_text(raw_log, encoding="utf-8")
        previous = sorted((p for p in log_dir.glob("*.log") if p != path),
                          key=lambda p: (p.stat().st_mtime_ns, p.name))
        for old in previous[:max(0, len(previous) - RAW_LOG_KEEP + 1)]:
            old.unlink(missing_ok=True)
        return path
    except Exception:
        return None


def result_line(outcome: str, task_label: str, duration: str, hidden_warnings: int, log_path: Path | None) -> str:
    """One closing line per Gradle gate: outcome, duration, hidden warning count, full log location."""
    parts = [f"[RESULT] {outcome} {task_label} in {duration}"]
    if hidden_warnings:
        parts.append(f"{hidden_warnings} warning line{'s' if hidden_warnings != 1 else ''} not shown")
    if log_path is not None:
        parts.append(f"full log: {log_path}")
    return " | ".join(parts)


def is_linked_git_worktree(repo: Path | None = None) -> bool:
    """Detect linked Git worktrees (e.g. Antigravity /swarm or branch subagents), where .git is a gitdir pointer file."""
    root = Path(repo).resolve() if repo else REPO_ROOT
    git_marker = root / ".git"
    return git_marker.is_file() and not git_marker.is_dir()


def with_worktree_daemon_guard(task_args: list[str], repo: Path | None = None) -> list[str]:
    """Prevent multiple 4-8 GB Gradle/Kotlin daemons from spawning across ephemeral Git worktrees."""
    if os.environ.get("HARNESS_WORKTREE_KEEP_DAEMON", "").strip().lower() in {"1", "true", "yes"}:
        return task_args
    if any(arg in {"--daemon", "--no-daemon"} for arg in task_args):
        return task_args
    if is_linked_git_worktree(repo):
        return ["--no-daemon", *task_args]
    return task_args


def with_plain_console(task_args: list[str], *, repo: Path | None = None) -> list[str]:
    guarded = with_worktree_daemon_guard(task_args, repo)
    if any(arg == "--console" or arg.startswith("--console=") for arg in guarded):
        return guarded
    return ["--console=plain", *guarded]


def gradle_wrapper(repo: Path | None = None) -> Path:
    """Repo wrapper for Windows (`gradlew.bat`) and macOS/Linux (`./gradlew`)."""
    root = Path(repo).resolve() if repo else REPO_ROOT
    unix = root / "gradlew"
    win = root / "gradlew.bat"
    if os.name == "nt":
        if win.is_file():
            return win
        if unix.is_file():
            return unix
    else:
        if unix.is_file():
            return unix
        if win.is_file():
            return win
    raise FileNotFoundError(f"No Gradle wrapper in {root} (expected gradlew or gradlew.bat)")


def posix_shell_candidates() -> list[str]:
    """Return usable POSIX shells without selecting the Windows WSL alias."""
    if sys.platform != "win32":
        return [shell for shell in ("bash", "sh") if shutil.which(shell)]

    candidates: list[str] = []
    git_exe = shutil.which("git")
    if git_exe:
        git_path = Path(git_exe)
        git_candidates = (
            git_path.parent / "bash.exe",
            git_path.parent / "sh.exe",
            git_path.parent.parent / "bin" / "bash.exe",
            git_path.parent.parent / "bin" / "sh.exe",
            git_path.parent.parent / "usr" / "bin" / "bash.exe",
            git_path.parent.parent / "usr" / "bin" / "sh.exe",
        )
        candidates.extend(str(path) for path in git_candidates if path.is_file())

    sh = shutil.which("sh")
    if sh:
        candidates.append(sh)
    bash = shutil.which("bash")
    if bash and not re.search(r"[\\/](?:WindowsApps|System32)[\\/]bash\.exe$", bash, re.IGNORECASE):
        candidates.append(bash)
    return list(dict.fromkeys(candidates))


def unix_wrapper_cmd(wrapper: Path, gradle_args: list[str]) -> list[str]:
    """Run the unix gradlew through bash, falling back to sh, then direct exec."""
    if os.name == "nt" and wrapper.is_file():
        try:
            b = wrapper.read_bytes()
            if b"\r\n" in b:
                wrapper.write_bytes(b.replace(b"\r\n", b"\n"))
        except (OSError, ValueError, _ExpectedArtifactError):
            pass
    if sys.platform != "win32" and wrapper.is_absolute():
        target = str(wrapper)
    else:
        target = "./gradlew" if wrapper.name == "gradlew" else str(wrapper)
    for shell in posix_shell_candidates():
        return [shell, target, *gradle_args]
    return [str(wrapper), *gradle_args]



_KOTLIN_ERROR = re.compile(r"^e: (?:file:/+)?(?P<path>.+?\.kts?):(?P<line>\d+)(?::\d+)? (?P<msg>.+)$")
_JAVA_ERROR = re.compile(r"^(?P<path>\S.*?\.java):(?P<line>\d+): error: (?P<msg>.+)$")


def first_build_error(raw_log: str) -> str:
    """The first compiler error as "path:line message", or "" when there is none."""
    for raw in raw_log.splitlines():
        line = raw.strip()
        match = _KOTLIN_ERROR.match(line) or _JAVA_ERROR.match(line)
        if match:
            return f"{match['path'].replace(chr(92), '/')}:{match['line']} {match['msg'].strip()}"
    return ""


def test_failure_only(task: str, raw_log: str) -> bool:
    """Attribute a nonzero exit exclusively to requested test task(s), never to another build failure."""
    expected_tasks = {
        ":" + tok.strip(":")
        for tok in str(task or "").split()
        if tok.strip() and not tok.strip().startswith("-")
    }
    if not expected_tasks:
        return False
    failures = re.findall(r"Execution failed for task ['\"]([^'\"]+)['\"]", raw_log)
    failed_tasks = re.findall(r"(?m)^> Task (\S+) FAILED\s*$", raw_log)
    # A section ends at the next '* ' heading, a blank line or the build result: Gradle 9 prints no
    # '* Try:' after a test failure, so the section would otherwise run to the end of the log.
    sections = re.findall(r"(?ms)^\* What went wrong:[ \t]*\n(.*?)(?=^\* |^[ \t]*$|^BUILD (?:FAILED|SUCCESSFUL)|\Z)", raw_log)
    if not sections or len(sections) > len(expected_tasks):
        return False
    multi_fail_m = re.search(r"Build completed with (\d+) failures", raw_log)
    if multi_fail_m and int(multi_fail_m.group(1)) != len(sections):
        return False
    for sec in sections:
        details = [line.strip() for line in sec.splitlines() if line.strip()]
        if len(details) != 2 or not details[0].startswith("Execution failed for task ") or not details[1].startswith("> There were failing tests"):
            return False
    return (
        bool(failures)
        and all(":" + item.strip(":") in expected_tasks for item in failures + failed_tasks)
        and "There were failing tests" in raw_log
        and not parse_compiler_errors(raw_log)
    )


def run_gradle(task_args: list[str], *, outcome: dict | None = None, cwd: Path | str | None = None) -> int:
    try:
        with _build_lock(Path(cwd).resolve() if cwd else REPO_ROOT):
            return _run_gradle_locked(task_args, outcome=outcome, cwd=cwd)
    except _ExpectedArtifactError as exc:
        live_print(f"[FAIL] Build execution unavailable: {exc}", err=True)
        return EXIT_ENV


def diagnostic_assemble(repo: Path, task: str) -> dict:
    from _variants import resolve_assemble_task
    if task != resolve_assemble_task(repo):
        raise ValueError("Expected configured assemble task")
    diagnostic: dict = {}
    with _build_lock(repo):
        code = _run_gradle_locked([task], cwd=repo, diagnostic=diagnostic)
    if code:
        raise ValueError(f"Diagnostic assemble failed ({code})")
    return diagnostic


def _run_gradle_locked(task_args: list[str], *, outcome: dict | None = None, cwd: Path | str | None = None,
                       diagnostic: dict | None = None) -> int:
    enable_line_buffered_stdio()
    if outcome is not None:
        outcome.clear()
        outcome["test_failure_only"] = False
    run_root = Path(cwd).resolve() if cwd else REPO_ROOT
    gradle_args = with_plain_console(task_args, repo=run_root)
    explicit_tasks: list[str] = []
    skip_next = False
    for _arg in task_args:
        if skip_next:
            skip_next = False
            continue
        if _arg == "--tests":
            skip_next = True
            continue
        if not _arg.startswith("-"):
            explicit_tasks.append(_arg)
    task_label = " ".join(explicit_tasks) if len(explicit_tasks) > 1 else (task_args[0] if task_args else "gradle")
    target_labels = explicit_tasks or [task_args[0] if task_args else "gradle"]

    def record(status: str, exit_code: int, env_class: str = "", detail: str = "", **extra) -> None:
        if diagnostic is not None:
            diagnostic.update({"status": status, "exit_code": exit_code, "detail": detail, **extra})

    try:
        wrapper = gradle_wrapper(run_root)
    except FileNotFoundError as exc:
        live_print(f"[!] {exc}", err=True)
        verdict = FailureVerdict(CLASS_ENV, str(exc))
        record("ENV", EXIT_ENV, verdict.env_class, verdict.reason)
        emit_env_failure(verdict, "run_gradle_task.py")
        return EXIT_ENV
    if wrapper.name == "gradlew":
        if os.name == "nt" and not posix_shell_candidates():
            msg = "gradlew.bat is missing on Windows and neither bash nor sh was found in PATH to execute gradlew. Please restore gradlew.bat or install Git Bash."
            live_print(f"[!] {msg}", err=True)
            verdict = FailureVerdict(CLASS_ENV, msg)
            record("ENV", EXIT_ENV, verdict.env_class, verdict.reason)
            emit_env_failure(verdict, "run_gradle_task.py")
            return EXIT_ENV
        gradle_cmd = unix_wrapper_cmd(wrapper, gradle_args)
    else:
        gradle_cmd = [str(wrapper), *gradle_args]
    live_print(f"[*] Executing: {wrapper.name} {' '.join(gradle_args)}")
    started = time.time()

    env = os.environ.copy()
    env.pop("BASH_ENV", None)
    env.pop("ENV", None)
    env["PYTHONIOENCODING"] = "utf-8"

    # run_streaming owns the quiet-output heartbeat for this step.
    output_budget = GradleOutputBudget()
    with step_progress(f"Gradle: {task_label}", heartbeat_sec=0):
        code, raw_log, echoed = run_streaming(
            gradle_cmd,
            cwd=str(run_root),
            env=env,
            heartbeat_sec=10.0,
            should_echo=output_budget,
            format_echo=display_line,
            label="gradle",
        )

    elapsed_text = f"{time.time() - started:.1f}s"
    hidden_warnings = sum(1 for line in raw_log.splitlines() if is_warning(line))
    log_path = save_raw_log(run_root, task_label, raw_log)
    if log_path is None:
        live_print("[!] Full Gradle log could not be saved; displayed output is bounded.")
    elif output_budget.hidden:
        live_print(f"[*] {output_budget.hidden} additional output lines retained in the full log.")
    important_lines = deque(maxlen=24)
    for line in raw_log.splitlines():
        # Select from the original log, independently of the exhausted live
        # quota. Noncompiler configuration/dependency errors need their context.
        if should_echo_gradle(line):
            important_lines.append(line)

    if code != 0:
        verdict = classify_gradle_failure(code, raw_log)
        if verdict.env_class != CLASS_CODE:
            live_print(f"[!] BUILD FAILED (exit {code}) — environment problem, no code fixes allowed")
            record("ENV", EXIT_ENV, verdict.env_class, verdict.reason)
            emit_env_failure(verdict, "run_gradle_task.py")
            live_print(result_line("ENV", task_label, elapsed_text, hidden_warnings, log_path))
            return EXIT_ENV
        record("FAIL", code, verdict.env_class, verdict.reason)
        if outcome is not None:
            outcome["test_failure_only"] = test_failure_only(task_label, raw_log)
            outcome["first_error"] = first_build_error(raw_log)

    if code == 0:
        apk_info: list[tuple[str, int]] = []
        try:
            from _product import PROJECT_KIND
        except ImportError:
            PROJECT_KIND = "application"
        if PROJECT_KIND == "application" and any("assemble" in arg.lower() for arg in task_args):
            try:
                from _variants import apk_relative

                cand = (run_root / apk_relative()).resolve()
                if cand.is_file():
                    apk_info.append((cand.relative_to(run_root).as_posix(), cand.stat().st_size))
            except Exception:
                pass
        record("PASS", 0, apks=[p for p, _ in apk_info])
        hint = display_line(_duration_hint(raw_log))
        if hint == "done":
            hint = f"{time.time() - started:.1f}s"
        live_print(f"[+] BUILD SUCCESSFUL in {hint}")
        for item in echoed[-12:]:
            lower = item.lower()
            if "BUILD SUCCESSFUL" in item or "tests completed" in lower or " passed" in lower:
                live_print(f"    {display_line(item)}")
        for apk_rel, apk_bytes in apk_info:
            live_print(f"    APK: {apk_rel} ({apk_bytes / (1024 * 1024):.1f} MB)")
        live_print(result_line("PASS", task_label, hint, hidden_warnings, log_path))
        return 0

    live_print(f"[!] BUILD FAILED (exit {code})")
    parsed = parse_compiler_errors(raw_log)
    if parsed:
        live_print(bounded_summary(format_errors(parsed[:20])))
        if len(parsed) > 20:
            live_print(f"[*] Showing at most 20 of {len(parsed)} compiler diagnostics; inspect the full log for details.")
    else:
        live_print("--- Isolated Error Output ---")
        live_print(bounded_summary("\n".join(important_lines)))
    live_print(result_line("FAIL", task_label, elapsed_text, hidden_warnings, log_path))
    return code


def _duration_hint(raw_log: str) -> str:
    for line in reversed(raw_log.splitlines()):
        if "BUILD SUCCESSFUL" in line and " in " in line:
            return line.split(" in ", 1)[-1].strip()
    return "done"


def extract_flavor(task_args: list[str]) -> tuple[str | None, list[str]]:
    """Pull a leading --flavor NAME or --flavor=NAME out of the task list."""
    if task_args and task_args[0] == "--flavor":
        if len(task_args) < 2:
            return None, task_args
        return task_args[1], task_args[2:]
    if task_args and task_args[0].startswith("--flavor="):
        return (task_args[0].split("=", 1)[1].strip() or None), task_args[1:]
    return None, task_args


WARM_DAEMON_DEFAULT_MAX_HOLD_SEC = 14400.0  # 4 hours


def warm_gradle_daemon(
    repo: Path,
    *,
    hold_windows: bool = True,
    poll_interval_sec: float = 15.0,
    max_hold_sec: float = WARM_DAEMON_DEFAULT_MAX_HOLD_SEC,
    pid_finder=None,
    os_name: str | None = None,
    runner=None,
) -> int:
    """Warm a compatible Gradle daemon and (on Windows) hold its Job Object alive up to 4 hours until it stops."""
    enable_line_buffered_stdio()
    eff_max_hold = float(max_hold_sec)
    if eff_max_hold == WARM_DAEMON_DEFAULT_MAX_HOLD_SEC:
        env_hold = os.environ.get("HARNESS_WARM_DAEMON_MAX_HOLD_SEC", "").strip()
        if env_hold:
            try:
                eff_max_hold = float(env_hold)
            except ValueError:
                pass
    run_root = Path(repo).resolve()
    if is_linked_git_worktree(run_root):
        live_print("[SKIP] Linked Git worktree uses --no-daemon; skipping daemon warm-up.")
        return 0
    eff_os = os_name if os_name is not None else os.name
    finder = pid_finder or find_live_windows_gradle_daemon_pids
    run_fn = runner or run_gradle
    if eff_os == "nt":
        existing = list(finder(run_root, os.environ))
        if existing:
            live_print(f"[OK] Reusing existing live Gradle daemon (PID {existing}) — no duplicate spawned.")
            return 0
    rc = int(run_fn(["help"], cwd=run_root))
    if rc != 0:
        return rc
    if eff_os != "nt" or not hold_windows:
        live_print("[OK] Gradle daemon warmed; exiting.")
        return 0
    tracked = set(finder(run_root, os.environ))
    if not tracked:
        live_print("[OK] Gradle finished without a persistent daemon; exiting.")
        return 0
    hold_hours = eff_max_hold / 3600.0
    live_print(
        f"[OK] Gradle daemon warm (PID {sorted(tracked)}); holding process group alive up to {hold_hours:.1f}h until daemon stops or idles out..."
    )
    deadline = time.monotonic() + max(0.0, eff_max_hold)
    interval = max(0.01, float(poll_interval_sec))
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                try:
                    with _build_lock(run_root):
                        pass
                except _ExpectedArtifactError:
                    pass
                live_print("[OK] Gradle daemon keeper max hold reached; exiting.")
                return 0
            time.sleep(min(interval, remaining))
            alive = tracked.intersection(finder(run_root, os.environ))
            if not alive:
                live_print("[OK] Gradle daemon stopped; keeper exiting.")
                return 0
    except KeyboardInterrupt:
        live_print("[OK] Gradle daemon keeper interrupted; exiting.")
        return 0


def main() -> None:
    enable_line_buffered_stdio()
    parser = argparse.ArgumentParser(description="Live Gradle runner for this app")
    parser.add_argument(
        "--warm-daemon",
        action="store_true",
        help="Warm a compatible Gradle daemon (and on Windows hold its process group alive until it stops).",
    )
    parser.add_argument(
        "--no-hold",
        action="store_true",
        help="With --warm-daemon, exit immediately after warm-up without holding on Windows.",
    )
    parser.add_argument(
        "gradle_args",
        nargs=argparse.REMAINDER,
        help="Gradle task arguments (e.g. :app:assembleDebug)",
    )
    args = parser.parse_args()
    task_args = list(args.gradle_args)
    if task_args and task_args[0] == "--":
        task_args = task_args[1:]

    if args.warm_daemon or "--warm-daemon" in task_args:
        hold_windows = not (args.no_hold or "--no-hold" in task_args)
        sys.exit(warm_gradle_daemon(_resolve_repo_root(), hold_windows=hold_windows))

    flavor, task_args = extract_flavor(task_args)
    if flavor is None and any(arg == "--flavor" for arg in task_args[:2]):
        live_print("Usage: python run_gradle_task.py --flavor <name> <gradle_tasks...>", err=True)
        sys.exit(1)

    if not task_args:
        live_print("Usage: python run_gradle_task.py [--flavor <name>] <gradle_tasks_and_args>", err=True)
        sys.exit(1)
    try:
        active_flavor, _resolved_task = resolve_or_raise(flavor)
    except SystemExit as exc:
        live_print(str(exc), err=True)
        sys.exit(1)
    if active_flavor:
        live_print(f"[*] Active build variant: {active_flavor} (debug)")
    sys.exit(run_gradle(task_args, cwd=_resolve_repo_root()))


if __name__ == "__main__":
    main()
