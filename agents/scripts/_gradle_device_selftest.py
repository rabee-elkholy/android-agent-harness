"""Gradle, test gate, device runner, debug, E2E, Maestro, and UI selftest suite."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _adb_core  # noqa: E402
import _live_process  # noqa: E402
import _png_montage  # noqa: E402
import _repo_files  # noqa: E402
import debug_device  # noqa: E402
import logcat_doctor  # noqa: E402
import maestro_bridge  # noqa: E402
import phone_e2e  # noqa: E402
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

    def test_07_phone_e2e_profile_snapshot_restore_and_api_guard(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "app"
            (repo / ".agents" / "state").mkdir(parents=True)
            adb_calls: list[list[str]] = []

            def fake_call(self_phone, args, timeout=15, binary=False):
                adb_calls.append(list(args))
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return str(state["api"])
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Google"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "Pixel 8"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 420"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2400"
                if args[:2] == ["shell", "date"]:
                    return "12-09 14:00:00.000"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    return "topResumedActivity=ActivityRecord{1 u0 com.example.app/.MainActivity t1}"
                if args[:4] == ["shell", "cmd", "locale", "get-app-locales"]:
                    return "Locales for com.example.app for user 0 are []"
                if args[:4] == ["shell", "cmd", "uimode", "night"] and len(args) == 4:
                    return "Night mode: no"
                if args[:5] == ["shell", "settings", "get", "system", "font_scale"]:
                    return "1.0"
                if args[:5] == ["shell", "settings", "get", "secure", "high_text_contrast_enabled"]:
                    return "0"
                return ""

            state = {"api": 34}
            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=["SER12345"]),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
                mock.patch.object(
                    logcat_doctor,
                    "check_session_logcat",
                    return_value={"status": "PASS", "crash_count": 0, "anr_count": 0, "total_fatals": 0, "fatals": [], "warnings": [], "window": "12-09 14:00:00.000"},
                ),
            ):
                rc = phone_e2e.main(["--repo", str(repo), "--session", "prof", "start"])
                self.assertEqual(rc, 0)

                # Invalid font scale fails validation
                rc_bad = phone_e2e.main(["--repo", str(repo), "--session", "prof", "profile", "set", "--font-scale", "2.5"])
                self.assertEqual(rc_bad, 1)

                # First profile set snapshots original profile
                rc_set1 = phone_e2e.main([
                    "--repo", str(repo), "--session", "prof", "profile", "set",
                    "--locale", "ar", "--theme", "dark", "--font-scale", "1.5", "--high-contrast", "on",
                ])
                self.assertEqual(rc_set1, 0)
                sess_path = repo / ".agents" / "state" / "e2e" / "prof" / "session.json"
                sess1 = json.loads(sess_path.read_text(encoding="utf-8"))
                self.assertEqual(sess1["original_device_profile"], {"locale": "default", "theme": "light", "font_scale": "1.0", "high_contrast": "off"})
                self.assertEqual(sess1["profiles_tested"], ["ar/dark/1.5+hc"])

                # Second profile set must NOT overwrite original_device_profile
                rc_set2 = phone_e2e.main([
                    "--repo", str(repo), "--session", "prof", "profile", "set",
                    "--locale", "en", "--theme", "light", "--font-scale", "2.0", "--high-contrast", "off",
                ])
                self.assertEqual(rc_set2, 0)
                sess2 = json.loads(sess_path.read_text(encoding="utf-8"))
                self.assertEqual(sess2["original_device_profile"], {"locale": "default", "theme": "light", "font_scale": "1.0", "high_contrast": "off"})
                self.assertEqual(sess2["profiles_tested"], ["ar/dark/1.5+hc", "en/light/2.0"])

                # Finish with --keep-profile skips restore
                adb_calls.clear()
                rc_keep = phone_e2e.main(["--repo", str(repo), "--session", "prof", "finish", "--keep-profile", "--force"])
                self.assertEqual(rc_keep, 0)
                self.assertFalse(any("uimode" in c for c in adb_calls))

                # Start fresh session on API 31: --locale reports UNSUPPORTED_API_LEVEL cleanly, finish auto-restores
                state["api"] = 31
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "api31", "start"]), 0)
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "api31", "profile", "set", "--locale", "ar", "--theme", "dark"]), 0)
                sess31 = json.loads((repo / ".agents" / "state" / "e2e" / "api31" / "session.json").read_text(encoding="utf-8"))
                self.assertEqual(sess31["original_device_profile"]["locale"], "UNSUPPORTED_API_LEVEL")
                self.assertFalse(any("set-app-locales" in c for c in adb_calls))

                adb_calls.clear()
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "api31", "finish", "--force"]), 0)
                self.assertTrue(any(c == ["shell", "cmd", "uimode", "night", "no"] for c in adb_calls))
                sess31_done = json.loads((repo / ".agents" / "state" / "e2e" / "api31" / "session.json").read_text(encoding="utf-8"))
                self.assertTrue(sess31_done["profile_restored"])

    def test_08_phone_e2e_a11y_audit_and_negative_bounds(self) -> None:
        xml = """<hierarchy rotation="0">
          <node index="0" text="" resource-id="com.android.systemui:id/status_bar" class="android.widget.FrameLayout" package="com.android.systemui" clickable="true" enabled="true" focusable="false" scrollable="false" bounds="[0,0][1080,60]" />
          <node index="1" text="" resource-id="com.example.app:id/btn_compose" class="android.view.View" package="com.example.app" clickable="true" enabled="true" focusable="true" scrollable="false" bounds="[40,200][440,360]">
            <node index="0" text="Continue" resource-id="" class="android.widget.TextView" package="com.example.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[80,240][380,320]" />
          </node>
          <node index="2" text="" resource-id="com.example.app:id/icon_tiny" class="android.widget.ImageButton" package="com.example.app" clickable="true" enabled="true" focusable="true" scrollable="false" bounds="[20,400][80,460]" />
          <node index="3" text="Clipped" resource-id="com.example.app:id/clipped_lbl" class="android.widget.TextView" package="com.example.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[-12,500][200,560]" />
          <node index="4" text="Offscreen" resource-id="com.example.app:id/offscreen" class="android.widget.TextView" package="com.example.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[900,600][1150,660]" />
          <node index="5" text="Zero" resource-id="com.example.app:id/zero_lbl" class="android.widget.TextView" package="com.example.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[100,700][100,740]" />
        </hierarchy>"""
        nodes = _adb_core.parse_ui_hierarchy(xml)
        self.assertEqual(len(nodes), 6)
        self.assertEqual(nodes[3].bounds, (-12, 500, 200, 560))

        # 48dp at 420dpi = 126px. icon_tiny is 60x60px (~22.9dp) and has no label/desc.
        warnings, total = phone_e2e.audit_a11y_nodes(nodes, density_dpi=420, screen_size=(1080, 2400), app_package="com.example.app")
        codes_by_id = [(w["code"], w["id"]) for w in warnings]
        self.assertEqual(total, len(warnings))
        self.assertIn(("SMALL_TOUCH_TARGET", "com.example.app:id/icon_tiny"), codes_by_id)
        self.assertIn(("MISSING_A11Y_LABEL", "com.example.app:id/icon_tiny"), codes_by_id)
        self.assertIn(("BOUNDS_ANOMALY", "com.example.app:id/clipped_lbl"), codes_by_id)
        self.assertIn(("BOUNDS_ANOMALY", "com.example.app:id/offscreen"), codes_by_id)
        self.assertIn(("BOUNDS_ANOMALY", "com.example.app:id/zero_lbl"), codes_by_id)
        # System UI status bar and Compose button with child TextView must NOT be flagged
        self.assertFalse(any(w["id"] == "com.android.systemui:id/status_bar" for w in warnings))
        self.assertFalse(any(w["id"] == "com.example.app:id/btn_compose" for w in warnings))

    def test_09_phone_e2e_issues_logcat_report_and_cli_parity(self) -> None:
        raw_logcat = (
            "12-09 14:00:01.000 111 111 E AndroidRuntime: FATAL EXCEPTION: main\n"
            "12-09 14:00:01.001 111 111 E AndroidRuntime: Process: com.other.app, PID: 111\n"
            "12-09 14:00:01.002 111 111 E AndroidRuntime: java.lang.RuntimeException: foreign crash\n"
            "12-09 14:00:05.000 222 222 E AndroidRuntime: FATAL EXCEPTION: main\n"
            "12-09 14:00:05.001 222 222 E AndroidRuntime: Process: com.demo.myapp, PID: 222\n"
            "12-09 14:00:05.002 222 222 E AndroidRuntime: java.lang.IllegalStateException: app crash\n"
            "12-09 14:00:08.000 333 333 E ActivityManager: ANR in com.demo.myapp\n"
        )
        with mock.patch.object(
            logcat_doctor.subprocess,
            "run",
            return_value=subprocess.CompletedProcess(["adb"], 0, raw_logcat, ""),
        ):
            lc = logcat_doctor.check_session_logcat("SER1", app_id="com.demo.myapp", since_timestamp="12-09 14:00:00.000")
        self.assertEqual(lc["status"], "CRASH_DETECTED")
        self.assertEqual(lc["crash_count"], 1)
        self.assertEqual(lc["anr_count"], 1)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "app"
            (repo / ".agents" / "state").mkdir(parents=True)
            ime_state = {"has_adb_keyboard": False}

            def fake_call(self_phone, args, timeout=15, binary=False):
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return "34"
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Samsung"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "SM-S921B"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 420"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2340"
                if args[:2] == ["shell", "date"]:
                    return "12-09 14:00:00.000"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    return "topResumedActivity=ActivityRecord{1 u0 com.example.app/.HomeActivity t1}"
                if args[:4] == ["shell", "ime", "list", "-s"]:
                    return "com.android.adbkeyboard/.AdbIME\n" if ime_state["has_adb_keyboard"] else "com.google.android.inputmethod.latin/.LatinIME\n"
                return ""

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=["SER12345"]),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
                mock.patch.object(logcat_doctor, "check_session_logcat", return_value=lc),
            ):
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "qa", "start"]), 0)
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "qa", "add", "--title", "Happy Path"]), 0)
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "qa", "add", "--title", "RTL Layout"]), 0)

                # Backwards-compatible `result --verdict --evidence` alias works alongside `step --status --observed`
                self.assertEqual(
                    phone_e2e.main([
                        "--repo", str(repo), "--session", "qa", "result",
                        "--scenario", "S1", "--verdict", "PASS", "--evidence", "Saw 'Dashboard' loaded",
                    ]),
                    0,
                )
                self.assertEqual(
                    phone_e2e.main([
                        "--repo", str(repo), "--session", "qa", "step",
                        "--scenario", "S2", "--status", "FAIL", "--observed", "Arabic icon clipped",
                    ]),
                    0,
                )

                # Unicode type fails cleanly when ADBKeyboard is absent, succeeds via B64 when present
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "qa", "type", "--value", "مرحبا"]), 1)
                ime_state["has_adb_keyboard"] = True
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "qa", "type", "--value", "مرحبا"]), 0)

                # Log two issues (MINOR first, BLOCKER second -> report groups BLOCKER -> MAJOR -> MINOR)
                self.assertEqual(
                    phone_e2e.main([
                        "--repo", str(repo), "--session", "qa", "issue",
                        "--severity", "MINOR", "--category", "A11Y", "--title", "Small icon button",
                        "--repro", "Inspect home toolbar", "--scenario", "S1",
                    ]),
                    0,
                )
                self.assertEqual(
                    phone_e2e.main([
                        "--repo", str(repo), "--session", "qa", "issue",
                        "--severity", "BLOCKER", "--category", "RTL", "--title", "Back arrow mirrored incorrectly",
                        "--repro", "Switch locale to ar and open details",
                        "--expected", "Arrow points right in RTL",
                        "--actual", "Arrow points left and text clips",
                        "--screenshot", "screens/0001.png", "--scenario", "S2",
                    ]),
                    0,
                )

                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "qa", "finish"]), 0)
                report_md = (repo / ".agents" / "state" / "e2e" / "qa" / "report.md").read_text(encoding="utf-8")
                self.assertIn("# Phone QA Report — `qa`", report_md)
                self.assertIn("**Verdict**: **FAIL**", report_md)
                self.assertIn("Samsung SM-S921B", report_md)
                self.assertIn("1 crash(es), 1 ANR(s)", report_md)
                self.assertIn("| # | Profile | Scenario | Verdict | Observed | Screenshot |", report_md)
                self.assertLess(report_md.index("### BLOCKER"), report_md.index("### MINOR"))
                self.assertIn("ISS-2: Back arrow mirrored incorrectly", report_md)
                self.assertIn("IllegalStateException: app crash", report_md)

    def test_10_maestro_windows_detection_install_help_and_export(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            home = root / "home"
            bin_dir = home / ".maestro" / "bin"
            bin_dir.mkdir(parents=True)
            bat = bin_dir / "maestro.bat"
            bat.write_text("@echo off\r\n", encoding="utf-8")

            # Detects Windows .bat shim in ~/.maestro/bin and via HARNESS_MAESTRO_BIN
            found_home = maestro_bridge.maestro_executable(platform_name="nt", env={"PATH": ""}, home=home)
            self.assertEqual(found_home, str(bat))

            custom_cmd = root / "custom" / "maestro.cmd"
            custom_cmd.parent.mkdir(parents=True)
            custom_cmd.write_text("@echo off\r\n", encoding="utf-8")
            found_env = maestro_bridge.maestro_executable(
                platform_name="nt",
                env={"PATH": "", "HARNESS_MAESTRO_BIN": str(custom_cmd)},
                home=home,
            )
            self.assertEqual(found_env, str(custom_cmd))

            help_win = maestro_bridge.build_install_help(root, platform_name="nt", sys_platform="win32", env={"PATH": ""}, home=home)
            self.assertEqual(help_win["os"], "windows")
            self.assertTrue(help_win["maestro_cli_available"])
            self.assertTrue(any("Invoke-WebRequest" in s["command"] for s in help_win["steps"]))
            self.assertFalse(any("&&" in s["command"] for s in help_win["steps"]))

            help_mac = maestro_bridge.build_install_help(root, platform_name="posix", sys_platform="darwin", env={"PATH": ""}, home=home)
            self.assertEqual(help_mac["os"], "macos")

            # Export with assertions + --no-assertions + destructive guard
            session = {
                "session_id": "reg1",
                "application_id": "com.example.app",
                "profiles_tested": ["en/light/1.0"],
                "actions": [
                    {"action": "tap", "target": {"id": "com.example.app:id/btn_go"}},
                    {"action": "wait", "found": True, "query": {"text": "Welcome"}},
                ],
                "scenarios": [
                    {"id": "S1", "title": "Login", "status": "PASS", "observed": "Verified 'Dashboard' visible"},
                ],
            }
            yaml_with = maestro_bridge.render_maestro_yaml_from_session(session, include_assertions=True)
            self.assertIn("- assertVisible:", yaml_with)
            self.assertIn('"Welcome"', yaml_with)
            self.assertIn('"Dashboard"', yaml_with)
            yaml_without = maestro_bridge.render_maestro_yaml_from_session(session, include_assertions=False)
            self.assertNotIn("- assertVisible:", yaml_without)

            bad_flow = root / "bad.yaml"
            bad_flow.write_text("appId: com.example.app\n---\n- clearState\n", encoding="utf-8")
            with self.assertRaises(maestro_bridge.ValidationError):
                maestro_bridge.validate_maestro_yaml_safety(bad_flow)

    def test_11_zero_token_overlap_untranslated_ui_hash_and_montage(self) -> None:
        import struct
        import zlib

        # 1. Overlap + Untranslated Arabic + safe units/acronyms
        xml = """<hierarchy rotation="0">
          <node index="0" text="Checkout Settings" resource-id="com.demo.app:id/lbl_en" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[100,200][500,300]" />
          <node index="1" text="الإعدادات" resource-id="com.demo.app:id/lbl_ar" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[300,220][700,320]" />
          <node index="2" text="120 kcal" resource-id="com.demo.app:id/lbl_unit" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[100,400][300,480]" />
          <node index="3" text="BMI" resource-id="com.demo.app:id/lbl_acr" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[400,400][560,480]" />
        </hierarchy>"""
        nodes = _adb_core.parse_ui_hierarchy(xml)
        warnings, _ = phone_e2e.audit_a11y_nodes(
            nodes,
            density_dpi=420,
            screen_size=(1080, 2400),
            app_package="com.demo.app",
            active_locale="ar",
        )
        codes = [(w["code"], w["id"]) for w in warnings]
        self.assertIn(("UNTRANSLATED_TEXT", "com.demo.app:id/lbl_en"), codes)
        self.assertIn(("TEXT_OVERLAP", "com.demo.app:id/lbl_en"), codes)
        self.assertFalse(any(w["code"] == "UNTRANSLATED_TEXT" and w["id"] in {"com.demo.app:id/lbl_ar", "com.demo.app:id/lbl_unit", "com.demo.app:id/lbl_acr"} for w in warnings))

        # 2. Pure-stdlib PNG decoder across Sub/Up/Average/Paeth + RGBA alpha + montage CLI
        def make_filtered_rgba_png(path: Path, w: int, h: int, rgba_pixel: tuple[int, int, int, int]) -> None:
            # 5 scanlines cycling filter types 0, 1, 2, 3, 4 on a solid RGBA image
            r, g, b, a = rgba_pixel
            rows = []
            prev = bytes([0] * (w * 4))
            for y in range(h):
                ftype = y % 5
                plain = bytes([r, g, b, a]) * w
                filt = bytearray(1 + len(plain))
                filt[0] = ftype
                for i, val in enumerate(plain):
                    left = plain[i - 4] if i >= 4 else 0
                    up = prev[i]
                    up_left = prev[i - 4] if i >= 4 else 0
                    if ftype == 0:
                        filt[1 + i] = val
                    elif ftype == 1:
                        filt[1 + i] = (val - left) & 0xFF
                    elif ftype == 2:
                        filt[1 + i] = (val - up) & 0xFF
                    elif ftype == 3:
                        filt[1 + i] = (val - ((left + up) >> 1)) & 0xFF
                    else:
                        filt[1 + i] = (val - _png_montage._paeth(left, up, up_left)) & 0xFF
                rows.append(bytes(filt))
                prev = plain
            ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
            idat = zlib.compress(b"".join(rows))
            raw_png = (
                b"\x89PNG\r\n\x1a\n"
                + _png_montage._png_chunk(b"IHDR", ihdr)
                + _png_montage._png_chunk(b"IDAT", idat)
                + _png_montage._png_chunk(b"IEND", b"")
            )
            path.write_bytes(raw_png)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "app"
            (repo / ".agents" / "state").mkdir(parents=True)
            shot_a = repo / "shot_a.png"
            shot_b = repo / "shot_b.png"
            make_filtered_rgba_png(shot_a, 120, 200, (200, 80, 40, 255))
            make_filtered_rgba_png(shot_b, 120, 200, (40, 120, 220, 128))
            w_a, h_a, rgb_a = _png_montage.read_png_rgb(shot_a)
            self.assertEqual((w_a, h_a), (120, 200))
            self.assertEqual(tuple(rgb_a[:3]), (200, 80, 40))

            sheet = repo / "sheet.png"
            meta = _png_montage.build_contact_sheet(
                [("en/light/1.0", shot_a), ("ar/dark/1.0", shot_b)],
                sheet,
                tile_width=80,
                tile_height=160,
            )
            self.assertEqual(meta["tile_count"], 2)
            self.assertTrue(sheet.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"))

            # End-to-end ui_hash + ui_freeze_hint + e2e montage
            png_bytes = sheet.read_bytes()

            def fake_call(self_phone, args, timeout=15, binary=False):
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return "34"
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Google"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "Pixel 8"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 420"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2400"
                if args[:2] == ["shell", "date"]:
                    return "12-09 14:00:00.000"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    return "topResumedActivity=ActivityRecord{1 u0 com.demo.app/.MainActivity t1}"
                if args[:3] == ["exec-out", "uiautomator", "dump"]:
                    return xml
                if args[:2] == ["exec-out", "screencap"]:
                    return png_bytes
                return ""

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=["SER12345"]),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
            ):
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "m1", "start"]), 0)
                obs1 = phone_e2e.cmd_observe(
                    repo,
                    type("A", (), {"session": "m1", "task_id": "", "action": "observe", "screenshot": "1", "label": "home"})(),
                )
                self.assertTrue(obs1["ui_changed"])
                self.assertTrue(obs1["ui_hash"])
                # Tap then observe identical tree -> ui_changed=False and ui_freeze_hint set
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "m1", "tap", "--resource-id", "com.demo.app:id/lbl_en"]), 0)
                obs2 = phone_e2e.cmd_observe(
                    repo,
                    type("A", (), {"session": "m1", "task_id": "", "action": "observe", "screenshot": "1", "label": "home"})(),
                )
                self.assertFalse(obs2["ui_changed"])
                self.assertEqual(obs1["ui_hash"], obs2["ui_hash"])
                self.assertIn("ui_freeze_hint", obs2)

                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "m1", "montage", "--label", "home"]), 0)
                sess_m1 = json.loads((repo / ".agents" / "state" / "e2e" / "m1" / "session.json").read_text(encoding="utf-8"))
                self.assertEqual(len(sess_m1["montages"]), 1)
                self.assertTrue(Path(sess_m1["montages"][0]["path"]).is_file())

    def test_12_e2e_edge_cases_and_montage_security(self) -> None:
        import struct
        import zlib

        # 1. Grayscale (color_type=0) & Indexed Palette (color_type=3) PNG decoding + corrupt PNG error
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            gray_png = root / "gray.png"
            gray_data = zlib.compress(b"\x00\x80\x80\x00\x80\x80")
            gray_png.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + _png_montage._png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 0, 0, 0, 0))
                + _png_montage._png_chunk(b"IDAT", gray_data)
                + _png_montage._png_chunk(b"IEND", b"")
            )
            gw, gh, grgb = _png_montage.read_png_rgb(gray_png)
            self.assertEqual((gw, gh), (2, 2))
            self.assertEqual(tuple(grgb[:3]), (128, 128, 128))

            idx_png = root / "idx.png"
            plte = bytes([10, 20, 30, 200, 100, 50])
            idx_data = zlib.compress(b"\x00\x01\x00\x00\x00\x01")
            idx_png.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + _png_montage._png_chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 2, 8, 3, 0, 0, 0))
                + _png_montage._png_chunk(b"PLTE", plte)
                + _png_montage._png_chunk(b"IDAT", idx_data)
                + _png_montage._png_chunk(b"IEND", b"")
            )
            iw, ih, irgb = _png_montage.read_png_rgb(idx_png)
            self.assertEqual((iw, ih), (2, 2))
            self.assertEqual(tuple(irgb[:6]), (200, 100, 50, 10, 20, 30))

            bad_png = root / "bad.png"
            bad_png.write_bytes(b"not a png")
            with self.assertRaises(_png_montage.ValidationError):
                _png_montage.read_png_rgb(bad_png)

        # 2. UNTRANSLATED_TEXT skips EditText and brand tokens (Google, Visa) while flagging Checkout Settings
        xml_ar = """<hierarchy rotation="0">
          <node index="0" text="user@example.com" resource-id="com.demo.app:id/et_email" class="android.widget.EditText" package="com.demo.app" clickable="true" enabled="true" focusable="true" scrollable="false" bounds="[40,100][800,200]" />
          <node index="1" text="Google" resource-id="com.demo.app:id/lbl_google" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[40,240][300,320]" />
          <node index="2" text="Checkout Settings" resource-id="com.demo.app:id/lbl_bad" class="android.widget.TextView" package="com.demo.app" clickable="false" enabled="true" focusable="false" scrollable="false" bounds="[40,360][600,440]" />
        </hierarchy>"""
        ar_nodes = _adb_core.parse_ui_hierarchy(xml_ar)
        ar_warn, _ = phone_e2e.audit_a11y_nodes(ar_nodes, density_dpi=420, screen_size=(1080, 2400), active_locale="ar")
        ar_untrans = [w["id"] for w in ar_warn if w["code"] == "UNTRANSLATED_TEXT"]
        self.assertEqual(ar_untrans, ["com.demo.app:id/lbl_bad"])

        # 3. OEM SecurityException on profile set, partial restore resilience, restore after finish,
        #    montage path traversal block, type --clear, HOME key, MAJOR issue -> FAIL, bare --screenshot
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "app"
            (repo / ".agents" / "state").mkdir(parents=True)
            state = {"deny_hc": True, "serials": ["SER12345"], "fg": "com.android.launcher/.Launcher"}
            calls: list[list[str]] = []

            valid_png = (
                b"\x89PNG\r\n\x1a\n"
                + _png_montage._png_chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
                + _png_montage._png_chunk(b"IDAT", zlib.compress((b"\x00" + b"\x10\x20\x30" * 4) * 4))
                + _png_montage._png_chunk(b"IEND", b"")
            )

            def fake_call(self_phone, args, timeout=15, binary=False):
                calls.append(list(args))
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return "34"
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Xiaomi"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "23127PN0CG"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 440"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2400"
                if args[:2] == ["shell", "date"]:
                    return "12-09 15:00:00.000"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    return f"topResumedActivity=ActivityRecord{{1 u0 {state['fg']} t1}}"
                if args[:4] == ["shell", "cmd", "locale", "get-app-locales"]:
                    return "Locales for com.example.app for user 0 are []"
                if args[:4] == ["shell", "cmd", "uimode", "night"] and len(args) == 4:
                    return "Night mode: no"
                if args[:5] == ["shell", "settings", "get", "system", "font_scale"]:
                    return "1.0"
                if args[:5] == ["shell", "settings", "get", "secure", "high_text_contrast_enabled"]:
                    return "0"
                if "high_text_contrast_enabled" in args and "put" in args and state["deny_hc"]:
                    raise phone_e2e.ValidationError("ENV_BLOCKED: SecurityException: Permission denial: writing to settings requires WRITE_SECURE_SETTINGS")
                if args[:3] == ["exec-out", "uiautomator", "dump"]:
                    return xml_ar
                if args[:2] == ["exec-out", "screencap"]:
                    return valid_png
                return ""

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", side_effect=lambda **kw: list(state["serials"])),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
                mock.patch.object(
                    logcat_doctor,
                    "check_session_logcat",
                    return_value={"status": "PASS", "crash_count": 0, "anr_count": 0, "total_fatals": 0, "fatals": [], "warnings": [], "window": "12-09 15:00:00.000"},
                ),
            ):
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "start"]), 0)
                # OEM denies high_text_contrast_enabled, theme still succeeds -> PARTIAL and original snapshot saved
                self.assertEqual(
                    phone_e2e.main(["--repo", str(repo), "--session", "edge", "profile", "set", "--theme", "dark", "--high-contrast", "on"]),
                    0,
                )
                sess = json.loads((repo / ".agents" / "state" / "e2e" / "edge" / "session.json").read_text(encoding="utf-8"))
                self.assertEqual(sess["original_device_profile"]["theme"], "light")
                self.assertEqual(sess["active_device_profile"]["theme"], "dark")

                # Observe when foreground is launcher -> app_backgrounded=True
                obs = phone_e2e.cmd_observe(repo, type("A", (), {"session": "edge", "task_id": "", "action": "observe", "screenshot": "1", "label": "bg"})())
                self.assertTrue(obs["app_backgrounded"])

                # HOME key + type --clear
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "key", "--name", "HOME"]), 0)
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "type", "--clear", "--value", "hello"]), 0)
                self.assertTrue(any(c == ["shell", "input", "keycombination", "KEYCODE_CTRL_LEFT", "KEYCODE_A"] for c in calls))

                # Montage path traversal rejected
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "montage", "--out", "../../../escape.png"]), 1)

                # Bare --screenshot auto-attaches latest screenshot; MAJOR issue makes finish verdict FAIL
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "add", "--title", "Background resume"]), 0)
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "step", "--scenario", "S1", "--status", "PASS", "--observed", "Resumed"]), 0)
                self.assertEqual(
                    phone_e2e.main([
                        "--repo", str(repo), "--session", "edge", "issue",
                        "--severity", "MAJOR", "--category", "FLOW", "--title", "State lost",
                        "--repro", "Press HOME and return", "--screenshot", "--scenario", "S1",
                    ]),
                    0,
                )
                issues_doc = json.loads((repo / ".agents" / "state" / "e2e" / "edge" / "issues.json").read_text(encoding="utf-8"))
                self.assertTrue(issues_doc["issues"][0]["screenshot"].endswith(".png"))

                # Simulate phone disconnected during finish, then reconnected -> profile restore STILL works after FINISHED!
                state["serials"] = []
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "finish"]), 0)
                sess_fin = json.loads((repo / ".agents" / "state" / "e2e" / "edge" / "session.json").read_text(encoding="utf-8"))
                self.assertEqual(sess_fin["verdict"], "FAIL")
                self.assertFalse(sess_fin["profile_restored"])

                # Reconnect with deny_hc=True -> PARTIAL_RESTORE still restores theme & font_scale
                state["serials"] = ["SER12345"]
                calls.clear()
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "profile", "restore"]), 0)
                self.assertTrue(any(c == ["shell", "cmd", "uimode", "night", "no"] for c in calls))

                # Reconnect with deny_hc=False -> full RESTORED even in FINISHED state
                state["deny_hc"] = False
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "edge", "profile", "restore"]), 0)
                sess_restored = json.loads((repo / ".agents" / "state" / "e2e" / "edge" / "session.json").read_text(encoding="utf-8"))
                self.assertTrue(sess_restored["profile_restored"])

    def test_13_kmp_changed_modules_unit_test_scope_and_baselineprofile_exclusion(self) -> None:
        import _installer_config
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "kmp-full"
            (repo / "gradle").mkdir(parents=True)
            (repo / "settings.gradle.kts").write_text(
                'rootProject.name = "KmpFull"\ninclude(":androidApp", ":shared", ":baselineprofile")\n',
                encoding="utf-8",
            )
            (repo / "gradle" / "libs.versions.toml").write_text(
                '[plugins]\nandroidApplication = { id = "com.android.application" }\n'
                'kotlinMultiplatform = { id = "org.jetbrains.kotlin.multiplatform" }\n'
                'androidMultiplatformLibrary = { id = "com.android.kotlin.multiplatform.library" }\n'
                'androidTest = { id = "com.android.test" }\n'
                'baselineProfile = { id = "androidx.baselineprofile" }\n',
                encoding="utf-8",
            )
            (repo / "androidApp" / "src" / "main").mkdir(parents=True)
            (repo / "androidApp" / "build.gradle.kts").write_text(
                'plugins { alias(libs.plugins.androidApplication) }\ndependencies { implementation(project(":shared")) }\n',
                encoding="utf-8",
            )
            (repo / "shared" / "src" / "jvmMain").mkdir(parents=True)
            (repo / "shared" / "build.gradle.kts").write_text(
                'plugins {\n    alias(libs.plugins.kotlinMultiplatform)\n    alias(libs.plugins.androidMultiplatformLibrary)\n}\n',
                encoding="utf-8",
            )
            (repo / "baselineprofile").mkdir(parents=True)
            (repo / "baselineprofile" / "build.gradle.kts").write_text(
                'plugins {\n    alias(libs.plugins.androidTest)\n    alias(libs.plugins.baselineProfile)\n}\n',
                encoding="utf-8",
            )
            vals = _installer_config.product_values(repo, {"product": "KmpFull", "application_id": "com.kmp.full", "module": ":androidApp"})
            self.assertEqual(vals["UNIT_TEST_SCOPE"], "changed_modules")

            with mock.patch("baseline_capture._unit_test_task", return_value=":androidApp:testDebugUnitTest"), mock.patch(
                "_repo_files.changed_paths",
                return_value=[
                    repo / "shared" / "src" / "commonMain" / "kotlin" / "A.kt",
                    repo / "androidApp" / "src" / "main" / "kotlin" / "B.kt",
                ],
            ):
                tasks = run_tests_gate.resolve_target_tasks(repo, None, all_modules=False)
            self.assertIn(":shared:testAndroidHostTest", tasks, tasks)
            self.assertIn(":shared:jvmTest", tasks, tasks)
            self.assertIn(":androidApp:testDebugUnitTest", tasks, tasks)
            self.assertFalse(any("baselineprofile" in t for t in tasks), tasks)

            # Clean tree on multi-module KMP repo also includes all testable modules (never silently skips :shared)
            with mock.patch("baseline_capture._unit_test_task", return_value=":androidApp:testDebugUnitTest"), mock.patch(
                "_repo_files.changed_paths", return_value=[]
            ):
                clean_tasks = run_tests_gate.resolve_target_tasks(repo, None, all_modules=False)
            self.assertIn(":shared:testAndroidHostTest", clean_tasks, clean_tasks)
            self.assertIn(":androidApp:testDebugUnitTest", clean_tasks, clean_tasks)
            self.assertFalse(any("baselineprofile" in t for t in clean_tasks), clean_tasks)

    def test_14_phone_e2e_flag_secure_max_nodes_and_maestro_init(self) -> None:
        import _repo_files
        import maestro_bridge
        import phone_e2e

        self.assertGreaterEqual(phone_e2e.MAX_NODES, 250)
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "qa-app"
            (repo / ".agents" / "state").mkdir(parents=True)

            def fake_call(self_phone, args, timeout=15, binary=False):
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return "34"
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Google"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "Pixel 8"
                if args[:2] == ["shell", "date"]:
                    return "12-09 16:00:00.000"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2400"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 420"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    return "topResumedActivity=ActivityRecord{123 u0 com.example.app/.SecureActivity t1}"
                if args[:3] == ["shell", "dumpsys", "window"]:
                    return "Window #1 Window{123 u0 com.example.app/.SecureActivity}:\n  mAttrs={(0,0)(fillxfill) flags=FLAG_SECURE}"
                if args[:2] == ["shell", "uiautomator"]:
                    return ""
                if args[:3] == ["shell", "cat", "/sdcard/window_dump.xml"]:
                    return '<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0"></hierarchy>'
                if args[:3] == ["exec-out", "uiautomator", "dump"]:
                    return '<?xml version="1.0" encoding="UTF-8"?><hierarchy rotation="0"></hierarchy>'
                if args[:4] == ["shell", "ime", "list", "-s"]:
                    return "com.google.android.inputmethod.latin/.LatinIME"
                if args[:4] == ["shell", "ime", "list", "-a"]:
                    return "com.android.adbkeyboard/.AdbIME\ncom.google.android.inputmethod.latin/.LatinIME"
                return ""

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=["SER12345"]),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
            ):
                self.assertEqual(phone_e2e.main(["--repo", str(repo), "--session", "sec", "start"]), 0)
                obs = phone_e2e.cmd_observe(
                    repo,
                    type("A", (), {"session": "sec", "task_id": "", "action": "observe", "screenshot": None, "label": "", "max_nodes": 250})(),
                )
                self.assertTrue(obs["flag_secure_protected"])
                self.assertEqual(phone_e2e.Phone("SER12345", "com.example.app").adb_keyboard_state(), "installed_disabled")

            init_res = maestro_bridge.cmd_init(repo, type("A", (), {"force": False, "with_ci": False})())
            self.assertEqual(init_res["status"], "PASS")
            self.assertTrue((repo / ".maestro" / "smoke-launch-and-tabs.yaml").is_file())
            self.assertTrue((repo / ".maestro" / "smoke-rtl-dark.yaml").is_file())
            self.assertIn("roborazzi run", init_res["ci_snippet"])
            with self.assertRaises(phone_e2e.ValidationError):
                maestro_bridge.cmd_init(repo, type("A", (), {"force": False, "with_ci": True})())

    def test_18_phone_e2e_perf_gfxinfo_parser(self) -> None:
        smooth = (
            "Total frames rendered: 240\n"
            "Janky frames: 4 (1.67%)\n"
            "50th percentile: 6ms\n"
            "90th percentile: 9ms\n"
            "95th percentile: 11ms\n"
            "99th percentile: 15ms\n"
        )
        ok = phone_e2e.parse_gfxinfo_output(smooth)
        self.assertEqual(ok["status"], "OK")
        self.assertEqual(ok["total_frames"], 240)
        self.assertEqual(ok["janky_frames"], 4)
        self.assertAlmostEqual(ok["janky_pct"], 1.67)
        self.assertEqual(ok["p95_ms"], 11.0)
        self.assertFalse(ok["jank_warning"])

        janky = (
            "Total frames rendered: 120\n"
            "Janky frames: 18 (15.00%)\n"
            "50th percentile: 10ms\n"
            "90th percentile: 22ms\n"
            "95th percentile: 28ms\n"
            "99th percentile: 44ms\n"
        )
        bad = phone_e2e.parse_gfxinfo_output(janky)
        self.assertEqual(bad["status"], "PERF_JANK_HIGH")
        self.assertTrue(bad["jank_warning"])

        empty = phone_e2e.parse_gfxinfo_output("No frames rendered")
        self.assertEqual(empty["status"], "NO_FRAMES")
        self.assertFalse(empty["jank_warning"])

    def test_19_warm_gradle_daemon_modes_and_edge_cases(self) -> None:
        import inspect

        self.assertEqual(
            inspect.signature(run_gradle_task.warm_gradle_daemon).parameters["max_hold_sec"].default,
            10800.0,
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "app"
            (repo / ".git").mkdir(parents=True)
            (repo / "gradle" / "wrapper").mkdir(parents=True)
            (repo / "gradle" / "wrapper" / "gradle-wrapper.properties").write_text(
                "distributionUrl=https\\://services.gradle.org/distributions/gradle-9.5.1-bin.zip\n",
                encoding="utf-8",
            )
            gradle_home = root / "gradle_home"
            daemon_dir = gradle_home / "daemon" / "9.5.1"
            daemon_dir.mkdir(parents=True)
            (daemon_dir / "daemon-111.out.log").write_text("alive\n", encoding="utf-8")
            (daemon_dir / "daemon-222.out.log").write_text("dead\n", encoding="utf-8")

            # 1. find_live_windows_gradle_daemon_pids respects GRADLE_USER_HOME and filters live PIDs
            pids = _live_process.find_live_windows_gradle_daemon_pids(
                repo,
                env={"GRADLE_USER_HOME": str(gradle_home)},
                os_name="nt",
                pid_alive_fn=lambda pid: pid == 111,
            )
            self.assertEqual(pids, [111])
            self.assertEqual(
                _live_process.find_live_windows_gradle_daemon_pids(
                    repo, env={"GRADLE_USER_HOME": str(gradle_home)}, os_name="posix"
                ),
                [],
            )

            # 2. Linked Git worktree skips cleanly without calling runner
            wt = root / "worktree"
            wt.mkdir()
            (wt / ".git").write_text("gitdir: ../app/.git/worktrees/wt\n", encoding="utf-8")
            calls: list[list[str]] = []
            self.assertEqual(
                run_gradle_task.warm_gradle_daemon(
                    wt,
                    os_name="nt",
                    pid_finder=lambda _r, _e: [],
                    runner=lambda args, cwd=None: calls.append(list(args)) or 0,
                ),
                0,
            )
            self.assertEqual(calls, [])

            # 3. Existing live Windows daemon is reused immediately without calling runner
            self.assertEqual(
                run_gradle_task.warm_gradle_daemon(
                    repo,
                    os_name="nt",
                    pid_finder=lambda _r, _e: [111],
                    runner=lambda args, cwd=None: calls.append(list(args)) or 0,
                ),
                0,
            )
            self.assertEqual(calls, [])

            # 4. POSIX warms once and returns 0 without blocking
            self.assertEqual(
                run_gradle_task.warm_gradle_daemon(
                    repo,
                    os_name="posix",
                    runner=lambda args, cwd=None: calls.append(list(args)) or 0,
                ),
                0,
            )
            self.assertEqual(calls, [["help"]])

            # 5. Windows holds while tracked daemon PID is alive, then auto-exits when PID dies
            calls.clear()
            snapshots = iter([[], [777], [777], []])
            self.assertEqual(
                run_gradle_task.warm_gradle_daemon(
                    repo,
                    hold_windows=True,
                    poll_interval_sec=0.01,
                    max_hold_sec=2.0,
                    os_name="nt",
                    pid_finder=lambda _r, _e: next(snapshots, []),
                    runner=lambda args, cwd=None: calls.append(list(args)) or 0,
                ),
                0,
            )
            self.assertEqual(calls, [["help"]])

            # 6. Warm-up failure exits immediately with non-zero code
            self.assertEqual(
                run_gradle_task.warm_gradle_daemon(
                    repo,
                    os_name="nt",
                    pid_finder=lambda _r, _e: [],
                    runner=lambda args, cwd=None: 1,
                ),
                1,
            )

            # 7. CLI main() parses --warm-daemon --no-hold without argparse error
            with (
                mock.patch.object(sys, "argv", ["run_gradle_task.py", "--warm-daemon", "--no-hold"]),
                mock.patch.object(run_gradle_task, "_resolve_repo_root", return_value=repo),
                mock.patch.object(run_gradle_task, "warm_gradle_daemon", return_value=0) as mock_warm,
            ):
                with self.assertRaises(SystemExit) as cm:
                    run_gradle_task.main()
                self.assertEqual(cm.exception.code, 0)
                mock_warm.assert_called_once_with(repo, hold_windows=False)

            # 8. Max-hold expiry waits for an in-flight _build_lock before exiting
            import time

            calls.clear()
            holder_code = (
                "import sys, time\nfrom pathlib import Path\n"
                f"sys.path.insert(0, {str(SCRIPTS_DIR)!r})\n"
                "import run_gradle_task as r\n"
                f"with r._build_lock(Path({str(repo)!r})):\n    print('LOCKED', flush=True)\n    time.sleep(0.5)\n"
            )
            proc = subprocess.Popen([sys.executable, "-c", holder_code], stdout=subprocess.PIPE, text=True)
            try:
                assert proc.stdout is not None
                self.assertEqual(proc.stdout.readline().strip(), "LOCKED")
                t0 = time.monotonic()
                rc = run_gradle_task.warm_gradle_daemon(
                    repo,
                    hold_windows=True,
                    poll_interval_sec=0.01,
                    max_hold_sec=0.05,
                    os_name="nt",
                    pid_finder=lambda _r, _e: [] if not calls else [777],
                    runner=lambda args, cwd=None: calls.append(list(args)) or 0,
                )
                elapsed = time.monotonic() - t0
                self.assertEqual(rc, 0)
                self.assertGreaterEqual(elapsed, 0.3)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=5)

    def test_20_phone_e2e_virtual_clock_bridge(self) -> None:
        import io
        from contextlib import redirect_stdout

        # 1. Parser accepts unbounded offset_days, exact ISO timestamp, reset, and status
        parser = phone_e2e.build_parser()
        a_off = parser.parse_args(["clock", "set", "--session", "clk", "--offset-days", "61"])
        self.assertEqual((a_off.action, a_off.subaction, a_off.session, a_off.offset_days, a_off.iso), ("clock", "set", "clk", 61, None))

        a_neg = parser.parse_args(["clock", "set", "--session", "clk", "--offset-days", "-7"])
        self.assertEqual(a_neg.offset_days, -7)

        a_iso = parser.parse_args(["clock", "set", "--session", "clk", "--iso", "2027-02-08T04:00:00Z"])
        self.assertEqual((a_iso.action, a_iso.subaction, a_iso.iso, a_iso.offset_days), ("clock", "set", "2027-02-08T04:00:00Z", None))

        a_rst = parser.parse_args(["clock", "reset", "--session", "clk"])
        self.assertEqual((a_rst.action, a_rst.subaction, a_rst.session), ("clock", "reset", "clk"))

        a_st = parser.parse_args(["clock", "status", "--session", "clk"])
        self.assertEqual((a_st.action, a_st.subaction, a_st.session), ("clock", "status", "clk"))

        def _run_e2e(argv: list[str], expect_rc: int = 0) -> dict:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = phone_e2e.main(argv)
            self.assertEqual(rc, expect_rc, buf.getvalue())
            return json.loads(buf.getvalue())

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "app"
            (repo / ".agents" / "state").mkdir(parents=True)
            adb_calls: list[list[str]] = []

            def fake_call(self_phone, args, timeout=15, binary=False):
                adb_calls.append(list(args))
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return "34"
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Google"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "Pixel 8"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 420"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2400"
                if args[:2] == ["shell", "date"]:
                    return "12-15 13:00:00.000"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    return "topResumedActivity=ActivityRecord{1 u0 com.example.app/.MainActivity t1}"
                if args[:3] == ["shell", "am", "broadcast"]:
                    return "Broadcasting: Intent { ... }\nBroadcast completed: result=0"
                return ""

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=["SER12345"]),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
                mock.patch.object(
                    logcat_doctor,
                    "check_session_logcat",
                    return_value={"status": "PASS", "crash_count": 0, "anr_count": 0, "total_fatals": 0, "fatals": [], "warnings": [], "window": "12-15 13:00:00.000"},
                ),
            ):
                _run_e2e(["--repo", str(repo), "--session", "clk", "start"])

                # 2. Validation errors: missing flags, conflicting flags, invalid ISO calendar date
                _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "set"], expect_rc=1)
                _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "set", "--offset-days", "7", "--iso", "2027-02-08T04:00:00Z"], expect_rc=1)
                _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "set", "--iso", "2027-02-30T04:00:00Z"], expect_rc=1)

                # 3. clock set --offset-days 61 sends DEV_CLOCK_SET with --ei offset_days 61
                adb_calls.clear()
                res_off = _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "set", "--offset-days", "61"])
                self.assertEqual(res_off["status"], "APPLIED")
                self.assertEqual(res_off["virtual_clock"]["offset_days"], 61)
                self.assertIn(
                    ["shell", "am", "broadcast", "-a", "com.example.app.DEV_CLOCK_SET", "-p", "com.example.app", "--ei", "offset_days", "61"],
                    adb_calls,
                )

                # 4. clock status returns active virtual_clock from session.json
                st_on = _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "status"])
                self.assertTrue(st_on["active"])
                self.assertEqual(st_on["virtual_clock"]["offset_days"], 61)

                # 5. clock set --iso with --package override sends --es iso
                adb_calls.clear()
                res_iso = _run_e2e([
                    "--repo", str(repo), "--session", "clk", "clock", "set",
                    "--iso", "2027-02-08T04:00:00Z", "--package", "com.curafit.debug",
                ])
                self.assertEqual(res_iso["virtual_clock"]["iso"], "2027-02-08T04:00:00Z")
                self.assertIn(
                    ["shell", "am", "broadcast", "-a", "com.curafit.debug.DEV_CLOCK_SET", "-p", "com.curafit.debug", "--es", "iso", "2027-02-08T04:00:00Z"],
                    adb_calls,
                )

                # 6. clock reset sends DEV_CLOCK_RESET and clears virtual_clock
                adb_calls.clear()
                res_rst = _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "reset"])
                self.assertEqual(res_rst["status"], "RESET")
                self.assertIsNone(res_rst["virtual_clock"])
                self.assertIn(
                    ["shell", "am", "broadcast", "-a", "com.curafit.debug.DEV_CLOCK_RESET", "-p", "com.curafit.debug"],
                    adb_calls,
                )
                st_off = _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "status"])
                self.assertFalse(st_off["active"])
                self.assertIsNone(st_off["virtual_clock"])

                # 7. e2e finish auto-resets active virtual_clock when connected
                _run_e2e(["--repo", str(repo), "--session", "clk", "clock", "set", "--offset-days", "280"])
                adb_calls.clear()
                fin = _run_e2e(["--repo", str(repo), "--session", "clk", "finish", "--force"])
                self.assertEqual(fin["clock_reset"]["status"], "RESET")
                self.assertIn(
                    ["shell", "am", "broadcast", "-a", "com.example.app.DEV_CLOCK_RESET", "-p", "com.example.app"],
                    adb_calls,
                )
                sess_done = json.loads((repo / ".agents" / "state" / "e2e" / "clk" / "session.json").read_text(encoding="utf-8"))
                self.assertIsNone(sess_done["virtual_clock"])

                # 8. e2e finish with active virtual_clock is non-fatal when phone is disconnected
                _run_e2e(["--repo", str(repo), "--session", "clk2", "start"])
                _run_e2e(["--repo", str(repo), "--session", "clk2", "clock", "set", "--offset-days", "365"])

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=[]),
            ):
                fin_disc = _run_e2e(["--repo", str(repo), "--session", "clk2", "finish", "--force"])
                self.assertEqual(fin_disc["clock_reset"]["status"], "SKIPPED")

    def test_21_phone_e2e_compact_observe_montage_filters_and_profile_settle(self) -> None:
        import io
        from contextlib import redirect_stdout
        import _png_montage

        # 1. _ensure_utf8_streams reconfigures stdout/stderr safely
        reconf_calls: list[tuple[str, str]] = []

        class _StubStream:
            def reconfigure(self, *, encoding: str, errors: str) -> None:
                reconf_calls.append((encoding, errors))

        with (
            mock.patch.object(sys, "stdout", _StubStream()),
            mock.patch.object(sys, "stderr", _StubStream()),
        ):
            phone_e2e._ensure_utf8_streams()
        self.assertEqual(reconf_calls, [("utf-8", "replace"), ("utf-8", "replace")])

        def _run_e2e_raw(argv: list[str], expect_rc: int = 0) -> str:
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = phone_e2e.main(argv)
            self.assertEqual(rc, expect_rc, buf.getvalue())
            return buf.getvalue()

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = Path(tmp) / "app"
            (repo / ".agents" / "state").mkdir(parents=True)

            xml_home = (
                '<hierarchy rotation="0">'
                '<node index="0" text="" resource-id="com.example.app:id/spacer" class="android.view.View" '
                'package="com.example.app" content-desc="" clickable="false" enabled="true" focusable="false" '
                'scrollable="false" bounds="[0,0][1080,100]" />'
                '<node index="1" text="تسجيل الدخول" resource-id="com.example.app:id/btn_login" '
                'class="android.widget.Button" package="com.example.app" content-desc="" clickable="true" '
                'enabled="true" focusable="true" scrollable="false" bounds="[40,200][500,360]" />'
                '<node index="2" text="" resource-id="com.example.app:id/btn_settings" '
                'class="android.widget.ImageButton" package="com.example.app" content-desc="Settings" '
                'clickable="true" enabled="true" focusable="true" scrollable="false" bounds="[900,200][1040,340]" />'
                '</hierarchy>'
            )
            xml_splash = (
                '<hierarchy rotation="0">'
                '<node index="0" text="" resource-id="com.example.app:id/splash_root" class="android.view.View" '
                'package="com.example.app" content-desc="" clickable="false" enabled="true" focusable="false" '
                'scrollable="false" bounds="[0,0][1080,2400]" />'
                '</hierarchy>'
            )
            poll_state = {"fg_calls": 0, "mode": "home"}

            def fake_call(self_phone, args, timeout=15, binary=False):
                if args[:3] == ["shell", "getprop", "ro.build.version.sdk"]:
                    return "34"
                if args[:3] == ["shell", "getprop", "ro.product.manufacturer"]:
                    return "Google"
                if args[:3] == ["shell", "getprop", "ro.product.model"]:
                    return "Pixel 8"
                if args[:3] == ["shell", "wm", "density"]:
                    return "Physical density: 420"
                if args[:3] == ["shell", "wm", "size"]:
                    return "Physical size: 1080x2400"
                if args[:2] == ["shell", "date"]:
                    return "12-15 17:50:00.000"
                if args[:4] == ["shell", "cmd", "locale", "get-app-locales"]:
                    return "Locales for com.example.app for user 0 are []"
                if args[:4] == ["shell", "cmd", "uimode", "night"] and len(args) == 4:
                    return "Night mode: no"
                if args[:5] == ["shell", "settings", "get", "system", "font_scale"]:
                    return "1.0"
                if args[:5] == ["shell", "settings", "get", "secure", "high_text_contrast_enabled"]:
                    return "0"
                if args[:3] == ["shell", "dumpsys", "activity"]:
                    if poll_state["mode"] == "splash_then_home":
                        poll_state["fg_calls"] += 1
                        if poll_state["fg_calls"] == 1:
                            return "topResumedActivity=ActivityRecord{1 u0 com.example.app/.SplashActivity t1}"
                    return "topResumedActivity=ActivityRecord{1 u0 com.example.app/.MainActivity t1}"
                if args[:3] == ["exec-out", "uiautomator", "dump"]:
                    if poll_state["mode"] == "splash_then_home" and poll_state["fg_calls"] == 1:
                        return xml_splash
                    return xml_home
                return ""

            with (
                mock.patch.object(phone_e2e, "adb_executable", return_value="adb"),
                mock.patch.object(_repo_files, "matching_adb_serials", return_value=["SER12345"]),
                mock.patch.object(phone_e2e.Phone, "call", fake_call),
            ):
                _run_e2e_raw(["--repo", str(repo), "--session", "dx", "start"])

                # 2. observe --compact (concise UTF-8 text) & --compact --json
                txt_out = _run_e2e_raw(["--repo", str(repo), "--session", "dx", "observe", "--compact"])
                self.assertIn("foreground: com.example.app/.MainActivity", txt_out)
                self.assertIn("profile: default", txt_out)
                self.assertIn("a11y_warning_count: 0", txt_out)
                self.assertIn("[40,200,500,360] | click=True | text=تسجيل الدخول | desc=", txt_out)
                self.assertIn("[900,200,1040,340] | click=True | text= | desc=Settings", txt_out)
                self.assertNotIn("spacer", txt_out)
                self.assertNotIn("[0,0,1080,100]", txt_out)

                json_out = _run_e2e_raw(["--repo", str(repo), "--session", "dx", "observe", "--compact", "--json"])
                parsed = json.loads(json_out)
                self.assertEqual(
                    set(parsed.keys()),
                    {"foreground", "profile", "a11y_warning_count", "a11y_warnings", "elements"},
                )
                self.assertEqual(len(parsed["elements"]), 2)
                self.assertEqual(parsed["elements"][0]["text"], "تسجيل الدخول")

                # 3. montage --files, --exclude, --cols 4 --tile-width 425
                screens_dir = repo / ".agents" / "state" / "e2e" / "dx" / "screens"
                screens_dir.mkdir(parents=True, exist_ok=True)
                rgb = bytes([40, 80, 120]) * (425 * 900)
                for fname in ("0001-splash.png", "0002-ar.png", "0003-dark.png", "0004-font.png", "0005-en.png"):
                    _png_montage.write_png_rgb(screens_dir / fname, 425, 900, rgb)

                m_raw = _run_e2e_raw([
                    "--repo", str(repo), "--session", "dx", "montage",
                    "--files", "0005-en.png", "0002-ar.png", "0003-dark.png", "0004-font.png", "0001-splash.png",
                    "--exclude", "splash",
                    "--cols", "4",
                    "--tile-width", "425",
                ])
                m_res = json.loads(m_raw)
                self.assertEqual(m_res["status"], "CREATED")
                self.assertEqual(m_res["total_source_screenshots"], 4)
                sheet = m_res["montages"][0]
                self.assertEqual(sheet["tile_count"], 4)
                self.assertEqual(sheet["cols"], 4)
                self.assertEqual(sheet["rows"], 1)
                self.assertEqual(sheet["width"], 1750)
                tile_names = [Path(t["source"]).name for t in sheet["tiles"]]
                self.assertEqual(tile_names, ["0005-en.png", "0002-ar.png", "0003-dark.png", "0004-font.png"])

                # Invalid --cols rejected
                _run_e2e_raw(["--repo", str(repo), "--session", "dx", "montage", "--cols", "9"], expect_rc=1)

                # 4. profile set --settle-ms & --wait-stable
                _run_e2e_raw(["--repo", str(repo), "--session", "dx", "profile", "set", "--theme", "dark", "--settle-ms", "-1"], expect_rc=1)
                _run_e2e_raw(["--repo", str(repo), "--session", "dx", "profile", "set", "--theme", "dark", "--settle-ms", "20000"], expect_rc=1)

                sleeps: list[float] = []
                with mock.patch.object(phone_e2e.time, "sleep", side_effect=lambda s: sleeps.append(float(s))):
                    p_settle = json.loads(_run_e2e_raw([
                        "--repo", str(repo), "--session", "dx", "profile", "set",
                        "--theme", "dark", "--settle-ms", "1500",
                    ]))
                    self.assertEqual(p_settle["settle_ms"], 1500)
                    self.assertIn(1.5, sleeps)

                    poll_state["mode"] = "splash_then_home"
                    poll_state["fg_calls"] = 0
                    p_stable = json.loads(_run_e2e_raw([
                        "--repo", str(repo), "--session", "dx", "profile", "set",
                        "--font-scale", "1.5", "--wait-stable",
                    ]))
                    self.assertTrue(p_stable["stability"]["stabilized"])
                    self.assertGreaterEqual(p_stable["stability"]["polls"], 3)
                    self.assertEqual(p_stable["stability"]["foreground"], "com.example.app/.MainActivity")


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(GradleAndDeviceTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
