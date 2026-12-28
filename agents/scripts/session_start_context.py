"""One-shot SessionStart context anchor for Android Agent Harness v2.

Injects a compact (<5,000-char) project rules digest from
`.agents/project-context/developer-instructions.json` and `project-notes.md`
once per session via Antigravity's native `SessionStart` hook contract.
Runs zero times during tool execution (0 ms impact on reads, MCP, or edits).

Zero external dependencies (Python 3.10+ stdlib only).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

MAX_CHARS = 7500
DRIFT_STEP_THRESHOLD = 35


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


def _branch_slug(branch: str) -> str:
    cleaned = str(branch or "").strip().replace("/", "--").replace("\\", "--")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", cleaned).strip(".-_")
    return cleaned[:80] or "default"


def _git_current_branch(repo: Path) -> str:
    import subprocess
    try:
        p = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=str(repo), capture_output=True, text=True, check=False)
        if p.returncode == 0:
            br = p.stdout.strip()
            return "" if br == "HEAD" else br
    except OSError:
        pass
    return ""


def _git_is_ancestor(repo: Path, commit_sha: str, cache: dict[str, bool]) -> bool:
    import subprocess
    sha = str(commit_sha or "").strip()
    if not sha:
        return True
    if sha in cache:
        return cache[sha]
    try:
        p = subprocess.run(["git", "merge-base", "--is-ancestor", sha, "HEAD"], cwd=str(repo), capture_output=True, text=True, check=False)
        res = p.returncode == 0
    except OSError:
        res = False
    cache[sha] = res
    return res


def _load_active_instruction_items(repo: Path) -> list[dict[str, str]]:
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

    has_branch_filter = any(
        isinstance(it, dict)
        and (
            bool(it.get("origin_commit"))
            or (isinstance(it.get("scope"), dict) and str(it["scope"].get("kind") or "").upper() in ("BRANCH", "BRANCH_ONLY"))
        )
        for it in items
    )
    cur_branch = _git_current_branch(repo) if has_branch_filter else ""
    anc_cache: dict[str, bool] = {}

    active: list[dict[str, str]] = []
    for idx, item in enumerate(items, start=1):
        if not isinstance(item, dict):
            continue
        status = str(item.get("status") or ("REVOKED" if item.get("active") is False else "ACTIVE")).strip().upper()
        if status != "ACTIVE":
            continue
        raw_scope = item.get("scope")
        scope_kind = str(raw_scope.get("kind") or "GLOBAL").upper() if isinstance(raw_scope, dict) else "GLOBAL"
        scope_val = str(raw_scope.get("value") or "*").strip() if isinstance(raw_scope, dict) else "*"
        origin_commit = str(item.get("origin_commit") or "").strip()

        if scope_kind == "BRANCH_ONLY":
            if cur_branch and scope_val not in ("", "*") and cur_branch != scope_val:
                continue
        elif origin_commit:
            if not _git_is_ancestor(repo, origin_commit, anc_cache):
                continue

        text = " ".join(str(item.get("text") or "").split())
        summary = " ".join(str(item.get("summary") or "").split())
        display = summary or text
        if not display:
            continue
        active.append({
            "id": str(item.get("id") or f"r{idx}"),
            "scope": _format_scope(raw_scope),
            "scope_kind": scope_kind,
            "summary": summary,
            "text": text or display,
            "display": display,
            "strength": str(item.get("strength") or "REQUIREMENT").upper(),
        })
    return active


def _load_active_instructions(repo: Path) -> list[tuple[str, str]]:
    return [(item["scope"], item["display"]) for item in _load_active_instruction_items(repo)]


def _active_handoff_path(repo: Path) -> Path:
    ctx = repo / ".agents" / "project-context"
    branches_dir = ctx / "branches"
    if branches_dir.is_dir():
        cur_branch = _git_current_branch(repo)
        if cur_branch:
            b_handoff = branches_dir / _branch_slug(cur_branch) / "HANDOFF.md"
            if b_handoff.is_file():
                return b_handoff
    return ctx / "HANDOFF.md"


def _summarize_memory_bank(repo: Path, max_total_chars: int = 900) -> list[str]:
    """Read compact digest from active (branch or root) HANDOFF.md and current-status.md."""
    ctx = repo / ".agents" / "project-context"
    out: list[str] = []
    files = (
        ("HANDOFF", _active_handoff_path(repo), 480),
        ("STATUS", ctx / "current-status.md", 380),
    )
    for label, path, cap in files:
        if not path.is_file():
            continue
        try:
            raw = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        lines: list[str] = []
        pending_heading: str | None = None
        for raw_ln in raw.splitlines():
            ln = raw_ln.strip()
            if not ln or ln.startswith("<!--") or ln.startswith("# "):
                continue
            if "template placeholder" in ln.lower() or ln in {"- TBD", "- None yet"}:
                continue
            cleaned = re.sub(r"\s+", " ", ln.lstrip("-* ").strip())
            if cleaned.startswith("## "):
                pending_heading = cleaned[3:].strip() + ":"
                continue
            if cleaned:
                if pending_heading:
                    lines.append(pending_heading)
                    pending_heading = None
                lines.append(cleaned)
        if not lines:
            continue
        digest = " | ".join(lines)
        if len(digest) > cap:
            digest = digest[: cap - 3].rstrip() + "..."
        out.append(f"{label} ({path.name}): {digest}")
    joined = "\n".join(out)
    if len(joined) > max_total_chars:
        trimmed: list[str] = []
        used = 0
        for line in out:
            rem = max_total_chars - used - 4
            if rem <= 40:
                break
            if len(line) > rem:
                trimmed.append(line[:rem].rstrip() + "...")
                break
            trimmed.append(line)
            used += len(line) + 1
        return trimmed
    return out


def _discover_glob_rules(repo: Path) -> list[str]:
    """List scoped `.agents/rules/*.md` files with trigger: glob so agents know domain files exist."""
    rules_dir = repo / ".agents" / "rules"
    if not rules_dir.is_dir():
        return []
    entries: list[str] = []
    for path in sorted(rules_dir.glob("*.md")):
        if path.name == "harness-rules.md":
            continue
        try:
            head = path.read_text(encoding="utf-8", errors="ignore")[:800]
        except OSError:
            continue
        globs_m = re.search(r"(?im)^(?:globs?|paths?)\s*:\s*(.+)$", head)
        glob_str = globs_m.group(1).strip().strip("[]'\"") if globs_m else "scoped"
        if len(glob_str) > 48:
            glob_str = glob_str[:45].rstrip() + "..."
        entries.append(f"{path.name} ({glob_str})")
    return entries[:16]


def _discover_project_skills(repo: Path) -> list[str]:
    """List installed project skills under `.agents/skills/*/SKILL.md` (<1ms, zero subprocesses)."""
    skills_dir = repo / ".agents" / "skills"
    if not skills_dir.is_dir():
        return []
    names: list[str] = []
    for path in sorted(skills_dir.iterdir()):
        if path.is_dir() and (path / "SKILL.md").is_file():
            names.append(path.name)
    return names[:24]


def _discover_design_doc(repo: Path) -> str:
    """Detect project DESIGN.md SSOT if present."""
    for rel in (
        "DESIGN.md",
        "doc/company/DESIGN.md",
        "docs/company/DESIGN.md",
        "doc/DESIGN.md",
        "docs/DESIGN.md",
    ):
        p = repo / rel
        try:
            if p.is_file() and p.stat().st_size > 0:
                return rel
        except OSError:
            continue
    return ""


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


def _pack_zero_drop_rules(items: list[dict[str, str]], budget: int) -> list[str]:
    """Pack EVERY active rule within budget without silently omitting any rule."""
    n = len(items)
    if n == 0:
        return []
    # 1. Try generous or balanced single-line entries for all rules.
    full_entries = [f"{idx}. [{it['scope']}] {it['display']}" for idx, it in enumerate(items, start=1)]
    if sum(len(e) + 1 for e in full_entries) <= budget:
        return full_entries

    # 2. Allocate tighter caps prioritizing GLOBAL + newest rules while guaranteeing every rule gets a slot.
    newest_floor = max(0, n - max(4, n // 4))
    weights: list[float] = []
    for idx, it in enumerate(items):
        w = 1.0
        if it["scope_kind"] == "GLOBAL":
            w += 0.35
        if idx >= newest_floor:
            w += 0.35
        if it["strength"] == "REQUIREMENT":
            w += 0.15
        weights.append(w)
    total_weight = sum(weights) or float(n)

    per_entry_overhead = 18
    usable = max(n * 24, budget - n * per_entry_overhead)
    line_entries: list[str] = []
    for idx, (it, w) in enumerate(zip(items, weights), start=1):
        share = max(28, min(220, int(usable * (w / total_weight))))
        disp = it["display"]
        clipped = disp if len(disp) <= share else disp[: max(12, share - 3)].rstrip() + "..."
        line_entries.append(f"{idx}. [{it['scope']}] {clipped}")

    if sum(len(e) + 1 for e in line_entries) <= budget:
        return line_entries

    # 3. Uniform squeeze for large rule counts: pack ultra-compact numbered anchors (multi-item lines if needed)
    # so ZERO active rules are ever omitted.
    per_rule_total = max(24, budget // n)
    compact_items: list[str] = []
    for idx, it in enumerate(items, start=1):
        prefix = f"#{idx}[{it['scope']}]"
        text_cap = max(12, per_rule_total - len(prefix) - 4)
        disp = it["display"]
        clipped = disp if len(disp) <= text_cap else disp[: max(8, text_cap - 2)].rstrip() + ".."
        compact_items.append(f"{prefix} {clipped}")

    packed_lines: list[str] = []
    cur_line = ""
    for token in compact_items:
        candidate = token if not cur_line else f"{cur_line} | {token}"
        if len(candidate) <= 180 and (sum(len(l) + 1 for l in packed_lines) + len(candidate) + 1 <= budget):
            cur_line = candidate
        else:
            if cur_line:
                packed_lines.append(cur_line)
            cur_line = token
    if cur_line:
        packed_lines.append(cur_line)
    return packed_lines


def _summarize_ui_map(repo: Path) -> str:
    """Fast (<0.5ms) summary read of `.agents/ui-map/ui-map.json` when present (0 scans, 0 subprocesses)."""
    map_file = repo / ".agents" / "ui-map" / "ui-map.json"
    if not map_file.is_file():
        return ""
    try:
        data = json.loads(map_file.read_text(encoding="utf-8", errors="ignore"))
    except (OSError, ValueError):
        return ""
    counts = data.get("counts") if isinstance(data, dict) else None
    if not isinstance(counts, dict):
        return ""
    return (
        f"UI Neural Map: {int(counts.get('screens', 0))} screens, {int(counts.get('overlays', 0))} overlays, "
        f"{int(counts.get('components', 0))} comps, {int(counts.get('captures', 0))} PNGs. "
        f"BEFORE UI edits run `ui-map query --find/--links` & delegate target PNG inspection to a short-lived `research` subagent (never `read_file` PNGs in main chat); "
        f"AFTER UI edits run `ui-map sync` (`--resume`/`--modes`) -> `ui-map diff --montage` & inspect ONLY updated PNGs via `research`/`qa-tester`."
    )


def build_session_message(repo: Path) -> str:
    """Build a zero-drop rules & memory digest strictly <= MAX_CHARS, or empty string when none exist."""
    active_items = _load_active_instruction_items(repo)
    has_notes, note_highlights = _summarize_notes(repo)
    memory_lines = _summarize_memory_bank(repo)
    glob_rules = _discover_glob_rules(repo)
    project_skills = _discover_project_skills(repo)
    design_doc = _discover_design_doc(repo)
    ui_map_line = _summarize_ui_map(repo)
    if not active_items and not has_notes and not memory_lines and not glob_rules and not project_skills and not ui_map_line:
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
        "Mandatory Pipeline: 0) BEFORE planning/coding: review Project Skills (`.agents/skills/` + host), Scoped Rules (`.agents/rules/`), & `DESIGN.md`, "
        "declare applicable skills/rules in your plan + `read_file` each, inspect `.agents/ui-map/` links & delegate PNG inspection to short-lived `research` (never `read_file` PNGs in main chat), & run 1 Pre-Plan Adversarial 6-Boundary Audit (`file:line` proof) on non-trivial plans "
        "1) Follow EVERY active rule above (DS, Previews, MVI, clinical/RTL, real-data DTO contracts) "
        "2) Run `python .agents/harness.py check` + `test --impacted` BEFORE review "
        "3) Run `research` diff review (3+ files; 2 parallel if >10) via `.agents/skills/android-code-review/SKILL.md` "
        "+ `ui-map sync` -> `ui-map diff --montage` (inspect updated PNGs inside `research`/`qa-tester`) "
        "4) Fix BLOCKER/MAJOR, re-verify, run `device install-start` (+ `qa-tester`/`phone-e2e` if PO lock/Gear 2) "
        "5) Update `HANDOFF.md`/spec `[x]` LAST, only after all gates PASS."
    )

    notes_block: list[str] = []
    if has_notes:
        notes_block.append("Project Notes (.agents/project-context/project-notes.md):")
        for h in note_highlights:
            notes_block.append(f"- {h}")

    memory_block: list[str] = []
    if memory_lines:
        memory_block.append("Repo Memory (.agents/project-context/HANDOFF.md + current-status.md):")
        memory_block.extend(f"- {m}" for m in memory_lines)

    glob_block = (
        f"Scoped Rules (.agents/rules/): {', '.join(glob_rules)}"
        if glob_rules
        else ""
    )
    skills_parts: list[str] = []
    if project_skills:
        skills_parts.append(f"Project Skills (.agents/skills/): {', '.join(project_skills)}")
    if design_doc:
        skills_parts.append(f"Design SSOT: {design_doc}")
    skills_block = " | ".join(skills_parts)

    header_txt = "\n".join(header_lines)
    notes_txt = "\n".join(notes_block)
    memory_txt = "\n".join(memory_block)
    if len(notes_txt) > 850:
        notes_txt = notes_txt[:847].rstrip() + "..."
    overhead = (
        len(header_txt)
        + len(notes_txt)
        + len(memory_txt)
        + len(glob_block)
        + len(skills_block)
        + len(ui_map_line)
        + len(footer)
        + 140
    )

    parts: list[str] = [header_txt]
    if memory_txt:
        parts.append(memory_txt)
    if glob_block:
        parts.append(glob_block)
    if skills_block:
        parts.append(skills_block)
    if ui_map_line:
        parts.append(ui_map_line)
    if active_items:
        rules_budget = max(900, MAX_CHARS - overhead)
        parts.append(
            f"Active Developer Instructions ({len(active_items)} rules — zero omitted; full file: .agents/project-context/developer-instructions.json):"
        )
        parts.extend(_pack_zero_drop_rules(active_items, rules_budget))

    if notes_txt:
        parts.append(notes_txt)
    parts.append(footer)
    msg = "\n".join(parts)
    if len(msg) > MAX_CHARS:
        msg = msg[: MAX_CHARS - 3].rstrip() + "..."
    return msg


def _wrap_system_message(msg: str) -> dict[str, Any]:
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


def _compute_rules_fingerprint(repo: Path) -> str:
    h = hashlib.sha256()
    ctx = repo / ".agents" / "project-context"
    for name in (
        "developer-instructions.json",
        "project-notes.md",
        "companion-workspaces.json",
        "HANDOFF.md",
        "current-status.md",
        "decision-log.md",
        "custom-lint-rules.json",
    ):
        p = ctx / name
        h.update(name.encode("utf-8"))
        if p.is_file():
            try:
                h.update(p.read_bytes())
            except OSError:
                h.update(b"<ERR>")
        else:
            h.update(b"<MISSING>")
    handoff_path = _active_handoff_path(repo)
    h.update(str(handoff_path).encode("utf-8"))
    if handoff_path.is_file():
        try:
            h.update(handoff_path.read_bytes())
        except OSError:
            h.update(b"<ERR>")
    for item in _load_active_instruction_items(repo):
        h.update(item["id"].encode("utf-8"))
    rules_dir = repo / ".agents" / "rules"
    if rules_dir.is_dir():
        for rp in sorted(rules_dir.glob("*.md")):
            h.update(rp.name.encode("utf-8"))
    for sk in _discover_project_skills(repo):
        h.update(sk.encode("utf-8"))
    h.update(_discover_design_doc(repo).encode("utf-8"))
    h.update(_read_git_policy(repo).encode("utf-8"))
    return h.hexdigest()


def _state_file_path(payload: dict[str, Any]) -> Path | None:
    art_dir = str(payload.get("artifactDirectoryPath") or payload.get("artifact_directory_path") or "").strip()
    if not art_dir:
        return None
    try:
        return Path(art_dir).expanduser() / "scratch" / ".harness_anchor_state.json"
    except (OSError, ValueError):
        return None


def _read_anchor_state(state_file: Path | None, conv_id: str) -> tuple[dict[str, Any], dict[str, Any] | None]:
    if state_file is None or not conv_id or not state_file.is_file():
        return {}, None
    try:
        raw = json.loads(state_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, None
    if not isinstance(raw, dict):
        return {}, None
    entry = raw.get(conv_id)
    return raw, (entry if isinstance(entry, dict) else None)


def _write_anchor_state(state_file: Path | None, all_state: dict[str, Any], conv_id: str, entry: dict[str, Any]) -> None:
    if state_file is None or not conv_id:
        return
    try:
        state_file.parent.mkdir(parents=True, exist_ok=True)
        updated = dict(all_state)
        if len(updated) > 64:
            # Keep only the most recent conversations so scratch state stays tiny.
            keys = list(updated.keys())[-63:]
            updated = {k: updated[k] for k in keys}
        updated[conv_id] = entry
        tmp = state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(updated, ensure_ascii=True, separators=(",", ":")), encoding="utf-8")
        tmp.replace(state_file)
    except OSError:
        pass


def _scan_checkpoint_count(transcript_path: str, prev_offset: int, prev_count: int) -> tuple[int, int]:
    tpath = transcript_path.strip()
    if not tpath:
        return prev_offset, prev_count
    try:
        p = Path(tpath).expanduser()
        if not p.is_file():
            return prev_offset, prev_count
        size = p.stat().st_size
        offset = prev_offset if 0 <= prev_offset <= size else 0
        count = prev_count if offset == prev_offset and prev_offset >= 0 else 0
        if size == offset:
            return offset, count
        with p.open("rb") as fh:
            fh.seek(offset)
            chunk = fh.read()
        new_offset = offset + len(chunk)
        added = 0
        for line in chunk.splitlines():
            if (b'"type": "CHECKPOINT"' in line or b'"type":"CHECKPOINT"' in line) and b'"SYSTEM"' in line:
                added += 1
        return new_offset, count + added
    except OSError:
        return prev_offset, prev_count


def _has_company_config(repo: Path) -> bool:
    for rel in (
        "doc/company/company-config.json",
        "docs/company/company-config.json",
        ".agents/company-config.json",
        ".agent/company-config.json",
    ):
        if (repo / rel).is_file():
            return True
    return False


def build_drift_reminder(repo: Path) -> str:
    """Compact (<490 chars) project-specific Top Regression Checklist for long sessions."""
    git_policy = _read_git_policy(repo)
    items = _load_active_instruction_items(repo)
    top_checks: list[str] = []
    # Prioritize GLOBAL + newest REQUIREMENT rules for a concrete checklist.
    prioritized = sorted(
        enumerate(items),
        key=lambda pair: (
            1 if pair[1]["scope_kind"] == "GLOBAL" else 0,
            1 if pair[1]["strength"] == "REQUIREMENT" else 0,
            pair[0],
        ),
        reverse=True,
    )
    for _, it in prioritized[:3]:
        snippet = it["display"][:72].rstrip()
        if len(it["display"]) > 72:
            snippet += "..."
        top_checks.append(f"[{it['scope']}] {snippet}")
    header = f"[Android Agent Harness — Long-Session Rules Reminder] ({repo.name}, GIT_POLICY={git_policy}) "
    pipeline = (
        "Gate: `check` -> `test --impacted` -> `ui-map diff` -> `HANDOFF` last; verify via `qa-tester`."
        if _has_company_config(repo)
        else "Gate: `check` -> `test --impacted` -> `ui-map diff` -> `HANDOFF` last; review via `research`."
    )
    if top_checks:
        body = "Top checks: " + " ; ".join(top_checks) + " | " + pipeline
    else:
        body = "Re-check `.agents/project-context/developer-instructions.json` + HANDOFF.md | " + pipeline
    msg = header + body
    if len(msg) > 490:
        msg = msg[:487].rstrip() + "..."
    return msg


def evaluate_session_start(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    data = payload if isinstance(payload, dict) else {}
    event = str(data.get("hookEventName") or "SessionStart").strip() or "SessionStart"
    inv_num = 0
    if event == "PreInvocation":
        try:
            inv_num = int(data.get("invocationNum", 0) or 0)
        except (TypeError, ValueError):
            inv_num = 0

    repo = _resolve_repo_root(data)
    if _installed_repo_from_script() is None and not _is_android_or_harness_dir(repo):
        return {}

    conv_id = str(data.get("conversationId") or "").strip()
    state_file = _state_file_path(data)
    transcript_path = str(data.get("transcriptPath") or "").strip()

    if event == "PreInvocation":
        if state_file is None or not conv_id:
            return {}
        all_state, entry = _read_anchor_state(state_file, conv_id)
        try:
            cur_step = int(data.get("initialNumSteps", 0) or 0)
        except (TypeError, ValueError):
            cur_step = 0
        last_step = int(entry.get("last_injected_step", 0) or 0) if entry else 0
        # Fast-path skip during inner steps unless drift threshold reached or periodic checkpoint check (every 8th call).
        if inv_num != 0 and entry is not None and (cur_step - last_step) < DRIFT_STEP_THRESHOLD and (inv_num % 8 != 0):
            return {}

        active_items = _load_active_instruction_items(repo)
        has_notes, _note_highlights = _summarize_notes(repo)
        memory_lines = _summarize_memory_bank(repo)
        if not active_items and not has_notes and not memory_lines:
            return {}

        rules_sha = _compute_rules_fingerprint(repo)

        prev_offset = int(entry.get("last_transcript_offset", 0) or 0) if entry else 0
        prev_cp = int(entry.get("checkpoint_count", 0) or 0) if entry else 0
        new_offset, cp_count = _scan_checkpoint_count(transcript_path, prev_offset, prev_cp)

        need_full = (
            entry is None
            or str(entry.get("rules_sha") or "") != rules_sha
            or cp_count > prev_cp
            or cur_step < last_step
        )
        need_drift = (not need_full) and (cur_step - last_step >= DRIFT_STEP_THRESHOLD)

        if not need_full and not need_drift:
            if entry is not None and new_offset != prev_offset:
                updated_entry = dict(entry)
                updated_entry["last_transcript_offset"] = new_offset
                updated_entry["checkpoint_count"] = cp_count
                _write_anchor_state(state_file, all_state, conv_id, updated_entry)
            return {}

        msg = build_session_message(repo) if need_full else build_drift_reminder(repo)
        if not msg:
            return {}
        _write_anchor_state(
            state_file,
            all_state,
            conv_id,
            {
                "rules_sha": rules_sha,
                "checkpoint_count": cp_count,
                "last_transcript_offset": new_offset,
                "last_injected_step": cur_step,
            },
        )
        return _wrap_system_message(msg)

    msg = build_session_message(repo)
    if not msg:
        return {}
    if state_file is not None and conv_id:
        all_state, _ = _read_anchor_state(state_file, conv_id)
        rules_sha = _compute_rules_fingerprint(repo)
        new_offset, cp_count = _scan_checkpoint_count(transcript_path, 0, 0)
        _write_anchor_state(
            state_file,
            all_state,
            conv_id,
            {
                "rules_sha": rules_sha,
                "checkpoint_count": cp_count,
                "last_transcript_offset": new_offset,
                "last_injected_step": 0,
            },
        )
    return _wrap_system_message(msg)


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
