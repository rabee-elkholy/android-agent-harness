"""Verification routing stages over one validated, frozen run context."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import engine as _engine


@dataclass(frozen=True)
class VerificationContext:
    repo: Any
    task_id: Any
    plan: Any
    identity: Any
    run_host: Any
    tdir: Any
    current_run: Any
    run_id: Any
    policy: Any
    manifest: Any
    snapshot: Any
    change_set: Any
    policy_gates: Any
    store: Any
    has_pass_evidence: Any
    has_skip_evidence: Any
    failed_gate_action: Any
    sensitive_touched: Any
    sensitive_pending: Any
    sensitive_command: Any


def deterministic_action(context: VerificationContext) -> dict | None:
    task_id = context.task_id
    run_id = context.run_id
    policy_gates = context.policy_gates
    has_pass_evidence = context.has_pass_evidence
    failed_gate_action = context.failed_gate_action
    if "preflight" in policy_gates or not policy_gates:
        if not has_pass_evidence("preflight"):
            failed = failed_gate_action("preflight")
            if failed:
                return failed
            return {
                "code": "RUN_PREFLIGHT",
                "kind": "HARNESS_COMMAND",
                "command": "python .agents/harness.py preflight",
                "blocking": True,
                "reason": "The active verification policy requires preflight check evidence.",
                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                "expected": {"success_exit_codes": [0]},
            }

    # 2. Localization & Room gates (recorded into EvidenceStore by `preflight_check.py`)
    for ev_gate in ("localization", "room"):
        if ev_gate in policy_gates and not has_pass_evidence(ev_gate):
            failed = failed_gate_action(ev_gate)
            if failed:
                return failed
            return {
                "code": "RUN_PREFLIGHT",
                "kind": "HARNESS_COMMAND",
                "command": "python .agents/harness.py preflight",
                "blocking": True,
                "reason": f"The active verification policy requires {ev_gate} gate evidence (recorded via preflight).",
                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                "expected": {"success_exit_codes": [0]},
            }

    # 3. Unit tests
    if "unit_tests" in policy_gates:
        if not has_pass_evidence("unit_tests"):
            failed = failed_gate_action("unit_tests")
            if failed:
                return failed
            return {
                "code": "RUN_UNIT_TESTS",
                "kind": "HARNESS_COMMAND",
                "command": "python .agents/harness.py test",
                "blocking": True,
                "reason": "The active verification policy requires unit-test evidence.",
                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                "expected": {"success_exit_codes": [0]},
            }

    # 4. Review package and Reviewers


def review_action(context: VerificationContext) -> dict | None:
    repo = context.repo
    task_id = context.task_id
    tdir = context.tdir
    current_run = context.current_run
    run_id = context.run_id
    policy = context.policy
    snapshot = context.snapshot
    store = context.store
    has_pass_evidence = context.has_pass_evidence
    required_reviewers = list(policy.get("reviewers") or [])
    if required_reviewers:
        pkg_path = _engine.active_review_package_path(repo, current_run)
        if not pkg_path.is_file():
            return {
                "code": "BUILD_REVIEW_PACKAGE",
                "kind": "HARNESS_COMMAND",
                "command": f"python .agents/harness.py review package --task-id {task_id}",
                "blocking": True,
                "reason": "Build the immutable review package for required specialist reviewers.",
                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                "expected": {"success_exit_codes": [0]},
            }

        # Check for existing reviews evidence
        try:
            rev_evidence = store.read(snapshot, run_id, "reviews")
            if rev_evidence.get("status") == "FAIL":
                return {
                    "code": "BLOCKED",
                    "kind": "TASK_STATE",
                    "command": f"python .agents/harness.py task resume --task-id {task_id}",
                    "blocking": True,
                    "reason": "Review evidence has blocking findings; resolve findings and resume task.",
                    "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                    "expected": {"success_statuses": ["IMPLEMENTING"]},
                }
        except (OSError, ValueError, _engine.ValidationError):
            pass

        if not has_pass_evidence("reviews"):
            briefs = {}
            exec_profile = {}
            profile_exc = None
            try:
                from review_execution import resolve_execution_profile
                review_host = str(
                    current_run.get("review_host") or "generic"
                ).strip().lower()

                exec_profile = resolve_execution_profile(
                    repo,
                    task_id,
                    host=review_host,
                )
                for r_name, r_info in exec_profile.get("reviewers", {}).items():
                    if r_info.get("brief_path"):
                        briefs[r_name] = r_info["brief_path"]
            except Exception as exc:
                profile_exc = exc
                exec_profile = {}

            review_protocol_version = int(current_run.get("review_protocol_version") or 1)
            if profile_exc is not None and current_run.get("review_models"):
                return {"code": "REVIEW_PROFILE_BLOCKED", "kind": "HOST_ACTION", "command": "", "blocking": True,
                        "reason": f"Frozen reviewer execution settings are invalid: {profile_exc}", "inputs": {"task_id": task_id}, "expected": {}}
            if review_protocol_version >= 2:
                if profile_exc is not None or not exec_profile:
                    return {
                        "code": "REVIEW_PROFILE_BLOCKED",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "blocking": True,
                        "reason": f"Review execution profile resolution failed: {type(profile_exc).__name__ if profile_exc else 'missing profile'}.",
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                        "expected": {},
                    }

                from review_orchestrator import (
                    get_review_execution_status,
                    REVIEW_NOT_DISPATCHED,
                    REVIEW_DISPATCHED,
                    REVIEW_PROTOCOL_RETRY_REQUIRED,
                    REVIEW_COMPLETED,
                    REVIEW_INGESTED,
                    REVIEW_FAILED_PROTOCOL,
                    REVIEW_ENV_BLOCKED,
                )
                st = get_review_execution_status(repo, task_id)
                rev_states = st.get("reviewers", {})
                from reviewer_host import lifecycle_action
                host_action = lifecycle_action(repo, current_run, rev_states)
                if host_action:
                    return host_action

                failed_proto = [r for r in required_reviewers if rev_states.get(r, {}).get("state") == REVIEW_FAILED_PROTOCOL]
                if failed_proto:
                    r = failed_proto[0]
                    return {
                        "code": "REVIEW_PROTOCOL_BLOCKED",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "recovery_command": f"python .agents/harness.py task heal --task-id {task_id}",
                        "blocking": True,
                        "reviewer": r,
                        "reason": (
                            f"Reviewer '{r}' repeatedly failed protocol: {rev_states.get(r, {}).get('last_error')}. "
                            f"Run `python .agents/harness.py task heal --task-id {task_id}` to reset only the failed reviewer in-place "
                            "(preserving passed reviewers & Gradle evidence) and re-dispatch."
                        ),
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewer": r},
                        "expected": {},
                    }

                env_blocked = [r for r in required_reviewers if rev_states.get(r, {}).get("state") == REVIEW_ENV_BLOCKED]
                if env_blocked:
                    r = env_blocked[0]
                    last_err = str(rev_states.get(r, {}).get("last_error") or "")
                    hazard = None
                    try:
                        from antigravity_runtime import classify_antigravity_quota_or_capacity_error
                        hazard = classify_antigravity_quota_or_capacity_error(last_err)
                    except ImportError:
                        hazard = None
                    heal_hint = (
                        f" Run `python .agents/harness.py task heal --task-id {task_id}` to reset blocked reviewer(s) in-place "
                        f"(preserving passed reviewers & Gradle test evidence), then re-dispatch or switch model via "
                        f"`python .agents/harness.py review models set --task-id {task_id} --scope run --choice inherit-once --source conversation --proof-reference '<reason>'`."
                    )
                    reason_msg = f"Reviewer '{r}' is blocked by environment: {last_err}."
                    out_payload = {
                        "code": "REVIEW_ENV_BLOCKED",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "recovery_command": f"python .agents/harness.py task heal --task-id {task_id}",
                        "blocking": True,
                        "reviewer": r,
                        "reason": (f"{reason_msg} [{hazard['code']} {hazard['issue']}] {hazard['remedy']}" if hazard else reason_msg) + heal_hint,
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewer": r},
                        "expected": {},
                    }
                    if hazard:
                        out_payload["platform_hazard_code"] = hazard["code"]
                    return out_payload

                retry_required = [r for r in required_reviewers if rev_states.get(r, {}).get("state") == REVIEW_PROTOCOL_RETRY_REQUIRED]
                if retry_required:
                    r = retry_required[0]
                    recipient = rev_states.get(r, {}).get("execution_id") or ""
                    if not recipient:
                        return {
                            "code": "REVIEW_PROTOCOL_BLOCKED",
                            "kind": "HOST_ACTION",
                            "command": "",
                            "blocking": True,
                            "reviewer": r,
                            "reason": "PROTOCOL_RETRY_MISSING_EXECUTION_ID",
                            "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewer": r},
                            "expected": {},
                        }
                    pkg_sha_full = _engine.sha256_file(pkg_path) if pkg_path.is_file() else ""
                    correction_msg = (
                        f"Your previous review response did not include a valid HARNESS_REVIEW_RESULT_V2 JSON block.\n\n"
                        f"Please emit your final structured review result as exactly ONE JSON block matching schema_version 2:\n"
                        f"```json\n"
                        f'{{\n'
                        f'  "schema_version": 2,\n'
                        f'  "task_id": "{task_id}",\n'
                        f'  "run_id": "{run_id}",\n'
                        f'  "reviewer": "{r}",\n'
                        f'  "review_package_sha256": "{pkg_sha_full}",\n'
                        f'  "verdict": "PASS",\n'
                        f'  "findings": []\n'
                        f'}}\n'
                        f"```\n"
                        f"Or with verdict 'FINDINGS' and at least one finding object.\n\n"
                        f"Requirements:\n"
                        f"- Return the corrected final JSON block only.\n"
                        f"- Do NOT redo the review unless needed to correct factual content.\n"
                        f"- No prose after the final JSON code block.\n"
                    )
                    return {
                        "code": "RETRY_REVIEW_PROTOCOL",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "blocking": True,
                        "tool": "send_message",
                        "reviewer": r,
                        "recipient": recipient,
                        "message": correction_msg,
                        "reason": f"Reviewer '{r}' output was malformed: {rev_states.get(r, {}).get('last_error')}. Request structured result correction via send_message to {recipient}.",
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewer": r, "recipient": recipient},
                        "expected": {
                            "same_execution_id": True,
                            "new_dispatch": False,
                        },
                    }

                not_dispatched = [r for r in required_reviewers if rev_states.get(r, {}).get("state") in (REVIEW_NOT_DISPATCHED, None)]
                if not_dispatched:
                    for r in not_dispatched:
                        r_info = exec_profile.get("reviewers", {}).get(r)
                        if not r_info:
                            return {
                                "code": "REVIEW_PROFILE_BLOCKED",
                                "kind": "HOST_ACTION",
                                "command": "",
                                "blocking": True,
                                "reason": f"Reviewer '{r}' missing from execution profile.",
                                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewer": r},
                                "expected": {},
                            }
                        brief_p = _engine.Path(r_info.get("brief_path") or "")
                        if not brief_p.is_file() or brief_p.stat().st_size == 0:
                            return {
                                "code": "REVIEW_PROFILE_BLOCKED",
                                "kind": "HOST_ACTION",
                                "command": "",
                                "blocking": True,
                                "reason": f"Reviewer brief missing or empty for '{r}': {brief_p.name}.",
                                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewer": r},
                                "expected": {},
                            }

                    prompts = _engine._reviewer_prompts(exec_profile, sorted(not_dispatched))
                    from review_models import antigravity_dispatch_model_hint, format_reviewers_with_models, reviewer_model_map
                    dispatch_models = reviewer_model_map(exec_profile, sorted(not_dispatched))
                    dispatch_with_models = format_reviewers_with_models(exec_profile, sorted(not_dispatched))
                    ag_model_hint = (
                        antigravity_dispatch_model_hint(exec_profile, sorted(not_dispatched), repo=repo)
                        if str(review_host).strip().lower() == "antigravity"
                        else ""
                    )
                    before_first_dispatch = None
                    if (
                        str(review_host).strip().lower() == "antigravity"
                        and (current_run.get("review_models") or {}).get("source", "default") == "default"
                        and len(not_dispatched) == len(required_reviewers)
                    ):
                        from review_models import build_antigravity_model_prompt
                        before_first_dispatch = build_antigravity_model_prompt(
                            repo,
                            task_id,
                            sorted(not_dispatched),
                            run_id=run_id,
                        )
                        exec_profile["reviewer_model_prompt"] = before_first_dispatch
                    action_payload = {
                        "code": "DISPATCH_REVIEWERS",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "blocking": True,
                        "reason": ("Record the developer's separate reviewer-model choice before launching reviewers." if before_first_dispatch else
                                   f"Dispatch independent reviewer subagents: {', '.join(sorted(not_dispatched))} (models: {dispatch_with_models}). Launch all {len(not_dispatched)} reviewers in parallel in this turn (one invoke_subagent tool call per reviewer; never a partial subset).{ag_model_hint}{_engine._prompt_hint(prompts)}"),
                        **({"before_first_dispatch": before_first_dispatch} if before_first_dispatch else {}),
                        "reviewers": sorted(not_dispatched),
                        "reviewer_models": dispatch_models,
                        "package_path": str(pkg_path),
                        "briefs": briefs,
                        "review_execution_profile": exec_profile,
                        "inputs": {
                            "repo": ".",
                            "task_id": task_id,
                            "run_id": run_id,
                            **({"before_first_dispatch": before_first_dispatch} if before_first_dispatch else {}),
                            "reviewers": sorted(not_dispatched),
                            "reviewer_models": dispatch_models,
                            "package_path": str(pkg_path),
                            "briefs": briefs,
                            "review_execution_profile": exec_profile,
                            "reviewer_prompts": _engine._reviewer_prompts(exec_profile, sorted(not_dispatched)),
                        },
                        "expected": {"success_statuses": ["PASS"]},
                        "reviewer_prompts": prompts,
                    }
                    return action_payload

                reconcile_err_marker = tdir / "review-execution" / run_id / "post-tool-reconcile-error.json"
                if reconcile_err_marker.is_file():
                    marker_data = {}
                    try:
                        marker_data = _engine.read_json(reconcile_err_marker)
                    except (OSError, ValueError, _engine.ValidationError):
                        pass
                    err_code = marker_data.get("error_code") or "POST_TOOL_RECONCILE_FAILED"
                    return {
                        "code": "REVIEW_ENV_BLOCKED",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "recovery_command": f"python .agents/harness.py task heal --task-id {task_id}",
                        "blocking": True,
                        "reason": (
                            f"Post-tool-use reviewer reconciliation failed: {err_code}. "
                            f"Run `python .agents/harness.py task heal --task-id {task_id}` to clear the error marker and recover in-place."
                        ),
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                        "expected": {},
                    }

                dispatched = [r for r in required_reviewers if rev_states.get(r, {}).get("state") == REVIEW_DISPATCHED]
                if dispatched:
                    from review_models import format_reviewers_with_models, reviewer_model_map
                    pending_models = reviewer_model_map(exec_profile, sorted(dispatched))
                    pending_with_models = format_reviewers_with_models(exec_profile, sorted(dispatched))
                    done_cnt = len(required_reviewers) - len(dispatched)
                    unbound = sorted(r for r in dispatched if not rev_states.get(r, {}).get("execution_id"))
                    unbound_prompts = _engine._reviewer_prompts(exec_profile, unbound) if unbound else {}
                    unbound_hint = (
                        f" If `invoke_subagent` failed in the host with `subagent \"<role>\" not found` for {', '.join(unbound)}, "
                        "read `.agents/subagents/<role>.json`, register it via `define_subagent` "
                        "(`EnableWriteTools=false`, `EnableSubagentTools=false`, `EnableMCPTools=false`), "
                        "and immediately re-invoke `invoke_subagent` with `reviewer_prompts[role]`."
                        if unbound else ""
                    )
                    return {
                        "code": "WAIT_FOR_REVIEWERS",
                        "kind": "HOST_ACTION",
                        "command": "",
                        "blocking": True,
                        "reason": (
                            f"Waiting for independent reviewer subagents to complete ({done_cnt}/{len(required_reviewers)} finished; "
                            f"remaining: {', '.join(sorted(dispatched))}; models: {pending_with_models}). "
                            "Yield immediately (call NO tools in this turn); in chat output at most one short progress line (e.g. "
                            f"`{done_cnt}/{len(required_reviewers)}`) without listing pending reviewer names in prose, "
                            "NEVER emit '!]', '[Message]', '<SYSTEM_MESSAGE>', or fabricated subagent responses in chat, "
                            f"then STOP and wait for the host wakeup.{unbound_hint}"
                        ),
                        "reviewers": required_reviewers,
                        "pending_reviewers": sorted(dispatched),
                        "reviewer_models": pending_models,
                        **({"reviewer_prompts": unbound_prompts} if unbound_prompts else {}),
                        "inputs": {
                            "repo": ".",
                            "task_id": task_id,
                            "run_id": run_id,
                            "pending_reviewers": sorted(dispatched),
                            "reviewer_models": pending_models,
                            **({"reviewer_prompts": unbound_prompts} if unbound_prompts else {}),
                        },
                        "expected": {"success_statuses": ["PASS"]},
                    }

                all_completed = all(rev_states.get(r, {}).get("state") in (REVIEW_COMPLETED, REVIEW_INGESTED) for r in required_reviewers)
                if all_completed:
                    from review_models import format_reviewers_with_models, reviewer_model_map
                    all_models = reviewer_model_map(exec_profile, sorted(required_reviewers))
                    all_with_models = format_reviewers_with_models(exec_profile, sorted(required_reviewers))
                    return {
                        "code": "INGEST_REVIEW_RESULT",
                        "kind": "HARNESS_COMMAND",
                        "command": f"python .agents/harness.py review finalize --task {task_id}",
                        "blocking": True,
                        "reason": f"Finalize and aggregate completed review results for {', '.join(sorted(required_reviewers))} (models: {all_with_models}).",
                        "reviewer_models": all_models,
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewers": required_reviewers, "reviewer_models": all_models},
                        "expected": {"success_statuses": ["PASS"]},
                    }

            # Legacy protocol v1 fallback
            dispatches_dir = tdir / "reviewer-dispatches"
            staged_dir = tdir / "staged-reviews" / str(run_id)
            dispatched_reviewers = set()
            completed_reviewers = set()
            if dispatches_dir.is_dir():
                for f in dispatches_dir.glob("*.json"):
                    try:
                        d_data = _engine.read_json(f)
                        if not d_data.get("run_id") or str(d_data.get("run_id")) == run_id:
                            dispatched_reviewers.add(f.stem)
                    except Exception:
                        dispatched_reviewers.add(f.stem)
                run_disp_dir = dispatches_dir / str(run_id)
                if run_disp_dir.is_dir():
                    for f in run_disp_dir.glob("*.json"):
                        dispatched_reviewers.add(f.stem)

            if staged_dir.is_dir():
                for f in staged_dir.glob("*.json"):
                    try:
                        s_data = _engine.read_json(f)
                        rev = str(s_data.get("reviewer") or f.stem)
                        if rev:
                            completed_reviewers.add(rev)
                    except Exception:
                        completed_reviewers.add(f.stem)

            req_set = set(required_reviewers)
            # A recorded reply proves the reviewer was launched; hosts without a dispatch hook
            # (Claude Code) never write a V1 receipt, so do not ask to launch it again.
            dispatched_reviewers |= completed_reviewers
            v1_host = str(current_run.get("review_host") or "").strip().lower()
            record_hint = ""
            if not _engine.has_trusted_review_source(v1_host):
                record_hint = (
                    f" Record each finished reviewer's reply with `python .agents/scripts/record_review.py --task {task_id} "
                    "--from-subagent <role>=<transcript-path>`."
                )
            from review_models import format_reviewers_with_models, reviewer_model_map
            if not req_set.issubset(dispatched_reviewers):
                not_disp_v1 = sorted(req_set - dispatched_reviewers)
                prompts = _engine._reviewer_prompts(exec_profile, not_disp_v1)
                v1_models = reviewer_model_map(exec_profile or current_run, not_disp_v1)
                v1_with_models = format_reviewers_with_models(exec_profile or current_run, not_disp_v1)
                return {
                    "code": "DISPATCH_REVIEWERS",
                    "kind": "HOST_ACTION",
                    "command": "",
                    "blocking": True,
                    "reason": f"Dispatch independent reviewer subagents: {', '.join(not_disp_v1)} (models: {v1_with_models}).{_engine._prompt_hint(prompts)}{record_hint}",
                    "reviewer_prompts": prompts,
                    "reviewers": not_disp_v1,
                    "reviewer_models": v1_models,
                    "package_path": str(pkg_path),
                    "briefs": briefs,
                    "review_execution_profile": exec_profile,
                    "inputs": {
                        "repo": ".",
                        "task_id": task_id,
                        "run_id": run_id,
                        "reviewers": not_disp_v1,
                        "reviewer_models": v1_models,
                        "package_path": str(pkg_path),
                        "briefs": briefs,
                        "reviewer_prompts": _engine._reviewer_prompts(exec_profile, not_disp_v1),
                        "review_execution_profile": exec_profile,
                    },
                    "expected": {"success_statuses": ["PASS"]},
                }

            if not req_set.issubset(completed_reviewers):
                pending = sorted(req_set - completed_reviewers)
                v1_pending_models = reviewer_model_map(exec_profile or current_run, pending)
                v1_pending_with_models = format_reviewers_with_models(exec_profile or current_run, pending)
                return {
                    "code": "WAIT_FOR_REVIEWERS",
                    "kind": "HOST_ACTION",
                    "command": "",
                    "blocking": True,
                    "reason": f"Waiting for independent reviewer subagents to complete: {', '.join(pending)} (models: {v1_pending_with_models}).{record_hint}",
                    "reviewers": required_reviewers,
                    "pending_reviewers": pending,
                    "reviewer_models": v1_pending_models,
                    "inputs": {
                        "repo": ".",
                        "task_id": task_id,
                        "run_id": run_id,
                        "dispatched_reviewers": sorted(dispatched_reviewers),
                        "pending_reviewers": pending,
                        "reviewer_models": v1_pending_models,
                        "completed_reviewers": sorted(completed_reviewers),
                    },
                    "expected": {"success_statuses": ["PASS"]},
                }

            v1_all_models = reviewer_model_map(exec_profile or current_run, sorted(required_reviewers))
            v1_all_with_models = format_reviewers_with_models(exec_profile or current_run, sorted(required_reviewers))
            return {
                "code": "INGEST_REVIEW_RESULT",
                "kind": "HARNESS_COMMAND",
                "command": f"python .agents/harness.py review ingest --task {task_id}",
                "blocking": True,
                "reason": f"Ingest completed review results for {', '.join(sorted(required_reviewers))} (models: {v1_all_with_models}).",
                "reviewer_models": v1_all_models,
                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "reviewers": required_reviewers, "reviewer_models": v1_all_models},
                "expected": {"success_statuses": ["PASS"]},
            }

    # 4b. Hosts without trusted transcripts (review protocol V1) cannot prove independent review
    # execution, which the final verifier requires for HIGH/CRITICAL and sensitive changes.
    # Say so before assemble instead of failing at completion.
    if required_reviewers and int(current_run.get("review_protocol_version") or 1) < 2 and has_pass_evidence("reviews"):
        try:
            review_ev = store.read(snapshot, run_id, "reviews").get("evidence") or {}
        except Exception:
            review_ev = {}
        severity = str(policy.get("severity") or "").upper()
        sensitive = sorted(set(policy.get("surfaces") or []) & _engine.SENSITIVE_SURFACES)
        unverified = any(not r.get("independent_execution_verified") for r in review_ev.get("reports") or [])
        overridden = review_ev.get("developer_override") or (store.run_dir(snapshot, run_id) / "review_override.json").is_file()
        if not overridden and unverified and (sensitive or severity in ("HIGH", "CRITICAL")):
            if sensitive:
                return {
                    "code": "SENSITIVE_REVIEW_PROOF_UNAVAILABLE",
                    "kind": "DEVELOPER_ACTION",
                    "command": "",
                    "blocking": True,
                    "reason": (
                        f"This change touches sensitive surfaces ({', '.join(sensitive)}). Delivery needs reviewer "
                        "execution proof that this host cannot produce, and a developer override is not allowed for "
                        "sensitive changes. Ask the developer: run the review on a host with trusted transcripts "
                        "(Antigravity), or cancel and split the sensitive part out of this task."
                    ),
                    "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                    "expected": {},
                }
            return {
                "code": "REVIEW_OVERRIDE_REQUIRED",
                "kind": "DEVELOPER_ACTION",
                "command": (
                    f'python .agents/scripts/record_review.py --task {task_id} --override-reviews '
                    '--source developer_terminal --proof-reference "<why the recorded reviews are accepted>"'
                ),
                "blocking": True,
                "reason": (
                    f"This {severity} change was reviewed on a host that cannot prove independent reviewer execution. "
                    "The developer must accept the recorded reviews by running the command in their own terminal; "
                    "the agent must not run it."
                ),
                "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                "expected": {"success_exit_codes": [0]},
            }

    # 5. Assemble


def build_device_action(context: VerificationContext) -> dict | None:
    repo = context.repo
    task_id = context.task_id
    plan = context.plan
    current_run = context.current_run
    run_id = context.run_id
    policy = context.policy
    snapshot = context.snapshot
    policy_gates = context.policy_gates
    store = context.store
    has_pass_evidence = context.has_pass_evidence
    has_skip_evidence = context.has_skip_evidence
    failed_gate_action = context.failed_gate_action
    sensitive_touched = context.sensitive_touched
    sensitive_pending = context.sensitive_pending
    sensitive_command = context.sensitive_command
    assemble_required = ("assemble" in policy_gates) or bool(policy.get("assemble_required"))

    # Inspect device install / mobile skip state before assemble so skipping mobile validation
    # also skips building the APK, and interactive projects ask before running assemble.
    try:
        install_record = store.read(snapshot, run_id, "device_install")
        install_attempted = True
    except Exception:
        install_record = {}
        install_attempted = False
    install_failed = install_attempted and str((install_record or {}).get("status") or "").upper() != "PASS"
    device_required_by_policy = bool(policy.get("device_required")) or ("device" in policy_gates)
    device_required = device_required_by_policy or install_failed

    effective_mobile_skipped = False
    if device_required and has_skip_evidence("mobile_validation_skip"):
        try:
            from final_verifier import effective_mobile_validation_skip
            skip_record = store.read(snapshot, run_id, "mobile_validation_skip")
            effective_mobile_skipped = effective_mobile_validation_skip(store, snapshot, run_id, skip_record)
        except Exception:
            effective_mobile_skipped = False

    if assemble_required:
        if not has_pass_evidence("assemble"):
            # A recorded code/compile FAIL on assemble can never be bypassed by skipping mobile validation.
            try:
                asm_record = store.read(snapshot, run_id, "assemble")
                asm_status = str((asm_record or {}).get("status") or "").upper()
            except Exception:
                asm_record = None
                asm_status = ""
            if asm_record is not None and asm_status in ("FAIL", "EMERGENCY_UNVERIFIED"):
                failed = failed_gate_action("assemble")
                if failed:
                    return failed
            if device_required_by_policy and effective_mobile_skipped:
                # Developer explicitly skipped mobile validation; skip APK assemble too.
                pass
            elif device_required and not effective_mobile_skipped and (_engine._install_confirm_policy() != "allow" or install_failed):
                # Ask the developer whether to build & install on mobile BEFORE spending time assembling an APK.
                flavor = policy.get("flavor") or None
                assemble_task = _engine.resolve_assemble_task(repo, flavor=flavor)
                reason = (
                    f"Mobile validation is recommended/required by policy (APK build `{assemble_task}` has not been run yet). "
                    "Ask the developer whether to build the APK and install on the phone, or skip both APK build and mobile validation."
                )
                choices = [
                    {
                        "id": "run",
                        "label": "Build APK & Run Mobile Validation",
                        "command": "python .agents/harness.py device install-start --build",
                    },
                    {
                        "id": "skip",
                        "label": "Skip Mobile Validation & APK Build",
                        "command": f'python .agents/harness.py device skip-validation --task-id {task_id} --source conversation --proof-reference "<developer phrase>"',
                    },
                ]
                failed_detail = str(((install_record or {}).get("evidence") or {}).get("detail") or "")
                if install_failed:
                    reason = (
                        f"The install failed{': ' + failed_detail[:200] if failed_detail else ''}. Ask the developer how "
                        "to fix it and retry; recommend a retry, never skipping (skip only when the developer chooses it"
                        f"{', and this change touches ' + ', '.join(sensitive_touched) if sensitive_touched else ''})."
                    )
                    if "VERSION_DOWNGRADE" in failed_detail.upper():
                        choices.insert(1, {
                            "id": "allow_downgrade",
                            "label": "Install over the newer build on the phone (keeps the app's data)",
                            "command": "python .agents/harness.py device install-start --build --allow-downgrade",
                        })
                return {
                    "code": "MOBILE_VALIDATION_DECISION",
                    "kind": "DEVELOPER_ACTION",
                    "command": "python .agents/harness.py device install-start --build",
                    "blocking": True,
                    "reason": reason,
                    "choices": choices,
                    "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "assemble_task": assemble_task},
                    "expected": {},
                }
            else:
                failed = failed_gate_action("assemble")
                if failed:
                    return failed
                flavor = policy.get("flavor") or None
                assemble_task = _engine.resolve_assemble_task(repo, flavor=flavor)
                return {
                    "code": "ASSEMBLE",
                    "kind": "HARNESS_COMMAND",
                    "command": f"python .agents/harness.py assemble {assemble_task}",
                    "blocking": True,
                    "reason": f"Build the application ({assemble_task}).",
                    "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id, "assemble_task": assemble_task},
                    "expected": {"success_exit_codes": [0]},
                }

    # 6. Device deploy
    if install_attempted and not device_required:
        try:
            sign_rec = store.read(snapshot, run_id, "device_signoff")
            if str(sign_rec.get("status") or "").upper() == "FAIL":
                return {
                    "code": "RESUME_IMPLEMENTATION",
                    "kind": "TASK_STATE",
                    "command": f"python .agents/harness.py task resume --task-id {task_id}",
                    "blocking": True,
                    "reason": "Developer marked device sign-off as FAIL; resume implementation to resolve issues.",
                    "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                    "expected": {"success_statuses": ["IMPLEMENTING"]},
                }
        except (OSError, ValueError, _engine.ValidationError):
            pass
    if device_required:
        if not effective_mobile_skipped:
            if not has_pass_evidence("device_install") or not has_pass_evidence("device_launch"):
                if _engine._install_confirm_policy() == "allow" and not install_attempted:
                    # The developer chose unattended install at setup; ask only if it does not work.
                    return {
                        "code": "DEVICE_INSTALL",
                        "kind": "HARNESS_COMMAND",
                        "command": "python .agents/harness.py device install-start",
                        "blocking": True,
                        "reason": "Install and launch on the connected phone (setup: install without asking). "
                                  "If it fails, the developer decides whether to retry or skip.",
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                        "expected": {"success_exit_codes": [0]},
                    }
                reason = "Mobile validation is recommended/required by policy, but the developer may explicitly skip it."
                choices = [
                    {
                        "id": "run",
                        "label": "Run Mobile Validation",
                        "command": "python .agents/harness.py device install-start",
                    },
                    {
                        "id": "skip",
                        "label": "Skip Mobile Validation",
                        "command": f'python .agents/harness.py device skip-validation --task-id {task_id} --source conversation --proof-reference "<developer phrase>"',
                    },
                ]
                failed_detail = str(((install_record or {}).get("evidence") or {}).get("detail") or "")
                if install_attempted and str((install_record or {}).get("status") or "").upper() != "PASS":
                    # Real app: a newer build on the phone failed the install and the agent recommended
                    # skipping the phone check of a payment change. A failed install is fixed and retried.
                    reason = (
                        f"The install failed{': ' + failed_detail[:200] if failed_detail else ''}. Ask the developer how "
                        "to fix it and retry; recommend a retry, never skipping (skip only when the developer chooses it"
                        f"{', and this change touches ' + ', '.join(sensitive_touched) if sensitive_touched else ''})."
                    )
                    if "VERSION_DOWNGRADE" in failed_detail.upper():
                        choices.insert(1, {
                            "id": "allow_downgrade",
                            "label": "Install over the newer build on the phone (keeps the app's data)",
                            "command": "python .agents/harness.py device install-start --allow-downgrade",
                        })
                return {
                    "code": "MOBILE_VALIDATION_DECISION",
                    "kind": "DEVELOPER_ACTION",
                    "command": "python .agents/harness.py device install-start",
                    "blocking": True,
                    "reason": reason,
                    "choices": choices,
                    "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                    "expected": {},
                }
            if (plan.get("verification_contract") or {}).get("journeys"):
                from verification_contract import journey_next_action
                journey_action = journey_next_action(plan, current_run, store)
                if journey_action:
                    return journey_action
            try:
                sign_rec = store.read(snapshot, run_id, "device_signoff")
                if str(sign_rec.get("status") or "").upper() == "FAIL":
                    return {
                        "code": "RESUME_IMPLEMENTATION",
                        "kind": "TASK_STATE",
                        "command": f"python .agents/harness.py task resume --task-id {task_id}",
                        "blocking": True,
                        "reason": "Developer marked device sign-off as FAIL; resume implementation to resolve issues.",
                        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
                        "expected": {"success_statuses": ["IMPLEMENTING"]},
                    }
            except (OSError, ValueError, _engine.ValidationError):
                pass

            signoff_satisfied = has_pass_evidence("device_signoff")
            validation_choice = (plan.get("verification_contract") or {}).get("device_validation") == "manual_or_automatic"
            if validation_choice:
                from verification_contract import automatic_validation_result, manual_journey_source
                signoff_satisfied = False
                try:
                    automatic = automatic_validation_result(plan, current_run, store)
                    signoff_satisfied = automatic.get("status") == "PASS"
                except _engine.ValidationError:
                    try:
                        manual_journey_source(plan, current_run, store)
                        signoff_satisfied = has_pass_evidence("device_signoff")
                    except _engine.ValidationError:
                        pass
            if not signoff_satisfied:
                inst_ev = {}
                try:
                    inst_ev = store.read(snapshot, run_id, "device_install").get("evidence") or {}
                except (OSError, ValueError, _engine.ValidationError):
                    pass
                app_id = str(inst_ev.get("application_id") or "")
                serial_hash = str(inst_ev.get("serial_sha256") or inst_ev.get("serial_hash") or "")[:12]
                signoff_reason = (
                    "Invoke the `ask_question` tool IMMEDIATELY with ZERO chat text before the tool call, "
                    "placing the concise 3-section mobile verification walkthrough (at most 5 numbered steps `1. **<Action>**: <Expected result>`, each on its own line — NEVER a Markdown pipe table `| ... |`, "
                    "with no file-summary prose wall, no `---` dividers, and no `*(...)*` parenthetical notes) directly inside the `ask_question` `question` text."
                )
                if sensitive_pending:
                    # One question instead of two: the final approval of sensitive changes rides on the sign-off.
                    signoff_reason += (
                        f" This change also touches {', '.join(sensitive_touched) or 'sensitive code'}, which needs the "
                        "developer's final approval: ask both in the same ask_question (options 'Works - approve the "
                        f"changes' / 'Failed'). On the first, run the device signoff with --verdict PASS, then `{sensitive_command}`, "
                        "both with the developer's answer as --proof-reference."
                    )
                response_choices = []
                accepted_responses = ["PASS", "FAIL"]
                from verification_contract import phone_e2e_setup
                automation_setup = phone_e2e_setup(plan, device_required=True) if not validation_choice else None
                if automation_setup:
                    accepted_responses.append("RUN_E2E")
                    signoff_reason += (" Offer Run phone E2E alongside manual PASS/FAIL; on that choice run "
                                       f"`{automation_setup['start_command']}` immediately (no revise, no gate rerun). "
                                       + automation_setup["instructions"])
                    response_choices = [
                        {"id": "PASS", "label": "Works - approve the changes" if sensitive_pending else "PASS - I tested manually"},
                        {"id": "FAIL", "label": "FAIL - Manual validation failed"},
                        {"id": "RUN_E2E", "label": "Run phone E2E (agent tests on the phone)",
                         "command": automation_setup["start_command"]},
                    ]
                if validation_choice:
                    journey_criteria = sorted({c for j in plan["verification_contract"]["journeys"] for c in j["criteria"]})
                    criterion_args = " ".join(f"--criterion-id {c}" for c in journey_criteria)
                    response_choices = [
                        {"id": "PASS", "label": "PASS - I tested this walkthrough manually",
                         "command": f'python .agents/harness.py device signoff --task-id {task_id} --verdict PASS --source conversation --proof-reference "<developer answer>" {criterion_args}'},
                        {"id": "FAIL", "label": "FAIL - Manual validation failed",
                         "command": f'python .agents/harness.py device signoff --task-id {task_id} --verdict FAIL --source conversation --proof-reference "<developer answer>"'},
                        {"id": "AUTOMATIC", "label": "Run Automatically",
                         "command": f'python .agents/harness.py device validate-automatically --task-id {task_id} --serial <installed-device-serial> --source conversation --proof-reference "<developer answer>"'},
                    ]
                    accepted_responses.append("AUTOMATIC")
                    signoff_reason += " Offer Run Automatically for the complete approved walkthrough. Its PASS replaces manual repetition; environment failure offers manual validation. Automatic PASS never supplies sensitive approval."
                    try:
                        previous_validation = store.read(snapshot, run_id, "device_validation_result")
                        if previous_validation.get("status") == "ENV":
                            signoff_reason += " Previous automatic execution could not finish in this environment. Offer manual validation or let the developer resolve the environment; never retry automatically."
                    except _engine.ValidationError:
                        pass
                return {
                    "code": "DEVICE_SIGNOFF_REQUIRED",
                    "kind": "DEVELOPER_ACTION",
                    "tool": "ask_question",
                    "command": "",
                    "blocking": True,
                    "reason": signoff_reason,
                    "inputs": {
                        "repo": ".",
                        "task_id": task_id,
                        "run_id": run_id,
                        "application_id": app_id,
                        "device_target_identity": serial_hash,
                    },
                    "instructions": (
                        "Invoke `ask_question` IMMEDIATELY as the first token of your response (emit ZERO chat prose before the tool call) "
                        "and place the concise 3-section mobile verification walkthrough "
                        "(translated into the developer's active conversation language; never hardcode a language) "
                        "directly inside the `ask_question` `question` text with a newline before every item: "
                        "(1) Navigation & Preconditions (bullets), (2) Verification Steps (1-5 numbered lines `1. **<Action>**: <Expected result>` — NEVER use a Markdown pipe table `| ... |` inside `ask_question`), "
                        "and (3) Edge Cases (bullets) — with NO file-change summary wall, NO `---` dividers, and NO `*(...)*` status narration. "
                        "Translate all options into the developer's language; in an RTL language, start every line, bullet, and option with a word in that language (never start an option with English 'PASS' or 'FAIL'). "
                        "Keep verdict options strictly neutral: NEVER prefix '(Recommended)' (or translated equivalent) on PASS/FAIL choices. "
                        "Do not run automatic validation before selection."
                    ),
                    "accepted_responses": accepted_responses,
                    **({"choices": response_choices, "automation_setup": automation_setup} if automation_setup else {}),
                    **({"choices": response_choices, "walkthrough": plan["verification_contract"]["journeys"]} if validation_choice else {}),
                    "expected": {"success_statuses": ["PASS"]},
                }

    # 7. Sensitive approval


def completion_action(context: VerificationContext) -> dict | None:
    repo = context.repo
    task_id = context.task_id
    plan = context.plan
    current_run = context.current_run
    run_id = context.run_id
    policy = context.policy
    manifest = context.manifest
    snapshot = context.snapshot
    change_set = context.change_set
    store = context.store
    sensitive_touched = context.sensitive_touched
    sensitive_pending = context.sensitive_pending
    sensitive_command = context.sensitive_command
    if sensitive_pending:
        return {
            "code": "SENSITIVE_APPROVAL",
            "kind": "DEVELOPER_ACTION",
            "command": sensitive_command,
            "blocking": True,
            "reason": (
                f"This change touches {', '.join(sensitive_touched) or 'sensitive code'}: ask the developer with "
                "ask_question for the final approval of those changes (neutral options 'Approve' / 'Request changes', without '(Recommended)' prefix), "
                "then run the command with their answer as --proof-reference."
            ),
            "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
            "expected": {"success_statuses": ["PASS"]},
        }

    # 8. A BUG task that skipped CAPTURE_RED cannot complete unless a co-authored regression test passed.
    from final_verifier import (
        alternate_reproduction_recorded,
        bug_requires_executable_red,
        co_authored_regression_test_verified,
    )
    red_dir = _engine.task_dir(repo, task_id)
    if (
        not (red_dir / "red-evidence.json").is_file()
        and bug_requires_executable_red(
            plan, policy.get("surfaces") or [], alternate_reproduction=alternate_reproduction_recorded(red_dir),
        )
        and not co_authored_regression_test_verified(
            manifest, store, snapshot, change_set, run_id, str(current_run.get("harness_version") or "1.0.0")
        )
    ):
        return {
            "code": "RED_EVIDENCE_MISSING",
            "kind": "DEVELOPER_ACTION",
            "command": "",
            "blocking": True,
            "reason": (
                "This BUG task has no failing-test RED reproduction captured before the fix, so it cannot complete. "
                "Resume implementation to add a co-authored regression unit test (or record alternate reproduction via "
                "debug-evidence when JVM reproduction is impossible), or ask the developer: if the task is not a bug, "
                "correct the task kind through workflow.py revise; otherwise cancel and restart the task, capturing RED "
                "before changing production code."
            ),
            "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
            "expected": {},
        }

    if "verification_contract" in plan:
        from verification_contract import coverage_report
        coverage = coverage_report(plan, current_run, store)
        if coverage["blocking"]:
            pending = [row for row in coverage["criteria"] if row["id"] in coverage["blocking"]]
            return {
                "code": "ACCEPTANCE_EVIDENCE_REQUIRED", "kind": "HOST_ACTION", "blocking": True,
                "command": f"python .agents/harness.py task coverage --task-id {task_id} --json",
                "reason": "Inspect uncovered approved criteria and associate relevant current evidence with task bind-evidence. "
                          "Missing manual checks require explicit developer sign-off with --criterion-id; missing or failing "
                          "behavior requires resume and correction. Never invent a passing test or reviewer verdict.",
                "inputs": {"task_id": task_id, "run_id": run_id, "criteria": pending},
                "expected": {"success_statuses": ["VERIFIED"]},
            }

    # 9. Complete task
    return {
        "code": "COMPLETE_TASK",
        "kind": "HARNESS_COMMAND",
        "command": f"python .agents/scripts/workflow.py complete --repo . --task-id {task_id}",
        "blocking": True,
        "reason": "All required gates, reviews, and verifications have passed; seal task to READY_FOR_DELIVERY.",
        "inputs": {"repo": ".", "task_id": task_id, "run_id": run_id},
        "expected": {"success_exit_codes": [0], "success_statuses": ["READY_FOR_DELIVERY"]},
    }

