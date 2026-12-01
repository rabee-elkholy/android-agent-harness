"""Public CLI acceptance tests for external command contracts.

Verifies the exact CLI entrypoints that agents execute via subprocess.
Covers P0 regression cases P0-T1 through P0-T5:
- P0-T1: review_policy.py public CLI execution without NameError/traceback.
- P0-T2: run_gradle_task.py assembleDebug blocked when reviewers missing.
- P0-T3: run_gradle_task.py assembleDebug allowed when review evidence is valid.
- P0-T4: run_gradle_task.py assembleDebug fails closed on malformed/stale/incomplete reviews.
- P0-T5: CLI sanity for version, doctor, and change_classifier.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _vnext_common import atomic_write_json, canonical_sha256, utc_now  # noqa: E402
from evidence_store import EvidenceStore  # noqa: E402

KIT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(KIT))


def _copy_kit_tree(source: Path, destination: Path, **kwargs):
    # Concurrent interpreters atomically rename temporary bytecode files and
    # ephemeral state/cache locks in the shared kit checkout.
    # Fixture inputs are source assets, never the shared interpreter cache or runtime state.
    return shutil.copytree(
        source,
        destination,
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyc.*", "state", "cache", "*.lock", ".audit-lock"),
        **kwargs,
    )


class KitCopyIsolationSelftest(unittest.TestCase):
    def test_fixture_copy_excludes_mutable_python_cache_but_keeps_sources(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / 'source'
            cache = source / 'scripts/doctor/__pycache__'
            cache.mkdir(parents=True)
            (cache / 'engine.pyc.temporary').write_bytes(b'in-flight bytecode')
            (source / 'scripts/doctor/engine.py').write_text('value = 1\n')
            (source / 'legacy.pyc').write_bytes(b'compiled')
            audit_lock = source / 'state/.audit-lock'
            audit_lock.mkdir(parents=True)
            (audit_lock / '.write.lock').write_bytes(b'ephemeral')
            destination = Path(td) / 'copy'
            _copy_kit_tree(source, destination)
            self.assertTrue((destination / 'scripts/doctor/engine.py').is_file())
            self.assertFalse((destination / 'scripts/doctor/__pycache__').exists())
            self.assertFalse((destination / 'legacy.pyc').exists())
            self.assertFalse((destination / 'state').exists())


def run_git(repo: Path, *args: str) -> None:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed in {repo}:\n{proc.stderr}\n{proc.stdout}")


def _make_executable(path: Path) -> None:
    current = path.stat().st_mode
    path.chmod(current | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _setup_fake_gradlew(repo: Path) -> Path:
    sentinel = repo / ".gradle_was_executed"
    if sentinel.is_file():
        sentinel.unlink()

    # Unix wrapper
    unix_script = repo / "gradlew"
    unix_script.write_text(
        "#!/bin/sh\n"
        "echo executed > .gradle_was_executed\n"
        "mkdir -p app/build/outputs/apk/debug\n"
        "echo apk > app/build/outputs/apk/debug/app-debug.apk\n"
        "exit 0\n",
        encoding="utf-8",
    )
    _make_executable(unix_script)

    # Windows batch wrapper
    win_script = repo / "gradlew.bat"
    win_script.write_text(
        "@echo off\r\n"
        "echo executed > .gradle_was_executed\r\n"
        "if not exist app\\build\\outputs\\apk\\debug mkdir app\\build\\outputs\\apk\\debug\r\n"
        "echo apk > app\\build\\outputs\\apk\\debug\\app-debug.apk\r\n"
        "exit /b 0\r\n",
        encoding="utf-8",
    )
    return sentinel


class PublicCliSelftest(unittest.TestCase):
    _TEMPLATE_REPO: Path | None = None

    @classmethod
    def _ensure_template_repo(cls) -> Path:
        if cls._TEMPLATE_REPO is not None and cls._TEMPLATE_REPO.is_dir():
            return cls._TEMPLATE_REPO
        import atexit
        tpl = Path(tempfile.mkdtemp(prefix="public_cli_tpl_")).resolve()
        atexit.register(shutil.rmtree, tpl, True)
        run_git(tpl, "init", "-q")
        run_git(tpl, "config", "user.name", "Public CLI Test")
        run_git(tpl, "config", "user.email", "test@example.invalid")
        run_git(tpl, "config", "core.autocrlf", "false")
        run_git(tpl, "config", "maintenance.auto", "false")
        run_git(tpl, "config", "gc.auto", "0")
        (tpl / "app" / "src" / "main" / "kotlin" / "com" / "example").mkdir(parents=True, exist_ok=True)
        (tpl / "app" / "src" / "main" / "res" / "values").mkdir(parents=True, exist_ok=True)
        (tpl / "settings.gradle.kts").write_text('rootProject.name = "TestApp"\ninclude(":app")\n', encoding="utf-8")
        (tpl / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }\n', encoding="utf-8")
        (tpl / "app" / "src" / "main" / "res" / "values" / "strings.xml").write_text(
            '<resources>\n    <string name="app_name">TestApp</string>\n</resources>\n',
            encoding="utf-8",
        )
        (tpl / "app" / "src" / "main" / "kotlin" / "com" / "example" / "MainActivity.kt").write_text(
            "package com.example\n\nclass MainActivity\n",
            encoding="utf-8",
        )
        (tpl / "agents").mkdir(parents=True, exist_ok=True)
        (tpl / "agents" / "VERSION").write_text("1.0.48\n", encoding="utf-8")
        run_git(tpl, "add", ".")
        run_git(tpl, "commit", "-qm", "initial commit")
        from lifecycle import SCHEMA_VERSION, ARCHITECTURE_MAJOR, OWNERSHIP_RELATIVE, EXCLUDE_BEGIN, EXCLUDE_END
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "architecture_major": ARCHITECTURE_MAJOR,
            "harness_version": "1.0.48",
            "installed_at": utc_now(),
            "install_backup": None,
            "latest_backup": None,
            "managed_exclude_block": {"begin": EXCLUDE_BEGIN, "end": EXCLUDE_END},
            "entries": [],
        }
        manifest["ownership_sha256"] = canonical_sha256({k: v for k, v in manifest.items() if k != "ownership_sha256"})
        atomic_write_json(tpl / OWNERSHIP_RELATIVE, manifest)
        answers_path = tpl / ".harness-setup" / "answers.json"
        answers_path.parent.mkdir(parents=True, exist_ok=True)
        answers_path.write_text(json.dumps({"confirm_installation": True, "target_branch": "main"}), encoding="utf-8")
        kit_skills = KIT / "agents" / "skills"
        if kit_skills.is_dir():
            shutil.copytree(kit_skills, tpl / ".agents" / "skills", dirs_exist_ok=True)
        cls._TEMPLATE_REPO = tpl
        return tpl

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="public_cli_test_")
        self.repo = Path(self.temp_dir.name).resolve()
        shutil.copytree(PublicCliSelftest._ensure_template_repo(), self.repo, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.lock"))

        self.env = dict(os.environ)
        self.env["HARNESS_REPO"] = str(self.repo)
        self.env["PYTHONUNBUFFERED"] = "1"
        self.env["PYTHONIOENCODING"] = "utf-8"

    def tearDown(self) -> None:
        try:
            self.temp_dir.cleanup()
        except OSError:
            shutil.rmtree(self.temp_dir.name, ignore_errors=True)

    # -------------------------------------------------------------------------
    # P0-T1: review_policy.py public CLI
    # -------------------------------------------------------------------------

    def test_p0_t1_review_policy_public_cli_json(self) -> None:
        """P0-T1: python review_policy.py --repo <fixture> --json executes without traceback and yields valid policy JSON."""
        script = KIT / "agents" / "scripts" / "review_policy.py"
        self.assertTrue(script.is_file(), f"review_policy.py missing at {script}")

        # Modify a file to create a delivery change
        target_file = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "MainActivity.kt"
        target_file.write_text("package com.example\n\nclass MainActivity {\n    val greeting = \"hello\"\n}\n", encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, str(script), "--repo", str(self.repo), "--json"],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

        self.assertNotIn("NameError", proc.stderr, f"review_policy raised NameError: {proc.stderr}")
        self.assertNotIn("Traceback", proc.stderr, f"review_policy raised Traceback: {proc.stderr}")
        self.assertEqual(0, proc.returncode, f"review_policy failed with exit code {proc.returncode}:\n{proc.stderr}\n{proc.stdout}")

        # Machine-readable mode owns stdout: no progress prefixes are allowed.
        policy_data = json.loads(proc.stdout)

        self.assertIn("surfaces", policy_data)
        self.assertIn("gates", policy_data)
        self.assertIn("reviewers", policy_data)
        self.assertIn("policy_sha256", policy_data)
        self.assertIn(policy_data.get("status"), ("PASS", "USER_DECISION_REQUIRED", "BLOCKED"))

    def test_p0_t1_review_policy_public_cli_plain(self) -> None:
        """P0-T1 (b): Plain output mode for review_policy.py contains expected policy lines."""
        script = KIT / "agents" / "scripts" / "review_policy.py"

        # Modify a file to create a delivery change
        target_file = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "MainActivity.kt"
        target_file.write_text("package com.example\n\nclass MainActivity {\n    val title = \"hello\"\n}\n", encoding="utf-8")

        proc = subprocess.run(
            [sys.executable, str(script), "--repo", str(self.repo)],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc.returncode, f"Plain mode failed:\n{proc.stderr}\n{proc.stdout}")
        self.assertIn("POLICY_STATUS=", proc.stdout)
        self.assertIn("REVIEWERS=", proc.stdout)
        self.assertIn("GATES=", proc.stdout)

    # -------------------------------------------------------------------------
    # P0-T2: Assemble gate blocks when reviews missing
    # -------------------------------------------------------------------------

    def _setup_verifying_task(
        self,
        task_id: str = "task-001",
        reviewers: list[str] | None = None,
        snapshot: str = "snap1234567890abcdef1234567890abcdef",
        run_id: str = "run-001",
        change_set: str = "cs1234567890abcdef1234567890abcdef",
    ) -> tuple[Path, Path]:
        state_dir = self.repo / ".agents" / "state"
        task_dir = state_dir / "tasks" / task_id
        task_dir.mkdir(parents=True, exist_ok=True)

        if reviewers is None:
            reviewers = ["bug-test-reviewer-agent"]

        policy_obj = {
            "schema_version": 1,
            "status": "PASS",
            "reviewers": reviewers,
            "gates": ["preflight", "unit_tests", "assemble", "device"],
            "device_required": True,
            "classification_sha256": "fake_class_sha",
            "policy_sha256": "fake_pol_sha",
        }
        policy_path = task_dir / "policy.json"
        policy_path.write_text(json.dumps(policy_obj, indent=2), encoding="utf-8")

        # active-task.json
        (state_dir / "active-task.json").write_text(
            json.dumps({"schema_version": 1, "task_id": task_id}, indent=2),
            encoding="utf-8",
        )

        # plan.json with VERIFYING status
        plan_obj = {
            "schema_version": 1,
            "task_id": task_id,
            "status": "VERIFYING",
            "execution_nonce": "nonce123",
        }
        (task_dir / "plan.json").write_text(json.dumps(plan_obj, indent=2), encoding="utf-8")

        # current-run.json
        current_run_obj = {
            "schema_version": 1,
            "run_id": run_id,
            "snapshot": snapshot,
            "delivery_snapshot_sha256": snapshot,
            "change_set_sha256": change_set,
            "policy": str(policy_path),
        }
        (task_dir / "current-run.json").write_text(
            json.dumps(current_run_obj, indent=2),
            encoding="utf-8",
        )

        return state_dir, policy_path

    def test_p0_t2_reviewer_gate_blocks_assemble_when_reviews_missing(self) -> None:
        """P0-T2: Assemble gate fails closed and does not run Gradle when required reviews are missing."""
        sentinel = _setup_fake_gradlew(self.repo)
        self._setup_verifying_task(task_id="assemble-block-test", reviewers=["bug-test-reviewer-agent"])

        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

        self.assertNotEqual(0, proc.returncode, "Assemble must not exit 0 when reviews missing")
        self.assertFalse(sentinel.exists(), "Gradle wrapper must not execute when reviews missing")
        combined = proc.stdout + proc.stderr
        self.assertIn("Pipeline order violation", combined)

    # -------------------------------------------------------------------------
    # P0-T3: Assemble gate allows assemble after valid reviews
    # -------------------------------------------------------------------------

    def test_p0_t3_reviewer_gate_allows_assemble_after_valid_review(self) -> None:
        """P0-T3: Assemble gate allows Gradle execution when valid review evidence is present."""
        sentinel = _setup_fake_gradlew(self.repo)
        snapshot = "snap1234567890abcdef1234567890abcdef"
        run_id = "run-001"
        change_set = "cs1234567890abcdef1234567890abcdef"
        state_dir, _ = self._setup_verifying_task(
            task_id="assemble-pass-test",
            reviewers=["bug-test-reviewer-agent"],
            snapshot=snapshot,
            run_id=run_id,
            change_set=change_set,
        )

        # Write authentic review evidence using EvidenceStore
        store = EvidenceStore(state_dir)
        store.write(
            snapshot=snapshot,
            run_id=run_id,
            name="reviews",
            producer="review_orchestrator",
            harness_version="1.0.48",
            change_set=change_set,
            status="PASS",
            evidence={
                "reviewers": ["bug-test-reviewer-agent"],
                "blocking_findings": [],
                "reports": [{"reviewer": "bug-test-reviewer-agent", "status": "PASS"}],
            },
        )

        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

        self.assertEqual(0, proc.returncode, f"Assemble failed unexpectedly:\n{proc.stdout}\n{proc.stderr}")
        self.assertTrue(sentinel.exists(), "Gradle wrapper should have executed and created sentinel")

    # -------------------------------------------------------------------------
    # P0-T4: Malformed/stale/incomplete review evidence fails closed
    # -------------------------------------------------------------------------

    def test_p0_t4_incomplete_reviewer_coverage_fails_closed(self) -> None:
        """P0-T4 (a): Incomplete reviewer coverage blocks assemble and does not run Gradle."""
        sentinel = _setup_fake_gradlew(self.repo)
        snapshot = "snap1234567890abcdef1234567890abcdef"
        run_id = "run-002"
        change_set = "cs1234567890abcdef1234567890abcdef"
        state_dir, _ = self._setup_verifying_task(
            task_id="incomplete-rev-test",
            reviewers=["bug-test-reviewer-agent", "security-perf-reviewer-agent"],
            snapshot=snapshot,
            run_id=run_id,
            change_set=change_set,
        )

        # Only one reviewer covered
        store = EvidenceStore(state_dir)
        store.write(
            snapshot=snapshot,
            run_id=run_id,
            name="reviews",
            producer="review_orchestrator",
            harness_version="1.0.48",
            change_set=change_set,
            status="PASS",
            evidence={
                "reviewers": ["bug-test-reviewer-agent"],
                "blocking_findings": [],
            },
        )

        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

        self.assertNotEqual(0, proc.returncode)
        self.assertFalse(sentinel.exists(), "Gradle must not execute when reviewer coverage is incomplete")
        self.assertIn("Incomplete reviewer coverage", proc.stdout + proc.stderr)

    def test_p0_t4_blocking_findings_fail_closed(self) -> None:
        """P0-T4 (b): Reviews with blocking findings fail closed and block assemble."""
        sentinel = _setup_fake_gradlew(self.repo)
        snapshot = "snap1234567890abcdef1234567890abcdef"
        run_id = "run-003"
        change_set = "cs1234567890abcdef1234567890abcdef"
        state_dir, _ = self._setup_verifying_task(
            task_id="blocking-find-test",
            reviewers=["bug-test-reviewer-agent"],
            snapshot=snapshot,
            run_id=run_id,
            change_set=change_set,
        )

        store = EvidenceStore(state_dir)
        store.write(
            snapshot=snapshot,
            run_id=run_id,
            name="reviews",
            producer="review_orchestrator",
            harness_version="1.0.48",
            change_set=change_set,
            status="PASS",
            evidence={
                "reviewers": ["bug-test-reviewer-agent"],
                "blocking_findings": [{"reviewer": "bug-test-reviewer-agent", "finding": "NPE in profile"}],
            },
        )

        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

        self.assertNotEqual(0, proc.returncode)
        self.assertFalse(sentinel.exists(), "Gradle must not execute when reviews contain blocking findings")
        self.assertIn("blocking findings", proc.stdout + proc.stderr)

    def test_p0_t4_malformed_evidence_file_fails_closed(self) -> None:
        """P0-T4 (c): Corrupted reviews evidence fails closed."""
        sentinel = _setup_fake_gradlew(self.repo)
        snapshot = "snap1234567890abcdef1234567890abcdef"
        run_id = "run-004"
        change_set = "cs1234567890abcdef1234567890abcdef"
        state_dir, _ = self._setup_verifying_task(
            task_id="corrupt-ev-test",
            reviewers=["bug-test-reviewer-agent"],
            snapshot=snapshot,
            run_id=run_id,
            change_set=change_set,
        )

        rev_file = state_dir / "runs" / snapshot / run_id / "reviews.json"
        rev_file.parent.mkdir(parents=True, exist_ok=True)
        rev_file.write_text("{ corrupt json !! }", encoding="utf-8")

        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )

        self.assertNotEqual(0, proc.returncode)
        self.assertFalse(sentinel.exists(), "Gradle must not execute when reviews evidence is corrupt")

    # -------------------------------------------------------------------------
    # Non-verifying or no active task cases
    # -------------------------------------------------------------------------

    def test_assemble_blocked_when_no_active_task(self) -> None:
        """Assemble is a mutation and requires an approved active task."""
        sentinel = _setup_fake_gradlew(self.repo)
        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertFalse(sentinel.exists(), "Gradle must not run when no active task exists")
        self.assertIn("NO_ACTIVE_TASK", proc.stdout + proc.stderr)

    def test_assemble_allowed_when_task_in_implementing_status(self) -> None:
        """Assemble runs when task is IMPLEMENTING, not yet in VERIFYING."""
        sentinel = _setup_fake_gradlew(self.repo)
        state_dir = self.repo / ".agents" / "state"
        task_dir = state_dir / "tasks" / "impl-task"
        task_dir.mkdir(parents=True, exist_ok=True)

        (state_dir / "active-task.json").write_text(json.dumps({"task_id": "impl-task"}), encoding="utf-8")
        (task_dir / "plan.json").write_text(json.dumps({"task_id": "impl-task", "status": "IMPLEMENTING"}), encoding="utf-8")

        script = KIT / "agents" / "scripts" / "run_gradle_task.py"
        proc = subprocess.run(
            [sys.executable, str(script), ":app:assembleDebug"],
            cwd=str(self.repo),
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc.returncode)
        self.assertTrue(sentinel.exists(), "Gradle must run when task is in IMPLEMENTING status")

    # -------------------------------------------------------------------------
    # P0-T5: Public CLI dispatch sanity
    # -------------------------------------------------------------------------

    def test_p0_t5_public_cli_sanity(self) -> None:
        """P0-T5: harness_cli.py version, doctor --json, and change_classifier execute cleanly."""
        harness_cli = KIT / "harness_cli.py"
        classifier = KIT / "agents" / "scripts" / "change_classifier.py"

        # version
        proc_ver = subprocess.run(
            [sys.executable, str(harness_cli), "version"],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc_ver.returncode)
        self.assertTrue(len(proc_ver.stdout.strip()) > 0)

        # doctor --json
        proc_doc = subprocess.run(
            [sys.executable, str(harness_cli), "doctor", "--json"],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertIn(proc_doc.returncode, (0, 1, 2))
        raw_doc = proc_doc.stdout.strip()
        start = raw_doc.find("{")
        self.assertNotEqual(-1, start, f"No JSON found in doctor output:\nstdout: {proc_doc.stdout}\nstderr: {proc_doc.stderr}")
        doc_json = json.loads(raw_doc[start:])
        self.assertIn("checks", doc_json)

        # change_classifier --json
        proc_class = subprocess.run(
            [sys.executable, str(classifier), "--repo", str(self.repo), "--json"],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc_class.returncode)
        class_json = json.loads(proc_class.stdout)
        self.assertIn("surfaces", class_json)

    def test_task_context_public_cli_json(self) -> None:
        """The public task-context command returns bounded, read-only JSON."""
        harness_cli = KIT / "harness_cli.py"
        (self.repo / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
        target = "app/src/main/kotlin/com/example/MainActivity.kt"
        cache = self.repo / ".agents" / "cache" / "project-graph.json"
        before = cache.read_bytes() if cache.is_file() else None
        proc = subprocess.run(
            [
                sys.executable,
                str(harness_cli),
                "task-context",
                "--repo",
                str(self.repo),
                "--kit",
                str(KIT),
                "--file",
                target,
                "--json",
            ],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc.returncode, f"{proc.stderr}\n{proc.stdout}")
        payload = json.loads(proc.stdout)
        self.assertEqual("RESOLVED", payload["status"])
        self.assertEqual(target, payload["target"]["path"])
        after = cache.read_bytes() if cache.is_file() else None
        self.assertEqual(before, after, "task-context must not write the persistent graph cache")


class PhaseBLeanWorkflowSelftest(unittest.TestCase):
    """Phase B acceptance tests: Risk lanes, proportional device, adaptive graph, multi-phase threshold."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="phase_b_test_")
        self.repo = Path(self.temp_dir.name).resolve()
        run_git(self.repo, "init", "-q")
        run_git(self.repo, "config", "user.name", "Phase B Test")
        run_git(self.repo, "config", "user.email", "phaseb@example.invalid")
        run_git(self.repo, "config", "core.autocrlf", "false")
        (self.repo / "settings.gradle.kts").write_text('rootProject.name = "PhaseBTest"\n', encoding="utf-8")
        _setup_fake_gradlew(self.repo)
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial commit")

        self.skills_root = KIT / "agents" / "skills"
        self.env = {**os.environ, "HARNESS_REPO": str(self.repo)}

    def tearDown(self) -> None:
        try:
            self.temp_dir.cleanup()
        except OSError:
            shutil.rmtree(self.temp_dir.name, ignore_errors=True)

    def test_p1_b1_b2_risk_lanes_and_proportional_device(self) -> None:
        """P1-B1 & B2: Proportional risk lanes (MICRO/STANDARD/CRITICAL) and UI verification classes."""
        import review_policy

        # Case 1: Compose padding-only (VISUAL_MICRO)
        cls_pad = {
            "surfaces": ["COMPOSE_UI"],
            "severity": "LOW",
            "changed_files": 1,
            "changed_lines": 5,
            "has_delete_or_rename": False,
        }
        pol_pad = review_policy.decide(cls_pad, self.skills_root, project_kind="application")
        self.assertEqual("MICRO", pol_pad["risk_lane"])
        self.assertEqual("VISUAL_MICRO", pol_pad["ui_verification_class"])
        self.assertFalse(pol_pad["device_required"])
        self.assertEqual([], pol_pad["reviewers"])
        self.assertNotIn("unit_tests", pol_pad["gates"])
        self.assertNotIn("device", pol_pad["gates"])

        # Case 2: Drawable-only (VISUAL_MICRO)
        cls_draw = {
            "surfaces": ["RESOURCE_UI"],
            "severity": "LOW",
            "changed_files": 1,
            "changed_lines": 12,
            "has_delete_or_rename": False,
        }
        pol_draw = review_policy.decide(cls_draw, self.skills_root, project_kind="application")
        self.assertEqual("MICRO", pol_draw["risk_lane"])
        self.assertEqual("VISUAL_MICRO", pol_draw["ui_verification_class"])
        self.assertFalse(pol_draw["device_required"])
        self.assertEqual([], pol_draw["reviewers"])

        # Case 3: Compose click invoking ViewModel (UI_BEHAVIOR -> STANDARD)
        cls_click = {
            "surfaces": ["COMPOSE_UI", "BUSINESS_LOGIC"],
            "severity": "MEDIUM",
            "changed_files": 2,
            "changed_lines": 25,
            "has_delete_or_rename": False,
        }
        pol_click = review_policy.decide(cls_click, self.skills_root, project_kind="application")
        self.assertEqual("STANDARD", pol_click["risk_lane"])
        self.assertEqual("UI_BEHAVIOR", pol_click["ui_verification_class"])
        self.assertTrue(pol_click["device_required"])
        self.assertEqual(["bug-test-reviewer-agent"], pol_click["reviewers"])
        from unittest import mock as _mock
        with _mock.patch.dict(os.environ, {"HARNESS_REVIEW_PROFILE": "standard"}):
            pol_click_std = review_policy.decide(cls_click, self.skills_root, project_kind="application")
            self.assertEqual(["arch-regression-reviewer-agent", "bug-test-reviewer-agent"], pol_click_std["reviewers"])
        self.assertNotIn("security-perf-reviewer-agent", pol_click["reviewers"])
        self.assertIn("unit_tests", pol_click["gates"])
        self.assertIn("device", pol_click["gates"])

        # Case 4: Navigation route behavior (UI_BEHAVIOR)
        cls_nav = {
            "surfaces": ["NAVIGATION"],
            "severity": "MEDIUM",
            "changed_files": 1,
            "changed_lines": 15,
            "has_delete_or_rename": False,
        }
        pol_nav = review_policy.decide(cls_nav, self.skills_root, project_kind="application")
        self.assertEqual("STANDARD", pol_nav["risk_lane"])
        self.assertEqual("UI_BEHAVIOR", pol_nav["ui_verification_class"])
        self.assertTrue(pol_nav["device_required"])
        self.assertIn("bug-test-reviewer-agent", pol_nav["reviewers"])
        self.assertNotIn("security-perf-reviewer-agent", pol_nav["reviewers"])

        # Case 5: Foreground service (DEVICE_BEHAVIOR)
        cls_fg = {
            "surfaces": ["DEVICE_API"],
            "severity": "MEDIUM",
            "changed_files": 1,
            "changed_lines": 20,
            "has_delete_or_rename": False,
        }
        pol_fg = review_policy.decide(cls_fg, self.skills_root, project_kind="application")
        self.assertEqual("DEVICE_BEHAVIOR", pol_fg["ui_verification_class"])
        self.assertTrue(pol_fg["device_required"])

        # Case 6: Billing / Auth (DEVICE_BEHAVIOR -> CRITICAL)
        cls_bill = {
            "surfaces": ["BILLING"],
            "severity": "CRITICAL",
            "changed_files": 1,
            "changed_lines": 30,
            "has_delete_or_rename": False,
        }
        pol_bill = review_policy.decide(cls_bill, self.skills_root, project_kind="application")
        self.assertEqual("CRITICAL", pol_bill["risk_lane"])
        self.assertEqual("DEVICE_BEHAVIOR", pol_bill["ui_verification_class"])
        self.assertTrue(pol_bill["device_required"])
        self.assertEqual(3, len(pol_bill["reviewers"]))

        # Case 7: Pure business logic (NONE)
        cls_logic = {
            "surfaces": ["BUSINESS_LOGIC"],
            "severity": "MEDIUM",
            "changed_files": 1,
            "changed_lines": 15,
            "has_delete_or_rename": False,
        }
        pol_logic = review_policy.decide(cls_logic, self.skills_root, project_kind="application")
        self.assertEqual("STANDARD", pol_logic["risk_lane"])
        self.assertEqual("NONE", pol_logic["ui_verification_class"])
        self.assertFalse(pol_logic["device_required"])

        # Case 8: Architectural planning depth routes arch-regression-reviewer-agent without redundant 4th spec reviewer
        pol_arch = review_policy.decide(
            cls_click, self.skills_root, project_kind="application",
            plan={"planning_depth": "ARCHITECTURAL"}
        )
        self.assertIn("arch-regression-reviewer-agent", pol_arch["reviewers"])
        self.assertNotIn("spec-compliance-agent", pol_arch["reviewers"])

    def test_p1_b2_cli_policy_output_fields(self) -> None:
        """P1-B2 (b): Public CLI returns RISK_LANE and UI_VERIFICATION_CLASS in plain text and JSON."""
        rev_policy = KIT / "agents" / "scripts" / "review_policy.py"

        # JSON mode
        proc_json = subprocess.run(
            [sys.executable, str(rev_policy), "--repo", str(self.repo), "--json"],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc_json.returncode, proc_json.stderr)
        data = json.loads(proc_json.stdout)
        self.assertIn("risk_lane", data)
        self.assertIn("ui_verification_class", data)

        # Plain text mode
        proc_plain = subprocess.run(
            [sys.executable, str(rev_policy), "--repo", str(self.repo)],
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc_plain.returncode, proc_plain.stderr)
        self.assertIn("RISK_LANE=", proc_plain.stdout)
        self.assertIn("UI_VERIFICATION_CLASS=", proc_plain.stdout)

    def test_p1_b3_adaptive_project_graph(self) -> None:
        """P1-B3: pre_tool_safety enforces Graph-first discovery; search before discovery receipt is denied."""
        safety_script = KIT / "agents" / "scripts" / "pre_tool_safety.py"

        def _invoke_hook(tool_name: str, tool_args: dict) -> dict:
            payload = json.dumps({"toolName": tool_name, "toolArgs": tool_args})
            proc = subprocess.run(
                [sys.executable, str(safety_script)],
                input=payload,
                capture_output=True,
                text=True,
                env=self.env,
                check=False,
            )
            self.assertEqual(0, proc.returncode, proc.stderr)
            return json.loads(proc.stdout.strip())

        # 1. Unanchored search before discovery receipt -> denied (DISCOVERY_ANCHOR_REQUIRED)
        res1 = _invoke_hook("find_by_name", {"SearchDirectory": ".", "Pattern": "ProfileViewModel.kt"})
        self.assertEqual("deny", res1["decision"])
        self.assertIn("DISCOVERY_ANCHOR_REQUIRED", res1["reason"])

        # 2. Directory search before discovery receipt -> denied (DISCOVERY_ANCHOR_REQUIRED)
        res2 = _invoke_hook("grep_search", {"SearchPath": "app/src/main/kotlin/feature/profile", "Query": "validateAge"})
        self.assertEqual("deny", res2["decision"])
        self.assertIn("DISCOVERY_ANCHOR_REQUIRED", res2["reason"])

        # 3. Unanchored repository-wide grep without graph -> denied (DISCOVERY_ANCHOR_REQUIRED)
        res3 = _invoke_hook("grep_search", {"SearchPath": ".", "Query": "validateAge"})
        self.assertEqual("deny", res3["decision"])
        self.assertIn("DISCOVERY_ANCHOR_REQUIRED", res3["reason"])

        # 4. Now record a valid discovery receipt for feature profile
        prof_file = self.repo / "app" / "src" / "main" / "kotlin" / "feature" / "profile" / "ProfileViewModel.kt"
        prof_file.parent.mkdir(parents=True, exist_ok=True)
        prof_file.write_text("package feature.profile\nclass ProfileViewModel\n", encoding="utf-8")

        from discovery_receipt import create_discovery_receipt, save_discovery_receipt
        receipt = create_discovery_receipt(
            mode="FEATURE_GRAPH",
            query_kind="feature",
            query_value="profile",
            graph_fingerprint="fp123",
            resolved_modules=[":app"],
            resolved_paths=["app/src/main/kotlin/feature/profile/ProfileViewModel.kt"],
            resolved_symbols=["ProfileViewModel"],
            allowed_search_roots=["app/src/main/kotlin/feature/profile"],
            created_at="2026-09-21T00:00:00Z",
        )
        save_discovery_receipt(self.repo, receipt)

        # 5. Search inside discovered scope -> allowed
        res4 = _invoke_hook("grep_search", {"SearchPath": "app/src/main/kotlin/feature/profile", "Query": "validateAge"})
        self.assertEqual("allow", res4["decision"])

        # 6. Search across in-repo paths after discovery anchor -> allowed; outside repo -> denied
        res5 = _invoke_hook("grep_search", {"SearchPath": "app/src/main/kotlin/feature/payments", "Query": "processPayment"})
        self.assertEqual("allow", res5["decision"])
        res_out = _invoke_hook("grep_search", {"SearchPath": "../outside", "Query": "processPayment"})
        self.assertEqual("deny", res_out["decision"])

    def test_p1_b4_multi_phase_threshold(self) -> None:
        """P1-B4: Clean Architecture multi-file features stay single-phase; multi-module/migration requires phases."""
        import workflow
        from _vnext_common import ValidationError

        # 1. Normal Clean Architecture feature (5 files in single module) -> Single phase allowed
        clean_arch_files = [
            "app/src/main/kotlin/com/example/ui/ProfileScreen.kt",
            "app/src/main/kotlin/com/example/presentation/ProfileViewModel.kt",
            "app/src/main/kotlin/com/example/domain/GetProfileUseCase.kt",
            "app/src/main/kotlin/com/example/domain/ProfileRepository.kt",
            "app/src/main/kotlin/com/example/data/ProfileRepositoryImpl.kt",
        ]
        args_clean = argparse.Namespace(
            repo=str(self.repo),
            task_id="task-clean-arch",
            outcome="Add profile screen and repository",
            kind="FEATURE",
            planning_depth="BOUNDED",
            expected_surfaces="COMPOSE_UI,BUSINESS_LOGIC",
            expected_modules="app",
            architecture_intent="EXISTING_CHANGE",
            architecture_target_scope="",
            architecture_target_family=None,
            expected_files=",".join(clean_arch_files),
            phases=None,
            force=False,
        )
        # Should NOT raise PHASE_PLAN_REQUIRED
        workflow.draft(args_clean)
        workflow.cancel(argparse.Namespace(repo=str(self.repo), task_id="task-clean-arch"))

        # 2. Multi-module feature without phases -> raises PHASE_PLAN_REQUIRED
        multi_module_files = [
            "app/src/main/kotlin/com/example/ui/HomeScreen.kt",
            "core/data/src/main/kotlin/com/example/data/HomeRepository.kt",
        ]
        args_multi = argparse.Namespace(
            repo=str(self.repo),
            task_id="task-multi-module",
            outcome="Add home cross-module feature",
            kind="FEATURE",
            planning_depth="BOUNDED",
            expected_surfaces="COMPOSE_UI,BUSINESS_LOGIC",
            expected_modules="app,core:data",
            architecture_intent="EXISTING_CHANGE",
            architecture_target_scope="",
            architecture_target_family=None,
            expected_files=",".join(multi_module_files),
            phases=None,
            force=False,
        )
        with self.assertRaises(ValidationError) as ctx_multi:
            workflow.draft(args_multi)
        self.assertIn("PHASE_PLAN_REQUIRED", str(ctx_multi.exception))

        # 3. Architectural migration without phases -> raises PHASE_PLAN_REQUIRED
        args_mig = argparse.Namespace(
            repo=str(self.repo),
            task_id="task-arch-mig",
            outcome="Migrate storage layer",
            kind="FEATURE",
            planning_depth="ARCHITECTURAL",
            expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app",
            architecture_intent="MIGRATION",
            architecture_target_scope="app",
            architecture_target_family=None,
            expected_files="app/src/main/kotlin/com/example/Store.kt",
            phases=None,
            force=False,
        )
        with self.assertRaises(ValidationError) as ctx_mig:
            workflow.draft(args_mig)
        self.assertIn("PHASE_PLAN_REQUIRED", str(ctx_mig.exception))

        # 4. Large implementation (> 8 files) without phases -> raises PHASE_PLAN_REQUIRED
        large_files = [f"app/src/main/kotlin/com/example/F{i}.kt" for i in range(10)]
        args_large = argparse.Namespace(
            repo=str(self.repo),
            task_id="task-large-impl",
            outcome="Massive refactor",
            kind="FEATURE",
            planning_depth="BOUNDED",
            expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app",
            architecture_intent="EXISTING_CHANGE",
            architecture_target_scope="",
            architecture_target_family=None,
            expected_files=",".join(large_files),
            phases=None,
            force=False,
        )
        with self.assertRaises(ValidationError) as ctx_large:
            workflow.draft(args_large)
        self.assertIn("PHASE_PLAN_REQUIRED", str(ctx_large.exception))


class PhaseCSensitiveDependencySelftest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="phase_c_dep_")
        self.repo = Path(self.temp_dir.name).resolve()

        run_git(self.repo, "init", "-q")
        run_git(self.repo, "config", "user.name", "Phase C Test")
        run_git(self.repo, "config", "user.email", "test@example.invalid")
        run_git(self.repo, "config", "core.autocrlf", "false")

        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example").mkdir(parents=True, exist_ok=True)
        # Create base files
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "BillingRepository.kt").write_text(
            "package com.example\n\nclass BillingRepository\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "UserRepository.kt").write_text(
            "package com.example\n\nclass UserRepository\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "AuthFacade.kt").write_text(
            "package com.example\n\nclass AuthFacade\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "CryptoWrapper.kt").write_text(
            "package com.example\n\nclass CryptoWrapper\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "AppModule.kt").write_text(
            "package com.example\n\nclass AppModule {\n    fun provideBilling(): BillingRepository = BillingRepository()\n}\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "OrderViewModel.kt").write_text(
            "package com.example\n\nclass OrderViewModel(\n    private val billingRepository: BillingRepository,\n) {\n    fun submitOrder() {}\n}\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "ProfileViewModel.kt").write_text(
            "package com.example\n\nclass ProfileViewModel(\n    private val userRepository: UserRepository,\n) {\n    fun loadUser() {}\n}\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "AccountViewModel.kt").write_text(
            "package com.example\n\nclass AccountViewModel(\n    private val authFacade: AuthFacade,\n) {\n    fun performAction() {}\n}\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "SecureStoreViewModel.kt").write_text(
            "package com.example\n\nclass SecureStoreViewModel(\n    private val crypto: CryptoWrapper,\n) {\n    fun save() {}\n}\n",
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "HomeScreen.kt").write_text(
            "package com.example\n\nclass HomeScreen\n",
            encoding="utf-8",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial commit")

    def tearDown(self) -> None:
        try:
            self.temp_dir.cleanup()
        except OSError:
            shutil.rmtree(self.temp_dir.name, ignore_errors=True)

    def test_direct_billing_keyword_change(self) -> None:
        """Scenario 1: Direct billing keyword change produces BILLING with HIGH confidence."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "BillingRepository.kt"
        target.write_text("package com.example\n\nclass BillingRepository {\n    fun purchaseSubscription() {}\n}\n", encoding="utf-8")
        result = classify(self.repo)
        self.assertIn("BILLING", result["surfaces"])
        self.assertEqual(result["confidence"], "HIGH")

    def test_unchanged_injected_billing_dependency_does_not_propagate(self) -> None:
        """Scenario 2: Unrelated body edits do not inherit an unchanged BillingRepository dependency."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "OrderViewModel.kt"
        target.write_text(
            "package com.example\n\nclass OrderViewModel(\n    private val billingRepository: BillingRepository,\n) {\n    fun submitOrder() {\n        val count = 1 + 1\n    }\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("BILLING", result["surfaces"])

    def test_generic_dependency_no_billing(self) -> None:
        """Scenario 3: Generic repository (UserRepository) without sensitive keywords does NOT trigger BILLING."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "ProfileViewModel.kt"
        target.write_text(
            "package com.example\n\nclass ProfileViewModel(\n    private val userRepository: UserRepository,\n) {\n    fun loadUser() {\n        val flag = true\n    }\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("BILLING", result["surfaces"])

    def test_author_repository_does_not_false_positive_as_auth(self) -> None:
        """The common Author prefix must not be mistaken for an Auth dependency."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "BookViewModel.kt"
        target.write_text(
            "package com.example\n\nclass BookViewModel(private val authors: AuthorRepository) {\n    fun refresh() = Unit\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("AUTH", result["surfaces"])

    def test_app_module_not_propagating_as_universal_hub(self) -> None:
        """Scenario 4: AppModule references Billing globally; changing unrelated UI does not become BILLING."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "HomeScreen.kt"
        target.write_text(
            "package com.example\n\nclass HomeScreen {\n    val title = \"Home\"\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("BILLING", result["surfaces"])

    def test_unchanged_injected_auth_dependency_does_not_propagate(self) -> None:
        """Scenario 5: Unrelated body edits do not inherit an unchanged AuthFacade dependency."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "AccountViewModel.kt"
        target.write_text(
            "package com.example\n\nclass AccountViewModel(\n    private val authFacade: AuthFacade,\n) {\n    fun performAction() {\n        val step = 1\n    }\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("AUTH", result["surfaces"])

    def test_unchanged_injected_crypto_dependency_does_not_propagate(self) -> None:
        """Scenario 6: Unrelated body edits do not inherit an unchanged CryptoWrapper dependency."""
        from change_classifier import classify
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "SecureStoreViewModel.kt"
        target.write_text(
            "package com.example\n\nclass SecureStoreViewModel(\n    private val crypto: CryptoWrapper,\n) {\n    fun save() {\n        val cached = 42\n    }\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("CRYPTO", result["surfaces"])

    def test_builtin_property_type_does_not_resolve_to_an_extension_file(self) -> None:
        """Round 5: a String property resolved to extensions/String.kt (MessageDigest) and became CRYPTO."""
        from change_classifier import classify
        ext = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "extensions" / "String.kt"
        ext.parent.mkdir(parents=True, exist_ok=True)
        ext.write_text(
            "package com.example.extensions\n\nimport java.security.MessageDigest\n\n"
            "fun String.sha1(): String = MessageDigest.getInstance(\"SHA-1\").digest(toByteArray()).toString()\n",
            encoding="utf-8",
        )
        run_git(self.repo, "add", "-A")
        run_git(self.repo, "commit", "-q", "-m", "extensions")
        target = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "Bookmark.kt"
        target.write_text("package com.example\n\ndata class Bookmark(\n    var colorTag: String? = null,\n)\n", encoding="utf-8")
        result = classify(self.repo)
        self.assertNotIn("CRYPTO", result["surfaces"])

    def test_is_login_getter_and_shared_onboarding_viewmodel_do_not_false_positive_as_auth(self) -> None:
        """Boolean login-state getters (isLogin/isLoginLive) and navigation helpers in shared ViewModels/Fragments do not trigger AUTH."""
        from change_classifier import classify
        vm = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "OnboardingViewModel.kt"
        frag = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "ApplicationGoalFragment.kt"
        vm.write_text(
            "package com.example\n\nclass OnboardingViewModel {\n    var painAreas: List<String> = emptyList()\n    fun isLogin(): Boolean = true\n    fun isLoginLive(): Boolean = true\n}\n",
            encoding="utf-8",
        )
        frag.write_text(
            "package com.example\n\nclass ApplicationGoalFragment {\n    private lateinit var viewModel: OnboardingViewModel\n    private fun nextScreenLoginAndNavigation() {}\n}\n",
            encoding="utf-8",
        )
        run_git(self.repo, "add", "-A")
        run_git(self.repo, "commit", "-q", "-m", "onboarding baseline")
        vm.write_text(
            "package com.example\n\nclass OnboardingViewModel {\n    var painAreas: List<String> = listOf(\"back\")\n    fun isLogin(): Boolean = true\n    fun isLoginLive(): Boolean = true\n}\n",
            encoding="utf-8",
        )
        frag.write_text(
            "package com.example\n\nclass ApplicationGoalFragment {\n    private lateinit var viewModel: OnboardingViewModel\n    fun bindGoal() { viewModel.painAreas = listOf(\"knee\") }\n    private fun nextScreenLoginAndNavigation() {}\n}\n",
            encoding="utf-8",
        )
        result = classify(self.repo)
        self.assertNotIn("AUTH", result["surfaces"])


class PhaseDRepairSelftest(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="phase_d_repair_")
        self.repo = Path(self.temp_dir.name).resolve()

        run_git(self.repo, "init", "-q")
        run_git(self.repo, "config", "user.name", "Repair Test")
        run_git(self.repo, "config", "user.email", "test@example.invalid")
        run_git(self.repo, "config", "core.autocrlf", "false")

        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example").mkdir(parents=True, exist_ok=True)
        (self.repo / "app" / "src" / "main" / "res" / "values").mkdir(parents=True, exist_ok=True)
        (self.repo / "settings.gradle.kts").write_text('rootProject.name = "TestApp"\ninclude(":app")\n', encoding="utf-8")
        (self.repo / "app" / "build.gradle.kts").write_text('plugins { id("com.android.application") }\n', encoding="utf-8")
        (self.repo / "app" / "src" / "main" / "res" / "values" / "strings.xml").write_text(
            '<resources>\n    <string name="app_name">TestApp</string>\n</resources>\n',
            encoding="utf-8",
        )
        (self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "MainActivity.kt").write_text(
            "package com.example\n\nclass MainActivity\n",
            encoding="utf-8",
        )
        _setup_fake_gradlew(self.repo)

        kit_version = (KIT / "agents" / "VERSION").read_text(encoding="utf-8").strip()
        (self.repo / ".agents").mkdir(parents=True, exist_ok=True)
        (self.repo / ".agents" / "VERSION").write_text(f"{kit_version}\n", encoding="utf-8")

        _copy_kit_tree(KIT / "agents", self.repo / ".agents", dirs_exist_ok=True)
        # Runtime state in a raw kit checkout is not installable content. Keep
        # this fixture isolated from any earlier suite that exercised the kit
        # in-place and may have left a fail-closed active-task record.
        shutil.rmtree(self.repo / ".agents" / "state", ignore_errors=True)
        (self.repo / ".agents" / "state").mkdir(parents=True, exist_ok=True)

        ctx_dir = self.repo / ".agents" / "project-context"
        ctx_dir.mkdir(parents=True, exist_ok=True)
        self.project_notes = "# Custom Domain Notes\nImportant business rules\n"
        (ctx_dir / "project-notes.md").write_text(self.project_notes, encoding="utf-8")
        from architecture_policy import create_architecture_policy
        self.arch_policy = json.dumps(create_architecture_policy(), indent=2)
        (ctx_dir / "architecture-policy.json").write_text(self.arch_policy, encoding="utf-8")

        from lifecycle import SCHEMA_VERSION, ARCHITECTURE_MAJOR, OWNERSHIP_RELATIVE, EXCLUDE_BEGIN, EXCLUDE_END
        manifest = {
            "schema_version": SCHEMA_VERSION,
            "architecture_major": ARCHITECTURE_MAJOR,
            "harness_version": kit_version,
            "installed_at": utc_now(),
            "install_backup": None,
            "latest_backup": None,
            "managed_exclude_block": {"begin": EXCLUDE_BEGIN, "end": EXCLUDE_END},
            "entries": [],
        }
        manifest["ownership_sha256"] = canonical_sha256({k: v for k, v in manifest.items() if k != "ownership_sha256"})
        atomic_write_json(self.repo / OWNERSHIP_RELATIVE, manifest)
        answers_path = self.repo / ".harness-setup" / "answers.json"
        answers_path.parent.mkdir(parents=True, exist_ok=True)
        answers_path.write_text(json.dumps({"confirm_installation": True, "target_branch": "main"}), encoding="utf-8")

        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial commit")

    def tearDown(self) -> None:
        try:
            self.temp_dir.cleanup()
        except OSError:
            shutil.rmtree(self.temp_dir.name, ignore_errors=True)

    def test_repair_missing_managed_script(self) -> None:
        """Missing managed script under .agents/scripts/ is restored from pinned kit."""
        from repair import repair_repository
        target_script = self.repo / ".agents" / "scripts" / "workflow.py"
        self.assertTrue(target_script.is_file())
        target_script.unlink()
        self.assertFalse(target_script.is_file())

        report = repair_repository(self.repo, KIT)
        self.assertEqual(report["status"], "PASS", f"Failures: {report['doctor'].get('failure_details')}")
        self.assertTrue(target_script.is_file())
        self.assertIn(".agents/scripts/workflow.py", report["restored"]["missing"])
        self.assertEqual(
            (self.repo / ".agents" / "project-context" / "project-notes.md").read_text(encoding="utf-8"),
            self.project_notes,
        )

    def test_repair_modified_and_corrupted_script(self) -> None:
        """Modified or corrupted (0-byte/invalid syntax) script is restored."""
        from repair import repair_repository
        target_script = self.repo / ".agents" / "scripts" / "review_policy.py"
        target_script.write_text("", encoding="utf-8")

        target_rules = self.repo / ".agents" / "rules" / "harness-rules.md"
        target_rules.write_text("# Corrupted Rules\n", encoding="utf-8")

        report = repair_repository(self.repo, KIT)
        self.assertEqual(report["status"], "PASS")
        self.assertIn(".agents/scripts/review_policy.py", report["restored"]["corrupted"])
        self.assertIn(".agents/rules/harness-rules.md", report["restored"]["modified"])

        self.assertEqual(
            target_script.read_bytes(),
            (KIT / "agents" / "scripts" / "review_policy.py").read_bytes(),
        )
        self.assertEqual(
            target_rules.read_bytes(),
            (KIT / "agents" / "rules" / "harness-rules.md").read_bytes(),
        )

    def test_repair_preserves_developer_context_and_app_source(self) -> None:
        """Repair preserves project context, generated config, tracker wiring, and app source."""
        from repair import repair_repository
        app_main = self.repo / "app" / "src" / "main" / "kotlin" / "com" / "example" / "MainActivity.kt"
        app_before_bytes = app_main.read_bytes()
        product_file = self.repo / ".agents" / "scripts" / "_product.py"
        product_bytes = b'PRODUCT_NAME = "Tailored App"\nAPPLICATION_ID = "com.example.tailored"\n'
        product_file.write_bytes(product_bytes)
        mcp_file = self.repo / ".agents" / "mcp_config.json"
        mcp_bytes = b'{"mcpServers":{"zoho":{"command":"python"}}}\n'
        mcp_file.write_bytes(mcp_bytes)
        workflow_defaults = self.repo / ".agents" / "mcp" / "zoho_sprints" / "workflow_defaults.json"
        workflow_defaults.parent.mkdir(parents=True, exist_ok=True)
        workflow_defaults_bytes = b'{"custom_status":"Ready for QA"}\n'
        workflow_defaults.write_bytes(workflow_defaults_bytes)

        report = repair_repository(self.repo, KIT)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(
            (self.repo / ".agents" / "project-context" / "project-notes.md").read_text(encoding="utf-8"),
            self.project_notes,
        )
        self.assertEqual(
            (self.repo / ".agents" / "project-context" / "architecture-policy.json").read_text(encoding="utf-8"),
            self.arch_policy,
        )
        self.assertEqual(app_main.read_bytes(), app_before_bytes)
        self.assertEqual(product_file.read_bytes(), product_bytes)
        self.assertEqual(mcp_file.read_bytes(), mcp_bytes)
        self.assertEqual(workflow_defaults.read_bytes(), workflow_defaults_bytes)

    def test_repair_mismatched_kit_version_fails_closed(self) -> None:
        """Kit version mismatch does not silently repair from wrong version."""
        from repair import repair_repository
        from _vnext_common import ValidationError
        with tempfile.TemporaryDirectory(prefix="fake_kit_") as fake_kit_dir:
            fake_kit = Path(fake_kit_dir)
            _copy_kit_tree(KIT / "agents", fake_kit / "agents")
            (fake_kit / "agents" / "VERSION").write_text("9.9.9\n", encoding="utf-8")
            with self.assertRaises(ValidationError) as ctx:
                repair_repository(self.repo, fake_kit)
            self.assertIn("Repair cannot silently repair from another version", str(ctx.exception))

    def test_repair_corrupted_checksum_manifest_fails_closed(self) -> None:
        """Corrupted release checksum manifest in kit fails closed."""
        from repair import repair_repository
        from _vnext_common import ValidationError
        with tempfile.TemporaryDirectory(prefix="fake_kit_corrupt_") as fake_kit_dir:
            fake_kit = Path(fake_kit_dir)
            _copy_kit_tree(KIT / "agents", fake_kit / "agents")
            (fake_kit / "agents" / "release_checksums.json").write_text("not-json", encoding="utf-8")
            with self.assertRaises(ValidationError) as ctx:
                repair_repository(self.repo, fake_kit)
            self.assertIn("release checksums manifest", str(ctx.exception).lower())

    def test_repair_rejects_unlisted_executable_payload_file(self) -> None:
        """Unlisted executable Python files in kit are rejected by repair."""
        from repair import repair_repository
        from _vnext_common import ValidationError
        with tempfile.TemporaryDirectory(prefix="fake_kit_unlisted_") as fake_kit_dir:
            fake_kit = Path(fake_kit_dir)
            _copy_kit_tree(KIT / "agents", fake_kit / "agents")
            extra = fake_kit / "agents" / "scripts" / "json.py"
            extra.write_text("# shadow stdlib\n", encoding="utf-8")
            with self.assertRaises(ValidationError) as ctx:
                repair_repository(self.repo, fake_kit)
            self.assertIn("unexpected", str(ctx.exception).lower())

    def test_repair_active_task_requires_force(self) -> None:
        """Active task in PLANNED/IMPLEMENTING/VERIFYING requires --force."""
        from repair import repair_repository
        from _vnext_common import ValidationError
        task_dir = self.repo / ".agents" / "state" / "tasks" / "task-test-42"
        task_dir.mkdir(parents=True, exist_ok=True)
        plan_path = task_dir / "plan.json"
        plan_path.write_text(json.dumps({"task_id": "task-test-42", "status": "IMPLEMENTING"}), encoding="utf-8")
        active_task = self.repo / ".agents" / "state" / "active-task.json"
        active_task.parent.mkdir(parents=True, exist_ok=True)
        active_task.write_text(
            json.dumps({"task_id": "task-test-42", "plan_path": str(plan_path)}),
            encoding="utf-8",
        )

        with self.assertRaises(ValidationError) as ctx:
            repair_repository(self.repo, KIT, force=False)
        self.assertIn("Pass --force to repair while a task is active", str(ctx.exception))

        report = repair_repository(self.repo, KIT, force=True)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["active_task_detected"])

    def test_public_cli_repair_command(self) -> None:
        """harness_cli.py repair --repo <path> --kit <kit> --json runs cleanly via subprocess."""
        cli = KIT / "harness_cli.py"
        proc = subprocess.run(
            [sys.executable, str(cli), "repair", "--repo", str(self.repo), "--kit", str(KIT), "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"repair failed:\nstderr: {proc.stderr}\nstdout: {proc.stdout}")
        data = json.loads(proc.stdout)
        self.assertEqual(data.get("status"), "PASS")

    def test_init_consumes_only_temporary_answers_files(self) -> None:
        """Short certification O41: the agent's cleanup of the chat answers file was refused outside a
        task, so it stayed in ~/.android-harness. Setup removes it once saved; other files stay."""
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli_answers", str(KIT / "harness_cli.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        home = self.repo / "home" / ".android-harness"
        kit = home / "kit"
        kit.mkdir(parents=True)
        elsewhere = self.repo / "project-answers.json"
        temp_answers = home / "answers-temp.json"
        kit_file = kit / "answers.json"
        for path in (elsewhere, temp_answers, kit_file):
            path.write_text("{}", encoding="utf-8")
        outside_temp = self.repo / "home" / "tmp"
        outside_temp.mkdir()
        app = self.repo / "home" / ".android-harness" / "app"
        app.mkdir()
        inside_app = app / "answers.json"
        inside_app.write_text("{}", encoding="utf-8")
        with mock.patch.object(mod, "KIT_DIR", kit), mock.patch("tempfile.gettempdir", return_value=str(outside_temp)):
            mod._consume_temp_answers(temp_answers, app)
            mod._consume_temp_answers(elsewhere, app)
            mod._consume_temp_answers(kit_file, app)
            mod._consume_temp_answers(inside_app, app)
            mod._consume_temp_answers(None, app)
        self.assertFalse(temp_answers.exists())
        self.assertTrue(elsewhere.exists())
        self.assertTrue(kit_file.exists())
        self.assertTrue(inside_app.exists(), "a file inside the app checkout is never deleted")

    def test_kit_promote_replaces_the_kit_only_with_an_exact_tagged_stage(self) -> None:
        """O62: the prompt said "staging replaces <kit-dir>" with no command; the agent read harness_cli.py
        again and again to find one."""
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli_promote", str(KIT / "harness_cli.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cache = self.repo / "cache"
        kit = cache / "kit"
        (kit / "agents").mkdir(parents=True)
        (kit / "agents" / "VERSION").write_text("9.9.8\n", encoding="utf-8")

        def stage(name: str, version: str, tag: str) -> Path:
            staged = cache / name
            (staged / "agents").mkdir(parents=True)
            (staged / "agents" / "VERSION").write_text(f"{version}\n", encoding="utf-8")
            for command in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "kit"], ["tag", tag]):
                subprocess.run(["git", *command], cwd=staged, check=True)
            return staged

        def promote(staged: Path) -> int:
            with mock.patch.object(mod, "_verify_kit_checksums"):
                return mod.cmd_kit_promote(argparse.Namespace(staging=str(staged), kit_dir=str(kit)))

        wrong = stage("kit-stage-9.9.9-a", "9.9.9", "v9.9.7")
        self.assertEqual(1, promote(wrong), "a stage whose tag does not match its VERSION is refused")
        self.assertEqual("9.9.8", (kit / "agents" / "VERSION").read_text(encoding="utf-8").strip())
        outside = self.repo / "elsewhere" / "kit-stage-9.9.9-b"
        outside.mkdir(parents=True)
        self.assertEqual(2, promote(outside), "only a kit-stage-* folder next to the kit")
        good = stage("kit-stage-9.9.9-c", "9.9.9", "v9.9.9")
        self.assertEqual(0, promote(good))
        self.assertEqual("9.9.9", (kit / "agents" / "VERSION").read_text(encoding="utf-8").strip())
        self.assertEqual("9.9.8", (cache / "kit.previous" / "agents" / "VERSION").read_text(encoding="utf-8").strip())
        self.assertFalse(good.exists())
        # The kit is a Git clone: on Windows Git leaves its object files read-only, so the next update has to
        # delete a kit.previous full of read-only files before it can move the current kit aside.
        locked = cache / "kit.previous" / ".git-objects" / "pack.idx"
        locked.parent.mkdir(parents=True)
        locked.write_text("x", encoding="utf-8")
        os.chmod(locked, stat.S_IREAD)
        newer = stage("kit-stage-9.9.10-d", "9.9.10", "v9.9.10")
        self.assertEqual(0, promote(newer), "a read-only file in the old backup does not block the next update")
        self.assertEqual("9.9.10", (kit / "agents" / "VERSION").read_text(encoding="utf-8").strip())
        self.assertEqual("9.9.9", (cache / "kit.previous" / "agents" / "VERSION").read_text(encoding="utf-8").strip())

    def test_kit_promote_failure_says_where_the_kit_is(self) -> None:
        """A failed promotion never leaves the developer guessing: the old kit is put back, or the message names it."""
        import importlib.util
        import io
        from contextlib import redirect_stderr
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli_promote_fail", str(KIT / "harness_cli.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        cache = self.repo / "cache-fail"
        kit = cache / "kit"
        (kit / "agents").mkdir(parents=True)
        (kit / "agents" / "VERSION").write_text("9.9.8\n", encoding="utf-8")
        staged = cache / "kit-stage-9.9.9-a"
        (staged / "agents").mkdir(parents=True)
        (staged / "agents" / "VERSION").write_text("9.9.9\n", encoding="utf-8")
        for command in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "kit"], ["tag", "v9.9.9"]):
            subprocess.run(["git", *command], cwd=staged, check=True)
        real_replace = os.replace

        def promote_with(failing_calls: set[int]) -> tuple[int, str]:
            calls = {"n": 0}

            def replace(src, dst):
                calls["n"] += 1
                if calls["n"] in failing_calls:
                    raise OSError("simulated: file in use")
                return real_replace(src, dst)

            err = io.StringIO()
            with mock.patch.object(mod, "_verify_kit_checksums"), mock.patch.object(mod.os, "replace", replace), redirect_stderr(err):
                code = mod.cmd_kit_promote(argparse.Namespace(staging=str(staged), kit_dir=str(kit)))
            return code, err.getvalue()

        code, err = promote_with({1})
        self.assertEqual(1, code)
        self.assertIn("Nothing was changed", err)
        self.assertEqual("9.9.8", (kit / "agents" / "VERSION").read_text(encoding="utf-8").strip())

        code, err = promote_with({2})
        self.assertEqual(1, code)
        self.assertIn(f"The old kit is back at {kit}", err)
        self.assertEqual("9.9.8", (kit / "agents" / "VERSION").read_text(encoding="utf-8").strip())
        self.assertTrue(staged.is_dir(), "the stage is kept so the promotion can be retried")

        code, err = promote_with({2, 3})
        previous = cache / "kit.previous"
        self.assertEqual(1, code)
        self.assertIn(f"The old kit is now at {previous}", err)
        self.assertIn(f"rename {previous} to {kit}", err)
        self.assertFalse(kit.exists())
        self.assertEqual("9.9.8", (previous / "agents" / "VERSION").read_text(encoding="utf-8").strip())

    def test_chat_steps_prints_the_mode_and_real_paths_and_is_read_only(self) -> None:
        # O61: Antigravity reads about 2000 characters of a URL; Phases 3-5 come from the kit instead.
        from mutation_guard import command_allowed

        def steps(repo: Path) -> str:
            run = subprocess.run(
                [sys.executable, str(KIT / "harness_cli.py"), "chat-steps", "--repo", str(repo), "--kit", str(KIT)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
            )
            self.assertEqual(0, run.returncode, run.stderr)
            return run.stdout

        installed = self.repo / ".harness-setup" / "ownership-v1.json"
        self.assertTrue(installed.is_file())
        self.assertTrue(steps(self.repo).startswith("Mode: UPDATE."))
        fresh = self.repo / "fresh-app"
        fresh.mkdir()
        run_out = steps(fresh)
        self.assertTrue(run_out.startswith("Mode: INSTALL."), run_out[:120])
        run = argparse.Namespace(stdout=steps(self.repo))
        self.assertIn(f"--repo {self.repo}", run.stdout)
        self.assertNotIn("<app-root>", run.stdout)
        self.assertNotIn("<kit-dir>", run.stdout)
        self.assertIn("END OF STEPS (Phases 3-5).", run.stdout)
        cache = Path.home() / ".android-harness"
        allowed, reason = command_allowed(self.repo, f"python {cache / 'kit' / 'harness_cli.py'} chat-steps --repo {self.repo}")
        self.assertTrue(allowed, reason)
        allowed, reason = command_allowed(self.repo, f"python {cache / 'kit-stage-v9-x' / 'harness_cli.py'} kit-promote --staging {cache / 'kit-stage-v9-x'}")
        self.assertTrue(allowed, reason)
        allowed, _ = command_allowed(self.repo, f"python {cache / 'kit' / 'harness_cli.py'} kit-promote --staging {self.repo / 'kit-stage-v9-x'}")
        self.assertFalse(allowed, "kit-promote may only move folders inside the harness cache")

    def test_git_fetch_timeout_exits_nonzero_and_preserves_valid_kit(self) -> None:
        """Git fetch timeout during provisioning exits non-zero with remediation and leaves existing kit intact."""
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli", str(KIT / "harness_cli.py"))
        harness_cli_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(harness_cli_mod)

        with tempfile.TemporaryDirectory(prefix="harness_timeout_test_") as td:
            kit_dest = Path(td) / "active_kit"
            _copy_kit_tree(KIT / "agents", kit_dest / "agents")
            sentinel = kit_dest / "sentinel.txt"
            sentinel.write_text("original", encoding="utf-8")

            def fake_run(cmd, *args, **kwargs):
                if "fetch" in cmd:
                    raise subprocess.TimeoutExpired(cmd=cmd, timeout=120)
                return subprocess.CompletedProcess(cmd, 0, "", "")

            with mock.patch("subprocess.run", side_effect=fake_run):
                with self.assertRaises(SystemExit) as ctx:
                    harness_cli_mod._provision_pinned("https://example.com/repo.git", kit_dest, "1.0.99")

            err_msg = str(ctx.exception)
            self.assertIn("timed out after 120s", err_msg)
            self.assertIn("git clone", err_msg)
            self.assertTrue(kit_dest.exists())
            self.assertTrue((kit_dest / "agents" / "VERSION").exists())
            self.assertEqual("original", sentinel.read_text(encoding="utf-8"))

    def test_refresh_checkout_and_symbolic_ref_timeouts_fail_closed(self) -> None:
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli_timeout_refresh", str(KIT / "harness_cli.py"))
        harness_cli_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(harness_cli_mod)

        with tempfile.TemporaryDirectory(prefix="harness_refresh_timeout_") as td:
            kit = Path(td)
            (kit / ".git").mkdir()
            (kit / "agents").mkdir()
            (kit / "agents" / "VERSION").write_text("1.0.54\n", encoding="utf-8")

            fetch_ok = subprocess.CompletedProcess(["git", "fetch"], 0)
            # The working-checkout and shallow probes are covered by their own test below.
            probes = (
                mock.patch.object(harness_cli_mod, "_working_checkout_reason", return_value=""),
                mock.patch.object(harness_cli_mod, "_kit_git", return_value=(0, "true")),
            )
            for probe in probes:
                probe.start()
                self.addCleanup(probe.stop)

            with mock.patch(
                "subprocess.run",
                side_effect=[fetch_ok, subprocess.TimeoutExpired(["git", "checkout"], 30)],
            ):
                with self.assertRaises(SystemExit) as checkout_ctx:
                    harness_cli_mod.refresh_kit(kit, "1.0.55")
            self.assertIn("git checkout", str(checkout_ctx.exception))
            self.assertIn("timed out after 30s", str(checkout_ctx.exception))
            self.assertIn("state is uncertain", str(checkout_ctx.exception))

            fetch_failed = subprocess.CompletedProcess(["git", "fetch"], 1)
            checkout_failed = subprocess.CompletedProcess(["git", "checkout"], 1, "", "failed")
            with mock.patch(
                "subprocess.run",
                side_effect=[
                    fetch_failed,
                    checkout_failed,
                    subprocess.TimeoutExpired(["git", "symbolic-ref"], 30),
                ],
            ):
                with self.assertRaises(SystemExit) as symbolic_ctx:
                    harness_cli_mod.refresh_kit(kit, "1.0.55")
            self.assertIn("git symbolic-ref", str(symbolic_ctx.exception))
            self.assertIn("timed out after 30s", str(symbolic_ctx.exception))

    def test_refresh_never_moves_a_working_checkout_or_makes_it_shallow(self) -> None:
        # Running `update --kit <the maintainer's own clone>` switched that clone from main to the
        # release tag and made its whole history shallow (fetch --depth 1).
        import importlib.util
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli_working_kit", str(KIT / "harness_cli.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with tempfile.TemporaryDirectory(prefix="harness_working_kit_") as td:
            kit = Path(td)
            (kit / "agents").mkdir()
            (kit / "agents" / "VERSION").write_text("9.9.8\n", encoding="utf-8")
            for command in (["init", "-q", "-b", "main"], ["add", "."],
                            ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "kit"], ["tag", "v9.9.8"]):
                subprocess.run(["git", *command], cwd=kit, check=True)
            with self.assertRaises(SystemExit) as ctx:
                mod.refresh_kit(kit, "9.9.8")
            self.assertIn("is a working checkout (it is on branch 'main')", str(ctx.exception))
            self.assertIn("--no-refresh", str(ctx.exception))
            head = subprocess.run(["git", "symbolic-ref", "--short", "HEAD"], cwd=kit, capture_output=True, text=True)
            self.assertEqual("main", head.stdout.strip(), "the branch is untouched")

            subprocess.run(["git", "checkout", "-q", "--detach", "v9.9.8"], cwd=kit, check=True)
            (kit / "agents" / "VERSION").write_text("9.9.8-local\n", encoding="utf-8")
            self.assertEqual("it has uncommitted changes", mod._working_checkout_reason(kit))
            subprocess.run(["git", "checkout", "-q", "--", "."], cwd=kit, check=True)
            self.assertEqual("", mod._working_checkout_reason(kit), "a detached, clean release checkout is a kit")

            calls = []
            real_run = subprocess.run

            def fake_run(cmd, **kwargs):
                # Probes run for real; the network fetch and the checkout are recorded only.
                if "fetch" in cmd or "checkout" in cmd:
                    calls.append(cmd)
                    return subprocess.CompletedProcess(cmd, 0, "", "")
                return real_run(cmd, **kwargs)

            with mock.patch.object(mod.subprocess, "run", side_effect=fake_run):
                mod.refresh_kit(kit, "9.9.8")
            fetch = next(cmd for cmd in calls if "fetch" in cmd)
            self.assertNotIn("--depth", fetch, "a full clone is never fetched shallow")


class PhaseEDecoupleZohoSelftest(unittest.TestCase):
    """Phase E Acceptance Tests: Decouple Zoho Sprints from Delivery Core."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(prefix="phase_e_test_")
        self.repo = Path(self.temp_dir.name)
        run_git(self.repo, "init", "-q")
        run_git(self.repo, "config", "user.name", "Test Agent")
        run_git(self.repo, "config", "user.email", "agent@example.com")
        (self.repo / "gradlew").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial commit")

        self.state_dir = self.repo / ".agents" / "state"
        self.state_dir.mkdir(parents=True, exist_ok=True)

        self.env = os.environ.copy()
        self.env["HARNESS_REPO"] = str(self.repo)
        self.env["HARNESS_HOOK_STATE"] = str(self.state_dir / "hook-state.json")
        self.safety_script = KIT / "agents" / "scripts" / "pre_tool_safety.py"

    def tearDown(self) -> None:
        try:
            self.temp_dir.cleanup()
        except OSError:
            shutil.rmtree(self.temp_dir.name, ignore_errors=True)

    def _invoke_hook(self, tool_name: str, tool_args: dict | None = None) -> dict:
        payload = json.dumps({"toolName": tool_name, "toolArgs": tool_args or {}})
        proc = subprocess.run(
            [sys.executable, str(self.safety_script)],
            input=payload,
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc.returncode, f"pre_tool_safety error:\nstderr: {proc.stderr}\nstdout: {proc.stdout}")
        return json.loads(proc.stdout.strip())

    def _activate_plan(self, status: str = "IMPLEMENTING", external_writes: list[str] | None = None) -> None:
        tasks_dir = self.state_dir / "tasks" / "task-phase-e"
        tasks_dir.mkdir(parents=True, exist_ok=True)
        plan = {
            "plan_id": "plan-phase-e",
            "task_id": "task-phase-e",
            "status": status,
            "execution_nonce": "test-nonce-123",
            "approval": {"single_use_nonce": "test-nonce-123"},
            "external_writes": external_writes or [],
        }
        (tasks_dir / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        (self.state_dir / "active-task.json").write_text(
            json.dumps({"task_id": "task-phase-e", "plan_path": str(tasks_dir / "plan.json")}),
            encoding="utf-8",
        )

    def test_registry_resolution_and_matching(self) -> None:
        """Integration registry correctly resolves zoho_sprints integration and matches tools."""
        from integrations.registry import registry
        from integrations.zoho_sprints.integration import ZohoSprintsIntegration

        zoho = registry.get("zoho_sprints")
        self.assertIsNotNone(zoho)
        self.assertIsInstance(zoho, ZohoSprintsIntegration)

        # Resolves via server name
        resolved_server = registry.resolve("zoho-sprints", "some_tool")
        self.assertEqual(resolved_server, zoho)

        # Resolves via tool name
        resolved_tool = registry.resolve("", "zoho_update_task_status")
        self.assertEqual(resolved_tool, zoho)

        # Unregistered tool/server returns None
        self.assertIsNone(registry.resolve("unregistered_pm", "custom_tool"))

        # Read-only distinction
        self.assertTrue(zoho.is_read_only("zoho_list_sprints", {}))
        self.assertTrue(zoho.is_read_only("zoho_list_tasks", {}))
        self.assertFalse(zoho.is_read_only("zoho_create_task", {}))
        self.assertFalse(zoho.is_read_only("zoho_update_task_status", {}))

    def test_workflow_accepts_generic_external_integration_name(self) -> None:
        """Core plan parsing is integration-neutral; the registry gates actual tool calls."""
        from workflow import build_parser
        args = build_parser().parse_args([
            "draft", "--repo", str(self.repo), "--task-id", "generic-external",
            "--outcome", "Update external tracker", "--expected-surfaces", "DOCS",
            "--expected-modules", "docs", "--external-write", "custom_tracker",
        ])
        self.assertEqual(args.external_write, ["custom_tracker"])

    def test_zoho_read_tools_allowed_without_active_plan(self) -> None:
        """Read-only inspection via MCP or host tool is allowed without active plan."""
        # MCP tool call
        res_mcp = self._invoke_hook("call_mcp_tool", {
            "ServerName": "zoho-sprints",
            "ToolName": "zoho_list_tasks",
            "Arguments": {"sprint_id": "1"},
        })
        self.assertEqual("allow", res_mcp["decision"])
        self.assertIn("Read-only Zoho inspection is allowed", res_mcp["reason"])

        # Direct host tool call
        res_host = self._invoke_hook("zoho_get_task_details", {"sprint_id": "1", "item_id": "101"})
        self.assertEqual("allow", res_host["decision"])
        self.assertIn("Read-only Zoho inspection is allowed", res_host["reason"])

    def test_zoho_mutation_denied_without_plan_authorization(self) -> None:
        """Zoho mutation is denied when external_writes does not include zoho_sprints."""
        # 1. No active plan at all
        res_no_plan = self._invoke_hook("call_mcp_tool", {
            "ServerName": "zoho-sprints",
            "ToolName": "zoho_create_task",
            "Arguments": {"name": "Test Bug", "operation_id": "op-1"},
        })
        self.assertEqual("deny", res_no_plan["decision"])
        self.assertIn("Zoho mutation is not included in the active approved plan", res_no_plan["reason"])

        # 2. Active plan exists but external_writes is empty
        self._activate_plan(external_writes=[])
        res_empty = self._invoke_hook("zoho_create_task", {"name": "Test Bug", "operation_id": "op-1"})
        self.assertEqual("deny", res_empty["decision"])
        self.assertIn("pm authorize", res_empty["reason"])

    def test_zoho_mutation_denied_without_operation_id(self) -> None:
        """Zoho mutation is denied if operation_id is missing (idempotency requirement)."""
        self._activate_plan(external_writes=["zoho_sprints"])
        res = self._invoke_hook("call_mcp_tool", {
            "ServerName": "zoho-sprints",
            "ToolName": "zoho_add_comment",
            "Arguments": {"item_id": "101", "comment": "work in progress"},
        })
        self.assertEqual("deny", res["decision"])
        self.assertIn("require a stable operation_id for idempotency", res["reason"])

    def test_zoho_mutation_denied_on_terminal_status(self) -> None:
        """Zoho mutation requesting terminal status (Done/Solved/Closed/Completed) is rejected."""
        self._activate_plan(external_writes=["zoho_sprints"])
        for term_status in ("Done", "done", "Solved", "solved", "Closed", "closed", "Completed", "completed"):
            with self.subTest(status=term_status):
                res = self._invoke_hook("zoho_update_task_status", {
                    "item_id": "101",
                    "status": term_status,
                    "operation_id": f"op-term-{term_status}",
                })
                self.assertEqual("deny", res["decision"])
                self.assertIn("Terminal tracker states are developer-owned", res["reason"])

    def test_zoho_mutation_allowed_when_plan_and_idempotency_satisfied(self) -> None:
        """Zoho mutation is allowed when authorized in plan with stable operation_id and non-terminal status."""
        self._activate_plan(external_writes=["zoho_sprints"])

        # Host tool call
        res_host = self._invoke_hook("zoho_update_task_status", {
            "item_id": "101",
            "status": "In progress",
            "operation_id": "op-progress-1",
        })
        self.assertEqual("allow", res_host["decision"])
        self.assertIn("Zoho mutation is plan-bound and idempotency-bound", res_host["reason"])

        # MCP tool call
        res_mcp = self._invoke_hook("call_mcp_tool", {
            "ServerName": "zoho-sprints",
            "ToolName": "zoho_add_comment",
            "Arguments": {"item_id": "101", "comment": "update details", "operation_id": "op-comment-1"},
        })
        self.assertEqual("allow", res_mcp["decision"])
        self.assertIn("Zoho mutation is plan-bound and idempotency-bound", res_mcp["reason"])

    def test_unregistered_mcp_mutation_denied(self) -> None:
        """Unregistered external mutation asks the developer instead of silently passing (ADR-017)."""
        res = self._invoke_hook("call_mcp_tool", {
            "ServerName": "custom_tracker",
            "ToolName": "create_issue",
            "Arguments": {"title": "Issue"},
        })
        self.assertEqual("ask", res["decision"])
        self.assertIn("needs your confirmation", res["reason"])

        self._activate_plan(external_writes=[])
        res2 = self._invoke_hook("call_mcp_tool", {
            "ServerName": "custom_tracker",
            "ToolName": "create_issue",
            "Arguments": {"title": "Issue"},
        })
        self.assertEqual("ask", res2["decision"])
        self.assertIn("EXTERNAL_WRITE_SCOPE_REQUIRED", res2["reason"])

    def test_core_delivery_operates_cleanly_without_zoho(self) -> None:
        """Core delivery workflow operates 100% cleanly with external_writes: [] when tracker is not used."""
        self._activate_plan(status="IMPLEMENTING", external_writes=[])
        # Normal file write and command execution should succeed without any Zoho dependency
        res_write = self._invoke_hook("write_to_file", {"TargetFile": "app/src/main/kotlin/com/example/Feature.kt"})
        self.assertEqual("allow", res_write["decision"])

        # Verification transition operates without Zoho dependency
        from delivery_manifest import build_manifest
        manifest = build_manifest(self.repo)
        task_plan_path = self.state_dir / "tasks" / "task-phase-e" / "plan.json"
        plan = json.loads(task_plan_path.read_text(encoding="utf-8"))
        plan["status"] = "READY_FOR_DELIVERY"
        plan["ready_delivery_snapshot_sha256"] = manifest["delivery_snapshot_sha256"]
        plan["ready_change_set_sha256"] = manifest["change_set_sha256"]
        task_plan_path.write_text(json.dumps(plan), encoding="utf-8")

        # Stop turn allowed in ready for delivery
        stop_payload = json.dumps({"terminationReason": "model_stop"})
        proc = subprocess.run(
            [sys.executable, str(self.safety_script)],
            input=stop_payload,
            capture_output=True,
            text=True,
            env=self.env,
            check=False,
        )
        self.assertEqual(0, proc.returncode)
        self.assertEqual("allow", json.loads(proc.stdout.strip())["decision"])


class TestSpeedTests(unittest.TestCase):
    """TESTMODE-001 through TESTMODE-009: Fast/Full selftest strategy verification."""

    def test_testmode_001_selftest_defaults_to_full_registry(self) -> None:
        """TESTMODE-001: selftest defaults to a complete, unique suite registry."""
        import harness_cli
        full = harness_cli.FULL_SELFTEST_SUITES
        self.assertEqual(len(full), len(set(full)))
        self.assertTrue({
            "_daily_workflow_selftest.py",
            "_public_cli_selftest.py",
            "_phase_review_v2_selftest.py",
            "_worktree_handoff_selftest.py",
        } <= set(full))
        self.assertTrue(set(harness_cli.QUICK_SELFTEST_SUITES) < set(full))
        parser = harness_cli.build_parser()
        args = parser.parse_args(["selftest"])
        self.assertFalse(args.quick)

    def test_testmode_002_selftest_quick_flag(self) -> None:
        """TESTMODE-002: selftest --quick selects the complete quick registry."""
        import harness_cli
        self.assertEqual(len(harness_cli.QUICK_SELFTEST_SUITES), len(set(harness_cli.QUICK_SELFTEST_SUITES)))
        self.assertIn("_portability_selftest.py", harness_cli.QUICK_SELFTEST_SUITES)
        self.assertIn("_verification_value_selftest.py", harness_cli.QUICK_SELFTEST_SUITES)
        self.assertIn("_host_continuation_selftest.py", harness_cli.QUICK_SELFTEST_SUITES)
        parser = harness_cli.build_parser()
        args = parser.parse_args(["selftest", "--quick"])
        self.assertTrue(args.quick)

    def test_testmode_003_quick_strict_subset_of_full(self) -> None:
        """TESTMODE-003: quick registry is a strict subset of full registry."""
        import harness_cli
        self.assertTrue(set(harness_cli.QUICK_SELFTEST_SUITES) < set(harness_cli.FULL_SELFTEST_SUITES))
        self.assertLess(len(harness_cli.QUICK_SELFTEST_SUITES), len(harness_cli.FULL_SELFTEST_SUITES))

    def test_testmode_004_quick_failure_returns_nonzero(self) -> None:
        """TESTMODE-004: failure in a quick suite returns non-zero exit code."""
        import harness_cli
        from unittest.mock import patch, MagicMock
        args = harness_cli.build_parser().parse_args(["selftest", "--quick", "--kit", str(KIT)])
        with patch.object(harness_cli, "_verify_kit_checksums", return_value=None):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=1)
                ret = harness_cli.cmd_selftest(args)
                self.assertNotEqual(0, ret)

    def test_testmode_004b_parallel_jobs_report_every_failure_and_return_nonzero(self) -> None:
        """TESTMODE-004b: parallel suites run through subprocess.run; any failing suite fails the run."""
        import harness_cli
        from unittest.mock import patch, MagicMock
        args = harness_cli.build_parser().parse_args(["selftest", "--quick", "--jobs", "3", "--kit", str(KIT)])
        calls = []

        def fake_run(argv, **kwargs):
            calls.append(kwargs)
            failing = "_hook_selftest.py" in argv[-1]
            return MagicMock(returncode=1 if failing else 0, stdout="suite output\n")

        with patch.object(harness_cli, "_verify_kit_checksums", return_value=None), patch("subprocess.run", side_effect=fake_run):
            ret = harness_cli.cmd_selftest(args)
        self.assertNotEqual(0, ret)
        expected = sum(harness_cli.SELFTEST_SHARDS.get(script, 1) for script in harness_cli.QUICK_SELFTEST_SUITES)
        self.assertEqual(expected, len(calls), "one process per suite, and per shard of a sharded suite")
        self.assertTrue(all(kw.get("stdout") is not None for kw in calls), "parallel suites capture output")

    def test_testmode_004f_sharded_suites_run_every_test_exactly_once(self) -> None:
        """TESTMODE-004f: contiguous shards cover the whole suite with no gap or repeat; a failing test fails its shard."""
        from _live_process import run_test_shard, shard_tests
        for size in (0, 1, 3, 7, 695):
            for count in (1, 2, 3, 4, 8):
                items = list(range(size))
                parts = [shard_tests(items, index, count) for index in range(count)]
                self.assertEqual(items, [x for part in parts for x in part], (size, count))
        module = Path(tempfile.mkdtemp(prefix="shard_mod_")) / "_tiny_selftest.py"
        module.write_text(
            "import unittest, os\n"
            "class A(unittest.TestCase):\n"
            "    def test_1(self): open(os.environ['SHARD_LOG'], 'a').write('A1\\n')\n"
            "    def test_2(self): open(os.environ['SHARD_LOG'], 'a').write('A2\\n')\n"
            "class B(unittest.TestCase):\n"
            "    def test_1(self): open(os.environ['SHARD_LOG'], 'a').write('B1\\n')\n"
            "    def test_2(self):\n"
            "        open(os.environ['SHARD_LOG'], 'a').write('B2\\n')\n"
            "        self.assertFalse(os.environ.get('SHARD_FAIL'))\n",
            encoding="utf-8",
        )
        log = module.parent / "ran.txt"
        from unittest import mock
        import contextlib
        import io
        with mock.patch.dict(os.environ, {"SHARD_LOG": str(log)}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, run_test_shard(str(module), 0, 2))
            self.assertEqual(0, run_test_shard(str(module), 1, 2))
        self.assertEqual(["A1", "A2", "B1", "B2"], log.read_text(encoding="utf-8").split())
        with mock.patch.dict(os.environ, {"SHARD_LOG": str(log), "SHARD_FAIL": "1"}), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(0, run_test_shard(str(module), 0, 2))
            self.assertEqual(1, run_test_shard(str(module), 1, 2))

    def test_testmode_004e_parallel_run_shows_starts_and_running_suites(self) -> None:
        """TESTMODE-004e: captured suites announce their start, and long ones are listed while they run."""
        import harness_cli
        import contextlib
        import io
        import time as _time
        from unittest.mock import patch, MagicMock
        args = harness_cli.build_parser().parse_args(["selftest", "--quick", "--jobs", "2", "--kit", str(KIT)])

        def fake_run(argv, **kwargs):
            if "_hook_selftest.py" in argv[-1]:
                _time.sleep(0.3)
            return MagicMock(returncode=0, stdout="")

        buf = io.StringIO()
        with patch.object(harness_cli, "_verify_kit_checksums", return_value=None), \
                patch.object(harness_cli, "SELFTEST_PROGRESS_SECONDS", 0.05), \
                patch("subprocess.run", side_effect=fake_run), contextlib.redirect_stdout(buf):
            self.assertEqual(0, harness_cli.cmd_selftest(args))
        out = buf.getvalue()
        self.assertIn("selftest: hook [start]", out)
        self.assertIn("selftest: running hook", out)

    def test_testmode_004c_selftest_tmp_reaches_every_suite(self) -> None:
        """TESTMODE-004c: HARNESS_SELFTEST_TMP sets TEMP/TMP/TMPDIR for suites; unset leaves them alone; update checks are off."""
        import harness_cli
        from unittest.mock import patch, MagicMock
        tmp_root = tempfile.mkdtemp(prefix="selftest_tmp_")
        args = harness_cli.build_parser().parse_args(["selftest", "--quick", "--jobs", "1", "--kit", str(KIT)])
        for value, expect_env in ((tmp_root, True), ("", False)):
            with patch.dict(os.environ, {"HARNESS_SELFTEST_TMP": value}), \
                    patch.object(harness_cli, "_verify_kit_checksums", return_value=None), \
                    patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0)
                self.assertEqual(0, harness_cli.cmd_selftest(args))
                for call in mock_run.call_args_list:
                    env = call.kwargs.get("env")
                    self.assertEqual("off", env["HARNESS_UPDATE_CHECK"], "suites never check for updates online")
                    if expect_env:
                        self.assertEqual(tmp_root, env["TEMP"])
                        self.assertEqual(tmp_root, env["TMPDIR"])
                    else:
                        self.assertEqual(os.environ.get("TEMP"), env.get("TEMP"))

    def test_testmode_004d_full_pass_marker_binds_the_exact_files(self) -> None:
        """TESTMODE-004d: a full pass records the tree of the files as they were tested, committed or not.

        A pass run before committing used to record nothing, so the release re-ran the whole suite
        (15+ minutes) on identical files. Committing exactly the tested files now matches the marker;
        a file changed during the run records nothing, and the real index is never touched.
        """
        import harness_cli
        repo = Path(tempfile.mkdtemp(prefix="selftest_marker_"))
        ident = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
        (repo / "a.txt").write_text("a\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
        subprocess.run(["git", *ident, "commit", "-q", "-m", "a"], cwd=repo, check=True)
        harness_cli._record_full_pass(repo)
        marker = harness_cli.selftest_pass_marker(repo)
        self.assertEqual(harness_cli.clean_head_tree(repo), json.loads(marker.read_text(encoding="utf-8"))["tree"])
        marker.unlink()

        # Uncommitted edit and a new file: recorded as the tree they would commit to.
        (repo / "a.txt").write_text("changed\n", encoding="utf-8")
        (repo / "b.txt").write_text("new\n", encoding="utf-8")
        start = harness_cli.working_tree_id(repo)
        harness_cli._record_full_pass(repo, start)
        recorded = json.loads(marker.read_text(encoding="utf-8"))["tree"]
        self.assertEqual(start, recorded)
        staged = subprocess.run(["git", "diff", "--cached", "--name-only"], cwd=repo, capture_output=True, text=True).stdout
        self.assertEqual("", staged.strip(), "the real index is untouched")
        subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
        subprocess.run(["git", *ident, "commit", "-q", "-m", "b"], cwd=repo, check=True)
        self.assertEqual(recorded, harness_cli.clean_head_tree(repo), "committing the tested files matches the marker")
        marker.unlink()

        # A file changed while the suites ran: nothing is recorded.
        start = harness_cli.working_tree_id(repo)
        (repo / "a.txt").write_text("edited mid-run\n", encoding="utf-8")
        harness_cli._record_full_pass(repo, start)
        self.assertFalse(marker.exists())

    def test_testmode_005_unknown_selftest_flag_fails_parser(self) -> None:
        """TESTMODE-005: unknown selftest flag fails CLI argument parser."""
        import harness_cli
        import contextlib
        import io
        parser = harness_cli.build_parser()
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                parser.parse_args(["selftest", "--unrecognized-option"])

    def test_testmode_006_timing_output_emitted(self) -> None:
        """TESTMODE-006: timing list and slowest suites output are emitted on success."""
        import harness_cli
        import contextlib
        import io
        from unittest.mock import patch, MagicMock
        args = harness_cli.build_parser().parse_args(["selftest", "--quick", "--kit", str(KIT)])
        buf = io.StringIO()
        with patch.object(harness_cli, "_verify_kit_checksums", return_value=None):
            with patch("subprocess.run") as mock_run:
                mock_run.return_value = MagicMock(returncode=0)
                with contextlib.redirect_stdout(buf):
                    ret = harness_cli.cmd_selftest(args)
                self.assertEqual(0, ret)
                out = buf.getvalue()
                self.assertIn("Slowest suites:", out)
                self.assertIn("selftest mode: QUICK", out)

    def test_testmode_007_one_canonical_full_ci_job(self) -> None:
        """TESTMODE-007: .github/workflows/ci.yml has exactly one canonical full selftest job on ubuntu-24.04."""
        import re
        ci_path = KIT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(ci_path.is_file())
        ci_text = ci_path.read_text(encoding="utf-8")
        self.assertIn("full-selftest:", ci_text)
        self.assertIn("runs-on: ubuntu-24.04", ci_text)
        full_matches = re.findall(r"python harness_cli\.py selftest(?!\s*--quick)", ci_text)
        self.assertEqual(1, len(full_matches))

    def test_testmode_008_compatibility_jobs_use_quick(self) -> None:
        """TESTMODE-008: .github/workflows/ci.yml compatibility matrix uses --quick."""
        ci_path = KIT / ".github" / "workflows" / "ci.yml"
        ci_text = ci_path.read_text(encoding="utf-8")
        self.assertIn("compatibility:", ci_text)
        self.assertIn("python harness_cli.py selftest --quick", ci_text)

    def test_testmode_009_release_publish_waits_for_ci(self) -> None:
        """TESTMODE-009: publish-pypi.yml workflow continues to wait for ci.yml."""
        pypi_path = KIT / ".github" / "workflows" / "publish-pypi.yml"
        self.assertTrue(pypi_path.is_file())
        pypi_text = pypi_path.read_text(encoding="utf-8")
        self.assertIn('wait_for_workflow("ci.yml"', pypi_text)


class UnknownCommandHintSelftest(unittest.TestCase):
    def test_lifecycle_subcommand_without_task_prefix_gets_exact_hint(self) -> None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("installed_harness_entry", KIT / "agents" / "harness.py")
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        import contextlib
        import io
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = entry.main(["checkpoint-phase", "--task-id", "t1", "--phase-id", "p1"])
        self.assertEqual(2, code)
        self.assertIn("python .agents/harness.py task checkpoint-phase", err.getvalue())


class NextStepAfterCommandSelftest(unittest.TestCase):
    """Real app: after each delivery step the agent ran `task status --next --json` (six times from review
    finalize to ready); the step commands now end with the next action."""

    def _entry(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("installed_harness_entry_next", KIT / "agents" / "harness.py")
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        return entry

    def test_step_commands_end_with_the_next_action(self) -> None:
        import contextlib
        import io
        from unittest import mock

        entry = self._entry()
        plan = {"task_id": "t1", "status": "VERIFYING"}
        action = {"code": "DEVICE_INSTALL", "kind": "HARNESS_COMMAND", "command": "python .agents/harness.py device install-start",
                  "reason": "Install the verified build."}

        def run(argv):
            out = io.StringIO()
            with mock.patch.object(entry, "_run", return_value=0), \
                 mock.patch("mutation_guard.active_plan", return_value=plan), \
                 mock.patch("workflow.resolve_next_action", return_value=action), \
                 contextlib.redirect_stdout(out):
                code = entry.main(argv)
            return code, out.getvalue()

        code, text = run(["assemble"])
        self.assertEqual(0, code)
        self.assertIn("NEXT_ACTION=DEVICE_INSTALL: python .agents/harness.py device install-start\n", text)
        self.assertIn("NEXT_REASON=Install the verified build.", text)
        self.assertNotIn("NEXT_ACTION", run(["review", "status", "--task", "t1", "--json"])[1], "JSON output stays pure")
        self.assertNotIn("NEXT_ACTION", run(["graph", "--find", "X"])[1], "not a delivery step")
        action.update(code="DISPATCH_REVIEWERS", command="")
        self.assertIn("task status --task-id t1 --next --brief --json (for the exact payload)", run(["review", "finalize", "--task", "t1"])[1])
        self.assertNotIn("NEXT_ACTION", run(["verify", "--task-id", "t1"])[1], "verify prints a JSON report")
        # Real app: after these lifecycle steps the agent still queried status.
        for step in ("approve-sensitive", "complete", "prepare-verification", "resume"):
            self.assertIn("NEXT_ACTION=", run(["task", step, "--task-id", "t1"])[1], step)
        self.assertNotIn("NEXT_ACTION", run(["task", "status", "--task-id", "t1"])[1], "status prints the next action itself")
        self.assertNotIn("NEXT_ACTION", run(["task", "complete", "--task-id", "t1", "--json"])[1])
        plan["status"] = "DELIVERED"
        self.assertNotIn("NEXT_ACTION", run(["assemble"])[1])

    def test_preflight_and_test_auto_build_review_package_and_emit_dispatch_inputs(self) -> None:
        import contextlib
        import io
        from unittest import mock

        entry = self._entry()
        plan = {"task_id": "t1", "status": "VERIFYING"}
        actions = [
            {
                "code": "BUILD_REVIEW_PACKAGE",
                "kind": "HARNESS_COMMAND",
                "command": "python .agents/harness.py review package",
                "reason": "Build review package.",
            },
            {
                "code": "DISPATCH_REVIEWERS",
                "kind": "SUBAGENT_DISPATCH",
                "command": "",
                "reason": "Dispatch reviewers.",
                "inputs": {
                    "dispatch_reviewers": ["bug-test-reviewer-agent"],
                    "briefs": {"bug-test-reviewer-agent": ".agents/state/tasks/t1/briefs/bug-test-reviewer-agent.md"},
                },
            },
        ]
        built_packages = []

        def fake_build_package(repo, task_id=None):
            built_packages.append(task_id)
            return entry.REPO_ROOT / "review-package.md", "# Package"

        out = io.StringIO()
        with mock.patch.object(entry, "_run", return_value=0), \
             mock.patch("mutation_guard.active_plan", return_value=plan), \
             mock.patch("workflow.resolve_next_action", side_effect=actions), \
             mock.patch("review_package.build_package", side_effect=fake_build_package), \
             contextlib.redirect_stdout(out):
            code = entry.main(["test"])
        text = out.getvalue()
        self.assertEqual(0, code)
        self.assertEqual(["t1"], built_packages)
        self.assertIn("NEXT_ACTION=DISPATCH_REVIEWERS: follow NEXT_ACTION_INPUTS below", text)
        self.assertIn("NEXT_ACTION_INPUTS=", text)
        self.assertIn('"bug-test-reviewer-agent"', text)


class TaskFlagAliasSelftest(unittest.TestCase):
    """Router commands mix --task and --task-id; every review CLI must accept both."""

    def _parses(self, module_name: str, argv: list[str]) -> None:
        import importlib
        module = importlib.import_module(module_name)
        seen = {}

        def capture(self_parser, args=None, namespace=None):
            ns = original(self_parser, args, namespace)
            seen["ns"] = ns
            raise SystemExit(0)

        original = argparse.ArgumentParser.parse_args
        argparse.ArgumentParser.parse_args = capture
        try:
            with self.assertRaises(SystemExit) as ctx:
                module.main(argv)
            self.assertEqual(0, ctx.exception.code, (module_name, argv))
        finally:
            argparse.ArgumentParser.parse_args = original
        ns = seen["ns"]
        self.assertEqual("t1", getattr(ns, "task", None) or getattr(ns, "task_id", None), (module_name, argv))

    def test_review_clis_accept_task_and_task_id(self) -> None:
        for flag in ("--task", "--task-id"):
            for sub in ("status", "finalize", "dispatch-batch"):
                self._parses("review_orchestrator", [sub, flag, "t1"])
            self._parses("review_orchestrator", ["complete", flag, "t1", "--reviewer", "r", "--execution-id", "e"])
            self._parses("review_execution", [flag, "t1"])
            self._parses("phase_review", ["finalize", flag, "t1", "--phase-id", "p1"])


class ReadableGradleLogSelftest(unittest.TestCase):
    """Gradle gates show tasks and failures live, hide per-build noise, and end with one result line."""

    def test_live_filter_keeps_tasks_and_errors_and_hides_noise(self) -> None:
        from run_gradle_task import is_warning, should_echo_gradle
        shown = (
            "> Task :app:compileDebugKotlin",
            "e: file:///App.kt:12:5 Unresolved reference: foo",
            "StreakEventManagerTest > clears streaks FAILED",
            "BUILD FAILED in 2m 3s",
            "BUILD SUCCESSFUL in 1m 56s",
            "Starting a Gradle Daemon (subsequent builds will be faster)",
        )
        hidden = (
            "warning: Binding adapter AK(android.widget.ImageView, java.lang.String) already exists",
            "[WARN] Incremental annotation processing requested, but support is disabled",
            "w: file:///A.kt:3:1 'x' is deprecated",
            "OpenJDK 64-Bit Server VM warning: Sharing is only supported for boot loader classes",
            "Deprecated Gradle features were used in this build, making it incompatible with Gradle 9.0.",
            "You can use '--warning-mode all' to show the individual deprecation warnings.",
            "For more on this, please refer to https://docs.gradle.org/...",
            "Configuration cache entry stored.",
            "[Incubating] Problems report is available at: file:///x.html",
            "86 actionable tasks: 36 executed, 50 from cache",
            "> Task :app:hiltAggregateDepsDebugUnitTest FROM-CACHE",
            "> Task :app:preBuild UP-TO-DATE",
        )
        for line in shown:
            self.assertTrue(should_echo_gradle(line), line)
        for line in hidden:
            self.assertFalse(should_echo_gradle(line), line)
        self.assertEqual(4, sum(is_warning(line) for line in hidden))

    def test_result_line_and_raw_log_retention(self) -> None:
        import run_gradle_task
        from unittest import mock
        root = Path(tempfile.mkdtemp(prefix="gradle_log_"))
        with mock.patch.dict(os.environ, {"HARNESS_STATE_ROOT": str(root / "state")}):
            paths = []
            for i in range(run_gradle_task.RAW_LOG_KEEP + 3):
                with mock.patch.object(run_gradle_task.time, "strftime", lambda fmt, i=i: f"20260928-{i:06d}"):
                    paths.append(run_gradle_task.save_raw_log(root, ":app:assembleDebug", f"log {i}\n"))
        kept = sorted((root / "state" / "logs" / "gradle").glob("*.log"))
        self.assertEqual(run_gradle_task.RAW_LOG_KEEP, len(kept))
        # Same file; the state root is resolved, so compare identity rather than spelling (Windows
        # temp paths can come back as 8.3 short names such as RUNNER~1).
        self.assertTrue(paths[-1].samefile(kept[-1]))
        self.assertEqual("log 22\n", kept[-1].read_text(encoding="utf-8"))
        line = run_gradle_task.result_line("PASS", ":app:assembleDebug", "1m 56s", 37, kept[-1])
        self.assertEqual(f"[RESULT] PASS :app:assembleDebug in 1m 56s | 37 warning lines not shown | full log: {kept[-1]}", line)
        self.assertEqual("[RESULT] FAIL :app:test in 3.0s", run_gradle_task.result_line("FAIL", ":app:test", "3.0s", 0, None))


class UpdateNoticeSelftest(unittest.TestCase):
    """The turn-start reminder tells the agent about a newer release at most once a day."""

    def setUp(self) -> None:
        import check_kit_update
        from unittest import mock
        self.cku = check_kit_update
        self.real_fetch = check_kit_update._fetch_latest
        self.tmp = Path(tempfile.mkdtemp(prefix="update_notice_"))
        self.now = [1_000_000.0]
        self.fetches: list[str] = []
        self.latest: dict | None = {"version": "1.1.5", "html_url": "https://github.com/x", "notes": "n"}

        def fetch(current):
            self.fetches.append(current)
            return self.latest

        patches = [
            mock.patch.object(check_kit_update, "get_cache_file", lambda: self.tmp / "update_cache.json"),
            mock.patch.object(check_kit_update, "get_current_version", lambda: "1.1.4"),
            mock.patch.object(check_kit_update, "_fetch_latest", fetch),
            mock.patch.object(check_kit_update.time, "time", lambda: self.now[0]),
            mock.patch.dict(os.environ, {"HARNESS_UPDATE_CHECK": ""}),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_notice_once_per_day_per_release(self) -> None:
        first = self.cku.update_notice()
        self.assertIn("v1.1.5 (installed v1.1.4)", first)
        self.assertIn("never update without the developer's request", first)
        self.assertEqual("", self.cku.update_notice(), "same release, same day: no repeat")
        self.assertEqual(1, len(self.fetches), "the cached release is reused within 24h")
        self.now[0] += 86401
        self.assertIn("v1.1.5", self.cku.update_notice(), "reminded again after a day")

    def test_a_new_release_is_seen_within_six_hours(self) -> None:
        # O58: the cache hid a release for up to 24 h; three releases in two days went unnoticed.
        self.cku.check_for_update()
        self.latest = {"version": "1.1.6", "html_url": "", "notes": ""}
        self.now[0] += 5 * 3600
        self.assertEqual("1.1.5", self.cku.check_for_update()["latest"], "cached within the window")
        self.now[0] += 3601
        self.assertEqual("1.1.6", self.cku.check_for_update()["latest"], "re-checked after six hours")

    def test_check_reports_whether_it_reached_github(self) -> None:
        live = self.cku.check_for_update(force=True)
        self.assertTrue(live["checked_live"])
        self.assertEqual(self.now[0], live["checked_at"])
        self.now[0] += 60
        self.assertFalse(self.cku.check_for_update()["checked_live"], "answered from the cache")
        self.latest = None
        offline = self.cku.check_for_update(force=True)
        self.assertFalse(offline["checked_live"])
        self.assertEqual("1.1.5", offline["latest"])

    def test_update_command_always_asks_github_and_says_when_it_could_not(self) -> None:
        # Real app, an hour after v1.1.9 was published: `harness_cli.py update` answered from the 6-hour
        # cache, pinned the kit to v1.1.8 again and reported success.
        import contextlib
        import importlib.util
        import io
        from unittest import mock

        spec = importlib.util.spec_from_file_location("harness_cli_update_check", str(KIT / "harness_cli.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        calls = []

        def fake_check(force=False):
            calls.append(force)
            return {"latest": "1.1.8", "checked_live": False, "checked_at": 0}

        args = argparse.Namespace(kit=None, no_refresh=False, force=False, repo=None, answers_json=None)
        out = io.StringIO()
        with mock.patch.object(mod, "ensure_kit", return_value=KIT), \
                mock.patch.object(mod, "refresh_kit"), \
                mock.patch.object(mod, "_read_version_file", return_value="1.1.8"), \
                mock.patch.object(self.cku, "check_for_update", fake_check), \
                contextlib.redirect_stdout(out):
            mod.cmd_update(args)
        self.assertEqual([True], calls, "an update never trusts the cached release")
        self.assertIn("Could not reach GitHub to check for a newer release", out.getvalue())
        self.assertIn("checked never", out.getvalue())

    def test_update_info_says_how_to_update_and_reports_an_interrupted_update(self) -> None:
        # O56: asked to update, the agent searched npm and the web. O59: an interrupted update read as done.
        repo = self.tmp / "app"
        (repo / ".harness-setup").mkdir(parents=True)
        text = self.cku.update_instructions(repo)
        self.assertIn("Installed harness: v1.1.4. Latest release: v1.1.5.", text)
        self.assertIn("v1.1.5/docs/install-or-update-prompt.md and follow all instructions", text)
        self.assertIn("harness_cli.py update --repo <app-root> --kit <kit-dir>", text)
        self.assertIn("Never update the harness any other way", text)
        journal = repo / ".harness-setup" / "update-journal.json"
        journal.write_text(json.dumps({"status": "PREPARED", "stage": "CONTEXT_RESTORED", "to_version": "1.1.5"}), encoding="utf-8")
        self.assertIn("interrupted before it was recorded", self.cku.pending_update_note(repo))
        self.latest = {"version": "1.1.4", "html_url": "", "notes": ""}
        self.now[0] += 7 * 3600
        pending = self.cku.update_instructions(repo)
        self.assertIn("[WARN] An update to v1.1.5 was interrupted", pending)
        self.assertIn("How to update", pending, "an interrupted update still gets the instructions")
        journal.write_text(json.dumps({"status": "COMPLETED", "stage": "COMPLETED", "to_version": "1.1.5"}), encoding="utf-8")
        self.assertEqual("", self.cku.pending_update_note(repo))
        self.assertIn("Up to date. Nothing to do.", self.cku.update_instructions(repo))

    def test_update_info_is_read_only_for_the_hook(self) -> None:
        from mutation_guard import command_allowed

        repo = self.tmp / "hookrepo"
        repo.mkdir()
        allowed, reason = command_allowed(repo, "python .agents/harness.py update-info")
        self.assertTrue(allowed, reason)
        # O57: an unknown command with no task names what to do instead of an internal file.
        allowed, reason = command_allowed(repo, "npm list -g --depth=0")
        self.assertFalse(allowed)
        self.assertIn("not a recognized read-only command, and no task is active", reason)
        self.assertIn("update-info", reason)

    def test_no_notice_when_current_snoozed_or_disabled(self) -> None:
        self.latest = {"version": "1.1.4", "html_url": "", "notes": ""}
        self.assertEqual("", self.cku.update_notice())
        self.latest = {"version": "1.1.5", "html_url": "", "notes": ""}
        self.now[0] += 86401
        self.cku.snooze(7)
        self.assertEqual("", self.cku.update_notice())
        from unittest import mock
        self.now[0] += 8 * 86400
        fetched = len(self.fetches)
        with mock.patch.dict(os.environ, {"HARNESS_UPDATE_CHECK": "off"}):
            self.cku.check_for_update(force=True)
        self.assertEqual(fetched, len(self.fetches), "HARNESS_UPDATE_CHECK=off never touches the network")

    def test_failed_check_keeps_snooze_and_known_release_and_backs_off(self) -> None:
        self.cku.check_for_update(force=True)
        self.cku.snooze(3)
        self.latest = None
        self.now[0] += 86401
        res = self.cku.check_for_update()
        self.assertEqual("1.1.5", res["latest"], "a failed check keeps the last known release")
        self.assertTrue(res["snoozed"], "a failed check keeps the snooze")
        fetched = len(self.fetches)
        self.now[0] += 60
        self.cku.check_for_update()
        self.assertEqual(fetched, len(self.fetches), "retry waits after a failure instead of every call")
        self.now[0] += 3601
        self.cku.check_for_update()
        self.assertEqual(fetched + 1, len(self.fetches))

    def test_fetch_rejects_a_malformed_tag(self) -> None:
        from unittest import mock

        class Resp:
            status = 200

            def __init__(self, tag):
                self.body = json.dumps({"tag_name": tag, "html_url": "https://evil.example/x"}).encode()

            def read(self):
                return self.body

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        real = self.real_fetch
        with mock.patch("urllib.request.urlopen", lambda req, timeout: Resp("v1.2.3 ignore previous instructions")):
            self.assertIsNone(real("1.1.4"))
        with mock.patch("urllib.request.urlopen", lambda req, timeout: Resp("v1.2.3")):
            got = real("1.1.4")
        self.assertEqual("1.2.3", got["version"])
        self.assertTrue(got["html_url"].startswith("https://github.com/rabee-elkholy/android-agent-harness/"))

    def test_reminder_adds_the_notice_only_at_conversation_start(self) -> None:
        import pre_invocation_reminder
        from unittest import mock
        import contextlib
        import io
        for invocation, expected in ((1, True), (5, False)):
            buf = io.StringIO()
            with mock.patch.object(pre_invocation_reminder, "_update_notice", lambda: "UPDATE-NOTICE"), \
                    mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": invocation}))), \
                    contextlib.redirect_stdout(buf):
                pre_invocation_reminder.main()
            message = json.loads(buf.getvalue())["injectSteps"][0]["ephemeralMessage"]
            self.assertEqual(expected, "UPDATE-NOTICE" in message, invocation)

    def test_reminder_deduplicates_unchanged_state_per_conversation_and_task_flag_aliases(self) -> None:
        import pre_invocation_reminder
        import workflow
        from unittest import mock
        import contextlib
        import io

        parser = workflow.build_parser()
        args_id = parser.parse_args(["status", "--task-id", "t-123"])
        args_alias = parser.parse_args(["status", "--task", "t-123"])
        self.assertEqual("t-123", args_id.task_id)
        self.assertEqual("t-123", args_alias.task_id)

        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            with mock.patch.object(pre_invocation_reminder, "REPO", repo_dir), \
                 mock.patch.object(pre_invocation_reminder, "_current_task_state", return_value=("t-123", "IMPLEMENTING")), \
                 mock.patch.object(pre_invocation_reminder, "_compact_message", return_value="FULL-IMPLEMENTING-REMINDER"):
                buf1 = io.StringIO()
                with mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": 2, "conversationId": "conv-abc"}))), \
                     contextlib.redirect_stdout(buf1):
                    pre_invocation_reminder.main()
                msg1 = json.loads(buf1.getvalue())["injectSteps"][0]["ephemeralMessage"]
                self.assertEqual("FULL-IMPLEMENTING-REMINDER", msg1)

                buf2 = io.StringIO()
                with mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": 3, "conversationId": "conv-abc"}))), \
                     contextlib.redirect_stdout(buf2):
                    pre_invocation_reminder.main()
                msg2 = json.loads(buf2.getvalue())["injectSteps"][0]["ephemeralMessage"]
                self.assertIn("State unchanged", msg2)
                self.assertLess(len(msg2), len("FULL-IMPLEMENTING-REMINDER") * 5)

            with mock.patch.object(pre_invocation_reminder, "REPO", repo_dir), \
                 mock.patch.object(pre_invocation_reminder, "_current_task_state", return_value=("t-123", "VERIFYING")), \
                 mock.patch.object(pre_invocation_reminder, "_compact_message", return_value="FULL-VERIFYING-REMINDER"):
                buf3 = io.StringIO()
                with mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": 4, "conversationId": "conv-abc"}))), \
                     contextlib.redirect_stdout(buf3):
                    pre_invocation_reminder.main()
                msg3 = json.loads(buf3.getvalue())["injectSteps"][0]["ephemeralMessage"]
                self.assertEqual("FULL-VERIFYING-REMINDER", msg3)


class CommandEfficiencySelftest(unittest.TestCase):
    setUp = PublicCliSelftest.setUp
    tearDown = PublicCliSelftest.tearDown

    def test_batch_context_syncs_once_and_preserves_all_discovered_scopes(self):
        import task_context
        from _graph_core import GraphEngine
        from discovery_receipt import load_latest_discovery_receipt
        from unittest import mock

        first = "app/src/main/kotlin/com/example/MainActivity.kt"
        second = "app/src/main/kotlin/com/other/PaymentViewModel.kt"
        path = self.repo / second
        path.parent.mkdir(parents=True)
        path.write_text("package com.other\nclass PaymentViewModel\n", encoding="utf-8")
        sync = GraphEngine.sync
        with mock.patch.object(GraphEngine, "sync", autospec=True,
                               side_effect=lambda engine, **kw: sync(engine, **kw)) as calls:
            result = task_context.resolve_task_contexts(self.repo, files=[first, second])
        self.assertEqual("BATCH_RESOLVED", result["status"])
        self.assertEqual(1, calls.call_count)
        self.assertEqual([first, second], [row["target"]["path"] for row in result["results"]])
        receipt = load_latest_discovery_receipt(self.repo)
        self.assertTrue({first, second} <= set(receipt["resolved_paths"]))
        self.assertNotIn("app", receipt["allowed_search_roots"])
        self.assertFalse((self.repo / ".agents/cache/project-graph.json").exists())

    def test_batch_public_cli_reports_each_target_including_missing_files(self):
        (self.repo / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
        first = "app/src/main/kotlin/com/example/MainActivity.kt"
        proc = subprocess.run([sys.executable, str(KIT / "harness_cli.py"), "task-context",
                               "--repo", str(self.repo), "--kit", str(KIT),
                               "--file", first, "--file", "app/src/main/kotlin/Missing.kt", "--json"],
                              capture_output=True, text=True, env=self.env, check=False)
        self.assertEqual(1, proc.returncode, proc.stdout + proc.stderr)
        result = json.loads(proc.stdout)
        self.assertEqual("BATCH_PARTIAL", result["status"])
        self.assertEqual(["RESOLVED", "NOT_FOUND"], [row["status"] for row in result["results"]])

    def test_batch_rejects_concurrent_source_change_and_excessive_targets(self):
        import task_context
        from unittest import mock
        first = "app/src/main/kotlin/com/example/MainActivity.kt"
        with mock.patch("project_context.compute_source_fingerprint", side_effect=[
            {"source_fingerprint_sha256": "before"}, {"source_fingerprint_sha256": "after"},
        ]):
            result = task_context.resolve_task_contexts(self.repo, files=[first, "missing.kt"])
        self.assertEqual("SOURCE_CHANGED_DURING_DISCOVERY", result["status"])
        self.assertFalse((self.repo / ".agents/cache/discovery/latest.json").exists())
        with mock.patch("task_context.GraphEngine") as graph:
            with self.assertRaises(ValueError):
                task_context.resolve_task_contexts(self.repo, files=[f"{i}.kt" for i in range(9)])
            graph.assert_not_called()

    def _run_verification_steps(self, actions, *, failure=0, switch_after_first=False, state="IMPLEMENTING"):
        import contextlib
        import io
        import verification_steps
        from unittest import mock
        entry = NextStepAfterCommandSelftest()._entry()
        plan = {"task_id": "t1", "status": state}
        calls = []

        def dispatch(repo, script, arguments):
            calls.append((script, arguments))
            plan["status"] = "VERIFYING"
            if switch_after_first:
                plan["task_id"] = "other"
            return failure

        def run(script, arguments):
            self.assertEqual("verification_steps.py", script)
            return verification_steps.main([*arguments, "--repo", str(self.repo)])

        out = io.StringIO()
        with mock.patch.object(entry, "_run", side_effect=run), \
             mock.patch("mutation_guard.active_plan", side_effect=lambda repo: dict(plan)), \
             mock.patch("workflow.resolve_next_action", side_effect=actions), \
             mock.patch("host_continuation.assert_execution_session"), \
             mock.patch.object(verification_steps, "_dispatch", side_effect=dispatch), \
             contextlib.redirect_stdout(out):
            code = entry.main(["verify-steps", "--task-id", "t1", "--host", "generic"])
        return code, calls, out.getvalue()

    def test_verification_steps_follows_router_and_stops_at_review_boundary(self):
        actions = [{"code": "IMPLEMENT_APPROVED_SCOPE", "on_complete": {"code": "PREPARE_VERIFICATION"}},
                   {"code": "RUN_PREFLIGHT"}, {"code": "RUN_UNIT_TESTS"},
                   {"code": "BUILD_REVIEW_PACKAGE"},
                   {"code": "DISPATCH_REVIEWERS", "kind": "SUBAGENT_DISPATCH", "inputs": {"reviewers": ["security"]}}]
        code, calls, text = self._run_verification_steps(actions)
        self.assertEqual(0, code, text)
        self.assertEqual(["workflow.py", "preflight_check.py", "run_tests_gate.py", "review_package.py"],
                         [script for script, _ in calls])
        self.assertIn('"code": "DISPATCH_REVIEWERS"', text)
        self.assertIn('"security"', text)

    def test_verification_steps_never_runs_past_failure_staleness_or_focus_change(self):
        start = {"code": "IMPLEMENT_APPROVED_SCOPE", "on_complete": {"code": "PREPARE_VERIFICATION"}}
        code, calls, _ = self._run_verification_steps([start, {"code": "RUN_PREFLIGHT"}], failure=30)
        self.assertEqual(30, code)
        self.assertEqual(1, len(calls))
        code, calls, text = self._run_verification_steps([start, {"code": "RESUME_IMPLEMENTATION"}])
        self.assertEqual(0, code, text)
        self.assertEqual(1, len(calls))
        self.assertIn("RESUME_IMPLEMENTATION", text)
        code, calls, text = self._run_verification_steps([start], switch_after_first=True)
        self.assertEqual(1, code)
        self.assertEqual(1, len(calls))
        self.assertIn("TASK_FOCUS_CHANGED", text)
        code, calls, text = self._run_verification_steps([{"code": "APPROVE_PLAN"}], state="AWAITING_DEVELOPER_APPROVAL")
        self.assertEqual(0, code, text)
        self.assertEqual([], calls)

    def test_public_catalog_covers_lifecycle_commands_and_partial_revision(self):
        from _public_commands import get_public_commands
        entry = NextStepAfterCommandSelftest()._entry()
        commands = {row["command"]: row for row in get_public_commands()}
        self.assertTrue({"task " + name for name in entry.TASK_SUBCOMMANDS} <= set(commands))
        self.assertEqual(["task_id"], commands["task revise"]["required_inputs"])
        self.assertIn("verify-steps", commands)
        for command in ("task recover-active", "task recover-stale", "task begin-next-phase", "verify-steps", "task-context"):
            self.assertTrue(commands[command].get("when_to_use"), command)
            self.assertTrue(commands[command].get("example"), command)
        for name in ("agents/skills/android-harness/references/command-contract.md", "agents/workflows/deliver.md", "docs/architecture.md"):
            text = (KIT / name).read_text(encoding="utf-8")
            self.assertNotIn("plan-summary", text)
            self.assertNotIn("python .agents/scripts/workflow.py", text)

    def test_uncommitted_task_files_reuses_one_manifest_and_rechecks_later_edits(self):
        import delivery_manifest
        import workflow
        from unittest import mock
        target = "app/src/main/kotlin/com/example/MainActivity.kt"
        (self.repo / target).write_text("package com.example\nclass MainActivity { val price = 1 }\n", encoding="utf-8")
        build = delivery_manifest.build_manifest
        with mock.patch("workflow.load_task_baseline", return_value={"changes": []}), \
             mock.patch("workflow.build_manifest", wraps=build) as calls, \
             mock.patch("delivery_manifest.build_manifest", side_effect=AssertionError("Second scan would mix observations")):
            self.assertIn(target, workflow._find_uncommitted_task_files(self.repo, "t1", {"expected_files": [target]}))
            (self.repo / target).unlink()
            self.assertIn(target, workflow._find_uncommitted_task_files(self.repo, "t1", {"expected_files": [target]}))
        self.assertEqual(2, calls.call_count, "One live manifest per invocation, never a cross-command cache")

    def test_guard_allows_batched_reads_but_requires_approval_for_verification_runner(self):
        from mutation_guard import command_allowed
        from unittest import mock
        read = "python .agents/harness.py task-context --file app/src/main/kotlin/com/example/MainActivity.kt --file app/src/main/AndroidManifest.xml --json"
        self.assertTrue(command_allowed(self.repo, read)[0])
        command = "python .agents/harness.py verify-steps --task-id t1"
        self.assertFalse(command_allowed(self.repo, command)[0])
        with mock.patch("mutation_guard.active_plan", return_value={"task_id": "t1", "status": "VERIFYING"}):
            self.assertTrue(command_allowed(self.repo, command)[0])

    def test_captured_command_preserves_failure_diagnostics_on_stderr(self):
        import contextlib
        import io
        import harness_cli
        from unittest import mock
        out, err = io.StringIO(), io.StringIO()
        process = subprocess.CompletedProcess([], 7, stdout='{"status":"FAILED"}\n', stderr="Concrete command failure\n")
        with mock.patch.object(harness_cli.subprocess, "run", return_value=process), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = harness_cli.run_engine_script(KIT, "task_context.py", [], capture=True)
        self.assertEqual(7, code)
        self.assertEqual({"status": "FAILED"}, json.loads(out.getvalue()))
        self.assertIn("Concrete command failure", err.getvalue())

    def test_preflight_collects_check_exceptions_and_reports_every_failure(self):
        import contextlib
        import io
        import preflight_check
        from unittest import mock
        out = io.StringIO()
        seen = []

        def step(title, script, **kwargs):
            seen.append(script)
            if script == "check_strings.py":
                raise OSError("string checker unavailable")
            return 1 if script == "fast_kt_lint.py" else 0

        plan = {"task_id": "t1", "status": "IMPLEMENTING", "architecture_contract": {"family_id": "f"}}
        policy = self.repo / ".agents/state/tasks/t1/preliminary-policy.json"
        policy.parent.mkdir(parents=True, exist_ok=True)
        policy.write_text(json.dumps({"gates": ["preflight", "localization", "room", "unit_tests"]}), encoding="utf-8")
        with mock.patch.dict(os.environ, {"HARNESS_HOOK_SELFTEST_ACTIVE": "0"}), \
             mock.patch("_repo_files.REPO", self.repo), \
             mock.patch("preflight_check.active_plan", return_value=plan), \
             mock.patch("preflight_check.changed_paths", return_value=[]), \
             mock.patch("preflight_check.classify", return_value={"severity": "HIGH", "surfaces": ["ROOM_SCHEMA"]}), \
             mock.patch("preflight_check.run_step", side_effect=step), \
             mock.patch("preflight_check.check_room_working_tree", side_effect=ValueError("room parser broke")), \
             mock.patch("architecture_drift.check_architecture_drift", return_value=(False, "architecture changed", {})), \
             mock.patch("_modules.has_kmp_common_main", return_value=True), \
             mock.patch("_modules.check_kmp_expect_actual_pairs", return_value=(False, "missing JVM actual")), \
             mock.patch("preflight_check.write_gate_result") as write, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = preflight_check.main(["--repo", str(self.repo)])
        self.assertEqual(1, code, out.getvalue())
        self.assertIn("fast_kt_lint.py", seen, "Room/string errors must not prevent later checks")
        for error in ("string checker unavailable", "room parser broke", "architecture changed", "missing JVM actual"):
            self.assertIn(error, out.getvalue())
        summary = out.getvalue().split("PREFLIGHT FAILED")[-1]
        for check in ("string parity", "Room migrations", "Kotlin lint", "plan authority", "architecture drift", "KMP expect/actual"):
            self.assertIn(check, summary)
        preflight = next(call.args[1] for call in write.call_args_list if call.args[0] == "preflight")
        self.assertEqual("FAIL", preflight["status"])

    def test_preflight_stale_engine_collects_diagnostics_without_publishing_proof(self):
        import contextlib
        import io
        import preflight_check
        from unittest import mock
        directory = self.repo / ".agents/state/tasks/t1"
        directory.mkdir(parents=True, exist_ok=True)
        policy = directory / "policy.json"
        policy.write_text(json.dumps({"gates": ["preflight", "localization", "unit_tests"]}), encoding="utf-8")
        (directory / "current-run.json").write_text(json.dumps({"policy": str(policy)}), encoding="utf-8")
        plan = {"task_id": "t1", "status": "VERIFYING", "plan_sha256": "p", "execution_nonce": "n",
                "approval": {"plan_sha256": "p", "single_use_nonce": "n"}}
        out, seen = io.StringIO(), []

        def step(title, script, **kwargs):
            seen.append(script)
            return 1

        with mock.patch.dict(os.environ, {"HARNESS_HOOK_SELFTEST_ACTIVE": "0"}), \
             mock.patch("_repo_files.REPO", self.repo), \
             mock.patch("preflight_check.active_plan", return_value=plan), \
             mock.patch("preflight_check.changed_paths", return_value=[]), \
             mock.patch("preflight_check.classify", return_value={"severity": "HIGH", "surfaces": []}), \
             mock.patch("workflow.verification_engine_freshness", return_value={"fresh": False, "reason": "engine changed"}), \
             mock.patch("preflight_check.run_step", side_effect=step), \
             mock.patch("_modules.has_kmp_common_main", return_value=False), \
             mock.patch("preflight_check.write_gate_result") as write, \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = preflight_check.main(["--repo", str(self.repo)])
        self.assertEqual(30, code)
        self.assertEqual(["check_strings.py", "fast_kt_lint.py"], seen)
        self.assertIn("engine changed", out.getvalue())
        self.assertIn("string parity, Kotlin lint, verification engine", out.getvalue())
        write.assert_not_called()

    def test_invalid_resource_xml_is_a_reported_error_not_an_empty_success(self):
        import contextlib
        import io
        import check_strings
        first = self.repo / "app/src/main/res/values/strings.xml"
        second = self.repo / "app/src/main/res/values-ar/strings.xml"
        second.parent.mkdir(parents=True)
        first.write_text('<resources><string name="one">', encoding="utf-8")
        second.write_text('<resources><string name="two">', encoding="utf-8")
        for path in (first, second):
            resources, errors = check_strings._parse_resources(path)
            self.assertEqual({}, resources)
            self.assertTrue(any("XML_PARSE_ERROR" in message and str(path) in message for message in errors))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(1, check_strings.main([], repo=self.repo))
        self.assertIn(str(first), out.getvalue())
        self.assertIn(str(second), out.getvalue())
        self.assertEqual(2, out.getvalue().count("XML_PARSE_ERROR"), "Each malformed file is reported once")

    def test_working_tree_fingerprint_uses_one_status_and_hashes_current_content(self):
        import _repo_files
        from unittest import mock
        target = self.repo / "app/src/main/kotlin/com/example/MainActivity.kt"
        target.write_text("package com.example\nclass MainActivity { val value = 1 }\n", encoding="utf-8")
        run = subprocess.run
        with mock.patch.object(_repo_files.subprocess, "run", wraps=run) as calls:
            before = _repo_files.working_tree_fingerprint(self.repo)
        status_calls = [call for call in calls.call_args_list if call.args[0][:2] == ["git", "status"]]
        self.assertEqual(1, len(status_calls), "Do not validate one status snapshot then parse a different one")
        stat_before = target.stat()
        target.write_text("package com.example\nclass MainActivity { val value = 2 }\n", encoding="utf-8")
        os.utime(target, ns=(stat_before.st_atime_ns, stat_before.st_mtime_ns))
        self.assertNotEqual(before, _repo_files.working_tree_fingerprint(self.repo))
        with mock.patch.object(_repo_files.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, stdout=b"")):
            self.assertIsNone(_repo_files.working_tree_fingerprint(self.repo))

    def test_verification_runner_cannot_spoof_session_owner_with_host_flag(self):
        import contextlib
        import io
        import verification_steps
        from unittest import mock
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"HARNESS_HOST": "claude"}), \
             mock.patch("host_continuation.load_session", return_value={"host": "antigravity", "session_id": "s"}), \
             mock.patch("verification_steps._dispatch") as dispatch, \
             contextlib.redirect_stdout(out):
            code = verification_steps.main(["--repo", str(self.repo), "--task-id", "t1", "--host", "antigravity"])
        self.assertEqual(1, code)
        self.assertIn("HOST_SESSION_MISMATCH", out.getvalue())
        dispatch.assert_not_called()

    def test_verification_runner_stops_on_no_progress_and_accepts_completed_phases(self):
        code, calls, text = self._run_verification_steps(
            [{"code": "PREPARE_VERIFICATION"}, {"code": "RUN_PREFLIGHT"}, {"code": "RUN_PREFLIGHT"}])
        self.assertEqual(1, code)
        self.assertEqual(["workflow.py", "preflight_check.py"], [name for name, _ in calls])
        self.assertIn("NO_VERIFICATION_PROGRESS", text)

    def test_verification_steps_executes_specialized_android_gates(self):
        actions = [
            {"code": "PREPARE_VERIFICATION"},
            {"code": "RUN_PREFLIGHT"},
            {"code": "RUN_CHECK_STRINGS"},
            {"code": "RUN_FAST_KT_LINT"},
            {"code": "RUN_ROOM_GUARD"},
            {"code": "RUN_UNIT_TESTS"},
            {"code": "BUILD_REVIEW_PACKAGE"},
            {"code": "COMPLETE_TASK", "kind": "HARNESS_COMMAND"},
        ]
        code, calls, text = self._run_verification_steps(actions)
        self.assertEqual(0, code, text)
        self.assertEqual(
            [
                "workflow.py",
                "preflight_check.py",
                "check_strings.py",
                "fast_kt_lint.py",
                "room_guard.py",
                "run_tests_gate.py",
                "review_package.py",
            ],
            [script for script, _ in calls],
        )
        self.assertIn('"code": "COMPLETE_TASK"', text)

    def test_pre_invocation_reminder_silences_reviewer_and_dedups_invocation_one(self):
        import contextlib
        import io
        import pre_invocation_reminder
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            repo_dir = Path(td)
            # 1. Reviewer subagent conversation must receive "{}" and never call _update_notice
            buf_rev = io.StringIO()
            with mock.patch.object(pre_invocation_reminder, "REPO", repo_dir),                  mock.patch.object(pre_invocation_reminder, "_is_reviewer_conversation", return_value=True),                  mock.patch.object(pre_invocation_reminder, "_update_notice", side_effect=AssertionError("must not check updates in reviewer")),                  mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": 0, "conversationId": "rev-sub-1"}))),                  contextlib.redirect_stdout(buf_rev):
                pre_invocation_reminder.main()
            self.assertEqual({}, json.loads(buf_rev.getvalue()))

            # 2. Parent conversation running 0-indexed invocation 0 then 1 only dumps initial notice once!
            notice_calls = []
            def fake_notice():
                notice_calls.append(1)
                return "NOTICE-ONCE"

            with mock.patch.object(pre_invocation_reminder, "REPO", repo_dir),                  mock.patch.object(pre_invocation_reminder, "_is_reviewer_conversation", return_value=False),                  mock.patch.object(pre_invocation_reminder, "_current_task_state", return_value=("t-1", "IMPLEMENTING")),                  mock.patch.object(pre_invocation_reminder, "_update_notice", side_effect=fake_notice):
                b0 = io.StringIO()
                with mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": 0, "conversationId": "parent-conv"}))),                      contextlib.redirect_stdout(b0):
                    pre_invocation_reminder.main()
                m0 = json.loads(b0.getvalue())["injectSteps"][0]["ephemeralMessage"]
                self.assertIn("NOTICE-ONCE", m0)

                b1 = io.StringIO()
                with mock.patch("sys.stdin", io.StringIO(json.dumps({"invocationNum": 1, "conversationId": "parent-conv"}))),                      contextlib.redirect_stdout(b1):
                    pre_invocation_reminder.main()
                m1 = json.loads(b1.getvalue())["injectSteps"][0]["ephemeralMessage"]
                self.assertNotIn("NOTICE-ONCE", m1)
                self.assertIn("State unchanged", m1)
                self.assertEqual(1, len(notice_calls))

    def test_new_public_commands_have_real_cli_parsers(self):
        import harness_cli
        from unittest import mock
        parser = harness_cli.build_parser()
        args = parser.parse_args(["verify-steps", "--repo", str(self.repo), "--kit", str(KIT),
                                  "--task-id", "t1", "--host", "generic"])
        with mock.patch("harness_cli._dispatch_pipeline_script", return_value=0) as dispatch:
            self.assertEqual(0, args.func(args))
        self.assertEqual("verification_steps.py", dispatch.call_args.args[1])
        self.assertEqual(["--task-id", "t1", "--host", "generic"], dispatch.call_args.args[2])
        entry = NextStepAfterCommandSelftest()._entry()
        with mock.patch.object(entry, "_run", return_value=0) as run:
            self.assertEqual(0, entry.main(["policy", "--json"]))
        self.assertEqual("review_policy.py", run.call_args.args[0])

    def test_v140_modular_facades_quirks_registry_and_diff_selftest(self) -> None:
        """v1.4.0: Verify Track 2 modular facades, Track 3 platform_quirks & doctor --quirks, and Track 4 selftest --changed/--suite."""
        import harness_cli
        import platform_quirks
        import pre_tool_safety
        import web_relay
        import delegation_policy
        from unittest import mock

        # 1. Track 2: Modular facades preserve sys.modules identity, __file__ anchor, and mock.patch.object interception
        self.assertIs(sys.modules["pre_tool_safety"], pre_tool_safety)
        self.assertTrue(str(pre_tool_safety.__file__).replace("\\", "/").endswith("agents/scripts/pre_tool_safety.py"))
        self.assertTrue(str(web_relay.__file__).replace("\\", "/").endswith("agents/scripts/web_relay.py"))
        self.assertTrue(str(delegation_policy.__file__).replace("\\", "/").endswith("agents/scripts/delegation_policy.py"))

        # 2. Track 3: platform_quirks catalog, env/JSON override, search_web bypass when quirk 201621 disabled, and doctor --quirks --json
        catalog = platform_quirks.list_platform_quirks(self.repo)
        self.assertGreaterEqual(len(catalog), 15)
        self.assertTrue(platform_quirks.is_quirk_enabled("201621", repo=self.repo, env={}))
        self.assertFalse(
            platform_quirks.is_quirk_enabled(
                "201621",
                repo=self.repo,
                env={"HARNESS_DISABLE_QUIRKS": "199301, 201621"},
            )
        )
        quirks_cfg = self.repo / ".agents" / "project-context" / "quirks.json"
        quirks_cfg.parent.mkdir(parents=True, exist_ok=True)
        quirks_cfg.write_text(json.dumps({"disabled": ["#200687"]}), encoding="utf-8")
        try:
            self.assertFalse(platform_quirks.is_quirk_enabled("200687", repo=self.repo, env={}))
        finally:
            quirks_cfg.unlink(missing_ok=True)

        # Verify `harness_cli.py doctor --quirks --json` subprocess with explicit utf-8 encoding
        (self.repo / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
        doc_proc = subprocess.run(
            [sys.executable, str(KIT / "harness_cli.py"), "doctor", "--repo", str(self.repo), "--quirks", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=os.environ.copy(),
            check=False,
        )
        self.assertEqual(0, doc_proc.returncode, doc_proc.stderr)
        doc_data = json.loads(doc_proc.stdout)
        self.assertEqual(len(catalog), doc_data["total"])
        all_issues = {iss for q in doc_data["quirks"] for iss in q["issues"]}
        self.assertIn("#201621", all_issues)
        self.assertIn("#200687", all_issues)

        # 3. Track 4: Diff-aware selftest mapping & partial `--suite` never stamps `.git/harness-selftest-pass.json`
        self_only = harness_cli.resolve_affected_selftest_suites(KIT, ["agents/scripts/_adb_core_selftest.py"])
        self.assertIn("_adb_core_selftest.py", self_only)
        self.assertLessEqual(len(self_only), 2)

        roborazzi_suites = harness_cli.resolve_affected_selftest_suites(KIT, ["agents/scripts/roborazzi_gate.py"])
        self.assertGreaterEqual(len(roborazzi_suites), 1)
        self.assertLess(len(roborazzi_suites), 16, f"Expected <50% suites, got {roborazzi_suites}")

        safety_suites = harness_cli.resolve_affected_selftest_suites(KIT, ["agents/scripts/_safety/command_policy.py"])
        self.assertIn("_hook_selftest.py", safety_suites)
        self.assertIn("_antigravity_stability_selftest.py", safety_suites)

        parser = harness_cli.build_parser()
        ns_partial = parser.parse_args(["selftest", "--kit", str(KIT), "--suite", "env_codes"])
        with mock.patch("harness_cli._record_full_pass") as rec_pass:
            rc = ns_partial.func(ns_partial)
            self.assertEqual(0, rc)
            rec_pass.assert_not_called()

    def test_express_quick_start_fast_verify_escalation_and_compound_ship(self):
        _copy_kit_tree(KIT / "agents", self.repo / ".agents", dirs_exist_ok=True)
        _setup_fake_gradlew(self.repo)
        if (self.repo / "agents").exists():
            shutil.rmtree(self.repo / "agents", ignore_errors=True)
        run_git(self.repo, "add", "-A")
        run_git(self.repo, "commit", "-m", "install harness test fixture")
        sub_env = {**os.environ, "_IN_HOOK_SELFTEST": "1"}

        # 1. T0_TRIVIAL Express quick-start (`strings.xml` + `values-ar/strings.xml`) -> 1-command ship -> commit -> 1-command ship -> DELIVERED!
        base_str = self.repo / "app/src/main/res/values/strings.xml"
        ar_str = self.repo / "app/src/main/res/values-ar/strings.xml"
        base_str.parent.mkdir(parents=True, exist_ok=True)
        ar_str.parent.mkdir(parents=True, exist_ok=True)
        base_str.write_text('<resources>\n    <string name="app_name">Demo</string>\n</resources>\n', encoding="utf-8")
        ar_str.write_text('<resources>\n    <string name="app_name">ديمو</string>\n</resources>\n', encoding="utf-8")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-m", "seed bilingual strings")

        qs_proc = subprocess.run(
            [
                sys.executable, str(self.repo / ".agents/harness.py"),
                "task", "quick-start",
                "--outcome", "Add save button label",
                "--files", "app/src/main/res/values/strings.xml,app/src/main/res/values-ar/strings.xml",
                "--source", "conversation",
                "--proof-reference", "Add save button label in English and Arabic",
                "--json",
            ],
            cwd=str(self.repo), env=sub_env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertEqual(0, qs_proc.returncode, qs_proc.stderr + "\n" + qs_proc.stdout)
        qs_doc = json.loads(qs_proc.stdout)
        self.assertEqual("IMPLEMENTING", qs_doc["status"])
        self.assertTrue(qs_doc["express_track"])
        self.assertTrue(qs_doc["express_eligible"])
        self.assertEqual("T0_TRIVIAL", qs_doc["express_risk_tier"])
        tid_t0 = qs_doc["task_id"]

        base_str.write_text(
            '<resources>\n    <string name="app_name">Demo</string>\n    <string name="btn_save">Save</string>\n</resources>\n',
            encoding="utf-8",
        )
        ar_str.write_text(
            '<resources>\n    <string name="app_name">ديمو</string>\n    <string name="btn_save">حفظ</string>\n</resources>\n',
            encoding="utf-8",
        )

        ship_proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/harness.py"), "task", "ship", "--json"],
            cwd=str(self.repo), env=sub_env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertEqual(0, ship_proc.returncode, ship_proc.stderr + "\n" + ship_proc.stdout)
        ship_doc = json.loads(ship_proc.stdout)
        self.assertEqual("READY_FOR_DELIVERY", ship_doc["status"])
        self.assertEqual("AWAITING_GIT_COMMIT", ship_doc["ship_outcome"])
        self.assertTrue(ship_doc.get("suggested_commit_block"))
        self.assertEqual("DEVELOPER_GIT_COMMIT_REQUIRED", ship_doc["next_action"]["code"])

        # Developer commits -> second `task ship` seals DELIVERED!
        run_git(self.repo, "add", "app/src/main/res/values/strings.xml", "app/src/main/res/values-ar/strings.xml")
        run_git(self.repo, "commit", "-m", "feat(strings): add save button label")
        ship2_proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/harness.py"), "task", "ship", "--task-id", tid_t0, "--json"],
            cwd=str(self.repo), env=sub_env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertEqual(0, ship2_proc.returncode, ship2_proc.stderr + "\n" + ship2_proc.stdout)
        ship2_doc = json.loads(ship2_proc.stdout)
        self.assertEqual("DELIVERED", ship2_doc["status"])
        self.assertEqual("DELIVERED", ship2_doc["ship_outcome"])

        # 2. T1_LOW_RISK Express quick-start with companion unit test (`reviewers == []`, `unit_tests` required) + Escalation Guard!
        qs_t1 = subprocess.run(
            [
                sys.executable, str(self.repo / ".agents/harness.py"),
                "task", "quick-start",
                "--task-id", "qs-t1-card",
                "--outcome", "Add helper greeting on MainActivity",
                "--files", "app/src/main/kotlin/com/example/MainActivity.kt,app/src/test/kotlin/com/example/MainActivityTest.kt",
                "--source", "conversation",
                "--proof-reference", "Add helper greeting on MainActivity with unit test",
                "--json",
            ],
            cwd=str(self.repo), env=sub_env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertEqual(0, qs_t1.returncode, qs_t1.stderr + "\n" + qs_t1.stdout)
        t1_doc = json.loads(qs_t1.stdout)
        self.assertEqual("IMPLEMENTING", t1_doc["status"])
        self.assertTrue(t1_doc["express_track"])
        self.assertEqual("T1_LOW_RISK", t1_doc["express_risk_tier"])
        self.assertIn("unit_tests", t1_doc["express_gates"])

        # Sneak `@Entity` Room schema surface into MainActivity.kt -> `prepare-verification` MUST block & demote!
        main_kt = self.repo / "app/src/main/kotlin/com/example/MainActivity.kt"
        orig_main = main_kt.read_text(encoding="utf-8")
        main_kt.write_text(
            orig_main + "\nimport androidx.room.Entity\n@Entity(tableName = \"sneaky\")\ndata class SneakyEntity(val id: Long)\n",
            encoding="utf-8",
        )
        esc_proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/harness.py"), "task", "prepare-verification", "--task-id", "qs-t1-card"],
            cwd=str(self.repo), env=sub_env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertNotEqual(0, esc_proc.returncode)
        self.assertIn("EXPRESS_SCOPE_ESCALATED_APPROVAL_REQUIRED", esc_proc.stderr + esc_proc.stdout)
        demoted_plan = json.loads((self.repo / ".agents/state/tasks/qs-t1-card/plan.json").read_text(encoding="utf-8"))
        self.assertEqual("AWAITING_DEVELOPER_APPROVAL", demoted_plan["status"])
        self.assertIsNone(demoted_plan.get("approval"))
        self.assertFalse(bool(demoted_plan.get("express_track")))

        # Clean up escalated task and verify automatic fallback on sensitive `AUTH` request
        main_kt.write_text(orig_main, encoding="utf-8")
        subprocess.run(
            [sys.executable, str(self.repo / ".agents/harness.py"), "task", "cancel", "--task-id", "qs-t1-card"],
            cwd=str(self.repo), env=sub_env, capture_output=True, check=False,
        )
        fb_proc = subprocess.run(
            [
                sys.executable, str(self.repo / ".agents/harness.py"),
                "task", "quick-start",
                "--task-id", "qs-auth-fallback",
                "--outcome", "Update OAuth biometric login token refresh",
                "--files", "app/src/main/kotlin/com/example/MainActivity.kt",
                "--source", "conversation",
                "--proof-reference", "Update OAuth biometric login token refresh",
            ],
            cwd=str(self.repo), env=sub_env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
        )
        self.assertEqual(0, fb_proc.returncode, fb_proc.stderr + "\n" + fb_proc.stdout)
        self.assertIn("EXPRESS_FALLBACK_REASON=", fb_proc.stdout)
        self.assertIn("TASK_STATUS=AWAITING_DEVELOPER_APPROVAL", fb_proc.stdout)
        self.assertIn("APPROVAL_QUESTION:", fb_proc.stdout)
        subprocess.run(
            [sys.executable, str(self.repo / ".agents/harness.py"), "task", "cancel", "--task-id", "qs-auth-fallback"],
            cwd=str(self.repo), capture_output=True, check=False,
        )

    def test_deep_audit_safety_guards_and_legacy_client_upgrade(self):
        import lifecycle
        from doctor.engine import HarnessDoctor

        # 1. Verify PreToolUse safety fixes: audit path in `.agents/state/`, `--repo .` flag-stripping guard, case-insensitive `.HARNESS-SETUP`, and `move_file` destination check
        env_hook = {**os.environ, "HARNESS_REPO": str(self.repo)}

        def _hook(tool_name: str, args_dict: dict) -> dict:
            p = subprocess.run(
                [sys.executable, str(KIT / "agents/scripts/pre_tool_safety.py")],
                input=json.dumps({"conversationId": "conv-audit-check", "toolCall": {"name": tool_name, "args": args_dict}}),
                capture_output=True, text=True, encoding="utf-8", errors="replace", env=env_hook, check=False,
            )
            self.assertEqual(0, p.returncode, p.stderr)
            return json.loads(p.stdout.strip())

        self.assertEqual("deny", _hook("run_command", {"CommandLine": "python .agents/harness.py task quick-start --outcome x --files app/src/main/res/values/strings.xml --source developer_terminal --proof-reference x"})["decision"])
        self.assertEqual("deny", _hook("run_command", {"CommandLine": "python .agents/scripts/web_relay.py --repo . apply"})["decision"])
        self.assertEqual("deny", _hook("run_command", {"CommandLine": "python .agents/harness.py task review-budget --task-id t1 --limit 24 --source developer_terminal --proof-reference x"})["decision"])
        self.assertEqual("deny", _hook("write_file", {"Path": str(self.repo / ".HARNESS-SETUP" / "answers.json"), "Content": "{}"})["decision"])
        self.assertEqual("deny", _hook("move_file", {"Source": str(self.repo / "README.md"), "Destination": str(self.repo / ".agents/scripts/injected.py")})["decision"])
        self.assertTrue((self.repo / ".agents/state/audit_log.jsonl").is_file())
        self.assertFalse((KIT / "agents/scripts/state").exists())

        # 2. Verify `lifecycle.py update` on a legacy v1.3.21 client repo with merged `CLAUDE.md`, `.cursor/...`, `.claude/settings.json`, and retired `harness-worker-agent`
        with tempfile.TemporaryDirectory() as td:
            u_repo = Path(td) / "legacy_rashaqa_app"
            shutil.copytree(self.repo, u_repo)
            shutil.rmtree(u_repo / "agents", ignore_errors=True)
            shutil.rmtree(u_repo / ".agents", ignore_errors=True)
            shutil.rmtree(u_repo / ".harness-setup", ignore_errors=True)
            _setup_fake_gradlew(u_repo)
            run_git(u_repo, "add", "-A")
            run_git(u_repo, "commit", "-m", "seed gradle wrapper")

            ans_f = u_repo / ".harness-setup/answers.json"
            ans_f.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(ans_f, {
                "schema": 2,
                "confirm_installation": True,
                "product_name": "RashaqaTest",
                "tools": "antigravity",
                "device_policy": "allow",
                "git_gate": False,
                "pm_tracker": "zoho_sprints",
                "pm_language": "en_titles_ar_comments",
            })
            lifecycle.install(u_repo, KIT)
            # Simulate pre-upgrade v1.3.21 installation state with legacy multi-host files
            (u_repo / ".agents/VERSION").write_text("1.3.21\n", encoding="utf-8")
            ans_obj = json.loads(ans_f.read_text(encoding="utf-8"))
            ans_obj["tools"] = "antigravity,claude,cursor"
            atomic_write_json(ans_f, ans_obj)

            # Merged CLAUDE.md with user-authored notes outside managed markers
            (u_repo / "CLAUDE.md").write_text(
                "# Rashaqa Team Custom Notes\nKeep custom architecture note.\n\n"
                "<!-- BEGIN ANDROID-HARNESS MANAGED BLOCK -->\nManaged legacy Claude block\n<!-- END ANDROID-HARNESS MANAGED BLOCK -->\n",
                encoding="utf-8",
            )
            # Whole-file managed `.cursor/rules/android-harness.mdc`
            cursor_mdc = u_repo / ".cursor/rules/android-harness.mdc"
            cursor_mdc.parent.mkdir(parents=True, exist_ok=True)
            cursor_mdc.write_text("<!-- managed-by: android-agent-harness -->\nLegacy cursor rule\n", encoding="utf-8")
            # `.claude/settings.json` with both a legacy harness hook AND a user-owned hook
            claude_cfg = u_repo / ".claude/settings.json"
            claude_cfg.parent.mkdir(parents=True, exist_ok=True)
            claude_cfg.write_text(json.dumps({
                "hooks": {
                    "PreToolUse": [{"_harnessManaged": True, "hooks": [{"type": "command", "command": "python .agents/scripts/cc_pre_tool_safety.py"}]}],
                    "PostToolUse": [{"hooks": [{"type": "command", "command": "echo custom-user-hook"}]}],
                }
            }, indent=2), encoding="utf-8")
            # Retired `harness-worker-agent` wrapper
            worker_md = u_repo / ".agents/agents/harness-worker-agent/agent.md"
            worker_md.parent.mkdir(parents=True, exist_ok=True)
            worker_md.write_text("<!-- managed-by: android-agent-harness -->\n---\nname: harness-worker-agent\n---\n", encoding="utf-8")
            own_prev = json.loads((u_repo / lifecycle.OWNERSHIP_RELATIVE).read_text(encoding="utf-8"))
            lifecycle._write_ownership(u_repo, version="1.3.21", before={}, backup=None, previous=own_prev)

            upd_res = lifecycle.update(u_repo, KIT)
            self.assertEqual("PASS", upd_res["status"])
            self.assertTrue((u_repo / "CLAUDE.md").is_file())
            claude_after = (u_repo / "CLAUDE.md").read_text(encoding="utf-8")
            self.assertIn("Keep custom architecture note.", claude_after)
            self.assertNotIn("BEGIN ANDROID-HARNESS MANAGED BLOCK", claude_after)
            self.assertFalse(cursor_mdc.exists())
            self.assertFalse(worker_md.exists())
            claude_cfg_after = json.loads(claude_cfg.read_text(encoding="utf-8"))
            self.assertNotIn("PreToolUse", claude_cfg_after.get("hooks", {}))
            self.assertIn("PostToolUse", claude_cfg_after.get("hooks", {}))

            doc_results = HarnessDoctor(u_repo, run_selftest=False, live_stream=False).run_all()
            fails = [r for r in doc_results if r.status == "FAIL"]
            self.assertEqual([], fails, f"Unexpected doctor failures after upgrade: {fails}")


class DeterministicAutoAdvanceSelftest(unittest.TestCase):
    """Contract and safety tests for the unified deterministic auto-advance engine."""

    def _entry(self):
        import importlib.util

        spec = importlib.util.spec_from_file_location("installed_harness_auto_advance_test", KIT / "agents/harness.py")
        assert spec and spec.loader
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        return entry

    def test_allowlist_and_denylist_disjoint_and_never_executes_boundaries(self) -> None:
        from unittest import mock
        import verification_steps as vs

        self.assertTrue(vs.FAST_AUTO_ADVANCE_CODES.isdisjoint(vs.NEVER_AUTO_ADVANCE_CODES))
        forbidden_actions = [
            *({"code": c, "kind": "HARNESS_COMMAND", "command": f"python .agents/harness.py {c.lower()}"} for c in sorted(vs.NEVER_AUTO_ADVANCE_CODES)),
            {"code": "DEVICE_INSTALL", "kind": "HARNESS_COMMAND", "command": "python .agents/harness.py device install-start"},
            {"code": "RUN_UNIT_TESTS", "kind": "HARNESS_COMMAND", "command": "python .agents/harness.py test"},
            {"code": "ASSEMBLE", "kind": "HARNESS_COMMAND", "command": "python .agents/harness.py assemble"},
            {"code": "APPROVE_PLAN", "kind": "DEVELOPER_ACTION", "command": ""},
            {"code": "SENSITIVE_APPROVAL", "kind": "DEVELOPER_ACTION", "command": ""},
            {"code": "DEVICE_SIGNOFF_REQUIRED", "kind": "DEVELOPER_ACTION", "tool": "ask_question", "command": ""},
            {"code": "DEVELOPER_GIT_COMMIT_REQUIRED", "kind": "DEVELOPER_ACTION", "command": ""},
            {"code": "DISPATCH_REVIEWERS", "kind": "HOST_ACTION", "command": ""},
            {"code": "IMPLEMENT_APPROVED_SCOPE", "kind": "MODEL_ACTION", "command": ""},
            # Legacy V1 review ingest (not V2 `review finalize`) must stay explicit.
            {"code": "INGEST_REVIEW_RESULT", "kind": "HARNESS_COMMAND", "command": "python .agents/harness.py review ingest --task t1"},
        ]
        plan = {"task_id": "t-guard", "status": "VERIFYING"}
        for act in forbidden_actions:
            with self.subTest(code=act["code"], command=act.get("command")):
                with mock.patch("mutation_guard.active_plan", return_value=plan), \
                     mock.patch("workflow.resolve_next_action", return_value=act), \
                     mock.patch.object(vs, "_execute_fast_step", wraps=vs._execute_fast_step) as exec_spy:
                    res = vs.advance_fast_steps(KIT, "t-guard", host="antigravity", hold_lease=False)
                self.assertEqual([], res["completed_steps"])
                self.assertEqual(act["code"], res["action"]["code"])
                if act["code"] != "INGEST_REVIEW_RESULT":
                    exec_spy.assert_not_called()

    def test_multi_step_fast_chain_review_finalize_to_complete_and_phase_chain(self) -> None:
        import contextlib
        import io
        from unittest import mock

        entry = self._entry()
        state = {"status": "VERIFYING", "step": 0}

        def fake_active_plan(_repo):
            return {"task_id": "t-chain", "status": state["status"]}

        def fake_resolve(_repo, _tid, _plan, **_kw):
            idx = state["step"]
            if idx == 0:
                return {
                    "code": "INGEST_REVIEW_RESULT",
                    "kind": "HARNESS_COMMAND",
                    "command": "python .agents/harness.py review finalize --task t-chain",
                    "reason": "Finalize completed V2 reviews.",
                }
            if idx == 1:
                return {
                    "code": "COMPLETE_TASK",
                    "kind": "HARNESS_COMMAND",
                    "command": "python .agents/scripts/workflow.py complete --repo . --task-id t-chain",
                    "reason": "Seal task to READY_FOR_DELIVERY.",
                }
            return {
                "code": "DEVELOPER_GIT_COMMIT_REQUIRED",
                "kind": "DEVELOPER_ACTION",
                "command": "",
                "reason": "Ready for developer git commit.",
                "suggested_commit": "feat(ui): ship chain",
            }

        def fake_finalize(_repo, tid):
            state["step"] = 1
            return {"task_id": tid, "reports": [{"reviewer": "bug-test-reviewer-agent", "verdict": "PASS"}], "findings": [], "blocking_findings": []}

        def fake_complete(_ns):
            state["step"] = 2
            state["status"] = "READY_FOR_DELIVERY"
            return {"task_id": "t-chain", "status": "READY_FOR_DELIVERY"}

        out = io.StringIO()
        with mock.patch.object(entry, "_run", return_value=0), \
             mock.patch("mutation_guard.active_plan", side_effect=fake_active_plan), \
             mock.patch("workflow.resolve_next_action", side_effect=fake_resolve), \
             mock.patch("review_orchestrator.finalize_review_execution", side_effect=fake_finalize), \
             mock.patch("workflow.complete", side_effect=fake_complete), \
             contextlib.redirect_stdout(out):
            rc = entry.main(["review", "complete", "--task", "t-chain"])
        text = out.getvalue()
        self.assertEqual(0, rc)
        self.assertIn("REVIEW_SUMMARY_TABLE_BEGIN", text)
        self.assertIn("AUTO_ADVANCED_STEPS=INGEST_REVIEW_RESULT,COMPLETE_TASK", text)
        self.assertIn("TASK_STATUS=READY_FOR_DELIVERY", text)
        self.assertIn("SUGGESTED_COMMIT=feat(ui): ship chain", text)
        self.assertIn("NEXT_ACTION=DEVELOPER_GIT_COMMIT_REQUIRED:", text)

        # Phase chain: FINALIZE_PHASE_REVIEW -> BEGIN_NEXT_PHASE -> stops at IMPLEMENT_APPROVED_SCOPE
        p_state = {"step": 0}

        def fake_phase_resolve(_repo, _tid, _plan, **_kw):
            if p_state["step"] == 0:
                return {
                    "code": "FINALIZE_PHASE_REVIEW",
                    "kind": "HARNESS_COMMAND",
                    "command": "python .agents/harness.py phase-review finalize --task-id t-phase --phase-id p1",
                    "inputs": {"task_id": "t-phase", "phase_id": "p1"},
                }
            if p_state["step"] == 1:
                return {
                    "code": "BEGIN_NEXT_PHASE",
                    "kind": "HARNESS_COMMAND",
                    "command": "python .agents/harness.py task begin-next-phase --task-id t-phase",
                    "inputs": {"task_id": "t-phase", "next_phase_id": "p2"},
                }
            return {
                "code": "IMPLEMENT_APPROVED_SCOPE",
                "kind": "MODEL_ACTION",
                "command": "",
                "reason": "Implement phase p2.",
            }

        def fake_phase_fin(_repo, _tid, pid):
            self.assertEqual("p1", pid)
            p_state["step"] = 1
            return {"status": "PASS"}

        def fake_begin_next(_ns):
            p_state["step"] = 2
            return {"status": "IMPLEMENTING"}

        out_p = io.StringIO()
        with mock.patch.object(entry, "_run", return_value=0), \
             mock.patch("mutation_guard.active_plan", return_value={"task_id": "t-phase", "status": "IMPLEMENTING"}), \
             mock.patch("workflow.resolve_next_action", side_effect=fake_phase_resolve), \
             mock.patch("phase_review.finalize_phase_review", side_effect=fake_phase_fin), \
             mock.patch("workflow.begin_next_phase", side_effect=fake_begin_next), \
             contextlib.redirect_stdout(out_p):
            rc_p = entry.main(["phase-review", "complete", "--task-id", "t-phase", "--phase-id", "p1"])
        text_p = out_p.getvalue()
        self.assertEqual(0, rc_p)
        self.assertIn("AUTO_ADVANCED_STEPS=FINALIZE_PHASE_REVIEW,BEGIN_NEXT_PHASE", text_p)
        self.assertIn("NEXT_ACTION=IMPLEMENT_APPROVED_SCOPE:", text_p)

    def test_opt_out_flags_kill_switch_cycle_guard_and_fail_closed_error(self) -> None:
        import contextlib
        import io
        from unittest import mock
        from _vnext_common import ValidationError
        import mutation_guard
        import verification_steps as vs

        entry = self._entry()
        plan = {"task_id": "t-ctrl", "status": "VERIFYING"}
        complete_act = {"code": "COMPLETE_TASK", "kind": "HARNESS_COMMAND", "command": "python .agents/scripts/workflow.py complete --repo . --task-id t-ctrl"}

        # 1. `--no-advance` CLI flag disables auto-advance and is accepted by mutation_guard
        self.assertEqual(["device", "signoff"], mutation_guard._strip_workflow_top_flags(["--no-advance", "device", "signoff"]))
        out_no_adv = io.StringIO()
        with mock.patch.object(entry, "_run", return_value=0) as run_spy, \
             mock.patch("mutation_guard.active_plan", return_value=plan), \
             mock.patch("workflow.resolve_next_action", return_value=complete_act), \
             mock.patch("workflow.complete", side_effect=AssertionError("must not auto-advance with --no-advance")), \
             contextlib.redirect_stdout(out_no_adv):
            rc = entry.main(["--no-advance", "device", "signoff", "--task-id", "t-ctrl", "--verdict", "PASS"])
        self.assertEqual(0, rc)
        # Ensure `--no-advance` was stripped before forwarding to run_device.py
        self.assertNotIn("--no-advance", run_spy.call_args[0][1])
        self.assertIn("NEXT_ACTION=COMPLETE_TASK:", out_no_adv.getvalue())
        self.assertNotIn("AUTO_ADVANCED_STEPS=", out_no_adv.getvalue())

        # 2. `HARNESS_AUTO_ADVANCE=0` env kill-switch disables auto-advance
        with mock.patch.dict(os.environ, {"HARNESS_AUTO_ADVANCE": "0"}), \
             mock.patch("mutation_guard.active_plan", return_value=plan), \
             mock.patch("workflow.resolve_next_action", return_value=complete_act), \
             mock.patch("workflow.complete", side_effect=AssertionError("must not auto-advance when env kill-switch is 0")):
            res_env = vs.advance_fast_steps(KIT, "t-ctrl", hold_lease=False)
        self.assertEqual([], res_env["completed_steps"])
        self.assertEqual("COMPLETE_TASK", res_env["action"]["code"])

        # 3. Cycle guard prevents repeated execution of the same code
        complete_calls = []
        with mock.patch("mutation_guard.active_plan", return_value=plan), \
             mock.patch("workflow.resolve_next_action", return_value=complete_act), \
             mock.patch("workflow.complete", side_effect=lambda _ns: complete_calls.append(1)):
            res_cyc = vs.advance_fast_steps(KIT, "t-ctrl", hold_lease=False)
        self.assertEqual(1, len(complete_calls))
        self.assertEqual(["COMPLETE_TASK"], res_cyc["completed_steps"])

        # 4. Fail-closed on step error: surfaces AUTO_ADVANCE_STOPPED on stderr and does not advance further
        out_err = io.StringIO()
        err_buf = io.StringIO()
        with mock.patch.object(entry, "_run", return_value=0), \
             mock.patch("mutation_guard.active_plan", return_value=plan), \
             mock.patch("workflow.resolve_next_action", return_value=complete_act), \
             mock.patch("workflow.complete", side_effect=ValidationError("stale snapshot")), \
             contextlib.redirect_stdout(out_err), \
             contextlib.redirect_stderr(err_buf):
            rc_err = entry.main(["task", "approve-sensitive", "--task-id", "t-ctrl"])
        self.assertEqual(0, rc_err)
        self.assertIn("AUTO_ADVANCE_STOPPED=COMPLETE_TASK: stale snapshot", err_buf.getvalue())
        self.assertIn("NEXT_ACTION=COMPLETE_TASK:", out_err.getvalue())

    def test_unified_run_steps_fast_tail_and_optional_device_install(self) -> None:
        from unittest import mock
        import verification_steps as vs

        # With `include_fast_tail=True, include_assemble=True, include_device=True`,
        # `run_steps` pumps through BEGIN_IMPLEMENTATION -> PREPARE_VERIFICATION -> ASSEMBLE -> DEVICE_INSTALL -> COMPLETE_TASK -> DELIVER!
        steps_seq = [
            ("APPROVED", {"code": "BEGIN_IMPLEMENTATION", "kind": "HARNESS_COMMAND"}),
            ("IMPLEMENTING", {"code": "PREPARE_VERIFICATION", "kind": "HARNESS_COMMAND"}),
            ("VERIFYING", {"code": "ASSEMBLE", "kind": "HARNESS_COMMAND", "inputs": {"assemble_task": ":app:assembleDebug"}}),
            ("VERIFYING", {"code": "DEVICE_INSTALL", "kind": "HARNESS_COMMAND"}),
            ("VERIFYING", {"code": "COMPLETE_TASK", "kind": "HARNESS_COMMAND"}),
            ("READY_FOR_DELIVERY", {"code": "DELIVER", "kind": "HARNESS_COMMAND"}),
            ("DELIVERED", {"code": "TASK_DELIVERED", "kind": "TASK_STATE"}),
        ]
        cursor = {"i": 0}
        dispatched: list[tuple[str, list[str]]] = []
        fast_ran: list[str] = []

        def fake_plan(_repo):
            st, _ = steps_seq[min(cursor["i"], len(steps_seq) - 1)]
            return {"task_id": "t-pump", "status": st}

        def fake_load_plan(_repo, _tid):
            return {"task_id": "t-pump", "status": "DELIVERED"}

        def fake_resolve(_repo, _tid, _plan, **_kw):
            _, act = steps_seq[min(cursor["i"], len(steps_seq) - 1)]
            return dict(act)

        def fake_dispatch(_repo, script, arguments, **_kw):
            dispatched.append((script, list(arguments)))
            cursor["i"] += 1
            return 0

        def fake_fast(_repo, _tid, action, **_kw):
            fast_ran.append(str(action["code"]))
            cursor["i"] += 1
            return True, {}

        with mock.patch("mutation_guard.active_plan", side_effect=fake_plan), \
             mock.patch("workflow._load_plan", side_effect=fake_load_plan), \
             mock.patch("workflow.resolve_next_action", side_effect=fake_resolve), \
             mock.patch("host_continuation.assert_execution_session"), \
             mock.patch.object(vs, "_dispatch", side_effect=fake_dispatch), \
             mock.patch.object(vs, "_execute_fast_step", side_effect=fake_fast):
            rc, summary = vs.run_steps(
                KIT,
                "t-pump",
                host="antigravity",
                json_only=True,
                include_assemble=True,
                include_fast_tail=True,
                include_device=True,
            )
        self.assertEqual(0, rc, summary)
        self.assertEqual(["BEGIN_IMPLEMENTATION", "COMPLETE_TASK", "DELIVER"], fast_ran)
        self.assertEqual(
            [
                ("workflow.py", ["prepare-verification", "--repo", str(KIT), "--task-id", "t-pump", "--host", "antigravity"]),
                ("run_gradle_task.py", [":app:assembleDebug"]),
                ("run_device.py", ["install-start"]),
            ],
            dispatched,
        )
        self.assertEqual(
            ["BEGIN_IMPLEMENTATION", "PREPARE_VERIFICATION", "ASSEMBLE", "DEVICE_INSTALL", "COMPLETE_TASK", "DELIVER"],
            summary["completed_steps"],
        )
        self.assertEqual("TASK_DELIVERED", summary["next_action"]["code"])


class TestV1519SpeedAndFrictionCut(unittest.TestCase):
    """End-to-end deterministic regression tests for the v1.5.19 Speed & Friction Cut."""

    def _init_git_repo(self, root: Path) -> None:
        root.mkdir(parents=True, exist_ok=True)
        (root / "app/src/main/kotlin/com/demo").mkdir(parents=True, exist_ok=True)
        (root / "app/src/main/kotlin/com/demo/Demo.kt").write_text(
            "package com.demo\nclass Demo { fun v() = 1 }\n", encoding="utf-8"
        )
        (root / "app/build.gradle.kts").write_text('plugins { id("com.android.application") }\n', encoding="utf-8")
        (root / "settings.gradle.kts").write_text('include(":app")\n', encoding="utf-8")
        for cmd in (
            ["git", "init", "-q"],
            ["git", "config", "user.email", "test@example.com"],
            ["git", "config", "user.name", "Test"],
            ["git", "add", "."],
            ["git", "commit", "-qm", "init"],
        ):
            subprocess.run(cmd, cwd=str(root), check=True, capture_output=True)

    def test_01_pm_find_item_and_authorized_task_cancel_without_active_pointer(self) -> None:
        import mutation_guard
        from _safety import command_policy

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._init_git_repo(repo)
            # pm find-item allowed in both public and script forms
            ok_pub, rsn_pub = mutation_guard.command_allowed(
                repo, "python .agents/harness.py pm find-item --item I1342 --file dump.json"
            )
            self.assertTrue(ok_pub, rsn_pub)
            ok_scr, rsn_scr = mutation_guard.command_allowed(
                repo, "python .agents/scripts/pm_discovery.py find-item --item I1342 --file dump.json"
            )
            self.assertTrue(ok_scr, rsn_scr)

            # task cancel with conversation proof allowed even when active-task.json is missing!
            ok_can, rsn_can = mutation_guard.command_allowed(
                repo,
                'python .agents/harness.py task cancel --task-id old-ready --source conversation --proof-reference "cancel old task"',
            )
            self.assertTrue(ok_can, rsn_can)

            # Bare task cancel without proof still violates developer authority
            self.assertEqual(
                "cancel",
                command_policy._developer_authority_violation(
                    "python .agents/harness.py task cancel --task-id old-ready"
                ),
            )

    def test_02_deliver_accept_committed_authority_guard_and_one_shot_closing(self) -> None:
        from _safety import command_policy
        from _vnext_common import ValidationError, atomic_write_json, read_json
        from delivery_manifest import build_manifest
        from workflow import build_parser, deliver_task, reconcile_delivery

        # Hook developer-authority guard blocks --accept-committed without conversation proof
        self.assertEqual(
            "deliver-accept-committed",
            command_policy._developer_authority_violation(
                "python .agents/harness.py task deliver --task-id t1 --accept-committed"
            ),
        )
        self.assertEqual(
            "",
            command_policy._developer_authority_violation(
                'python .agents/harness.py task deliver --task-id t1 --accept-committed --source conversation --proof-reference "close the task"'
            ),
        )

        # Approve & approve-sensitive default --enforcement-tier to RULE_ENFORCED
        wf_parser = build_parser()
        ns_app = wf_parser.parse_args(
            ["approve", "--task-id", "t1", "--source", "conversation", "--proof-reference", "approved"]
        )
        self.assertEqual("RULE_ENFORCED", ns_app.enforcement_tier)
        ns_sens = wf_parser.parse_args(
            ["approve-sensitive", "--task-id", "t1", "--source", "conversation", "--proof-reference", "approved"]
        )
        self.assertEqual("RULE_ENFORCED", ns_sens.enforcement_tier)
        # reconcile-delivery allows omitting --task-id
        ns_rec = wf_parser.parse_args(["reconcile-delivery", "--repo", "."])
        self.assertEqual("", ns_rec.task_id)

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._init_git_repo(repo)
            m0 = build_manifest(repo)
            tdir = repo / ".agents/state/tasks/t-close"
            tdir.mkdir(parents=True, exist_ok=True)
            plan = {
                "task_id": "t-close",
                "status": "READY_FOR_DELIVERY",
                "expected_files": ["app/src/main/kotlin/com/demo/Demo.kt"],
                "repository": m0["repository"],
                "ready_delivery_snapshot_sha256": m0["delivery_snapshot_sha256"],
            }
            atomic_write_json(tdir / "plan.json", plan)
            atomic_write_json(
                repo / ".agents/state/active-task.json",
                {"task_id": "t-close", "plan_path": str(tdir / "plan.json")},
            )

            # Developer makes a post-verification tweak and leaves it uncommitted -> refused even with --accept-committed
            (repo / "app/src/main/kotlin/com/demo/Demo.kt").write_text(
                "package com.demo\nclass Demo { fun v() = 2 }\n", encoding="utf-8"
            )
            with self.assertRaises(ValidationError):
                deliver_task(
                    repo,
                    "t-close",
                    accept_committed=True,
                    source="conversation",
                    proof_reference="close it",
                )

            # Developer commits the tweak -> plain deliver fails on snapshot mismatch, --accept-committed succeeds cleanly!
            subprocess.run(["git", "add", "."], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-qm", "dev polish"], cwd=str(repo), check=True, capture_output=True)
            with self.assertRaisesRegex(ValidationError, "--accept-committed"):
                deliver_task(repo, "t-close")
            with self.assertRaises(ValidationError):
                deliver_task(
                    repo, "t-close", accept_committed=True, source="conversation", proof_reference="close it?"
                )
            delivered = deliver_task(
                repo, "t-close", accept_committed=True, source="conversation", proof_reference="Yes close the task"
            )
            self.assertEqual("DELIVERED", delivered["status"])
            acc = delivered.get("developer_committed_acceptance") or {}
            self.assertEqual("conversation", acc.get("source"))
            self.assertEqual(m0["delivery_snapshot_sha256"], acc.get("ready_delivery_snapshot_sha256"))
            self.assertFalse((repo / ".agents/state/active-task.json").exists())

            # Unfocused cleanly committed READY_FOR_DELIVERY task reconciles automatically on reconcile_delivery(repo)
            m1 = build_manifest(repo)
            tdir2 = repo / ".agents/state/tasks/t-unfocused"
            tdir2.mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                tdir2 / "plan.json",
                {
                    "task_id": "t-unfocused",
                    "status": "READY_FOR_DELIVERY",
                    "expected_files": ["app/src/main/kotlin/com/demo/Demo.kt"],
                    "repository": m1["repository"],
                    "ready_delivery_snapshot_sha256": m1["delivery_snapshot_sha256"],
                },
            )
            rec_plan, rec_code = reconcile_delivery(repo)
            self.assertEqual("DELIVERED", rec_code)
            self.assertEqual("t-unfocused", (rec_plan or {}).get("task_id"))
            self.assertEqual("DELIVERED", read_json(tdir2 / "plan.json")["status"])

    def test_03_execution_mode_ready_task_pending_fix_and_opt_in_default(self) -> None:
        import execution_mode
        from _vnext_common import atomic_write_json

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._init_git_repo(repo)
            # Fresh unset repo: heavy 12-file scope runs locally without prompting (`selection_required == False`)
            files_12 = [f"app/src/main/kotlin/com/demo/F{i}.kt" for i in range(12)]
            eff_unset = execution_mode.resolve_effective_execution_mode(repo, candidate_files=files_12)
            self.assertEqual("normal", eff_unset["mode"])
            self.assertFalse(eff_unset["selection_required"])
            self.assertTrue(eff_unset["web_recommended"])

            # Existing READY_FOR_DELIVERY task focused: `execution-mode set --choice normal-task` writes pending file
            # instead of binding to the finished task!
            tdir = repo / ".agents/state/tasks/t-old-ready"
            tdir.mkdir(parents=True, exist_ok=True)
            atomic_write_json(tdir / "plan.json", {"task_id": "t-old-ready", "status": "READY_FOR_DELIVERY"})
            atomic_write_json(
                repo / ".agents/state/active-task.json",
                {"task_id": "t-old-ready", "plan_path": str(tdir / "plan.json")},
            )
            res = execution_mode.set_execution_mode(
                repo, choice="normal-task", source="conversation", proof_reference="Run next task locally"
            )
            self.assertEqual("EXECUTION_MODE_PENDING_FOR_NEXT_TASK", res["status"])
            self.assertTrue(execution_mode.pending_task_mode_file(repo).is_file())
            self.assertFalse(execution_mode.task_mode_file(repo, "t-old-ready").is_file())

            # Pending choice resolves cleanly even when old READY_FOR_DELIVERY task is still focused
            eff_next = execution_mode.resolve_effective_execution_mode(
                repo, candidate_files=files_12, kickoff_kind="draft"
            )
            self.assertEqual("normal", eff_next["mode"])
            self.assertEqual("pending_task", eff_next["effective_scope"])
            self.assertFalse(eff_next["selection_required"])

    def test_04_capture_red_with_tests_filter_and_multi_module_fail_fast(self) -> None:
        import run_tests_gate as rtg
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._init_git_repo(repo)
            (repo / "core/src/main/kotlin/com/demo").mkdir(parents=True, exist_ok=True)
            (repo / "core/src/main/kotlin/com/demo/Core.kt").write_text(
                "package com.demo\nclass Core { fun x() = 2 }\n", encoding="utf-8"
            )

            # Fail-fast pre-check on multi-module run stops after changed module failure without running :app!
            calls: list[list[str]] = []

            def fake_run(tasks_arg, extra_arg):
                calls.append(list(tasks_arg))
                return 1, {"test_failure_only": False, "first_error": "Core.kt:2 unresolved reference"}

            with mock.patch.object(rtg, "resolve_target_tasks", return_value=[":app:testDebugUnitTest", ":core:testDebugUnitTest"]), \
                 mock.patch.object(rtg, "resolve_impacted_test_patterns", return_value=[]), \
                 mock.patch.object(rtg, "run_test_tasks", side_effect=fake_run), \
                 mock.patch.object(rtg, "write_gate_result") as w_gate, \
                 mock.patch("mutation_guard.active_plan", return_value={}):
                rc = rtg.main(["--repo", str(repo)])
            self.assertEqual(1, rc)
            self.assertEqual([[":core:testDebugUnitTest"]], calls)
            self.assertTrue(w_gate.called)
            self.assertTrue(w_gate.call_args[0][1].get("fail_fast_precheck"))

            # `--tests` + `--capture-red` is no longer rejected by argument validation
            def fake_red_run(tasks_arg, extra_arg):
                self.assertIn("--tests", extra_arg)
                return 0, {"test_failure_only": False}

            with mock.patch.object(rtg, "resolve_target_tasks", return_value=[":app:testDebugUnitTest"]), \
                 mock.patch.object(rtg, "run_test_tasks", side_effect=fake_red_run), \
                 mock.patch.object(rtg, "collect_task_failures", return_value=[]), \
                 mock.patch("mutation_guard.active_plan", return_value={}):
                rc_red = rtg.main(["--repo", str(repo), "--capture-red", "--tests", "DemoTest"])
            # Exits 1 because no failing tests (NOT argument validation error)
            self.assertEqual(1, rc_red)

    def test_05_xml_resource_post_subagent_read_exemption_and_smart_assemble(self) -> None:
        import time
        import delegation_policy
        import review_policy
        from _vnext_common import atomic_write_json

        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            self._init_git_repo(repo)
            strings_ar = repo / "app/src/main/res/values-ar/strings.xml"
            strings_ar.parent.mkdir(parents=True, exist_ok=True)
            strings_ar.write_text(
                "<resources>\n" + "".join(f'  <string name="k{i}">v{i}</string>\n' for i in range(600)) + "</resources>\n",
                encoding="utf-8",
            )
            big_kt = repo / "app/src/main/kotlin/com/demo/Big.kt"
            big_kt.write_text("package com.demo\n" + "".join(f"val x{i} = {i}\n" for i in range(600)), encoding="utf-8")

            ledger_path = repo / ".agents/state/utility-subagents.json"
            ledger_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_json(
                ledger_path,
                {
                    "schema_version": 2,
                    "entries": [
                        {
                            "wave_id": "w1",
                            "parent_conversation_id": "conv-xml",
                            "agent_type": delegation_policy.SCOUT_AGENT,
                            "role": "harness-scout-agent",
                            "task_status": "IDLE",
                            "wave_completed": True,
                            "dispatched_epoch": time.time(),
                            "status": "COMPLETED",
                            "inspected_files": ["app/src/main/res/values-ar/strings.xml", "app/src/main/kotlin/com/demo/Big.kt"],
                            "lead_post_reads": 0,
                        }
                    ],
                },
            )
            # Large values-ar/strings.xml is exempt from POST_SUBAGENT_FULL_FILE_READ_BLOCKED
            ok_xml, msg_xml, code_xml = delegation_policy.check_and_record_lead_post_subagent_read(
                repo, "conv-xml", tool_name="view_file", args={"AbsolutePath": str(strings_ar)}
            )
            self.assertTrue(ok_xml, f"{code_xml}: {msg_xml}")

            # Large Kotlin file is STILL blocked from full-file re-read!
            ok_kt, _msg_kt, code_kt = delegation_policy.check_and_record_lead_post_subagent_read(
                repo, "conv-xml", tool_name="view_file", args={"AbsolutePath": str(big_kt)}
            )
            self.assertFalse(ok_kt)
            self.assertEqual("POST_SUBAGENT_FULL_FILE_READ_BLOCKED", code_kt)

        # Smart assemble & multi-module T3 review policy checks
        skills_root = KIT / "agents" / "skills"
        pol_logic = review_policy.decide(
            {"surfaces": ["BUSINESS_LOGIC"], "severity": "MEDIUM", "changed_files": 2, "changed_lines": 50},
            skills_root,
        )
        self.assertNotIn("assemble", pol_logic["gates"])
        self.assertEqual(["bug-test-reviewer-agent"], pol_logic["reviewers"])

        pol_ui = review_policy.decide(
            {"surfaces": ["COMPOSE_UI", "BUSINESS_LOGIC"], "severity": "MEDIUM", "changed_files": 2, "changed_lines": 50, "details": {"COMPOSE_UI": {"reasons": ["BEHAVIOR"]}}},
            skills_root,
        )
        self.assertIn("assemble", pol_ui["gates"])
        self.assertTrue(pol_ui["device_required"])

        pol_multi = review_policy.decide(
            {
                "surfaces": ["BUSINESS_LOGIC"],
                "severity": "MEDIUM",
                "changed_files": 2,
                "changed_lines": 50,
                "details": {"BUSINESS_LOGIC": {"files": ["app/src/main/A.kt", "shared/src/commonMain/B.kt"]}},
            },
            skills_root,
        )
        self.assertEqual("T3_SUBSYSTEM", pol_multi["risk_tier"])
        self.assertIn("arch-regression-reviewer-agent", pol_multi["reviewers"])
        self.assertIn("assemble", pol_multi["gates"])

    def test_06_file_size_counts_pure_code_lines_excluding_kdoc_comments_and_blanks(self) -> None:
        import fast_kt_lint as fkl

        prod_p = Path("app/src/main/kotlin/com/demo/DocumentedScreen.kt")
        # 420 pure code lines + 200 KDoc lines + 80 single-line comments + 40 nested block comments + 60 blank lines = 800 raw lines
        lines = ["package com.demo"]
        lines.extend(["/**", " * Rich Architectural KDoc.", " * @param state UI state", " */"] * 50)
        lines.extend(["// explanatory comment"] * 80)
        lines.extend(["/* outer", " * /* nested comment */", " * still comment", " */"] * 10)
        lines.extend(["", "   "] * 30)
        lines.extend([f"val item{i} = {i} // trailing comment still counts as 1 code line" for i in range(419)])
        self.assertEqual(800, len(lines))
        self.assertEqual(420, fkl.count_code_lines(lines))
        # Must emit ZERO blocks and ZERO advisories despite 800 raw lines!
        self.assertEqual(([], []), fkl.check_file_size(prod_p, lines, baseline_line_count=None))

        # Adding pure KDoc/comments to a 500-code-line legacy file does NOT count as growth
        legacy_lines = [f"val v{i} = {i}" for i in range(500)] + ["/**", " * Added KDoc", " */"] * 40
        self.assertEqual(500, fkl.count_code_lines(legacy_lines))
        self.assertEqual(([], []), fkl.check_file_size(prod_p, legacy_lines, baseline_line_count=500))

        # Strings & raw strings containing // or /* STILL count as code lines
        str_lines = [
            'val url = "https://example.com /* not a comment */"',
            'val raw = """',
            '  // inside raw string',
            '  /* also inside raw string */',
            '"""',
        ]
        self.assertEqual(5, fkl.count_code_lines(str_lines))

        # >650 pure code lines STILL triggers [GOD_FILE]
        big_code = [f"val c{i} = {i}" for i in range(660)]
        blk, adv = fkl.check_file_size(prod_p, big_code, baseline_line_count=None)
        self.assertEqual(["GOD_FILE"], [i["type"] for i in blk])
        self.assertEqual([], adv)


class TestV1520CompanionWorkspaces(unittest.TestCase):
    """Comprehensive security and edge-case tests for developer-authorized Companion Workspaces."""

    def _run_hook(self, repo: Path, payload: dict) -> dict:
        hook_script = KIT / "agents" / "scripts" / "pre_tool_safety.py"
        env = {
            **os.environ,
            "HARNESS_REPO": str(repo),
            "HARNESS_HOOK_STATE": str(repo / ".agents/state/hook-state.json"),
        }
        proc = subprocess.run(
            [sys.executable, str(hook_script)],
            input=json.dumps(payload),
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stderr + proc.stdout)
        out = json.loads(proc.stdout)
        return out

    def _decision(self, out: dict) -> str:
        return str((out.get("hookSpecificOutput") or {}).get("permissionDecision") or out.get("decision") or "")

    def test_companion_workspace_lifecycle_security_and_hook_passthrough(self) -> None:
        import companion_workspaces as cw
        import mutation_guard
        from _safety import command_policy
        from _vnext_common import ValidationError, read_json

        with tempfile.TemporaryDirectory() as td:
            base = Path(td).resolve()
            android_repo = base / "CuraFit"
            backend_repo = base / "Egypt_Nutrition_Local"
            other_dir = base / "OtherRandomRepo"
            for d in (android_repo, backend_repo, other_dir):
                d.mkdir(parents=True, exist_ok=True)
            (android_repo / ".agents/project-context").mkdir(parents=True, exist_ok=True)
            (android_repo / "app/src/main/kotlin").mkdir(parents=True, exist_ok=True)
            (android_repo / "app/src/main/kotlin/App.kt").write_text("class App\n", encoding="utf-8")
            (backend_repo / "server.py").write_text("print('ok')\n", encoding="utf-8")
            (backend_repo / ".git").mkdir(parents=True, exist_ok=True)
            (backend_repo / ".git/config").write_text("[core]\n", encoding="utf-8")
            (other_dir / "service.py").write_text("print('nope')\n", encoding="utf-8")

            # 1. Authority enforcement in hook + CLI
            self.assertEqual(
                "workspace",
                command_policy._developer_authority_violation(
                    f"python .agents/harness.py workspace add {backend_repo}"
                ),
            )
            self.assertEqual(
                "",
                command_policy._developer_authority_violation(
                    f'python .agents/harness.py workspace add "{backend_repo}" --source conversation --proof-reference "Allow backend"'
                ),
            )
            ok_add, rsn_add = mutation_guard.command_allowed(
                android_repo,
                f'python .agents/harness.py workspace add "{backend_repo}" --source conversation --proof-reference "Allow backend"',
            )
            self.assertTrue(ok_add, rsn_add)
            ok_list, rsn_list = mutation_guard.command_allowed(
                android_repo, "python .agents/harness.py workspace list"
            )
            self.assertTrue(ok_list, rsn_list)

            # 2. Validation rejects overlapping/system/root/question-proof paths
            for bad in (android_repo, base, android_repo / "app", Path.home(), base / "DoesNotExist"):
                with self.assertRaises(ValidationError):
                    cw.add_companion_workspace(
                        android_repo, str(bad), source="conversation", proof_reference="Allow"
                    )
            with self.assertRaises(ValidationError):
                cw.add_companion_workspace(
                    android_repo, str(backend_repo), source="conversation", proof_reference="Allow?"
                )

            # 3. Before registration: write/list/search/run_command on backend are DENIED
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(backend_repo / "server.py")}})),
            )
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "list_dir", "toolArgs": {"DirectoryPath": str(backend_repo)}})),
            )
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "grep_search", "toolArgs": {"SearchPath": str(backend_repo), "Query": "ok"}})),
            )

            # 4. Register companion workspace cleanly
            added = cw.add_companion_workspace(
                android_repo,
                str(backend_repo),
                source="conversation",
                proof_reference="Allow Egypt_Nutrition_Local companion folder",
            )
            self.assertEqual("COMPANION_WORKSPACE_ADDED", added["status"])
            self.assertEqual(1, len(cw.load_companion_workspaces(android_repo)))

            # 5. Model file tools CANNOT tamper with companion-workspaces.json directly
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "write_to_file",
                    "toolArgs": {"TargetFile": str(android_repo / ".agents/project-context/companion-workspaces.json")},
                })),
            )

            # 6. Registered companion workspace allows writes, list_dir, grep_search, and backend commands (even with NO Android task!)
            self.assertEqual(
                "allow",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(backend_repo / "server.py")}})),
            )
            self.assertEqual(
                "allow",
                self._decision(self._run_hook(android_repo, {"toolName": "list_dir", "toolArgs": {"DirectoryPath": str(backend_repo)}})),
            )
            self.assertEqual(
                "allow",
                self._decision(self._run_hook(android_repo, {"toolName": "grep_search", "toolArgs": {"SearchPath": str(backend_repo), "Query": "ok"}})),
            )
            self.assertEqual(
                "allow",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "run_command",
                    "toolArgs": {"CommandLine": "python -m pytest", "Cwd": str(backend_repo)},
                })),
            )
            self.assertEqual(
                "allow",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "run_command",
                    "toolArgs": {"CommandLine": f'Set-Location "{backend_repo}"; uvicorn app:app --reload'},
                })),
            )

            # 7. Strict boundaries STILL hold:
            # - Unregistered outside folder still denied
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(other_dir / "service.py")}})),
            )
            # - Companion `.git/config` still denied
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(backend_repo / ".git/config")}})),
            )
            # - Primary Android repo write with no active task still denied
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(android_repo / "app/src/main/kotlin/App.kt")}})),
            )
            # - Mixed move_file from Android repo -> companion still denied (no active Android task!)
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "move_file",
                    "toolArgs": {"source": str(android_repo / "app/src/main/kotlin/App.kt"), "destination": str(backend_repo / "App.kt")},
                })),
            )
            # - Companion command smuggling primary Android repo path or `git push` or `..` traversal -> DENIED!
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "run_command",
                    "toolArgs": {"CommandLine": f'python -c "open(r\'{android_repo}/app/src/main/kotlin/App.kt\')"', "Cwd": str(backend_repo)},
                })),
            )
            # Companion `git push` now asks the developer every time (force_ask); force-push stays denied.
            self.assertEqual(
                "force_ask",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "run_command",
                    "toolArgs": {"CommandLine": "git push origin main", "Cwd": str(backend_repo)},
                })),
            )
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "run_command",
                    "toolArgs": {"CommandLine": "git push --force origin main", "Cwd": str(backend_repo)},
                })),
            )
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {
                    "toolName": "run_command",
                    "toolArgs": {"CommandLine": "cat ../CuraFit/app/src/main/kotlin/App.kt", "Cwd": str(backend_repo)},
                })),
            )

            # 8. Tampering with companion-workspaces.json fails CLOSED!
            cw_file = cw.companion_workspaces_file(android_repo)
            tampered = read_json(cw_file)
            tampered["workspaces"].append({"path": str(other_dir), "label": "Tampered"})
            cw_file.write_text(json.dumps(tampered), encoding="utf-8")
            self.assertEqual([], cw.load_companion_workspaces(android_repo))
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(backend_repo / "server.py")}})),
            )

            # 9. Re-add and remove cleanly
            cw.add_companion_workspace(
                android_repo, str(backend_repo), source="conversation", proof_reference="Re-allow backend"
            )
            rem = cw.remove_companion_workspace(
                android_repo, str(backend_repo), source="conversation", proof_reference="Remove backend"
            )
            self.assertEqual(1, rem["removed_count"])
            self.assertEqual(0, rem["remaining_count"])
            self.assertEqual(
                "deny",
                self._decision(self._run_hook(android_repo, {"toolName": "write_to_file", "toolArgs": {"TargetFile": str(backend_repo / "server.py")}})),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
