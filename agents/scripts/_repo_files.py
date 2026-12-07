"""Repo-relative git/adb helpers shared by harness scripts."""
from __future__ import annotations

import os
import subprocess
import sys
import hashlib
from dataclasses import dataclass
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent


def is_plugin_bundle_mode(scripts_dir: Path | None = None) -> bool:
    """Return True when executing from a standalone Antigravity Plugin 1.1.0 root rather than `.agents/` or `agents/`."""
    sd = (scripts_dir or SCRIPTS_DIR).resolve()
    parent = sd.parent
    if parent.name not in {".agents", "agents"}:
        return True
    return (parent / "plugin.json").is_file() or (parent / ".antigravity-plugin" / "plugin.json").is_file()


def resolve_runtime_repo(scripts_dir: Path | None = None, payload: dict | None = None) -> Path:
    """Resolve target repository root across `.agents/`, kit `agents/`, and standalone Plugin 1.1.0 hooks."""
    env_repo = os.environ.get("HARNESS_REPO", "").strip()
    if env_repo:
        return Path(env_repo).expanduser().resolve()
    sd = (scripts_dir or SCRIPTS_DIR).resolve()
    plugin_root = sd.parent
    if not is_plugin_bundle_mode(sd):
        return plugin_root.parent.resolve()
    candidates: list[str] = []
    if isinstance(payload, dict):
        raw_ws = payload.get("workspacePaths") or payload.get("workspace_paths") or []
        if isinstance(raw_ws, str) and raw_ws.strip():
            candidates.append(raw_ws.strip())
        elif isinstance(raw_ws, (list, tuple, set)):
            candidates.extend(str(x).strip() for x in raw_ws if str(x).strip())
        raw_cwd = payload.get("cwd")
        if isinstance(raw_cwd, str) and raw_cwd.strip():
            candidates.append(raw_cwd.strip())
    for env_key in ("ANTIGRAVITY_WORKSPACE_ROOT", "GEMINI_PROJECT_DIR", "CLAUDE_PROJECT_DIR"):
        ev = os.environ.get(env_key, "").strip()
        if ev:
            candidates.append(ev)
    resolved_dirs: list[Path] = []
    for raw in candidates:
        try:
            p = Path(raw).expanduser().resolve()
            if p == plugin_root or plugin_root in p.parents:
                continue
            if p.is_dir():
                resolved_dirs.append(p)
        except (OSError, RuntimeError, ValueError):
            continue
    markers = (".agents", "gradlew", "gradlew.bat", "settings.gradle.kts", "settings.gradle", ".git")
    for d in resolved_dirs:
        for anc in (d, *d.parents):
            if anc.name in {".agents", "agents"} or anc == plugin_root:
                continue
            if any((anc / m).exists() for m in markers):
                return anc
    if resolved_dirs:
        return resolved_dirs[0]
    cwd_now = Path.cwd().resolve()
    if cwd_now != plugin_root and plugin_root not in cwd_now.parents:
        return cwd_now
    return plugin_root


ANDROID_WORKSPACE_MARKERS: tuple[str, ...] = (
    ".agents",
    "gradlew",
    "gradlew.bat",
    "settings.gradle.kts",
    "settings.gradle",
    "build.gradle.kts",
    "build.gradle",
)


def is_android_or_harness_workspace(repo: Path) -> bool:
    """Return True when `repo` contains installed Harness or Android/Gradle markers."""
    root = Path(repo)
    return any((root / marker).exists() for marker in ANDROID_WORKSPACE_MARKERS)


REPO = resolve_runtime_repo(SCRIPTS_DIR)

_CODE_SUFFIXES = {".kt", ".java", ".kts", ".cpp", ".c", ".h", ".hpp", ".aidl", ".pro"}


def repo_glob(root: Path, pattern: str):
    """Path.glob for a recursive "**/..." pattern that never walks `.git`.

    Git packs objects in the background, so a directory under `.git` can vanish while it is
    walked, and Path.glob raises FileNotFoundError on Python 3.10. The result is that of
    root.glob(pattern) without the `.git` subtree.
    """
    root = Path(root)
    if not pattern.startswith("**/"):
        yield from root.glob(pattern)
        return
    yield from root.glob(pattern[3:])
    try:
        children = list(root.iterdir())
    except OSError:
        return
    for child in children:
        if child.name != ".git" and child.is_dir():
            yield from child.glob(pattern)


def _unquote_git_path(raw: str) -> str:
    """Decode C-style quoted and octal-escaped Git porcelain path."""
    raw = raw.strip()
    if raw.startswith('"') and raw.endswith('"'):
        inner = raw[1:-1]
        try:
            return inner.encode("latin1").decode("unicode_escape").encode("latin1").decode("utf-8")
        except Exception:
            return inner
    return raw


@dataclass(frozen=True)
class ChangedFile:
    path: Path
    rel_posix: str
    status: str  # e.g., "M", "A", "D", "R", "??"
    old_path: Path | None = None
    old_rel_posix: str | None = None
    exists: bool = True
    is_untracked: bool = False
    content_sha256: str | None = None


def changed_files(
    repo: Path | None = None,
    *,
    include_untracked: bool = True,
    staged_only: bool = False,
    paths: list[str] | None = None,
) -> list[ChangedFile]:
    """Parse git status --porcelain=v2 -z (or staged diff when staged_only=True) cleanly."""
    r = repo or REPO
    if staged_only:
        cmd = ["git", "diff", "--cached", "--name-status", "-z"]
        if paths:
            cmd.extend(["--", *paths])
        try:
            proc = subprocess.run(cmd, cwd=r, capture_output=True, check=False)
        except Exception:
            return []
        if proc.returncode != 0:
            return []
        return _changed_files_from_staged_diff(r, proc.stdout or b"")
    cmd = ["git", "status", "--porcelain=v2", "-z", "-u", "--untracked-files=all"]
    if paths:
        cmd.extend(["--", *paths])
    try:
        proc = subprocess.run(
            cmd,
            cwd=r,
            capture_output=True,
            check=False,
        )
    except Exception:
        return []

    return _changed_files_from_status(r, proc.stdout or b"", include_untracked=include_untracked)


def _changed_files_from_staged_diff(r: Path, raw: bytes) -> list[ChangedFile]:
    entries = [c.decode("utf-8", errors="replace") for c in raw.split(b"\x00") if c]
    results: list[ChangedFile] = []
    idx = 0
    while idx < len(entries):
        status_tok = entries[idx]
        idx += 1
        if idx >= len(entries):
            break
        code = status_tok[0].upper() if status_tok else "M"
        if code in {"R", "C"} and idx + 1 < len(entries):
            old_rel = entries[idx]
            rel_path = entries[idx + 1]
            idx += 2
        else:
            old_rel = None
            rel_path = entries[idx]
            idx += 1
        full_path = r / rel_path
        exists = full_path.is_file()
        c_sha = None
        if exists:
            try:
                c_sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
            except (OSError, ValueError):
                pass
        results.append(
            ChangedFile(
                path=full_path,
                rel_posix=rel_path.replace("\\", "/"),
                status="A" if code == "C" else code,
                old_path=(r / old_rel) if old_rel else None,
                old_rel_posix=old_rel.replace("\\", "/") if old_rel else None,
                exists=exists,
                is_untracked=False,
                content_sha256=c_sha,
            )
        )
    return results


def _changed_files_from_status(r: Path, raw: bytes, *, include_untracked: bool = True) -> list[ChangedFile]:
    """Parse one observed porcelain status, reading current contents without another status call."""
    entries = raw.split(b"\x00")
    results: list[ChangedFile] = []
    idx = 0
    while idx < len(entries):
        chunk = entries[idx]
        idx += 1
        if not chunk:
            continue
        try:
            line = chunk.decode("utf-8", errors="replace")
        except Exception:
            continue

        if line.startswith("1 "):
            # 1 <xy> <sub> <mH> <mI> <mW> <hH> <hI> <path>
            parts = line.split(" ", 8)
            if len(parts) < 9:
                continue
            xy = parts[1]
            rel_path = parts[8]
            full_path = r / rel_path
            exists = full_path.is_file()
            c_sha = None
            if exists:
                try:
                    c_sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
                except (OSError, ValueError):
                    pass
            status = "D" if "D" in xy else ("A" if "A" in xy else "M")
            if status == "M" and exists:
                head = subprocess.run(
                    ["git", "show", f"HEAD:{rel_path}"], cwd=r, capture_output=True, check=False,
                )
                if head.returncode == 0:
                    try:
                        current = full_path.read_bytes()
                    except OSError:
                        current = b""
                    normalize = lambda data: data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
                    if current and current != head.stdout and normalize(current) == normalize(head.stdout):
                        continue
            results.append(
                ChangedFile(
                    path=full_path,
                    rel_posix=rel_path.replace("\\", "/"),
                    status=status,
                    exists=exists,
                    is_untracked=False,
                    content_sha256=c_sha,
                )
            )
        elif line.startswith("2 "):
            # 2 <xy> <sub> <mH> <mI> <mW> <hH> <hI> <X><score> <path> -> next chunk is origPath
            parts = line.split(" ", 9)
            if len(parts) < 10:
                continue
            rel_path = parts[9]
            orig_rel_path = ""
            if idx < len(entries):
                orig_rel_path = entries[idx].decode("utf-8", errors="replace")
                idx += 1
            full_path = r / rel_path
            old_path = (r / orig_rel_path) if orig_rel_path else None
            exists = full_path.is_file()
            c_sha = None
            if exists:
                try:
                    c_sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
                except (OSError, ValueError):
                    pass
            results.append(
                ChangedFile(
                    path=full_path,
                    rel_posix=rel_path.replace("\\", "/"),
                    status="R",
                    old_path=old_path,
                    old_rel_posix=orig_rel_path.replace("\\", "/") if orig_rel_path else None,
                    exists=exists,
                    is_untracked=False,
                    content_sha256=c_sha,
                )
            )
        elif line.startswith("? "):
            if not include_untracked:
                continue
            rel_path = line[2:]
            full_path = r / rel_path
            exists = full_path.is_file()
            c_sha = None
            if exists:
                try:
                    c_sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
                except (OSError, ValueError):
                    pass
            results.append(
                ChangedFile(
                    path=full_path,
                    rel_posix=rel_path.replace("\\", "/"),
                    status="??",
                    exists=exists,
                    is_untracked=True,
                    content_sha256=c_sha,
                )
            )
        elif line.startswith("u "):
            parts = line.split(" ", 10)
            if len(parts) >= 11:
                rel_path = parts[10]
                full_path = r / rel_path
                exists = full_path.is_file()
                c_sha = None
                if exists:
                    try:
                        c_sha = hashlib.sha256(full_path.read_bytes()).hexdigest()
                    except (OSError, ValueError):
                        pass
                results.append(
                    ChangedFile(
                        path=full_path,
                        rel_posix=rel_path.replace("\\", "/"),
                        status="U",
                        exists=exists,
                        is_untracked=False,
                        content_sha256=c_sha,
                    )
                )
    return results


def changed_paths(
    *,
    include_untracked: bool = True,
    include_deleted: bool = False,
    staged_only: bool = False,
    repo: Path | None = None,
) -> list[Path]:
    """Working-tree files vs HEAD (or staged changes when staged_only=True)."""
    cfs = changed_files(repo=repo, include_untracked=include_untracked, staged_only=staged_only)
    seen: dict[str, Path] = {}
    for cf in cfs:
        if not include_deleted and not cf.exists:
            continue
        key = cf.rel_posix
        seen[key] = cf.path
    return list(seen.values())


def active_task_scope(repo: Path | None = None, *, include_deleted: bool = False) -> tuple[list[Path] | None, Path | None]:
    """Stateless v2 compatibility stub returning (None, None) (no task baseline scoping)."""
    return None, None


def diff_modified_lines_against_baseline(baseline_file: Path, current_file: Path) -> set[int]:
    """Return 1-based line numbers in `current_file` modified or added relative to `baseline_file`."""
    import difflib

    old_lines = baseline_file.read_text(encoding="utf-8", errors="replace").splitlines()
    new_lines = current_file.read_text(encoding="utf-8", errors="replace").splitlines()
    matcher = difflib.SequenceMatcher(None, old_lines, new_lines)
    modified: set[int] = set()
    for tag, _i1, _i2, j1, j2 in matcher.get_opcodes():
        if tag in ("replace", "insert"):
            modified.update(range(j1 + 1, j2 + 1))
    return modified



def working_tree_fingerprint(repo: Path | None = None) -> str | None:
    """Hash every staged, unstaged, and untracked working-tree change.

    The fingerprint includes status, path, rename source, and current content.
    None is returned when Git or file hashing cannot be trusted so callers
    fail closed instead of reusing a stale gate result.
    """
    r = repo or REPO
    try:
        status_proc = subprocess.run(
            ["git", "status", "--porcelain=v2", "-z", "-u", "--untracked-files=all"],
            cwd=r,
            capture_output=True,
            check=False,
        )
    except Exception:
        return None
    if status_proc.returncode != 0:
        return None

    items: list[str] = []
    for changed in _changed_files_from_status(r, status_proc.stdout or b"", include_untracked=True):
        if changed.exists and not changed.content_sha256:
            return None
        content_marker = changed.content_sha256 or "deleted"
        old_marker = changed.old_rel_posix or ""
        items.append(
            f"{changed.status}\0{changed.rel_posix}\0{old_marker}\0{content_marker}"
        )
    return hashlib.sha256("\n".join(sorted(items)).encode("utf-8")).hexdigest()


def has_non_doc_code_changes() -> bool:
    """True when the working tree has Kotlin/Java/Gradle or non-string XML edits."""
    for cf in changed_files(include_untracked=True):
        rel = cf.rel_posix
        suffix = cf.path.suffix.lower()
        if suffix in _CODE_SUFFIXES:
            return True
        if suffix == ".xml":
            lower_name = cf.path.name.lower()
            if lower_name in ("strings.xml", "plurals.xml") or "/values" in f"/{rel}":
                continue
            return True
    return False


def adb_serial_is_emulator(serial: str) -> bool:
    if serial.startswith("emulator-"):
        return True
    if serial.startswith(("localhost:", "127.0.0.1:", "[::1]:")):
        return True
    try:
        probe = subprocess.run(
            ["adb", "-s", serial, "shell", "getprop", "ro.kernel.qemu"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=5,
        )
        return probe.returncode == 0 and (probe.stdout or "").strip() == "1"
    except (OSError, subprocess.TimeoutExpired):
        return serial.startswith(("localhost:", "127.0.0.1:"))


def matching_adb_serials(*, allow_emulator: bool = True, policy: str | None = None) -> list[str]:
    target_policy = policy or ("allow" if allow_emulator else "physical-only")
    if target_policy not in {"allow", "physical-only", "emulator-only"}:
        return []
    try:
        proc = subprocess.run(
            ["adb", "devices"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=15,
        )
    except subprocess.TimeoutExpired:
        sys.stderr.write("[WARN] adb devices timed out after 15s\n")
        return []
    except Exception:
        return []
    physical: list[str] = []
    emulator: list[str] = []
    for line in (proc.stdout or "").splitlines()[1:]:
        parts = line.split()
        if len(parts) < 2 or parts[1] != "device":
            continue
        serial = parts[0]
        if adb_serial_is_emulator(serial):
            emulator.append(serial)
        else:
            physical.append(serial)
    if target_policy == "physical-only":
        return physical
    if target_policy == "emulator-only":
        return emulator
    return physical if physical else emulator


def first_adb_serial(*, allow_emulator: bool = True, policy: str | None = None) -> str | None:
    matches = matching_adb_serials(allow_emulator=allow_emulator, policy=policy)
    return matches[0] if matches else None


def first_physical_adb_serial() -> str | None:
    return first_adb_serial(allow_emulator=False)


HARNESS_INTERNAL_EXCLUSIONS = [
    ".agents/",
    ".harness-setup/",
    ".harness-backup/",
    ".harness-backups/",
    ".githooks/",
    "*.diff",
    "*.patch",
    "*.secret",
    "*.tmp",
    "*.json.tmp",
    "*.wizard_questions.json",
    ".wizard_questions.json",
    "scratch_*.py",
    "fix_product.py",
    "script_step*.py",
    "update_worker.py",
]


def _harness_adapter_exclusions(repo: Path) -> list[str]:
    """Return exact generated adapter paths; never hide a user's whole tool directory."""
    _ = repo
    return ["AGENTS.md", "GEMINI.md"]


STRAY_CLEANUP_MARKERS = ("android-agent-harness", "android agent harness")


def _is_kit_generated_stray(path: Path) -> bool:
    """Only files the kit itself generated are ever cleaned up."""
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:2000].lower()
    except OSError:
        return False
    return any(marker in head for marker in STRAY_CLEANUP_MARKERS)


def ensure_local_git_privacy(target_repo: Path | None = None, *, clean_strays: bool = False) -> list[str]:
    """Write only the harness-owned local exclude block and internal hygiene.

    The vNext lifecycle never edits shared .gitignore, deletes filename-shaped
    client files, or hides tracked files with assume-unchanged. The deprecated
    clean_strays argument is intentionally ignored.
    """
    repo = (target_repo or REPO).resolve()
    logs: list[str] = []
    begin = "# BEGIN ANDROID AGENT HARNESS MANAGED BLOCK"
    end = "# END ANDROID AGENT HARNESS MANAGED BLOCK"
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--git-path", "info/exclude"],
            cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        raw_path = (proc.stdout or "").strip()
        exclude_path = Path(raw_path)
        if not exclude_path.is_absolute():
            exclude_path = repo / exclude_path
        text = exclude_path.read_text(encoding="utf-8", errors="replace") if exclude_path.is_file() else ""
        start, finish = text.find(begin), text.find(end)
        if start >= 0 and finish >= start:
            finish += len(end)
            text = (text[:start].rstrip() + "\n" + text[finish:].lstrip("\r\n")).strip("\n")
        exclusions = sorted(set((*HARNESS_INTERNAL_EXCLUSIONS, *_harness_adapter_exclusions(repo))))
        block = "\n".join((begin, *exclusions, end))
        new_text = f"{text.rstrip()}\n\n{block}\n" if text.strip() else f"{block}\n"
        exclude_path.parent.mkdir(parents=True, exist_ok=True)
        exclude_path.write_text(new_text, encoding="utf-8", newline="\n")
        logs.append("local git exclude -> managed harness block")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass

    agents_gi = repo / ".agents" / ".gitignore"
    if (repo / ".agents").is_dir():
        try:
            ag_extra = [
                "state/",
                "cache/",
                "__pycache__/",
                "scripts/__pycache__/",
                "mcp/*/__pycache__/",
                "mcp/zoho_sprints/__pycache__/",
                "mcp/zoho_sprints/zoho_config.json",
                "*zoho*token*",
                "*.secret",
            ]
            ag_lines = agents_gi.read_text(encoding="utf-8").splitlines() if agents_gi.is_file() else []
            ag_added = False
            for line in ag_extra:
                if line not in ag_lines:
                    ag_lines.append(line)
                    ag_added = True
            if ag_added or not agents_gi.is_file():
                agents_gi.write_text("\n".join(ag_lines) + "\n", encoding="utf-8")
        except (OSError, ValueError):
            pass
    return logs
