"""Plan-aware mutation barrier shared by host hook adapters."""
from __future__ import annotations

import re
import os
import shutil
import sys
from pathlib import Path

from _vnext_common import ValidationError, read_json
from plan_authority import require_mutation


INSPECTION_SCRIPTS = {"android_inspect", "project_graph", "task_context", "harness_doctor", "change_classifier", "review_policy", "delegation_policy", "delivery_manifest", "review_execution", "task_metrics", "incident_reporter", "pm_discovery", "logcat_doctor", "session_forensics", "static_health_bridge", "dep_inspect", "companion_workspaces"}
VERIFICATION_SCRIPTS = {
    "run_gradle_task", "run_tests_gate", "preflight", "preflight_check", "review_package",
    "record_review", "final_verifier", "final_verdict", "check_strings",
    "room_guard", "perf_guard", "fast_kt_lint", "run_device", "capture_screen", "logcat_doctor",
    "phase_review", "review_models", "execution_mode", "task_git_lineage", "verification_contract", "journey_runner", "verification_steps", "android_ui",
    "phone_e2e",
    "roborazzi_gate",
    "maestro_bridge",
}
BOOTSTRAP_ACTIONS = {
    "draft", "quick-start", "revise", "begin", "status", "approve", "approve-sensitive", "prepare-verification",
    "deliver", "debug-evidence", "recover-stale", "recover-active", "validate-finding", "reconcile-delivery", "switch", "merge",
    "checkpoint-phase", "begin-next-phase", "handoff", "reconcile-handoff", "review-budget", "continue", "change-decision", "plan-note",
    "heal", "bridge",
}
SHELL_LAUNDERING = re.compile(r"`|\$|[<>^]|(?<!\|)\|(?!\|)|(?<!&)&(?!&)")
GIT_RANGE_READ = re.compile(r"git(?:\.exe)?\s+(?:log|rev-list|show|diff|merge-base|grep|ls-files)\s", re.I)
GIT_REV_EXCLUSION = re.compile(r"(?<=\s)\^(?=[\w.])")
GIT_REV_PARENT_SUFFIX = re.compile(
    r"(?<=[0-9A-Za-z])(?:\^(?:\d*|\{(?:commit|tree|tag|blob|object)\}))+(?=\s|\.\.|\.\.\.|$)"
)


# Read-only PowerShell cmdlets (Antigravity on Windows runs PowerShell). Pipes,
# redirection and $(...) are rejected before this by SHELL_LAUNDERING.
POWERSHELL_READ_CMDLETS = {"get-childitem", "gci", "dir", "get-content", "gc", "select-string", "sls", "test-path", "get-location", "get-item", "gi", "get-command", "gcm"}

# Content-derived surfaces that a pre-edit check must not take from a tracked file's existing text.
PRE_EXISTING_CONTENT_SURFACES = {"AUTH", "BILLING", "SECURITY", "SENSITIVE_DATA", "CRYPTO"}


def _is_tracked(root: Path, rel_posix: str) -> bool:
    """True when the file is in the last commit (existed before the task).

    A file only staged (the IDE adds new files to the index) is new: its sign-in or purchase code is
    part of the change, never "existing content".
    """
    import subprocess
    try:
        return subprocess.run(
            ["git", "cat-file", "-e", f"HEAD:{rel_posix}"],
            cwd=str(root), capture_output=True, check=False, timeout=10,
        ).returncode == 0
    except Exception:
        return False


def _tokens(command: str) -> list[str]:
    # Windows paths must retain backslashes. Reject ambiguous shell syntax;
    # these exemptions are intentionally narrower than a general shell parser.
    import shlex
    try:
        values = shlex.split(command, posix=False)
    except ValueError:
        return []
    return [value[1:-1] if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'" else value for value in values]


def _trusted_script(path: str, repo: Path | str, name: str) -> bool:
    root = Path(repo).resolve()
    script = Path(path)
    resolved = (script if script.is_absolute() else root / script).resolve()
    here = Path(__file__).resolve().parent
    if name not in {"harness_cli.py", "harness.py"} and resolved in {root / ".agents/scripts" / name, here / name}:
        return True
    if name == "harness_cli.py" and here.parent.name == "agents" and resolved == here.parents[1] / name:
        return True
    if name == "harness.py" and resolved in {root / ".agents/harness.py", root / "agents/harness.py", here.parent / "harness.py"}:
        return True
    configured = os.environ.get("HARNESS_KIT", "").strip()
    if configured:
        kit = Path(configured).expanduser().resolve()
        expected = kit / name if name in {"harness_cli.py", "harness.py"} else kit / "agents/scripts" / name
        if resolved == expected:
            return True
    # Installer entry points also live in the user's pinned kit cache. Resolve
    # first so traversal and symlinks cannot escape the expected script path.
    cache = (Path.home() / ".android-harness").resolve()
    try:
        parts = resolved.relative_to(cache).parts
    except ValueError:
        return False
    if not parts or not (parts[0] == "kit" or parts[0].startswith("kit-stage-")):
        return False
    expected = (name,) if name in {"harness_cli.py", "harness.py"} else ("agents", "scripts", name)
    return parts[1:] == expected


def _entry(command: str, repo: Path | str = ".") -> tuple[str, list[str]]:
    tokens = _tokens(command)
    if not tokens:
        return "", []
    executable = tokens[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
    if "/" in tokens[0] or "\\" in tokens[0]:
        # A familiar basename is not proof of executable identity. Only the
        # actual interpreter or an installed PATH executable outside this repo
        # may be addressed by path; repo-local lookalikes remain untrusted.
        candidate = Path(tokens[0]).expanduser()
        candidate = (candidate if candidate.is_absolute() else Path(repo) / candidate).resolve()
        installed = shutil.which(executable)
        trusted = {Path(sys.executable).resolve()}
        if installed:
            resolved = Path(installed).resolve()
            if not resolved.is_relative_to(Path(repo).resolve()):
                trusted.add(resolved)
        if executable in {"adb", "adb.exe"}:
            sdk_roots = [os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT")]
            sdk_roots.extend([
                str(Path.home() / "AppData/Local/Android/Sdk"),
                str(Path.home() / "Library/Android/sdk"),
                str(Path.home() / "Android/Sdk"),
            ])
            for sdk_root in sdk_roots:
                if not sdk_root:
                    continue
                for adb_name in ("adb.exe", "adb"):
                    sdk_adb = (Path(sdk_root).expanduser() / "platform-tools" / adb_name).resolve()
                    if not sdk_adb.is_relative_to(Path(repo).resolve()):
                        trusted.add(sdk_adb)
        if executable in {"jar", "jar.exe", "javap", "javap.exe", "keytool", "keytool.exe"} and os.environ.get("JAVA_HOME"):
            for jdk_bin in ("jar.exe", "jar", "javap.exe", "javap", "keytool.exe", "keytool"):
                jdk_exe = (Path(os.environ["JAVA_HOME"]).expanduser() / "bin" / jdk_bin).resolve()
                if not jdk_exe.is_relative_to(Path(repo).resolve()):
                    trusted.add(jdk_exe)
        if candidate not in trusted:
            return "", []
    if executable.endswith(".exe") and executable[:-4] in {"git", "rg", "grep", "head", "tail", "ls", "pwd", "wc", "cat", "adb", "jar", "javap", "tar", "keytool", "where", "which", "java", "javac", "node", "curl"}:
        executable = executable[:-4]
    elif executable.endswith((".cmd", ".bat")) and executable[:-4] in {"npm", "npx"}:
        executable = executable[:-4]
    if re.fullmatch(r"(?:python(?:\d+(?:\.\d+)?)?|py)(?:\.exe)?", executable):
        py_idx = 1
        while py_idx < len(tokens) and re.fullmatch(r"-(?:3(?:\.\d+)?|u|B|S|E)", tokens[py_idx]):
            py_idx += 1
        if len(tokens) == py_idx + 1 and tokens[py_idx] in {"--version", "-V"}:
            return "version-probe", []
        if len(tokens) <= py_idx:
            return "", []
        if tokens[py_idx] == "-m" and len(tokens) > py_idx + 1 and tokens[py_idx + 1] == "compileall":
            return "compileall", tokens[py_idx + 2:]
        path = tokens[py_idx].replace("\\", "/")
        name = path.rsplit("/", 1)[-1]
        known = INSPECTION_SCRIPTS | VERIFICATION_SCRIPTS | {"symbol_edit", "safe_file_ops", "workflow", "setup_wizard", "repair", "pm_sync", "web_relay"}
        if not _trusted_script(path, repo, name):
            return "", []
        if name in {"harness_cli.py", "harness.py"}:
            return "harness_cli", tokens[py_idx + 1:]
        if name.endswith(".py") and name[:-3] in known:
            return name[:-3], tokens[py_idx + 1:]
        return "", []
    if executable in {"java", "javac", "node", "npm", "npx"}:
        if len(tokens) == 2 and tokens[1] in {"--version", "-version", "-v", "-V"}:
            return "version-probe", []
        return "", []
    if executable in {"git", "rg", "grep", "head", "tail", "ls", "pwd", "wc", "cat", "android-harness", "adb", "test", "[", "xcrun", "xcodebuild", "swift", "jar", "javap", "tar", "keytool", "where", "which", "curl"}:
        return executable, tokens[1:]
    if executable in POWERSHELL_READ_CMDLETS:
        return "powershell-read", tokens[1:]
    if executable in {"gradlew", "gradlew.bat", "gradle"}:
        return executable, tokens[1:]
    return "", []


READ_ONLY_GIT_BRANCH_FLAGS = frozenset({
    "--show-current", "-a", "--all", "-r", "--remotes", "-v", "-vv", "--verbose", "--list", "-l",
    "--merged", "--no-merged", "--contains", "--no-contains",
})


def is_read_only_git_branch(args: list[str]) -> bool:
    """`git branch` that only lists or names branches (real app: `--show-current` was refused as a mutation)."""
    if args[:1] != ["branch"]:
        return False
    rest = args[1:]
    has_list_mode = "--list" in rest or (
        "-l" in rest and any(f in rest for f in ("-a", "--all", "-r", "--remotes"))
    )
    for index, arg in enumerate(rest):
        if arg in READ_ONLY_GIT_BRANCH_FLAGS:
            continue
        # The value of --contains/--merged and friends (a commit or branch name), or pattern arguments in --list mode.
        if not arg.startswith("-"):
            if index > 0 and rest[index - 1] in {"--merged", "--no-merged", "--contains", "--no-contains", "--list", "-l"}:
                if rest[index - 1] != "-l" or has_list_mode or index < len(rest) - 1:
                    continue
            if has_list_mode:
                continue
        return False
    return True


def is_read_only_git_remote(args: list[str]) -> bool:
    """True for strictly read-only `git remote` inspection (`remote`, `-v`, `show`, `get-url`)."""
    if args[:1] != ["remote"]:
        return False
    rest = args[1:]
    if not rest:
        return True
    if rest in (["-v"], ["--verbose"]):
        return True
    sub = rest[0]
    if sub == "show":
        return len(rest) == 1 or (len(rest) == 2 and not rest[1].startswith("-"))
    if sub == "get-url":
        pos = [a for a in rest[1:] if not a.startswith("-")]
        flags = [a for a in rest[1:] if a.startswith("-")]
        return len(pos) == 1 and all(f in {"--push", "--all"} for f in flags)
    return False


_GIT_TAG_RO_FLAGS = frozenset({"-l", "--list", "-n", "-v", "--verify", "-i", "--ignore-case", "--column", "--no-column"})
_GIT_TAG_RO_VALUE_FLAGS = frozenset({"--sort", "--merged", "--no-merged", "--contains", "--no-contains", "--points-at", "--format"})


def is_read_only_git_tag(args: list[str]) -> bool:
    """True for strictly read-only `git tag` listing/verification (`tag`, `tag -l`, `tag --list`, `tag -v`)."""
    if args[:1] != ["tag"]:
        return False
    rest = args[1:]
    if not rest:
        return True
    saw_read_mode = False
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in {"-l", "--list", "-v", "--verify"}:
            saw_read_mode = True
            i += 1
        elif arg in _GIT_TAG_RO_FLAGS or re.fullmatch(r"-n\d+", arg):
            i += 1
        elif arg in _GIT_TAG_RO_VALUE_FLAGS and i + 1 < len(rest):
            i += 2
        elif any(arg.startswith(f + "=") for f in _GIT_TAG_RO_VALUE_FLAGS):
            i += 1
        elif arg.startswith("-"):
            return False
        else:
            i += 1
    return saw_read_mode


def is_read_only_git_stash(args: list[str]) -> bool:
    """True for strictly read-only `git stash list` / `git stash show`."""
    if args[:1] != ["stash"] or len(args) < 2 or args[1] not in {"list", "show"}:
        return False
    return not any(a.startswith(("--output", "--ext-diff", "--textconv")) for a in args[2:])


_GIT_CONFIG_RO_ACTIONS = frozenset({"--get", "--get-all", "--get-regexp", "--get-urlmatch", "--list", "-l"})
_GIT_CONFIG_RO_SCOPES = frozenset({
    "--local", "--global", "--system", "--worktree", "--show-origin", "--show-scope",
    "--name-only", "--null", "-z", "--includes", "--no-includes", "--bool", "--int", "--path",
})
_GIT_CONFIG_RO_VALUE_FLAGS = frozenset({"--default", "--type"})
_GIT_CONFIG_MUTATE_OR_EXTERNAL_FLAGS = frozenset({
    "--add", "--unset", "--unset-all", "--replace-all", "--rename-section",
    "--remove-section", "--edit", "-e", "--file", "-f",
})


def is_read_only_git_config(args: list[str]) -> bool:
    """True only for explicit read-only `git config` queries (`--get`, `--get-all`, `--get-regexp`, `--get-urlmatch`, `-l`/`--list`)."""
    if args[:1] != ["config"] or len(args) < 2:
        return False
    rest = args[1:]
    read_actions: list[str] = []
    positionals = 0
    i = 0
    while i < len(rest):
        arg = rest[i]
        if arg in _GIT_CONFIG_MUTATE_OR_EXTERNAL_FLAGS or any(arg.startswith(f + "=") for f in _GIT_CONFIG_MUTATE_OR_EXTERNAL_FLAGS):
            return False
        if arg in _GIT_CONFIG_RO_ACTIONS:
            read_actions.append(arg)
            i += 1
        elif arg in _GIT_CONFIG_RO_SCOPES:
            i += 1
        elif arg in _GIT_CONFIG_RO_VALUE_FLAGS and i + 1 < len(rest):
            i += 2
        elif any(arg.startswith(f + "=") for f in _GIT_CONFIG_RO_VALUE_FLAGS):
            i += 1
        elif arg.startswith("-"):
            return False
        else:
            positionals += 1
            i += 1
    if not read_actions:
        return False
    if any(a in {"-l", "--list"} for a in read_actions) and len(read_actions) == 1:
        return positionals == 0
    return 1 <= positionals <= 2


def is_read_only_git_inspection_sub(args: list[str]) -> bool:
    return (
        is_read_only_git_branch(args)
        or is_read_only_git_tag(args)
        or is_read_only_git_stash(args)
        or is_read_only_git_config(args)
    )


_CURL_RO_BOOL_FLAGS = frozenset({
    "-s", "--silent", "-S", "--show-error", "-i", "--include", "-I", "--head",
    "-L", "--location", "-v", "--verbose", "-f", "--fail", "--fail-with-body",
    "-k", "--insecure", "--compressed", "--http1.1", "--http2",
})
_CURL_RO_SHORT_CHARS = frozenset("sSiILvfk")
_CURL_RO_SENSITIVE_HEADER_RE = re.compile(r"^(?:authorization|proxy-authorization|cookie|x-api-key)\s*:", re.I)


def _is_valid_ro_curl_url(raw_url: str, sensitive_values_fn) -> bool:
    from urllib.parse import urlsplit
    u = str(raw_url or "").strip()
    low = u.lower()
    if not (low.startswith("http://") or low.startswith("https://")):
        return False
    if u.startswith("@") or sensitive_values_fn([u]):
        return False
    try:
        parsed = urlsplit(u)
        if not parsed.netloc or parsed.username or parsed.password:
            return False
    except ValueError:
        return False
    return True


def _is_read_only_curl(args: list[str]) -> bool:
    """Allow strictly read-only HTTP/HTTPS GET/HEAD `curl` probes (deny uploads, writes, auth headers, non-HTTP URLs)."""
    if not args:
        return False
    if args in (["--version"], ["-V"], ["--help"], ["-h"]):
        return True
    try:
        from integrations.external_write_policy import sensitive_values
    except ImportError:
        return False

    url_count = 0
    idx = 0
    n = len(args)
    while idx < n:
        tok = args[idx]
        low = tok.lower()
        if tok in _CURL_RO_BOOL_FLAGS:
            idx += 1
            continue
        if tok.startswith("-") and not tok.startswith("--") and len(tok) > 2 and all(ch in _CURL_RO_SHORT_CHARS for ch in tok[1:]):
            idx += 1
            continue
        if "=" in tok and tok.startswith("--"):
            k, val = tok.split("=", 1)
            k_low = k.lower()
            if k_low == "--request":
                if val.strip().upper() not in {"GET", "HEAD"}:
                    return False
                idx += 1
                continue
            if k_low in {"--max-time", "--connect-timeout"}:
                if not re.fullmatch(r"\d+(?:\.\d+)?", val.strip()):
                    return False
                idx += 1
                continue
            if k_low in {"--write-out", "--user-agent"}:
                if not val.strip() or val.strip().startswith("@") or sensitive_values([val]):
                    return False
                idx += 1
                continue
            if k_low == "--header":
                if not val.strip() or val.strip().startswith("@") or _CURL_RO_SENSITIVE_HEADER_RE.match(val.strip()) or sensitive_values([val]):
                    return False
                idx += 1
                continue
            if k_low == "--url":
                if not _is_valid_ro_curl_url(val, sensitive_values):
                    return False
                url_count += 1
                idx += 1
                continue
            return False
        if low in {"-x", "--request"}:
            if idx + 1 >= n or args[idx + 1].strip().upper() not in {"GET", "HEAD"}:
                return False
            idx += 2
            continue
        if low in {"-m", "--max-time", "--connect-timeout"}:
            if idx + 1 >= n or not re.fullmatch(r"\d+(?:\.\d+)?", args[idx + 1].strip()):
                return False
            idx += 2
            continue
        if low in {"-w", "--write-out", "-a", "--user-agent"} and tok in {"-w", "--write-out", "-A", "--user-agent"}:
            if idx + 1 >= n or not args[idx + 1].strip() or args[idx + 1].strip().startswith("@") or sensitive_values([args[idx + 1]]):
                return False
            idx += 2
            continue
        if tok in {"-H", "--header"}:
            if idx + 1 >= n:
                return False
            hval = args[idx + 1].strip()
            if not hval or hval.startswith("@") or _CURL_RO_SENSITIVE_HEADER_RE.match(hval) or sensitive_values([hval]):
                return False
            idx += 2
            continue
        if low == "--url":
            if idx + 1 >= n or not _is_valid_ro_curl_url(args[idx + 1], sensitive_values):
                return False
            url_count += 1
            idx += 2
            continue
        if tok.startswith("-"):
            return False
        if not _is_valid_ro_curl_url(tok, sensitive_values):
            return False
        url_count += 1
        idx += 1
    return url_count >= 1


LOGCAT_VALUE_FLAGS = frozenset({
    "-b", "--buffer", "-t", "-T", "-v", "--format", "-e", "--regex", "-m", "--max-count", "--pid", "--uid", "-D",
})
LOGCAT_FORBIDDEN_FLAGS = frozenset({
    "-f", "--file", "--filename", "-r", "--rotate-kbytes", "-n", "--rotate-count", "-P", "--prune", "-G",
})
LOGCAT_FORBIDDEN_PREFIXES = (
    "--file=", "--filename=", "--rotate-kbytes=", "--rotate-count=", "--prune=", "--buffer-size=",
)


def _strip_adb_global_flags(args: list[str]) -> list[str]:
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg in {"-d", "-e", "-a"}:
            idx += 1
        elif arg in {"-s", "-t", "-H", "-P", "-L"}:
            if idx + 1 >= len(args):
                return []
            idx += 2
        elif any(arg.startswith(prefix) and len(arg) > len(prefix) for prefix in ("-s", "-t", "-H", "-P", "-L")):
            idx += 1
        else:
            break
    return args[idx:]


def is_read_only_adb(args: list[str]) -> bool:
    """True when an `adb` invocation only performs bounded logcat or PID inspection."""
    rest = _strip_adb_global_flags(args)
    if not rest:
        return False
    sub = rest[0].lower()
    if sub in {"version", "help", "--help", "-h"} and len(rest) == 1:
        return True
    if sub == "shell":
        if len(rest) == 3 and rest[1].lower() == "pidof" and bool(re.fullmatch(r"[A-Za-z0-9._]+", rest[2])):
            return True
        if len(rest) >= 2 and rest[1].lower() == "logcat":
            logcat_args = rest[2:]
        else:
            return False
    elif sub == "logcat":
        logcat_args = rest[1:]
    else:
        return False

    has_bounded_exit = False
    i = 0
    while i < len(logcat_args):
        arg = logcat_args[i]
        if arg == "--":
            break
        if arg in LOGCAT_FORBIDDEN_FLAGS or arg in {"-c", "--clear"} or arg.startswith(LOGCAT_FORBIDDEN_PREFIXES):
            return False
        if arg in {"-d", "--dump", "-g", "--buffer-size", "-S", "--statistics", "-h", "--help"}:
            has_bounded_exit = True
            i += 1
            continue
        if arg in {"-t", "-m", "--max-count"}:
            if i + 1 >= len(logcat_args):
                return False
            has_bounded_exit = True
            i += 2
            continue
        if arg.startswith("--max-count="):
            has_bounded_exit = True
            i += 1
            continue
        if arg in LOGCAT_VALUE_FLAGS:
            if i + 1 >= len(logcat_args):
                return False
            i += 2
            continue
        if arg.startswith("--"):
            if any(arg.startswith(p) for p in ("--buffer=", "--format=", "--regex=", "--pid=", "--uid=")):
                i += 1
                continue
            if arg in {"--dividers", "--print"}:
                i += 1
                continue
            return False
        if arg.startswith("-") and len(arg) > 1:
            short_flags = arg[1:]
            if any(ch in short_flags for ch in "cfrnPG"):
                return False
            if any(ch in short_flags for ch in "dgSh"):
                has_bounded_exit = True
            if "t" in short_flags or "m" in short_flags:
                has_bounded_exit = True
                if short_flags.endswith(("t", "m")) and i + 1 < len(logcat_args) and not logcat_args[i + 1].startswith("-"):
                    i += 2
                    continue
            elif short_flags.endswith(("b", "T", "v", "e")) and i + 1 < len(logcat_args):
                i += 2
                continue
            i += 1
            continue
        i += 1
    return has_bounded_exit


def _valid_context_targets(args: list[str]) -> bool:
    selectors = [arg.split("=", 1)[0] for arg in args if arg.split("=", 1)[0] in {"--file", "--symbol"}]
    return 1 <= len(selectors) <= 8 and not any(arg.startswith("--out") for arg in args)


def _is_read_only_tar(args: list[str]) -> bool:
    """Allow strictly local read-only archive listing (`tar -tf <archive>`); block extract/create/exec."""
    if not args:
        return False
    if args[0] in {"tf", "-tf", "tvf", "-tvf", "tzf", "-tzf", "tjf", "-tjf"}:
        return len(args) == 2 and bool(args[1]) and not args[1].startswith("-")
    saw_list = False
    archive: str | None = None
    i = 0
    allowed_short = frozenset({"t", "v", "z", "j"})
    while i < len(args):
        arg = args[i]
        if arg in {"-t", "--list"}:
            saw_list = True
            i += 1
        elif arg in {"-v", "--verbose", "-z", "--gzip", "-j", "--bzip2"}:
            i += 1
        elif arg in {"-f", "--file"}:
            if archive is not None or i + 1 >= len(args):
                return False
            cand = args[i + 1]
            if not cand or cand.startswith("-"):
                return False
            archive = cand
            i += 2
        elif arg.startswith("--file="):
            if archive is not None:
                return False
            cand = arg.split("=", 1)[1]
            if not cand or cand.startswith("-"):
                return False
            archive = cand
            i += 1
        elif arg.startswith("-") and not arg.startswith("--") and len(arg) > 1:
            flags = arg[1:]
            if flags.endswith("f") and len(flags) >= 2 and all(ch in allowed_short for ch in flags[:-1]):
                if "t" in flags[:-1]:
                    saw_list = True
                if archive is not None or i + 1 >= len(args):
                    return False
                cand = args[i + 1]
                if not cand or cand.startswith("-"):
                    return False
                archive = cand
                i += 2
            elif all(ch in allowed_short for ch in flags):
                if "t" in flags:
                    saw_list = True
                i += 1
            else:
                return False
        else:
            return False
    return saw_list and archive is not None


def _is_read_only_debug_keytool(args: list[str]) -> bool:
    """Allow strictly read-only `keytool -list` against Android's `debug.keystore` with default `android` debug pass only."""
    if not args:
        return False
    bool_flags = {"-list", "-v", "-rfc"}
    val_flags = {"-keystore", "-alias", "-storepass", "-keypass", "-storetype"}
    saw_list = False
    keystore_base = ""
    i = 0
    while i < len(args):
        tok = args[i]
        low = tok.lower()
        if low in bool_flags:
            if low == "-list":
                saw_list = True
            i += 1
            continue
        if low in val_flags and i + 1 < len(args):
            val = args[i + 1].strip().strip("\"'")
            if not val:
                return False
            if low == "-keystore":
                keystore_base = val.replace("\\", "/").rsplit("/", 1)[-1].lower()
            elif low in {"-storepass", "-keypass"} and val != "android":
                return False
            i += 2
            continue
        return False
    return saw_list and keystore_base == "debug.keystore"


def _is_read_only(command: str, repo: Path | str = ".") -> bool:
    name, args = _entry(command, repo)
    if name == "review_models" and (not args or args[0] == "show"):
        return True
    if name in {"harness_cli", "android-harness"} and args[:2] == ["review", "models"] and (len(args) == 2 or args[2] == "show"):
        return True
    if name == "execution_mode" and (not args or args[0] == "show"):
        return True
    if name in {"harness_cli", "android-harness"} and args[:1] == ["execution-mode"] and (len(args) == 1 or args[1] == "show"):
        return True
    if name == "verification_contract" and args[:1] == ["coverage"]:
        return True
    if name == "journey_runner" and args[:1] in (["list"], ["validate"]):
        return True
    if name == "workflow" and (args[:1] == ["plan-check"] or (args[:1] == ["bridge"] and "--status" in args)):
        return True
    if name in {"harness_cli", "android-harness"} and (
            args[:2] in (["task", "coverage"], ["task", "metrics"], ["task", "plan-check"], ["journey", "list"], ["journey", "validate"])
            or (args[:2] == ["task", "bridge"] and "--status" in args)):
        return True
    if name == "git":
        while args:
            if args[0] in {"--no-pager", "-P", "-p", "--paginate"}:
                args = args[1:]
            elif args[0] == "-C" and len(args) >= 3:
                args = args[2:]
            elif args[0] == "-c" and len(args) >= 3 and args[1].lower().startswith(("core.quotepath=", "color.ui=", "pager.")):
                args = args[2:]
            else:
                break
        if is_read_only_git_inspection_sub(args):
            return True
        if is_read_only_git_remote(args):
            return True
        if not args or args[0] not in {"status", "diff", "log", "show", "ls-files", "rev-parse", "symbolic-ref", "check-ignore", "describe", "shortlog", "grep", "blame", "merge-base", "rev-list", "for-each-ref", "merge-tree"}:
            return False
        if any(arg.startswith(("--output", "--ext-diff", "--textconv")) for arg in args[1:]):
            return False
        # git grep -O/--open-files-in-pager runs an arbitrary program; --no-index and -f/--file escape the repo index.
        if args[0] == "grep" and any(
            arg.startswith(("--open", "--no-index", "--file"))
            or (arg[:2] != "--" and arg.startswith("-") and any(ch in arg[1:] for ch in ("O", "f")))
            for arg in args[1:]
        ):
            return False
        if args[0] == "symbolic-ref":
            return len(args) == 2 and not args[1].startswith("-")
        return True
    if name == "adb":
        return is_read_only_adb(args)
    if name in {"gradlew", "gradlew.bat", "gradle"}:
        return bool(args) and args[0].lower() in {"dependencies", "tasks", "projects", "properties", "help", "--help", "-h"}
    if name == "powershell-read":
        return True
    if name == "version-probe":
        return True
    if name == "curl":
        return _is_read_only_curl(args)
    if name in {"where", "which"}:
        return bool(args) and all(a in {"-a", "-s", "/q", "/Q"} or bool(re.fullmatch(r"[A-Za-z0-9._-]+", a)) for a in args)
    if name in {"test", "["}:
        # File tests (`test -f x`, `[ -d x ]`) only read; operators around them are checked as segments.
        return name == "test" or args[-1:] == ["]"]
    if name in {"rg", "grep", "head", "tail", "ls", "pwd", "wc", "cat"}:
        return not any(arg.startswith(("--pre", "--hostname-bin")) for arg in args)
    if name == "compileall":
        return True
    if name == "xcrun":
        if args in (["--version"], ["-h"], ["--help"]):
            return True
        if args[:2] in (["simctl", "list"], ["simctl", "getenv"], ["simctl", "help"]) and not any(a.startswith("-o") for a in args):
            return True
        if args[:1] == ["--sdk"] and "--show-sdk-path" in args and len(args) <= 3:
            return True
        return False
    if name == "xcodebuild":
        if not args:
            return False
        ro_flags = {"-version", "-list", "-showsdks", "-showdestinations", "-help", "--help", "-json"}
        val_flags = {"-project", "-workspace", "-scheme"}
        idx = 0
        has_ro_action = False
        while idx < len(args):
            a = args[idx]
            if a in ro_flags:
                if a != "-json":
                    has_ro_action = True
                idx += 1
            elif a in val_flags and idx + 1 < len(args) and not args[idx + 1].startswith("-"):
                idx += 2
            else:
                return False
        return has_ro_action
    if name == "swift":
        return args in (["--version"], ["-version"], ["--help"], ["-h"])
    if name == "jar":
        if not args:
            return False
        first_j = args[0]
        if first_j in {"tf", "-tf", "tvf", "-tvf"} and len(args) == 2 and not args[1].startswith("-"):
            return True
        if first_j in {"--list", "-t"} and len(args) in (2, 3):
            return not any(a.startswith(("-x", "-c", "-u", "--extract", "--create", "--update")) for a in args)
        return False
    if name == "tar":
        return _is_read_only_tar(args)
    if name == "keytool":
        return _is_read_only_debug_keytool(args)
    if name == "javap":
        return bool(args) and not any(a.startswith("-J") for a in args)
    if name == "run_device" and args[:1] in (["status"], ["ios-status"]) and len(args) == 1:
        return True
    if name == "android_inspect" or (name in {"harness_cli", "android-harness"} and args[:1] == ["android-inspect"]):
        inspection_args = args if name == "android_inspect" else args[1:]
        from android_inspect import ACTIONS
        return bool(inspection_args) and inspection_args[0] in {"capabilities", *ACTIONS}
    if name in INSPECTION_SCRIPTS:
        if name == "task_context":
            return (bool(args) and args[-1] in {"--help", "-h"}) or _valid_context_targets(args)
        if name == "incident_reporter" and "--submit" in args:
            return False
        return not any(arg.startswith("--out") for arg in args)
    if name == "setup_wizard" and args[:1] == ["questions"]:
        return True
    if name == "symbol_edit" and args[:1] in (["outline"], ["read"]):
        return True
    if name == "roborazzi_gate" and args[:1] in (["capabilities"], ["inspect-tree"]):
        return True
    if name == "maestro_bridge" and args[:1] in (["capabilities"], ["list"]):
        return True
    if name == "web_relay" and (args[:1] in (["pack"], ["status"]) or (args[:1] == ["apply"] and "--dry-run" in args)):
        return True
    if name in {"harness_cli", "android-harness"}:
        if args[:1] == ["web-pack"] or args[:2] in (["web-relay", "pack"], ["web-relay", "status"]) or ((args[:1] == ["web-apply"] or args[:2] == ["web-relay", "apply"]) and "--dry-run" in args):
            return True
        if args[:2] in (["debug", "status"], ["debug", "logs"]):
            return True
        if args[:2] in (
            ["symbol", "outline"], ["symbol", "read"],
            ["roborazzi", "capabilities"], ["roborazzi", "inspect-tree"],
            ["maestro", "capabilities"], ["maestro", "list"],
        ):
            return True
        if args[:1] in (["health"], ["diagnose-session"], ["dep-inspect"]):
            return True
        if args in (["device", "status"], ["device", "ios-status"]):
            return True
        if args[:1] in (["version"], ["doctor"], ["explain"], ["update-info"], ["chat-steps"], ["commands"], ["policy"], ["delegate-plan"]):
            return True
        if args[:1] == ["report-issue"] and "--submit" not in args:
            return True
        if args[:2] in (["pm", "discover"], ["pm", "status"], ["pm", "find-item"]):
            return True
        if args[:1] == ["task-context"]:
            return (bool(args) and args[-1] in {"--help", "-h"}) or _valid_context_targets(args)
        if args[:2] in (["context", "preview"], ["context", "status"], ["context", "drift-report"]):
            return True
        # `graph` forwards to project_graph.py and gets the same read-only rule.
        if args[:1] == ["graph"]:
            return not any(arg.startswith("--out") for arg in args)
    # Only known harness parsers implement help without running arbitrary code.
    return name in INSPECTION_SCRIPTS | VERIFICATION_SCRIPTS | {"symbol_edit", "workflow", "setup_wizard", "web_relay", "execution_mode", "harness_cli", "android-harness"} and bool(args) and args[-1] in {"--help", "-h"}


def _is_harness_cache_path(raw: str) -> bool:
    cache = (Path.home() / ".android-harness").resolve()
    clean = os.path.expandvars(str(raw).strip().strip('"\''))
    candidate = Path(clean).expanduser()
    if not candidate.is_absolute():
        candidate = candidate.resolve()
    else:
        candidate = candidate.resolve()
    try:
        rel = candidate.relative_to(cache)
    except ValueError:
        return False
    if not rel.parts:
        return False
    first = rel.parts[0]
    return (
        first == "kit"
        or first.startswith("kit-stage-")
        or first.startswith("staging_")
    )


def _is_lifecycle_command(command: str, repo: Path | str = ".") -> bool:
    name, args = _entry(command, repo)
    return (
        name in {"harness_cli", "android-harness"} and args[:1] in (["init"], ["update"], ["uninstall"], ["repair"], ["report-issue"])
        or name == "incident_reporter"
        or name in {"harness_cli", "android-harness"} and args[:2] in (["context", "note"], ["context", "instruct"])
        or name in {"harness_cli", "android-harness"} and (args[:1] == ["web-apply"] or args[:2] == ["web-relay", "apply"])
        or (name == "web_relay" and args[:1] == ["apply"])
        or name == "repair"
        or name == "setup_wizard" and args[:1] == ["write"]
        or name == "git" and args[:1] == ["clone"] and len(args) >= 3
        and _is_harness_cache_path(args[-1])
        or name in {"harness_cli", "android-harness"} and args[:1] == ["kit-promote"]
        and _staging_argument_in_cache(args)
    )


def _staging_argument_in_cache(args: list[str]) -> bool:
    """`kit-promote` only moves folders inside the harness cache (~/.android-harness)."""
    for index, arg in enumerate(args):
        if arg == "--staging" and index + 1 < len(args):
            return _is_harness_cache_path(args[index + 1])
        if arg.startswith("--staging="):
            return _is_harness_cache_path(arg.split("=", 1)[1])
    return False


def _strip_workflow_top_flags(seq: list[str]) -> list[str]:
    idx = 0
    while idx < len(seq):
        low = seq[idx].lower()
        if low in {"--json", "--no-advance"}:
            idx += 1
        elif low in {"--repo", "--task-id", "--task", "--kit"} and idx + 1 < len(seq):
            idx += 2
        elif any(low.startswith(f + "=") for f in ("--repo", "--task-id", "--task", "--kit")):
            idx += 1
        else:
            break
    return seq[idx:]


def _workflow_action(command: str, repo: Path | str = ".") -> str:
    name, args = _entry(command, repo)
    clean_args = _strip_workflow_top_flags(args)
    if name == "workflow":
        return clean_args[0] if clean_args else ""
    if name in {"android-harness", "harness_cli"} and clean_args[:1] == ["task"]:
        sub_args = _strip_workflow_top_flags(clean_args[1:])
        return sub_args[0] if sub_args else ""
    return ""


def _state_root(repo: Path | str) -> Path:
    from _vnext_common import state_root as _common_state_root
    return _common_state_root(Path(repo))


def active_plan(repo: Path | str, *, allow_missing: bool = False) -> dict:
    """Resolve a live task; optional diagnostics tolerate absence, never a broken pointer."""
    repo_path = Path(repo)
    state = _state_root(repo_path)
    active_file = state / "active-task.json"
    if active_file.is_file():
        try:
            active = read_json(active_file)
            plan_path = Path(str(active.get("plan_path") or ""))
            if not plan_path.is_absolute():
                plan_path = repo_path / plan_path
            plan_resolved = plan_path.resolve()
            state_resolved = state.resolve()
            if state_resolved != plan_resolved and state_resolved not in plan_resolved.parents:
                raise ValidationError("active plan path escapes harness state")
            if plan_resolved.is_file():
                return read_json(plan_resolved)
        except ValidationError:
            raise
        except (OSError, ValueError, ValidationError):
            pass

    tasks_dir = state / "tasks"
    if tasks_dir.is_dir():
        candidates = []
        for task_sub in tasks_dir.iterdir():
            if task_sub.is_dir():
                p_file = task_sub / "plan.json"
                if p_file.is_file():
                    try:
                        p_data = read_json(p_file)
                        st = str(p_data.get("status") or "")
                        if st in ("AWAITING_DEVELOPER_APPROVAL", "APPROVED", "IMPLEMENTING", "VERIFYING", "BLOCKED", "READY_FOR_DELIVERY"):
                            candidates.append((p_data, p_file, task_sub.name))
                    except Exception:
                        continue
        if len(candidates) == 1:
            chosen_plan = candidates[0][0]
            chosen_file = candidates[0][1]
            chosen_tid = candidates[0][2]
            try:
                from _vnext_common import atomic_write_json, utc_now
                atomic_write_json(active_file, {"task_id": chosen_tid, "plan_path": str(chosen_file), "updated_at": utc_now()})
            except (OSError, ValueError, ImportError, ValidationError):
                pass
            return chosen_plan
        elif len(candidates) > 1:
            details = []
            for p_data, _, tid in candidates:
                st = str(p_data.get("status") or "UNKNOWN")
                sha = str(p_data.get("plan_sha256") or "")[:12]
                ca = str(p_data.get("created_at") or "")
                details.append(f"{tid} ({st}, sha:{sha}, created:{ca})")
            raise ValidationError(
                f"AMBIGUOUS_ACTIVE_TASK: Multiple live tasks found in worktree without an active pointer: {'; '.join(details)}. "
                "Specify the active task via 'workflow.py recover-active --task-id <id>' or cancel obsolete tasks."
            )

    if allow_missing and not active_file.exists() and not active_file.is_symlink():
        return {}
    raise ValidationError(f"cannot read JSON artifact {active_file}: No active task found")


def _untracked_standalone_docs_allowed(root: Path, targets: list[str] | None) -> bool:
    """Allow editing existing untracked documentation notes inside the repo without task ceremony."""
    if not targets:
        return False
    try:
        from change_classifier import is_documentation_path
        from delivery_manifest import live_task_plans
        from change_decision import additional_files
        claimed: set[str] = set()
        for _, other_plan, _ in live_task_plans(root):
            for f in (other_plan.get("expected_files") or []):
                claimed.add(os.path.normcase(str(f).replace("\\", "/").strip("/")))
            for f in additional_files(other_plan):
                claimed.add(os.path.normcase(str(f).replace("\\", "/").strip("/")))
        checked = 0
        for target in targets:
            target_str = str(target or "").strip()
            if not target_str:
                return False
            raw_cand = Path(target_str)
            if not raw_cand.is_absolute():
                raw_cand = root / raw_cand
            if raw_cand.is_symlink():
                return False
            target_path = raw_cand.resolve()
            if not target_path.is_relative_to(root) or not target_path.is_file() or target_path.is_symlink():
                return False
            rel_posix = target_path.relative_to(root).as_posix()
            if not is_documentation_path(rel_posix):
                return False
            if os.path.normcase(rel_posix) in claimed:
                return False
            if _is_tracked(root, rel_posix):
                return False
            checked += 1
        return checked > 0
    except Exception:
        return False


def file_mutation_allowed(repo: Path, targets: list[str] | None = None) -> tuple[bool, str, str]:
    root = repo.resolve()
    if _untracked_standalone_docs_allowed(root, targets):
        return True, "Untracked standalone documentation file edit is allowed.", "FILE_MUTATION_ALLOWED"
    try:
        plan = active_plan(root)
        require_mutation(plan)
        from delivery_manifest import assert_disjoint_task_scope, live_task_plans, task_owned_files, TaskConflictError
        assert_disjoint_task_scope(root, str(plan.get("task_id") or ""), plan)
        if len(live_task_plans(root)) > 1:
            if not targets:
                raise ValidationError("ACTIVE_TASK_CONFLICT: shared-worktree writes require explicit target files")
            owned = {os.path.normcase(p) for p in task_owned_files(root, plan["task_id"], plan)}
            for target in targets:
                path = Path(target)
                path = path.resolve() if path.is_absolute() else (root / path).resolve()
                if not path.is_relative_to(root) or os.path.normcase(path.relative_to(root).as_posix()) not in owned:
                    other_tasks = [{"task_id": tid, "status": other["status"], "outcome": other.get("requested_outcome", "")}
                                   for tid, other, _ in live_task_plans(root) if tid != plan["task_id"]
                                   and path.is_relative_to(root)
                                   and os.path.normcase(path.relative_to(root).as_posix()) in
                                   {os.path.normcase(p) for p in task_owned_files(root, tid, other)}]
                    raise TaskConflictError("ACTIVE_TASK_CONFLICT", f"Write target is outside the focused task's files: {target}",
                                            plan["task_id"], other_tasks, [str(target)], repo=root)
        from host_continuation import assert_execution_session
        assert_execution_session(root, plan.get("task_id"))
    except ValidationError as exc:
        return False, str(exc), "FILE_MUTATION_GUARD"

    if not targets:
        return True, f"mutation authorized by approved plan {plan.get('plan_id')}", "FILE_MUTATION_ALLOWED"

    red_denial = _red_evidence_denial(root, plan, targets)
    if red_denial:
        return False, red_denial, "RED_EVIDENCE_REQUIRED"

    external_writes = set(plan.get("external_writes") or [])
    expected_files = set(plan.get("expected_files") or [])
    expected_surfaces = set(plan.get("expected_surfaces") or [])
    expected_modules = set(plan.get("expected_modules") or [])

    if not expected_files and not expected_surfaces:
        return True, f"mutation authorized by approved plan {plan.get('plan_id')}", "FILE_MUTATION_ALLOWED"

    from plan_authority import check_material_drift, changed_modules
    from change_classifier import classify

    for target in targets:
        target_str = str(target or "").strip()
        if not target_str:
            continue
        try:
            target_path = Path(target_str)
            if not target_path.is_absolute():
                target_path = (root / target_path).resolve()
            else:
                target_path = target_path.resolve()
            if not target_path.is_relative_to(root):
                return False, f"target {target_str} is outside repository root", "PROTECTED_PATH"
            rel_posix = target_path.relative_to(root).as_posix()
        except Exception as exc:
            return False, f"invalid target path {target_str}: {exc}", "PROTECTED_PATH"

        if rel_posix in external_writes:
            continue

        try:
            modules = changed_modules(root, {"task_changes": [{"path": rel_posix}]})
            if modules == [":"] and (rel_posix.startswith("app/") or rel_posix == "app") and ":app" in expected_modules:
                modules = [":app"]
        except Exception:
            modules = [":app"]

        plan_surfs = set(plan.get("expected_surfaces") or [])
        skip_surface_drift = bool(plan_surfs - {"LOCALIZATION", "DOCS", "TEST_ONLY"}) and not rel_posix.endswith("AndroidManifest.xml")
        # Zero-I/O fast path on Windows: when surface drift is already covered by planned code surfaces
        # and the target file + module are explicitly approved in `plan.json`, skip opening `target_path`
        # or spawning `git ls-files` right before the IDE truncates the file (avoids WinError 1224 mmap races).
        if skip_surface_drift and rel_posix in expected_files and (not expected_modules or set(modules) <= expected_modules):
            continue

        try:
            candidate_res = classify(
                root,
                task_changes=[{"path": rel_posix}],
                candidate_paths=[rel_posix],
                progress=False,
                include_type_index=not skip_surface_drift,
            )
            surfaces = candidate_res.get("surfaces") or []
        except Exception:
            surfaces = ["UNKNOWN"]
        if _is_tracked(root, rel_posix):
            # Before an edit the classifier sees the whole file, so an existing file that already
            # mentions sign-in or purchases would make any edit sensitive. Sensitive surfaces of a
            # tracked file are judged on its actual diff at prepare-verification and by the verifier.
            surfaces = [s for s in surfaces if s not in PRE_EXISTING_CONTENT_SURFACES]

        drift = check_material_drift(
            plan,
            surfaces,
            modules,
            actual_files=[rel_posix],
            repo=root,
            for_mutation=True,
        )
        drift = [item for item in drift if not item.startswith("file:")]
        plan_surfs = set(plan.get("expected_surfaces") or [])
        if plan_surfs - {"LOCALIZATION", "DOCS", "TEST_ONLY"} and not rel_posix.endswith("AndroidManifest.xml"):
            drift = [item for item in drift if not item.startswith("surface:")]
        if drift:
            hint = _all_missing_surfaces_hint(root, plan, rel_posix, drift, classify, check_material_drift)
            return (
                False,
                f"Write target '{rel_posix}' causes material scope drift: {', '.join(drift)}. Plan reconciliation and revised approval required.{hint}",
                "SCOPE_EXPANSION_REQUIRES_REVISED_APPROVAL",
            )

    return True, f"mutation authorized by approved plan {plan.get('plan_id')}", "FILE_MUTATION_ALLOWED"


TEST_PATH_MARKERS = ("/test/", "/androidtest/", "/testfixtures/", "/sharedtest/", "/commontest/", "/iostest/", "/androidunittest/", "/androidhosttest/")


def _is_production_code(rel_posix: str) -> bool:
    from _modules import is_kmp_or_android_test_path

    lower = f"/{rel_posix.lower()}"
    if not lower.endswith((".kt", ".java", ".swift")):
        return False
    return not is_kmp_or_android_test_path(rel_posix)


def _red_evidence_denial(root: Path, plan: dict, targets: list[str]) -> str:
    """A BUG task that needs executable RED may not change production code before RED exists.

    Tests, fixtures and resources stay writable so the failing test can be written first. The rule is
    the final verifier's own (bug_requires_executable_red), so the router, the write guard and the
    verifier agree.
    """
    root = root.resolve()
    if str(plan.get("task_kind") or plan.get("kind") or "").upper() != "BUG":
        return ""
    task_id = str(plan.get("task_id") or "")
    if not task_id:
        return ""
    task_directory = _state_root(root) / "tasks" / task_id
    if (task_directory / "red-evidence.json").is_file():
        return ""
    from final_verifier import alternate_reproduction_recorded, bug_requires_executable_red
    if not bug_requires_executable_red(
        plan, plan.get("expected_surfaces") or [], alternate_reproduction=alternate_reproduction_recorded(task_directory),
    ):
        return ""
    has_existing_prod = False
    has_existing_test = False
    has_web_receipt = (task_directory / "web-relay-receipt.json").is_file()
    try:
        from _modules import is_kmp_or_android_test_path as _is_test_p
        from delivery_manifest import build_task_manifest, load_task_baseline
        t_base = load_task_baseline(root, task_id)
        t_man = build_task_manifest(root, t_base, expected_files=plan.get("expected_files"))
        raw_changes = t_man.get("task_changes") if "task_changes" in t_man else t_man.get("changes")
        for item in raw_changes or []:
            c_path = str((item or {}).get("path") if isinstance(item, dict) else item or "").replace("\\", "/").strip("/")
            if not c_path:
                continue
            if _is_production_code(c_path):
                has_existing_prod = True
            elif _is_test_p(c_path):
                has_existing_test = True
    except (ImportError, OSError, ValueError, KeyError, TypeError, ValidationError):
        has_existing_prod = has_existing_prod
    if has_existing_prod and (has_existing_test or has_web_receipt):
        return ""
    for target in targets:
        path = Path(str(target or "").strip())
        try:
            rel = (path if path.is_absolute() else root / path).resolve().relative_to(root).as_posix()
        except (ValueError, OSError):
            continue
        if _is_production_code(rel):
            if has_existing_prod:
                return (
                    f"RED_EVIDENCE_REQUIRED: production source changes already exist on this BUG task ('{rel}') "
                    "without `red-evidence.json`, so `--capture-red` can no longer run. Add or update a co-authored "
                    "regression unit test file first (test files stay writable) to unlock production edits and satisfy final verification."
                )
            return (
                f"RED_EVIDENCE_REQUIRED: this BUG task must capture a failing test before changing production code "
                f"('{rel}'). Write the failing test first (test files stay writable), then run "
                "`python .agents/harness.py test --capture-red`."
            )
    return ""


def _all_missing_surfaces_hint(root: Path, plan: dict, target: str, drift: list[str], classify, check_material_drift) -> str:
    """Name every surface the planned files still lack, so one revision covers them all.

    Without this, each planned file's first edit revealed one more surface and one small change
    needed up to three approvals.
    """
    missing = {item.split(":", 1)[1] for item in drift if item.startswith("surface:")}
    groups: dict[bool, list[str]] = {True: [], False: []}
    for rel in (plan.get("expected_files") or []) if missing else []:
        rel = str(rel).replace("\\", "/").strip("/")
        if not rel or rel == target or rel in set(plan.get("external_writes") or []) or not (root / rel).is_file():
            continue
        groups[_is_tracked(root, rel)].append(rel)
    # This is an advisory hint after an authoritative denial. Reclassifying each
    # planned file separately repeated the entire Git/source inventory and could
    # exceed the native hook deadline. Keep tracked sensitivity handling separate.
    for tracked, paths in groups.items():
        if not paths:
            continue
        try:
            surfaces = classify(root, task_changes=[{"path": rel} for rel in paths], candidate_paths=paths, progress=False).get("surfaces") or []
        except Exception:
            continue
        if tracked:
            surfaces = [s for s in surfaces if s not in PRE_EXISTING_CONTENT_SURFACES]
        missing |= {item.split(":", 1)[1] for item in check_material_drift(plan, surfaces) if item.startswith("surface:")}
    files = set(plan.get("expected_files") or []) | {item.split(":", 1)[1] for item in drift if item.startswith("file:")}
    modules = set(plan.get("expected_modules") or []) | {
        ":" + item[len("module:"):].lstrip(":") for item in drift if item.startswith("module:")
    }
    surfaces = set(plan.get("expected_surfaces") or []) | missing
    # A partial revise keeps omitted fields, but the full command shows the developer the whole scope.
    import shlex
    command = f"python .agents/scripts/workflow.py revise --repo . --task-id {shlex.quote(str(plan.get('task_id') or '<task-id>'))}"
    for flag, values in (("--expected-files", files), ("--expected-modules", modules), ("--expected-surfaces", surfaces)):
        if values:
            command += f" {flag} {shlex.quote(','.join(sorted(values)))}"
    missing_text = f" Surfaces missing across the planned files: {', '.join(sorted(missing))}." if missing else ""
    return f"{missing_text} Revise the plan in one command: {command}"


def _split_safe_and_chain(command: str, *, max_segments: int = 8) -> list[str] | None:
    """Split a shell command strictly on unquoted `&&` under both POSIX and PowerShell quote rules.

    Rejects pipes (`|`), redirections (`>`, `<`, `2>&1`), command substitution (`` ` ``, `$()`),
    semicolons (`;`), OR chains (`||`), backgrounding (`&`), newlines, subshell/block parens,
    unterminated quotes, cross-shell quote-escape smuggling, empty segments, or >max_segments.
    """
    cmd = str(command or "").strip()
    if not cmd:
        return None
    op_txt = _operator_text_any_shell(cmd)
    if op_txt is None:
        return None
    op_clean_carets = re.sub(r"(?:^|(?<=\s))\^(?=[\w.])", "", op_txt)
    op_clean_carets = re.sub(
        r"(?<=[0-9A-Za-z])(?:\^(?:\d*|\{(?:commit|tree|tag|blob|object)\}))+(?=\s|\.\.|\.\.\.|$)",
        "",
        op_clean_carets,
    )
    if SHELL_LAUNDERING.search(op_clean_carets):
        return None
    if any(bad in op_txt for bad in (";", "||", "\n", "\r", "(", ")", "{", "}")):
        return None
    if re.search(r"(?<!&)&(?!&)", op_txt):
        return None
    posix_mask = _quote_mask(cmd)
    ps_mask = _powershell_quote_mask(cmd)
    if posix_mask is None or ps_mask is None or len(posix_mask) != len(cmd) or len(ps_mask) != len(cmd):
        return None
    split_points: list[int] = []
    i = 0
    n = len(cmd)
    while i < n - 1:
        p_and = posix_mask[i : i + 2] == "&&"
        w_and = ps_mask[i : i + 2] == "&&"
        if p_and != w_and:
            return None
        if p_and:
            split_points.append(i)
            i += 2
            continue
        i += 1
    if not split_points:
        return [cmd]
    segments: list[str] = []
    start = 0
    for idx in split_points:
        part = cmd[start:idx].strip()
        if not part:
            return None
        segments.append(part)
        start = idx + 2
    tail = cmd[start:].strip()
    if not tail:
        return None
    segments.append(tail)
    if len(segments) > max_segments:
        return None
    return segments


def _split_segments(command: str) -> list[str] | None:
    """Split on &&, ||, ; and newlines outside quotes; None for an unterminated quote."""
    segments, current, quote, i = [], [], "", 0
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == quote:
                quote = ""
            current.append(ch)
        elif ch in "\"'":
            quote = ch
            current.append(ch)
        elif command.startswith(("&&", "||"), i):
            segments.append("".join(current))
            current = []
            i += 1
        elif ch in ";\n":
            segments.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    if quote:
        return None
    segments.append("".join(current))
    return [item.strip() for item in segments if item.strip()]


def _without_single_quoted_text(command: str) -> str | None:
    """The command with single-quoted text removed, as a POSIX shell reads it.

    Inside single quotes nothing is special, so a reviewer reply there cannot pipe, redirect or
    substitute. Inside double quotes only `$` and backticks still expand, so only they are kept;
    `|`, `>`, `<`, `&` and `^` there are text (N10). A backslash outside quotes keeps the next
    character. None for an unterminated quote.
    """
    out, quote, i = [], "", 0
    while i < len(command):
        ch = command[i]
        if quote == "'":
            if ch == "'":
                quote = ""
            i += 1
            continue
        if quote == '"' and ch not in '"$`\\':
            i += 1
            continue
        if quote == '"' and ch == "\\":
            i += 2  # an escaped character inside double quotes is literal
            continue
        if ch == "\\":
            out.append(command[i:i + 2])
            i += 2
            continue
        if quote == '"':
            if ch == '"':
                quote = ""
        elif ch in "\"'":
            quote = ch
            if ch == "'":
                out.append(" ")
                i += 1
                continue
        out.append(ch)
        i += 1
    return None if quote else "".join(out)


def _without_powershell_quoted_text(command: str) -> str | None:
    """The command with quoted text removed, as PowerShell reads it (a backslash is never special).

    Inside single quotes everything is text; inside double quotes `$` and backticks still expand,
    so they are kept. None for an unterminated quote.
    """
    out, quote = [], ""
    for ch in command:
        if quote == "'":
            if ch == "'":
                quote = ""
            continue
        if quote == '"':
            if ch == '"':
                quote = ""
                out.append(ch)
            elif ch in "$`":
                out.append(ch)
            continue
        if ch == "'":
            quote = "'"
            out.append(" ")
            continue
        if ch == '"':
            quote = '"'
        out.append(ch)
    return None if quote else "".join(out)


def _operator_text_any_shell(command: str) -> str | None:
    """Unquoted text under both PowerShell and POSIX readings, for hosts without a shell marker.

    Antigravity may run PowerShell, cmd or a POSIX shell. Quoted `|`, `<`, `>`, `&` and `^` are text
    in all of them (O7), but the shells disagree about backslashes before quotes, so the command
    passes only when neither reading exposes an operator. None when either reading is unterminated.
    """
    posix = _without_single_quoted_text(command)
    powershell = _without_powershell_quoted_text(command)
    if posix is None or powershell is None:
        return None
    return posix + " " + powershell


def _quote_mask(command: str) -> str | None:
    """Same-length copy of the command with quoted text blanked, so operators are found only outside quotes."""
    out, quote, i = [], "", 0
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == "\\" and quote == '"' and i + 1 < len(command):
                out.append("__")
                i += 2
                continue
            out.append(ch if ch == quote else "_")
            if ch == quote:
                quote = ""
        elif ch == "\\" and i + 1 < len(command):
            out.append("__")
            i += 2
            continue
        else:
            if ch in "\"'":
                quote = ch
            out.append(ch)
        i += 1
    return None if quote else "".join(out)


def _powershell_quote_mask(command: str) -> str | None:
    """Same-length copy of the command with quoted text blanked under PowerShell quote rules."""
    out, quote = [], ""
    for ch in command:
        if quote:
            out.append(ch if ch == quote else "_")
            if ch == quote:
                quote = ""
        else:
            if ch in "\"'":
                quote = ch
            out.append(ch)
    return None if quote else "".join(out)


LOGCAT_PIPE_FILTERS = {"select-string", "sls", "select-object", "select", "findstr", "grep", "rg", "head", "tail"}


def _is_read_only_logcat_filter(stage: str) -> bool:
    visible = _operator_text_any_shell(stage)
    if visible is None or SHELL_LAUNDERING.search(visible) or re.search(r"[;&\n(){}]", visible):
        return False
    tokens = _tokens(stage)
    if not tokens:
        return False
    exe = tokens[0].replace("\\", "/").rsplit("/", 1)[-1].lower().removesuffix(".exe")
    if exe not in LOGCAT_PIPE_FILTERS:
        return False
    for token in tokens[1:]:
        low = token.lower()
        if low.startswith(("--pre", "--hostname-bin", "--file", "-outvariable", "-ov", "-path", "-literalpath", "-inputobject", "-filterscript", "-process", "-begin", "-end", "/f:", "/g:")) or "{" in stage or "}" in stage:
            return False
        if exe in {"grep", "rg"} and (low == "-f" or (low.startswith("-") and not low.startswith("--") and "f" in low[1:])):
            return False
    return True


def _strip_adb_logcat_pipes(command: str, repo: Path | str = ".") -> str | None:
    """Strip trailing read-only filter pipes (`| Select-String ...`, `| grep ...`) from `adb logcat` commands."""
    posix_mask = _quote_mask(command)
    ps_mask = _powershell_quote_mask(command)
    if posix_mask is None or ps_mask is None:
        return None
    for op_re in (r"(?<!\|)\|(?!\|)", r"(?<!&)&(?!&)", r";", r"[<>]", r"\n"):
        if [m.start() for m in re.finditer(op_re, posix_mask)] != [m.start() for m in re.finditer(op_re, ps_mask)]:
            return None
    segments = _split_segments(command)
    if not segments:
        return None
    saw_pipe = False
    cleaned: list[str] = []
    for seg in segments:
        seg_mask = _quote_mask(seg)
        if seg_mask is None:
            return None
        cuts = [m.start() for m in re.finditer(r"(?<!\|)\|(?!\|)", seg_mask)]
        if not cuts:
            cleaned.append(seg)
            continue
        saw_pipe = True
        first_stage = seg[:cuts[0]].strip()
        first_op = _operator_text_any_shell(first_stage)
        if first_op is None or SHELL_LAUNDERING.search(first_op) or re.search(r"[;&\n(){}]", first_op):
            return None
        entry_name, entry_args = _entry(first_stage, repo)
        is_allowed_pipe_source = (entry_name == "adb" and is_read_only_adb(entry_args)) or entry_name == "powershell-read"
        if not is_allowed_pipe_source:
            return None
        stages = [seg[start + 1:end].strip() for start, end in zip(cuts, cuts[1:] + [len(seg)])]
        if not stages or not all(_is_read_only_logcat_filter(stage) for stage in stages):
            return None
        cleaned.append(first_stage)
    return "; ".join(cleaned) if saw_pipe else None


# Router-issued PM lifecycle commands and the plan states they belong to (None: read-only, any state).
PM_LIFECYCLE_STATES = {
    "start": {"APPROVED", "IMPLEMENTING"},
    "start-sync": {"APPROVED", "IMPLEMENTING"},
    "prepare-report": {"READY_FOR_DELIVERY", "DELIVERED"},
    "delivery": {"DELIVERED"},
    "delivery-sync": {"DELIVERED"},
    "status": None,
}


def _pm_lifecycle_decision(repo: Path | str, command: str) -> tuple[bool, str] | None:
    """Allow only the audited pm_sync / pm_discovery lifecycle commands for a linked task in scope."""
    name, args = _entry(command, repo)
    if name in {"harness_cli", "android-harness"} and args[:1] in (["zoho"], ["pm"]):
        # The public form (`harness.py zoho delivery-sync` or `harness.py pm authorize`) runs pm_sync/pm_discovery.
        sub_type = args[0]
        name, args = ("pm_discovery" if sub_type == "pm" else "pm_sync"), args[1:]
    if name == "pm_discovery":
        action = args[0] if args else ""
        if action in {"--help", "-h", "discover", "status", "find-item"} or args[1:2] in (["--help"], ["-h"]):
            return True, "pm_discovery read-only discovery/status"
        if action == "authorize":
            return True, "records the developer's explicit PM confirmation as a short-lived PM write grant"
        if action == "prepare-report":
            return True, "prepares a structured QA handoff report for the task"
        return False, f"pm '{action}' is not an audited PM command"
    if name != "pm_sync":
        return None
    action = args[0] if args else ""
    if action in {"--help", "-h"} or args[1:2] in (["--help"], ["-h"]):
        return True, "pm_sync help only prints usage"
    if action == "authorize":
        return True, "records the developer's explicit confirmation as a short-lived PM write grant"
    if action not in PM_LIFECYCLE_STATES:
        return False, f"pm_sync '{action}' is not an audited lifecycle command"
    task_id = args[args.index("--task-id") + 1] if "--task-id" in args and args.index("--task-id") + 1 < len(args) else ""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", task_id):
        return False, "pm_sync lifecycle commands must name the linked task with --task-id"
    try:
        plan = read_json(_state_root(Path(repo)) / "tasks" / task_id / "plan.json")
    except Exception:
        return False, f"pm_sync: no plan found for task '{task_id}'"
    from pm_grant import active_grant

    if not plan.get("zoho_link") or ("zoho_sprints" not in (plan.get("external_writes") or []) and not active_grant(Path(repo))):
        return False, f"pm_sync: task '{task_id}' has no approved PM link and no PM write scope or active write grant"
    states = PM_LIFECYCLE_STATES[action]
    status = str(plan.get("status") or "")
    if states is not None and status not in states:
        return False, f"pm_sync {action} is not part of the {status or 'missing'} state"
    return True, f"audited PM lifecycle command for linked task {task_id}"


def command_allowed(repo: Path | str, command: str) -> tuple[bool, str]:
    if isinstance(repo, str) and (isinstance(command, Path) or (" " in repo and not " " in str(command))):
        repo, command = command, repo
    normalized = str(command or "").strip()
    if not normalized:
        return True, "empty command"
    adb_core = _strip_adb_logcat_pipes(normalized, repo)
    if adb_core and adb_core != normalized:
        return command_allowed(repo, adb_core)
    operator_text = _operator_text_any_shell(normalized)
    if operator_text is None:
        return False, "unterminated quote in command"
    if GIT_RANGE_READ.match(normalized) and not re.search(r"[;&|\n]", operator_text):
        # `^` is refused inside words (`g^it pu^sh`) or before shell operators (`^&`); on a single
        # standalone read-only git command, both leading `^REV` exclusions and trailing `REV^` / `REV^2`
        # parent revision suffixes leave only benign revision tokens even if cmd.exe strips `^`.
        operator_text = GIT_REV_EXCLUSION.sub("", operator_text)
        operator_text = GIT_REV_PARENT_SUFFIX.sub("", operator_text)
    if SHELL_LAUNDERING.search(operator_text):
        if '"' in normalized and "`" in operator_text and not SHELL_LAUNDERING.search(operator_text.replace("`", "")):
            return False, (
                "shell redirection, piping, or command substitution is outside the read-only boundary "
                "(backticks inside double quotes trigger shell expansion/escaping; wrap the argument in single quotes '...' or omit Markdown backticks)"
            )
        return False, "shell redirection, piping, or command substitution is outside the read-only boundary"
    if re.search(r"[(){}]", operator_text):
        return False, "shell expressions and script blocks are outside the audited command boundary; quote literal arguments"
    segments = _split_segments(normalized)
    if segments is None:
        return False, "unterminated quote in command"
    if len(segments) > 1:
        for item in segments:
            allowed, reason = command_allowed(repo, item)
            if not allowed:
                return False, f"command segment '{item}' is denied: {reason}"
        return True, "every command segment is authorized"
    if segments:
        normalized = segments[0]
    raw_entry, raw_args = _entry(normalized, repo)
    if raw_entry in {"gradlew", "gradlew.bat", "gradle"} or (raw_entry == "adb" and not is_read_only_adb(raw_args)):
        return False, "Direct Gradle/ADB execution is blocked; use the harness build or device commands."
    entry, model_args = _entry(normalized, repo)
    is_help_request = any(flag in model_args for flag in ("-h", "--help"))
    def _strip_top_opts(seq: list[str]) -> list[str]:
        i = 0
        while i < len(seq):
            a = seq[i].lower()
            if a == "--json":
                i += 1
            elif a in {"--repo", "--task-id", "--task", "--kit"} and i + 1 < len(seq):
                i += 2
            elif any(a.startswith(f + "=") for f in ("--repo", "--task-id", "--task", "--kit")):
                i += 1
            else:
                break
        return seq[i:]

    def _opt_value(seq: list[str], flag: str) -> str:
        for index, arg in enumerate(seq):
            if arg.startswith(flag + "="):
                return arg.split("=", 1)[1].strip().strip("\"'").strip()
            if arg == flag and index + 1 < len(seq):
                return seq[index + 1].strip().strip("\"'").strip()
        return ""

    model_args_clean = _strip_top_opts(model_args)
    if not is_help_request and (entry == "android_ui" or (entry in {"harness_cli", "android-harness"} and model_args_clean[:1] == ["android-ui"])):
        ui_args = model_args_clean[1:] if entry != "android_ui" else model_args_clean
        if ui_args[:1] == ["capabilities"]:
            return True, "Android UI capability probe; adapter validates host and executable"
        try:
            from android_ui import authorize
            if not ui_args or ui_args[0] not in {"list", "render", "hub"}:
                return False, "Unknown Android UI action"
            authorize(Path(repo), ui_args[0])
            return True, "Android UI adapter validates task, snapshot and physical-device binding"
        except ValidationError as exc:
            return False, str(exc)
    if not is_help_request and entry in {"harness_cli", "android-harness"} and model_args_clean[:2] == ["review", "resume"]:
        if _opt_value(model_args, "--source").lower() == "conversation" and _opt_value(model_args, "--proof-reference").strip():
            return True, "explicit developer reviewer resume; command validates native cancellation and execution"
        return False, "reviewer resume requires explicit conversation authority"
    if entry in {"harness_cli", "android-harness"} and model_args_clean[:1] == ["execution-mode"]:
        entry, model_args_clean = "execution_mode", _strip_top_opts(model_args_clean[1:])
    if not is_help_request and entry == "execution_mode" and model_args_clean[:1] == ["set"]:
        if _opt_value(model_args, "--source").lower() == "conversation" and _opt_value(model_args, "--proof-reference").strip():
            return True, "explicit developer execution-mode decision; command validates tamper-evident state"
        return False, "execution-mode changes require `--source conversation` and a non-empty `--proof-reference`"
    if entry in {"harness_cli", "android-harness"} and model_args_clean[:1] == ["workspace"]:
        entry, model_args_clean = "companion_workspaces", _strip_top_opts(model_args_clean[1:])
    if entry == "companion_workspaces":
        if is_help_request or not model_args_clean or model_args_clean[:1] in (["list"], ["status"]):
            return True, "read-only companion workspace listing"
        if model_args_clean[:1] in (["add"], ["remove"]):
            if _opt_value(model_args, "--source").lower() == "conversation" and _opt_value(model_args, "--proof-reference").strip():
                return True, "explicit developer companion-workspace registration; command validates tamper-evident boundary"
            return False, "companion-workspace changes require `--source conversation` and a non-empty `--proof-reference`"
    if entry in {"harness_cli", "android-harness"} and model_args_clean[:2] == ["review", "models"]:
        entry, model_args_clean = "review_models", _strip_top_opts(model_args_clean[2:])
    if not is_help_request and entry == "review_models" and model_args_clean[:1] == ["set"]:
        if _opt_value(model_args, "--source").lower() == "conversation" and _opt_value(model_args, "--proof-reference").strip():
            return True, "explicit developer reviewer-model decision; command validates native policy"
        return False, "review model changes require the developer's explicit conversation decision and proof reference"
    if _workflow_action(normalized, repo) not in {"continue", "bridge"} and not _is_read_only(normalized, repo):
        try:
            plan = active_plan(Path(repo))
            if _workflow_action(normalized, repo):
                _, task_args = _entry(normalized, repo)
                explicit_id = next((arg.split("=", 1)[1] for arg in task_args if arg.startswith("--task-id=")), "")
                if "--task-id" in task_args and task_args.index("--task-id") + 1 < len(task_args):
                    explicit_id = task_args[task_args.index("--task-id") + 1]
                if explicit_id:
                    from workflow import _load_plan
                    plan = _load_plan(Path(repo), explicit_id)
        except ValidationError:
            plan = None
        if plan:
            try:
                from host_continuation import assert_execution_session
                assert_execution_session(Path(repo), plan.get("task_id"))
            except ValidationError as exc:
                return False, str(exc)
    if not is_help_request and raw_entry in {"harness_cli", "android-harness"} and _strip_top_opts(raw_args)[:1] == ["debug"]:
        action = _strip_top_opts(raw_args)[1:2]
        if action in (["arm"], ["add"], ["strip"], ["install"]):
            try:
                plan = active_plan(repo)
                if action != ["arm"]:
                    require_mutation(plan)
                return True, "Task diagnostic command; engine checks source ownership and session"
            except ValidationError as exc:
                return False, str(exc)
    pm_dec = _pm_lifecycle_decision(repo, normalized)
    if pm_dec is not None:
        return pm_dec
    if _workflow_action(normalized, repo) in BOOTSTRAP_ACTIONS:
        return True, "task-authority workflow command"
    if _workflow_action(normalized, repo) == "cancel":
        if is_help_request or (
            _opt_value(model_args, "--source").lower() == "conversation"
            and _opt_value(model_args, "--proof-reference").strip()
        ):
            return True, "explicit developer task cancellation; workflow validates target task and proof"
    if _is_read_only(normalized, repo):
        return True, "read-only inspection command"
    if _is_lifecycle_command(normalized, repo):
        return True, "harness lifecycle engine command"
    try:
        plan = active_plan(repo)
    except ValidationError as exc:
        # Real app: checking a merge with `harness.py compile` was refused with no task open. The bare
        # command compiles the harness-derived task and writes build outputs only; a named Gradle task
        # could be anything, so it still needs a task.
        entry_no_task, args_no_task = _entry(normalized, repo)
        if entry_no_task in {"harness_cli", "android-harness"} and args_no_task in (["compile"], ["compile", "--ios"]):
            return True, "compile check without a task writes build outputs only"
        if (
            (entry_no_task in {"harness_cli", "android-harness"} and args_no_task[:2] == ["maestro", "export-e2e"])
            or (entry_no_task == "maestro_bridge" and args_no_task[:1] == ["export-e2e"])
        ) and not any(a.startswith("--out") for a in args_no_task):
            return True, "post-delivery maestro export-e2e writes bounded .maestro/<task_id>.yaml from recorded E2E session"
        lower = normalized.lower()
        if any(kw in lower for kw in ("task-context", "task_context", "project_graph", "doctor", "preflight")):
            return False, (
                f"Harness read-only inspection command was not recognized or has invalid arguments: '{normalized}'. "
                "Without a task use the public entry points: `python .agents/harness.py preflight` (diagnostic, writes no evidence), "
                "`python .agents/harness.py doctor`, `python .agents/harness.py task-context --file <path> --json`. "
                f"Detail: {exc}"
            )
        return False, (
            f"'{normalized}' is not a recognized read-only command, and no task is active, so it is refused. "
            "Without a task use the read-only harness commands (`python .agents/harness.py doctor`, `version`, "
            "`update-info`, `graph`, `task-context --file <path> --json`) or plain reads (git status/log/diff, ls, cat); "
            "anything that changes the project needs a task: `python .agents/scripts/workflow.py draft`. "
            f"(mutation requires an active approved plan: {exc})"
        )
    status = str(plan.get("status") or "")
    entry, arguments = _entry(normalized, repo)
    clean_arguments = _strip_workflow_top_flags(arguments)
    action = _workflow_action(normalized, repo)
    if action == "cancel":
        # Real app: the developer chose "Cancel task" for a READY task; the cancel was refused in that state,
        # so the agent tried deliver, then resumed the task on its own to be able to cancel it. Who may cancel
        # is decided before this (the developer's words as proof); the state never blocks it.
        return True, f"cancel of {status.lower() or 'the'} task on the developer's request"
    if status == "IMPLEMENTING":
        if entry == "journey_runner" or (entry in {"harness_cli", "android-harness"} and clean_arguments[:1] == ["journey"]):
            return False, "Journey replay requires VERIFYING and current install/review evidence."
        is_ios_device_action = (
            (entry == "run_device" and clean_arguments[:1] in (["ios-status"], ["ios-build"], ["ios-run"]))
            or (entry in {"harness_cli", "android-harness"} and clean_arguments[:2] in (["device", "ios-status"], ["device", "ios-build"], ["device", "ios-run"]))
        )
        if not is_ios_device_action and (
            re.search(r"(?:^|\s|python(?:\d+(?:\.\d+)?)?(?:\.exe)?\s+.*)run_device(?:\.py)?\b", normalized, re.I)
            or (entry in {"harness_cli", "android-harness"} and clean_arguments[:1] == ["device"])
        ):
            return False, (
                "Device operation is blocked during IMPLEMENTING. For diagnostic/debug builds without reviewers, "
                "run 'python .agents/harness.py debug install' (and 'python .agents/harness.py debug logs' to read logcat). "
                "For final verification, transition via 'python .agents/scripts/workflow.py prepare-verification' first."
            )
        if re.search(r"\b(?:del(?:\s+\/[a-z]+)*\s|rmdir\b|rm\s+-rf\b|powershell\b.*-file\b|bash\s+\S+\.sh\b)", normalized, re.I):
            return False, (
                "Destructive filesystem or external script commands are blocked during implementation. "
                "To delete an approved-scope file safely, use: python .agents/harness.py file delete <path>."
            )
        if re.search(r"\b(?:python(?:\d+(?:\.\d+)?)?|py)(?:\.exe)?\s+(?:-c|-m\s+(?!compileall\b))\b", normalized, re.I):
            return False, "Inline Python execution (-c/-m) is blocked; only audited harness scripts may run."
        if re.search(r"(?:^|[;&|\n]\s*)(?:\.\/?|[^\s]+[/\\])?(?:gradlew|gradle)(?:\.bat)?\s+", normalized, re.I):
            return False, "Raw Gradle execution is blocked; use the harness Gradle wrapper or test gate."
        allowed_implementing_entries = INSPECTION_SCRIPTS | VERIFICATION_SCRIPTS | {"symbol_edit", "safe_file_ops", "workflow", "setup_wizard", "web_relay", "harness_cli", "android-harness", "compileall"}
        if entry not in allowed_implementing_entries:
            return False, (
                "Arbitrary shell mutation commands are blocked during IMPLEMENTING. File modifications must use host "
                "file-edit tools where protected roots are enforced. To delete an approved-scope file safely, use: "
                "python .agents/harness.py file delete <path>."
            )
        try:
            require_mutation(plan)
        except ValidationError as exc:
            return False, str(exc)
        return True, f"command authorized by approved plan {plan.get('plan_id')}"
    if status == "VERIFYING" and (
        entry in VERIFICATION_SCRIPTS
        or action in {"verify", "complete", "bind-evidence", "ship"}
        or (entry in {"harness_cli", "android-harness"} and clean_arguments[:1] in (["verify"], ["verify-steps"], ["preflight"], ["test"], ["roborazzi"], ["compile"], ["assemble"], ["device"], ["review"], ["journey"], ["e2e"], ["maestro"]))
    ):
        return True, f"verification command authorized for plan {plan.get('plan_id')}"
    if status == "READY_FOR_DELIVERY" and (
        entry in {"run_device", "phone_e2e", "maestro_bridge", "run_gradle_task"}
        or action in {"verify", "ship"}
        or (entry in {"harness_cli", "android-harness"} and clean_arguments[:1] in (["device"], ["assemble"], ["e2e"], ["maestro"], ["verify"]))
    ):
        return True, f"post-verification device/build command authorized for ready plan {plan.get('plan_id')}"
    # READY resume is routed for a stale delivery; workflow.resume() refuses an unchanged one unless --reopen.
    if status in ("VERIFYING", "BLOCKED", "READY_FOR_DELIVERY") and action in {"resume", "change-decision"}:
        return True, f"resume authorized for {status.lower()} plan {plan.get('plan_id')}"
    if status == "BLOCKED":
        blocked = plan.get("blocked_reviewers", [])
        blocked_str = f" from: {', '.join(blocked)}" if blocked else " due to blocking review findings"
        task_id = str(plan.get("task_id") or plan.get("plan_id") or "")
        return False, (
            f"Task {task_id} is BLOCKED{blocked_str}. "
            f"Fix the reported issues, then resume the plan via: python .agents/scripts/workflow.py resume --repo . --task-id {task_id}"
        )
    if status == "VERIFYING" and re.match(r"""^\s*["']?(?:[^\s"']*[\\/])?android(?:\.cmd|\.exe|\.bat)?["']?\s+(?:layout|screen|run|device|emulator)\b""", normalized, re.I):
        # Real app: the Device Hub skill suggested `android layout`, which was refused with no way forward.
        return False, (
            "Direct Android CLI device commands are not bound to the verified build. Use the harness equivalents: "
            "`python .agents/harness.py e2e start --task-id <id>` then `e2e observe` (element list), "
            "`e2e screenshot`, `e2e tap/type/key/swipe/wait/restart`; to mirror the phone use "
            "`python .agents/harness.py android-ui hub` or the Android Device Hub pane."
        )
    return False, f"command is not allowed while plan status is {status or 'missing'}"
