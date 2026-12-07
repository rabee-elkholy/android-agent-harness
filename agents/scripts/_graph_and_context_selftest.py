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


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GraphAndContextTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
