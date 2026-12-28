#!/usr/bin/env python3
"""Roborazzi Full-Height Screen & Neural UI Map CLI (`python .agents/harness.py ui-map`).

Zero external dependencies (Python 3.10+ stdlib only).

Subcommands:
    init               Auto-detect packages/RTL/Roborazzi, write config, scaffold Kotlin capture suite
    sync               Incremental SHA-256 sync: prune deleted screens/PNGs, run targeted Roborazzi, render AI + HTML map
    diff               Inspect ONLY screens/popups/components updated in the last sync (supports --montage)
    status             Instant (<150ms) freshness & coverage check (--check exits 1 when stale)
    query              Zero-token AI queries (--screen, --component, --changed, --gaps, --path-from/--path-to)
    open               Open `.agents/ui-map/ui-map.html` in browser (or `--serve` localhost-only preview server)
    scaffold-previews  Generate copy-ready @Preview stubs for MISSING_PREVIEW / MISSING_STATE_PREVIEW gaps
    prune              Remove orphaned images/cards not referenced by the current ui-map.json
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import http.server
import json
import os
import re
import socketserver
import struct
import subprocess
import sys
import threading
import time
import webbrowser
from collections import deque
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _png_montage import build_contact_sheet  # noqa: E402
from _ui_map_extractor import (  # noqa: E402
    _SKIP_PARTS,
    _TEST_SOURCE_PARTS,
    detect_rtl_support,
    detect_ui_packages,
    extract_ui_topology,
    slugify,
)
from _ui_map_render import (  # noqa: E402
    build_node_card,
    card_filename,
    render_interactive_html,
    render_ui_map_markdown,
)
from _ui_map_templates import (  # noqa: E402
    build_default_config,
    render_full_height_capturer_kt,
    render_gradle_setup_guide,
    render_roborazzi_suite_kt,
)
from _vnext_common import (  # noqa: E402
    ValidationError,
    atomic_write_json,
    atomic_write_text,
    configure_utf8_output,
    read_json,
    utc_now,
)
from roborazzi_gate import detect_roborazzi, inspect_uitree_files  # noqa: E402

CONFIG_REL_PATH = ".agents/project-context/ui-map-config.json"
DEFAULT_OUT_REL = ".agents/ui-map"
_ALLOWED_PRUNE_SUFFIXES = (".png", ".json")
_UI_PATH_SEGMENTS = frozenset({
    "ui", "presentation", "screen", "screens", "component", "components",
    "designsystem", "design", "navigation", "nav", "theme", "widget", "widgets",
    "dialog", "dialogs", "sheet", "sheets", "overlay", "overlays", "view", "views",
})
_UI_FILE_SUFFIXES = (
    "Screen", "Page", "Route", "Destination", "Dialog", "BottomSheet", "Sheet",
    "Popup", "Modal", "Overlay", "Drawer", "Preview", "Previews", "Theme",
    "Colors", "Typography", "NavGraph", "Navigation", "NavHost", "Activity",
    "Fragment", "UiState", "ViewState", "ViewModel", "ScreenModel",
    "Component", "Components", "Card", "Bar", "Button", "Banner", "Header",
    "Footer", "Badge", "Chip",
)
_UI_CONTENT_MARKERS = (
    "@Composable",
    "@Preview",
    "NavHost",
    "NavDisplay",
    "ModalBottomSheet",
    "AlertDialog",
    "UiState",
    "ViewState",
)


def _default_repo() -> Path:
    env_repo = os.environ.get("HARNESS_REPO", "").strip()
    if env_repo:
        return Path(env_repo).resolve()
    return Path(__file__).resolve().parents[2]


def _load_config(repo: Path) -> dict[str, Any]:
    cfg_path = repo / CONFIG_REL_PATH
    if cfg_path.is_file():
        try:
            data = read_json(cfg_path)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, ValidationError):
            pass
    has_rtl = detect_rtl_support(repo)
    pkgs = detect_ui_packages(repo)
    robo = detect_roborazzi(repo)
    mod = robo["modules"][0] if robo.get("modules") else ":app"
    return build_default_config(
        packages=pkgs,
        has_rtl=has_rtl,
        module=mod,
        roborazzi_installed=bool(robo.get("installed")),
    )


def _out_dir(repo: Path, cfg: dict[str, Any]) -> Path:
    raw = str(cfg.get("output_dir") or DEFAULT_OUT_REL).strip().replace("\\", "/")
    candidate = (repo / raw).resolve()
    if not candidate.is_relative_to(repo.resolve()):
        raise ValidationError(f"ui-map output_dir escapes repository root: {raw}")
    return candidate


def _safe_unlink_under(path: Path, root: Path) -> bool:
    """Safely delete a generated image/card file strictly inside `root`, refusing symlinks."""
    if not path.exists() or path.is_symlink():
        return False
    resolved = path.resolve()
    root_resolved = root.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValidationError(f"Refusing to delete file outside ui-map directory: {path}")
    if resolved.suffix.lower() not in _ALLOWED_PRUNE_SUFFIXES:
        return False
    resolved.unlink(missing_ok=True)
    return True


def _read_png_dimensions_fast(path: Path) -> tuple[int, int]:
    """Read PNG (width, height) from the 24-byte IHDR header without decompressing pixels (~500x faster)."""
    try:
        with path.open("rb") as fh:
            hdr = fh.read(24)
        if len(hdr) == 24 and hdr[:8] == b"\x89PNG\r\n\x1a\n" and hdr[12:16] == b"IHDR":
            w, h = struct.unpack(">II", hdr[16:24])
            if 0 < w <= 32768 and 0 < h <= 65536:
                return int(w), int(h)
    except (OSError, struct.error):
        pass
    return 0, 0


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    try:
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


def _resolve_active_modes(cfg: dict[str, Any], tier_override: str | None = None) -> list[str]:
    raw = (tier_override or str(cfg.get("default_mode_tier") or "default")).strip()
    tier = raw.lower()
    modes = cfg.get("modes") if isinstance(cfg.get("modes"), list) else []
    known_ids = [str(m.get("id")) for m in modes if isinstance(m, dict) and m.get("id")]
    if not known_ids:
        known_ids = ["light_ltr", "dark_ltr"]
    if tier == "fast":
        return [known_ids[0]]
    if tier == "full":
        return known_ids
    if tier == "default":
        picked = [
            str(m.get("id"))
            for m in modes
            if isinstance(m, dict) and m.get("id") and str(m.get("tier") or "default").lower() == "default"
        ]
        return picked or [known_ids[0]]
    # Explicit comma-separated mode IDs (e.g. `dark_ltr` or `light_rtl,dark_rtl`)
    explicit = [tok.strip().lower() for tok in raw.split(",") if tok.strip()]
    known_set = {k.lower(): k for k in known_ids}
    valid = [known_set[e] for e in explicit if e in known_set]
    if valid:
        return valid
    raise ValidationError(
        f"Unknown --modes value '{raw}'. Use fast|default|full or comma-separated mode IDs: {', '.join(known_ids)}"
    )


def _module_dir(repo: Path, module: str) -> Path:
    clean = str(module or ":app").strip().lstrip(":")
    if not clean:
        return repo
    return repo / Path(*clean.split(":"))


def _primary_package(repo: Path, cfg: dict[str, Any]) -> str:
    try:
        import _product
        app_id = str(getattr(_product, "APPLICATION_ID", "") or "").strip()
        if app_id and app_id != "com.example.app":
            return re.sub(r"\.(?:debug|staging|dev)$", "", app_id)
    except Exception:
        pass
    pkgs = cfg.get("packages") if isinstance(cfg.get("packages"), list) else []
    if pkgs and isinstance(pkgs[0], str) and pkgs[0].strip():
        return pkgs[0].strip()
    return "com.example.app"


def _find_roborazzi_suite_file(repo: Path, module: str) -> Path | None:
    mod_dir = _module_dir(repo, module)
    if not mod_dir.is_dir():
        return None
    for cand in mod_dir.rglob("UiMapRoborazziSuiteTest.kt"):
        if cand.is_file():
            return cand
    return None


def cmd_init(repo: Path, *, config_only: bool = False, force: bool = False, module: str | None = None) -> dict[str, Any]:
    has_rtl = detect_rtl_support(repo)
    pkgs = detect_ui_packages(repo)
    robo = detect_roborazzi(repo)
    target_mod = module or (robo["modules"][0] if robo.get("modules") else ":app")
    if not _module_dir(repo, target_mod).is_dir():
        # Fall back to first existing subproject directory or root
        for guess in (":app", ":androidApp", ":composeApp", ":"):
            if _module_dir(repo, guess).is_dir():
                target_mod = guess
                break

    cfg = build_default_config(
        packages=pkgs,
        has_rtl=has_rtl,
        module=target_mod,
        roborazzi_installed=bool(robo.get("installed")),
    )
    cfg_path = repo / CONFIG_REL_PATH
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(cfg_path, cfg)

    out_dir = _out_dir(repo, cfg)
    (out_dir / "images" / "screens").mkdir(parents=True, exist_ok=True)
    (out_dir / "images" / "overlays").mkdir(parents=True, exist_ok=True)
    (out_dir / "images" / "components").mkdir(parents=True, exist_ok=True)
    (out_dir / "cards").mkdir(parents=True, exist_ok=True)

    written_files: list[str] = [CONFIG_REL_PATH]
    pkg_name = _primary_package(repo, cfg)
    pkg_rel = Path(*pkg_name.split(".")) / "uimap"
    mod_dir = _module_dir(repo, target_mod)

    if not config_only:
        if (mod_dir / "src" / "androidUnitTest" / "kotlin").is_dir():
            test_root = mod_dir / "src" / "androidUnitTest" / "kotlin" / pkg_rel
        elif (mod_dir / "src" / "test" / "kotlin").is_dir():
            test_root = mod_dir / "src" / "test" / "kotlin" / pkg_rel
        else:
            test_root = mod_dir / "src" / "test" / "java" / pkg_rel
        test_root.mkdir(parents=True, exist_ok=True)

        topo_probe = extract_ui_topology(repo)
        include_compose = bool(topo_probe.get("has_compose") or not topo_probe.get("has_xml") or robo.get("composable_preview_scanner"))
        capturer_path = test_root / "UiMapFullHeightCapturer.kt"
        suite_path = test_root / "UiMapRoborazziSuiteTest.kt"
        if force or not capturer_path.is_file():
            atomic_write_text(capturer_path, render_full_height_capturer_kt(pkg_name, include_compose=include_compose))
            written_files.append(capturer_path.relative_to(repo).as_posix())
        if force or not suite_path.is_file():
            atomic_write_text(suite_path, render_roborazzi_suite_kt(pkg_name, cfg["packages"], has_rtl, include_compose=include_compose))
            written_files.append(suite_path.relative_to(repo).as_posix())

    guide_rel = ""
    if not robo.get("installed") or not robo.get("composable_preview_scanner"):
        guide_path = out_dir / "gradle-setup-guide.md"
        atomic_write_text(guide_path, render_gradle_setup_guide(target_mod, cfg["packages"], robo))
        guide_rel = guide_path.relative_to(repo).as_posix()
        written_files.append(guide_rel)

    return {
        "status": "PASS",
        "config_file": CONFIG_REL_PATH,
        "output_dir": out_dir.relative_to(repo).as_posix(),
        "module": target_mod,
        "packages": cfg["packages"],
        "has_rtl": has_rtl,
        "active_modes": _resolve_active_modes(cfg),
        "roborazzi_ready": bool(robo.get("installed") and robo.get("composable_preview_scanner")),
        "gradle_setup_guide": guide_rel,
        "written_files": written_files,
    }


def _match_capture_to_nodes(
    png_path: Path,
    meta: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
) -> tuple[list[tuple[str, str]], str]:
    """Resolve `([(node_id, state_name), ...], mode_id)` for a PNG capture file (supports multi-parent shared previews)."""
    preview_fqn = str(meta.get("preview_fqn") or "").strip()
    mode_id = str(meta.get("mode_id") or "").strip()
    stem = png_path.stem

    # Parse `<slug>__<state>__<mode>__<hash>` or `<slug>__<mode>__<hash>` fallback
    parts = stem.split("__")
    inferred_state = "Default"
    if not mode_id:
        for tok in parts:
            if tok.lower() in ("light_ltr", "dark_ltr", "light_rtl", "dark_rtl", "light-ltr", "dark-ltr", "light-rtl", "dark-rtl", "compact_360", "font_135"):
                mode_id = tok.replace("-", "_").lower()
                break
        if not mode_id:
            mode_id = "light_ltr"

    # 1. Explicit preview_fqn in meta.json MUST match live preview(s) (exact FQN first, then package/short function name)
    preview_index = int(meta.get("preview_index") or 0)
    preview_name = str(meta.get("preview_name") or "").strip()
    if preview_fqn:
        def _format_state(pv: dict[str, Any]) -> str:
            base_state = pv.get("state") or "Default"
            if preview_name and base_state == "Default":
                base_state = preview_name
            elif preview_index > 0:
                base_state = f"{base_state} #{preview_index}"
            return base_state

        # Pass 1a: exact FQN match across ALL nodes (supports shared body/route wrappers + prevents same-name collisions!)
        exact_hits: list[tuple[str, str]] = []
        seen_nids: set[str] = set()
        for nid, node in nodes.items():
            for pv in node.get("previews") or []:
                if pv.get("fqn") == preview_fqn:
                    if nid not in seen_nids:
                        seen_nids.add(nid)
                        exact_hits.append((nid, _format_state(pv)))
                    break
        if exact_hits:
            return exact_hits, mode_id

        # Pass 1b: match by package + short function name, or unique short function name
        short_fn = preview_fqn.split(".")[-1]
        fqn_pkg = ".".join(preview_fqn.split(".")[:-2]) if preview_fqn.count(".") >= 2 else ""
        pkg_hits: list[tuple[str, str]] = []
        fn_hits: list[tuple[str, str]] = []
        for nid, node in nodes.items():
            for pv in node.get("previews") or []:
                if pv.get("function_name") == short_fn:
                    st = _format_state(pv)
                    if fqn_pkg and node.get("package") == fqn_pkg:
                        pkg_hits.append((nid, st))
                    fn_hits.append((nid, st))
                    break
        if pkg_hits:
            return pkg_hits, mode_id
        if len(fn_hits) == 1:
            return fn_hits, mode_id
        # Explicit preview_fqn did not match any live @Preview -> deleted/renamed preview -> prune!
        return [], mode_id

    # 2. Match explicit `xml_layout` (from XML LayoutInflater Roborazzi captures) or `node_id` in meta.json
    explicit_xml = str(meta.get("xml_layout") or "").strip()
    explicit_nid = str(meta.get("node_id") or "").strip()
    if explicit_xml:
        if explicit_nid and explicit_nid in nodes and nodes[explicit_nid].get("xml_layout") == explicit_xml:
            return [(explicit_nid, str(meta.get("state") or inferred_state))], mode_id
        for nid, node in nodes.items():
            if node.get("xml_layout") == explicit_xml:
                return [(nid, str(meta.get("state") or inferred_state))], mode_id
        return [], mode_id
    if explicit_nid and explicit_nid in nodes:
        return [(explicit_nid, str(meta.get("state") or inferred_state))], mode_id

    # 3. Match stem slug against preview function names or node names
    stem_head = slugify(parts[0], max_len=60)
    if len(parts) >= 3 and parts[1].lower().replace("-", "_") != mode_id:
        inferred_state = parts[1].replace("-", " ").title()

    slug_hits: list[tuple[str, str]] = []
    for nid, node in nodes.items():
        for pv in node.get("previews") or []:
            if slugify(pv.get("function_name", ""), max_len=60) == stem_head:
                slug_hits.append((nid, pv.get("state") or inferred_state))
                break
    if slug_hits:
        return slug_hits, mode_id
    for nid, node in nodes.items():
        if slugify(node["name"], max_len=60) == stem_head:
            return [(nid, str(meta.get("state") or inferred_state))], mode_id
    return [], mode_id


def _match_capture_to_node(
    png_path: Path,
    meta: dict[str, Any],
    nodes: dict[str, dict[str, Any]],
) -> tuple[str | None, str, str]:
    """Backwards-compatible single-target wrapper around `_match_capture_to_nodes`."""
    hits, mode_id = _match_capture_to_nodes(png_path, meta, nodes)
    if hits:
        return hits[0][0], hits[0][1], mode_id
    return None, "Default", mode_id


def _load_sync_cache(out_dir: Path) -> dict[str, Any]:
    cache_path = out_dir / ".sync-cache.json"
    if cache_path.is_file():
        try:
            data = read_json(cache_path)
            if isinstance(data, dict):
                return data
        except (OSError, ValueError, ValidationError):
            pass
    return {"schema_version": 1, "topology_sha256": "", "nodes": {}, "capture_hashes": {}, "edges": []}


def _compute_diff(topo: dict[str, Any], prev_cache: dict[str, Any]) -> dict[str, Any]:
    prev_nodes = prev_cache.get("nodes") if isinstance(prev_cache.get("nodes"), dict) else {}
    cur_nodes = topo.get("nodes") or {}
    added: list[str] = []
    modified_direct: list[str] = []
    modified_dep: list[str] = []
    unchanged: list[str] = []
    deleted: list[str] = []

    for nid, node in sorted(cur_nodes.items()):
        old = prev_nodes.get(nid)
        if not isinstance(old, dict):
            added.append(nid)
        elif old.get("own_sha256") != node["own_sha256"]:
            modified_direct.append(nid)
        elif old.get("visual_sha256") != node["visual_sha256"]:
            modified_dep.append(nid)
        else:
            unchanged.append(nid)

    for old_nid in sorted(prev_nodes):
        if old_nid not in cur_nodes:
            deleted.append(old_nid)

    prev_edges = {
        (e["source"], e["target"], e["kind"], e.get("trigger", ""))
        for e in (prev_cache.get("edges") or [])
        if isinstance(e, dict)
    }
    cur_edges = {
        (e["source"], e["target"], e["kind"], e.get("trigger", ""))
        for e in (topo.get("edges") or [])
    }
    edges_added = sorted(cur_edges - prev_edges)
    edges_removed = sorted(prev_edges - cur_edges)

    return {
        "added": added,
        "modified_direct": modified_direct,
        "modified_dependency": modified_dep,
        "unchanged": unchanged,
        "deleted": deleted,
        "edges_added": [{"source": s, "target": t, "kind": k, "trigger": tr} for s, t, k, tr in edges_added],
        "edges_removed": [{"source": s, "target": t, "kind": k, "trigger": tr} for s, t, k, tr in edges_removed],
    }


def _resolve_unit_test_task(repo: Path, cfg: dict[str, Any], mod: str) -> str:
    explicit = str(cfg.get("gradle_test_task") or "").strip()
    if explicit:
        return explicit
    try:
        from _variants import resolve_assemble_task
        asm = resolve_assemble_task(repo)
        if ":assemble" in asm:
            asm_mod, variant_suffix = asm.rsplit(":assemble", 1)
            if variant_suffix:
                target_m = mod if mod != ":" else asm_mod
                prefix = f"{target_m.rstrip(':')}:" if target_m and target_m != ":" else ""
                return f"{prefix}test{variant_suffix}UnitTest"
    except Exception:
        pass
    return f"{mod.rstrip(':')}:testDebugUnitTest" if mod != ":" else "testDebugUnitTest"


def _emit_progress(msg: str, *, enabled: bool = True) -> None:
    if enabled:
        print(msg, file=sys.stderr, flush=True)


def _count_live_artifacts(images_dir: Path) -> tuple[int, int]:
    pngs = 0
    metas = 0
    if not images_dir.is_dir():
        return 0, 0
    for _root, _dirs, files in os.walk(images_dir):
        for fn in files:
            if fn.endswith(".png") and not fn.endswith((".annotated.png", "_compare.png", "_actual.png")) and ".__page" not in fn:
                pngs += 1
            elif fn.endswith(".meta.json"):
                metas += 1
    return pngs, metas


def _run_targeted_roborazzi(
    repo: Path,
    cfg: dict[str, Any],
    out_dir: Path,
    filter_fqns: list[str],
    active_modes: list[str],
    *,
    modes_tier: str | None = None,
    xml_targets: list[tuple[str, str, str]] | None = None,
    skip_compose: bool = False,
    skip_existing: bool = False,
    progress: bool = True,
) -> dict[str, Any]:
    robo = detect_roborazzi(repo)
    if not robo.get("installed"):
        return {"ran": False, "reason": "Roborazzi is not configured in Gradle; ran graph-only sync."}
    mod = str(cfg.get("gradle_module") or (robo["modules"][0] if robo.get("modules") else ":app"))
    suite_file = _find_roborazzi_suite_file(repo, mod)
    if suite_file is None:
        return {"ran": False, "reason": "UiMapRoborazziSuiteTest.kt not scaffolded yet; run `ui-map init`."}

    images_dir = out_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    task = _resolve_unit_test_task(repo, cfg, mod)
    # `--rerun` forces ONLY the unit test task to re-execute on a new filter while keeping upstream
    # module compilation UP-TO-DATE / FROM-CACHE (fast incremental build!).
    cmd = [
        sys.executable,
        "-u",
        str(SCRIPTS_DIR / "run_gradle_task.py"),
        task,
        "--rerun",
        "--tests",
        "*.UiMapRoborazziSuiteTest",
        "-Proborazzi.test.record=true",
        "-Proborazzi.dumpUiTree=true",
        f"-Proborazzi.uiMap.modes={','.join(active_modes)}",
        f"-Proborazzi.uiMap.outDir={images_dir.resolve().as_posix()}",
    ]
    if (modes_tier or str(cfg.get("default_mode_tier") or "default")).lower() != "full":
        comp_modes = [str(m) for m in (cfg.get("component_modes") or []) if isinstance(m, str) and m.strip()]
        if comp_modes:
            cmd.append(f"-Proborazzi.uiMap.componentModes={','.join(comp_modes)}")
    if skip_existing:
        cmd.append("-Proborazzi.uiMap.skipExisting=true")
    filter_file = out_dir / ".filter-targets.txt"
    if skip_compose:
        cmd.append("-Proborazzi.uiMap.skipCompose=true")
        if filter_file.is_file():
            filter_file.unlink(missing_ok=True)
    elif filter_fqns:
        # Use a filter file to avoid Windows 8,191-char command-line length overflow on large repos.
        atomic_write_text(filter_file, "\n".join(filter_fqns) + "\n")
        cmd.append(f"-Proborazzi.uiMap.filterFile={filter_file.resolve().as_posix()}")
    elif filter_file.is_file():
        filter_file.unlink(missing_ok=True)

    xml_targets_file = out_dir / ".xml-targets.txt"
    if xml_targets:
        atomic_write_text(
            xml_targets_file,
            "\n".join(f"{nid}|{lname}|{bucket}" for nid, lname, bucket in xml_targets) + "\n",
        )
        cmd.append(f"-Proborazzi.uiMap.xmlTargetsFile={xml_targets_file.resolve().as_posix()}")
    elif xml_targets_file.is_file():
        xml_targets_file.unlink(missing_ok=True)

    base_pngs, base_metas = _count_live_artifacts(images_dir)
    compose_desc = "skip" if skip_compose else (f"{len(filter_fqns)} filtered" if filter_fqns else "all")
    resume_tag = ", resume=skipExisting" if skip_existing else ""
    _emit_progress(
        f"[UI-MAP 2/4] Running Roborazzi ({task} | compose={compose_desc}, xml={len(xml_targets or [])}, modes={','.join(active_modes)}{resume_tag})...",
        enabled=progress,
    )

    t_start = time.monotonic()
    lines: list[str] = []
    stop_evt = threading.Event()

    def _poll_png_progress() -> None:
        last_reported = (-1, -1)
        while not stop_evt.wait(4.0):
            cur_pngs, cur_metas = _count_live_artifacts(images_dir)
            elapsed = int(time.monotonic() - t_start)
            new_p = max(0, cur_pngs - base_pngs)
            new_m = max(0, cur_metas - base_metas)
            if (cur_pngs, cur_metas) != last_reported or elapsed % 12 < 4:
                last_reported = (cur_pngs, cur_metas)
                _emit_progress(
                    f"[UI-MAP 2/4] Capturing... {cur_pngs} PNGs (+{new_p} new), {cur_metas} meta (+{new_m} new) [{elapsed}s]",
                    enabled=progress,
                )

    watcher = threading.Thread(target=_poll_png_progress, daemon=True)
    if progress:
        watcher.start()

    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(repo),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            line = raw_line.rstrip("\r\n")
            lines.append(line)
            if progress and line.strip():
                _emit_progress(f"  {line}", enabled=True)
        rc = int(proc.wait())
    finally:
        stop_evt.set()
        if progress:
            watcher.join(timeout=1.0)

    tail = "\n".join(lines[-12:])
    return {
        "ran": True,
        "ok": rc == 0,
        "exit_code": rc,
        "task": task,
        "filtered_preview_count": len(filter_fqns),
        "filtered_xml_count": len(xml_targets or []),
        "modes": active_modes,
        "output_tail": tail if rc != 0 else "",
    }


def _ensure_initialized_for_sync(repo: Path, *, graph_only: bool) -> dict[str, Any] | None:
    """Auto-initialize UI Map config (and Kotlin suite when Roborazzi is ready) on first sync."""
    cfg_path = repo / CONFIG_REL_PATH
    init_res: dict[str, Any] | None = None
    if not cfg_path.is_file():
        init_res = cmd_init(repo, config_only=True)
    if not graph_only:
        robo = detect_roborazzi(repo)
        if robo.get("installed"):
            topo_probe = extract_ui_topology(repo)
            can_scaffold = bool(robo.get("composable_preview_scanner") or (topo_probe.get("has_xml") and not topo_probe.get("has_compose")))
            if can_scaffold:
                cfg = _load_config(repo)
                mod = str(cfg.get("gradle_module") or (robo["modules"][0] if robo.get("modules") else ":app"))
                if _find_roborazzi_suite_file(repo, mod) is None:
                    init_res = cmd_init(repo, config_only=False, force=False, module=mod)
    return init_res


def is_ui_map_relevant_path(
    repo: Path,
    rel: str,
    *,
    deleted: bool = False,
    known_node_files: set[str] | None = None,
) -> bool:
    """Return True if `rel` can affect Compose or XML UI screens, overlays, components, navigation, or states."""
    norm = str(rel or "").replace("\\", "/").lstrip("./")
    if not norm:
        return False
    parts = [p for p in norm.split("/") if p]
    lower_parts = [p.lower() for p in parts]
    if any(p in _SKIP_PARTS for p in parts) or any(lp in _TEST_SOURCE_PARTS for lp in lower_parts):
        return False

    lower_norm = norm.lower()
    if lower_norm.endswith(".xml"):
        return bool(re.search(r"(?:^|/)res/(?:layout|navigation)(?:-[^/]+)?/", lower_norm))
    if not lower_norm.endswith((".kt", ".java")):
        return False

    if any(lp in _UI_PATH_SEGMENTS for lp in lower_parts[:-1]):
        return True
    stem = Path(norm).stem
    if any(stem.endswith(sfx) for sfx in _UI_FILE_SUFFIXES) or (lower_norm.endswith(".java") and stem.endswith("View")):
        return True
    if deleted:
        return bool(known_node_files and norm in known_node_files)

    full_path = repo / norm
    if not full_path.is_file():
        return False
    try:
        with full_path.open("r", encoding="utf-8", errors="ignore") as fh:
            head = fh.read(16384)
        return any(marker in head for marker in (*_UI_CONTENT_MARKERS, "R.layout.", "setContentView"))
    except OSError:
        return False


def bootstrap_ui_map(repo: Path) -> dict[str, Any]:
    """Safely auto-bootstrap `.agents/ui-map/` inside `.agents/` during harness install/update.

    Never writes outside `.agents/` (preserves application snapshot immutability).
    Silently skips repositories with no detected UI Composables/Activities/Fragments.
    """
    repo_res = Path(repo).resolve()
    out_existing = (repo_res / DEFAULT_OUT_REL / "ui-map.json").is_file()
    topo = extract_ui_topology(repo_res)
    counts = topo.get("counts") or {}
    total_nodes = int(counts.get("screens", 0)) + int(counts.get("overlays", 0)) + int(counts.get("components", 0))
    if total_nodes == 0 and not out_existing:
        return {"status": "SKIPPED", "reason": "no_ui_nodes_detected"}
    res = cmd_sync(repo_res, graph_only=True, _precomputed_topo=topo, progress=False)
    c = res.get("counts") or {}
    return {
        "status": str(res.get("status") or "PASS"),
        "screens": int(c.get("screens", 0)),
        "overlays": int(c.get("overlays", 0)),
        "components": int(c.get("components", 0)),
        "gaps": int(c.get("gaps", 0)),
    }


def auto_sync_graph_if_ui_delta(
    repo: Path,
    changed_rels: list[str],
    deleted_rels: list[str],
) -> dict[str, Any] | None:
    """Auto-refresh `.agents/ui-map/` (graph + HTML + orphan prune) when UI/Nav/Theme files change.

    Returns `None` with ~0ms overhead when no UI files changed or repo is not harness-managed.
    """
    if os.environ.get("HARNESS_SKIP_UI_MAP_AUTO_SYNC") == "1":
        return None
    repo_res = Path(repo).resolve()
    if not (repo_res / ".agents").is_dir():
        return None
    if not changed_rels and not deleted_rels:
        return None

    relevant = any(is_ui_map_relevant_path(repo_res, r, deleted=False) for r in changed_rels)
    if not relevant and deleted_rels:
        known_files: set[str] | None = None
        map_path = repo_res / DEFAULT_OUT_REL / "ui-map.json"
        if map_path.is_file():
            try:
                doc = read_json(map_path)
                nodes = doc.get("nodes") if isinstance(doc, dict) else None
                if isinstance(nodes, dict):
                    known_files = {
                        str(n.get("file_path") or "").replace("\\", "/")
                        for n in nodes.values()
                        if isinstance(n, dict) and n.get("file_path")
                    }
            except (OSError, ValueError, ValidationError):
                known_files = None
        relevant = any(
            is_ui_map_relevant_path(repo_res, r, deleted=True, known_node_files=known_files)
            for r in deleted_rels
        )
    if not relevant:
        return None

    out_existing = (repo_res / DEFAULT_OUT_REL / "ui-map.json").is_file()
    topo = extract_ui_topology(repo_res)
    counts = topo.get("counts") or {}
    total_nodes = int(counts.get("screens", 0)) + int(counts.get("overlays", 0)) + int(counts.get("components", 0))
    if total_nodes == 0 and not out_existing:
        return None
    return cmd_sync(repo_res, graph_only=True, _precomputed_topo=topo, progress=False)


def cmd_sync(
    repo: Path,
    *,
    graph_only: bool = False,
    full: bool = False,
    resume: bool = False,
    modes_tier: str | None = None,
    _precomputed_topo: dict[str, Any] | None = None,
    progress: bool = False,
) -> dict[str, Any]:
    t_sync_start = time.monotonic()
    _emit_progress("[UI-MAP 1/4] Scanning UI topology (Compose + XML)...", enabled=progress)
    _ensure_initialized_for_sync(repo, graph_only=graph_only)
    cfg = _load_config(repo)
    out_dir = _out_dir(repo, cfg)
    images_dir = out_dir / "images"
    cards_dir = out_dir / "cards"
    images_dir.mkdir(parents=True, exist_ok=True)
    cards_dir.mkdir(parents=True, exist_ok=True)

    prev_cache = _load_sync_cache(out_dir)
    prev_capture_hashes: dict[str, str] = prev_cache.get("capture_hashes") if isinstance(prev_cache.get("capture_hashes"), dict) else {}

    topo = _precomputed_topo if _precomputed_topo is not None else extract_ui_topology(repo)
    tc = topo.get("counts") or {}
    _emit_progress(
        f"[UI-MAP 1/4] Topology ready ({time.monotonic() - t_sync_start:.1f}s): "
        f"{tc.get('screens', 0)} screens, {tc.get('overlays', 0)} overlays, "
        f"{tc.get('components', 0)} components, {tc.get('previews', 0)} previews, {tc.get('xml_layouts', 0)} XML layouts",
        enabled=progress,
    )
    diff = _compute_diff(topo, prev_cache)
    active_modes = _resolve_active_modes(cfg, modes_tier)

    nodes: dict[str, dict[str, Any]] = topo["nodes"]
    added_set = set(diff["added"])
    mod_direct_set = set(diff["modified_direct"])
    mod_dep_set = set(diff["modified_dependency"])

    # Remove any previous montage so AI agents never inspect a stale montage from an earlier task.
    stale_montage = out_dir / "last-sync-montage.png"
    if stale_montage.is_file() and not stale_montage.is_symlink():
        stale_montage.unlink(missing_ok=True)

    for nid, node in nodes.items():
        if nid in added_set:
            node["change_kind"] = "ADDED"
        elif nid in mod_direct_set:
            node["change_kind"] = "MODIFIED_DIRECT"
        elif nid in mod_dep_set:
            node["change_kind"] = "MODIFIED_DEPENDENCY"
        else:
            node["change_kind"] = "UNCHANGED"
        node["captures"] = []
        node["capture_errors"] = []
        node["bounds_issues"] = []
        node["card_file"] = card_filename(nid, node["name"])

    # Determine targeted previews (Compose) & XML layouts for Roborazzi capture
    impacted_ids = sorted(added_set | mod_direct_set | mod_dep_set)
    filter_fqns: list[str] = []
    xml_targets: list[tuple[str, str, str]] = []
    effective_full = bool(full or resume)
    target_ids = sorted(nodes.keys()) if effective_full else impacted_ids
    for nid in target_ids:
        for pv in nodes[nid].get("previews") or []:
            if pv.get("fqn"):
                filter_fqns.append(pv["fqn"])
        xml_lname = str(nodes[nid].get("xml_layout") or "").strip()
        if xml_lname:
            kind = nodes[nid].get("kind")
            bucket = "overlays" if kind == "OVERLAY" else ("screens" if kind == "SCREEN" else "components")
            xml_targets.append((nid, xml_lname, bucket))

    roborazzi_run: dict[str, Any] = {"ran": False, "reason": "graph_only"}
    if not graph_only:
        if effective_full or filter_fqns or xml_targets:
            roborazzi_run = _run_targeted_roborazzi(
                repo,
                cfg,
                out_dir,
                [] if effective_full else filter_fqns,
                active_modes,
                modes_tier=modes_tier,
                xml_targets=xml_targets,
                skip_compose=bool(not effective_full and not filter_fqns and xml_targets),
                skip_existing=bool(resume),
                progress=progress,
            )
        else:
            roborazzi_run = {"ran": False, "reason": "no_impacted_previews"}

    _emit_progress("[UI-MAP 3/4] Ingesting PNGs, checking bounds & pruning orphans...", enabled=progress)

    # Ingest existing/fresh PNGs + .meta.json + .uitree.json and prune orphans!
    pruned_files: list[str] = []
    new_capture_hashes: dict[str, str] = {}
    kept_image_files: set[Path] = set()
    updated_captures: list[dict[str, Any]] = []
    total_captures = 0
    total_bounds_issues = 0

    configured_mode_ids = {
        str(m.get("id")).lower()
        for m in (cfg.get("modes") or [])
        if isinstance(m, dict) and m.get("id")
    }
    for png_path in sorted(images_dir.rglob("*.png")):
        if png_path.is_symlink() or not png_path.is_file():
            continue
        # Remove Roborazzi debug sidecars (*.annotated.png / *_compare.png / *_actual.png) so they never duplicate real screenshots
        if png_path.name.endswith((".annotated.png", "_compare.png", "_actual.png")):
            _safe_unlink_under(png_path, out_dir)
            continue
        meta_path = png_path.with_suffix(".meta.json")
        meta: dict[str, Any] = {}
        if meta_path.is_file():
            try:
                loaded = read_json(meta_path)
                if isinstance(loaded, dict):
                    meta = loaded
            except (OSError, ValueError, ValidationError):
                pass
        if str(meta.get("capture_mode") or "") == "error" or str(meta.get("error") or "").strip():
            # Stale PNG left behind from a previous run when the latest capture failed -> delete PNG, keep error meta!
            if _safe_unlink_under(png_path, out_dir):
                pruned_files.append(png_path.relative_to(out_dir).as_posix())
            continue

        matched_nodes, mode_id = _match_capture_to_nodes(png_path, meta, nodes)
        uitree_candidates = [
            Path(str(png_path) + ".uitree.json"),
            png_path.with_suffix(".uitree.json"),
        ]
        uitree_path = next((p for p in uitree_candidates if p.is_file() and not p.is_symlink()), None)
        mode_removed = bool(configured_mode_ids and mode_id and mode_id.lower() not in configured_mode_ids)

        if not matched_nodes or mode_removed:
            # Orphaned image belonging to a deleted/renamed screen, deleted @Preview, or removed mode -> prune immediately!
            for orphan in (png_path, meta_path, *(p for p in uitree_candidates if p.is_file())):
                if _safe_unlink_under(orphan, out_dir):
                    pruned_files.append(orphan.relative_to(out_dir).as_posix())
            continue

        kept_image_files.add(png_path.resolve())
        if meta_path.is_file():
            kept_image_files.add(meta_path.resolve())
        if uitree_path is not None:
            kept_image_files.add(uitree_path.resolve())

        width_px = int(meta.get("width_px") or 0)
        height_px = int(meta.get("height_px") or 0)
        pw, ph = _read_png_dimensions_fast(png_path)
        if pw > 0 and ph > 0:
            width_px, height_px = pw, ph

        png_rel = png_path.relative_to(out_dir).as_posix()
        png_sha = _sha256_file(png_path)
        new_capture_hashes[png_rel] = png_sha
        prev_sha = prev_capture_hashes.get(png_rel, "")
        pixel_changed = (prev_sha == "") or (prev_sha != png_sha)

        bounds_issues: list[dict[str, Any]] = []
        semantic_digest = ""
        if uitree_path is not None:
            audit = inspect_uitree_files(repo, [uitree_path], use_baseline=False)
            bounds_issues = audit.get("issues") or []
            digests = audit.get("digests") or []
            semantic_digest = digests[0] if digests else ""

        total_captures += 1
        recorded_update = False
        for matched_nid, state_name in matched_nodes:
            cap_entry = {
                "state": state_name,
                "mode": mode_id,
                "png_rel": png_rel,
                "png_repo_rel": png_path.relative_to(repo).as_posix(),
                "uitree_rel": uitree_path.relative_to(out_dir).as_posix() if uitree_path else "",
                "width_px": width_px,
                "height_px": height_px,
                "capture_mode": str(meta.get("capture_mode") or ("scroll_stitch" if height_px > max(1200, width_px * 2) else "single_viewport")),
                "scroll_pages": int(meta.get("scroll_pages") or 1),
                "truncated_scroll": bool(meta.get("truncated_scroll", False)),
                "png_sha256": png_sha,
                "pixel_changed": pixel_changed,
                "bounds_issue_count": len(bounds_issues),
                "semantic_digest": semantic_digest,
            }
            node = nodes[matched_nid]
            if not any(c.get("png_rel") == png_rel for c in node["captures"]):
                node["captures"].append(cap_entry)
            if state_name and state_name not in node["states"]:
                node["states"].append(state_name)
            if bounds_issues and not recorded_update:
                node["bounds_issues"].extend(bounds_issues)
                total_bounds_issues += len(bounds_issues)

            if (pixel_changed or node["change_kind"] != "UNCHANGED") and not recorded_update:
                updated_captures.append({
                    "node_id": matched_nid,
                    "node_name": node["name"],
                    "node_kind": node["kind"],
                    "change_kind": node["change_kind"],
                    **cap_entry,
                })
                recorded_update = True

    # Preserve error-bearing `.meta.json` sidecars from isolated preview failures before pruning orphans
    total_capture_errors = 0
    for stray in sorted(images_dir.rglob("*.json")):
        if stray.is_symlink() or not stray.is_file():
            continue
        if stray.resolve() in kept_image_files:
            continue
        if stray.name.endswith(".meta.json"):
            try:
                err_meta = read_json(stray)
            except (OSError, ValueError, ValidationError):
                err_meta = {}
            err_msg = str(err_meta.get("error") or "").strip() if isinstance(err_meta, dict) else ""
            if err_msg:
                err_nid, err_state, err_mode = _match_capture_to_node(stray.with_suffix("").with_suffix(".png"), err_meta, nodes)
                if err_nid is not None and (not configured_mode_ids or err_mode.lower() in configured_mode_ids):
                    nodes[err_nid]["capture_errors"].append({
                        "preview_fqn": str(err_meta.get("preview_fqn") or ""),
                        "state": err_state,
                        "mode": err_mode,
                        "error": err_msg[:300],
                    })
                    total_capture_errors += 1
                    kept_image_files.add(stray.resolve())
                    continue
        if _safe_unlink_under(stray, out_dir):
            pruned_files.append(stray.relative_to(out_dir).as_posix())

    # Write per-node cards and prune orphaned card JSONs
    expected_card_names = {node["card_file"] for node in nodes.values()}
    for existing_card in sorted(cards_dir.glob("*.json")):
        if existing_card.name not in expected_card_names:
            if _safe_unlink_under(existing_card, out_dir):
                pruned_files.append(existing_card.relative_to(out_dir).as_posix())

    now_iso = utc_now()
    last_delta_summary = {
        "added": len(diff["added"]),
        "modified": len(diff["modified_direct"]) + len(diff["modified_dependency"]),
        "modified_direct": len(diff["modified_direct"]),
        "modified_dependency": len(diff["modified_dependency"]),
        "deleted": len(diff["deleted"]),
        "pruned_files": len(pruned_files),
        "updated_captures": len(updated_captures),
        "pixel_changed_captures": sum(1 for c in updated_captures if c.get("pixel_changed")),
    }

    counts = dict(topo["counts"])
    counts["captures"] = total_captures
    counts["bounds_issues"] = total_bounds_issues
    counts["capture_errors"] = total_capture_errors

    map_doc: dict[str, Any] = {
        "schema_version": 1,
        "updated_at": now_iso,
        "repo_name": repo.name,
        "has_rtl": topo["has_rtl"],
        "active_modes": active_modes,
        "ui_packages": topo["ui_packages"],
        "theme_files": topo["theme_files"],
        "topology_sha256": topo["topology_sha256"],
        "counts": counts,
        "last_delta_summary": last_delta_summary,
        "roborazzi_run": roborazzi_run,
        "nodes": nodes,
        "edges": topo["edges"],
        "coverage_gaps": topo["coverage_gaps"],
    }

    for node in nodes.values():
        card = build_node_card(node, map_doc)
        card_path = cards_dir / node["card_file"]
        encoded = (json.dumps(card, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        if card_path.is_file():
            try:
                if card_path.read_bytes() == encoded:
                    continue
            except OSError:
                pass
        atomic_write_text(card_path, encoded.decode("utf-8"))

    delta_doc: dict[str, Any] = {
        "schema_version": 1,
        "updated_at": now_iso,
        "summary": last_delta_summary,
        "direct_edits": [
            {"id": nid, "name": nodes[nid]["name"], "kind": nodes[nid]["kind"], "file_path": nodes[nid]["file_path"], "card": f"cards/{nodes[nid]['card_file']}"}
            for nid in (diff["added"] + diff["modified_direct"])
            if nid in nodes
        ],
        "indirect_dependency_impact": [
            {"id": nid, "name": nodes[nid]["name"], "kind": nodes[nid]["kind"], "file_path": nodes[nid]["file_path"], "card": f"cards/{nodes[nid]['card_file']}"}
            for nid in diff["modified_dependency"]
            if nid in nodes
        ],
        "deleted_nodes": diff["deleted"],
        "pruned_files": sorted(pruned_files),
        "edges_added": diff["edges_added"],
        "edges_removed": diff["edges_removed"],
        "updated_captures": updated_captures,
        "new_bounds_issues": [
            {"node_id": nid, "node_name": nodes[nid]["name"], **iss}
            for nid in (diff["added"] + diff["modified_direct"] + diff["modified_dependency"])
            if nid in nodes
            for iss in (nodes[nid].get("bounds_issues") or [])
        ],
    }

    _emit_progress("[UI-MAP 4/4] Rendering UI_MAP.md, cards/, and interactive ui-map.html...", enabled=progress)
    atomic_write_json(out_dir / "ui-map.json", map_doc)
    atomic_write_json(out_dir / "last-sync-delta.json", delta_doc)
    atomic_write_text(out_dir / "UI_MAP.md", render_ui_map_markdown(map_doc))
    atomic_write_text(out_dir / "ui-map.html", render_interactive_html(map_doc))
    _emit_progress(
        f"[UI-MAP DONE] {counts.get('screens', 0)} screens, {counts.get('overlays', 0)} overlays, "
        f"{counts.get('components', 0)} comps, {counts.get('captures', 0)} PNGs, "
        f"{counts.get('capture_errors', 0)} capture errors in {time.monotonic() - t_sync_start:.1f}s",
        enabled=progress,
    )

    capture_failed = bool(roborazzi_run.get("ran") and not roborazzi_run.get("ok"))
    prev_nodes_cache = prev_cache.get("nodes") if isinstance(prev_cache.get("nodes"), dict) else {}
    # If Roborazzi Gradle capture failed, keep impacted nodes stale in `.sync-cache.json` so `status` won't falsely say CURRENT.
    cached_nodes = {}
    for nid, n in nodes.items():
        if capture_failed and nid in impacted_ids:
            if nid in prev_nodes_cache:
                cached_nodes[nid] = prev_nodes_cache[nid]
            continue
        cached_nodes[nid] = {"own_sha256": n["own_sha256"], "visual_sha256": n["visual_sha256"], "kind": n["kind"]}

    sync_cache = {
        "schema_version": 1,
        "updated_at": now_iso,
        "topology_sha256": (prev_cache.get("topology_sha256") or "") if capture_failed else topo["topology_sha256"],
        "nodes": cached_nodes,
        "edges": topo["edges"],
        "capture_hashes": new_capture_hashes,
    }
    atomic_write_json(out_dir / ".sync-cache.json", sync_cache)

    final_status = "PASS"
    exit_code = 0
    if capture_failed:
        exit_code = 30 if roborazzi_run.get("exit_code") == 30 else 1
        final_status = "ENV" if exit_code == 30 else "FAIL"

    return {
        "status": final_status,
        "exit_code": exit_code,
        "output_dir": out_dir.relative_to(repo).as_posix(),
        "counts": counts,
        "delta": last_delta_summary,
        "pruned_files": sorted(pruned_files),
        "roborazzi_run": roborazzi_run,
        "artifacts": {
            "json": f"{out_dir.relative_to(repo).as_posix()}/ui-map.json",
            "markdown": f"{out_dir.relative_to(repo).as_posix()}/UI_MAP.md",
            "html": f"{out_dir.relative_to(repo).as_posix()}/ui-map.html",
            "delta": f"{out_dir.relative_to(repo).as_posix()}/last-sync-delta.json",
        },
    }


def cmd_diff(repo: Path, *, pixel_changed_only: bool = False, montage: bool = False) -> dict[str, Any]:
    cfg = _load_config(repo)
    out_dir = _out_dir(repo, cfg)
    delta_path = out_dir / "last-sync-delta.json"
    if not delta_path.is_file():
        return {"status": "NO_DELTA", "message": "No ui-map sync has been run yet. Run `python .agents/harness.py ui-map sync` first."}

    delta = read_json(delta_path)
    captures = delta.get("updated_captures") if isinstance(delta.get("updated_captures"), list) else []
    if pixel_changed_only:
        captures = [c for c in captures if c.get("pixel_changed")]

    montage_info: dict[str, Any] | None = None
    if montage and captures:
        tiles: list[tuple[str, Path]] = []
        for cap in captures[:16]:
            png_rel = str(cap.get("png_rel") or "")
            png_abs = out_dir / png_rel
            if png_rel and png_abs.is_file():
                lbl = f"{cap.get('node_name', 'NODE')} {cap.get('state', '')} {cap.get('mode', '')}".strip()
                tiles.append((lbl, png_abs))
        if tiles:
            montage_path = out_dir / "last-sync-montage.png"
            info = build_contact_sheet(
                tiles,
                montage_path,
                max_cols=min(4, len(tiles)),
                tile_width=300,
                tile_height=660,
            )
            montage_info = {
                "path": montage_path.relative_to(repo).as_posix(),
                "width": info["width"],
                "height": info["height"],
                "tile_count": info["tile_count"],
            }

    return {
        "status": "PASS",
        "updated_at": delta.get("updated_at", ""),
        "summary": delta.get("summary") or {},
        "direct_edits": delta.get("direct_edits") or [],
        "indirect_dependency_impact": delta.get("indirect_dependency_impact") or [],
        "deleted_nodes": delta.get("deleted_nodes") or [],
        "pruned_files": delta.get("pruned_files") or [],
        "updated_captures": captures,
        "new_bounds_issues": delta.get("new_bounds_issues") or [],
        "montage": montage_info,
    }


def cmd_status(repo: Path) -> dict[str, Any]:
    cfg = _load_config(repo)
    out_dir = _out_dir(repo, cfg)
    map_path = out_dir / "ui-map.json"
    if not map_path.is_file():
        return {
            "status": "NOT_INITIALIZED",
            "message": "UI Neural Map has not been generated yet. Run `python .agents/harness.py ui-map init` then `ui-map sync`.",
        }
    prev_cache = _load_sync_cache(out_dir)
    topo = extract_ui_topology(repo)
    diff = _compute_diff(topo, prev_cache)
    is_stale = bool(
        prev_cache.get("topology_sha256") != topo["topology_sha256"]
        or diff["added"]
        or diff["modified_direct"]
        or diff["modified_dependency"]
        or diff["deleted"]
        or diff["edges_added"]
        or diff["edges_removed"]
    )
    return {
        "status": "STALE" if is_stale else "CURRENT",
        "counts": topo["counts"],
        "pending_delta": {
            "added": len(diff["added"]),
            "modified_direct": len(diff["modified_direct"]),
            "modified_dependency": len(diff["modified_dependency"]),
            "deleted": len(diff["deleted"]),
            "edges_added": len(diff["edges_added"]),
            "edges_removed": len(diff["edges_removed"]),
        },
        "message": (
            f"UI Map is STALE (+{len(diff['added'])} added, ~{len(diff['modified_direct']) + len(diff['modified_dependency'])} modified, -{len(diff['deleted'])} deleted). Run `python .agents/harness.py ui-map sync`."
            if is_stale
            else f"UI Map is CURRENT ({topo['counts']['screens']} screens, {topo['counts']['overlays']} overlays, {topo['counts']['components']} components, {topo['counts']['gaps']} gaps)."
        ),
    }


def _find_shortest_nav_path(map_doc: dict[str, Any], src_query: str, dst_query: str) -> list[dict[str, str]]:
    nodes = map_doc.get("nodes") or {}
    edges = map_doc.get("edges") or []

    def _match(q: str) -> str | None:
        ql = q.strip().lower()
        for nid, n in nodes.items():
            if nid.lower() == ql or n["name"].lower() == ql:
                return nid
        for nid, n in nodes.items():
            if ql in n["name"].lower():
                return nid
        return None

    start = _match(src_query)
    goal = _match(dst_query)
    if not start or not goal:
        return []
    adj: dict[str, list[dict[str, Any]]] = {}
    for e in edges:
        if e["kind"] in ("NAVIGATES_TO", "OPENS_OVERLAY"):
            adj.setdefault(e["source"], []).append(e)

    queue: deque[tuple[str, list[dict[str, str]]]] = deque([(start, [])])
    visited = {start}
    while queue:
        cur, path = queue.popleft()
        if cur == goal:
            return path
        for edge in adj.get(cur, []):
            nxt = edge["target"]
            if nxt in visited:
                continue
            visited.add(nxt)
            step = {
                "from": nodes[cur]["name"],
                "kind": edge["kind"],
                "trigger": edge.get("trigger") or edge.get("route") or "",
                "to": (nodes.get(nxt) or {}).get("name", nxt),
            }
            queue.append((nxt, [*path, step]))
    return []


def _score_node_query(node: dict[str, Any], query: str) -> int:
    ql = query.strip().lower()
    if not ql:
        return 0
    nid_l = str(node.get("id") or "").lower()
    name_l = str(node.get("name") or "").lower()
    if nid_l == ql or name_l == ql:
        return 1000
    if name_l.startswith(ql):
        return 800
    if ql in name_l:
        return 600
    route_l = str(node.get("route") or "").lower()
    if route_l and ql in route_l:
        return 450
    xml_l = str(node.get("xml_layout") or "").lower()
    if xml_l and ql in xml_l:
        return 440
    vms = " ".join(str(v) for v in (node.get("view_models") or [])).lower()
    if vms and ql in vms:
        return 350
    fp_l = (str(node.get("module") or "") + " " + str(node.get("file_path") or "")).lower()
    if ql in fp_l:
        return 250
    return 0


def _ranked_nodes(
    nodes: dict[str, dict[str, Any]],
    query: str,
    *,
    kind_filter: str | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    hits: list[tuple[int, str, dict[str, Any]]] = []
    for n in nodes.values():
        if kind_filter and n.get("kind") != kind_filter:
            continue
        sc = _score_node_query(n, query)
        if sc > 0:
            hits.append((sc, str(n.get("name") or ""), n))
    hits.sort(key=lambda item: (-item[0], item[1]))
    return [n for _, _, n in hits[:limit]]


def _collect_node_links(map_doc: dict[str, Any], root_id: str, *, depth: int = 1) -> dict[str, Any]:
    nodes = map_doc.get("nodes") or {}
    edges = map_doc.get("edges") or []
    root = nodes[root_id]
    card = build_node_card(root, map_doc)

    # Compute transitive (multi-hop) reachability and reverse blast radius when depth > 1
    out_adj: dict[str, list[dict[str, Any]]] = {}
    in_adj: dict[str, list[dict[str, Any]]] = {}
    for e in edges:
        out_adj.setdefault(e["source"], []).append(e)
        in_adj.setdefault(e["target"], []).append(e)

    def _bfs(adj: dict[str, list[dict[str, Any]]], key_field: str, allowed_kinds: set[str] | None, max_depth: int) -> list[dict[str, Any]]:
        visited = {root_id}
        q: deque[tuple[str, int]] = deque([(root_id, 0)])
        out: list[dict[str, Any]] = []
        while q:
            cur, d = q.popleft()
            if d >= max_depth:
                continue
            for edge in adj.get(cur, []):
                if allowed_kinds and edge["kind"] not in allowed_kinds:
                    continue
                nxt = edge[key_field]
                if nxt in visited or nxt not in nodes:
                    continue
                visited.add(nxt)
                out.append({
                    "id": nxt,
                    "name": nodes[nxt]["name"],
                    "kind": nodes[nxt]["kind"],
                    "hop": d + 1,
                    "via_kind": edge["kind"],
                    "file_path": nodes[nxt].get("file_path", ""),
                })
                q.append((nxt, d + 1))
        return out

    clamped_depth = max(1, min(4, int(depth or 1)))
    result: dict[str, Any] = {
        "id": root_id,
        "name": root["name"],
        "kind": root["kind"],
        "module": root.get("module", ":app"),
        "file_path": root.get("file_path", ""),
        "line": root.get("line", 1),
        "route": root.get("route", ""),
        "card_file": f"cards/{root.get('card_file', '')}",
        "states": root.get("states", []),
        "view_models": root.get("view_models", []),
        "depth": clamped_depth,
        "link_counts": {
            "incoming_nav": len(card["incoming_routes"]),
            "outgoing_nav": len(card["outgoing_routes"]),
            "opens_overlays": len(card["opens_overlays"]),
            "opened_by": len(card["opened_by"]),
            "uses_components": len(card["used_components"]),
            "used_by": len(card["used_by"]),
        },
        "incoming_routes": card["incoming_routes"],
        "outgoing_routes": card["outgoing_routes"],
        "opens_overlays": card["opens_overlays"],
        "opened_by": card["opened_by"],
        "used_components": card["used_components"],
        "used_by": card["used_by"],
        "captures": card["captures"],
        "gaps": card["gaps"],
    }
    if clamped_depth > 1:
        result["transitive_used_by"] = _bfs(in_adj, "source", {"USES_COMPONENT", "OPENS_OVERLAY"}, clamped_depth)
        result["transitive_reachable_screens"] = _bfs(out_adj, "target", {"NAVIGATES_TO", "OPENS_OVERLAY"}, clamped_depth)
        result["transitive_dependencies"] = _bfs(out_adj, "target", {"USES_COMPONENT"}, clamped_depth)
    return result


def cmd_query(
    repo: Path,
    *,
    screen: str | None = None,
    component: str | None = None,
    find: str | None = None,
    links: str | None = None,
    depth: int = 1,
    changed: bool = False,
    gaps: bool = False,
    path_from: str | None = None,
    path_to: str | None = None,
) -> dict[str, Any]:
    cfg = _load_config(repo)
    out_dir = _out_dir(repo, cfg)
    map_path = out_dir / "ui-map.json"
    if not map_path.is_file():
        return {"status": "NOT_INITIALIZED", "message": "Run `python .agents/harness.py ui-map sync` first."}
    map_doc = read_json(map_path)
    nodes = map_doc.get("nodes") or {}
    edges = map_doc.get("edges") or []

    if changed:
        return cmd_diff(repo)
    if gaps:
        return {"status": "PASS", "gaps": map_doc.get("coverage_gaps") or []}
    if path_from and path_to:
        path = _find_shortest_nav_path(map_doc, path_from, path_to)
        return {"status": "PASS", "from": path_from, "to": path_to, "hops": len(path), "path": path}

    if links:
        ranked = _ranked_nodes(nodes, links, limit=5)
        if not ranked:
            return {"status": "NOT_FOUND", "mode": "links", "query": links, "message": f"No screen, overlay, or component matched '{links}'."}
        primary = _collect_node_links(map_doc, ranked[0]["id"], depth=depth)
        others = [{"id": n["id"], "name": n["name"], "kind": n["kind"], "file_path": n.get("file_path", "")} for n in ranked[1:]]
        return {"status": "PASS", "mode": "links", "query": links, "node": primary, "other_matches": others}

    if find:
        ranked = _ranked_nodes(nodes, find, limit=20)
        out_counts: dict[str, dict[str, int]] = {}
        in_counts: dict[str, dict[str, int]] = {}
        for e in edges:
            out_counts.setdefault(e["source"], {})[e["kind"]] = out_counts.setdefault(e["source"], {}).get(e["kind"], 0) + 1
            in_counts.setdefault(e["target"], {})[e["kind"]] = in_counts.setdefault(e["target"], {}).get(e["kind"], 0) + 1
        results = []
        for n in ranked:
            nid = n["id"]
            oc = out_counts.get(nid, {})
            ic = in_counts.get(nid, {})
            results.append({
                "id": nid,
                "name": n["name"],
                "kind": n["kind"],
                "module": n.get("module", ":app"),
                "file_path": n.get("file_path", ""),
                "route": n.get("route", ""),
                "card_file": f"cards/{n.get('card_file', '')}",
                "states": n.get("states", []),
                "captures": [c.get("png_repo_rel", "") for c in (n.get("captures") or []) if c.get("png_repo_rel")],
                "link_counts": {
                    "incoming_nav": ic.get("NAVIGATES_TO", 0),
                    "outgoing_nav": oc.get("NAVIGATES_TO", 0),
                    "opens_overlays": oc.get("OPENS_OVERLAY", 0),
                    "opened_by": ic.get("OPENS_OVERLAY", 0),
                    "uses_components": oc.get("USES_COMPONENT", 0),
                    "used_by": ic.get("USES_COMPONENT", 0),
                },
            })
        return {"status": "PASS" if results else "NOT_FOUND", "mode": "find", "query": find, "count": len(results), "results": results}

    target = (screen or component or "").strip()
    if target:
        ranked = _ranked_nodes(nodes, target, kind_filter="COMPONENT" if component else None, limit=10)
        matches = [build_node_card(n, map_doc) for n in ranked]
        return {"status": "PASS" if matches else "NOT_FOUND", "mode": "card", "query": target, "matches": matches}

    return {
        "status": "PASS",
        "counts": map_doc.get("counts") or {},
        "active_modes": map_doc.get("active_modes") or [],
        "screens": [n["name"] for n in nodes.values() if n["kind"] == "SCREEN"],
        "overlays": [n["name"] for n in nodes.values() if n["kind"] == "OVERLAY"],
    }


def cmd_scaffold_previews(repo: Path) -> dict[str, Any]:
    topo = extract_ui_topology(repo)
    has_rtl = bool(topo.get("has_rtl"))
    snippets: list[dict[str, str]] = []
    for gap in topo.get("coverage_gaps") or []:
        node = topo["nodes"].get(gap["node_id"])
        if not node:
            continue
        name = node["name"]
        st = gap.get("state") or "Default"
        st_clean = re.sub(r"[^A-Za-z0-9]", "", st) or "Default"
        anns = ['@Preview(name = "Light", showBackground = true, widthDp = 412)']
        anns.append('@Preview(name = "Dark", showBackground = true, widthDp = 412, uiMode = Configuration.UI_MODE_NIGHT_YES)')
        if has_rtl:
            anns.append('@Preview(name = "Arabic RTL", showBackground = true, widthDp = 412, locale = "ar")')
        code = "\n".join(anns) + f"\n@Composable\nprivate fun {name}{st_clean}Preview() {{\n    // TODO: Provide fake {st} state for {name}\n    {name}()\n}}\n"
        snippets.append({
            "node_id": node["id"],
            "file_path": node["file_path"],
            "gap_code": gap["code"],
            "state": st,
            "kotlin_snippet": code,
        })
    return {"status": "PASS", "gap_count": len(snippets), "snippets": snippets[:40]}


def cmd_open(repo: Path, *, serve: bool = False, port: int = 4173, no_browser: bool = False) -> dict[str, Any]:
    cfg = _load_config(repo)
    out_dir = _out_dir(repo, cfg)
    html_path = out_dir / "ui-map.html"
    if not html_path.is_file():
        return {"status": "NOT_INITIALIZED", "message": "ui-map.html not found. Run `python .agents/harness.py ui-map sync` first."}

    if not serve:
        url = html_path.resolve().as_uri()
        opened = False if no_browser else bool(webbrowser.open(url))
        return {"status": "PASS", "mode": "file", "url": url, "opened": opened}

    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out_dir.resolve()))
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("127.0.0.1", int(port)), handler) as httpd:
        actual_port = httpd.server_address[1]
        url = f"http://127.0.0.1:{actual_port}/ui-map.html"
        print(f"[UI-MAP] Serving {out_dir} at {url} (Ctrl-C to stop)", flush=True)
        if not no_browser:
            webbrowser.open(url)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass
    return {"status": "PASS", "mode": "serve", "url": url}


def cmd_prune(repo: Path) -> dict[str, Any]:
    return cmd_sync(repo, graph_only=True)


def _print_human(action: str, payload: dict[str, Any]) -> None:
    if action == "status":
        print(f"[{payload.get('status')}] {payload.get('message', '')}")
        return
    if action == "diff":
        if payload.get("status") != "PASS":
            print(f"[{payload.get('status')}] {payload.get('message', '')}")
            return
        s = payload.get("summary") or {}
        print(f"[UI-MAP DIFF] +{s.get('added', 0)} added, ~{s.get('modified_direct', 0)} direct, ~{s.get('modified_dependency', 0)} dep-impacted, -{s.get('deleted', 0)} deleted")
        if payload.get("montage"):
            m = payload["montage"]
            print(f"  Montage ({m['tile_count']} tiles, {m['width']}x{m['height']}): {m['path']}")
        for cap in (payload.get("updated_captures") or [])[:20]:
            px = "PIXEL_CHANGED" if cap.get("pixel_changed") else "unchanged_px"
            print(f"  - {cap.get('node_name')} [{cap.get('state')}/{cap.get('mode')}] ({px}) -> {cap.get('png_repo_rel')}")
        return
    if action == "sync":
        c = payload.get("counts") or {}
        d = payload.get("delta") or {}
        print(
            f"[UI-MAP SYNC] {c.get('screens', 0)} screens, {c.get('overlays', 0)} overlays, "
            f"{c.get('components', 0)} components, {c.get('captures', 0)} PNGs, {c.get('gaps', 0)} gaps "
            f"(delta: +{d.get('added', 0)} ~{d.get('modified', 0)} -{d.get('deleted', 0)}, pruned={d.get('pruned_files', 0)})"
        )
        arts = payload.get("artifacts") or {}
        print(f"  AI Index : {arts.get('markdown')}")
        print(f"  HTML Map : {arts.get('html')} (open with `ui-map open`)")
        return
    if action == "query" and payload.get("mode") == "find":
        hits = payload.get("results") or []
        print(f"[UI-MAP FIND] '{payload.get('query', '')}' -> {len(hits)} match(es)")
        for h in hits:
            lc = h.get("link_counts") or {}
            print(
                f"  [{h['kind']}] {h['name']} ({h['module']}) — "
                f"in-nav:{lc.get('incoming_nav', 0)} out-nav:{lc.get('outgoing_nav', 0)} "
                f"popups:{lc.get('opens_overlays', 0)} comps:{lc.get('uses_components', 0)} "
                f"used-by:{lc.get('used_by', 0) + lc.get('opened_by', 0)} | {h['file_path']}"
            )
        return
    if action == "query" and payload.get("mode") == "links" and isinstance(payload.get("node"), dict):
        nd = payload["node"]
        print(f"[UI-MAP LINKS] [{nd['kind']}] {nd['name']} ({nd['file_path']}:{nd.get('line', 1)})")
        if nd.get("route"):
            print(f"  Route           : {nd['route']}")
        if nd.get("states"):
            print(f"  States          : {', '.join(nd['states'])}")
        if nd.get("incoming_routes"):
            print("  Incoming Nav    : " + ", ".join(r["from_name"] for r in nd["incoming_routes"]))
        if nd.get("outgoing_routes"):
            print("  Outgoing Nav    : " + ", ".join(r["to_name"] for r in nd["outgoing_routes"]))
        if nd.get("opens_overlays"):
            print("  Opens Overlays  : " + ", ".join(o["overlay_name"] for o in nd["opens_overlays"]))
        if nd.get("opened_by"):
            print("  Opened By       : " + ", ".join(o["parent_name"] for o in nd["opened_by"]))
        if nd.get("used_components"):
            print("  Uses Components : " + ", ".join(c["component_name"] for c in nd["used_components"]))
        if nd.get("used_by"):
            print("  Used By         : " + ", ".join(f"{u['user_name']} ({u['user_kind']})" for u in nd["used_by"]))
        if nd.get("transitive_used_by"):
            print(f"  Transitive Blast (depth {nd.get('depth', 2)}): " + ", ".join(f"{x['name']}[h{x['hop']}]" for x in nd["transitive_used_by"][:20]))
        if nd.get("captures"):
            print("  Captures        : " + ", ".join(c.get("png_repo_rel", "") for c in nd["captures"][:6]))
        return
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    configure_utf8_output()
    parser = argparse.ArgumentParser(description="Android Agent Harness — Roborazzi Full-Height Screen & Neural UI Map")
    parser.add_argument("action", choices=("init", "sync", "diff", "status", "query", "open", "scaffold-previews", "prune"))
    parser.add_argument("--repo", type=Path, default=_default_repo())
    parser.add_argument("--module", help="Target Gradle module (e.g. :app)")
    parser.add_argument("--config-only", action="store_true", help="init: write config without scaffolding Kotlin test files")
    parser.add_argument("--force", action="store_true", help="init: overwrite existing scaffolded Kotlin files")
    parser.add_argument("--graph-only", action="store_true", help="sync: update graph, cards, HTML & prune orphans without running Gradle")
    parser.add_argument("--full", action="store_true", help="sync: re-capture all previews instead of only impacted ones")
    parser.add_argument("--resume", action="store_true", help="sync: capture ONLY missing PNGs (skips valid existing PNG+meta on disk)")
    parser.add_argument("--modes", default=None, help="sync: mode tier (fast|default|full) or comma-separated mode IDs (e.g. dark_ltr,light_rtl)")
    parser.add_argument("--pixel-changed-only", action="store_true", help="diff: show only captures whose PNG pixels changed")
    parser.add_argument("--montage", action="store_true", help="diff: build a single contact-sheet PNG of updated captures")
    parser.add_argument("--check", action="store_true", help="status: exit 1 when map is stale or missing")
    parser.add_argument("--screen", help="query: inspect a specific screen or overlay by name")
    parser.add_argument("--component", help="query: inspect a reusable component and its blast radius")
    parser.add_argument("--find", help="query: ranked search across all screens, overlays, components, routes, and ViewModels")
    parser.add_argument("--links", help="query: show every incoming/outgoing link, overlay, component, and blast radius for a node")
    parser.add_argument("--depth", type=int, default=1, help="query --links: traversal depth 1..4 for transitive blast radius (default 1)")
    parser.add_argument("--changed", action="store_true", help="query: alias for diff")
    parser.add_argument("--gaps", action="store_true", help="query: list MISSING_PREVIEW / MISSING_STATE_PREVIEW gaps")
    parser.add_argument("--path-from", help="query: shortest navigation path start screen")
    parser.add_argument("--path-to", help="query: shortest navigation path end screen")
    parser.add_argument("--serve", action="store_true", help="open: run localhost-only HTTP server for ui-map.html")
    parser.add_argument("--port", type=int, default=4173, help="open --serve: localhost port (default 4173)")
    parser.add_argument("--no-browser", action="store_true", help="open: print URL without launching OS browser")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    try:
        if args.action == "init":
            res = cmd_init(repo, config_only=args.config_only, force=args.force, module=args.module)
        elif args.action == "sync":
            res = cmd_sync(repo, graph_only=args.graph_only, full=args.full, resume=args.resume, modes_tier=args.modes, progress=True)
        elif args.action == "diff":
            res = cmd_diff(repo, pixel_changed_only=args.pixel_changed_only, montage=args.montage)
        elif args.action == "status":
            res = cmd_status(repo)
        elif args.action == "query":
            res = cmd_query(
                repo,
                screen=args.screen,
                component=args.component,
                find=args.find,
                links=args.links,
                depth=args.depth,
                changed=args.changed,
                gaps=args.gaps,
                path_from=args.path_from,
                path_to=args.path_to,
            )
        elif args.action == "open":
            res = cmd_open(repo, serve=args.serve, port=args.port, no_browser=args.no_browser)
        elif args.action == "scaffold-previews":
            res = cmd_scaffold_previews(repo)
        else:
            res = cmd_prune(repo)

        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            _print_human(args.action, res)

        if args.action == "status" and args.check and res.get("status") != "CURRENT":
            return 1
        if args.action == "sync" and int(res.get("exit_code") or 0) != 0:
            return int(res["exit_code"])
        return 0
    except (OSError, ValueError, ValidationError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
