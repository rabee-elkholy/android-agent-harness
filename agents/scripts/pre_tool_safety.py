#!/usr/bin/env python3
"""Stateless, zero-lock, zero-sleep PreToolUse security guard for Android Agent Harness v2.

Evaluates mutating file tools, shell commands, external MCP calls, browser/URL tools,
and image-generation inputs with fail-closed BaseException handling (#2136).
Never maintains state files, file locks, backoff timers, or anti-burst sleeps.
"""
from __future__ import annotations

import json
import os
import posixpath
import re
import shlex
import sys
import tempfile
from pathlib import Path
from typing import Any

# Android / KMP / Harness workspace markers for plugin non-Android pass-through.
WORKSPACE_MARKERS = (
    ".agents",
    "settings.gradle",
    "settings.gradle.kts",
    "build.gradle",
    "build.gradle.kts",
    "gradlew",
    "gradlew.bat",
)

FILE_WRITE_TOOLS = {
    "write_to_file",
    "replace_file_content",
    "multi_replace_file_content",
    "apply_patch",
    "edit_file",
    "edit",
    "multiedit",
    "create_file",
    "write_file",
    "str_replace_editor",
}

FILE_DELETE_MOVE_TOOLS = {
    "delete_file",
    "remove_file",
    "unlink_file",
    "move_file",
    "rename_file",
}

SHELL_TOOLS = {
    "run_command",
    "shell",
    "execute_command",
    "bash",
    "terminal",
    "run_shell_command",
}

FILE_READ_TOOLS = {
    "read_file",
    "view_file",
    "view_file_outline",
    "view_code_item",
    "read_resource",
}

BROWSER_URL_IMAGE_TOOLS = {
    "open_browser_url",
    "read_url_content",
    "generate_image",
    "fetch_url",
    "web_fetch",
}

DESTRUCTIVE_MCP_VERB_RE = re.compile(
    r"(?:^|[_:\-])(delete|destroy|drop|purge|wipe|truncate|deploy|publish|revoke|uninstall|force_push|merge_pull_request)(?:$|[_:\-])",
    re.IGNORECASE,
)

# High-confidence live secret patterns (intentionally avoids placeholder noise).
SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("PEM private key header", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP |ENCRYPTED )?PRIVATE KEY-----")),
    ("AWS Access Key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("Google / Firebase API key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
    ("GitHub personal access token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{36,}|github_pat_[A-Za-z0-9_]{22,})\b")),
    ("Slack API token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("Stripe live secret key", re.compile(r"\b(?:sk|rk)_live_[0-9A-Za-z]{20,}\b")),
    ("Linear API key", re.compile(r"\blin_api_[0-9A-Za-z]{30,}\b")),
    (
        "Database URI with embedded credentials",
        re.compile(
            r"\b(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis|rediss)://[^/\s:@\"']+:([^/\s@\"'$<{]{4,})@[^/\s\"']+"
        ),
    ),
    (
        "Hardcoded Android signing/keystore password",
        re.compile(
            r"""\b(?:storePassword|keyPassword|STORE_PASSWORD|KEY_PASSWORD)\b\s*[:=]\s*["']([^"'\s${}]{6,})["']"""
        ),
    ),
)

PLACEHOLDER_TOKENS = (
    "example",
    "placeholder",
    "changeme",
    "change_me",
    "your_",
    "dummy",
    "sample",
    "test_password",
    "testpass",
    "fake_",
    "mock_",
    "redacted",
    "xxxx",
    "****",
)

PROTECTED_EXACT_OR_PREFIXES = (
    ".git/",
    ".agents/",
    ".harness-setup/",
    ".gemini/settings.json",
    ".claude/settings.json",
    ".claude/settings.local.json",
    ".codex/hooks.json",
)

PROTECTED_SHELL_PATH_RE = re.compile(
    r"(?:^|[/\\])(?:\.agents/(?:scripts|hooks\.json|rules|harness\.py)|\.agents|\.harness-setup|\.gemini/settings\.json|\.claude/settings(?:\.local)?\.json|\.codex/hooks\.json)(?:[/\\]|$)",
    re.IGNORECASE,
)

PROTECTED_ENV_NAMES = {
    ".env",
    "keystore.properties",
    "signing.properties",
    "local.properties",
    "credentials.json",
    "client_secret.json",
    "service-account.json",
    "service_account.json",
}

ENV_EXAMPLE_SUFFIXES = (".example", ".template", ".sample", ".dist")
SENSITIVE_EXTENSIONS = (".jks", ".keystore", ".p12", ".pfx", ".pem", ".key", ".pk8")
SHELL_LF_EXTENSIONS = (".sh", ".bash", ".zsh")
TEXT_LF_CHECK_EXCLUDE = (".bat", ".cmd", ".ps1")

PATCH_PATH_LINE_RE = re.compile(
    r"^(?:\*\*\* (?:Add|Update|Delete) File:\s*(.+?)|\+\+\+ (?:b/)?(.+?)|--- (?:a/)?(.+?)|diff --git a/(.+?) b/(.+?))\s*$",
    re.MULTILINE,
)


def _norm_rel(raw_path: str) -> str:
    cleaned = str(raw_path or "").strip().replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def _resolve_repo_relative(repo: Path, target: str) -> tuple[str | None, Path | None]:
    raw = str(target or "").strip()
    if not raw:
        return None, None
    p = Path(raw)
    try:
        repo_res = repo.resolve()
        cand = p.resolve() if p.is_absolute() else (repo_res / raw).resolve()
        rel = cand.relative_to(repo_res).as_posix()
        return rel, cand
    except (OSError, ValueError):
        return None, None


def _is_placeholder_secret(value: str) -> bool:
    low = value.strip().lower()
    return any(tok in low for tok in PLACEHOLDER_TOKENS) or bool(re.fullmatch(r"[x*0-9]+", low))


def scan_text_for_secrets(text: str) -> str | None:
    """Return rule label if high-confidence live secret literal is present, else None."""
    if not text:
        return None
    for label, pattern in SECRET_PATTERNS:
        for match in pattern.finditer(text):
            sample = match.group(1) if match.lastindex else match.group(0)
            if not _is_placeholder_secret(sample):
                return label
    return None


def _has_mixed_line_endings(text: str) -> bool:
    if "\r\n" not in text:
        return False
    without_crlf = text.replace("\r\n", "")
    return "\n" in without_crlf or "\r" in without_crlf


def _is_sensitive_filename(rel: str) -> str | None:
    norm = _norm_rel(rel)
    low = norm.lower()
    base = posixpath.basename(low)

    for prefix in PROTECTED_EXACT_OR_PREFIXES:
        if prefix.endswith("/"):
            if low == prefix[:-1] or low.startswith(prefix):
                return f"Protected internal path '{norm}'"
        elif low == prefix:
            return f"Protected hook/settings file '{norm}'"

    if base == ".env" or (base.startswith(".env.") and not any(base.endswith(s) for s in ENV_EXAMPLE_SUFFIXES)):
        return f"Sensitive environment file '{norm}'"
    if base in PROTECTED_ENV_NAMES:
        return f"Sensitive local configuration/credential file '{norm}'"
    if base.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "service-account", "service_account")):
        return f"Private key or service account file '{norm}'"
    if any(low.endswith(ext) for ext in SENSITIVE_EXTENSIONS):
        return f"Sensitive cryptographic/keystore artifact '{norm}'"
    return None


def _inspect_companion_target(repo: Path, raw_target: str) -> tuple[str, Path | None, str | None]:
    """Return ('ALLOW'|'PROTECTED'|'NONE', resolved_path, detail_reason)."""
    try:
        from companion_workspaces import match_companion_target

        ok, matched_root, detail = match_companion_target(repo, str(raw_target))
        if not ok or matched_root is None:
            return "NONE", None, None
        resolved = Path(detail).resolve()
        ws_root = matched_root.resolve()
        rel = resolved.relative_to(ws_root).as_posix() if resolved != ws_root else ""
        protected_reason = _is_sensitive_filename(rel)
        if protected_reason:
            return "PROTECTED", resolved, protected_reason
        return "ALLOW", resolved, None
    except Exception:
        return "NONE", None, None


def _allows_companion_target(repo: Path, raw_target: str) -> tuple[bool, Path | None]:
    """Check if raw_target lives safely inside a registered companion workspace."""
    state, resolved, _ = _inspect_companion_target(repo, raw_target)
    return (True, resolved) if state == "ALLOW" else (False, None)


def _is_agent_scratch_or_artifact_path(raw_target: str) -> bool:
    """Resolve symlinks/traversals first, then permit Antigravity artifacts and temp paths."""
    raw = str(raw_target or "").strip()
    if not raw:
        return False
    p = Path(raw).expanduser()
    is_win_abs = len(raw) >= 3 and raw[1] == ":" and raw[0].isalpha() and raw[2] in ("\\", "/")
    if not p.is_absolute() and not is_win_abs:
        return False
    try:
        resolved = p.resolve()
        low = resolved.as_posix().lower()
    except (OSError, RuntimeError, ValueError):
        return False

    sensitive_os_prefixes = ("/etc/", "/usr/", "/bin/", "/sbin/", "/boot/", "/root/", "/sys/", "/proc/")
    if low in ("/", "/etc", "/usr", "/bin", "/sbin", "/boot", "/root") or any(low.startswith(pref) for pref in sensitive_os_prefixes):
        return False
    if "/.ssh/" in low or low.endswith("/.ssh") or "/.aws/" in low or low.endswith("/.aws") or "/.config/gh/" in low:
        return False
    try:
        sys_tmp = Path(tempfile.gettempdir()).resolve().as_posix().lower().rstrip("/") + "/"
    except (OSError, RuntimeError, ValueError):
        sys_tmp = "/tmp/"
    if (
        "/.gemini/jetski/brain/" in low
        or (sys_tmp != "/" and low.startswith(sys_tmp))
        or low.startswith("/tmp/")
        or low.startswith("/private/tmp/")
        or low.startswith("/var/tmp/")
        or low.startswith("/private/var/tmp/")
        or low.startswith("/var/folders/")
        or low.startswith("/private/var/folders/")
        or "/appdata/local/temp/" in low
    ):
        return True
    return False


def _extract_patch_paths(patch_text: str) -> list[str]:
    paths: list[str] = []
    seen: set[str] = set()
    for m in PATCH_PATH_LINE_RE.finditer(patch_text or ""):
        candidates = [g for g in m.groups() if g and g != "/dev/null"]
        for c in candidates:
            cleaned = c.strip()
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                paths.append(cleaned)
    return paths


def _extract_patch_added_text(patch_text: str) -> str:
    added: list[str] = []
    for line in (patch_text or "").splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
    return "\n".join(added)


def check_write_safety(
    repo: Path,
    target_path: str,
    *,
    tool_name: str = "write_to_file",
    content: str = "",
    patch_text: str = "",
) -> dict[str, Any]:
    """Stateless path, line-ending, and secret safety check for single-file or patch writes."""
    if tool_name == "apply_patch" or (patch_text and "*** " in patch_text):
        body = patch_text or content
        patch_targets = _extract_patch_paths(body)
        if target_path and target_path not in patch_targets:
            patch_targets.insert(0, target_path)
        for p in patch_targets:
            res = check_write_safety(repo, p, tool_name="write_to_file", content="")
            if res.get("decision") != "ALLOW":
                return res
        secret_hit = scan_text_for_secrets(_extract_patch_added_text(body) or body)
        if secret_hit:
            return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked potential secret in patch: {secret_hit}."}
        return {"decision": "ALLOW", "code": "OK", "reason": "Patch targets and added lines passed safety check."}

    raw = str(target_path or "").strip()
    if not raw:
        return {"decision": "ALLOW", "code": "OK", "reason": "No path specified."}

    norm_raw = _norm_rel(raw)
    rel, _ = _resolve_repo_relative(repo, raw)
    if rel is None:
        comp_state, _, comp_reason = _inspect_companion_target(repo, raw)
        if comp_state == "PROTECTED":
            return {
                "decision": "BLOCK",
                "code": "PROTECTED_PATH",
                "reason": f"{comp_reason} in companion workspace is protected from direct agent edits.",
            }
        if comp_state == "ALLOW":
            secret_hit = scan_text_for_secrets(content)
            if secret_hit:
                return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked potential secret: {secret_hit}."}
            return {"decision": "ALLOW", "code": "OK", "reason": "Companion workspace path allowed."}
        if _is_agent_scratch_or_artifact_path(raw):
            if _is_sensitive_filename(Path(raw).name):
                return {
                    "decision": "BLOCK",
                    "code": "PROTECTED_PATH",
                    "reason": f"Sensitive file '{norm_raw}' is protected even in temporary storage.",
                }
            secret_hit = scan_text_for_secrets(content)
            if secret_hit:
                return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked potential secret: {secret_hit}."}
            return {"decision": "ALLOW", "code": "OK", "reason": "Artifact/temp path allowed."}
        return {
            "decision": "BLOCK",
            "code": "OUTSIDE_REPO",
            "reason": f"Target path '{norm_raw}' resolves outside repository '{repo}'.",
        }

    protected_reason = _is_sensitive_filename(rel)
    if protected_reason:
        return {"decision": "BLOCK", "code": "PROTECTED_PATH", "reason": f"{protected_reason} is protected from direct agent edits."}

    if rel.startswith(".github/workflows/"):
        return {
            "decision": "ASK",
            "code": "CI_WORKFLOW_EDIT",
            "reason": f"Modifying CI workflow '{rel}' requires developer confirmation.",
        }

    if content:
        low_rel = rel.lower()
        if not any(low_rel.endswith(ext) for ext in TEXT_LF_CHECK_EXCLUDE):
            if _has_mixed_line_endings(content):
                return {
                    "decision": "BLOCK",
                    "code": "MIXED_LINE_ENDINGS",
                    "reason": f"Mixed CRLF and LF line endings detected in '{rel}' (#2173). Use consistent line endings.",
                }
            if "\r\n" in content and (any(low_rel.endswith(ext) for ext in SHELL_LF_EXTENSIONS) or low_rel in {"gradlew", "pre-commit"}):
                return {
                    "decision": "BLOCK",
                    "code": "CRLF_IN_SHELL_SCRIPT",
                    "reason": f"CRLF line endings are not permitted in POSIX shell file '{rel}'.",
                }
        secret_hit = scan_text_for_secrets(content)
        if secret_hit:
            return {
                "decision": "BLOCK",
                "code": "SECRET_DETECTED",
                "reason": f"Blocked write to '{rel}' containing potential {secret_hit}.",
            }

    return {"decision": "ALLOW", "code": "OK", "reason": "Write safety checks passed."}


def _collect_strings(obj: Any, *, depth: int = 0) -> list[str]:
    if depth > 6 or obj is None:
        return []
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        out: list[str] = []
        for k, v in obj.items():
            out.extend(_collect_strings(k, depth=depth + 1))
            out.extend(_collect_strings(v, depth=depth + 1))
        return out
    if isinstance(obj, (list, tuple)):
        out = []
        for item in obj[:100]:
            out.extend(_collect_strings(item, depth=depth + 1))
        return out
    return []


def _split_shell_segments(command: str) -> list[str]:
    """Split top-level shell commands and unwrap nested shell invocations cleanly."""
    raw = str(command or "").strip()
    if not raw:
        return []
    segments: list[str] = []
    for m in re.finditer(
        r"""(?:bash|sh|zsh|ash|dash)\s+-[lc]*c\s+(["'])(.+?)\1|(?:pwsh|powershell)(?:\.exe)?\s+-(?:c|command)\s+(["'])(.+?)\3|cmd(?:\.exe)?\s+/c\s+(["'])(.+?)\5|\$\(([^)]+)\)|`([^`]+)`""",
        raw,
        re.IGNORECASE,
    ):
        inner = next((g for g in (m.group(2), m.group(4), m.group(6), m.group(7), m.group(8)) if g), "")
        if inner.strip():
            segments.extend(_split_shell_segments(inner))
    for part in re.split(r"\s*(?:&&|\|\||;|\||\r?\n)\s*", raw):
        seg = part.strip()
        if seg and seg not in segments:
            segments.append(seg)
    return segments


def _is_protected_shell_target(token: str) -> bool:
    cleaned = token.strip().strip("\"'").replace("\\", "/")
    if not cleaned:
        return False
    return bool(PROTECTED_SHELL_PATH_RE.search(cleaned))


def _check_rm_tokens(tokens: list[str], seg: str) -> dict[str, Any] | None:
    if not tokens:
        return None
    cmd_low = tokens[0].lower()
    if cmd_low not in {"rm", "rmdir"} and not cmd_low.endswith(("/rm", "/rmdir", "\\rm", "\\rmdir")):
        return None
    has_rf = False
    after_double_dash = False
    targets: list[str] = []
    for tok in tokens[1:]:
        if not after_double_dash and tok == "--":
            after_double_dash = True
            continue
        if not after_double_dash and tok.startswith("-"):
            low_f = tok.lower()
            if "r" in low_f or "f" in low_f or low_f in {"--recursive", "--force"}:
                has_rf = True
            continue
        targets.append(tok)

    for raw_t in targets:
        norm = raw_t.strip().strip("\"'").replace("\\", "/")
        stripped = norm.rstrip("/") if len(norm) > 1 else norm
        low_t = stripped.lower()
        if low_t in {".git", ".agents", ".harness-setup"} or low_t.endswith(("/.git", "/.agents", "/.harness-setup")):
            return {"decision": "BLOCK", "code": "DESTRUCTIVE_RM", "reason": f"Blocked protected delete on '{norm}'."}
        if has_rf and (
            stripped in {"/", "/*", "~", "~/"}
            or low_t in {"~", "$home", "${home}", "%userprofile%", ".", ".."}
            or norm.startswith("~/$")
        ):
            return {"decision": "BLOCK", "code": "DESTRUCTIVE_RM", "reason": f"Blocked catastrophic recursive delete: '{seg}'."}
    return None


def _check_protected_shell_mutation(seg: str, tokens: list[str], toks_low: list[str]) -> dict[str, Any] | None:
    if not tokens:
        return None
    low = seg.lower()
    cmd_base = posixpath.basename(toks_low[0].replace("\\", "/"))

    # 1. Explicit file-mutating CLI commands targeting a protected path
    if cmd_base in {"rm", "del", "rmdir", "erase", "mv", "move", "cp", "copy", "chmod", "chown", "truncate", "tee"}:
        for tok in tokens[1:]:
            if not tok.startswith("-") and _is_protected_shell_target(tok):
                return {
                    "decision": "BLOCK",
                    "code": "PROTECTED_SHELL_MUTATION",
                    "reason": f"Blocked `{cmd_base}` targeting protected path '{tok}'.",
                }
    if cmd_base == "sed" and any(t == "-i" or t.startswith("-i") for t in toks_low[1:]):
        for tok in tokens[1:]:
            if not tok.startswith("-") and _is_protected_shell_target(tok):
                return {
                    "decision": "BLOCK",
                    "code": "PROTECTED_SHELL_MUTATION",
                    "reason": f"Blocked `sed -i` editing protected path '{tok}'.",
                }

    # 2. Shell redirections (> / >>) whose destination targets a protected path (ignores `python .agents/harness.py > /tmp/out.txt`)
    for m in re.finditer(r"(?:^|\s)(?:\d?>>?\s*|>\s*)([^\s;&|]+)", seg):
        redir_target = m.group(1)
        if _is_protected_shell_target(redir_target):
            return {
                "decision": "BLOCK",
                "code": "PROTECTED_SHELL_MUTATION",
                "reason": f"Blocked shell redirection modifying protected path '{redir_target}'.",
            }

    # 3. Inline Python/Node one-liner performing filesystem writes/deletes while naming protected paths
    if cmd_base in {"python", "python3", "py", "node"} and any(t in {"-c", "-e"} for t in toks_low[1:3]):
        if any(op in low for op in ("unlink", "rmtree", "write_text", "write_bytes", "writefilesync", "rename", "open(")):
            if PROTECTED_SHELL_PATH_RE.search(seg.replace("\\", "/")):
                return {
                    "decision": "BLOCK",
                    "code": "PROTECTED_SHELL_MUTATION",
                    "reason": "Blocked inline script mutation targeting protected harness/settings paths.",
                }
    return None


def _evaluate_shell_segment(seg: str, cwd_path: Path | None) -> dict[str, Any] | None:
    low = seg.lower().strip()
    try:
        tokens = shlex.split(seg, posix=True)
    except ValueError:
        tokens = seg.split()
    toks_low = [t.lower() for t in tokens]

    # 1. Catastrophic OS / forkbomb / block device patterns
    if re.search(r":\(\)\s*\{.*\|.*&\s*\}\s*;?\s*:", seg):
        return {"decision": "BLOCK", "code": "FORK_BOMB", "reason": "Blocked fork-bomb shell pattern."}
    rm_verdict = _check_rm_tokens(tokens, seg)
    if rm_verdict is not None:
        return rm_verdict
    if re.search(r"\b(?:mkfs(?:\.[a-z0-9]+)?|dd\s+[^\n]*\bof=/dev/|shred\s+/dev/|wipefs)\b", low):
        return {"decision": "BLOCK", "code": "DESTRUCTIVE_DISK_OP", "reason": "Blocked destructive disk/device operation."}

    # 2. Protected config/hook tampering via shell
    prot_verdict = _check_protected_shell_mutation(seg, tokens, toks_low)
    if prot_verdict is not None:
        return prot_verdict

    # 3. Companion workspace boundary & companion git classification (check before primary GIT_POLICY when scoped cleanly)
    if cwd_path is not None and (cwd_path / ".agents").is_dir():
        try:
            from companion_workspaces import classify_companion_git_command, evaluate_companion_command

            comp_ok, comp_root, comp_reason = evaluate_companion_command(cwd_path, seg)
            if comp_root is not None and not comp_ok:
                return {"decision": "BLOCK", "code": "COMPANION_BOUNDARY", "reason": comp_reason}
            if comp_ok and comp_root is not None:
                comp_git = classify_companion_git_command(cwd_path, seg)
                if comp_git is not None:
                    action, reason = comp_git
                    if action == "deny":
                        return {"decision": "BLOCK", "code": "COMPANION_GIT_DENY", "reason": reason}
                    return {"decision": "ASK", "code": "COMPANION_GIT_ASK", "reason": reason}
        except Exception:
            pass

    # 4. Git destructive / remote / release / commit policy (GIT_POLICY)
    if toks_low and (toks_low[0] == "git" or toks_low[0].endswith("/git")):
        idx = 1
        while idx < len(toks_low):
            if toks_low[idx] in {"-c", "--git-dir", "--work-tree"} and idx + 1 < len(toks_low):
                idx += 2
                continue
            if toks_low[idx].startswith("-"):
                idx += 1
                continue
            break
        sub = toks_low[idx] if idx < len(toks_low) else ""
        rest = toks_low[idx + 1 :]
        if sub == "push":
            if "--force" in rest or "-f" in rest or any(r.startswith("--force=") for r in rest):
                return {"decision": "BLOCK", "code": "GIT_FORCE_PUSH", "reason": "Blocked force push (use safe non-force push after approval)."}
            if "--force-with-lease" in rest:
                return {"decision": "ASK", "code": "GIT_FORCE_LEASE", "reason": "Confirm force-with-lease git push before rewriting remote refs."}
            return {"decision": "ASK", "code": "GIT_PUSH", "reason": "Remote git push requires developer confirmation."}
        if sub in {"commit", "merge", "rebase", "cherry-pick"}:
            git_pol = "never"
            if cwd_path is not None:
                prod_py = cwd_path / ".agents" / "scripts" / "_product.py"
                if prod_py.is_file():
                    try:
                        m_gp = re.search(r"""(?m)^GIT_POLICY\s*=\s*["']([^"']+)["']""", prod_py.read_text(encoding="utf-8", errors="ignore"))
                        if m_gp:
                            git_pol = m_gp.group(1).strip().lower()
                    except OSError:
                        pass
            if git_pol == "agent-may-commit" and sub == "commit":
                return None
            if (cwd_path is not None and (cwd_path / ".agents" / "scripts" / "_product.py").is_file()) and git_pol == "never":
                return {
                    "decision": "BLOCK",
                    "code": "GIT_MUTATION_POLICY",
                    "reason": f"Blocked `git {sub}` under project GIT_POLICY='never'.",
                }
        if sub == "reset" and "--hard" in rest:
            return {"decision": "BLOCK", "code": "GIT_RESET_HARD", "reason": "Blocked destructive `git reset --hard`."}
        if sub == "clean" and any(f.startswith("-") and "f" in f for f in rest):
            return {"decision": "BLOCK", "code": "GIT_CLEAN_FORCE", "reason": "Blocked destructive `git clean -f`."}
        if sub in {"filter-branch", "filter-repo"}:
            return {"decision": "BLOCK", "code": "GIT_HISTORY_REWRITE", "reason": "Blocked destructive git history rewrite."}
        if sub == "branch" and "-D" in tokens[idx + 1 :]:
            return {"decision": "ASK", "code": "GIT_BRANCH_DELETE", "reason": "Force-deleting a git branch (-D) requires confirmation."}
        if sub == "tag" and any(r in {"-d", "--delete", "-f", "--force", "-a", "-s"} or not r.startswith("-") for r in rest):
            if rest and "-l" not in rest and "--list" not in rest:
                return {"decision": "ASK", "code": "GIT_TAG", "reason": "Creating or modifying git tags requires confirmation."}

    if toks_low and toks_low[0] in {"gh", "glab"}:
        if len(toks_low) >= 3 and (toks_low[1], toks_low[2]) in {("pr", "merge"), ("release", "create"), ("release", "delete"), ("repo", "delete")}:
            return {"decision": "ASK", "code": "REMOTE_HOST_WRITE", "reason": f"Remote action `{' '.join(toks_low[:3])}` requires confirmation."}

    # 5. Destructive ADB / Fastboot guard
    if toks_low and (toks_low[0] == "fastboot" or toks_low[0].endswith("/fastboot")):
        if any(op in toks_low[1:] for op in ("erase", "format", "flash", "oem", "flashing")):
            return {"decision": "BLOCK", "code": "DESTRUCTIVE_FASTBOOT", "reason": f"Blocked destructive fastboot command: '{seg}'."}
    if toks_low and (toks_low[0] == "adb" or toks_low[0].endswith("/adb")):
        adb_joined = " ".join(toks_low[1:])
        if " monkey" in f" {adb_joined}" or adb_joined.startswith("monkey"):
            return {"decision": "BLOCK", "code": "ADB_MONKEY_BLOCKED", "reason": "Blocked `adb monkey` stress injector (non-deterministic UI mutation)."}
        if " root" in f" {adb_joined}" or " remount" in f" {adb_joined}" or "disable-verity" in adb_joined:
            return {"decision": "BLOCK", "code": "ADB_SYSTEM_PRIVILEGE", "reason": f"Blocked privileged device modification: '{seg}'."}
        if re.search(r"\brm\s+-[a-z]*r[a-z]*\s+/(?:data|system|sdcard|vendor|etc)?(?:\s|$)", adb_joined):
            return {"decision": "BLOCK", "code": "ADB_DESTRUCTIVE_RM", "reason": "Blocked destructive recursive delete on Android device."}
        if "pm clear" in adb_joined or adb_joined.startswith("uninstall ") or " uninstall " in adb_joined:
            return {
                "decision": "ASK",
                "code": "ADB_DATA_DESTRUCTIVE",
                "reason": "Clearing app data (`pm clear`) or uninstalling an APK requires explicit developer confirmation.",
            }

    # 6. Secret exfiltration via network tools reading sensitive env/keys
    if toks_low and toks_low[0] in {"curl", "wget", "nc", "ncat", "scp", "rsync"}:
        if re.search(r"(?:\.env\b|/\.ssh/|keystore\.properties|service[-_]account\.json|\bprintenv\b)", low):
            return {"decision": "BLOCK", "code": "SECRET_EXFILTRATION", "reason": "Blocked network command referencing sensitive credential files or environment."}

    # 7. Direct shell file read of secret/credential files
    cmd_head = posixpath.basename(toks_low[0].replace("\\", "/")) if toks_low else ""
    if cmd_head in {"cat", "head", "tail", "less", "more", "bat", "type", "base64"}:
        for tok in tokens[1:]:
            if tok.startswith("-"):
                continue
            low_t = tok.strip().strip("\"'").replace("\\", "/").lower()
            base_t = posixpath.basename(low_t)
            is_env = base_t == ".env" or (base_t.startswith(".env.") and not any(base_t.endswith(s) for s in ENV_EXAMPLE_SUFFIXES))
            if (
                is_env
                or base_t in PROTECTED_ENV_NAMES
                or base_t.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "service-account", "service_account"))
                or any(low_t.endswith(ext) for ext in SENSITIVE_EXTENSIONS)
                or "/.ssh/" in low_t
                or low_t.endswith("/.gemini/oauth_creds.json")
            ):
                return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": f"Blocked shell command reading secret/credential file '{tok}'."}

    return None


def _evaluate_shell_command(command: str, repo: Path) -> dict[str, Any]:
    secret_hit = scan_text_for_secrets(command)
    if secret_hit:
        return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked shell command containing potential {secret_hit}."}

    if "\r\n" in command and re.search(r"\b(bash|sh|cat\s*<<)\b", command):
        return {"decision": "BLOCK", "code": "MIXED_LINE_ENDINGS", "reason": "Blocked shell invocation containing CRLF line breaks."}

    for seg in _split_shell_segments(command):
        verdict = _evaluate_shell_segment(seg, repo)
        if verdict is not None:
            return verdict

    return {"decision": "ALLOW", "code": "OK", "reason": "Shell safety checks passed."}


def _is_destructive_mcp_tool(tool_name: str, tool_input: dict[str, Any]) -> str | None:
    if DESTRUCTIVE_MCP_VERB_RE.search(tool_name):
        return tool_name
    for key in ("Name", "tool_name", "name", "tool", "action", "operation", "method", "command"):
        val = tool_input.get(key)
        if isinstance(val, str) and DESTRUCTIVE_MCP_VERB_RE.search(val):
            return val
    for flag in ("delete", "destroy", "purge", "drop", "force"):
        if tool_input.get(flag) is True:
            return flag
    return None


def _resolve_repo_root(payload: dict[str, Any], cwd: Path | None) -> Path:
    candidates: list[Any] = [
        os.environ.get("HARNESS_REPO"),
        payload.get("cwd"),
        payload.get("workspace"),
        payload.get("repo"),
        os.environ.get("ANTIGRAVITY_WORKSPACE"),
        cwd,
        Path.cwd(),
    ]
    for raw in candidates:
        if raw:
            p = Path(str(raw)).expanduser()
            if p.exists():
                return p.resolve()
    return (cwd or Path.cwd()).resolve()


def _should_passthrough_non_android_plugin(repo: Path, *, allow_plugin_passthrough: bool) -> bool:
    if not allow_plugin_passthrough:
        return False
    try:
        Path(__file__).resolve().relative_to((repo / ".agents").resolve())
        return False
    except (OSError, ValueError):
        pass
    for marker in WORKSPACE_MARKERS:
        if (repo / marker).exists():
            return False
    app_dir = repo / "app"
    if app_dir.is_dir() and any((app_dir / m).exists() for m in ("build.gradle", "build.gradle.kts")):
        return False
    if (repo / "harness_cli.py").is_file() and (repo / "agents" / "VERSION").is_file():
        return False
    return True


def evaluate_payload(
    payload: dict[str, Any],
    *,
    cwd: Path | None = None,
    allow_plugin_passthrough: bool = False,
) -> dict[str, Any]:
    """Evaluate a PreToolUse hook payload without locks, sleeps, or workflow state."""
    if not isinstance(payload, dict):
        return {"decision": "BLOCK", "code": "INVALID_PAYLOAD", "reason": "Malformed hook payload (expected JSON object)."}

    if (
        any(key in payload for key in ("terminationReason", "termination_reason", "continuation_active", "continuationActive"))
        or payload.get("event") == "Stop"
        or payload.get("hook") == "Stop"
        or payload.get("hookEventName") == "Stop"
    ):
        return {"decision": "ALLOW", "code": "STOP_HOOK_PASSTHROUGH", "reason": "Stop hook ignored cleanly in v2."}

    raw_tool = str(payload.get("tool_name") or payload.get("tool") or payload.get("name") or "").strip()
    norm_tool = raw_tool.lower()
    if norm_tool.startswith("default_api:"):
        norm_tool = norm_tool[len("default_api:") :]

    raw_input = payload.get("tool_input")
    if raw_input is None:
        raw_input = payload.get("arguments")
    if raw_input is None:
        raw_input = payload.get("input")
    if raw_input is None:
        raw_input = payload.get("params")
    tool_input: dict[str, Any] = raw_input if isinstance(raw_input, dict) else {}

    repo = _resolve_repo_root(payload, cwd)

    # /btw transient non-mutation guard
    turn_mode = str(
        payload.get("turn_mode")
        or payload.get("turn_kind")
        or os.environ.get("ANTIGRAVITY_TURN_MODE")
        or ""
    ).strip().lower()
    if turn_mode == "btw":
        return {
            "decision": "BLOCK",
            "code": "TRANSIENT_BTW_READONLY",
            "reason": f"Mutating or external tool '{raw_tool}' is blocked inside transient `/btw` side-turns.",
        }

    # Global plugin pass-through for non-Android repositories
    if _should_passthrough_non_android_plugin(repo, allow_plugin_passthrough=allow_plugin_passthrough):
        return {"decision": "ALLOW", "code": "NON_ANDROID_PASSTHROUGH", "reason": "Non-Android repository plugin pass-through."}

    # File mutations, moves, renames & deletes
    if norm_tool in FILE_WRITE_TOOLS or norm_tool in FILE_DELETE_MOVE_TOOLS:
        targets: list[str] = []
        path_keys = (
            "TargetFile",
            "target_file",
            "file_path",
            "path",
            "file",
            "filename",
            "source",
            "src",
            "from",
            "destination",
            "dst",
            "to",
            "new_path",
            "target",
        )
        for k in path_keys:
            v = tool_input.get(k)
            if isinstance(v, str) and v.strip() and v.strip() not in targets:
                targets.append(v.strip())
        if isinstance(tool_input.get("paths"), list):
            for x in tool_input["paths"]:
                s = str(x).strip()
                if s and s not in targets:
                    targets.append(s)

        content_parts: list[str] = []
        for k in ("CodeContent", "ReplacementContent", "content", "new_str", "new_text", "patch", "diff", "input"):
            v = tool_input.get(k)
            if isinstance(v, str) and v:
                content_parts.append(v)
        if isinstance(tool_input.get("ReplacementChunks"), list):
            for ch in tool_input["ReplacementChunks"]:
                if isinstance(ch, dict) and isinstance(ch.get("ReplacementContent"), str):
                    content_parts.append(ch["ReplacementContent"])
        combined_content = "\n".join(content_parts)
        patch_text = str(tool_input.get("patch") or tool_input.get("diff") or tool_input.get("input") or "")

        if not targets and (norm_tool == "apply_patch" or patch_text):
            return check_write_safety(repo, "", tool_name="apply_patch", content=combined_content, patch_text=patch_text or combined_content)

        for t in targets or [""]:
            res = check_write_safety(repo, t, tool_name=norm_tool, content=combined_content, patch_text=patch_text)
            if res.get("decision") != "ALLOW":
                return res
        return {"decision": "ALLOW", "code": "OK", "reason": "File safety checks passed."}

    # Shell commands
    if norm_tool in SHELL_TOOLS:
        cmd = str(tool_input.get("CommandLine") or tool_input.get("command") or tool_input.get("cmd") or tool_input.get("script") or "")
        return _evaluate_shell_command(cmd, repo)

    # MCP calls (zero pacer, zero lock, zero PM state; allow reads/create_*/update_*/comment_*)
    if norm_tool == "call_mcp_tool" or norm_tool.startswith("mcp_") or "__" in norm_tool:
        all_text = "\n".join(_collect_strings(tool_input))
        secret_hit = scan_text_for_secrets(all_text)
        if secret_hit:
            return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked MCP call '{raw_tool}' containing potential {secret_hit}."}
        destructive = _is_destructive_mcp_tool(raw_tool, tool_input)
        if destructive:
            return {
                "decision": "ASK",
                "code": "DESTRUCTIVE_MCP_CALL",
                "reason": f"Potentially destructive MCP operation '{destructive}' on '{raw_tool}' requires confirmation.",
            }
        return {"decision": "ALLOW", "code": "OK", "reason": "MCP call allowed."}

    # Browser / URL / image tools: scan inputs for accidental secret leakage only
    if norm_tool.startswith("browser_") or norm_tool in BROWSER_URL_IMAGE_TOOLS:
        all_text = "\n".join(_collect_strings(tool_input))
        secret_hit = scan_text_for_secrets(all_text)
        if secret_hit:
            return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked {raw_tool} call containing potential {secret_hit}."}
        return {"decision": "ALLOW", "code": "OK", "reason": "External URL/browser/image input passed secret check."}

    # File reads: allow source/docs freely, block credential/secret files
    if norm_tool in FILE_READ_TOOLS:
        for k in ("AbsolutePath", "path", "file_path", "target_file", "file", "uri", "url"):
            val = tool_input.get(k)
            if not isinstance(val, str) or not val.strip():
                continue
            low_val = val.strip().replace("\\", "/").lower()
            base_val = posixpath.basename(low_val)
            is_env = base_val == ".env" or (base_val.startswith(".env.") and not any(base_val.endswith(s) for s in ENV_EXAMPLE_SUFFIXES))
            is_cred = (
                is_env
                or base_val in PROTECTED_ENV_NAMES
                or base_val.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "service-account", "service_account"))
                or any(low_val.endswith(ext) for ext in SENSITIVE_EXTENSIONS)
                or "/.ssh/" in low_val
                or low_val.endswith("/.gemini/oauth_creds.json")
            )
            if is_cred:
                return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": f"Blocked read of secret/credential file '{val}'."}
        return {"decision": "ALLOW", "code": "OK", "reason": "Safe read allowed."}

    # Unknown tools: scan string payloads for secrets and allow
    all_text = "\n".join(_collect_strings(tool_input))
    secret_hit = scan_text_for_secrets(all_text)
    if secret_hit:
        return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked tool '{raw_tool}' containing potential {secret_hit}."}
    return {"decision": "ALLOW", "code": "OK", "reason": "Tool passed stateless safety check."}


def _emit_hook_result(decision: str, reason: str) -> int:
    # Antigravity decodes hook stdout with protojson and rejects unknown fields;
    # non-zero exit codes cause Antigravity CLI v1.5.25+ to fail open. Always exit 0.
    mapped = {"ALLOW": "allow", "BLOCK": "deny", "ASK": "ask"}.get(decision.upper(), "deny")
    sys.stdout.write(json.dumps({"decision": mapped, "reason": reason}, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    return 0


def main() -> int:
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    raw = sys.stdin.read()
    if not raw.strip():
        return _emit_hook_result("BLOCK", "Empty PreToolUse payload (fail-closed).")
    payload = json.loads(raw)
    res = evaluate_payload(payload, cwd=Path.cwd(), allow_plugin_passthrough=True)
    decision = str(res.get("decision") or "BLOCK").upper()
    reason = str(res.get("reason") or "Blocked by pre_tool_safety.")
    return _emit_hook_result(decision, reason)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BaseException as exc:  # #2136 fail-closed outer guard
        if isinstance(exc, SystemExit):
            if exc.code not in (None, 0):
                sys.stdout.write(json.dumps({"decision": "deny", "reason": f"Safety hook exited abnormally ({exc.code})."}) + "\n")
                sys.stdout.flush()
            raise SystemExit(0)
        reason = f"Safety hook failed closed ({type(exc).__name__}: {exc})."
        sys.stdout.write(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False) + "\n")
        sys.stdout.flush()
        raise SystemExit(0)
