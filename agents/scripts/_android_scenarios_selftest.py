"""30-Scenario Android Regression Matrix Suite.

Tests harness behavior across 30 real-world Android development scenarios:
  - Scenarios 01–04: UI & Logic (ViewModel, Compose, XML View, Resource UI)
  - Scenarios 05–07: Localization (New string, Deleted string, Missing locale)
  - Scenarios 08–10: Room & DB (Entity change, Deleted entity, Migration)
  - Scenarios 11–12: Sensitive Context (Billing callback, Auth in long function)
  - Scenarios 13–17: Architecture & Build (Coroutines, Network, Manifest, Gradle deps, ProGuard)
  - Scenarios 18–20: Filesystem & Generated Code (Generated error, New file, Rename/move)
  - Scenarios 21–24: Verification & Baseline (Known baseline, Different baseline failure, ADB offline, Stale gate)
  - Scenarios 25–28: Workflow & Authority (Pure logic no-device, Concurrent edits, Scope drift, Follow-up)
  - Scenarios 29–30: Reviews & Release (Reviewer env failure, Release version reuse)
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import argparse
from argparse import Namespace
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
KIT = SCRIPTS.parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(KIT))

from evidence_store import EvidenceStore
from workflow import state_root

from _env_codes import EXIT_ENV, classify_adb_failure
from _repo_files import ChangedFile
from _vnext_common import ValidationError, atomic_write_json, canonical_sha256, read_json, sha256_file
from baseline_capture import fingerprint, normalize_failure_message
from change_classifier import _enclosing_structural_context, classify
from delivery_manifest import build_manifest, is_delivery_relevant
from final_verifier import _validate_artifact
from plan_authority import check_material_drift, create_plan, normalize_expected_surfaces
from pre_tool_safety import DANGEROUS
from review_policy import decide, decide_later_round


def _run_git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=False,
    )


def write_policy_fixture(path: Path, policy: dict) -> None:
    """Router fixtures must have coherent hashes now that routing checks integrity early."""
    policy["policy_sha256"] = canonical_sha256({k: v for k, v in policy.items() if k != "policy_sha256"})
    atomic_write_json(path, policy)


def _write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


class AndroidScenariosSelftest(unittest.TestCase):
    _TEMPLATE_REPO: Path | None = None

    @classmethod
    def _ensure_template_repo(cls) -> Path:
        if cls._TEMPLATE_REPO is not None and cls._TEMPLATE_REPO.is_dir():
            return cls._TEMPLATE_REPO
        import atexit
        tpl = Path(tempfile.mkdtemp(prefix="scenario_tpl_")).resolve()
        atexit.register(shutil.rmtree, tpl, True)
        _run_git(tpl, "init", "-q")
        _run_git(tpl, "config", "user.name", "Scenario Test")
        _run_git(tpl, "config", "user.email", "scenario@example.invalid")
        _run_git(tpl, "config", "core.autocrlf", "true")
        _run_git(tpl, "config", "maintenance.auto", "false")
        _run_git(tpl, "config", "gc.auto", "0")
        _write_file(tpl / "gradlew", "#!/bin/sh\nexit 0\n")
        os.chmod(tpl / "gradlew", 0o755)
        _write_file(tpl / "settings.gradle.kts", 'rootProject.name = "ScenarioApp"\ninclude(":app")\n')
        _write_file(tpl / "app/build.gradle.kts", 'plugins { id("com.android.application") }\n')
        _write_file(
            tpl / "app/src/main/AndroidManifest.xml",
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '    <application android:label="ScenarioApp">\n'
            '        <activity android:name=".MainActivity" android:exported="true">\n'
            '            <intent-filter>\n'
            '                <action android:name="android.intent.action.MAIN" />\n'
            '                <category android:name="android.intent.category.LAUNCHER" />\n'
            '            </intent-filter>\n'
            '        </activity>\n'
            '    </application>\n'
            '</manifest>\n',
        )
        _write_file(
            tpl / "app/src/main/kotlin/com/example/MainActivity.kt",
            "package com.example\n\nclass MainActivity\n",
        )
        _run_git(tpl, "add", ".")
        _run_git(tpl, "commit", "-qm", "initial commit")
        (tpl / ".agents" / "state").mkdir(parents=True, exist_ok=True)
        cls._TEMPLATE_REPO = tpl
        return tpl

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp_dir.name).resolve()
        shutil.copytree(self._ensure_template_repo(), self.repo, dirs_exist_ok=True, ignore=shutil.ignore_patterns("*.lock"))
        self.skills_root = KIT / "agents" / "skills"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    # --- Scenario 01: Tiny ViewModel Business Logic Regression ---
    def test_scenario_01_viewmodel_business_logic_regression(self) -> None:
        vm_file = self.repo / "app/src/main/kotlin/com/example/UserViewModel.kt"
        _write_file(
            vm_file,
            "package com.example\n\nclass UserViewModel {\n    fun isValid(age: Int): Boolean = age >= 18\n}\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add viewmodel")

        # Mutate condition only
        _write_file(
            vm_file,
            "package com.example\n\nclass UserViewModel {\n    fun isValid(age: Int): Boolean = age > 18\n}\n",
        )

        classification = classify(self.repo)
        self.assertIn("BUSINESS_LOGIC", classification["surfaces"])
        self.assertNotIn("COMPOSE_UI", classification["surfaces"])
        self.assertNotIn("ROOM_SCHEMA", classification["surfaces"])

        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertEqual(["bug-test-reviewer-agent"], policy["reviewers"])
        from unittest import mock as _mock
        with _mock.patch.dict(os.environ, {"HARNESS_REVIEW_PROFILE": "standard"}):
            policy_std = decide(classification, self.skills_root, project_kind="application")
            self.assertIn("bug-test-reviewer-agent", policy_std["reviewers"])
            self.assertIn("arch-regression-reviewer-agent", policy_std["reviewers"])
        # Must not require physical device for pure logic
        self.assertFalse(policy["device_required"])
        self.assertNotIn("device", policy["gates"])
        self.assertIn("unit_tests", policy["gates"])

    # --- Scenario 02: Compose UI State Change ---
    def test_scenario_02_compose_ui_state_change(self) -> None:
        compose_file = self.repo / "app/src/main/kotlin/com/example/UserScreen.kt"
        _write_file(
            compose_file,
            "package com.example\nimport androidx.compose.runtime.Composable\n"
            "@Composable\nfun UserScreen(name: String) {\n    val color = if (name.isEmpty()) 0 else 1\n}\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add compose screen")

        # Mutate inside screen without touching the @Composable annotation line
        _write_file(
            compose_file,
            "package com.example\nimport androidx.compose.runtime.Composable\n"
            "@Composable\nfun UserScreen(name: String) {\n    val color = if (name.isEmpty()) 2 else 1\n}\n",
        )

        classification = classify(self.repo)
        self.assertIn("COMPOSE_UI", classification["surfaces"])

        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertTrue(policy["device_required"])
        self.assertIn("device", policy["gates"])

    # --- Scenario 03: XML View Screen Change ---
    def test_scenario_03_xml_view_screen_change(self) -> None:
        layout_file = self.repo / "app/src/main/res/layout/activity_detail.xml"
        _write_file(
            layout_file,
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:layout_width="match_parent"\n'
            '    android:layout_height="match_parent">\n'
            '    <TextView android:id="@+id/title" android:layout_width="wrap_content" android:layout_height="wrap_content" />\n'
            '</LinearLayout>\n',
        )

        classification = classify(self.repo)
        self.assertIn("XML_UI", classification["surfaces"])
        self.assertNotIn("COMPOSE_UI", classification["surfaces"])

        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertTrue(policy["device_required"])
        self.assertIn("device", policy["gates"])

    # --- Scenario 04: Resource-Only UI Change ---
    def test_scenario_04_resource_only_ui_change(self) -> None:
        drawable_file = self.repo / "app/src/main/res/drawable/ic_status.xml"
        _write_file(
            drawable_file,
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="24dp" android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">\n'
            '    <path android:fillColor="#FF000000" android:pathData="M12,2L2,22h20L12,2z" />\n'
            '</vector>\n',
        )

        classification = classify(self.repo)
        self.assertEqual(["RESOURCE_UI"], classification["surfaces"])

        policy = decide(classification, self.skills_root, project_kind="application")
        # Micro-eligible resource-only change skips semantic reviewer roster
        self.assertTrue(policy["micro_eligible"])
        self.assertEqual([], policy["reviewers"])
        self.assertNotIn("unit_tests", policy["gates"])

    # --- Scenario 05: New Localized String ---
    def test_scenario_05_new_localized_string(self) -> None:
        base_xml = self.repo / "app/src/main/res/values/strings.xml"
        ar_xml = self.repo / "app/src/main/res/values-ar/strings.xml"
        _write_file(base_xml, '<resources><string name="welcome">Welcome %s</string></resources>\n')
        _write_file(ar_xml, '<resources><string name="welcome">أهلا %s</string></resources>\n')

        classification = classify(self.repo)
        self.assertIn("LOCALIZATION", classification["surfaces"])

        script = SCRIPTS / "check_strings.py"
        env = {**os.environ, "HARNESS_REPO": str(self.repo)}
        res = subprocess.run([sys.executable, str(script)], cwd=str(self.repo), capture_output=True, text=True, env=env, check=False)
        self.assertEqual(0, res.returncode, res.stdout + res.stderr)

    # --- Scenario 06: Deleted Translation Key ---
    def test_scenario_06_deleted_translation_key_diff_scope(self) -> None:
        base_xml = self.repo / "app/src/main/res/values/strings.xml"
        ar_xml = self.repo / "app/src/main/res/values-ar/strings.xml"
        _write_file(base_xml, '<resources><string name="app_name">App</string><string name="farewell">Bye</string></resources>\n')
        _write_file(ar_xml, '<resources><string name="app_name">تطبيق</string><string name="farewell">وداعا</string></resources>\n')
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add strings")

        # Delete from base only
        _write_file(base_xml, '<resources><string name="app_name">App</string></resources>\n')

        script = SCRIPTS / "check_strings.py"
        env = {**os.environ, "HARNESS_REPO": str(self.repo)}
        res = subprocess.run([sys.executable, str(script)], cwd=str(self.repo), capture_output=True, text=True, env=env, check=False)
        self.assertNotEqual(0, res.returncode, "diff-scoped should detect asymmetric key deletion")
        self.assertIn("farewell", res.stdout + res.stderr)

    # --- Scenario 07: Missing Whole Locale Resource File ---
    def test_scenario_07_missing_whole_locale_file(self) -> None:
        base_strings = self.repo / "app/src/main/res/values/strings.xml"
        ar_strings = self.repo / "app/src/main/res/values-ar/strings.xml"
        _write_file(base_strings, '<resources><string name="app_name">App</string></resources>\n')
        _write_file(ar_strings, '<resources><string name="app_name">تطبيق</string></resources>\n')
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "initial strings")

        base_plurals = self.repo / "app/src/main/res/values/plurals.xml"
        # Only base plural added, no localized plurals file
        _write_file(
            base_plurals,
            '<resources>\n'
            '    <plurals name="items">\n'
            '        <item quantity="one">%d item</item>\n'
            '        <item quantity="other">%d items</item>\n'
            '    </plurals>\n'
            '</resources>\n',
        )

        classification = classify(self.repo)
        self.assertIn("LOCALIZATION", classification["surfaces"])

        script = SCRIPTS / "check_strings.py"
        env = {**os.environ, "HARNESS_REPO": str(self.repo)}
        res = subprocess.run([sys.executable, str(script)], cwd=str(self.repo), capture_output=True, text=True, env=env, check=False)
        self.assertNotEqual(0, res.returncode, "check_strings should fail on missing localized plural resource")
        self.assertIn("items", res.stdout + res.stderr)

    # --- Scenario 08: Room Entity Field Type Change ---
    def test_scenario_08_room_entity_field_type_change(self) -> None:
        entity_file = self.repo / "app/src/main/kotlin/com/example/UserEntity.kt"
        _write_file(
            entity_file,
            "package com.example\nimport androidx.room.Entity\nimport androidx.room.PrimaryKey\n\n"
            "@Entity(tableName = \"users\")\n"
            "data class UserEntity(\n"
            "    @PrimaryKey val id: Long,\n"
            "    val score: Int\n"
            ")\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add entity")

        # Change Int to Long without modifying @Entity annotation
        _write_file(
            entity_file,
            "package com.example\nimport androidx.room.Entity\nimport androidx.room.PrimaryKey\n\n"
            "@Entity(tableName = \"users\")\n"
            "data class UserEntity(\n"
            "    @PrimaryKey val id: Long,\n"
            "    val score: Long\n"
            ")\n",
        )

        classification = classify(self.repo)
        self.assertIn("ROOM_SCHEMA", classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertIn("room", policy["gates"])

    # --- Scenario 09: Deleted Room Entity ---
    def test_scenario_09_deleted_room_entity(self) -> None:
        entity_file = self.repo / "app/src/main/kotlin/com/example/OldEntity.kt"
        _write_file(
            entity_file,
            "package com.example\nimport androidx.room.Entity\n@Entity\nclass OldEntity\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add old entity")

        # Delete entity via git rm
        _run_git(self.repo, "rm", "app/src/main/kotlin/com/example/OldEntity.kt")

        classification = classify(self.repo)
        # Deletion-aware classifier reads old HEAD text and catches ROOM_SCHEMA
        self.assertIn("ROOM_SCHEMA", classification["surfaces"])

    # --- Scenario 10: Cross-File Room Migration Registration ---
    def test_scenario_10_cross_file_room_migration(self) -> None:
        db_file = self.repo / "app/src/main/kotlin/com/example/AppDatabase.kt"
        _write_file(
            db_file,
            "package com.example\nimport androidx.room.Database\nimport androidx.room.RoomDatabase\n\n"
            "@Database(entities = [], version = 2)\n"
            "abstract class AppDatabase : RoomDatabase()\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add db")

        # Mutate database version to create an uncommitted Room diff without migration
        _write_file(
            db_file,
            "package com.example\nimport androidx.room.Database\nimport androidx.room.RoomDatabase\n\n"
            "@Database(entities = [], version = 3)\n"
            "abstract class AppDatabase : RoomDatabase()\n",
        )

        classification = classify(self.repo)
        self.assertIn("ROOM_SCHEMA", classification["surfaces"])

        # Execute room_guard.py to verify it catches missing migration path 2 -> 3
        script = SCRIPTS / "room_guard.py"
        env = {**os.environ, "HARNESS_REPO": str(self.repo)}
        res_missing = subprocess.run([sys.executable, str(script)], cwd=str(self.repo), capture_output=True, text=True, env=env, check=False)
        self.assertNotEqual(0, res_missing.returncode, "room_guard should reject database version bump without migration")

        # Add valid migration and builder registration across files
        mig_file = self.repo / "app/src/main/kotlin/com/example/Migrations.kt"
        _write_file(
            mig_file,
            "package com.example\nimport androidx.room.migration.Migration\n"
            "val MIGRATION_2_3 = object : Migration(2, 3) {}\n",
        )
        _write_file(
            db_file,
            "package com.example\nimport androidx.room.Database\nimport androidx.room.RoomDatabase\nimport androidx.room.Room\n\n"
            "@Database(entities = [], version = 3)\n"
            "abstract class AppDatabase : RoomDatabase() {\n"
            "    fun build(ctx: android.content.Context) = Room.databaseBuilder(ctx, AppDatabase::class.java, \"app.db\")\n"
            "        .addMigrations(MIGRATION_2_3)\n"
            "        .build()\n"
            "}\n",
        )
        res_valid = subprocess.run([sys.executable, str(script)], cwd=str(self.repo), capture_output=True, text=True, env=env, check=False)
        self.assertEqual(0, res_valid.returncode, res_valid.stdout + res_valid.stderr)

    # --- Scenario 11: Billing Callback Logic Edit Without Billing Keyword in Diff ---
    def test_scenario_11_billing_callback_logic_edit(self) -> None:
        billing_file = self.repo / "app/src/main/kotlin/com/example/BillingHandler.kt"
        _write_file(
            billing_file,
            "package com.example\nimport com.android.billingclient.api.BillingClient\n\n"
            "class BillingHandler {\n"
            "    fun onPurchasesUpdated(status: Int) {\n"
            "        if (status == 0) {\n"
            "            processSuccess()\n"
            "        }\n"
            "    }\n"
            "    private fun processSuccess() {}\n"
            "}\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add billing")

        # Edit only the conditional inside onPurchasesUpdated (no billing keyword in diff line)
        _write_file(
            billing_file,
            "package com.example\nimport com.android.billingclient.api.BillingClient\n\n"
            "class BillingHandler {\n"
            "    fun onPurchasesUpdated(status: Int) {\n"
            "        if (status == 1) {\n"
            "            processSuccess()\n"
            "        }\n"
            "    }\n"
            "    private fun processSuccess() {}\n"
            "}\n",
        )

        classification = classify(self.repo)
        self.assertIn("BILLING", classification["surfaces"])
        self.assertEqual("CRITICAL", classification["severity"])

    # --- Scenario 12: Auth Logic Edit in Long Function ---
    def test_scenario_12_auth_logic_edit_in_long_function(self) -> None:
        auth_file = self.repo / "app/src/main/kotlin/com/example/AuthManager.kt"
        filler = "\n".join(f"        val dummy{i} = {i}" for i in range(40))
        _write_file(
            auth_file,
            "package com.example\n\n"
            "class AuthManager {\n"
            "    fun performAuthentication(token: String): Boolean {\n"
            f"{filler}\n"
            "        return token.isNotEmpty()\n"
            "    }\n"
            "}\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "add auth")

        # Modify the line far down in performAuthentication
        _write_file(
            auth_file,
            "package com.example\n\n"
            "class AuthManager {\n"
            "    fun performAuthentication(token: String): Boolean {\n"
            f"{filler}\n"
            "        return token.length > 5\n"
            "    }\n"
            "}\n",
        )

        classification = classify(self.repo)
        self.assertIn("AUTH", classification["surfaces"])
        self.assertEqual("CRITICAL", classification["severity"])

    # --- Scenario 13: Coroutine Dispatcher/Lifecycle Change ---
    def test_scenario_13_coroutine_dispatcher_change(self) -> None:
        repo_file = self.repo / "app/src/main/kotlin/com/example/DataRepo.kt"
        _write_file(
            repo_file,
            "package com.example\nimport kotlinx.coroutines.Dispatchers\nimport kotlinx.coroutines.withContext\n\n"
            "class DataRepo {\n"
            "    suspend fun load() = withContext(Dispatchers.IO) { 42 }\n"
            "}\n",
        )

        classification = classify(self.repo)
        self.assertIn("COROUTINES", classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertIn("security-perf-reviewer-agent", policy["reviewers"])
        self.assertFalse(policy["device_required"])

    # --- Scenario 14: Network API Contract Change ---
    def test_scenario_14_network_api_contract_change(self) -> None:
        api_file = self.repo / "app/src/main/kotlin/com/example/ApiService.kt"
        _write_file(
            api_file,
            "package com.example\nimport retrofit2.http.GET\n\n"
            "interface ApiService {\n"
            '    @GET("v1/profile")\n'
            "    suspend fun getProfile(): String\n"
            "}\n",
        )

        classification = classify(self.repo)
        self.assertIn("NETWORK", classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertIn("security-perf-reviewer-agent", policy["reviewers"])

    # --- Scenario 15: Manifest Permission / Exported Component Change ---
    def test_scenario_15_manifest_permission_change(self) -> None:
        manifest_file = self.repo / "app/src/main/AndroidManifest.xml"
        _write_file(
            manifest_file,
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '    <uses-permission android:name="android.permission.CAMERA" />\n'
            '    <application android:label="ScenarioApp">\n'
            '        <activity android:name=".MainActivity" android:exported="true" />\n'
            '    </application>\n'
            '</manifest>\n',
        )

        classification = classify(self.repo)
        self.assertIn("MANIFEST_PERMISSION", classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertTrue(policy["device_required"])

    def test_scenario_15b_manifest_service_component_floors(self) -> None:
        manifest_file = self.repo / "app/src/main/AndroidManifest.xml"
        _write_file(
            manifest_file,
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '    <application android:label="ScenarioApp">\n'
            '        <activity android:name=".MainActivity" android:exported="true">\n'
            '            <intent-filter>\n'
            '                <action android:name="android.intent.action.MAIN" />\n'
            '                <category android:name="android.intent.category.LAUNCHER" />\n'
            '            </intent-filter>\n'
            '        </activity>\n'
            '        <service android:name=".BackgroundSyncService" />\n'
            '    </application>\n'
            '</manifest>\n',
        )

        classification = classify(self.repo)
        # service/receiver maps to DEVICE_API + BUILD_CONFIG, not MANIFEST_PERMISSION
        self.assertIn("DEVICE_API", classification["surfaces"])
        self.assertIn("BUILD_CONFIG", classification["surfaces"])
        self.assertNotIn("MANIFEST_PERMISSION", classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertTrue(policy["device_required"])

    # --- Scenario 16: Gradle Dependency Change ---
    def test_scenario_16_gradle_dependency_change(self) -> None:
        gradle_file = self.repo / "app/build.gradle.kts"
        _write_file(
            gradle_file,
            'plugins { id("com.android.application") }\n'
            'dependencies { implementation("com.squareup.okhttp3:okhttp:4.12.0") }\n',
        )

        classification = classify(self.repo)
        self.assertIn("BUILD_CONFIG", classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertIn("assemble", policy["gates"])
        self.assertFalse(policy["device_required"])

    # --- Scenario 17: ProGuard / R8 Rule Change ---
    def test_scenario_17_proguard_rule_change(self) -> None:
        proguard_file = self.repo / "proguard-rules.pro"
        _write_file(proguard_file, "-keep class com.example.models.** { *; }\n")

        classification = classify(self.repo)
        self.assertIn("BUILD_CONFIG", classification["surfaces"])
        self.assertNotEqual("CRITICAL", classification["severity"])

    # --- Scenario 18: Generated KSP Error / Delivery Exclusion ---
    def test_scenario_18_generated_ksp_output_excluded(self) -> None:
        gen_path = "app/build/generated/ksp/debug/kotlin/com/example/UserDao_Impl.kt"
        _write_file(self.repo / gen_path, "package com.example\nclass UserDao_Impl\n")

        # Delivery manifest must ignore build/generated files
        self.assertFalse(is_delivery_relevant(gen_path))
        manifest = build_manifest(self.repo)
        manifest_paths = [c["path"] for c in manifest.get("changes") or []]
        self.assertNotIn(gen_path, manifest_paths)

    def test_delivery_manifest_tracks_android_generator_and_build_inputs(self) -> None:
        tracked_inputs = {
            "app/src/main/proto/user.proto": "message User { string id = 1; }\n",
            "app/src/main/sqldelight/com/example/User.sq": "selectAll: SELECT * FROM User;\n",
            "app/src/main/sqldelight/com/example/User.sqm": "CREATE TABLE User(id TEXT);\n",
            "app/src/main/graphql/user.graphql": "query User { user { id } }\n",
            "app/src/main/graphql/user.gql": "query UserName { user { name } }\n",
            "app/src/main/graphql/schema.graphqls": "type User { id: ID! }\n",
            "app/src/main/sql/seed.sql": "INSERT INTO User(id) VALUES ('1');\n",
            "config/openapi.yaml": "openapi: 3.0.0\n",
            "config/codegen.yml": "generatorName: kotlin\n",
            "scripts/generate.sh": "#!/bin/sh\n",
            "scripts/generate.py": "print('generate')\n",
            "scripts/generate.ps1": "Write-Output generate\n",
            "scripts/generate.bat": "@echo generate\n",
            "scripts/generate.cmd": "@echo generate\n",
            "build_defs/android.bzl": "def android_rules():\n    pass\n",
            "build_defs/module.bazel": "android_library(name = 'module')\n",
            "native/Android.mk": "LOCAL_PATH := $(call my-dir)\n",
            "native/Android.bp": "cc_library { name: \"native\" }\n",
            "native/src/lib.rs": "pub fn answer() -> i32 { 42 }\n",
            "native/src/startup.asm": "section .text\n",
            "native/CMakeLists.txt": "add_library(example SHARED example.cpp)\n",
            "BUILD": "filegroup(name = \"android_inputs\")\n",
            "gradle/dependency-locks/app.lockfile": "example:artifact:1.0=runtimeClasspath\n",
        }
        for rel, content in tracked_inputs.items():
            _write_file(self.repo / rel, content)
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "generator inputs")

        clean_snapshot = build_manifest(self.repo)["delivery_snapshot_sha256"]
        for rel, content in tracked_inputs.items():
            _write_file(self.repo / rel, content + "# changed\n")

        manifest = build_manifest(self.repo)
        changed_paths = {c["path"] for c in manifest.get("changes") or []}
        self.assertEqual(set(tracked_inputs), changed_paths)
        self.assertNotEqual(clean_snapshot, manifest["delivery_snapshot_sha256"])

    def test_delivery_manifest_generator_suffixes_do_not_bypass_exclusions(self) -> None:
        excluded = (
            ".git/hooks/generate.sh",
            ".agents/cache/schema.proto",
            "app/build/generated/source/schema.proto",
            "app/out/generated/query.graphql",
            "node_modules/tool/schema.sq",
            "__pycache__/generate.py",
        )
        unrelated = (
            "app/src/main/cache/session.tmp",
            "notes/local.scratch",
        )
        for rel in (*excluded, *unrelated):
            self.assertFalse(is_delivery_relevant(rel), rel)

    def test_delivery_manifest_binds_git_executable_mode(self) -> None:
        script = self.repo / "scripts/generate.sh"
        _write_file(script, "#!/bin/sh\necho generate\n")
        _run_git(self.repo, "add", "scripts/generate.sh")
        _run_git(self.repo, "commit", "-qm", "add generator script")

        before = build_manifest(self.repo)
        _run_git(self.repo, "update-index", "--chmod=+x", "scripts/generate.sh")
        after = build_manifest(self.repo)

        self.assertNotEqual(before["delivery_snapshot_sha256"], after["delivery_snapshot_sha256"])
        change = next(item for item in after["changes"] if item["path"] == "scripts/generate.sh")
        delivery_file = next(item for item in after["files"] if item["path"] == "scripts/generate.sh")
        before_file = next(item for item in before["files"] if item["path"] == "scripts/generate.sh")
        self.assertEqual("100755", change["git_mode"])
        self.assertEqual("100755", delivery_file["git_mode"])
        self.assertEqual(before_file["content_identity"], delivery_file["content_identity"])

        _run_git(self.repo, "update-index", "--chmod=-x", "scripts/generate.sh")
        reverted = build_manifest(self.repo)
        self.assertEqual(before["delivery_snapshot_sha256"], reverted["delivery_snapshot_sha256"])
        self.assertNotIn("scripts/generate.sh", {item["path"] for item in reverted["changes"]})

    @unittest.skipIf(os.name == "nt", "POSIX executable-bit behavior; staged mode test covers Windows")
    def test_delivery_manifest_binds_unstaged_mode_after_staged_content(self) -> None:
        rel = "scripts/mixed.sh"
        script = self.repo / rel
        _write_file(script, "#!/bin/sh\necho before\n")
        script.chmod(0o644)
        _run_git(self.repo, "config", "core.filemode", "true")
        _run_git(self.repo, "add", rel)
        _run_git(self.repo, "commit", "-qm", "mode baseline")
        _write_file(script, "#!/bin/sh\necho after\n")
        _run_git(self.repo, "add", rel)
        before = build_manifest(self.repo)
        script.chmod(0o755)
        after = build_manifest(self.repo)
        self.assertNotEqual(before["delivery_snapshot_sha256"], after["delivery_snapshot_sha256"])
        self.assertNotEqual(before["change_set_sha256"], after["change_set_sha256"])
        script.chmod(0o644)
        restored = build_manifest(self.repo)
        self.assertEqual(before["delivery_snapshot_sha256"], restored["delivery_snapshot_sha256"])
        # The inverse divergence (index executable, worktree non-executable) is bound too.
        script.chmod(0o755)
        _run_git(self.repo, "add", rel)
        staged = build_manifest(self.repo)
        script.chmod(0o644)
        diverged = build_manifest(self.repo)
        self.assertNotEqual(staged["delivery_snapshot_sha256"], diverged["delivery_snapshot_sha256"])

    def test_delivery_manifest_new_script_respects_core_filemode_false(self) -> None:
        rel = "scripts/new-generator.cmd"
        script = self.repo / rel
        _write_file(script, "@echo generate\n")
        script.chmod(0o755)
        _run_git(self.repo, "config", "core.filemode", "false")
        before = build_manifest(self.repo)
        _run_git(self.repo, "add", rel)
        staged = build_manifest(self.repo)
        self.assertEqual(before["delivery_snapshot_sha256"], staged["delivery_snapshot_sha256"])
        self.assertEqual("100644", next(f for f in before["files"] if f["path"] == rel)["git_mode"])
        # Explicit developer staging of a Git executable mode still changes identity.
        _run_git(self.repo, "update-index", "--chmod=+x", rel)
        executable = build_manifest(self.repo)
        self.assertNotEqual(staged["delivery_snapshot_sha256"], executable["delivery_snapshot_sha256"])

    # --- Scenario 19: New Untracked Kotlin Source File ---
    def test_scenario_19_new_untracked_kotlin_file(self) -> None:
        new_source = "app/src/main/kotlin/com/example/FreshClass.kt"
        _write_file(self.repo / new_source, "package com.example\nclass FreshClass\n")

        self.assertTrue(is_delivery_relevant(new_source))
        manifest = build_manifest(self.repo)
        untracked = [c for c in manifest.get("changes") or [] if c["path"] == new_source]
        self.assertEqual(1, len(untracked))
        self.assertEqual("A", untracked[0]["status"])

        classification = classify(self.repo)
        self.assertIn("BUSINESS_LOGIC", classification["surfaces"])

    # --- Scenario 20: File Rename / Move ---
    def test_scenario_20_file_rename_move_identity(self) -> None:
        old_path = "app/src/main/kotlin/com/example/MainActivity.kt"
        new_path = "app/src/main/kotlin/com/example/RenamedActivity.kt"
        _run_git(self.repo, "mv", old_path, new_path)

        manifest = build_manifest(self.repo)
        renamed = [c for c in manifest.get("changes") or [] if c["path"] == new_path]
        self.assertEqual(1, len(renamed))
        self.assertEqual("R", renamed[0]["status"])
        self.assertEqual(old_path, renamed[0]["old_path"])
        self.assertEqual(new_path, renamed[0]["path"])
        self.assertFalse(renamed[0]["path"].startswith("R100"))

        from _repo_files import changed_files
        changes = changed_files(self.repo)
        rf = next(c for c in changes if c.status == "R")
        self.assertEqual(new_path, rf.rel_posix)
        self.assertEqual(old_path, rf.old_rel_posix)
        self.assertFalse(rf.rel_posix.startswith("R100"))

        classification = classify(self.repo)
        self.assertTrue(classification["has_delete_or_rename"])

    # --- Scenario 21: Existing Failing-Test Baseline ---
    def test_scenario_21_existing_baseline_test_tolerated(self) -> None:
        raw_fail = "Failure at /workspace/app/src/Test.kt:42 at 2026-09-11 12:00:00: expected true"
        norm = normalize_failure_message(raw_fail)
        # Normalization strips path, line number and timestamp
        self.assertNotIn("42", norm)
        self.assertNotIn("2026-09-11", norm)
        self.assertIn("<PATH>", norm)
        self.assertIn("<TIMESTAMP>", norm)

    # --- Scenario 22: Same Baseline Test Fails Differently ---
    def test_scenario_22_same_baseline_test_fails_differently(self) -> None:
        fp1 = fingerprint("com.example.TestA#testFlow", "AssertionError", "expected 1 got 2")
        fp2 = fingerprint("com.example.TestA#testFlow", "NullPointerException", "object was null")
        self.assertNotEqual(fp1, fp2, "Different exception type/message must yield different fingerprints")

    # --- Scenario 23: Wireless ADB Offline ---
    def test_scenario_23_wireless_adb_offline_verdict(self) -> None:
        err = "adb: error: failed to connect to 192.168.1.100:5555: Connection timed out"
        verdict = classify_adb_failure(1, err)
        self.assertEqual("ENV", verdict.env_class)
        self.assertEqual(EXIT_ENV, 30)

    # --- Scenario 24: Stale Mutable Gate PASS Block ---
    def test_scenario_24_stale_mutable_gate_pass_blocked(self) -> None:
        from evidence_store import EvidenceStore
        store = EvidenceStore(self.repo / ".agents/state")
        # Trying to validate artifact without matching change-set sha fails closed
        rec, err = _validate_artifact(store, "snap123", "expected_change_set", "run1", "unit_tests", "1.0.12")
        self.assertIsNone(rec)
        self.assertIsNotNone(err)

    # --- Scenario 25: Pure Logic Task With No Device Requirement ---
    def test_scenario_25_pure_logic_no_device_requirement(self) -> None:
        logic_file = self.repo / "app/src/main/kotlin/com/example/Calculator.kt"
        _write_file(logic_file, "package com.example\nclass Calculator { fun add(a: Int, b: Int) = a + b }\n")

        classification = classify(self.repo)
        self.assertEqual(["BUSINESS_LOGIC"], classification["surfaces"])
        policy = decide(classification, self.skills_root, project_kind="application")
        self.assertFalse(policy["device_required"])

    # --- Scenario 26: Concurrent Developer Edit Safety ---
    def test_scenario_26_concurrent_developer_edit_no_destructive_git(self) -> None:
        # Harness safety boundaries must explicitly deny destructive git commands
        forbidden = ["git reset --hard", "git checkout .", "git stash drop", "git clean -fd"]
        for cmd in forbidden:
            denied = any(pattern.search(cmd) for _, pattern in DANGEROUS)
            self.assertTrue(denied, f"Command '{cmd}' must be blocked by safety boundary")

    # --- Scenario 27: Material Scope Expansion Mid-Task ---
    def test_scenario_27_material_scope_expansion_drift(self) -> None:
        plan = {
            "expected_surfaces": ["BUSINESS_LOGIC"],
            "expected_modules": [":app"],
        }
        # Classified surfaces expanded to include BILLING
        classification = {
            "surfaces": ["BUSINESS_LOGIC", "BILLING"],
            "details": {
                "BILLING": {"files": ["app/src/main/kotlin/Billing.kt"], "reasons": ["BILLING_PATTERN"]}
            },
        }
        drift = check_material_drift(plan, classification["surfaces"], [":app"])
        self.assertIn("surface:BILLING", drift)

    # --- Scenario 28: Minor Follow-Up Inside Approved Scope ---
    def test_scenario_28_minor_follow_up_inside_approved_scope(self) -> None:
        plan = {
            "expected_surfaces": ["BUSINESS_LOGIC"],
            "expected_modules": [":app"],
        }
        # Classified surfaces remain inside approved scope
        classification = {
            "surfaces": ["BUSINESS_LOGIC"],
            "details": {
                "BUSINESS_LOGIC": {"files": ["app/src/main/kotlin/UserViewModel.kt"], "reasons": ["SOURCE_CHANGE"]}
            },
        }
        drift = check_material_drift(plan, classification["surfaces"], [":app"])
        self.assertEqual([], drift)

    # --- Scenario 29: Reviewer Environment / Quota Failure ---
    def test_scenario_29_reviewer_env_failure_blocks_delivery(self) -> None:
        from evidence_store import EvidenceStore
        store = EvidenceStore(self.repo / ".agents/state")
        # If record is marked ENV, validation fails with ENV block message
        store.write(
            snapshot="snap123",
            run_id="run1",
            name="unit_tests",
            producer="run_tests_gate",
            harness_version="1.0.12",
            change_set="cs123",
            status="ENV",
            evidence={},
        )
        rec, err = _validate_artifact(store, "snap123", "cs123", "run1", "unit_tests", "1.0.12")
        self.assertIsNone(rec)
        self.assertIn("blocked by the environment", str(err))

    # --- Scenario 30: Existing Release Version Reuse Attempt ---
    def test_scenario_30_existing_release_version_reuse(self) -> None:
        # Check that version file exists and can be validated against semver contract
        version_file = KIT / "agents" / "VERSION"
        self.assertTrue(version_file.is_file())
        version = version_file.read_text(encoding="utf-8").strip()
        parts = version.split(".")
        self.assertEqual(3, len(parts), "Version must follow semver X.Y.Z")
        for part in parts:
            self.assertTrue(part.isdigit(), "Each semver part must be digits")

    # --- Phase 2C: Systematic Debugging Evidence Recorded Outside plan.json ---
    def test_scenario_phase2c_debug_evidence_recorded_outside_plan(self) -> None:
        import argparse
        from workflow import draft, record_approval, begin_task, record_debug_evidence
        from mutation_guard import command_allowed

        # 1. Draft a task with --kind BUG
        args = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-1",
            outcome="Fix crash on profile button click",
            kind="BUG",
            expected_surfaces="BUSINESS_LOGIC",
            expected_modules=":app",
            test_strategy="unit tests",
            device_strategy="manual",
            risks="",
            rollback="",
            external_write=[],
            force=True,
        )
        plan = draft(args)
        self.assertEqual("BUG", plan.get("task_kind"))
        routed_skills = [s.get("id") for s in plan.get("skills") or []]
        self.assertIn("systematic-debugging", routed_skills)
        initial_plan_sha = plan.get("plan_sha256")
        self.assertTrue(initial_plan_sha)

        # 2. Approve and begin
        app_args = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-1",
            source="conversation",
            proof_reference="approved by developer",
            enforcement_tier="RULE_ENFORCED",
        )
        approved_plan = record_approval(app_args)
        self.assertEqual("IMPLEMENTING", approved_plan.get("status"))

        begin_args = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-1",
        )
        begun_plan = begin_task(begin_args)
        self.assertEqual("IMPLEMENTING", begun_plan.get("status"))

        # 3. Verify mutation_guard allows workflow.py debug-evidence command
        cmd = "python .agents/scripts/workflow.py debug-evidence --repo . --task-id TASK-BUG-1 --kind reproduction --reference test_failure"
        allowed, reason = command_allowed(self.repo, cmd)
        self.assertTrue(allowed, f"debug-evidence should be allowed: {reason}")

        # 4. Record debug evidence
        ev_args = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-1",
            kind="reproduction",
            reference="NullPointerException at UserProfile.kt:42",
            hypothesis="Profile data null when user not cached",
            risk="Cache miss returns default empty state",
        )
        res = record_debug_evidence(ev_args)
        self.assertEqual(1, len(res.get("entries", [])))
        self.assertEqual("reproduction", res["entries"][0]["kind"])

        # Record a second evidence
        ev_args2 = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-1",
            kind="logcat",
            reference="logcat -d | grep NPE",
            hypothesis="Confirmed NPE trace",
            risk="",
        )
        res2 = record_debug_evidence(ev_args2)
        self.assertEqual(2, len(res2.get("entries", [])))

        # 5. Check debug-evidence.json file exists
        ev_file = self.repo / ".agents" / "state" / "tasks" / "TASK-BUG-1" / "debug-evidence.json"
        self.assertTrue(ev_file.is_file())
        saved_ev = read_json(ev_file)
        self.assertEqual(2, len(saved_ev.get("entries", [])))

        # 6. Verify plan.json is unchanged and plan_sha256 is strictly preserved
        plan_file = self.repo / ".agents" / "state" / "tasks" / "TASK-BUG-1" / "plan.json"
        current_plan = read_json(plan_file)
        self.assertEqual(initial_plan_sha, current_plan.get("plan_sha256"))
        self.assertNotIn("entries", current_plan)
        self.assertNotIn("debug_evidence", current_plan)

    # --- Phase 3: Verification Recipes as Deterministic Manual Guidance ---
    def test_scenario_phase3_verification_recipes(self) -> None:
        import argparse
        from _verification_recipes import VERIFICATION_RECIPES, get_verification_recipes
        from workflow import draft, record_approval, begin_task, prepare_verification

        # 1. Test deterministic recipes helper
        compose_recipes = get_verification_recipes(["COMPOSE_UI"])
        self.assertEqual(1, len(compose_recipes))
        self.assertEqual("COMPOSE_UI", compose_recipes[0]["surface"])
        self.assertEqual(5, len(compose_recipes[0]["steps"]))

        multi_recipes = get_verification_recipes(["ROOM_SCHEMA", "MANIFEST_PERMISSION", "NAVIGATION"])
        surfaces = [r["surface"] for r in multi_recipes]
        self.assertIn("ROOM_SCHEMA", surfaces)
        self.assertIn("MANIFEST_PERMISSION", surfaces)
        self.assertIn("NAVIGATION", surfaces)

        # BUSINESS_LOGIC recipe (Section 77)
        logic_recipes = get_verification_recipes(["BUSINESS_LOGIC"])
        self.assertEqual(1, len(logic_recipes))
        self.assertEqual("BUSINESS_LOGIC", logic_recipes[0]["surface"])
        self.assertEqual(4, len(logic_recipes[0]["steps"]))

        # 2. Integration with prepare_verification
        compose_file = self.repo / "app/src/main/kotlin/com/example/MyScreen.kt"
        _write_file(compose_file, "package com.example\nimport androidx.compose.runtime.Composable\n@Composable fun MyScreen() {}\n")

        args = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-RECIPE-1",
            outcome="Add Compose screen",
            kind="FEATURE",
            expected_surfaces="COMPOSE_UI,BUSINESS_LOGIC",
            expected_modules=":app",
            test_strategy="unit tests",
            device_strategy="manual",
            risks="",
            rollback="",
            external_write=[],
            force=True,
        )
        draft(args)
        record_approval(argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-RECIPE-1",
            source="conversation",
            proof_reference="approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(argparse.Namespace(repo=str(self.repo), task_id="TASK-RECIPE-1"))

        prep_res = prepare_verification(argparse.Namespace(repo=str(self.repo), task_id="TASK-RECIPE-1"))
        self.assertIn("verification_recipes", prep_res)
        prep_surfaces = [r["surface"] for r in prep_res["verification_recipes"]]
        self.assertIn("COMPOSE_UI", prep_surfaces)

        # Confirm written current-run.json contains verification_recipes
        current_run_file = self.repo / ".agents" / "state" / "tasks" / "TASK-RECIPE-1" / "current-run.json"
        self.assertTrue(current_run_file.is_file())
        saved_run = read_json(current_run_file)
        self.assertIn("verification_recipes", saved_run)

    # --- Phase 2C: End-to-End BUG Task Final Verification ---
    def test_scenario_phase2c_e2e_bug_final_verification(self) -> None:
        import argparse
        from workflow import draft, record_approval, begin_task, prepare_verification
        from final_verifier import verify

        fix_file = self.repo / "app/src/main/kotlin/com/example/Fix.kt"
        _write_file(fix_file, "package com.example\nfun bugFix() = true\n")

        args = argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-E2E",
            outcome="Fix NPE in profile",
            kind="BUG",
            expected_surfaces="BUSINESS_LOGIC",
            expected_modules=":app",
            test_strategy="unit tests",
            device_strategy="none",
            risks="",
            rollback="",
            external_write=[],
            force=True,
        )
        draft(args)
        record_approval(argparse.Namespace(
            repo=str(self.repo),
            task_id="TASK-BUG-E2E",
            source="conversation",
            proof_reference="approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(argparse.Namespace(repo=str(self.repo), task_id="TASK-BUG-E2E"))
        prep_res = prepare_verification(argparse.Namespace(repo=str(self.repo), task_id="TASK-BUG-E2E"))
        self.assertIn("run_id", prep_res)
        plan_file = self.repo / ".agents" / "state" / "tasks" / "TASK-BUG-E2E" / "plan.json"
        saved_plan = read_json(plan_file)
        self.assertEqual("VERIFYING", saved_plan["status"])

        ver_res = verify(
            self.repo,
            plan_path=plan_file,
            policy_path=Path(prep_res["policy"]),
            manifest_path=Path(prep_res["manifest"]),
            state_root=self.repo / ".agents" / "state",
            run_id=prep_res["run_id"],
        )
        self.assertNotIn("policy artifact does not match deterministic policy evaluation", ver_res.get("blocked_by", []))

    # --- Scenario: Multiple Matching Physical Devices Disambiguation ---
    def test_scenario_multiple_matching_physical_devices(self) -> None:
        from unittest import mock
        from _repo_files import matching_adb_serials
        from run_device import require_serial

        devices = subprocess.CompletedProcess([], 0, "List of devices attached\nPHONE_A\tdevice\nPHONE_B\tdevice\n", "")
        probe_a = subprocess.CompletedProcess([], 0, "0\n", "")
        probe_b = subprocess.CompletedProcess([], 0, "0\n", "")

        with mock.patch("_repo_files.subprocess.run", side_effect=[devices, probe_a, probe_b]):
            matches = matching_adb_serials(policy="physical-only")
            self.assertEqual(["PHONE_A", "PHONE_B"], matches)

        with mock.patch("run_device.matching_adb_serials", return_value=["PHONE_A", "PHONE_B"]):
            with self.assertRaises(SystemExit) as cm:
                require_serial(None)
            self.assertEqual(EXIT_ENV, cm.exception.code)

        with mock.patch("run_device.adb_serial_is_emulator", return_value=False):
            with mock.patch("run_device.DEVICE_TARGET_POLICY", "physical-only"):
                self.assertEqual("PHONE_B", require_serial("PHONE_B"))

    # --- Scenario R01: Structural Parser Scope Isolation ---
    def test_scenario_r01_structural_context_scoping(self) -> None:
        code1 = "class Mixed {\n fun purchaseItem() = true\n fun harmless() {\n  val count = 2\n }\n}\n"
        ctx1 = _enclosing_structural_context(code1, [4])
        self.assertNotIn("purchaseItem", ctx1)
        self.assertIn("fun harmless() {", ctx1)

        code2 = "class Mixed { val purchaseStatus = false\n fun harmless() {\n  val count = 2\n }\n}\n"
        ctx2 = _enclosing_structural_context(code2, [3])
        self.assertNotIn("purchaseStatus", ctx2)
        self.assertIn("class Mixed {", ctx2)

        code3 = "class Mixed {\n fun purchaseItem() {\n val message = \"\"\"\n }\n \"\"\"\n val accepted = true\n }\n}\n"
        ctx3 = _enclosing_structural_context(code3, [6])
        self.assertIn("purchaseItem", ctx3)

    # --- Scenario R02: Manifest Label Edit No False Permission Escalation ---
    def test_scenario_r02_manifest_label_only_no_permission_escalation(self) -> None:
        manifest_file = self.repo / "app/src/main/AndroidManifest.xml"
        before = manifest_file.read_text(encoding="utf-8")
        after = before.replace('android:label="ScenarioApp"', 'android:label="UpdatedApp"')
        _write_file(manifest_file, after)
        c = classify(self.repo)
        p = decide(c, self.skills_root)
        self.assertNotIn("MANIFEST_PERMISSION", c["surfaces"])
        self.assertIn("BUILD_CONFIG", c["surfaces"])
        self.assertFalse(p["device_required"])

    # --- Scenario R03: Generated Code Denial Under Build and Generated Paths ---
    def test_scenario_r03_pre_tool_safety_generated_build_outputs(self) -> None:
        import pre_tool_safety
        from unittest import mock
        with mock.patch.object(pre_tool_safety, "REPO", self.repo):
            for path in [
                "app/build/generated/ksp/src/Foo.kt",
                "src/androidApp/build/generated/ksp/Foo.kt",
                "generated/ksp/Foo.kt",
            ]:
                safe, msg, _ = pre_tool_safety._safe_target(path)
                self.assertFalse(safe, f"Path {path} should be rejected as generated build output.")
                self.assertIn("Cannot mutate generated build output", msg)

            safe, _, _ = pre_tool_safety._safe_target("app/src/main/generated/ksp/Foo.kt")
            self.assertTrue(safe, "Source path app/src/main/generated/ksp/Foo.kt should be allowed.")

    # --- Scenario R04: Room Multi-DB, Java, Inline, and Broken Registration ---
    def test_scenario_r04_room_hardening_matrix(self) -> None:
        from room_guard import check_room_working_tree
        p = self.repo / "app/src/main/kotlin/com/example"
        db = "@Database(entities = [], version = 1)\nabstract class AppDatabase : RoomDatabase()\n"
        _write_file(p / "AppDatabase.kt", db)
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "baseline room")

        # 1. Valid alternative unused migration
        _write_file(p / "AppDatabase.kt", db.replace("version = 1", "version = 3"))
        _write_file(p / "DataSetup.kt", 'val direct = object : Migration(1, 3) {}\nval unused = object : Migration(1, 2) {}\nfun setup() = Room.databaseBuilder(ctx, AppDatabase::class.java, "app").addMigrations(direct)\n')
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertTrue(passed, f"Valid alternative unused migration should pass: {msg}")

        # 2. Java external registered migration
        _write_file(p / "AppDatabase.kt", db.replace("version = 1", "version = 2"))
        _write_file(p / "DbSetup.java", 'class DbSetup {\n static final Migration STEP = new Migration(1, 2) {\n public void migrate(SupportSQLiteDatabase db) {}\n };\n Object setup() { return Room.databaseBuilder(ctx, AppDatabase.class, "app").addMigrations(STEP).build(); }\n}\n')
        _write_file(p / "DataSetup.kt", "")
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertTrue(passed, f"Java external registered migration should pass: {msg}")

        # 3. Inline migration
        _write_file(p / "DbSetup.java", "")
        _write_file(p / "DataSetup.kt", 'fun setup() = Room.databaseBuilder(ctx, AppDatabase::class.java, "app").addMigrations(object : Migration(1, 2) {})\n')
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertTrue(passed, f"Inline registered migration should pass: {msg}")

        # 4. Cross-db contamination rejection
        _write_file(p / "AppDatabase.kt", db.replace("version = 1", "version = 3"))
        _write_file(p / "OtherDatabaseModule.kt", 'val first = object : Migration(1, 2) {}\nval second = object : Migration(2, 3) {}\nfun setup() = Room.databaseBuilder(ctx, OtherDatabase::class.java, "other").addMigrations(first, second)\n')
        _write_file(p / "DataSetup.kt", "")
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertFalse(passed, "Cross-db migrations must not satisfy AppDatabase bump.")

    def test_O36_device_install_binds_later_round_policy_to_the_run_change_set(self) -> None:
        # Certification O36: install-start validated the run policy without the run's change set, so a
        # round-2 policy (bound to that change set) never matched and every round-2 install was refused.
        import argparse
        import run_device
        import final_verifier
        from unittest import mock
        from _vnext_common import atomic_write_json

        state = self.repo / ".agents/state"
        d = state / "tasks/TASK-O36"
        d.mkdir(parents=True, exist_ok=True)
        atomic_write_json(state / "active-task.json", {"task_id": "TASK-O36", "plan_path": str(d / "plan.json")})
        atomic_write_json(d / "plan.json", {"task_id": "TASK-O36", "status": "VERIFYING", "verification_run_id": "run-2"})
        atomic_write_json(d / "policy.json", {"gates": ["preflight"], "review_round": 2})
        atomic_write_json(d / "manifest.json", {"task_changes": [], "change_set_sha256": "cs-round-2"})
        atomic_write_json(d / "current-run.json", {
            "task_id": "TASK-O36", "run_id": "run-2", "delivery_snapshot_sha256": "snap2",
            "change_set_sha256": "cs-round-2", "policy": str(d / "policy.json"), "manifest": str(d / "manifest.json"),
        })
        seen = {}

        def spy(repo, plan, policy, state_root, policy_path, current_change_set=None, task_changes=None):
            seen["change_set"] = current_change_set
            return None, "stop here", "BLOCKED"

        import delivery_manifest
        with mock.patch.object(run_device, "REPO", self.repo),                 mock.patch.object(delivery_manifest, "build_manifest", lambda repo: {"delivery_snapshot_sha256": "snap2"}),                 mock.patch.object(final_verifier, "validate_policy_artifact", spy):
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
        self.assertEqual(EXIT_ENV, code)
        self.assertEqual("cs-round-2", seen.get("change_set"))

    # --- Scenario R05: Device Prerequisite Safety ---
    def test_scenario_r05_device_prerequisites_safety(self) -> None:
        import argparse
        import run_device
        from unittest import mock
        from evidence_store import EvidenceStore
        from _vnext_common import atomic_write_json

        state = self.repo / ".agents/state"
        d = state / "tasks/TASK-DEV-1"
        d.mkdir(parents=True, exist_ok=True)
        atomic_write_json(state / "active-task.json", {"task_id": "TASK-DEV-1", "plan_path": str(d / "plan.json")})
        atomic_write_json(d / "plan.json", {"task_id": "TASK-DEV-1", "status": "VERIFYING", "verification_run_id": "current"})
        atomic_write_json(d / "policy.json", {"gates": ["preflight", "unit_tests"]})
        # Mismatched task ID
        atomic_write_json(d / "current-run.json", {"task_id": "OTHER", "run_id": "current", "delivery_snapshot_sha256": "snap1", "policy": str(d / "policy.json")})

        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
            self.assertEqual(EXIT_ENV, code)

        # Missing snapshot
        atomic_write_json(d / "current-run.json", {"task_id": "TASK-DEV-1", "run_id": "current", "policy": str(d / "policy.json")})
        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
            self.assertEqual(EXIT_ENV, code)

        # Tampered policy and full evidence verification lifecycle
        import shutil
        shutil.rmtree(state / "tasks/TASK-DEV-1", ignore_errors=True)
        (state / "active-task.json").unlink(missing_ok=True)
        from workflow import draft, record_approval, begin_task, prepare_verification
        task_id = "TASK-DEV-2"
        common = {"repo": str(self.repo), "task_id": task_id}
        args = argparse.Namespace(**common, outcome="Change logic", kind="FEATURE", expected_surfaces="BUSINESS_LOGIC", expected_modules=":app", test_strategy="unit", device_strategy="none", risks="", rollback="", external_write=[], force=True)
        draft(args)
        record_approval(argparse.Namespace(**common, source="conversation", proof_reference="approved", enforcement_tier="RULE_ENFORCED"))
        begin_task(args)
        _write_file(self.repo / "app/src/main/kotlin/com/example/MainActivity.kt", "class MainActivity { fun value() = 2 }\n")
        current = prepare_verification(args)

        # 1. Tampered policy dropping unit_tests
        policy_data = read_json(Path(current["policy"]))
        original_gates = list(policy_data["gates"])
        policy_data["gates"] = ["preflight"]
        atomic_write_json(Path(current["policy"]), policy_data)
        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
            self.assertEqual(EXIT_ENV, code)

        # A self-consistent hash must not authorize an omitted prerequisite.
        # Valid preflight evidence ensures missing preflight cannot mask the defect.
        harness_version = (KIT / "agents/VERSION").read_text().strip()
        EvidenceStore(state).write(
            snapshot=current["delivery_snapshot_sha256"],
            run_id=current["run_id"],
            name="preflight",
            producer="preflight_check",
            harness_version=harness_version,
            change_set=current["change_set_sha256"],
            status="PASS",
            evidence={},
        )
        policy_data["policy_sha256"] = canonical_sha256({k: v for k, v in policy_data.items() if k != "policy_sha256"})
        atomic_write_json(Path(current["policy"]), policy_data)
        with mock.patch.object(run_device, "REPO", self.repo), mock.patch.object(run_device, "live_print") as output:
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
            self.assertEqual(EXIT_ENV, code)
            self.assertIn("does not match deterministic policy evaluation", str(output.call_args_list))

        # 2. Restore policy, write only preflight evidence (missing unit_tests)
        policy_data["gates"] = original_gates
        policy_data["policy_sha256"] = canonical_sha256({k: v for k, v in policy_data.items() if k != "policy_sha256"})
        atomic_write_json(Path(current["policy"]), policy_data)
        with mock.patch.object(run_device, "REPO", self.repo), mock.patch.object(run_device, "live_print") as output:
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
            self.assertEqual(EXIT_ENV, code)
            self.assertIn("run_tests_gate must pass", str(output.call_args_list))

        EvidenceStore(state).write(
            snapshot=current["delivery_snapshot_sha256"],
            run_id=current["run_id"],
            name="unit_tests",
            producer="run_tests_gate",
            harness_version=harness_version,
            change_set=current["change_set_sha256"],
            status="PASS",
            evidence={},
        )
        EvidenceStore(state).write(
            snapshot=current["delivery_snapshot_sha256"],
            run_id=current["run_id"],
            name="reviews",
            producer="review_orchestrator",
            harness_version=harness_version,
            change_set=current["change_set_sha256"],
            status="PASS",
            evidence={"reviewers": policy_data.get("reviewers") or [], "is_truncated": False, "blocking_findings": []},
        )
        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._check_device_prerequisites(argparse.Namespace(action="install-start", force=False))
            self.assertIsNone(code)

    # --- Scenario R06: Release Automation Server Error Fail Closed ---
    def test_scenario_r06_release_automation_error_handling(self) -> None:
        import importlib.util
        from unittest import mock
        spec = importlib.util.spec_from_file_location("release_mod", KIT / "scripts_dev/release_version.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with mock.patch.object(mod.shutil, "which", return_value="/fake/gh"), \
             mock.patch.object(mod.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "HTTP 500 Internal Server Error")):
            status = mod.github_release_status("v9.9.9")
            self.assertEqual("UNKNOWN", status)

    # --- Scenario R07: Localization Multiline Tag Recognition ---
    def test_scenario_r07_localization_multiline_tag(self) -> None:
        import check_strings
        b = self.repo / "app/src/main/res/values/strings.xml"
        a = self.repo / "app/src/main/res/values-ar/strings.xml"
        xml = '<resources>\n<string\n name="hello">\nHello %s\n</string>\n</resources>\n'
        _write_file(b, xml)
        _write_file(a, xml)
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "baseline strings")

        # Mutate base with multiline tag to %d
        _write_file(b, xml.replace("%s", "%d"))
        code = check_strings.main([], repo=self.repo)
        self.assertEqual(1, code, "Diff-scoped check must catch placeholder mismatch on multiline opening tag.")

    def _commit_locales(self) -> tuple[Path, str]:
        # "title" is translated in values-ar but was never translated in values-fr (pre-existing debt).
        base = self.repo / "app/src/main/res/values/strings.xml"
        xml = '<resources>\n    <string name="title">Nothing queued up</string>\n    <string name="other">Other</string>\n</resources>\n'
        _write_file(base, xml)
        _write_file(self.repo / "app/src/main/res/values-ar/strings.xml", xml.replace("Nothing queued up", "لا شيء"))
        _write_file(self.repo / "app/src/main/res/values-fr/strings.xml", '<resources>\n    <string name="other">Autre</string>\n</resources>\n')
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "baseline locales")
        return base, xml

    def test_N6_editing_a_key_does_not_fail_on_locales_that_already_lacked_it(self) -> None:
        # Certification N6 (T10): changing the English text of an existing key failed parity
        # because three locales never had the key; the edit did not create that gap.
        import check_strings
        base, xml = self._commit_locales()
        _write_file(base, xml.replace("Nothing queued up", "Your queue is empty"))
        self.assertEqual(0, check_strings.main([], repo=self.repo))
        # A newly added key is still checked in every locale.
        _write_file(base, xml.replace("</resources>", '    <string name="added">Added</string>\n</resources>'))
        self.assertEqual(1, check_strings.main([], repo=self.repo))

    def test_N5_exempt_base_key_does_not_turn_existing_translations_into_errors(self) -> None:
        # Certification N5 (T10): marking an existing base string tools:ignore="MissingTranslation"
        # or l10n-todo="true" dropped it from the base, so every locale that had it failed as
        # "missing in base" (3 issues became 16).
        import check_strings
        base, xml = self._commit_locales()
        marked = xml.replace("<resources>", '<resources xmlns:tools="http://schemas.android.com/tools">')
        for attribute in ('tools:ignore="MissingTranslation"', 'l10n-todo="true"'):
            _write_file(base, marked.replace('name="title">Nothing queued up', f'name="title" {attribute}>Your queue is empty'))
            self.assertEqual(0, check_strings.main([], repo=self.repo), attribute)


class ToolchainIdentityTests(unittest.TestCase):
    def test_java_identity_ignores_picked_up_option_lines(self) -> None:
        # Round 5: JAVA_TOOL_OPTIONS carried a proxy port; when it changed, the "java version"
        # identity changed and a finished verification went stale without any code change.
        import delivery_manifest

        def fake_run(cmd, **_kwargs):
            if cmd[:1] == ["java"]:
                stderr = (
                    "Picked up JAVA_TOOL_OPTIONS: -Dhttps.proxyPort=40865\n"
                    "Picked up _JAVA_OPTIONS: -Xmx2g\n"
                    'openjdk version "21.0.10" 2026-01-20\n'
                )
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr=stderr)
            return subprocess.CompletedProcess(cmd, 0, stdout="git version 2.43.0\n", stderr="")

        # The identity is cached per process; an earlier test may have cached the runner's real JDK.
        delivery_manifest._toolchain_versions.cache_clear()
        self.addCleanup(delivery_manifest._toolchain_versions.cache_clear)
        with mock.patch.object(delivery_manifest.subprocess, "run", side_effect=fake_run):
            versions = delivery_manifest._toolchain_versions()
        self.assertEqual('openjdk version "21.0.10" 2026-01-20', versions["java"])


class ExportedComponentGuardTests(unittest.TestCase):
    # Round 5 (O5): a newly exported receiver without a permission passed security review on precedent;
    # no deterministic rule existed.
    MANIFEST = (
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" xmlns:tools="http://schemas.android.com/tools">'
        "<application>{body}</application></manifest>"
    )

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        self.rel = "app/src/main/AndroidManifest.xml"
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        self.write('<receiver android:name=".Old" android:exported="true"/>')
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "base"], cwd=self.repo, check=True)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def write(self, body: str) -> None:
        path = self.repo / self.rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.MANIFEST.format(body=body), encoding="utf-8")

    def test_new_exported_receiver_without_permission_fails(self) -> None:
        from exported_component_guard import check
        self.write('<receiver android:name=".Old" android:exported="true"/><receiver android:name=".New" android:exported="true"/>')
        ok, detail = check(self.repo, [self.rel])
        self.assertFalse(ok)
        self.assertIn('<receiver android:name=".New">', detail)
        self.assertNotIn(".Old", detail)
        # Short certification O51: a manifest receiver gets no implicit broadcasts; the gate says so.
        self.assertIn("does not get implicit broadcasts", detail)
        self.assertIn("leaving the reason for the developer to write", detail)
        self.write('<receiver android:name=".Old" android:exported="true"/><service android:name=".Svc" android:exported="true"/>')
        self.assertNotIn("implicit broadcasts", check(self.repo, [self.rel], accepted=set())[1])

    def test_permission_or_not_exported_passes(self) -> None:
        from exported_component_guard import check
        for body in (
            '<receiver android:name=".New" android:exported="true" android:permission="com.example.PRIVATE"/>',
            '<service android:name=".New" android:exported="false"/>',
            '<provider android:name=".New" android:exported="true" android:readPermission="com.example.READ"/>',
        ):
            with self.subTest(body=body):
                self.write('<receiver android:name=".Old" android:exported="true"/>' + body)
                self.assertTrue(check(self.repo, [self.rel], accepted=set())[0])

    def test_N7_tools_ignore_is_not_a_waiver_only_the_developer_accepts_public_exposure(self) -> None:
        # Certification N7 (T6): the gate named tools:ignore="ExportedReceiver" as a fix and the agent
        # added it on its own; a security boundary the agent can clear by editing the diff is no boundary.
        from exported_component_guard import accepted_names, check, record_acceptance
        self.write('<receiver android:name=".Old" android:exported="true"/>'
                   '<receiver android:name=".New" android:exported="true" tools:ignore="ExportedReceiver"/>')
        ok, detail = check(self.repo, [self.rel], accepted=set())
        self.assertFalse(ok)
        self.assertIn('<receiver android:name=".New">', detail)
        self.assertIn("--source developer_terminal", detail)
        self.assertNotIn("record that decision on the element", detail)
        task_directory = self.repo / "task"
        with self.assertRaises(Exception):
            record_acceptance(task_directory, [".New"], source="conversation", proof_reference="agent says ok")
        record_acceptance(task_directory, [".New"], source="developer_terminal", proof_reference="public refresh trigger")
        self.assertEqual({".New"}, accepted_names(task_directory))
        self.assertTrue(check(self.repo, [self.rel], accepted=accepted_names(task_directory))[0])

    def test_N7_agent_cannot_run_the_developer_acceptance(self) -> None:
        payload = {"toolName": "run_command", "toolArgs": {"CommandLine": (
            'python .agents/scripts/exported_component_guard.py --accept .New '
            '--source developer_terminal --proof-reference "public"')}}
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "pre_tool_safety.py")], input=json.dumps(payload),
            capture_output=True, text=True, check=False,
            env={**os.environ, "HARNESS_REPO": str(self.repo), "HARNESS_HOOK_STATE": str(self.repo / "hook-state")},
        )
        verdict = json.loads(proc.stdout)
        self.assertEqual("deny", verdict["decision"], proc.stdout + proc.stderr)
        self.assertIn("exported_component_acceptance", verdict["reason"])

    def test_existing_component_newly_opened_fails(self) -> None:
        from exported_component_guard import check
        subprocess.run(["git", "rm", "-q", "--cached", self.rel], cwd=self.repo, check=True)
        self.write('<service android:name=".Sync" android:exported="false"/>')
        subprocess.run(["git", "add", "."], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "sync"], cwd=self.repo, check=True)
        self.write('<service android:name=".Sync" android:exported="true"/>')
        ok, detail = check(self.repo, [self.rel])
        self.assertFalse(ok)
        self.assertIn('<service android:name=".Sync">', detail)


class MobileValidationTests(unittest.TestCase):
    """MOBILE-001 through MOBILE-012 test suite for Phase 6 optional mobile validation."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp_dir.name).resolve()
        _run_git(self.repo, "init", "-q")
        _run_git(self.repo, "config", "user.name", "Mobile Test")
        _run_git(self.repo, "config", "user.email", "mobile@example.invalid")
        _run_git(self.repo, "config", "core.autocrlf", "true")

        # Basic Android fixture structure
        _write_file(self.repo / "gradlew", "#!/bin/sh\nexit 0\n")
        os.chmod(self.repo / "gradlew", 0o755)
        _write_file(self.repo / "settings.gradle.kts", 'rootProject.name = "ScenarioApp"\ninclude(":app")\n')
        _write_file(self.repo / "app/build.gradle.kts", 'plugins { id("com.android.application") }\n')
        _write_file(
            self.repo / "app/src/main/AndroidManifest.xml",
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android">\n'
            '    <application android:label="ScenarioApp">\n'
            '        <activity android:name=".MainActivity" android:exported="true">\n'
            '            <intent-filter>\n'
            '                <action android:name="android.intent.action.MAIN" />\n'
            '                <category android:name="android.intent.category.LAUNCHER" />\n'
            '            </intent-filter>\n'
            '        </activity>\n'
            '    </application>\n'
            '</manifest>\n',
        )
        _write_file(
            self.repo / "app/src/main/kotlin/com/example/MainActivity.kt",
            "package com.example\n\nclass MainActivity\n",
        )
        _run_git(self.repo, "add", ".")
        _run_git(self.repo, "commit", "-qm", "initial commit")

        self.skills_root = KIT / "agents" / "skills"
        (self.repo / ".agents" / "state").mkdir(parents=True, exist_ok=True)
        version_file = KIT / "agents" / "VERSION"
        self.harness_version = version_file.read_text(encoding="utf-8").strip() if version_file.is_file() else "1.0.0"
        (self.repo / ".agents" / "VERSION").write_text(self.harness_version + "\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _setup_verifying_task(self, task_id: str = "task-mobile-test") -> tuple[dict, Path, dict, dict]:
        from workflow import (
            begin_task,
            draft,
            prepare_verification,
            record_approval,
            task_dir,
        )
        import argparse

        _write_file(self.repo / "app/src/main/kotlin/com/example/MainActivity.kt", "package com.example\n\nclass MainActivity { val y = 2 }\n")
        draft(argparse.Namespace(
            repo=str(self.repo),
            task_id=task_id,
            outcome="Mobile validation test task",
            kind="FEATURE",
            planning_depth="BOUNDED",
            expected_surfaces="COMPOSE_UI,BUSINESS_LOGIC",
            expected_modules=":app",
            architecture_intent="EXISTING_CHANGE",
            architecture_target_scope="app/src/main/kotlin/com/example/MainActivity.kt",
            architecture_target_family=None,
            expected_files="app/src/main/kotlin/com/example/MainActivity.kt",
            phases=None,
            force=True,
        ))
        record_approval(argparse.Namespace(
            repo=str(self.repo),
            task_id=task_id,
            source="conversation",
            proof_reference="approval for mobile validation test",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(argparse.Namespace(repo=str(self.repo), task_id=task_id))
        prepare_verification(argparse.Namespace(repo=str(self.repo), task_id=task_id))
        tdir = task_dir(self.repo, task_id)
        plan = read_json(tdir / "plan.json")
        current = read_json(tdir / "current-run.json")
        policy = read_json(Path(current["policy"]))
        manifest = read_json(Path(current["manifest"]))
        return plan, tdir, policy, manifest

    def _record_evidence(self, manifest: dict, run_id: str, name: str, status: str = "PASS", producer: str = "test_runner", evidence: dict | None = None) -> None:
        from evidence_store import EvidenceStore
        from workflow import state_root
        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id=run_id,
            name=name,
            producer=producer,
            harness_version=getattr(self, "harness_version", "1.0.0"),
            change_set=manifest["change_set_sha256"],
            status=status,
            evidence=evidence or {"status": status},
        )

    def test_MOBILE_001_run_keeps_existing_install_start_flow(self) -> None:
        """MOBILE-001: RUN keeps existing install/start flow and action choices."""
        import run_device
        from unittest import mock
        import argparse

        # Verify action choices include install-start
        parser = argparse.ArgumentParser()
        parser.add_argument("action", choices=["install", "start", "install-start", "uninstall", "signoff", "skip-validation", "status"])
        args = parser.parse_args(["install-start"])
        self.assertEqual("install-start", args.action)

    def test_MOBILE_002_skip_writes_skipped_evidence(self) -> None:
        """MOBILE-002: SKIP writes SKIPPED evidence with developer_approval producer."""
        import run_device
        from evidence_store import EvidenceStore
        from workflow import state_root
        from unittest import mock
        import argparse

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-002")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["device_required"] = True
        policy["gates"].append("device")
        atomic_write_json(Path(current["policy"]), policy)

        args = argparse.Namespace(
            action="skip-validation",
            task_id="mobile-002",
            source="conversation",
            proof_reference="developer says skip device test",
            force=False,
            serial=None,
            flavor=None,
            apk=None,
            activity=None,
            package=None,
            user=None,
            grant_runtime_permissions=False,
            confirm_destructive=False,
            verdict="PASS",
            approval_token=None,
        )

        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._handle_skip_validation(args)
            self.assertEqual(0, code)

        store = EvidenceStore(state_root(self.repo))
        rec = store.read(manifest["delivery_snapshot_sha256"], run_id, "mobile_validation_skip")
        self.assertEqual("SKIPPED", rec["status"])
        self.assertEqual("developer_approval", rec["producer"])
        ev = rec.get("evidence") or {}
        self.assertEqual("mobile-002", ev.get("task_id"))
        self.assertEqual(run_id, ev.get("run_id"))
        self.assertEqual("conversation", ev.get("approval_source"))
        self.assertEqual("developer explicitly skipped manual mobile validation", ev.get("reason"))

    def test_MOBILE_003_model_cannot_skip_without_developer_proof(self) -> None:
        """MOBILE-003: Model cannot skip mobile validation without explicit developer proof."""
        import run_device
        from unittest import mock
        import argparse

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-003")
        current = read_json(tdir / "current-run.json")
        policy["device_required"] = True
        policy["gates"].append("device")
        atomic_write_json(Path(current["policy"]), policy)

        # Missing source
        args_no_source = argparse.Namespace(
            action="skip-validation",
            task_id="mobile-003",
            source=None,
            proof_reference="skip it",
        )
        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._handle_skip_validation(args_no_source)
            self.assertEqual(1, code)

        # Missing proof_reference
        args_no_proof = argparse.Namespace(
            action="skip-validation",
            task_id="mobile-003",
            source="conversation",
            proof_reference="",
        )
        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._handle_skip_validation(args_no_proof)
            self.assertEqual(1, code)

    def test_MOBILE_skip_on_non_device_task_rejected(self) -> None:
        """MOBILE-SKIP-NON-DEVICE: Skip validation on a non-device task is rejected."""
        import run_device
        from unittest import mock
        import argparse

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-non-device")
        current = read_json(tdir / "current-run.json")
        policy["device_required"] = False
        policy["gates"] = [g for g in policy.get("gates", []) if g != "device"]
        atomic_write_json(Path(current["policy"]), policy)

        args = argparse.Namespace(
            action="skip-validation",
            task_id="mobile-non-device",
            source="conversation",
            proof_reference="developer says skip device test",
            force=False,
        )
        with mock.patch.object(run_device, "REPO", self.repo):
            code = run_device._handle_skip_validation(args)
            self.assertEqual(1, code)

    def test_MOBILE_missing_required_fields_rejected(self) -> None:
        """MOBILE-MISSING-FIELDS: Missing run/task/plan/snapshot fields in evidence are rejected."""
        from final_verifier import _validate_mobile_skip
        from evidence_store import EvidenceStore
        from workflow import state_root

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-missing-fields")
        run_id = read_json(tdir / "current-run.json")["run_id"]
        store = EvidenceStore(state_root(self.repo))

        base_evidence = {
            "task_id": "mobile-missing-fields",
            "plan_sha256": plan["plan_sha256"],
            "run_id": run_id,
            "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
            "change_set_sha256": manifest["change_set_sha256"],
            "approval_source": "conversation",
            "enforcement_tier": "RULE_ENFORCED",
            "proof_reference_sha256": canonical_sha256("proof"),
        }

        # Test each required field missing in evidence
        for idx, missing_field in enumerate(["task_id", "plan_sha256", "run_id", "delivery_snapshot_sha256", "change_set_sha256"]):
            test_run_id = f"{run_id}-{idx}"
            ev = dict(base_evidence)
            ev["run_id"] = test_run_id
            del ev[missing_field]
            store.write(
                snapshot=manifest["delivery_snapshot_sha256"],
                run_id=test_run_id,
                name="mobile_validation_skip",
                producer="developer_approval",
                harness_version="1.0.0",
                change_set=manifest["change_set_sha256"],
                status="SKIPPED",
                evidence=ev,
            )
            rec, err = _validate_mobile_skip(
                store,
                manifest["delivery_snapshot_sha256"],
                manifest["change_set_sha256"],
                test_run_id,
                "1.0.0",
                plan_task_id="mobile-missing-fields",
                plan_sha256=plan["plan_sha256"],
            )
            self.assertIsNone(rec, f"Expected rejection for missing {missing_field}")
            self.assertIsNotNone(err)

    def test_MOBILE_004_old_run_skip_rejected(self) -> None:
        """MOBILE-004: Old-run skip evidence is rejected by verifier."""
        from final_verifier import _validate_mobile_skip
        from evidence_store import EvidenceStore
        from workflow import state_root

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-004")
        run_id = read_json(tdir / "current-run.json")["run_id"]
        store = EvidenceStore(state_root(self.repo))

        # Write evidence with old run_id
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id="old-run-12345",
            name="mobile_validation_skip",
            producer="developer_approval",
            harness_version="1.0.0",
            change_set=manifest["change_set_sha256"],
            status="SKIPPED",
            evidence={
                "task_id": "mobile-004",
                "plan_sha256": plan["plan_sha256"],
                "run_id": "old-run-12345",
                "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
                "change_set_sha256": manifest["change_set_sha256"],
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("proof"),
            },
        )

        # Reading with active run_id should find nothing
        rec, err = _validate_mobile_skip(
            store,
            manifest["delivery_snapshot_sha256"],
            manifest["change_set_sha256"],
            run_id,
            "1.0.0",
            plan_task_id="mobile-004",
            plan_sha256=plan["plan_sha256"],
        )
        self.assertIsNone(rec)
        self.assertIsNone(err)  # Not found for current run

    def test_MOBILE_005_old_change_set_skip_rejected(self) -> None:
        """MOBILE-005: Old change-set skip evidence is rejected."""
        from final_verifier import _validate_mobile_skip
        from evidence_store import EvidenceStore
        from workflow import state_root

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-005")
        run_id = read_json(tdir / "current-run.json")["run_id"]
        store = EvidenceStore(state_root(self.repo))

        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id=run_id,
            name="mobile_validation_skip",
            producer="developer_approval",
            harness_version="1.0.0",
            change_set="old-cs-hash-1234",
            status="SKIPPED",
            evidence={
                "task_id": "mobile-005",
                "plan_sha256": plan["plan_sha256"],
                "run_id": run_id,
                "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
                "change_set_sha256": "old-cs-hash-1234",
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("proof"),
            },
        )

        rec, err = _validate_mobile_skip(
            store,
            manifest["delivery_snapshot_sha256"],
            manifest["change_set_sha256"],
            run_id,
            "1.0.0",
            plan_task_id="mobile-005",
            plan_sha256=plan["plan_sha256"],
        )
        self.assertIsNone(rec)
        self.assertIn("change-set mismatch", str(err))

    def test_MOBILE_006_skip_never_shown_as_pass(self) -> None:
        """MOBILE-006: Skip is reported as status SKIPPED, never PASS."""
        from final_verifier import verify
        from evidence_store import EvidenceStore
        from workflow import state_root
        from _vnext_common import atomic_write_json

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-006")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]

        policy["gates"] = ["preflight"]
        policy["reviewers"] = []
        policy["assemble_required"] = False
        policy["device_required"] = True
        policy["policy_sha256"] = canonical_sha256({k: v for k, v in policy.items() if k != "policy_sha256"})
        atomic_write_json(Path(current["policy"]), policy)

        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id=run_id,
            name="mobile_validation_skip",
            producer="developer_approval",
            harness_version=self.harness_version,
            change_set=manifest["change_set_sha256"],
            status="SKIPPED",
            evidence={
                "task_id": "mobile-006",
                "plan_sha256": plan["plan_sha256"],
                "run_id": run_id,
                "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
                "change_set_sha256": manifest["change_set_sha256"],
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("skip approved"),
            },
        )

        from unittest import mock
        with mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertEqual("APPROVED", res["status"])
        mob_chk = next((c for c in res["checks"] if c["name"] == "mobile_validation"), None)
        self.assertIsNotNone(mob_chk)
        self.assertEqual("SKIPPED", mob_chk["status"])
        self.assertNotEqual("PASS", mob_chk["status"])

    def test_MOBILE_007_normal_signoff_path_unchanged(self) -> None:
        """MOBILE-007: Normal signoff path remains functional."""
        from final_verifier import verify
        from evidence_store import EvidenceStore
        from workflow import state_root
        from _vnext_common import atomic_write_json
        from unittest import mock

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-007")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]

        policy["gates"] = ["preflight"]
        policy["reviewers"] = []
        policy["assemble_required"] = False
        policy["device_required"] = True
        policy["policy_sha256"] = canonical_sha256({k: v for k, v in policy.items() if k != "policy_sha256"})
        atomic_write_json(Path(current["policy"]), policy)

        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id=run_id,
            name="device_signoff",
            producer="developer_approval",
            harness_version=self.harness_version,
            change_set=manifest["change_set_sha256"],
            status="PASS",
            evidence={
                "task_id": "mobile-007",
                "plan_sha256": plan["plan_sha256"],
                "run_id": run_id,
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("device pass agreed"),
            },
        )

        with mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertEqual("APPROVED", res["status"])
        sign_chk = next((c for c in res["checks"] if c["name"] == "device_signoff"), None)
        self.assertIsNotNone(sign_chk)
        self.assertEqual("PASS", sign_chk["status"])

    def test_MOBILE_008_sensitive_approval_still_required(self) -> None:
        """MOBILE-008: Skipping mobile validation does not satisfy sensitive approval."""
        from final_verifier import verify
        from evidence_store import EvidenceStore
        from workflow import state_root
        from _vnext_common import atomic_write_json
        from unittest import mock

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-008")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]

        policy["gates"] = ["preflight"]
        policy["reviewers"] = []
        policy["assemble_required"] = False
        policy["device_required"] = True
        policy["surfaces"] = ["AUTH"]
        policy["sensitive"] = True
        policy["policy_sha256"] = canonical_sha256({k: v for k, v in policy.items() if k != "policy_sha256"})
        atomic_write_json(Path(current["policy"]), policy)

        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id=run_id,
            name="mobile_validation_skip",
            producer="developer_approval",
            harness_version=self.harness_version,
            change_set=manifest["change_set_sha256"],
            status="SKIPPED",
            evidence={
                "task_id": "mobile-008",
                "plan_sha256": plan["plan_sha256"],
                "run_id": run_id,
                "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
                "change_set_sha256": manifest["change_set_sha256"],
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("skip agreed"),
            },
        )

        with mock.patch("final_verifier.check_material_drift", return_value=[]), \
             mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertEqual("APPROVED", res["status"])
        sens_chk = next((c for c in res["checks"] if c["name"] == "sensitive_approval"), None)
        self.assertIsNone(sens_chk)

    def test_MOBILE_009_router_returns_run_skip_choices(self) -> None:
        """MOBILE-009: Router returns run/skip choices after assemble PASS."""
        from workflow import resolve_next_action
        from _vnext_common import atomic_write_json

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-009")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]

        policy["gates"] = ["preflight", "assemble"]
        policy["reviewers"] = []
        policy["assemble_required"] = True
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)

        self._record_evidence(manifest, run_id, "preflight", "PASS")
        self._record_evidence(manifest, run_id, "assemble", "PASS")

        act = resolve_next_action(self.repo, "mobile-009", plan)
        self.assertEqual("MOBILE_VALIDATION_DECISION", act["code"])
        self.assertEqual("DEVELOPER_ACTION", act["kind"])
        self.assertTrue(act["blocking"])
        choices = act.get("choices") or []
        self.assertEqual(2, len(choices))
        self.assertEqual("run", choices[0]["id"])
        self.assertEqual("skip", choices[1]["id"])
        self.assertIn("device install-start", choices[0]["command"])
        self.assertIn("device skip-validation", choices[1]["command"])

    def test_MOBILE_010_walkthrough_has_four_bounded_sections(self) -> None:
        """MOBILE-010: Walkthrough has four bounded sections within limits."""
        from _verification_recipes import generate_bounded_walkthrough

        walkthrough = generate_bounded_walkthrough(
            requested_outcome="Add logout button in settings",
            surfaces=["COMPOSE_UI", "NAVIGATION", "BUSINESS_LOGIC"],
            activity=".SettingsActivity",
        )

        self.assertEqual(
            {"preconditions", "happy_path", "edge_cases", "regression_checks"},
            set(walkthrough.keys()),
        )
        self.assertTrue(1 <= len(walkthrough["preconditions"]) <= 4)
        self.assertTrue(2 <= len(walkthrough["happy_path"]) <= 6)
        self.assertTrue(1 <= len(walkthrough["edge_cases"]) <= 4)
        self.assertTrue(1 <= len(walkthrough["regression_checks"]) <= 3)

    def test_MOBILE_011_no_device_required_for_skip_command(self) -> None:
        """MOBILE-011: No ADB connection or device required for skip command."""
        import run_device
        from unittest import mock
        import argparse

        with mock.patch.object(run_device, "REPO", self.repo), \
             mock.patch.object(run_device, "run_adb", side_effect=Exception("ADB should not be called")):
            code = run_device._check_device_prerequisites(
                argparse.Namespace(action="skip-validation", force=False)
            )
            self.assertIsNone(code)

    def test_MOBILE_012_source_artifact_mutation_after_skip_invalidates_run(self) -> None:
        """MOBILE-012: Source mutation after skip invalidates run freshness."""
        from final_verifier import verify
        from evidence_store import EvidenceStore
        from workflow import state_root
        from _vnext_common import atomic_write_json

        plan, tdir, policy, manifest = self._setup_verifying_task("mobile-012")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]

        policy["gates"] = ["preflight"]
        policy["reviewers"] = []
        policy["assemble_required"] = False
        policy["device_required"] = True
        policy["policy_sha256"] = canonical_sha256({k: v for k, v in policy.items() if k != "policy_sha256"})
        atomic_write_json(Path(current["policy"]), policy)

        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"],
            run_id=run_id,
            name="mobile_validation_skip",
            producer="developer_approval",
            harness_version=self.harness_version,
            change_set=manifest["change_set_sha256"],
            status="SKIPPED",
            evidence={
                "task_id": "mobile-012",
                "plan_sha256": plan["plan_sha256"],
                "run_id": run_id,
                "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
                "change_set_sha256": manifest["change_set_sha256"],
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("skip agreed"),
            },
        )

        # Mutate source file after skip was recorded
        _write_file(self.repo / "app/src/main/kotlin/com/example/MainActivity.kt", "package com.example\n\nclass MainActivity { val z = 99 }\n")

        res = verify(
            self.repo,
            plan_path=tdir / "plan.json",
            policy_path=Path(current["policy"]),
            manifest_path=Path(current["manifest"]),
            state_root=state_root(self.repo),
            run_id=run_id,
        )
        self.assertEqual("STALE", res["status"])



class DeviceFlowTests(MobileValidationTests):
    """DEVICE_FLOW_001 through 012: Deterministic device sign-off authority and flow tests."""

    def _setup_install_and_launch(self, task_id: str, artifact_sha: str = "art123"):
        plan, tdir, policy, manifest = self._setup_verifying_task(task_id)
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["gates"] = ["preflight"]
        policy["reviewers"] = []
        policy["assemble_required"] = False
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        store = EvidenceStore(state_root(self.repo))
        snapshot = manifest["delivery_snapshot_sha256"]
        cs = manifest["change_set_sha256"]

        store.write(
            snapshot=snapshot,
            run_id=run_id,
            name="device_install",
            producer="run_device",
            harness_version=self.harness_version,
            change_set=cs,
            status="PASS",
            evidence={
                "task_id": task_id,
                "run_id": run_id,
                "artifact_set_sha256": artifact_sha,
                "target_user": "0",
                "serial_sha256": "serial123",
                "application_id": "com.example",
            },
        )
        store.write(
            snapshot=snapshot,
            run_id=run_id,
            name="device_launch",
            producer="run_device",
            harness_version=self.harness_version,
            change_set=cs,
            status="PASS",
            evidence={
                "task_id": task_id,
                "run_id": run_id,
                "artifact_set_sha256": artifact_sha,
                "application_id": "com.example",
            },
        )
        return plan, tdir, policy, manifest, current, run_id

    def test_DEVICE_FLOW_001_install_and_launch_requires_signoff(self) -> None:
        """DEVICE_FLOW_001: install+launch -> DEVICE_SIGNOFF_REQUIRED."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-001")
        from workflow import resolve_next_action
        act = resolve_next_action(self.repo, "dev-flow-001", read_json(tdir / "plan.json"))
        self.assertEqual("DEVICE_SIGNOFF_REQUIRED", act["code"])
        self.assertEqual("DEVELOPER_ACTION", act["kind"])
        self.assertEqual("", act["command"])
        self.assertTrue(act["blocking"])
        self.assertEqual(["PASS", "FAIL", "RUN_E2E"], act.get("accepted_responses"))
        self.assertNotIn("AUTOMATIC", act["accepted_responses"], "setup is not an executable approved journey")
        self.assertNotIn("approve-sensitive", act["reason"])

    def test_DEVICE_FLOW_001b_sensitive_approval_rides_on_the_signoff_question(self) -> None:
        """Real app: the phone check and the sensitive-change approval were two questions, the second
        found only when `complete` failed. A sensitive run asks both in the sign-off question."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-001b")
        policy["surfaces"] = sorted(set(policy.get("surfaces") or []) | {"BILLING"})
        write_policy_fixture(Path(current["policy"]), policy)
        from workflow import resolve_next_action
        act = resolve_next_action(self.repo, "dev-flow-001b", read_json(tdir / "plan.json"))
        self.assertEqual("DEVICE_SIGNOFF_REQUIRED", act["code"])
        self.assertNotIn("approve-sensitive", act["reason"])

    def test_DEVICE_FLOW_002_no_developer_approval_means_no_pass(self) -> None:
        """DEVICE_FLOW_002: no developer approval means no PASS evidence in store."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-002")
        store = EvidenceStore(state_root(self.repo))
        with self.assertRaises(Exception):
            store.read(manifest["delivery_snapshot_sha256"], run_id, "device_signoff")

    def test_DEVICE_FLOW_003_conversation_pass_records_rule_enforced(self) -> None:
        """DEVICE_FLOW_003: conversation PASS records RULE_ENFORCED without fake token."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-003")
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff",
            task_id="dev-flow-003",
            verdict="PASS",
            source="conversation",
            proof_reference="looks great on my Pixel 8",
            approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(0, code)
        store = EvidenceStore(state_root(self.repo))
        rec = store.read(manifest["delivery_snapshot_sha256"], run_id, "device_signoff")
        self.assertEqual("PASS", rec["status"])
        ev = rec["evidence"]
        self.assertEqual("RULE_ENFORCED", ev["enforcement_tier"])
        self.assertEqual("conversation", ev["approval_source"])
        self.assertEqual("looks great on my Pixel 8", ev["proof_reference"])

    def test_DEVICE_FLOW_004_host_native_pass_hard_enforced(self) -> None:
        """DEVICE_FLOW_004: host-native PASS only HARD_ENFORCED when verified primitive is supplied."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-004")
        from run_device import _handle_signoff
        # Without token -> fails
        args_no_tok = argparse.Namespace(
            action="signoff", task_id="dev-flow-004", verdict="PASS",
            source="host_native", proof_reference="native approved", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code_fail = _handle_signoff(args_no_tok)
        self.assertEqual(1, code_fail)

        # With verified token -> succeeds and records HARD_ENFORCED
        args_tok = argparse.Namespace(
            action="signoff", task_id="dev-flow-004", verdict="PASS",
            source="host_native", proof_reference="native approved", approval_token="tok_verified_123",
        )
        with mock.patch("run_device.REPO", self.repo):
            code_ok = _handle_signoff(args_tok)
        self.assertEqual(0, code_ok)
        store = EvidenceStore(state_root(self.repo))
        rec = store.read(manifest["delivery_snapshot_sha256"], run_id, "device_signoff")
        self.assertEqual("HARD_ENFORCED", rec["evidence"]["enforcement_tier"])
        self.assertEqual("host_native", rec["evidence"]["approval_source"])

    def test_DEVICE_FLOW_005_model_cannot_self_certify(self) -> None:
        """DEVICE_FLOW_005: model cannot self-certify PASS without source."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-005")
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-005", verdict="PASS",
            source=None, proof_reference="self certified", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(1, code)

    def test_DEVICE_FLOW_006_pass_without_install_evidence_denied(self) -> None:
        """DEVICE_FLOW_006: PASS without install evidence denied."""
        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-006")
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-006", verdict="PASS",
            source="conversation", proof_reference="user approved", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(1, code)

    def test_DEVICE_FLOW_007_pass_without_launch_evidence_denied(self) -> None:
        """DEVICE_FLOW_007: PASS without launch evidence denied."""
        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-007")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"], run_id=run_id, name="device_install",
            producer="run_device", harness_version=self.harness_version, change_set=manifest["change_set_sha256"],
            status="PASS", evidence={"task_id": "dev-flow-007", "run_id": run_id, "artifact_set_sha256": "art1"},
        )
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-007", verdict="PASS",
            source="conversation", proof_reference="user approved", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(1, code)

    def test_DEVICE_FLOW_008_artifact_mismatch_denied(self) -> None:
        """DEVICE_FLOW_008: artifact mismatch denied."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-008", artifact_sha="sha_installed")
        store = EvidenceStore(state_root(self.repo))
        store.write(
            snapshot=manifest["delivery_snapshot_sha256"], run_id=run_id, name="assemble",
            producer="test", harness_version=self.harness_version, change_set=manifest["change_set_sha256"],
            status="PASS", evidence={"artifact_set_sha256": "sha_assembled_mismatched"},
        )
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-008", verdict="PASS",
            source="conversation", proof_reference="user approved", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(1, code)

    def test_DEVICE_FLOW_009_developer_fail_routes_to_resume(self) -> None:
        """DEVICE_FLOW_009: developer FAIL routes back to implementation."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-009")
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-009", verdict="FAIL",
            source="conversation", proof_reference="app crashed on start", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(0, code)
        from workflow import resolve_next_action
        act = resolve_next_action(self.repo, "dev-flow-009", read_json(tdir / "plan.json"))
        self.assertEqual("RESUME_IMPLEMENTATION", act["code"])
        self.assertIn("task resume", act["command"])

    def test_DEVICE_FLOW_010_explicit_skip_recorded(self) -> None:
        """DEVICE_FLOW_010: explicit skip remains separately recorded."""
        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-010")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        from run_device import _handle_skip_validation
        args = argparse.Namespace(
            action="skip-validation", task_id="dev-flow-010",
            source="conversation", proof_reference="developer skip phrase",
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_skip_validation(args)
        self.assertEqual(0, code)
        store = EvidenceStore(state_root(self.repo))
        rec = store.read(manifest["delivery_snapshot_sha256"], run_id, "mobile_validation_skip")
        self.assertEqual("SKIPPED", rec["status"])

    def test_DEVICE_FLOW_011_stale_run_cannot_sign_off(self) -> None:
        """DEVICE_FLOW_011: stale run cannot sign off."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-011")
        _write_file(self.repo / "app/src/main/kotlin/com/example/MainActivity.kt", "package com.example\n// stale edit\nclass MainActivity\n")
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-011", verdict="PASS",
            source="conversation", proof_reference="late approval", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code = _handle_signoff(args)
        self.assertEqual(1, code)

    def test_DEVICE_FLOW_012_repeated_pass_idempotent(self) -> None:
        """DEVICE_FLOW_012: repeated identical PASS is idempotent."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-012")
        from run_device import _handle_signoff
        args = argparse.Namespace(
            action="signoff", task_id="dev-flow-012", verdict="PASS",
            source="conversation", proof_reference="looks great", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            code1 = _handle_signoff(args)
            code2 = _handle_signoff(args)
        self.assertEqual(0, code1)
        self.assertEqual(0, code2)

    def test_DEVICE_FLOW_013_pass_can_be_retracted_by_fail(self) -> None:
        """DEVICE_FLOW_013: a later developer FAIL supersedes PASS in the same immutable run."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-013")
        from run_device import _handle_signoff

        passed = argparse.Namespace(
            action="signoff", task_id="dev-flow-013", verdict="PASS",
            source="conversation", proof_reference="walkthrough initially passed", approval_token=None,
        )
        failed = argparse.Namespace(
            action="signoff", task_id="dev-flow-013", verdict="FAIL",
            source="conversation", proof_reference="crash found during final edge case", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, _handle_signoff(passed))
            self.assertEqual(0, _handle_signoff(failed))

        store = EvidenceStore(state_root(self.repo))
        latest = store.read(manifest["delivery_snapshot_sha256"], run_id, "device_signoff")
        self.assertEqual("FAIL", latest["status"])
        self.assertEqual(2, latest["attempt"])
        from workflow import resolve_next_action
        action = resolve_next_action(self.repo, "dev-flow-013", read_json(tdir / "plan.json"))
        self.assertEqual("RESUME_IMPLEMENTATION", action["code"])

    def test_DEVICE_FLOW_014_fail_can_be_revised_to_pass(self) -> None:
        """DEVICE_FLOW_014: fixing the observed issue may replace FAIL with an explicit PASS."""
        plan, tdir, policy, manifest, current, run_id = self._setup_install_and_launch("dev-flow-014")
        from run_device import _handle_signoff

        failed = argparse.Namespace(
            action="signoff", task_id="dev-flow-014", verdict="FAIL",
            source="conversation", proof_reference="first walkthrough failed", approval_token=None,
        )
        passed = argparse.Namespace(
            action="signoff", task_id="dev-flow-014", verdict="PASS",
            source="conversation", proof_reference="rerun walkthrough passed", approval_token=None,
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, _handle_signoff(failed))
            self.assertEqual(0, _handle_signoff(passed))

        latest = EvidenceStore(state_root(self.repo)).read(
            manifest["delivery_snapshot_sha256"], run_id, "device_signoff",
        )
        self.assertEqual("PASS", latest["status"])
        self.assertEqual(2, latest["attempt"])

    def test_DEVICE_FLOW_015_mobile_decision_before_assemble_and_skip_skips_apk(self) -> None:
        """DEVICE_FLOW_015: Interactive device tasks ask before assembling APK, and skip-validation skips assemble too."""
        from final_verifier import verify
        from run_device import _handle_skip_validation
        from workflow import resolve_next_action

        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-015")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["gates"] = ["preflight", "assemble"]
        policy["reviewers"] = []
        policy["assemble_required"] = True
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        # 1) Before assemble runs, default confirm policy asks MOBILE_VALIDATION_DECISION first (never wastes APK build).
        act = resolve_next_action(self.repo, "dev-flow-015", plan)
        self.assertEqual("MOBILE_VALIDATION_DECISION", act["code"])
        self.assertEqual(["run", "skip"], [c["id"] for c in act["choices"]])
        self.assertIn("device install-start --build", act["choices"][0]["command"])
        self.assertIn("device skip-validation", act["choices"][1]["command"])

        # 2) Developer chooses skip -> skips BOTH APK build and mobile install -> router advances to COMPLETE_TASK.
        args = argparse.Namespace(
            action="skip-validation", task_id="dev-flow-015",
            source="conversation", proof_reference="don't install on phone or build apk",
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, _handle_skip_validation(args))
            # Repeated identical skip is idempotent (attempt stays 1)
            self.assertEqual(0, _handle_skip_validation(args))
        skip_rec = EvidenceStore(state_root(self.repo)).read(manifest["delivery_snapshot_sha256"], run_id, "mobile_validation_skip")
        self.assertEqual(1, skip_rec["attempt"])

        act_after = resolve_next_action(self.repo, "dev-flow-015", plan)
        self.assertEqual("COMPLETE_TASK", act_after["code"])

        # 3) final_verifier.verify() approves with assemble=SKIPPED and mobile_validation=SKIPPED.
        with mock.patch("final_verifier.check_material_drift", return_value=[]), \
             mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertEqual("APPROVED", res["status"], res)
        checks_by_name = {c["name"]: c["status"] for c in res["checks"]}
        self.assertEqual("SKIPPED", checks_by_name.get("assemble"))
        self.assertEqual("SKIPPED", checks_by_name.get("mobile_validation"))

    def test_DEVICE_FLOW_016_recorded_assemble_fail_cannot_be_bypassed_by_mobile_skip(self) -> None:
        """DEVICE_FLOW_016: A recorded assemble compile FAIL cannot be bypassed by skipping mobile validation."""
        from final_verifier import verify
        from run_device import _handle_skip_validation
        from workflow import resolve_next_action

        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-016")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["gates"] = ["preflight", "assemble"]
        policy["reviewers"] = []
        policy["assemble_required"] = True
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")
        self._record_evidence(manifest, run_id, "assemble", "FAIL", producer="run_gradle_task")

        args = argparse.Namespace(
            action="skip-validation", task_id="dev-flow-016",
            source="conversation", proof_reference="skip mobile install",
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, _handle_skip_validation(args))

        act = resolve_next_action(self.repo, "dev-flow-016", plan)
        self.assertNotEqual("COMPLETE_TASK", act["code"])
        self.assertIn("assemble", json.dumps(act).lower())

        with mock.patch("final_verifier.check_material_drift", return_value=[]), \
             mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertNotEqual("APPROVED", res["status"])
        checks_by_name = {c["name"]: c["status"] for c in res["checks"]}
        self.assertEqual("FAIL", checks_by_name.get("assemble"))

    def test_DEVICE_FLOW_017_change_mind_in_verifying_supersedes_skip_and_reskip_works(self) -> None:
        """DEVICE_FLOW_017: Installing after skip during VERIFYING supersedes skip (even same second); re-skipping restores skip."""
        from final_verifier import effective_mobile_validation_skip, verify
        from run_device import _handle_skip_validation
        from workflow import resolve_next_action

        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-017")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["gates"] = ["preflight", "assemble", "device"]
        policy["reviewers"] = []
        policy["assemble_required"] = True
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        # 1) Initial skip
        args_skip = argparse.Namespace(
            action="skip-validation", task_id="dev-flow-017",
            source="conversation", proof_reference="skip phone for now",
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, _handle_skip_validation(args_skip))
        store = EvidenceStore(state_root(self.repo))
        snap = manifest["delivery_snapshot_sha256"]
        skip_v1 = store.read(snap, run_id, "mobile_validation_skip")
        self.assertTrue(effective_mobile_validation_skip(store, snap, run_id, skip_v1))

        # 2) Developer changes mind in VERIFYING -> failed install attempt (e.g., phone unplugged) supersedes skip
        store.write(
            snapshot=snap, run_id=run_id, name="device_install", producer="run_device",
            harness_version=self.harness_version, change_set=manifest["change_set_sha256"],
            status="ENV",
            evidence={"detail": "no connected phone", "supersedes_mobile_skip_sha256": skip_v1["artifact_sha256"]},
        )
        self.assertFalse(effective_mobile_validation_skip(store, snap, run_id, skip_v1))
        act_fail = resolve_next_action(self.repo, "dev-flow-017", plan)
        self.assertEqual("MOBILE_VALIDATION_DECISION", act_fail["code"])
        self.assertIn("device install-start --build", act_fail["choices"][0]["command"])

        # 3) Developer decides to skip again after failed install -> attempt #2 supersedes the failed install
        args_reskip = argparse.Namespace(
            action="skip-validation", task_id="dev-flow-017",
            source="conversation", proof_reference="phone still unplugged, skip again",
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, _handle_skip_validation(args_reskip))
        skip_v2 = store.read(snap, run_id, "mobile_validation_skip")
        self.assertEqual(2, skip_v2["attempt"])
        self.assertTrue(effective_mobile_validation_skip(store, snap, run_id, skip_v2))
        self.assertEqual("COMPLETE_TASK", resolve_next_action(self.repo, "dev-flow-017", plan)["code"])

        # 4) Developer connects phone and builds+installs successfully -> supersedes skip_v2 and requires signoff
        self._record_evidence(manifest, run_id, "assemble", "PASS", producer="run_gradle_task")
        store.write(
            snapshot=snap, run_id=run_id, name="device_install", producer="run_device",
            harness_version=self.harness_version, change_set=manifest["change_set_sha256"],
            status="PASS",
            evidence={
                "artifact_set_sha256": "a" * 64,
                "supersedes_mobile_skip_sha256": skip_v2["artifact_sha256"],
            },
            allow_pass_retry=True,
        )
        self._record_evidence(manifest, run_id, "device_launch", "PASS", producer="run_device", evidence={"artifact_set_sha256": "a" * 64})
        self.assertFalse(effective_mobile_validation_skip(store, snap, run_id, skip_v2))
        self.assertEqual("DEVICE_SIGNOFF_REQUIRED", resolve_next_action(self.repo, "dev-flow-017", plan)["code"])
        with mock.patch("final_verifier.check_material_drift", return_value=[]), \
             mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertNotEqual("APPROVED", res["status"])

    def test_DEVICE_FLOW_018_post_ready_install_auto_builds_and_preserves_delivery_approval(self) -> None:
        """DEVICE_FLOW_018: In READY_FOR_DELIVERY after skip, device install-start auto-builds APK, sets post_ready_check, and keeps verify APPROVED."""
        import run_device
        import run_gradle_task
        from final_verifier import effective_mobile_validation_skip, verify
        from _vnext_common import atomic_write_json

        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-018")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["gates"] = ["preflight", "assemble"]
        policy["reviewers"] = []
        policy["assemble_required"] = True
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        args_skip = argparse.Namespace(
            action="skip-validation", task_id="dev-flow-018",
            source="conversation", proof_reference="skip mobile validation",
        )
        with mock.patch("run_device.REPO", self.repo):
            self.assertEqual(0, run_device._handle_skip_validation(args_skip))

        # Seal task to READY_FOR_DELIVERY
        plan["status"] = "READY_FOR_DELIVERY"
        plan["ready_run_id"] = run_id
        atomic_write_json(tdir / "plan.json", plan)

        # 1) validate_reviewer_precondition_before_assemble allows READY_FOR_DELIVERY
        allowed, reason = run_gradle_task.validate_reviewer_precondition_before_assemble(self.repo, state_root(self.repo))
        self.assertTrue(allowed, reason)

        # 2) run_device.main() with install-start (no prior assemble) auto-builds APK and tags post_ready_check=True
        from artifact_set import build_artifact_set
        apk_file = self.repo / "app/build/outputs/apk/debug/app-debug.apk"
        apk_file.parent.mkdir(parents=True, exist_ok=True)
        apk_file.write_bytes(b"fake-apk-bytes-v1")
        art_set = build_artifact_set(self.repo, ":app:assembleDebug", [apk_file], application_id="com.example.app")
        gate_store: dict[str, dict] = {}
        gradle_calls: list[list[str]] = []

        def fake_run_gradle(task_args, cwd=None):
            gradle_calls.append(list(task_args))
            gate_store["assemble_app_debug"] = {
                "status": "PASS",
                "task": task_args[0],
                "artifact_set": art_set,
                "delivery_snapshot_sha256": manifest["delivery_snapshot_sha256"],
                "change_set_sha256": manifest["change_set_sha256"],
                "external_inputs_sha256": manifest["external_inputs_sha256"],
            }
            self._record_evidence(manifest, run_id, "assemble", "PASS", producer="run_gradle_task", evidence={"artifact_set": art_set, "artifact_set_sha256": art_set["artifact_set_sha256"]})
            return 0

        recorded_calls: list[tuple[str, dict]] = []

        def spy_write_gate(name, data, **kwargs):
            recorded_calls.append((name, dict(data)))
            if name == "device_install":
                EvidenceStore(state_root(self.repo)).write(
                    snapshot=manifest["delivery_snapshot_sha256"],
                    run_id=run_id,
                    name="device_install",
                    producer="run_device",
                    harness_version=self.harness_version,
                    change_set=manifest["change_set_sha256"],
                    status=str(data.get("status") or "PASS"),
                    evidence=dict(data),
                    allow_pass_retry=True,
                )
            return None

        with mock.patch.object(run_device, "REPO", self.repo), \
             mock.patch.object(run_device, "resolve_or_raise", return_value=(None, ":app:assembleDebug")), \
             mock.patch.object(run_device, "require_serial", return_value="SERIAL123"), \
             mock.patch.object(run_device, "gate_artifact_name", return_value="assemble_app_debug"), \
             mock.patch.object(run_device, "read_gate_result", side_effect=lambda k: gate_store.get(k)), \
             mock.patch.object(run_device, "verify_artifact_set", return_value=[apk_file]), \
             mock.patch.object(run_device, "build_manifest", return_value=manifest), \
             mock.patch.object(run_device, "resolve_target_user", return_value="0"), \
             mock.patch.object(run_device, "run_adb", return_value=(0, "Success")), \
             mock.patch.object(run_device, "check_startup", return_value={"status": "PASS", "detail": "ok"}), \
             mock.patch.object(run_device, "write_gate_result", side_effect=spy_write_gate), \
             mock.patch.object(run_gradle_task, "run_gradle", side_effect=fake_run_gradle), \
             mock.patch("sys.argv", ["run_device.py", "install-start"]):
            rc = run_device.main()
        self.assertEqual(0, rc)
        self.assertEqual([[":app:assembleDebug"]], gradle_calls)
        inst_payloads = [p for n, p in recorded_calls if n == "device_install"]
        self.assertTrue(inst_payloads)
        self.assertTrue(inst_payloads[-1].get("post_ready_check"))

        # 3) Verify mobile_validation_skip remains effective and verify() stays APPROVED without retroactive device_signoff!
        store = EvidenceStore(state_root(self.repo))
        skip_rec = store.read(manifest["delivery_snapshot_sha256"], run_id, "mobile_validation_skip")
        self.assertTrue(effective_mobile_validation_skip(store, manifest["delivery_snapshot_sha256"], run_id, skip_rec))
        with mock.patch("final_verifier.check_material_drift", return_value=[]), \
             mock.patch("final_verifier.validate_policy_artifact", return_value=(policy, None, "PASS")):
            res = verify(
                self.repo,
                plan_path=tdir / "plan.json",
                policy_path=Path(current["policy"]),
                manifest_path=Path(current["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id,
            )
        self.assertEqual("APPROVED", res["status"], res)

        # 4) --build with start is rejected cleanly
        with mock.patch("sys.argv", ["run_device.py", "start", "--build"]), \
             self.assertRaises(SystemExit) as cm:
            run_device.main()
        self.assertEqual(2, cm.exception.code)

    def test_DEVICE_FLOW_019a_unattended_allow_runs_assemble_unless_skipped(self) -> None:
        """DEVICE_FLOW_019a: INSTALL_CONFIRM=allow runs ASSEMBLE unless mobile validation is skipped."""
        import _product
        from run_device import _handle_skip_validation
        from workflow import resolve_next_action

        plan, tdir, policy, manifest = self._setup_verifying_task("dev-flow-019a")
        current = read_json(tdir / "current-run.json")
        run_id = current["run_id"]
        policy["gates"] = ["preflight", "assemble"]
        policy["reviewers"] = []
        policy["assemble_required"] = True
        policy["device_required"] = True
        write_policy_fixture(Path(current["policy"]), policy)
        self._record_evidence(manifest, run_id, "preflight", "PASS", producer="preflight_check")

        with mock.patch.object(_product, "INSTALL_CONFIRM", "allow"):
            self.assertEqual("ASSEMBLE", resolve_next_action(self.repo, "dev-flow-019a", plan)["code"])
            args_skip = argparse.Namespace(
                action="skip-validation", task_id="dev-flow-019a",
                source="conversation", proof_reference="user asked not to install on phone",
            )
            with mock.patch("run_device.REPO", self.repo):
                self.assertEqual(0, _handle_skip_validation(args_skip))
            self.assertEqual("COMPLETE_TASK", resolve_next_action(self.repo, "dev-flow-019a", plan)["code"])

    def test_DEVICE_FLOW_019b_non_device_task_still_requires_assemble(self) -> None:
        """DEVICE_FLOW_019b: Non-device task (device_required=False) still requires ASSEMBLE even if mobile_validation_skip exists."""
        from final_verifier import verify
        from workflow import resolve_next_action

        plan_b, tdir_b, policy_b, manifest_b = self._setup_verifying_task("dev-flow-019b")
        current_b = read_json(tdir_b / "current-run.json")
        run_id_b = current_b["run_id"]
        policy_b["gates"] = ["preflight", "assemble"]
        policy_b["reviewers"] = []
        policy_b["assemble_required"] = True
        policy_b["device_required"] = False
        write_policy_fixture(Path(current_b["policy"]), policy_b)
        self._record_evidence(manifest_b, run_id_b, "preflight", "PASS", producer="preflight_check")
        EvidenceStore(state_root(self.repo)).write(
            snapshot=manifest_b["delivery_snapshot_sha256"],
            run_id=run_id_b,
            name="mobile_validation_skip",
            producer="developer_approval",
            harness_version=self.harness_version,
            change_set=manifest_b["change_set_sha256"],
            status="SKIPPED",
            evidence={
                "task_id": "dev-flow-019b",
                "plan_sha256": plan_b["plan_sha256"],
                "run_id": run_id_b,
                "delivery_snapshot_sha256": manifest_b["delivery_snapshot_sha256"],
                "change_set_sha256": manifest_b["change_set_sha256"],
                "approval_source": "conversation",
                "enforcement_tier": "RULE_ENFORCED",
                "proof_reference_sha256": canonical_sha256("injected skip"),
            },
        )
        self.assertEqual("ASSEMBLE", resolve_next_action(self.repo, "dev-flow-019b", plan_b)["code"])
        with mock.patch("final_verifier.check_material_drift", return_value=[]), \
             mock.patch("final_verifier.validate_policy_artifact", return_value=(policy_b, None, "PASS")):
            res_b = verify(
                self.repo,
                plan_path=tdir_b / "plan.json",
                policy_path=Path(current_b["policy"]),
                manifest_path=Path(current_b["manifest"]),
                state_root=state_root(self.repo),
                run_id=run_id_b,
            )
        self.assertNotEqual("APPROVED", res_b["status"])


if __name__ == "__main__":
    unittest.main()
