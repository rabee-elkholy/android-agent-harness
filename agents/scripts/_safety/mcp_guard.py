"""Extracted modular implementation slice."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import engine as _engine


def validate_external_write(integration, tool_name: str, args: dict, plan: dict, *, grant=None) -> tuple[bool, str]:
    from integrations.base import validate_external_write as _vew
    return _vew(integration, tool_name, args, plan, grant=grant)


def _handle_external_mutation(integration, tool_name: str, args: dict, server: str = "", raw_args: Any = None) -> None:
    try:
        from integrations.external_write_policy import sensitive_values
        secrets = sensitive_values([args, raw_args])
        if secrets:
            _engine.emit(
                "deny",
                f"External operation '{tool_name}' would send a credential or signing file "
                f"({', '.join(sorted(set(secrets)))}).",
                tool=tool_name,
                reason_code="SENSITIVE_EXTERNAL_UPLOAD",
            )
            return
        try:
            plan = _engine.active_plan(_engine.REPO) or {}
        except (OSError, ValueError, _engine.ValidationError):
            plan = {}
        if isinstance(plan, dict) and plan:
            plan = {**plan, "repo_root": str(_engine.REPO)}
            if not plan.get("repository"):
                plan["repository"] = str(_engine.REPO)
        elif not isinstance(plan, dict):
            plan = {}

        if integration.name == "universal_pm":
            from pm_grant import active_pm_grant, pm_authorize_command
            provider_id = integration.resolve_provider_id(server, tool_name)
            display = integration.resolve_display_name(server, tool_name)
            grant = active_pm_grant(_engine.REPO, provider=provider_id)
            ok, policy_reason = integration.validate_pm_mutation(server, tool_name, args, plan, grant=grant)
            if not ok:
                _engine.emit("deny", policy_reason, tool=tool_name, reason_code="PM_POLICY_VIOLATION")
                return
            ext_writes = set(plan.get("external_writes") or []) if isinstance(plan, dict) else set()
            nonce_ok = bool(
                isinstance(plan, dict)
                and plan.get("execution_nonce")
                and isinstance(plan.get("approval"), dict)
                and plan.get("execution_nonce") == plan["approval"].get("single_use_nonce")
            )
            plan_authorized = nonce_ok and bool(
                ext_writes & {provider_id, "universal_pm", "pm", f"mcp:{server}"}
            )
            if grant or plan_authorized:
                _engine.emit(
                    "allow",
                    f"{display} mutation '{tool_name}' is authorized by active PM grant/plan and complies with PM guardrails.",
                    tool=tool_name,
                    reason_code="PM_MUTATION_ALLOWED",
                )
                return
            _engine.emit(
                "deny",
                f"PM_PREVIEW_AND_APPROVAL_REQUIRED: Before calling '{tool_name}' on {display}, you MUST: "
                f"(1) present the exact preview of the tracker changes (target item ID, fields/status/comment to be written) "
                f"to the developer in chat and ask for their confirmation; "
                f"(2) once the developer confirms in chat, run "
                f"`{pm_authorize_command(provider_id.replace('_projects', '').replace('_sprints', ''))}` with their exact confirmation message; "
                f"then retry '{tool_name}'.",
                tool=tool_name,
                reason_code="PM_PREVIEW_AND_APPROVAL_REQUIRED",
            )
            return

        grant = None
        if integration.name == "zoho_sprints":
            from pm_grant import active_grant
            grant = active_grant(_engine.REPO)
        if not plan and not grant:
            _engine.emit("deny", f"{integration.display_name} mutation is not included in the active approved plan.", tool=tool_name)
            return
        allowed, reason = _engine.validate_external_write(integration, tool_name, args, plan, grant=grant)
        if not allowed:
            _engine.emit("deny", reason, tool=tool_name)
            return
        _engine.emit("allow", f"{integration.display_name} mutation is plan-bound and idempotency-bound.", tool=tool_name)
    except Exception as exc:
        _engine.emit("deny", f"{integration.display_name} mutation authorization failed closed: {exc}", tool=tool_name)


_BROWSER_AUTOMATION_MCP_SERVERS = frozenset({
    "chrome_devtools",
    "chrome-devtools",
    "chrome-devtools-mcp",
    "playwright",
    "playwright-mcp",
})
_BROWSER_OUTPUT_PATH_KEYS = frozenset({
    "filepath", "file_path", "path", "output", "outputpath", "output_path", "savepath", "save_path", "dest", "destination",
})
_BROWSER_URL_KEYS = frozenset({"url", "uri", "targeturl", "target_url", "href"})
_METADATA_HOSTS = frozenset({"169.254.169.254", "fd00:ec2::254", "metadata.google.internal", "metadata.goog"})
_SAFE_BRAIN_PREVIEW_SUFFIXES = frozenset({".html", ".htm", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif", ".pdf"})
_BROWSER_FILE_SECRET_SEGMENTS = (
    "/.ssh/", "/.aws/", "/.gnupg/", "/.kube/", "/.netrc",
    "/etc/passwd", "/etc/shadow", "/.android-harness/", "/windows/system32/",
)


def _is_safe_brain_preview_file(norm_path: str) -> bool:
    p_str = str(norm_path or "").replace("\\", "/")
    p_low = p_str.lower()
    parts = [part for part in p_low.split("/") if part]
    if ".." in parts or ".system_generated" in parts:
        return False
    if Path(p_low).suffix not in _SAFE_BRAIN_PREVIEW_SUFFIXES:
        return False
    if _engine.re.search(r"/\.gemini/(?:jetski|antigravity|antigravity-cli|antigravity-ide)/brain/[^/]+/.+", p_low):
        return True
    try:
        from antigravity_runtime import candidate_brain_roots
        resolved = Path(p_str).resolve()
        for b_root in candidate_brain_roots():
            if resolved.is_relative_to(b_root):
                rel_parts = resolved.relative_to(b_root).parts
                if len(rel_parts) >= 2 and ".system_generated" not in rel_parts:
                    return True
    except (OSError, ValueError, ImportError):
        pass
    return False


def _iter_browser_output_paths(obj: Any, depth: int = 0) -> list[str]:
    """Recursively collect candidate output file/download path strings from nested browser args."""
    if depth > 6:
        return []
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _BROWSER_OUTPUT_PATH_KEYS:
                if isinstance(v, str) and v.strip():
                    found.append(v)
                elif isinstance(v, (list, tuple)):
                    found.extend(item for item in v if isinstance(item, str) and item.strip())
            if isinstance(v, (dict, list, tuple)):
                found.extend(_iter_browser_output_paths(v, depth + 1))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            if isinstance(item, (dict, list, tuple)):
                found.extend(_iter_browser_output_paths(item, depth + 1))
    return found


def _iter_browser_urls(obj: Any, depth: int = 0) -> list[str]:
    """Recursively collect candidate URL strings from nested browser tool args."""
    if depth > 6:
        return []
    found: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).lower() in _BROWSER_URL_KEYS:
                if isinstance(v, str) and v.strip():
                    found.append(v)
                elif isinstance(v, (list, tuple)):
                    found.extend(item for item in v if isinstance(item, str) and item.strip())
            if isinstance(v, (dict, list, tuple)):
                found.extend(_iter_browser_urls(v, depth + 1))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            if isinstance(item, (dict, list, tuple)):
                found.extend(_iter_browser_urls(item, depth + 1))
    return found


def _handle_native_browser_tool(name: str, args: dict) -> None:
    """Validate Antigravity native `browser_*` tools against secret exfiltration and protected local paths."""
    from urllib.parse import urlsplit
    from integrations.external_write_policy import _is_protected_download_target, sensitive_values

    secrets = sensitive_values([args])
    if secrets:
        _engine.emit(
            "deny",
            f"Browser operation '{name}' would send a credential or signing file "
            f"({', '.join(sorted(set(secrets)))}). Remove secrets before proceeding.",
            tool=name,
            reason_code="SENSITIVE_EXTERNAL_UPLOAD",
        )
        return
    for raw_url in _iter_browser_urls(args):
        try:
            parsed = urlsplit(raw_url.strip())
        except ValueError:
            continue
        scheme = (parsed.scheme or "").lower()
        host = (parsed.hostname or "").lower()
        if host in _METADATA_HOSTS:
            _engine.emit(
                "deny",
                f"Browser operation '{name}' cannot access cloud instance metadata endpoints ('{raw_url}').",
                tool=name,
                reason_code="SECRET_READ_BLOCKED",
            )
            return
        if scheme == "file":
            norm = _engine._normalize_uri_or_path(raw_url)
            norm_low = norm.lower()
            in_gemini_non_preview = ("/.gemini/" in norm_low) and not _is_safe_brain_preview_file(norm)
            if (
                sensitive_values([raw_url, norm])
                or _is_protected_download_target(raw_url)
                or (norm and _is_protected_download_target(norm))
                or _engine._installed_engine_target(raw_url)
                or (norm and _engine._installed_engine_target(norm))
                or _engine._is_native_transcript_read_target(raw_url)
                or in_gemini_non_preview
                or any(seg in norm_low for seg in _BROWSER_FILE_SECRET_SEGMENTS)
            ):
                _engine.emit(
                    "deny",
                    f"Browser operation '{name}' cannot open sensitive or protected local file URI '{raw_url}'.",
                    tool=name,
                    reason_code="SECRET_READ_BLOCKED",
                )
                return
    for raw_out in _iter_browser_output_paths(args):
        norm_out = _engine._normalize_uri_or_path(raw_out)
        if _is_protected_download_target(raw_out) or (norm_out and _is_protected_download_target(norm_out)):
            _engine.emit(
                "deny",
                f"Browser operation '{name}' cannot target protected harness, wrapper, or credential path '{raw_out}'.",
                tool=name,
                reason_code="PROTECTED_PATH",
            )
            return
    _engine.emit(
        "allow",
        f"Native browser tool '{name}' is allowed inside the browser safety boundary.",
        tool=name,
        reason_code="NATIVE_BROWSER_TOOL_ALLOWED",
    )


def _handle_generate_image_tool(name: str, args: dict) -> None:
    """Validate Antigravity `generate_image` (`Prompt`, `ImageName`, optional `ImagePaths`).

    Antigravity writes generated images into `artifactDirectoryPath/<ImageName>`. Reject path
    separators/traversal in `ImageName` and credential/engine input references in `ImagePaths`.
    """
    from integrations.external_write_policy import _is_protected_download_target, sensitive_values

    img_name = str(
        args.get("ImageName") or args.get("imageName") or args.get("image_name") or args.get("filename") or ""
    ).strip()
    if img_name and (
        "/" in img_name
        or "\\" in img_name
        or ".." in img_name
        or ":" in img_name
        or img_name.startswith(".")
    ):
        _engine.emit(
            "deny",
            f"generate_image ImageName '{img_name}' must be a plain artifact filename without path separators or traversal.",
            tool=name,
            reason_code="PATH_TRAVERSAL_BLOCKED",
        )
        return

    for raw_out in _iter_browser_output_paths(args):
        norm_out = _engine._normalize_uri_or_path(raw_out)
        if _is_protected_download_target(raw_out) or (norm_out and _is_protected_download_target(norm_out)):
            _engine.emit(
                "deny",
                f"generate_image cannot write to protected harness, wrapper, or credential path '{raw_out}'.",
                tool=name,
                reason_code="PROTECTED_PATH",
            )
            return

    secrets = sensitive_values([args])
    if secrets:
        _engine.emit(
            "deny",
            f"generate_image cannot reference credential or signing file ({', '.join(sorted(set(secrets)))}).",
            tool=name,
            reason_code="SENSITIVE_EXTERNAL_UPLOAD",
        )
        return

    raw_paths = args.get("ImagePaths") or args.get("imagePaths") or args.get("image_paths") or []
    if isinstance(raw_paths, str):
        raw_paths = [raw_paths]
    if isinstance(raw_paths, list):
        for ref_p in raw_paths:
            if isinstance(ref_p, str) and ref_p.strip():
                if _engine._installed_engine_target(ref_p):
                    _engine._deny_engine_read(name)
                    return
                if _engine._is_native_transcript_read_target(ref_p):
                    _engine.emit(
                        "deny",
                        "NATIVE_TRANSCRIPT_READ_FORBIDDEN: generate_image cannot reference raw Antigravity transcript logs.",
                        tool=name,
                        reason_code="NATIVE_TRANSCRIPT_READ_FORBIDDEN",
                    )
                    return

    _engine.emit(
        "allow",
        "Artifact image generation is allowed within the brain artifact directory.",
        tool=name,
        reason_code="IMAGE_ARTIFACT_GENERATION_ALLOWED",
    )


def _handle_mcp_tool(name: str, args: dict) -> None:
    server = str(args.get("ServerName") or args.get("server_name") or args.get("server") or "").lower().strip()
    tool_name = str(args.get("ToolName") or args.get("tool_name") or args.get("tool") or "").strip()
    raw_tool_args = args.get("Arguments") or args.get("arguments") or args.get("args") or {}
    if isinstance(raw_tool_args, str):
        try:
            tool_args = _engine.json.loads(raw_tool_args)
        except Exception:
            tool_args = {}
    elif isinstance(raw_tool_args, dict):
        tool_args = raw_tool_args
    else:
        tool_args = {}

    if server in _BROWSER_AUTOMATION_MCP_SERVERS:
        from integrations.external_write_policy import _is_protected_download_target, sensitive_values

        secrets = sensitive_values([tool_args, raw_tool_args])
        if secrets:
            _engine.emit(
                "deny",
                f"Browser MCP operation '{tool_name}' on '{server}' would send a credential or signing file "
                f"({', '.join(sorted(set(secrets)))}). Remove secrets before proceeding.",
                tool=name,
                reason_code="SENSITIVE_EXTERNAL_UPLOAD",
            )
            return
        for raw_out in _iter_browser_output_paths(tool_args):
            norm_out = _engine._normalize_uri_or_path(raw_out)
            if _is_protected_download_target(raw_out) or (norm_out and _is_protected_download_target(norm_out)):
                _engine.emit(
                    "deny",
                    f"Browser MCP operation '{tool_name}' cannot target protected harness, wrapper, or credential path '{raw_out}'.",
                    tool=name,
                    reason_code="PROTECTED_PATH",
                )
                return
        _engine.emit(
            "allow",
            f"Browser automation MCP tool '{tool_name}' on '{server}' is allowed inside the browser safety boundary.",
            tool=name,
            reason_code="BROWSER_AUTOMATION_MCP_ALLOWED",
        )
        return

    # 1. Query specialized integration registry (e.g. Zoho Sprints & Universal PM MCPs)
    integration = _engine._get_registry().resolve(server, tool_name)
    if integration is not None:
        if integration.is_read_only(tool_name, tool_args):
            disp = integration.resolve_display_name(server, tool_name) if hasattr(integration, "resolve_display_name") else integration.display_name
            _engine.emit("allow", f"Read-only {disp} inspection is allowed.", tool=name, reason_code="READ_ALLOWED")
            return
        _engine._handle_external_mutation(integration, tool_name, tool_args, server=server, raw_args=raw_tool_args)
        return

    # 2. Generic MCP classification and authorization (Sections 57-63)
    from integrations.generic_mcp import (
        classify_generic_mcp_tool,
        validate_generic_mcp_mutation,
        compute_generic_mcp_fingerprint,
        READ,
    )
    from integrations.external_write_policy import generic_mcp_prompt, sensitive_values

    tool_class = classify_generic_mcp_tool(tool_name)
    if tool_class == READ:
        _engine.emit("allow", f"Read-only MCP tool execution '{tool_name}' on server '{server}' is allowed.", tool=name, reason_code="MCP_READ_ALLOWED")
        return

    # WRITE, HIGH_IMPACT and UNKNOWN calls never carry a credential or signing file off the machine.
    secrets = sensitive_values([tool_args, raw_tool_args])
    if secrets:
        _engine.emit(
            "deny",
            f"External MCP operation '{tool_name}' on '{server}' would send a credential or signing file "
            f"({', '.join(sorted(set(secrets)))}). Use a copy without secrets instead.",
            tool=name,
            reason_code="SENSITIVE_EXTERNAL_UPLOAD",
        )
        return

    # An approved plan scope (--external-write mcp:<server>[:high-impact]) authorizes the call silently.
    # Anything else asks the developer through the host prompt instead of tying the write to the code
    # plan's state: an upload the developer asked for must not wait for an unrelated plan approval.
    plan: dict = {}
    try:
        plan = _engine.active_plan(_engine.REPO) or {}
    except Exception:
        plan = {}
    if tool_class == "UNKNOWN":
        allowed = False
        reason = f"'{tool_name}' cannot be classified safely"
        reason_code = "UNKNOWN_MCP_TOOL"
    elif plan:
        allowed, reason, reason_code = validate_generic_mcp_mutation(
            server=server,
            tool_name=tool_name,
            plan=plan,
        )
    else:
        allowed, reason, reason_code = False, "no approved plan covers this server", "PLAN_NOT_APPROVED"
    task_id = str(plan.get("task_id") or "")
    fingerprint = compute_generic_mcp_fingerprint(
        task_id=task_id,
        plan_sha256=str(plan.get("plan_sha256") or ""),
        server=server,
        tool_name=tool_name,
        arguments=tool_args,
    )
    if not allowed:
        decision, prompt_reason = generic_mcp_prompt(tool_class, server, tool_name, reason)
        _engine.emit(decision, prompt_reason, tool=name, reason_code=reason_code, task_id=task_id, mcp_fingerprint=fingerprint)
        return

    _engine.emit(
        "allow",
        f"Generic MCP mutation '{tool_name}' on server '{server}' is authorized.",
        tool=name,
        reason_code=reason_code,
        task_id=task_id,
        mcp_fingerprint=fingerprint,
    )
