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

    def test_04_parent_build_room_and_staged_index_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)

            # 1. Parent directory named `build` must not make --all skip repo files
            parent_build = root / "build" / "MyApp"
            parent_build.mkdir(parents=True)
            _init_android_repo(parent_build)
            (parent_build / "app" / "src" / "main" / "kotlin" / "demo" / "Bad.kt").write_text(
                "package demo\nfun f(x: String?) { val y = x!! }\n", encoding="utf-8"
            )
            res_build = preflight_check.run_checks(parent_build, all_files=True, verbose=False)
            self.assertNotEqual(res_build["exit_code"], 0, res_build)
            self.assertIn("Kotlin lint", res_build["failed_checks"])

            # 2. Room @Entity in User.kt (without room/entity filename keyword) must still trigger room_guard
            room_repo = root / "room-repo"
            room_repo.mkdir(parents=True)
            _init_android_repo(room_repo)
            kt = room_repo / "app" / "src" / "main" / "kotlin" / "demo"
            (kt / "AppDb.kt").write_text(
                "package demo\nimport androidx.room.*\n@Database(entities = [User::class], version = 1)\nabstract class AppDb : RoomDatabase()\n",
                encoding="utf-8",
            )
            (kt / "User.kt").write_text(
                "package demo\nimport androidx.room.Entity\n@Entity data class User(val id: Int)\n",
                encoding="utf-8",
            )
            _git(room_repo, "add", ".")
            _git(room_repo, "commit", "-qm", "db v1")
            (kt / "User.kt").write_text(
                "package demo\nimport androidx.room.Entity\n@Entity data class User(val id: Int, val email: String)\n",
                encoding="utf-8",
            )
            res_room = preflight_check.run_checks(room_repo, verbose=False)
            self.assertNotEqual(res_room["exit_code"], 0, res_room)
            self.assertIn("Room migrations", res_room["failed_checks"])

            # 3. --staged must inspect the git index, not unstaged working-tree edits
            st_repo = root / "staged-repo"
            st_repo.mkdir(parents=True)
            _init_android_repo(st_repo)
            main_kt = st_repo / "app" / "src" / "main" / "kotlin" / "demo" / "Main.kt"
            en_xml = st_repo / "app" / "src" / "main" / "res" / "values" / "strings.xml"
            ar_xml = st_repo / "app" / "src" / "main" / "res" / "values-ar" / "strings.xml"

            # 3a. Clean staged Main.kt + broken unstaged strings.xml -> --staged passes
            main_kt.write_text('package demo\n\nfun greet(): String = "hello"\n', encoding="utf-8")
            _git(st_repo, "add", str(main_kt))
            en_xml.write_text('<resources><string name="app_name">GateDemo</string><string name="unstaged_only">Unstaged</string></resources>\n', encoding="utf-8")
            res_s1 = preflight_check.run_checks(st_repo, staged=True, no_cache=True, verbose=False)
            self.assertEqual(res_s1["exit_code"], 0, res_s1)

            # 3b. Staged EN string with unstaged AR translation -> --staged fails string parity
            en_xml.write_text('<resources><string name="app_name">GateDemo</string><string name="staged_key">Staged</string></resources>\n', encoding="utf-8")
            _git(st_repo, "add", str(en_xml))
            ar_xml.write_text('<resources><string name="app_name">ديمو</string><string name="staged_key">مرحل</string></resources>\n', encoding="utf-8")
            res_s2 = preflight_check.run_checks(st_repo, staged=True, no_cache=True, verbose=False)
            self.assertNotEqual(res_s2["exit_code"], 0, res_s2)
            self.assertIn("string parity", res_s2["failed_checks"])

            # 3c. Staged bad Kotlin (!!) fixed only unstaged on disk -> --staged catches staged !!
            _git(st_repo, "reset", "-q", "--hard", "HEAD")
            main_kt.write_text("package demo\n\nfun bad(x: String?) = x!!\n", encoding="utf-8")
            _git(st_repo, "add", str(main_kt))
            main_kt.write_text("package demo\n\nfun good(x: String?) = x?.length\n", encoding="utf-8")
            res_s3 = preflight_check.run_checks(st_repo, staged=True, no_cache=True, verbose=False)
            self.assertNotEqual(res_s3["exit_code"], 0, res_s3)
            self.assertIn("Kotlin lint", res_s3["failed_checks"])

            # 4. --files scopes check_strings to explicit file(s) only
            _git(st_repo, "reset", "-q", "--hard", "HEAD")
            main_kt.write_text('package demo\n\nfun greet(): String = "clean"\n', encoding="utf-8")
            en_xml.write_text('<resources><string name="app_name">GateDemo</string><string name="orphan">Orphan</string></resources>\n', encoding="utf-8")
            res_only_kt = preflight_check.run_checks(
                st_repo, explicit_files=["app/src/main/kotlin/demo/Main.kt"], no_cache=True, verbose=False
            )
            self.assertEqual(res_only_kt["exit_code"], 0, res_only_kt)
            res_files = preflight_check.run_checks(
                st_repo, explicit_files=["app/src/main/res/values/strings.xml"], no_cache=True, verbose=False
            )
            self.assertNotEqual(res_files["exit_code"], 0, res_files)
            self.assertIn("string parity", res_files["failed_checks"])

            # 5. Interface method with parameters immediately followed by companion object has zero UNUSED_PARAMETER
            _git(st_repo, "reset", "-q", "--hard", "HEAD")
            iface_kt = st_repo / "app" / "src" / "main" / "kotlin" / "demo" / "PlatformActions.kt"
            iface_kt.write_text(
                "package demo\n\n"
                "interface PlatformActions {\n"
                "    fun copyToClipboard(text: String)\n\n"
                "    fun openUrl(url: String): Boolean\n\n"
                "    companion object {\n"
                "        const val TAG = \"Platform\"\n"
                "    }\n"
                "}\n",
                encoding="utf-8",
            )
            res_iface = preflight_check.run_checks(
                st_repo, explicit_files=["app/src/main/kotlin/demo/PlatformActions.kt"], no_cache=True, verbose=False
            )
            self.assertEqual(res_iface["exit_code"], 0, res_iface)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(StaticGatesTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
