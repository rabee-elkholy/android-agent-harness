"""End-to-end lifecycle, CLI, AST import integrity, release validation, and plugin selftest suite."""
from __future__ import annotations

import ast
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
AGENTS_DIR = SCRIPTS_DIR.parent
KIT_ROOT = AGENTS_DIR.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
if str(AGENTS_DIR) not in sys.path:
    sys.path.insert(0, str(AGENTS_DIR))
if str(KIT_ROOT / "scripts_dev") not in sys.path:
    sys.path.insert(0, str(KIT_ROOT / "scripts_dev"))

import build_antigravity_plugin  # noqa: E402
import harness_doctor  # noqa: E402
import lifecycle  # noqa: E402
import repair  # noqa: E402
import validate_release  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def _create_client_android_repo(repo: Path) -> str:
    orig_agents_md = "# Existing project instructions\nDo not delete.\n"
    _git(repo, "init", "-q")
    _git(repo, "config", "user.name", "Lifecycle Tester")
    _git(repo, "config", "user.email", "tester@example.invalid")
    (repo / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    (repo / "gradlew.bat").write_text("@echo off\r\n", encoding="utf-8")
    (repo / "settings.gradle.kts").write_text('rootProject.name = "SmokeApp"\ninclude(":app")\n', encoding="utf-8")
    (repo / "app" / "build.gradle.kts").parent.mkdir(parents=True, exist_ok=True)
    (repo / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }\nandroid { namespace = "com.example.smoke" }\n', encoding="utf-8")
    (repo / "app" / "src" / "main" / "AndroidManifest.xml").parent.mkdir(parents=True, exist_ok=True)
    (repo / "app" / "src" / "main" / "AndroidManifest.xml").write_text(
        '<manifest package="com.example.smoke"><application><activity android:name=".MainActivity" android:exported="true"/></application></manifest>\n',
        encoding="utf-8",
    )
    (repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "smoke").mkdir(parents=True, exist_ok=True)
    (repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "smoke" / "MainActivity.kt").write_text(
        "package com.example.smoke\n\nclass MainActivity\n", encoding="utf-8"
    )
    (repo / "AGENTS.md").write_text(orig_agents_md, encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "Initial Android app")

    answers = {
        "product": "SmokeApp",
        "application_id": "com.example.smoke",
        "launcher": "com.example.smoke/.MainActivity",
        "application_module": ":app",
        "assemble": ":app:assembleDebug",
        "unit_test_task": ":app:testDebugUnitTest",
        "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
        "build_variant": "Debug",
        "tools": ["antigravity"],
        "pm_provider": "none",
        "zoho_mcp": "disable",
        "backup": True,
    }
    setup_dir = repo / ".harness-setup"
    setup_dir.mkdir(parents=True, exist_ok=True)
    (setup_dir / "answers.json").write_text(json.dumps(answers, indent=2) + "\n", encoding="utf-8")
    return orig_agents_md


class LifecycleAndCliTests(unittest.TestCase):
    def test_01_ast_zero_broken_imports_across_non_selftest_runtime(self) -> None:
        sys_mods = set(sys.stdlib_module_names)
        shared = AGENTS_DIR / "harness_shared"
        existing = {p.stem for p in SCRIPTS_DIR.glob("*.py")} | {p.name for p in SCRIPTS_DIR.iterdir() if p.is_dir()}
        existing |= {p.stem for p in shared.glob("*.py")} | {"harness_shared"}
        targets = [
            KIT_ROOT / "harness_cli.py",
            AGENTS_DIR / "harness.py",
            *sorted(shared.glob("*.py")),
            *sorted(SCRIPTS_DIR.glob("*.py")),
            *sorted((SCRIPTS_DIR / "wizard").glob("*.py")),
        ]
        broken = []
        for py in targets:
            if py.name.endswith("_selftest.py"):
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    top = node.module.split(".")[0]
                    if top not in sys_mods and top not in existing and top not in {"scripts_dev"}:
                        broken.append((str(py.relative_to(KIT_ROOT)), node.lineno, f"from {node.module}"))
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        if top not in sys_mods and top not in existing and top not in {"scripts_dev"}:
                            broken.append((str(py.relative_to(KIT_ROOT)), node.lineno, f"import {alias.name}"))
        self.assertEqual(broken, [], f"Broken runtime imports found: {broken}")

    def test_02_full_install_doctor_precommit_update_repair_uninstall_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "client-app"
            repo.mkdir(parents=True)
            orig_agents = _create_client_android_repo(repo)

            # 1. Install
            res_install = lifecycle.install(repo, KIT_ROOT)
            self.assertEqual(res_install["status"], "PASS")
            own_file = repo / ".harness-setup" / "ownership-v2.json"
            self.assertTrue(own_file.is_file())
            self.assertEqual(json.loads(own_file.read_text(encoding="utf-8"))["architecture_major"], 2)
            self.assertFalse((repo / ".agents" / "agents").exists())
            self.assertTrue((repo / "GEMINI.md").is_file())
            self.assertTrue((repo / "AGENTS.md").is_file())

            # 2. Doctor on installed repo
            doc = harness_doctor.run_doctor(repo)
            self.assertEqual(doc["status"], "PASS", doc)

            # 3. Optional Git pre-commit hook + custom hook protection
            self.assertEqual(lifecycle.pre_commit_status(repo)["status"], "missing")
            pc_inst = lifecycle.install_pre_commit_hook(repo)
            self.assertTrue(pc_inst["ok"], pc_inst)
            self.assertEqual(lifecycle.pre_commit_status(repo)["status"], "installed")
            hook_path = Path(pc_inst["path"])
            self.assertIn("check --staged", hook_path.read_text(encoding="utf-8"))
            self.assertTrue(lifecycle.uninstall_pre_commit_hook(repo)["ok"])
            self.assertEqual(lifecycle.pre_commit_status(repo)["status"], "missing")

            # Custom non-harness hook must not be deleted or overwritten without --force
            hook_path.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")
            self.assertEqual(lifecycle.uninstall_pre_commit_hook(repo)["status"], "preserved_custom")
            self.assertTrue(hook_path.exists())
            self.assertFalse(lifecycle.install_pre_commit_hook(repo, force=False)["ok"])
            self.assertTrue(lifecycle.install_pre_commit_hook(repo, force=True)["ok"])
            self.assertTrue(lifecycle.uninstall_pre_commit_hook(repo)["ok"])

            # 4. Legacy v1 dir pruning during update
            for legacy_rel in (
                ".agents/pm/zoho.md",
                ".agents/subagents/reviewer.json",
                ".agents/agents/reviewer/agent.md",
                ".agents/workflows/plan.md",
            ):
                p = repo / legacy_rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("legacy\n", encoding="utf-8")
            res_update = lifecycle.update(repo, KIT_ROOT)
            self.assertEqual(res_update["status"], "PASS")
            for removed_dir in ("pm", "subagents", "agents", "workflows"):
                self.assertFalse((repo / ".agents" / removed_dir).exists(), removed_dir)

            # 5. Repair restores corrupted hooks.json and verifies doctor
            (repo / ".agents" / "hooks.json").write_text("{corrupt", encoding="utf-8")
            res_rep = repair.repair_repository(repo, KIT_ROOT)
            self.assertEqual(res_rep["status"], "PASS", res_rep)
            self.assertIn(".agents/hooks.json", res_rep["restored"]["files"])

            # 6. Client harness.py & kit harness_cli.py version/commands checks
            for cmd_args in (
                [sys.executable, str(repo / ".agents" / "harness.py"), "version"],
                [sys.executable, str(repo / ".agents" / "harness.py"), "commands", "--json"],
                [sys.executable, str(repo / ".agents" / "harness.py"), "check", "--json"],
                [sys.executable, str(KIT_ROOT / "harness_cli.py"), "version"],
                [sys.executable, str(KIT_ROOT / "harness_cli.py"), "commands", "--json"],
                [sys.executable, str(KIT_ROOT / "harness_cli.py"), "check", "--repo", str(repo), "--", "--json"],
            ):
                proc = subprocess.run(cmd_args, capture_output=True, text=True, cwd=str(repo), check=False)
                self.assertEqual(proc.returncode, 0, f"{cmd_args} failed: {proc.stderr or proc.stdout}")

            # 7. Uninstall preview & apply restores AGENTS.md cleanly
            dry = lifecycle.uninstall(repo, apply=False)
            self.assertEqual(dry["status"], "DRY_RUN")
            self.assertTrue((repo / ".agents").is_dir())
            uninst = lifecycle.uninstall(repo, apply=True)
            self.assertEqual(uninst["status"], "PASS")
            self.assertFalse((repo / ".agents").exists())
            self.assertFalse((repo / ".harness-setup").exists())
            self.assertEqual((repo / "AGENTS.md").read_text(encoding="utf-8"), orig_agents)

    def test_03_release_validation_and_plugin_bundle(self) -> None:
        ver = (AGENTS_DIR / "VERSION").read_text(encoding="utf-8").strip()
        self.assertRegex(ver, r"^2\.\d+\.\d+$")
        errs = validate_release.validate_release(KIT_ROOT, ver)
        self.assertEqual(errs, [], f"validate_release failed: {errs}")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out_dir = Path(tmp) / "plugin-out"
            res = build_antigravity_plugin.build_plugin_bundle(out_dir)
            self.assertEqual(res["status"], "PASS")
            self.assertEqual(res["skills_count"], 8)
            self.assertEqual(res["agents_count"], 0)
            self.assertFalse((out_dir / "agents").exists())


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LifecycleAndCliTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
