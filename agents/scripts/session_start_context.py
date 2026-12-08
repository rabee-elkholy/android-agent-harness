"""One-shot SessionStart context anchor for Android Agent Harness v2.

Injects a compact (<5,000-char) project rules digest from
`.agents/project-context/developer-instructions.json` and `project-notes.md`
once per session via Antigravity's native `SessionStart` hook contract.
Runs zero times during tool execution (0 ms impact on reads, MCP, or edits).

Zero external dependencies (Python 3.10+ stdlib only).
"""
from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Any

MAX_CHARS = 5000


def _configure_utf8_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _installed_repo_from_script() -> Path | None:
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
    for marker in ("settings.gradle", "settings.gradle.kts", "build.gradle", "build.gradle.kts", "gradlew", "gradlew.bat"):
        if (d / marker).exists():
            return True
    app_dir = d / "app"
    if app_dir.is_dir() and any((app_dir / m).exists() for m in ("build.gradle", "build.gradle.kts")):
        return True
    if (d / "harness_cli.py").is_file() and (d / "agents" / "VERSION").is_file():
        return True
    dot_agents = d / ".agents"
    return dot_agents.is_dir() and any((dot_agents / f).is_file() for f in ("harness.py", "VERSION", "hooks.json"))


def _resolve_repo_root(payload: dict[str, Any]) -> Path:
    env_repo = os.environ.get("HARNESS_REPO", "").strip()
    if env_repo:
        p = Path(env_repo).expanduser()
        if p.exists():
            return p.resolve()

    installed = _installed_repo_from_script()
    if installed is not None:
        return installed

    candidates: list[str] = []
    for ws_key in ("workspacePaths", "workspace_paths"):
        raw_ws = payload.get(ws_key)
        if isinstance(raw_ws, str) and raw_ws.strip():
            candidates.append(raw_ws.strip())
        elif isinstance(raw_ws, (list, tuple)):
            candidates.extend(str(x).strip() for x in raw_ws if str(x).strip())
    for key in ("cwd", "workspace", "repo"):
        if payload.get(key):
            candidates.append(str(payload[key]).strip())

    for raw in candidates:
        try:
            cand = Path(raw).expanduser().resolve()
            if cand.is_file():
                cand = cand.parent
            if _is_android_or_harness_dir(cand):
                return cand
        except (OSError, RuntimeError, ValueError):
            continue

    cwd_now = Path.cwd().resolve()
    for anc in (cwd_now, *cwd_now.parents):
        if _is_android_or_harness_dir(anc):
            return anc
    return cwd_now


def _read_git_policy(repo: Path) -> str:
    prod_py = repo / ".agents" / "scripts" / "_product.py"
    if not prod_py.is_file():
        return "never"
    try:
        m = re.search(r"""(?m)^GIT_POLICY\s*=\s*["']([^"']+)["']""", prod_py.read_text(encoding="utf-8", errors="ignore"))
        return m.group(1).strip().lower() if m else "never"
    except OSError:
        return "never"


def _read_version(repo: Path) -> str:
    for p in (repo / ".agents" / "VERSION", repo / "agents" / "VERSION"):
        if p.is_file():
            try:
                v = p.read_text(encoding="utf-8", errors="ignore").strip()
                if v:
                    return v
            except OSError:
                pass
    return "2.0.2"


def _read_companions(repo: Path) -> list[str]:
    comp_file = repo / ".agents" / "project-context" / "companion-workspaces.json"
    if not comp_file.is_file():
        return []
    try:
        data = json.loads(comp_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    out: list[str] = []
    for item in (data.get("workspaces") or []) if isinstance(data, dict) else []:
        if not isinstance(item, dict):
            continue
        path_s = str(item.get("path") or "").strip()
        if not path_s:
            continue
        label = str(item.get("label") or Path(path_s).name).strip()
        pol = str(item.get("git_policy") or "ask").strip().lower()
        out.append(f"{label} ({path_s}, git_policy={pol})")
    return out


def _format_scope(raw_scope: Any) -> str:
    if isinstance(raw_scope, dict):
        kind = str(raw_scope.get("kind") or "GLOBAL").upper()
        val = str(raw_scope.get("value") or "*").strip()
        return kind if val in ("*", "") else f"{kind}:{val.split('.')[-1]}"
    s = str(raw_scope or "GLOBAL").strip()
    return s or "GLOBAL"


def _load_active_instructions(repo: Path) -> list[tuple[str, str]]:
    inst_file = repo / ".agents" / "project-context" / "developer-instructions.json"
    if not inst_file.is_file():
        return []
    try:
        data = json.loads(inst_file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return []
    items = data.get("instructions") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    active: list[tuple[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or ("REVOKED" if item.get("active") is False else "ACTIVE")).strip().upper()
        if status != "ACTIVE":
            continue
        text = " ".join(str(item.get("text") or "").split())
        if text:
            active.append((_format_scope(item.get("scope")), text))
    return active


def _summarize_notes(repo: Path) -> tuple[bool, list[str]]:
    notes_file = repo / ".agents" / "project-context" / "project-notes.md"
    if not notes_file.is_file():
        return False, []
    try:
        raw = notes_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False, []
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
    if not lines:
        return False, []
    # Skip uncustomized starter scaffold
    if len(lines) <= 8 and any("Add permanent project notes" in ln or "template" in ln.lower() for ln in lines):
        return False, []

    highlights: list[str] = []
    for ln in lines:
        if ln.startswith("## "):
            highlights.append(ln.lstrip("# ").strip())
        elif re.search(r"\*\*(?:Authoritative Issue Tracker|Verification|Integration Branch|Canonical Backend)\*\*", ln, re.I):
            cleaned = re.sub(r"\s+", " ", ln.lstrip("- ").strip())
            highlights.append(cleaned[:180])
    return True, highlights[:10]


def build_session_message(repo: Path) -> str:
    """Build a compact rules digest strictly <= MAX_CHARS, or empty string when none exist."""
    active_rules = _load_active_instructions(repo)
    has_notes, note_highlights = _summarize_notes(repo)
    if not active_rules and not has_notes:
        return ""

    version = _read_version(repo)
    git_policy = _read_git_policy(repo)
    companions = _read_companions(repo)

    header_lines = [
        f"[Android Agent Harness v{version} — Project Rules Anchor]",
        f"Repo: {repo.name} | Mobile GIT_POLICY={git_policy}",
    ]
    if companions:
        header_lines.append("Companions: " + "; ".join(companions))

    footer = (
        "Delivery Protocol: Follow these rules on every edit. For multi-file production changes, "
        "run `python .agents/harness.py check`, `test --all` (or `gradle ...`), `android-ui` preview check "
        "on Compose edits, and a `git diff` review via `.agents/skills/android-code-review/SKILL.md`."
    )

    notes_block: list[str] = []
    if has_notes:
        notes_block.append("Project Notes (.agents/project-context/project-notes.md):")
        for h in note_highlights:
            notes_block.append(f"- {h}")

    header_txt = "\n".join(header_lines)
    notes_txt = "\n".join(notes_block)
    overhead = len(header_txt) + len(notes_txt) + len(footer) + 120

    parts: list[str] = [header_txt]
    if active_rules:
        avail = max(400, MAX_CHARS - overhead)
        per_rule_cap = max(80, min(220, (avail // len(active_rules)) - 18))
        parts.append(f"Active Developer Instructions ({len(active_rules)} rules — full file: .agents/project-context/developer-instructions.json):")
        used = sum(len(p) + 1 for p in parts) + len(notes_txt) + len(footer) + 80
        omitted = 0
        for idx, (scope, text) in enumerate(active_rules, start=1):
            clipped = text if len(text) <= per_rule_cap else text[: per_rule_cap - 3].rstrip() + "..."
            entry = f"{idx}. [{scope}] {clipped}"
            if used + len(entry) + 1 > MAX_CHARS - 60:
                omitted = len(active_rules) - idx + 1
                break
            parts.append(entry)
            used += len(entry) + 1
        if omitted:
            parts.append(f"... (+{omitted} more rule(s); read .agents/project-context/developer-instructions.json)")

    if notes_txt:
        parts.append(notes_txt)
    parts.append(footer)
    msg = "\n".join(parts)
    if len(msg) > MAX_CHARS:
        msg = msg[: MAX_CHARS - 3].rstrip() + "..."
    return msg


def evaluate_session_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = payload if isinstance(payload, dict) else {}
    repo = _resolve_repo_root(data)
    if _installed_repo_from_script() is None and not _is_android_or_harness_dir(repo):
        return {}
    msg = build_session_message(repo)
    if not msg:
        return {}
    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": msg,
                }
            }
        ]
    }


def main() -> int:
    _configure_utf8_stdio()
    raw = sys.stdin.read()
    payload: dict[str, Any] = {}
    if raw.strip():
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                payload = loaded
        except ValueError:
            payload = {}
    result = evaluate_session_start(payload)
    sys.stdout.write(json.dumps(result, ensure_ascii=True) + "\n")
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit as exc:
        if exc.code not in (None, 0):
            _configure_utf8_stdio()
            sys.stdout.write("{}\n")
            sys.stdout.flush()
        raise SystemExit(0)
    except BaseException:
        _configure_utf8_stdio()
        sys.stdout.write("{}\n")
        sys.stdout.flush()
        raise SystemExit(0)
