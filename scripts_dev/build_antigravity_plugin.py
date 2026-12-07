"""Materialize a standalone Agent Plugins 1.1.0 distribution bundle for `agy plugin validate --strict` / install.

Antigravity's plugin schema (`https://antigravity.google/schemas/v1/plugin.json`) loads `skills/`,
`rules/`, `agents/<role>.md`, `hooks.json`, and `README.md` directly from `<plugin-root>`, and runs
lifecycle hooks with `cwd=<plugin-root>` using `./scripts/...` relative paths.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "agents" / "scripts"))


def _rewrite_plugin_hooks(raw_hooks: dict, python_cmd: str = "python") -> dict:
    """Normalize hook commands to `<python_cmd> [-X utf8] ./scripts/...` for `agy plugin validate --strict`."""
    out = json.loads(json.dumps(raw_hooks))
    py = (python_cmd or "python").strip() or "python"

    def _rewrite_cmd(cmd: str) -> str:
        rewritten = re.sub(r"^python(?=\s)", py, cmd, count=1)
        return rewritten.replace(" scripts/", " ./scripts/")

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
                            h["command"] = _rewrite_cmd(h["command"])
                elif isinstance(item.get("command"), str):
                    item["command"] = _rewrite_cmd(item["command"])
    return out


_RUN_HOOK_SH = """#!/usr/bin/env sh
set -eu
SCRIPT="${1:-./scripts/pre_tool_safety.py}"
if command -v python3 >/dev/null 2>&1; then
  exec python3 -X utf8 "$SCRIPT"
elif command -v python >/dev/null 2>&1; then
  exec python -X utf8 "$SCRIPT"
elif command -v py >/dev/null 2>&1; then
  exec py -3 -X utf8 "$SCRIPT"
fi
printf '{"decision":"deny","reason":"Python 3 runtime not found."}\n'
exit 0
"""

_RUN_HOOK_CMD = """@echo off
setlocal
set "SCRIPT=%~1"
if "%SCRIPT%"=="" set "SCRIPT=.\\scripts\\pre_tool_safety.py"
where python >nul 2>nul && (python -X utf8 "%SCRIPT%" & exit /b 0)
where py >nul 2>nul && (py -3 -X utf8 "%SCRIPT%" & exit /b 0)
where python3 >nul 2>nul && (python3 -X utf8 "%SCRIPT%" & exit /b 0)
echo {"decision":"deny","reason":"Python 3 runtime not found."}
exit /b 0
"""


def build_plugin_bundle(out_dir: Path, *, python_cmd: str = "python") -> dict[str, object]:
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
        json.dumps(_rewrite_plugin_hooks(src_hooks, python_cmd=python_cmd), indent=2, ensure_ascii=False) + "\n",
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
    run_hook_sh = out_dir / "scripts" / "run_hook.sh"
    run_hook_sh.write_text(_RUN_HOOK_SH, encoding="utf-8", newline="\n")
    try:
        run_hook_sh.chmod(0o755)
    except OSError:
        pass
    (out_dir / "scripts" / "run_hook.cmd").write_text(_RUN_HOOK_CMD, encoding="utf-8", newline="\r\n")
    if not (out_dir / "scripts" / "pre_tool_safety.py").is_file():
        raise FileNotFoundError("Plugin bundle is missing scripts/pre_tool_safety.py")

    return {
        "status": "PASS",
        "output_dir": str(out_dir),
        "version": dist_manifest.get("version"),
        "skills_count": len(list((out_dir / "skills").glob("*/SKILL.md"))),
        "agents_count": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default=str(ROOT / "dist" / "antigravity-plugin"), help="Destination plugin bundle directory")
    parser.add_argument("--python", default="python", help="Python executable/command written into hooks.json")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    res = build_plugin_bundle(Path(args.out).resolve(), python_cmd=args.python)
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print(f"[OK] Built Antigravity Plugin v{res['version']} at {res['output_dir']} ({res['skills_count']} skills, {res['agents_count']} agents)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
