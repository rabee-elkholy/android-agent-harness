"""Read-only verifier for one approved plan and immutable delivery run."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _vnext_common import HarnessError, ValidationError, canonical_sha256, read_json, sha256_file  # noqa: E402
from delivery_manifest import build_manifest  # noqa: E402
from change_classifier import classify  # noqa: E402
from evidence_store import EvidenceStore  # noqa: E402
from plan_authority import changed_file_paths, changed_modules, check_material_drift, plan_payload, validate_plan_hash  # noqa: E402
from artifact_set import verify_artifact_set  # noqa: E402
from review_policy import decide, decide_later_round  # noqa: E402


SENSITIVE_SURFACES = {"BILLING", "AUTH", "SECURITY", "SENSITIVE_DATA", "CRYPTO"}
ALLOWED_PRODUCERS = {
    "unit_tests": {"run_tests_gate"},
    "preflight": {"preflight_check"},
    "localization": {"check_strings", "preflight_check"},
    "room": {"room_guard", "preflight_check"},
    "assemble": {"run_gradle_task"},
    "device_install": {"run_device"},
    "device_launch": {"run_device"},
    "device_signoff": {"developer_approval", "ask_question", "run_device"},
    "reviews": {"review_orchestrator", "developer_approval", "developer_override"},
    "review_override": {"developer_approval"},
    "sensitive_approval": {"developer_approval"},
    "red_evidence": {"run_tests_gate", "workflow", "developer_approval"},
    "mobile_validation_skip": {"developer_approval"},
}

RED_LOGIC_SURFACES = {"BUSINESS_LOGIC", "ROOM_SCHEMA", "PERSISTENCE"}
RED_PRESENTATIONAL_SURFACES = {"DOCS", "LOCALIZATION", "RESOURCE_UI"}
ALTERNATE_REPRODUCTION_KINDS = ("manual_repro", "device_repro", "log_repro")


def bug_requires_executable_red(plan: dict, surfaces, *, alternate_reproduction: bool) -> bool:
    """Single rule for whether a BUG task must carry a failing-test RED reproduction."""
    if str(plan.get("task_kind") or plan.get("kind") or "").upper() != "BUG":
        return False
    surface_set = set(surfaces or [])
    # A presentational-only defect (typo, colour, doc) has no failing unit test to capture.
    if surface_set and surface_set <= RED_PRESENTATIONAL_SURFACES:
        return False
    strategy = plan.get("test_strategy")
    declared_no_tests = isinstance(strategy, str) and strategy.strip().lower() in ("none", "")
    return not (declared_no_tests and (alternate_reproduction or not surface_set & RED_LOGIC_SURFACES))


def alternate_reproduction_recorded(task_directory: Path) -> bool:
    path = task_directory / "debug-evidence.json"
    if not path.is_file():
        return False
    try:
        entries = read_json(path).get("entries") or []
    except Exception:
        return False
    return any(str((e or {}).get("kind") or "").lower() in ALTERNATE_REPRODUCTION_KINDS for e in entries if isinstance(e, dict))


def co_authored_regression_test_verified(recorded_manifest: dict, store: EvidenceStore, snapshot: str, change_set: str, run_id: str, harness_version: str) -> bool:
    """True when a BUG task modified/added a test file alongside the fix and executed it in a passing unit_tests run."""
    from _modules import is_kmp_or_android_test_path

    raw_changes = recorded_manifest.get("task_changes") if "task_changes" in recorded_manifest else recorded_manifest.get("changes")
    test_paths = []
    for item in raw_changes or []:
        path = str((item or {}).get("path") if isinstance(item, dict) else item or "").replace("\\", "/")
        if path and is_kmp_or_android_test_path(path):
            test_paths.append(path)
    if not test_paths:
        return False
    unit_test_rec, ut_err = _validate_artifact(store, snapshot, change_set, run_id, "unit_tests", harness_version)
    if not unit_test_rec or ut_err is not None or str(unit_test_rec.get("status") or "").upper() != "PASS":
        return False
    ut_ev = unit_test_rec.get("evidence") or {}
    if ut_ev.get("new_regressions"):
        return False
    executed_tests = ut_ev.get("executed_tests")
    if not isinstance(executed_tests, list) or not executed_tests:
        return False
    stems = {Path(p).stem for p in test_paths if Path(p).stem}
    for executed in executed_tests:
        clean = str(executed or "").replace("#", ".").strip()
        if any(stem == clean or f".{stem}." in f".{clean}." or clean.startswith(f"{stem}.") for stem in stems):
            return True
    return False


def red_plan_hashes(task_directory: Path, plan: dict, plan_hash: str) -> set[str]:
    """Plan hashes a RED reproduction may be bound to: the current plan and every approved plan it revised.

    RED is captured once, before the fix; a later revision of the same task (scope added after review)
    does not undo that reproduction. Each archived plan must still match its own hash and task, so a
    rewritten history file breaks the chain instead of extending it.
    """
    accepted = {plan_hash}
    seen = {plan_hash}
    previous = str(plan.get("supersedes_plan_sha256") or "")
    while previous and previous not in seen:
        seen.add(previous)
        try:
            archived = read_json(task_directory / "plan-history" / f"{previous}.json")
        except Exception:
            break
        valid, archived_hash = validate_plan_hash(
            archived, archived.get("plan_sha256"), payload_fn=plan_payload, hash_fn=canonical_sha256
        )
        if not valid or archived_hash != previous or archived.get("task_id") != plan.get("task_id"):
            break
        if (archived.get("approval") or {}).get("plan_sha256") == previous:
            accepted.add(previous)
        previous = str(archived.get("supersedes_plan_sha256") or "")
    return accepted


def _configured_project_kind() -> str:
    try:
        from _product import PROJECT_KIND
        value = str(PROJECT_KIND or "application")
    except Exception:
        value = "application"
    return value if value in ("application", "library") else "application"




def _verify_manual_device_signoff(store, snapshot, change_set, run_id, harness_version, checks, reasons):
    signoff_rec, signoff_err = _validate_artifact(store, snapshot, change_set, run_id, "device_signoff", harness_version)
    if signoff_err:
        checks.append({"name": "device_signoff", "status": "FAIL", "detail": f"device verification sign-off is required: {signoff_err}"})
        reasons.append(f"device verification sign-off is required: {signoff_err}")
    else:
        signoff_ev = signoff_rec.get("evidence") or {}
        signoff_detail = "bound developer device signoff PASS"
        art_err = None
        if not signoff_ev.get("proof_reference_sha256") and not signoff_ev.get("proof_reference"):
            art_err = "device sign-off proof reference is missing"
        appr_source = str(signoff_ev.get("approval_source") or "")
        appr_tier = str(signoff_ev.get("enforcement_tier") or "")
        if appr_source and appr_source not in ("developer_terminal", "host_native", "conversation"):
            art_err = f"untrusted device signoff approval source: '{appr_source}'"
        elif appr_tier and appr_tier not in ("HARD_ENFORCED", "RULE_ENFORCED"):
            art_err = f"unsupported device signoff enforcement tier: '{appr_tier}'"
        elif appr_tier == "HARD_ENFORCED" and appr_source != "host_native":
            art_err = "device signoff enforcement tier overclaims its source (HARD_ENFORCED requires host_native)"

        # Exact artifact chain & device identity validation: assemble == install == signoff
        install_rec, _ = _validate_artifact(store, snapshot, change_set, run_id, "device_install", harness_version)
        if install_rec:
            install_ev = install_rec.get("evidence") or {}
            inst_sha = str(install_ev.get("artifact_set_sha256") or "")
            sign_sha = str(signoff_ev.get("artifact_set_sha256") or "")
            if inst_sha and sign_sha and inst_sha != sign_sha:
                art_err = f"device sign-off artifact mismatch: signoff ({sign_sha[:12]}) != device_install ({inst_sha[:12]})"
            inst_user = str(install_ev.get("target_user") or install_ev.get("user") or "")
            sign_user = str(signoff_ev.get("target_user") or signoff_ev.get("user") or "")
            if inst_user and sign_user and inst_user != sign_user:
                art_err = f"device sign-off target user mismatch: signoff ({sign_user}) != device_install ({inst_user})"
            inst_serial = str(install_ev.get("serial_sha256") or install_ev.get("serial_hash") or "")
            sign_serial = str(signoff_ev.get("serial_sha256") or signoff_ev.get("serial_hash") or "")
            if inst_serial and sign_serial and inst_serial != sign_serial:
                art_err = f"device sign-off serial mismatch: signoff ({sign_serial[:12]}) != device_install ({inst_serial[:12]})"
        if art_err:
            checks.append({"name": "device_signoff", "status": "FAIL", "detail": art_err})
            reasons.append(art_err)
        else:
            checks.append({"name": "device_signoff", "status": "PASS", "detail": signoff_detail})

def verify_task(repo: Path, task_id: str) -> dict:
    from workflow import task_dir, state_root
    directory = task_dir(repo, task_id)
    current = read_json(directory / "current-run.json")
    manifest_p = current.get("manifest")
    if manifest_p and Path(manifest_p).exists():
        manifest_path = Path(manifest_p)
    elif (directory / f"manifest-{current.get('run_id')}.json").exists():
        manifest_path = directory / f"manifest-{current.get('run_id')}.json"
    elif (directory / "manifest.json").exists():
        manifest_path = directory / "manifest.json"
    else:
        manifest_path = Path(manifest_p) if manifest_p else (directory / "manifest.json")

    policy_p = current.get("policy")
    if policy_p and Path(policy_p).exists():
        policy_path = Path(policy_p)
    elif (directory / f"policy-{current.get('run_id')}.json").exists():
        policy_path = directory / f"policy-{current.get('run_id')}.json"
    elif (directory / "policy.json").exists():
        policy_path = directory / "policy.json"
    else:
        policy_path = Path(policy_p) if policy_p else (directory / "policy.json")

    return verify(
        repo,
        plan_path=directory / "plan.json",
        policy_path=policy_path,
        manifest_path=manifest_path,
        state_root=state_root(repo),
        run_id=str(current["run_id"]),
    )


verify_delivery = verify_task



def _blocked(status: str, reasons: list[str], checks: list[dict]) -> dict:
    return {"schema_version": 1, "status": status, "blocked_by": reasons, "checks": checks}


def unit_test_retry_error(store: EvidenceStore, snapshot: str, run_id: str, record: dict) -> str | None:
    """Shared retry semantics for delivery verification and next-action routing."""
    try:
        origin = record.get('reused_from')
        if origin:
            source = store.read(snapshot, origin['run_id'], 'unit_tests')
            error = unit_test_retry_error(store, snapshot, origin['run_id'], source)
            if error:
                return 'unit_tests reuses invalid source evidence: ' + error
        history = store.read_attempts(snapshot, run_id, 'unit_tests') if record.get('attempt', 1) > 1 else [record]
    except ValidationError as exc:
        return str(exc)
    for historical in history:
        prior = historical.get('evidence') or {}
        if not isinstance(prior, dict):
            return 'unit_tests has malformed historical evidence'
        attempts = prior.get('attempts', [])
        if not isinstance(attempts, list) or len(attempts) > 2 or any(not isinstance(item, dict) for item in attempts):
            return 'unit_tests has malformed diagnostic attempts'
        if prior.get('suspected_flaky') or any(item.get('new_regressions') for item in attempts):
            return 'unit_tests contains an unresolved first-attempt regression or suspected flaky test; prepare a new verification run after investigation'
    return None


def _validate_artifact(
    store: EvidenceStore,
    snapshot: str,
    change_set: str,
    run_id: str,
    name: str,
    harness_version: str,
) -> tuple[dict | None, str | None]:
    try:
        record = store.read(snapshot, run_id, name)
    except ValidationError as exc:
        return None, str(exc)
    if record.get("change_set_sha256") != change_set:
        return None, f"{name} change-set mismatch"
    if record.get("producer") not in ALLOWED_PRODUCERS.get(name, set()):
        return None, f"{name} has an invalid producer"
    if record.get("schema_version") != 1:
        return None, f"{name} has an unsupported evidence schema"
    if record.get("harness_version") != harness_version:
        return None, f"{name} was produced by harness {record.get('harness_version')}, expected {harness_version}"
    if str(record.get("status") or "") == "ENV":
        return None, f"ENV:{name} is blocked by the environment"
    if str(record.get("status") or "") != "PASS":
        return None, f"{name} status is {record.get('status')}, not PASS"
    evidence = record.get('evidence') or {}
    if not isinstance(evidence, dict):
        return None, f'{name} has malformed evidence'
    if name == 'unit_tests':
        retry_error = unit_test_retry_error(store, snapshot, run_id, record)
        if retry_error:
            return None, retry_error
    if name == 'device_launch' and 'startup_probe' in evidence:
        probe = evidence['startup_probe']
        if not isinstance(probe, dict) or type(probe.get('schema_version')) is not int or probe['schema_version'] != 1 or any(
            probe.get(key) != 'PASS' for key in ('status', 'foreground', 'installed_artifact')
        ) or probe.get('hierarchy') not in ('OBSERVED', 'UNAVAILABLE') or probe.get('screen_assertion') not in ('PASS', 'NOT_REQUESTED'):
            return None, 'device_launch has invalid or unsuccessful startup evidence'
        selector_hash = probe.get('expected_resource_id_sha256')
        if (selector_hash is not None or probe['screen_assertion'] == 'PASS') and (
            not isinstance(selector_hash, str) or not re.fullmatch('[0-9a-f]{64}', selector_hash)
            or probe['screen_assertion'] != 'PASS' or probe['hierarchy'] != 'OBSERVED'):
            return None, 'device_launch did not prove its expected startup element'
    return record, None


def _validate_mobile_skip(
    store: EvidenceStore,
    snapshot: str,
    change_set: str,
    run_id: str,
    harness_version: str,
    plan_task_id: str | None = None,
    plan_sha256: str | None = None,
) -> tuple[dict | None, str | None]:
    try:
        record = store.read(snapshot, run_id, "mobile_validation_skip")
    except ValidationError:
        return None, None

    if str(record.get("status") or "") != "SKIPPED":
        return None, f"mobile_validation_skip status is {record.get('status')}, not SKIPPED"
    if record.get("schema_version") != 1:
        return None, "mobile_validation_skip has an unsupported evidence schema"
    if record.get("producer") not in ALLOWED_PRODUCERS.get("mobile_validation_skip", set()):
        return None, "mobile_validation_skip has an invalid producer"
    if record.get("harness_version") != harness_version:
        return None, f"mobile_validation_skip was produced by harness {record.get('harness_version')}, expected {harness_version}"
    if record.get("change_set_sha256") != change_set:
        return None, "mobile_validation_skip change-set mismatch"

    ev = record.get("evidence") or {}
    if not run_id or not ev.get("run_id") or ev.get("run_id") != run_id:
        return None, "mobile_validation_skip run_id mismatch"
    if not plan_task_id or not ev.get("task_id") or ev.get("task_id") != plan_task_id:
        return None, "mobile_validation_skip task_id mismatch"
    if not plan_sha256 or not ev.get("plan_sha256") or ev.get("plan_sha256") != plan_sha256:
        return None, "mobile_validation_skip plan_sha256 mismatch"
    if not snapshot or not ev.get("delivery_snapshot_sha256") or ev.get("delivery_snapshot_sha256") != snapshot:
        return None, "mobile_validation_skip delivery_snapshot_sha256 mismatch"
    if not change_set or not ev.get("change_set_sha256") or ev.get("change_set_sha256") != change_set:
        return None, "mobile_validation_skip change_set_sha256 mismatch"

    approval_source = str(ev.get("approval_source") or "")
    if approval_source not in {"host_native", "conversation", "developer_terminal"}:
        return None, "mobile_validation_skip approval source is invalid"

    tier = str(ev.get("enforcement_tier") or "")
    if tier not in {"HARD_ENFORCED", "RULE_ENFORCED"}:
        return None, "mobile_validation_skip enforcement tier is invalid"
    if tier == "HARD_ENFORCED" and approval_source != "host_native":
        return None, "mobile_validation_skip enforcement tier overclaims its source"

    proof_hash = str(ev.get("proof_reference_sha256") or "")
    if len(proof_hash) != 64 or any(c not in "0123456789abcdef" for c in proof_hash.lower()):
        return None, "mobile_validation_skip proof reference hash is missing or malformed"

    return record, None


def effective_mobile_validation_skip(
    store: EvidenceStore,
    snapshot: str,
    run_id: str,
    mobile_skip: dict | None,
) -> bool:
    """True when a valid mobile_validation_skip is active and not superseded by a later VERIFYING install."""
    if not isinstance(mobile_skip, dict) or str(mobile_skip.get("status") or "").upper() != "SKIPPED":
        return False
    try:
        device_install = store.read(snapshot, run_id, "device_install")
    except (OSError, ValueError, ValidationError):
        return True
    if not isinstance(device_install, dict):
        return True
    install_ev = device_install.get("evidence") or {}
    if install_ev.get("post_ready_check"):
        return True
    skip_sha = str(mobile_skip.get("artifact_sha256") or "")
    install_sha = str(device_install.get("artifact_sha256") or "")
    skip_ev = mobile_skip.get("evidence") or {}
    if skip_sha and str(install_ev.get("supersedes_mobile_skip_sha256") or "") == skip_sha:
        return False
    if install_sha and str(skip_ev.get("supersedes_device_install_sha256") or "") == install_sha:
        return True
    install_ts = str(device_install.get("created_at") or "")
    skip_ts = str(mobile_skip.get("created_at") or "")
    if install_ts and skip_ts and install_ts > skip_ts:
        return False
    return True


def policy_integrity_error(policy: dict, policy_path: Path) -> str | None:
    """Shared early check for the router and verifier; never repairs policy evidence."""
    if policy.get("policy_sha256") != canonical_sha256({k: v for k, v in policy.items() if k != "policy_sha256"}):
        return "policy artifact integrity mismatch"
    try:
        review_round = int(policy.get("review_round") or 1)
    except (ValueError, TypeError):
        return "policy review round is invalid"
    if review_round > 1:
        try:
            from _vnext_common import validate_id
            source = validate_id(str((policy.get("later_round_source") or {}).get("run_id") or ""))
            previous = read_json(policy_path.parent / f"policy-{source}.json")
            if previous.get("policy_sha256") != canonical_sha256({k: v for k, v in previous.items() if k != "policy_sha256"}):
                return "later-round policy source is invalid: previous policy integrity mismatch"
        except (OSError, ValueError, TypeError, AttributeError, ValidationError) as exc:
            return f"later-round policy source is invalid: {exc}"
    return None


def validate_policy_artifact(
    repo: Path,
    plan: dict,
    policy: dict,
    state_root: Path,
    policy_path: Path,
    current_change_set: str | None = None,
    task_changes: list[dict] | None = None,
) -> tuple[dict | None, str | None, str]:
    """Validate policy artifact integrity, status, classification freshness, and deterministic rules."""
    integrity_error = policy_integrity_error(policy, policy_path)
    if integrity_error:
        return None, integrity_error, "BLOCKED"
    if policy.get("classification_sha256") is None or policy.get("policy_sha256") != canonical_sha256(
        {k: v for k, v in policy.items() if k != "policy_sha256"}
    ):
        return None, "policy artifact integrity mismatch", "BLOCKED"
    if policy.get("status") == "USER_DECISION_REQUIRED":
        return None, "material UNKNOWN surface requires developer decision", "USER_DECISION_REQUIRED"
    if policy.get("status") != "PASS":
        return None, "policy or mandatory skill routing did not pass", "BLOCKED"
    from review_budget import effective_review_round_limit
    if int(policy.get("review_round") or 1) > effective_review_round_limit(repo, plan, policy):
        return None, "review round exceeds the developer-approved task round limit", "USER_DECISION_REQUIRED"
    current_classification = classify(repo, task_id=plan.get("task_id"), task_changes=task_changes)
    if current_classification.get("classification_sha256") != policy.get("classification_sha256"):
        return None, "current classification does not match the run policy", "STALE"
    configured_kind = _configured_project_kind()
    if policy.get("project_kind") != configured_kind:
        return None, "policy project kind does not match installed configuration", "BLOCKED"
    try:
        expected_policy = expected_policy_for(
            repo, plan, policy, state_root, policy_path, current_change_set=current_change_set,
            task_changes=task_changes, current_classification=current_classification,
        )
    except ValidationError as exc:
        if not str(exc).startswith("later-round policy source is invalid"):
            raise
        return None, str(exc), "BLOCKED"
    if expected_policy != policy:
        diff_keys = sorted(
            k for k in (set(expected_policy) | set(policy)) - {"policy_sha256"}
            if expected_policy.get(k) != policy.get(k)
        )
        detail_suffix = f" (mismatched keys: {', '.join(diff_keys)})" if diff_keys else ""
        return None, f"policy artifact does not match deterministic policy evaluation{detail_suffix}", "BLOCKED"
    return expected_policy, None, "PASS"


def expected_policy_for(
    repo: Path,
    plan: dict,
    policy: dict,
    state_root: Path,
    policy_path: Path,
    current_change_set: str | None = None,
    task_changes: list[dict] | None = None,
    current_classification: dict | None = None,
) -> dict:
    """Deterministic policy of ``plan`` on the same basis (first or later round) as ``policy``."""
    if current_classification is None:
        current_classification = classify(repo, task_id=plan.get("task_id"), task_changes=task_changes)
    agents_root = repo / ".agents" if (repo / ".agents" / "skills").is_dir() else Path(__file__).resolve().parents[1]
    configured_kind = _configured_project_kind()
    task_kind = str(plan.get("task_kind") or "FEATURE")
    expected_policy = decide(
        current_classification, agents_root / "skills", project_kind=configured_kind, task_kind=task_kind, plan=plan
    )
    if int(policy.get("review_round") or 1) > 1:
        basis = policy.get("later_round_source") or {}
        source_run_id = str(basis.get("run_id") or "")
        try:
            previous_policy = read_json(policy_path.parent / f"policy-{source_run_id}.json")
            if previous_policy.get("policy_sha256") != canonical_sha256(
                {key: value for key, value in previous_policy.items() if key != "policy_sha256"}
            ):
                raise ValidationError("previous policy integrity mismatch")
            source_reviews = EvidenceStore(state_root).read(
                str(basis.get("snapshot") or ""), source_run_id, "reviews",
            )
            if source_reviews.get("change_set_sha256") != basis.get("change_set"):
                raise ValidationError("previous review change-set mismatch")
            reviewed_roles = set((source_reviews.get("evidence") or {}).get("reviewers") or [])
            if reviewed_roles != set(previous_policy.get("reviewers") or []):
                raise ValidationError("previous reviewer coverage does not match its policy")
            passed_reviewers = [
                str(item.get("reviewer") or "")
                for item in (source_reviews.get("evidence") or {}).get("reports") or []
                if str(item.get("verdict") or "").upper() == "PASS"
            ]
            source_finding_owners = {
                str(item.get("reviewer") or "")
                for item in (source_reviews.get("evidence") or {}).get("blocking_findings") or []
                if isinstance(item, dict) and str(item.get("reviewer") or "")
            }
            recorded_finding_owners = {
                str(item)
                for item in (basis.get("finding_owners") or [])
                if isinstance(item, str) and item
            }
            previous_required = set(previous_policy.get("reviewers") or [])
            if not (source_finding_owners & previous_required) <= recorded_finding_owners:
                raise ValidationError("later-round policy omits blocking finding owners from source review run")
            finding_owners = sorted(source_finding_owners | recorded_finding_owners | set(plan.get("blocked_reviewers") or []) if not recorded_finding_owners and not source_finding_owners else source_finding_owners | recorded_finding_owners)
            # The narrowed round (P16) is recomputed from the same saved manifests, never read from the policy.
            from review_fix_delta import compute_fix_delta

            current_manifest_path = policy_path.with_name(policy_path.name.replace("policy-", "manifest-", 1))
            fix_delta = None
            if policy.get("fix_delta") is not None and current_manifest_path.is_file():
                fix_delta = compute_fix_delta(
                    repo, policy_path.parent, source_run_id, read_json(current_manifest_path), plan,
                    agents_root / "skills", configured_kind,
                )
                # Backward compatibility for in-flight pre-v1.5.4 / pre-v1.5.15 policies saved before
                # `production_changed_lines` or delta metadata fields existed: stripping absent optional
                # fields is strictly more conservative (runs a superset of reviewers), never weaker.
                if isinstance(fix_delta, dict) and isinstance(policy.get("fix_delta"), dict):
                    saved_fd = policy["fix_delta"]
                    compat_drop = {
                        k for k in ("production_changed_lines", "delta_surfaces", "delta_modules_count", "has_delete_or_rename")
                        if k in fix_delta and k not in saved_fd
                    }
                    if compat_drop:
                        fix_delta = {k: v for k, v in fix_delta.items() if k not in compat_drop}
            expected_policy = decide_later_round(
                current_classification,
                agents_root / "skills",
                previous_policy=previous_policy,
                finding_owners=finding_owners,
                passed_reviewers=passed_reviewers,
                source_snapshot=str(basis.get("snapshot") or ""),
                source_change_set=str(basis.get("change_set") or ""),
                source_run_id=source_run_id,
                round_number=int(policy.get("review_round")),
                project_kind=configured_kind,
                task_kind=task_kind,
                current_change_set=current_change_set,
                plan=plan,
                fix_delta=fix_delta,
            )
        except (ValidationError, OSError, ValueError, TypeError) as exc:
            raise ValidationError(f"later-round policy source is invalid: {exc}") from exc
    return expected_policy


def device_chain_errors(assemble: dict | None, install: dict | None, launch: dict | None) -> list[str]:
    reasons: list[str] = []
    if install or launch:
        assemble_evidence = (assemble or {}).get("evidence") or {}
        assembled_hash = str(
            assemble_evidence.get("artifact_set_sha256")
            or (assemble_evidence.get("artifact_set") or {}).get("artifact_set_sha256")
            or ""
        )
        installed_hash = str(((install or {}).get("evidence") or {}).get("artifact_set_sha256") or "")
        launched_hash = str(((launch or {}).get("evidence") or {}).get("artifact_set_sha256") or "")
        if not assembled_hash or assembled_hash != installed_hash or installed_hash != launched_hash:
            reasons.append("assemble/install/launch artifact-set chain mismatch")
        install_evidence = (install or {}).get("evidence") or {}
        launch_evidence = (launch or {}).get("evidence") or {}
        for field in ("serial_sha256", "target_user", "application_id"):
            if not install_evidence.get(field) or install_evidence.get(field) != launch_evidence.get(field):
                reasons.append(f"install/launch target identity mismatch: {field}")
        user = str(install_evidence.get("target_user") or "")
        if not user.isascii() or not user.isdecimal():
            reasons.append("install/launch must identify a numeric Android user")
        application_id = (assemble_evidence.get("artifact_set") or {}).get("application_id")
        if not application_id or application_id != install_evidence.get("application_id"):
            reasons.append("assemble/install application id mismatch")
        if launch_evidence.get("install_reference") != installed_hash:
            reasons.append("launch install reference mismatch")
    return reasons


def review_override_errors(policy: dict, evidence: dict) -> list[str]:
    """Why a developer review override cannot stand for this change (empty when it can)."""
    severity = str(policy.get("severity") or "").upper()
    sensitive = sorted(set(policy.get("surfaces") or []) & SENSITIVE_SURFACES)
    source = str(evidence.get("source") or "")
    if not evidence.get("developer_override"):
        return ["developer review override record is invalid"]
    if sensitive:
        return [f"developer review override is strictly forbidden for sensitive changes ({', '.join(sensitive)})"]
    if source != "developer_terminal" and severity in ("HIGH", "CRITICAL"):
        return [f"developer review override via {source or 'non-terminal'} is forbidden for {severity} severity changes; requires developer_terminal"]
    if not str(evidence.get("proof_reference_sha256") or "").strip():
        return ["developer review override is missing proof reference"]
    return []


def unplanned_mandatory_skills(plan: dict, policy: dict) -> list[str]:
    """Skills the verification policy makes mandatory that the approved plan did not name."""
    if str(plan.get("task_kind") or "").upper() in ("CONFLICT", "FIX_CONFLICT", "MERGE"):
        return []
    from plan_authority import OUTCOME_SURFACE_KEYWORDS
    from skill_router import ROUTES

    planned_skills = {(item.get("id"), item.get("sha256")) for item in plan.get("skills") or []}
    planned_ids = {item.get("id") for item in plan.get("skills") or []}
    selected_skills = {(item.get("id"), item.get("sha256")) for item in (policy.get("skills") or {}).get("skills") or []}
    benign_skills = {"android-harness", "test-driven-development", "kotlin-coroutines-expert", "android-ui-diagnostics", "phone-e2e"}
    outcome = str(plan.get("requested_outcome") or plan.get("outcome") or "").lower()
    if outcome:
        policy_surfaces = set(policy.get("surfaces") or [])
        for surface, keywords in OUTCOME_SURFACE_KEYWORDS.items():
            if surface in policy_surfaces and any(kw in outcome for kw in keywords):
                benign_skills.update(ROUTES.get(surface, ()))
    missing_skills = set()
    for skill_id, sha in selected_skills:
        if (skill_id, sha) in planned_skills:
            continue
        if skill_id not in planned_ids and skill_id in benign_skills:
            continue
        missing_skills.add(skill_id)
    return sorted(missing_skills)


def verify(repo: Path, *, plan_path: Path, policy_path: Path, manifest_path: Path, state_root: Path, run_id: str) -> dict:
    checks: list[dict] = []
    reasons: list[str] = []
    try:
        plan = read_json(plan_path)
        policy = read_json(policy_path)
        recorded_manifest = read_json(manifest_path)
    except ValidationError as exc:
        return _blocked("BLOCKED", [str(exc)], checks)

    valid_plan, expected_plan_hash = validate_plan_hash(
        plan, plan.get("plan_sha256"), payload_fn=plan_payload, hash_fn=canonical_sha256
    )
    approval = plan.get("approval") or {}
    if not valid_plan or approval.get("plan_sha256") != expected_plan_hash:
        return _blocked("PLAN_APPROVAL_REQUIRED", ["plan or approval hash mismatch"], checks)
    if not plan.get("execution_nonce") or plan.get("execution_nonce") != approval.get("single_use_nonce"):
        return _blocked("PLAN_APPROVAL_REQUIRED", ["approval was not consumed by this task run"], checks)
    approval_source = str(approval.get("source") or "")
    approval_tier = str(approval.get("enforcement_tier") or "")
    proof_hash = str(approval.get("proof_reference_sha256") or "")
    if approval_source not in {"host_native", "conversation", "developer_terminal"} or approval_tier not in {"HARD_ENFORCED", "RULE_ENFORCED"}:
        return _blocked("PLAN_APPROVAL_REQUIRED", ["approval provenance is invalid"], checks)
    if approval_tier == "HARD_ENFORCED" and approval_source != "host_native":
        return _blocked("PLAN_APPROVAL_REQUIRED", ["approval trust tier overclaims its source"], checks)
    if len(proof_hash) != 64 or any(char not in "0123456789abcdef" for char in proof_hash.lower()):
        return _blocked("PLAN_APPROVAL_REQUIRED", ["approval proof reference is missing or malformed"], checks)
    if plan.get("status") not in ("IMPLEMENTING", "VERIFYING", "READY_FOR_DELIVERY"):
        return _blocked("PLAN_APPROVAL_REQUIRED", [f"plan status is {plan.get('status')}"], checks)

    current = build_manifest(repo)
    recorded_file_identity = []
    for item in recorded_manifest.get("files") or []:
        identity = {"path": item.get("path"), "content_identity": item.get("content_identity")}
        # v1.1.4 manifests did not bind Git file mode. Preserve verification of
        # those records while requiring the mode whenever the manifest carries it.
        if "git_mode" in item:
            identity["git_mode"] = item.get("git_mode")
        if "worktree_git_mode" in item:
            identity["worktree_git_mode"] = item.get("worktree_git_mode")
        recorded_file_identity.append(identity)
    if canonical_sha256(recorded_file_identity) != recorded_manifest.get("delivery_snapshot_sha256"):
        return _blocked("BLOCKED", ["delivery manifest file identity is corrupted"], checks)
    if canonical_sha256(recorded_manifest.get("changes") or []) != recorded_manifest.get("change_set_sha256"):
        return _blocked("BLOCKED", ["delivery manifest change-set identity is corrupted"], checks)
    if canonical_sha256(recorded_manifest.get("external_inputs") or []) != recorded_manifest.get("external_inputs_sha256"):
        return _blocked("BLOCKED", ["delivery manifest external-input identity is corrupted"], checks)
    for field in ("delivery_snapshot_sha256", "change_set_sha256", "external_inputs_sha256"):
        if current.get(field) != recorded_manifest.get(field):
            reasons.append(f"current {field} does not match the delivery manifest")
    rec_repo = recorded_manifest.get("repository") or {}
    cur_repo = current.get("repository") or {}
    for repo_field in ("root_sha256", "git_common_dir_sha256", "branch", "head"):
        if cur_repo.get(repo_field) != rec_repo.get(repo_field):
            reasons.append(f"current repository {repo_field} does not match the delivery manifest")
    _skip_scratch_dirs = {".git", ".agents", "agents", ".gradle", "build", ".idea", "node_modules", ".venv", "venv", "__pycache__"}
    lingering_scratch: list[Path] = []
    for _root_d, _dirs, _files in os.walk(repo, followlinks=False):
        _dirs[:] = [d for d in _dirs if d not in _skip_scratch_dirs and not d.startswith(".harness")]
        for _fn in _files:
            if (_fn.startswith("scratch_") or _fn.startswith("script_step")) and _fn.endswith(".py"):
                lingering_scratch.append(Path(_root_d) / _fn)
    if lingering_scratch:
        rel_names = [p.relative_to(repo).as_posix() for p in sorted(lingering_scratch)[:8]]
        reasons.append(f"lingering scratch scripts detected in repository: {', '.join(rel_names)}")
    if reasons:
        return _blocked("STALE", reasons, checks)

    from debug_instrumentation import assert_clean
    try:
        assert_clean(repo, plan)
    except (HarnessError, OSError) as exc:
        return _blocked("BLOCKED", [str(exc)], checks)

    task_directory = plan_path.parent
    snapshot = str(current["delivery_snapshot_sha256"])
    change_set = str(current["change_set_sha256"])
    task_changes = recorded_manifest.get("task_changes") if "task_changes" in recorded_manifest else None
    drift = [
        d for d in check_material_drift(
            plan, policy.get("surfaces") or [], changed_modules(repo, recorded_manifest, task_only=True),
            actual_files=changed_file_paths(recorded_manifest), repo=repo,
        )
        if not d.startswith("file:")
    ]
    if drift:
        return _blocked("PLAN_APPROVAL_REQUIRED", ["material plan drift: " + ", ".join(drift)], checks)
    expected_policy, policy_error, block_status = validate_policy_artifact(
        repo, plan, policy, state_root, policy_path, current_change_set=change_set, task_changes=task_changes
    )
    if policy_error:
        return _blocked(block_status, [policy_error], checks)
    agents_root = repo / ".agents" if (repo / ".agents" / "skills").is_dir() else Path(__file__).resolve().parents[1]
    missing_ids = unplanned_mandatory_skills(plan, policy)
    if missing_ids:
        return _blocked("PLAN_APPROVAL_REQUIRED", [f"mandatory skill selection drifted from the approved plan: {', '.join(missing_ids)}"], checks)
    for skill in (policy.get("skills") or {}).get("skills") or []:
        path = agents_root / str(skill.get("path") or "")
        if not path.is_file() or sha256_file(path) != skill.get("sha256"):
            return _blocked("STALE", [f"mandatory skill changed or is missing: {skill.get('id')}"], checks)

    version_file = agents_root / "VERSION"
    harness_version = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else "1.0.0"
    store = EvidenceStore(state_root)
    mobile_skip, skip_error = _validate_mobile_skip(
        store,
        snapshot,
        change_set,
        run_id,
        harness_version,
        plan_task_id=plan.get("task_id"),
        plan_sha256=expected_plan_hash,
    )
    device_required_by_policy = bool(policy.get("device_required")) or ("device" in (policy.get("gates") or []))
    device_skipped = (
        mobile_skip is not None
        and skip_error is None
        and effective_mobile_validation_skip(store, snapshot, run_id, mobile_skip)
    )
    if skip_error:
        reasons.append(skip_error)
        checks.append({"name": "mobile_validation", "status": "FAIL", "detail": skip_error})

    assemble_skipped = False
    gate_names = [name for name in policy.get("gates") or [] if name not in ("manifest", "device")]
    if device_required_by_policy and device_skipped and "assemble" in gate_names:
        assemble_record = None
        try:
            assemble_record = store.read(snapshot, run_id, "assemble")
        except (OSError, ValueError, ValidationError):
            assemble_record = None
        assemble_status = str((assemble_record or {}).get("status") or "").upper()
        # Only waive assemble when no APK build exists (or only an ENV error).
        # A recorded compile/code FAIL or EMERGENCY_UNVERIFIED build cannot be bypassed by skipping mobile validation.
        if assemble_record is None or assemble_status == "ENV":
            gate_names = [name for name in gate_names if name != "assemble"]
            assemble_skipped = True
    if "device" in (policy.get("gates") or []) and not device_skipped:
        gate_names.extend(["device_install", "device_launch"])
    for name in gate_names:
        record, error = _validate_artifact(store, snapshot, change_set, run_id, name, harness_version)
        checks.append({"name": name, "status": "PASS" if error is None else "FAIL", "detail": error or "bound evidence PASS"})
        if error:
            reasons.append(error)
    if assemble_skipped:
        checks.append({
            "name": "assemble",
            "status": "SKIPPED",
            "detail": "APK assemble skipped with developer-authorized mobile validation skip",
        })

    if device_required_by_policy:
        if device_skipped:
            checks.append({
                "name": "mobile_validation",
                "status": "SKIPPED",
                "detail": "developer explicitly skipped manual mobile validation (and APK assemble)" if assemble_skipped else "developer explicitly skipped manual mobile validation",
            })
        else:
            automatic_pass = False
            if (plan.get("verification_contract") or {}).get("device_validation") == "manual_or_automatic":
                from verification_contract import automatic_validation_result, manual_journey_source
                context = {"delivery_snapshot_sha256": snapshot, "change_set_sha256": change_set,
                           "run_id": run_id, "harness_version": harness_version}
                try:
                    selection = store.read(snapshot, run_id, "device_validation_result")
                    if (selection.get("evidence") or {}).get("mode") == "automatic":
                        automatic = automatic_validation_result(plan, context, store)
                        if automatic.get("status") != "PASS":
                            raise ValidationError("automatic device validation has not passed")
                        automatic_pass = True
                    else:
                        manual_journey_source(plan, context, store)
                except ValidationError as exc:
                    if "cannot read JSON artifact" in str(exc):
                        try:
                            manual_journey_source(plan, context, store)
                        except ValidationError as manual_error:
                            reasons.append("device_signoff or automatic device validation required: " + str(manual_error))
                    else:
                        reasons.append("device_signoff or automatic device validation invalid: " + str(exc))
            if automatic_pass:
                checks.append({"name": "device_validation", "status": "PASS", "detail": "complete developer-selected automatic walkthrough PASS; manual repeat is not required"})
            else:
                _verify_manual_device_signoff(store, snapshot, change_set, run_id, harness_version, checks, reasons)

    is_bug = str(plan.get("task_kind") or plan.get("kind") or "").upper() == "BUG"
    if is_bug:
        debug_ev_path = task_directory / "debug-evidence.json"
        red_ev_path = task_directory / "red-evidence.json"
        has_executable_red = False
        alternate_reproduction = False
        repro_defect_ids: set[str] = set()
        repro_classes: set[str] = set()
        binding_errors: list[str] = []
        red_plans = red_plan_hashes(task_directory, plan, expected_plan_hash)

        if red_ev_path.is_file():
            try:
                r2 = read_json(red_ev_path)
                schema_ver = r2.get("schema_version")
                producer = r2.get("producer")
                exp_red_hash = canonical_sha256({k: v for k, v in r2.items() if k != "red_sha256"})
                is_hash_valid = (r2.get("red_sha256") == exp_red_hash)
                if not is_hash_valid and schema_ver == 3:
                    binding_errors.append("RED evidence SHA-256 signature is invalid or corrupted")
                if r2.get("task_id") and r2.get("task_id") != plan.get("task_id"):
                    binding_errors.append(f"RED evidence task_id mismatch: {r2.get('task_id')} != {plan.get('task_id')}")
                if r2.get("plan_sha256") and r2.get("plan_sha256") not in red_plans:
                    binding_errors.append("RED defect evidence is bound to a different plan hash")
                base_file = task_directory / "task-baseline.json"
                base_matches = True
                if base_file.is_file() and r2.get("baseline_sha256"):
                    try:
                        base_data = read_json(base_file)
                        if r2.get("baseline_sha256") != base_data.get("baseline_sha256"):
                            base_matches = False
                            binding_errors.append("RED evidence baseline_sha256 does not match task baseline")
                    except (OSError, ValueError, ValidationError):
                        pass
                for t in r2.get("failed_tests") or []:
                    if isinstance(t, dict):
                        if t.get("test_id"):
                            repro_defect_ids.add(str(t.get("test_id")))
                        if t.get("failure_fingerprint"):
                            repro_defect_ids.add(str(t.get("failure_fingerprint")))
                pre_fix_snap = r2.get("pre_fix_delivery_snapshot_sha256")
                if pre_fix_snap and pre_fix_snap == snapshot:
                    if any(s in ("BUSINESS_LOGIC", "ROOM_SCHEMA", "PERSISTENCE", "COMPOSE_UI", "XML_UI") for s in (policy.get("surfaces") or [])):
                        binding_errors.append("final delivery snapshot matches RED pre-fix snapshot; no code fix was applied")

                is_modern_executable_red = (
                    schema_ver == 3
                    and producer == "run_tests_gate"
                    and is_hash_valid
                    and r2.get("task_id") == plan.get("task_id")
                    and r2.get("plan_sha256") in red_plans
                    and base_matches
                    and r2.get("reproduction_kind") == "FAILING_TEST"
                    and bool(r2.get("failed_tests"))
                )
                if is_modern_executable_red:
                    has_executable_red = True
                else:
                    task_created_version = str(plan.get("harness_version") or plan.get("created_version") or "")
                    is_provably_legacy = False
                    if task_created_version and task_created_version.startswith("1.0."):
                        try:
                            minor = int(task_created_version.split(".")[2].split("-")[0])
                            if minor < 41:
                                is_provably_legacy = True
                        except (OSError, ValueError, ValidationError):
                            pass
                    if is_provably_legacy and schema_ver in (1, 2) and not binding_errors:
                        has_executable_red = True
            except Exception as exc:
                binding_errors.append(f"could not parse red-evidence.json: {exc}")

        if debug_ev_path.is_file():
            try:
                c = read_json(debug_ev_path)
                for e in c.get("entries", []):
                    kind = str(e.get("kind") or "").lower()
                    if kind in ALTERNATE_REPRODUCTION_KINDS:
                        alternate_reproduction = True
                        repro_classes.add(kind.upper())
                    elif kind in ("failing_test", "test_failure"):
                        if e.get("test_name"):
                            repro_defect_ids.add(str(e.get("test_name")))
                        if e.get("test_id"):
                            repro_defect_ids.add(str(e.get("test_id")))
            except (OSError, ValueError, ValidationError):
                pass
        try:
            red_rec, red_err = _validate_artifact(store, snapshot, change_set, run_id, "red_evidence", harness_version)
            if red_err is None and str(red_rec.get("status") or "").upper() == "PASS":
                rev = red_rec.get("evidence") or {}
                red_plan_hash = rev.get("plan_sha256")
                if red_plan_hash and red_plan_hash not in red_plans:
                    binding_errors.append("RED defect evidence is bound to a different plan hash")
                pre_fix_snap = rev.get("pre_fix_delivery_snapshot_sha256")
                if pre_fix_snap and pre_fix_snap == snapshot:
                    if any(s in ("BUSINESS_LOGIC", "ROOM_SCHEMA", "PERSISTENCE", "COMPOSE_UI", "XML_UI") for s in (policy.get("surfaces") or [])):
                        binding_errors.append("final delivery snapshot matches RED pre-fix snapshot; no code fix was applied")
                for t in rev.get("failed_tests") or []:
                    if isinstance(t, dict):
                        if t.get("test_name"):
                            repro_defect_ids.add(str(t.get("test_name")))
                        if t.get("fingerprint"):
                            repro_defect_ids.add(str(t.get("fingerprint")))
                rp = rev.get("red_payload") or {}
                if rp.get("schema_version") == 3 and red_rec.get("producer") == "run_tests_gate":
                    exp_rp_hash = canonical_sha256({k: v for k, v in rp.items() if k != "red_sha256"})
                    if rp.get("red_sha256") == exp_rp_hash and rp.get("task_id") == plan.get("task_id") and rp.get("plan_sha256") in red_plans and bool(rp.get("failed_tests")):
                        has_executable_red = True
        except (OSError, ValueError, ValidationError):
            pass

        # Validate that defects captured in RED do not remain failing in GREEN and were executed
        if repro_defect_ids:
            unit_test_rec, ut_err = _validate_artifact(store, snapshot, change_set, run_id, "unit_tests", harness_version)
            if unit_test_rec and ut_err is None:
                ut_ev = unit_test_rec.get("evidence") or {}
                new_regs = set(ut_ev.get("new_regressions") or [])
                still_failing = repro_defect_ids & new_regs
                if still_failing:
                    binding_errors.append(f"RED defect(s) still failing in GREEN verification: {', '.join(sorted(still_failing))}")

                executed_tests = ut_ev.get("executed_tests")
                if executed_tests is not None and isinstance(executed_tests, list):
                    executed_set = set(executed_tests)
                    executed_clean = {t.replace("#", ".").strip() for t in executed_set}
                    executed_methods = {t.split(".")[-1] for t in executed_clean if "." in t}
                    executed_classes = {".".join(t.split(".")[:-1]) for t in executed_clean if "." in t}

                    def _was_executed(defect_id: str) -> bool:
                        d_clean = defect_id.replace("#", ".").strip()
                        if d_clean in executed_clean or defect_id in executed_set:
                            return True
                        if any(d_clean.endswith(f".{ex}") or ex.endswith(f".{d_clean}") for ex in executed_clean):
                            return True
                        if d_clean in executed_methods or d_clean in executed_classes:
                            return True
                        if "." in d_clean and ".".join(d_clean.split(".")[:-1]) in executed_classes:
                            return True
                        return False

                    executed_any = any(_was_executed(did) for did in repro_defect_ids)
                    if not executed_any:
                        binding_errors.append(f"RED defect(s) not executed in GREEN verification run: {', '.join(sorted(repro_defect_ids))}")

        if binding_errors:
            for b_err in binding_errors:
                checks.append({"name": "red_evidence", "status": "FAIL", "detail": b_err})
                reasons.append(b_err)
        elif has_executable_red:
            checks.append({"name": "red_evidence", "status": "PASS", "detail": "bound RED reproduction evidence present and resolved for BUG task"})
        elif not bug_requires_executable_red(plan, policy.get("surfaces") or [], alternate_reproduction=alternate_reproduction):
            checks.append({"name": "red_evidence", "status": "PASS", "detail": "executable test-bound RED reproduction exempted (non-code surface or alternate reproduction declared)"})
        elif co_authored_regression_test_verified(recorded_manifest, store, snapshot, change_set, run_id, harness_version):
            checks.append({"name": "red_evidence", "status": "PASS", "detail": "co-authored regression unit test modified in task scope and verified PASS in unit_tests gate"})
        else:
            err_msg = "missing executable RED test failure evidence: applicable BUG task requires bound RED reproduction/failing-test evidence before fix"
            checks.append({"name": "red_evidence", "status": "FAIL", "detail": err_msg})
            reasons.append(err_msg)

    reviewers = set(policy.get("reviewers") or [])
    review_record: dict | None = None
    if reviewers:
        review_record, error = _validate_artifact(store, snapshot, change_set, run_id, "reviews", harness_version)
        checks.append({"name": "reviews", "status": "PASS" if error is None else "FAIL", "detail": error or "bound review evidence PASS"})
        if error:
            reasons.append(error)
        elif review_record:
            evidence = review_record.get("evidence") or {}
            from review_models import frozen_models, validate_model_evidence
            model_run_file = plan_path.parent / "current-run.json"
            _m_exec_root = task_directory / "review-execution" / str(run_id)
            _m_ledger_data: dict = {}
            if (_m_exec_root / "ledger.json").is_file():
                try:
                    _m_ledger_data = read_json(_m_exec_root / "ledger.json")
                except Exception:
                    _m_ledger_data = {}

            def _verified_carried_settings_sha(role_name: str, carried_from: str) -> str | None:
                candidates: list[tuple[Path, str]] = []
                cur_rc = _m_exec_root / "dispatch" / f"{role_name}.json"
                if cur_rc.is_file():
                    candidates.append((cur_rc, str(run_id)))
                hop_r = carried_from
                seen_hops: set[str] = {str(run_id)}
                for _ in range(8):
                    if not hop_r or hop_r in seen_hops:
                        break
                    seen_hops.add(hop_r)
                    cand_rc = _m_exec_root.parent / hop_r / "dispatch" / f"{role_name}.json"
                    if cand_rc.is_file():
                        candidates.append((cand_rc, hop_r))
                    hop_ledger_p = _m_exec_root.parent / hop_r / "ledger.json"
                    hop_next = ""
                    if hop_ledger_p.is_file():
                        try:
                            hop_l = read_json(hop_ledger_p)
                            hop_next = str((((hop_l.get("reviewers") or {}).get(role_name) or {}).get("carried_from_run_id")) or "").strip()
                        except Exception:
                            hop_next = ""
                    hop_r = hop_next
                for cand, expected_rc_run in candidates:
                    try:
                        rc = read_json(cand)
                        exp_sha = canonical_sha256({k: v for k, v in rc.items() if k != "receipt_sha256"})
                        if (
                            rc.get("schema_version") == 2
                            and rc.get("reviewer") == role_name
                            and rc.get("task_id") == plan.get("task_id")
                            and rc.get("run_id") == expected_rc_run
                            and rc.get("delivery_snapshot_sha256") == snapshot
                            and rc.get("change_set_sha256") == change_set
                            and rc.get("receipt_sha256") == exp_sha
                            and rc.get("review_models_sha256")
                        ):
                            return str(rc["review_models_sha256"])
                        return None
                    except Exception:
                        return None
                return None

            try:
                model_run = read_json(model_run_file) if model_run_file.is_file() else {}
                selections = frozen_models(model_run)
                if selections and model_run.get("run_id") != run_id:
                    raise ValidationError("frozen reviewer model run mismatch")
                model_reports = {rep.get("reviewer"): rep for rep in evidence.get("reports") or [] if isinstance(rep, dict)}
                for role in reviewers:
                    rep = model_reports.get(role) or {}
                    ledger_rev = (_m_ledger_data.get("reviewers") or {}).get(role) or {}
                    carried_from = str(rep.get("carried_from_run_id") or ledger_rev.get("carried_from_run_id") or "").strip() or None
                    carried_settings_sha = _verified_carried_settings_sha(role, carried_from) if carried_from else None
                    validate_model_evidence(
                        model_run,
                        role,
                        rep.get("model_selection"),
                        carried_from_run_id=carried_from,
                        carried_settings_sha256=carried_settings_sha,
                    )
            except (ValidationError, OSError, ValueError) as exc:
                reasons.append(str(exc))
                checks[-1]["status"] = "FAIL"
                checks[-1]["detail"] = str(exc)
            override_evidence = evidence if evidence.get("developer_override") else None
            if override_evidence is None and (store.run_dir(snapshot, run_id) / "review_override.json").is_file():
                # Recorded after the reviews as its own append-only artifact (N11). It accepts
                # unverified reviewer execution, never missing, truncated or blocking reviews.
                override_record, override_error = _validate_artifact(store, snapshot, change_set, run_id, "review_override", harness_version)
                if override_error:
                    reasons.append(override_error)
                    checks[-1]["status"] = "FAIL"
                    checks[-1]["detail"] = override_error
                override_evidence = (override_record or {}).get("evidence") or {"developer_override": False}
                if not reviewers <= set(evidence.get("reviewers") or []):
                    reasons.append("required reviewer coverage is incomplete")
                if evidence.get("is_truncated"):
                    reasons.append("truncated review cannot approve delivery")
                if evidence.get("blocking_findings"):
                    reasons.append("review contains unresolved blocking findings")
            if override_evidence is not None:
                override_errors = review_override_errors(policy, override_evidence)
                if override_errors:
                    reasons.append(override_errors[0])
                    checks[-1]["status"] = "FAIL"
                    checks[-1]["detail"] = override_errors[0]
                elif checks[-1]["status"] == "PASS":
                    checks[-1]["detail"] = "bound developer override PASS"

            else:
                covered = set(evidence.get("reviewers") or [])
                if not reviewers <= covered:
                    reasons.append("required reviewer coverage is incomplete")
                if evidence.get("is_truncated"):
                    reasons.append("truncated review cannot approve delivery")
                if evidence.get("blocking_findings"):
                    reasons.append("review contains unresolved blocking findings")
                severity = str(policy.get("severity") or "").upper()
                sensitive = sorted(set(policy.get("surfaces") or []) & SENSITIVE_SURFACES)
                protocol_ver = max(
                    int(current.get("review_protocol_version") or 1),
                    int(evidence.get("review_protocol_version") or 1),
                )
                require_independent_proof = bool(severity in ("HIGH", "CRITICAL") or sensitive or protocol_ver >= 2)
                v2_exec_root = task_directory / "review-execution" / str(run_id)
                v2_ledger_data: dict = {}
                if int(evidence.get("review_protocol_version") or 0) >= 2 and (v2_exec_root / "ledger.json").is_file():
                    try:
                        v2_ledger_data = read_json(v2_exec_root / "ledger.json")
                    except Exception:
                        v2_ledger_data = {}
                if require_independent_proof:
                    for rep in evidence.get("reports") or []:
                        rev_name = str(rep.get("reviewer") or "")
                        if not rep.get("independent_execution_verified"):
                            scope_reason = f"{severity} severity changes" if (severity in ("HIGH", "CRITICAL") or sensitive) else "Review Protocol V2"
                            err_msg = (
                                f"reviewer {rev_name} lacks verified independent execution proof "
                                f"(self-certified by lead agent / independent_execution_verified=false) required for {scope_reason}"
                            )
                            reasons.append(err_msg)
                            checks[-1]["status"] = "FAIL"
                            checks[-1]["detail"] = err_msg
                            break
                        if int(evidence.get("review_protocol_version") or 0) >= 2 and v2_exec_root.is_dir():
                            v2_res_file = v2_exec_root / "results" / f"{rev_name}.json"
                            if not v2_res_file.is_file():
                                err_msg = f"reviewer {rev_name} Review Protocol V2 result artifact is missing"
                                reasons.append(err_msg)
                                checks[-1]["status"] = "FAIL"
                                checks[-1]["detail"] = err_msg
                                break
                            try:
                                v2_res = read_json(v2_res_file)
                                expected_res_sha = canonical_sha256(v2_res.get("result") or {})
                                expected_eid_sha = hashlib.sha256(str(v2_res.get("execution_id") or "").encode("utf-8")).hexdigest()
                                if (
                                    v2_res.get("task_id") != plan.get("task_id")
                                    or v2_res.get("run_id") != run_id
                                    or v2_res.get("reviewer") != rev_name
                                    or v2_res.get("result_sha256") != expected_res_sha
                                    or (rep.get("result_sha256") and v2_res.get("result_sha256") != rep.get("result_sha256"))
                                    or v2_res.get("execution_id_sha256") != expected_eid_sha
                                    or (rep.get("execution_id_sha256") and v2_res.get("execution_id_sha256") != rep.get("execution_id_sha256"))
                                ):
                                    err_msg = f"reviewer {rev_name} Review Protocol V2 result artifact hash or identity mismatch"
                                    reasons.append(err_msg)
                                    checks[-1]["status"] = "FAIL"
                                    checks[-1]["detail"] = err_msg
                                    break
                            except Exception:
                                err_msg = f"reviewer {rev_name} Review Protocol V2 result artifact is corrupted"
                                reasons.append(err_msg)
                                checks[-1]["status"] = "FAIL"
                                checks[-1]["detail"] = err_msg
                                break
                            v2_disp_file = v2_exec_root / "dispatch" / f"{rev_name}.json"
                            ledger_rev = (v2_ledger_data.get("reviewers") or {}).get(rev_name) or {}
                            carried_from_run = str(
                                ledger_rev.get("carried_from_run_id")
                                or v2_res.get("carried_from_run_id")
                                or rep.get("carried_from_run_id")
                                or ""
                            ).strip()
                            carried_policy_item = next(
                                (
                                    c_it for c_it in (policy.get("carried_reviews") or [])
                                    if isinstance(c_it, dict) and str(c_it.get("reviewer") or "") == rev_name
                                ),
                                None,
                            )
                            if not carried_from_run and isinstance(carried_policy_item, dict):
                                carried_from_run = str(carried_policy_item.get("source_run_id") or "").strip()
                            effective_disp_file = v2_disp_file
                            expect_rc_run = run_id
                            expect_rc_snap = snapshot
                            expect_rc_cs = change_set
                            carried_ancestor_runs: set[str] = set()
                            if carried_from_run:
                                hop_r = carried_from_run
                                for _ in range(8):
                                    if not hop_r or hop_r in carried_ancestor_runs or hop_r == run_id:
                                        break
                                    carried_ancestor_runs.add(hop_r)
                                    src_disp_candidate = v2_exec_root.parent / hop_r / "dispatch" / f"{rev_name}.json"
                                    src_ledger_p = v2_exec_root.parent / hop_r / "ledger.json"
                                    src_l_doc = read_json(src_ledger_p) if src_ledger_p.is_file() else {}
                                    if not effective_disp_file.is_file() and src_disp_candidate.is_file():
                                        effective_disp_file = src_disp_candidate
                                        expect_rc_run = hop_r
                                        if isinstance(carried_policy_item, dict) and str(carried_policy_item.get("source_run_id") or "") == hop_r:
                                            expect_rc_snap = str(carried_policy_item.get("source_snapshot") or src_l_doc.get("delivery_snapshot_sha256") or snapshot)
                                            expect_rc_cs = str(carried_policy_item.get("source_change_set") or src_l_doc.get("change_set_sha256") or change_set)
                                        else:
                                            expect_rc_snap = str(src_l_doc.get("delivery_snapshot_sha256") or snapshot)
                                            expect_rc_cs = str(src_l_doc.get("change_set_sha256") or change_set)
                                    hop_r = str((((src_l_doc.get("reviewers") or {}).get(rev_name) or {}).get("carried_from_run_id")) or "").strip()
                            if effective_disp_file.is_file() or ledger_rev.get("dispatch_nonce"):
                                if not effective_disp_file.is_file():
                                    err_msg = f"reviewer {rev_name} Review Protocol V2 dispatch receipt is missing"
                                    reasons.append(err_msg)
                                    checks[-1]["status"] = "FAIL"
                                    checks[-1]["detail"] = err_msg
                                    break
                                try:
                                    v2_rc = read_json(effective_disp_file)
                                    exp_v2_rc_sha = canonical_sha256({k: v for k, v in v2_rc.items() if k != "receipt_sha256"})
                                    rc_run_ok = v2_rc.get("run_id") == expect_rc_run
                                    rc_snap_ok = v2_rc.get("delivery_snapshot_sha256") == expect_rc_snap
                                    rc_cs_ok = v2_rc.get("change_set_sha256") == expect_rc_cs
                                    if (
                                        v2_rc.get("schema_version") != 2
                                        or v2_rc.get("reviewer") != rev_name
                                        or v2_rc.get("task_id") != plan.get("task_id")
                                        or not rc_run_ok
                                        or not rc_snap_ok
                                        or not rc_cs_ok
                                        or v2_rc.get("receipt_sha256") != exp_v2_rc_sha
                                    ):
                                        err_msg = f"reviewer {rev_name} Review Protocol V2 dispatch receipt is invalid or mismatched"
                                        reasons.append(err_msg)
                                        checks[-1]["status"] = "FAIL"
                                        checks[-1]["detail"] = err_msg
                                        break
                                except Exception:
                                    err_msg = f"reviewer {rev_name} Review Protocol V2 dispatch receipt is corrupted"
                                    reasons.append(err_msg)
                                    checks[-1]["status"] = "FAIL"
                                    checks[-1]["detail"] = err_msg
                                    break
                        proof = rep.get("execution_proof") or {}
                        allowed_proof_runs = {run_id}
                        if int(evidence.get("review_protocol_version") or 0) >= 2:
                            allowed_proof_runs |= carried_ancestor_runs
                            _c_run = str((rep.get("carried_from_run_id") or ((v2_ledger_data.get("reviewers") or {}).get(rev_name) or {}).get("carried_from_run_id") or "")).strip()
                            if _c_run:
                                allowed_proof_runs.add(_c_run)
                        if proof.get("task_id") and (proof.get("task_id") != plan.get("task_id") or proof.get("run_id") not in allowed_proof_runs):
                            err_msg = f"reviewer {rev_name} execution proof task/run mismatch"
                            reasons.append(err_msg)
                            checks[-1]["status"] = "FAIL"
                            checks[-1]["detail"] = err_msg
                            break
                        if proof.get("package_sha256"):
                            pkg = str(proof.get("package_sha256") or "").lower()
                            exp_pkg = str(evidence.get("package_sha256") or "").lower()
                            if not (pkg.startswith(exp_pkg[:12]) or exp_pkg[:12].startswith(pkg)):
                                err_msg = f"reviewer {rev_name} execution proof package hash mismatch"
                                reasons.append(err_msg)
                                checks[-1]["status"] = "FAIL"
                                checks[-1]["detail"] = err_msg
                                break
                        if rep.get("provenance") == "subagent_execution" or proof.get("proof_kind") == "ANTIGRAVITY_SUBAGENT_TRANSCRIPT":
                            receipt_file = task_directory / "reviewer-dispatches" / f"{rev_name}.json"
                            if not receipt_file.is_file():
                                err_msg = f"reviewer {rev_name} provenance claims subagent_execution but dispatch receipt is missing"
                                reasons.append(err_msg)
                                checks[-1]["status"] = "FAIL"
                                checks[-1]["detail"] = err_msg
                                break
                            try:
                                rc = read_json(receipt_file)
                                if rc.get("schema_version") != 1 or rc.get("reviewer") != rev_name or rc.get("task_id") != plan.get("task_id") or rc.get("run_id") != run_id:
                                    err_msg = f"reviewer {rev_name} dispatch receipt does not match active task/run"
                                    reasons.append(err_msg)
                                    checks[-1]["status"] = "FAIL"
                                    checks[-1]["detail"] = err_msg
                                    break
                                expected_rc_hash = canonical_sha256({k: v for k, v in rc.items() if k != "receipt_sha256"})
                                if expected_rc_hash != rc.get("receipt_sha256"):
                                    err_msg = f"reviewer {rev_name} dispatch receipt SHA-256 is invalid"
                                    reasons.append(err_msg)
                                    checks[-1]["status"] = "FAIL"
                                    checks[-1]["detail"] = err_msg
                                    break
                            except Exception:
                                err_msg = f"reviewer {rev_name} dispatch receipt is corrupted"
                                reasons.append(err_msg)
                                checks[-1]["status"] = "FAIL"
                                checks[-1]["detail"] = err_msg
                                break

    for carried in policy.get("carried_reviews") or []:
        reviewer = str(carried.get("reviewer") or "")
        try:
            source = store.read(
                str(carried.get("source_snapshot") or ""),
                str(carried.get("source_run_id") or ""),
                "reviews",
            )
            source_reports = (source.get("evidence") or {}).get("reports") or []
            source_passed = {
                str(item.get("reviewer") or "")
                for item in source_reports
                if str(item.get("verdict") or "").upper() == "PASS"
            }
            if source.get("producer") != "review_orchestrator":
                raise ValidationError("invalid carried-review producer")
            if source.get("change_set_sha256") != carried.get("source_change_set"):
                raise ValidationError("carried-review change-set mismatch")
            if reviewer not in source_passed:
                raise ValidationError("source reviewer did not PASS")
            if carried.get("invalidation_reason"):
                raise ValidationError("carried review was invalidated")
            checks.append({"name": f"carried:{reviewer}", "status": "PASS", "detail": "prior PASS coverage verified"})
        except (ValidationError, KeyError) as exc:
            checks.append({"name": f"carried:{reviewer or 'unknown'}", "status": "FAIL", "detail": str(exc)})
            reasons.append(f"carried review is invalid for {reviewer or 'unknown'}: {exc}")

    assemble = None
    install = None
    launch = None
    for name in ("assemble", "device_install", "device_launch"):
        try:
            record = store.read(snapshot, run_id, name)
        except ValidationError:
            continue
        if name == "assemble":
            assemble = record
        elif name == "device_install":
            install = record
        else:
            launch = record
    if not device_skipped:
        reasons.extend(device_chain_errors(assemble, install, launch))
    if assemble:
        artifact_set = ((assemble.get("evidence") or {}).get("artifact_set"))
        if artifact_set:
            try:
                verify_artifact_set(repo, artifact_set)
            except Exception as exc:
                reasons.append(f"assemble artifact set is stale or invalid: {exc}")

    emergency = False
    for name in gate_names:
        if not (store.run_dir(snapshot, run_id) / f"{name}.json").is_file():
            continue
        try:
            emergency = emergency or store.read(snapshot, run_id, name).get("status") == "EMERGENCY_UNVERIFIED"
        except ValidationError:
            pass
    if emergency:
        return _blocked("EMERGENCY_UNVERIFIED", ["emergency evidence cannot approve delivery"], checks)
    if "verification_contract" in plan:
        from verification_contract import coverage_report
        try:
            evidence_context = read_json(task_directory / "current-run.json")
            if evidence_context.get("run_id") != run_id:
                raise ValidationError("acceptance evidence run is not current")
            evidence_context = {**evidence_context, "run_id": run_id, "delivery_snapshot_sha256": snapshot,
                                "change_set_sha256": change_set, "harness_version": harness_version}
            coverage = coverage_report(plan, evidence_context, store)
            checks.append({"name": "acceptance_coverage", "status": "FAIL" if coverage["blocking"] else "PASS",
                           "detail": coverage})
            if coverage["blocking"]:
                reasons.append("required acceptance coverage missing: " + ", ".join(coverage["blocking"]))
            from verification_contract import journey_next_action
            pending_journey = journey_next_action(plan, evidence_context, store)
            if pending_journey:
                reasons.append("selected journey evidence missing or invalid")
        except ValidationError as exc:
            reasons.append("invalid acceptance coverage: " + str(exc))
    violations_file = task_directory / "subagent-policy-violations.json"
    if violations_file.is_file():
        try:
            v_doc = read_json(violations_file)
            v_rows = [v for v in (v_doc.get("violations") or []) if isinstance(v, dict) and not v.get("waived")]
        except Exception as exc:
            v_rows = [{"codes": [f"CORRUPTED_VIOLATIONS_FILE:{exc}"]}]
        if v_rows:
            all_codes = sorted({str(c) for row in v_rows for c in (row.get("codes") or []) if c})
            detail_msg = f"unauthorized subagent dispatch bypassed PreToolUse (#640): {', '.join(all_codes) or 'UNKNOWN'}"
            checks.append({"name": "subagent_policy_audit", "status": "FAIL", "detail": detail_msg})
            reasons.append(detail_msg)
    if reasons:
        status = "ENV_BLOCKED" if all(reason.startswith("ENV:") for reason in reasons) else "BLOCKED"
        return _blocked(status, reasons, checks)
    return {
        "schema_version": 1,
        "status": "APPROVED",
        "delivery_snapshot_sha256": snapshot,
        "change_set_sha256": change_set,
        "plan_sha256": expected_plan_hash,
        "policy_sha256": policy["policy_sha256"],
        "run_id": run_id,
        "checks": checks,
        "blocked_by": [],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--state-root", required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    result = verify(
        Path(args.repo),
        plan_path=Path(args.plan),
        policy_path=Path(args.policy),
        manifest_path=Path(args.manifest),
        state_root=Path(args.state_root),
        run_id=args.run_id,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["status"] == "APPROVED" else 30 if result["status"] == "ENV_BLOCKED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
