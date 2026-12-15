#!/usr/bin/env python3
"""Senior QA & UX Reviewer engine: feature dossier packer, persistent impact-aware QA ledger, and dual reports.

Zero external dependencies (Python 3.10+ stdlib only).

Subcommands:
    pack       Build an Android/KMP Feature QA Dossier (with optional `repomix` interop) or list features.
    init       Initialize `.agents/project-context/qa-ledger.json` if absent.
    add        Add or update a single QA test case in the persistent ledger.
    import     Bulk-import QA test cases from a JSON file.
    record     Record a test verdict (PASS/FAIL/BLOCKED/SKIPPED) and snapshot file + 1-hop dependency hashes.
    ux-record  Record a screen's Goal-Fulfillment & 7-Axis UI/UX Critique (single or bulk JSON).
    plan          Deterministically compute MUST_RUN vs SKIP_VERIFIED vs WAITING_DEPENDENCY vs UNCOVERED_SCREEN vs STALE_UX (0 LLM tokens).
    resolve-dep   Mark a named non-case dependency as resolved and report newly unblocked cases.
    unresolve-dep Remove a named dependency from resolved_dependencies and report reblocked cases.
    list-deps     List all referenced QA-case and named dependencies with PENDING/RESOLVED status.
    report        Generate a dual-part Markdown report (Functional Defects + Screen Goal & UX Critique).
    status        Print concise ledger coverage counts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _graph_core import EntityType, GraphEngine  # noqa: E402
from _vnext_common import (  # noqa: E402
    ValidationError,
    atomic_write_json,
    configure_utf8_output,
    read_json,
    state_root,
    utc_now,
)

SCHEMA_VERSION = 1
CASE_CATEGORIES = (
    "GOAL", "HAPPY", "EDGE", "INTERRUPTION", "ERROR",
    "CROSS_TAB", "ROLE", "RTL", "DARK", "A11Y", "PERF", "UX",
)
CASE_STATUSES = ("NEVER_RUN", "PASS", "FAIL", "BLOCKED", "SKIPPED")
UX_AXES = (
    "hierarchy",
    "thumb_and_friction",
    "spacing_alignment",
    "contrast_glass",
    "rtl_arabic",
    "feedback_recovery",
    "consistency",
)
GOAL_FULFILLED_VALUES = ("YES", "PARTIAL", "NO")
REASON_PRIORITY = {
    "FAILED_PREVIOUSLY": 0,
    "IMPACTED_BY_DELETED_FILE": 1,
    "IMPACTED_BY_CODE_CHANGE": 1,
    "IMPACTED_BY_COMPANION": 2,
    "IMPACTED_BY_DEPENDENCY": 3,
    "UNBOUND_COVERAGE": 4,
    "NEVER_RUN": 5,
    "BLOCKED_PREVIOUSLY": 6,
}
_SCREEN_SUFFIXES = (
    "Screen", "Activity", "Fragment", "BottomSheet", "Sheet", "Dialog", "Modal", "Overlay",
)
_NON_SCREEN_SUFFIXES = (
    "Preview", "Previews", "Components", "Sections", "GroupedRow", "Row", "Card", "Model",
    "Copy", "Localizer", "State", "Node", "Element", "Holder", "Bridge", "Delegate",
    "Provider", "Factory", "Mapper", "Helper", "Util", "Catalog", "Bundle", "Handler",
    "Receiver", "Intent", "Effect", "Body", "DockAndTimer", "SharedComponents", "Tile",
)
_COMPANION_SKIP_SEGMENTS = (
    "node_modules/", ".git/", "dist/", "build/", "tests/", "test/", "__tests__/",
    "scripts/audit/", "scripts/quality/",
)
_COMPANION_PREFERRED_PREFIXES = ("server/", "src/", "api/", "routes/", "handlers/", "contracts/")
_SAFE_SLUG_RE = re.compile(r"[^a-z0-9._-]+")
_DEP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:._/-]{1,80}$")
_CONTRACT_HINT_RE = re.compile(
    r"\b(?:data\s+class|sealed\s+(?:interface|class)|enum\s+class|interface|class)\s+"
    r"([A-Za-z0-9_]*(?:State|Intent|Action|Effect|Event|Contract|Route|ViewModel|Screen|Dialog|Sheet)[A-Za-z0-9_]*)",
)
_STRING_REF_RE = re.compile(r"\b(?:R\.string|Res\.string)\.([A-Za-z0-9_]+)")
_XML_STRING_RE = re.compile(r'<string\s+[^>]*name="([^"]+)"[^>]*>(.*?)</string>', re.DOTALL)


def ledger_path(repo: Path) -> Path:
    repo = Path(repo).resolve()
    if (repo / ".agents").is_dir() or not (repo / "agents").is_dir():
        return repo / ".agents" / "project-context" / "qa-ledger.json"
    return repo / "agents" / "project-context" / "qa-ledger.json"


def qa_state_dir(repo: Path) -> Path:
    return state_root(repo) / "qa"


def _slugify(raw: str) -> str:
    slug = _SAFE_SLUG_RE.sub("-", str(raw or "").strip().lower()).strip("-")
    return slug or "default"


def _norm_rel(raw: str) -> str:
    return str(raw or "").strip().replace("\\", "/").lstrip("./")


def _default_ledger() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": utc_now(),
        "cases": {},
        "ux_reviews": {},
        "perf_baselines": {},
        "resolved_dependencies": {},
    }


def load_ledger(repo: Path) -> dict[str, Any]:
    lp = ledger_path(repo)
    if not lp.is_file():
        return _default_ledger()
    data = read_json(lp)
    if not isinstance(data, dict):
        raise ValidationError(f"qa-ledger.json at {lp} must be a JSON object")
    data.setdefault("schema_version", SCHEMA_VERSION)
    if not isinstance(data.get("cases"), dict):
        data["cases"] = {}
    if not isinstance(data.get("ux_reviews"), dict):
        data["ux_reviews"] = {}
    if not isinstance(data.get("perf_baselines"), dict):
        data["perf_baselines"] = {}
    if not isinstance(data.get("resolved_dependencies"), dict):
        data["resolved_dependencies"] = {}
    return data


def save_ledger(repo: Path, data: dict[str, Any]) -> Path:
    lp = ledger_path(repo)
    lp.parent.mkdir(parents=True, exist_ok=True)
    data["schema_version"] = SCHEMA_VERSION
    data["updated_at"] = utc_now()
    atomic_write_json(lp, data)
    return lp


def _git_head_sha(repo: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            cwd=str(repo),
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0:
            return proc.stdout.strip()
    except Exception:
        pass
    return ""


def _sha256_file(path: Path) -> str:
    try:
        if not path.is_file():
            return ""
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _resolve_companion_map(repo: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for base in (repo / ".agents", repo / "agents"):
        cfg = base / "project-context" / "companion-workspaces.json"
        if not cfg.is_file():
            continue
        try:
            payload = read_json(cfg)
            for ws in payload.get("workspaces") or []:
                if not isinstance(ws, dict):
                    continue
                label = str(ws.get("label") or "").strip().lower()
                raw_path = str(ws.get("path") or "").strip()
                if label and raw_path:
                    p = Path(raw_path)
                    if p.is_dir():
                        out[label] = p.resolve()
        except Exception:
            continue
    return out


def _hash_entry_path(repo: Path, rel: str, companions: dict[str, Path]) -> str:
    norm = _norm_rel(rel)
    if norm.startswith("companion:"):
        rest = norm[len("companion:"):]
        if "/" not in rest:
            return ""
        label, sub = rest.split("/", 1)
        root = companions.get(label.lower())
        if not root:
            return ""
        target = (root / sub).resolve()
        try:
            if not target.is_relative_to(root):
                return ""
        except ValueError:
            return ""
        return _sha256_file(target)
    target = (repo / norm).resolve()
    try:
        if not target.is_relative_to(repo.resolve()):
            return ""
    except ValueError:
        return ""
    return _sha256_file(target)


def _infer_feature_name(file_path: str, package: str, module: str) -> str:
    fp = _norm_rel(file_path)
    m = re.search(r"/(?:features?|screens?)/([A-Za-z0-9_-]+)/", f"/{fp}")
    if m:
        return m.group(1).lower()
    pm = re.search(r"(?:^|\.)(?:features?|screens?)\.([A-Za-z0-9_]+)(?:\.|$)", package or "")
    if pm:
        return pm.group(1).lower()
    mm = re.search(r":(?:features?):([A-Za-z0-9_-]+)", module or "")
    if mm:
        return mm.group(1).lower()
    if "/core/" in f"/{fp}" or ".core." in (package or ""):
        return "core"
    return "app"


_DESIGN_SSOT_CANDIDATES = (
    "DESIGN.md",
    "doc/company/DESIGN.md",
    "docs/company/DESIGN.md",
    "doc/DESIGN.md",
    "docs/DESIGN.md",
)
_DESIGN_SSOT_MAX_CHARS = 20000


def _find_design_studio_files(repo: Path) -> list[str]:
    matches: list[str] = []
    for cand in sorted(repo.iterdir()):
        if not cand.is_dir() or cand.name.startswith("."):
            continue
        low = cand.name.lower()
        if "design-studio" in low or "design_studio" in low or low == "design":
            for f in sorted(cand.rglob("*")):
                if f.is_file() and f.suffix.lower() in {".html", ".md", ".svg", ".png"}:
                    matches.append(f.relative_to(repo).as_posix())
    return matches


def _read_bounded_design_doc(path: Path, max_chars: int = _DESIGN_SSOT_MAX_CHARS) -> str:
    try:
        raw = path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return ""
    if not raw:
        return ""
    if max_chars <= 0 or len(raw) <= max_chars:
        return raw
    warn = f"truncated {len(raw)} -> {max_chars} chars; pass --design-max-chars 0 for full doc"
    print(f"[WARN] DESIGN.md {warn}", file=sys.stderr)
    return raw[:max_chars].rstrip() + f"\n...[{warn}]"


def _find_design_system_doc(
    repo: Path,
    companions: dict[str, Path],
    max_chars: int = _DESIGN_SSOT_MAX_CHARS,
) -> tuple[str, str]:
    repo_resolved = repo.resolve()
    for rel in _DESIGN_SSOT_CANDIDATES:
        target = (repo / rel).resolve()
        try:
            if not target.is_relative_to(repo_resolved):
                continue
        except ValueError:
            continue
        if target.is_file():
            excerpt = _read_bounded_design_doc(target, max_chars=max_chars)
            if excerpt:
                return (rel, excerpt)
    for label, c_root in sorted(companions.items()):
        c_resolved = c_root.resolve()
        for rel in ("DESIGN.md", "doc/company/DESIGN.md", "docs/company/DESIGN.md"):
            target = (c_root / rel).resolve()
            try:
                if not target.is_relative_to(c_resolved):
                    continue
            except ValueError:
                continue
            if target.is_file():
                excerpt = _read_bounded_design_doc(target, max_chars=max_chars)
                if excerpt:
                    return (f"companion:{label}/{rel}", excerpt)
    return ("", "")


def _load_fresh_graph(repo: Path) -> GraphEngine:
    engine = GraphEngine(repo)
    engine.load_cache()
    engine.sync(persist=False)
    return engine


def _is_qa_testable_screen(node: Any) -> bool:
    fp = _norm_rel(getattr(node, "file_path", "") or "")
    name = str(getattr(node, "name", "") or "").strip()
    ntype = str(getattr(node, "type", "") or "")
    if not name or not fp:
        return False
    low_fp = f"/{fp.lower()}"
    if "/iosmain/" in low_fp or "/iosapp/" in low_fp or fp.lower().endswith(".swift"):
        return False
    if ntype == EntityType.XML_LAYOUT.value:
        base = Path(fp).stem.lower()
        return not base.startswith(("item_", "row_", "view_", "include_"))
    if ntype != EntityType.SCREEN.value:
        return False
    if any(name.endswith(bad) for bad in _NON_SCREEN_SUFFIXES):
        return False
    if "/core/designsystem/" in low_fp and not name.endswith(("Dialog", "Sheet", "BottomSheet", "Screen")):
        return False
    return name == "App" or any(name.endswith(ok) for ok in _SCREEN_SUFFIXES)


def _missing_covered_files(repo: Path, covered_files: list[str], companions: dict[str, Path]) -> list[str]:
    missing: list[str] = []
    for rel in covered_files:
        norm = _norm_rel(rel)
        if not norm:
            continue
        if not _hash_entry_path(repo, norm, companions):
            missing.append(norm)
    return sorted(set(missing))


def _discover_features_and_screens(repo: Path, engine: GraphEngine) -> dict[str, dict[str, Any]]:
    engine.ensure_loaded()
    features: dict[str, dict[str, Any]] = {}
    design_files = _find_design_studio_files(repo)
    ignored_types = {
        EntityType.MODULE.value,
        EntityType.HARNESS_TOOL.value,
        EntityType.SKILL_PLAYBOOK.value,
        EntityType.WORKFLOW_PLAYBOOK.value,
        EntityType.SUBAGENT_ROSTER.value,
        EntityType.TEST.value,
        EntityType.STRING_RESOURCE.value,
    }
    for node in sorted(engine.graph.nodes.values(), key=lambda n: (n.file_path, n.name)):
        if node.type in ignored_types or not node.file_path:
            continue
        fp = _norm_rel(node.file_path)
        if "/test/" in f"/{fp}" or "/androidTest/" in f"/{fp}" or "/commonTest/" in f"/{fp}" or "/androidHostTest/" in f"/{fp}":
            continue
        feat = _infer_feature_name(fp, node.package, node.module)
        bucket = features.setdefault(
            feat,
            {
                "feature": feat,
                "screens": [],
                "view_models": [],
                "repositories": [],
                "use_cases": [],
                "files": set(),
                "screen_files": {},
                "design_refs": [],
            },
        )
        bucket["files"].add(fp)
        if _is_qa_testable_screen(node):
            if node.name not in bucket["screens"]:
                bucket["screens"].append(node.name)
            bucket["screen_files"].setdefault(node.name, []).append(fp)
        elif node.type == EntityType.VIEW_MODEL.value and node.name.endswith(("ViewModel", "Presenter", "Controller")):
            if node.name not in bucket["view_models"]:
                bucket["view_models"].append(node.name)
        elif node.type == EntityType.REPOSITORY.value:
            if node.name not in bucket["repositories"]:
                bucket["repositories"].append(node.name)
        elif node.type == EntityType.USE_CASE.value:
            if node.name not in bucket["use_cases"]:
                bucket["use_cases"].append(node.name)

    for feat, bucket in features.items():
        bucket["files"] = sorted(bucket["files"])
        for s_name, s_files in bucket["screen_files"].items():
            bucket["screen_files"][s_name] = sorted(set(s_files))
        bucket["design_refs"] = [df for df in design_files if feat in df.lower()][:25]
    return dict(sorted(features.items()))


def _resolve_dependency_hashes(
    repo: Path,
    covered_files: list[str],
    covered_symbols: list[str],
    engine: GraphEngine,
    companions: dict[str, Path],
) -> tuple[dict[str, str], dict[str, str]]:
    engine.ensure_loaded()
    direct_files = sorted({_norm_rel(f) for f in covered_files if str(f or "").strip()})
    direct_hashes: dict[str, str] = {
        rel: _hash_entry_path(repo, rel, companions) for rel in direct_files
    }
    direct_set = set(direct_files)

    seed_node_ids: set[str] = set()
    for rel in direct_files:
        if rel.startswith("companion:"):
            continue
        for nid in engine.file_to_node_ids.get(rel, []):
            seed_node_ids.add(nid)
    for sym in covered_symbols:
        s = str(sym or "").strip()
        if not s:
            continue
        for nid in engine.symbol_to_node_ids.get(s, []):
            seed_node_ids.add(nid)
        for nid in engine.fqn_to_node_ids.get(s, []):
            seed_node_ids.add(nid)

    dep_files: set[str] = set()
    for nid in seed_node_ids:
        for target_id in engine.graph.get_targets(nid):
            tnode = engine.graph.nodes.get(target_id)
            if not tnode or not tnode.file_path:
                continue
            if tnode.type in (EntityType.MODULE.value, EntityType.TEST.value):
                continue
            tfp = _norm_rel(tnode.file_path)
            if tfp and tfp not in direct_set:
                dep_files.add(tfp)

    dep_hashes: dict[str, str] = {
        rel: _hash_entry_path(repo, rel, companions) for rel in sorted(dep_files)
    }
    return direct_hashes, dep_hashes


def _extract_strings_for_keys(repo: Path, keys: set[str], limit: int = 80) -> dict[str, dict[str, str]]:
    if not keys:
        return {}
    found: dict[str, dict[str, str]] = {}
    for xml_path in sorted(repo.rglob("strings.xml")):
        rel = xml_path.relative_to(repo).as_posix()
        if "/build/" in f"/{rel}" or "/.gradle/" in f"/{rel}":
            continue
        parent = xml_path.parent.name
        locale = "ar" if parent.startswith("values-ar") else ("en" if parent == "values" else parent)
        if locale not in ("en", "ar"):
            continue
        try:
            text = xml_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in _XML_STRING_RE.finditer(text):
            k = m.group(1)
            if k in keys:
                val = re.sub(r"\s+", " ", m.group(2)).strip()
                found.setdefault(k, {})[locale] = val[:160]
                if len(found) >= limit and all(len(v) >= 2 for v in found.values()):
                    break
    return dict(sorted(found.items())[:limit])


def _run_optional_repomix(repo: Path, feature_files: list[str], out_xml: Path) -> tuple[str, str]:
    repomix_bin = shutil.which("repomix")
    cmd: list[str]
    if repomix_bin:
        cmd = [repomix_bin]
    else:
        npx_bin = shutil.which("npx")
        if not npx_bin:
            return "unavailable_fallback_builtin", ""
        cmd = [npx_bin, "--yes", "repomix"]
    include_arg = ",".join(feature_files[:80])
    if not include_arg:
        return "skipped_no_files", ""
    out_xml.parent.mkdir(parents=True, exist_ok=True)
    full_cmd = [*cmd, "--include", include_arg, "--style", "xml", "--compress", "--output", str(out_xml)]
    try:
        proc = subprocess.run(full_cmd, cwd=str(repo), capture_output=True, text=True, timeout=60, check=False)
        if proc.returncode == 0 and out_xml.is_file():
            return "ok", out_xml.as_posix()
        return f"failed_fallback_builtin(rc={proc.returncode})", ""
    except Exception:
        return "unavailable_fallback_builtin", ""


def _parse_list_arg(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for raw in values or []:
        for part in str(raw).split(","):
            item = part.strip()
            if item and item not in out:
                out.append(item)
    return out


def _normalize_depends_on(raw_val: Any) -> list[str]:
    if isinstance(raw_val, list):
        items = raw_val
    elif isinstance(raw_val, str):
        items = [raw_val]
    else:
        raise ValidationError("depends_on must be a list of dependency IDs or a comma-separated string")
    out: list[str] = []
    for entry in items:
        for part in str(entry).split(","):
            dep_id = part.strip()
            if not dep_id:
                continue
            if not _DEP_ID_RE.fullmatch(dep_id):
                raise ValidationError(
                    f"Invalid dependency id '{dep_id}' (expected e.g. QA-WORKOUT-001, FIX:egyptian-dinner, BRI-120)"
                )
            if dep_id not in out:
                out.append(dep_id)
    return out


def _unresolved_dependencies(
    ledger: dict[str, Any],
    case_id: str,
    _visiting: set[str] | None = None,
) -> list[str]:
    cases = ledger.get("cases") or {}
    case = cases.get(case_id)
    if not isinstance(case, dict):
        return []
    visiting = set(_visiting or ())
    visiting.add(case_id)
    resolved_map = ledger.get("resolved_dependencies") or {}
    unresolved: list[str] = []
    for raw_dep in case.get("depends_on") or []:
        dep_id = str(raw_dep or "").strip()
        if not dep_id or dep_id in unresolved:
            continue
        if dep_id in cases:
            if dep_id in visiting:
                unresolved.append(dep_id)
                continue
            dep_case = cases.get(dep_id)
            dep_status = (
                str(dep_case.get("last_status") or "NEVER_RUN").upper()
                if isinstance(dep_case, dict)
                else "NEVER_RUN"
            )
            if dep_status != "PASS" or _unresolved_dependencies(ledger, dep_id, visiting):
                unresolved.append(dep_id)
        else:
            if not isinstance(resolved_map.get(dep_id), dict):
                unresolved.append(dep_id)
    return unresolved


def _case_depends_on_target(
    ledger: dict[str, Any],
    case_id: str,
    target_dep_id: str,
    _visiting: set[str] | None = None,
) -> bool:
    cases = ledger.get("cases") or {}
    case = cases.get(case_id)
    if not isinstance(case, dict):
        return False
    visiting = set(_visiting or ())
    visiting.add(case_id)
    for raw_dep in case.get("depends_on") or []:
        dep_id = str(raw_dep or "").strip()
        if not dep_id:
            continue
        if dep_id == target_dep_id:
            return True
        if dep_id in cases and dep_id not in visiting:
            if _case_depends_on_target(ledger, dep_id, target_dep_id, visiting):
                return True
    return False


def cmd_pack(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    engine = _load_fresh_graph(repo)
    features = _discover_features_and_screens(repo, engine)

    if args.list_features or not args.feature:
        rows = [
            {
                "feature": name,
                "screens_count": len(info["screens"]),
                "screens": info["screens"],
                "view_models": info["view_models"],
                "files_count": len(info["files"]),
                "design_refs_count": len(info["design_refs"]),
            }
            for name, info in features.items()
        ]
        return {
            "status": "OK",
            "repo": str(repo),
            "features_count": len(rows),
            "features": rows,
        }

    target_key = args.feature.strip().lower()
    info = features.get(target_key)
    if not info:
        close = [k for k in features if target_key in k or k in target_key]
        raise ValidationError(
            f"Feature '{args.feature}' not found. Available: {', '.join(sorted(features)) or 'none'}"
            + (f" (did you mean: {', '.join(close)}?)" if close else "")
        )

    max_chars = max(4000, int(args.max_chars or 60000))
    companions = _resolve_companion_map(repo)
    companion_matches: list[str] = []
    for label, c_root in companions.items():
        for ext in ("*.mjs", "*.ts", "*.py", "*.kt"):
            for f in sorted(c_root.rglob(ext)):
                rel = f.relative_to(c_root).as_posix()
                low_rel = rel.lower()
                if any(seg in f"/{low_rel}" for seg in _COMPANION_SKIP_SEGMENTS):
                    continue
                if low_rel.endswith((".test.mjs", ".test.ts", ".spec.ts", "_test.py")):
                    continue
                if target_key in low_rel and (
                    low_rel.startswith(_COMPANION_PREFERRED_PREFIXES) or "/" not in low_rel
                ):
                    companion_matches.append(f"companion:{label}/{rel}")
    companion_matches = companion_matches[:20]

    # Prioritize ViewModels & Contracts first, then Screens, then other files
    def _file_priority(rel: str) -> tuple[int, str]:
        low = rel.lower()
        if "viewmodel" in low or "contract" in low:
            return (0, rel)
        if "screen" in low or "activity" in low or "fragment" in low or "dialog" in low or "sheet" in low:
            return (1, rel)
        if "repository" in low or "usecase" in low:
            return (2, rel)
        return (3, rel)

    ordered_files = sorted(info["files"], key=_file_priority)
    referenced_string_keys: set[str] = set()
    contract_symbols: list[str] = []
    excerpts: list[str] = []
    used_chars = 0

    for rel in ordered_files:
        fp = repo / rel
        if not fp.is_file():
            continue
        try:
            text = fp.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        referenced_string_keys.update(_STRING_REF_RE.findall(text))
        for cm in _CONTRACT_HINT_RE.finditer(text):
            sym = cm.group(1)
            if sym not in contract_symbols:
                contract_symbols.append(sym)
        budget_left = max_chars - used_chars
        if budget_left <= 400:
            continue
        snippet = text if len(text) <= min(budget_left, 8000) else text[: min(budget_left, 8000)] + "\n// ...[truncated]\n"
        block = f"### `{rel}`\n```kotlin\n{snippet.rstrip()}\n```\n"
        excerpts.append(block)
        used_chars += len(block)

    strings_map = _extract_strings_for_keys(repo, referenced_string_keys, limit=80)
    raw_design_max = getattr(args, "design_max_chars", None)
    design_max_chars = _DESIGN_SSOT_MAX_CHARS if raw_design_max is None else int(raw_design_max)
    design_ssot_path, design_ssot_excerpt = _find_design_system_doc(repo, companions, max_chars=design_max_chars)
    trunc_match = re.search(
        r"\.\.\.\[(truncated \d+ -> \d+ chars; pass --design-max-chars 0 for full doc)\]\s*$",
        design_ssot_excerpt,
    )
    design_ssot_truncated = bool(trunc_match)
    design_ssot_warning = trunc_match.group(1) if trunc_match else ""

    lines = [
        f"# Feature QA Dossier: `{target_key}`",
        "",
        f"- **Generated at**: {utc_now()}",
        f"- **Git HEAD**: `{_git_head_sha(repo) or 'unknown'}`",
        f"- **Screens ({len(info['screens'])})**: {', '.join(f'`{s}`' for s in info['screens']) or 'none'}",
        f"- **ViewModels ({len(info['view_models'])})**: {', '.join(f'`{v}`' for v in info['view_models']) or 'none'}",
        f"- **Repositories / UseCases**: {', '.join(f'`{r}`' for r in (info['repositories'] + info['use_cases'])) or 'none'}",
        f"- **Key Contracts**: {', '.join(f'`{s}`' for s in contract_symbols[:30]) or 'none'}",
    ]
    if design_ssot_path:
        lines.append(f"- **Design System SSOT**: `{design_ssot_path}`")
    if info["design_refs"]:
        lines.append(f"- **Visual Design References ({len(info['design_refs'])})**: {', '.join(f'`{d}`' for d in info['design_refs'][:15])}")
    if companion_matches:
        lines.append(f"- **Companion Backend Matches ({len(companion_matches)})**: {', '.join(f'`{c}`' for c in companion_matches[:15])}")
    lines.extend([
        "",
        "## Covered Files (Copy into `qa import`)",
        "```json",
        json.dumps(ordered_files + companion_matches, indent=2),
        "```",
        "",
    ])
    if strings_map:
        lines.append("## Referenced UI Strings (EN / AR)")
        lines.append("| Key | EN | AR |")
        lines.append("|---|---|---|")
        for k, locs in strings_map.items():
            en_v = locs.get("en", "").replace("|", "\\|")
            ar_v = locs.get("ar", "").replace("|", "\\|")
            lines.append(f"| `{k}` | {en_v} | {ar_v} |")
        lines.append("")

    if design_ssot_excerpt:
        lines.append(f"## Design System SSOT (`{design_ssot_path}`)")
        lines.append(design_ssot_excerpt)
        lines.append("")

    lines.append("## Source Contracts & Screen Code")
    lines.extend(excerpts)

    slug = _slugify(target_key)
    out_path = Path(args.out).resolve() if args.out else (qa_state_dir(repo) / "packs" / f"{slug}.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join(lines).rstrip() + "\n"
    out_path.write_text(content, encoding="utf-8", newline="\n")

    repomix_status = "not_requested"
    repomix_out = ""
    if args.with_repomix:
        repomix_status, repomix_out = _run_optional_repomix(
            repo, ordered_files, out_path.with_suffix(".repomix.xml")
        )

    return {
        "status": "OK",
        "feature": target_key,
        "pack_file": out_path.as_posix(),
        "bytes": len(content.encode("utf-8")),
        "screens": info["screens"],
        "view_models": info["view_models"],
        "covered_files_count": len(ordered_files),
        "companion_files_count": len(companion_matches),
        "strings_extracted": len(strings_map),
        "design_ssot": design_ssot_path,
        "design_ssot_truncated": design_ssot_truncated,
        "design_ssot_warning": design_ssot_warning,
        "design_refs": info["design_refs"],
        "repomix_status": repomix_status,
        "repomix_output": repomix_out,
    }


def cmd_init(repo: Path, _args: argparse.Namespace) -> dict[str, Any]:
    lp = ledger_path(repo)
    created = not lp.is_file()
    data = load_ledger(repo)
    save_ledger(repo, data)
    return {
        "status": "OK",
        "created": created,
        "ledger": lp.as_posix(),
        "cases_count": len(data["cases"]),
        "ux_reviews_count": len(data["ux_reviews"]),
    }


def _upsert_case(ledger: dict[str, Any], raw: dict[str, Any], *, reset_status: bool = False) -> dict[str, Any]:
    cid = str(raw.get("id") or "").strip()
    if not cid or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,63}", cid):
        raise ValidationError(f"Invalid QA case id '{cid}' (expected e.g. QA-WORKOUT-001)")
    category = str(raw.get("category") or "HAPPY").strip().upper()
    if category not in CASE_CATEGORIES:
        raise ValidationError(f"Invalid category '{category}'; expected one of {', '.join(CASE_CATEGORIES)}")

    existing = ledger["cases"].get(cid)
    base = dict(existing) if isinstance(existing, dict) else {
        "id": cid,
        "last_status": "NEVER_RUN",
        "last_commit_sha": "",
        "last_file_hashes": {},
        "last_dep_hashes": {},
        "last_run_at": "",
        "last_session": "",
        "last_observed": "",
        "last_screenshot": "",
        "linked_issues": [],
        "depends_on": [],
    }
    base["id"] = cid
    base["feature"] = str(raw.get("feature") or base.get("feature") or "app").strip().lower()
    base["screen"] = str(raw.get("screen") or base.get("screen") or "").strip()
    base["title"] = str(raw.get("title") or base.get("title") or "").strip()
    if not base["title"]:
        raise ValidationError(f"QA case '{cid}' requires a non-empty title")
    base["screen_goal"] = str(raw.get("screen_goal") or raw.get("goal") or base.get("screen_goal") or "").strip()
    base["category"] = category
    steps = raw.get("steps")
    if isinstance(steps, list):
        base["steps"] = [str(s).strip() for s in steps if str(s).strip()]
    elif isinstance(steps, str) and steps.strip():
        base["steps"] = [steps.strip()]
    else:
        base.setdefault("steps", [])
    base["expected"] = str(raw.get("expected") or base.get("expected") or "").strip()

    files = raw.get("covered_files") if raw.get("covered_files") is not None else raw.get("files")
    if isinstance(files, list):
        base["covered_files"] = sorted({_norm_rel(str(f)) for f in files if str(f).strip()})
    elif isinstance(files, str):
        base["covered_files"] = sorted({_norm_rel(f) for f in _parse_list_arg([files])})
    else:
        base.setdefault("covered_files", [])

    syms = raw.get("covered_symbols") if raw.get("covered_symbols") is not None else raw.get("symbols")
    if isinstance(syms, list):
        base["covered_symbols"] = sorted({str(s).strip() for s in syms if str(s).strip()})
    elif isinstance(syms, str):
        base["covered_symbols"] = sorted(set(_parse_list_arg([syms])))
    else:
        base.setdefault("covered_symbols", [])

    if "depends_on" in raw and raw.get("depends_on") is not None:
        base["depends_on"] = _normalize_depends_on(raw.get("depends_on"))
    else:
        base.setdefault("depends_on", [])

    if reset_status:
        base["last_status"] = "NEVER_RUN"
        base["last_file_hashes"] = {}
        base["last_dep_hashes"] = {}
    ledger["cases"][cid] = base
    return base


def cmd_add(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    if getattr(args, "clear_depends_on", False) and getattr(args, "depends_on", None):
        raise ValidationError("Cannot combine --clear-depends-on with --depends-on")
    dep_val: Any = None
    if getattr(args, "clear_depends_on", False):
        dep_val = []
    elif getattr(args, "depends_on", None):
        dep_val = args.depends_on

    ledger = load_ledger(repo)
    case = _upsert_case(
        ledger,
        {
            "id": args.id,
            "feature": args.feature,
            "screen": args.screen,
            "title": args.title,
            "screen_goal": args.goal,
            "category": args.category,
            "steps": args.steps,
            "expected": args.expected,
            "covered_files": _parse_list_arg(args.files),
            "covered_symbols": _parse_list_arg(args.symbols),
            "depends_on": dep_val,
        },
        reset_status=bool(args.reset_status),
    )
    lp = save_ledger(repo, ledger)
    companions = _resolve_companion_map(repo)
    missing = _missing_covered_files(repo, case.get("covered_files") or [], companions)
    return {"status": "OK", "ledger": lp.as_posix(), "case": case, "missing_files": missing}


def cmd_import(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    src = Path(args.file)
    if not src.is_file():
        raise ValidationError(f"Import file not found: {src}")
    try:
        payload = json.loads(src.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Invalid import JSON at {src}: {exc}") from exc
    items = payload.get("cases") if isinstance(payload, dict) else payload
    if not isinstance(items, list):
        raise ValidationError("Import JSON must be a list of case objects or {'cases': [...]}")
    ledger = load_ledger(repo)
    imported_ids: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            raise ValidationError("Every item in import JSON must be an object")
        c = _upsert_case(ledger, item, reset_status=bool(args.reset_status))
        imported_ids.append(c["id"])
    lp = save_ledger(repo, ledger)
    companions = _resolve_companion_map(repo)
    missing_all: set[str] = set()
    for cid in imported_ids:
        missing_all.update(_missing_covered_files(repo, ledger["cases"][cid].get("covered_files") or [], companions))
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "imported_count": len(imported_ids),
        "imported_ids": imported_ids,
        "total_cases": len(ledger["cases"]),
        "missing_files": sorted(missing_all),
    }


def cmd_record(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    ledger = load_ledger(repo)
    cid = str(args.id or "").strip()
    case = ledger["cases"].get(cid)
    if not isinstance(case, dict):
        raise ValidationError(f"QA case '{cid}' not found in ledger; register it first with `qa add` or `qa import`.")
    status = str(args.status or "").strip().upper()
    if status not in CASE_STATUSES or status == "NEVER_RUN":
        raise ValidationError(f"Invalid record status '{status}'; expected PASS|FAIL|BLOCKED|SKIPPED")

    engine = _load_fresh_graph(repo)
    companions = _resolve_companion_map(repo)
    direct_hashes, dep_hashes = _resolve_dependency_hashes(
        repo,
        case.get("covered_files") or [],
        case.get("covered_symbols") or [],
        engine,
        companions,
    )
    was_waiting = {k for k in ledger["cases"] if _unresolved_dependencies(ledger, k)}
    missing = [f for f, h in direct_hashes.items() if not h]
    case["last_status"] = status
    case["last_commit_sha"] = _git_head_sha(repo)
    case["last_file_hashes"] = direct_hashes
    case["last_dep_hashes"] = dep_hashes
    case["last_run_at"] = utc_now()
    if args.session:
        case["last_session"] = str(args.session).strip()
    if args.observed is not None:
        case["last_observed"] = str(args.observed).strip()
    if args.screenshot:
        case["last_screenshot"] = _norm_rel(args.screenshot)
    if args.issue:
        issues = list(case.get("linked_issues") or [])
        if args.issue not in issues:
            issues.append(str(args.issue).strip())
        case["linked_issues"] = issues

    now_waiting = {k for k in ledger["cases"] if _unresolved_dependencies(ledger, k)}
    lp = save_ledger(repo, ledger)
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "id": cid,
        "recorded_status": status,
        "commit_sha": case["last_commit_sha"],
        "direct_files_hashed": len(direct_hashes),
        "dependency_files_hashed": len(dep_hashes),
        "missing_files": missing,
        "unblocked_case_ids": sorted(was_waiting - now_waiting),
    }


def _upsert_ux_review(
    repo: Path,
    ledger: dict[str, Any],
    raw: dict[str, Any],
    companions: dict[str, Path],
) -> dict[str, Any]:
    screen = str(raw.get("screen") or "").strip()
    feature = str(raw.get("feature") or "app").strip().lower()
    if not screen:
        raise ValidationError("ux-record requires a non-empty screen name")
    goal_fulfilled = str(raw.get("goal_fulfilled") or "PARTIAL").strip().upper()
    if goal_fulfilled not in GOAL_FULFILLED_VALUES:
        raise ValidationError(f"goal_fulfilled must be one of {', '.join(GOAL_FULFILLED_VALUES)}")
    try:
        overall = float(raw.get("overall_score") if raw.get("overall_score") is not None else raw.get("score"))
    except (TypeError, ValueError) as exc:
        raise ValidationError("ux-record requires a numeric overall_score (1..10)") from exc
    if not (1.0 <= overall <= 10.0):
        raise ValidationError(f"overall_score must be between 1 and 10 (got {overall})")

    axes_raw = raw.get("axes") or {}
    if isinstance(axes_raw, str):
        try:
            axes_raw = json.loads(axes_raw)
        except json.JSONDecodeError as exc:
            raise ValidationError(f"Invalid --axes-json: {exc}") from exc
    if not isinstance(axes_raw, dict):
        raise ValidationError("axes must be a JSON object")
    axes: dict[str, float] = {}
    for k, v in axes_raw.items():
        if k not in UX_AXES:
            raise ValidationError(f"Unknown UX axis '{k}'; allowed: {', '.join(UX_AXES)}")
        fv = float(v)
        if not (1.0 <= fv <= 10.0):
            raise ValidationError(f"UX axis '{k}' score must be 1..10 (got {fv})")
        axes[k] = round(fv, 1)

    files_val = raw.get("covered_files") if raw.get("covered_files") is not None else raw.get("files")
    if isinstance(files_val, list):
        covered_files = sorted({_norm_rel(str(f)) for f in files_val if str(f).strip()})
    elif isinstance(files_val, str):
        covered_files = sorted({_norm_rel(f) for f in _parse_list_arg([files_val])})
    else:
        covered_files = []

    def _to_str_list(val: Any) -> list[str]:
        if isinstance(val, list):
            return [str(x).strip() for x in val if str(x).strip()]
        if isinstance(val, str) and val.strip():
            return [p.strip() for p in val.split(";") if p.strip()]
        return []

    key = f"{feature}/{screen}"
    file_hashes = {rel: _hash_entry_path(repo, rel, companions) for rel in covered_files}
    entry = {
        "key": key,
        "feature": feature,
        "screen": screen,
        "screen_goal": str(raw.get("screen_goal") or raw.get("goal") or "").strip(),
        "goal_fulfilled": goal_fulfilled,
        "overall_score": round(overall, 1),
        "axes": axes,
        "strengths": _to_str_list(raw.get("strengths")),
        "pain_points": _to_str_list(raw.get("pain_points")),
        "recommendations": _to_str_list(raw.get("recommendations")),
        "montage_path": _norm_rel(str(raw.get("montage_path") or raw.get("montage") or "")),
        "covered_files": covered_files,
        "last_file_hashes": file_hashes,
        "last_commit_sha": _git_head_sha(repo),
        "last_run_at": utc_now(),
    }
    ledger["ux_reviews"][key] = entry
    return entry


def cmd_ux_record(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    ledger = load_ledger(repo)
    companions = _resolve_companion_map(repo)
    recorded: list[str] = []
    if args.file:
        src = Path(args.file)
        if not src.is_file():
            raise ValidationError(f"UX review import file not found: {src}")
        try:
            payload = json.loads(src.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ValidationError(f"Invalid UX import JSON at {src}: {exc}") from exc
        items = payload.get("ux_reviews") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValidationError("UX import JSON must be a list of review objects or {'ux_reviews': [...]}")
        for item in items:
            if not isinstance(item, dict):
                raise ValidationError("Every UX review entry must be an object")
            e = _upsert_ux_review(repo, ledger, item, companions)
            recorded.append(e["key"])
    else:
        e = _upsert_ux_review(
            repo,
            ledger,
            {
                "screen": args.screen,
                "feature": args.feature,
                "screen_goal": args.goal,
                "goal_fulfilled": args.goal_fulfilled,
                "overall_score": args.score,
                "axes": args.axes_json or "{}",
                "strengths": args.strengths or "",
                "pain_points": args.pain_points or "",
                "recommendations": args.recommendations or "",
                "montage_path": args.montage or "",
                "covered_files": _parse_list_arg(args.files),
            },
            companions,
        )
        recorded.append(e["key"])
    lp = save_ledger(repo, ledger)
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "recorded_count": len(recorded),
        "recorded_keys": recorded,
    }


def record_perf_baseline(repo: Path, label: str, metrics: dict[str, Any]) -> dict[str, Any]:
    """Persist a dumpsys gfxinfo capture into qa-ledger.json perf_baselines."""
    ledger = load_ledger(repo)
    key = _slugify(label)
    entry = {
        "label": label,
        "commit_sha": _git_head_sha(repo),
        "recorded_at": utc_now(),
        **{k: v for k, v in metrics.items() if k != "raw_excerpt"},
    }
    ledger["perf_baselines"][key] = entry
    save_ledger(repo, ledger)
    return entry


def cmd_plan(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    ledger = load_ledger(repo)
    engine = _load_fresh_graph(repo)
    companions = _resolve_companion_map(repo)
    feature_filter = str(args.feature or "").strip().lower()

    must_run: list[dict[str, Any]] = []
    skip_verified: list[dict[str, Any]] = []
    waiting_dependency: list[dict[str, Any]] = []
    covered_screens: set[str] = set()

    for cid, case in sorted(ledger["cases"].items()):
        if not isinstance(case, dict):
            continue
        feat = str(case.get("feature") or "app").lower()
        if feature_filter and feat != feature_filter:
            continue
        scr = str(case.get("screen") or "").strip()
        if scr:
            covered_screens.add(scr.lower())

        last_status = str(case.get("last_status") or "NEVER_RUN").upper()
        unresolved = _unresolved_dependencies(ledger, cid)
        if unresolved:
            waiting_dependency.append({
                "id": cid,
                "feature": feat,
                "screen": scr,
                "title": case.get("title", ""),
                "category": case.get("category", ""),
                "reason": "WAITING_DEPENDENCY",
                "blocked_by": unresolved,
                "last_status": last_status,
            })
            continue

        if last_status == "FAIL":
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""), "reason": "FAILED_PREVIOUSLY", "changed_files": [],
            })
            continue
        if last_status == "BLOCKED":
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""), "reason": "BLOCKED_PREVIOUSLY", "changed_files": [],
            })
            continue
        if last_status in ("NEVER_RUN", "SKIPPED"):
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""), "reason": "NEVER_RUN", "changed_files": [],
            })
            continue

        # last_status == "PASS" -> verify direct files & 1-hop dependency hashes
        cur_direct, cur_deps = _resolve_dependency_hashes(
            repo,
            case.get("covered_files") or [],
            case.get("covered_symbols") or [],
            engine,
            companions,
        )
        old_direct = case.get("last_file_hashes") or {}
        old_deps = case.get("last_dep_hashes") or {}

        if not old_direct or all(not h for h in old_direct.values()):
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""), "reason": "UNBOUND_COVERAGE",
                "changed_files": sorted(old_direct.keys()),
            })
            continue

        deleted_direct = [
            f for f, old_h in sorted(old_direct.items())
            if old_h and not cur_direct.get(f, "")
        ]
        if deleted_direct:
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""), "reason": "IMPACTED_BY_DELETED_FILE",
                "changed_files": deleted_direct,
            })
            continue

        changed_direct = [
            f for f in sorted(set(cur_direct) | set(old_direct))
            if cur_direct.get(f, "") != old_direct.get(f, "")
        ]
        if changed_direct:
            is_comp = all(f.startswith("companion:") for f in changed_direct)
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""),
                "reason": "IMPACTED_BY_COMPANION" if is_comp else "IMPACTED_BY_CODE_CHANGE",
                "changed_files": changed_direct,
            })
            continue

        changed_deps = [
            f for f in sorted(set(cur_deps) | set(old_deps))
            if cur_deps.get(f, "") != old_deps.get(f, "")
        ]
        if changed_deps:
            must_run.append({
                "id": cid, "feature": feat, "screen": scr, "title": case.get("title", ""),
                "category": case.get("category", ""),
                "reason": "IMPACTED_BY_DEPENDENCY",
                "changed_files": changed_deps,
            })
            continue

        skip_verified.append({
            "id": cid,
            "feature": feat,
            "screen": scr,
            "title": case.get("title", ""),
            "last_commit_sha": case.get("last_commit_sha", ""),
            "last_run_at": case.get("last_run_at", ""),
        })

    must_run.sort(key=lambda r: (REASON_PRIORITY.get(r["reason"], 99), r["feature"], r["id"]))
    waiting_dependency.sort(key=lambda r: (r["feature"], r["id"]))

    # Detect uncovered screens from the project graph
    discovered = _discover_features_and_screens(repo, engine)
    uncovered_screens: list[dict[str, Any]] = []
    stale_ux_reviews: list[dict[str, Any]] = []

    ux_by_screen: dict[str, dict[str, Any]] = {}
    for u_entry in ledger["ux_reviews"].values():
        if isinstance(u_entry, dict) and u_entry.get("screen"):
            ux_by_screen[f"{str(u_entry.get('feature', 'app')).lower()}/{str(u_entry['screen']).lower()}"] = u_entry
            ux_by_screen[str(u_entry["screen"]).lower()] = u_entry

    for feat, info in discovered.items():
        if feature_filter and feat != feature_filter:
            continue
        for scr in info["screens"]:
            scr_files = info["screen_files"].get(scr, [])
            if scr.lower() not in covered_screens:
                uncovered_screens.append({"feature": feat, "screen": scr, "files": scr_files})
            if args.include_ux:
                ux = ux_by_screen.get(f"{feat}/{scr.lower()}") or ux_by_screen.get(scr.lower())
                if not ux:
                    stale_ux_reviews.append({
                        "feature": feat, "screen": scr, "reason": "NEVER_UX_REVIEWED", "changed_files": [],
                    })
                else:
                    old_h = ux.get("last_file_hashes") or {}
                    cur_h = {f: _hash_entry_path(repo, f, companions) for f in (ux.get("covered_files") or scr_files)}
                    diff_u = [f for f in sorted(set(cur_h) | set(old_h)) if cur_h.get(f, "") != old_h.get(f, "")]
                    if diff_u or ux.get("goal_fulfilled") == "NO":
                        stale_ux_reviews.append({
                            "feature": feat,
                            "screen": scr,
                            "reason": "GOAL_NOT_FULFILLED" if ux.get("goal_fulfilled") == "NO" else "UI_CODE_CHANGED",
                            "changed_files": diff_u,
                        })

    return {
        "status": "OK",
        "feature_filter": feature_filter or "ALL",
        "head_sha": _git_head_sha(repo),
        "summary": {
            "total_cases": len(must_run) + len(skip_verified) + len(waiting_dependency),
            "must_run": len(must_run),
            "skip_verified": len(skip_verified),
            "waiting_dependency": len(waiting_dependency),
            "uncovered_screens": len(uncovered_screens),
            "stale_ux_reviews": len(stale_ux_reviews),
        },
        "must_run": must_run,
        "skip_verified": skip_verified,
        "waiting_dependency": waiting_dependency,
        "uncovered_screens": uncovered_screens,
        "stale_ux_reviews": stale_ux_reviews,
    }


def cmd_report(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    ledger = load_ledger(repo)
    plan_args = argparse.Namespace(feature=args.feature, include_ux=True)
    plan = cmd_plan(repo, plan_args)
    feature_filter = str(args.feature or "").strip().lower()

    cases = [
        c for c in sorted(ledger["cases"].values(), key=lambda x: str(x.get("id", "")))
        if isinstance(c, dict) and (not feature_filter or str(c.get("feature", "")).lower() == feature_filter)
    ]
    ux_reviews = [
        u for u in sorted(ledger["ux_reviews"].values(), key=lambda x: str(x.get("key", "")))
        if isinstance(u, dict) and (not feature_filter or str(u.get("feature", "")).lower() == feature_filter)
    ]
    perf_rows = [
        p for p in sorted(ledger["perf_baselines"].values(), key=lambda x: str(x.get("label", "")))
        if isinstance(p, dict)
    ]

    counts = {s: 0 for s in CASE_STATUSES}
    for c in cases:
        st = str(c.get("last_status") or "NEVER_RUN").upper()
        counts[st] = counts.get(st, 0) + 1

    md: list[str] = [
        f"# Senior QA & UX Audit Report ({feature_filter or 'All Features'})",
        "",
        f"- **Generated at**: {utc_now()}",
        f"- **Git HEAD**: `{plan['head_sha'] or 'unknown'}`",
        "",
        "## Coverage & Impact Dashboard",
        "| Metric | Count |",
        "|---|---|",
        f"| Total Registered Cases | {len(cases)} |",
        f"| Verified PASS (Unchanged / Skip) | {plan['summary']['skip_verified']} |",
        f"| Must Run / Re-Test | {plan['summary']['must_run']} |",
        f"| Waiting on Dependencies (WAITING_DEPENDENCY) | {plan['summary']['waiting_dependency']} |",
        f"| Currently Failing (`FAIL`) | {counts['FAIL']} |",
        f"| Blocked (`BLOCKED`) | {counts['BLOCKED']} |",
        f"| Uncovered Screens | {plan['summary']['uncovered_screens']} |",
        f"| UX Reviewed Screens | {len(ux_reviews)} |",
        "",
        "---",
        "",
        "## Part 1 — Functional & Technical QA Findings",
        "",
    ]

    failing = [c for c in cases if str(c.get("last_status", "")).upper() in ("FAIL", "BLOCKED")]
    if failing:
        md.append("| ID | Feature | Screen | Status | Category | Observed | Linked Issues |")
        md.append("|---|---|---|---|---|---|---|")
        for c in failing:
            obs = str(c.get("last_observed") or "").replace("|", "\\|")
            iss = ", ".join(c.get("linked_issues") or []) or "-"
            md.append(
                f"| `{c['id']}` | `{c.get('feature', '')}` | `{c.get('screen', '')}` | "
                f"**{c.get('last_status', '')}** | `{c.get('category', '')}` | {obs} | {iss} |"
            )
    else:
        md.append("_No failing or blocked test cases recorded._")
    md.append("")

    waiting = plan.get("waiting_dependency") or []
    if waiting:
        md.extend([
            "### Waiting on Dependencies",
            "| ID | Feature | Screen | Blocked By |",
            "|---|---|---|---|",
        ])
        for w in waiting:
            blocked_by = ", ".join(f"`{d}`" for d in (w.get("blocked_by") or []))
            md.append(
                f"| `{w['id']}` | `{w.get('feature', '')}` | `{w.get('screen', '')}` | {blocked_by} |"
            )
        md.append("")

    if perf_rows:
        md.extend([
            "### Frame Smoothness (`dumpsys gfxinfo`)",
            "| Screen / Label | Total Frames | Janky Frames | Janky % | p50 (ms) | p90 (ms) | p95 (ms) | p99 (ms) | Warning |",
            "|---|---|---|---|---|---|---|---|---|",
        ])
        for p in perf_rows:
            warn = "HIGH_JANK" if p.get("jank_warning") else "OK"
            md.append(
                f"| `{p.get('label', '')}` | {p.get('total_frames', '-')} | {p.get('janky_frames', '-')} | "
                f"{p.get('janky_pct', '-')}% | {p.get('p50_ms', '-')} | {p.get('p90_ms', '-')} | "
                f"{p.get('p95_ms', '-')} | {p.get('p99_ms', '-')} | **{warn}** |"
            )
        md.append("")

    md.extend([
        "---",
        "",
        "## Part 2 — Screen Goal-Fulfillment & UI/UX Ergonomics Review",
        "",
    ])
    if ux_reviews:
        md.append("| Feature | Screen | Screen Goal | Goal Fulfilled? | Score (/10) | Top Pain Points |")
        md.append("|---|---|---|---|---|---|")
        for u in ux_reviews:
            goal = str(u.get("screen_goal") or "-").replace("|", "\\|")
            pains = "; ".join(u.get("pain_points") or []) or "-"
            pains = pains.replace("|", "\\|")
            md.append(
                f"| `{u.get('feature', '')}` | `{u.get('screen', '')}` | {goal} | "
                f"**{u.get('goal_fulfilled', '')}** | **{u.get('overall_score', '')}/10** | {pains} |"
            )
        md.append("")
        for u in ux_reviews:
            md.append(f"### `{u.get('feature', '')}/{u.get('screen', '')}` — {u.get('overall_score', '')}/10 (Goal Fulfilled: `{u.get('goal_fulfilled', '')}`)")
            if u.get("screen_goal"):
                md.append(f"- **Screen Goal:** {u['screen_goal']}")
            if u.get("axes"):
                axes_str = ", ".join(f"`{k}`={v}" for k, v in sorted(u["axes"].items()))
                md.append(f"- **7-Axis Scores:** {axes_str}")
            if u.get("strengths"):
                md.append(f"- **What Works Well:** {'; '.join(u['strengths'])}")
            if u.get("pain_points"):
                md.append(f"- **Friction / Pain Points:** {'; '.join(u['pain_points'])}")
            if u.get("recommendations"):
                md.append(f"- **Prioritized Improvements:** {'; '.join(u['recommendations'])}")
            md.append("")
    else:
        md.append("_No UX reviews recorded yet. Run `python .agents/harness.py qa ux-record` after visual review._")
        md.append("")

    out_path = Path(args.out).resolve() if args.out else (qa_state_dir(repo) / "qa-report.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(md).rstrip() + "\n", encoding="utf-8", newline="\n")
    return {
        "status": "OK",
        "report_file": out_path.as_posix(),
        "summary": plan["summary"],
        "counts": counts,
        "ux_reviews_count": len(ux_reviews),
        "perf_baselines_count": len(perf_rows),
    }


def cmd_remove(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    ledger = load_ledger(repo)
    removed_cases: list[str] = []
    removed_ux: list[str] = []
    if args.id:
        cid = str(args.id).strip()
        if cid in ledger["cases"]:
            del ledger["cases"][cid]
            removed_cases.append(cid)
    if args.ux_key:
        uk = str(args.ux_key).strip()
        if uk in ledger["ux_reviews"]:
            del ledger["ux_reviews"][uk]
            removed_ux.append(uk)
    if not removed_cases and not removed_ux:
        raise ValidationError("No matching case --id or --ux-key found in qa-ledger.json")
    lp = save_ledger(repo, ledger)
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "removed_cases": removed_cases,
        "removed_ux": removed_ux,
    }


def cmd_resolve_dep(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    dep_id = str(args.id or "").strip()
    if not dep_id or not _DEP_ID_RE.fullmatch(dep_id):
        raise ValidationError(
            f"Invalid dependency id '{dep_id}' (expected e.g. FIX:egyptian-dinner, ASSET:icons-v3, BRI-120)"
        )
    ledger = load_ledger(repo)
    if dep_id in ledger["cases"]:
        raise ValidationError(
            f"'{dep_id}' is a registered QA case ID; record its verdict with `qa record --id {dep_id} --status PASS` instead."
        )
    was_waiting = {cid for cid in ledger["cases"] if _unresolved_dependencies(ledger, cid)}
    entry = {
        "id": dep_id,
        "resolved_at": utc_now(),
        "note": str(args.note or "").strip(),
        "commit_sha": _git_head_sha(repo),
    }
    ledger["resolved_dependencies"][dep_id] = entry
    lp = save_ledger(repo, ledger)
    now_waiting = {cid for cid in ledger["cases"] if _unresolved_dependencies(ledger, cid)}
    unblocked_case_ids = sorted(was_waiting - now_waiting)
    still_waiting_case_ids = sorted(
        cid for cid in now_waiting if _case_depends_on_target(ledger, cid, dep_id)
    )
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "dependency": entry,
        "unblocked_case_ids": unblocked_case_ids,
        "still_waiting_case_ids": still_waiting_case_ids,
    }


def cmd_unresolve_dep(repo: Path, args: argparse.Namespace) -> dict[str, Any]:
    dep_id = str(args.id or "").strip()
    if not dep_id or not _DEP_ID_RE.fullmatch(dep_id):
        raise ValidationError(
            f"Invalid dependency id '{dep_id}' (expected e.g. FIX:egyptian-dinner, ASSET:icons-v3, BRI-120)"
        )
    ledger = load_ledger(repo)
    if dep_id in ledger["cases"]:
        raise ValidationError(
            f"'{dep_id}' is a registered QA case ID; update its verdict with `qa record` instead."
        )
    was_waiting = {cid for cid in ledger["cases"] if _unresolved_dependencies(ledger, cid)}
    existed = ledger["resolved_dependencies"].pop(dep_id, None) is not None
    lp = save_ledger(repo, ledger)
    now_waiting = {cid for cid in ledger["cases"] if _unresolved_dependencies(ledger, cid)}
    reblocked_case_ids = sorted(now_waiting - was_waiting)
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "id": dep_id,
        "was_resolved": existed,
        "reblocked_case_ids": reblocked_case_ids,
    }


def cmd_list_deps(repo: Path, _args: argparse.Namespace) -> dict[str, Any]:
    ledger = load_ledger(repo)
    cases = ledger.get("cases") or {}
    resolved_map = ledger.get("resolved_dependencies") or {}
    refs: dict[str, set[str]] = {}
    for cid, case in cases.items():
        if not isinstance(case, dict):
            continue
        for raw_dep in case.get("depends_on") or []:
            dep_id = str(raw_dep or "").strip()
            if dep_id:
                refs.setdefault(dep_id, set()).add(cid)

    all_dep_ids = sorted(set(refs.keys()) | set(resolved_map.keys()))
    deps: list[dict[str, Any]] = []
    for dep_id in all_dep_ids:
        referenced_by = sorted(refs.get(dep_id, set()))
        if dep_id in cases:
            dep_case = cases.get(dep_id)
            case_status = (
                str(dep_case.get("last_status") or "NEVER_RUN").upper()
                if isinstance(dep_case, dict)
                else "NEVER_RUN"
            )
            is_resolved = case_status == "PASS" and not _unresolved_dependencies(ledger, dep_id)
            deps.append({
                "id": dep_id,
                "kind": "qa_case",
                "status": "RESOLVED" if is_resolved else "PENDING",
                "case_status": case_status,
                "referenced_by": referenced_by,
            })
        else:
            entry = resolved_map.get(dep_id)
            is_resolved = isinstance(entry, dict)
            deps.append({
                "id": dep_id,
                "kind": "named_dependency",
                "status": "RESOLVED" if is_resolved else "PENDING",
                "referenced_by": referenced_by,
                "resolved_at": str(entry.get("resolved_at") or "") if is_resolved else "",
                "note": str(entry.get("note") or "") if is_resolved else "",
                "commit_sha": str(entry.get("commit_sha") or "") if is_resolved else "",
            })

    return {
        "status": "OK",
        "total_dependencies": len(deps),
        "pending_count": sum(1 for d in deps if d["status"] == "PENDING"),
        "resolved_count": sum(1 for d in deps if d["status"] == "RESOLVED"),
        "dependencies": deps,
    }


def cmd_status(repo: Path, _args: argparse.Namespace) -> dict[str, Any]:
    lp = ledger_path(repo)
    ledger = load_ledger(repo)
    counts = {s: 0 for s in CASE_STATUSES}
    waiting_dependency = 0
    for cid, c in ledger["cases"].items():
        if isinstance(c, dict):
            st = str(c.get("last_status") or "NEVER_RUN").upper()
            counts[st] = counts.get(st, 0) + 1
            if _unresolved_dependencies(ledger, cid):
                waiting_dependency += 1
    return {
        "status": "OK",
        "ledger": lp.as_posix(),
        "exists": lp.is_file(),
        "total_cases": len(ledger["cases"]),
        "counts": counts,
        "waiting_dependency": waiting_dependency,
        "resolved_dependencies": len(ledger.get("resolved_dependencies") or {}),
        "ux_reviews": len(ledger["ux_reviews"]),
        "perf_baselines": len(ledger["perf_baselines"]),
        "updated_at": ledger.get("updated_at", ""),
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="subcommand", required=True)

    def _add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
        p.add_argument("--json", action="store_true")

    p_pack = sub.add_parser("pack", help="List features or generate a Feature QA Dossier (+ optional repomix)")
    _add_common(p_pack)
    p_pack.add_argument("--list-features", action="store_true")
    p_pack.add_argument("--feature", default="")
    p_pack.add_argument("--max-chars", type=int, default=60000)
    p_pack.add_argument(
        "--design-max-chars",
        dest="design_max_chars",
        type=int,
        default=_DESIGN_SSOT_MAX_CHARS,
        help=f"Max chars of DESIGN.md SSOT to embed (default {_DESIGN_SSOT_MAX_CHARS}; 0 = unlimited)",
    )
    p_pack.add_argument("--out", default="")
    p_pack.add_argument("--with-repomix", action="store_true")

    p_init = sub.add_parser("init", help="Initialize .agents/project-context/qa-ledger.json")
    _add_common(p_init)

    p_add = sub.add_parser("add", help="Add or update a QA test case")
    _add_common(p_add)
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--feature", required=True)
    p_add.add_argument("--screen", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--goal", default="")
    p_add.add_argument("--category", default="HAPPY", choices=CASE_CATEGORIES)
    p_add.add_argument("--steps", action="append", default=[])
    p_add.add_argument("--expected", default="")
    p_add.add_argument("--files", action="append", default=[])
    p_add.add_argument("--symbols", action="append", default=[])
    p_add.add_argument("--depends-on", dest="depends_on", action="append", default=[])
    p_add.add_argument("--clear-depends-on", dest="clear_depends_on", action="store_true")
    p_add.add_argument("--reset-status", action="store_true")

    p_imp = sub.add_parser("import", help="Bulk-import QA test cases from JSON")
    _add_common(p_imp)
    p_imp.add_argument("--file", required=True)
    p_imp.add_argument("--reset-status", action="store_true")

    p_rec = sub.add_parser("record", help="Record execution status and snapshot file + dependency hashes")
    _add_common(p_rec)
    p_rec.add_argument("--id", required=True)
    p_rec.add_argument("--status", required=True, choices=("PASS", "FAIL", "BLOCKED", "SKIPPED"))
    p_rec.add_argument("--observed", default="")
    p_rec.add_argument("--screenshot", default="")
    p_rec.add_argument("--session", default="")
    p_rec.add_argument("--issue", default="")

    p_ux = sub.add_parser("ux-record", help="Record screen goal-fulfillment and 7-axis UX critique")
    _add_common(p_ux)
    p_ux.add_argument("--file", default="")
    p_ux.add_argument("--screen", default="")
    p_ux.add_argument("--feature", default="app")
    p_ux.add_argument("--goal", default="")
    p_ux.add_argument("--goal-fulfilled", dest="goal_fulfilled", default="PARTIAL", choices=GOAL_FULFILLED_VALUES)
    p_ux.add_argument("--score", type=float, default=None)
    p_ux.add_argument("--axes-json", dest="axes_json", default="{}")
    p_ux.add_argument("--strengths", default="")
    p_ux.add_argument("--pain-points", dest="pain_points", default="")
    p_ux.add_argument("--recommendations", default="")
    p_ux.add_argument("--files", action="append", default=[])
    p_ux.add_argument("--montage", default="")

    p_plan = sub.add_parser("plan", help="Deterministically compute MUST_RUN vs SKIP_VERIFIED vs WAITING_DEPENDENCY (0 LLM tokens)")
    _add_common(p_plan)
    p_plan.add_argument("--feature", default="")
    p_plan.add_argument("--include-ux", action="store_true")

    p_rdep = sub.add_parser("resolve-dep", help="Mark a named dependency as resolved and report newly unblocked cases")
    _add_common(p_rdep)
    p_rdep.add_argument("--id", required=True)
    p_rdep.add_argument("--note", default="")

    p_udep = sub.add_parser("unresolve-dep", help="Unresolve a named dependency and report reblocked cases")
    _add_common(p_udep)
    p_udep.add_argument("--id", required=True)

    p_ldeps = sub.add_parser("list-deps", help="List all referenced QA-case and named dependencies")
    _add_common(p_ldeps)

    p_rep = sub.add_parser("report", help="Generate dual-part Markdown QA + UX Critique report")
    _add_common(p_rep)
    p_rep.add_argument("--feature", default="")
    p_rep.add_argument("--out", default="")

    p_rm = sub.add_parser("remove", help="Remove a retired test case or UX review from qa-ledger.json")
    _add_common(p_rm)
    p_rm.add_argument("--id", default="")
    p_rm.add_argument("--ux-key", dest="ux_key", default="")

    p_st = sub.add_parser("status", help="Print QA ledger summary")
    _add_common(p_st)
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_output()
    parser = build_parser()
    args = parser.parse_args(argv)
    repo = args.repo.resolve()
    handlers = {
        "pack": cmd_pack,
        "init": cmd_init,
        "add": cmd_add,
        "import": cmd_import,
        "record": cmd_record,
        "ux-record": cmd_ux_record,
        "plan": cmd_plan,
        "resolve-dep": cmd_resolve_dep,
        "unresolve-dep": cmd_unresolve_dep,
        "list-deps": cmd_list_deps,
        "report": cmd_report,
        "remove": cmd_remove,
        "status": cmd_status,
    }
    try:
        res = handlers[args.subcommand](repo, args)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValidationError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
