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

    def test_03_perf_guard_custom_rules_roborazzi_baseline_and_android_ui_kmp(self) -> None:
        import android_ui
        import custom_lint_rules
        import roborazzi_gate

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "gates-v21"
            (repo / "app" / "src" / "main" / "kotlin" / "demo" / "feature" / "home").mkdir(parents=True)
            (repo / "app" / "src" / "main" / "res" / "values").mkdir(parents=True)
            (repo / "app" / "src" / "main" / "res" / "values-ar").mkdir(parents=True)
            (repo / "app" / "build.gradle.kts").write_text("plugins { id(\"com.android.application\") }\n", encoding="utf-8")
            (repo / "settings.gradle.kts").write_text('include(":app")\n', encoding="utf-8")
            (repo / "app" / "src" / "main" / "res" / "values" / "strings.xml").write_text('<resources><string name="app_name">App</string></resources>\n', encoding="utf-8")
            (repo / "app" / "src" / "main" / "res" / "values-ar" / "strings.xml").write_text('<resources><string name="app_name">تطبيق</string></resources>\n', encoding="utf-8")

            # 1. perf_guard catches CRITICAL runBlocking in preflight_check
            bad_kt = repo / "app" / "src" / "main" / "kotlin" / "demo" / "feature" / "home" / "HomeBad.kt"
            bad_kt.write_text("package demo.feature.home\n\nfun load() = runBlocking { }\n", encoding="utf-8")
            res_perf = preflight_check.run_checks(
                repo,
                explicit_files=["app/src/main/kotlin/demo/feature/home/HomeBad.kt"],
                no_cache=True,
                verbose=False,
            )
            self.assertNotEqual(res_perf["exit_code"], 0, res_perf)
            self.assertIn("perf guard", res_perf["failed_checks"])

            # 2. custom_lint_rules catches horizontal import + Modifier.composed
            self.assertEqual(preflight_check.main(["--repo", str(repo), "--init-custom-rules"]), 0)
            self.assertTrue((repo / custom_lint_rules.RULES_REL_PATH).is_file())
            bad_kt.write_text(
                "package demo.feature.home\n\nimport demo.feature.nutrition.MealCard\n\nfun safe() = 1\n",
                encoding="utf-8",
            )
            res_cust = preflight_check.run_checks(
                repo,
                explicit_files=["app/src/main/kotlin/demo/feature/home/HomeBad.kt"],
                no_cache=True,
                verbose=False,
            )
            self.assertNotEqual(res_cust["exit_code"], 0, res_cust)
            self.assertIn("custom lint rules", res_cust["failed_checks"])

            # 3. roborazzi baseline filters legacy uitree defects, fails only on new defects, and init writes matrix
            setup_res = roborazzi_gate.scaffold_roborazzi_setup(repo)
            self.assertEqual(setup_res["status"], "PASS")
            self.assertTrue((repo / ".agents" / "project-context" / "roborazzi-matrix.json").is_file())
            ut_dir = repo / "app" / "build" / "outputs"
            ut_dir.mkdir(parents=True)
            old_ut = ut_dir / "Legacy.uitree.json"
            old_ut.write_text(
                json.dumps({
                    "screenWidth": 360,
                    "screenHeight": 800,
                    "root": {"n": 0, "bounds": [0, 0, 360, 800], "children": [{"n": 1, "testTag": "OldClip", "bounds": [0, 10, 420, 60]}]},
                }),
                encoding="utf-8",
            )
            self.assertEqual(roborazzi_gate.inspect_uitree_files(repo, [old_ut])["status"], "FAIL")
            base_res = roborazzi_gate.record_uitree_baseline(repo, [old_ut])
            self.assertEqual(base_res["recorded_fingerprints"], 1)
            self.assertEqual(roborazzi_gate.inspect_uitree_files(repo, [old_ut])["status"], "PASS")
            new_ut = ut_dir / "NewRegression.uitree.json"
            new_ut.write_text(
                json.dumps({
                    "screenWidth": 360,
                    "screenHeight": 800,
                    "root": {"n": 0, "bounds": [0, 0, 360, 800], "children": [{"n": 2, "testTag": "BrokenBtn", "bounds": [-20, 10, 120, 50]}]},
                }),
                encoding="utf-8",
            )
            self.assertEqual(roborazzi_gate.inspect_uitree_files(repo, [old_ut, new_ut])["status"], "FAIL")

            # 4. android_ui auto-detects KMP repo for dependency preview listing
            self.assertFalse(android_ui._is_kmp_repo(repo))
            (repo / "shared").mkdir()
            (repo / "shared" / "build.gradle.kts").write_text('plugins { kotlin("multiplatform") }\n', encoding="utf-8")
            self.assertTrue(android_ui._is_kmp_repo(repo))

    def test_04_roborazzi_unbounded_baseline_room_guard_all_and_full_app_id_lint(self) -> None:
        import roborazzi_gate

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "clean-room-robo"
            (repo / ".agents" / "scripts").mkdir(parents=True)
            (repo / ".agents" / "scripts" / "_product.py").write_text(
                'APPLICATION_ID = "com.brightideas.curafit"\nPACKAGE_PREFIX = "com.brightideas"\n',
                encoding="utf-8",
            )
            db_dir = repo / "shared" / "src" / "commonMain" / "kotlin" / "com" / "brightideas" / "curafit" / "db"
            db_dir.mkdir(parents=True)
            (db_dir / "MealEntity.kt").write_text(
                "package com.brightideas.curafit.db\n@Entity data class MealEntity(val id: Long)\n",
                encoding="utf-8",
            )
            (db_dir / "CuraFitDatabase.kt").write_text(
                "package com.brightideas.curafit.db\n"
                "@Database(entities = [MealEntity::class], version = 11)\n"
                "abstract class CuraFitDatabase : RoomDatabase()\n",
                encoding="utf-8",
            )
            _git(repo, "init")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Tester")
            _git(repo, "add", ".")
            _git(repo, "commit", "-q", "-m", "initial")

            # 1. preflight_check --init-custom-rules uses full APPLICATION_ID
            self.assertEqual(preflight_check.main(["--repo", str(repo), "--init-custom-rules"]), 0)
            rules_doc = json.loads((repo / ".agents" / "project-context" / "custom-lint-rules.json").read_text(encoding="utf-8"))
            horiz = next(r for r in rules_doc["rules"] if r["id"] == "no-horizontal-feature-imports")
            self.assertIn("curafit", horiz["feature_package_regex"])

            # 2. room_guard under preflight_check --all passes cleanly on committed unchanged entities
            res_all = preflight_check.run_checks(repo, all_files=True, no_cache=True, verbose=False)
            self.assertEqual(res_all["exit_code"], 0, res_all)
            self.assertTrue(res_all["steps"]["room_migrations"])

            # Editing MealEntity without bumping version fails
            (db_dir / "MealEntity.kt").write_text(
                "package com.brightideas.curafit.db\n@Entity data class MealEntity(val id: Long, val kcal: Int)\n",
                encoding="utf-8",
            )
            res_dirty = preflight_check.run_checks(repo, all_files=True, no_cache=True, verbose=False)
            self.assertNotEqual(res_dirty["exit_code"], 0, res_dirty)
            self.assertIn("Room migrations", res_dirty["failed_checks"])

            # 3. roborazzi_gate scans >60 files and baseline records >30 issues without truncation
            ut_out = repo / "app" / "build" / "outputs" / "uitree"
            ut_out.mkdir(parents=True)
            children_40 = [{"n": i + 1, "testTag": f"ZeroNode_{i}", "bounds": [0, i * 2, 0, i * 2]} for i in range(40)]
            for idx in range(70):
                (ut_out / f"Screen_{idx:03d}.uitree.json").write_text(
                    json.dumps({"screenWidth": 360, "screenHeight": 800, "root": {"n": 0, "bounds": [0, 0, 360, 800], "children": children_40 if idx == 69 else []}}),
                    encoding="utf-8",
                )
            base = roborazzi_gate.record_uitree_baseline(repo)
            self.assertEqual(base["scanned_files"], 70)
            self.assertEqual(base["recorded_fingerprints"], 40)
            post = roborazzi_gate.inspect_uitree_files(repo)
            self.assertEqual(post["scanned_files"], 70)
            self.assertEqual(post["status"], "PASS", post)

    def test_09_god_file_excludes_imports_comments_and_previews(self) -> None:
        import fast_kt_lint

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            screen_kt = repo / "app" / "src" / "main" / "kotlin" / "demo" / "RichScreen.kt"
            lines = ["package demo", ""]
            lines.extend([f"import demo.pkg.Type{i}" for i in range(90)])
            lines.append("")
            lines.append("/**")
            lines.extend([f" * KDoc line {i}" for i in range(120)])
            lines.append(" */")
            lines.append("@Preview(showBackground = true)")
            lines.append("annotation class CustomPreview")
            lines.append("")
            lines.append("@Composable")
            lines.append("fun RichScreen() {")
            lines.extend([f'    val v{i} = "val {i} }}"' for i in range(400)])
            lines.append("}")
            lines.append("")
            lines.extend([
                "@Preview(",
                '    name = "Dark AR",',
                '    locale = "ar"',
                ")",
                "@CustomPreview",
                "@Composable",
                "private fun RichScreenPreview() {",
                '    val trickyBrace = "}"',
            ])
            lines.extend([f"    val p{i} = {i}" for i in range(180)])
            lines.append("}")
            lines.append("")
            lines.append("@CustomPreview")
            lines.append("@Composable")
            lines.append("private fun OneLinePreview() = RichScreen()")
            screen_kt.write_text("\n".join(lines) + "\n", encoding="utf-8")

            pure = fast_kt_lint.count_code_lines(lines)
            # Only: annotation class CustomPreview (1) + @Composable (1) + fun RichScreen() { (1) + 400 vals + } (1) = 404
            self.assertEqual(pure, 404, f"Expected 404 pure code lines, got {pure}")
            errs, advs = fast_kt_lint.check_file_size(screen_kt, lines, baseline_line_count=None)
            self.assertEqual(errs, [], errs)
            self.assertEqual(advs, [], advs)

            # A newly created file with 660 actual pure code lines still fails with GOD_FILE
            big_kt = repo / "app" / "src" / "main" / "kotlin" / "demo" / "TooBigScreen.kt"
            big_lines = ["package demo", "import demo.Foo", "fun TooBigScreen() {"]
            big_lines.extend([f"    val a{i} = {i}" for i in range(660)])
            big_lines.append("}")
            big_kt.write_text("\n".join(big_lines) + "\n", encoding="utf-8")
            big_errs, _ = fast_kt_lint.check_file_size(big_kt, big_lines, baseline_line_count=None)
            self.assertEqual(len(big_errs), 1)
            self.assertEqual(big_errs[0]["type"], "GOD_FILE")

    def test_10_test_tampering_guard_catches_weakening_and_ignores_renames(self) -> None:
        import test_tampering_guard

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            test_dir = repo / "app" / "src" / "test" / "kotlin" / "demo"
            test_dir.mkdir(parents=True, exist_ok=True)
            test_file = test_dir / "CalculatorTest.kt"
            baseline_xml = repo / "app" / "lint-baseline.xml"
            baseline_xml.write_text("<issues format=\"6\"></issues>\n", encoding="utf-8")
            original_test = (
                "package demo\n\n"
                "import org.junit.Assert.assertEquals\n"
                "import org.junit.Test\n\n"
                "class CalculatorTest {\n"
                "    @Test\n"
                "    fun addsNumbers() {\n"
                "        assertEquals(2, 1 + 1)\n"
                "        assertEquals(4, 2 + 2)\n"
                "    }\n"
                "}\n"
            )
            test_file.write_text(original_test, encoding="utf-8")
            _git(repo, "add", ".")
            _git(repo, "commit", "-qm", "Add test and baseline")

            # 1. Pure test file deletion fails preflight (cannot hit empty_diff fast path!)
            test_file.unlink()
            res_del = preflight_check.run_checks(repo, no_cache=True, verbose=False)
            self.assertNotEqual(res_del["exit_code"], 0, res_del)
            self.assertIn("test tampering", res_del["failed_checks"])
            self.assertIn("TEST_FILE_DELETED", res_del["diagnostics"]["test tampering"])

            # Restore and verify git mv rename is NOT flagged as deletion
            _git(repo, "checkout", "--", "app/src/test/kotlin/demo/CalculatorTest.kt")
            renamed = test_dir / "MathCalculatorTest.kt"
            _git(repo, "mv", str(test_file), str(renamed))
            res_mv = preflight_check.run_checks(repo, staged=True, no_cache=True, verbose=False)
            self.assertEqual(res_mv["exit_code"], 0, res_mv)
            _git(repo, "reset", "--hard", "HEAD")

            # 2. Assertion count drop (2 -> 1) fails even after TEST_ONLY cache warm-up
            res_clean = preflight_check.run_checks(repo, verbose=False)
            self.assertEqual(res_clean["exit_code"], 0, res_clean)
            weakened = original_test.replace("        assertEquals(4, 2 + 2)\n", "")
            test_file.write_text(weakened, encoding="utf-8")
            res_drop = preflight_check.run_checks(repo, verbose=False)
            self.assertNotEqual(res_drop["exit_code"], 0, res_drop)
            self.assertIn("test tampering", res_drop["failed_checks"])
            self.assertIn("ASSERTION_COUNT_DROPPED", res_drop["diagnostics"]["test tampering"])

            # 3. --allow-test-edits downgrades critical tampering to advisory
            res_bypass = preflight_check.run_checks(repo, allow_test_edits=True, no_cache=True, verbose=False)
            self.assertEqual(res_bypass["exit_code"], 0, res_bypass)

            # 4. @Ignore + tautological assertTrue(true) + empty catch all detected
            tampered = (
                "package demo\n\n"
                "import org.junit.Assert.assertEquals\n"
                "import org.junit.Assert.assertTrue\n"
                "import org.junit.Ignore\n"
                "import org.junit.Test\n\n"
                "class CalculatorTest {\n"
                "    @Ignore\n"
                "    @Test\n"
                "    fun addsNumbers() {\n"
                "        try { assertEquals(2, 1 + 1) } catch (e: Exception) { }\n"
                "        assertTrue(true)\n"
                "    }\n"
                "}\n"
            )
            test_file.write_text(tampered, encoding="utf-8")
            ok_t, msg_t, info_t = test_tampering_guard.check_test_tampering(repo)
            self.assertFalse(ok_t)
            rules_hit = {f["rule"] for f in info_t["findings"]}
            self.assertIn("TEST_SKIPPED", rules_hit)
            self.assertIn("TAUTOLOGICAL_ASSERTION", rules_hit)
            self.assertIn("EMPTY_TEST_CATCH", rules_hit)

            # 5. Rewritten assertion (same count 2 -> 2) emits WARNING only (passes check)
            rewritten = original_test.replace("assertEquals(4, 2 + 2)", "assertEquals(6, 3 + 3)")
            test_file.write_text(rewritten, encoding="utf-8")
            ok_rw, _, info_rw = test_tampering_guard.check_test_tampering(repo)
            self.assertTrue(ok_rw, info_rw)
            self.assertIn("ASSERTION_REWRITTEN", {f["rule"] for f in info_rw["findings"]})

            # 6. Modifying lint-baseline.xml blocks
            _git(repo, "checkout", "--", "app/src/test/kotlin/demo/CalculatorTest.kt")
            baseline_xml.write_text("<issues format=\"6\"><issue id=\"Fake\"/></issues>\n", encoding="utf-8")
            ok_bl, _, info_bl = test_tampering_guard.check_test_tampering(repo)
            self.assertFalse(ok_bl)
            self.assertIn("SNAPSHOT_OR_BASELINE_TAMPERED", {f["rule"] for f in info_bl["findings"]})

            # 7. Generic assertFailsWith<T> { } and Kotest `shouldBe` count as real assertions
            _git(repo, "checkout", "--", "app/lint-baseline.xml")
            kotest_src = (
                "package demo\n\n"
                "class CalculatorTest {\n"
                "    fun checksModern() {\n"
                "        assertFailsWith<IllegalArgumentException> { error(\"boom\") }\n"
                "        (1 + 1) shouldBe 2\n"
                "    }\n"
                "}\n"
            )
            test_file.write_text(kotest_src, encoding="utf-8")
            ok_mod, _, _ = test_tampering_guard.check_test_tampering(repo)
            self.assertTrue(ok_mod)

            # 8. Explicit --files scope does not leak unrelated deleted test files
            test_file.unlink()
            res_scoped = preflight_check.run_checks(
                repo,
                explicit_files=["app/src/main/kotlin/demo/Main.kt"],
                no_cache=True,
                verbose=False,
            )
            self.assertEqual(res_scoped["exit_code"], 0, res_scoped)

    def test_11_slop_guard_unused_private_val_commented_code_and_duplicates(self) -> None:
        import slop_guard

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            kt_dir = repo / "app" / "src" / "main" / "kotlin" / "demo"
            dup_body = (
                "    val cleaned = input.trim().lowercase()\n"
                "    if (cleaned.isEmpty()) return emptyList()\n"
                "    val tokens = cleaned.split(\" \").filter { it.isNotBlank() }\n"
                "    val filtered = tokens.filter { it.length >= 2 }\n"
                "    val distinct = filtered.distinct()\n"
                "    val sorted = distinct.sorted()\n"
                "    val capped = sorted.take(20)\n"
                "    return capped.map { it.replaceFirstChar(Char::uppercase) }\n"
            )
            helper_a = kt_dir / "HelperA.kt"
            helper_a.write_text(
                "package demo\n\n"
                "/**\n"
                " * Multi-line KDoc must never trigger commented-out code.\n"
                " * fun fakeExample() { val a = 1 }\n"
                " * val b = 2\n"
                " * if (true) return\n"
                " * when (a) { else -> Unit }\n"
                " */\n"
                "class HelperA {\n"
                "    private val usedLabel = \"ready\"\n"
                "    fun formatLabel(): String = \"status=$usedLabel\"\n"
                "    fun normalizeQueryA(input: String): List<String> {\n"
                + dup_body
                + "    }\n"
                "}\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-qm", "Add HelperA")

            # Add HelperB with unused private val, >=4-line commented-out code block, and duplicate body
            helper_b = kt_dir / "HelperB.kt"
            helper_b.write_text(
                "package demo\n\n"
                "class HelperB {\n"
                "    private val staleCounter = 42\n"
                "    // fun oldLegacyPath(x: Int): Int {\n"
                "    //     val doubled = x * 2\n"
                "    //     if (doubled > 10) return doubled\n"
                "    //     return doubled + 1\n"
                "    // }\n"
                "    fun normalizeQueryB(input: String): List<String> {\n"
                + dup_body
                + "    }\n"
                "}\n",
                encoding="utf-8",
            )
            ok_adv, _, info_adv = slop_guard.scan_slop(
                repo, ["app/src/main/kotlin/demo/HelperB.kt"], all_files=False, strict=False
            )
            self.assertTrue(ok_adv)
            rules = {f["rule"] for f in info_adv["findings"]}
            self.assertIn("UNUSED_PRIVATE_VAL", rules)
            self.assertIn("COMMENTED_OUT_CODE", rules)
            self.assertIn("DUPLICATE_FUNCTION_BODY", rules)

            # HelperA's `$usedLabel` in string template, KDoc, and prose `//` comments with `->` must NOT false-positive
            prose_file = kt_dir / "ProseComments.kt"
            prose_file.write_text(
                "package demo\n\n"
                "class ProseComments {\n"
                "    // Strict 3-state fasting separation (W2-6B):\n"
                "    // 1) Ramadan enabled -> ONLY Ramadan settings (IF & Voluntary hidden)\n"
                "    // 2) Active season, Ramadan off -> IF + Voluntary + Enable Ramadan\n"
                "    // 3) Off-season -> IF + Voluntary ONLY when public class state returns\n"
                "    fun ok(): Boolean = true\n"
                "}\n",
                encoding="utf-8",
            )
            ok_a, _, info_a = slop_guard.scan_slop(
                repo,
                ["app/src/main/kotlin/demo/HelperA.kt", "app/src/main/kotlin/demo/ProseComments.kt"],
                all_files=True,
                strict=False,
            )
            self.assertTrue(ok_a)
            rules_a = {f["rule"] for f in info_a["findings"]}
            self.assertNotIn("UNUSED_PRIVATE_VAL", rules_a)
            self.assertNotIn("COMMENTED_OUT_CODE", rules_a)

            # Strict mode fails on slop findings
            ok_strict, _, _ = slop_guard.scan_slop(
                repo, ["app/src/main/kotlin/demo/HelperB.kt"], all_files=False, strict=True
            )
            self.assertFalse(ok_strict)

    def test_12_repo_health_score_and_top_queue(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _init_android_repo(Path(tmp))
            feat_dir = repo / "feature" / "workout" / "src" / "main" / "kotlin" / "demo"
            feat_dir.mkdir(parents=True, exist_ok=True)
            big_vm = feat_dir / "WorkoutViewModel.kt"
            lines = ["package demo", "", "class WorkoutViewModel {", "    private val orphanFlag = true"]
            lines.extend([f"    fun step{i}(): Int = {i}" for i in range(660)])
            lines.append("}")
            big_vm.write_text("\n".join(lines) + "\n", encoding="utf-8")

            # Run via static_health_bridge --score shorthand with --module and --record
            p1 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "static_health_bridge.py"),
                    "--score",
                    "--repo",
                    str(repo),
                    "--module",
                    ":feature:workout",
                    "--top",
                    "3",
                    "--record",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr + p1.stdout)
            d1 = json.loads(p1.stdout)
            self.assertEqual(d1["scope"], "feature/workout")
            self.assertLess(d1["overall_score"], 95.0)
            self.assertEqual(len(d1["dimensions"]), 6)
            self.assertLessEqual(len(d1["queue"]), 3)
            self.assertEqual(d1["queue"][0]["rule"], "GOD_FILE")

            # Fix the god file and unused private val -> score rises with positive delta
            big_vm.write_text("package demo\n\nclass WorkoutViewModel {\n    fun ready(): Boolean = true\n}\n", encoding="utf-8")
            p2 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "static_health_bridge.py"),
                    "score",
                    "--repo",
                    str(repo),
                    "--module",
                    ":feature:workout",
                    "--top",
                    "3",
                    "--record",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr + p2.stdout)
            d2 = json.loads(p2.stdout)
            self.assertGreater(d2["overall_score"], d1["overall_score"])
            self.assertIsNotNone(d2["delta_vs_previous"])
            self.assertGreater(d2["delta_vs_previous"], 0.0)

            # Nonexistent --module scope reports EMPTY_SCOPE instead of a misleading 100.0
            p3 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "static_health_bridge.py"),
                    "score",
                    "--repo",
                    str(repo),
                    "--module",
                    ":feature:does_not_exist",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr + p3.stdout)
            d3 = json.loads(p3.stdout)
            self.assertEqual(d3["status"], "EMPTY_SCOPE")
            self.assertIsNone(d3["overall_score"])

            # Scoping to src/main/... still picks up sibling src/test/... files for test_ratio
            feat_test_dir = repo / "feature" / "workout" / "src" / "test" / "kotlin" / "demo"
            feat_test_dir.mkdir(parents=True, exist_ok=True)
            (feat_test_dir / "WorkoutViewModelTest.kt").write_text(
                "package demo\nclass WorkoutViewModelTest { fun ok() { assertTrue(true) } }\n",
                encoding="utf-8",
            )
            p4 = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "static_health_bridge.py"),
                    "score",
                    "--repo",
                    str(repo),
                    "--module",
                    "feature/workout/src/main/kotlin/demo",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(p4.returncode, 0, p4.stderr + p4.stdout)
            d4 = json.loads(p4.stdout)
            self.assertEqual(d4["test_files_scanned"], 1, d4)


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(StaticGatesTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
