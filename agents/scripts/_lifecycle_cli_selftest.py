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
            self.assertEqual(res["skills_count"], 10)
            self.assertEqual(res["agents_count"], 0)
            self.assertFalse((out_dir / "agents").exists())
            self.assertTrue((out_dir / "scripts" / "run_hook.sh").is_file())
            self.assertTrue((out_dir / "scripts" / "run_hook.cmd").is_file())
            plugin_hooks = json.loads((out_dir / "hooks.json").read_text(encoding="utf-8"))
            self.assertIn(
                "-X utf8 ./scripts/pre_tool_safety.py",
                plugin_hooks["android-harness-safety"]["PreToolUse"][0]["hooks"][0]["command"],
            )

    def test_04_lifecycle_edge_cases(self) -> None:
        import shutil
        import stat
        import time

        self.assertIn(".agents/project-context/companion-workspaces.json", lifecycle.PRESERVE_GLOBS)
        self.assertIn(".agents/project-context/exported-components-accepted.json", lifecycle.PRESERVE_GLOBS)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            repo = root / "app-edge"
            repo.mkdir(parents=True)
            _create_client_android_repo(repo)
            lifecycle.install(repo, KIT_ROOT)

            # 1. User-added .agents/ files survive update while retired workflow is pruned
            user_files = {
                ".agents/skills/custom-skill/SKILL.md": "---\nname: custom\n---\nKeep me\n",
                ".agents/workflows/mine.md": "# My Workflow\n",
                ".agents/rules/custom.md": "# Custom Rule\n",
                ".agents/project-context/custom.md": "# Extra Context\n",
            }
            for rel, body in user_files.items():
                p = repo / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(body, encoding="utf-8")
            (repo / ".agents" / "workflows" / "plan.md").write_text("# Retired\n", encoding="utf-8")

            # 2. Editing user prose outside MANAGED_START..MANAGED_END does not block update
            agents_md = repo / "AGENTS.md"
            agents_md.write_text(agents_md.read_text(encoding="utf-8") + "\nUse ktlint and detekt.\n", encoding="utf-8")

            # 3. User-owned tracked AGENTS.md is not added to .git/info/exclude
            exclude_txt = (repo / ".git" / "info" / "exclude").read_text(encoding="utf-8")
            self.assertNotIn("AGENTS.md", exclude_txt)

            # 4. Stale lock auto-recovers on update; read-only managed file inside .agents/ survives update
            stale_lock = repo / ".harness-setup" / "lifecycle.lock"
            stale_lock.write_text(json.dumps({"pid": 999999, "created_at": time.time() - 120}), encoding="utf-8")
            os.chmod(repo / ".agents" / "rules" / "harness-rules.md", stat.S_IREAD)

            res_upd = lifecycle.update(repo, KIT_ROOT)
            self.assertEqual(res_upd["status"], "PASS", res_upd)
            for rel, body in user_files.items():
                self.assertEqual((repo / rel).read_text(encoding="utf-8"), body, rel)
            self.assertFalse((repo / ".agents" / "workflows" / "plan.md").exists())
            self.assertIn("Use ktlint and detekt.", agents_md.read_text(encoding="utf-8"))

            # 5. recover_interrupted_update preserves .agents/state/baseline.json and cleans stage leftovers
            baseline_file = repo / ".agents" / "state" / "baseline.json"
            baseline_file.parent.mkdir(parents=True, exist_ok=True)
            baseline_file.write_text('{"schema":1}\n', encoding="utf-8")
            prev_dir = repo / ".agents.previous-deadbeef"
            shutil.copytree(
                repo / ".agents",
                prev_dir,
                ignore=lambda _d, names: {n for n in names if n in {"state", "cache", "__pycache__"}},
            )
            (repo / ".agents-stage-abc").mkdir()
            (repo / ".agents-prev-stage-xyz").mkdir()
            jpath = repo / ".harness-setup" / "update-journal.json"
            jpath.write_text(json.dumps({"status": "IN_PROGRESS", "stage": "NEW_ENGINE_INSTALLED", "old_agents_path": prev_dir.name}), encoding="utf-8")
            rec = lifecycle.recover_interrupted_update(repo)
            self.assertEqual(rec["status"], "RECOVERED")
            self.assertTrue(baseline_file.is_file())
            self.assertFalse((repo / ".agents-stage-abc").exists())
            self.assertFalse((repo / ".agents-prev-stage-xyz").exists())

            # 6. pre-commit guards worktree core.hooksPath without --force; doctor checks configured hooksPath
            _git(repo, "config", "core.hooksPath", ".husky")
            pc_refused = lifecycle.install_pre_commit_hook(repo, force=False)
            self.assertFalse(pc_refused["ok"])
            self.assertEqual(pc_refused["status"], "worktree_hooks_path")
            pc_forced = lifecycle.install_pre_commit_hook(repo, force=True)
            self.assertTrue(pc_forced["ok"])
            pc_body = Path(pc_forced["path"]).read_text(encoding="utf-8")
            exec_line = next(ln for ln in pc_body.splitlines() if ln.startswith("exec "))
            self.assertNotIn("\\", exec_line, exec_line)
            doc_husky = harness_doctor.run_doctor(repo)
            pc_check = next(c for c in doc_husky["checks"] if c["name"] == "pre_commit")
            self.assertEqual(pc_check["status"], "PASS")
            _git(repo, "config", "--unset-all", "core.hooksPath")

            # 7. doctor handles UTF-8 BOM hooks.json and fails on bogus python path
            hooks_file = repo / ".agents" / "hooks.json"
            orig_hooks_bytes = hooks_file.read_bytes()
            hooks_file.write_bytes(b"\xef\xbb\xbf" + orig_hooks_bytes)
            doc_bom = harness_doctor.run_doctor(repo)
            self.assertEqual(next(c for c in doc_bom["checks"] if c["name"] == "hooks_json")["status"], "PASS")

            bad_hooks = json.loads(orig_hooks_bytes.decode("utf-8"))
            bad_hooks["android-harness-safety"]["PreToolUse"][0]["hooks"][0]["command"] = "C:/nope/missing_python.exe scripts/pre_tool_safety.py"
            hooks_file.write_text(json.dumps(bad_hooks), encoding="utf-8")
            prev_hs = os.environ.pop("_IN_HOOK_SELFTEST", None)
            try:
                doc_bad = harness_doctor.run_doctor(repo)
            finally:
                if prev_hs is not None:
                    os.environ["_IN_HOOK_SELFTEST"] = prev_hs
            self.assertEqual(next(c for c in doc_bad["checks"] if c["name"] == "python")["status"], "FAIL")
            self.assertEqual(next(c for c in doc_bad["checks"] if c["name"] == "pre_tool_safety")["status"], "FAIL")
            hooks_file.write_bytes(orig_hooks_bytes)

            # 8. repair backs up modified managed files and rejects tampered ownership_sha256
            rules_file = repo / ".agents" / "rules" / "harness-rules.md"
            rules_file.write_text("# modified locally\n", encoding="utf-8")
            rep_ok = repair.repair_repository(repo, KIT_ROOT)
            self.assertEqual(rep_ok["status"], "PASS", rep_ok)
            self.assertTrue(rep_ok.get("backup") and Path(rep_ok["backup"]).is_dir())

            own_path = repo / ".harness-setup" / "ownership-v2.json"
            own_orig = own_path.read_text(encoding="utf-8")
            tampered = json.loads(own_orig)
            tampered["ownership_sha256"] = "0" * 64
            own_path.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaises(lifecycle.ValidationError):
                repair.repair_repository(repo, KIT_ROOT)
            own_path.write_text(own_orig, encoding="utf-8")

            # 9. uninstall preserves post-install developer-instructions.json & answers.json in recovery (even with read-only files)
            os.chmod(repo / ".agents" / "rules" / "harness-rules.md", stat.S_IREAD)
            dev_inst = repo / ".agents" / "project-context" / "developer-instructions.json"
            dev_inst.write_text('{"note":"keep"}\n', encoding="utf-8")
            uninst = lifecycle.uninstall(repo, apply=True)
            self.assertEqual(uninst["status"], "PASS")
            self.assertIsNotNone(uninst["recovery"])
            rec_dir = Path(uninst["recovery"])
            self.assertTrue((rec_dir / ".agents" / "project-context" / "developer-instructions.json").is_file())
            self.assertTrue((rec_dir / ".harness-setup" / "answers.json").is_file())
            shutil.rmtree(repo / ".harness-recovery", ignore_errors=True)

            # 10. uninstall --legacy strips managed block without deleting team AGENTS.md and cleans GEMINI.md
            legacy_repo = root / "legacy-app"
            legacy_repo.mkdir(parents=True)
            _create_client_android_repo(legacy_repo)
            lifecycle.install(legacy_repo, KIT_ROOT)
            (legacy_repo / "AGENTS.md").write_text(
                (legacy_repo / "AGENTS.md").read_text(encoding="utf-8") + "\n# Team rules stay\n",
                encoding="utf-8",
            )
            (legacy_repo / ".harness-setup" / "ownership-v2.json").unlink()
            leg_res = lifecycle.uninstall(legacy_repo, apply=True, legacy=True)
            self.assertEqual(leg_res["status"], "PASS")
            remaining_agents = (legacy_repo / "AGENTS.md").read_text(encoding="utf-8")
            self.assertIn("# Existing project instructions", remaining_agents)
            self.assertIn("# Team rules stay", remaining_agents)
            self.assertNotIn("BEGIN ANDROID-HARNESS MANAGED BLOCK", remaining_agents)
            self.assertFalse((legacy_repo / "GEMINI.md").exists())
            self.assertTrue((Path(leg_res["recovery"]) / "AGENTS.md").is_file())

            # 11. Monorepo subfolder install + harness.py --repo=<path>
            mono = root / "monorepo"
            mono.mkdir(parents=True)
            _git(mono, "init", "-q")
            _git(mono, "config", "user.name", "Tester")
            _git(mono, "config", "user.email", "t@example.invalid")
            mobile = mono / "mobile"
            mobile.mkdir()
            (mobile / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
            (mobile / "settings.gradle.kts").write_text('rootProject.name = "Mono"\ninclude(":app")\n', encoding="utf-8")
            (mobile / "app" / "build.gradle.kts").parent.mkdir(parents=True, exist_ok=True)
            (mobile / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }\n', encoding="utf-8")
            (mobile / "app" / "src" / "main" / "kotlin" / "Main.kt").parent.mkdir(parents=True, exist_ok=True)
            (mobile / "app" / "src" / "main" / "kotlin" / "Main.kt").write_text("class Main\n", encoding="utf-8")
            _git(mono, "add", ".")
            _git(mono, "commit", "-qm", "mono init")
            (mobile / ".harness-setup").mkdir()
            (mobile / ".harness-setup" / "answers.json").write_text(
                json.dumps({"product": "Mono", "tools": ["antigravity"], "pm_provider": "none", "zoho_mcp": "disable"}) + "\n",
                encoding="utf-8",
            )
            mono_inst = lifecycle.install(mobile, KIT_ROOT)
            self.assertEqual(mono_inst["status"], "PASS")
            proc_eq = subprocess.run(
                [sys.executable, str(AGENTS_DIR / "harness.py"), f"--repo={mobile}", "version"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_eq.returncode, 0, proc_eq.stderr)

            proc_cmds = subprocess.run(
                [sys.executable, str(AGENTS_DIR / "harness.py"), f"--repo={mobile}", "commands", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_cmds.returncode, 0, proc_cmds.stderr)
            self.assertIn("gradle", [row.get("command") for row in json.loads(proc_cmds.stdout)])

            proc_gradle_help = subprocess.run(
                [sys.executable, str(AGENTS_DIR / "harness.py"), f"--repo={mobile}", "gradle", "--help"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_gradle_help.returncode, 0, proc_gradle_help.stderr)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(LifecycleAndCliTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
