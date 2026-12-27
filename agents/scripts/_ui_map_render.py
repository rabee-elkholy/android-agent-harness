"""AI-First Markdown Index, Per-Node Dossiers & Zero-CDN Interactive Neural-Map HTML Renderer.

Zero external dependencies (Python 3.10+ stdlib only).
Produces:
  - `UI_MAP.md`: compact, token-budgeted AI topology & visual lookup index
  - `cards/<slug>.json`: bounded per-screen/overlay/component AI dossiers
  - `ui-map.html`: offline-safe (`file://`), zero-CDN interactive neural canvas
"""
from __future__ import annotations

import hashlib
import json
from typing import Any


def card_filename(node_id: str, node_name: str) -> str:
    """Windows MAX_PATH-safe deterministic card JSON filename."""
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", (node_name or node_id).lower()).strip("-")[:32] or "node"
    digest = hashlib.sha256(node_id.encode("utf-8")).hexdigest()[:8]
    return f"{slug}__{digest}.json"


def _index_edges(edges: list[dict[str, Any]]) -> tuple[dict[str, list[dict[str, Any]]], dict[str, list[dict[str, Any]]]]:
    out_map: dict[str, list[dict[str, Any]]] = {}
    in_map: dict[str, list[dict[str, Any]]] = {}
    for e in edges:
        out_map.setdefault(e["source"], []).append(e)
        in_map.setdefault(e["target"], []).append(e)
    return out_map, in_map


def build_node_card(node: dict[str, Any], map_doc: dict[str, Any]) -> dict[str, Any]:
    """Build a bounded per-node AI dossier JSON (`cards/<slug>.json`)."""
    nodes = map_doc.get("nodes") or {}
    edges = map_doc.get("edges") or []
    out_map, in_map = _index_edges(edges)
    nid = node["id"]

    incoming_routes = [
        {
            "from_id": e["source"],
            "from_name": (nodes.get(e["source"]) or {}).get("name", e["source"]),
            "trigger": e.get("trigger", ""),
            "route": e.get("route", ""),
        }
        for e in in_map.get(nid, [])
        if e["kind"] == "NAVIGATES_TO"
    ]
    outgoing_routes = [
        {
            "to_id": e["target"],
            "to_name": (nodes.get(e["target"]) or {}).get("name", e["target"]),
            "trigger": e.get("trigger", ""),
            "route": e.get("route", ""),
        }
        for e in out_map.get(nid, [])
        if e["kind"] == "NAVIGATES_TO"
    ]
    opens_overlays = [
        {
            "overlay_id": e["target"],
            "overlay_name": (nodes.get(e["target"]) or {}).get("name", e["target"]),
            "trigger": e.get("trigger", ""),
        }
        for e in out_map.get(nid, [])
        if e["kind"] == "OPENS_OVERLAY"
    ]
    opened_by = [
        {
            "parent_id": e["source"],
            "parent_name": (nodes.get(e["source"]) or {}).get("name", e["source"]),
            "trigger": e.get("trigger", ""),
        }
        for e in in_map.get(nid, [])
        if e["kind"] == "OPENS_OVERLAY"
    ]
    used_components = [
        {
            "component_id": e["target"],
            "component_name": (nodes.get(e["target"]) or {}).get("name", e["target"]),
            "count": e.get("count", 1),
            "shared": bool(e.get("shared", False)),
        }
        for e in out_map.get(nid, [])
        if e["kind"] == "USES_COMPONENT"
    ]
    used_by = [
        {
            "user_id": e["source"],
            "user_name": (nodes.get(e["source"]) or {}).get("name", e["source"]),
            "user_kind": (nodes.get(e["source"]) or {}).get("kind", ""),
        }
        for e in in_map.get(nid, [])
        if e["kind"] == "USES_COMPONENT"
    ]

    return {
        "schema_version": 1,
        "id": nid,
        "name": node["name"],
        "kind": node["kind"],
        "module": node.get("module", ":app"),
        "file_path": node.get("file_path", ""),
        "line": node.get("line", 1),
        "route": node.get("route", ""),
        "change_kind": node.get("change_kind", "UNCHANGED"),
        "view_models": node.get("view_models", []),
        "state_types": node.get("state_types", []),
        "states": node.get("states", []),
        "state_flags": node.get("state_flags", []),
        "incoming_routes": incoming_routes,
        "outgoing_routes": outgoing_routes,
        "opens_overlays": opens_overlays,
        "opened_by": opened_by,
        "used_components": used_components,
        "used_by": used_by,
        "captures": node.get("captures", []),
        "capture_errors": node.get("capture_errors", []),
        "gaps": node.get("gaps", []),
    }


def render_ui_map_markdown(map_doc: dict[str, Any]) -> str:
    """Render compact, token-budgeted `UI_MAP.md` AI index."""
    nodes: dict[str, dict[str, Any]] = map_doc.get("nodes") or {}
    edges: list[dict[str, Any]] = map_doc.get("edges") or []
    counts: dict[str, Any] = map_doc.get("counts") or {}
    delta: dict[str, Any] = map_doc.get("last_delta_summary") or {}
    out_map, in_map = _index_edges(edges)

    screens = sorted((n for n in nodes.values() if n["kind"] == "SCREEN"), key=lambda x: (x.get("module", ""), x["name"]))
    overlays = sorted((n for n in nodes.values() if n["kind"] == "OVERLAY"), key=lambda x: (x.get("module", ""), x["name"]))
    components = sorted((n for n in nodes.values() if n["kind"] == "COMPONENT"), key=lambda x: (x.get("module", ""), x["name"]))

    lines: list[str] = [
        "# Android UI Neural Map (`UI_MAP.md`)",
        "",
        f"> Generated by Android Agent Harness `ui-map` | Updated: `{map_doc.get('updated_at', '')}` | RTL: `{'yes' if map_doc.get('has_rtl') else 'no'}` | Modes: `{', '.join(map_doc.get('active_modes') or ['default'])}`",
        "",
        "## AI Reading Protocol (Low-Token Workflow)",
        "1. **Understand app first:** Read the tables below or run `python .agents/harness.py ui-map query --screen <Name>` to inspect routes, popups, states, and components without reading Kotlin code.",
        "2. **Deep-dive one screen:** Read `.agents/ui-map/cards/<card>.json`, then open ONLY the exact full-height PNG path(s) you need via `read_file`.",
        "3. **After editing UI/Nav/Theme:** Run `python .agents/harness.py ui-map sync` -> `python .agents/harness.py ui-map diff --montage` and inspect ONLY the updated designs.",
        "4. **Browse visually:** Run `python .agents/harness.py ui-map open` (or open `.agents/ui-map/ui-map.html`).",
        "",
        "## Summary",
        "| Metric | Count |",
        "| --- | ---: |",
        f"| Screens | {counts.get('screens', len(screens))} |",
        f"| Overlays (Dialogs / BottomSheets / Popups) | {counts.get('overlays', len(overlays))} |",
        f"| Reusable Components | {counts.get('components', len(components))} |",
        f"| Neural Edges (Nav + Overlay + Component) | {counts.get('edges', len(edges))} |",
        f"| Captured Full-Height PNGs | {counts.get('captures', 0)} |",
        f"| Coverage Gaps (`MISSING_PREVIEW` / State) | {counts.get('gaps', 0)} |",
        f"| Layout / RTL Bounds Warnings | {counts.get('bounds_issues', 0)} |",
        f"| Preview Capture Errors | {counts.get('capture_errors', 0)} |",
        f"| Last Sync Delta (Added / Modified / Deleted) | +{delta.get('added', 0)} / ~{delta.get('modified', 0)} / -{delta.get('deleted', 0)} |",
        "",
    ]

    # Navigation & Overlay Flow Table
    nav_and_ov = [e for e in edges if e["kind"] in ("NAVIGATES_TO", "OPENS_OVERLAY")]
    if nav_and_ov:
        lines.extend([
            "## Navigation & Overlay Flows",
            "| From | Relationship | To | Trigger / Route |",
            "| --- | --- | --- | --- |",
        ])
        for e in sorted(nav_and_ov, key=lambda x: (x["kind"], x["source"], x["target"]))[:120]:
            src_name = (nodes.get(e["source"]) or {}).get("name", e["source"])
            dst_name = (nodes.get(e["target"]) or {}).get("name", e["target"])
            rel_lbl = "NAVIGATES_TO" if e["kind"] == "NAVIGATES_TO" else "OPENS_OVERLAY"
            trig = e.get("trigger") or e.get("route") or "-"
            lines.append(f"| `{src_name}` | {rel_lbl} | `{dst_name}` | `{trig}` |")
        lines.append("")

    # Screens Catalog
    lines.extend([
        "## Screens",
        "| Screen | Module | States | Overlays | Components | Captures | Card |",
        "| --- | --- | --- | --- | --- | ---: | --- |",
    ])
    for sc in screens[:120]:
        st_str = ", ".join((sc.get("states") or ["Default"])[:5])
        ovs = [nodes[e["target"]]["name"] for e in out_map.get(sc["id"], []) if e["kind"] == "OPENS_OVERLAY" and e["target"] in nodes]
        comps = [nodes[e["target"]]["name"] for e in out_map.get(sc["id"], []) if e["kind"] == "USES_COMPONENT" and e["target"] in nodes]
        caps = sc.get("captures") or []
        chg = f" **[{sc['change_kind']}]**" if sc.get("change_kind", "UNCHANGED") != "UNCHANGED" else ""
        gap_tag = " (!GAP)" if sc.get("gaps") else ""
        card_rel = f"cards/{sc.get('card_file', '')}"
        lines.append(
            f"| `{sc['name']}`{chg}{gap_tag} | `{sc.get('module', ':app')}` | {st_str} | "
            f"{', '.join(ovs[:4]) or '-'} | {', '.join(comps[:5]) or '-'} | {len(caps)} | `{card_rel}` |"
        )
    if not screens:
        lines.append("| *(none detected)* | - | - | - | - | 0 | - |")
    lines.append("")

    # Overlays Catalog
    if overlays:
        lines.extend([
            "## Overlays (Dialogs, BottomSheets & Popups)",
            "| Overlay | Opened By | States | Captures | Card |",
            "| --- | --- | --- | ---: | --- |",
        ])
        for ov in overlays[:80]:
            parents = [nodes[e["source"]]["name"] for e in in_map.get(ov["id"], []) if e["kind"] == "OPENS_OVERLAY" and e["source"] in nodes]
            st_str = ", ".join((ov.get("states") or ["Default"])[:4])
            caps = ov.get("captures") or []
            lines.append(
                f"| `{ov['name']}` | {', '.join(parents[:4]) or '-'} | {st_str} | {len(caps)} | `cards/{ov.get('card_file', '')}` |"
            )
        lines.append("")

    # Shared Component Reverse Index
    if components:
        lines.extend([
            "## Reusable Components (Blast-Radius Index)",
            "| Component | Module | Used By Screens/Overlays | Captures |",
            "| --- | --- | --- | ---: |",
        ])
        for comp in components[:80]:
            users = [nodes[e["source"]]["name"] for e in in_map.get(comp["id"], []) if e["kind"] == "USES_COMPONENT" and e["source"] in nodes]
            caps = comp.get("captures") or []
            lines.append(
                f"| `{comp['name']}` | `{comp.get('module', ':app')}` | {', '.join(users[:6]) or '*(standalone preview)*'} | {len(caps)} |"
            )
        lines.append("")

    # Coverage Gaps
    gaps = map_doc.get("coverage_gaps") or []
    if gaps:
        lines.extend([
            "## Coverage Gaps (Missing `@Preview`s)",
            "Run `python .agents/harness.py ui-map scaffold-previews` to generate starter previews:",
        ])
        for g in gaps[:40]:
            lines.append(f"- **[{g.get('severity', 'medium').upper()}]** `{g.get('code')}` — {g.get('detail')} (`{g.get('file_path', '')}`)")
        if len(gaps) > 40:
            lines.append(f"- *(...and {len(gaps) - 40} more; run `ui-map query --gaps --json`)*")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _safe_inline_json(data: Any) -> str:
    """Serialize JSON safely for inline `<script>` embedding (prevents `</script>` & HTML comment injection)."""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("<!--", "<\\!--")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def render_interactive_html(map_doc: dict[str, Any]) -> str:
    """Render self-contained, zero-CDN, offline-safe interactive neural-map HTML (`ui-map.html`)."""
    # Keep embedded JSON lean (omit heavy per-file dep arrays, preserve everything needed for interactive UI)
    compact_nodes: list[dict[str, Any]] = []
    for node in sorted((map_doc.get("nodes") or {}).values(), key=lambda n: (n["kind"], n.get("module", ""), n["name"])):
        compact_nodes.append({
            "id": node["id"],
            "name": node["name"],
            "kind": node["kind"],
            "module": node.get("module", ":app"),
            "file_path": node.get("file_path", ""),
            "line": node.get("line", 1),
            "route": node.get("route", ""),
            "inline": bool(node.get("inline", False)),
            "parent_screen_id": node.get("parent_screen_id", ""),
            "view_models": node.get("view_models", []),
            "states": node.get("states", ["Default"]),
            "state_flags": node.get("state_flags", []),
            "change_kind": node.get("change_kind", "UNCHANGED"),
            "captures": node.get("captures", []),
            "capture_errors": node.get("capture_errors", []),
            "gaps": node.get("gaps", []),
            "bounds_issues": node.get("bounds_issues", []),
            "card_file": node.get("card_file", ""),
        })

    payload = {
        "updated_at": map_doc.get("updated_at", ""),
        "repo_name": map_doc.get("repo_name", "Android App"),
        "has_rtl": bool(map_doc.get("has_rtl", False)),
        "active_modes": map_doc.get("active_modes") or ["light_ltr", "dark_ltr"],
        "counts": map_doc.get("counts") or {},
        "last_delta_summary": map_doc.get("last_delta_summary") or {},
        "nodes": compact_nodes,
        "edges": map_doc.get("edges") or [],
    }
    embedded_json = _safe_inline_json(payload)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Android UI Neural Map</title>
<style>
  :root {{
    --bg: #0b1020;
    --panel: #11182c;
    --panel-2: #172038;
    --border: #253356;
    --text: #e6eefc;
    --muted: #8fa3c8;
    --nav: #38bdf8;
    --overlay: #c084fc;
    --comp: #2dd4bf;
    --warn: #fbbf24;
    --danger: #f87171;
    --ok: #34d399;
    --updated: #f59e0b;
  }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: var(--bg); color: var(--text); font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; font-size: 13px; }}
  .topbar {{ position: fixed; top: 0; left: 0; right: 0; height: 54px; background: rgba(17,24,44,.95); border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 10px; padding: 0 14px; z-index: 30; backdrop-filter: blur(8px); }}
  .brand {{ font-weight: 700; font-size: 14px; letter-spacing: .2px; white-space: nowrap; display: flex; align-items: center; gap: 8px; }}
  .brand .dot {{ width: 9px; height: 9px; border-radius: 50%; background: var(--nav); box-shadow: 0 0 10px var(--nav); }}
  .search {{ background: var(--panel-2); border: 1px solid var(--border); color: var(--text); border-radius: 8px; padding: 6px 10px; width: 210px; outline: none; }}
  .search:focus {{ border-color: var(--nav); }}
  .group {{ display: flex; align-items: center; gap: 4px; background: var(--panel-2); border: 1px solid var(--border); border-radius: 8px; padding: 3px; }}
  .btn {{ background: transparent; border: none; color: var(--muted); padding: 5px 9px; border-radius: 6px; cursor: pointer; font-size: 12px; font-weight: 600; white-space: nowrap; }}
  .btn:hover {{ color: var(--text); background: rgba(255,255,255,.06); }}
  .btn.active {{ background: #1e3a5f; color: #fff; }}
  .btn.updated.active {{ background: #78350f; color: #fde68a; }}
  .spacer {{ flex: 1; }}
  .kpis {{ display: flex; gap: 10px; color: var(--muted); font-size: 11px; white-space: nowrap; }}
  .kpis b {{ color: var(--text); }}

  #viewport {{ position: fixed; top: 54px; left: 0; right: 0; bottom: 0; overflow: hidden; cursor: grab; background-image: radial-gradient(rgba(148,163,184,.12) 1px, transparent 1px); background-size: 24px 24px; }}
  #viewport.panning {{ cursor: grabbing; }}
  #stage {{ position: absolute; top: 0; left: 0; transform-origin: 0 0; }}
  #edges-svg {{ position: absolute; top: 0; left: 0; overflow: visible; pointer-events: none; }}
  .edge-path {{ fill: none; stroke-width: 2; opacity: .55; transition: opacity .15s, stroke-width .15s; }}
  .edge-path.NAVIGATES_TO {{ stroke: var(--nav); }}
  .edge-path.OPENS_OVERLAY {{ stroke: var(--overlay); stroke-dasharray: 6 4; }}
  .edge-path.USES_COMPONENT {{ stroke: var(--comp); stroke-dasharray: 2 4; opacity: .32; }}
  .edge-path.hl {{ opacity: 1; stroke-width: 3.2; }}
  .edge-path.dim {{ opacity: .08; }}
  .edge-label {{ font-size: 10px; fill: #cbd5e1; pointer-events: none; }}

  .node-card {{ position: absolute; width: 224px; background: var(--panel); border: 1.5px solid var(--border); border-radius: 14px; overflow: hidden; box-shadow: 0 10px 28px rgba(0,0,0,.42); transition: border-color .15s, box-shadow .15s, opacity .15s; user-select: none; cursor: pointer; }}
  .node-card:hover {{ border-color: var(--nav); box-shadow: 0 12px 32px rgba(56,189,248,.22); }}
  .node-card.selected {{ border-color: #fff; box-shadow: 0 0 0 2px var(--nav), 0 14px 36px rgba(56,189,248,.35); }}
  .node-card.dim {{ opacity: .22; }}
  .node-card.kind-OVERLAY {{ width: 196px; border-color: rgba(192,132,252,.55); }}
  .node-card.kind-COMPONENT {{ width: 184px; border-color: rgba(45,212,191,.5); }}

  .card-head {{ padding: 8px 10px; background: var(--panel-2); border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 6px; }}
  .kind-tag {{ font-size: 9px; font-weight: 800; letter-spacing: .5px; padding: 2px 5px; border-radius: 4px; text-transform: uppercase; }}
  .kind-tag.SCREEN {{ background: rgba(56,189,248,.18); color: var(--nav); }}
  .kind-tag.OVERLAY {{ background: rgba(192,132,252,.18); color: var(--overlay); }}
  .kind-tag.COMPONENT {{ background: rgba(45,212,191,.18); color: var(--comp); }}
  .card-title {{ font-weight: 700; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }}
  .badge {{ font-size: 9px; font-weight: 700; padding: 2px 5px; border-radius: 4px; }}
  .badge.upd {{ background: rgba(245,158,11,.22); color: #fcd34d; }}
  .badge.gap {{ background: rgba(248,113,113,.2); color: #fca5a5; }}
  .badge.warn {{ background: rgba(251,191,36,.2); color: #fde68a; }}

  .phone-frame {{ height: 240px; background: #070b15; position: relative; overflow: hidden; display: flex; align-items: flex-start; justify-content: center; }}
  .kind-OVERLAY .phone-frame {{ height: 150px; }}
  .kind-COMPONENT .phone-frame {{ height: 108px; align-items: center; }}
  .phone-frame img {{ width: 100%; height: auto; display: block; object-fit: cover; object-position: top; }}
  .phone-empty {{ padding: 14px; text-align: center; color: var(--muted); font-size: 11px; align-self: center; line-height: 1.45; }}
  .dim-pill {{ position: absolute; bottom: 6px; right: 6px; background: rgba(11,16,32,.84); color: #cbd5e1; font-size: 10px; padding: 2px 6px; border-radius: 5px; border: 1px solid rgba(255,255,255,.12); }}

  .card-foot {{ padding: 7px 10px; display: flex; flex-direction: column; gap: 5px; }}
  .state-tabs {{ display: flex; flex-wrap: wrap; gap: 4px; }}
  .st-pill {{ font-size: 10px; padding: 2px 6px; border-radius: 5px; background: rgba(255,255,255,.06); color: var(--muted); border: 1px solid transparent; cursor: pointer; }}
  .st-pill.active {{ background: rgba(56,189,248,.22); color: #fff; border-color: rgba(56,189,248,.5); }}
  .meta-row {{ display: flex; justify-content: space-between; font-size: 10px; color: var(--muted); }}

  #drawer {{ position: fixed; top: 54px; right: 0; width: 430px; max-width: 92vw; bottom: 0; background: var(--panel); border-left: 1px solid var(--border); transform: translateX(100%); transition: transform .2s ease; z-index: 25; display: flex; flex-direction: column; }}
  #drawer.open {{ transform: translateX(0); }}
  .drawer-head {{ padding: 12px 14px; border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 8px; background: var(--panel-2); }}
  .drawer-body {{ flex: 1; overflow-y: auto; padding: 14px; display: flex; flex-direction: column; gap: 14px; }}
  .sec-title {{ font-size: 11px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); margin: 0 0 6px; font-weight: 700; }}
  .full-shot-wrap {{ background: #070b15; border: 1px solid var(--border); border-radius: 12px; padding: 8px; max-height: 540px; overflow-y: auto; text-align: center; }}
  .full-shot-wrap img {{ max-width: 100%; height: auto; border-radius: 6px; display: block; margin: 0 auto; }}
  .link-list {{ display: flex; flex-wrap: wrap; gap: 6px; }}
  .jump-chip {{ background: var(--panel-2); border: 1px solid var(--border); color: var(--text); padding: 4px 8px; border-radius: 7px; font-size: 11px; cursor: pointer; }}
  .jump-chip:hover {{ border-color: var(--nav); }}
  .code-path {{ font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; color: #93c5fd; word-break: break-all; background: #090e1c; padding: 6px 8px; border-radius: 6px; border: 1px solid var(--border); }}
  .issue-box {{ background: rgba(248,113,113,.1); border: 1px solid rgba(248,113,113,.35); border-radius: 8px; padding: 8px; font-size: 11px; color: #fecaca; }}
  .legend {{ position: fixed; left: 14px; bottom: 14px; background: rgba(17,24,44,.9); border: 1px solid var(--border); border-radius: 10px; padding: 8px 12px; display: flex; gap: 14px; font-size: 11px; color: var(--muted); z-index: 20; }}
  .lg-item {{ display: flex; align-items: center; gap: 6px; }}
  .lg-line {{ width: 18px; height: 2px; display: inline-block; }}
</style>
</head>
<body>
<div class="topbar">
  <div class="brand"><span class="dot"></span><span id="repo-title">UI Neural Map</span></div>
  <input id="search" class="search" type="search" placeholder="Search screen, popup, component..." />
  <div class="group" id="filter-group">
    <button class="btn active" data-filter="ALL">All</button>
    <button class="btn updated" data-filter="UPDATED">Updated in Last Sync</button>
    <button class="btn" data-filter="SCREEN">Screens</button>
    <button class="btn" data-filter="OVERLAY">Popups</button>
    <button class="btn" data-filter="COMPONENT">Components</button>
    <button class="btn" data-filter="GAPS">Gaps</button>
  </div>
  <div class="group" id="mode-group"></div>
  <div class="group">
    <button class="btn active" id="toggle-nav">Nav</button>
    <button class="btn active" id="toggle-ov">Popups</button>
    <button class="btn" id="toggle-comp">Comp Edges</button>
  </div>
  <div class="group">
    <button class="btn" id="zoom-out">-</button>
    <button class="btn" id="zoom-fit">Fit</button>
    <button class="btn" id="zoom-in">+</button>
  </div>
  <div class="spacer"></div>
  <div class="kpis" id="kpis"></div>
</div>

<div id="viewport">
  <div id="stage">
    <svg id="edges-svg"></svg>
    <div id="nodes-layer"></div>
  </div>
</div>

<aside id="drawer">
  <div class="drawer-head">
    <span id="d-kind" class="kind-tag SCREEN">SCREEN</span>
    <b id="d-title" style="flex:1;font-size:14px;"></b>
    <button class="btn" id="d-close">Close</button>
  </div>
  <div class="drawer-body" id="d-body"></div>
</aside>

<div class="legend">
  <span class="lg-item"><span class="lg-line" style="background:var(--nav);"></span>Navigation</span>
  <span class="lg-item"><span class="lg-line" style="border-top:2px dashed var(--overlay);"></span>Opens Overlay</span>
  <span class="lg-item"><span class="lg-line" style="border-top:2px dotted var(--comp);"></span>Uses Component</span>
</div>

<script>
const UI_MAP_DATA = {embedded_json};

(function() {{
  const data = UI_MAP_DATA;
  document.getElementById('repo-title').textContent = (data.repo_name || 'App') + ' — UI Neural Map';
  const c = data.counts || {{}};
  document.getElementById('kpis').innerHTML =
    `<span><b>${{c.screens || 0}}</b> screens</span>` +
    `<span><b>${{c.overlays || 0}}</b> popups</span>` +
    `<span><b>${{c.components || 0}}</b> comps</span>` +
    `<span><b>${{c.captures || 0}}</b> pngs</span>`;

  const state = {{
    filter: 'ALL',
    search: '',
    mode: (data.active_modes && data.active_modes[0]) || 'light_ltr',
    showNav: true,
    showOv: true,
    showComp: false,
    selectedId: null,
    nodeStateChoice: {{}},
    scale: 0.9,
    tx: 40,
    ty: 36,
  }};

  // Build global mode buttons
  const modeGroup = document.getElementById('mode-group');
  const modes = (data.active_modes && data.active_modes.length) ? data.active_modes : ['light_ltr', 'dark_ltr'];
  modes.forEach(m => {{
    const b = document.createElement('button');
    b.className = 'btn' + (m === state.mode ? ' active' : '');
    b.textContent = m.replace(/_/g, ' ').toUpperCase();
    b.onclick = () => {{
      state.mode = m;
      modeGroup.querySelectorAll('.btn').forEach(x => x.classList.toggle('active', x === b));
      renderAll();
      if (state.selectedId) openDrawer(state.selectedId);
    }};
    modeGroup.appendChild(b);
  }});

  const nodeById = new Map();
  (data.nodes || []).forEach(n => nodeById.set(n.id, n));

  // Deterministic neural layout: Screens in feature grid, Overlays orbiting parent screen, Components in bottom rail
  const positions = new Map();
  function computeLayout() {{
    const screens = data.nodes.filter(n => n.kind === 'SCREEN');
    const overlays = data.nodes.filter(n => n.kind === 'OVERLAY');
    const comps = data.nodes.filter(n => n.kind === 'COMPONENT');

    const cols = Math.max(2, Math.min(5, Math.ceil(Math.sqrt(Math.max(1, screens.length)))));
    const colW = 300, rowH = 420;
    screens.forEach((sc, idx) => {{
      const col = idx % cols;
      const row = Math.floor(idx / cols);
      positions.set(sc.id, {{ x: 40 + col * colW, y: 40 + row * rowH, w: 224, h: 350 }});
    }});

    const parentOffsets = new Map();
    let orphanOvIdx = 0;
    overlays.forEach(ov => {{
      const parentEdge = data.edges.find(e => e.kind === 'OPENS_OVERLAY' && e.target === ov.id);
      const pid = ov.parent_screen_id || (parentEdge ? parentEdge.source : '');
      const ppos = positions.get(pid);
      if (ppos) {{
        const k = parentOffsets.get(pid) || 0;
        parentOffsets.set(pid, k + 1);
        positions.set(ov.id, {{ x: ppos.x + 240 + (k % 2) * 210, y: ppos.y + Math.floor(k / 2) * 235, w: 196, h: 220 }});
      }} else {{
        const baseY = 40 + Math.ceil(screens.length / cols) * rowH + 30;
        positions.set(ov.id, {{ x: 40 + (orphanOvIdx % 6) * 220, y: baseY + Math.floor(orphanOvIdx / 6) * 240, w: 196, h: 220 }});
        orphanOvIdx++;
      }}
    }});

    let maxY = 420;
    positions.forEach(p => {{ if (p.y + p.h > maxY) maxY = p.y + p.h; }});
    const compStartY = maxY + 90;
    const compCols = Math.max(4, cols + 2);
    comps.forEach((cp, idx) => {{
      positions.set(cp.id, {{ x: 40 + (idx % compCols) * 210, y: compStartY + Math.floor(idx / compCols) * 210, w: 184, h: 180 }});
    }});
  }}
  computeLayout();

  function pickCapture(node) {{
    const caps = node.captures || [];
    if (!caps.length) return null;
    const wantedState = (state.nodeStateChoice[node.id] || (node.states && node.states[0]) || 'Default').toLowerCase();
    const wantedMode = state.mode.toLowerCase();
    return (
      caps.find(c => (c.state || '').toLowerCase() === wantedState && (c.mode || '').toLowerCase() === wantedMode) ||
      caps.find(c => (c.mode || '').toLowerCase() === wantedMode) ||
      caps.find(c => (c.state || '').toLowerCase() === wantedState) ||
      caps[0]
    );
  }}

  function matchesFilter(node) {{
    if (state.search) {{
      const q = state.search.toLowerCase();
      const hay = (node.name + ' ' + node.module + ' ' + node.file_path + ' ' + (node.route || '')).toLowerCase();
      if (!hay.includes(q)) return false;
    }}
    if (state.filter === 'ALL') return true;
    if (state.filter === 'UPDATED') return node.change_kind && node.change_kind !== 'UNCHANGED';
    if (state.filter === 'GAPS') return (node.gaps && node.gaps.length > 0) || (node.bounds_issues && node.bounds_issues.length > 0);
    return node.kind === state.filter;
  }}

  const stage = document.getElementById('stage');
  const nodesLayer = document.getElementById('nodes-layer');
  const edgesSvg = document.getElementById('edges-svg');

  function applyTransform() {{
    stage.style.transform = `translate(${{state.tx}}px, ${{state.ty}}px) scale(${{state.scale}})`;
  }}

  function renderAll() {{
    const visibleIds = new Set();
    data.nodes.forEach(n => {{ if (matchesFilter(n)) visibleIds.add(n.id); }});

    const connectedToSelected = new Set();
    if (state.selectedId) {{
      connectedToSelected.add(state.selectedId);
      data.edges.forEach(e => {{
        if (e.source === state.selectedId) connectedToSelected.add(e.target);
        if (e.target === state.selectedId) connectedToSelected.add(e.source);
      }});
    }}

    // Render SVG edges
    let svgInner = `<defs>
      <marker id="arr-nav" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#38bdf8"/></marker>
      <marker id="arr-ov" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#c084fc"/></marker>
      <marker id="arr-cp" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#2dd4bf"/></marker>
    </defs>`;

    data.edges.forEach(e => {{
      if (e.kind === 'NAVIGATES_TO' && !state.showNav) return;
      if (e.kind === 'OPENS_OVERLAY' && !state.showOv) return;
      if (e.kind === 'USES_COMPONENT' && !state.showComp && state.selectedId !== e.source && state.selectedId !== e.target) return;
      if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) return;
      const p1 = positions.get(e.source), p2 = positions.get(e.target);
      if (!p1 || !p2) return;
      const x1 = p1.x + p1.w / 2, y1 = p1.y + p1.h / 2;
      const x2 = p2.x + p2.w / 2, y2 = p2.y + p2.h / 2;
      const dx = (x2 - x1) * 0.45;
      const d = `M ${{x1}} ${{y1}} C ${{x1 + dx}} ${{y1}}, ${{x2 - dx}} ${{y2}}, ${{x2}} ${{y2}}`;
      const isHl = state.selectedId && (e.source === state.selectedId || e.target === state.selectedId);
      const isDim = state.selectedId && !isHl;
      const marker = e.kind === 'NAVIGATES_TO' ? 'url(#arr-nav)' : (e.kind === 'OPENS_OVERLAY' ? 'url(#arr-ov)' : 'url(#arr-cp)');
      svgInner += `<path class="edge-path ${{e.kind}}${{isHl ? ' hl' : ''}}${{isDim ? ' dim' : ''}}" d="${{d}}" marker-end="${{marker}}" />`;
      if (isHl && (e.trigger || e.route)) {{
        const mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - 6;
        const lbl = escHtml(e.trigger || e.route);
        svgInner += `<text class="edge-label" x="${{mx}}" y="${{my}}" text-anchor="middle">${{lbl}}</text>`;
      }}
    }});
    edgesSvg.innerHTML = svgInner;

    // Render Node Cards
    nodesLayer.innerHTML = '';
    data.nodes.forEach(node => {{
      if (!visibleIds.has(node.id)) return;
      const pos = positions.get(node.id);
      if (!pos) return;
      const cap = pickCapture(node);
      const card = document.createElement('div');
      const isSel = state.selectedId === node.id;
      const isDim = state.selectedId && !connectedToSelected.has(node.id);
      card.className = `node-card kind-${{node.kind}}${{isSel ? ' selected' : ''}}${{isDim ? ' dim' : ''}}`;
      card.style.left = pos.x + 'px';
      card.style.top = pos.y + 'px';

      let badges = '';
      if (node.change_kind && node.change_kind !== 'UNCHANGED') badges += `<span class="badge upd">UPD</span>`;
      if (node.capture_errors && node.capture_errors.length) badges += `<span class="badge gap">ERR</span>`;
      if (node.gaps && node.gaps.length) badges += `<span class="badge gap">GAP</span>`;
      if (node.bounds_issues && node.bounds_issues.length) badges += `<span class="badge warn">!</span>`;

      let shotHtml = '';
      if (cap && cap.png_rel) {{
        const dimTxt = cap.width_px && cap.height_px ? `${{cap.width_px}}x${{cap.height_px}}` + (cap.scroll_pages > 1 ? ` · ${{cap.scroll_pages}}p` : '') : cap.mode;
        shotHtml = `<img loading="lazy" src="${{escAttr(cap.png_rel)}}" alt="${{escAttr(node.name)}}" /><span class="dim-pill">${{escHtml(dimTxt)}}</span>`;
      }} else {{
        shotHtml = `<div class="phone-empty">No Roborazzi capture yet<br/><code>${{escHtml(node.route || node.module)}}</code></div>`;
      }}

      const activeState = state.nodeStateChoice[node.id] || (node.states && node.states[0]) || 'Default';
      const statesHtml = (node.states || ['Default']).slice(0, 4).map(st =>
        `<span class="st-pill${{st === activeState ? ' active' : ''}}" data-st="${{escAttr(st)}}">${{escHtml(st)}}</span>`
      ).join('');

      const ovCount = data.edges.filter(e => e.source === node.id && e.kind === 'OPENS_OVERLAY').length;
      const cpCount = data.edges.filter(e => e.source === node.id && e.kind === 'USES_COMPONENT').length;

      card.innerHTML = `
        <div class="card-head">
          <span class="kind-tag ${{node.kind}}">${{node.kind === 'OVERLAY' ? 'POPUP' : node.kind}}</span>
          <span class="card-title" title="${{escAttr(node.name)}}">${{escHtml(node.name)}}</span>
          ${{badges}}
        </div>
        <div class="phone-frame">${{shotHtml}}</div>
        <div class="card-foot">
          <div class="state-tabs">${{statesHtml}}</div>
          <div class="meta-row"><span>${{escHtml(node.module)}}</span><span>${{ovCount}} popups · ${{cpCount}} comps</span></div>
        </div>`;

      card.querySelectorAll('.st-pill').forEach(pill => {{
        pill.onclick = ev => {{
          ev.stopPropagation();
          state.nodeStateChoice[node.id] = pill.dataset.st;
          renderAll();
          if (state.selectedId === node.id) openDrawer(node.id);
        }};
      }});
      card.onclick = () => {{
        state.selectedId = node.id;
        renderAll();
        openDrawer(node.id);
      }};
      nodesLayer.appendChild(card);
    }});
  }}

  function openDrawer(nodeId) {{
    const node = nodeById.get(nodeId);
    if (!node) return;
    const drawer = document.getElementById('drawer');
    drawer.classList.add('open');
    const dk = document.getElementById('d-kind');
    dk.className = 'kind-tag ' + node.kind;
    dk.textContent = node.kind;
    document.getElementById('d-title').textContent = node.name;

    const cap = pickCapture(node);
    const outNav = data.edges.filter(e => e.source === nodeId && e.kind === 'NAVIGATES_TO');
    const inNav = data.edges.filter(e => e.target === nodeId && e.kind === 'NAVIGATES_TO');
    const ovs = data.edges.filter(e => e.source === nodeId && e.kind === 'OPENS_OVERLAY');
    const comps = data.edges.filter(e => e.source === nodeId && e.kind === 'USES_COMPONENT');
    const users = data.edges.filter(e => e.target === nodeId && (e.kind === 'USES_COMPONENT' || e.kind === 'OPENS_OVERLAY'));

    let html = `<div class="code-path">${{escHtml(node.file_path)}}:${{node.line || 1}} (${{escHtml(node.module)}})</div>`;

    if (cap && cap.png_rel) {{
      html += `<div><div style="display:flex;justify-content:space-between;align-items:center;"><p class="sec-title">Full-Height Capture (${{escHtml(cap.state || 'Default')}} · ${{escHtml(cap.mode || state.mode)}})</p><a class="jump-chip" style="text-decoration:none;font-size:10px;" href="${{escAttr(cap.png_rel)}}" target="_blank" rel="noopener">Open Full PNG</a></div>
        <div class="full-shot-wrap"><img src="${{escAttr(cap.png_rel)}}" alt="${{escAttr(node.name)}}" /></div></div>`;
    }} else {{
      html += `<div class="issue-box">No screenshot captured yet for this node. Run <code>python .agents/harness.py ui-map sync</code> after adding a <code>@Preview</code>.</div>`;
    }}

    if (node.capture_errors && node.capture_errors.length) {{
      html += `<div><p class="sec-title">Capture Errors</p><div class="issue-box">` +
        node.capture_errors.map(ce => `<div>• <b>${{escHtml(ce.mode || 'mode')}}</b> (${{escHtml(ce.preview_fqn || '')}}): ${{escHtml(ce.error || '')}}</div>`).join('') + `</div></div>`;
    }}

    if (node.bounds_issues && node.bounds_issues.length) {{
      html += `<div><p class="sec-title">Bounds / RTL Warnings</p><div class="issue-box">` +
        node.bounds_issues.map(i => `<div>• <b>${{escHtml(i.code)}}</b>: ${{escHtml(i.detail)}}</div>`).join('') + `</div></div>`;
    }}

    if (node.gaps && node.gaps.length) {{
      html += `<div><p class="sec-title">Coverage Gaps</p><div class="issue-box">` +
        node.gaps.map(g => `<div>• <b>${{escHtml(g.code)}}</b>: ${{escHtml(g.detail)}}</div>`).join('') + `</div></div>`;
    }}

    html += renderJumpSection('Outgoing Navigation', outNav.map(e => ({{ id: e.target, label: (nodeById.get(e.target)?.name || e.target) + (e.trigger ? ' (' + e.trigger + ')' : '') }})));
    html += renderJumpSection('Incoming Navigation', inNav.map(e => ({{ id: e.source, label: (nodeById.get(e.source)?.name || e.source) }})));
    html += renderJumpSection('Opens Popups / Sheets', ovs.map(e => ({{ id: e.target, label: (nodeById.get(e.target)?.name || e.target) + (e.trigger ? ' [' + e.trigger + ']' : '') }})));
    html += renderJumpSection('Used Components', comps.map(e => ({{ id: e.target, label: (nodeById.get(e.target)?.name || e.target) }})));
    html += renderJumpSection('Used / Opened By', users.map(e => ({{ id: e.source, label: (nodeById.get(e.source)?.name || e.source) }})));

    if (node.states && node.states.length) {{
      html += `<div><p class="sec-title">UI States</p><div class="link-list">` +
        node.states.map(s => `<span class="st-pill">${{escHtml(s)}}</span>`).join('') + `</div></div>`;
    }}

    const body = document.getElementById('d-body');
    body.innerHTML = html;
    body.querySelectorAll('.jump-chip').forEach(ch => {{
      ch.onclick = () => focusNode(ch.dataset.id);
    }});
  }}

  function renderJumpSection(title, items) {{
    if (!items || !items.length) return '';
    return `<div><p class="sec-title">${{title}} (${{items.length}})</p><div class="link-list">` +
      items.map(it => `<button class="jump-chip" data-id="${{escAttr(it.id)}}">${{escHtml(it.label)}}</button>`).join('') + `</div></div>`;
  }}

  function focusNode(id) {{
    const p = positions.get(id);
    state.selectedId = id;
    if (p) {{
      const vp = document.getElementById('viewport');
      state.tx = vp.clientWidth / 2 - (p.x + p.w / 2) * state.scale - 140;
      state.ty = vp.clientHeight / 2 - (p.y + p.h / 2) * state.scale;
      applyTransform();
    }}
    renderAll();
    openDrawer(id);
  }}

  function fitAll() {{
    const vp = document.getElementById('viewport');
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    positions.forEach((p, id) => {{
      const n = nodeById.get(id);
      if (!n || !matchesFilter(n)) return;
      minX = Math.min(minX, p.x); minY = Math.min(minY, p.y);
      maxX = Math.max(maxX, p.x + p.w); maxY = Math.max(maxY, p.y + p.h);
    }});
    if (!isFinite(minX)) return;
    const bw = Math.max(200, maxX - minX + 80), bh = Math.max(200, maxY - minY + 80);
    state.scale = Math.max(0.2, Math.min(1.1, Math.min(vp.clientWidth / bw, vp.clientHeight / bh)));
    state.tx = (vp.clientWidth - bw * state.scale) / 2 - minX * state.scale + 40 * state.scale;
    state.ty = (vp.clientHeight - bh * state.scale) / 2 - minY * state.scale + 40 * state.scale;
    applyTransform();
  }}

  function escHtml(s) {{ return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
  function escAttr(s) {{ return escHtml(s).replace(/'/g, '&#39;'); }}

  // Interactions: pan, zoom, filter, search
  const vp = document.getElementById('viewport');
  let dragging = false, sx = 0, sy = 0;
  vp.addEventListener('mousedown', e => {{
    if (e.target.closest('.node-card')) return;
    dragging = true; sx = e.clientX - state.tx; sy = e.clientY - state.ty;
    vp.classList.add('panning');
  }});
  window.addEventListener('mousemove', e => {{
    if (!dragging) return;
    state.tx = e.clientX - sx; state.ty = e.clientY - sy; applyTransform();
  }});
  window.addEventListener('mouseup', () => {{ dragging = false; vp.classList.remove('panning'); }});
  vp.addEventListener('wheel', e => {{
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.1 : 0.9;
    const next = Math.max(0.18, Math.min(2.2, state.scale * factor));
    const rect = vp.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    state.tx = mx - (mx - state.tx) * (next / state.scale);
    state.ty = my - (my - state.ty) * (next / state.scale);
    state.scale = next;
    applyTransform();
  }}, {{ passive: false }});

  document.querySelectorAll('#filter-group .btn').forEach(b => {{
    b.onclick = () => {{
      state.filter = b.dataset.filter;
      document.querySelectorAll('#filter-group .btn').forEach(x => x.classList.toggle('active', x === b));
      renderAll();
    }};
  }});
  document.getElementById('search').addEventListener('input', e => {{ state.search = e.target.value.trim(); renderAll(); }});
  document.getElementById('toggle-nav').onclick = function() {{ state.showNav = !state.showNav; this.classList.toggle('active', state.showNav); renderAll(); }};
  document.getElementById('toggle-ov').onclick = function() {{ state.showOv = !state.showOv; this.classList.toggle('active', state.showOv); renderAll(); }};
  document.getElementById('toggle-comp').onclick = function() {{ state.showComp = !state.showComp; this.classList.toggle('active', state.showComp); renderAll(); }};
  document.getElementById('zoom-in').onclick = () => {{ state.scale = Math.min(2.2, state.scale * 1.15); applyTransform(); }};
  document.getElementById('zoom-out').onclick = () => {{ state.scale = Math.max(0.18, state.scale * 0.85); applyTransform(); }};
  document.getElementById('zoom-fit').onclick = fitAll;
  document.getElementById('d-close').onclick = () => {{ document.getElementById('drawer').classList.remove('open'); state.selectedId = null; renderAll(); }};
  window.addEventListener('keydown', e => {{
    if (e.key === 'Escape' && state.selectedId) {{
      document.getElementById('drawer').classList.remove('open');
      state.selectedId = null;
      renderAll();
    }}
  }});

  renderAll();
  fitAll();
}})();
</script>
</body>
</html>
"""
