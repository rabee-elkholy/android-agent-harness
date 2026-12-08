"""Gradle, test gate, device runner, debug, E2E, Maestro, and UI selftest suite."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import debug_device  # noqa: E402
import run_device  # noqa: E402
import run_gradle_task  # noqa: E402
import run_tests_gate  # noqa: E402


class GradleAndDeviceTests(unittest.TestCase):
    def test_01_gradle_parser_and_flavor_helpers(self) -> None:
        flavor, rest = run_gradle_task.extract_flavor(["--flavor", "dev", ":app:assembleDevDebug"])
        self.assertEqual(flavor, "dev")
        self.assertEqual(rest, [":app:assembleDevDebug"])

        err = run_gradle_task.first_build_error("e: file:///repo/App.kt:42:5 Unresolved reference: foo")
        self.assertIn("App.kt:42", err)

        self.assertTrue(
            run_gradle_task.test_failure_only(
                ":app:testDebugUnitTest",
                "> Task :app:testDebugUnitTest FAILED\n* What went wrong:\nExecution failed for task ':app:testDebugUnitTest'.\n> There were failing tests. See the report at: file:///rep.html\n\nBUILD FAILED\n",
            )
        )
        self.assertFalse(
            run_gradle_task.test_failure_only(
                ":app:testDebugUnitTest",
                "> Task :app:compileDebugKotlin FAILED\n* What went wrong:\nExecution failed for task ':app:compileDebugKotlin'.\nBUILD FAILED\n",
            )
        )

    def test_02_test_report_collection(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp)
            rep = repo / "app" / "build" / "test-results" / "testDebugUnitTest"
            rep.mkdir(parents=True, exist_ok=True)
            (rep / "TEST-SampleTest.xml").write_text(
                '<testsuite name="demo.SampleTest" tests="3" skipped="1" failures="1" errors="0"><testcase name="a"/><testcase name="b"/><testcase name="c"><failure message="boom"/></testcase></testsuite>\n',
                encoding="utf-8",
            )
            summary = run_tests_gate.collect_test_summary(repo, ":app:testDebugUnitTest")
            self.assertEqual(summary["executed"], 2)
            self.assertEqual(summary["skipped"], 1)
            self.assertEqual(summary["failed"], 1)

    def test_03_device_validation_and_debug_summary(self) -> None:
        self.assertTrue(run_device.adb_result_ok(0, "Success"))
        self.assertFalse(run_device.adb_result_ok(0, "Failure [INSTALL_FAILED_VERSION_DOWNGRADE]"))

        # Uninstall without --confirm-destructive fails closed even before adb check if no args, or help succeeds cleanly
        for script in ("run_device.py", "run_tests_gate.py", "maestro_bridge.py", "phone_e2e.py", "android_ui.py"):
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / script), "--help"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{script} --help failed: {proc.stderr}")

        raw_log = (
            "1700000000.100 100 100 E AndroidRuntime: FATAL EXCEPTION: main\n"
            "1700000000.101 100 100 E AndroidRuntime: Process: com.example.demo, PID: 100\n"
            "1700000000.102 100 100 E AndroidRuntime: java.lang.IllegalStateException: boom\n"
        )
        rows = debug_device.summarize(raw_log, "com.example.demo", None, (), False, 20, "", current_pids=("100",))
        self.assertTrue(any("IllegalStateException: boom" in r for r in rows))

    def test_04_gradle_build_lock_and_head_sha(self) -> None:
        import os
        import time

        sha = run_gradle_task._current_head_sha(SCRIPTS_DIR.parent.parent)
        self.assertRegex(sha, r"^[0-9a-f]{40}$")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp)
            holder_code = (
                "import sys, time\nfrom pathlib import Path\n"
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})\n"
                "import run_gradle_task as r\n"
                f"with r._build_lock(Path({str(repo)!r})):\n    print('LOCKED', flush=True)\n    time.sleep(1.2)\n"
            )
            proc = subprocess.Popen([sys.executable, "-c", holder_code], stdout=subprocess.PIPE, text=True)
            try:
                assert proc.stdout is not None
                self.assertEqual(proc.stdout.readline().strip(), "LOCKED")
                prev_to = os.environ.get("HARNESS_BUILD_LOCK_TIMEOUT_SEC")
                os.environ["HARNESS_BUILD_LOCK_TIMEOUT_SEC"] = "0.35"
                try:
                    with self.assertRaises(run_gradle_task._ExpectedArtifactError):
                        with run_gradle_task._build_lock(repo):
                            pass
                finally:
                    if prev_to is None:
                        os.environ.pop("HARNESS_BUILD_LOCK_TIMEOUT_SEC", None)
                    else:
                        os.environ["HARNESS_BUILD_LOCK_TIMEOUT_SEC"] = prev_to

                # Default generous timeout waits cleanly for holder to release (no Windows EDEADLK)
                t0 = time.monotonic()
                with run_gradle_task._build_lock(repo):
                    elapsed = time.monotonic() - t0
                self.assertGreaterEqual(elapsed, 0.3)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=5)

    def test_05_test_all_kmp_module_resolution(self) -> None:
        proc_help = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "run_tests_gate.py"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_help.returncode, 0, proc_help.stderr)
        self.assertIn("--all", proc_help.stdout)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "kmp-app"
            (repo / "gradle").mkdir(parents=True)
            (repo / "settings.gradle.kts").write_text('rootProject.name = "KmpApp"\ninclude(":app", ":shared")\n', encoding="utf-8")
            (repo / "gradle" / "libs.versions.toml").write_text(
                '[plugins]\nandroidApplication = { id = "com.android.application" }\n'
                'kotlinMultiplatform = { id = "org.jetbrains.kotlin.multiplatform" }\n'
                'androidMultiplatformLibrary = { id = "com.android.kotlin.multiplatform.library" }\n',
                encoding="utf-8",
            )
            (repo / "app").mkdir()
            (repo / "app" / "build.gradle.kts").write_text(
                'plugins { alias(libs.plugins.androidApplication) }\ndependencies { implementation(project(":shared")) }\n',
                encoding="utf-8",
            )
            (repo / "shared").mkdir()
            (repo / "shared" / "build.gradle.kts").write_text(
                'plugins {\n    alias(libs.plugins.kotlinMultiplatform)\n    alias(libs.plugins.androidMultiplatformLibrary)\n}\n',
                encoding="utf-8",
            )
            tasks = run_tests_gate.resolve_target_tasks(repo, None, all_modules=True)
            self.assertIn(":shared:testAndroidHostTest", tasks, tasks)
            self.assertEqual(len(tasks), 2, tasks)

    def test_06_device_apk_glob_and_shutil_import(self) -> None:
        self.assertTrue(hasattr(run_device, "shutil"), "run_device must import shutil for probe_startup")

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "curafit-apk"
            apk_dir = repo / "androidApp" / "build" / "outputs" / "apk" / "debug"
            apk_dir.mkdir(parents=True)
            app_apk = apk_dir / "androidApp-debug.apk"
            test_apk = apk_dir / "androidApp-debug-androidTest.apk"
            app_apk.write_bytes(b"PK\x03\x04app")
            test_apk.write_bytes(b"PK\x03\x04test")

            orig_apk_relative = run_device.apk_relative
            run_device.apk_relative = lambda flavor=None: "androidApp/build/outputs/apk/debug/*.apk"
            try:
                resolved, label = run_device._resolve_default_apks(repo, None)
            finally:
                run_device.apk_relative = orig_apk_relative

            self.assertEqual(resolved, [app_apk.resolve()])
            self.assertTrue(label.endswith("*.apk"))


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GradleAndDeviceTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
