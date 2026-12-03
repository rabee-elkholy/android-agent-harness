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
import sys
import time
import uuid
from collections import deque
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env_codes import (  # noqa: E402
    CLASS_CODE,
    CLASS_ENV,
    EXIT_ENV,
    FailureVerdict,
    classify_gradle_failure,
    emit_env_failure,
)
from _gate_results import (  # noqa: E402
    current_head_sha,
    gate_artifact_name,
    write_gate_result,
)
from _live_process import enable_line_buffered_stdio, live_print, run_streaming, step_progress  # noqa: E402
from _variants import resolve_or_raise  # noqa: E402
from gradle_error_parser import format_errors, parse_compiler_errors  # noqa: E402
from artifact_set import build_artifact_set, resolve_artifacts  # noqa: E402
from _vnext_common import ValidationError as _ExpectedArtifactError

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


def validate_reviewer_precondition_before_assemble(
    repo: Path,
    state_dir: Path,
) -> tuple[bool, str]:
    """Validate that required specialist reviews have passed before assembleDebug.

    Fail-closed: Returns (False, reason) if evidence is missing, malformed, stale,
    contains unresolved blocking findings, or required coverage is incomplete.
    Returns (True, reason) only if reviews are not required or all required reviews passed.
    """
    active_p = state_dir / "active-task.json"
    plan_data = None
    tid = ""
    if active_p.is_file():
        try:
            active_task_data = json.loads(active_p.read_text(encoding="utf-8-sig"))
            tid = str(active_task_data.get("task_id") or "").strip()
        except (OSError, ValueError, _ExpectedArtifactError):
            pass

    if not tid:
        try:
            from mutation_guard import active_plan
            plan_data = active_plan(repo)
            tid = str(plan_data.get("task_id") or "").strip()
        except Exception:
            return False, "NO_ACTIVE_TASK: an approved active task is required for assemble"

    if not tid:
        return False, "NO_ACTIVE_TASK: active task identity is missing"

    if plan_data is None:
        plan_p = state_dir / "tasks" / tid / "plan.json"
        if not plan_p.is_file():
            return False, f"Task {tid} plan.json missing"

        try:
            plan_data = json.loads(plan_p.read_text(encoding="utf-8-sig"))
        except Exception as exc:
            return False, f"Task {tid} plan.json is unreadable or malformed: {exc}"

    status = str(plan_data.get("status") or "").upper()
    if status == "IMPLEMENTING":
        return True, "DIAGNOSTIC_ASSEMBLE_DURING_IMPLEMENTATION"
    if status not in ("VERIFYING", "READY_FOR_DELIVERY"):
        return False, f"Active task status {status or 'UNKNOWN'} does not authorize assemble"

    current_run_p = state_dir / "tasks" / tid / "current-run.json"
    if not current_run_p.is_file():
        return False, f"Task {tid} is VERIFYING but current-run.json is missing"

    try:
        current_run = json.loads(current_run_p.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        return False, f"Task {tid} current-run.json is unreadable or malformed: {exc}"

    policy_raw = str(current_run.get("policy") or "")
    if not policy_raw:
        return False, f"Task {tid} current-run.json missing policy reference"

    policy_p = Path(policy_raw)
    if not policy_p.is_file():
        if (state_dir / policy_p).is_file():
            policy_p = state_dir / policy_p
        elif (repo / policy_p).is_file():
            policy_p = repo / policy_p

    if not policy_p.is_file():
        return False, f"Policy file not found: {policy_p}"

    try:
        pol_data = json.loads(policy_p.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        return False, f"Policy file is unreadable or malformed: {exc}"

    required_revs = list(pol_data.get("reviewers") or [])
    if not required_revs:
        return True, "Policy requires no reviewers"

    snap = str(current_run.get("snapshot") or current_run.get("delivery_snapshot_sha256") or "")
    r_id = str(current_run.get("run_id") or "")
    change_set = str(current_run.get("change_set_sha256") or "")
    if not snap or not r_id:
        return False, "current-run missing snapshot or run_id"

    try:
        from evidence_store import EvidenceStore
        store = EvidenceStore(state_dir)
        rev_entry = store.read(snap, r_id, "reviews")
    except Exception as exc:
        return False, f"Required reviews evidence missing, stale, or invalid: {exc}"

    if rev_entry.get("change_set_sha256") and change_set and rev_entry.get("change_set_sha256") != change_set:
        return False, "reviews evidence change-set mismatch"

    if str(rev_entry.get("status") or "").upper() != "PASS":
        return False, f"reviews evidence status is {rev_entry.get('status')}, expected PASS"

    rev_ev = rev_entry.get("evidence") or {}
    if not isinstance(rev_ev, dict):
        return False, "reviews evidence payload is malformed"

    if rev_ev.get("developer_override"):
        return True, "developer override present in reviews evidence"

    covered = set(rev_ev.get("reviewers") or [])
    missing_revs = set(required_revs) - covered
    if missing_revs:
        return False, f"Incomplete reviewer coverage: missing {sorted(missing_revs)}"

    if rev_ev.get("blocking_findings"):
        return False, f"Reviews contain unresolved blocking findings: {rev_ev.get('blocking_findings')}"

    return True, "All required reviewers passed"


def run_gradle(task_args: list[str], *, outcome: dict | None = None, cwd: Path | str | None = None) -> int:
    from build_execution import build_lock
    try:
        with build_lock(Path(cwd).resolve() if cwd else REPO_ROOT):
            return _run_gradle_locked(task_args, outcome=outcome, cwd=cwd)
    except _ExpectedArtifactError as exc:
        live_print(f"[FAIL] Build execution unavailable: {exc}", err=True)
        return EXIT_ENV


def diagnostic_assemble(repo: Path, task: str) -> dict:
    from build_execution import build_lock
    from mutation_guard import active_plan
    from plan_authority import require_mutation
    from _variants import resolve_assemble_task
    require_mutation(active_plan(repo))
    if task != resolve_assemble_task(repo):
        raise ValueError("Expected configured assemble task")
    diagnostic = {}
    with build_lock(repo):
        code = _run_gradle_locked([task], cwd=repo, diagnostic=diagnostic)
    if code or not diagnostic.get("artifact_set"):
        raise ValueError(f"Diagnostic assemble failed ({code})")
    return diagnostic["artifact_set"]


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
            diagnostic.update(extra)
            return
        sha_now = current_head_sha()
        for t_item in target_labels:
            write_gate_result(gate_artifact_name(t_item), {
                "schema_version": 1,
                "task": t_item,
                "status": status,
                "exit_code": exit_code,
                "env_class": env_class,
                "git_sha": sha_now,
                "detail": detail,
                **extra,
            })

    if any("assemble" in arg.lower() for arg in task_args):
        state_dir = run_root / ".agents" / "state"
        try:
            allowed, reason = validate_reviewer_precondition_before_assemble(run_root, state_dir)
            if not allowed:
                msg = f"Pipeline order violation: required specialist reviewers must pass before running assembleDebug ({reason})."
                live_print(f"[FAIL] {msg}", err=True)
                record("FAIL", 1, "CODE", msg)
                return 1
        except Exception as exc:
            msg = f"Reviewer precondition validation failed closed: {type(exc).__name__}: {exc}"
            live_print(f"[FAIL] {msg}", err=True)
            record("FAIL", 1, "CODE", msg)
            return 1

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
        artifact_set = None
        artifact_error = ""
        try:
            from _product import PROJECT_KIND
        except ImportError:
            PROJECT_KIND = "application"
        if PROJECT_KIND == "application" and any("assemble" in arg.lower() for arg in task_args):
            try:
                from _product import APPLICATION_ID
                from _variants import apk_relative

                paths = resolve_artifacts(run_root, task_label, apk_relative())
                artifact_set = build_artifact_set(
                    run_root,
                    task_label,
                    paths,
                    application_id=str(APPLICATION_ID or ""),
                )
            except Exception as exc:
                artifact_error = str(exc)
        if artifact_error:
            record("FAIL", 1, "CODE", artifact_error)
            live_print(f"[!] BUILD OUTPUT AMBIGUOUS: {artifact_error}", err=True)
            live_print(result_line("FAIL", task_label, elapsed_text, hidden_warnings, log_path))
            return 1
        record("PASS", 0, artifact_set=artifact_set)
        hint = display_line(_duration_hint(raw_log))
        if hint == "done":
            hint = f"{time.time() - started:.1f}s"
        live_print(f"[+] BUILD SUCCESSFUL in {hint}")
        for item in echoed[-12:]:
            lower = item.lower()
            if "BUILD SUCCESSFUL" in item or "tests completed" in lower or " passed" in lower:
                live_print(f"    {display_line(item)}")
        if artifact_set:
            live_print(f"[+] Installable artifact set: {artifact_set['artifact_set_sha256'][:12]}")
            for member in artifact_set["members"]:
                live_print(f"    {member['path']} ({int(member['size']) / (1024 * 1024):.1f} MB)")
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


def main() -> None:
    enable_line_buffered_stdio()
    parser = argparse.ArgumentParser(description="Live Gradle runner for this app")
    parser.add_argument(
        "gradle_args",
        nargs=argparse.REMAINDER,
        help="Gradle task arguments (e.g. :app:assembleDebug)",
    )
    args = parser.parse_args()
    task_args = list(args.gradle_args)
    if task_args and task_args[0] == "--":
        task_args = task_args[1:]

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
