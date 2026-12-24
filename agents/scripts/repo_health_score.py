"""Zero-token deterministic Android/KMP repository health score & remediation queue.

Computes an anti-gaming 0..100 score across 6 weighted engineering dimensions using
existing stdlib-only static analyzers (no Gradle invocation, no LLM tokens):
  1. lint_and_resources (25%) — fast_kt_lint, check_strings, optional SARIF errors
  2. modularization     (20%) — pure code line budgets (GOD_FILE >650L, OVERSIZED >450L)
  3. slop_hygiene       (20%) — unused private vals/funs/classes, duplicates, commented code
  4. architecture_kmp   (15%) — architecture_drift, exported_components, KMP purity
  5. perf_and_anr       (10%) — perf_guard criticals & advisories
  6. test_integrity     (10%) — test_tampering_guard + ViewModel/UseCase/Repo test ratio

Usage:
  python .agents/harness.py health score [--module :feature:workout] [--top 5] [--record] [--json]
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _modules import (  # noqa: E402
    SKIP_PARTS,
    check_kmp_common_main_purity,
    has_kmp_common_main,
    is_kmp_or_android_test_path,
)
from _repo_files import REPO, repo_glob  # noqa: E402
from architecture_drift import check_repo_drift  # noqa: E402
from exported_component_guard import check as check_exported  # noqa: E402
from fast_kt_lint import (  # noqa: E402
    FILE_SIZE_ADVISORY_LINES,
    FILE_SIZE_HARD_LIMIT,
    count_code_lines,
    lint_file,
    lint_java_file,
)
from perf_guard import scan_paths as scan_perf_paths  # noqa: E402
from slop_guard import scan_slop  # noqa: E402
from test_tampering_guard import check_test_tampering  # noqa: E402

WEIGHTS: dict[str, float] = {
    "lint_and_resources": 25.0,
    "modularization": 20.0,
    "slop_hygiene": 20.0,
    "architecture_kmp": 15.0,
    "perf_and_anr": 10.0,
    "test_integrity": 10.0,
}

_TESTABLE_TYPE_RE = re.compile(r"(?:ViewModel|UseCase|Repository|Repo|Interactor)\.kt$")
_SLOP_LINT_TYPES = frozenset({
    "UNUSED_PARAMETER",
    "UNUSED_PRIVATE_FUNCTION",
    "UNUSED_PRIVATE_CLASS",
    "DEAD_CODE_WORKAROUND",
})


def _normalize_module_prefix(module: str | None) -> str:
    raw = str(module or "").strip()
    if not raw or raw in (".", ":"):
        return ""
    if raw.startswith(":"):
        return raw.lstrip(":").replace(":", "/").strip("/")
    return raw.replace("\\", "/").strip("/")


def _current_git_sha(repo: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
        )
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except OSError:
        return ""


def _history_path(repo: Path) -> Path:
    if (repo / ".agents").is_dir():
        return repo / ".agents" / "state" / "health-score-history.jsonl"
    return repo / ".harness-cache" / "health-score-history.jsonl"


def _read_last_score(history_file: Path, scope: str) -> float | None:
    if not history_file.is_file():
        return None
    last: float | None = None
    try:
        for line in history_file.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("scope") == scope and isinstance(row.get("overall_score"), (int, float)):
                last = float(row["overall_score"])
    except OSError:
        return None
    return last


def _append_history(history_file: Path, payload: dict[str, Any]) -> None:
    history_file.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "git_sha": payload.get("git_sha", ""),
        "scope": payload.get("scope", "repo"),
        "overall_score": payload.get("overall_score", 0.0),
        "dimensions": {k: v["score"] for k, v in (payload.get("dimensions") or {}).items()},
        "files_scanned": payload.get("files_scanned", 0),
    }
    with history_file.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")


_MAIN_SRC_SPLIT_RE = re.compile(r"^((?:.+/)?src)/([^/]+)(/.+)?$")
_PARALLEL_TEST_SETS = ("test", "commonTest", "androidUnitTest", "androidHostTest", "jvmTest", "androidTest")


def _collect_scoped_files(repo: Path, prefix: str) -> dict[str, list[str]]:
    prod_code: list[str] = []
    test_code: list[str] = []
    manifests: list[str] = []
    all_xml_and_code: list[str] = []
    seen_rels: set[str] = set()

    walk_roots: list[Path] = []
    if prefix:
        primary = repo / prefix
        if primary.is_dir():
            walk_roots.append(primary)
        # When scoped to a main source-set subpath (e.g. shared/src/commonMain/kotlin/.../feature/x),
        # also include sibling test source-set directories so test_ratio is accurate.
        m_src = _MAIN_SRC_SPLIT_RE.match(prefix)
        if m_src:
            src_root, src_set, tail = m_src.group(1), m_src.group(2), m_src.group(3) or ""
            if not is_kmp_or_android_test_path(f"{src_root}/{src_set}/X.kt"):
                for tset in _PARALLEL_TEST_SETS:
                    cand = repo / f"{src_root}/{tset}{tail}"
                    if cand.is_dir() and cand not in walk_roots:
                        walk_roots.append(cand)
    else:
        walk_roots.append(repo)

    if not walk_roots:
        return {"prod_code": [], "test_code": [], "manifests": [], "all_files": []}

    for walk_root in walk_roots:
        for dirpath, dirnames, filenames in os.walk(walk_root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_PARTS]
            for fname in filenames:
                if not fname.endswith((".kt", ".java", ".xml")):
                    continue
                p = Path(dirpath) / fname
                try:
                    rel = p.relative_to(repo).as_posix()
                except ValueError:
                    continue
                if rel in seen_rels:
                    continue
                seen_rels.add(rel)
                all_xml_and_code.append(rel)
                if fname == "AndroidManifest.xml":
                    manifests.append(rel)
                elif fname.endswith((".kt", ".java")):
                    if is_kmp_or_android_test_path(rel):
                        test_code.append(rel)
                    else:
                        prod_code.append(rel)

    return {
        "prod_code": sorted(prod_code),
        "test_code": sorted(test_code),
        "manifests": sorted(manifests),
        "all_files": sorted(all_xml_and_code),
    }


def _dim_score(weight: float, penalty: float) -> float:
    return round(max(0.0, min(weight, weight - penalty)), 2)


def _check_strings_count(repo: Path, rel_files: list[str]) -> tuple[bool, int]:
    xml_files = [
        f for f in rel_files
        if f.endswith(".xml") and ("/values" in f or "/layout" in f or "/composeResources/" in f)
    ]
    if not xml_files:
        return True, 0
    try:
        import check_strings
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            rc = int(check_strings.main(["--files", *xml_files], repo=repo) or 0)
        if rc == 0:
            return True, 0
        err_lines = [ln for ln in buf.getvalue().splitlines() if "[FAIL]" in ln or "Missing" in ln or "error" in ln.lower()]
        return False, max(1, len(err_lines))
    except Exception:
        return True, 0


def compute_health_score(
    repo: Path,
    *,
    module: str | None = None,
    top: int = 5,
    record: bool = False,
) -> dict[str, Any]:
    """Compute a 0..100 deterministic repo health score and impact-sorted remediation queue."""
    repo_res = Path(repo).resolve()
    prefix = _normalize_module_prefix(module)
    scope_label = prefix or "repo"
    scoped = _collect_scoped_files(repo_res, prefix)
    prod_files = scoped["prod_code"]
    test_files = scoped["test_code"]
    manifests = scoped["manifests"]
    all_files = scoped["all_files"]
    git_sha = _current_git_sha(repo_res)

    if prefix and not prod_files and not test_files:
        return {
            "schema_version": 1,
            "producer": "repo_health_score",
            "status": "EMPTY_SCOPE",
            "scope": scope_label,
            "git_sha": git_sha,
            "files_scanned": 0,
            "test_files_scanned": 0,
            "overall_score": None,
            "max_score": 100.0,
            "previous_score": None,
            "delta_vs_previous": None,
            "warning": f"No Kotlin/Java files matched module scope '{prefix}'. Verify --module path.",
            "dimensions": {},
            "total_queue_items": 0,
            "queue": [],
        }

    queue: list[dict[str, Any]] = []
    # Mild normalization scale so huge repos don't immediately hit 0 while small repos see crisp gains
    scale = max(1.0, len(prod_files) / 10.0)

    def _add_queue(dimension: str, severity: str, rule: str, rel: str, line: int, msg: str, gain: float) -> None:
        queue.append({
            "dimension": dimension,
            "severity": severity,
            "rule": rule,
            "file": rel,
            "line": int(line or 1),
            "message": msg[:220],
            "estimated_gain": round(max(0.1, gain), 2),
        })

    # 1. Lint & Resources (25 pts) + 2. Modularization (20 pts) + intra-file slop from fast_kt_lint
    lint_penalty = 0.0
    mod_penalty = 0.0
    slop_penalty = 0.0
    lint_issue_count = 0
    god_files = 0
    oversized_files = 0
    slop_issue_count = 0

    for rel in prod_files:
        p = repo_res / rel
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        lines = text.splitlines()

        if rel.endswith(".kt"):
            pure_lines = count_code_lines(lines)
            if pure_lines > FILE_SIZE_HARD_LIMIT:
                god_files += 1
                pts = min(8.0, 6.0 / scale + 2.0)
                mod_penalty += pts
                _add_queue(
                    "modularization",
                    "CRITICAL",
                    "GOD_FILE",
                    rel,
                    1,
                    f"File has {pure_lines} pure code lines (hard limit {FILE_SIZE_HARD_LIMIT}). Split along cohesive responsibilities.",
                    pts,
                )
            elif pure_lines > FILE_SIZE_ADVISORY_LINES:
                oversized_files += 1
                pts = min(3.5, 2.5 / scale + 0.5)
                mod_penalty += pts
                _add_queue(
                    "modularization",
                    "WARNING",
                    "OVERSIZED_FILE",
                    rel,
                    1,
                    f"File has {pure_lines} pure code lines (advisory ceiling {FILE_SIZE_ADVISORY_LINES}). Consider extracting helpers.",
                    pts,
                )

            issues = lint_file(p, modified_lines=None)
        else:
            issues = lint_java_file(p, modified_lines=None)

        for iss in issues:
            itype = str(iss.get("type") or "LINT")
            line_no = int(iss.get("line") or 1)
            msg = str(iss.get("msg") or itype)
            if itype in _SLOP_LINT_TYPES:
                slop_issue_count += 1
                pts = 2.0 / scale
                slop_penalty += pts
                _add_queue("slop_hygiene", "WARNING", itype, rel, line_no, msg, pts)
            else:
                lint_issue_count += 1
                pts = 2.5 / scale
                lint_penalty += pts
                _add_queue("lint_and_resources", "MAJOR", itype, rel, line_no, msg, pts)

    str_ok, str_errs = _check_strings_count(repo_res, all_files)
    if not str_ok:
        pts = min(6.0, float(str_errs) * 2.0)
        lint_penalty += pts
        _add_queue(
            "lint_and_resources",
            "MAJOR",
            "STRING_PARITY",
            prefix or "res/values",
            1,
            f"String resource parity/RTL check reported {str_errs} issue(s).",
            pts,
        )

    try:
        from static_health_bridge import inspect_sarif_for_paths
        sarif = inspect_sarif_for_paths(repo_res, prod_files)
        for err in sarif.get("errors") or []:
            pts = 3.0 / scale
            lint_penalty += pts
            _add_queue(
                "lint_and_resources",
                "CRITICAL",
                f"SARIF:{err['rule_id']}",
                err["file"],
                err["line"],
                err["message"],
                pts,
            )
    except Exception:
        pass

    # 3. Slop Hygiene (20 pts): slop_guard over scoped Kotlin files
    _, _, slop_info = scan_slop(repo_res, prod_files, all_files=True, strict=False, scope_prefix=prefix)
    for sf in slop_info.get("findings") or []:
        slop_issue_count += 1
        rule = sf["rule"]
        pts = (4.0 if rule == "DUPLICATE_FUNCTION_BODY" else 2.5) / scale
        slop_penalty += pts
        _add_queue("slop_hygiene", "WARNING", rule, sf["file"], sf["line"], sf["message"], pts)

    # 4. Architecture & KMP Purity (15 pts)
    arch_penalty = 0.0
    arch_issues = 0
    try:
        arch_ok, arch_msg, _ = check_repo_drift(repo_res, paths=prod_files, staged_only=False)
        if not arch_ok:
            arch_issues += 1
            pts = 6.0
            arch_penalty += pts
            _add_queue("architecture_kmp", "CRITICAL", "ARCHITECTURE_DRIFT", prefix or ".", 1, arch_msg, pts)
    except Exception:
        pass

    if manifests:
        try:
            exp_ok, exp_msg = check_exported(repo_res, manifests, staged=False)
            if not exp_ok:
                arch_issues += 1
                pts = 5.0
                arch_penalty += pts
                _add_queue("architecture_kmp", "CRITICAL", "EXPORTED_COMPONENT", manifests[0], 1, exp_msg, pts)
        except Exception:
            pass

    try:
        if has_kmp_common_main(repo_res):
            purity_ok, purity_viols = check_kmp_common_main_purity(repo_res, prod_files)
            if not purity_ok:
                for pv in purity_viols[:5]:
                    arch_issues += 1
                    pts = 4.0
                    arch_penalty += pts
                    _add_queue("architecture_kmp", "CRITICAL", "KMP_COMMON_MAIN_PURITY", prefix or "commonMain", 1, pv, pts)
    except Exception:
        pass

    # 5. Performance & ANR (10 pts)
    perf_penalty = 0.0
    _, _, perf_info = scan_perf_paths(repo_res, prod_files)
    for pf in perf_info.get("findings") or []:
        sev = str(pf.get("severity") or "Warning").upper()
        is_crit = "CRITICAL" in sev
        pts = (4.0 if is_crit else 1.5) / scale
        perf_penalty += pts
        try:
            rel_p = Path(pf["file"]).relative_to(repo_res).as_posix()
        except ValueError:
            rel_p = str(pf["file"])
        _add_queue(
            "perf_and_anr",
            "CRITICAL" if is_crit else "WARNING",
            "PERF_GUARD",
            rel_p,
            int(pf.get("line") or 1),
            str(pf.get("message") or "Performance issue"),
            pts,
        )

    # 6. Test Integrity (10 pts): tampering findings + testable-component test coverage ratio
    test_penalty = 0.0
    _, _, tamper_info = check_test_tampering(repo_res, rel_paths=None, staged=False, allow_test_edits=False)
    for tf in tamper_info.get("findings") or []:
        if prefix and not (tf["file"] == prefix or tf["file"].startswith(prefix + "/")):
            continue
        is_crit = tf["severity"] == "CRITICAL"
        pts = 5.0 if is_crit else 1.5
        test_penalty += pts
        _add_queue("test_integrity", tf["severity"], tf["rule"], tf["file"], tf["line"], tf["message"], pts)

    testable_prod = [r for r in prod_files if _TESTABLE_TYPE_RE.search(r)]
    test_ratio: float | None = None
    if testable_prod:
        test_ratio = min(1.0, len(test_files) / float(len(testable_prod)))
        if test_ratio < 0.5:
            gap_pts = round((0.5 - test_ratio) * 6.0, 2)
            test_penalty += gap_pts
            _add_queue(
                "test_integrity",
                "WARNING",
                "LOW_TEST_RATIO",
                prefix or "src/test",
                1,
                f"Only {len(test_files)} test file(s) for {len(testable_prod)} ViewModel/UseCase/Repository class(es).",
                gap_pts,
            )

    dimensions: dict[str, dict[str, Any]] = {
        "lint_and_resources": {
            "score": _dim_score(WEIGHTS["lint_and_resources"], lint_penalty),
            "max": WEIGHTS["lint_and_resources"],
            "issues": lint_issue_count + (0 if str_ok else str_errs),
        },
        "modularization": {
            "score": _dim_score(WEIGHTS["modularization"], mod_penalty),
            "max": WEIGHTS["modularization"],
            "god_files": god_files,
            "oversized_files": oversized_files,
        },
        "slop_hygiene": {
            "score": _dim_score(WEIGHTS["slop_hygiene"], slop_penalty),
            "max": WEIGHTS["slop_hygiene"],
            "issues": slop_issue_count,
        },
        "architecture_kmp": {
            "score": _dim_score(WEIGHTS["architecture_kmp"], arch_penalty),
            "max": WEIGHTS["architecture_kmp"],
            "issues": arch_issues,
        },
        "perf_and_anr": {
            "score": _dim_score(WEIGHTS["perf_and_anr"], perf_penalty),
            "max": WEIGHTS["perf_and_anr"],
            "critical": int(perf_info.get("critical") or 0),
            "warnings": int(perf_info.get("warnings") or 0),
        },
        "test_integrity": {
            "score": _dim_score(WEIGHTS["test_integrity"], test_penalty),
            "max": WEIGHTS["test_integrity"],
            "tamper_findings": len(tamper_info.get("findings") or []),
            "test_files": len(test_files),
            "testable_components": len(testable_prod),
            "test_ratio": round(test_ratio, 2) if test_ratio is not None else None,
        },
    }

    overall = round(sum(d["score"] for d in dimensions.values()), 1)
    sev_order = {"CRITICAL": 0, "MAJOR": 1, "WARNING": 2}
    queue.sort(key=lambda item: (-item["estimated_gain"], sev_order.get(item["severity"], 3), item["file"], item["line"]))
    top_n = max(0, int(top))
    ranked_queue = [{"rank": i + 1, **item} for i, item in enumerate(queue[:top_n])]

    hist_file = _history_path(repo_res)
    prev_score = _read_last_score(hist_file, scope_label)
    delta = round(overall - prev_score, 1) if prev_score is not None else None

    result: dict[str, Any] = {
        "schema_version": 1,
        "producer": "repo_health_score",
        "scope": scope_label,
        "git_sha": git_sha,
        "files_scanned": len(prod_files),
        "test_files_scanned": len(test_files),
        "overall_score": overall,
        "max_score": 100.0,
        "previous_score": prev_score,
        "delta_vs_previous": delta,
        "dimensions": dimensions,
        "total_queue_items": len(queue),
        "queue": ranked_queue,
    }

    if record:
        _append_history(hist_file, result)
        result["history_file"] = str(hist_file)

    return result


def format_report(data: dict[str, Any]) -> str:
    if data.get("status") == "EMPTY_SCOPE" or data.get("overall_score") is None:
        return f"Android Repo Health Score [{data['scope']}]: N/A — {data.get('warning', 'no matching source files')}"
    delta = data.get("delta_vs_previous")
    delta_txt = f" ({'+' if delta >= 0 else ''}{delta:.1f} vs previous)" if isinstance(delta, (int, float)) else ""
    lines = [
        f"Android Repo Health Score [{data['scope']}]: {data['overall_score']:.1f} / 100.0{delta_txt}",
        f"Scanned: {data['files_scanned']} production file(s), {data['test_files_scanned']} test file(s)",
        "",
        "Dimensions:",
    ]
    for name, info in (data.get("dimensions") or {}).items():
        lines.append(f"  - {name:<20} {info['score']:>5.1f} / {info['max']:<4.0f}")
    q = data.get("queue") or []
    if q:
        lines.append(f"\nTop {len(q)} Remediation Queue (of {data.get('total_queue_items', len(q))} total):")
        for item in q:
            lines.append(
                f"  #{item['rank']} [{item['severity']}:{item['rule']}] {item['file']}:{item['line']} "
                f"(~+{item['estimated_gain']:.1f} pts) — {item['message']}"
            )
    else:
        lines.append("\nRemediation Queue: clean (0 issues found).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=str(REPO), help="Target repository root")
    parser.add_argument("--module", default=None, help="Optional Gradle module (:feature:x) or relative directory")
    parser.add_argument("--top", type=int, default=5, help="Number of highest-impact remediation items to show (default: 5)")
    parser.add_argument("--record", action="store_true", help="Append score snapshot to .agents/state/health-score-history.jsonl")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON output")
    args = parser.parse_args(argv)

    data = compute_health_score(
        Path(args.repo),
        module=args.module,
        top=args.top,
        record=bool(args.record),
    )
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(format_report(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
