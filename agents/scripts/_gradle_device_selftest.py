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


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GradleAndDeviceTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
