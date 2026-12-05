"""Materialize a standalone Agent Plugins 1.1.0 distribution bundle for `agy plugin validate --strict` / install.

Antigravity's plugin schema (`https://antigravity.google/schemas/v1/plugin.json`) loads `skills/`,
`rules/`, `agents/<role>.md`, `hooks.json`, and `README.md` directly from `<plugin-root>`, and runs
lifecycle hooks with `cwd=<plugin-root>` using `./scripts/...` relative paths.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents" / "scripts"))


def _rewrite_plugin_hooks(raw_hooks: dict) -> dict:
    """Normalize hook commands to `python ./scripts/...` for `agy plugin validate --strict`."""
    out = json.loads(json.dumps(raw_hooks))
    for group in out.values():
        if not isinstance(group, dict):
            continue
        for event_name, entries in group.items():
            if not isinstance(entries, list):
                continue
            for item in entries:
                if not isinstance(item, dict):
                    continue
                if "hooks" in item and isinstance(item["hooks"], list):
                    for h in item["hooks"]:
                        if isinstance(h, dict) and isinstance(h.get("command"), str):
                            h["command"] = h["command"].replace("python scripts/", "python ./scripts/")
                elif isinstance(item.get("command"), str):
                    item["command"] = item["command"].replace("python scripts/", "python ./scripts/")
    return out


def build_plugin_bundle(out_dir: Path) -> dict[str, object]:
    from delegation_policy import render_utility_agent_markdown
    from install_tool_adapters import antigravity_agent_markdown, specialist_agent_markdown
    from policy_vocab import CORE_ROUTED_REVIEWERS, CORE_UTILITY_AGENTS, ON_DEMAND_SPECIALIST_AGENTS

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. Manifest (`plugin.json` + `.antigravity-plugin/plugin.json`); omit `skills` when using default `skills/`
    src_manifest = json.loads((ROOT / ".antigravity-plugin" / "plugin.json").read_text(encoding="utf-8"))
    dist_manifest = dict(src_manifest)
    dist_manifest.pop("skills", None)
    if (ROOT / "docs" / "assets" / "logo-icon.png").is_file():
        (out_dir / "assets").mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / "docs" / "assets" / "logo-icon.png", out_dir / "assets" / "logo-icon.png")
        dist_manifest["logo"] = "assets/logo-icon.png"
    manifest_bytes = (json.dumps(dist_manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (out_dir / "plugin.json").write_bytes(manifest_bytes)
    manifest_dot = out_dir / ".antigravity-plugin" / "plugin.json"
    manifest_dot.parent.mkdir(parents=True, exist_ok=True)
    manifest_dot.write_bytes(manifest_bytes)

    if (ROOT / "README.md").is_file():
        shutil.copy2(ROOT / "README.md", out_dir / "README.md")

    # 2. Root-level rules/, skills/, hooks.json (with ./scripts/...), harness_shared/, scripts/
    shutil.copytree(ROOT / "agents" / "rules", out_dir / "rules")
    shutil.copytree(ROOT / "agents" / "skills", out_dir / "skills")
    src_hooks = json.loads((ROOT / "agents" / "hooks.json").read_text(encoding="utf-8"))
    (out_dir / "hooks.json").write_text(
        json.dumps(_rewrite_plugin_hooks(src_hooks), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    shutil.copy2(ROOT / "agents" / "VERSION", out_dir / "VERSION")
    shutil.copy2(ROOT / "agents" / "harness.py", out_dir / "harness.py")
    shutil.copytree(
        ROOT / "agents" / "harness_shared",
        out_dir / "harness_shared",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    shutil.copytree(
        ROOT / "agents" / "scripts",
        out_dir / "scripts",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", "_*_selftest.py"),
    )
    if (ROOT / "agents" / "scripts" / "_hook_selftest.py").is_file():
        shutil.copy2(ROOT / "agents" / "scripts" / "_hook_selftest.py", out_dir / "scripts" / "_hook_selftest.py")

    # 3. Render Antigravity custom subagents at `<plugin-root>/agents/<role>.md`
    agents_out = out_dir / "agents"
    agents_out.mkdir(parents=True, exist_ok=True)
    sub_src = ROOT / "agents" / "subagents"
    rendered_agents: list[str] = []
    for role in CORE_ROUTED_REVIEWERS:
        data = json.loads((sub_src / f"{role}.json").read_text(encoding="utf-8"))
        (agents_out / f"{role}.md").write_text(antigravity_agent_markdown(data), encoding="utf-8", newline="\n")
        rendered_agents.append(role)
    for sp_role in ON_DEMAND_SPECIALIST_AGENTS:
        data = json.loads((sub_src / f"{sp_role}.json").read_text(encoding="utf-8"))
        (agents_out / f"{sp_role}.md").write_text(specialist_agent_markdown(sp_role, data), encoding="utf-8", newline="\n")
        rendered_agents.append(sp_role)
    for u_role in CORE_UTILITY_AGENTS:
        (agents_out / f"{u_role}.md").write_text(render_utility_agent_markdown(u_role), encoding="utf-8", newline="\n")
        rendered_agents.append(u_role)

    return {
        "status": "PASS",
        "output_dir": str(out_dir),
        "version": dist_manifest.get("version"),
        "skills_count": len(list((out_dir / "skills").glob("*/SKILL.md"))),
        "agents_count": len(rendered_agents),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist" / "antigravity-plugin"), help="Destination plugin bundle directory")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    res = build_plugin_bundle(Path(args.out).resolve())
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"[OK] Built Antigravity Plugin v{res['version']} at {res['output_dir']} ({res['skills_count']} skills, {res['agents_count']} agents)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
