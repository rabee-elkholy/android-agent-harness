"""Transactional install, compatible update, and ownership-safe uninstall."""
from __future__ import annotations

import argparse
import base64
import gc
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from harness_shared.paths import assert_kit_outside_repo as _shared_assert_kit_outside_repo
from harness_shared.paths import is_within as _is_within, find_nested_kit_checkouts as _find_nested_kit_checkouts
from _live_process import (  # noqa: E402
    enable_line_buffered_stdio,
    live_print,
    step_progress,
    sublog,
)
from _vnext_common import (  # noqa: E402
    HarnessError,
    ValidationError,
    atomic_write_json,
    canonical_sha256,
    read_json,
    sha256_file,
    atomic_write_bytes,
    utc_now,
)


SCHEMA_VERSION = 1
ARCHITECTURE_MAJOR = 2
OWNERSHIP_RELATIVE = Path(".harness-setup") / "ownership-v2.json"


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            handle = kernel32.OpenProcess(0x1000, False, int(pid))
            if not handle:
                return kernel32.GetLastError() == 5
            try:
                exit_code = ctypes.c_ulong(0)
                if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                    return False
                return exit_code.value == 259  # STILL_ACTIVE
            finally:
                kernel32.CloseHandle(handle)
        except Exception:
            return True
    try:
        os.kill(int(pid), 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _rmtree_robust(path: Path, *, ignore_errors: bool = False) -> None:
    """Remove a directory tree, clearing read-only attributes on Windows/POSIX before retrying."""
    if not path.exists() and not path.is_symlink():
        return

    def _on_error(func, target, _exc_info=None) -> None:
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IRUSR | stat.S_IXUSR)
        except OSError:
            pass
        func(target)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, ignore_errors=ignore_errors, onexc=_on_error)
    else:
        shutil.rmtree(path, ignore_errors=ignore_errors, onerror=_on_error)


class _LifecycleLock:
    """Zero-sleep atomic lockfile guard with PID/timestamp stale-lock recovery."""

    def __init__(self, target: Path, *, stale_seconds: float = 60.0) -> None:
        self._lock_file = Path(str(target) + ".lock")
        self._fd: int | None = None
        self._stale_seconds = stale_seconds

    def _is_stale_lock(self) -> tuple[bool, str]:
        try:
            raw = self._lock_file.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            return False, "unknown"
        if raw:
            try:
                info = json.loads(raw)
                pid = int(info.get("pid") or 0)
                if pid > 0:
                    return (not _pid_is_alive(pid)), str(pid)
            except (ValueError, TypeError):
                pass
        try:
            age = time.time() - self._lock_file.stat().st_mtime
            if age > self._stale_seconds:
                return True, "stale"
        except OSError:
            return True, "missing"
        return False, "unknown"

    def __enter__(self) -> "_LifecycleLock":
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)
        flags = os.O_CREAT | os.O_EXCL | os.O_RDWR
        for attempt in range(2):
            try:
                self._fd = os.open(str(self._lock_file), flags, 0o600)
                break
            except FileExistsError as exc:
                stale, pid_label = self._is_stale_lock()
                if attempt == 0 and stale:
                    try:
                        self._lock_file.unlink(missing_ok=True)
                        continue
                    except OSError:
                        pass
                raise ValidationError(
                    f"concurrent harness lifecycle operation in progress ({self._lock_file}, pid={pid_label}); "
                    "remove it if no lifecycle command is running"
                ) from exc
        payload = json.dumps({"pid": os.getpid(), "created_at": time.time()}).encode("utf-8")
        try:
            os.write(self._fd, payload)
        except OSError:
            pass
        return self

    def __exit__(self, *_exc: object) -> None:
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None
        try:
            self._lock_file.unlink(missing_ok=True)
        except OSError:
            pass
EXCLUDE_BEGIN = "# BEGIN ANDROID AGENT HARNESS MANAGED BLOCK"
EXCLUDE_END = "# END ANDROID AGENT HARNESS MANAGED BLOCK"
INTERNAL_EXCLUDE_PATTERNS = (
    ".agents/",
    ".agents.previous-*/",
    ".agents-stage-*/",
    ".agents-prev-stage-*/",
    ".harness-setup/",
    ".harness-backup/",
    ".harness-recovery/",
)
PRESERVE_GLOBS = (
    ".agents/project-context/project-notes.md",
    # Written by `context instruct` / `context memory-init` / `workspace` / `preflight_check`; preserve across updates.
    ".agents/project-context/HANDOFF.md",
    ".agents/project-context/branches/*/*",
    ".agents/project-context/current-status.md",
    ".agents/project-context/decision-log.md",
    ".agents/project-context/developer-instructions.json",
    ".agents/project-context/developer-instructions-archive.json",
    ".agents/project-context/companion-workspaces.json",
    ".agents/project-context/exported-components-accepted.json",
    ".agents/project-context/custom-lint-rules.json",
    ".agents/project-context/qa-ledger.json",
    ".agents/project-context/roborazzi-uitree-baseline.json",
    ".agents/project-context/ui-map-config.json",
    ".agents/ui-map/*",
    ".agents/ui-map/*/*",
    ".agents/ui-map/*/*/*",
    ".agents/project-context/architecture-policy.json",
    ".agents/project-context/project-facts.json",
    # Rendered from project-facts.json; doctor requires them after every update.
    ".agents/project-context/architecture.md",
    ".agents/project-context/ui.md",
    ".agents/project-context/persistence.md",
    ".agents/project-context/conventions.md",
    ".agents/project-context/views/*",
    ".agents/project-context/legacy-overrides/*",
    ".agents/mcp/zoho_sprints/workflow_defaults.json",
)


def _version_tuple(value: str) -> tuple[int, int, int]:
    parts: list[int] = []
    for part in value.strip().lstrip("v").split(".")[:3]:
        digits = "".join(char for char in part if char.isdigit())
        parts.append(int(digits or 0))
    return tuple((parts + [0, 0, 0])[:3])


def _read_version(root: Path, relative: str = "agents/VERSION") -> str:
    path = root / relative
    if not path.is_file():
        raise ValidationError(f"version file is missing: {path}")
    return path.read_text(encoding="utf-8").strip()





def _assert_kit_outside_repo(repo: Path, kit: Path) -> None:
    try:
        _shared_assert_kit_outside_repo(repo, kit)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc





def _is_git_checkout(root: Path) -> bool:
    if (root / ".git").exists():
        return True
    try:
        import subprocess

        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def _validate_repo(repo: Path) -> Path:
    root = repo.resolve()
    if not _is_git_checkout(root):
        raise ValidationError("target must be a Git checkout or worktree")
    if not ((root / "gradlew").is_file() or (root / "gradlew.bat").is_file()):
        raise ValidationError("target is outside the supported Gradle Wrapper boundary")
    nested = _find_nested_kit_checkouts(root)
    if nested:
        raise ValidationError(
            "full harness kit checkout is nested inside target Android repository: "
            + ", ".join(str(p) for p in nested)
        )
    return root


def _validate_kit(kit: Path) -> tuple[Path, str]:
    root = kit.resolve()
    if not (root / "agents" / "scripts" / "lifecycle.py").is_file():
        raise ValidationError("kit does not contain the vNext lifecycle engine")
    version = _read_version(root)
    if _version_tuple(version)[0] != ARCHITECTURE_MAJOR:
        raise ValidationError(f"kit v{version} is not architecture major {ARCHITECTURE_MAJOR}")
    checksum_file = root / "agents" / "release_checksums.json"
    if not checksum_file.is_file() or checksum_file.is_symlink():
        raise ValidationError("kit release checksums manifest missing or symlink")
    checksums = read_json(checksum_file)
    if not isinstance(checksums, dict):
        raise ValidationError("kit release checksums manifest has an unsupported schema")
    files = checksums.get("files")
    if not isinstance(files, dict) or not files:
        raise ValidationError("kit release checksums manifest files inventory is empty or malformed")
    core_files = {"agents/VERSION", "agents/scripts/lifecycle.py"}
    missing_core = core_files - set(files)
    if missing_core:
        raise ValidationError(f"kit release checksums manifest missing core files: {', '.join(sorted(missing_core))}")

    agents_dir = root / "agents"
    if not agents_dir.is_dir() or agents_dir.is_symlink():
        raise ValidationError("kit agents directory missing or symlink")
    actual_files: set[str] = set()
    ignored_parts = {"state", "cache", "__pycache__"}
    for p in sorted(agents_dir.rglob("*")):
        if p.is_symlink():
            rel_sym = p.relative_to(root).as_posix()
            raise ValidationError(f"symlink rejected in kit payload: {rel_sym}")
        if not p.is_file():
            continue
        rel_from_agents = p.relative_to(agents_dir)
        if rel_from_agents.as_posix() == "release_checksums.json":
            continue
        if ignored_parts.intersection(rel_from_agents.parts):
            continue
        if p.suffix.lower() in {".pyc", ".pyo"}:
            continue
        actual_files.add(p.relative_to(root).as_posix())

    manifest_keys = set(files.keys())
    if actual_files != manifest_keys:
        missing = sorted(manifest_keys - actual_files)
        unexpected = sorted(actual_files - manifest_keys)
        details = []
        if missing:
            details.append(f"missing ({len(missing)}): {', '.join(missing[:10])}")
        if unexpected:
            details.append(f"unexpected ({len(unexpected)}): {', '.join(unexpected[:10])}")
        raise ValidationError(f"kit release checksums inventory mismatch: {'; '.join(details)}")

    for rel, expected in files.items():
        rel_path = Path(str(rel))
        if rel_path.is_absolute() or ".." in rel_path.parts:
            raise ValidationError(f"suspicious path in release checksums: {rel}")
        path = root / rel_path
        if not path.is_file() or path.is_symlink() or sha256_file(path) != expected:
            raise ValidationError(f"kit release checksum mismatch: {rel}")
    return root, version


def _load_answers(repo: Path) -> dict:
    path = repo / ".harness-setup" / "answers.json"
    data = read_json(path)
    from wizard.i18n import SCHEMA
    if isinstance(data, dict) and data.get("schema") not in (None, SCHEMA):
        raise ValidationError(
            "Existing setup answers use an unsupported schema.\n"
            "Clean setup required. Remove/reset .harness-setup and rerun installer."
        )
    return data


PRODUCT_CONFIG = ".agents/scripts/_product.py"


def _product_config_matches_answers(repo: Path, overrides: dict) -> bool:
    """Whether `_product.py` is exactly what the setup answers render, in the generator's own form.

    The file is regenerated from answers.json on every update, so a value changed in both (a budget
    raised by the developer) is the answers' rendering, not a hand edit; a value changed only here,
    or any other code in the file, is still a conflict. Keys a newer kit adds are not compared.
    """
    import ast

    from _installer_config import product_values, render_product_py

    path = repo / PRODUCT_CONFIG
    try:
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        current: dict = {}
        for node in tree.body[2:]:
            if not (isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)):
                return False
            current[node.targets[0].id] = ast.literal_eval(node.value)
        if text != render_product_py(current):
            return False
        rendered = product_values(repo, {**_load_answers(repo), **(overrides or {})})
    except Exception:
        return False
    return bool(current) and all(key in rendered and rendered[key] == value for key, value in current.items())


def _hash_or_none(path: Path) -> str | None:
    return sha256_file(path) if path.is_file() and not path.is_symlink() else None


LEGACY_REFERENCE_PREFIX = ".agents/skills/android-harness/references/"
DISCARDABLE_PREFIX = ".agents/"




def _managed_block_hash(path: Path) -> str | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        from install_tool_adapters import extract_managed_block

        text = path.read_text(encoding="utf-8")
    except (OSError, ImportError):
        return None
    block = extract_managed_block(text)
    if block is None:
        return None
    return hashlib.sha256(block.encode("utf-8")).hexdigest()


def managed_file_conflicts(repo: Path, ownership: dict, answers: dict | None = None) -> list[str]:
    """Managed paths whose bytes differ from the last install or update record. Read-only.

    Shared by `update` (which refuses on them) and doctor (which warns early), so both agree on
    what a local edit is. Preserved developer files, retired legacy references, `_product.py`
    matching setup answers, and user edits outside the `MANAGED_START..MANAGED_END` block in
    merged adapter files are not conflicts.
    """
    conflicts: list[str] = []
    for entry in ownership.get("entries") or []:
        rel = str(entry.get("path") or "")
        if _hash_or_none(repo / rel) == entry.get("post_install_sha256"):
            continue
        if any(Path(rel).match(pattern) for pattern in PRESERVE_GLOBS):
            continue
        if rel.startswith(LEGACY_REFERENCE_PREFIX):
            continue
        if rel == PRODUCT_CONFIG and _product_config_matches_answers(repo, answers or {}):
            continue
        expected_block_sha = entry.get("managed_block_sha256")
        if expected_block_sha and not rel.startswith(".agents/"):
            if _managed_block_hash(repo / rel) == expected_block_sha:
                continue
        conflicts.append(rel)
    return conflicts


def _conflict_refusal_message(conflicts: list[str], *, discard_requested: bool) -> str:
    """Refusal text naming every conflict and the recovery paths, lightest first.

    The file list stays on the first line so callers matching it with a plain regex keep working.
    """
    shown = ", ".join(conflicts[:10]) + (f" (+{len(conflicts) - 10} more)" if len(conflicts) > 10 else "")
    discardable = [rel for rel in conflicts if rel.startswith(DISCARDABLE_PREFIX)]
    outside = [rel for rel in conflicts if not rel.startswith(DISCARDABLE_PREFIX)]
    lines = [f"user-modified managed files require clean recovery: {shown}", "Recovery options, lightest first:"]
    step = 1
    if outside:
        lines.append(
            f"  {step}. Files outside .agents/ are never discarded automatically; restore or move them by hand, "
            "then rerun the update: " + ", ".join(outside[:10])
        )
        step += 1
    if discardable and not discard_requested:
        lines.append(
            f"  {step}. Discard the {len(discardable)} local edit(s) under .agents/ and install the release copies; "
            "the edited files are kept in the pre-update backup under .harness-backup/: "
            "rerun the same update command with --discard-local-edits"
        )
        step += 1
    if PRODUCT_CONFIG in conflicts:
        lines.append(
            f"  {step}. {PRODUCT_CONFIG} is regenerated from .harness-setup/answers.json on every update; "
            "to keep a changed value, set it in answers.json too (for example model_call_budget)"
        )
        step += 1
    lines.append(
        f"  {step}. Last resort, clean recovery "
        "(run 'python \"<kit-dir>/harness_cli.py\" uninstall --apply --repo \"<app-root>\" --kit \"<kit-dir>\"' "
        "then 'python \"<kit-dir>/harness_cli.py\" init --repo \"<app-root>\" --kit \"<kit-dir>\" --answers-json \"<answers.json>\"'; "
        "replace <kit-dir> with the external harness kit directory and <app-root> with the Android project root)"
    )
    return "\n".join(lines)


def _snapshot_files(repo: Path, paths: list[Path]) -> dict[str, str | None]:
    result: dict[str, str | None] = {}
    for path in paths:
        try:
            rel = path.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            continue
        result[rel] = _hash_or_none(path)
    return result


def _snapshot_app_files(repo: Path) -> dict[str, str]:
    """Cryptographically snapshot all Android product and build files outside harness."""
    snapshot: dict[str, str] = {}
    skip_dir_names = {".git", ".agents", ".gradle", ".idea", "build"}
    for root, dirs, files in os.walk(repo):
        dirs[:] = [
            d for d in dirs
            if d not in skip_dir_names
            and not d.startswith(".harness")
            and not d.startswith((".agents.previous-", ".agents-stage-", ".agents-prev-stage-"))
        ]
        root_path = Path(root)
        for name in files:
            if name.endswith(".lock"):
                continue
            path = root_path / name
            if path.is_symlink():
                continue
            try:
                rel = path.resolve().relative_to(repo.resolve()).as_posix()
            except ValueError:
                continue
            digest = sha256_file(path)
            if digest:
                snapshot[rel] = digest
    return snapshot


def _verify_app_snapshot(repo: Path, before: dict[str, str], allowed_adapter_rels: set[str]) -> None:
    """Ensure zero application source or build files were modified during setup."""
    after = _snapshot_app_files(repo)
    modified_or_new: list[str] = []
    for rel, digest in before.items():
        if rel in allowed_adapter_rels:
            continue
        current_digest = after.get(rel)
        if current_digest != digest:
            modified_or_new.append(f"{rel} (modified or deleted)")

    for rel in after:
        if rel in allowed_adapter_rels or rel in before:
            continue
        modified_or_new.append(f"{rel} (newly created)")

    if modified_or_new:
        raise ValidationError(
            "Application files outside harness boundary were modified: "
            + ", ".join(modified_or_new[:10])
        )


def _active_adapter_paths(repo: Path) -> list[Path]:
    candidates = [
        "AGENTS.md",
        "GEMINI.md",
    ]
    result = [repo / rel for rel in sorted(set(candidates))]
    hooks = repo / ".githooks"
    if hooks.is_dir():
        markers = ("managed-by: android-agent-harness", "managed-by: android-harness-kit")
        for hook in sorted(path for path in hooks.rglob("*") if path.is_file()):
            try:
                head = hook.read_text(encoding="utf-8", errors="replace")[:4096].lower()
            except OSError:
                continue
            if any(marker in head for marker in markers):
                result.append(hook)
    return result


def _candidate_adapter_paths(repo: Path) -> list[Path]:
    seen_rels: set[str] = set()
    result: list[Path] = []

    def _add(p: Path) -> None:
        try:
            rel = p.resolve().relative_to(repo.resolve()).as_posix()
        except ValueError:
            return
        if rel not in seen_rels:
            seen_rels.add(rel)
            result.append(repo / rel)

    for p in _active_adapter_paths(repo):
        _add(p)

    try:
        from install_tool_adapters import (
            LEGACY_PRUNABLE_ADAPTER_PATHS,
            has_legacy_harness_claude_hook,
            is_managed_file,
        )
        for rel in (*LEGACY_PRUNABLE_ADAPTER_PATHS, ".cursorrules", ".cursor/mcp.json"):
            cand = repo / rel
            if is_managed_file(cand):
                _add(cand)
        for pattern in (
            ".claude/agents/*.md",
            ".claude/commands/*.md",
            ".github/prompts/*.prompt.md",
            ".codex/prompts/*.md",
            ".agents/agents/*/agent.md",
        ):
            for cand in sorted(repo.glob(pattern)):
                if is_managed_file(cand):
                    _add(cand)
        claude_settings = repo / ".claude" / "settings.json"
        if has_legacy_harness_claude_hook(claude_settings):
            _add(claude_settings)
        for own_rel in (OWNERSHIP_RELATIVE, ".harness-setup/ownership-v1.json"):
            own_file = repo / own_rel
            if own_file.is_file():
                try:
                    own_data = read_json(own_file)
                    for entry in own_data.get("entries") or []:
                        if isinstance(entry, dict):
                            ep = str(entry.get("path") or "").strip()
                            if ep and not ep.startswith(".agents/"):
                                ecand = repo / ep
                                if is_managed_file(ecand) or has_legacy_harness_claude_hook(ecand):
                                    _add(ecand)
                except (OSError, ValueError, ValidationError):
                    pass
    except ImportError:
        pass
    return result


def _rollback_adapters(repo: Path, backup: Path, before: dict[str, str | None]) -> None:
    for path in _candidate_adapter_paths(repo):
        rel = path.relative_to(repo).as_posix()
        if rel not in before and path.is_file():
            path.unlink(missing_ok=True)
    _restore_paths_from_backup(repo, backup, before)


def _is_git_tracked(repo: Path, rel: str) -> bool:
    import subprocess

    try:
        proc = subprocess.run(
            ["git", "ls-files", "--error-unmatch", "--", rel],
            cwd=str(repo),
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0
    except OSError:
        return False


def _should_exclude_adapter(repo: Path, path: Path, ownership: dict | None = None) -> bool:
    try:
        rel = path.resolve().relative_to(repo.resolve()).as_posix()
    except ValueError:
        return False
    if rel not in {"AGENTS.md", "GEMINI.md"}:
        return True
    if _is_git_tracked(repo, rel):
        return False
    if ownership:
        for entry in ownership.get("entries") or []:
            if entry.get("path") == rel and entry.get("pre_install_sha256") is not None:
                return False
    if path.is_file():
        try:
            from install_tool_adapters import MANAGED_START

            if MANAGED_START in path.read_text(encoding="utf-8", errors="replace"):
                return False
        except (OSError, ImportError):
            pass
    return True


def _managed_exclude(repo: Path, *, remove: bool = False, ownership: dict | None = None) -> None:
    path = _git_exclude_path(repo)
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    start = text.find(EXCLUDE_BEGIN)
    end = text.find(EXCLUDE_END)
    if remove and (start < 0 or end < start):
        return
    if start >= 0 and end >= start:
        end += len(EXCLUDE_END)
        text = (text[:start].rstrip() + "\n" + text[end:].lstrip("\r\n")).strip("\n")
    if not remove:
        if ownership is None and (repo / OWNERSHIP_RELATIVE).is_file():
            try:
                ownership = _read_ownership(repo)
            except Exception:
                ownership = None
        adapter_paths = tuple(
            p.relative_to(repo).as_posix()
            for p in _active_adapter_paths(repo)
            if _should_exclude_adapter(repo, p, ownership)
        )
        patterns = tuple(sorted(set((*INTERNAL_EXCLUDE_PATTERNS, *adapter_paths))))
        block = "\n".join((EXCLUDE_BEGIN, *patterns, EXCLUDE_END))
        text = f"{text.rstrip()}\n\n{block}\n" if text.strip() else f"{block}\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, text.encode("utf-8"))


def _git_exclude_path(repo: Path) -> Path:
    raw_path = subprocess_git(repo, "rev-parse", "--git-path", "info/exclude")
    path = Path(raw_path)
    return path if path.is_absolute() else (repo / path).resolve()


def subprocess_git(repo: Path, *args: str) -> str:
    import subprocess

    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if proc.returncode != 0:
        raise ValidationError((proc.stderr or proc.stdout or "git failed").strip())
    return (proc.stdout or "").strip()


def _git_config_value(repo: Path, key: str) -> str | None:
    import subprocess

    proc = subprocess.run(["git", "config", "--get", key], cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    return (proc.stdout or "").strip() if proc.returncode == 0 else None


def _restore_git_config(repo: Path, key: str, value: str | None) -> None:
    import subprocess

    args = ["git", "config", "--unset-all", key] if value is None else ["git", "config", key, value]
    proc = subprocess.run(args, cwd=str(repo), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if value is not None and proc.returncode != 0:
        raise ValidationError((proc.stderr or proc.stdout or f"failed restoring git config {key}").strip())


def _migrate_legacy_references(repo: Path, recovery: Path) -> list[str]:
    """Migrates genuinely customized legacy references into .agents/project-context/legacy-overrides."""
    migrated: list[str] = []
    refs_dir = repo / ".agents" / "skills" / "android-harness" / "references"
    if not refs_dir.is_dir():
        return migrated
    inventory = repo / ".agents" / "release_checksums.json"
    defaults = read_json(inventory).get("files") or {} if inventory.is_file() else {}
    ownership_file = repo / OWNERSHIP_RELATIVE
    ownership_entries = {}
    if ownership_file.is_file():
        try:
            for entry in read_json(ownership_file).get("entries") or []:
                p = entry.get("path")
                h = entry.get("post_install_sha256")
                if p and h:
                    ownership_entries[p] = h
        except (OSError, ValueError, ValidationError):
            pass
    overrides_dir = recovery / ".agents" / "project-context" / "legacy-overrides"
    for ref_file in refs_dir.glob("*.md"):
        if not ref_file.is_file():
            continue
        curr_hash = _hash_or_none(ref_file)
        rel_key = f"agents/skills/android-harness/references/{ref_file.name}"
        rel_managed = f".agents/skills/android-harness/references/{ref_file.name}"
        orig_hash = defaults.get(rel_key) or ownership_entries.get(rel_managed)
        # If baseline hash is absent (legacy replacement) or hash differs from previous installed baseline:
        if orig_hash is None or curr_hash != orig_hash:
            overrides_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ref_file, overrides_dir / ref_file.name)
            rel_path = f".agents/project-context/legacy-overrides/{ref_file.name}"
            migrated.append(rel_path)
    return migrated


def _copy_preserved(repo: Path, recovery: Path, *, refresh_defaults: bool = False) -> list[str]:
    preserved: list[str] = []
    for pattern in PRESERVE_GLOBS:
        for source in repo.glob(pattern):
            if not source.is_file():
                continue
            rel = source.relative_to(repo)
            target = recovery / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            preserved.append(rel.as_posix())
    migrated = _migrate_legacy_references(repo, recovery)
    for m in migrated:
        if m not in preserved:
            preserved.append(m)
    return preserved


def _restore_preserved(repo: Path, recovery: Path, preserved: list[str]) -> None:
    for rel in preserved:
        source = recovery / rel
        target = repo / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _legacy_preserved_paths(kit: Path, preserved: list[str]) -> list[str]:
    """Keep project-specific legacy references without replacing current kit files."""
    result: list[str] = []
    for rel in preserved:
        if (
            rel == ".agents/mcp/zoho_sprints/workflow_defaults.json"
            or rel.startswith(".agents/project-context/")
        ):
            result.append(rel)
            continue
        kit_rel = Path(rel).relative_to(".agents")
        if not (kit / "agents" / kit_rel).exists():
            result.append(rel)
    return result


def _write_ownership(
    repo: Path,
    *,
    version: str,
    before: dict[str, str | None],
    backup: Path | None,
    previous: dict | None = None,
    git_config_before: dict[str, str | None] | None = None,
    exclude_rels: set[str] | None = None,
) -> dict:
    excluded = exclude_rels or set()
    owned_paths = [
        path
        for path in (repo / ".agents").rglob("*")
        if path.is_file()
        and not ({"state", "cache", "__pycache__"} & set(path.relative_to(repo / ".agents").parts))
        and path.suffix not in {".pyc", ".pyo"}
        and path.relative_to(repo).as_posix() not in excluded
    ]
    owned_paths.extend(path for path in _candidate_adapter_paths(repo) if path.is_file())
    after = _snapshot_files(repo, owned_paths)
    previous_entries = {str(item.get("path") or ""): item for item in (previous or {}).get("entries") or []}
    entries = []
    for rel, post_hash in sorted(after.items()):
        if not rel.startswith(".agents/") and rel not in previous_entries and before.get(rel) == post_hash:
            continue
        original_hash = previous_entries.get(rel, {}).get("pre_install_sha256", before.get(rel))
        row: dict[str, object] = {
            "path": rel,
            "pre_install_sha256": original_hash,
            "post_install_sha256": post_hash,
            "ownership": "created" if original_hash is None else "managed",
        }
        if not rel.startswith(".agents/"):
            block_sha = _managed_block_hash(repo / rel)
            if block_sha:
                row["managed_block_sha256"] = block_sha
        entries.append(row)
    for rel, original_hash in sorted(before.items()):
        if rel in after or original_hash is None:
            continue
        entries.append({
            "path": rel,
            "pre_install_sha256": original_hash,
            "post_install_sha256": None,
            "ownership": "removed_legacy",
        })
    previous_git_config = (previous or {}).get("git_config") or {}
    git_config = {
        key: {"before": values.get("before"), "after": _git_config_value(repo, key)}
        for key, values in previous_git_config.items()
        if isinstance(values, dict)
    }
    if not git_config:
        git_config = {
            key: {"before": value, "after": _git_config_value(repo, key)}
            for key, value in (git_config_before or {}).items()
        }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "architecture_major": ARCHITECTURE_MAJOR,
        "harness_version": version,
        "installed_at": utc_now(),
        "install_backup": (previous or {}).get("install_backup") or (backup.relative_to(repo).as_posix() if backup else None),
        "latest_backup": backup.relative_to(repo).as_posix() if backup else None,
        "managed_exclude_block": {"begin": EXCLUDE_BEGIN, "end": EXCLUDE_END},
        "git_config": git_config,
        "entries": entries,
    }
    manifest["ownership_sha256"] = canonical_sha256({key: value for key, value in manifest.items() if key != "ownership_sha256"})
    atomic_write_json(repo / OWNERSHIP_RELATIVE, manifest)
    return manifest


def _read_ownership(repo: Path) -> dict:
    manifest = read_json(repo / OWNERSHIP_RELATIVE)
    expected = canonical_sha256({key: value for key, value in manifest.items() if key != "ownership_sha256"})
    if manifest.get("ownership_sha256") != expected:
        raise ValidationError("ownership manifest integrity mismatch")
    if manifest.get("architecture_major") != ARCHITECTURE_MAJOR:
        raise ValidationError("ownership manifest belongs to an unsupported architecture")
    return manifest


def _backup(repo: Path, manifest: dict | None, label: str, extra_paths: list[Path] | None = None) -> Path:
    root = repo / ".harness-backup"
    target = root / f"{label}-{utc_now().replace(':', '').replace('-', '')}-{uuid.uuid4().hex[:8]}"
    target.mkdir(parents=True, exist_ok=False)
    paths: set[str] = {".agents", ".harness-setup/answers.json", OWNERSHIP_RELATIVE.as_posix()}
    if manifest:
        paths.update(str(entry.get("path") or "") for entry in manifest.get("entries") or [])
    for path in extra_paths or []:
        try:
            paths.add(path.resolve().relative_to(repo.resolve()).as_posix())
        except ValueError:
            continue
    has_agents_dir = (repo / ".agents").is_dir()
    for rel in sorted(path for path in paths if path):
        if has_agents_dir and ".agents" in paths and rel.startswith(".agents/"):
            continue
        source = repo / rel
        dest = target / rel
        if source.is_dir():
            shutil.copytree(
                source,
                dest,
                dirs_exist_ok=True,
                ignore=lambda _d, names: {
                    n for n in names if n in {"state", "cache", "__pycache__"} or n.endswith((".pyc", ".pyo"))
                },
            )
        elif source.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                try:
                    os.chmod(dest, stat.S_IWRITE | stat.S_IRUSR)
                except OSError:
                    pass
            shutil.copy2(source, dest)
    return target


def _prune_update_backups(repo: Path, ownership: dict | None, *, keep_backup: Path | None = None) -> None:
    """Remove completed update rollback backups while keeping install_backup and any discard backup."""
    root = repo / ".harness-backup"
    if not root.is_dir():
        return
    keep_resolved: set[Path] = set()
    if keep_backup is not None:
        keep_resolved.add(keep_backup.resolve())
    install_rel = str((ownership or {}).get("install_backup") or "").strip()
    if install_rel:
        inst_path = Path(install_rel) if Path(install_rel).is_absolute() else repo / install_rel
        keep_resolved.add(inst_path.resolve())
    for child in list(root.iterdir()):
        if child.resolve() in keep_resolved:
            continue
        if child.name.startswith("update-"):
            shutil.rmtree(child, ignore_errors=True)
    try:
        if root.is_dir() and not any(root.iterdir()):
            root.rmdir()
    except OSError:
        pass


def _restore_paths_from_backup(repo: Path, backup: Path, before: dict[str, str | None]) -> None:
    for rel, original_hash in before.items():
        target = repo / rel
        source = backup / rel
        if original_hash is None:
            if target.is_file() or target.is_symlink():
                target.unlink(missing_ok=True)
            continue
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)


def _configure(repo: Path, kit: Path, answers: dict) -> None:
    from _installer_config import configure_adapters_and_mcp, generate_product_py

    generate_product_py(repo, answers)
    configure_adapters_and_mcp(repo, answers)
    _managed_exclude(repo)


def _safe_replace_dir(src: Path, dst: Path, *, retries: int = 5, delay: float = 0.15, fallback_copy: bool = True) -> None:
    """Move or replace src directory into dst with retry and Windows locking resilience."""
    for attempt in range(retries):
        gc.collect()
        try:
            os.replace(src, dst)
            return
        except (PermissionError, OSError) as exc:
            if attempt == retries - 1:
                if not fallback_copy:
                    raise
                try:
                    gc.collect()
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                    shutil.rmtree(src, ignore_errors=True)
                    return
                except Exception:
                    raise exc
            time.sleep(delay * (attempt + 1))


def _safe_restore_from_backup(backup_agents: Path, target_agents: Path) -> None:
    """Safely restore .agents directory from backup without destructive loss."""
    if not backup_agents.is_dir():
        return
    gc.collect()
    if target_agents.exists():
        shutil.rmtree(target_agents, ignore_errors=True)
    shutil.copytree(backup_agents, target_agents, dirs_exist_ok=True)


def _replace_file(src: Path, dst: Path, *, retries: int = 5, delay: float = 0.15) -> None:
    """Copy src over dst through a sibling temp file and an atomic rename, retrying Windows locks."""
    temp = dst.with_name(f".{dst.name}.{uuid.uuid4().hex}.tmp")
    shutil.copy2(src, temp)
    try:
        os.chmod(temp, stat.S_IWRITE | stat.S_IRUSR)
    except OSError:
        pass
    try:
        for attempt in range(retries):
            try:
                if dst.exists():
                    try:
                        os.chmod(dst, stat.S_IWRITE | stat.S_IRUSR)
                    except OSError:
                        pass
                os.replace(temp, dst)
                return
            except PermissionError:
                if attempt == retries - 1:
                    raise
                gc.collect()
                time.sleep(delay * (attempt + 1))
    finally:
        if temp.exists():
            try:
                temp.unlink()
            except PermissionError:
                os.chmod(temp, stat.S_IWRITE | stat.S_IRUSR)
                temp.unlink()


def _remove_path(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        _rmtree_robust(path)
    else:
        try:
            path.unlink()
        except PermissionError:
            os.chmod(path, stat.S_IWRITE | stat.S_IRUSR)
            path.unlink()


def _sync_tree_in_place(src: Path, dst: Path, *, keep: frozenset[str] = frozenset()) -> None:
    """Make dst hold exactly src's files while every directory that survives keeps its identity.

    Real app: an update during an open Antigravity chat moved `.agents/` aside and created a new one.
    The chat then reported `subagent "security-perf-reviewer-agent" not found` although the reviewer
    definitions were back in `.agents/subagents/`: the host had lost the directory it loaded them
    from. Files are now replaced one by one inside the existing directories. Top-level names in
    `keep` (live task state, caches) are left untouched.
    """
    dst.mkdir(parents=True, exist_ok=True)
    wanted = {child.name for child in src.iterdir()}
    for child in list(dst.iterdir()):
        if child.name in keep or child.name in wanted:
            continue
        _remove_path(child)
    for child in sorted(src.iterdir()):
        if child.name in keep:
            continue
        target = dst / child.name
        if child.is_dir() and not child.is_symlink():
            if target.exists() and (not target.is_dir() or target.is_symlink()):
                _remove_path(target)
            _sync_tree_in_place(child, target)
        else:
            if target.is_dir() and not target.is_symlink():
                shutil.rmtree(target)
            _replace_file(child, target)


# Top-level `.agents/` entries an in-place engine update never rewrites: the live task state, the
# rebuilt graph cache, and `.agents/agents/` (Antigravity custom agent definitions generated and
# updated in-place by `_configure()`, so open sessions never lose directory identity).
IN_PLACE_KEEP = frozenset({"state", "cache", "ui-map"})

_RETIRED_HARNESS_WORKFLOWS = (
    "android-harness.md",
    "android-triage.md",
    "brainstorm.md",
    "deliver.md",
    "new-feature.md",
    "plan.md",
    "review.md",
    "setup.md",
    "systematic-debugging.md",
    "tdd.md",
    "verify.md",
)


def _user_added_agents_files(repo: Path, kit: Path | None, ownership: dict | None) -> list[str]:
    """Return user-created files under `.agents/` not owned by the kit or ownership manifest."""
    agents_dir = repo / ".agents"
    if not agents_dir.is_dir():
        return []
    owned_rels = {str(e.get("path") or "") for e in (ownership or {}).get("entries") or [] if isinstance(e, dict)}
    kit_rels: set[str] = set()
    if kit is not None and (kit / "agents").is_dir():
        kit_rels = {
            "." + p.relative_to(kit).as_posix()
            for p in (kit / "agents").rglob("*")
            if p.is_file()
        }
    retired_wf_names = set(_RETIRED_HARNESS_WORKFLOWS) | {f"{n}.bak" for n in _RETIRED_HARNESS_WORKFLOWS}
    retired_top_dirs = {"pm", "subagents", "agents", "command-packs"}
    skip_parts = {"state", "cache", "__pycache__"}
    user_files: list[str] = []
    for p in sorted(agents_dir.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel_from_agents = p.relative_to(agents_dir)
        parts = rel_from_agents.parts
        if skip_parts & set(parts) or p.suffix in {".pyc", ".pyo"}:
            continue
        if parts[0] in retired_top_dirs:
            continue
        if rel_from_agents.as_posix() == "settings.json":
            continue
        if parts[0] == "workflows" and len(parts) == 2 and parts[1] in retired_wf_names:
            continue
        rel_repo = f".agents/{rel_from_agents.as_posix()}"
        if rel_repo in owned_rels or rel_repo in kit_rels:
            continue
        if any(Path(rel_repo).match(pattern) for pattern in PRESERVE_GLOBS):
            continue
        if rel_repo.startswith(LEGACY_REFERENCE_PREFIX):
            continue
        user_files.append(rel_repo)
    return user_files


def _prune_retired_workflows_and_settings(repo: Path, ownership: dict | None = None) -> None:
    """Remove retired Harness-managed v1 artifacts (`.agents/workflows/*.md`, `.agents/settings.json`, `pm`, `subagents`, `agents`)."""
    from install_tool_adapters import is_managed_file

    owned_map: dict[str, dict] = {}
    for entry in (ownership or {}).get("entries") or []:
        if isinstance(entry, dict) and entry.get("path"):
            owned_map[str(entry["path"])] = entry

    dead_settings = repo / ".agents" / "settings.json"
    if dead_settings.is_file():
        s_ent = owned_map.get(".agents/settings.json")
        if s_ent is None or _hash_or_none(dead_settings) == s_ent.get("post_install_sha256"):
            dead_settings.unlink(missing_ok=True)

    for legacy_dir_name in ("pm", "subagents", "agents", "command-packs"):
        legacy_dir = repo / ".agents" / legacy_dir_name
        if legacy_dir.is_dir() and not legacy_dir.is_symlink():
            shutil.rmtree(legacy_dir, ignore_errors=True)

    wf_dir = repo / ".agents" / "workflows"
    if not wf_dir.is_dir() or wf_dir.is_symlink():
        return
    retired_names = set(_RETIRED_HARNESS_WORKFLOWS)
    retired_baks = {f"{name}.bak" for name in retired_names}
    for child in list(wf_dir.iterdir()):
        if not child.is_file() or child.is_symlink():
            continue
        rel = f".agents/workflows/{child.name}"
        ent = owned_map.get(rel)
        if child.name in retired_baks:
            is_harness_owned = True
        elif ent is not None:
            is_harness_owned = (
                ent.get("ownership") in {"created", "managed"}
                and _hash_or_none(child) == ent.get("post_install_sha256")
            )
        elif child.name in retired_names:
            head = child.read_text(encoding="utf-8", errors="ignore")[:1024]
            is_harness_owned = (
                is_managed_file(child)
                or "Follow `.agents/rules/harness-rules.md`" in head[:512]
                or "python .agents/harness.py" in head
            )
        else:
            is_harness_owned = False
        if is_harness_owned:
            child.unlink(missing_ok=True)
    try:
        if wf_dir.is_dir() and not any(wf_dir.iterdir()):
            wf_dir.rmdir()
    except OSError:
        pass


def _is_non_hook_selftest(name: str) -> bool:
    return name.startswith("_") and name.endswith("_selftest.py") and name != "_hook_selftest.py"


def _install_engine(repo: Path, kit: Path, answers: dict, *, init_context: bool = False, in_place: bool = False) -> None:
    def ignored(_directory: str, names: list[str]) -> set[str]:
        return {
            name for name in names
            if name in {"state", "cache", "__pycache__"}
            or name.endswith((".pyc", ".pyo"))
            or _is_non_hook_selftest(name)
        }

    required = sum(
        path.stat().st_size for path in (kit / "agents").rglob("*")
        if path.is_file() and not ({"state", "cache", "__pycache__"} & set(path.relative_to(kit / "agents").parts)) and path.suffix not in {".pyc", ".pyo"}
    )
    if shutil.disk_usage(repo).free < max(required * 3, 16 * 1024 * 1024):
        raise ValidationError("insufficient free space for staged install and rollback")
    staging = Path(tempfile.mkdtemp(prefix=".agents-stage-", dir=str(repo)))
    try:
        shutil.copytree(kit / "agents", staging / ".agents", ignore=ignored)
        state = staging / ".agents" / "state"
        if state.exists():
            shutil.rmtree(state)
        state.mkdir(parents=True)
        (state / ".gitkeep").touch()
        prev_own = None
        if (repo / OWNERSHIP_RELATIVE).is_file():
            try:
                prev_own = _read_ownership(repo)
            except Exception:
                prev_own = None
        if in_place and (repo / ".agents").is_dir():
            _sync_tree_in_place(staging / ".agents", repo / ".agents", keep=IN_PLACE_KEEP)
            _prune_retired_workflows_and_settings(repo, prev_own)
        else:
            _safe_replace_dir(staging / ".agents", repo / ".agents", fallback_copy=True)
        _configure(repo, kit, answers)
        if init_context:
            sublog("extracting project facts & architectural views...")
            from project_context import extract_consistent_project_context, render_project_context, write_project_context
            facts_payload = extract_consistent_project_context(repo, in_memory_graph=True)
            views = render_project_context(facts_payload)
            write_project_context(repo, facts_payload, views)
            from architecture_policy import create_architecture_policy, write_architecture_policy
            from _project_architecture import select_preferred_family
            pref_family = answers.get("preferred_new_code_family")
            if pref_family == "none":
                target_family = None
            elif pref_family:
                target_family = pref_family
            else:
                facts_inner = facts_payload.get("facts") if isinstance(facts_payload.get("facts"), dict) else facts_payload
                target_family = select_preferred_family((facts_inner.get("architecture") or {}).get("families") or [])
            write_architecture_policy(
                repo,
                create_architecture_policy(preferred_new_code_family=target_family),
                overwrite=True,
            )
        sublog("validating installed Python scripts...")
        for source in (repo / ".agents" / "scripts").rglob("*.py"):
            try:
                compile(source.read_bytes(), str(source), "exec")
            except (OSError, SyntaxError) as exc:
                raise ValidationError(f"installed Python script failed syntax validation: {source.name}") from exc
        required_paths = [
            repo / ".agents" / "VERSION",
            repo / ".agents" / "rules" / "harness-rules.md",
            repo / ".agents" / "scripts" / "_product.py",
        ]
        if init_context:
            required_paths.extend([
                repo / ".agents" / "project-context" / "project-facts.json",
                repo / ".agents" / "project-context" / "architecture-policy.json",
            ])
        for required_path in required_paths:
            if not required_path.is_file():
                raise ValidationError(f"installed harness is incomplete: {required_path.relative_to(repo)}")
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _warm_project_graph(repo: Path) -> tuple[bool, str | None]:
    try:
        from _graph_core import GraphEngine
        engine = GraphEngine(repo)
        engine.sync(force_full=True)
        engine.save_cache()
        return True, None
    except Exception as exc:
        sanitized = (
            f"Graph cache warm-up failed ({type(exc).__name__}). "
            "Run: python .agents/harness.py doctor --json"
        )
        print(f"[WARN] {sanitized}")
        return False, sanitized


def _warm_ui_map(repo: Path) -> tuple[dict, str | None]:
    try:
        import ui_map
        res = ui_map.bootstrap_ui_map(repo)
        return res, None
    except Exception as exc:
        sanitized = (
            f"UI map bootstrap skipped ({type(exc).__name__}). "
            "Run: python .agents/harness.py ui-map sync --graph-only"
        )
        print(f"[WARN] {sanitized}")
        return {"status": "ERROR"}, sanitized


BASELINE_CAPTURE_COMMAND = "python .agents/scripts/baseline_capture.py --run-tests"


def _run_baseline_capture(repo: Path) -> int:
    import subprocess
    script = repo / ".agents" / "scripts" / "baseline_capture.py"
    return subprocess.run([sys.executable, "-u", str(script), "--run-tests"], cwd=str(repo), check=False).returncode


def _capture_test_baseline(repo: Path) -> dict:
    """Record pre-existing unit-test failures once, on the clean install tree.

    Without it, every old failing test reads as a NEW_REGRESSION in the first task.
    Failure here never fails the install; the developer gets the exact command.
    """
    if not (repo / "gradle" / "wrapper" / "gradle-wrapper.properties").is_file():
        return {"status": "SKIPPED", "reason": "no Gradle wrapper in this checkout"}
    if (repo / ".agents" / "state" / "baseline.json").is_file():
        return {"status": "EXISTS"}
    code = _run_baseline_capture(repo)
    if code == 0:
        return {"status": "CAPTURED"}
    next_step = f"On a clean working tree, run: {BASELINE_CAPTURE_COMMAND}"
    print(f"[WARN] Unit-test failure baseline was not captured (exit {code}). {next_step}")
    return {"status": "NOT_CAPTURED", "exit_code": code, "next_step": next_step}


def _uninstall_journal_path(repo: Path) -> Path:
    return repo / ".harness-setup" / "uninstall-journal.json"


def _resolve_uninstall_backup(repo: Path, raw: str) -> Path:
    if not raw:
        raise ValidationError("uninstall recovery journal is missing its backup path")
    candidate = Path(raw)
    candidate = candidate.resolve() if candidate.is_absolute() else (repo / candidate).resolve()
    backup_root = (repo / ".harness-backup").resolve()
    try:
        candidate.relative_to(backup_root)
    except ValueError as exc:
        raise ValidationError("uninstall recovery backup escapes .harness-backup") from exc
    if not candidate.is_dir():
        raise ValidationError("uninstall recovery backup is missing; refusing lifecycle mutation")
    return candidate


def _restore_git_exclude(repo: Path, journal: dict) -> None:
    path = _git_exclude_path(repo)
    encoded = journal.get("git_exclude_base64")
    if encoded is None:
        path.unlink(missing_ok=True)
        return
    try:
        payload = base64.b64decode(str(encoded), validate=True)
    except (ValueError, TypeError) as exc:
        raise ValidationError("uninstall recovery journal contains invalid Git exclude data") from exc
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(path, payload)


def recover_interrupted_uninstall(repo: Path) -> dict | None:
    """Finish a committed uninstall or restore the exact pre-uninstall harness state."""
    journal_path = _uninstall_journal_path(repo)
    if not journal_path.is_file():
        return None
    try:
        journal = read_json(journal_path)
    except Exception as exc:
        raise ValidationError(f"uninstall recovery journal is unreadable; refusing lifecycle mutation: {exc}") from exc
    if journal.get("schema_version") != 1:
        raise ValidationError("uninstall recovery journal has an unsupported schema")

    stage = str(journal.get("stage") or "")
    if stage == "UNINSTALLED":
        backup_root = repo / ".harness-backup"
        setup_root = repo / ".harness-setup"
        if backup_root.exists():
            shutil.rmtree(backup_root)
        if setup_root.exists():
            shutil.rmtree(setup_root)
        return {"status": "RECOVERED", "action": "completed_uninstall"}

    backup = _resolve_uninstall_backup(repo, str(journal.get("backup") or ""))
    before = journal.get("before")
    if not isinstance(before, dict):
        raise ValidationError("uninstall recovery journal is missing its file snapshot")
    git_config = journal.get("git_config")
    if not isinstance(git_config, dict):
        raise ValidationError("uninstall recovery journal is missing its Git configuration snapshot")

    if (backup / ".agents").is_dir():
        _safe_restore_from_backup(backup / ".agents", repo / ".agents")
    _restore_paths_from_backup(repo, backup, before)
    _restore_git_exclude(repo, journal)
    for key, value in git_config.items():
        _restore_git_config(repo, str(key), None if value is None else str(value))
    recovery_raw = str(journal.get("recovery") or "")
    if recovery_raw:
        recovery = (repo / recovery_raw).resolve()
        try:
            recovery.relative_to((repo / ".harness-recovery").resolve())
        except ValueError as exc:
            raise ValidationError("uninstall recovery path escapes .harness-recovery") from exc
        shutil.rmtree(recovery, ignore_errors=True)
        recovery_root = repo / ".harness-recovery"
        if recovery_root.is_dir() and not any(recovery_root.iterdir()):
            recovery_root.rmdir()
    shutil.rmtree(backup)
    journal_path.unlink(missing_ok=True)
    return {"status": "RECOVERED", "action": "restored_pre_uninstall_state"}


def _restore_adapters_after_interrupt(repo: Path, journal: dict) -> list[str]:
    """Put the managed files outside `.agents` back as they were before a killed update."""
    backup_raw = str(journal.get("backup") or "")
    if not backup_raw:
        return []
    backup = Path(backup_raw) if Path(backup_raw).is_absolute() else repo / backup_raw
    if not backup.is_dir():
        return []
    before = journal.get("adapters_before")
    if isinstance(before, dict):
        _rollback_adapters(repo, backup, before)
        return sorted(before)
    # Journals written before 1.1.8 carry no adapter snapshot: restore each managed file outside
    # `.agents` whose bytes differ from the ownership record while the backup copy matches it.
    restored: list[str] = []
    try:
        ownership = _read_ownership(repo)
    except Exception:
        return restored
    for entry in ownership.get("entries") or []:
        rel = str(entry.get("path") or "")
        want = entry.get("post_install_sha256")
        if not rel or not want or rel.startswith(".agents/"):
            continue
        source, target = backup / rel, repo / rel
        if _hash_or_none(target) != want and source.is_file() and _hash_or_none(source) == want:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            restored.append(rel)
    return restored


def recover_interrupted_update(repo: Path) -> dict | None:
    journal_path = repo / ".harness-setup" / "update-journal.json"
    if not journal_path.is_file():
        return None
    try:
        journal = read_json(journal_path)
    except Exception as exc:
        raise ValidationError(f"update recovery journal is unreadable; refusing lifecycle mutation: {exc}") from exc
    status = str(journal.get("status") or "")
    stage = str(journal.get("stage") or "")
    prev_dirs = sorted(repo.glob(".agents.previous-*"), key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    agents_dir = repo / ".agents"
    target_version = str(journal.get("to_version") or "")

    is_agents_complete = (
        agents_dir.is_dir()
        and (agents_dir / "VERSION").is_file()
        and (agents_dir / "scripts" / "_product.py").is_file()
        and (agents_dir / "rules" / "harness-rules.md").is_file()
    )
    if status == "COMPLETED" or stage == "COMPLETED":
        return None
    if not (repo / OWNERSHIP_RELATIVE).is_file():
        return None
    if (status == "ROLLED_BACK" or stage == "ROLLED_BACK") and is_agents_complete:
        return None

    if stage == "PREPARED" and is_agents_complete:
        journal["status"] = "ROLLED_BACK"
        journal["stage"] = "ROLLED_BACK"
        journal["recovered_at"] = utc_now()
        atomic_write_json(journal_path, journal)
        preserve_root = journal.get("preserve_root")
        if preserve_root:
            shutil.rmtree(repo / preserve_root, ignore_errors=True)
        return {"status": "RECOVERED", "action": "aborted_prepared_update"}

    forward_valid = False
    if stage == "OWNERSHIP_WRITTEN" and is_agents_complete:
        try:
            version_file = agents_dir / "VERSION"
            version_matches = version_file.read_text(encoding="utf-8").strip() == target_version
            if version_matches:
                own_data = _read_ownership(repo)
                if own_data.get("harness_version") == target_version:
                    journal_own_sha = journal.get("ownership_after_sha256")
                    if not journal_own_sha or own_data.get("ownership_sha256") == journal_own_sha:
                        forward_valid = True
                preserved = journal.get("preserved_active_task")
                if forward_valid and preserved and canonical_sha256(_state_snapshot(repo)) != preserved.get("state_sha256"):
                    forward_valid = False
        except Exception:
            forward_valid = False

    if forward_valid:
        journal["status"] = "COMPLETED"
        journal["stage"] = "COMPLETED"
        journal["recovered_at"] = utc_now()
        atomic_write_json(journal_path, journal)
        for p in prev_dirs:
            shutil.rmtree(p, ignore_errors=True)
        preserve_root = journal.get("preserve_root")
        if preserve_root:
            shutil.rmtree(repo / preserve_root, ignore_errors=True)
        return {"status": "RECOVERED", "action": "completed_new_engine"}
    old_target = None
    if journal.get("old_agents_path"):
        cand = repo / str(journal["old_agents_path"])
        if cand.is_dir():
            old_target = cand
    if not old_target and prev_dirs:
        old_target = prev_dirs[0]

    backup_raw = str(journal.get("backup") or "")
    if not old_target and backup_raw:
        backup_cand = (repo / backup_raw).resolve() if not Path(backup_raw).is_absolute() else Path(backup_raw)
        if (backup_cand / ".agents").is_dir():
            old_target = backup_cand / ".agents"

    if old_target:
        if agents_dir.exists():
            _sync_tree_in_place(old_target, agents_dir, keep=IN_PLACE_KEEP)
            if old_target.name.startswith(".agents.previous-"):
                _rmtree_robust(old_target, ignore_errors=True)
        elif old_target.name.startswith(".agents.previous-"):
            _safe_replace_dir(old_target, agents_dir, fallback_copy=True)
        else:
            _safe_restore_from_backup(old_target, agents_dir)
        journal["adapters_restored"] = _restore_adapters_after_interrupt(repo, journal)
        journal["status"] = "ROLLED_BACK"
        journal["stage"] = "ROLLED_BACK"
        journal["recovered_at"] = utc_now()
        atomic_write_json(journal_path, journal)
        for p in prev_dirs:
            if p != old_target:
                _rmtree_robust(p, ignore_errors=True)
        for pat in (".agents-stage-*", ".agents-prev-stage-*"):
            for leftover in repo.glob(pat):
                _rmtree_robust(leftover, ignore_errors=True)
        preserve_root = journal.get("preserve_root")
        if preserve_root:
            _rmtree_robust(repo / preserve_root, ignore_errors=True)
        return {"status": "RECOVERED", "action": "restored_previous_engine"}
    return None


def _looks_like_harness(agents: Path) -> bool:
    return any((agents / rel).exists() for rel in ("scripts/workflow.py", "state", "harness.py", "hooks.json"))


def _unmanaged_agents_message(agents: Path) -> str:
    """Refusal for an app that keeps its own files in .agents (for example .agents/skills)."""
    try:
        entries = sorted(item.name + ("/" if item.is_dir() else "") for item in agents.iterdir())
    except OSError:
        entries = []
    shown = ", ".join(entries[:10]) + (f" (+{len(entries) - 10} more)" if len(entries) > 10 else "")
    return (
        "target has a .agents directory that this harness did not install"
        + (f" (entries: {shown})" if shown else "")
        + ". The harness owns .agents entirely and will not merge into it. Nothing was changed. "
        "Move these entries out first (for example: git mv .agents/skills <new-location>), update anything "
        "that references them, commit, then rerun the install."
    )


def install(repo: Path, kit: Path) -> dict:
    repo = _validate_repo(repo)
    _assert_kit_outside_repo(repo, kit)
    with _LifecycleLock(repo / ".harness-setup/lifecycle"):
        return _install_locked(repo, kit)


def _install_locked(repo: Path, kit: Path) -> dict:
    recover_interrupted_uninstall(repo)
    recover_interrupted_update(repo)
    kit, version = _validate_kit(kit)
    if (repo / ".agents").exists() and not (repo / OWNERSHIP_RELATIVE).exists() and not _looks_like_harness(repo / ".agents"):
        raise ValidationError(_unmanaged_agents_message(repo / ".agents"))
    if (repo / ".agents").exists() or (repo / OWNERSHIP_RELATIVE).exists():
        raise ValidationError("target already contains a harness; uninstall it before the clean vNext install")
    answers = _load_answers(repo)
    git_config_before = {"core.hooksPath": _git_config_value(repo, "core.hooksPath")}
    with step_progress("1. Creating pre-install application snapshot"):
        app_before = _snapshot_app_files(repo)
        before = _snapshot_files(repo, _candidate_adapter_paths(repo))
        backup = _backup(repo, None, "install", _candidate_adapter_paths(repo))
    try:
        with step_progress("2. Installing harness engine files"):
            _install_engine(repo, kit, answers, init_context=True)
        with step_progress("3. Verifying application integrity"):
            allowed_adapters = set(before) | {p.relative_to(repo).as_posix() for p in _candidate_adapter_paths(repo)}
            _verify_app_snapshot(repo, app_before, allowed_adapters)
        with step_progress("4. Recording ownership manifest"):
            ownership = _write_ownership(
                repo, version=version, before=before, backup=backup, git_config_before=git_config_before,
            )
        with step_progress("5. Warming project graph & UI map caches"):
            graph_cache_warmed, graph_cache_warning = _warm_project_graph(repo)
            ui_map_bootstrap, ui_map_warning = _warm_ui_map(repo)
    except Exception:
        if (repo / ".agents").exists():
            shutil.rmtree(repo / ".agents", ignore_errors=True)
        _rollback_adapters(repo, backup, before)
        for key, value in git_config_before.items():
            _restore_git_config(repo, key, value)
        _managed_exclude(repo, remove=True)
        raise
    with step_progress("6. Capturing pre-existing unit-test failure baseline"):
        test_baseline = _capture_test_baseline(repo)
    result = {
        "status": "PASS",
        "action": "install",
        "version": version,
        "ownership": ownership,
        "backup": str(backup),
        "app_snapshot_verified": True,
        "graph_cache_warmed": graph_cache_warmed,
        "ui_map_bootstrap": ui_map_bootstrap,
        "test_baseline": test_baseline,
    }
    if not graph_cache_warmed and graph_cache_warning:
        result["graph_cache_warning"] = graph_cache_warning
    if ui_map_warning:
        result["ui_map_warning"] = ui_map_warning
    return result


def require_update_idle(repo: Path, *, preserve_active_task: str | None = None, source_stopped: bool = False) -> dict | None:
    """Stateless v2 updates do not lock on v1 active task plans."""
    _ = (repo, preserve_active_task, source_stopped)
    return None


def _state_snapshot(repo: Path) -> dict[str, str]:
    state = repo / ".agents/state"
    records = {}
    if not state.is_dir():
        return records
    ignored = {
        ".write.lock",
        "audit_log.jsonl",
        "hook-conversations.json",
        "hook-state.json",
        "hook_selftest.json",
        "hook_selftest.running.json",
        "update_cache.json",
    }
    for path in state.rglob("*"):
        if path.is_symlink():
            raise ValidationError("active-task state contains a symlink; update refused")
        rel_parts = path.relative_to(state).parts
        if "cache" in rel_parts:
            continue
        if (
            path.is_file()
            and path.name not in ignored
            and not path.name.startswith(".audit-")
            and not path.name.endswith(".tmp")
        ):
            records[path.relative_to(state).as_posix()] = sha256_file(path)
    return records


def update(repo: Path, kit: Path, answers: dict | None = None, *, discard_local_edits: bool = False,
           preserve_active_task: str | None = None, source_stopped: bool = False) -> dict:
    """Update installed harness engine in-place with rollback safety."""
    _ = (preserve_active_task, source_stopped)
    repo = _validate_repo(repo)
    _assert_kit_outside_repo(repo, kit)
    with _LifecycleLock(repo / ".harness-setup/lifecycle"):
        recover_interrupted_uninstall(repo)
        recover_interrupted_update(repo)
        require_update_idle(repo, preserve_active_task=preserve_active_task, source_stopped=source_stopped)
        return _update_locked(repo, kit, answers, discard_local_edits=discard_local_edits)


def _update_locked(repo: Path, kit: Path, answers: dict | None = None, *, discard_local_edits: bool = False,
                   active_task: dict | None = None, state_before: dict | None = None) -> dict:
    repo = _validate_repo(repo)
    _assert_kit_outside_repo(repo, kit)
    answers = dict(answers or {})
    recover_interrupted_uninstall(repo)
    recover_interrupted_update(repo)
    if not active_task:
        require_update_idle(repo)
    kit, target_version = _validate_kit(kit)
    ownership = _read_ownership(repo)
    git_config_transaction_before = {"core.hooksPath": _git_config_value(repo, "core.hooksPath")}
    current_version = str(ownership.get("harness_version") or "")
    if _version_tuple(current_version)[0] != ARCHITECTURE_MAJOR:
        raise ValidationError("legacy in-place migration is unsupported; perform a clean reinstall")
    if _version_tuple(target_version) < _version_tuple(current_version):
        raise ValidationError("downgrade refused: compatible downgrade metadata is unavailable")
    conflicts = managed_file_conflicts(repo, ownership, answers)
    # Only files under .agents/ can be discarded: update replaces that directory wholesale and the
    # pre-update backup copies it whole. Adapter files outside it may hold the app's own text.
    blocking = [rel for rel in conflicts if not (discard_local_edits and rel.startswith(DISCARDABLE_PREFIX))]
    if blocking:
        raise ValidationError(_conflict_refusal_message(conflicts, discard_requested=discard_local_edits))
    discarded = list(conflicts)
    loaded_answers = _load_answers(repo)
    if answers:
        loaded_answers.update(answers)
    answers = loaded_answers
    if active_task:
        answers["update_context_mode"] = "preserve"
    with step_progress("1. Creating pre-update snapshot & backup"):
        app_before = _snapshot_app_files(repo)
        before = _snapshot_files(repo, _candidate_adapter_paths(repo))
        backup = _backup(repo, ownership, "update", _candidate_adapter_paths(repo))
        preserve_root = repo / ".harness-recovery" / f"preserve-{uuid.uuid4().hex}"
        preserved = _copy_preserved(repo, preserve_root, refresh_defaults=True)
        user_added_agents = _user_added_agents_files(repo, kit, ownership)
        for rel_user in user_added_agents:
            src_u = repo / rel_user
            if src_u.is_file():
                dst_u = preserve_root / rel_user
                dst_u.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_u, dst_u)
                if rel_user not in preserved:
                    preserved.append(rel_user)
        legacy_migrated = [
            rel for rel in preserved
            if rel.startswith(".agents/project-context/legacy-overrides/")
        ]
        old_agents = repo / f".agents.previous-{uuid.uuid4().hex}"
        journal = {
            "schema_version": 1,
            "transaction_id": uuid.uuid4().hex,
            "status": "PREPARED",
            "stage": "PREPARED",
            "from_version": current_version,
            "to_version": target_version,
            "old_agents_path": str(old_agents.relative_to(repo).as_posix()),
            "preserve_root": str(preserve_root.relative_to(repo).as_posix()),
            "backup": str(backup),
            "ownership_before_sha256": ownership.get("ownership_sha256"),
            "ownership_after_sha256": None,
            "legacy_reference_migrated": legacy_migrated,
            "adapters_before": before,
            "started_at": utc_now(),
        }
        if active_task:
            journal["preserved_active_task"] = {"task_id": active_task["task_id"],
                                                "plan_sha256": active_task["plan_sha256"],
                                                "state_sha256": canonical_sha256(state_before),
                                                "source_stopped": True}
        journal_path = repo / ".harness-setup" / "update-journal.json"
        atomic_write_json(journal_path, journal)

    def _set_stage(st: str) -> None:
        journal["stage"] = st
        journal["updated_at"] = utc_now()
        atomic_write_json(journal_path, journal)

    try:
        with step_progress("2. Installing updated harness engine"):
            # Copy the engine files (excluding state/cache) as the rollback source; `.agents/` itself
            # is updated in place so open IDE sessions keep the directories they watch.
            old_agents_tmp = repo / f".agents-prev-stage-{uuid.uuid4().hex}"
            try:
                shutil.copytree(
                    repo / ".agents",
                    old_agents_tmp,
                    symlinks=True,
                    ignore=lambda _d, names: {
                        n for n in names if n in {"state", "cache", "__pycache__"} or n.endswith((".pyc", ".pyo"))
                    },
                )
                _safe_replace_dir(old_agents_tmp, old_agents, fallback_copy=True)
            finally:
                shutil.rmtree(old_agents_tmp, ignore_errors=True)
            _set_stage("OLD_ENGINE_MOVED")

            _install_engine(repo, kit, answers, init_context=False, in_place=True)
            atomic_write_bytes(repo / ".agents" / "VERSION", f"{current_version}\n".encode("utf-8"))
            _set_stage("NEW_ENGINE_INSTALLED")

            # Live state was never rewritten by the in-place install.
            _set_stage("STATE_RESTORED")

            _restore_preserved(repo, preserve_root, preserved)

            mode = str(answers.get("update_context_mode") or "preserve").lower()
            if mode not in {"preserve", "refresh", "auto"}:
                mode = "preserve"

            if mode == "preserve":
                facts_file = repo / ".agents" / "project-context" / "project-facts.json"
                if not facts_file.is_file():
                    raise ValidationError("CONTEXT_REFRESH_REQUIRED: missing project-facts.json")
                try:
                    facts = read_json(facts_file)
                    if facts.get("schema_version") not in (1, 2):
                        raise ValidationError("CONTEXT_REFRESH_REQUIRED: incompatible project-facts.json schema")
                except Exception as exc:
                    raise ValidationError(f"CONTEXT_REFRESH_REQUIRED: {exc}")
            elif mode in ("refresh", "auto"):
                from project_context import extract_consistent_project_context, render_project_context, write_project_context
                fresh_facts = extract_consistent_project_context(repo, in_memory_graph=True)
                fresh_views = render_project_context(fresh_facts)
                write_project_context(repo, fresh_facts, fresh_views)
                from architecture_policy import read_architecture_policy, compute_policy_hash, write_architecture_policy
                curr_pol = read_architecture_policy(repo)
                if curr_pol:
                    pref_family = curr_pol.get("preferred_new_code_family") or curr_pol.get("default_family")
                    if pref_family and pref_family != "none":
                        arch_obj = fresh_facts.get("facts", {}).get("architecture") or fresh_facts.get("architecture") or {}
                        existing_fam_ids = {f.get("id") for f in arch_obj.get("families") or []}
                        if pref_family not in existing_fam_ids:
                            curr_pol["status"] = "ARCHITECTURE_DECISION_REQUIRED"
                            curr_pol["decision_reason"] = f"previously preferred family '{pref_family}' is no longer detected after refresh"
                            curr_pol["policy_sha256"] = compute_policy_hash(curr_pol)
                            write_architecture_policy(repo, curr_pol, overwrite=True)
            _set_stage("CONTEXT_RESTORED")
            if state_before is not None and _state_snapshot(repo) != state_before:
                raise ValidationError("active-task state was not preserved exactly; rolling back update")

        with step_progress("3. Verifying application integrity"):
            allowed_adapters = set(before) | {p.relative_to(repo).as_posix() for p in _candidate_adapter_paths(repo)}
            _verify_app_snapshot(repo, app_before, allowed_adapters)
            _set_stage("APP_SNAPSHOT_VERIFIED")

        with step_progress("4. Updating ownership manifest"):
            atomic_write_bytes(repo / ".agents" / "VERSION", (kit / "agents" / "VERSION").read_bytes())
            retained_backup = backup if discarded else None
            new_ownership = _write_ownership(
                repo,
                version=target_version,
                before=before,
                backup=retained_backup,
                previous=ownership,
                exclude_rels=set(user_added_agents),
            )
            journal["ownership_after_sha256"] = new_ownership.get("ownership_sha256")
            _set_stage("OWNERSHIP_WRITTEN")

        with step_progress("5. Warming project graph & UI map caches"):
            graph_cache_warmed, graph_cache_warning = _warm_project_graph(repo)
            ui_map_bootstrap, ui_map_warning = _warm_ui_map(repo)
            if state_before is not None and _state_snapshot(repo) != state_before:
                raise ValidationError("active-task state changed during update; rolling back")
            journal["status"] = "COMPLETED"
            _set_stage("COMPLETED")
            journal["completed_at"] = utc_now()
            atomic_write_json(journal_path, journal)
            shutil.rmtree(old_agents, ignore_errors=True)
            _prune_update_backups(repo, new_ownership, keep_backup=retained_backup)
    except Exception:
        if old_agents.exists():
            # Restore the old engine into the same directories while keeping state/cache untouched.
            _sync_tree_in_place(old_agents, repo / ".agents", keep=IN_PLACE_KEEP)
            shutil.rmtree(old_agents, ignore_errors=True)
        elif backup and (backup / ".agents").is_dir() and not (repo / ".agents" / "VERSION").is_file():
            _safe_restore_from_backup(backup / ".agents", repo / ".agents")
        _rollback_adapters(repo, backup, before)
        for key, value in git_config_transaction_before.items():
            _restore_git_config(repo, key, value)
        atomic_write_json(repo / OWNERSHIP_RELATIVE, ownership)
        journal["status"] = "ROLLED_BACK"
        journal["stage"] = "ROLLED_BACK"
        journal["rolled_back_at"] = utc_now()
        atomic_write_json(journal_path, journal)
        raise
    finally:
        shutil.rmtree(preserve_root, ignore_errors=True)
    if legacy_migrated:
        print("[MIGRATE] Preserved legacy reference customizations in .agents/project-context/legacy-overrides/: " + ", ".join(Path(m).name for m in legacy_migrated))
    if discarded:
        # stderr keeps `lifecycle.py update --json` stdout parseable.
        print(f"[DISCARD] Replaced {len(discarded)} locally edited file(s) with the release copies; the edited copies are kept in {backup}:", file=sys.stderr)
        for rel in discarded:
            print(f"  - {rel}", file=sys.stderr)
    result = {
        "status": "PASS",
        "action": "update",
        "from_version": current_version,
        "version": target_version,
        "ownership": new_ownership,
        "backup": str(retained_backup) if retained_backup else None,
        "app_snapshot_verified": True,
        "legacy_reference_migrated": legacy_migrated,
        "graph_cache_warmed": graph_cache_warmed,
        "ui_map_bootstrap": ui_map_bootstrap,
    }
    if discarded:
        result["discarded_local_edits"] = discarded
    if active_task:
        result["preserved_active_task"] = journal["preserved_active_task"]
        # Open chats keep the subagent and rule definitions they loaded; a reload picks up the new engine.
        result["reload_ide_required"] = True
        print(
            f"[NEXT] Task '{active_task['task_id']}' was preserved. Before continuing it, reload the IDE window "
            "(Antigravity: Developer: Reload Window) or open a new chat, then ask it to continue the task; "
            "a chat opened before the update may report its reviewer subagents as not found.",
            file=sys.stderr,
        )
    if not graph_cache_warmed and graph_cache_warning:
        result["graph_cache_warning"] = graph_cache_warning
    if ui_map_warning:
        result["ui_map_warning"] = ui_map_warning
    return result


def replace_legacy(repo: Path, kit: Path) -> dict:
    """Atomically replace a pre-v1 engine in one process with rollback."""
    repo = _validate_repo(repo)
    _assert_kit_outside_repo(repo, kit)
    with _LifecycleLock(repo / ".harness-setup/lifecycle"):
        return _replace_legacy_locked(repo, kit)


def _replace_legacy_locked(repo: Path, kit: Path) -> dict:
    recover_interrupted_uninstall(repo)
    recover_interrupted_update(repo)
    kit, target_version = _validate_kit(kit)
    if not (repo / ".agents").is_dir():
        raise ValidationError("legacy replacement requires an existing .agents directory")
    if (repo / OWNERSHIP_RELATIVE).exists():
        raise ValidationError("managed v1 installations must use same-major update, not legacy replacement")
    answers = _load_answers(repo)
    git_config_before = {"core.hooksPath": _git_config_value(repo, "core.hooksPath")}
    with step_progress("1. Creating pre-replacement snapshot & backup"):
        app_before = _snapshot_app_files(repo)
        adapters = _candidate_adapter_paths(repo)
        before = _snapshot_files(repo, adapters)
        backup = _backup(repo, None, "replace-legacy", adapters)
        preserve_root = repo / ".harness-recovery" / f"legacy-preserve-{uuid.uuid4().hex}"
        preserved = _legacy_preserved_paths(kit, _copy_preserved(repo, preserve_root))
        user_legacy_custom: list[str] = []
        v1_legacy_rules = {"conflict-and-recovery.md", "pm-and-context-bridge.md"}
        for rel_u in _user_added_agents_files(repo, kit, None):
            parts_u = Path(rel_u).parts  # ('.agents', top, ...)
            if len(parts_u) < 2:
                continue
            top_u = parts_u[1]
            if top_u in {"scripts", "harness_shared", "tool-adapters"}:
                continue
            if top_u == "rules" and len(parts_u) == 3 and parts_u[2] in v1_legacy_rules:
                continue
            if top_u == "skills" and len(parts_u) >= 3 and parts_u[2] in {
                "android-harness", "brainstorming", "deliver", "efficient-context",
                "git-pr-automator", "new-feature", "pm-tracker", "systematic-debugging",
                "test-driven-development", "web-relay",
            }:
                continue
            if top_u not in {"workflows", "rules", "skills"}:
                continue
            src_u = repo / rel_u
            if src_u.is_file():
                dst_u = preserve_root / rel_u
                dst_u.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_u, dst_u)
                user_legacy_custom.append(rel_u)
                if rel_u not in preserved:
                    preserved.append(rel_u)
        old_agents = repo / f".agents.previous-{uuid.uuid4().hex}"
        has_prior_facts = (repo / ".agents" / "project-context" / "project-facts.json").is_file()
    try:
        with step_progress("2. Installing replacement harness engine"):
            _safe_replace_dir(repo / ".agents", old_agents, fallback_copy=True)
            _install_engine(repo, kit, answers, init_context=(not has_prior_facts))
            _restore_preserved(repo, preserve_root, preserved)
        with step_progress("3. Verifying application integrity"):
            allowed_adapters = set(before) | {p.relative_to(repo).as_posix() for p in adapters}
            _verify_app_snapshot(repo, app_before, allowed_adapters)
        with step_progress("4. Recording ownership manifest"):
            ownership_before = dict(before)
            v1_own_file = repo / ".harness-setup" / "ownership-v1.json"
            if v1_own_file.is_file():
                try:
                    v1_data = read_json(v1_own_file)
                    for v1_ent in v1_data.get("entries") or []:
                        if isinstance(v1_ent, dict):
                            v1_rel = str(v1_ent.get("path") or "")
                            if v1_rel in ownership_before and v1_ent.get("pre_install_sha256") is None:
                                ownership_before[v1_rel] = None
                except (OSError, ValueError, ValidationError):
                    pass
            ownership = _write_ownership(
                repo, version=target_version, before=ownership_before, backup=backup, git_config_before=git_config_before,
                exclude_rels=set(user_legacy_custom),
            )
            v1_own_file.unlink(missing_ok=True)
            _managed_exclude(repo, ownership=ownership)
        with step_progress("5. Warming project graph & UI map caches"):
            graph_cache_warmed, graph_cache_warning = _warm_project_graph(repo)
            ui_map_bootstrap, ui_map_warning = _warm_ui_map(repo)
            shutil.rmtree(old_agents, ignore_errors=True)
    except Exception:
        if old_agents.exists():
            # Restore the old engine and state into the same directories (see _sync_tree_in_place).
            _sync_tree_in_place(old_agents, repo / ".agents")
            shutil.rmtree(old_agents, ignore_errors=True)
        elif backup and (backup / ".agents").is_dir() and not (repo / ".agents" / "VERSION").is_file():
            _safe_restore_from_backup(backup / ".agents", repo / ".agents")
        _rollback_adapters(repo, backup, before)
        for key, value in git_config_before.items():
            _restore_git_config(repo, key, value)
        _managed_exclude(repo, remove=True)
        (repo / OWNERSHIP_RELATIVE).unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(preserve_root, ignore_errors=True)
    result = {
        "status": "PASS",
        "action": "replace-legacy",
        "version": target_version,
        "ownership": ownership,
        "backup": str(backup),
        "preserved": preserved,
        "app_snapshot_verified": True,
        "graph_cache_warmed": graph_cache_warmed,
        "ui_map_bootstrap": ui_map_bootstrap,
    }
    if not graph_cache_warmed and graph_cache_warning:
        result["graph_cache_warning"] = graph_cache_warning
    if ui_map_warning:
        result["ui_map_warning"] = ui_map_warning
    return result


def uninstall(repo: Path, *, apply: bool = False, legacy: bool = False) -> dict:
    repo = _validate_repo(repo)
    recovered_uninstall = recover_interrupted_uninstall(repo)
    if recovered_uninstall and recovered_uninstall.get("action") == "completed_uninstall":
        return {
            "status": "PASS", "action": "uninstall", "removed": [], "preserved": [],
            "backup": None, "recovery": None, "recovered": True,
        }
    recover_interrupted_update(repo)
    ownership = None
    try:
        ownership = _read_ownership(repo)
    except ValidationError:
        if not legacy:
            raise
    paths = [str(entry.get("path") or "") for entry in (ownership or {}).get("entries") or []]
    if legacy:
        generated = []
        for path in _candidate_adapter_paths(repo):
            try:
                head = path.read_text(encoding="utf-8", errors="replace")[:8192].lower()
            except OSError:
                continue
            if (
                "managed-by: android-harness-kit" in head
                or "managed-by: android-agent-harness" in head
                or "begin android-harness managed block" in head
                or "android agent harness" in head
            ):
                generated.append(path.relative_to(repo).as_posix())
        paths = [".agents", *generated]
    preview = sorted(set(path for path in paths if path))
    if not apply:
        actions = [
            {
                "path": rel,
                "action": "restore" if next(
                    (entry.get("pre_install_sha256") for entry in (ownership or {}).get("entries") or [] if entry.get("path") == rel),
                    None,
                ) else "remove",
            }
            for rel in preview
        ]
        actions.extend([
            {"path": ".harness-setup", "action": "remove-owned-state"},
            {"path": ".harness-backup", "action": "remove-owned-backups"},
        ])
        return {"status": "DRY_RUN", "action": "uninstall", "paths": preview, "actions": actions, "legacy": legacy}
    removed: list[str] = []
    preserved: list[str] = []
    recovery = repo / ".harness-recovery" / f"uninstall-{uuid.uuid4().hex}"
    with _LifecycleLock(repo / ".harness-setup/lifecycle"):
        adapters = _candidate_adapter_paths(repo)
        transaction_paths = [*adapters, repo / OWNERSHIP_RELATIVE, repo / ".harness-setup" / "answers.json"]
        before = _snapshot_files(repo, transaction_paths)
        backup = _backup(repo, ownership, "uninstall", transaction_paths)
        git_keys = {"core.hooksPath", *(((ownership or {}).get("git_config") or {}).keys())}
        git_config_current = {str(key): _git_config_value(repo, str(key)) for key in sorted(git_keys)}
        exclude_path = _git_exclude_path(repo)
        exclude_bytes = exclude_path.read_bytes() if exclude_path.is_file() else None
        journal = {
            "schema_version": 1,
            "transaction_id": uuid.uuid4().hex,
            "status": "PREPARED",
            "stage": "PREPARED",
            "backup": str(backup.relative_to(repo).as_posix()),
            "recovery": str(recovery.relative_to(repo).as_posix()),
            "before": before,
            "git_config": git_config_current,
            "git_exclude_base64": base64.b64encode(exclude_bytes).decode("ascii") if exclude_bytes is not None else None,
            "started_at": utc_now(),
        }
        journal_path = _uninstall_journal_path(repo)
        atomic_write_json(journal_path, journal)
        try:
            if legacy:
                if (repo / ".agents").is_dir():
                    shutil.copytree(repo / ".agents", recovery / ".agents", dirs_exist_ok=True)
                    _rmtree_robust(repo / ".agents")
                    removed.append(".agents")
                from install_tool_adapters import strip_managed_block

                for rel in preview:
                    if rel == ".agents":
                        continue
                    path = repo / rel
                    if not path.is_file():
                        continue
                    rec_target = recovery / rel
                    rec_target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(path, rec_target)
                    preserved.append(rel)
                    stripped = strip_managed_block(path.read_text(encoding="utf-8", errors="replace"))
                    if stripped.strip():
                        atomic_write_bytes(path, stripped.encode("utf-8"))
                    else:
                        path.unlink()
                    removed.append(rel)
            else:
                owned_set = {str(entry.get("path") or "") for entry in (ownership or {}).get("entries") or []}
                extra_preserve: list[str] = []
                for pattern in PRESERVE_GLOBS:
                    for src_p in repo.glob(pattern):
                        if src_p.is_file() and not src_p.is_symlink():
                            rel_p = src_p.relative_to(repo).as_posix()
                            if rel_p not in owned_set and rel_p not in extra_preserve:
                                extra_preserve.append(rel_p)
                for rel_u in _user_added_agents_files(repo, None, ownership):
                    if rel_u not in extra_preserve:
                        extra_preserve.append(rel_u)
                baseline_f = repo / ".agents" / "state" / "baseline.json"
                if baseline_f.is_file() and not baseline_f.is_symlink():
                    extra_preserve.append(".agents/state/baseline.json")
                for rel_p in sorted(set(extra_preserve)):
                    src_p = repo / rel_p
                    if src_p.is_file():
                        dst_p = recovery / rel_p
                        dst_p.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(src_p, dst_p)
                        preserved.append(rel_p)

                for entry in sorted((ownership or {}).get("entries") or [], key=lambda item: len(str(item.get("path") or "")), reverse=True):
                    rel = str(entry.get("path") or "")
                    path = repo / rel
                    original_hash = entry.get("pre_install_sha256")
                    post_hash = entry.get("post_install_sha256")
                    if not path.is_file() and not (original_hash and post_hash is None):
                        continue
                    modified = _hash_or_none(path) != post_hash
                    if modified:
                        target = recovery / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(path, target)
                        if rel not in preserved:
                            preserved.append(rel)
                    install_backup_raw = str((ownership or {}).get("install_backup") or "")
                    backup_root = (repo / install_backup_raw).resolve() if install_backup_raw and not Path(install_backup_raw).is_absolute() else Path(install_backup_raw)
                    original = backup_root / rel if install_backup_raw else None
                    if original_hash and original and original.is_file():
                        path.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(original, path)
                    else:
                        try:
                            path.unlink(missing_ok=True)
                        except PermissionError:
                            os.chmod(path, stat.S_IWRITE | stat.S_IRUSR)
                            path.unlink(missing_ok=True)
                    removed.append(rel)
                agents = repo / ".agents"
                if agents.is_dir():
                    _rmtree_robust(agents)
            answers_f = repo / ".harness-setup" / "answers.json"
            if (preserved or legacy) and answers_f.is_file():
                ans_dst = recovery / ".harness-setup" / "answers.json"
                ans_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(answers_f, ans_dst)
                if ".harness-setup/answers.json" not in preserved:
                    preserved.append(".harness-setup/answers.json")
            _managed_exclude(repo, remove=True)
            uninstall_pre_commit_hook(repo)
            for key, values in ((ownership or {}).get("git_config") or {}).items():
                if isinstance(values, dict):
                    _restore_git_config(repo, str(key), values.get("before"))
            (repo / OWNERSHIP_RELATIVE).unlink(missing_ok=True)
            (repo / ".harness-setup" / "update-journal.json").unlink(missing_ok=True)
            journal["status"] = "COMPLETED"
            journal["stage"] = "UNINSTALLED"
            journal["completed_at"] = utc_now()
            atomic_write_json(journal_path, journal)
        except Exception:
            recover_interrupted_uninstall(repo)
            raise

    _rmtree_robust(repo / ".harness-backup", ignore_errors=True)
    _rmtree_robust(repo / ".harness-setup", ignore_errors=True)
    if not preserved and not legacy:
        _rmtree_robust(recovery, ignore_errors=True)
        recovery_root = repo / ".harness-recovery"
        if recovery_root.is_dir() and not any(recovery_root.iterdir()):
            recovery_root.rmdir()
    return {"status": "PASS", "action": "uninstall", "removed": removed, "preserved": preserved, "backup": None, "recovery": str(recovery) if preserved or legacy else None}


def _pre_commit_hook_path(repo: Path) -> Path | None:
    try:
        raw = subprocess_git(repo, "rev-parse", "--git-path", "hooks/pre-commit")
    except Exception:
        return None
    if not raw:
        return None
    p = Path(raw)
    return p if p.is_absolute() else (repo / p).resolve()


_PRE_COMMIT_MARKER = "# managed-by: android-agent-harness"


def pre_commit_status(repo: Path) -> dict:
    hook = _pre_commit_hook_path(repo.resolve())
    if hook is None:
        return {"ok": True, "status": "no_git", "installed": False, "managed": False, "path": None, "message": "not a git repository"}
    if not hook.exists():
        return {"ok": True, "status": "missing", "installed": False, "managed": False, "path": str(hook), "message": "pre-commit hook not installed"}
    content = hook.read_text(encoding="utf-8", errors="replace")
    managed = _PRE_COMMIT_MARKER in content
    return {
        "ok": True,
        "status": "installed" if managed else "custom",
        "installed": True,
        "managed": managed,
        "path": str(hook),
        "message": f"managed pre-commit hook at {hook}" if managed else f"custom user pre-commit hook present at {hook}",
    }


def install_pre_commit_hook(repo: Path, *, force: bool = False) -> dict:
    import shlex
    from harness_shared.commands import configured_python_command, split_command

    root = repo.resolve()
    hook = _pre_commit_hook_path(root)
    if hook is None:
        return {"ok": False, "status": "no_git", "path": None, "message": "repository has no .git directory"}
    try:
        hook_res = hook.resolve()
        if hook_res.is_relative_to(root) and not hook_res.is_relative_to(root / ".git") and not force:
            return {
                "ok": False,
                "status": "worktree_hooks_path",
                "path": str(hook),
                "message": f"git core.hooksPath resolves inside the working tree ({hook}); refusing to write a machine-local hook into a tracked directory without --force",
            }
    except (OSError, ValueError):
        pass
    if hook.exists():
        existing = hook.read_text(encoding="utf-8", errors="replace")
        if _PRE_COMMIT_MARKER not in existing and not force:
            return {
                "ok": False,
                "status": "conflict",
                "path": str(hook),
                "message": f"existing custom pre-commit hook at {hook}; pass --force to overwrite",
            }
    py_cmd = configured_python_command(None) or "python"
    try:
        py_parts = split_command(py_cmd)
    except ValueError:
        py_parts = [py_cmd]
    if py_parts:
        py_parts[0] = py_parts[0].replace("\\", "/")
    posix_py = " ".join(shlex.quote(tok) for tok in py_parts) if py_parts else "python"
    body = (
        "#!/usr/bin/env sh\n"
        f"{_PRE_COMMIT_MARKER}\n"
        "set -e\n"
        f"exec {posix_py} .agents/harness.py check --staged\n"
    )
    hook.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_bytes(hook, body.encode("utf-8"))
    try:
        import stat as _stat
        hook.chmod(hook.stat().st_mode | _stat.S_IXUSR | _stat.S_IXGRP | _stat.S_IXOTH)
    except OSError:
        pass
    return {"ok": True, "status": "installed", "path": str(hook), "message": f"installed managed pre-commit hook at {hook}"}


def uninstall_pre_commit_hook(repo: Path) -> dict:
    hook = _pre_commit_hook_path(repo.resolve())
    if hook is None or not hook.exists():
        return {"ok": True, "status": "missing", "path": str(hook) if hook else None, "message": "pre-commit hook not installed"}
    content = hook.read_text(encoding="utf-8", errors="replace")
    if _PRE_COMMIT_MARKER not in content:
        return {"ok": True, "status": "preserved_custom", "path": str(hook), "message": f"preserved non-harness pre-commit hook at {hook}"}
    hook.unlink(missing_ok=True)
    return {"ok": True, "status": "uninstalled", "path": str(hook), "message": f"removed managed pre-commit hook at {hook}"}


def main(argv: list[str] | None = None) -> int:
    enable_line_buffered_stdio()
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("install", "update", "replace-legacy"):
        command = sub.add_parser(name)
        command.add_argument("--repo", required=True)
        command.add_argument("--kit", required=True)
        if name == "update":
            command.add_argument("--preserve-active-task", metavar="TASK_ID", help="Accepted for CLI compatibility (no-op in v2).")
            command.add_argument("--source-stopped", action="store_true", help="Accepted for CLI compatibility (no-op in v2).")
            command.add_argument(
                "--discard-local-edits",
                action="store_true",
                help="Replace locally edited managed files under .agents/ with the release copies (kept in the pre-update backup).",
            )
    command = sub.add_parser("recover-interrupted-update")
    command.add_argument("--repo", required=True)
    command = sub.add_parser("uninstall")
    command.add_argument("--repo", required=True)
    command.add_argument("--apply", action="store_true")
    command.add_argument("--legacy", action="store_true")
    command = sub.add_parser("pre-commit")
    command.add_argument("--repo", required=True)
    mode = command.add_mutually_exclusive_group()
    mode.add_argument("--install", action="store_true")
    mode.add_argument("--uninstall", action="store_true")
    mode.add_argument("--status", action="store_true")
    command.add_argument("--force", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "install":
            result = install(Path(args.repo), Path(args.kit))
        elif args.action == "update":
            result = update(Path(args.repo), Path(args.kit), discard_local_edits=args.discard_local_edits,
                            preserve_active_task=args.preserve_active_task, source_stopped=args.source_stopped)
        elif args.action == "replace-legacy":
            result = replace_legacy(Path(args.repo), Path(args.kit))
        elif args.action == "recover-interrupted-update":
            with _LifecycleLock(Path(args.repo) / ".harness-setup/lifecycle"):
                result = recover_interrupted_update(Path(args.repo)) or {"status": "PASS", "action": "recover-interrupted-update", "recovered": False}
        elif args.action == "pre-commit":
            if getattr(args, "install", False):
                res = install_pre_commit_hook(Path(args.repo), force=getattr(args, "force", False))
            elif getattr(args, "uninstall", False):
                res = uninstall_pre_commit_hook(Path(args.repo))
            else:
                res = pre_commit_status(Path(args.repo))
            if args.json:
                print(json.dumps(res, ensure_ascii=False, indent=2))
            else:
                print(f"[{'+' if res.get('ok', True) else '!'}] {res.get('message', res.get('status'))}")
            return 0 if res.get("ok", True) else 1
        else:
            result = uninstall(Path(args.repo), apply=args.apply, legacy=args.legacy)
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif result.get("status") == "DRY_RUN":
            print(f"[DRY_RUN] {result['action']}")
            for item in result.get("actions") or []:
                print(f"  - {item['action']}: {item['path']}")
        else:
            print(f"[{result['status']}] {result['action']}")
        return 0
    except (HarnessError, OSError, RuntimeError, shutil.Error) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
