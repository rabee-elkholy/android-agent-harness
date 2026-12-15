"""Graph, project context, symbol surgery, companion workspace, drift, and dep-inspect selftest suite."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _graph_core import GraphEngine  # noqa: E402
import architecture_drift  # noqa: E402
import architecture_resolver  # noqa: E402
import companion_workspaces  # noqa: E402
import project_context  # noqa: E402


def _make_multi_module_repo(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "settings.gradle.kts").write_text('rootProject.name = "GraphDemo"\ninclude(":app", ":core:data")\n', encoding="utf-8")
    (root / "app" / "build.gradle.kts").parent.mkdir(parents=True, exist_ok=True)
    (root / "app" / "build.gradle.kts").write_text(
        'plugins { id("com.android.application") }\ndependencies { implementation(project(":core:data")) }\n',
        encoding="utf-8",
    )
    (root / "core" / "data" / "build.gradle.kts").parent.mkdir(parents=True, exist_ok=True)
    (root / "core" / "data" / "build.gradle.kts").write_text('plugins { id("com.android.library") }\n', encoding="utf-8")

    app_kt = root / "app" / "src" / "main" / "kotlin" / "demo"
    app_kt.mkdir(parents=True, exist_ok=True)
    (app_kt / "HomeViewModel.kt").write_text(
        "package demo\n\nclass HomeViewModel(private val repo: UserRepository) {\n    fun load(): String {\n        return repo.fetch()\n    }\n}\n",
        encoding="utf-8",
    )
    (app_kt / "HomeScreen.kt").write_text(
        "package demo\n\nfun HomeScreen(vm: HomeViewModel) {\n    vm.load()\n}\n",
        encoding="utf-8",
    )

    data_kt = root / "core" / "data" / "src" / "main" / "kotlin" / "demo"
    data_kt.mkdir(parents=True, exist_ok=True)
    (data_kt / "UserRepository.kt").write_text(
        "package demo\n\nclass UserRepository {\n    fun fetch(): String {\n        return \"ok\"\n    }\n}\n",
        encoding="utf-8",
    )
    return root


class GraphAndContextTests(unittest.TestCase):
    def test_01_graph_sync_and_cli_queries(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            engine = GraphEngine(repo)
            sync1 = engine.sync(force_full=True)
            self.assertGreaterEqual(sync1["added"], 4)
            engine.save_cache()

            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "project_graph.py"), "--repo", str(repo), "--modules", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertIn(":app", json.dumps(payload))

    def test_02_project_context_and_cli(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            facts = project_context.extract_consistent_project_context(repo, in_memory_graph=True)
            views = project_context.render_project_context(facts)
            project_context.write_project_context(repo, facts, views)
            self.assertTrue((repo / ".agents" / "project-context" / "project-facts.json").is_file())

            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "generate_project_context.py"), "status", "--repo", str(repo), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_03_symbol_edit_outline_read_replace(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            target = "app/src/main/kotlin/demo/HomeViewModel.kt"

            out_proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "symbol_edit.py"), "outline", "--repo", str(repo), "--file", target, "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(out_proc.returncode, 0, out_proc.stderr)
            self.assertIn("load", out_proc.stdout)

            read_proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "symbol_edit.py"), "read", "--repo", str(repo), "--file", target, "--symbol", "HomeViewModel.load", "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(read_proc.returncode, 0, read_proc.stderr)
            read_data = json.loads(read_proc.stdout)
            sha = read_data["symbol"]["body_sha256"]

            rep_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "symbol_edit.py"),
                    "replace-body",
                    "--repo",
                    str(repo),
                    "--file",
                    target,
                    "--symbol",
                    "HomeViewModel.load",
                    "--expected-sha256",
                    sha,
                    "--body",
                    'fun load(): String {\n        return "updated"\n    }',
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(rep_proc.returncode, 0, rep_proc.stderr)
            self.assertIn('"updated"', (repo / target).read_text(encoding="utf-8"))

    def test_04_architecture_drift_resolver_companion_and_dep_inspect(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            repo = _make_multi_module_repo(root / "main-app")
            passed, _msg, viols = architecture_drift.check_repo_drift(repo, paths=["app/src/main/kotlin/demo/HomeViewModel.kt"])
            self.assertTrue(passed, viols)
            self.assertIsNotNone(architecture_resolver)

            comp = root / "comp-lib"
            comp.mkdir(parents=True)
            (comp / "Helper.kt").write_text("class Helper\n", encoding="utf-8")
            (repo / ".agents").mkdir(parents=True, exist_ok=True)
            companion_workspaces.add_companion_workspace(
                repo,
                str(comp),
                label="comp",
                source="developer_terminal",
                proof_reference="approved",
            )
            ok, matched_root, _detail = companion_workspaces.match_companion_target(repo, str(comp / "Helper.kt"))
            self.assertTrue(ok)
            self.assertEqual(matched_root.resolve(), comp.resolve())

            dep_proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "dep_inspect.py"), "--help"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(dep_proc.returncode, 0)

    def test_05_kmp_koin_base_vm_camera_preferred_family_and_memory_commands(self) -> None:
        import _project_architecture
        import generate_project_context
        import project_context

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "kmp-ctx"
            (repo / "gradle").mkdir(parents=True)
            (repo / "settings.gradle.kts").write_text('include(":androidApp", ":shared")\n', encoding="utf-8")
            (repo / "gradle" / "libs.versions.toml").write_text(
                '[plugins]\nandroidApplication = { id = "com.android.application" }\n'
                'kotlinMultiplatform = { id = "org.jetbrains.kotlin.multiplatform" }\n'
                '[libraries]\nkoin-core = { module = "io.insert-koin:koin-core" }\n',
                encoding="utf-8",
            )
            (repo / "androidApp").mkdir()
            (repo / "androidApp" / "build.gradle.kts").write_text(
                'plugins { alias(libs.plugins.androidApplication) }\ndependencies { implementation(project(":shared")) }\n',
                encoding="utf-8",
            )
            shared_kt = repo / "shared" / "src" / "commonMain" / "kotlin" / "curafit"
            (shared_kt / "di").mkdir(parents=True)
            (shared_kt / "core").mkdir(parents=True)
            (shared_kt / "feature" / "nutrition").mkdir(parents=True)
            (repo / "shared" / "build.gradle.kts").write_text(
                'plugins { alias(libs.plugins.kotlinMultiplatform) }\n',
                encoding="utf-8",
            )
            (shared_kt / "di" / "AppModules.kt").write_text(
                "package curafit.di\n"
                "import org.koin.core.module.Module\n"
                "import org.koin.dsl.module\n\n"
                "val coreModule: Module = module { }\n"
                "fun nutritionModule(): Module = module { }\n",
                encoding="utf-8",
            )
            (shared_kt / "core" / "BaseMviViewModel.kt").write_text(
                "package curafit.core\n"
                "import androidx.lifecycle.ViewModel\n\n"
                "abstract class BaseMviViewModel<S : Any, A : Any, E : Any>(initialState: S) : ViewModel()\n",
                encoding="utf-8",
            )
            (shared_kt / "feature" / "nutrition" / "NutritionScreen.kt").write_text(
                "package curafit.feature.nutrition\n"
                "import androidx.compose.runtime.Composable\n"
                "import org.publicvalue.multiplatform.oidc.KScan\n\n"
                "@Composable\nfun NutritionScreen(vm: NutritionViewModel) { KScan() }\n",
                encoding="utf-8",
            )
            (shared_kt / "feature" / "nutrition" / "NutritionViewModel.kt").write_text(
                "package curafit.feature.nutrition\n"
                "import curafit.core.BaseMviViewModel\n"
                "import kotlinx.coroutines.flow.StateFlow\n\n"
                "sealed interface NutritionAction\nsealed interface NutritionEvent\n"
                "class NutritionViewModel(s: StateFlow<String>) : BaseMviViewModel<String, NutritionAction, NutritionEvent>(\"\")\n",
                encoding="utf-8",
            )

            payload = project_context.extract_consistent_project_context(repo, in_memory_graph=True)
            facts = payload["facts"]
            koin_names = {m["name"] for m in (facts.get("di") or {}).get("modules") or []}
            self.assertTrue({"coreModule", "nutritionModule"}.issubset(koin_names), koin_names)
            vm_cands = {v["symbol"] for v in (facts.get("view_models") or {}).get("candidates") or []}
            self.assertIn("BaseMviViewModel", vm_cands, vm_cands)
            caps = facts.get("capabilities") or {}
            self.assertIn("camera", caps, caps)

            best_id = _project_architecture.select_preferred_family((facts.get("architecture") or {}).get("families") or [])
            self.assertIsNotNone(best_id)
            fams = {f["id"]: f for f in (facts.get("architecture") or {}).get("families") or []}
            self.assertEqual(fams[best_id]["confidence"], "HIGH")
            self.assertEqual(fams[best_id]["dimensions"]["screen_host"], "composable")

            # Test context instruct --summary, prune-instructions, memory-init
            self.assertEqual(
                generate_project_context.main([
                    "instruct", "Full lengthy rule #1...", "--summary", "Short anchor #1",
                    "--source", "developer_terminal", "--proof-reference", "test", "--repo", str(repo),
                ]),
                0,
            )
            self.assertEqual(
                generate_project_context.main([
                    "instruct", "Rule #2", "--supersedes",
                    json.loads((repo / ".agents" / "project-context" / "developer-instructions.json").read_text(encoding="utf-8"))["instructions"][0]["id"],
                    "--source", "developer_terminal", "--proof-reference", "test", "--repo", str(repo),
                ]),
                0,
            )
            self.assertEqual(generate_project_context.main(["prune-instructions", "--repo", str(repo)]), 0)
            hot = json.loads((repo / ".agents" / "project-context" / "developer-instructions.json").read_text(encoding="utf-8"))["instructions"]
            arch = json.loads((repo / ".agents" / "project-context" / "developer-instructions-archive.json").read_text(encoding="utf-8"))["instructions"]
            self.assertEqual(len(hot), 1)
            self.assertEqual(len(arch), 1)

            self.assertEqual(
                generate_project_context.main([
                    "memory-init", "--glob-rule", "design-system", "--glob", "**/*Screen.kt", "--repo", str(repo),
                ]),
                0,
            )
            self.assertTrue((repo / ".agents" / "project-context" / "HANDOFF.md").is_file())
            self.assertTrue((repo / ".agents" / "project-context" / "current-status.md").is_file())
            self.assertTrue((repo / ".agents" / "rules" / "design-system.md").is_file())

            # Test sanctioned memory-write, glob-rule, and custom-lint CLI writers
            self.assertEqual(
                generate_project_context.main([
                    "memory-write", "--file", "HANDOFF.md",
                    "--content", "## Achieved\n- Wired Room guard", "--repo", str(repo),
                ]),
                0,
            )
            self.assertIn("Wired Room guard", (repo / ".agents" / "project-context" / "HANDOFF.md").read_text(encoding="utf-8"))

            self.assertEqual(
                generate_project_context.main([
                    "glob-rule", "--name", "nutrition", "--glob", "**/nutrition/**",
                    "--content", "# Nutrition Rules\n- Use kcal Decimal\n", "--repo", str(repo),
                ]),
                0,
            )
            nut_rule = (repo / ".agents" / "rules" / "nutrition.md").read_text(encoding="utf-8")
            self.assertIn("trigger: glob", nut_rule)
            self.assertIn("Use kcal Decimal", nut_rule)

            # Reject reserved harness-rules name and invalid regex in custom-lint
            self.assertNotEqual(
                generate_project_context.main([
                    "glob-rule", "--name", "harness-rules", "--content", "x", "--repo", str(repo),
                ]),
                0,
            )
            self.assertNotEqual(
                generate_project_context.main([
                    "custom-lint", "--content", '{"rules":[{"id":"bad","pattern":"[unclosed"}]}', "--repo", str(repo),
                ]),
                0,
            )
            self.assertEqual(
                generate_project_context.main([
                    "custom-lint",
                    "--content", '{"schema_version":1,"rules":[{"id":"ok","kind":"regex","pattern":"foo"}]}',
                    "--repo", str(repo),
                ]),
                0,
            )

    def test_06_memory_audit_detects_size_placeholders_stale_paths_and_duplicates(self) -> None:
        import io
        from contextlib import redirect_stdout
        import generate_project_context

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "audit-repo"
            ctx = repo / ".agents" / "project-context"
            ctx.mkdir(parents=True)
            (ctx / "developer-instructions.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "instructions": [{
                        "id": "pi-dup1",
                        "status": "ACTIVE",
                        "scope": {"kind": "GLOBAL", "value": "*"},
                        "text": "Keep domain logic inside commonMain without importing Android framework APIs.",
                    }],
                }),
                encoding="utf-8",
            )
            (ctx / "HANDOFF.md").write_text(
                "# Session Handoff\n\n## Achieved\n"
                "- Fixed missing file `shared/src/commonMain/kotlin/ghost/MissingScreen.kt` cleanly.\n"
                "- Keep domain logic inside commonMain without importing Android framework APIs.\n",
                encoding="utf-8",
            )
            (ctx / "current-status.md").write_text(
                "# Current Status\n\n## Active Epic\n- Feature X progress notes\n" + ("x " * 1500) + "\n",
                encoding="utf-8",
            )
            (ctx / "decision-log.md").write_text(
                "# Decisions\n\n## Locked\n- <!-- template placeholder: old -->\n- Feature X architectural choice confirmed.\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = generate_project_context.main(["memory-audit", "--repo", str(repo), "--json"])
            self.assertEqual(rc, 0)
            out = json.loads(buf.getvalue())
            codes = {w["code"] for w in out["warnings"]}
            self.assertEqual(out["status"], "WARNINGS")
            self.assertNotIn("SIZE_EXCEEDED", codes)
            self.assertGreater(out["files"]["current-status.md"]["bytes"], 3000)
            self.assertTrue({"STALE_PATH", "UNFILLED_PLACEHOLDER", "DUPLICATE_OF_RULE_OR_NOTE"}.issubset(codes), out)

    def test_07_branch_ancestry_rules_squash_orphan_promote_and_branch_handoff(self) -> None:
        import io
        from contextlib import redirect_stdout
        import generate_project_context
        import session_start_context

        def _g(repo: Path, *args: str) -> str:
            proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            return proc.stdout.strip()

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "branch-rules-repo"
            (repo / ".agents" / "project-context").mkdir(parents=True)
            (repo / "app").mkdir(parents=True)
            (repo / "build.gradle.kts").write_text('plugins { id("com.android.application") }\n', encoding="utf-8")
            (repo / "settings.gradle.kts").write_text('include(":app")\n', encoding="utf-8")
            (repo / "app" / "Main.kt").write_text("fun main() {}\n", encoding="utf-8")
            _g(repo, "init")
            _g(repo, "config", "user.email", "t@example.com")
            _g(repo, "config", "user.name", "Tester")
            _g(repo, "branch", "-M", "main")
            _g(repo, "add", "build.gradle.kts", "settings.gradle.kts", "app/Main.kt")
            _g(repo, "commit", "-q", "-m", "base")

            # Unrelated hotfix branch off main
            _g(repo, "checkout", "-q", "-b", "hotfix-b")
            # Feature branch off main with commit C_A
            _g(repo, "checkout", "-q", "main")
            _g(repo, "checkout", "-q", "-b", "feature/a")
            (repo / "app" / "FeatA.kt").write_text("class FeatA\n", encoding="utf-8")
            _g(repo, "add", "app/FeatA.kt")
            _g(repo, "commit", "-q", "-m", "feat a")

            # Record commit-ancestry BRANCH rule and strict BRANCH_ONLY rule + branch-isolated HANDOFF
            self.assertEqual(
                generate_project_context.main([
                    "instruct", "Use StreakRepo v2 API", "--scope", "BRANCH",
                    "--source", "developer_terminal", "--proof-reference", "ok", "--repo", str(repo),
                ]),
                0,
            )
            self.assertEqual(
                generate_project_context.main([
                    "instruct", "Disable Bluetooth check on feature/a only", "--scope", "BRANCH_ONLY",
                    "--source", "developer_terminal", "--proof-reference", "ok", "--repo", str(repo),
                ]),
                0,
            )
            self.assertEqual(
                generate_project_context.main([
                    "memory-write", "--file", "HANDOFF.md", "--branch",
                    "--content", "## Achieved\n- Built FeatA\n\n## Next Action\n- Merge feature/a\n", "--repo", str(repo),
                ]),
                0,
            )

            # On feature/a -> both rules and branch HANDOFF active
            msg_feat = session_start_context.build_session_message(repo)
            self.assertIn("Use StreakRepo v2 API", msg_feat)
            self.assertIn("Disable Bluetooth check on feature/a only", msg_feat)
            self.assertIn("Built FeatA", msg_feat)

            # Child branch off feature/a -> inherits BRANCH rule, hides BRANCH_ONLY
            _g(repo, "checkout", "-q", "-b", "feature/a-child")
            msg_child = session_start_context.build_session_message(repo)
            self.assertIn("Use StreakRepo v2 API", msg_child)
            self.assertNotIn("Disable Bluetooth check on feature/a only", msg_child)

            # Unrelated hotfix-b -> hides BOTH rules and hides feature/a HANDOFF
            _g(repo, "checkout", "-q", "hotfix-b")
            msg_hot = session_start_context.build_session_message(repo)
            self.assertEqual(msg_hot, "")

            # Merging feature/a into main -> BRANCH rule transfers automatically to main!
            _g(repo, "checkout", "-q", "main")
            _g(repo, "merge", "--no-ff", "-q", "feature/a", "-m", "merge feat a")
            msg_main = session_start_context.build_session_message(repo)
            self.assertIn("Use StreakRepo v2 API", msg_main)
            self.assertNotIn("Disable Bluetooth check on feature/a only", msg_main)

            # Deleted/squash-merged branch -> memory-audit emits ORPHANED_BRANCH_RULE, then --promote promotes to GLOBAL
            _g(repo, "checkout", "-q", "-b", "squash-temp")
            (repo / "app" / "Squash.kt").write_text("class Squash\n", encoding="utf-8")
            _g(repo, "add", "app/Squash.kt")
            _g(repo, "commit", "-q", "-m", "squash work")
            self.assertEqual(
                generate_project_context.main([
                    "instruct", "Squash-merged architecture rule", "--scope", "BRANCH",
                    "--source", "developer_terminal", "--proof-reference", "ok", "--repo", str(repo),
                ]),
                0,
            )
            store = json.loads((repo / ".agents" / "project-context" / "developer-instructions.json").read_text(encoding="utf-8"))
            squash_id = next(r["id"] for r in store["instructions"] if "Squash-merged" in r["text"])
            _g(repo, "checkout", "-q", "main")
            _g(repo, "branch", "-D", "squash-temp")

            buf = io.StringIO()
            with redirect_stdout(buf):
                generate_project_context.main(["memory-audit", "--repo", str(repo), "--json"])
            audit = json.loads(buf.getvalue())
            self.assertTrue(any(w["code"] == "ORPHANED_BRANCH_RULE" and w["id"] == squash_id for w in audit["warnings"]), audit)

            self.assertEqual(
                generate_project_context.main([
                    "instruct", "--promote", squash_id,
                    "--source", "developer_terminal", "--proof-reference", "squash merged", "--repo", str(repo),
                ]),
                0,
            )
            self.assertIn("Squash-merged architecture rule", session_start_context.build_session_message(repo))

    def test_12_qa_ledger_pack_impact_plan_ux_and_report(self) -> None:
        import io
        from contextlib import redirect_stdout
        import qa_ledger

        def _run_qa(argv: list[str]) -> dict:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = qa_ledger.main(argv)
            self.assertEqual(rc, 0, buf.getvalue())
            return json.loads(buf.getvalue())

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            # 1. Pack list-features & feature dossier
            listed = _run_qa(["pack", "--repo", str(repo), "--list-features", "--json"])
            self.assertGreaterEqual(listed["features_count"], 1)
            feat_name = listed["features"][0]["feature"]

            packed = _run_qa(["pack", "--repo", str(repo), "--feature", feat_name, "--json"])
            self.assertTrue(Path(packed["pack_file"]).is_file())
            pack_text = Path(packed["pack_file"]).read_text(encoding="utf-8")
            self.assertIn("HomeViewModel", pack_text)
            self.assertIn("HomeScreen", pack_text)

            # 2. Bulk import cases & record PASS + FAIL
            cases_file = repo / "cases.json"
            cases_file.write_text(
                json.dumps([
                    {
                        "id": "QA-HOME-001",
                        "feature": feat_name,
                        "screen": "HomeScreen",
                        "title": "Home loads user data cleanly",
                        "screen_goal": "Let user view personalized home summary",
                        "category": "GOAL",
                        "covered_files": [
                            "app/src/main/kotlin/demo/HomeScreen.kt",
                            "app/src/main/kotlin/demo/HomeViewModel.kt",
                        ],
                    },
                    {
                        "id": "QA-HOME-002",
                        "feature": feat_name,
                        "screen": "HomeScreen",
                        "title": "Offline retry recovers cleanly",
                        "screen_goal": "Let user recover from offline error",
                        "category": "ERROR",
                        "covered_files": ["app/src/main/kotlin/demo/HomeScreen.kt"],
                    },
                ]),
                encoding="utf-8",
            )
            imp = _run_qa(["import", "--repo", str(repo), "--file", str(cases_file), "--json"])
            self.assertEqual(imp["imported_count"], 2)

            rec_pass = _run_qa(["record", "--repo", str(repo), "--id", "QA-HOME-001", "--status", "PASS", "--observed", "Loaded OK", "--json"])
            self.assertGreaterEqual(rec_pass["direct_files_hashed"], 2)
            self.assertGreaterEqual(rec_pass["dependency_files_hashed"], 1)
            _run_qa(["record", "--repo", str(repo), "--id", "QA-HOME-002", "--status", "FAIL", "--observed", "Spinner stuck", "--issue", "ISS-9", "--json"])

            # 3. Plan with unchanged code -> QA-HOME-001 SKIP_VERIFIED, QA-HOME-002 FAILED_PREVIOUSLY
            plan1 = _run_qa(["plan", "--repo", str(repo), "--include-ux", "--json"])
            self.assertEqual([c["id"] for c in plan1["skip_verified"]], ["QA-HOME-001"])
            self.assertEqual([(c["id"], c["reason"]) for c in plan1["must_run"]], [("QA-HOME-002", "FAILED_PREVIOUSLY")])

            # 4. Edit transitive dependency (UserRepository.kt) -> QA-HOME-001 becomes IMPACTED_BY_DEPENDENCY
            user_repo = repo / "core" / "data" / "src" / "main" / "kotlin" / "demo" / "UserRepository.kt"
            user_repo.write_text(
                'package demo\n\nclass UserRepository {\n    fun fetch(): String {\n        return "v2"\n    }\n}\n',
                encoding="utf-8",
            )
            plan2 = _run_qa(["plan", "--repo", str(repo), "--json"])
            by_id2 = {c["id"]: c for c in plan2["must_run"]}
            self.assertEqual(by_id2["QA-HOME-001"]["reason"], "IMPACTED_BY_DEPENDENCY")
            self.assertIn("core/data/src/main/kotlin/demo/UserRepository.kt", by_id2["QA-HOME-001"]["changed_files"])

            # 5. Re-record PASS, then edit HomeScreen.kt directly -> IMPACTED_BY_CODE_CHANGE
            _run_qa(["record", "--repo", str(repo), "--id", "QA-HOME-001", "--status", "PASS", "--observed", "Verified v2", "--json"])
            home_scr = repo / "app" / "src" / "main" / "kotlin" / "demo" / "HomeScreen.kt"
            home_scr.write_text(
                "package demo\n\nfun HomeScreen(vm: HomeViewModel) {\n    vm.load()\n    // ui tweak\n}\n",
                encoding="utf-8",
            )
            plan3 = _run_qa(["plan", "--repo", str(repo), "--json"])
            by_id3 = {c["id"]: c for c in plan3["must_run"]}
            self.assertEqual(by_id3["QA-HOME-001"]["reason"], "IMPACTED_BY_CODE_CHANGE")

            # 6. UX review + dual report
            _run_qa([
                "ux-record", "--repo", str(repo),
                "--screen", "HomeScreen", "--feature", feat_name,
                "--goal", "Show daily summary clearly", "--goal-fulfilled", "YES",
                "--score", "8.5",
                "--axes-json", '{"hierarchy":9,"thumb_and_friction":8,"rtl_arabic":9}',
                "--strengths", "Calm visual hierarchy",
                "--pain-points", "Secondary CTA small",
                "--recommendations", "Enlarge retry button to 48dp",
                "--files", "app/src/main/kotlin/demo/HomeScreen.kt",
                "--json",
            ])
            rep = _run_qa(["report", "--repo", str(repo), "--json"])
            rep_md = Path(rep["report_file"]).read_text(encoding="utf-8")
            self.assertIn("## Part 1 — Functional & Technical QA Findings", rep_md)
            self.assertIn("## Part 2 — Screen Goal-Fulfillment & UI/UX Ergonomics Review", rep_md)
            self.assertIn("QA-HOME-002", rep_md)
            self.assertIn("8.5/10", rep_md)

    def test_13_qa_ledger_edge_cases_filtering_fresh_sync_unbound_deleted_remove(self) -> None:
        import io
        from contextlib import redirect_stdout
        import qa_ledger

        def _run_qa(argv: list[str]) -> dict:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = qa_ledger.main(argv)
            self.assertEqual(rc, 0, buf.getvalue())
            return json.loads(buf.getvalue())

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            app_kt = repo / "app" / "src" / "main" / "kotlin" / "demo"
            # Previews and component helpers must NOT pollute screens/uncovered_screens
            (app_kt / "HomePreviews.kt").write_text(
                "package demo\n\n@Preview\nfun HomePreviews() {}\n",
                encoding="utf-8",
            )
            (app_kt / "HomeComponents.kt").write_text(
                "package demo\n\n@Composable\nfun HomeComponents() {}\n",
                encoding="utf-8",
            )
            engine = GraphEngine(repo)
            engine.sync(force_full=True)
            engine.save_cache()

            listed = _run_qa(["pack", "--repo", str(repo), "--list-features", "--json"])
            all_screens = [s for f in listed["features"] for s in f["screens"]]
            self.assertIn("HomeScreen", all_screens)
            self.assertNotIn("HomePreviews", all_screens)
            self.assertNotIn("HomeComponents", all_screens)

            # Brand-new screen added AFTER cache save must be detected by fresh incremental sync
            (app_kt / "SettingsScreen.kt").write_text(
                "package demo\n\n@Composable\nfun SettingsScreen() {}\n",
                encoding="utf-8",
            )
            plan_new = _run_qa(["plan", "--repo", str(repo), "--json"])
            uncovered = [u["screen"] for u in plan_new["uncovered_screens"]]
            self.assertIn("SettingsScreen", uncovered)

            # Case with nonexistent typo file must NOT become SKIP_VERIFIED -> UNBOUND_COVERAGE
            added_typo = _run_qa([
                "add", "--repo", str(repo), "--id", "QA-TYPO-001",
                "--feature", "app", "--screen", "HomeScreen", "--title", "Typo path",
                "--files", "app/src/main/kotlin/demo/DoesNotExist.kt", "--json",
            ])
            self.assertIn("app/src/main/kotlin/demo/DoesNotExist.kt", added_typo["missing_files"])
            _run_qa(["record", "--repo", str(repo), "--id", "QA-TYPO-001", "--status", "PASS", "--observed", "ok", "--json"])
            plan_typo = _run_qa(["plan", "--repo", str(repo), "--json"])
            by_id = {c["id"]: c for c in plan_typo["must_run"]}
            self.assertEqual(by_id["QA-TYPO-001"]["reason"], "UNBOUND_COVERAGE")

            # Deleting a previously hashed covered file -> IMPACTED_BY_DELETED_FILE
            _run_qa([
                "add", "--repo", str(repo), "--id", "QA-SET-001",
                "--feature", "app", "--screen", "SettingsScreen", "--title", "Settings opens",
                "--files", "app/src/main/kotlin/demo/SettingsScreen.kt", "--json",
            ])
            _run_qa(["record", "--repo", str(repo), "--id", "QA-SET-001", "--status", "PASS", "--observed", "ok", "--json"])
            (app_kt / "SettingsScreen.kt").unlink()
            plan_del = _run_qa(["plan", "--repo", str(repo), "--json"])
            by_id_del = {c["id"]: c for c in plan_del["must_run"]}
            self.assertEqual(by_id_del["QA-SET-001"]["reason"], "IMPACTED_BY_DELETED_FILE")

            # qa remove cleanly deletes retired case
            rm = _run_qa(["remove", "--repo", str(repo), "--id", "QA-SET-001", "--json"])
            self.assertEqual(rm["removed_cases"], ["QA-SET-001"])
            st = _run_qa(["status", "--repo", str(repo), "--json"])
            self.assertEqual(st["total_cases"], 1)

    def test_14_qa_pack_design_ssot_discovery_and_embedding(self) -> None:
        import io
        from contextlib import redirect_stderr, redirect_stdout
        import qa_ledger

        def _run_qa(argv: list[str]) -> tuple[dict, str]:
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = qa_ledger.main(argv)
            self.assertEqual(rc, 0, out_buf.getvalue() + err_buf.getvalue())
            return json.loads(out_buf.getvalue()), err_buf.getvalue()

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            engine = GraphEngine(repo)
            engine.sync(force_full=True)
            engine.save_cache()

            # 1. No DESIGN.md -> empty design_ssot and no Design System SSOT section
            pack_none, _ = _run_qa(["pack", "--repo", str(repo), "--feature", "app", "--json"])
            self.assertEqual(pack_none["design_ssot"], "")
            self.assertFalse(pack_none["design_ssot_truncated"])
            md_none = Path(pack_none["pack_file"]).read_text(encoding="utf-8")
            self.assertNotIn("## Design System SSOT", md_none)

            # 2. >4,000-char doc/company/DESIGN.md is included IN FULL by default (20,000-char cap)
            doc_design = repo / "doc" / "company" / "DESIGN.md"
            doc_design.parent.mkdir(parents=True, exist_ok=True)
            doc_design.write_text(
                "# Brand Design SSOT — كيورافيت\n\n"
                + ("Token line.\n" * 450)
                + "\n## Anti-Slop & Bans\nNo neon glows.\n",
                encoding="utf-8",
            )
            pack_doc, err_doc = _run_qa(["pack", "--repo", str(repo), "--feature", "app", "--json"])
            self.assertEqual(pack_doc["design_ssot"], "doc/company/DESIGN.md")
            self.assertFalse(pack_doc["design_ssot_truncated"])
            self.assertEqual(pack_doc["design_ssot_warning"], "")
            self.assertEqual(err_doc, "")
            md_doc = Path(pack_doc["pack_file"]).read_text(encoding="utf-8")
            self.assertIn("## Design System SSOT (`doc/company/DESIGN.md`)", md_doc)
            self.assertIn("كيورافيت", md_doc)
            self.assertIn("## Anti-Slop & Bans", md_doc)
            self.assertIn("No neon glows.", md_doc)
            self.assertNotIn("...[truncated", md_doc)

            # 3. Whitespace-only root DESIGN.md is safely skipped (falls back to doc/company/DESIGN.md)
            root_design = repo / "DESIGN.md"
            root_design.write_text("   \n\t\n", encoding="utf-8")
            pack_ws, _ = _run_qa(["pack", "--repo", str(repo), "--feature", "app", "--json"])
            self.assertEqual(pack_ws["design_ssot"], "doc/company/DESIGN.md")

            # 4. >20,000-char root DESIGN.md truncates with explicit warning note; --design-max-chars 0 includes full doc
            huge_body = (
                "# Root Design SSOT\nCanvas: #FBF8F5\n"
                + ("Design token rule line.\n" * 920)
                + "\n## Final Anti-Slop Bans\nZero pure black.\n"
            )
            root_design.write_text(huge_body, encoding="utf-8")
            raw_len = len(huge_body.strip())
            self.assertGreater(raw_len, 20000)

            pack_trunc, err_trunc = _run_qa(["pack", "--repo", str(repo), "--feature", "app", "--json"])
            expected_warn = f"truncated {raw_len} -> 20000 chars; pass --design-max-chars 0 for full doc"
            self.assertEqual(pack_trunc["design_ssot"], "DESIGN.md")
            self.assertTrue(pack_trunc["design_ssot_truncated"])
            self.assertEqual(pack_trunc["design_ssot_warning"], expected_warn)
            self.assertIn(expected_warn, err_trunc)
            md_trunc = Path(pack_trunc["pack_file"]).read_text(encoding="utf-8")
            self.assertIn(f"...[{expected_warn}]", md_trunc)
            self.assertNotIn("## Final Anti-Slop Bans", md_trunc)

            pack_full, err_full = _run_qa([
                "pack", "--repo", str(repo), "--feature", "app", "--design-max-chars", "0", "--json",
            ])
            self.assertFalse(pack_full["design_ssot_truncated"])
            self.assertEqual(pack_full["design_ssot_warning"], "")
            self.assertEqual(err_full, "")
            md_full = Path(pack_full["pack_file"]).read_text(encoding="utf-8")
            self.assertIn("## Final Anti-Slop Bans", md_full)
            self.assertIn("Zero pure black.", md_full)
            self.assertNotIn("...[truncated", md_full)

            pack_small, err_small = _run_qa([
                "pack", "--repo", str(repo), "--feature", "app", "--design-max-chars", "500", "--json",
            ])
            self.assertTrue(pack_small["design_ssot_truncated"])
            self.assertIn("-> 500 chars; pass --design-max-chars 0 for full doc", pack_small["design_ssot_warning"])
            self.assertIn("-> 500 chars; pass --design-max-chars 0 for full doc", err_small)

    def test_15_qa_ledger_dependency_tracking_and_resolution(self) -> None:
        import io
        from contextlib import redirect_stdout
        import qa_ledger

        def _run_qa(argv: list[str], expect_rc: int = 0) -> dict:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = qa_ledger.main(argv)
            self.assertEqual(rc, expect_rc, buf.getvalue())
            return json.loads(buf.getvalue())

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_multi_module_repo(Path(tmp))
            engine = GraphEngine(repo)
            engine.sync(force_full=True)
            engine.save_cache()

            # 1. Register QA-BASE and QA-DEP waiting on FIX:egyptian-dinner + QA-BASE
            _run_qa([
                "add", "--repo", str(repo), "--id", "QA-BASE",
                "--feature", "app", "--screen", "HomeScreen", "--title", "Base home loads",
                "--files", "app/src/main/kotlin/demo/HomeScreen.kt", "--json",
            ])
            added_dep = _run_qa([
                "add", "--repo", str(repo), "--id", "QA-DEP",
                "--feature", "app", "--screen", "HomeScreen", "--title", "Egyptian dinner renders",
                "--files", "app/src/main/kotlin/demo/HomeScreen.kt",
                "--depends-on", "FIX:egyptian-dinner",
                "--depends-on", "QA-BASE",
                "--json",
            ])
            self.assertEqual(added_dep["case"]["depends_on"], ["FIX:egyptian-dinner", "QA-BASE"])

            plan1 = _run_qa(["plan", "--repo", str(repo), "--json"])
            self.assertEqual(plan1["summary"]["waiting_dependency"], 1)
            self.assertEqual(plan1["summary"]["must_run"], 1)
            self.assertEqual(plan1["summary"]["total_cases"], 2)
            self.assertEqual(len(plan1["waiting_dependency"]), 1)
            w0 = plan1["waiting_dependency"][0]
            self.assertEqual(w0["id"], "QA-DEP")
            self.assertEqual(w0["reason"], "WAITING_DEPENDENCY")
            self.assertEqual(w0["blocked_by"], ["FIX:egyptian-dinner", "QA-BASE"])

            # 2. resolve-dep rejects registered QA case ID; resolves FIX:egyptian-dinner -> still waiting on QA-BASE
            rej = _run_qa(["resolve-dep", "--repo", str(repo), "--id", "QA-BASE", "--json"], expect_rc=1)
            self.assertEqual(rej["status"], "ERROR")

            res1 = _run_qa([
                "resolve-dep", "--repo", str(repo),
                "--id", "FIX:egyptian-dinner",
                "--note", "patched meal planner",
                "--json",
            ])
            self.assertEqual(res1["unblocked_case_ids"], [])
            self.assertEqual(res1["still_waiting_case_ids"], ["QA-DEP"])

            plan2 = _run_qa(["plan", "--repo", str(repo), "--json"])
            self.assertEqual(plan2["waiting_dependency"][0]["blocked_by"], ["QA-BASE"])

            # 3. record QA-BASE PASS -> QA-DEP automatically moves to must_run
            rec = _run_qa([
                "record", "--repo", str(repo),
                "--id", "QA-BASE", "--status", "PASS", "--observed", "Verified",
                "--json",
            ])
            self.assertEqual(rec["unblocked_case_ids"], ["QA-DEP"])

            plan3 = _run_qa(["plan", "--repo", str(repo), "--json"])
            self.assertEqual(plan3["waiting_dependency"], [])
            self.assertEqual(plan3["summary"]["waiting_dependency"], 0)
            self.assertEqual([c["id"] for c in plan3["must_run"]], ["QA-DEP"])
            self.assertEqual([c["id"] for c in plan3["skip_verified"]], ["QA-BASE"])

            # 4. unresolve-dep FIX:egyptian-dinner -> QA-DEP returns to waiting_dependency
            unres = _run_qa(["unresolve-dep", "--repo", str(repo), "--id", "FIX:egyptian-dinner", "--json"])
            self.assertTrue(unres["was_resolved"])
            self.assertEqual(unres["reblocked_case_ids"], ["QA-DEP"])

            plan4 = _run_qa(["plan", "--repo", str(repo), "--json"])
            self.assertEqual(len(plan4["waiting_dependency"]), 1)
            self.assertEqual(plan4["waiting_dependency"][0]["id"], "QA-DEP")
            self.assertEqual(plan4["waiting_dependency"][0]["blocked_by"], ["FIX:egyptian-dinner"])

            # 5. report includes Waiting on Dependencies row & table
            rep = _run_qa(["report", "--repo", str(repo), "--json"])
            rep_md = Path(rep["report_file"]).read_text(encoding="utf-8")
            self.assertIn("| Waiting on Dependencies (WAITING_DEPENDENCY) | 1 |", rep_md)
            self.assertIn("### Waiting on Dependencies", rep_md)
            self.assertIn("| ID | Feature | Screen | Blocked By |", rep_md)
            self.assertIn("`QA-DEP`", rep_md)
            self.assertIn("`FIX:egyptian-dinner`", rep_md)

            # 6. list-deps & status reflect both qa_case and named_dependency
            deps = _run_qa(["list-deps", "--repo", str(repo), "--json"])
            by_dep = {d["id"]: d for d in deps["dependencies"]}
            self.assertEqual(by_dep["QA-BASE"]["kind"], "qa_case")
            self.assertEqual(by_dep["QA-BASE"]["status"], "RESOLVED")
            self.assertEqual(by_dep["QA-BASE"]["referenced_by"], ["QA-DEP"])
            self.assertEqual(by_dep["FIX:egyptian-dinner"]["kind"], "named_dependency")
            self.assertEqual(by_dep["FIX:egyptian-dinner"]["status"], "PENDING")
            self.assertEqual(by_dep["FIX:egyptian-dinner"]["referenced_by"], ["QA-DEP"])

            st = _run_qa(["status", "--repo", str(repo), "--json"])
            self.assertEqual(st["waiting_dependency"], 1)
            self.assertEqual(st["resolved_dependencies"], 0)

            # 7. Updating QA-DEP without --depends-on preserves depends_on; --clear-depends-on clears it
            upd = _run_qa([
                "add", "--repo", str(repo), "--id", "QA-DEP",
                "--feature", "app", "--screen", "HomeScreen", "--title", "Egyptian dinner renders v2",
                "--files", "app/src/main/kotlin/demo/HomeScreen.kt", "--json",
            ])
            self.assertEqual(upd["case"]["depends_on"], ["FIX:egyptian-dinner", "QA-BASE"])

            cleared = _run_qa([
                "add", "--repo", str(repo), "--id", "QA-DEP",
                "--feature", "app", "--screen", "HomeScreen", "--title", "Egyptian dinner renders v2",
                "--files", "app/src/main/kotlin/demo/HomeScreen.kt",
                "--clear-depends-on", "--json",
            ])
            self.assertEqual(cleared["case"]["depends_on"], [])

            # 8. qa import supports depends_on and cycle detection is safe (no infinite recursion)
            cyc_file = repo / "cycle_cases.json"
            cyc_file.write_text(
                json.dumps([
                    {
                        "id": "QA-CYC-A",
                        "feature": "app",
                        "screen": "HomeScreen",
                        "title": "Cycle A",
                        "covered_files": ["app/src/main/kotlin/demo/HomeScreen.kt"],
                        "depends_on": ["QA-CYC-B"],
                    },
                    {
                        "id": "QA-CYC-B",
                        "feature": "app",
                        "screen": "HomeScreen",
                        "title": "Cycle B",
                        "covered_files": ["app/src/main/kotlin/demo/HomeScreen.kt"],
                        "depends_on": "QA-CYC-A",
                    },
                ]),
                encoding="utf-8",
            )
            _run_qa(["import", "--repo", str(repo), "--file", str(cyc_file), "--json"])
            _run_qa(["record", "--repo", str(repo), "--id", "QA-CYC-A", "--status", "PASS", "--json"])
            _run_qa(["record", "--repo", str(repo), "--id", "QA-CYC-B", "--status", "PASS", "--json"])
            plan_cyc = _run_qa(["plan", "--repo", str(repo), "--json"])
            waiting_ids = {w["id"] for w in plan_cyc["waiting_dependency"]}
            self.assertIn("QA-CYC-A", waiting_ids)
            self.assertIn("QA-CYC-B", waiting_ids)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GraphAndContextTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
