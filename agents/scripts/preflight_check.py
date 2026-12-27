"""Zero-token deterministic Android/KMP static gate runner for Android Agent Harness v2.

Usage:
  python .agents/scripts/preflight_check.py [--repo <path>] [--staged] [--all] [--files <p1> ...] [--no-cache] [--json]
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _live_process import enable_line_buffered_stdio, live_print  # noqa: E402
from _repo_files import REPO, changed_paths  # noqa: E402
from _vnext_common import ValidationError, atomic_write_json, canonical_sha256  # noqa: E402
from architecture_drift import check_repo_drift  # noqa: E402
from custom_lint_rules import RULES_REL_PATH, run_custom_rules, scaffold_starter_custom_rules  # noqa: E402
from exported_component_guard import check as check_exported  # noqa: E402
from perf_guard import scan_paths as scan_perf_paths  # noqa: E402
from roborazzi_gate import auto_collect_after_unit_tests  # noqa: E402
from room_guard import check_room_working_tree  # noqa: E402
from slop_guard import scan_slop  # noqa: E402
from static_health_bridge import check_task_static_health  # noqa: E402
from test_tampering_guard import check_test_tampering  # noqa: E402


def _current_head_sha(repo: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo),
            capture_output=True,
            text=True,
            check=False,
        )
        return (proc.stdout or "").strip() if proc.returncode == 0 else ""
    except OSError:
        return ""


def _cache_path(repo: Path) -> Path:
    base = (repo / ".agents" / "cache") if (repo / ".agents").is_dir() else (repo / ".harness-cache")
    return base / "preflight-v2.json"


def _is_test_rel(rel: str) -> bool:
    low = rel.replace("\\", "/").lower()
    return (
        "/src/test/" in low
        or "/src/androidtest/" in low
        or "/src/commontest/" in low
        or "/src/androidunittest/" in low
        or low.endswith(("test.kt", "tests.kt", "test.java"))
    )


def _prod_fingerprint(repo: Path, rel_paths: list[str]) -> tuple[str, list[str]]:
    test_only: list[str] = []
    prod_hashes: dict[str, str] = {}
    for rel in sorted(set(rel_paths)):
        if _is_test_rel(rel):
            test_only.append(rel)
            continue
        p = repo / rel
        if p.is_file():
            try:
                prod_hashes[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
            except OSError:
                prod_hashes[rel] = "unreadable"
        else:
            prod_hashes[rel] = "deleted"
    return canonical_sha256(prod_hashes), test_only


def _invoke_in_process_main(mod_name: str, extra_args: list[str], repo: Path) -> tuple[int, str]:
    import importlib
    import _repo_files

    prev_env = os.environ.get("HARNESS_REPO")
    prev_repo = _repo_files.REPO
    os.environ["HARNESS_REPO"] = str(repo)
    _repo_files.REPO = repo
    buf = io.StringIO()
    try:
        mod = importlib.import_module(mod_name)
        mod.REPO = repo  # type: ignore[attr-defined]
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            if mod_name == "fast_kt_lint":
                rc = mod.main(extra_args, repo_override=repo)
            elif mod_name == "check_strings":
                rc = mod.main(extra_args, repo=repo)
            else:
                rc = mod.main(extra_args)
        return int(rc or 0), buf.getvalue().strip()
    except SystemExit as exc:
        code = int(exc.code) if isinstance(exc.code, int) else (1 if exc.code else 0)
        return code, buf.getvalue().strip()
    finally:
        _repo_files.REPO = prev_repo
        if prev_env is None:
            os.environ.pop("HARNESS_REPO", None)
        else:
            os.environ["HARNESS_REPO"] = prev_env


def _staged_dirty_files(repo: Path, rel_paths: list[str]) -> list[str]:
    """Return subset of `rel_paths` whose staged index blob differs from the working tree."""
    if not rel_paths:
        return []
    try:
        proc = subprocess.run(
            ["git", "diff", "--name-only", "-z", "--", *rel_paths],
            cwd=str(repo),
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return []
        return [
            item.decode("utf-8", errors="replace").replace("\\", "/")
            for item in proc.stdout.split(b"\x00")
            if item
        ]
    except OSError:
        return []


def _staged_blob_bytes(repo: Path, rel: str) -> bytes | None:
    try:
        proc = subprocess.run(
            ["git", "show", f":{rel}"],
            cwd=str(repo),
            capture_output=True,
            check=False,
        )
        return proc.stdout if proc.returncode == 0 else None
    except OSError:
        return None


def _run_staged_lint_shadow(repo_res: Path, rel_paths: list[str]) -> tuple[int, str]:
    """Lint exact git-index blobs in a temporary shadow workspace when staged files have unstaged edits."""
    import shutil
    import tempfile
    from fast_kt_lint import get_modified_lines_map

    lint_candidates = [
        r for r in rel_paths
        if r.endswith((".kt", ".java", ".swift", ".gradle", ".gradle.kts", ".versions.toml"))
        or Path(r).name in {"build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts", "libs.versions.toml"}
    ]
    if not lint_candidates:
        return 0, ""
    cached_lines = get_modified_lines_map(repo_res, [repo_res / r for r in lint_candidates], cached=True)
    lines_override: dict[str, list[int] | None] = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        shadow = Path(tmp)
        prod_src = repo_res / ".agents" / "scripts" / "_product.py"
        if prod_src.is_file():
            prod_dst = shadow / ".agents" / "scripts" / "_product.py"
            prod_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(prod_src, prod_dst)
        shadow_rels: list[str] = []
        for rel in lint_candidates:
            blob = _staged_blob_bytes(repo_res, rel)
            if blob is None:
                continue
            dst = shadow / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(blob)
            shadow_rels.append(rel)
            orig_lines = cached_lines.get(repo_res / rel)
            lines_override[rel] = sorted(orig_lines) if orig_lines is not None else None
        if not shadow_rels:
            return 0, ""
        prev_ov = os.environ.get("HARNESS_MODIFIED_LINES_JSON")
        os.environ["HARNESS_MODIFIED_LINES_JSON"] = json.dumps(lines_override)
        try:
            return _invoke_in_process_main("fast_kt_lint", shadow_rels, shadow)
        finally:
            if prev_ov is None:
                os.environ.pop("HARNESS_MODIFIED_LINES_JSON", None)
            else:
                os.environ["HARNESS_MODIFIED_LINES_JSON"] = prev_ov


def run_checks(
    repo: Path,
    *,
    staged: bool = False,
    all_files: bool = False,
    explicit_files: list[str] | None = None,
    no_cache: bool = False,
    allow_test_edits: bool = False,
    strict_slop: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    enable_line_buffered_stdio()
    repo_res = Path(repo).resolve()
    git_head = _current_head_sha(repo_res)
    deleted_rels: list[str] = []

    if explicit_files:
        rel_paths = []
        for raw in explicit_files:
            p = Path(raw) if Path(raw).is_absolute() else (repo_res / raw)
            try:
                rel_paths.append(p.resolve().relative_to(repo_res).as_posix())
            except ValueError:
                rel_paths.append(str(raw).replace("\\", "/"))
        rel_paths = sorted(set(rel_paths))
    elif all_files:
        rel_paths = sorted(
            {
                p.relative_to(repo_res).as_posix()
                for p in repo_res.rglob("*")
                if p.is_file()
                and p.suffix in {".kt", ".java", ".xml", ".kts"}
                and ".git" not in p.relative_to(repo_res).parts
                and "build" not in p.relative_to(repo_res).parts
            }
        )
    else:
        rel_paths = sorted({p.relative_to(repo_res).as_posix() for p in changed_paths(repo=repo_res, staged_only=staged)})
        all_delta_rels = sorted(
            {p.relative_to(repo_res).as_posix() for p in changed_paths(repo=repo_res, staged_only=staged, include_deleted=True)}
        )
        deleted_rels = [r for r in all_delta_rels if r not in set(rel_paths)]

    if not rel_paths and not deleted_rels and not all_files:
        if verbose:
            live_print("[SUCCESS] PREFLIGHT PASSED: working tree clean (no modified files).")
        return {
            "schema_version": 2,
            "producer": "preflight_check",
            "status": "PASS",
            "exit_code": 0,
            "git_sha": git_head,
            "staged": staged,
            "empty_diff": True,
            "changed_files": [],
            "failed_checks": [],
            "steps": {},
            "diagnostics": {},
            "detail": "clean working tree (skipped heavy checks cleanly)",
        }

    custom_rules_path = repo_res / RULES_REL_PATH
    custom_rules_sha = ""
    if custom_rules_path.is_file():
        try:
            custom_rules_sha = hashlib.sha256(custom_rules_path.read_bytes()).hexdigest()
        except OSError:
            custom_rules_sha = "err"

    prod_fp, test_only_paths = _prod_fingerprint(repo_res, rel_paths)
    c_path = _cache_path(repo_res)
    cache_key = canonical_sha256(
        {
            "v": 4,
            "git_head": git_head,
            "staged": staged,
            "all_files": all_files,
            "explicit_files": sorted(explicit_files) if explicit_files else [],
            "prod_fp": prod_fp,
            "custom_rules_sha": custom_rules_sha,
            "strict_kdoc": os.environ.get("HARNESS_STRICT_KDOC", ""),
            "strict_unused": os.environ.get("HARNESS_STRICT_UNUSED", ""),
            "strict_slop": bool(strict_slop) or os.environ.get("HARNESS_STRICT_SLOP", ""),
        }
    )
    cached_entry: dict[str, Any] | None = None
    if not no_cache and not all_files and c_path.is_file():
        try:
            loaded = json.loads(c_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict) and loaded.get("cache_key") == cache_key:
                cached_entry = loaded
        except (OSError, ValueError):
            cached_entry = None

    diagnostics: dict[str, str] = {}
    steps: dict[str, Any] = {}
    checks: list[tuple[str, bool]] = []

    prod_only_delta = bool(rel_paths) and not deleted_rels and (len(test_only_paths) == len(rel_paths)) and cached_entry is not None
    steps["cache_hit"] = bool(prod_only_delta)

    # 1. Fast Kotlin Lint & Architectural Rules
    if rel_paths or all_files:
        dirty_staged = _staged_dirty_files(repo_res, rel_paths) if (staged and not all_files and not explicit_files) else []
        if dirty_staged:
            lint_rc, lint_out = _run_staged_lint_shadow(repo_res, rel_paths)
        else:
            lint_args: list[str] = ["--all"] if all_files else (["--staged", *rel_paths] if staged else list(rel_paths))
            lint_rc, lint_out = _invoke_in_process_main("fast_kt_lint", lint_args, repo_res)
        steps["fast_kt_lint"] = lint_rc
        checks.append(("Kotlin lint", lint_rc == 0))
        if lint_rc != 0:
            diagnostics["Kotlin lint"] = lint_out or f"fast_kt_lint exited {lint_rc}"
        elif verbose:
            live_print("[OK] Kotlin lint clean")

    # 1b. Test Tampering Guard (runs unconditionally on every delta — never bypassed by TEST_ONLY cache)
    try:
        tamper_scope = None if (all_files or not explicit_files) else sorted(set(rel_paths) | set(deleted_rels))
        tt_ok, tt_msg, tt_details = check_test_tampering(
            repo_res,
            rel_paths=tamper_scope if explicit_files else sorted(set(rel_paths) | set(deleted_rels)) or None,
            staged=bool(staged and not all_files and not explicit_files),
            allow_test_edits=allow_test_edits,
        )
        steps["test_tampering"] = tt_ok
        checks.append(("test tampering", tt_ok))
        if not tt_ok:
            diagnostics["test tampering"] = tt_msg
        elif verbose and (tt_details.get("warnings") or tt_details.get("bypassed")):
            live_print(f"[WARN] Test tampering ({tt_details['warnings']} advisory):\n{tt_msg}")
        elif verbose:
            live_print(f"[OK] Test tampering: {tt_msg}")
    except (OSError, ValueError) as exc:
        steps["test_tampering"] = False
        checks.append(("test tampering", False))
        diagnostics["test tampering"] = f"TEST_TAMPERING_ERROR: {exc}"

    if prod_only_delta:
        steps["string_parity"] = 0
        steps["room_migrations"] = True
        steps["architecture_drift"] = True
        steps["exported_components"] = True
        steps["kmp_expect_actual"] = True
        steps["perf_guard"] = True
        steps["slop_guard"] = True
        checks.extend(
            [
                ("string parity", True),
                ("Room migrations", True),
                ("architecture drift", True),
                ("exported components", True),
                ("perf guard", True),
                ("slop guard", True),
            ]
        )
        if verbose:
            live_print("[OK] Production static gates served from verified cache (TEST_ONLY delta)")
    else:
        # 2. String parity & RTL XML checks
        if all_files:
            str_args: list[str] = ["--all"]
        elif explicit_files:
            str_args = ["--files", *rel_paths]
        elif staged:
            str_args = ["--staged"]
        else:
            str_args = []
        str_rc, str_out = _invoke_in_process_main("check_strings", str_args, repo_res)
        steps["string_parity"] = str_rc
        checks.append(("string parity", str_rc == 0))
        if str_rc != 0:
            diagnostics["string parity"] = str_out or f"check_strings exited {str_rc}"
        elif verbose:
            live_print("[OK] String parity & RTL clean")

        # 3. Room database schema/migration checks (runs whenever Kotlin/Java/schema files changed)
        touches_room = all_files or any(
            p.endswith((".kt", ".java")) or "/schemas/" in p.lower()
            for p in rel_paths
        )
        if touches_room:
            try:
                room_ok, room_msg = check_room_working_tree(repo_res, paths=rel_paths)
            except Exception as exc:
                room_ok, room_msg = False, f"ROOM_CHECK_ERROR: {exc}"
        else:
            room_ok, room_msg = True, "no Room/DAO changes"
        steps["room_migrations"] = room_ok
        checks.append(("Room migrations", room_ok))
        if not room_ok:
            diagnostics["Room migrations"] = room_msg
        elif verbose:
            live_print(f"[OK] Room migrations: {room_msg}")

        # 4. Stateless Architecture Drift check
        try:
            arch_ok, arch_msg, _ = check_repo_drift(repo_res, paths=rel_paths, staged_only=staged)
        except Exception as exc:
            arch_ok, arch_msg = False, f"ARCHITECTURE_DRIFT_ERROR: {exc}"
        steps["architecture_drift"] = arch_ok
        checks.append(("architecture drift", arch_ok))
        if not arch_ok:
            diagnostics["architecture drift"] = arch_msg
        elif verbose:
            live_print(f"[OK] Architecture boundaries: {arch_msg}")

        # 5. Exported Manifest Component & FGS check
        manifest_paths = [p for p in rel_paths if p.endswith("AndroidManifest.xml")]
        if manifest_paths:
            try:
                exp_ok, exp_msg = check_exported(repo_res, manifest_paths, staged=bool(staged and not all_files and not explicit_files))
            except Exception as exc:
                exp_ok, exp_msg = False, f"EXPORTED_COMPONENT_ERROR: {exc}"
        else:
            exp_ok, exp_msg = True, "no manifest changes"
        steps["exported_components"] = exp_ok
        checks.append(("exported components", exp_ok))
        if not exp_ok:
            diagnostics["exported components"] = exp_msg
        elif verbose:
            live_print(f"[OK] Exported components: {exp_msg}")

        # 6. KMP expect/actual pairing & commonMain purity (when commonMain exists)
        from _modules import check_kmp_common_main_purity, check_kmp_expect_actual_pairs, has_kmp_common_main

        try:
            has_kmp = has_kmp_common_main(repo_res)
        except Exception:
            has_kmp = False
        if has_kmp:
            try:
                kmp_ok, kmp_msg = check_kmp_expect_actual_pairs(repo_res, rel_paths)
                purity_ok, purity_viols = check_kmp_common_main_purity(repo_res, rel_paths)
                if not purity_ok:
                    kmp_msg = ("KMP_COMMON_MAIN_PURITY_VIOLATION: " + "; ".join(purity_viols)) + (f" | {kmp_msg}" if not kmp_ok else "")
                    kmp_ok = False
            except Exception as exc:
                kmp_ok, kmp_msg = False, f"KMP_CHECK_ERROR: {exc}"
            steps["kmp_expect_actual"] = kmp_ok
            checks.append(("KMP expect/actual", kmp_ok))
            if not kmp_ok:
                diagnostics["KMP expect/actual"] = kmp_msg
            elif verbose:
                live_print(f"[OK] KMP parity: {kmp_msg}")

        # 7. Optional Roborazzi uitree bounds & SARIF/BuildHealth static health (silent skip when absent)
        try:
            ui_surfaces = {"COMPOSE_UI"} if any(p.endswith((".kt", ".xml")) for p in rel_paths) else set()
            robo = auto_collect_after_unit_tests(repo_res, ui_surfaces)
            if isinstance(robo, dict):
                robo_ok = robo.get("status") == "PASS"
                steps["roborazzi_ui"] = robo_ok
                checks.append(("Roborazzi UI tree", robo_ok))
                if not robo_ok:
                    diagnostics["Roborazzi UI tree"] = str(robo.get("detail") or "Roborazzi bounds failure")
        except Exception:
            pass

        try:
            sh_ok, sh_msg, sh_details = check_task_static_health(repo_res, rel_paths)
            if sh_details.get("active"):
                steps["static_health"] = sh_ok
                checks.append(("static health", sh_ok))
                if not sh_ok:
                    diagnostics["static health"] = sh_msg
        except (ImportError, OSError, ValueError, ValidationError):
            pass

        # 8. Performance & ANR static guard (Kotlin delta)
        try:
            perf_ok, perf_msg, perf_details = scan_perf_paths(repo_res, rel_paths)
            steps["perf_guard"] = perf_ok
            checks.append(("perf guard", perf_ok))
            if not perf_ok:
                diagnostics["perf guard"] = perf_msg
            elif verbose and perf_details.get("warnings"):
                live_print(f"[WARN] perf guard ({perf_details['warnings']} advisory):\n{perf_msg}")
            elif verbose:
                live_print(f"[OK] Perf guard: {perf_msg}")
        except (ImportError, OSError, ValueError) as exc:
            steps["perf_guard"] = False
            checks.append(("perf guard", False))
            diagnostics["perf guard"] = f"PERF_GUARD_ERROR: {exc}"

        # 8b. AI-slop guard: unused private vals, commented-out code blocks, duplicate function bodies
        try:
            slop_ok, slop_msg, slop_details = scan_slop(
                repo_res,
                rel_paths,
                staged=bool(staged and not all_files and not explicit_files),
                all_files=all_files,
                strict=strict_slop,
            )
            steps["slop_guard"] = slop_ok
            checks.append(("slop guard", slop_ok))
            if not slop_ok:
                diagnostics["slop guard"] = slop_msg
            elif verbose and slop_details.get("warnings"):
                live_print(f"[WARN] slop guard ({slop_details['warnings']} advisory):\n{slop_msg}")
            elif verbose:
                live_print(f"[OK] Slop guard: {slop_msg}")
        except (ImportError, OSError, ValueError) as exc:
            steps["slop_guard"] = False
            checks.append(("slop guard", False))
            diagnostics["slop guard"] = f"SLOP_GUARD_ERROR: {exc}"

    # 9. Project-local custom lint rules (.agents/project-context/custom-lint-rules.json)
    try:
        cust_ok, cust_msg, cust_details = run_custom_rules(repo_res, rel_paths)
        if cust_details.get("active"):
            steps["custom_lint_rules"] = cust_ok
            checks.append(("custom lint rules", cust_ok))
            if not cust_ok:
                diagnostics["custom lint rules"] = cust_msg
            elif verbose and cust_details.get("warnings"):
                live_print(f"[WARN] custom lint rules ({cust_details['warnings']} advisory):\n{cust_msg}")
            elif verbose:
                live_print(f"[OK] Custom lint rules: {cust_msg}")
        elif "error" in str(cust_msg).lower():
            steps["custom_lint_rules"] = False
            checks.append(("custom lint rules", False))
            diagnostics["custom lint rules"] = cust_msg
    except (OSError, ValueError) as exc:
        steps["custom_lint_rules"] = False
        checks.append(("custom lint rules", False))
        diagnostics["custom lint rules"] = f"CUSTOM_RULES_ERROR: {exc}"

    # 10. Auto-sync UI Neural Map topology & prune deleted screens on UI/Nav/Theme edits (skip --staged/--all)
    if not staged and not all_files and (rel_paths or deleted_rels):
        try:
            import ui_map as _ui_map

            um_res = _ui_map.auto_sync_graph_if_ui_delta(repo_res, rel_paths, deleted_rels)
            if isinstance(um_res, dict) and um_res.get("status") == "PASS":
                um_c = um_res.get("counts") or {}
                um_d = um_res.get("delta") or {}
                steps["ui_map_auto_sync"] = {
                    "screens": int(um_c.get("screens", 0)),
                    "overlays": int(um_c.get("overlays", 0)),
                    "components": int(um_c.get("components", 0)),
                    "delta": um_d,
                }
                if verbose:
                    live_print(
                        f"[OK] UI Map auto-synced (graph): {um_c.get('screens', 0)} screens, "
                        f"{um_c.get('overlays', 0)} overlays, {um_c.get('components', 0)} components "
                        f"(+{um_d.get('added', 0)} ~{um_d.get('modified', 0)} -{um_d.get('deleted', 0)}, "
                        f"pruned={um_d.get('pruned_files', 0)})"
                    )
        except Exception:
            pass

    failed = [name for name, ok in checks if not ok]
    overall_pass = not failed
    if overall_pass and not no_cache and not all_files:
        try:
            c_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(c_path, {"schema_version": 2, "cache_key": cache_key})
        except OSError:
            pass

    if verbose:
        live_print("\n==================================================")
        if overall_pass:
            live_print(f"[SUCCESS] PREFLIGHT PASSED ({len(checks)} static gate check(s)).")
        else:
            live_print(f"[FAIL] PREFLIGHT FAILED ({len(failed)}/{len(checks)}): {', '.join(failed)}")
            for title, detail in diagnostics.items():
                live_print(f"\n[FAIL] {title}:\n{detail}")

    return {
        "schema_version": 2,
        "producer": "preflight_check",
        "status": "PASS" if overall_pass else "FAIL",
        "exit_code": 0 if overall_pass else 1,
        "git_sha": git_head,
        "staged": staged,
        "empty_diff": False,
        "changed_files": rel_paths,
        "failed_checks": failed,
        "steps": steps,
        "diagnostics": diagnostics,
        "detail": "" if overall_pass else "failed: " + ", ".join(failed),
    }


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Run zero-token deterministic Android/KMP static gates")
    parser.add_argument("--repo", default=str(REPO), help="Target repository root")
    parser.add_argument("--staged", action="store_true", help="Inspect only git staged changes (ideal for pre-commit)")
    parser.add_argument("--all", action="store_true", help="Scan all repository source/resource files")
    parser.add_argument("--files", nargs="+", help="Explicit file paths to inspect")
    parser.add_argument("--no-cache", action="store_true", help="Disable TEST_ONLY / production-fingerprint cache")
    parser.add_argument("--allow-test-edits", action="store_true", help="Downgrade critical test-tampering blocks to advisories")
    parser.add_argument("--strict-slop", action="store_true", help="Treat slop guard findings (unused private vals, commented code, duplicates) as blocking")
    parser.add_argument("--init-custom-rules", action="store_true", help="Scaffold starter .agents/project-context/custom-lint-rules.json and exit")
    parser.add_argument("--diagnostic", action="store_true", help="Compatibility flag (no-op in stateless v2)")
    parser.add_argument("--json", action="store_true", help="Emit structured JSON summary")
    args, _unknown = parser.parse_known_args(argv)

    if args.init_custom_rules:
        import re as _re
        target_repo = Path(args.repo).resolve()
        pkg_prefix = ""
        target_prod = target_repo / ".agents" / "scripts" / "_product.py"
        if target_prod.is_file():
            try:
                prod_txt = target_prod.read_text(encoding="utf-8", errors="ignore")
                m_app = _re.search(r'^APPLICATION_ID\s*=\s*["\']([^"\']*)["\']', prod_txt, _re.M)
                if m_app and m_app.group(1).strip() and m_app.group(1).strip() != "com.example.app":
                    pkg_prefix = _re.sub(r"\.debug$", "", m_app.group(1).strip())
                else:
                    m_pkg = _re.search(r'^PACKAGE_PREFIX\s*=\s*["\']([^"\']*)["\']', prod_txt, _re.M)
                    if m_pkg:
                        pkg_prefix = m_pkg.group(1).strip()
            except OSError:
                pass
        out_path, created = scaffold_starter_custom_rules(target_repo, package_prefix=pkg_prefix)
        payload = {"status": "PASS", "created": created, "path": str(out_path)}
        if args.json:
            print(json.dumps(payload, ensure_ascii=False))
        else:
            print(f"[CUSTOM-RULES] {'Created' if created else 'Already exists'}: {out_path}")
        return 0

    result = run_checks(
        Path(args.repo),
        staged=bool(args.staged),
        all_files=bool(args.all),
        explicit_files=args.files,
        no_cache=bool(args.no_cache),
        allow_test_edits=bool(args.allow_test_edits),
        strict_slop=bool(args.strict_slop),
        verbose=not args.json,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return int(result["exit_code"])


if __name__ == "__main__":
    raise SystemExit(main())
