"""Authoritative tool vocabulary for Google Antigravity and the Android Agent Harness."""
from __future__ import annotations

ANTIGRAVITY_TOOLS = frozenset({
    "run_command",
    "manage_task",
    "schedule",
    "view_file",
    "read_file",
    "write_to_file",
    "write_file",
    "replace_file_content",
    "multi_replace_file_content",
    "edit_file",
    "list_dir",
    "find_by_name",
    "grep_search",
    "invoke_subagent",
    "run_workflow",
    "define_subagent",
    "send_message",
    "manage_subagents",
    "ask_question",
    "read_url_content",
    "search_web",
    "read_resource",
    "list_resources",
    "generate_image",
    "call_mcp_tool",
})

MUTATION_TOOLS = frozenset({
    "write_to_file",
    "write_file",
    "replace_file_content",
    "multi_replace_file_content",
    "edit_file",
    "apply_patch",
    "edit",
    "multiedit",
    "create_file",
    "delete_file",
    "move_file",
    "rename_file",
})

READ_ONLY_TOOLS = frozenset({
    "view_file",
    "read_file",
    "list_dir",
    "find_by_name",
    "grep_search",
    "read_url_content",
    "search_web",
    "read_resource",
    "list_resources",
    "ask_question",
    "generate_image",
})

SUBAGENT_ORCHESTRATION_TOOLS = frozenset({
    "invoke_subagent",
    "run_workflow",
    "send_message",
    "define_subagent",
    "manage_subagents",
    "manage_task",
    "schedule",
})

CORE_ROUTED_REVIEWERS = (
    "bug-test-reviewer-agent",
    "security-perf-reviewer-agent",
    "arch-regression-reviewer-agent",
    "spec-compliance-agent",
)

ON_DEMAND_SPECIALIST_AGENTS = (
    "qa-diagnostics-agent",
    "android-ui-expert-agent",
)

# Active Google Antigravity v2.36+/CLI v1.5.20+ built-in tool names only
# (https://antigravity.google/docs/hooks/#supported-tools & /docs/subagents).
# Avoid retired legacy names (`view_file`, `grep_search`, `find_by_name`, `list_dir`) in
# `.agents/agents/*/agent.md` YAML `tools:`, as Antigravity documents a subagent hang hazard
# when unmapped tool names appear in frontmatter. `hooks.json` retains legacy matchers for
# older host compatibility.
ANTIGRAVITY_REVIEWER_TOOLS = (
    "read_file",
)

CORE_UTILITY_AGENTS = (
    "harness-scout-agent",
)

ANTIGRAVITY_SCOUT_TOOLS = (
    "read_file",
    "run_command",
)

ANTIGRAVITY_SUBAGENT_ALLOWED_KEYS = (
    "Prompt",
    "Role",
    "TypeName",
    "Workspace",
)
