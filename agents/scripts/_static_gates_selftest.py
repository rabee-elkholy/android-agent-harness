"""Deterministic static gates selftest suite (preflight_check, fast_kt_lint, check_strings, room, kmp, drift)."""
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

import preflight_check  # noqa: E402


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr or proc.stdout}")
    return proc.stdout.strip()


def _init_android_repo(root: Path) -> Path:
    _git(root, "init", "-q")
    _git(root, "config", "user.name", "Test")
    _git(root, "config", "user.email", "test@example.invalid")
    (root / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "settings.gradle.kts").write_text('rootProject.name = "GateDemo"\ninclude(":app")\n', encoding="utf-8")
    (root / "app" / "build.gradle.kts").parent.mkdir(parents=True, exist_ok=True)
    (root / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }\n', encoding="utf-8")
    (root / "app" / "src" / "main" / "res" / "values").mkdir(parents=True, exist_ok=True)
    (root / "app" / "src" / "main" / "res" / "values-ar").mkdir(parents=True, exist_ok=True)
    (root / "app" / "src" / "main" / "res" / "values" / "strings.xml").write_text(
        '<resources><string name="app_name">GateDemo</string></resources>\n', encoding="utf-8"
    )
    (root / "app" / "src" / "main" / "res" / "values-ar" / "strings.xml").write_text(
        '<resources><string name="app_name">ديمو</string></resources>\n', encoding="utf-8"
    )
    kt_dir = root / "app" / "src" / "main" / "kotlin" / "demo"
    kt_dir.mkdir(parents=True, exist_ok=True)
    (kt_dir / "Main.kt").write_text("package demo\n\nfun greet(): String = \"hi\"\n", encoding="utf-8")
    (root / ".gitignore").write_text(".harness-cache/\n", encoding="utf-8")
    _git(root, "add", ".")
    _git(root, "commit", "-qm", "Initial repo")
    return root


class StaticGatesTests(unittest.TestCase):
    def test_01_empty_diff_fast_path_and_json_cli(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "preflight_check.py"), "--repo", str(repo), "--json"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            data = json.loads(proc.stdout)
            self.assertEqual(data["status"], "PASS")
            self.assertTrue(data["empty_diff"])

    def test_02_staged_clean_and_test_only_cache(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            test_dir = repo / "app" / "src" / "test" / "kotlin" / "demo"
            test_dir.mkdir(parents=True, exist_ok=True)
            test_file = test_dir / "MainTest.kt"
            test_file.write_text("package demo\n\nclass MainTest { fun testOk() {} }\n", encoding="utf-8")
            _git(repo, "add", ".")

            res1 = preflight_check.run_checks(repo, staged=True, verbose=False)
            self.assertEqual(res1["exit_code"], 0, res1)
            self.assertFalse(res1["steps"].get("cache_hit", False))

            # Modify only the unit test file; second run hits TEST_ONLY production cache
            test_file.write_text("package demo\n\nclass MainTest { fun testStillOk() {} }\n", encoding="utf-8")
            _git(repo, "add", ".")
            res2 = preflight_check.run_checks(repo, staged=True, verbose=False)
            self.assertEqual(res2["exit_code"], 0, res2)
            self.assertTrue(res2["steps"].get("cache_hit", False))

            # --no-cache bypasses cache hit
            res3 = preflight_check.run_checks(repo, staged=True, no_cache=True, verbose=False)
            self.assertEqual(res3["exit_code"], 0, res3)
            self.assertFalse(res3["steps"].get("cache_hit", False))

    def test_03_god_file_and_strings_parity_failure(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            bad_kt = repo / "app" / "src" / "main" / "kotlin" / "demo" / "MassiveScreen.kt"
            lines = ["package demo", "", "import androidx.compose.runtime.Composable", "", "@Composable", "fun MassiveScreen() {"]
            lines.extend([f"    val x{i} = {i}" for i in range(680)])
            lines.append("}")
            bad_kt.write_text("\n".join(lines) + "\n", encoding="utf-8")

            # Add English string without values-ar parity
            (repo / "app" / "src" / "main" / "res" / "values" / "strings.xml").write_text(
                '<resources><string name="app_name">GateDemo</string><string name="only_en">Only EN</string></resources>\n',
                encoding="utf-8",
            )

            res = preflight_check.run_checks(repo, all_files=True, verbose=False)
            self.assertNotEqual(res["exit_code"], 0)
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(len(res["failed_checks"]) >= 1)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(StaticGatesTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
