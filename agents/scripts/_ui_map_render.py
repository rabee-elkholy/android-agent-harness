"""AI-First Markdown Index, Per-Node Dossiers & Zero-CDN Interactive Neural-Map HTML Renderer.

Zero external dependencies (Python 3.10+ stdlib only).
Produces:
  - `UI_MAP.md`: compact, token-budgeted AI topology & visual lookup index
  - `cards/<slug>.json`: bounded per-screen/overlay/component AI dossiers
  - `ui-map.html`: offline-safe (`file://`), zero-CDN modern 3-pane Gallery + Neural Graph UI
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
        "ui_framework": node.get("ui_framework", "compose"),
        "xml_layout": node.get("xml_layout", ""),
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
        "1. **Understand app first:** Read the tables below or run `python .agents/harness.py ui-map query --find <term>` / `ui-map query --links <Name>` to find any screen, popup, or component and see all its incoming/outgoing links, overlays, states, and PNGs without scanning Kotlin code.",
        "2. **Deep-dive & visual context before editing:** Read `.agents/ui-map/cards/<card>.json`, then open target screen/component PNGs via `read_file` before writing code.",
        "3. **After editing UI/Nav/Theme:** Run `python .agents/harness.py ui-map sync` -> `python .agents/harness.py ui-map diff --montage` and inspect ONLY the updated designs.",
        "4. **Browse visually:** Run `python .agents/harness.py ui-map open` (press `/` or `Ctrl+K` to search any screen/component and isolate its links).",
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


_HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Android UI Neural Map</title>
<style>
  :root {
    --bg: #090c12;
    --bg-dot: rgba(148, 163, 184, 0.11);
    --surface: #101521;
    --surface-2: #161d2e;
    --surface-3: #1d263b;
    --border: rgba(255, 255, 255, 0.085);
    --border-strong: rgba(255, 255, 255, 0.16);
    --text: #f1f5f9;
    --text-2: #cbd5e1;
    --muted: #8293ad;
    --screen: #38bdf8;
    --overlay: #a78bfa;
    --comp: #2dd4bf;
    --upd: #f59e0b;
    --danger: #fb7185;
    --ok: #34d399;
    --shadow: 0 12px 32px rgba(0, 0, 0, 0.42);
    --phone-bg: #060911;
    --topbar-h: 54px;
    --sidebar-w: 286px;
    --drawer-w: 448px;
  }
  body.theme-light {
    --bg: #f4f6fa;
    --bg-dot: rgba(15, 23, 42, 0.08);
    --surface: #ffffff;
    --surface-2: #f8fafc;
    --surface-3: #eef2f7;
    --border: rgba(15, 23, 42, 0.09);
    --border-strong: rgba(15, 23, 42, 0.18);
    --text: #0f172a;
    --text-2: #334155;
    --muted: #64748b;
    --screen: #0284c7;
    --overlay: #7c3aed;
    --comp: #0d9488;
    --upd: #d97706;
    --danger: #e11d48;
    --ok: #059669;
    --shadow: 0 10px 28px rgba(15, 23, 42, 0.08);
    --phone-bg: #e9eef5;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden;
    background: var(--bg); color: var(--text);
    font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 13px; -webkit-font-smoothing: antialiased;
  }
  button, input { font-family: inherit; }

  /* Topbar */
  .topbar {
    position: fixed; top: 0; left: 0; right: 0; height: var(--topbar-h);
    background: var(--surface); border-bottom: 1px solid var(--border);
    display: flex; align-items: center; gap: 10px; padding: 0 14px; z-index: 40;
  }
  .icon-btn {
    width: 32px; height: 32px; border-radius: 8px; border: 1px solid var(--border);
    background: var(--surface-2); color: var(--text-2); cursor: pointer;
    display: inline-flex; align-items: center; justify-content: center; font-size: 14px;
    transition: background .15s, border-color .15s, color .15s;
  }
  .icon-btn:hover { background: var(--surface-3); color: var(--text); border-color: var(--border-strong); }
  .brand { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 14px; white-space: nowrap; }
  .brand-dot { width: 9px; height: 9px; border-radius: 50%; background: var(--screen); box-shadow: 0 0 12px var(--screen); }
  .kpi-strip { display: flex; align-items: center; gap: 8px; font-size: 11px; color: var(--muted); white-space: nowrap; padding-left: 6px; border-left: 1px solid var(--border); }
  .kpi-strip b { color: var(--text); font-variant-numeric: tabular-nums; }

  .seg {
    display: inline-flex; align-items: center; gap: 2px; padding: 3px;
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 9px;
  }
  .seg-btn {
    border: none; background: transparent; color: var(--muted);
    padding: 5px 11px; border-radius: 6px; font-size: 12px; font-weight: 600;
    cursor: pointer; white-space: nowrap; transition: background .15s, color .15s;
  }
  .seg-btn:hover { color: var(--text); }
  .seg-btn.active { background: var(--surface-3); color: var(--text); box-shadow: 0 1px 3px rgba(0,0,0,.22); }
  .seg-btn.accent.active { background: var(--screen); color: #06131f; }
  .seg-btn.upd.active { background: rgba(245, 158, 11, 0.22); color: var(--upd); }
  .seg-btn.iso.active { background: rgba(45, 212, 191, 0.2); color: var(--comp); }
  .spacer { flex: 1; }

  /* Workspace Shell */
  .shell {
    position: fixed; top: var(--topbar-h); left: 0; right: 0; bottom: 0;
    display: flex; overflow: hidden;
  }
  .main-stage { flex: 1; min-width: 0; position: relative; height: 100%; overflow: hidden; display: flex; flex-direction: column; }

  /* Left Navigator Sidebar */
  .sidebar {
    width: var(--sidebar-w); flex-shrink: 0; height: 100%;
    background: var(--surface); border-right: 1px solid var(--border);
    display: flex; flex-direction: column; z-index: 25; transition: margin-left .2s ease;
  }
  body.sidebar-collapsed .sidebar { margin-left: calc(var(--sidebar-w) * -1); }
  .sb-top { padding: 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 9px; }
  .search-wrap { position: relative; width: 100%; }
  .search {
    width: 100%; background: var(--surface-2); border: 1px solid var(--border); color: var(--text);
    border-radius: 9px; padding: 8px 34px 8px 11px; font-size: 12.5px; outline: none;
    transition: border-color .15s, box-shadow .15s;
  }
  .search:focus { border-color: var(--screen); box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.16); }
  .kbd-hint {
    position: absolute; right: 9px; top: 50%; transform: translateY(-50%);
    font-size: 10px; color: var(--muted); background: var(--surface-3);
    border: 1px solid var(--border); border-radius: 4px; padding: 1px 5px; pointer-events: none;
  }
  .search-dropdown {
    position: absolute; top: calc(100% + 6px); left: 0; width: 320px; max-width: calc(100vw - 28px);
    max-height: 400px; overflow-y: auto; background: var(--surface);
    border: 1px solid var(--border-strong); border-radius: 11px; box-shadow: var(--shadow);
    display: none; z-index: 80; padding: 5px;
  }
  .search-dropdown.open { display: block; }
  .sr-item {
    display: flex; align-items: center; gap: 9px; padding: 8px 10px; border-radius: 8px;
    cursor: pointer; border: 1px solid transparent; transition: background .12s;
  }
  .sr-item:hover, .sr-item.active { background: rgba(56, 189, 248, 0.12); border-color: rgba(56, 189, 248, 0.3); }
  .sr-main { flex: 1; min-width: 0; }
  .sr-name { font-weight: 600; font-size: 12.5px; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sr-sub { font-size: 10.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 2px; }
  .sr-links { font-size: 10.5px; color: var(--screen); white-space: nowrap; font-weight: 600; }
  .sr-empty { padding: 16px; text-align: center; color: var(--muted); font-size: 12px; }

  .sb-tabs { display: grid; grid-template-columns: repeat(4, 1fr); gap: 3px; background: var(--surface-2); padding: 3px; border-radius: 8px; border: 1px solid var(--border); }
  .sb-tab {
    border: none; background: transparent; color: var(--muted); border-radius: 6px;
    padding: 5px 4px; font-size: 11px; font-weight: 600; cursor: pointer; text-align: center;
  }
  .sb-tab.active { background: var(--surface-3); color: var(--text); }
  .sb-pills { display: flex; flex-wrap: wrap; gap: 5px; }
  .pill-toggle {
    border: 1px solid var(--border); background: var(--surface-2); color: var(--muted);
    padding: 4px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; cursor: pointer;
    transition: all .14s;
  }
  .pill-toggle:hover { color: var(--text); border-color: var(--border-strong); }
  .pill-toggle.active { background: rgba(56, 189, 248, 0.16); border-color: rgba(56, 189, 248, 0.45); color: var(--screen); }
  .pill-toggle.upd.active { background: rgba(245, 158, 11, 0.18); border-color: rgba(245, 158, 11, 0.45); color: var(--upd); }
  .pill-toggle.gap.active { background: rgba(251, 113, 133, 0.16); border-color: rgba(251, 113, 133, 0.45); color: var(--danger); }

  .sb-list { flex: 1; overflow-y: auto; padding: 6px 8px 18px; display: flex; flex-direction: column; gap: 2px; }
  .sb-item {
    display: flex; align-items: center; gap: 9px; padding: 7px 8px; border-radius: 8px;
    cursor: pointer; border: 1px solid transparent; transition: background .12s, border-color .12s;
  }
  .sb-item:hover { background: var(--surface-2); }
  .sb-item.selected { background: rgba(56, 189, 248, 0.13); border-color: rgba(56, 189, 248, 0.35); }
  .sb-thumb {
    width: 24px; height: 36px; border-radius: 5px; background: var(--phone-bg);
    border: 1px solid var(--border); overflow: hidden; flex-shrink: 0;
    display: flex; align-items: center; justify-content: center;
  }
  .sb-thumb img { width: 100%; height: 100%; object-fit: cover; object-position: top; display: block; }
  .sb-dot { width: 7px; height: 7px; border-radius: 50%; }
  .sb-dot.SCREEN { background: var(--screen); }
  .sb-dot.OVERLAY { background: var(--overlay); }
  .sb-dot.COMPONENT { background: var(--comp); }
  .sb-info { flex: 1; min-width: 0; }
  .sb-name { font-size: 12px; font-weight: 600; color: var(--text); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .sb-meta { font-size: 10.5px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; margin-top: 1px; display: flex; gap: 5px; align-items: center; }
  .sb-more { margin: 8px 4px; padding: 7px; border-radius: 8px; border: 1px dashed var(--border-strong); background: transparent; color: var(--muted); cursor: pointer; font-size: 11.5px; font-weight: 600; }
  .sb-more:hover { color: var(--text); border-color: var(--screen); }

  /* Gallery View */
  #gallery-view {
    position: absolute; inset: 0; overflow-y: auto; padding: 18px 22px 48px;
    background: var(--bg);
  }
  #gallery-view.hidden { display: none; }
  .gal-header {
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    margin-bottom: 16px; flex-wrap: wrap;
  }
  .gal-title { font-size: 15px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .gal-count { font-size: 12px; color: var(--muted); font-weight: 500; }
  .gal-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(238px, 1fr));
    gap: 18px; align-items: start;
  }
  .g-card {
    background: var(--surface); border: 1px solid var(--border); border-radius: 15px;
    overflow: hidden; cursor: pointer; transition: transform .16s ease, border-color .16s ease, box-shadow .16s ease;
    display: flex; flex-direction: column;
  }
  .g-card:hover { transform: translateY(-2px); border-color: var(--border-strong); box-shadow: var(--shadow); }
  .g-card.selected { border-color: var(--screen); box-shadow: 0 0 0 2px rgba(56, 189, 248, 0.35), var(--shadow); }
  .g-head { padding: 10px 12px; display: flex; align-items: center; gap: 7px; border-bottom: 1px solid var(--border); }
  .g-title { flex: 1; font-weight: 600; font-size: 12.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .g-frame {
    position: relative; background: var(--phone-bg); height: 310px; overflow: hidden;
    display: flex; align-items: flex-start; justify-content: center; padding: 10px 10px 0;
  }
  .g-card.kind-OVERLAY .g-frame { height: 210px; align-items: center; padding: 10px; }
  .g-card.kind-COMPONENT .g-frame { height: 165px; align-items: center; padding: 10px; }
  .g-frame img {
    max-width: 100%; max-height: 100%; width: auto; height: auto; object-fit: contain; display: block;
    border-radius: 9px; box-shadow: 0 4px 18px rgba(0,0,0,.32);
    transition: transform .22s ease;
  }
  .g-card:hover .g-frame img { transform: scale(1.02); }
  .fallback-tag {
    position: absolute; top: 8px; right: 8px; background: rgba(245, 158, 11, 0.9); color: #1c1000;
    font-size: 9.5px; font-weight: 700; padding: 2px 6px; border-radius: 5px;
  }
  .g-empty {
    align-self: center; text-align: center; padding: 18px; color: var(--muted); font-size: 11.5px; line-height: 1.5;
  }
  .g-empty-icon { font-size: 22px; opacity: .4; margin-bottom: 6px; }
  .g-foot { padding: 10px 12px; display: flex; flex-direction: column; gap: 7px; background: var(--surface); border-top: 1px solid var(--border); }
  .g-actions { display: flex; align-items: center; justify-content: space-between; gap: 6px; }
  .link-cta {
    border: 1px solid var(--border); background: var(--surface-2); color: var(--text-2);
    border-radius: 7px; padding: 4px 8px; font-size: 11px; font-weight: 600; cursor: pointer;
    transition: all .14s;
  }
  .link-cta:hover { border-color: var(--screen); color: var(--screen); background: rgba(56, 189, 248, 0.1); }
  .load-more-wrap { display: flex; justify-content: center; margin-top: 24px; }
  .load-more-btn {
    background: var(--surface-2); border: 1px solid var(--border-strong); color: var(--text);
    padding: 9px 22px; border-radius: 10px; font-weight: 600; cursor: pointer; font-size: 12.5px;
  }
  .load-more-btn:hover { border-color: var(--screen); color: var(--screen); }

  /* Neural Graph Canvas View */
  #graph-view {
    position: absolute; inset: 0; overflow: hidden; cursor: grab;
    background-color: var(--bg);
    background-image: radial-gradient(var(--bg-dot) 1.2px, transparent 1.2px);
    background-size: 24px 24px;
  }
  #graph-view.hidden { display: none; }
  #graph-view.panning { cursor: grabbing; }
  #stage { position: absolute; top: 0; left: 0; transform-origin: 0 0; }
  #edges-svg { position: absolute; top: 0; left: 0; overflow: visible; pointer-events: none; }
  .edge-path { fill: none; stroke-width: 2; opacity: .52; transition: opacity .15s, stroke-width .15s; }
  .edge-path.NAVIGATES_TO { stroke: var(--screen); }
  .edge-path.OPENS_OVERLAY { stroke: var(--overlay); stroke-dasharray: 6 4; }
  .edge-path.USES_COMPONENT { stroke: var(--comp); stroke-dasharray: 2 4; opacity: .35; }
  .edge-path.hl { opacity: 1; stroke-width: 3; }
  .edge-path.dim { opacity: .07; }
  .edge-label { font-size: 10px; fill: var(--text-2); pointer-events: none; font-weight: 600; }

  .node-card {
    position: absolute; width: 224px; background: var(--surface); border: 1.5px solid var(--border-strong);
    border-radius: 14px; overflow: hidden; box-shadow: var(--shadow);
    transition: border-color .15s, box-shadow .15s, opacity .15s; user-select: none; cursor: pointer;
  }
  .node-card:hover { border-color: var(--screen); }
  .node-card.selected { border-color: var(--screen); box-shadow: 0 0 0 3px rgba(56, 189, 248, 0.35), var(--shadow); }
  .node-card.dim { opacity: .2; }
  .node-card.kind-OVERLAY { width: 198px; border-color: rgba(167, 139, 250, 0.45); }
  .node-card.kind-COMPONENT { width: 186px; border-color: rgba(45, 212, 191, 0.42); }
  .card-head { padding: 8px 10px; background: var(--surface-2); border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 6px; }
  .card-title { font-weight: 600; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1; }
  .phone-frame { height: 232px; background: var(--phone-bg); position: relative; overflow: hidden; display: flex; align-items: center; justify-content: center; padding: 6px; }
  .kind-OVERLAY .phone-frame { height: 148px; align-items: center; }
  .kind-COMPONENT .phone-frame { height: 112px; align-items: center; }
  .phone-frame img { max-width: 100%; max-height: 100%; width: auto; height: auto; display: block; object-fit: contain; border-radius: 6px; }
  .phone-empty { padding: 14px; text-align: center; color: var(--muted); font-size: 11px; align-self: center; line-height: 1.45; }
  .dim-pill {
    position: absolute; bottom: 7px; right: 7px; background: rgba(9, 12, 18, 0.82); color: #e2e8f0;
    font-size: 10px; padding: 2px 6px; border-radius: 5px; border: 1px solid rgba(255,255,255,.12);
    font-variant-numeric: tabular-nums;
  }
  .card-foot { padding: 8px 10px; display: flex; flex-direction: column; gap: 5px; }
  .state-tabs { display: flex; flex-wrap: wrap; gap: 4px; }
  .st-pill {
    font-size: 10px; padding: 2px 7px; border-radius: 5px; background: var(--surface-2);
    color: var(--muted); border: 1px solid var(--border); cursor: pointer; font-weight: 500;
  }
  .st-pill.active { background: rgba(56, 189, 248, 0.18); color: var(--screen); border-color: rgba(56, 189, 248, 0.45); font-weight: 600; }
  .meta-row { display: flex; justify-content: space-between; font-size: 10.5px; color: var(--muted); }

  /* Floating Graph Controls & Focus Banner */
  .focus-banner {
    position: absolute; top: 14px; left: 16px;
    background: var(--surface); border: 1px solid rgba(45, 212, 191, 0.45);
    color: var(--text); border-radius: 10px; padding: 6px 10px;
    display: none; align-items: center; gap: 8px; z-index: 20; font-size: 12px; box-shadow: var(--shadow);
  }
  .focus-banner.open { display: flex; }
  .focus-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--comp); }
  .graph-dock {
    position: absolute; left: 16px; bottom: 16px; display: flex; align-items: center; gap: 8px;
    flex-wrap: wrap; z-index: 20;
  }
  .dock-pill {
    background: var(--surface); border: 1px solid var(--border); border-radius: 10px;
    padding: 4px 6px; display: flex; align-items: center; gap: 4px; box-shadow: var(--shadow);
  }
  .lg-item { display: flex; align-items: center; gap: 5px; font-size: 11px; color: var(--muted); padding: 0 5px; }
  .lg-line { width: 14px; height: 2px; display: inline-block; }

  /* Tags & Badges */
  .kind-tag { font-size: 9px; font-weight: 700; letter-spacing: .45px; padding: 2px 6px; border-radius: 5px; text-transform: uppercase; flex-shrink: 0; }
  .kind-tag.SCREEN { background: rgba(56, 189, 248, 0.16); color: var(--screen); }
  .kind-tag.OVERLAY { background: rgba(167, 139, 250, 0.16); color: var(--overlay); }
  .kind-tag.COMPONENT { background: rgba(45, 212, 191, 0.16); color: var(--comp); }
  .badge { font-size: 9px; font-weight: 700; padding: 2px 5px; border-radius: 4px; flex-shrink: 0; }
  .badge.fw { background: var(--surface-3); color: var(--muted); }
  .badge.upd { background: rgba(245, 158, 11, 0.2); color: var(--upd); }
  .badge.gap { background: rgba(251, 113, 133, 0.18); color: var(--danger); }
  .badge.warn { background: rgba(245, 158, 11, 0.2); color: var(--upd); }

  /* Right Inspector Drawer (Flex pane inside .shell so it NEVER overlaps Gallery or Graph controls!) */
  #drawer {
    width: 0; flex-shrink: 0; height: 100%; overflow: hidden;
    background: var(--surface); border-left: 0 solid var(--border);
    transition: width .2s cubic-bezier(.22,1,.36,1);
    z-index: 30; display: flex; flex-direction: column;
  }
  #drawer.open { width: var(--drawer-w); border-left-width: 1px; box-shadow: -8px 0 28px rgba(0,0,0,.28); }
  .drawer-head {
    padding: 12px 14px; border-bottom: 1px solid var(--border); display: flex; align-items: center; gap: 8px;
    background: var(--surface); min-width: var(--drawer-w);
  }
  .drawer-body { flex: 1; overflow-y: auto; padding: 16px; display: flex; flex-direction: column; gap: 16px; min-width: var(--drawer-w); }
  .sec-title { font-size: 11px; text-transform: uppercase; letter-spacing: .6px; color: var(--muted); margin: 0 0 7px; font-weight: 700; display: flex; align-items: center; justify-content: space-between; }
  .path-bar {
    display: flex; align-items: center; gap: 8px; background: var(--surface-2);
    border: 1px solid var(--border); border-radius: 9px; padding: 7px 10px;
  }
  .code-path { flex: 1; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; font-size: 11px; color: var(--screen); word-break: break-all; }
  .copy-btn {
    border: 1px solid var(--border); background: var(--surface-3); color: var(--text-2);
    border-radius: 6px; padding: 3px 8px; font-size: 10.5px; font-weight: 600; cursor: pointer; flex-shrink: 0;
  }
  .copy-btn:hover { color: var(--text); border-color: var(--screen); }
  .phone-bezel {
    background: var(--phone-bg); border: 1px solid var(--border-strong); border-radius: 18px;
    padding: 10px; max-height: 520px; overflow-y: auto; text-align: center; cursor: zoom-in;
  }
  .phone-bezel img { max-width: 100%; height: auto; border-radius: 10px; display: block; margin: 0 auto; }
  .link-list { display: flex; flex-wrap: wrap; gap: 6px; }
  .jump-chip {
    background: var(--surface-2); border: 1px solid var(--border); color: var(--text);
    padding: 5px 9px; border-radius: 8px; font-size: 11.5px; font-weight: 500; cursor: pointer;
    transition: border-color .14s, background .14s;
  }
  .jump-chip:hover { border-color: var(--screen); background: rgba(56, 189, 248, 0.1); }
  .issue-box {
    background: rgba(251, 113, 133, 0.1); border: 1px solid rgba(251, 113, 133, 0.3);
    border-radius: 9px; padding: 10px 12px; font-size: 11.5px; color: var(--text-2); line-height: 1.5;
  }

  /* Lightbox Fullscreen Modal */
  #lightbox {
    position: fixed; inset: 0; background: rgba(5, 7, 12, 0.88); backdrop-filter: blur(8px);
    display: none; align-items: center; justify-content: center; z-index: 100; padding: 28px;
  }
  #lightbox.open { display: flex; }
  .lb-inner {
    max-width: 92vw; max-height: 92vh; overflow: auto; background: var(--surface);
    border: 1px solid var(--border-strong); border-radius: 16px; padding: 14px;
    display: flex; flex-direction: column; gap: 10px; box-shadow: 0 24px 64px rgba(0,0,0,.7);
  }
  .lb-head { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
  .lb-inner img { max-width: min(560px, 86vw); height: auto; border-radius: 10px; display: block; margin: 0 auto; }

  @media (max-width: 1050px) {
    .kpi-strip { display: none; }
    .sidebar { position: fixed; top: var(--topbar-h); left: 0; bottom: 0; box-shadow: var(--shadow); }
    #drawer.open { position: fixed; top: var(--topbar-h); right: 0; bottom: 0; width: min(448px, 94vw); }
  }
</style>
</head>
<body>
<header class="topbar">
  <button class="icon-btn" id="btn-sidebar" title="Toggle Navigator Sidebar">☰</button>
  <div class="brand"><span class="brand-dot"></span><span id="repo-title">UI Neural Map</span></div>
  <div class="kpi-strip" id="kpis"></div>

  <div class="spacer"></div>

  <div class="seg" id="view-switch">
    <button class="seg-btn accent active" data-view="GALLERY">Gallery</button>
    <button class="seg-btn accent" data-view="GRAPH">Neural Graph</button>
  </div>

  <div class="seg" id="mode-group"></div>

  <button class="seg-btn upd" id="btn-updated" data-filter="UPDATED" style="border:1px solid var(--border);">Updated in Last Sync</button>
  <button class="icon-btn" id="btn-theme" title="Switch Dark / Light Workspace">☀</button>
</header>

<div class="shell">
  <aside class="sidebar" id="sidebar">
    <div class="sb-top">
      <div class="search-wrap">
        <input id="search" class="search" type="search" autocomplete="off" placeholder="Search screen, popup, component, route..." />
        <span class="kbd-hint">/</span>
        <div id="search-dropdown" class="search-dropdown"></div>
      </div>
      <div class="sb-tabs" id="kind-tabs">
        <button class="sb-tab active" data-kind="SCREEN">Screens</button>
        <button class="sb-tab" data-kind="OVERLAY">Popups</button>
        <button class="sb-tab" data-kind="COMPONENT">Comps</button>
        <button class="sb-tab" data-kind="ALL">All</button>
      </div>
      <div class="sb-pills">
        <button class="pill-toggle" id="pill-png">Has PNG</button>
        <button class="pill-toggle" id="pill-linked">Linked</button>
        <button class="pill-toggle gap" id="pill-gaps">Gaps</button>
      </div>
    </div>
    <div class="sb-list" id="sb-list"></div>
  </aside>

  <main class="main-stage">
    <section id="gallery-view">
      <div class="gal-header">
        <div class="gal-title"><span id="gal-heading">Screens</span> <span class="gal-count" id="gal-count"></span></div>
      </div>
      <div class="gal-grid" id="gal-grid"></div>
      <div class="load-more-wrap" id="gal-more-wrap" style="display:none;">
        <button class="load-more-btn" id="gal-more-btn">Load more</button>
      </div>
    </section>

    <section id="graph-view" class="hidden">
      <div id="focus-banner" class="focus-banner">
        <span class="focus-dot"></span>
        <span id="focus-label">Focused</span>
        <button class="seg-btn active" id="depth-1">1-Hop</button>
        <button class="seg-btn" id="depth-2">2-Hop</button>
        <button class="seg-btn" id="exit-isolate">Show Full Map</button>
      </div>
      <div id="stage">
        <svg id="edges-svg"></svg>
        <div id="nodes-layer"></div>
      </div>
      <div class="graph-dock">
        <div class="dock-pill">
          <button class="seg-btn" id="zoom-out">−</button>
          <span id="zoom-pct" style="font-size:11px;color:var(--muted);min-width:36px;text-align:center;font-variant-numeric:tabular-nums;">90%</span>
          <button class="seg-btn" id="zoom-in">+</button>
          <button class="seg-btn" id="zoom-fit">Fit</button>
        </div>
        <div class="dock-pill">
          <button class="seg-btn active" id="toggle-nav">Nav</button>
          <button class="seg-btn active" id="toggle-ov">Popups</button>
          <button class="seg-btn" id="toggle-comp">Comps</button>
          <button class="seg-btn" id="toggle-unlinked" title="Show or hide nodes that have zero links">0-Link</button>
          <button class="seg-btn iso" id="toggle-isolate" title="Isolate selected node and its links">Isolate Links</button>
        </div>
        <div class="dock-pill">
          <span class="lg-item"><span class="lg-line" style="background:var(--screen);"></span>Nav</span>
          <span class="lg-item"><span class="lg-line" style="border-top:2px dashed var(--overlay);"></span>Popup</span>
          <span class="lg-item"><span class="lg-line" style="border-top:2px dotted var(--comp);"></span>Comp</span>
        </div>
      </div>
    </section>
  </main>

  <aside id="drawer">
    <div class="drawer-head">
      <button class="icon-btn" id="btn-back" style="display:none;width:28px;height:28px;" title="Previous node">←</button>
      <span id="d-kind" class="kind-tag SCREEN">SCREEN</span>
      <span id="d-fw" class="badge fw" style="display:none;"></span>
      <b id="d-title" style="flex:1;font-size:13.5px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;"></b>
      <button class="seg-btn iso" id="d-isolate" title="View & isolate this node's links in Neural Graph">Graph</button>
      <button class="icon-btn" id="d-close" style="width:28px;height:28px;" title="Close Inspector (keeps graph focus)">✕</button>
    </div>
    <div class="drawer-body" id="d-body"></div>
  </aside>
</div>

<div id="lightbox">
  <div class="lb-inner">
    <div class="lb-head">
      <b id="lb-title"></b>
      <button class="icon-btn" id="lb-close" title="Close (Esc)">✕</button>
    </div>
    <img id="lb-img" alt="Full height capture" />
  </div>
</div>

<script>
const UI_MAP_DATA = __UI_MAP_JSON__;

(function() {
  const data = UI_MAP_DATA;
  const c = data.counts || {};
  document.getElementById('repo-title').textContent = (data.repo_name || 'App') + ' UI Map';
  document.getElementById('kpis').innerHTML =
    `<span><b>${c.screens || 0}</b> screens</span>` +
    `<span><b>${c.overlays || 0}</b> popups</span>` +
    `<span><b>${c.components || 0}</b> comps</span>` +
    `<span><b>${c.captures || 0}</b> PNGs</span>`;

  const nodeById = new Map();
  const outEdges = new Map();
  const inEdges = new Map();
  (data.nodes || []).forEach(n => {
    nodeById.set(n.id, n);
    outEdges.set(n.id, []);
    inEdges.set(n.id, []);
  });
  (data.edges || []).forEach(e => {
    if (outEdges.has(e.source)) outEdges.get(e.source).push(e);
    if (inEdges.has(e.target)) inEdges.get(e.target).push(e);
  });

  function totalEdgeCount(id) {
    return (outEdges.get(id) || []).length + (inEdges.get(id) || []).length;
  }

  // Sort nodes so real captured screens & well-connected nodes appear first!
  const sortedNodes = [...(data.nodes || [])].sort((a, b) => {
    const aCap = (a.captures && a.captures.length) ? 1 : 0;
    const bCap = (b.captures && b.captures.length) ? 1 : 0;
    if (bCap !== aCap) return bCap - aCap;
    const aL = totalEdgeCount(a.id), bL = totalEdgeCount(b.id);
    if (bL !== aL) return bL - aL;
    return (a.name || '').localeCompare(b.name || '');
  });

  const hasAnyCaptures = (c.captures || 0) > 0;
  const state = {
    view: (sortedNodes.length > 40 || hasAnyCaptures) ? 'GALLERY' : 'GRAPH',
    kind: 'SCREEN',
    onlyPng: false,
    onlyLinked: false,
    onlyGaps: false,
    onlyUpdated: false,
    search: '',
    mode: (data.active_modes && data.active_modes[0]) || 'light_ltr',
    showNav: true,
    showOv: true,
    showComp: false,
    showUnlinked: sortedNodes.length <= 40,
    isolate: false,
    isolateDepth: 1,
    selectedId: null,
    drawerOpen: false,
    history: [],
    searchCursor: 0,
    searchResults: [],
    nodeStateChoice: {},
    galleryLimit: 60,
    sidebarLimit: 120,
    scale: 0.9,
    tx: 40,
    ty: 36,
  };

  function friendlyModeLabel(m) {
    const map = { light_ltr: 'Light', dark_ltr: 'Dark', light_rtl: 'AR Light', dark_rtl: 'AR Dark', compact_360: '360dp', font_135: '1.35x' };
    return map[m] || m.replace(/_/g, ' ').toUpperCase();
  }

  const modeGroup = document.getElementById('mode-group');
  const modes = (data.active_modes && data.active_modes.length) ? data.active_modes : ['light_ltr', 'dark_ltr'];
  modes.forEach(m => {
    const b = document.createElement('button');
    b.className = 'seg-btn' + (m === state.mode ? ' active' : '');
    b.textContent = friendlyModeLabel(m);
    b.onclick = () => {
      state.mode = m;
      modeGroup.querySelectorAll('.seg-btn').forEach(x => x.classList.toggle('active', x === b));
      renderAll();
      if (state.selectedId) openDrawer(state.selectedId);
    };
    modeGroup.appendChild(b);
  });

  function getNeighborhood(rootId, depth) {
    const visited = new Set([rootId]);
    let frontier = [rootId];
    for (let d = 0; d < depth; d++) {
      const next = [];
      frontier.forEach(uid => {
        (outEdges.get(uid) || []).forEach(e => {
          if (!visited.has(e.target) && nodeById.has(e.target)) { visited.add(e.target); next.push(e.target); }
        });
        (inEdges.get(uid) || []).forEach(e => {
          if (!visited.has(e.source) && nodeById.has(e.source)) { visited.add(e.source); next.push(e.source); }
        });
      });
      frontier = next;
      if (!frontier.length) break;
    }
    return visited;
  }

  function linkSummaryText(nodeId) {
    const oe = outEdges.get(nodeId) || [];
    const ie = inEdges.get(nodeId) || [];
    const navOut = oe.filter(e => e.kind === 'NAVIGATES_TO').length;
    const navIn = ie.filter(e => e.kind === 'NAVIGATES_TO').length;
    const ovOut = oe.filter(e => e.kind === 'OPENS_OVERLAY').length;
    const cpOut = oe.filter(e => e.kind === 'USES_COMPONENT').length;
    const usedBy = ie.filter(e => e.kind === 'USES_COMPONENT' || e.kind === 'OPENS_OVERLAY').length;
    const parts = [];
    if (navIn) parts.push(`←${navIn}`);
    if (navOut) parts.push(`→${navOut}`);
    if (ovOut) parts.push(`${ovOut} pop`);
    if (cpOut) parts.push(`${cpOut} cmp`);
    if (usedBy) parts.push(`in ${usedBy}`);
    return parts.join(' · ') || '0 links';
  }

  function linkTooltipText(nodeId) {
    const oe = outEdges.get(nodeId) || [];
    const ie = inEdges.get(nodeId) || [];
    const navIn = ie.filter(e => e.kind === 'NAVIGATES_TO').length;
    const navOut = oe.filter(e => e.kind === 'NAVIGATES_TO').length;
    const ovOut = oe.filter(e => e.kind === 'OPENS_OVERLAY').length;
    const cpOut = oe.filter(e => e.kind === 'USES_COMPONENT').length;
    const usedBy = ie.filter(e => e.kind === 'USES_COMPONENT' || e.kind === 'OPENS_OVERLAY').length;
    return `Incoming nav: ${navIn} | Outgoing nav: ${navOut} | Opens popups: ${ovOut} | Uses components: ${cpOut} | Used/opened by: ${usedBy}`;
  }

  function pickCapture(node) {
    const caps = node.captures || [];
    if (!caps.length) return null;
    const wantedState = (state.nodeStateChoice[node.id] || (node.states && node.states[0]) || 'Default').toLowerCase();
    const wantedMode = state.mode.toLowerCase();
    const exactBoth = caps.find(c => (c.state || '').toLowerCase() === wantedState && (c.mode || '').toLowerCase() === wantedMode);
    if (exactBoth) return { ...exactBoth, _modeFallback: false };
    const exactMode = caps.find(c => (c.mode || '').toLowerCase() === wantedMode);
    if (exactMode) return { ...exactMode, _modeFallback: false };
    const fallback = caps.find(c => (c.state || '').toLowerCase() === wantedState) || caps[0];
    return { ...fallback, _modeFallback: (fallback.mode || '').toLowerCase() !== wantedMode };
  }

  function scoreSearchNode(node, q) {
    const ql = q.toLowerCase();
    const nl = (node.name || '').toLowerCase();
    if (nl === ql) return 1000;
    if (nl.startsWith(ql)) return 800;
    if (nl.includes(ql)) return 600;
    const rl = (node.route || '').toLowerCase();
    if (rl && rl.includes(ql)) return 450;
    const xl = (node.xml_layout || '').toLowerCase();
    if (xl && xl.includes(ql)) return 440;
    const vms = (node.view_models || []).join(' ').toLowerCase();
    if (vms && vms.includes(ql)) return 350;
    const fl = ((node.module || '') + ' ' + (node.file_path || '')).toLowerCase();
    if (fl.includes(ql)) return 250;
    return 0;
  }

  function rankedSearch(query, limit = 18) {
    if (!query) return [];
    const hits = [];
    sortedNodes.forEach(n => {
      const sc = scoreSearchNode(n, query);
      if (sc > 0) hits.push({ node: n, score: sc });
    });
    hits.sort((a, b) => (b.score - a.score) || a.node.name.localeCompare(b.node.name));
    return hits.slice(0, limit).map(h => h.node);
  }

  function matchesFilter(node) {
    if (state.search && !state.isolate) {
      if (scoreSearchNode(node, state.search) <= 0) return false;
    }
    if (state.kind !== 'ALL' && node.kind !== state.kind) return false;
    if (state.onlyPng && !(node.captures && node.captures.length)) return false;
    if (state.onlyLinked && totalEdgeCount(node.id) === 0) return false;
    if (state.onlyUpdated && (!node.change_kind || node.change_kind === 'UNCHANGED')) return false;
    if (state.onlyGaps && !((node.gaps && node.gaps.length) || (node.bounds_issues && node.bounds_issues.length))) return false;
    return true;
  }

  // Deterministic layouts for Neural Graph
  const basePositions = new Map();
  function computeLayout() {
    const screens = sortedNodes.filter(n => n.kind === 'SCREEN');
    const overlays = sortedNodes.filter(n => n.kind === 'OVERLAY');
    const comps = sortedNodes.filter(n => n.kind === 'COMPONENT');
    const cols = Math.max(2, Math.min(6, Math.ceil(Math.sqrt(Math.max(1, screens.length)))));
    const colW = 290, rowH = 400;
    screens.forEach((sc, idx) => {
      basePositions.set(sc.id, { x: 40 + (idx % cols) * colW, y: 40 + Math.floor(idx / cols) * rowH, w: 224, h: 340 });
    });
    const parentOffsets = new Map();
    let orphanOvIdx = 0;
    overlays.forEach(ov => {
      const parentEdge = (inEdges.get(ov.id) || []).find(e => e.kind === 'OPENS_OVERLAY');
      const pid = ov.parent_screen_id || (parentEdge ? parentEdge.source : '');
      const ppos = basePositions.get(pid);
      if (ppos) {
        const k = parentOffsets.get(pid) || 0;
        parentOffsets.set(pid, k + 1);
        basePositions.set(ov.id, { x: ppos.x + 240 + (k % 2) * 210, y: ppos.y + Math.floor(k / 2) * 230, w: 198, h: 215 });
      } else {
        const baseY = 40 + Math.ceil(screens.length / cols) * rowH + 30;
        basePositions.set(ov.id, { x: 40 + (orphanOvIdx % 6) * 220, y: baseY + Math.floor(orphanOvIdx / 6) * 235, w: 198, h: 215 });
        orphanOvIdx++;
      }
    });
    let maxY = 420;
    basePositions.forEach(p => { if (p.y + p.h > maxY) maxY = p.y + p.h; });
    const compStartY = maxY + 80;
    const compCols = Math.max(4, cols + 2);
    comps.forEach((cp, idx) => {
      basePositions.set(cp.id, { x: 40 + (idx % compCols) * 210, y: compStartY + Math.floor(idx / compCols) * 205, w: 186, h: 175 });
    });
  }
  computeLayout();

  function computeIsolatedPositions(rootId, hood) {
    const map = new Map();
    const root = nodeById.get(rootId);
    if (!root) return map;
    const dims = n => n.kind === 'SCREEN' ? { w: 224, h: 332 } : (n.kind === 'OVERLAY' ? { w: 198, h: 215 } : { w: 186, h: 175 });
    const leftIds = [], rightIds = [], bottomIds = [], extraIds = [];
    const seen = new Set([rootId]);
    (inEdges.get(rootId) || []).forEach(e => {
      if (!seen.has(e.source) && hood.has(e.source)) { seen.add(e.source); leftIds.push(e.source); }
    });
    (outEdges.get(rootId) || []).forEach(e => {
      if (seen.has(e.target) || !hood.has(e.target)) return;
      seen.add(e.target);
      if (e.kind === 'USES_COMPONENT') bottomIds.push(e.target);
      else rightIds.push(e.target);
    });
    hood.forEach(id => { if (!seen.has(id)) { seen.add(id); extraIds.push(id); } });

    const placeCluster = (ids, startX, startY, maxCols, gapX, gapY) => {
      if (!ids.length) return { w: 0, h: 0 };
      const cols = Math.min(maxCols, Math.max(1, Math.ceil(Math.sqrt(ids.length))));
      const colW = Math.max(...ids.map(id => dims(nodeById.get(id)).w)) + gapX;
      const rowH = Math.max(...ids.map(id => dims(nodeById.get(id)).h)) + gapY;
      ids.forEach((id, i) => {
        const d = dims(nodeById.get(id));
        map.set(id, { x: startX + (i % cols) * colW, y: startY + Math.floor(i / cols) * rowH, ...d });
      });
      return { w: cols * colW - gapX, h: Math.ceil(ids.length / cols) * rowH - gapY };
    };

    const leftCols = leftIds.length > 3 ? 2 : 1;
    const rightCols = rightIds.length > 3 ? 2 : 1;
    const leftBox = placeCluster(leftIds, 40, 40, leftCols, 32, 26);
    const centerX = leftBox.w > 0 ? 40 + leftBox.w + 130 : 40;
    const rDim = dims(root);
    const rightX = centerX + rDim.w + 130;
    const rightBox = placeCluster(rightIds, rightX, 40, rightCols, 32, 26);

    const maxSideH = Math.max(leftBox.h, rightBox.h, rDim.h);
    const centerY = 40 + Math.max(0, Math.floor((maxSideH - rDim.h) / 2));
    map.set(rootId, { x: centerX, y: centerY, ...rDim });

    let nextY = 40 + maxSideH + 74;
    if (bottomIds.length) {
      const botCols = Math.min(5, Math.max(3, Math.ceil(Math.sqrt(bottomIds.length))));
      const botBox = placeCluster(bottomIds, 40, nextY, botCols, 24, 24);
      nextY += botBox.h + 56;
    }
    if (extraIds.length) {
      placeCluster(extraIds, 40, nextY, 5, 28, 28);
    }
    return map;
  }

  let activePositions = basePositions;
  const stage = document.getElementById('stage');
  const nodesLayer = document.getElementById('nodes-layer');
  const edgesSvg = document.getElementById('edges-svg');
  const galleryView = document.getElementById('gallery-view');
  const graphView = document.getElementById('graph-view');

  function applyTransform() {
    stage.style.transform = `translate(${state.tx}px, ${state.ty}px) scale(${state.scale})`;
    document.getElementById('zoom-pct').textContent = Math.round(state.scale * 100) + '%';
  }

  function escHtml(s) { return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
  function escAttr(s) { return escHtml(s).replace(/'/g, '&#39;'); }

  function renderSidebar(filtered) {
    const sbList = document.getElementById('sb-list');
    const slice = filtered.slice(0, state.sidebarLimit);
    if (!slice.length) {
      sbList.innerHTML = `<div class="sr-empty">No matching items.<br/>Try clearing filters or switching tabs.</div>`;
      return;
    }
    const frag = document.createDocumentFragment();
    slice.forEach(node => {
      const cap = pickCapture(node);
      const el = document.createElement('div');
      el.className = 'sb-item' + (state.selectedId === node.id ? ' selected' : '');
      const thumb = (cap && cap.png_rel)
        ? `<img loading="lazy" src="${escAttr(cap.png_rel)}" alt="" />`
        : `<span class="sb-dot ${node.kind}"></span>`;
      const fw = node.ui_framework === 'xml' ? `<span class="badge fw">XML</span>` : (node.ui_framework === 'hybrid' ? `<span class="badge fw">HYB</span>` : '');
      el.innerHTML = `
        <div class="sb-thumb">${thumb}</div>
        <div class="sb-info">
          <div class="sb-name" title="${escAttr(node.name)}">${escHtml(node.name)}</div>
          <div class="sb-meta" title="${escAttr(linkTooltipText(node.id))}">${fw}<span>${escHtml(linkSummaryText(node.id))}</span></div>
        </div>`;
      el.onclick = () => selectNode(node.id, { isolate: state.view === 'GRAPH', fit: state.view === 'GRAPH' });
      frag.appendChild(el);
    });
    if (filtered.length > state.sidebarLimit) {
      const more = document.createElement('button');
      more.className = 'sb-more';
      more.textContent = `Show more (${filtered.length - state.sidebarLimit} remaining)`;
      more.onclick = () => { state.sidebarLimit += 120; renderSidebar(filtered); };
      frag.appendChild(more);
    }
    sbList.innerHTML = '';
    sbList.appendChild(frag);
  }

  function renderGallery(filtered) {
    const labels = { SCREEN: 'Screens', OVERLAY: 'Popups & Sheets', COMPONENT: 'Reusable Components', ALL: 'All UI Nodes' };
    document.getElementById('gal-heading').textContent = labels[state.kind] || 'UI Map';
    const pngCount = filtered.filter(n => n.captures && n.captures.length).length;
    document.getElementById('gal-count').textContent = `${filtered.length} shown · ${pngCount} with PNG`;

    const grid = document.getElementById('gal-grid');
    const slice = filtered.slice(0, state.galleryLimit);
    if (!slice.length) {
      grid.innerHTML = `<div class="sr-empty" style="grid-column:1/-1;padding:48px 16px;">No items match the current filters.</div>`;
      document.getElementById('gal-more-wrap').style.display = 'none';
      return;
    }
    const frag = document.createDocumentFragment();
    slice.forEach(node => {
      const cap = pickCapture(node);
      const card = document.createElement('article');
      card.className = `g-card kind-${node.kind}` + (state.selectedId === node.id ? ' selected' : '');

      let badges = '';
      if (node.ui_framework === 'xml') badges += `<span class="badge fw">XML</span>`;
      else if (node.ui_framework === 'hybrid') badges += `<span class="badge fw">HYB</span>`;
      if (node.change_kind && node.change_kind !== 'UNCHANGED') badges += `<span class="badge upd">UPD</span>`;
      if (node.gaps && node.gaps.length) badges += `<span class="badge gap">GAP</span>`;

      let shotHtml = '';
      let dimFoot = node.module;
      if (cap && cap.png_rel) {
        if (cap.width_px && cap.height_px) {
          dimFoot = `${cap.width_px}×${cap.height_px}` + (cap.scroll_pages > 1 ? ` · ${cap.scroll_pages}p` : '');
        }
        const fbTag = cap._modeFallback ? `<span class="fallback-tag" title="No ${escAttr(friendlyModeLabel(state.mode))} capture yet — showing ${escAttr(friendlyModeLabel(cap.mode || 'light_ltr'))}">Fallback: ${escHtml(friendlyModeLabel(cap.mode || 'light_ltr'))}</span>` : '';
        shotHtml = `<img loading="lazy" src="${escAttr(cap.png_rel)}" alt="${escAttr(node.name)}" />${fbTag}`;
      } else {
        shotHtml = `<div class="g-empty"><div class="g-empty-icon">📱</div>No PNG yet<br/><span style="opacity:.75;">${escHtml(node.xml_layout || node.route || node.module)}</span></div>`;
      }

      const activeState = state.nodeStateChoice[node.id] || (node.states && node.states[0]) || 'Default';
      const statesHtml = (node.states || ['Default']).slice(0, 4).map(st =>
        `<span class="st-pill${st === activeState ? ' active' : ''}" data-st="${escAttr(st)}">${escHtml(st)}</span>`
      ).join('');
      const ec = totalEdgeCount(node.id);
      const gapTip = (node.gaps && node.gaps.length) ? node.gaps.map(g => g.detail || g.code).join(' | ') : '';
      if (gapTip) badges = badges.replace('class="badge gap">GAP', `class="badge gap" title="${escAttr(gapTip)}">GAP`);

      card.innerHTML = `
        <div class="g-head">
          <span class="kind-tag ${node.kind}">${node.kind === 'OVERLAY' ? 'POPUP' : (node.kind === 'COMPONENT' ? 'COMP' : 'SCREEN')}</span>
          <span class="g-title" title="${escAttr(node.name)}">${escHtml(node.name)}</span>
          ${badges}
        </div>
        <div class="g-frame">${shotHtml}</div>
        <div class="g-foot">
          <div class="state-tabs">${statesHtml}</div>
          <div class="g-actions">
            <span style="font-size:10.5px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-variant-numeric:tabular-nums;" title="${escAttr(node.file_path)}">${escHtml(dimFoot)}</span>
            <button class="link-cta" data-graph-id="${escAttr(node.id)}" title="${escAttr(linkTooltipText(node.id))}">Links (${ec}) →</button>
          </div>
        </div>`;

      card.querySelectorAll('.st-pill').forEach(pill => {
        pill.onclick = ev => {
          ev.stopPropagation();
          state.nodeStateChoice[node.id] = pill.dataset.st;
          renderAll();
          if (state.selectedId === node.id) openDrawer(node.id);
        };
      });
      card.querySelector('[data-graph-id]').onclick = ev => {
        ev.stopPropagation();
        switchView('GRAPH');
        selectNode(node.id, { isolate: true, fit: true });
      };
      card.onclick = () => selectNode(node.id, { isolate: false, fit: false });
      frag.appendChild(card);
    });
    grid.innerHTML = '';
    grid.appendChild(frag);

    const moreWrap = document.getElementById('gal-more-wrap');
    if (filtered.length > state.galleryLimit) {
      moreWrap.style.display = 'flex';
      document.getElementById('gal-more-btn').textContent = `Load more (${filtered.length - state.galleryLimit} remaining)`;
    } else {
      moreWrap.style.display = 'none';
    }
  }

  function updateIsolateUI() {
    const isoOn = Boolean(state.isolate && state.selectedId);
    document.getElementById('toggle-isolate').classList.toggle('active', isoOn);
    document.getElementById('d-isolate').classList.toggle('active', isoOn && state.view === 'GRAPH');
    document.getElementById('d-isolate').textContent = (isoOn && state.view === 'GRAPH') ? 'Full Map' : 'Graph';
    const banner = document.getElementById('focus-banner');
    banner.classList.toggle('open', isoOn);
    if (isoOn) {
      const n = nodeById.get(state.selectedId);
      const hood = getNeighborhood(state.selectedId, state.isolateDepth);
      document.getElementById('focus-label').textContent =
        `${n ? n.name : state.selectedId} (${hood.size - 1} linked)`;
      document.getElementById('depth-1').classList.toggle('active', state.isolateDepth === 1);
      document.getElementById('depth-2').classList.toggle('active', state.isolateDepth === 2);
    }
  }

  function renderGraph(filtered) {
    const visibleIds = new Set();
    const isoOn = Boolean(state.isolate && state.selectedId && nodeById.has(state.selectedId));
    document.getElementById('toggle-unlinked').classList.toggle('active', state.showUnlinked);
    if (isoOn) {
      const hood = getNeighborhood(state.selectedId, state.isolateDepth);
      hood.forEach(id => visibleIds.add(id));
      activePositions = computeIsolatedPositions(state.selectedId, hood);
    } else {
      activePositions = basePositions;
      const graphCandidates = filtered.filter(n => state.showUnlinked || totalEdgeCount(n.id) > 0 || n.id === state.selectedId);
      const picked = graphCandidates.length ? graphCandidates : filtered;
      picked.forEach(n => visibleIds.add(n.id));
      if (state.selectedId && visibleIds.has(state.selectedId)) {
        getNeighborhood(state.selectedId, 1).forEach(id => visibleIds.add(id));
      }
    }
    updateIsolateUI();

    const connectedToSelected = new Set();
    if (state.selectedId) {
      getNeighborhood(state.selectedId, isoOn ? state.isolateDepth : 1).forEach(id => connectedToSelected.add(id));
    }

    let svgInner = `<defs>
      <marker id="arr-nav" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#38bdf8"/></marker>
      <marker id="arr-ov" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#a78bfa"/></marker>
      <marker id="arr-cp" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto"><path d="M 0 0 L 10 5 L 0 10 z" fill="#2dd4bf"/></marker>
    </defs>`;

    data.edges.forEach(e => {
      if (e.kind === 'NAVIGATES_TO' && !state.showNav && !isoOn) return;
      if (e.kind === 'OPENS_OVERLAY' && !state.showOv && !isoOn) return;
      if (e.kind === 'USES_COMPONENT' && !state.showComp && !isoOn && state.selectedId !== e.source && state.selectedId !== e.target) return;
      if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) return;
      const p1 = activePositions.get(e.source), p2 = activePositions.get(e.target);
      if (!p1 || !p2) return;
      const x1 = p1.x + p1.w / 2, y1 = p1.y + p1.h / 2;
      const x2 = p2.x + p2.w / 2, y2 = p2.y + p2.h / 2;
      const dx = (x2 - x1) * 0.45;
      const d = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
      const isHl = state.selectedId && (e.source === state.selectedId || e.target === state.selectedId);
      const isDim = state.selectedId && !isHl && !isoOn;
      const marker = e.kind === 'NAVIGATES_TO' ? 'url(#arr-nav)' : (e.kind === 'OPENS_OVERLAY' ? 'url(#arr-ov)' : 'url(#arr-cp)');
      svgInner += `<path class="edge-path ${e.kind}${isHl ? ' hl' : ''}${isDim ? ' dim' : ''}" d="${d}" marker-end="${marker}" />`;
      if (isHl && state.scale >= 0.48 && (e.trigger || e.route)) {
        const rawLbl = String(e.trigger || e.route);
        const shortLbl = rawLbl.length > 22 ? rawLbl.slice(0, 20) + '…' : rawLbl;
        const mx = (x1 + x2) / 2, my = (y1 + y2) / 2 - 6;
        svgInner += `<text class="edge-label" x="${mx}" y="${my}" text-anchor="middle">${escHtml(shortLbl)}</text>`;
      }
    });
    edgesSvg.innerHTML = svgInner;

    const frag = document.createDocumentFragment();
    sortedNodes.forEach(node => {
      if (!visibleIds.has(node.id)) return;
      const pos = activePositions.get(node.id);
      if (!pos) return;
      const cap = pickCapture(node);
      const card = document.createElement('div');
      const isSel = state.selectedId === node.id;
      const isDim = state.selectedId && !connectedToSelected.has(node.id);
      card.className = `node-card kind-${node.kind}${isSel ? ' selected' : ''}${isDim ? ' dim' : ''}`;
      card.style.left = pos.x + 'px';
      card.style.top = pos.y + 'px';

      let badges = '';
      if (node.ui_framework === 'xml') badges += `<span class="badge fw">XML</span>`;
      else if (node.ui_framework === 'hybrid') badges += `<span class="badge fw">HYB</span>`;
      if (node.change_kind && node.change_kind !== 'UNCHANGED') badges += `<span class="badge upd">UPD</span>`;
      if (node.gaps && node.gaps.length) badges += `<span class="badge gap">GAP</span>`;

      let shotHtml = '';
      if (cap && cap.png_rel) {
        shotHtml = `<img loading="lazy" src="${escAttr(cap.png_rel)}" alt="${escAttr(node.name)}" />`;
      } else {
        shotHtml = `<div class="phone-empty">No PNG yet<br/><code>${escHtml(node.xml_layout || node.route || node.module)}</code></div>`;
      }

      const activeState = state.nodeStateChoice[node.id] || (node.states && node.states[0]) || 'Default';
      const statesHtml = (node.states || ['Default']).slice(0, 3).map(st =>
        `<span class="st-pill${st === activeState ? ' active' : ''}" data-st="${escAttr(st)}">${escHtml(st)}</span>`
      ).join('');

      card.innerHTML = `
        <div class="card-head">
          <span class="kind-tag ${node.kind}">${node.kind === 'OVERLAY' ? 'POPUP' : (node.kind === 'COMPONENT' ? 'COMP' : 'SCREEN')}</span>
          <span class="card-title" title="${escAttr(node.name)}">${escHtml(node.name)}</span>
          ${badges}
        </div>
        <div class="phone-frame">${shotHtml}</div>
        <div class="card-foot">
          <div class="state-tabs">${statesHtml}</div>
          <div class="meta-row"><span>${escHtml(node.module)}</span><span>${escHtml(linkSummaryText(node.id))}</span></div>
        </div>`;

      card.querySelectorAll('.st-pill').forEach(pill => {
        pill.onclick = ev => {
          ev.stopPropagation();
          state.nodeStateChoice[node.id] = pill.dataset.st;
          renderAll();
          if (state.selectedId === node.id) openDrawer(node.id);
        };
      });
      card.onclick = () => selectNode(node.id, { isolate: state.isolate, fit: state.isolate });
      frag.appendChild(card);
    });
    nodesLayer.innerHTML = '';
    nodesLayer.appendChild(frag);
  }

  function renderAll() {
    const filtered = sortedNodes.filter(matchesFilter);
    renderSidebar(filtered);
    galleryView.classList.toggle('hidden', state.view !== 'GALLERY');
    graphView.classList.toggle('hidden', state.view !== 'GRAPH');
    document.querySelectorAll('#view-switch .seg-btn').forEach(b => b.classList.toggle('active', b.dataset.view === state.view));
    if (state.view === 'GALLERY') {
      renderGallery(filtered);
      updateIsolateUI();
    } else {
      renderGraph(filtered);
    }
  }

  function openLightbox(src, title) {
    document.getElementById('lb-img').src = src;
    document.getElementById('lb-title').textContent = title;
    document.getElementById('lightbox').classList.add('open');
  }

  function openDrawer(nodeId) {
    const node = nodeById.get(nodeId);
    if (!node) return;
    state.drawerOpen = true;
    document.getElementById('drawer').classList.add('open');
    const dk = document.getElementById('d-kind');
    dk.className = 'kind-tag ' + node.kind;
    dk.textContent = node.kind === 'OVERLAY' ? 'POPUP' : node.kind;
    const dfw = document.getElementById('d-fw');
    if (node.ui_framework && node.ui_framework !== 'compose') {
      dfw.style.display = 'inline-block';
      dfw.textContent = node.ui_framework.toUpperCase();
    } else {
      dfw.style.display = 'none';
    }
    document.getElementById('d-title').textContent = node.name;
    document.getElementById('btn-back').style.display = state.history.length > 0 ? 'inline-flex' : 'none';
    updateIsolateUI();

    const cap = pickCapture(node);
    const oe = outEdges.get(nodeId) || [];
    const ie = inEdges.get(nodeId) || [];
    const outNav = oe.filter(e => e.kind === 'NAVIGATES_TO');
    const inNav = ie.filter(e => e.kind === 'NAVIGATES_TO');
    const ovs = oe.filter(e => e.kind === 'OPENS_OVERLAY');
    const comps = oe.filter(e => e.kind === 'USES_COMPONENT');
    const users = ie.filter(e => e.kind === 'USES_COMPONENT' || e.kind === 'OPENS_OVERLAY');
    const totalLinks = outNav.length + inNav.length + ovs.length + comps.length + users.length;

    const codeLoc = `${node.file_path}:${node.line || 1}`;
    let html = `
      <div class="path-bar">
        <span class="code-path">${escHtml(codeLoc)}${node.xml_layout ? ' · @layout/' + escHtml(node.xml_layout) : ''}${node.route ? ' · ' + escHtml(node.route) : ''}</span>
        <button class="copy-btn" id="copy-path-btn">Copy</button>
      </div>
      <div style="display:flex;gap:8px;align-items:center;font-size:11.5px;color:var(--muted);">
        <span><b style="color:var(--text);">${totalLinks}</b> ${totalLinks === 1 ? 'link' : 'links'}</span><span>·</span><span>${escHtml(linkSummaryText(nodeId))}</span>
      </div>`;

    if (node.states && node.states.length > 1) {
      const activeSt = state.nodeStateChoice[node.id] || node.states[0];
      html += `<div><p class="sec-title">Switch State</p><div class="state-tabs">` +
        node.states.map(s => `<button class="st-pill${s === activeSt ? ' active' : ''}" data-dst="${escAttr(s)}">${escHtml(s)}</button>`).join('') +
        `</div></div>`;
    }

    if (cap && cap.png_rel) {
      const capLabel = `${cap.state || 'Default'} · ${friendlyModeLabel(cap.mode || state.mode)} · ${cap.width_px || '?'}×${cap.height_px || '?'}` + (cap._modeFallback ? ` (Fallback from ${friendlyModeLabel(state.mode)})` : '');
      html += `<div>
        <div class="sec-title">
          <span>Full-Height Preview (${escHtml(capLabel)})</span>
          <span style="display:flex;gap:6px;">
            <button class="copy-btn" id="btn-expand-png">Expand</button>
            <a class="copy-btn" style="text-decoration:none;" href="${escAttr(cap.png_rel)}" target="_blank" rel="noopener">Open</a>
          </span>
        </div>
        <div class="phone-bezel" id="bezel-zoom"><img src="${escAttr(cap.png_rel)}" alt="${escAttr(node.name)}" /></div>
      </div>`;
    } else {
      html += `<div class="issue-box">No screenshot captured yet for this node. Run <code>python .agents/harness.py ui-map sync</code> to render full-height PNGs.</div>`;
    }

    html += renderJumpSection('Incoming Navigation (From)', inNav.map(e => ({ id: e.source, label: (nodeById.get(e.source)?.name || e.source) + (e.trigger ? ' · ' + e.trigger : '') })));
    html += renderJumpSection('Outgoing Navigation (To)', outNav.map(e => ({ id: e.target, label: (nodeById.get(e.target)?.name || e.target) + (e.trigger ? ' · ' + e.trigger : '') })));
    html += renderJumpSection('Opens Popups / Sheets', ovs.map(e => ({ id: e.target, label: (nodeById.get(e.target)?.name || e.target) + (e.trigger ? ' [' + e.trigger + ']' : '') })));
    html += renderJumpSection('Uses Components', comps.map(e => ({ id: e.target, label: (nodeById.get(e.target)?.name || e.target) })));
    html += renderJumpSection('Used / Opened By (Blast Radius)', users.map(e => ({ id: e.source, label: (nodeById.get(e.source)?.name || e.source) })));

    if (node.bounds_issues && node.bounds_issues.length) {
      html += `<div><p class="sec-title">Bounds / RTL Warnings</p><div class="issue-box">` +
        node.bounds_issues.map(i => `<div>• <b>${escHtml(i.code)}</b>: ${escHtml(i.detail)}</div>`).join('') + `</div></div>`;
    }
    if (node.gaps && node.gaps.length) {
      html += `<div><p class="sec-title">Coverage Gaps</p><div class="issue-box">` +
        node.gaps.map(g => `<div>• <b>${escHtml(g.code)}</b>: ${escHtml(g.detail)}</div>`).join('') + `</div></div>`;
    }
    if (node.capture_errors && node.capture_errors.length) {
      html += `<div><p class="sec-title">Capture Diagnostics</p><div class="issue-box">` +
        node.capture_errors.map(ce => `<div>• <b>${escHtml(ce.mode || 'mode')}</b>: ${escHtml(ce.error || '')}</div>`).join('') + `</div></div>`;
    }

    const body = document.getElementById('d-body');
    body.innerHTML = html;
    const copyBtn = document.getElementById('copy-path-btn');
    if (copyBtn) {
      copyBtn.onclick = () => {
        if (navigator.clipboard) navigator.clipboard.writeText(codeLoc).catch(() => {});
        copyBtn.textContent = 'Copied!';
        setTimeout(() => { copyBtn.textContent = 'Copy'; }, 1200);
      };
    }
    if (cap && cap.png_rel) {
      const expand = () => openLightbox(cap.png_rel, `${node.name} — ${friendlyModeLabel(cap.mode || state.mode)}`);
      const eb = document.getElementById('btn-expand-png');
      const bz = document.getElementById('bezel-zoom');
      if (eb) eb.onclick = expand;
      if (bz) bz.onclick = expand;
    }
    body.querySelectorAll('[data-dst]').forEach(btn => {
      btn.onclick = () => {
        state.nodeStateChoice[node.id] = btn.dataset.dst;
        renderAll();
        openDrawer(node.id);
      };
    });
    body.querySelectorAll('button.jump-chip[data-id]').forEach(ch => {
      ch.onclick = () => selectNode(ch.dataset.id, { isolate: state.view === 'GRAPH', fit: state.view === 'GRAPH' });
    });
  }

  function renderJumpSection(title, items) {
    if (!items || !items.length) return '';
    return `<div><p class="sec-title"><span>${title}</span><span>${items.length}</span></p><div class="link-list">` +
      items.map(it => `<button class="jump-chip" data-id="${escAttr(it.id)}">${escHtml(it.label)}</button>`).join('') + `</div></div>`;
  }

  function switchView(nextView) {
    searchDropdown.classList.remove('open');
    state.view = nextView;
    renderAll();
    if (nextView === 'GRAPH') setTimeout(fitAll, 30);
  }

  function selectNode(id, opts = {}) {
    if (!nodeById.has(id)) return;
    if (state.selectedId && state.selectedId !== id && !opts.fromBack) {
      state.history.push(state.selectedId);
      if (state.history.length > 30) state.history.shift();
    }
    state.selectedId = id;
    if (opts.isolate !== undefined) state.isolate = Boolean(opts.isolate);
    renderAll();
    openDrawer(id);
    if (state.view === 'GRAPH') {
      setTimeout(() => {
        if (opts.fit || state.isolate) {
          fitAll();
        } else {
          const p = activePositions.get(id);
          if (p) {
            state.tx = graphView.clientWidth / 2 - (p.x + p.w / 2) * state.scale;
            state.ty = graphView.clientHeight / 2 - (p.y + p.h / 2) * state.scale;
            applyTransform();
          }
        }
      }, 220);
    }
  }

  function focusNode(id) {
    switchView('GRAPH');
    selectNode(id, { isolate: true, fit: true });
  }

  function fitAll() {
    const vp = graphView;
    let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
    const isoOn = Boolean(state.isolate && state.selectedId);
    const padTop = isoOn ? 68 : 24;
    const dockEl = document.querySelector('.graph-dock');
    const padBot = (dockEl ? dockEl.offsetHeight : 60) + 28;
    const padSide = 32;
    const availW = Math.max(280, vp.clientWidth - padSide * 2);
    const availH = Math.max(240, vp.clientHeight - padTop - padBot);
    activePositions.forEach((p, id) => {
      const n = nodeById.get(id);
      if (!n) return;
      if (!isoOn && !(matchesFilter(n) && (state.showUnlinked || totalEdgeCount(n.id) > 0 || n.id === state.selectedId))) return;
      minX = Math.min(minX, p.x); minY = Math.min(minY, p.y);
      maxX = Math.max(maxX, p.x + p.w); maxY = Math.max(maxY, p.y + p.h);
    });
    if (!isFinite(minX)) return;
    const bw = Math.max(180, maxX - minX), bh = Math.max(180, maxY - minY);
    state.scale = Math.max(0.22, Math.min(1.05, Math.min(availW / bw, availH / bh)));
    state.tx = padSide + (availW - bw * state.scale) / 2 - minX * state.scale;
    state.ty = padTop + (availH - bh * state.scale) / 2 - minY * state.scale;
    applyTransform();
  }

  // Search autocomplete dropdown
  const searchInput = document.getElementById('search');
  const searchDropdown = document.getElementById('search-dropdown');

  function renderSearchDropdown() {
    const q = searchInput.value.trim();
    if (!q) { searchDropdown.classList.remove('open'); state.searchResults = []; return; }
    const results = rankedSearch(q, 20);
    state.searchResults = results;
    state.searchCursor = Math.min(state.searchCursor, Math.max(0, results.length - 1));
    if (!results.length) {
      searchDropdown.innerHTML = `<div class="sr-empty">No match for "<b>${escHtml(q)}</b>"</div>`;
      searchDropdown.classList.add('open');
      return;
    }
    searchDropdown.innerHTML = results.map((n, idx) => `
      <div class="sr-item${idx === state.searchCursor ? ' active' : ''}" data-id="${escAttr(n.id)}">
        <span class="kind-tag ${n.kind}">${n.kind === 'OVERLAY' ? 'POPUP' : (n.kind === 'COMPONENT' ? 'COMP' : 'SCREEN')}</span>
        <div class="sr-main">
          <div class="sr-name">${escHtml(n.name)}</div>
          <div class="sr-sub">${escHtml(n.module)}${n.xml_layout ? ' · ' + escHtml(n.xml_layout) : ''}${n.route ? ' · ' + escHtml(n.route) : ''}</div>
        </div>
        <span class="sr-links">${escHtml(linkSummaryText(n.id))}</span>
      </div>`).join('');
    searchDropdown.classList.add('open');
    searchDropdown.querySelectorAll('.sr-item').forEach(el => {
      el.onmousedown = ev => { ev.preventDefault(); pickSearchResult(el.dataset.id); };
    });
  }

  function pickSearchResult(id) {
    searchDropdown.classList.remove('open');
    state.search = '';
    searchInput.value = '';
    focusNode(id);
  }

  // Pan & Zoom on Graph View
  let dragging = false, sx = 0, sy = 0;
  graphView.addEventListener('mousedown', e => {
    if (e.target.closest('.node-card') || e.target.closest('.dock-pill') || e.target.closest('.focus-banner')) return;
    dragging = true; sx = e.clientX - state.tx; sy = e.clientY - state.ty;
    graphView.classList.add('panning');
  });
  window.addEventListener('mousemove', e => {
    if (!dragging) return;
    state.tx = e.clientX - sx; state.ty = e.clientY - sy; applyTransform();
  });
  window.addEventListener('mouseup', () => { dragging = false; graphView.classList.remove('panning'); });
  graphView.addEventListener('wheel', e => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.1 : 0.9;
    const next = Math.max(0.16, Math.min(2.2, state.scale * factor));
    const rect = graphView.getBoundingClientRect();
    const mx = e.clientX - rect.left, my = e.clientY - rect.top;
    state.tx = mx - (mx - state.tx) * (next / state.scale);
    state.ty = my - (my - state.ty) * (next / state.scale);
    state.scale = next;
    applyTransform();
  }, { passive: false });

  // Event bindings
  document.getElementById('btn-sidebar').onclick = () => {
    document.body.classList.toggle('sidebar-collapsed');
    if (state.view === 'GRAPH') setTimeout(fitAll, 210);
  };
  document.getElementById('btn-theme').onclick = function() {
    const isLight = document.body.classList.toggle('theme-light');
    this.textContent = isLight ? '☾' : '☀';
  };
  document.querySelectorAll('#view-switch .seg-btn').forEach(b => {
    b.onclick = () => switchView(b.dataset.view);
  });
  document.getElementById('btn-updated').onclick = function() {
    state.onlyUpdated = !state.onlyUpdated;
    this.classList.toggle('active', state.onlyUpdated);
    state.galleryLimit = 60;
    renderAll();
  };
  document.querySelectorAll('#kind-tabs .sb-tab').forEach(tab => {
    tab.onclick = () => {
      state.kind = tab.dataset.kind;
      state.isolate = false;
      state.galleryLimit = 60;
      state.sidebarLimit = 120;
      document.querySelectorAll('#kind-tabs .sb-tab').forEach(x => x.classList.toggle('active', x === tab));
      renderAll();
      if (state.view === 'GRAPH') fitAll();
    };
  });
  document.getElementById('pill-png').onclick = function() {
    state.onlyPng = !state.onlyPng; this.classList.toggle('active', state.onlyPng); state.galleryLimit = 60; renderAll();
  };
  document.getElementById('pill-linked').onclick = function() {
    state.onlyLinked = !state.onlyLinked; this.classList.toggle('active', state.onlyLinked); state.galleryLimit = 60; renderAll();
  };
  document.getElementById('pill-gaps').onclick = function() {
    state.onlyGaps = !state.onlyGaps; this.classList.toggle('active', state.onlyGaps); state.galleryLimit = 60; renderAll();
  };
  document.getElementById('gal-more-btn').onclick = () => { state.galleryLimit += 60; renderAll(); };

  searchInput.addEventListener('input', e => {
    state.search = e.target.value.trim();
    state.searchCursor = 0;
    state.galleryLimit = 60;
    renderSearchDropdown();
    if (!state.isolate) renderAll();
  });
  searchInput.addEventListener('focus', () => { if (searchInput.value.trim()) renderSearchDropdown(); });
  searchInput.addEventListener('blur', () => { setTimeout(() => searchDropdown.classList.remove('open'), 150); });
  searchInput.addEventListener('keydown', e => {
    if (!state.searchResults.length) return;
    if (e.key === 'ArrowDown') { e.preventDefault(); state.searchCursor = (state.searchCursor + 1) % state.searchResults.length; renderSearchDropdown(); }
    else if (e.key === 'ArrowUp') { e.preventDefault(); state.searchCursor = (state.searchCursor - 1 + state.searchResults.length) % state.searchResults.length; renderSearchDropdown(); }
    else if (e.key === 'Enter') { e.preventDefault(); const t = state.searchResults[state.searchCursor] || state.searchResults[0]; if (t) pickSearchResult(t.id); }
  });

  document.getElementById('toggle-nav').onclick = function() { state.showNav = !state.showNav; this.classList.toggle('active', state.showNav); renderAll(); };
  document.getElementById('toggle-ov').onclick = function() { state.showOv = !state.showOv; this.classList.toggle('active', state.showOv); renderAll(); };
  document.getElementById('toggle-comp').onclick = function() { state.showComp = !state.showComp; this.classList.toggle('active', state.showComp); renderAll(); };
  document.getElementById('toggle-unlinked').onclick = function() { state.showUnlinked = !state.showUnlinked; this.classList.toggle('active', state.showUnlinked); renderAll(); fitAll(); };

  function toggleIsolate() {
    if (!state.selectedId) {
      document.body.classList.remove('sidebar-collapsed');
      searchInput.focus();
      searchInput.placeholder = 'Pick a screen/component to isolate...';
      return;
    }
    if (state.view !== 'GRAPH') {
      state.view = 'GRAPH';
      state.isolate = true;
    } else {
      state.isolate = !state.isolate;
    }
    renderAll();
    fitAll();
  }
  document.getElementById('toggle-isolate').onclick = toggleIsolate;
  document.getElementById('d-isolate').onclick = toggleIsolate;
  document.getElementById('depth-1').onclick = () => { state.isolateDepth = 1; renderAll(); fitAll(); };
  document.getElementById('depth-2').onclick = () => { state.isolateDepth = 2; renderAll(); fitAll(); };
  document.getElementById('exit-isolate').onclick = () => { state.isolate = false; renderAll(); fitAll(); };
  document.getElementById('btn-back').onclick = () => {
    const prev = state.history.pop();
    if (prev) selectNode(prev, { isolate: state.isolate, fit: state.view === 'GRAPH', fromBack: true });
  };
  document.getElementById('zoom-in').onclick = () => { state.scale = Math.min(2.2, state.scale * 1.15); applyTransform(); };
  document.getElementById('zoom-out').onclick = () => { state.scale = Math.max(0.16, state.scale * 0.85); applyTransform(); };
  document.getElementById('zoom-fit').onclick = fitAll;
  document.getElementById('d-close').onclick = () => {
    state.drawerOpen = false;
    document.getElementById('drawer').classList.remove('open');
    if (state.view === 'GRAPH') setTimeout(fitAll, 240);
  };
  if (typeof ResizeObserver !== 'undefined') {
    let resizeTimer = null;
    new ResizeObserver(() => {
      if (state.view !== 'GRAPH') return;
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(fitAll, 120);
    }).observe(graphView);
  }
  const lb = document.getElementById('lightbox');
  document.getElementById('lb-close').onclick = () => lb.classList.remove('open');
  lb.onclick = e => { if (e.target === lb) lb.classList.remove('open'); };

  window.addEventListener('keydown', e => {
    if ((e.key === '/' && document.activeElement !== searchInput) || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k')) {
      e.preventDefault();
      document.body.classList.remove('sidebar-collapsed');
      searchInput.focus();
      searchInput.select();
      return;
    }
    if (e.key === 'Escape') {
      if (lb.classList.contains('open')) lb.classList.remove('open');
      else if (searchDropdown.classList.contains('open')) { searchDropdown.classList.remove('open'); searchInput.blur(); }
      else if (state.drawerOpen) { state.drawerOpen = false; document.getElementById('drawer').classList.remove('open'); if (state.view === 'GRAPH') setTimeout(fitAll, 220); }
      else if (state.isolate) { state.isolate = false; renderAll(); if (state.view === 'GRAPH') fitAll(); }
    }
  });

  renderAll();
  if (state.view === 'GRAPH') fitAll();
})();
</script>
</body>
</html>
"""


def render_interactive_html(map_doc: dict[str, Any]) -> str:
    """Render self-contained, zero-CDN, offline-safe 3-pane Gallery + Neural Graph HTML (`ui-map.html`)."""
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
            "ui_framework": node.get("ui_framework", "compose"),
            "xml_layout": node.get("xml_layout", ""),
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
    return _HTML_TEMPLATE.replace("__UI_MAP_JSON__", _safe_inline_json(payload))
