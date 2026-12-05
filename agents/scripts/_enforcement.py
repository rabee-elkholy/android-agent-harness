"""Detect the enforcement capability actually installed for Google Antigravity and CLI fallback."""
from __future__ import annotations

import json
import re
import shlex
import shutil
from pathlib import Path

_PY_EXE_NAME_RE = re.compile(r"(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?", re.I)
_ALLOWED_PY_FLAGS_RE = re.compile(r"^-(?:3(?:\.\d+)?|[SuBE]+)$")


def _tokenize_hook_command(command: str) -> list[str]:
    raw = str(command or "").strip()
    if not raw:
        return []
    try:
        parts = shlex.split(raw, posix=False)
    except ValueError:
        return []
    cleaned: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in ("'", '"'):
            part = part[1:-1]
        cleaned.append(part)
    return cleaned


def parse_python_hook_command(command: str) -> tuple[str, tuple[str, ...], str] | None:
    """Parse `<python|py> [safe-flags...] <script.py>` without rejecting `py -3`, `-S`, or quoted paths."""
    tokens = _tokenize_hook_command(command)
    if len(tokens) < 2:
        return None
    exe = tokens[0].strip()
    if not exe:
        return None
    exe_name = Path(exe.replace("\\", "/")).name
    if not _PY_EXE_NAME_RE.fullmatch(exe_name):
        return None
    flags: list[str] = []
    for mid in tokens[1:-1]:
        if not _ALLOWED_PY_FLAGS_RE.fullmatch(mid):
            return None
        flags.append(mid)
    script = tokens[-1].strip()
    if not script or script.startswith("-"):
        return None
    return exe, tuple(flags), script


def _executable_exists(exe: str) -> bool:
    if shutil.which(exe):
        return True
    try:
        p = Path(exe)
        return p.is_file() and not p.is_dir()
    except OSError:
        return False


def _antigravity_hooks_valid(root: Path) -> bool:
    """Validate installed interception configuration, not host execution attestation."""
    try:
        data = json.loads((root / ".agents/hooks.json").read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict):
            return False
        required = {
            "run_command",
            "read_file",
            "write_file",
            "edit_file",
            "write_to_file",
            "replace_file_content",
            "multi_replace_file_content",
            "call_mcp_tool",
            "invoke_subagent",
            "define_subagent",
            "send_message",
            "run_workflow",
        }
        covered = set()
        expected_script = (root / ".agents/scripts/pre_tool_safety.py").resolve()
        for group in data.values():
            if not isinstance(group, dict) or group.get("enabled") is not True:
                continue
            for entry in group.get("PreToolUse", []):
                if not isinstance(entry, dict):
                    continue
                matcher = re.compile(str(entry.get("matcher") or "(?!)"))
                for hook in entry.get("hooks", []):
                    if not isinstance(hook, dict) or hook.get("type") != "command":
                        continue
                    parsed = parse_python_hook_command(str(hook.get("command") or ""))
                    if parsed is None:
                        continue
                    exe, _flags, raw_script = parsed
                    script = Path(raw_script)
                    script = script if script.is_absolute() else root / ".agents" / script
                    if script.resolve() != expected_script or not script.is_file():
                        continue
                    if not _executable_exists(exe) or not isinstance(hook.get("timeout"), (int, float)) or hook["timeout"] <= 0:
                        continue
                    covered.update(tool for tool in required if matcher.fullmatch(tool))
        return required <= covered
    except (OSError, ValueError, TypeError, re.error):
        return False


def detect(repo: Path, tools: list[str] | None = None) -> dict:
    root = repo.resolve()
    if tools is None:
        answers_file = root / ".harness-setup" / "answers.json"
        if answers_file.is_file():
            try:
                data = json.loads(answers_file.read_text(encoding="utf-8-sig"))
                tools = data.get("tools")
            except (OSError, ValueError):
                pass
        if not tools and (root / ".agents/hooks.json").is_file():
            tools = ["antigravity"]

    selected = sorted({str(item).strip().lower() for item in (tools or []) if str(item).strip()})
    by_host: dict[str, str] = {}
    for host in selected:
        if host in {"antigravity", "gemini-antigravity"}:
            hard = _antigravity_hooks_valid(root)
        else:
            hard = False
        by_host[host] = "HARD_ENFORCED" if hard else "RULE_ENFORCED"
    # Executable hooks can hard-enforce covered file/command mutations, but the
    # current adapters cannot cryptographically distinguish a conversational
    # user approval from agent-authored text. The universal tier is therefore
    # honestly rule-enforced even when mutation coverage is hard-enforced.
    return {
        "schema_version": 1,
        "overall": "RULE_ENFORCED",
        "approval_trust": "RULE_ENFORCED",
        "mutation_boundary_by_host": by_host,
        "by_host": by_host,
        "selected_tools": selected,
    }
