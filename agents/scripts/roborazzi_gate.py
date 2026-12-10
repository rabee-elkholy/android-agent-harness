"""Roborazzi Headless Visual & Layout Bounds Gate (Capability-Detected).

Auto-detects `io.github.takahirom.roborazzi` in project Gradle configurations (silent 0 ms
no-op when absent). Parses `.uitree.json` semantic/view hierarchy sidecars produced by
`-Proborazzi.dumpUiTree=true` to deterministically catch:
  1. Horizontal/RTL viewport clipping (`left < viewport_left` or `right > viewport_right`).
  2. Zero-width or zero-height visible interactive/text nodes (`width <= 0` or `height <= 0`).
  3. Overlapping sibling clickable targets (`OnClick` / `clickable` sibling collision > 25% area).

Writes snapshot-bound `roborazzi_ui` evidence via `evidence_store.write_gate_result` so
reviewers receive concise verified layout-bounds proof without consuming vision tokens.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _repo_files import repo_glob  # noqa: E402
from _vnext_common import ValidationError  # noqa: E402


def _current_head_sha(repo: Path) -> str:
    proc = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )
    return (proc.stdout or "").strip() if proc.returncode == 0 else ""

ROBORAZZI_MARKER_RE = re.compile(
    r"io\.github\.takahirom\.roborazzi|roborazzi-gradle-plugin|roborazzi-compose|roborazzi-junit-rule"
    r"|libs\.(?:plugins|libraries|bundles)\.[a-zA-Z0-9_.-]*roborazzi",
    re.I,
)
ROBORAZZI_PLUGIN_BLOCK_RE = re.compile(
    r"id\s*\(\s*[\"']io\.github\.takahirom\.roborazzi[\"']\s*\)"
    r"|id\s+[\"']io\.github\.takahirom\.roborazzi[\"']"
    r"|alias\s*\(\s*libs\.plugins\.[a-zA-Z0-9_.-]*roborazzi[a-zA-Z0-9_.-]*\s*\)",
    re.I,
)
ROBOLECTRIC_MARKER_RE = re.compile(
    r"org\.robolectric:robolectric|libs\.(?:libraries\.|bundles\.)?[a-zA-Z0-9_.-]*robolectric",
    re.I,
)
COMPOSE_UI_TEST_JUNIT4_RE = re.compile(
    r"ui-test-junit4|ui\.test\.junit4",
    re.I,
)
COMPOSE_UI_TEST_MANIFEST_RE = re.compile(
    r"ui-test-manifest|ui\.test\.manifest",
    re.I,
)
INCLUDE_ANDROID_RESOURCES_RE = re.compile(
    r"\b(?:isIncludeAndroidResources|includeAndroidResources)\s*=\s*true\b"
)
APPLY_FALSE_RE = re.compile(r"\bapply\s+false\b", re.I)
_HIDDEN_VISIBILITIES = frozenset({"gone", "invisible"})
_FRAMEWORK_DECOR_IDS = frozenset({
    "android:id/action_mode_bar_stub",
    "android:id/statusBarBackground",
    "android:id/navigationBarBackground",
})
_BUILD_BUCKET_RE = re.compile(
    r"^(?:(?P<mod>.+?)/)?build/(?P<bucket>outputs|intermediates)/(?P<tail>.+)$"
)


def _discover_uitree_files(repo: Path) -> list[Path]:
    """Find `.uitree.json` sidecars, preferring `build/outputs` over duplicate `build/intermediates`."""
    candidates = [p for p in sorted(repo_glob(repo, "**/*.uitree.json")) if p.is_file()]
    output_keys: set[tuple[str, str]] = set()
    parsed: list[tuple[Path, str, str, str]] = []
    for path in candidates:
        rel = path.relative_to(repo).as_posix() if path.is_relative_to(repo) else path.as_posix()
        match = _BUILD_BUCKET_RE.match(rel)
        if match:
            mod = match.group("mod") or ""
            bucket = match.group("bucket")
            tail = match.group("tail")
            if bucket == "outputs":
                output_keys.add((mod, tail))
            parsed.append((path, mod, bucket, tail))
        else:
            parsed.append((path, "", "", ""))
    deduped: list[Path] = []
    for path, mod, bucket, tail in parsed:
        if bucket == "intermediates" and (mod, tail) in output_keys:
            continue
        deduped.append(path)
    return deduped


def _is_hidden_or_stub_node(node: dict[str, Any]) -> bool:
    vis = str(node.get("visibility") or "").strip().lower()
    if vis in _HIDDEN_VISIBILITIES:
        return True
    cls = str(node.get("className") or "").strip()
    if cls == "android.view.ViewStub" or cls.endswith(".ViewStub"):
        return True
    nid = str(node.get("id") or node.get("resourceId") or "").strip()
    if nid in _FRAMEWORK_DECOR_IDS or nid.endswith("action_mode_bar_stub"):
        return True
    return False


def _norm_bounds(raw: Any) -> list[float] | None:
    if isinstance(raw, list) and len(raw) == 4:
        try:
            return [float(x) for x in raw]
        except (TypeError, ValueError):
            return None
    if isinstance(raw, dict) and all(k in raw for k in ("left", "top", "right", "bottom")):
        try:
            return [float(raw["left"]), float(raw["top"]), float(raw["right"]), float(raw["bottom"])]
        except (TypeError, ValueError):
            return None
    return None


def _is_clickable(node: dict[str, Any]) -> bool:
    actions = node.get("actions") if isinstance(node.get("actions"), list) else []
    return ("OnClick" in actions) or bool(node.get("clickable") is True)


def detect_roborazzi(repo: Path) -> dict[str, Any]:
    """Detect Roborazzi plugin/dependency, Robolectric, and Compose JVM UI test readiness across Gradle files."""
    toml = repo / "gradle" / "libs.versions.toml"
    in_catalog = False
    robolectric_found = False
    compose_test_found = False
    compose_manifest_found = False
    preview_scanner = False
    catalog_plugin_aliases: list[str] = []
    if toml.is_file():
        try:
            t_txt = toml.read_text(encoding="utf-8", errors="replace")
            in_catalog = bool(ROBORAZZI_MARKER_RE.search(t_txt))
            if ROBOLECTRIC_MARKER_RE.search(t_txt):
                robolectric_found = True
            if COMPOSE_UI_TEST_JUNIT4_RE.search(t_txt):
                compose_test_found = True
            if COMPOSE_UI_TEST_MANIFEST_RE.search(t_txt):
                compose_manifest_found = True
            if "composablepreviewscanner" in t_txt.lower():
                preview_scanner = True
            for m in re.finditer(r"^\s*([A-Za-z0-9_-]+)\s*=\s*\{[^\n}]*roborazzi", t_txt, re.I | re.M):
                alias_dot = m.group(1).replace("-", ".")
                catalog_plugin_aliases.append(f"libs.plugins.{alias_dot}")
        except OSError:
            pass

    modules_with_roborazzi: list[str] = []
    plugin_applied = False
    include_android_resources = False
    for gf in sorted(repo_glob(repo, "**/build.gradle*"))[:80]:
        if not gf.is_file():
            continue
        try:
            txt = gf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if "composablepreviewscanner" in txt.lower():
            preview_scanner = True
        active_lines = [
            ln for ln in txt.splitlines()
            if not ln.lstrip().startswith("//") and not APPLY_FALSE_RE.search(ln)
        ]
        active_txt = "\n".join(active_lines)
        if ROBOLECTRIC_MARKER_RE.search(active_txt):
            robolectric_found = True
        if COMPOSE_UI_TEST_JUNIT4_RE.search(active_txt):
            compose_test_found = True
        if COMPOSE_UI_TEST_MANIFEST_RE.search(active_txt):
            compose_manifest_found = True
        if INCLUDE_ANDROID_RESOURCES_RE.search(active_txt):
            include_android_resources = True
        has_plugin_here = bool(ROBORAZZI_PLUGIN_BLOCK_RE.search(active_txt)) or any(
            alias in active_txt for alias in catalog_plugin_aliases
        )
        if has_plugin_here:
            plugin_applied = True
        matched = bool(ROBORAZZI_MARKER_RE.search(active_txt)) or has_plugin_here
        if matched:
            rel_parent = gf.parent.relative_to(repo).as_posix()
            mod_name = ":" if rel_parent in ("", ".") else ":" + rel_parent.replace("/", ":")
            if mod_name not in modules_with_roborazzi:
                modules_with_roborazzi.append(mod_name)

    # Prefer subproject modules over root ":" when ordering candidates.
    modules_with_roborazzi.sort(key=lambda m: (0 if m != ":" else 1, m))

    uitree_files = [
        p.relative_to(repo).as_posix()
        for p in _discover_uitree_files(repo)
    ]
    return {
        "installed": bool(modules_with_roborazzi or in_catalog),
        "plugin_applied": plugin_applied,
        "modules": modules_with_roborazzi,
        "robolectric_installed": robolectric_found,
        "compose_ui_test_installed": compose_test_found,
        "compose_ui_test_manifest_installed": compose_manifest_found,
        "include_android_resources": include_android_resources,
        "composable_preview_scanner": preview_scanner,
        "uitree_files": uitree_files[:50],
    }


def _flatten_nodes(
    node: dict[str, Any],
    out: list[dict[str, Any]],
    *,
    parent_children_siblings: list[dict[str, Any]] | None = None,
) -> None:
    if not isinstance(node, dict) or _is_hidden_or_stub_node(node):
        return
    bounds = _norm_bounds(node.get("bounds"))
    props = node.get("properties") if isinstance(node.get("properties"), dict) else {}
    label = str(
        node.get("testTag")
        or props.get("Text")
        or props.get("ContentDescription")
        or node.get("resourceId")
        or node.get("id")
        or ""
    ).strip()
    entry = {
        "n": node.get("n"),
        "type": str(node.get("type") or ""),
        "label": label[:80],
        "bounds": bounds,
        "clickable": _is_clickable(node),
    }
    if entry["label"] or entry["n"] is not None or bounds is not None:
        out.append(entry)
    children = [
        c for c in (node.get("children") or [])
        if isinstance(c, dict) and not _is_hidden_or_stub_node(c)
    ]
    if parent_children_siblings is not None and len(children) >= 2:
        parent_children_siblings.append({"children": children})
    for child in children:
        _flatten_nodes(child, out, parent_children_siblings=parent_children_siblings)


def _overlap_ratio(b1: list[int | float], b2: list[int | float]) -> float:
    l1, t1, r1, btm1 = b1
    l2, t2, r2, btm2 = b2
    iw = max(0.0, float(min(r1, r2)) - float(max(l1, l2)))
    ih = max(0.0, float(min(btm1, btm2)) - float(max(t1, t2)))
    inter = iw * ih
    if inter <= 0:
        return 0.0
    a1 = max(1.0, float(r1 - l1) * float(btm1 - t1))
    a2 = max(1.0, float(r2 - l2) * float(btm2 - t2))
    return inter / min(a1, a2)


BASELINE_REL_PATH = ".agents/project-context/roborazzi-uitree-baseline.json"
DEFAULT_MATRIX_PRESETS = [
    {"id": "compact_en_light", "width_dp": 360, "locale": "en", "night": False, "font_scale": 1.0},
    {"id": "std_en_light", "width_dp": 412, "locale": "en", "night": False, "font_scale": 1.0},
    {"id": "std_ar_rtl_light", "width_dp": 412, "locale": "ar", "night": False, "font_scale": 1.0},
    {"id": "std_ar_rtl_dark", "width_dp": 412, "locale": "ar", "night": True, "font_scale": 1.0},
    {"id": "compact_en_font135", "width_dp": 360, "locale": "en", "night": False, "font_scale": 1.35},
]


def _issue_fingerprint(issue: dict[str, Any]) -> str:
    code = str(issue.get("code") or "")
    file_rel = str(issue.get("file") or "")
    target = str(issue.get("node") or "|".join(str(x) for x in (issue.get("nodes") or [])))
    return f"{code}|{file_rel}|{target}"


def _load_uitree_baseline(repo: Path) -> set[str]:
    bp = repo / BASELINE_REL_PATH
    if not bp.is_file():
        return set()
    try:
        data = json.loads(bp.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return set()
    entries = data.get("ignored_fingerprints") if isinstance(data, dict) else []
    if not isinstance(entries, list):
        return set()
    return {str(x) for x in entries if isinstance(x, str) and x}


def inspect_uitree_files(
    repo: Path,
    uitree_paths: list[Path] | None = None,
    *,
    use_baseline: bool = True,
    max_issues: int | None = 30,
) -> dict[str, Any]:
    """Audit Roborazzi `.uitree.json` sidecars for deterministic bounds & clipping defects."""
    if uitree_paths is None:
        uitree_paths = _discover_uitree_files(repo)

    raw_issues: list[dict[str, Any]] = []
    digests: list[str] = []
    scanned = 0

    for up in uitree_paths:
        try:
            doc = json.loads(up.read_text(encoding="utf-8", errors="replace"))
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or not isinstance(doc.get("root"), dict):
            continue
        scanned += 1
        rel = up.relative_to(repo).as_posix() if up.is_relative_to(repo) else up.name
        root = doc["root"]
        capture = doc.get("capture") if isinstance(doc.get("capture"), dict) else {}
        scale = float(capture.get("scale") or 1.0) or 1.0
        root_bounds = _norm_bounds(root.get("bounds"))
        if doc.get("screenWidth") and doc.get("screenHeight"):
            vp_left, vp_top = 0.0, 0.0
            vp_right = float(doc["screenWidth"])
            vp_bottom = float(doc["screenHeight"])
        elif root_bounds is not None:
            vp_left, vp_top, vp_right, vp_bottom = root_bounds
        else:
            vp_left, vp_top = 0.0, 0.0
            vp_right = float(capture.get("imageWidth") or 1080) / scale
            vp_bottom = float(capture.get("imageHeight") or 2400) / scale

        flat: list[dict[str, Any]] = []
        sibling_groups: list[dict[str, Any]] = []
        _flatten_nodes(root, flat, parent_children_siblings=sibling_groups)

        sample_nodes: list[str] = []
        for item in flat:
            b = item["bounds"]
            if not b:
                continue
            left, top, right, bottom = [float(x) for x in b]
            w = right - left
            h = bottom - top
            lbl = item["label"] or f"node#{item['n']}"
            if len(sample_nodes) < 6:
                sample_nodes.append(f"`{lbl}`[{int(left)},{int(top)},{int(right)},{int(bottom)}]")
            if w <= 0 or h <= 0:
                raw_issues.append({
                    "code": "ZERO_DIMENSION_NODE",
                    "file": rel,
                    "node": lbl,
                    "bounds": b,
                    "detail": f"Visible UI node '{lbl}' rendered with zero/negative size ({w}x{h}).",
                })
            elif left < vp_left - 2 or right > vp_right + 2:
                raw_issues.append({
                    "code": "HORIZONTAL_VIEWPORT_CLIP",
                    "file": rel,
                    "node": lbl,
                    "bounds": b,
                    "viewport": [vp_left, vp_top, vp_right, vp_bottom],
                    "detail": f"UI node '{lbl}' bounds [{int(left)}..{int(right)}] clip horizontal viewport [{int(vp_left)}..{int(vp_right)}] (check RTL/padding).",
                })

        for grp in sibling_groups:
            clickables = []
            for ch in grp["children"]:
                cb = _norm_bounds(ch.get("bounds"))
                if _is_clickable(ch) and cb is not None:
                    p = ch.get("properties") if isinstance(ch.get("properties"), dict) else {}
                    clbl = str(ch.get("testTag") or p.get("Text") or ch.get("id") or ch.get("n") or "clickable")
                    clickables.append((clbl, cb))
            for idx_a in range(len(clickables)):
                for idx_b in range(idx_a + 1, len(clickables)):
                    la, ba = clickables[idx_a]
                    lb, bb = clickables[idx_b]
                    ratio = _overlap_ratio(ba, bb)
                    if ratio > 0.25:
                        raw_issues.append({
                            "code": "CLICKABLE_SIBLING_COLLISION",
                            "file": rel,
                            "nodes": [la, lb],
                            "overlap_ratio": round(ratio, 2),
                            "detail": f"Interactive siblings '{la}' and '{lb}' overlap by {int(ratio * 100)}%.",
                        })

        digests.append(f"{Path(rel).name}: " + (", ".join(sample_nodes) if sample_nodes else "clean root"))

    baseline = _load_uitree_baseline(repo) if use_baseline else set()
    issues = [iss for iss in raw_issues if _issue_fingerprint(iss) not in baseline]
    baseline_ignored = len(raw_issues) - len(issues)

    return {
        "status": "FAIL" if issues else ("PASS" if scanned > 0 else "NO_UITREE_FILES"),
        "scanned_files": scanned,
        "total_issues": len(issues),
        "issues": issues if max_issues is None else issues[:max_issues],
        "baseline_ignored_count": baseline_ignored,
        "digests": digests[:12],
    }


def record_uitree_baseline(repo: Path, uitree_paths: list[Path] | None = None) -> dict[str, Any]:
    """Snapshot ALL current `.uitree.json` warning fingerprints so only new regressions fail CI."""
    from _vnext_common import atomic_write_json

    audit = inspect_uitree_files(repo, uitree_paths, use_baseline=False, max_issues=None)
    fps = sorted({_issue_fingerprint(iss) for iss in audit["issues"]})
    out_path = repo / BASELINE_REL_PATH
    out_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(
        out_path,
        {
            "schema_version": 1,
            "scanned_files": audit["scanned_files"],
            "ignored_count": len(fps),
            "ignored_fingerprints": fps,
        },
    )
    return {
        "status": "PASS",
        "baseline_file": BASELINE_REL_PATH,
        "scanned_files": audit["scanned_files"],
        "recorded_fingerprints": len(fps),
    }


def scaffold_roborazzi_setup(repo: Path, *, write_test: bool = False) -> dict[str, Any]:
    """Scaffold Roborazzi matrix configuration & optional Compose Preview Scanner test template."""
    from _vnext_common import atomic_write_json

    matrix_path = repo / ".agents" / "project-context" / "roborazzi-matrix.json"
    matrix_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(
        matrix_path,
        {
            "schema_version": 1,
            "gradle_flag": "-Proborazzi.dumpUiTree=true",
            "presets": DEFAULT_MATRIX_PRESETS,
        },
    )
    pkg = "com.example.app"
    try:
        import _product
        pkg = str(getattr(_product, "APPLICATION_ID", pkg) or pkg)
    except Exception:
        pass
    kt_snippet = (
        f"package {pkg}.ui\n\n"
        "// Requires io.github.takahirom.roborazzi + sergio-sastre ComposablePreviewScanner\n"
        "// Run: ./gradlew verifyRoborazziDebug -Proborazzi.dumpUiTree=true\n"
        "// Matrix presets: 360dp / 412dp, en / ar (RTL), light / dark, fontScale 1.0f / 1.35f\n"
    )
    tpl_path = repo / ".agents" / "project-context" / "roborazzi-preview-template.kt.txt"
    tpl_path.write_text(kt_snippet, encoding="utf-8", newline="\n")
    return {
        "status": "PASS",
        "matrix_file": ".agents/project-context/roborazzi-matrix.json",
        "template_file": ".agents/project-context/roborazzi-preview-template.kt.txt",
        "gradle_flag": "-Proborazzi.dumpUiTree=true",
        "presets": DEFAULT_MATRIX_PRESETS,
    }


def run_roborazzi_verify(repo: Path, module: str | None = None) -> tuple[int, dict[str, Any]]:
    info = detect_roborazzi(repo)
    if not info["installed"]:
        return 0, {"status": "SKIPPED", "reason": "Roborazzi is not configured in this repository."}

    target_mod = module or (info["modules"][0] if info["modules"] else ":app")
    leaf_task = "verifyRoborazziDebug" if info.get("plugin_applied") else "testDebugUnitTest"
    if target_mod == ":":
        gradle_task = leaf_task
    else:
        gradle_task = f"{target_mod.rstrip(':')}:{leaf_task}"

    proc = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "run_gradle_task.py"), gradle_task, "-Proborazzi.dumpUiTree=true"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    tree_audit = inspect_uitree_files(repo)
    ok = (proc.returncode == 0) and (tree_audit["status"] != "FAIL")
    status = "PASS" if ok else ("ENV" if proc.returncode == 30 else "FAIL")
    payload = {
        "schema_version": 1,
        "producer": "roborazzi_gate",
        "status": status,
        "exit_code": 0 if ok else (30 if proc.returncode == 30 else 1),
        "git_sha": _current_head_sha(repo),
        "gradle_task": gradle_task,
        "uitree_audit": tree_audit,
        "detail": (
            f"{gradle_task} passed ({tree_audit['scanned_files']} uitree sidecar(s) verified)"
            if ok else f"{gradle_task} rc={proc.returncode}, issues={len(tree_audit['issues'])}"
        ),
    }
    return (0 if ok else payload["exit_code"]), payload


def auto_collect_after_unit_tests(repo: Path, surfaces: list[str] | set[str]) -> dict[str, Any] | None:
    """Automatically audit fresh `.uitree.json` sidecars when UI surfaces run unit tests."""
    if not ({"COMPOSE_UI", "XML_UI"} & set(surfaces)):
        return None
    info = detect_roborazzi(repo)
    if not info["installed"] and not info["uitree_files"]:
        return None
    audit = inspect_uitree_files(repo)
    if audit["scanned_files"] == 0:
        return None
    ok = audit["status"] == "PASS"
    payload = {
        "schema_version": 1,
        "producer": "roborazzi_gate",
        "status": "PASS" if ok else "FAIL",
        "exit_code": 0 if ok else 1,
        "git_sha": _current_head_sha(repo),
        "uitree_audit": audit,
        "detail": (
            f"{audit['scanned_files']} Roborazzi uitree sidecar(s) bounds-verified"
            if ok else f"Roborazzi uitree bounds defects: {len(audit['issues'])}"
        ),
    }
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("capabilities", "verify", "run", "inspect-tree", "baseline", "init"))
    parser.add_argument("--repo", type=Path, default=Path(os.environ.get("HARNESS_REPO") or Path(__file__).resolve().parents[2]))
    parser.add_argument("--module", help="Optional Gradle module path (e.g. :app or :feature:food)")
    parser.add_argument("--paths", nargs="*", help="Optional explicit .uitree.json file paths")
    parser.add_argument("--no-baseline", action="store_true", help="Ignore roborazzi-uitree-baseline.json filtering")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    repo = args.repo.resolve()
    try:
        if args.action == "capabilities":
            print(json.dumps(detect_roborazzi(repo), ensure_ascii=False, indent=2))
            return 0
        if args.action == "init":
            print(json.dumps(scaffold_roborazzi_setup(repo), ensure_ascii=False, indent=2))
            return 0
        if args.action == "baseline":
            explicit = [Path(p) if Path(p).is_absolute() else (repo / p) for p in args.paths] if args.paths else None
            print(json.dumps(record_uitree_baseline(repo, explicit), ensure_ascii=False, indent=2))
            return 0
        if args.action == "inspect-tree":
            explicit = [Path(p) if Path(p).is_absolute() else (repo / p) for p in args.paths] if args.paths else None
            audit = inspect_uitree_files(repo, explicit, use_baseline=not args.no_baseline)
            print(json.dumps(audit, ensure_ascii=False, indent=2))
            return 1 if audit["status"] == "FAIL" else 0
        rc, payload = run_roborazzi_verify(repo, args.module)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return rc
    except (OSError, ValueError, ValidationError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
