"""Low-noise task-state reminder for hosts that support PreInvocation hooks."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _repo_files import REPO, is_android_or_harness_workspace, is_plugin_bundle_mode, resolve_runtime_repo  # noqa: E402
from _vnext_common import ValidationError, state_root  # noqa: E402


def _project_notes_reminder() -> str:
    try:
        from project_context import load_project_notes
        notes = load_project_notes(REPO)
        if notes.get("has_custom_notes"):
            secs = ", ".join(notes.get("sections") or []) or "custom rules"
            return (
                f" Mandatory repo conventions in `.agents/project-context/project-notes.md` ({secs}) — "
                "read and strictly follow before planning, coding, or Zoho updates."
            )
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        return ""
    return ""


def _developer_instructions_reminder(plan: dict | None = None) -> str:
    try:
        bound = list((plan or {}).get("developer_instructions") or [])
        if bound:
            ids = ", ".join(str(i.get("id") or "inst") for i in bound[:3])
            return f" Active developer instructions bound to task ({len(bound)}: {ids}) — enforce strictly."
        from project_context import load_developer_instructions_cached
        active = load_developer_instructions_cached(REPO, active_only=True)
        if active:
            ids = ", ".join(str(i.get("id") or "inst") for i in active[:3])
            return (
                f" Active developer instructions in `.agents/project-context/developer-instructions.json` "
                f"({len(active)}: {ids}) — honor across discovery, planning, and edits."
            )
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        return ""
    return ""


def _bridge_reminder() -> str:
    st = state_root(REPO)
    if not (st / "task-bridge.json").is_file() and not (st / "task-bridges.json").is_file():
        return ""
    try:
        from task_bridge import pending_bridge_reminder
        return pending_bridge_reminder(REPO)
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        return ""


def _post_subagent_directive(conversation_id: str) -> tuple[str, str]:
    if not conversation_id:
        return ("", "")
    if not (state_root(REPO) / "utility-subagents.json").is_file():
        return ("", "")
    try:
        from delegation_policy import pending_post_subagent_directive
        return pending_post_subagent_directive(REPO, conversation_id)
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        return ("", "")


def _has_subagent_transcript_signature(conversation_id: str) -> bool:
    """Detect Turn-0 subagent transcripts (#200026 prefix-cache lock) before ledger binding completes."""
    if not conversation_id:
        return False
    try:
        from antigravity_runtime import prefer_full_transcript, resolve_transcript
        tp = prefer_full_transcript(resolve_transcript(conversation_id))
        if tp is None or not tp.is_file():
            return False
        head = tp.read_text(encoding="utf-8", errors="replace")[:4096]
        if '"USER_EXPLICIT"' in head:
            return False
        return (
            "MESSAGE_PRIORITY_HIGH" in head
            or "HARNESS_SCOUT_FINGERPRINT=" in head
            or "REVIEWER_FINGERPRINT=" in head
        )
    except Exception:
        return False


def _has_explicit_user_turn(conversation_id: str) -> bool:
    if not conversation_id:
        return False
    try:
        from antigravity_runtime import prefer_full_transcript, resolve_transcript
        tp = prefer_full_transcript(resolve_transcript(conversation_id))
        if tp is not None and tp.is_file():
            return '"USER_EXPLICIT"' in tp.read_text(encoding="utf-8", errors="replace")[:4096]
    except OSError:
        return False
    return False


def _has_fresh_unbound_subagent_spawn(repo: Path, conversation_id: str) -> bool:
    """Detect Turn-0 child subagent invocations before Antigravity flushes step 1 or PostToolUse binds execution_id."""
    if not conversation_id or _has_explicit_user_turn(conversation_id):
        return False
    import time
    now_ts = time.time()
    st_dir = state_root(repo)
    # 1) Unbound utility subagent (Scout / Worker / Specialist) spawned <60s ago by a different parent conversation
    util_f = st_dir / "utility-subagents.json"
    if util_f.is_file():
        try:
            udoc = json.loads(util_f.read_text(encoding="utf-8-sig"))
            for ent in (udoc.get("entries") or []) if isinstance(udoc, dict) else []:
                if not isinstance(ent, dict):
                    continue
                p_cid = str(ent.get("parent_conversation_id") or "").strip()
                if (
                    p_cid
                    and p_cid != conversation_id
                    and not ent.get("execution_id")
                    and not ent.get("wave_completed")
                    and not ent.get("dispatch_failed")
                ):
                    ts_e = float(ent.get("dispatched_at_epoch") or ent.get("dispatched_epoch") or ent.get("created_epoch") or 0.0)
                    if ts_e > 0 and abs(now_ts - ts_e) < 60.0:
                        return True
        except (OSError, ValueError, TypeError):
            _u_err = True
    # 2) Unbound V2 final or phase reviewer when a different Lead conversation is recorded
    lead_cids: set[str] = set()
    for lead_file, lead_key in (("live-session-models.json", "latest_lead_cid"), ("active-conversation.json", "conversation_id")):
        lf_p = st_dir / lead_file
        if lf_p.is_file():
            try:
                ldoc = json.loads(lf_p.read_text(encoding="utf-8-sig"))
                if isinstance(ldoc, dict) and ldoc.get(lead_key):
                    lead_cids.add(str(ldoc[lead_key]).strip())
            except (OSError, ValueError):
                _l_err = True
    if lead_cids and conversation_id not in lead_cids:
        act_f = st_dir / "active-task.json"
        if act_f.is_file():
            try:
                tid = str(json.loads(act_f.read_text(encoding="utf-8-sig")).get("task_id") or "").strip()
                if tid:
                    tdir = st_dir / "tasks" / tid
                    crun_f = tdir / "current-run.json"
                    if crun_f.is_file():
                        rid = str(json.loads(crun_f.read_text(encoding="utf-8-sig")).get("run_id") or "").strip()
                        led_f = tdir / "review-execution" / rid / "ledger.json" if rid else None
                        if led_f and led_f.is_file():
                            revs = (json.loads(led_f.read_text(encoding="utf-8-sig")).get("reviewers") or {})
                            if any(isinstance(v, dict) and v.get("state") == "DISPATCHED" and not v.get("execution_id") for v in revs.values()):
                                return True
                    ps_f = tdir / "phase-state.json"
                    if ps_f.is_file():
                        cur_pid = str(json.loads(ps_f.read_text(encoding="utf-8-sig")).get("current_phase_id") or "").strip()
                        pled_f = tdir / "phases" / cur_pid / "review" / "ledger.json" if cur_pid else None
                        if pled_f and pled_f.is_file():
                            prevs = (json.loads(pled_f.read_text(encoding="utf-8-sig")).get("reviewers") or {})
                            if any(isinstance(v, dict) and v.get("state") == "DISPATCHED" and not v.get("execution_id") for v in prevs.values()):
                                return True
            except (OSError, ValueError, TypeError):
                _r_err = True
    return False


def _system_message_payload(message: str) -> str:
    """Format canonical Antigravity PreInvocation injectSteps payload without metadata (#1394/#209526 utils.ScrubInternalFields panic guard)."""
    return json.dumps({
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": message,
                }
            }
        ]
    })


def _is_reviewer_conversation(repo: Path, conversation_id: str, payload: dict | None = None) -> bool:
    """Prevent injecting implementer workflow/ask_question prompts into isolated reviewer or utility subagents.

    Also enforces byte-identical Turn-0 systemInstruction+tools prefix stability (#200026) across
    Scout, Specialist, and Reviewer subagents before PostToolUse execution_id binding finishes.
    """
    if isinstance(payload, dict):
        if payload.get("isSubagent") is True or payload.get("parentConversationId") or payload.get("parent_conversation_id") or payload.get("subagentType"):
            return True
        root_cid = str(payload.get("rootConversationId") or payload.get("root_conversation_id") or "").strip()
        if root_cid and conversation_id and root_cid != conversation_id:
            return True
    if not conversation_id:
        return False
    if os.environ.get("HARNESS_UTILITY_AGENT", "").strip() or (state_root(repo) / "utility-subagents.json").is_file():
        try:
            from delegation_policy import utility_subagent_context
            if utility_subagent_context(repo, conversation_id, bind=False) is not None:
                return True
        except (ImportError, OSError, ValueError, KeyError, ValidationError):
            pass
    if _has_subagent_transcript_signature(conversation_id):
        return True
    if _has_fresh_unbound_subagent_spawn(repo, conversation_id):
        return True
    try:
        from reviewer_host import active_reviews, reviewer_context
        if not any(True for _ in active_reviews(repo)):
            return False
        ctx = reviewer_context(repo, conversation_id, bind=False)
        if not ctx:
            return False
        if ctx.get("role"):
            return True
        if ctx.get("unverified_reviewer"):
            st_dir = state_root(repo)
            lead_f = st_dir / "live-session-models.json"
            lead_cid = ""
            if lead_f.is_file():
                try:
                    lead_cid = str(json.loads(lead_f.read_text(encoding="utf-8-sig")).get("latest_lead_cid") or "").strip()
                except (OSError, ValueError):
                    lead_cid = ""
            if lead_cid and conversation_id != lead_cid:
                return True
        return False
    except Exception:
        return False


def _message() -> str:
    # Keep this hook read-only and independent of the evidence router. Native
    # ephemeral messages need a current reminder, not a second policy document.
    return (_compact_message() +
            " Use the canonical language-adaptive task cards in .agents/rules/harness-rules.md. Follow the returned NEXT_ACTION; query task status only when it is missing. "
            "For an unresolved material decision, ask the developer about it with `ask_question` before you draft.")


def _compact_message() -> str:
    from _vnext_common import configure_utf8_output
    configure_utf8_output()
    try:
        from mutation_guard import active_plan
        plan = active_plan(REPO)
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        plan = {}
    notes_rem = _project_notes_reminder() + _developer_instructions_reminder(plan)
    mode_tag = ""
    try:
        from execution_mode import resolve_effective_execution_mode
        em = resolve_effective_execution_mode(REPO, plan=plan if isinstance(plan, dict) and plan else None)
        if em.get("selection_required"):
            mode_tag = " [Execution Mode: heavy task warrants Web-Relay — ask via `ask_question`]"
        elif em.get("configured_mode") == "unset" and em.get("effective_scope") == "default_local":
            mode_tag = " [Execution Mode: local-default (prompts for Web-Relay only on heavy tasks)]"
        elif em.get("mode") in {"normal", "web"}:
            mode_tag = f" [Execution Mode: {em['mode']} ({em.get('effective_scope')})]"
    except Exception:
        mode_tag = ""
    try:
        from antigravity_runtime import inspect_nov15_antigravity_hazards
        from platform_quirks import is_quirk_enabled
        q_200467 = is_quirk_enabled("200467", repo=REPO)
        q_1649 = is_quirk_enabled("1649", repo=REPO, respect_platform=True)
        nov15 = inspect_nov15_antigravity_hazards(REPO) if (q_200467 or q_1649) else {}
        if q_200467 and nov15.get("hydrogen_extra_leak_active"):
            mode_tag += (
                f" [QUOTA-LEAK GUARD #200467: Active model `{nov15.get('active_lead_model')}` (`Hydrogen Extra` / `xhigh`) "
                "silently drains 3x Gemini 4 Argon weekly quota — switch model selector down to `Gemini 4 Hydrogen High` (1x) or `Carbon Medium`]"
            )
        if q_1649 and nov15.get("hydrogen_medium_win_tool_risk"):
            mode_tag += (
                f" [THINKING-DROP GUARD #1649: Active model `{nov15.get('active_lead_model')}` (`Hydrogen Medium`) on Windows "
                "can drop `thinking_tokens` to 0 after `read_file`/`view_file` (#201731) — switch selector to `Gemini 4 Hydrogen (High)` (same 1x quota) and prefer `symbol outline/read`]"
            )
    except (ImportError, OSError, ValueError, KeyError, TypeError, ValidationError):
        nov15 = {}
    companion_tag = ""
    try:
        from companion_workspaces import load_companion_workspaces
        comp_entries = load_companion_workspaces(REPO)
        if comp_entries:
            comp_names = ", ".join(str(c.get("label") or Path(str(c.get("path") or "")).name) for c in comp_entries[:4])
            companion_tag = (
                f" [Companion Workspace Isolation ({comp_names}): Android/Harness rules, plans, and gates apply ONLY to the primary Android repo; "
                "work on companion/server repo(s) directly with general coding & testing standards only — primary-repo Git stays developer-owned; companion Git add/commit/push asks the developer to confirm, destructive Git stays denied.]"
            )
    except (ImportError, OSError, ValueError):
        companion_tag = ""
    if not plan:
        if os.environ.get("HARNESS_PLUGIN_MODE") == "1" and not (REPO / ".agents").is_dir() and not _is_raw_kit_repo(REPO):
            return (
                "Android Harness Plugin (advisory mode): `.agents/` is not installed in this repo yet. "
                "Universal safety guards are active; run `android-harness init` to enable approval-first plan and verification gates."
            )
        bridge_rem = _bridge_reminder()
        return f"Android Harness: Idle (no active task).{mode_tag} Use `python .agents/harness.py graph` (or `harness-scout-agent` for multi-file sweeps) for discovery.{notes_rem}{companion_tag}{bridge_rem}"
    status = str(plan.get("status") or "UNKNOWN")
    task_id = str(plan.get("task_id") or "unknown")
    if status == "IMPLEMENTING":
        return (
            f"Harness [Task {task_id}: IMPLEMENTING]{mode_tag}: Autonomous execution. Do not create new plans or ask for Proceed. "
            f"Record in-scope developer refinements via `python .agents/harness.py task plan-note --task-id {task_id} --text \"<english summary>\" --source conversation --proof-reference \"<words>\"` before `prepare-verification`. "
            f"When a background command or subagent is still running, write at most one short status sentence and end your turn immediately with ZERO tool calls (plain text only, never an empty function call); never read `.system_generated/tasks/*.log` and never simulate or fabricate background completion outputs.{notes_rem}{companion_tag}"
        )
    if status == "VERIFYING":
        return (
            f"Harness [Task {task_id}: VERIFYING]: Order: 1. preflight -> 2. unit tests -> 3. routed reviewers -> 4. device install (after ALL reviewers pass) -> 5. immediate `ask_question` first token (zero pre-tool prose, 3-section mobile walkthrough, no `|` tables) -> 6. task complete. "
            f"Run workflow.py resume for fixes; do not stall on follow-ups (phone E2E follows .agents/skills/phone-e2e/SKILL.md). "
            f"When a background command or subagent is running, write at most one short status sentence and end your turn immediately with ZERO tool calls (plain text only, never an empty function call); never read `.system_generated/tasks/*.log` and never simulate or fabricate subagent/task outputs.{notes_rem}{companion_tag}"
        )
    if status == "BLOCKED":
        blocked = plan.get("blocked_reviewers", [])
        blocked_str = f" ({', '.join(blocked)})" if blocked else ""
        return f"Harness [Task {task_id}: BLOCKED{blocked_str}]: Resume before fixing issues: `python .agents/scripts/workflow.py resume --repo . --task-id {task_id}`{notes_rem}{companion_tag}"
    if status == "READY_FOR_DELIVERY":
        return f"Harness [Task {task_id}: READY_FOR_DELIVERY]: Git actions belong to the developer. Invoke `ask_question` IMMEDIATELY as your first token (ZERO pre-tool chat prose) with the Commit & Delivery Card inside `question`.{notes_rem}{companion_tag}"
    return f"Harness [Task {task_id}: {status}]{mode_tag}: Discovery uses `python .agents/harness.py graph`. Discuss edge cases in chat before planning; only cancel when explicitly asked (workflow.py cancel).{notes_rem}{companion_tag}"


def _current_task_state() -> tuple[str, str]:
    try:
        from mutation_guard import active_plan
        plan = active_plan(REPO)
    except (ImportError, OSError, ValueError, KeyError, ValidationError):
        plan = {}
    if not plan:
        return ("", "IDLE")
    return (str(plan.get("task_id") or "unknown"), str(plan.get("status") or "UNKNOWN"))


def _unchanged_state_message(task_id: str, status: str) -> str:
    if not task_id or status == "IDLE":
        if os.environ.get("HARNESS_PLUGIN_MODE") == "1" and not (REPO / ".agents").is_dir() and not _is_raw_kit_repo(REPO):
            return "Android Harness Plugin (advisory mode): `.agents/` not installed; universal safety active."
        return "Android Harness: Idle (no active task)."
    return f"Harness [{task_id}:{status}]: State unchanged; yield plain text (ZERO tool calls) if bg runs, else NEXT_ACTION."


def _is_raw_kit_repo(repo: Path) -> bool:
    return (repo / "harness_cli.py").is_file() and (repo / "agents" / "VERSION").is_file() and not (repo / ".agents").is_dir()


def _reminder_cache_path(repo: Path) -> Path:
    if os.environ.get("HARNESS_PLUGIN_MODE") == "1" and not (repo / ".agents").is_dir():
        return state_root(repo).parent / "cache" / "reminder-state.json"
    return repo / ".agents" / "cache" / "reminder-state.json"


def _has_any_seen_state(conversation_id: str) -> bool:
    if not conversation_id or _is_raw_kit_repo(REPO):
        return False
    cache_path = _reminder_cache_path(REPO)
    try:
        if cache_path.is_file():
            data = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            return isinstance(data, dict) and conversation_id in data
    except (OSError, ValueError):
        return False
    return False


def _has_seen_state(conversation_id: str, state_key: str) -> bool:
    if not conversation_id or _is_raw_kit_repo(REPO):
        return False
    cache_path = _reminder_cache_path(REPO)
    try:
        if cache_path.is_file():
            data = json.loads(cache_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and data.get(conversation_id) == state_key:
                return True
    except (OSError, ValueError):
        return False
    return False


def _record_seen_state(conversation_id: str, state_key: str) -> None:
    if not conversation_id or _is_raw_kit_repo(REPO):
        return
    cache_path = _reminder_cache_path(REPO)
    try:
        from evidence_store import StateLock
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        with StateLock(cache_path.parent / ".reminder-state-lock"):
            data: dict[str, str] = {}
            if cache_path.is_file():
                try:
                    raw = json.loads(cache_path.read_text(encoding="utf-8-sig"))
                    if isinstance(raw, dict):
                        data = {str(k): str(v) for k, v in list(raw.items())[-49:]}
                except (OSError, ValueError):
                    data = {}
            data[conversation_id] = state_key
            from _vnext_common import atomic_write_json
            atomic_write_json(cache_path, data)
    except (OSError, ValueError, ImportError):
        return


def _update_notice() -> str:
    """Newer-release notice at the start of a conversation (non-blocking cached read + async refresh, never raises)."""
    try:
        from check_kit_update import update_notice
        return update_notice(non_blocking=True)
    except Exception:
        return ""


def main() -> None:
    try:
        raw = __import__('_vnext_common').read_utf8_stdin()
        payload = json.loads(raw) if raw.strip() else {}
        _sd_here = Path(__file__).resolve().parent
        if is_plugin_bundle_mode(_sd_here) and not os.environ.get("HARNESS_REPO", "").strip():
            os.environ["HARNESS_PLUGIN_MODE"] = "1"
            global REPO
            REPO = resolve_runtime_repo(_sd_here, payload if isinstance(payload, dict) else None)
            import _repo_files as _rf_mod
            _rf_mod.REPO = REPO
            if not is_android_or_harness_workspace(REPO):
                print("{}")
                return
        invocation = payload.get("invocationNum") if isinstance(payload, dict) else None
        conversation_id = str(
            (payload.get("conversationId") or payload.get("conversation_id") or "")
            if isinstance(payload, dict) else ""
        ).strip()
        model_name = str(
            (payload.get("modelName") or payload.get("model_name") or "")
            if isinstance(payload, dict) else ""
        ).strip()
        if conversation_id and _is_reviewer_conversation(REPO, conversation_id, payload if isinstance(payload, dict) else None):
            if type(invocation) is int and invocation > 0:
                try:
                    from delegation_policy import get_subagent_budget_reminder
                    sub_rem = get_subagent_budget_reminder(REPO, conversation_id, invocation)
                    if sub_rem:
                        print(_system_message_payload(sub_rem))
                        return
                except (ImportError, OSError, ValueError, KeyError, TypeError, ValidationError):
                    sub_rem = ""
            print("{}")
            return
        if isinstance(payload, dict) and (
            payload.get("isSideQuestion")
            or payload.get("is_side_question")
            or payload.get("sideQuestion")
            or payload.get("side_question")
            or str(payload.get("mode") or payload.get("surface") or "").strip().lower() in {"btw", "/btw", "side_question", "side-question"}
        ):
            print("{}")
            return
        model_hazard_prefix = ""
        m_low = model_name.lower()
        if ("4.6" in m_low and "claude" in m_low) or "gpt-oss-120b" in m_low or "gpt-oss 120b" in m_low:
            model_hazard_prefix = (
                f"[MODEL RETIRED (Nov 18, 2026): `{model_name}` was removed from Antigravity] Switch model selector to `Claude Sonnet 5.5 (Thinking)`, `Claude Opus 5.5 (Thinking)`, or `Gemini 4 Hydrogen High`. "
            )
        elif any(tok in m_low for tok in ("gemini-3.8-flash", "gemini 3.8 flash", "gemini-3.7-flash", "gemini-3.6-flash", "gemini-4-argon", "gemini 4 argon", "gemini-3.1-pro", "gemini 3.1 pro")):
            model_hazard_prefix = (
                f"[MODEL RETIRED ON CONSUMER PLANS (Nov 30, 2026; Enterprise-only): `{model_name}`] Switch model selector to `Gemini 4 Hydrogen High`, `Gemini 4 Neon High`, or `Gemini 4 Carbon` (Enterprise accounts may ignore). "
            )
        elif "hydrogen" in m_low and "medium" in m_low:
            try:
                from platform_quirks import is_quirk_enabled as _is_q_en
                if _is_q_en("1649", repo=REPO, respect_platform=True):
                    model_hazard_prefix = (
                        f"[THINKING-DROP GUARD #1649: `{model_name}` on Windows can drop `thinking_tokens` to 0 after workspace `read_file`/`view_file` calls (#201731)] "
                        "Switch model selector to `Gemini 4 Hydrogen (High)` (same 1.00x quota) and pass `Model='flash'` on `harness-scout-agent`. "
                    )
            except ImportError:
                pass
        wave_key, wave_directive = _post_subagent_directive(conversation_id)
        # Antigravity is 0-indexed (0 is first call); 1-indexed hosts start at 1.
        # Avoid dumping the full initial reminder + update check twice when invocation 0 already ran.
        initial = type(invocation) is int and (
            invocation == 0
            or (invocation == 1 and (not conversation_id or not _has_any_seen_state(conversation_id)))
        )
        if initial:
            msg = f"{_message()} {_update_notice()}".strip()
            if wave_directive:
                msg = f"{msg} {wave_directive}"
            if conversation_id:
                tid, st = _current_task_state()
                state_key = f"{tid}:{st}:{wave_key}" if wave_key else f"{tid}:{st}"
                _record_seen_state(conversation_id, state_key)
        elif conversation_id:
            tid, st = _current_task_state()
            state_key = f"{tid}:{st}:{wave_key}" if wave_key else f"{tid}:{st}"
            if _has_seen_state(conversation_id, state_key):
                # Injected systemMessage steps persist in conversation history; emit {} when state is unchanged
                # and no new wave directive, model hazard, or pending idle bridge requires attention.
                has_idle_bridge = (not tid and st == "IDLE" and bool(_bridge_reminder()))
                if not wave_directive and not model_hazard_prefix and not has_idle_bridge:
                    print("{}")
                    return
                msg = _unchanged_state_message(tid, st)
                if wave_directive:
                    msg = f"{msg} {wave_directive}"
            else:
                msg = _compact_message() if not wave_directive else f"{_unchanged_state_message(tid, st)} {wave_directive}"
                _record_seen_state(conversation_id, state_key)
        else:
            msg = _compact_message()
        if model_hazard_prefix:
            msg = f"{model_hazard_prefix}{msg}"
        print(_system_message_payload(msg))
    except Exception:
        print("{}")


if __name__ == "__main__":
    main()
