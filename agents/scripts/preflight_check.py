"""Offline preflight: hook integrity plus policy-selected deterministic checks.

Usage: python .agents/scripts/preflight_check.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _gate_results import current_head_sha, write_gate_result  # noqa: E402
from _live_process import enable_line_buffered_stdio, live_print, run_streaming, step_progress, sublog  # noqa: E402
from _repo_files import REPO, changed_paths, working_tree_fingerprint  # noqa: E402
from room_guard import check_room_working_tree  # noqa: E402
from change_classifier import classify  # noqa: E402
from mutation_guard import active_plan  # noqa: E402
from _vnext_common import ValidationError, atomic_write_json, canonical_sha256, read_json, sha256_bytes  # noqa: E402
from workflow import state_root, task_dir  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent


def _preflight_cache_path(repo: Path) -> Path | None:
    for state_dir in (repo / ".agents" / "state", repo / "agents" / "state"):
        if state_dir.is_dir():
            return state_dir / "cache" / "preflight-cache.json"
    return None


def _preflight_engine_fingerprint(repo: Path) -> str:
    h = hashlib.sha256()
    for name in (
        "preflight_check.py",
        "fast_kt_lint.py",
        "check_strings.py",
        "_modules.py",
        "architecture_drift.py",
        "room_guard.py",
        "exported_component_guard.py",
        "static_health_bridge.py",
    ):
        fp = SCRIPTS_DIR / name
        if fp.is_file():
            try:
                st = fp.stat()
                h.update(f"{name}:{st.st_mtime_ns}:{st.st_size};".encode("utf-8"))
            except OSError:
                pass
    for ver_rel in (".agents/VERSION", "agents/VERSION"):
        vp = repo / ver_rel
        if vp.is_file():
            try:
                h.update(f"{ver_rel}:{vp.read_text(encoding='utf-8', errors='replace').strip()};".encode("utf-8"))
            except OSError:
                pass
    return h.hexdigest()[:32]


def _production_files_fingerprint(repo: Path, rel_paths: list[str]) -> tuple[str, list[str]]:
    from _modules import is_kmp_or_android_test_path
    from delivery_manifest import is_delivery_relevant

    prod_records: list[list[str]] = []
    test_paths: list[str] = []
    for raw_rel in sorted({str(p).replace("\\", "/").strip("/") for p in rel_paths if str(p).strip()}):
        if not is_delivery_relevant(raw_rel):
            continue
        if is_kmp_or_android_test_path(raw_rel):
            test_paths.append(raw_rel)
            continue
        target = repo / raw_rel
        if target.is_file() and not target.is_symlink():
            try:
                digest = sha256_bytes(target.read_bytes())
            except OSError:
                digest = "UNREADABLE"
            prod_records.append([raw_rel, "FILE", digest])
        else:
            prod_records.append([raw_rel, "MISSING", ""])
    return canonical_sha256(prod_records), test_paths


def _can_use_preflight_cache(*, diagnostic: bool, evidence_blocked: bool, no_cache_flag: bool, cache_path: Path | None) -> bool:
    if diagnostic or evidence_blocked or no_cache_flag or cache_path is None:
        return False
    if os.environ.get("HARNESS_PREFLIGHT_NO_CACHE") == "1" or os.environ.get("HARNESS_HOOK_SELFTEST_ACTIVE") == "1":
        return False
    for fn in (run_step, check_room_working_tree, run_streaming, classify):
        if type(fn).__module__ == "unittest.mock":
            return False
    if getattr(run_step, "__module__", "") != __name__ or getattr(run_streaming, "__module__", "") != "_live_process":
        return False
    return True


def _run_static_gate_in_process(
    script_name: str,
    target_repo: Path,
    extra_args: list[str] | None = None,
) -> tuple[int, str] | None:
    """Execute `check_strings.py` and `fast_kt_lint.py` in-memory without spawning extra Python processes."""
    if script_name not in {"check_strings.py", "fast_kt_lint.py"}:
        return None
    if getattr(run_streaming, "__module__", "") != "_live_process":
        # Respect test mocks on `preflight_check.run_streaming`
        return None
    import contextlib
    import io
    import _repo_files

    buf = io.StringIO()
    saved_env_repo = os.environ.get("HARNESS_REPO")
    saved_rf_repo = _repo_files.REPO
    saved_cwd = Path.cwd()
    os.environ["HARNESS_REPO"] = str(target_repo)
    _repo_files.REPO = target_repo
    try:
        os.chdir(target_repo)
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
            if script_name == "check_strings.py":
                import check_strings
                saved_cs_repo = check_strings.REPO
                check_strings.REPO = target_repo
                try:
                    rc = int(check_strings.main(list(extra_args or []), repo=target_repo))
                finally:
                    check_strings.REPO = saved_cs_repo
            else:
                import fast_kt_lint
                rc = int(fast_kt_lint.main(list(extra_args or []), repo_override=target_repo))
    except SystemExit as exc:
        rc = int(exc.code) if isinstance(exc.code, int) else (1 if exc.code else 0)
    finally:
        try:
            os.chdir(saved_cwd)
        except OSError:
            pass
        _repo_files.REPO = saved_rf_repo
        if saved_env_repo is None:
            os.environ.pop("HARNESS_REPO", None)
        else:
            os.environ["HARNESS_REPO"] = saved_env_repo
    return rc, buf.getvalue()


def run_step(
    title: str,
    script_name: str,
    cwd: Path | None = None,
    *,
    diagnostics: dict | None = None,
    extra_args: list[str] | None = None,
) -> int:
    target_cwd = (cwd or REPO).resolve()
    with step_progress(title):
        in_proc = _run_static_gate_in_process(script_name, target_cwd, extra_args=extra_args)
        if in_proc is not None:
            code, output = in_proc
            if diagnostics is None and output:
                for ln in output.splitlines():
                    if ln.strip():
                        live_print(ln)
        else:
            code, output, _ = run_streaming(
                [sys.executable, str(SCRIPTS_DIR / script_name), *list(extra_args or [])],
                cwd=str(target_cwd),
                heartbeat_sec=10.0,
                should_echo=lambda line: bool(line.strip()),
                label=script_name,
                echo=diagnostics is None,
            )
    if code and diagnostics is not None:
        diagnostics[title] = output.strip() or f"{script_name} failed with exit code {code}; no output was produced."
    return code


def main(argv: list[str] | None = None, *, _out_diagnostics: dict[str, str] | None = None) -> int:
    enable_line_buffered_stdio()
    args_list = sys.argv[1:] if argv is None else argv
    if any(arg in {"-h", "--help"} for arg in args_list):
        print(
            "Usage: python .agents/harness.py preflight [--repo <path>] [--task-id|--task <id>] [--diagnostic] [--no-cache] [--json]\n\n"
            "Run zero-token deterministic preflight verification (string parity, Room migrations,\n"
            "plan authority, architecture drift, exported components, KMP expect/actual, and fast lint)."
        )
        return 0
    diagnostic = "--diagnostic" in args_list
    json_output = "--json" in args_list
    no_cache_flag = "--no-cache" in args_list
    repo_target = REPO
    explicit_repo = False
    task_id_arg = ""
    for idx, arg in enumerate(args_list):
        if arg == "--repo" and idx + 1 < len(args_list):
            repo_target = Path(args_list[idx + 1]).resolve()
            explicit_repo = True
            os.environ["HARNESS_REPO"] = str(repo_target)
            import _repo_files
            _repo_files.REPO = repo_target
        elif arg.startswith("--repo="):
            repo_target = Path(arg.split("=", 1)[1]).resolve()
            explicit_repo = True
            os.environ["HARNESS_REPO"] = str(repo_target)
            import _repo_files
            _repo_files.REPO = repo_target
        elif arg in {"--task-id", "--task"} and idx + 1 < len(args_list):
            task_id_arg = args_list[idx + 1]
        elif arg.startswith("--task-id=") or arg.startswith("--task="):
            task_id_arg = arg.split("=", 1)[1]
    _env_results = os.environ.get("HARNESS_RESULTS_DIR", "").strip()
    if _env_results and not explicit_repo:
        _gr_dir = Path(_env_results)
    elif (repo_target / ".agents").is_dir():
        _gr_dir = repo_target / ".agents" / "state" / "results"
    else:
        _gr_dir = repo_target / "agents" / "state" / "results"
    if json_output:
        import contextlib
        import io
        import json as _json
        _buf = io.StringIO()
        _diag_out: dict[str, str] = {}
        with contextlib.redirect_stdout(_buf), contextlib.redirect_stderr(_buf):
            _rc = main([a for a in args_list if a != "--json"], _out_diagnostics=_diag_out)
        from _gate_results import read_gate_result
        _payload = read_gate_result("preflight", results_dir_override=_gr_dir) or {"status": "PASS" if _rc == 0 else "FAIL", "exit_code": _rc}
        _payload = dict(_payload, exit_code=_rc)
        if _rc != 0:
            if _diag_out:
                _payload["diagnostics"] = _diag_out
            _payload["log_tail"] = "\n".join(_buf.getvalue().splitlines()[-200:])
        print(_json.dumps(_payload, ensure_ascii=False, indent=2))
        return _rc

    live_print("==================================================")
    live_print("[Preflight] Harness preflight verification")
    live_print("==================================================")

    diagnostics: dict[str, str] = {}
    extra_checks: list[tuple[str, bool]] = []
    evidence_blocked = False

    def execute_step(name: str, title: str, script: str, *, extra_args: list[str] | None = None) -> int:
        try:
            return run_step(title, script, cwd=repo_target, diagnostics=diagnostics, extra_args=extra_args)
        except Exception as exc:
            diagnostics[name] = f"CHECK_EXECUTION_ERROR: {exc}"
            return 1

    try:
        modified = [p.relative_to(repo_target).as_posix() for p in changed_paths(repo=repo_target)]
    except Exception as exc:
        modified = []
        diagnostics["change inventory"] = str(exc)
        extra_checks.append(("change inventory", False))
    live_print(f"[*] Working-tree files (including untracked): {len(modified)}")

    selected_gates = {"preflight", "localization", "room"}
    task_changes: list | None = None
    task_id = ""
    plan: dict = {}
    current: dict = {}
    policy_obj: dict = {}
    task_manifest: dict = {}
    if os.environ.get("HARNESS_HOOK_SELFTEST_ACTIVE") != "1":
        # Stale engines cannot append proof to an immutable attempt chain.
        # Still collect independent read-only diagnostics; never publish evidence.
        try:
            if task_id_arg:
                from workflow import _load_plan
                plan = _load_plan(repo_target, task_id_arg)
            else:
                plan = active_plan(repo_target, allow_missing=True) or {}
            if plan.get("status") == "VERIFYING":
                from workflow import verification_engine_freshness
                active_id = str(plan.get("task_id") or "")
                current = read_json(task_dir(repo_target, active_id) / "current-run.json")
                engine = verification_engine_freshness(repo_target, active_id, current)
                if not engine["fresh"]:
                    raise ValidationError(engine["reason"])
        except Exception as exc:
            evidence_blocked = True
            diagnostics["verification engine"] = str(exc) + ". Run task status --next and follow its recovery action before recording preflight."
            extra_checks.append(("verification engine", False))
    if not diagnostic and os.environ.get("HARNESS_HOOK_SELFTEST_ACTIVE") != "1":
        try:
            if task_id_arg:
                from workflow import _load_plan
                plan = _load_plan(repo_target, task_id_arg)
                task_id = task_id_arg
            else:
                plan = active_plan(repo_target)
                task_id = str(plan.get("task_id") or "")
            if task_id:
                from workflow import load_task_baseline, build_task_manifest
                from delivery_manifest import assert_no_unresolved_conflicts
                base = load_task_baseline(repo_target, task_id)
                assert_no_unresolved_conflicts(repo_target, base, extra_paths=(plan.get("expected_files") if plan else None))
                if base:
                    task_manifest = build_task_manifest(repo_target, base)
                    task_changes = task_manifest.get("task_changes")
                t_dir = task_dir(repo_target, task_id)
                current_p = t_dir / "current-run.json"
                if current_p.is_file():
                    current = read_json(current_p)
                    policy_obj = read_json(Path(current["policy"]))
                    selected_gates = set(policy_obj.get("gates") or [])
                else:
                    prelim_p = t_dir / "preliminary-policy.json"
                    if prelim_p.is_file():
                        policy_obj = read_json(prelim_p)
                        selected_gates = set(policy_obj.get("gates") or [])
        except Exception as exc:
            selected_gates = {"preflight", "localization", "room"}
            task_changes = None
            evidence_blocked = True
            diagnostics["policy selection"] = f"POLICY_SELECTION_ERROR: {exc}"
            extra_checks.append(("policy selection", False))

    reused_frozen_policy = False
    if (
        current
        and policy_obj
        and task_manifest
        and policy_obj.get("severity")
        and isinstance(policy_obj.get("surfaces"), list)
        and (
            (current.get("delivery_snapshot_sha256") and current.get("delivery_snapshot_sha256") == task_manifest.get("delivery_snapshot_sha256"))
            or (current.get("task_change_set_sha256") and current.get("task_change_set_sha256") == task_manifest.get("task_change_set_sha256"))
        )
    ):
        classification = {"severity": str(policy_obj["severity"]), "surfaces": list(policy_obj["surfaces"])}
        reused_frozen_policy = True
    if not reused_frozen_policy:
        try:
            if task_changes is not None:
                include_idx = not (plan.get("status") == "VERIFYING" and "room" not in selected_gates)
                classification = classify(repo_target, task_id=task_id or None, task_changes=task_changes, include_type_index=include_idx)
            else:
                classification = classify(repo_target)
        except Exception as exc:
            classification = {"severity": "HIGH", "surfaces": []}
            diagnostics["classification"] = f"CLASSIFICATION_ERROR: {exc}"
            extra_checks.append(("classification", False))
    risk_tier_name = classification["severity"]
    task_surfaces = set(classification.get("surfaces") or [])

    task_change_paths = [
        (p.get("path", "") if isinstance(p, dict) else str(p))
        for p in (task_changes or [])
        if (p.get("path", "") if isinstance(p, dict) else str(p))
    ] if task_changes is not None else None

    task_touches_room = bool(
        task_surfaces & {"PERSISTENCE", "ROOM_SCHEMA"}
        or (task_change_paths and any("room" in p.lower() or "dao" in p.lower() or "entity" in p.lower() or "database" in p.lower() for p in task_change_paths))
    )

    git_head = current_head_sha(repo_target)
    cache_path = _preflight_cache_path(repo_target)
    use_cache = _can_use_preflight_cache(
        diagnostic=diagnostic,
        evidence_blocked=evidence_blocked,
        no_cache_flag=no_cache_flag,
        cache_path=cache_path,
    )
    all_scope_paths = sorted(set(modified) | set(task_change_paths or []))
    prod_fp, test_only_paths = _production_files_fingerprint(repo_target, all_scope_paths)
    plan_sha = str(plan.get("plan_sha256") or "") if isinstance(plan, dict) else ""
    arch_contract = (plan.get("architecture_contract") if isinstance(plan, dict) else None) or {}
    arch_contract_hash = str(arch_contract.get("contract_sha256") or canonical_sha256(arch_contract)) if arch_contract else ""
    cache_key = canonical_sha256({
        "schema_version": 1,
        "engine": _preflight_engine_fingerprint(repo_target),
        "git_head": git_head,
        "task_id": task_id,
        "plan_sha256": plan_sha,
        "arch_contract_hash": arch_contract_hash,
        "selected_gates": sorted(selected_gates),
        "strict_kdoc": os.environ.get("HARNESS_STRICT_KDOC", ""),
        "strict_unused": os.environ.get("HARNESS_STRICT_UNUSED", ""),
        "prod_fp": prod_fp,
    }) if (use_cache or (not diagnostic and not evidence_blocked and cache_path is not None and not no_cache_flag)) else ""
    cached_entry: dict | None = None
    if use_cache and cache_path is not None and cache_path.is_file():
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8", errors="replace"))
            if isinstance(loaded, dict) and loaded.get("schema_version") == 1 and loaded.get("cache_key") == cache_key:
                cached_entry = loaded
        except (OSError, ValueError, TypeError):
            cached_entry = None

    skip_hook = diagnostic or evidence_blocked or "--skip-hook-selftest" in args_list or os.environ.get("HARNESS_HOOK_SELFTEST_ACTIVE") == "1"
    if evidence_blocked:
        sublog("[SKIP] Hook selftest proof cannot be recorded until the verification/policy blocker is resolved; collecting independent diagnostics.")
    hook_code = 0 if skip_hook else execute_step("hook selftest", "0. Hook selftest (cached)", "ensure_hook_selftest.py")

    if cached_entry is not None:
        with step_progress("1. String parity"):
            str_code = 0
            sublog("[OK] (cached: production files unchanged; TEST_ONLY delta)")
        with step_progress("2. Room Database Migrations"):
            db_ok = True
            db_msg = str(cached_entry.get("db_msg") or "cached: production files unchanged; TEST_ONLY delta")
            sublog(f"[OK] ({db_msg})")
        test_code_paths = [
            p for p in test_only_paths
            if p.lower().endswith((".kt", ".java", ".swift")) and (repo_target / p).is_file()
        ]
        if not (selected_gates - {"manifest", "preflight", "localization", "room"}) or not test_code_paths:
            with step_progress("3. Kotlin Syntax & Architectural Rules (Fast Lint)"):
                lint_code = 0
                sublog("[OK] no modified test code files to lint (production files cached)")
        else:
            lint_code = execute_step(
                "Kotlin lint",
                "3. Kotlin Syntax & Architectural Rules (Fast Lint)",
                "fast_kt_lint.py",
                extra_args=test_code_paths,
            )
    else:
        str_code = execute_step("string parity", "1. String parity", "check_strings.py") if "localization" in selected_gates else 0

        with step_progress("2. Room Database Migrations"):
            if "room" not in selected_gates:
                db_ok, db_msg = True, "not required by policy"
            elif task_changes is not None and not task_touches_room:
                db_ok, db_msg = True, "room check not required for current task changes"
            else:
                task_paths = task_change_paths if task_change_paths is not None else None
                try:
                    db_ok, db_msg = check_room_working_tree(repo_target, paths=task_paths)
                except Exception as exc:
                    db_ok, db_msg = False, f"ROOM_CHECK_ERROR: {exc}"
            if not db_ok:
                diagnostics["Room migrations"] = db_msg
            sublog(f"[{'OK' if db_ok else 'FAIL'}] {db_msg}")

        lint_code = execute_step("Kotlin lint", "3. Kotlin Syntax & Architectural Rules (Fast Lint)", "fast_kt_lint.py") if selected_gates - {"manifest", "preflight", "localization", "room"} else 0

    with step_progress("4. Approved plan authority"):
        if diagnostic:
            risk_ok, risk_msg = True, "diagnostic mode; task approval is checked only during delivery preflight"
        elif os.environ.get("HARNESS_HOOK_SELFTEST_ACTIVE") == "1":
            risk_ok, risk_msg = True, "selftest fixture"
        else:
            try:
                if task_id_arg:
                    from workflow import _load_plan
                    plan = _load_plan(repo_target, task_id_arg)
                else:
                    plan = active_plan(repo_target)
                approval = plan.get("approval") or {}
                risk_ok = (
                    plan.get("status") in ("IMPLEMENTING", "VERIFYING")
                    and plan.get("execution_nonce")
                    and plan.get("execution_nonce") == approval.get("single_use_nonce")
                    and approval.get("plan_sha256") == plan.get("plan_sha256")
                )
                risk_msg = "approved task plan is active" if risk_ok else "active task approval is missing or stale"
            except Exception as exc:
                risk_ok, risk_msg = False, str(exc)
        if not risk_ok:
            diagnostics["plan authority"] = risk_msg
        sublog(f"[{'OK' if risk_ok else 'FAIL'}] [{risk_tier_name}] {risk_msg}")

    # 5. Architecture Drift Verification (Fast Drift Check)
    with step_progress("5. Architecture Drift Check"):
        if cached_entry is not None:
            arch_ok = True
            arch_msg = str(cached_entry.get("arch_msg") or "cached: production files unchanged; TEST_ONLY delta")
        else:
            arch_ok = True
            arch_msg = "no architecture contract bound (exempted)"
            if not diagnostic and os.environ.get("HARNESS_HOOK_SELFTEST_ACTIVE") != "1":
                contract = None
                try:
                    if task_id_arg:
                        from workflow import _load_plan
                        plan = _load_plan(repo_target, task_id_arg)
                    else:
                        plan = active_plan(repo_target)
                    contract = plan.get("architecture_contract")
                except Exception as exc:
                    contract = None
                    arch_ok, arch_msg = False, f"ARCHITECTURE_PLAN_READ_ERROR: {exc}"

                if contract:
                    try:
                        from architecture_drift import check_architecture_drift
                        arch_ok, arch_msg, _ = check_architecture_drift(
                            repo_target,
                            contract,
                            task_id=plan.get("task_id") if plan else None,
                            task_changes=task_changes,
                        )
                    except Exception as exc:
                        arch_ok = False
                        arch_msg = f"ARCHITECTURE_DRIFT_CHECK_ERROR: {exc}"
                elif arch_ok:
                    arch_ok = True
                    arch_msg = "no architecture contract bound (exempted)"
        if not arch_ok:
            diagnostics["architecture drift"] = arch_msg
        sublog(f"[{'OK' if arch_ok else 'FAIL'}] [ARCHITECTURE] {arch_msg}")

    with step_progress("6. Exported components"):
        if cached_entry is not None:
            exported_ok = True
            exported_msg = str(cached_entry.get("exported_msg") or "cached: production files unchanged; TEST_ONLY delta")
        else:
            manifest_paths = [p for p in (task_change_paths if task_change_paths is not None else modified) if p.endswith("AndroidManifest.xml")]
            if not manifest_paths:
                exported_ok, exported_msg = True, "no manifest change"
            else:
                try:
                    from exported_component_guard import check as check_exported
                    exported_ok, exported_msg = check_exported(repo_target, manifest_paths)
                except Exception as exc:
                    # A proof gate that cannot run fails closed.
                    exported_ok, exported_msg = False, f"EXPORTED_COMPONENT_CHECK_ERROR: {exc}"
        if not exported_ok:
            diagnostics["exported components"] = exported_msg
        sublog(f"[{'OK' if exported_ok else 'FAIL'}] {exported_msg}")

    if cached_entry is not None and "has_kmp_common" in cached_entry:
        has_kmp_common = bool(cached_entry["has_kmp_common"])
        kmp_detection_error = ""
        expect_ok = True
        if has_kmp_common:
            with step_progress("7. KMP expect/actual pairing"):
                sublog("[OK] (cached: production files unchanged; TEST_ONLY delta)")
    else:
        from _modules import check_kmp_common_main_purity, check_kmp_expect_actual_pairs, has_kmp_common_main
        try:
            has_kmp_common = has_kmp_common_main(repo_target)
            kmp_detection_error = ""
        except Exception as exc:
            has_kmp_common, kmp_detection_error = True, f"KMP_DETECTION_ERROR: {exc}"
        expect_ok = True
        if has_kmp_common:
            with step_progress("7. KMP expect/actual pairing"):
                try:
                    if kmp_detection_error:
                        raise ValidationError(kmp_detection_error)
                    kmp_paths = task_change_paths if task_change_paths is not None else modified
                    expect_ok, expect_msg = check_kmp_expect_actual_pairs(repo_target, kmp_paths)
                    purity_ok, purity_violations = check_kmp_common_main_purity(repo_target, kmp_paths)
                    if not purity_ok:
                        purity_msg = "KMP_COMMON_MAIN_PURITY_VIOLATION: " + "; ".join(purity_violations)
                        expect_msg = f"{purity_msg} | {expect_msg}" if not expect_ok else purity_msg
                        expect_ok = False
                except Exception as exc:
                    expect_ok, expect_msg = False, f"KMP_EXPECT_ACTUAL_CHECK_ERROR: {exc}"
                if not expect_ok:
                    diagnostics["KMP expect/actual"] = expect_msg
                sublog(f"[{'OK' if expect_ok else 'FAIL'}] {expect_msg}")

    static_health_active = False
    static_health_ok = True
    try:
        from static_health_bridge import check_task_static_health
        sh_paths = task_change_paths if task_change_paths is not None else modified
        static_health_ok, static_health_msg, static_health_details = check_task_static_health(repo_target, sh_paths)
        static_health_active = bool(static_health_details.get("active"))
        if static_health_active:
            with step_progress("8. Task-scoped static health (SARIF / BuildHealth)"):
                if not static_health_ok:
                    diagnostics["static health reports"] = static_health_msg
                sublog(f"[{'OK' if static_health_ok else 'FAIL'}] {static_health_msg}")
    except (ImportError, OSError, ValueError, ValidationError):
        static_health_active = False
        static_health_ok = True

    live_print("\n==================================================")
    overall_pass = (
        (hook_code == 0)
        and (str_code == 0)
        and db_ok
        and (lint_code == 0)
        and risk_ok
        and arch_ok
        and exported_ok
        and expect_ok
        and static_health_ok
        and not extra_checks
    )
    checks_list = [
        ("hook selftest", hook_code == 0),
        ("string parity", str_code == 0),
        ("Room migrations", db_ok),
        ("Kotlin lint", lint_code == 0),
        ("plan authority", risk_ok),
        ("architecture drift", arch_ok),
        ("exported components", exported_ok),
    ]
    if has_kmp_common:
        checks_list.append(("KMP expect/actual", expect_ok))
    if static_health_active:
        checks_list.append(("static health reports", static_health_ok))
    checks_list.extend(extra_checks)
    checks = tuple(checks_list)
    failed_checks = [name for name, ok in checks if not ok]
    common = {
        "schema_version": 2,
        "producer": "preflight_check",
        "status": "PASS" if overall_pass else "FAIL",
        "exit_code": 0 if overall_pass else 30 if evidence_blocked else 1,
        "git_sha": git_head,
        "working_tree_fingerprint": working_tree_fingerprint(repo_target),
        "failed_checks": failed_checks,
        "steps": {
            "hook_selftest": hook_code,
            "string_parity": str_code,
            "room_migrations": db_ok,
            "fast_kt_lint": lint_code,
            "risk_approval": risk_ok,
            "architecture_drift": arch_ok,
            "exported_components": exported_ok,
            "kmp_expect_actual": expect_ok,
        },
        "detail": "" if overall_pass else "failed: " + ", ".join(failed_checks),
    }
    if not diagnostic and not evidence_blocked:
        write_gate_result("preflight", common, results_dir_override=_gr_dir)
        if "localization" in selected_gates:
            write_gate_result("localization", {
                **common, "producer": "check_strings", "status": "PASS" if str_code == 0 else "FAIL",
                "exit_code": str_code, "detail": "string parity and localization gate",
            }, results_dir_override=_gr_dir)
        if "room" in selected_gates:
            write_gate_result("room", {
                **common, "producer": "room_guard", "status": "PASS" if db_ok else "FAIL",
                "exit_code": 0 if db_ok else 1, "detail": db_msg,
            }, results_dir_override=_gr_dir)
    if _out_diagnostics is not None:
        _out_diagnostics.update(diagnostics)
    if overall_pass:
        if use_cache and cache_path is not None and cache_key:
            try:
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_json(cache_path, {
                    "schema_version": 1,
                    "cache_key": cache_key,
                    "has_kmp_common": has_kmp_common,
                    "db_msg": db_msg,
                    "arch_msg": arch_msg,
                    "exported_msg": exported_msg,
                })
            except OSError:
                pass
        live_print(f"[SUCCESS] PREFLIGHT PASSED: ready for review packaging ({len(checks)} checks).")
        return 0
    live_print(
        f"[FAIL] PREFLIGHT FAILED ({len(failed_checks)} of {len(checks)} checks): {', '.join(failed_checks)}. "
        "Fix the issues above before review packaging."
    )
    for name, message in diagnostics.items():
        live_print(f"\n[FAIL] {name}:\n{message}")
    return 30 if evidence_blocked else 1


if __name__ == "__main__":
    sys.exit(main())
