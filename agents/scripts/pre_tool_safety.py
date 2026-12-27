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
import sys
from pathlib import Path
TYPE_CHECKING = False  # avoid importing `typing` (~3 ms) on every hook call

if TYPE_CHECKING:  # annotations only; skipping `typing.Any` at runtime keeps hook startup fast
    from typing import Any

# `shlex` and `tempfile` are imported lazily: the hook runs on every read/write/shell
# tool call, and most calls (plain source reads) never need them.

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
# User-owned repo memory bank, domain glob rules, and custom lint rules editable on demand
# (never core harness scripts, hooks, managed harness-rules.md, or developer-instructions.json).
USER_OWNED_AGENTS_EXACT = frozenset({
    ".agents/project-context/handoff.md",
    ".agents/project-context/current-status.md",
    ".agents/project-context/decision-log.md",
    ".agents/project-context/custom-lint-rules.json",
    ".agents/project-context/qa-ledger.json",
    ".agents/project-context/roborazzi-matrix.json",
    ".agents/project-context/roborazzi-preview-template.kt.txt",
    ".agents/project-context/ui-map-config.json",
})
USER_OWNED_GLOB_RULE_RE = re.compile(r"^\.agents/rules/[a-z0-9][a-z0-9_-]*\.md$")
USER_OWNED_BRANCH_HANDOFF_RE = re.compile(r"^\.agents/project-context/branches/[a-z0-9][a-z0-9._-]{0,79}/handoff\.md$")


def _is_user_owned_agents_path(norm_rel: str) -> bool:
    low = _norm_rel(norm_rel).lower()
    if low in USER_OWNED_AGENTS_EXACT:
        return True
    if low == ".agents/rules/harness-rules.md":
        return False
    return bool(USER_OWNED_GLOB_RULE_RE.fullmatch(low) or USER_OWNED_BRANCH_HANDOFF_RE.fullmatch(low))

PROTECTED_SHELL_PATH_RE = re.compile(
    r"""(?:^|[/\\\s'"(=])(?:\.agents/(?:scripts|hooks\.json|rules|harness\.py)|\.agents|\.harness-setup|\.gemini/settings\.json|\.claude/settings(?:\.local)?\.json|\.codex/hooks\.json)(?:[/\\\s'")\]|,;]|$)""",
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
# Files agents must not read (harness-rules.md) but may still create/edit through normal setup flows.
READ_ONLY_SECRET_NAMES = {"google-services.json"}

# Shell commands (POSIX + PowerShell + cmd) that print or search file contents.
SHELL_READ_COMMANDS = {
    "cat", "head", "tail", "less", "more", "bat", "type", "base64", "grep", "egrep", "fgrep", "rg",
    "awk", "sed", "strings", "xxd", "od", "hexdump", "nl", "sort", "uniq", "cut", "tac", "diff",
    "get-content", "gc", "select-string", "sls", "findstr", "certutil", "import-csv",
    "format-hex", "fhx", "get-filehash",
    # copying/archiving a secret elsewhere exposes it just like printing it
    "cp", "copy", "copy-item", "cpi", "xcopy", "robocopy", "mv", "move", "move-item", "mi",
    "tar", "zip", "7z", "compress-archive",
}
# Readers whose first positional argument is a search pattern, not a file.
PATTERN_FIRST_READERS = {"grep", "egrep", "fgrep", "rg", "findstr", "select-string", "sls", "awk", "sed"}
INLINE_INTERPRETERS = {"python", "python3", "py", "node", "ruby", "perl", "php", "deno", "bun"}

# Secret file names referenced inside inline scripts or network commands.
SECRET_NAME_IN_TEXT_RE = re.compile(
    r"""(?:^|[\s'"/\\(=,])(\.env(?:\.(?!example\b|template\b|sample\b|dist\b)[\w.-]+)?|local\.properties|"""
    r"""keystore\.properties|signing\.properties|google-services\.json|credentials\.json|client_secret\.json|"""
    r"""service[-_]account[\w.-]*\.json|[\w.-]+\.(?:jks|keystore|p12|pfx|pk8)|id_(?:rsa|ed25519|ecdsa|dsa))(?=$|[\s'"),;|])""",
    re.IGNORECASE,
)

# PowerShell / cmd file-mutating commands (in addition to POSIX ones).
SHELL_MUTATION_COMMANDS = {
    "rm", "del", "rmdir", "erase", "mv", "move", "cp", "copy", "chmod", "chown", "truncate", "tee",
    "remove-item", "ri", "rd", "move-item", "mi", "copy-item", "cpi", "rename-item", "ren", "rni",
    "set-content", "sc", "add-content", "ac", "clear-content", "clc", "out-file", "new-item", "ni",
    "tee-object", "icacls", "attrib", "xcopy", "robocopy",
}
RM_COMMANDS = {"rm", "rmdir", "remove-item", "ri", "rd", "del", "erase"}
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


_SECRET_GLOB_PROBES = (
    ".env", ".env.local", ".env.production", "local.properties", "keystore.properties", "signing.properties",
    "google-services.json", "credentials.json", "service-account.json", "release.jks", "release.keystore",
    "key.p12", "id_rsa", "id_ed25519",
)


def _is_secret_read_target(raw: str) -> bool:
    """True when a path (absolute, relative, URI, glob, git `rev:path`) names a credential/secret file."""
    low_val = str(raw or "").strip().strip("\"'").replace("\\", "/").lower()
    if low_val.startswith("file://"):
        low_val = low_val[len("file://") :]
    if not low_val:
        return False
    base_val = posixpath.basename(low_val.rstrip("/"))
    # git `HEAD:.env` / `origin/main:app/local.properties` object specs (not Windows drive letters)
    if ":" in base_val and not re.match(r"^[a-z]:$", base_val[:2]):
        base_val = base_val.rsplit(":", 1)[1]
    if re.search(r"[*?\[]", base_val):
        import fnmatch

        return any(fnmatch.fnmatchcase(probe, base_val) for probe in _SECRET_GLOB_PROBES)
    is_env = base_val == ".env" or (base_val.startswith(".env.") and not any(base_val.endswith(s) for s in ENV_EXAMPLE_SUFFIXES))
    return (
        is_env
        or base_val in PROTECTED_ENV_NAMES
        or base_val in READ_ONLY_SECRET_NAMES
        or base_val.startswith(("id_rsa", "id_ed25519", "id_ecdsa", "id_dsa", "service-account", "service_account"))
        or any(low_val.endswith(ext) for ext in SENSITIVE_EXTENSIONS)
        or "/.ssh/" in low_val
        or low_val.endswith("/.gemini/oauth_creds.json")
    )


def _shell_tokens(seg: str) -> list[str]:
    """Tokenize a shell segment while preserving Windows path separators (``app\\.env``)."""
    normalized = re.sub(r"\\(?=[A-Za-z0-9_.$*~-])", "/", seg)
    import shlex

    try:
        return shlex.split(normalized, posix=True)
    except ValueError:
        return normalized.split()


_WRAPPER_COMMANDS = {"sudo", "doas", "nohup", "time", "exec", "command", "nice", "xargs", "stdbuf", "timeout"}


def _strip_command_wrappers(tokens: list[str]) -> list[str]:
    """Drop leading `sudo`, `env VAR=x`, `VAR=x`, `cmd /c`, `xargs -0` ... so the real command is inspected."""
    i = 0
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        low = posixpath.basename(tok.lower().replace("\\", "/"))
        if low.endswith(".exe"):
            low = low[: -len(".exe")]
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok):
            i += 1
            continue
        if low in _WRAPPER_COMMANDS or low == "env":
            i += 1
            while i < n and (tokens[i].startswith("-") or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[i]) or (low == "timeout" and tokens[i][:1].isdigit())):
                i += 1
            continue
        if low == "cmd" and i + 1 < n and tokens[i + 1].lower() in {"/c", "/k"}:
            i += 2
            continue
        break
    return tokens[i:]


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
                if prefix == ".agents/" and _is_user_owned_agents_path(norm):
                    continue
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


def _has_companion_registry(repo: Path) -> bool:
    """Cheap pre-check so the heavy `companion_workspaces` import (~25 ms) only runs when registered.

    Mirrors `companion_workspaces.companion_workspaces_file`; without the file every
    companion helper returns "not a companion target".
    """
    try:
        base = repo / ".agents" if (repo / ".agents").is_dir() else repo / "agents"
        return (base / "project-context" / "companion-workspaces.json").is_file()
    except OSError:
        return True  # unknown state: fall through to the full check


def _inspect_companion_target(repo: Path, raw_target: str) -> tuple[str, Path | None, str | None]:
    """Return ('ALLOW'|'PROTECTED'|'NONE', resolved_path, detail_reason)."""
    if not _has_companion_registry(repo):
        return "NONE", None, None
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


def _other_repo_ancestor(cand: Path, active_repo: Path) -> Path | None:
    """Return enclosing Git/Android/harness root if `cand` lies inside a DIFFERENT repo (even under temp)."""
    import tempfile

    try:
        active_res = active_repo.resolve()
        sys_tmp = Path(tempfile.gettempdir()).resolve().as_posix().lower().rstrip("/") + "/"
    except (OSError, RuntimeError, ValueError):
        active_res = active_repo
        sys_tmp = "/tmp/"
    for anc in (cand, *cand.parents):
        if anc == active_res:
            return None
        anc_low = anc.as_posix().lower().rstrip("/") + "/"
        if anc_low == sys_tmp or anc.name.lower() in {"tmp", "temp"}:
            return None
        if _is_android_or_harness_dir(anc) or (anc / ".git").exists():
            return anc
    return None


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
    import tempfile

    try:
        sys_tmp = Path(tempfile.gettempdir()).resolve().as_posix().lower().rstrip("/") + "/"
    except (OSError, RuntimeError, ValueError):
        sys_tmp = "/tmp/"
    low_slash = low + "/"
    if (
        "/.gemini/jetski/brain/" in low_slash
        or "/.gemini/antigravity/brain/" in low_slash
        or (sys_tmp != "/" and low_slash.startswith(sys_tmp))
        or low.startswith("/tmp/")
        or low.startswith("/private/tmp/")
        or low.startswith("/var/tmp/")
        or low.startswith("/private/var/tmp/")
        or low.startswith("/var/folders/")
        or low.startswith("/private/var/folders/")
        or "/appdata/local/temp/" in low_slash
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
            try:
                other = _other_repo_ancestor(Path(raw).expanduser().resolve(), repo)
            except (OSError, RuntimeError, ValueError):
                other = None
            if other is not None:
                return {
                    "decision": "BLOCK",
                    "code": "OUTSIDE_REPO",
                    "reason": f"Target path '{norm_raw}' belongs to another repository '{other}', outside active '{repo}'.",
                }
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


def _split_top_level_shell(raw: str) -> list[str]:
    """Split shell command on `;`, `&&`, `||`, `|`, newlines ONLY outside quotes."""
    parts: list[str] = []
    buf: list[str] = []
    quote: str | None = None
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if quote == "'":
            buf.append(ch)
            if ch == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if ch == "\\" and i + 1 < n and raw[i + 1] in {'"', "\\"}:
                buf.append(raw[i : i + 2])
                i += 2
                continue
            buf.append(ch)
            if ch == '"':
                quote = None
            i += 1
            continue
        if ch in {"'", '"'}:
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if ch == "\\" and i + 1 < n and raw[i + 1] in {";", "|", "&", "\n"}:
            buf.append(raw[i : i + 2])
            i += 2
            continue
        if ch in {";", "|", "}", "\n", "\r"} or (ch == "{" and (i == 0 or raw[i - 1] != "$")) or raw[i : i + 2] in {"&&", "||"}:
            seg = "".join(buf).strip()
            if seg:
                parts.append(seg)
            buf.clear()
            if raw[i : i + 2] in {"&&", "||"}:
                i += 2
            elif raw[i : i + 2] == "\r\n":
                i += 2
            else:
                i += 1
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _split_shell_segments(command: str) -> list[str]:
    """Split top-level shell commands and unwrap nested shell invocations cleanly."""
    raw = str(command or "").strip()
    if not raw:
        return []
    segments: list[str] = []
    for m in re.finditer(
        r"""(?:bash|sh|zsh|ash|dash)\s+-[lc]*c\s+(["'])(.+?)\1|(?:pwsh|powershell)(?:\.exe)?(?:\s+-(?!c\b|command\b)\w+)*\s+-(?:c|command)\s+(["'])(.+?)\3|cmd(?:\.exe)?\s+/c\s+(["'])(.+?)\5|\$\(([^)]+)\)|`([^`]+)`""",
        raw,
        re.IGNORECASE,
    ):
        inner = next((g for g in (m.group(2), m.group(4), m.group(6), m.group(7), m.group(8)) if g), "")
        if inner.strip():
            segments.extend(_split_shell_segments(inner))
    for seg in _split_top_level_shell(raw):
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
    cmd_low = posixpath.basename(tokens[0].lower().replace("\\", "/"))
    if cmd_low not in RM_COMMANDS:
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
        if not after_double_dash and tok.startswith("/") and len(tok) <= 3 and cmd_low in {"rd", "rmdir", "del", "erase"}:
            # cmd.exe switches such as /s /q
            if tok.lower() in {"/s", "/q", "/f"}:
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
            or low_t in {"~", "$home", "${home}", "%userprofile%", "$env:userprofile", "%systemroot%", "$env:systemroot", ".", "..", "*", "./*"}
            or norm.startswith("~/$")
            or re.fullmatch(r"[a-z]:/?\*?", low_t) is not None
        ):
            return {"decision": "BLOCK", "code": "DESTRUCTIVE_RM", "reason": f"Blocked catastrophic recursive delete: '{seg}'."}
    return None


def _check_protected_shell_mutation(seg: str, tokens: list[str], toks_low: list[str]) -> dict[str, Any] | None:
    if not tokens:
        return None
    low = seg.lower()
    cmd_base = posixpath.basename(toks_low[0].replace("\\", "/"))

    # 1. Explicit file-mutating CLI commands targeting a protected path
    if cmd_base in SHELL_MUTATION_COMMANDS:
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
    if cmd_base in INLINE_INTERPRETERS and any(t in {"-c", "-e"} for t in toks_low[1:3]):
        if any(op in low for op in ("unlink", "rmtree", "write_text", "write_bytes", "writefilesync", "rename", "open(")):
            if PROTECTED_SHELL_PATH_RE.search(seg.replace("\\", "/")):
                return {
                    "decision": "BLOCK",
                    "code": "PROTECTED_SHELL_MUTATION",
                    "reason": "Blocked inline script mutation targeting protected harness/settings paths.",
                }
    return None


_CD_COMMANDS = {"cd", "chdir", "set-location", "sl", "push-location", "pushd"}
_POPD_COMMANDS = {"pop-location", "popd"}


def _resolve_cd_path(base: Path, raw_target: str) -> Path:
    raw_s = str(raw_target or "").strip().strip("\"'")
    if not raw_s:
        return base
    p = Path(raw_s).expanduser()
    is_win_abs = len(raw_s) >= 2 and raw_s[1] == ":" and raw_s[0].isalpha()
    try:
        return (p if (p.is_absolute() or is_win_abs) else (base / p)).resolve()
    except (OSError, RuntimeError, ValueError):
        return base


def _advance_active_dir(seg: str, active_dir: Path, dir_stack: list[Path]) -> Path:
    """Track directory changes (`cd`, `Set-Location`, `pushd`, `popd`) across shell segments."""
    tokens = _strip_command_wrappers(_shell_tokens(seg))
    if not tokens:
        return active_dir
    cmd = posixpath.basename(tokens[0].lower().replace("\\", "/")).removesuffix(".exe")
    if cmd in _POPD_COMMANDS:
        return dir_stack.pop() if dir_stack else active_dir
    if cmd not in _CD_COMMANDS:
        return active_dir
    dest = ""
    skip_next = False
    for tok in tokens[1:]:
        low_t = tok.lower()
        if skip_next:
            skip_next = False
            continue
        if low_t in {"-path", "-literalpath"}:
            continue
        if low_t in {"-stackname"}:
            skip_next = True
            continue
        if tok.startswith("-"):
            continue
        dest = tok
        break
    if not dest:
        return active_dir
    if cmd in {"push-location", "pushd"}:
        dir_stack.append(active_dir)
    return _resolve_cd_path(active_dir, dest)


def _evaluate_shell_segment(
    seg: str,
    cwd_path: Path | None,
    *,
    active_dir: Path | None = None,
) -> dict[str, Any] | None:
    low = seg.lower().strip()
    tokens = _strip_command_wrappers(_shell_tokens(seg))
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

    # 2b. Developer-terminal-only approvals/mutations must never be self-approved by an agent
    for idx_tok, tok_l in enumerate(toks_low):
        if tok_l.startswith("--source=developer_terminal") or (
            tok_l == "--source" and idx_tok + 1 < len(toks_low) and toks_low[idx_tok + 1] == "developer_terminal"
        ):
            return {
                "decision": "BLOCK",
                "code": "DEVELOPER_TERMINAL_ONLY",
                "reason": "Blocked agent execution of `--source developer_terminal` command (developer-only approval).",
            }
    if any(t.endswith("exported_component_guard.py") or t == "exported_component_guard" for t in toks_low) and "--accept" in toks_low:
        return {
            "decision": "BLOCK",
            "code": "DEVELOPER_TERMINAL_ONLY",
            "reason": "Blocked `exported_component_guard.py --accept` (must be run by the developer from their terminal).",
        }
    if any(t.endswith("companion_workspaces.py") or t == "companion_workspaces" for t in toks_low) and any(
        t in {"add", "remove"} for t in toks_low
    ):
        return {
            "decision": "BLOCK",
            "code": "DEVELOPER_TERMINAL_ONLY",
            "reason": "Blocked `companion_workspaces.py add/remove` (must be run by the developer from their terminal).",
        }

    # 3. Companion workspace boundary & companion git classification (check before primary GIT_POLICY when scoped cleanly)
    if cwd_path is not None and (cwd_path / ".agents").is_dir() and _has_companion_registry(cwd_path):
        try:
            from companion_workspaces import classify_companion_git_command, evaluate_companion_command

            comp_ok, comp_root, comp_reason = evaluate_companion_command(cwd_path, seg, cwd=active_dir)
            if comp_root is not None and not comp_ok:
                return {"decision": "BLOCK", "code": "COMPANION_BOUNDARY", "reason": comp_reason}
            if comp_ok and comp_root is not None:
                comp_git = classify_companion_git_command(cwd_path, seg, cwd=active_dir)
                if comp_git is not None:
                    action, reason = comp_git
                    if action == "allow":
                        return None
                    if action == "deny":
                        return {"decision": "BLOCK", "code": "COMPANION_GIT_DENY", "reason": reason}
                    if action == "force_ask":
                        return {"decision": "FORCE_ASK", "code": "COMPANION_GIT_ASK", "reason": reason}
                    return {"decision": "ASK", "code": "COMPANION_GIT_ASK", "reason": reason}
        except Exception:
            pass

    # 4. Git destructive / remote / release / commit policy (GIT_POLICY)
    if toks_low and (toks_low[0] == "git" or toks_low[0].endswith("/git")):
        idx = 1
        effective_git_dir = (active_dir or cwd_path or Path.cwd()).resolve()
        while idx < len(toks_low):
            raw_opt = tokens[idx]
            opt_low = toks_low[idx]
            if raw_opt == "-C" and idx + 1 < len(tokens):
                effective_git_dir = _resolve_cd_path(effective_git_dir, tokens[idx + 1])
                idx += 2
                continue
            if raw_opt.startswith("-C") and len(raw_opt) > 2:
                effective_git_dir = _resolve_cd_path(effective_git_dir, raw_opt[2:])
                idx += 1
                continue
            if opt_low in {"-c", "--git-dir", "--work-tree"} and idx + 1 < len(toks_low):
                idx += 2
                continue
            if opt_low.startswith("-"):
                idx += 1
                continue
            break
        sub = toks_low[idx] if idx < len(toks_low) else ""
        rest = toks_low[idx + 1 :]

        # Destructive git operations are always BLOCKED regardless of primary vs companion policy
        if sub == "push":
            if "--force" in rest or "-f" in rest or any(r.startswith("--force=") for r in rest):
                return {"decision": "BLOCK", "code": "GIT_FORCE_PUSH", "reason": "Blocked force push (use safe non-force push after approval)."}
            if any(r.startswith("+") and len(r) > 1 for r in rest):
                return {"decision": "BLOCK", "code": "GIT_FORCE_PUSH", "reason": "Blocked force push via `+refspec`."}
        if sub == "reset" and "--hard" in rest:
            return {"decision": "BLOCK", "code": "GIT_RESET_HARD", "reason": "Blocked destructive `git reset --hard`."}
        if sub in {"show", "cat-file", "grep"}:
            for r in rest:
                if not r.startswith("-") and ":" in r and _is_secret_read_target(r):
                    return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": f"Blocked git read of secret/credential file '{r}'."}
        if sub == "clean" and any(f.startswith("-") and "f" in f for f in rest):
            return {"decision": "BLOCK", "code": "GIT_CLEAN_FORCE", "reason": "Blocked destructive `git clean -f`."}
        if sub in {"filter-branch", "filter-repo"}:
            return {"decision": "BLOCK", "code": "GIT_HISTORY_REWRITE", "reason": "Blocked destructive git history rewrite."}

        comp_git_root: Path | None = None
        comp_git_pol = ""
        if cwd_path is not None and (cwd_path / ".agents").is_dir() and _has_companion_registry(cwd_path):
            try:
                from companion_workspaces import companion_git_policy

                comp_git_root, comp_git_pol = companion_git_policy(cwd_path, effective_git_dir)
            except Exception:
                comp_git_root, comp_git_pol = None, ""

        if comp_git_root is not None:
            if sub == "push":
                if "--force-with-lease" in rest:
                    return {"decision": "ASK", "code": "GIT_FORCE_LEASE", "reason": "Confirm force-with-lease git push before rewriting remote refs."}
                if comp_git_pol == "allow":
                    return None
                if comp_git_pol == "never":
                    return {"decision": "BLOCK", "code": "COMPANION_GIT_DENY", "reason": f"Blocked `git push` under companion workspace '{comp_git_root.name}' git_policy='never'."}
                return {"decision": "FORCE_ASK", "code": "COMPANION_GIT_ASK", "reason": f"Remote `git push` in companion workspace '{comp_git_root.name}' requires confirmation."}
            if sub in {"commit", "merge", "rebase", "cherry-pick"}:
                if comp_git_pol == "allow":
                    return None
                if comp_git_pol == "never":
                    return {"decision": "BLOCK", "code": "COMPANION_GIT_DENY", "reason": f"Blocked `git {sub}` under companion workspace '{comp_git_root.name}' git_policy='never'."}
                return {"decision": "ASK", "code": "COMPANION_GIT_ASK", "reason": f"`git {sub}` in companion workspace '{comp_git_root.name}' requires confirmation."}
            if sub == "tag" and any(r in {"-d", "--delete", "-f", "--force", "-a", "-s"} or not r.startswith("-") for r in rest):
                if rest and "-l" not in rest and "--list" not in rest:
                    if comp_git_pol == "allow":
                        return None
                    return {"decision": "ASK", "code": "GIT_TAG", "reason": "Creating or modifying git tags requires confirmation."}
        else:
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
            if sub == "push":
                if "--force-with-lease" in rest:
                    return {"decision": "ASK", "code": "GIT_FORCE_LEASE", "reason": "Confirm force-with-lease git push before rewriting remote refs."}
                if git_pol == "ask":
                    return {"decision": "FORCE_ASK", "code": "GIT_PUSH_CONFIRM", "reason": "Remote `git push` in mobile repository requires developer confirmation."}
                return {"decision": "ASK", "code": "GIT_PUSH", "reason": "Remote git push requires developer confirmation."}
            if sub in {"commit", "merge", "rebase", "cherry-pick"}:
                if git_pol == "ask":
                    return {"decision": "FORCE_ASK", "code": "GIT_COMMIT_CONFIRM", "reason": f"Mobile repository `git {sub}` requires developer confirmation."}
                if git_pol == "agent-may-commit" and sub == "commit":
                    return None
                if (cwd_path is not None and (cwd_path / ".agents" / "scripts" / "_product.py").is_file()) and git_pol == "never":
                    return {
                        "decision": "BLOCK",
                        "code": "GIT_MUTATION_POLICY",
                        "reason": f"Blocked `git {sub}` under project GIT_POLICY='never'.",
                    }
            if sub == "tag" and any(r in {"-d", "--delete", "-f", "--force", "-a", "-s"} or not r.startswith("-") for r in rest):
                if rest and "-l" not in rest and "--list" not in rest:
                    return {"decision": "ASK", "code": "GIT_TAG", "reason": "Creating or modifying git tags requires confirmation."}

        if (sub == "checkout" and "--" in rest and rest[-1:] in (["."], ["*"], [":/"])) or (
            sub == "restore" and "--staged" not in rest and any(r in {".", "*", ":/"} for r in rest)
        ):
            return {"decision": "ASK", "code": "GIT_DISCARD_CHANGES", "reason": "Discarding all uncommitted changes requires confirmation."}
        if sub == "stash" and rest[:1] in (["drop"], ["clear"]):
            return {"decision": "ASK", "code": "GIT_STASH_DROP", "reason": "Dropping stashed work requires confirmation."}
        if sub == "branch" and "-D" in tokens[idx + 1 :]:
            return {"decision": "ASK", "code": "GIT_BRANCH_DELETE", "reason": "Force-deleting a git branch (-D) requires confirmation."}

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
        if re.search(r"\brm\s+-[a-z]*r[a-z]*\s+/(?:data|system|sdcard|vendor|etc|storage(?:/emulated/0)?)?/?\*?(?:\s|$)", adb_joined):
            return {"decision": "BLOCK", "code": "ADB_DESTRUCTIVE_RM", "reason": "Blocked destructive recursive delete on Android device."}
        if "pm clear" in adb_joined or adb_joined.startswith("uninstall ") or " uninstall " in adb_joined:
            return {
                "decision": "ASK",
                "code": "ADB_DATA_DESTRUCTIVE",
                "reason": "Clearing app data (`pm clear`) or uninstalling an APK requires explicit developer confirmation.",
            }

    # 6. Secret exfiltration via network tools reading sensitive env/keys
    cmd_head = posixpath.basename(toks_low[0].replace("\\", "/")) if toks_low else ""
    if cmd_head.endswith(".exe"):
        cmd_head = cmd_head[: -len(".exe")]
    if cmd_head in {"curl", "wget", "nc", "ncat", "scp", "rsync", "invoke-webrequest", "iwr", "invoke-restmethod", "irm"}:
        if SECRET_NAME_IN_TEXT_RE.search(seg) or re.search(r"(?:/\.ssh/|\bprintenv\b|\$env:)", low.replace("\\", "/")):
            return {"decision": "BLOCK", "code": "SECRET_EXFILTRATION", "reason": "Blocked network command referencing sensitive credential files or environment."}

    # 7. Direct shell file read of secret/credential files (POSIX, PowerShell, cmd)
    if cmd_head in SHELL_READ_COMMANDS:
        skip_pattern = cmd_head in PATTERN_FIRST_READERS
        explicit_pattern_flags = {"-e", "--regexp", "-pattern", "-f", "--file"}
        if any(t in explicit_pattern_flags for t in toks_low[1:]):
            skip_pattern = False
        skip_next = False
        for tok in tokens[1:]:
            low_tok = tok.lower()
            if skip_next:
                skip_next = False
                if low_tok not in {"-f", "--file"}:
                    continue
            if low_tok in {"-e", "--regexp", "-pattern"}:
                skip_next = True
                continue
            if tok.startswith("-"):
                continue
            if skip_pattern:
                skip_pattern = False
                continue
            if _is_secret_read_target(tok):
                return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": f"Blocked shell command reading secret/credential file '{tok}'."}

    # 7b. Whole-environment dumps (tokens such as FIREBASE_TOKEN live in env vars)
    if low in {"env", "printenv", "set", "export", "env.exe"} or (cmd_head in {"printenv", "set", "export"} and len(tokens) == 1) or (
        cmd_head in {"get-childitem", "gci", "dir", "ls", "get-item"} and any(t.rstrip("\\/") in {"env:", "env:*"} for t in toks_low[1:])
    ):
        return {"decision": "BLOCK", "code": "ENV_DUMP", "reason": "Blocked full environment dump (may expose tokens); query a specific non-secret variable instead."}

    # 8. Inline interpreter scripts naming secret files (python -c "open('.env')", node -e ...)
    if cmd_head in INLINE_INTERPRETERS and any(t in {"-c", "-e", "--eval"} for t in toks_low[1:3]):
        if SECRET_NAME_IN_TEXT_RE.search(seg):
            return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": "Blocked inline script referencing a secret/credential file."}

    return None


_DECISION_SEVERITY = {"ALLOW": 0, "ASK": 1, "FORCE_ASK": 2, "BLOCK": 3}


def _evaluate_shell_command(command: str, repo: Path, *, initial_cwd: Path | None = None) -> dict[str, Any]:
    secret_hit = scan_text_for_secrets(command)
    if secret_hit:
        return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked shell command containing potential {secret_hit}."}

    if "\r\n" in command and re.search(r"\b(bash|sh|cat\s*<<)\b", command):
        return {"decision": "BLOCK", "code": "MIXED_LINE_ENDINGS", "reason": "Blocked shell invocation containing CRLF line breaks."}

    active_dir = (initial_cwd or repo).resolve()
    dir_stack: list[Path] = []
    highest: dict[str, Any] | None = None
    for seg in _split_shell_segments(command):
        verdict = _evaluate_shell_segment(seg, repo, active_dir=active_dir)
        active_dir = _advance_active_dir(seg, active_dir, dir_stack)
        if verdict is not None:
            sev = _DECISION_SEVERITY.get(str(verdict.get("decision") or "").upper(), 3)
            if sev >= 3:
                return verdict
            if highest is None or sev > _DECISION_SEVERITY.get(str(highest.get("decision") or "").upper(), 0):
                highest = verdict

    return highest or {"decision": "ALLOW", "code": "OK", "reason": "Shell safety checks passed."}


def _is_destructive_mcp_tool(tool_name: str, tool_input: dict[str, Any]) -> str | None:
    if DESTRUCTIVE_MCP_VERB_RE.search(tool_name):
        return tool_name
    for key in ("ToolName", "toolName", "Name", "tool_name", "name", "tool", "action", "operation", "method", "command"):
        val = tool_input.get(key)
        if isinstance(val, str) and DESTRUCTIVE_MCP_VERB_RE.search(val):
            return val
    for flag in ("delete", "destroy", "purge", "drop", "force"):
        if tool_input.get(flag) is True:
            return flag
    return None


def _installed_repo_from_script() -> Path | None:
    """Return client repo root when running from an installed `<repo>/.agents/scripts/` copy."""
    try:
        sd = Path(__file__).resolve().parent
        parent = sd.parent
        if sd.name == "scripts" and parent.name == ".agents":
            if (parent / "plugin.json").is_file() or (parent / ".antigravity-plugin" / "plugin.json").is_file():
                return None
            return parent.parent.resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    return None


def _is_android_or_harness_dir(d: Path) -> bool:
    """True when `d` is an Android/Gradle repo, a kit checkout, or a genuine installed `.agents` repo."""
    for marker in ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts", "gradlew", "gradlew.bat"):
        if (d / marker).exists():
            return True
    app_dir = d / "app"
    if app_dir.is_dir() and any((app_dir / m).exists() for m in ("build.gradle", "build.gradle.kts")):
        return True
    if (d / "harness_cli.py").is_file() and (d / "agents" / "VERSION").is_file():
        return True
    dot_agents = d / ".agents"
    if dot_agents.is_dir() and any((dot_agents / f).is_file() for f in ("harness.py", "VERSION", "hooks.json")):
        return True
    return False


def _resolve_repo_root(payload: dict[str, Any], cwd: Path | None) -> Path:
    env_harness_repo = os.environ.get("HARNESS_REPO", "").strip()
    if env_harness_repo:
        p = Path(env_harness_repo).expanduser()
        if p.exists():
            return p.resolve()

    installed_repo = _installed_repo_from_script()
    if installed_repo is not None:
        return installed_repo

    explicit_raw: list[Any] = []
    for ws_key in ("workspacePaths", "workspace_paths"):
        raw_ws = payload.get(ws_key)
        if isinstance(raw_ws, str) and raw_ws.strip():
            explicit_raw.append(raw_ws.strip())
        elif isinstance(raw_ws, (list, tuple, set)):
            explicit_raw.extend(x for x in raw_ws if str(x).strip())
    for key in ("cwd", "workspace", "repo"):
        if payload.get(key):
            explicit_raw.append(payload.get(key))
    for env_key in ("ANTIGRAVITY_WORKSPACE", "ANTIGRAVITY_WORKSPACE_ROOT", "GEMINI_PROJECT_DIR", "CLAUDE_PROJECT_DIR"):
        ev = os.environ.get(env_key, "").strip()
        if ev:
            explicit_raw.append(ev)
    if cwd is not None:
        explicit_raw.append(cwd)

    try:
        home_dir: Path | None = Path.home().resolve()
    except (OSError, RuntimeError):
        home_dir = None

    def _find_android_ancestor(cand: Path) -> Path | None:
        for anc in (cand, *cand.parents):
            if anc.name in {".agents", "agents"}:
                continue
            if home_dir is not None and (anc == home_dir or anc in home_dir.parents):
                break
            if _is_android_or_harness_dir(anc):
                return anc
            if (anc / ".git").exists():
                break
        return None

    first_explicit: Path | None = None
    for raw in explicit_raw:
        if not raw:
            continue
        try:
            p = Path(str(raw)).expanduser()
            if not p.exists():
                continue
            cand = p.resolve()
            if not cand.is_dir():
                cand = cand.parent
            if first_explicit is None:
                first_explicit = cand
        except (OSError, RuntimeError, ValueError):
            continue
        matched = _find_android_ancestor(cand)
        if matched is not None:
            return matched

    if first_explicit is not None:
        return first_explicit

    cwd_now = Path.cwd().resolve()
    return _find_android_ancestor(cwd_now) or cwd_now


def _is_relative_target(raw_target: str) -> bool:
    raw_s = str(raw_target or "").strip()
    if not raw_s:
        return False
    if len(raw_s) >= 2 and raw_s[1] == ":" and raw_s[0].isalpha():
        return False
    return not Path(raw_s).expanduser().is_absolute()


def _check_cwd_drift(repo: Path, raw_cwd: str, *, allow_script_root: bool = True) -> dict[str, Any] | None:
    """Block Antigravity CLI #2335 cross-repo Cwd drift targeting a directory outside the active repo."""
    raw_s = str(raw_cwd or "").strip()
    if not raw_s:
        return None
    p = Path(raw_s).expanduser()
    is_win_abs = len(raw_s) >= 2 and raw_s[1] == ":" and raw_s[0].isalpha()
    try:
        cand = p.resolve() if (p.is_absolute() or is_win_abs) else (repo / p).resolve()
    except (OSError, RuntimeError, ValueError):
        return {
            "decision": "BLOCK",
            "code": "CROSS_REPO_CWD_DRIFT",
            "reason": f"Blocked operation targeting invalid working directory '{raw_cwd}' outside active repository '{repo}' (#2335).",
        }
    repo_res = repo.resolve()
    if cand == repo_res or cand.is_relative_to(repo_res):
        return None
    if allow_script_root:
        try:
            script_root = Path(__file__).resolve().parent.parent
            if cand == script_root or cand.is_relative_to(script_root):
                return None
        except (OSError, RuntimeError, ValueError):
            pass
    if _is_agent_scratch_or_artifact_path(str(cand)):
        other = _other_repo_ancestor(cand, repo_res)
        if other is not None:
            return {
                "decision": "BLOCK",
                "code": "CROSS_REPO_CWD_DRIFT",
                "reason": f"Blocked operation targeting working directory '{raw_cwd}' inside another repository '{other}' (#2335).",
            }
        return None
    if _allows_companion_target(repo_res, str(cand))[0]:
        return None
    return {
        "decision": "BLOCK",
        "code": "CROSS_REPO_CWD_DRIFT",
        "reason": f"Blocked operation targeting working directory '{raw_cwd}' outside active repository '{repo}' (#2335).",
    }


def _should_passthrough_non_android_plugin(repo: Path, *, allow_plugin_passthrough: bool) -> bool:
    if not allow_plugin_passthrough:
        return False
    if _installed_repo_from_script() is not None:
        return False
    return not _is_android_or_harness_dir(repo)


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

    # Unwrap Antigravity nested `toolCall: {id, name, args}` envelope as well as flat payloads
    tool_call = payload.get("toolCall") if isinstance(payload.get("toolCall"), dict) else (
        payload.get("tool_call") if isinstance(payload.get("tool_call"), dict) else None
    )
    raw_tool = str(
        (tool_call.get("name") or tool_call.get("tool_name") or tool_call.get("tool") if tool_call else None)
        or payload.get("tool_name")
        or payload.get("tool")
        or payload.get("name")
        or ""
    ).strip()
    norm_tool = raw_tool.lower()
    if norm_tool.startswith("default_api:"):
        norm_tool = norm_tool[len("default_api:") :]
    if not norm_tool:
        return {"decision": "BLOCK", "code": "MISSING_TOOL_NAME", "reason": "Hook payload missing tool name (fail-closed)."}

    raw_input = None
    if tool_call is not None:
        for k in ("args", "arguments", "input", "tool_input", "params"):
            val = tool_call.get(k)
            if val is not None:
                raw_input = val
                break
    if raw_input is None:
        for k in ("tool_input", "arguments", "input", "params"):
            val = payload.get(k)
            if val is not None:
                raw_input = val
                break
    if isinstance(raw_input, str) and raw_input.strip().startswith("{"):
        try:
            parsed_input = json.loads(raw_input)
            if isinstance(parsed_input, dict):
                raw_input = parsed_input
        except ValueError:
            pass
    tool_input: dict[str, Any] = raw_input if isinstance(raw_input, dict) else {}

    repo = _resolve_repo_root(payload, cwd)

    # /btw transient non-mutation guard
    turn_mode = str(
        payload.get("turn_mode")
        or payload.get("turn_kind")
        or os.environ.get("ANTIGRAVITY_TURN_MODE")
        or ""
    ).strip().lower()
    if turn_mode == "btw" and norm_tool not in FILE_READ_TOOLS:
        return {
            "decision": "BLOCK",
            "code": "TRANSIENT_BTW_READONLY",
            "reason": f"Mutating or external tool '{raw_tool}' is blocked inside transient `/btw` side-turns.",
        }

    # Global plugin pass-through for non-Android repositories
    if _should_passthrough_non_android_plugin(repo, allow_plugin_passthrough=allow_plugin_passthrough):
        return {"decision": "ALLOW", "code": "NON_ANDROID_PASSTHROUGH", "reason": "Non-Android repository plugin pass-through."}

    installed_repo = _installed_repo_from_script()
    has_workspace_anchor = bool(
        installed_repo is not None
        or payload.get("workspacePaths")
        or payload.get("workspace_paths")
        or os.environ.get("HARNESS_REPO", "").strip()
    )
    payload_cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""

    # File mutations, moves, renames & deletes
    if norm_tool in FILE_WRITE_TOOLS or norm_tool in FILE_DELETE_MOVE_TOOLS:
        targets: list[str] = []
        path_keys = (
            "TargetFile",
            "Path",
            "AbsolutePath",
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
        for k in ("CodeContent", "ReplacementContent", "Content", "Replacement", "content", "new_str", "new_text", "patch", "diff", "input"):
            v = tool_input.get(k)
            if isinstance(v, str) and v:
                content_parts.append(v)
        for list_key in ("ReplacementChunks", "Edits", "edits"):
            chunks = tool_input.get(list_key)
            if not isinstance(chunks, list):
                continue
            for ch in chunks:
                if not isinstance(ch, dict):
                    continue
                for ck in ("ReplacementContent", "Replacement", "new_string", "new_str"):
                    if isinstance(ch.get(ck), str):
                        content_parts.append(ch[ck])
        combined_content = ("\r\n" if any("\r\n" in part for part in content_parts) else "\n").join(content_parts)
        patch_text = str(tool_input.get("patch") or tool_input.get("diff") or tool_input.get("input") or "")

        if not targets and (norm_tool == "apply_patch" or patch_text):
            patch_body = patch_text or combined_content
            if has_workspace_anchor and payload_cwd.strip():
                patch_targets = _extract_patch_paths(patch_body)
                if any(_is_relative_target(pt) for pt in patch_targets):
                    drift = _check_cwd_drift(repo, payload_cwd, allow_script_root=True)
                    if drift is not None:
                        return drift
            return check_write_safety(repo, "", tool_name="apply_patch", content=combined_content, patch_text=patch_body)

        if has_workspace_anchor and payload_cwd.strip() and any(_is_relative_target(t) for t in targets):
            drift = _check_cwd_drift(repo, payload_cwd, allow_script_root=True)
            if drift is not None:
                return drift

        for t in targets or [""]:
            res = check_write_safety(repo, t, tool_name=norm_tool, content=combined_content, patch_text=patch_text)
            if res.get("decision") != "ALLOW":
                return res
        return {"decision": "ALLOW", "code": "OK", "reason": "File safety checks passed."}

    # Shell commands
    if norm_tool in SHELL_TOOLS:
        initial_shell_cwd: Path | None = None
        for cwd_key in ("Cwd", "WorkingDirectory", "cwd", "workdir", "working_directory", "directory"):
            raw_tool_cwd = tool_input.get(cwd_key)
            if isinstance(raw_tool_cwd, str) and raw_tool_cwd.strip():
                drift = _check_cwd_drift(repo, raw_tool_cwd, allow_script_root=False)
                if drift is not None:
                    return drift
                if initial_shell_cwd is None:
                    initial_shell_cwd = _resolve_cd_path(repo, raw_tool_cwd)
        if has_workspace_anchor and payload_cwd.strip():
            drift = _check_cwd_drift(repo, payload_cwd, allow_script_root=True)
            if drift is not None:
                return drift
        if initial_shell_cwd is None and payload_cwd.strip():
            cand_pc = _resolve_cd_path(repo, payload_cwd)
            dot_agents = (repo / ".agents").resolve()
            if cand_pc != dot_agents and not cand_pc.is_relative_to(dot_agents):
                initial_shell_cwd = cand_pc
        cmd = str(tool_input.get("CommandLine") or tool_input.get("command") or tool_input.get("cmd") or tool_input.get("script") or "")
        return _evaluate_shell_command(cmd, repo, initial_cwd=initial_shell_cwd)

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
        strings = _collect_strings(tool_input)
        for s in strings:
            low_s = s.strip().lower()
            if low_s.startswith("file:") and _is_secret_read_target(low_s.split("?", 1)[0]):
                return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": f"Blocked {raw_tool} opening secret/credential file URL."}
            if re.search(r"^[a-z]+://(?:169\.254\.169\.254|metadata\.google\.internal|\[?fd00:ec2::254\]?)(?:[:/]|$)", low_s):
                return {"decision": "BLOCK", "code": "METADATA_ENDPOINT", "reason": f"Blocked {raw_tool} access to cloud metadata endpoint."}
        all_text = "\n".join(strings)
        secret_hit = scan_text_for_secrets(all_text)
        if secret_hit:
            return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked {raw_tool} call containing potential {secret_hit}."}
        return {"decision": "ALLOW", "code": "OK", "reason": "External URL/browser/image input passed secret check."}

    # File reads: allow source/docs freely, block credential/secret files
    if norm_tool in FILE_READ_TOOLS:
        for k in ("Path", "AbsolutePath", "File", "Uri", "path", "file_path", "target_file", "file", "uri", "url"):
            val = tool_input.get(k)
            if not isinstance(val, str) or not val.strip():
                continue
            if _is_secret_read_target(val):
                return {"decision": "BLOCK", "code": "SECRET_FILE_READ", "reason": f"Blocked read of secret/credential file '{val}'."}
        return {"decision": "ALLOW", "code": "OK", "reason": "Safe read allowed."}

    # Unknown tools: scan string payloads for secrets and allow
    all_text = "\n".join(_collect_strings(tool_input))
    secret_hit = scan_text_for_secrets(all_text)
    if secret_hit:
        return {"decision": "BLOCK", "code": "SECRET_DETECTED", "reason": f"Blocked tool '{raw_tool}' containing potential {secret_hit}."}
    return {"decision": "ALLOW", "code": "OK", "reason": "Tool passed stateless safety check."}


def _configure_utf8_stdio() -> None:
    """Force UTF-8 stdio on Windows (#2332) so non-UTF-8 locales never emit invalid bytes."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _emit_hook_result(decision: str, reason: str) -> int:
    # Antigravity decodes hook stdout with protojson and rejects unknown fields;
    # non-zero exit codes cause Antigravity CLI v1.5.25+ to fail open. Always exit 0.
    # ensure_ascii=True guarantees 7-bit UTF-8-safe protojson output on any Windows codepage (#2332).
    mapped = {"ALLOW": "allow", "BLOCK": "deny", "ASK": "ask", "FORCE_ASK": "force_ask"}.get(decision.upper(), "deny")
    sys.stdout.write(json.dumps({"decision": mapped, "reason": reason}, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 0


def main() -> int:
    _configure_utf8_stdio()
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    raw = sys.stdin.read()
    if not raw.strip():
        return _emit_hook_result("BLOCK", "Empty PreToolUse payload (fail-closed).")
    payload = json.loads(raw)
    res = evaluate_payload(payload, cwd=Path.cwd(), allow_plugin_passthrough=(_installed_repo_from_script() is None))
    decision = str(res.get("decision") or "BLOCK").upper()
    reason = str(res.get("reason") or "Blocked by pre_tool_safety.")
    return _emit_hook_result(decision, reason)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except BaseException as exc:  # #2136 fail-closed outer guard
        _configure_utf8_stdio()
        if isinstance(exc, SystemExit):
            if exc.code not in (None, 0):
                sys.stdout.write(json.dumps({"decision": "deny", "reason": f"Safety hook exited abnormally ({exc.code})."}, ensure_ascii=True) + "\n")
                sys.stdout.flush()
            raise SystemExit(0)
        reason = f"Safety hook failed closed ({type(exc).__name__}: {exc})."
        sys.stdout.write(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=True) + "\n")
        sys.stdout.flush()
        raise SystemExit(0)
