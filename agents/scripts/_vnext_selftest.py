"""Regression suite for the vNext architecture contracts."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent
KIT = SCRIPTS.parents[1]
HARNESS_VERSION = (KIT / "agents" / "VERSION").read_text(encoding="utf-8").strip()
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(KIT))
import harness_cli  # noqa: E402

from _vnext_common import ValidationError, atomic_write_json, canonical_sha256, read_json, sha256_file  # noqa: E402
from artifact_set import build_artifact_set, resolve_artifacts, verify_artifact_set  # noqa: E402
from change_classifier import classify  # noqa: E402
from delivery_manifest import build_manifest  # noqa: E402
from evidence_store import EvidenceStore, StateLock, _pid_alive  # noqa: E402
from final_verifier import verify  # noqa: E402
from install_tool_adapters import sync_hooks_json  # noqa: E402
from lifecycle import OWNERSHIP_RELATIVE, _validate_kit, install, replace_legacy, uninstall, update  # noqa: E402
import lifecycle as lifecycle_module  # noqa: E402
from plan_authority import (  # noqa: E402
    DEFAULT_APP_SURFACES,
    approve,
    begin,
    changed_modules,
    check_material_drift,
    create_plan,
    normalize_expected_surfaces,
    save_plan,
)
from review_policy import PIPELINE_GATE_ORDER, decide, decide_later_round  # noqa: E402
from run_device import adb_result_ok  # noqa: E402
from review_package import build_package  # noqa: E402
from record_review import ingest  # noqa: E402
from skill_router import route  # noqa: E402
from mutation_guard import command_allowed  # noqa: E402
from _repo_files import first_adb_serial  # noqa: E402
from wizard.discovery import discover, discover_android_modules, discover_android_source_root, discover_di_framework, discover_launchers, discover_module_application_ids  # noqa: E402
from wizard.questions import normalize, questions_payload  # noqa: E402
from room_guard import check_room_working_tree  # noqa: E402
from workflow import _next_actions, begin_task, complete, deliver_task, draft, prepare_verification, record_approval, record_sensitive_approval, state_root, task_dir  # noqa: E402



def run_git(repo: Path, *args: str) -> None:
    proc = subprocess.run(["git", *args], cwd=str(repo), capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise AssertionError(proc.stderr or proc.stdout)


def write(path: Path, content: str | bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content, encoding="utf-8")


class RepoCase(unittest.TestCase):
    _TEMPLATE_REPO: Path | None = None

    @classmethod
    def _ensure_template_repo(cls) -> Path:
        if cls._TEMPLATE_REPO is not None and cls._TEMPLATE_REPO.is_dir():
            return cls._TEMPLATE_REPO
        import atexit
        tpl = Path(tempfile.mkdtemp(prefix="vnext_tpl_")).resolve()
        atexit.register(shutil.rmtree, tpl, True)
        run_git(tpl, "init", "-q")
        run_git(tpl, "config", "user.name", "Harness Test")
        run_git(tpl, "config", "user.email", "harness@example.invalid")
        run_git(tpl, "config", "core.autocrlf", "true")
        run_git(tpl, "config", "maintenance.auto", "false")
        run_git(tpl, "config", "gc.auto", "0")
        write(tpl / "gradlew", "#!/bin/sh\nexit 0\n")
        os.chmod(tpl / "gradlew", 0o755)
        write(tpl / "settings.gradle.kts", 'rootProject.name = "Fixture"\ninclude(":app")\n')
        write(tpl / "app/build.gradle.kts", 'plugins { id("com.android.application") }\n')
        write(tpl / "app/src/main/kotlin/A.kt", "internal class A\n")
        run_git(tpl, "add", ".")
        run_git(tpl, "commit", "-qm", "fixture")
        cls._TEMPLATE_REPO = tpl
        return tpl

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        shutil.copytree(
            self._ensure_template_repo(),
            self.repo,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("*.lock"),
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

class GuidanceTests(unittest.TestCase):
    def test_non_antigravity_review_cannot_claim_trusted_transcript_proof(self) -> None:
        from record_review import verify_independent_reviewer_execution
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            run_file = task_dir(repo, "task-1") / "current-run.json"
            run_file.parent.mkdir(parents=True)
            run_file.write_text(json.dumps({"run_id": "run-1", "review_host": "codex", "review_protocol_version": 1}), encoding="utf-8")
            verified, proof = verify_independent_reviewer_execution(
                repo, task_id="task-1", run_id="run-1", reviewer="bug-test-reviewer-agent",
                package_sha256="a" * 64, subagent_id="fake-antigravity-id",
            )
            self.assertFalse(verified)
            self.assertIn("no Antigravity transcript capability", proof["reason"])

    def test_review_host_resolver_precedence(self) -> None:
        from review_sources import resolve_review_host
        from unittest import mock
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            product = repo / ".agents" / "scripts" / "_product.py"
            product.parent.mkdir(parents=True)
            product.write_text("PRIMARY_AI_HOST = 'claude'\n", encoding="utf-8")
            with mock.patch.dict(os.environ, {"HARNESS_HOST": ""}):
                self.assertEqual("claude", resolve_review_host(repo))
                self.assertEqual("codex", resolve_review_host(repo, "codex"))
            with mock.patch.dict(os.environ, {"HARNESS_HOST": "codex"}):
                self.assertEqual("codex", resolve_review_host(repo))
                self.assertEqual("antigravity", resolve_review_host(repo, "antigravity"))
            product.unlink()
            with mock.patch.dict(os.environ, {"HARNESS_HOST": ""}):
                self.assertEqual("generic", resolve_review_host(repo))

    def test_repository_constitution_guard(self) -> None:
        constitution = (KIT / "PROJECT_CONSTITUTION.md").read_text(encoding="utf-8")
        for pointer in ("AGENTS.md", "GEMINI.md"):
            self.assertIn("PROJECT_CONSTITUTION.md", (KIT / pointer).read_text(encoding="utf-8"))
        for marker in (
            "Stricter proof, not heavier workflow", "Approval-first", "Human Git Authority",
            "Antigravity-first, not Antigravity-hardcoded", "Router is completion authority",
            "Six-tier policy is the routing authority", "Conflict procedure", "Test-Driven Maintenance Contract",
        ):
            self.assertIn(marker.lower(), constitution.lower())

    def test_status_next_guidance_is_state_specific_and_non_mutating(self) -> None:
        repo = Path("C:/fixture")
        approved = {"status": "APPROVED"}
        before = dict(approved)
        actions = _next_actions(repo, "task-1", approved)
        self.assertEqual("begin", actions[0]["action"])
        self.assertIn("task begin", actions[0]["command"])
        self.assertEqual(before, approved)

        awaiting = {"status": "AWAITING_DEVELOPER_APPROVAL"}
        actions = _next_actions(repo, "task-1", awaiting)
        self.assertEqual("approve", actions[0]["action"])
        self.assertIn("task approve", actions[0]["command"])

        implementing = {
            "status": "IMPLEMENTING",
            "active_phase_index": 1,
            "phases": [{"id": "phase-1"}, {"id": "phase-2"}],
        }
        actions = _next_actions(repo, "task-1", implementing)
        self.assertEqual("checkpoint-phase", actions[0]["action"])
        self.assertIn("phase-2", actions[0]["command"])

    def test_setup_is_a_public_alias_for_init(self) -> None:
        parser = harness_cli.build_parser()
        init_args = parser.parse_args(["init", "--repo", "C:/fixture"])
        setup_args = parser.parse_args(["setup", "--repo", "C:/fixture"])
        self.assertIs(init_args.func, setup_args.func)


def _chat_installer_text() -> str:
    """The chat installer as the agent follows it: the short first page, then the Phases 3-5 the kit prints."""
    page = (KIT / "docs" / "install-or-update-prompt.md").read_text(encoding="utf-8")
    steps = (KIT / "docs" / "install-or-update-steps.md").read_text(encoding="utf-8")
    return page + "\n" + steps


# Antigravity's read_url_content returns about 2000 characters, including a ~150 character header (O61).
CHAT_PAGE_LIMIT = 1850


class ChatInstallationDocsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.version = (KIT / "agents" / "VERSION").read_text(encoding="utf-8").strip()
        self.readme = (KIT / "README.md").read_text(encoding="utf-8")
        self.page = (KIT / "docs" / "install-or-update-prompt.md").read_text(encoding="utf-8")
        self.prompt = _chat_installer_text()

    def test_chat_installation_is_primary_and_terminal_is_alternative(self) -> None:
        chat_heading = "### Chat installation (recommended)"
        terminal_heading = "### Terminal installation (alternative)"
        self.assertIn(chat_heading, self.readme)
        self.assertIn(terminal_heading, self.readme)
        self.assertLess(self.readme.index(chat_heading), self.readme.index(terminal_heading))
        self.assertIn(
            f"android-agent-harness/v{self.version}/docs/install-or-update-prompt.md",
            self.readme,
        )

    def test_chat_prompt_is_pinned_and_self_contained(self) -> None:
        tag = f"v{self.version}"
        self.assertIn(f"--branch {tag} --single-branch", self.page)
        self.assertIn("describe --tags --exact-match", self.page)
        self.assertIn("recommended", self.prompt)
        self.assertLessEqual(len(self.page), CHAT_PAGE_LIMIT, "the first page must survive the host's fetch limit")
        self.assertTrue(self.page.rstrip().endswith("END OF PAGE (Phases 1-2)."))
        self.assertIn("harness_cli.py kit-promote --staging <staging-dir>", self.page)
        self.assertIn("harness_cli.py chat-steps --repo <app-root>", self.page)
        self.assertNotIn("android-agent-harness/main/", self.prompt)
        self.assertNotIn("releases/latest", self.prompt)

    def test_chat_prompt_covers_approved_install_and_update_paths(self) -> None:
        for marker in (
            "INSTALL: no `.agents` and no `.harness-setup`",
            "UPDATE: `.harness-setup/ownership-v1.json` exists",
            "harness_cli.py init --repo",
            "harness_cli.py update --repo <app-root> --kit <kit-dir> --no-refresh",
            "STOP AND WAIT FOR EXPLICIT DEVELOPER APPROVAL",
            "Phase 1: Read-only discovery",
            "Phase 2: Kit bootstrap approval",
            "Phase 4: Lifecycle approval and execution",
            "Phase 5: Verification",
        ):
            self.assertIn(marker, self.prompt)

    def test_E4_install_prompt_outputs_are_host_specific(self) -> None:
        phase4 = self.prompt[self.prompt.index("Phase 4:"):self.prompt.index("Phase 5:")]
        phase5 = self.prompt[self.prompt.index("Phase 5:"):]
        self.assertIn("Antigravity", phase4)
        self.assertIn("GEMINI.md", phase4)
        self.assertIn("AGENTS.md", phase4)
        self.assertIn(".agents/agents/", phase4)
        self.assertIn("selected host", phase5)

    def test_single_shot_proceed_and_followup_execution_rules(self) -> None:
        harness_rules = (KIT / "agents" / "rules" / "harness-rules.md").read_text(encoding="utf-8")
        gemini_tpl = (KIT / "agents" / "tool-adapters" / "GEMINI.md.template").read_text(encoding="utf-8")
        agents_tpl = (KIT / "agents" / "tool-adapters" / "AGENTS.md.template").read_text(encoding="utf-8")
        gemini_root = (KIT / "GEMINI.md").read_text(encoding="utf-8")
        agents_root = (KIT / "AGENTS.md").read_text(encoding="utf-8")

        self.assertIn("Single-shot Proceed invariant", harness_rules)
        self.assertIn("Direct follow-up execution", harness_rules)
        self.assertIn("Antigravity Planning Lifecycle", gemini_tpl)
        self.assertIn("PROJECT_CONSTITUTION.md", gemini_root)
        self.assertIn("never generate redundant plan artifacts or stall for nonexistent UI buttons", agents_tpl)
        self.assertIn("Follow-ups and technical fixes within active scope require immediate execution", agents_root)

    def test_always_loaded_codex_prompt_is_bounded(self) -> None:
        kernel = (KIT / "agents/rules/harness-rules.md").read_text(encoding="utf-8")
        adapter = (KIT / "agents/tool-adapters/AGENTS.md.template").read_text(encoding="utf-8")
        gemini = (KIT / "agents/tool-adapters/GEMINI.md.template").read_text(encoding="utf-8")
        # Maintainer-selected character budget for instruction growth, not a
        # tokenizer/context-window limit or an empirically established optimum.
        # See docs/adr/009-instruction-size-budget.md for scope and rationale.
        self.assertLessEqual(len(kernel) + len(adapter) + len(gemini), 36_000)

    def test_agent_instructions_are_english_only(self) -> None:
        # The model answers in the chat's language; Arabic example phrases in the rules only added noise.
        # Zoho task templates keep their Arabic headings (they are output formats, not instructions).
        import re
        arabic = re.compile("[؀-ۿ]")
        paths = sorted((KIT / "agents/tool-adapters").glob("*.template")) + [
            KIT / "agents/rules/harness-rules.md", KIT / "AGENTS.md", KIT / "GEMINI.md", KIT / "docs/quickstart.md",
            KIT / "docs/install-or-update-prompt.md", KIT / "docs/install-or-update-steps.md",
        ]
        offenders = [str(p.relative_to(KIT)) for p in paths if p.is_file() and arabic.search(p.read_text(encoding="utf-8"))]
        self.assertEqual([], offenders)

    def test_antigravity_adapter_is_bounded_and_asks_hard_questions_itself(self) -> None:
        # 1.1.11: /goal and /grill-me were removed; the agent asks the developer about risky decisions
        # itself before drafting, and follows the router without stopping after approval.
        from workflow import APPROVAL_QUESTION_GUIDE

        gemini = (KIT / "agents/tool-adapters/GEMINI.md.template").read_text(encoding="utf-8")
        # Maintainer-selected growth budget, not a host limit or measured optimum.
        # ADR-009 documents the 40,000-character ceiling and its headroom rationale.
        self.assertLessEqual(len(gemini), 40_000, "GEMINI.md exceeds its local growth budget; review clarity and duplication (ADR-009)")
        self.assertNotIn("APPROVAL_CALLOUTS", APPROVAL_QUESTION_GUIDE)
        self.assertNotIn("/goal", gemini)
        self.assertNotIn("/grill-me", gemini)
        # Real app: the approval question ended with an English "Review the plan above; click Proceed ..." line.
        self.assertNotIn("click Proceed, or reply with an approval", gemini)
        self.assertIn("The approval question is the request", gemini)
        self.assertIn("in a right-to-left language, start each line with a word in that language", gemini)
        self.assertIn("`APPROVAL_QUESTION` line", gemini)
        self.assertIn("`APPROVAL_BRIEF` lines translated, each said once, as markdown with bold labels, never in a code block", gemini)
        self.assertNotIn("artifact directory", gemini)
        self.assertIn("ask the developer about it with `ask_question`", gemini)
        self.assertIn("an existing destructive fallback, users on older schema versions and downgrade", gemini)
        self.assertIn("Cancel is the developer's", gemini)
        self.assertIn("`reviewer_prompts[role]`", gemini)
        self.assertIn("never write their reason for them", gemini)
        reminder = (KIT / "agents/scripts/pre_invocation_reminder.py").read_text(encoding="utf-8")
        self.assertIn("ask the developer about it with `ask_question` before you draft", reminder)
        self.assertNotIn("/grill-me", reminder)

    def test_all_tool_adapters_contain_mobile_walkthrough_and_independent_review_rules(self) -> None:
        templates_dir = KIT / "agents" / "tool-adapters"
        adapters = [
            "AGENTS.md.template",
            "GEMINI.md.template",
        ]
        for adapter_name in adapters:
            content = (templates_dir / adapter_name).read_text(encoding="utf-8")
            self.assertIn("Mobile Verification Walkthrough", content, f"Missing walkthrough in {adapter_name}")
            self.assertTrue(
                "record_review.py --verdict PASS" in content or "self-certification" in content,
                f"Missing independent review rule in {adapter_name}",
            )

    def test_pre_invocation_reminder_anti_stalling_directives(self) -> None:
        reminder_script = (KIT / "agents" / "scripts" / "pre_invocation_reminder.py").read_text(encoding="utf-8")
        self.assertIn("Do not create new plans or ask for Proceed", reminder_script)
        self.assertNotIn("resolve_next_action", reminder_script)
        self.assertIn("do not stall on follow-ups", reminder_script)

    def test_pre_invocation_reminder_idle_state(self) -> None:
        reminder_script = (KIT / "agents" / "scripts" / "pre_invocation_reminder.py").read_text(encoding="utf-8")
        self.assertIn("Android Harness: Idle (no active task)", reminder_script)
        self.assertNotIn("Harness task unknown: UNKNOWN", reminder_script)
        self.assertNotIn("workflow.py cancel --task-id unknown", reminder_script)

    def test_lifecycle_update_clean_recovery_guidance(self) -> None:
        lifecycle_script = (KIT / "agents" / "scripts" / "lifecycle.py").read_text(encoding="utf-8")
        self.assertIn("user-modified managed files require clean recovery", lifecycle_script)
        # Recovery is run from the client root; the launcher lives in the external kit.
        import lifecycle
        guidance = lifecycle._conflict_refusal_message([".agents/scripts/phase_review.py"], discard_requested=False)
        self.assertIn('<kit-dir>/harness_cli.py" uninstall --apply', guidance)
        self.assertIn('<kit-dir>/harness_cli.py" init --repo "<app-root>"', guidance)
        self.assertIn('--answers-json "<answers.json>"', guidance)

    def test_install_or_update_prompt_pins_and_unpinned_header_detection(self) -> None:
        prompt_text = _chat_installer_text()
        current_version = (KIT / "agents" / "VERSION").read_text(encoding="utf-8").strip()
        self.assertIn(f"> **Kit version**: `v{current_version}`", prompt_text)
        self.assertNotIn("&& python", prompt_text)

    def test_cli_ergonomics_documented_across_templates(self) -> None:
        gemini_tpl = (KIT / "agents/tool-adapters/GEMINI.md.template").read_text(encoding="utf-8")
        rules_md = (KIT / "agents/rules/harness-rules.md").read_text(encoding="utf-8")
        contract_md = (KIT / "agents/skills/android-harness/references/command-contract.md").read_text(encoding="utf-8")
        for doc_name, txt in (("GEMINI.md.template", gemini_tpl), ("harness-rules.md", rules_md), ("command-contract.md", contract_md)):
            self.assertIn("MANIFEST_PERMISSION", txt, doc_name)
            self.assertIn("COMPOSE_UI", txt, doc_name)
            self.assertIn("context instruct", txt, doc_name)
            self.assertIn("--entry", txt, doc_name)
            self.assertIn("--phase", txt, doc_name)
            self.assertIn("execution-mode show", txt, doc_name)
            self.assertIn("--retry-failure", txt, doc_name)


class ChatInstallationLifecycleTests(RepoCase):
    def test_harness_cli_init_with_answers_json(self) -> None:
        temp_answers = self.repo / "temp_answers.json"
        write(
            temp_answers,
            json.dumps({
                "i0": "yes",
                "i1": "Fixture",
                "i2": sys.executable,
                "i5": ":app",
                "i6": "com.example.fixture.MainActivity",
                "i14": ["generic"],
                "review_call_budget": "12",
                "i20": "none",
            }),
        )
        args = Namespace(
            repo=str(self.repo),
            kit=str(KIT),
            answers_json=str(temp_answers),
            lang="en",
        )
        code = harness_cli.cmd_init(args)
        self.assertEqual(0, code)
        self.assertTrue((self.repo / ".agents").is_dir())
        self.assertTrue((self.repo / ".harness-setup" / "answers.json").is_file())
        self.assertTrue(temp_answers.exists())

    def test_chat_same_major_update_applies_new_answers_without_refresh(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "tools": ["generic"],
            "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        temp_answers = self.repo / "update_answers.json"
        write(temp_answers, json.dumps({"i4": "emulator-only", "i14": ["generic"], "i20": "none"}))
        code = harness_cli.cmd_update(Namespace(
            repo=str(self.repo), kit=str(KIT), force=False, no_refresh=True,
            answers_json=str(temp_answers),
        ))
        self.assertEqual(0, code)
        self.assertTrue(temp_answers.exists())
        answers = json.loads((self.repo / ".harness-setup/answers.json").read_text(encoding="utf-8"))
        self.assertEqual("emulator-only", answers["device_policy"])

    def test_setup_wizard_schema_validation_rejects_unknown_keys_and_symlinks(self) -> None:
        bad_answers = self.repo / "bad_answers.json"
        write(bad_answers, json.dumps({"unknown_key_xyz": "value"}))
        from wizard.schema import validate_raw_answers
        payload = json.loads(bad_answers.read_text(encoding="utf-8"))
        errors = validate_raw_answers(payload)
        self.assertTrue(any("unknown question keys" in e for e in errors))

        link_answers = self.repo / "symlink_answers.json"
        try:
            link_answers.symlink_to(bad_answers)
            from setup_wizard import load_write_payload
            with self.assertRaises(SystemExit) as ctx:
                load_write_payload(link_answers)
            self.assertIn("cannot be a symlink", str(ctx.exception))
        except (OSError, NotImplementedError):
            pass

    def test_caller_answers_file_is_preserved_on_failure(self) -> None:
        temp_answers = self.repo / "fail_answers.json"
        write(temp_answers, json.dumps({"unknown_key_fail": True}))
        args = Namespace(
            repo=str(self.repo),
            kit=str(KIT),
            answers_json=str(temp_answers),
            lang="en",
        )
        code = harness_cli.cmd_init(args)
        self.assertNotEqual(0, code)
        self.assertTrue(temp_answers.exists())

    def test_INSTALL_SCHEMA_001_auto_from_facts_includes_canonical_schema_and_validates(self) -> None:
        from wizard.discovery import auto_from_facts
        from wizard.schema import validate_raw_answers
        from wizard.i18n import SCHEMA
        facts = {"product": "TestApp", "module": ":app", "pythons": [sys.executable], "repo": str(self.repo)}
        answers = auto_from_facts(facts)
        self.assertIn("schema", answers)
        self.assertEqual(SCHEMA, answers["schema"])
        errors = validate_raw_answers(answers)
        self.assertEqual([], errors)

    def test_INSTALL_SCHEMA_002_unsupported_schema_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"schema": 9999, "product": "App", "module": ":app"})
        self.assertTrue(any("unsupported schema" in e.lower() for e in errors))

    def test_INSTALL_SCHEMA_003_unknown_normalized_key_rejected(self) -> None:
        from wizard.discovery import auto_from_facts
        from wizard.schema import validate_raw_answers
        facts = {"product": "TestApp", "module": ":app", "pythons": [sys.executable], "repo": str(self.repo)}
        answers = auto_from_facts(facts)
        answers["unknown_normalized_key_xyz"] = "bad"
        errors = validate_raw_answers(answers)
        self.assertTrue(any("unknown normalized answers keys" in e for e in errors))

    def test_INSTALL_SCHEMA_004_interactive_setup_unchanged(self) -> None:
        from wizard.schema import validate_raw_answers
        raw_interactive = {
            "i0": "yes",
            "i1": "App",
            "i2": sys.executable,
            "i5": ":app",
            "i6": "com.example.MainActivity",
            "review_call_budget": "12",
        }
        errors = validate_raw_answers(raw_interactive)
        self.assertEqual([], errors)

    def test_INSTALL_SCHEMA_005_non_interactive_setup_from_generated_answers_succeeds(self) -> None:
        from wizard.discovery import auto_from_facts
        from wizard.schema import validate_raw_answers
        import setup_wizard
        facts = {
            "repo": str(self.repo),
            "product": "FixtureApp",
            "module": ":app",
            "pythons": [sys.executable],
            "launchers": ["com.example.MainActivity"],
        }
        answers = auto_from_facts(facts)
        errors = validate_raw_answers(answers)
        self.assertEqual([], errors)
        answers_file = self.repo / "auto_answers.json"
        write(answers_file, json.dumps(answers))
        loaded = setup_wizard.load_write_payload(answers_file)
        self.assertEqual(answers["schema"], loaded.get("schema"))

    def test_pre_execution_checksums_verifier_rejects_tampered_kit(self) -> None:
        temp_kit_dir = tempfile.TemporaryDirectory()
        try:
            kit_copy = Path(temp_kit_dir.name) / "kit"
            shutil.copytree(
                KIT / "agents",
                kit_copy / "agents",
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyc.*", "state", "cache", "*.lock", ".audit-lock"),
            )
            harness_cli._verify_kit_checksums(kit_copy)

            tampered_file = kit_copy / "agents" / "VERSION"
            tampered_file.write_text("0.0.0-tampered", encoding="utf-8")
            with self.assertRaises(SystemExit) as ctx:
                harness_cli._verify_kit_checksums(kit_copy)
            self.assertIn("checksum mismatch", str(ctx.exception))
        finally:
            temp_kit_dir.cleanup()

    def test_windows_kit_transaction_and_recovery(self) -> None:
        target_dir = self.repo / "kit_target"
        target_dir.mkdir()
        previous = target_dir.with_name(f"{target_dir.name}.previous")
        previous.mkdir()
        write(previous / "agents/VERSION", "1.0.0")
        write(previous / "agents/scripts/setup_wizard.py", "# dummy")
        harness_cli._recover_stale_kit(target_dir)
        self.assertTrue(harness_cli._has_engine(target_dir))
        self.assertFalse(previous.exists())

    def test_executable_app_snapshot_fails_if_app_code_modified(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "tools": ["generic"],
            "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        original_install_engine = lifecycle_module._install_engine

        def tampering_install_engine(repo: Path, kit: Path, answers: dict, **kwargs) -> None:
            original_install_engine(repo, kit, answers, **kwargs)
            write(repo / "app/src/main/kotlin/A.kt", "unauthorized modification\n")

        with mock.patch.object(lifecycle_module, "_install_engine", tampering_install_engine):
            with self.assertRaises(ValidationError) as ctx:
                install(self.repo, KIT)
            self.assertIn("outside harness boundary were modified", str(ctx.exception))

    def test_chat_installation_prompt_contract_and_schema_alignment(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertIn("setup wizard payload is the sole interview authority", prompt_text)
        self.assertIn("Ask **only** the questions returned", prompt_text)
        self.assertNotIn("Canonical Questions Reference", prompt_text)
        self.assertIn("recommended", prompt_text)
        self.assertIn("STOP AND WAIT FOR EXPLICIT DEVELOPER APPROVAL", prompt_text)

    def test_chat_installation_has_separate_bootstrap_and_lifecycle_approvals(self) -> None:
        prompt_text = _chat_installer_text()
        bootstrap_gate = prompt_text.index("STOP AND WAIT FOR EXPLICIT KIT BOOTSTRAP APPROVAL")
        clone = prompt_text.index("git clone --depth 1")
        lifecycle_gate = prompt_text.index("STOP AND WAIT FOR EXPLICIT DEVELOPER APPROVAL")
        answers_write = prompt_text.index("create `<temp-answers>.json`")
        # The bootstrap is approved before anything is cloned into the cache.
        self.assertLess(bootstrap_gate, clone)
        self.assertLess(bootstrap_gate, lifecycle_gate)
        self.assertLess(lifecycle_gate, answers_write)
        self.assertIn("not app installation/removal", prompt_text)
        self.assertIn("outside `<app-root>`", prompt_text)

    def test_chat_installation_with_existing_project_agents_md(self) -> None:
        agents_md = self.repo / "AGENTS.md"
        write(agents_md, "# Existing Custom Instructions\n")
        run_git(self.repo, "add", "AGENTS.md")
        run_git(self.repo, "commit", "-qm", "add existing AGENTS.md")

        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "tools": ["generic"],
            "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        res = install(self.repo, KIT)
        self.assertEqual("PASS", res["status"])
        backup_dir = Path(res["backup"])
        self.assertTrue((backup_dir / "AGENTS.md").is_file())

    def test_crlf_lf_checksum_stability_and_paths_with_spaces(self) -> None:
        spaces_repo = self.repo / "sub dir with spaces"
        spaces_repo.mkdir()
        write(spaces_repo / "gradlew", "#!/bin/sh\nexit 0\n")
        write(spaces_repo / "build.gradle.kts", "// gradle\n")
        snapshot = lifecycle_module._snapshot_app_files(spaces_repo)
        self.assertIn("build.gradle.kts", snapshot)

    def test_snapshot_includes_project_owned_githooks(self) -> None:
        hook = self.repo / ".githooks" / "pre-commit"
        write(hook, "#!/bin/sh\necho project lint\n")
        snapshot = lifecycle_module._snapshot_app_files(self.repo)
        self.assertIn(".githooks/pre-commit", snapshot)


class ManifestTests(RepoCase):
    def test_snapshot_is_stable_when_identical_content_is_committed(self) -> None:
        write(self.repo / "app/src/main/kotlin/A.kt", b"internal class B\r\n")
        before = build_manifest(self.repo)
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "same content")
        after = build_manifest(self.repo)
        self.assertEqual(before["delivery_snapshot_sha256"], after["delivery_snapshot_sha256"])
        self.assertNotEqual(before["change_set_sha256"], after["change_set_sha256"])

    def test_line_endings_only_are_not_a_material_change(self) -> None:
        before = build_manifest(self.repo)
        write(self.repo / "app/src/main/kotlin/A.kt", b"internal class A\r\n")
        after = build_manifest(self.repo)
        self.assertEqual([], after["changes"])
        self.assertEqual(before["delivery_snapshot_sha256"], after["delivery_snapshot_sha256"])
        self.assertEqual(before["change_set_sha256"], after["change_set_sha256"])

    def test_classifier_ignores_line_endings_only_status_noise(self) -> None:
        write(self.repo / "app/src/main/kotlin/A.kt", b"internal class A\r\n")
        classification = classify(self.repo)
        self.assertEqual(0, classification["changed_files"])
        self.assertEqual([], classification["surfaces"])

    def test_change_set_covers_rename_delete_and_untracked(self) -> None:
        write(self.repo / "app/src/main/kotlin/B.kt", "internal class B\n")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "second source")
        write(self.repo / "app/src/main/kotlin/A.kt", b"internal class A\r\n")
        (self.repo / "app/src/main/kotlin/A.kt").rename(self.repo / "app/src/main/kotlin/C.kt")
        (self.repo / "app/src/main/kotlin/B.kt").unlink()
        write(self.repo / "app/src/main/kotlin/D.kt", "internal class D\n")
        changes = build_manifest(self.repo)["changes"]
        paths = {item["path"] for item in changes}
        statuses = {item["status"] for item in changes}
        self.assertTrue({"app/src/main/kotlin/C.kt", "app/src/main/kotlin/B.kt", "app/src/main/kotlin/D.kt"} <= paths)
        self.assertTrue({"R", "D", "A"} <= statuses)

    def test_docs_stale_delivery_snapshot(self) -> None:
        before = build_manifest(self.repo)
        write(self.repo / "README.md", "documentation only\n")
        after = build_manifest(self.repo)
        self.assertNotEqual(before["delivery_snapshot_sha256"], after["delivery_snapshot_sha256"])
        self.assertNotEqual(before["change_set_sha256"], after["change_set_sha256"])

    def test_ignored_external_input_changes_identity_without_leaking_value(self) -> None:
        write(self.repo / ".gitignore", "local.properties\n")
        run_git(self.repo, "add", ".gitignore")
        run_git(self.repo, "commit", "-qm", "ignore local")
        write(self.repo / "local.properties", "sdk.dir=/private/sdk-one\n")
        first = build_manifest(self.repo)
        write(self.repo / "local.properties", "sdk.dir=/private/sdk-two\n")
        second = build_manifest(self.repo)
        self.assertNotEqual(first["external_inputs_sha256"], second["external_inputs_sha256"])
        self.assertNotIn("/private/sdk-two", json.dumps(second))


class DiscoveryTests(RepoCase):
    def test_emulator_only_selects_emulator_when_phone_is_also_connected(self) -> None:
        devices = subprocess.CompletedProcess([], 0, "List of devices attached\nPHONE\tdevice\nemulator-5554\tdevice\n", "")
        physical_probe = subprocess.CompletedProcess([], 0, "0\n", "")
        emulator_probe = subprocess.CompletedProcess([], 0, "1\n", "")
        with mock.patch("_repo_files.subprocess.run", side_effect=[devices, physical_probe, emulator_probe]):
            self.assertEqual("emulator-5554", first_adb_serial(policy="emulator-only"))

    def test_hilt_summary_detection_is_case_insensitive(self) -> None:
        self.assertEqual("hilt", discover_di_framework("Hilt + Room + Jetpack Compose"))

    def test_single_choice_recommendation_is_unique_and_previous_is_separate(self) -> None:
        payload = questions_payload(self.repo, "en", discover(self.repo))
        for question in payload:
            if question.get("allow_multiple"):
                continue
            self.assertEqual(1, sum(bool(o.get("recommended")) for o in question["options"]))
            self.assertFalse(any(bool(o.get("previous")) for o in question["options"]))
        write(self.repo / ".harness-setup/answers.json", json.dumps({"device_policy": "physical-only"}))
        device = next(q for q in questions_payload(self.repo, "en", discover(self.repo)) if q["id"] == "i4")
        self.assertTrue(device["options"][0]["previous"])
        self.assertEqual("physical-only", device["options"][0]["id"])
        self.assertEqual(1, sum(bool(o["recommended"]) for o in device["options"]))

    def test_emulator_only_is_a_real_answer(self) -> None:
        facts = discover(self.repo)
        answers = normalize({"i4": "emulator-only", "i14": ["generic"], "i20": "none"}, facts)
        self.assertEqual("emulator-only", answers["device_policy"])

    def test_each_application_launcher_uses_its_own_package(self) -> None:
        write(self.repo / "app/build.gradle.kts", 'plugins { id("com.android.application") }\nandroid { namespace = "com.one"; defaultConfig { applicationId = "com.one" } }\n')
        write(self.repo / "admin/build.gradle", "plugins { id 'com.android.application' }\nandroid { namespace 'com.two'; defaultConfig { applicationId 'com.two' } }\n")
        manifest = '''<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application><activity android:name=".MainActivity"><intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter></activity></application></manifest>'''
        write(self.repo / "app/src/main/AndroidManifest.xml", manifest)
        write(self.repo / "admin/src/main/AndroidManifest.xml", manifest.replace(".MainActivity", ".AdminActivity"))
        ids = discover_module_application_ids(self.repo)
        self.assertEqual("com.one", ids[":app"])
        self.assertEqual("com.two", ids[":admin"])
        self.assertEqual(
            {"com.one/.MainActivity", "com.two/.AdminActivity"},
            set(discover_launchers(self.repo)),
        )

    def test_launchers_ignore_test_source_sets_and_disabled_aliases(self) -> None:
        # DEFECT-LAUNCHER-01: an androidTest TestActivity was recommended as the app launcher.
        write(self.repo / "app/build.gradle.kts", 'plugins { id("com.android.application") }\nandroid { namespace = "com.one"; defaultConfig { applicationId = "com.one" } }\n')
        launcher = '<intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>'
        write(
            self.repo / "app/src/main/AndroidManifest.xml",
            '<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application>'
            f'<activity android:name=".ui.MainActivity"/>'
            f'<activity-alias android:name=".ui.MainActivityDefault" android:targetActivity=".ui.MainActivity" android:enabled="true">{launcher}</activity-alias>'
            f'<activity-alias android:name=".ui.MainActivity_1" android:targetActivity=".ui.MainActivity" android:enabled="false">{launcher}</activity-alias>'
            '</application></manifest>',
        )
        test_manifest = f'<manifest xmlns:android="http://schemas.android.com/apk/res/android"><application><activity android:name=".TestActivity">{launcher}</activity></application></manifest>'
        write(self.repo / "app/src/androidTest/AndroidManifest.xml", test_manifest)
        write(self.repo / "app/src/test/AndroidManifest.xml", test_manifest)
        write(self.repo / "app/src/androidTestDebug/AndroidManifest.xml", test_manifest)
        self.assertEqual(["com.one/.ui.MainActivityDefault"], discover_launchers(self.repo))
        # A product flavor named like a test keeps its launcher.
        write(self.repo / "app/src/abTest/AndroidManifest.xml", test_manifest.replace(".TestActivity", ".AbActivity"))
        self.assertIn("com.one/.AbActivity", discover_launchers(self.repo))

    def test_android_modules_applied_through_version_catalog_aliases(self) -> None:
        # DEFECT-MODULES-CATALOG-01 (round 5): Pocket Casts applies every Android plugin with
        # alias(libs.plugins.android.library); discovery found 0 of 47 modules.
        write(
            self.repo / "gradle/libs.versions.toml",
            '[versions]\nagp = "9.0.0"\n\n[plugins]\n'
            'android-application = { id = "com.android.application", version.ref = "agp" }\n'
            'android_library = { id = "com.android.library", version.ref = "agp" }\n'
            'kotlin-jvm = "org.jetbrains.kotlin.jvm:2.0.0"\n',
        )
        write(self.repo / "build.gradle.kts", "plugins {\n    alias(libs.plugins.android.application) apply false\n    alias(libs.plugins.android.library) apply false\n}\n")
        write(self.repo / "app/build.gradle.kts", "plugins {\n    alias(libs.plugins.android.application)\n}\n")
        write(self.repo / "modules/services/localization/build.gradle.kts", "plugins {\n    alias(libs.plugins.android.library)\n}\n")
        write(self.repo / "modules/services/jvmonly/build.gradle.kts", "plugins {\n    alias(libs.plugins.kotlin.jvm)\n}\n")
        self.assertEqual([":app", ":modules:services:localization"], sorted(discover_android_modules(self.repo)))

    def test_kmp_and_root_module_source_roots_are_exact(self) -> None:
        write(self.repo / "composeApp/src/androidMain/kotlin/App.kt", "class App\n")
        self.assertEqual(["composeApp", "src", "androidMain"], discover_android_source_root(self.repo, ":composeApp"))
        write(self.repo / "src/main/java/Root.java", "class Root {}\n")
        self.assertEqual(["src", "main"], discover_android_source_root(self.repo, ":"))


class PolicyTests(RepoCase):
    def test_critical_pattern_cannot_be_downgraded_by_file_location(self) -> None:
        write(self.repo / "app/src/main/kotlin/A.kt", "internal val client = BillingClient.newBuilder(context)\n")
        result = classify(self.repo)
        self.assertIn("BILLING", result["surfaces"])
        self.assertEqual("CRITICAL", result["severity"])

    def test_location_display_text_is_not_sensitive_but_location_data_is(self) -> None:
        # Round 4: a campaign model with `locationText: String` made every ViewModel using it CRITICAL.
        write(self.repo / "app/src/main/kotlin/A.kt", 'data class Campaign(val locationText: String = "", val title: String = "")\n')
        self.assertNotIn("SENSITIVE_DATA", classify(self.repo)["surfaces"])
        for code in (
            "val client = LocationServices.getFusedLocationProviderClient(context)\n",
            "val perm = android.Manifest.permission.ACCESS_FINE_LOCATION\n",
            "data class Fix(val latitude: Double, val longitude: Double)\n",
        ):
            write(self.repo / "app/src/main/kotlin/A.kt", code)
            self.assertIn("SENSITIVE_DATA", classify(self.repo)["surfaces"], code)

    def test_string_resources_do_not_raise_code_surfaces(self) -> None:
        # Round 4: adding strings to a large strings.xml was denied as AUTH/BILLING/DEVICE_API drift
        # because its existing copy mentions login, subscriptions and bluetooth.
        strings = self.repo / "app/src/main/res/values/strings.xml"
        write(strings, '<resources>\n<string name="login">Sign in</string>\n<string name="sub">Subscribe</string>\n'
                       '<string name="bt">Enable bluetooth location</string>\n<string name="pw">Forgot password</string>\n</resources>\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "strings fixture")
        rel = "app/src/main/res/values/strings.xml"
        candidate = classify(self.repo, task_changes=[{"path": rel}], candidate_paths=[rel], progress=False)
        self.assertEqual({"LOCALIZATION", "RESOURCE_UI"}, set(candidate["surfaces"]))
        write(strings, strings.read_text(encoding="utf-8").replace("</resources>", '<string name="tip">Log in to track purchases</string>\n</resources>'))
        edited = classify(self.repo, task_changes=[{"path": rel}], progress=False)
        self.assertEqual({"LOCALIZATION", "RESOURCE_UI"}, set(edited["surfaces"]))

    def test_removed_security_code_remains_critical(self) -> None:
        write(self.repo / "app/src/main/kotlin/A.kt", "internal val verifier: HostnameVerifier? = null\n")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "security fixture")
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class Safe\n")
        result = classify(self.repo)
        self.assertIn("SECURITY", result["surfaces"])
        self.assertEqual("CRITICAL", result["severity"])

    def test_untouched_billing_in_modified_file_does_not_trigger_billing_surface(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/A.kt",
            "class FoodPlanFragment {\n"
            "    val client = BillingClient.newBuilder(context)\n"
            "    fun datePicker() {\n"
            "        val x = 1\n"
            "    }\n"
            "}\n",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "legacy billing fixture")
        write(
            self.repo / "app/src/main/kotlin/A.kt",
            "class FoodPlanFragment {\n"
            "    val client = BillingClient.newBuilder(context)\n"
            "    fun datePicker() {\n"
            "        val x = 2\n"
            "    }\n"
            "}\n",
        )
        result = classify(self.repo)
        self.assertNotIn("BILLING", result["surfaces"])
        self.assertNotIn("AUTH", result["surfaces"])
        self.assertIn("BUSINESS_LOGIC", result["surfaces"])
        self.assertEqual("MEDIUM", result["severity"])

    def test_added_or_deleted_billing_in_diff_triggers_billing_surface(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/A.kt",
            "class FoodPlanFragment {\n"
            "    fun datePicker() {\n"
            "        val x = 1\n"
            "    }\n"
            "}\n",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "clean fixture")
        write(
            self.repo / "app/src/main/kotlin/A.kt",
            "class FoodPlanFragment {\n"
            "    val client = BillingClient.newBuilder(context)\n"
            "    fun datePicker() {\n"
            "        val x = 1\n"
            "    }\n"
            "}\n",
        )
        result = classify(self.repo)
        self.assertIn("BILLING", result["surfaces"])
        self.assertEqual("CRITICAL", result["severity"])

    def test_passive_ui_state_flags_and_comments_do_not_trigger_sensitive_surfaces(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/HomeUiState.kt",
            "package com.example\n"
            "data class HomeUiState(\n"
            "    val isPurchased: Boolean = false,\n"
            "    val isSubscribed: Boolean = false,\n"
            "    val isLoggedIn: Boolean = false,\n"
            "    val isSignedIn: Boolean = false,\n"
            "    val isAuthenticated: Boolean = false,\n"
            "    val isPasswordVisible: Boolean = false,\n"
            "    val passwordLabel: String = \"\",\n"
            "    val passwordTitle: String = \"\",\n"
            "    val passwordPlaceholder: String = \"\",\n"
            "    val purchaseDate: String = \"\",\n"
            "    val purchaseHistory: List<String> = emptyList(),\n"
            ")\n",
        )
        write(
            self.repo / "app/src/main/kotlin/HomeMviScreen.kt",
            "package com.example\n"
            "import androidx.compose.runtime.Composable\n"
            "@Composable\n"
            "fun HomeMviScreen(uiState: HomeUiState, onLoginClick: () -> Unit, onPurchaseClick: () -> Unit, onCameraClick: () -> Unit) {\n"
            "    // Do not show offer banner if user purchased subscription or is not logged in\n"
            "    val isOfferCardVisible = !uiState.isPurchased && !uiState.isSubscribed && uiState.isLoggedIn && !uiState.isPasswordVisible\n"
            "    val icon = \"ic_camera\"\n"
            "    fun purchaseDate(raw: String) = raw\n"
            "}\n",
        )
        result = classify(self.repo)
        for forbidden in ("BILLING", "AUTH", "SENSITIVE_DATA", "CRYPTO", "DEVICE_API", "SECURITY"):
            self.assertNotIn(forbidden, result["surfaces"], f"Passive UI state/comment falsely triggered {forbidden}")
        self.assertEqual("MEDIUM", result["severity"])

        # True positives must remain CRITICAL
        write(self.repo / "app/src/main/kotlin/RealBilling.kt", "package com.example\nfun purchaseSubscription(sku: String) {}\n")
        self.assertIn("BILLING", classify(self.repo)["surfaces"])
        (self.repo / "app/src/main/kotlin/RealBilling.kt").unlink()
        write(self.repo / "app/src/main/kotlin/RealPassword.kt", "package com.example\ndata class Credentials(val password: String)\n")
        self.assertIn("SENSITIVE_DATA", classify(self.repo)["surfaces"])

    def test_entity_field_change_in_bounded_context_triggers_room_schema(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/User.kt",
            "@Entity\n"
            "data class User(\n"
            "    val id: String,\n"
            "    val age: Int\n"
            ")\n",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial entity")
        write(
            self.repo / "app/src/main/kotlin/User.kt",
            "@Entity\n"
            "data class User(\n"
            "    val id: String,\n"
            "    val age: Long\n"
            ")\n",
        )
        result = classify(self.repo)
        self.assertIn("ROOM_SCHEMA", result["surfaces"])
        self.assertIn(result["severity"], ("HIGH", "CRITICAL"))

    def test_room_cross_file_migration_succeeds(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/AppDatabase.kt",
            "@Database(entities = [User::class], version = 1)\n"
            "abstract class AppDatabase : RoomDatabase()\n",
        )
        write(
            self.repo / "app/src/main/kotlin/User.kt",
            "@Entity\ndata class User(val id: String)\n",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial room db")
        write(
            self.repo / "app/src/main/kotlin/AppDatabase.kt",
            "@Database(entities = [User::class], version = 2)\n"
            "abstract class AppDatabase : RoomDatabase()\n",
        )
        write(
            self.repo / "app/src/main/kotlin/DatabaseModule.kt",
            "val MIGRATION_1_2 = object : Migration(1, 2) {}\n"
            "fun provideDb(context: Context): AppDatabase {\n"
            "    return Room.databaseBuilder(context, AppDatabase::class.java, \"app.db\")\n"
            "        .addMigrations(MIGRATION_1_2)\n"
            "        .build()\n"
            "}\n",
        )
        ok, msg = check_room_working_tree(repo=self.repo)
        self.assertTrue(ok, msg)
        self.assertIn("Room migration gate passed", msg)



    def test_persistence_routes_tests_and_android_knowledge(self) -> None:
        write(self.repo / "app/src/main/kotlin/A.kt", "internal val settingsDataStore = context.dataStore\n")
        classification = classify(self.repo)
        self.assertIn("PERSISTENCE", classification["surfaces"])
        policy = decide(classification, KIT / "agents" / "skills")
        self.assertIn("unit_tests", policy["gates"])
        self.assertIn("android-harness", {item["id"] for item in policy["skills"]["skills"]})

    def test_room_schema_uses_data_lane_without_unrelated_reviewers(self) -> None:
        classification = {
            "classification_sha256": "r" * 64,
            "surfaces": ["ROOM_SCHEMA"],
            "severity": "HIGH",
            "confidence": "HIGH",
            "changed_files": 2,
            "changed_lines": 20,
        }
        policy = decide(classification, KIT / "agents" / "skills")
        self.assertEqual("DATA", policy["risk_lane"])
        self.assertEqual(
            {"bug-test-reviewer-agent", "arch-regression-reviewer-agent"},
            set(policy["reviewers"]),
        )
        self.assertIn("room", policy["gates"])
        self.assertIn("unit_tests", policy["gates"])

    def test_micro_localization_uses_no_semantic_reviewers(self) -> None:
        classification = {
            "classification_sha256": "c" * 64,
            "surfaces": ["LOCALIZATION"],
            "severity": "LOW",
            "confidence": "HIGH",
            "changed_files": 1,
        }
        policy = decide(classification, KIT / "agents" / "skills")
        self.assertTrue(policy["micro_eligible"])
        self.assertEqual([], policy["reviewers"])
        self.assertEqual("REVIEW_NOT_REQUIRED_BY_POLICY", policy["review_status"])

    def test_localization_delete_is_not_micro(self) -> None:
        strings = self.repo / "app/src/main/res/values/strings.xml"
        write(strings, '<resources><string name="title">Title</string></resources>\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "strings")
        strings.unlink()
        classification = classify(self.repo)
        policy = decide(classification, KIT / "agents/skills")
        self.assertTrue(classification["has_delete_or_rename"])
        self.assertFalse(policy["micro_eligible"])

    def test_later_round_reruns_only_findings_regression_and_promotions(self) -> None:
        arch_plan = {"planning_depth": "ARCHITECTURAL"}
        prior_classification = {
            "classification_sha256": "a" * 64, "surfaces": ["NETWORK"],
            "severity": "MEDIUM", "confidence": "HIGH", "changed_files": 1,
            "changed_lines": 4, "has_delete_or_rename": False,
        }
        previous = decide(prior_classification, KIT / "agents/skills", plan=arch_plan)
        fixed = dict(prior_classification)
        fixed.update({"classification_sha256": "b" * 64, "surfaces": ["NETWORK", "PUBLIC_API"]})
        later = decide_later_round(
            fixed, KIT / "agents/skills", previous_policy=previous,
            finding_owners=["bug-test-reviewer-agent"],
            passed_reviewers=["arch-regression-reviewer-agent", "security-perf-reviewer-agent"],
            source_snapshot="s" * 64, source_change_set="c" * 64, source_run_id="run-old",
            round_number=2, plan=arch_plan,
        )
        self.assertEqual(
            {"bug-test-reviewer-agent", "arch-regression-reviewer-agent"},
            set(later["reviewers"]),
        )
        self.assertEqual(["security-perf-reviewer-agent"], [item["reviewer"] for item in later["carried_reviews"]])

    def test_missing_required_skill_blocks_policy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = route(Path(tmp), ["COROUTINES"])
        self.assertEqual("BLOCKED", result["status"])

    def test_library_project_never_selects_device_gate(self) -> None:
        write(self.repo / "app/build.gradle.kts", 'plugins { id("com.android.library") }\nandroid { namespace = "com.example.lib" }\n')
        facts = discover(self.repo)
        self.assertEqual("library", facts["project_kind"])
        classification = {
            "classification_sha256": "c" * 64, "surfaces": ["COMPOSE_UI"],
            "severity": "MEDIUM", "confidence": "HIGH", "changed_files": 1,
        }
        policy = decide(classification, KIT / "agents" / "skills", project_kind="library")
        self.assertNotIn("device", policy["gates"])
        self.assertFalse(policy["device_required"])

    def test_custom_combined_variant_drives_assemble_task(self) -> None:
        write(self.repo / "app/build.gradle.kts", '''plugins { id("com.android.application") }
android { namespace = "com.example"; defaultConfig { applicationId = "com.example" }
productFlavors { create("free") { dimension = "tier" }; create("eu") { dimension = "region" } } }
''')
        facts = discover(self.repo)
        answers = normalize({
            "i0": "yes", "i14": ["generic"], "i19": "other", "i19_text": "FreeEuStaging",
            "i6": "other", "i6_text": "com.example/.MainActivity", "i20": "none",
        }, facts)
        self.assertEqual(":app:assembleFreeEuStaging", answers["assemble"])
        self.assertEqual("FreeEuStaging", answers["build_variant"])

    def test_custom_build_type_is_discovered_and_selectable(self) -> None:
        write(self.repo / "app/build.gradle", '''plugins { id 'com.android.application' }
android {
  namespace 'com.example'
  defaultConfig { applicationId 'com.example' }
  buildTypes {
    debug { debuggable true }
    release { minifyEnabled true }
    staging { debuggable false }
  }
}
''')
        facts = discover(self.repo)
        self.assertEqual(["staging"], facts["build_types"])
        variant_question = next(item for item in questions_payload(self.repo, "en", facts) if item["id"] == "i19")
        self.assertIn("build_type:staging", {item["id"] for item in variant_question["options"]})
        answers = normalize({
            "i0": "yes", "i14": ["generic"], "i19": "build_type:staging",
            "i6": "other", "i6_text": "com.example/.MainActivity", "i20": "none",
        }, facts)
        self.assertEqual(":app:assembleStaging", answers["assemble"])
        self.assertEqual("build_type", answers["flavor_mode"])

    def test_discovery_reports_exact_source_count_and_mixed_ui(self) -> None:
        for index in range(55):
            write(self.repo / f"app/src/main/kotlin/com/example/F{index}.kt", f"class F{index}\n")
        write(self.repo / "app/src/main/res/layout/main.xml", "<FrameLayout />\n")
        write(self.repo / "app/src/main/kotlin/com/example/Compose.kt", "import androidx.compose.runtime.Composable\n@Composable fun App() {}\n")
        facts = discover(self.repo)
        self.assertEqual(57, facts["source_count"])
        self.assertEqual("hybrid", facts["ui_framework"])

    def test_architecture_choice_list_is_human_sized(self) -> None:
        families = [
            {
                "id": f"family-{index:02d}-opaquehash",
                "label": f"Family {index}",
                "confidence": "MEDIUM",
                "exemplars": [f"Feature{index}Screen.kt"],
                "dimensions": {"ui_toolkit": "compose", "screen_host": "composable"},
            }
            for index in range(20)
        ]
        question = next(
            item for item in questions_payload(None, "en", {"families": families})
            if item["id"] == "pref_arch_family"
        )
        self.assertLessEqual(len(question["options"]), 8)
        self.assertTrue(all("opaquehash" not in item["label"] for item in question["options"]))


class AuthorityAndEvidenceTests(RepoCase):
    def test_live_pid_probe_is_non_destructive(self) -> None:
        self.assertTrue(_pid_alive(os.getpid()))

    def test_approval_is_bound_and_single_use(self) -> None:
        plan = create_plan(self.repo, task_id="task-one", requested_outcome="Change A", expected_surfaces=["BUSINESS_LOGIC"])
        plan = approve(plan, source="conversation", proof_reference="message-1", enforcement_tier="RULE_ENFORCED")
        plan = begin(self.repo, plan)
        self.assertEqual("IMPLEMENTING", begin(self.repo, plan)["status"])
        plan_corrupt = dict(plan)
        plan_corrupt["execution_nonce"] = "corrupted_nonce"
        with self.assertRaises(ValidationError):
            begin(self.repo, plan_corrupt)
        self.assertEqual([], check_material_drift(plan, ["BUSINESS_LOGIC"]))
        self.assertEqual(["surface:BILLING"], check_material_drift(plan, ["BUSINESS_LOGIC", "BILLING"]))

    def test_surface_aliases_normalization(self) -> None:
        self.assertEqual(
            ["BUSINESS_LOGIC", "COMPOSE_UI", "RESOURCE_UI", "XML_UI"],
            normalize_expected_surfaces(["code", "ui"]),
        )
        self.assertEqual(["LOCALIZATION"], normalize_expected_surfaces(["strings"]))
        self.assertEqual(["PERSISTENCE", "ROOM_SCHEMA"], normalize_expected_surfaces(["db"]))
        self.assertEqual(["MANIFEST_PERMISSION"], normalize_expected_surfaces(["permissions"]))
        self.assertEqual([], normalize_expected_surfaces(None))
        self.assertEqual([], normalize_expected_surfaces([]))

    def test_material_drift_with_surface_aliases(self) -> None:
        plan = create_plan(self.repo, task_id="task-alias", requested_outcome="Change A", expected_surfaces=["code", "ui"])
        self.assertEqual([], check_material_drift(plan, ["BUSINESS_LOGIC", "COMPOSE_UI"]))
        self.assertEqual(["surface:BILLING"], check_material_drift(plan, ["BUSINESS_LOGIC", "BILLING"]))

    def test_material_drift_exempts_benign_and_code_scoped_coroutines(self) -> None:
        code_plan = create_plan(self.repo, task_id="task-code", requested_outcome="Logic", expected_surfaces=["BUSINESS_LOGIC"])
        self.assertEqual([], check_material_drift(code_plan, ["BUSINESS_LOGIC", "TEST_ONLY"]))
        self.assertEqual([], check_material_drift(code_plan, ["BUSINESS_LOGIC", "DOCS"]))
        self.assertEqual([], check_material_drift(code_plan, ["BUSINESS_LOGIC", "COROUTINES"]))
        self.assertEqual([], check_material_drift(code_plan, ["BUSINESS_LOGIC", "COROUTINES", "TEST_ONLY"]))
        self.assertEqual(["surface:BILLING"], check_material_drift(code_plan, ["BUSINESS_LOGIC", "BILLING"]))
        self.assertEqual(["surface:SECURITY"], check_material_drift(code_plan, ["BUSINESS_LOGIC", "SECURITY"]))

        strings_plan = create_plan(self.repo, task_id="task-str", requested_outcome="Strings", expected_surfaces=["LOCALIZATION"])
        self.assertEqual([], check_material_drift(strings_plan, ["LOCALIZATION", "TEST_ONLY"]))
        self.assertEqual(["surface:COROUTINES"], check_material_drift(strings_plan, ["LOCALIZATION", "COROUTINES"]))

    def test_clean_repo_draft_defaults_to_app_surfaces_without_drift(self) -> None:
        import argparse
        args = argparse.Namespace(
            repo=str(self.repo),
            task_id="clean-draft",
            outcome="Add feature",
            expected_surfaces="",
            expected_modules="",
            test_strategy="",
            device_strategy="",
            risks="",
            rollback="",
            external_write=[],
        )
        plan = draft(args)
        self.assertEqual(sorted(DEFAULT_APP_SURFACES), sorted(plan["expected_surfaces"]))
        self.assertEqual([], check_material_drift(plan, ["BUSINESS_LOGIC", "COMPOSE_UI"]))
        self.assertEqual(["surface:BILLING"], check_material_drift(plan, ["BUSINESS_LOGIC", "BILLING"]))
        self.assertEqual(["surface:SECURITY"], check_material_drift(plan, ["BUSINESS_LOGIC", "SECURITY"]))

    def test_material_drift_outcome_matching_and_companion_surfaces(self) -> None:
        payment_plan = create_plan(
            self.repo,
            task_id="payment-plan",
            requested_outcome="Revert payment redesign and A/B test",
            expected_surfaces=["BUSINESS_LOGIC"],
        )
        self.assertEqual([], check_material_drift(payment_plan, ["BUSINESS_LOGIC", "BILLING"]))
        self.assertEqual([], check_material_drift(payment_plan, ["BUSINESS_LOGIC", "NAVIGATION", "RESOURCE_UI"]))

        auth_plan = create_plan(
            self.repo,
            task_id="auth-plan",
            requested_outcome="Fix user login authentication flow",
            expected_surfaces=["BUSINESS_LOGIC"],
        )
        self.assertEqual([], check_material_drift(auth_plan, ["BUSINESS_LOGIC", "AUTH"]))

        code_plan = create_plan(
            self.repo,
            task_id="code-plan",
            requested_outcome="Implement profile screen",
            expected_surfaces=["BUSINESS_LOGIC", "COMPOSE_UI"],
        )
        self.assertEqual([], check_material_drift(code_plan, ["BUSINESS_LOGIC", "NAVIGATION", "RESOURCE_UI", "XML_UI"]))
        self.assertEqual([], check_material_drift(code_plan, ["BUSINESS_LOGIC"], [":app"]))

    def test_pipeline_gates_ordered_by_execution_priority(self) -> None:
        classification = {
            "classification_sha256": "0" * 64,
            "surfaces": ["BUSINESS_LOGIC", "COMPOSE_UI"],
            "severity": "MEDIUM",
            "confidence": "HIGH",
            "changed_files": 2,
        }
        policy = decide(classification, KIT / "agents" / "skills")
        gates = policy["gates"]
        self.assertIn("preflight", gates)
        self.assertIn("unit_tests", gates)
        self.assertIn("device", gates)
        self.assertLess(gates.index("preflight"), gates.index("unit_tests"))
        self.assertLess(gates.index("unit_tests"), gates.index("device"))

    def test_base_change_invalidates_approval_before_begin(self) -> None:
        plan = create_plan(self.repo, task_id="task-two", requested_outcome="Change A", expected_surfaces=["BUSINESS_LOGIC"])
        plan = approve(plan, source="conversation", proof_reference="message-2", enforcement_tier="RULE_ENFORCED")
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class Changed\n")
        with self.assertRaises(ValidationError):
            begin(self.repo, plan)

    def test_conversation_cannot_claim_hard_approval(self) -> None:
        plan = create_plan(self.repo, task_id="trust-one", requested_outcome="Change A", expected_surfaces=["BUSINESS_LOGIC"])
        with self.assertRaises(ValidationError):
            approve(plan, source="conversation", proof_reference="message", enforcement_tier="HARD_ENFORCED")

    def test_unplanned_module_is_material_drift(self) -> None:
        write(self.repo / "feature/build.gradle.kts", 'plugins { id("com.android.library") }\nandroid { namespace = "com.example.feature" }\n')
        write(self.repo / "feature/src/main/kotlin/F.kt", "internal class F\n")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "feature fixture")
        plan = create_plan(
            self.repo, task_id="module-drift", requested_outcome="Change app",
            expected_surfaces=["BUSINESS_LOGIC"], expected_modules=[":app"],
        )
        plan = approve(plan, source="conversation", proof_reference="message", enforcement_tier="RULE_ENFORCED")
        begin(self.repo, plan)
        write(self.repo / "feature/src/main/kotlin/F.kt", "internal class ChangedFeature\n")
        modules = changed_modules(self.repo, build_manifest(self.repo))
        self.assertEqual([":feature"], modules)
        self.assertEqual(["module:feature"], check_material_drift(plan, ["BUSINESS_LOGIC"], modules))

    def test_evidence_is_append_only_redacted_and_integrity_checked(self) -> None:
        store = EvidenceStore(self.repo / "state")
        path = store.write(
            snapshot="a" * 64, run_id="run-one", name="unit_tests", producer="run_tests_gate",
            harness_version="1.0.0", change_set="b" * 64, status="PASS",
            evidence={"executed": 2, "api_token": "secret-value"},
        )
        self.assertNotIn("secret-value", path.read_text(encoding="utf-8"))
        with self.assertRaises(ValidationError):
            store.write(
                snapshot="a" * 64, run_id="run-one", name="unit_tests", producer="run_tests_gate",
                harness_version="1.0.0", change_set="b" * 64, status="PASS", evidence={},
            )
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["status"] = "FAIL"
        path.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(ValidationError):
            store.read("a" * 64, "run-one", "unit_tests")

    def test_live_lock_is_not_evicted_by_age(self) -> None:
        root = self.repo / "state"
        with StateLock(root):
            with self.assertRaises(ValidationError):
                with StateLock(root, timeout_seconds=0.01):
                    pass

    def test_stale_corrupt_lock_is_recovered(self) -> None:
        root = self.repo / "state"
        root.mkdir(parents=True, exist_ok=True)
        lock = root / ".write.lock"
        write(lock, "not-json")
        old = lock.stat().st_mtime - 60
        os.utime(lock, (old, old))
        with StateLock(root, timeout_seconds=0.1):
            self.assertTrue(lock.exists())
        self.assertFalse(lock.exists())


class ArtifactAndVerifierTests(RepoCase):
    def test_adb_semantic_failure_cannot_pass_on_exit_zero(self) -> None:
        self.assertFalse(adb_result_ok(0, "Error type 3\nActivity class does not exist"))
        self.assertTrue(adb_result_ok(0, "Starting: Intent { cmp=com.example/.MainActivity }"))

    def test_split_apk_set_is_order_independent_and_tamper_evident(self) -> None:
        one = self.repo / "app/build/outputs/apk/debug/base.apk"
        two = self.repo / "app/build/outputs/apk/debug/config.en.apk"
        write(one, b"base")
        write(two, b"split")
        first = build_artifact_set(self.repo, ":app:assembleDebug", [two, one], application_id="com.test")
        second = build_artifact_set(self.repo, ":app:assembleDebug", [one, two], application_id="com.test")
        self.assertEqual(first["artifact_set_sha256"], second["artifact_set_sha256"])
        self.assertEqual([one.resolve(), two.resolve()], verify_artifact_set(self.repo, first))
        write(two, b"tampered")
        with self.assertRaises(Exception):
            verify_artifact_set(self.repo, first)

    def test_output_metadata_resolves_split_set(self) -> None:
        output = self.repo / "app/build/outputs/apk/debug"
        write(output / "base.apk", b"base")
        write(output / "config.xhdpi.apk", b"split")
        write(output / "output-metadata.json", json.dumps({
            "variantName": "Debug",
            "elements": [{"outputFile": "config.xhdpi.apk"}, {"outputFile": "base.apk"}],
        }))
        paths = resolve_artifacts(self.repo, ":app:assembleDebug")
        self.assertEqual(
            [(output / "base.apk").resolve(), (output / "config.xhdpi.apk").resolve()],
            paths,
        )

    def test_read_only_verifier_approves_one_bound_run(self) -> None:
        expected_policy = decide({
            "classification_sha256": "preliminary", "surfaces": ["BUSINESS_LOGIC"],
            "severity": "MEDIUM", "confidence": "HIGH", "changed_files": 1,
        }, KIT / "agents" / "skills")
        plan = create_plan(
            self.repo, task_id="verify-one", requested_outcome="Change logic",
            expected_surfaces=["BUSINESS_LOGIC"], expected_modules=[":app"],
            skills=expected_policy["skills"]["skills"],
        )
        plan = approve(plan, source="conversation", proof_reference="message-3", enforcement_tier="RULE_ENFORCED")
        plan = begin(self.repo, plan)
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class Changed\n")
        manifest = build_manifest(self.repo)
        classification = classify(self.repo)
        policy = decide(classification, KIT / "agents" / "skills")
        self.assertEqual(["BUSINESS_LOGIC"], policy["surfaces"])
        plan["status"] = "VERIFYING"
        directory = self.repo / ".agents/state/tasks/verify-one"
        directory.mkdir(parents=True)
        plan_path, policy_path, manifest_path = directory / "plan.json", directory / "policy.json", directory / "manifest.json"
        save_plan(plan_path, plan)
        atomic_write_json(policy_path, policy)
        atomic_write_json(manifest_path, manifest)
        state = self.repo / ".agents/state"
        store = EvidenceStore(state)
        common = dict(snapshot=manifest["delivery_snapshot_sha256"], run_id="run-verify", harness_version=HARNESS_VERSION, change_set=manifest["change_set_sha256"])
        store.write(**common, name="unit_tests", producer="run_tests_gate", status="PASS", evidence={"executed": 2})
        store.write(**common, name="preflight", producer="preflight_check", status="PASS", evidence={})
        store.write(**common, name="assemble", producer="run_gradle_task", status="PASS", evidence={"artifact_set_sha256": "f" * 64})
        store.write(**common, name="reviews", producer="review_orchestrator", status="PASS", evidence={"reviewers": policy["reviewers"], "is_truncated": False, "blocking_findings": []})
        result = verify(self.repo, plan_path=plan_path, policy_path=policy_path, manifest_path=manifest_path, state_root=state, run_id="run-verify")
        self.assertEqual("APPROVED", result["status"], result)
        tampered_policy = dict(policy)
        tampered_policy["gates"] = [item for item in policy["gates"] if item != "unit_tests"]
        tampered_policy["policy_sha256"] = canonical_sha256({key: value for key, value in tampered_policy.items() if key != "policy_sha256"})
        atomic_write_json(policy_path, tampered_policy)
        tampered_result = verify(self.repo, plan_path=plan_path, policy_path=policy_path, manifest_path=manifest_path, state_root=state, run_id="run-verify")
        self.assertEqual("BLOCKED", tampered_result["status"])
        self.assertIn("deterministic policy", " ".join(tampered_result["blocked_by"]))
        atomic_write_json(policy_path, policy)
        before = {path.relative_to(state).as_posix(): sha256_file(path) for path in state.rglob("*.json")}
        verify(self.repo, plan_path=plan_path, policy_path=policy_path, manifest_path=manifest_path, state_root=state, run_id="run-verify")
        after = {path.relative_to(state).as_posix(): sha256_file(path) for path in state.rglob("*.json")}
        self.assertEqual(before, after)

    def test_verify_permits_approved_skill_subsets_and_benign_skills(self) -> None:
        broad_policy = decide({
            "classification_sha256": "preliminary", "surfaces": ["BUSINESS_LOGIC", "COMPOSE_UI"],
            "severity": "MEDIUM", "confidence": "HIGH", "changed_files": 2,
        }, KIT / "agents" / "skills")
        plan = create_plan(
            self.repo, task_id="verify-subset", requested_outcome="Logic and UI",
            expected_surfaces=["BUSINESS_LOGIC", "COMPOSE_UI"], expected_modules=[":app"],
            skills=broad_policy["skills"]["skills"],
        )
        plan = approve(plan, source="conversation", proof_reference="msg-subset", enforcement_tier="RULE_ENFORCED")
        plan = begin(self.repo, plan)
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class ChangedSubset\n")
        manifest = build_manifest(self.repo)
        classification = classify(self.repo)
        policy = decide(classification, KIT / "agents" / "skills")
        plan["status"] = "VERIFYING"
        directory = self.repo / ".agents/state/tasks/verify-subset"
        directory.mkdir(parents=True)
        plan_path, policy_path, manifest_path = directory / "plan.json", directory / "policy.json", directory / "manifest.json"
        save_plan(plan_path, plan)
        atomic_write_json(policy_path, policy)
        atomic_write_json(manifest_path, manifest)
        state = self.repo / ".agents/state"
        store = EvidenceStore(state)
        common = dict(snapshot=manifest["delivery_snapshot_sha256"], run_id="run-subset", harness_version=HARNESS_VERSION, change_set=manifest["change_set_sha256"])
        store.write(**common, name="unit_tests", producer="run_tests_gate", status="PASS", evidence={"executed": 2})
        store.write(**common, name="preflight", producer="preflight_check", status="PASS", evidence={})
        store.write(**common, name="assemble", producer="run_gradle_task", status="PASS", evidence={"artifact_set_sha256": "f" * 64})
        store.write(**common, name="reviews", producer="review_orchestrator", status="PASS", evidence={"reviewers": policy["reviewers"], "is_truncated": False, "blocking_findings": []})

        # Subset verification passes because planned skills authorized compose-inspector even if not used
        result = verify(self.repo, plan_path=plan_path, policy_path=policy_path, manifest_path=manifest_path, state_root=state, run_id="run-subset")
        self.assertEqual("APPROVED", result["status"], result)

        # But if policy deterministically required compose-inspector because code has @Composable,
        # while the approved plan only authorized android-harness:
        write(self.repo / "app/src/main/kotlin/A.kt", "import androidx.compose.runtime.Composable\n@Composable fun UI() {}\n")
        manifest2 = build_manifest(self.repo)
        classification2 = classify(self.repo)
        policy2 = decide(classification2, KIT / "agents" / "skills")
        self.assertIn("compose-inspector", [s["id"] for s in policy2["skills"]["skills"]])
        policy_path2 = directory / "policy2.json"
        manifest_path2 = directory / "manifest2.json"
        atomic_write_json(policy_path2, policy2)
        atomic_write_json(manifest_path2, manifest2)

        # Plan has expected_surfaces covering COMPOSE_UI (no surface drift), but plan["skills"] was restricted to android-harness
        restricted_skills_plan = create_plan(
            self.repo, task_id="verify-subset", requested_outcome="Logic and UI",
            expected_surfaces=["BUSINESS_LOGIC", "COMPOSE_UI"], expected_modules=[":app"],
            skills=[s for s in broad_policy["skills"]["skills"] if s["id"] == "android-harness"],
        )
        restricted_skills_plan = approve(restricted_skills_plan, source="conversation", proof_reference="msg-restricted", enforcement_tier="RULE_ENFORCED")
        restricted_skills_plan = begin(self.repo, restricted_skills_plan)
        restricted_skills_plan["status"] = "VERIFYING"
        save_plan(plan_path, restricted_skills_plan)

        common2 = dict(snapshot=manifest2["delivery_snapshot_sha256"], run_id="run-compose", harness_version=HARNESS_VERSION, change_set=manifest2["change_set_sha256"])
        store.write(**common2, name="unit_tests", producer="run_tests_gate", status="PASS", evidence={"executed": 2})
        store.write(**common2, name="preflight", producer="preflight_check", status="PASS", evidence={})
        store.write(**common2, name="assemble", producer="run_gradle_task", status="PASS", evidence={"artifact_set_sha256": "f" * 64})
        store.write(**common2, name="reviews", producer="review_orchestrator", status="PASS", evidence={"reviewers": policy2["reviewers"], "is_truncated": False, "blocking_findings": []})

        result = verify(self.repo, plan_path=plan_path, policy_path=policy_path2, manifest_path=manifest_path2, state_root=state, run_id="run-compose")
        self.assertEqual("PLAN_APPROVAL_REQUIRED", result["status"], result)
        self.assertTrue(any("compose-inspector" in b for b in result["blocked_by"]))


class LifecycleTests(RepoCase):
    def test_safe_harness_cli_inspection_commands_need_no_active_plan(self) -> None:
        for command in (
            f'python "{KIT.as_posix()}/harness_cli.py" version',
            f'python "{KIT.as_posix()}/harness_cli.py" doctor --repo .',
            f'python "{KIT.as_posix()}/harness_cli.py" --help',
        ):
            self.assertTrue(command_allowed(self.repo, command)[0], command)

    def test_windows_python_path_is_literal_in_hook_commands(self) -> None:
        hooks = self.repo / ".agents/hooks.json"
        write(hooks, json.dumps({"hooks": [{"command": "python agents/scripts/preflight_check.py"}]}))
        python_path = r"C:\Users\Harness User\Python\python.exe"
        logs = sync_hooks_json(self.repo, python_path, dry_run=False)
        payload = json.loads(hooks.read_text(encoding="utf-8"))
        self.assertEqual(
            __import__("harness_shared.commands", fromlist=["quote_executable"]).quote_executable(python_path) + " agents/scripts/preflight_check.py",
            payload["hooks"][0]["command"],
        )
        self.assertEqual(
            ["rewrote .agents/hooks.json commands to use the configured python"],
            logs,
        )

    def test_release_checksums_survive_windows_autocrlf_checkout(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            source_repo = KIT
            if not (KIT / ".git").exists():
                source_repo = Path(raw) / "seed-kit"
                shutil.copytree(
                    KIT,
                    source_repo,
                    ignore=shutil.ignore_patterns("state", "cache", "__pycache__", "*.pyc", "*.pyo"),
                )
                subprocess.run(["git", "init", "-q"], cwd=source_repo, check=True)
                subprocess.run(["git", "config", "user.email", "selftest@example.com"], cwd=source_repo, check=True)
                subprocess.run(["git", "config", "user.name", "Selftest"], cwd=source_repo, check=True)
                subprocess.run(["git", "add", "."], cwd=source_repo, check=True)
                subprocess.run(["git", "commit", "-qm", "seed"], cwd=source_repo, check=True)
            checkout = Path(raw) / "kit"
            proc = subprocess.run(
                ["git", "-c", "core.autocrlf=true", "clone", "--quiet", "--no-local", str(source_repo), str(checkout)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, proc.returncode, proc.stderr)
            attr = subprocess.run(
                ["git", "check-attr", "eol", "--", "agents/.gitignore"],
                cwd=checkout,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, attr.returncode, attr.stderr)
            self.assertEqual("agents/.gitignore: eol: lf", attr.stdout.strip())
            self.assertNotIn(b"\r\n", (checkout / "agents/.gitignore").read_bytes())
            proc_diff = subprocess.run(["git", "diff", "--no-renames", "--name-only", "HEAD"], cwd=str(KIT), capture_output=True, text=True, check=False)
            if proc_diff.returncode == 0:
                for line in proc_diff.stdout.splitlines():
                    rel = line.strip()
                    if rel and (KIT / rel).is_file():
                        dest = checkout / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes((KIT / rel).read_bytes())
                    elif rel:
                        (checkout / rel).unlink(missing_ok=True)
            proc_untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=str(KIT), capture_output=True, text=True, check=False)
            if proc_untracked.returncode == 0:
                for line in proc_untracked.stdout.splitlines():
                    rel = line.strip()
                    if rel and (KIT / rel).is_file():
                        dest = checkout / rel
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes((KIT / rel).read_bytes())
                    elif rel:
                        (checkout / rel).unlink(missing_ok=True)
            _validate_kit(checkout)
            release = subprocess.run(
                [sys.executable, str(checkout / "scripts_dev/validate_release.py")],
                cwd=checkout,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, release.returncode, release.stdout + release.stderr)

    def _answers(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "schema": 2,
            "product": "Fixture",
            "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity",
            "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest",
            "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"],
            "pm_provider": "zoho_sprints",
            "zoho_mcp": "disable",
            "backup": True,
        }))

    def test_install_update_preserve_and_uninstall_restore(self) -> None:
        original = "# User-owned project instructions\n"
        write(self.repo / "AGENTS.md", original)
        self._answers()
        installed = install(self.repo, KIT)
        self.assertEqual("PASS", installed["status"])
        self.assertTrue(installed.get("graph_cache_warmed"))
        self.assertFalse(any("__pycache__" in item["path"] or item["path"].endswith((".pyc", ".pyo")) for item in installed["ownership"]["entries"]))
        self.assertTrue((self.repo / OWNERSHIP_RELATIVE).is_file())
        reference = self.repo / ".agents/skills/android-harness/references/architecture-guidelines.md"
        write(reference, reference.read_text(encoding="utf-8") + "\nProject-tailored rule.\n")
        updated = update(self.repo, KIT)
        self.assertEqual("PASS", updated["status"])
        self.assertTrue(updated.get("graph_cache_warmed"))
        legacy_override = self.repo / ".agents/project-context/legacy-overrides/architecture-guidelines.md"
        self.assertTrue(legacy_override.is_file())
        self.assertIn("Project-tailored rule.", legacy_override.read_text(encoding="utf-8"))
        preview = uninstall(self.repo)
        self.assertEqual("DRY_RUN", preview["status"])
        self.assertTrue(preview.get("actions"))
        self.assertTrue(any(item["path"] == ".harness-setup" for item in preview["actions"]))
        removed = uninstall(self.repo, apply=True)
        self.assertEqual("PASS", removed["status"])
        self.assertFalse((self.repo / ".agents").exists())
        self.assertFalse((self.repo / ".harness-setup").exists())
        self.assertFalse((self.repo / ".harness-backup").exists())
        self.assertEqual(original, (self.repo / "AGENTS.md").read_text(encoding="utf-8"))

    def test_update_preserves_rendered_project_context_views(self) -> None:
        """Doctor requires the rendered views; an update must not delete them."""
        self._answers()
        install(self.repo, KIT)
        views = ("architecture.md", "ui.md", "persistence.md", "conventions.md")
        context = self.repo / ".agents/project-context"
        for name in views:
            self.assertTrue((context / name).is_file(), name)
        updated = update(self.repo, KIT)
        self.assertEqual("PASS", updated["status"])
        for name in views:
            self.assertTrue((context / name).is_file(), f"update removed {name}")

    def test_update_preserves_developer_instructions_and_notes(self) -> None:
        """Update silently dropped `context instruct` records: the file is created after install, so it is
        neither managed nor under state/, and was not in PRESERVE_GLOBS."""
        self._answers()
        install(self.repo, KIT)
        instruct = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/generate_project_context.py"), "instruct",
             "Use MVI for new screens", "--source", "developer_terminal", "--proof-reference", "maintainer",
             "--repo", str(self.repo)],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, instruct.returncode, instruct.stderr)
        instructions = self.repo / ".agents/project-context/developer-instructions.json"
        notes = self.repo / ".agents/project-context/project-notes.md"
        write(notes, notes.read_text(encoding="utf-8") + "\n- Project note kept across updates.\n")
        before_instructions = instructions.read_bytes()
        updated = update(self.repo, KIT)
        self.assertEqual("PASS", updated["status"])
        self.assertEqual(before_instructions, instructions.read_bytes(), "update dropped developer instructions")
        self.assertIn("Project note kept across updates.", notes.read_text(encoding="utf-8"))

    def _kill_update_after_adapters_are_rewritten(self) -> tuple[Path, bytes]:
        """An update killed after writing the new adapter rules, as happened on a real app (O59/O60)."""
        self._answers()
        install(self.repo, KIT)
        agents_md = self.repo / "AGENTS.md"
        original = agents_md.read_bytes()
        real_configure = lifecycle_module._configure

        def configure_newer_rules(repo, kit, answers):
            real_configure(repo, kit, answers)
            write(agents_md, agents_md.read_text(encoding="utf-8") + "\n- A rule from the newer release.\n")

        class Killed(BaseException):
            pass

        with mock.patch.object(lifecycle_module, "_configure", configure_newer_rules), \
             mock.patch.object(lifecycle_module, "_verify_app_snapshot", side_effect=Killed()):
            with self.assertRaises(Killed):
                update(self.repo, KIT)
        return agents_md, original

    def test_killed_update_never_reads_as_finished_and_recovers_its_adapters(self) -> None:
        agents_md, original = self._kill_update_after_adapters_are_rewritten()
        ownership = json.loads((self.repo / ".harness-setup/ownership-v1.json").read_text(encoding="utf-8"))
        journal = json.loads((self.repo / ".harness-setup/update-journal.json").read_text(encoding="utf-8"))
        self.assertEqual("CONTEXT_RESTORED", journal["stage"])
        self.assertIn("AGENTS.md", journal["adapters_before"])
        # O59: until the update is recorded, VERSION keeps the installed release.
        self.assertEqual(ownership["harness_version"], (self.repo / ".agents/VERSION").read_text(encoding="utf-8").strip())
        self.assertNotEqual(original, agents_md.read_bytes())
        self.assertTrue(list(self.repo.glob(".agents.previous-*")))
        exclude = subprocess.run(["git", "rev-parse", "--git-path", "info/exclude"], cwd=self.repo,
                                 capture_output=True, text=True, check=True).stdout.strip()
        self.assertIn(".agents.previous-*/", (self.repo / exclude).read_text(encoding="utf-8"))
        from doctor.engine import HarnessDoctor
        doctor = HarnessDoctor(self.repo, run_selftest=False)
        doctor.check_update_journal()
        self.assertEqual(["FAIL"], [r.status for r in doctor.results if r.name == "Update Journal"])
        # O60: the next update recovers the adapters too, instead of refusing them as user edits.
        updated = update(self.repo, KIT)
        self.assertEqual("PASS", updated["status"])
        self.assertEqual(original, agents_md.read_bytes())
        self.assertFalse(list(self.repo.glob(".agents.previous-*")))
        self.assertEqual((KIT / "agents/VERSION").read_text(encoding="utf-8").strip(),
                         (self.repo / ".agents/VERSION").read_text(encoding="utf-8").strip())

    def test_killed_update_from_an_older_journal_restores_adapters_from_the_backup(self) -> None:
        # Journals written before 1.1.8 carry no adapter snapshot (the real Rashaqa case).
        agents_md, original = self._kill_update_after_adapters_are_rewritten()
        journal_path = self.repo / ".harness-setup/update-journal.json"
        journal = json.loads(journal_path.read_text(encoding="utf-8"))
        journal.pop("adapters_before")
        write(journal_path, json.dumps(journal))
        recovered = lifecycle_module.recover_interrupted_update(self.repo)
        self.assertEqual("restored_previous_engine", recovered["action"])
        self.assertEqual(original, agents_md.read_bytes())
        self.assertIn("AGENTS.md", json.loads(journal_path.read_text(encoding="utf-8"))["adapters_restored"])
        self.assertEqual("PASS", update(self.repo, KIT)["status"])

    def test_install_captures_unit_test_baseline_for_real_gradle_projects(self) -> None:
        """Pre-existing test failures are only tolerable once a clean-tree baseline exists."""
        self._answers()
        write(self.repo / "gradle/wrapper/gradle-wrapper.properties", "distributionUrl=https\\://services.gradle.org/gradle.zip\n")
        with mock.patch.object(lifecycle_module, "_run_baseline_capture", return_value=0) as capture:
            installed = install(self.repo, KIT)
        self.assertEqual("PASS", installed["status"])
        self.assertEqual("CAPTURED", installed["test_baseline"]["status"])
        capture.assert_called_once()

        # An existing baseline is never replaced by setup.
        write(self.repo / ".agents/state/baseline.json", "{}")
        self.assertEqual("EXISTS", lifecycle_module._capture_test_baseline(self.repo)["status"])

    def test_install_baseline_failure_is_non_fatal_and_actionable(self) -> None:
        self._answers()
        write(self.repo / "gradle/wrapper/gradle-wrapper.properties", "distributionUrl=x\n")
        with mock.patch.object(lifecycle_module, "_run_baseline_capture", return_value=30):
            installed = install(self.repo, KIT)
        self.assertEqual("PASS", installed["status"])
        self.assertEqual("NOT_CAPTURED", installed["test_baseline"]["status"])
        self.assertIn("baseline_capture.py --run-tests", installed["test_baseline"]["next_step"])

    def test_install_skips_baseline_without_real_gradle_wrapper(self) -> None:
        self._answers()
        installed = install(self.repo, KIT)
        self.assertEqual("SKIPPED", installed["test_baseline"]["status"])
        self.assertFalse((self.repo / ".agents/state/baseline.json").exists())

    def test_graph_cache_warm_up_failure_is_observable_and_non_fatal(self) -> None:
        original = "# User-owned project instructions\n"
        write(self.repo / "AGENTS.md", original)
        self._answers()
        def failing_warm(repo):
            return False, "Graph cache warm-up failed (mocked error). Run: python .agents/harness.py doctor --json"
        with mock.patch.object(lifecycle_module, "_warm_project_graph", side_effect=failing_warm):
            installed = install(self.repo, KIT)
        self.assertEqual("PASS", installed["status"])
        self.assertFalse(installed["graph_cache_warmed"])
        self.assertIn("python .agents/harness.py doctor --json", installed["graph_cache_warning"])
        self.assertTrue((self.repo / OWNERSHIP_RELATIVE).is_file())

    def test_graph_cache_warm_up_warning_does_not_expose_exception_text(self) -> None:
        secret = "api_key=do-not-print-this"
        with mock.patch("_graph_core.GraphEngine.sync", side_effect=RuntimeError(secret)):
            with mock.patch("builtins.print") as print_mock:
                warmed, warning = lifecycle_module._warm_project_graph(self.repo)
        self.assertFalse(warmed)
        self.assertNotIn(secret, warning or "")
        self.assertIn("RuntimeError", warning or "")
        self.assertIn("python .agents/harness.py doctor --json", warning or "")
        printed = " ".join(str(arg) for call in print_mock.call_args_list for arg in call.args)
        self.assertIn("[WARN]", printed)
        self.assertNotIn(secret, printed)

    def test_uninstall_failure_restores_complete_pre_uninstall_state(self) -> None:
        original = "# User-owned project instructions\n"
        write(self.repo / "AGENTS.md", original)
        self._answers()
        install(self.repo, KIT)
        agents_instructions_before = (self.repo / "AGENTS.md").read_bytes()
        backup_names_before = sorted(path.name for path in (self.repo / ".harness-backup").iterdir())
        ownership_before = (self.repo / OWNERSHIP_RELATIVE).read_bytes()
        answers_before = (self.repo / ".harness-setup/answers.json").read_bytes()
        exclude_path = lifecycle_module._git_exclude_path(self.repo)
        exclude_before = exclude_path.read_bytes()
        version_before = (self.repo / ".agents/VERSION").read_bytes()

        original_restore = lifecycle_module._restore_git_config
        calls = 0

        def fail_once(repo, key, value):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("simulated uninstall interruption")
            return original_restore(repo, key, value)

        with mock.patch.object(lifecycle_module, "_restore_git_config", side_effect=fail_once):
            with self.assertRaisesRegex(RuntimeError, "simulated uninstall interruption"):
                uninstall(self.repo, apply=True)

        self.assertEqual(version_before, (self.repo / ".agents/VERSION").read_bytes())
        self.assertEqual(ownership_before, (self.repo / OWNERSHIP_RELATIVE).read_bytes())
        self.assertEqual(answers_before, (self.repo / ".harness-setup/answers.json").read_bytes())
        self.assertEqual(exclude_before, exclude_path.read_bytes())
        self.assertEqual(agents_instructions_before, (self.repo / "AGENTS.md").read_bytes())
        self.assertFalse((self.repo / ".harness-setup/uninstall-journal.json").exists())
        self.assertEqual(backup_names_before, sorted(path.name for path in (self.repo / ".harness-backup").iterdir()))

    def test_interrupted_post_commit_uninstall_finishes_idempotently(self) -> None:
        self._answers()
        install(self.repo, KIT)
        original_rmtree = lifecycle_module.shutil.rmtree
        failed = False

        def fail_backup_cleanup(path, *args, **kwargs):
            nonlocal failed
            if not failed and Path(path).resolve() == (self.repo / ".harness-backup").resolve():
                failed = True
                raise PermissionError("simulated cleanup interruption")
            return original_rmtree(path, *args, **kwargs)

        with mock.patch.object(lifecycle_module.shutil, "rmtree", side_effect=fail_backup_cleanup):
            with self.assertRaisesRegex(PermissionError, "simulated cleanup interruption"):
                uninstall(self.repo, apply=True)

        result = uninstall(self.repo, apply=True)
        self.assertEqual("PASS", result["status"])
        self.assertTrue(result["recovered"])
        self.assertFalse((self.repo / ".agents").exists())
        self.assertFalse((self.repo / ".harness-setup").exists())
        self.assertFalse((self.repo / ".harness-backup").exists())

    def test_corrupt_lifecycle_journal_fails_closed(self) -> None:
        self._answers()
        install(self.repo, KIT)
        write(self.repo / ".harness-setup/update-journal.json", "{not-json")
        with self.assertRaisesRegex(lifecycle_module.ValidationError, "journal is unreadable"):
            lifecycle_module.recover_interrupted_update(self.repo)

    def test_install_preserves_project_owned_githooks_byte_for_byte(self) -> None:
        self._answers()
        hook = self.repo / ".githooks/pre-commit"
        original = b"#!/bin/sh\r\n./gradlew lint\r\n"
        write(hook, original)
        run_git(self.repo, "add", ".githooks/pre-commit")
        run_git(self.repo, "commit", "-qm", "project-owned hook")
        run_git(self.repo, "config", "core.hooksPath", ".githooks")

        install(self.repo, KIT)
        self.assertEqual(original, hook.read_bytes())
        self.assertEqual(".githooks", subprocess.check_output(
            ["git", "config", "--get", "core.hooksPath"], cwd=self.repo, text=True,
        ).strip())
        uninstall(self.repo, apply=True)
        self.assertEqual(original, hook.read_bytes())

    def test_legacy_harness_hook_is_removed_transactionally_and_restored_on_uninstall(self) -> None:
        self._answers()
        hook = self.repo / ".githooks/pre-commit"
        original = b"#!/bin/sh\n# managed-by: android-agent-harness\nexit 0\n"
        write(hook, original)
        run_git(self.repo, "config", "core.hooksPath", ".githooks")

        result = install(self.repo, KIT)
        self.assertFalse(hook.exists())
        entry = next(item for item in result["ownership"]["entries"] if item["path"] == ".githooks/pre-commit")
        self.assertEqual("removed_legacy", entry["ownership"])
        uninstall(self.repo, apply=True)
        self.assertEqual(original, hook.read_bytes())
        self.assertEqual(".githooks", subprocess.check_output(
            ["git", "config", "--get", "core.hooksPath"], cwd=self.repo, text=True,
        ).strip())

    def test_P0_02_antigravity_custom_agent_files_installed(self) -> None:
        """P0-02: Clean install with Antigravity host must write .agents/agents/<reviewer>/agent.md for 4 core reviewers."""
        self._answers()
        answers_path = self.repo / ".harness-setup/answers.json"
        answers = json.loads(answers_path.read_text(encoding="utf-8"))
        answers["tools"] = ["antigravity"]
        write(answers_path, json.dumps(answers))
        result = install(self.repo, KIT)
        core_4 = (
            "bug-test-reviewer-agent",
            "security-perf-reviewer-agent",
            "arch-regression-reviewer-agent",
            "spec-compliance-agent",
        )
        for role in core_4:
            agent_file = self.repo / ".agents" / "agents" / role / "agent.md"
            self.assertTrue(agent_file.is_file(), f"{agent_file} must exist")
            text = agent_file.read_text(encoding="utf-8")
            self.assertTrue(f'name: "{role}"' in text or f"name: {role}" in text)
            self.assertIn("subagent: true", text)
            self.assertIn("mainAgent: false", text)
            self.assertIn("read_file", text)
            self.assertNotIn("view_file", text)
            self.assertNotIn("write_to_file", text)
            self.assertNotIn("replace_file_content", text)
            self.assertNotIn("- run_command", text)
            self.assertNotIn("- list_dir", text)
            self.assertIn("Reviewer fast-execution contract:", text)
            self.assertNotIn("model:", text.lower())

    def test_P0_02_antigravity_custom_agents_uninstalled(self) -> None:
        """P0-02: Uninstall cleanly removes .agents/agents/ custom agents and restores pre-install state."""
        self._answers()
        answers_path = self.repo / ".harness-setup/answers.json"
        answers = json.loads(answers_path.read_text(encoding="utf-8"))
        answers["tools"] = ["antigravity"]
        write(answers_path, json.dumps(answers))
        install(self.repo, KIT)
        uninstall(self.repo, apply=True)
        self.assertFalse((self.repo / ".agents" / "agents").exists())

    def test_P1_02_backup_snapshot_before_mutation(self) -> None:
        """P1-02: If backup creation fails during clean install, zero project file mutations occur."""
        self._answers()
        original_app = (self.repo / "app/src/main/kotlin/A.kt").read_bytes()
        def fail_backup(*args, **kwargs):
            raise OSError("simulated backup failure")
        with mock.patch.object(lifecycle_module, "_backup", side_effect=fail_backup):
            with self.assertRaises(OSError):
                install(self.repo, KIT)
        self.assertFalse((self.repo / ".agents").exists())
        self.assertEqual(original_app, (self.repo / "app/src/main/kotlin/A.kt").read_bytes())

    def test_P1_03_partial_adapter_rollback(self) -> None:
        """P1-03: If adapter configuration throws midway, partially created adapter files are rolled back."""
        self._answers()
        def fail_configure(*args, **kwargs):
            partial = self.repo / ".agents" / "agents" / "bug-test-reviewer-agent" / "agent.md"
            partial.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text("partial", encoding="utf-8")
            raise RuntimeError("simulated adapter failure")
        with mock.patch.object(lifecycle_module, "_configure", side_effect=fail_configure):
            with self.assertRaises(RuntimeError):
                install(self.repo, KIT)
        self.assertFalse((self.repo / ".agents").exists())

    def test_installed_local_launcher_records_context_note_without_global_cli(self) -> None:
        self._answers()
        install(self.repo, KIT)
        proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/harness.py"), "context", "note", "Use MVI for profile screens"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        notes = (self.repo / ".agents/project-context/project-notes.md").read_text(encoding="utf-8")
        self.assertIn("Use MVI for profile screens", notes)

        task_context = subprocess.run(
            [
                sys.executable,
                str(self.repo / ".agents/harness.py"),
                "task-context",
                "--file",
                "app/src/main/kotlin/A.kt",
                "--json",
            ],
            cwd=self.repo,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(0, task_context.returncode, task_context.stdout + task_context.stderr)
        self.assertEqual("RESOLVED", json.loads(task_context.stdout)["status"])

    def test_no_tracker_adapter_contains_no_zoho_mutation_instruction(self) -> None:
        self._answers()
        answers_path = self.repo / ".harness-setup/answers.json"
        answers = json.loads(answers_path.read_text(encoding="utf-8"))
        answers["pm_provider"] = "none"
        answers["zoho_mcp"] = "disable"
        write(answers_path, json.dumps(answers))
        install(self.repo, KIT)
        generated = (self.repo / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("no tracker", generated.lower())
        self.assertNotIn("Zoho remains available", generated)

    def test_public_doctor_dispatches_to_installed_engine(self) -> None:
        self._answers()
        install(self.repo, KIT)
        env = dict(os.environ)
        env["_IN_HOOK_SELFTEST"] = "1"
        proc = subprocess.run(
            [sys.executable, str(KIT / "harness_cli.py"), "doctor", "--repo", str(self.repo), "--kit", str(KIT), "--json"],
            cwd=KIT,
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout)
        self.assertEqual(str((self.repo / ".agents").resolve()), report["engine_path"])
        self.assertEqual(str((self.repo / ".agents/scripts/_product.py").resolve()), report["config_path"])

    def test_legacy_install_is_refused(self) -> None:
        self._answers()
        write(self.repo / ".agents/VERSION", "0.27.24\n")
        with self.assertRaises(ValidationError):
            install(self.repo, KIT)

    def test_atomic_legacy_replacement_preserves_project_references(self) -> None:
        self._answers()
        write(self.repo / ".agents/VERSION", "0.27.24\n")
        custom = self.repo / ".agents/skills/android-harness/references/ads-project-policy.md"
        write(custom, "Project-specific ads policy.\n")
        defaults = self.repo / ".agents/mcp/zoho_sprints/workflow_defaults.json"
        write(defaults, '{"project":"fixture"}\n')
        result = replace_legacy(self.repo, KIT)
        self.assertEqual("PASS", result["status"])
        legacy_custom = self.repo / ".agents/project-context/legacy-overrides/ads-project-policy.md"
        self.assertTrue(legacy_custom.is_file())
        self.assertEqual("Project-specific ads policy.\n", legacy_custom.read_text(encoding="utf-8"))
        self.assertEqual('{"project":"fixture"}\n', defaults.read_text(encoding="utf-8"))
        self.assertTrue((self.repo / OWNERSHIP_RELATIVE).is_file())

    def test_emulator_only_is_generated_into_product_policy(self) -> None:
        self._answers()
        answers_path = self.repo / ".harness-setup/answers.json"
        answers = json.loads(answers_path.read_text(encoding="utf-8"))
        answers["device_policy"] = "emulator-only"
        write(answers_path, json.dumps(answers))
        install(self.repo, KIT)
        product = (self.repo / ".agents/scripts/_product.py").read_text(encoding="utf-8")
        self.assertIn("DEVICE_TARGET_POLICY = 'emulator-only'", product)

    def test_unrelated_host_config_is_not_claimed_or_removed(self) -> None:
        self._answers()
        unrelated = self.repo / ".claude/settings.json"
        write(unrelated, '{"userOwned": true}\n')
        result = install(self.repo, KIT)
        owned = {item["path"] for item in result["ownership"]["entries"]}
        self.assertNotIn(".claude/settings.json", owned)
        uninstall(self.repo, apply=True)
        self.assertEqual('{"userOwned": true}\n', unrelated.read_text(encoding="utf-8"))

    def test_install_does_not_hide_unrelated_tool_directory_files(self) -> None:
        self._answers()
        workflow = self.repo / ".github/workflows/user-ci.yml"
        write(workflow, "name: user-ci\n")
        install(self.repo, KIT)
        proc = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn(".github/workflows/user-ci.yml", proc.stdout)

    def test_failed_update_rolls_back_old_engine_and_tailoring(self) -> None:
        self._answers()
        install(self.repo, KIT)
        reference = self.repo / ".agents/skills/android-harness/references/architecture-guidelines.md"
        write(reference, reference.read_text(encoding="utf-8") + "\nTailored-before-failure.\n")
        with mock.patch.object(lifecycle_module, "_restore_preserved", side_effect=RuntimeError("injected failure")):
            with self.assertRaises(RuntimeError):
                update(self.repo, KIT)
        self.assertIn("Tailored-before-failure.", reference.read_text(encoding="utf-8"))
        journal = json.loads((self.repo / ".harness-setup/update-journal.json").read_text(encoding="utf-8"))
        self.assertEqual("ROLLED_BACK", journal["status"])

    def test_installed_custom_variant_uses_exact_task(self) -> None:
        self._answers()
        answers_path = self.repo / ".harness-setup/answers.json"
        answers = json.loads(answers_path.read_text(encoding="utf-8"))
        answers.update({
            "assemble": ":app:assembleFreeEuStaging", "build_variant": "FreeEuStaging",
            "flavor": "FreeEuStaging", "flavor_mode": "custom_variant",
        })
        write(answers_path, json.dumps(answers))
        install(self.repo, KIT)
        env = os.environ.copy()
        env["PYTHONPATH"] = str(self.repo / ".agents/scripts")
        proc = subprocess.run(
            [sys.executable, "-c", "from _variants import resolve_or_raise; print(resolve_or_raise(None)[1])"],
            cwd=self.repo, env=env, capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertEqual(":app:assembleFreeEuStaging", proc.stdout.strip())

    def test_diagnostic_preflight_needs_no_task_and_writes_no_evidence(self) -> None:
        self._answers()
        install(self.repo, KIT)
        proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/preflight_check.py"), "--diagnostic"],
            cwd=self.repo,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
        self.assertIn("diagnostic mode", proc.stdout)
        self.assertFalse((self.repo / ".agents/state/results").exists())

    def test_install_generates_project_context(self) -> None:
        self._answers()
        result = install(self.repo, KIT)
        self.assertEqual("PASS", result["status"])
        context_dir = self.repo / ".agents" / "project-context"
        self.assertTrue((context_dir / "project-facts.json").is_file())
        self.assertTrue((context_dir / "architecture.md").is_file())
        self.assertTrue((context_dir / "ui.md").is_file())
        self.assertTrue((context_dir / "persistence.md").is_file())
        self.assertTrue((context_dir / "conventions.md").is_file())
        self.assertTrue((context_dir / "project-notes.md").is_file())

        facts = json.loads((context_dir / "project-facts.json").read_text(encoding="utf-8"))
        self.assertIn(facts["schema_version"], (1, 2))
        self.assertTrue(facts["context_fingerprint_sha256"])

    def test_update_rollback_preserves_engine_if_old_agents_move_fails(self) -> None:
        self._answers()
        install(self.repo, KIT)
        self.assertTrue((self.repo / ".agents" / "VERSION").is_file())

        original_safe_replace = lifecycle_module._safe_replace_dir

        def fail_replace(src, dst, **kwargs):
            if "old_agents" in str(dst) or ".agents.previous-" in str(dst):
                raise PermissionError("[WinError 5] Access is denied (simulated lock)")
            return original_safe_replace(src, dst, **kwargs)

        with mock.patch.object(lifecycle_module, "_safe_replace_dir", side_effect=fail_replace):
            with self.assertRaises(PermissionError):
                lifecycle_module.update(self.repo, KIT)

        self.assertTrue((self.repo / ".agents").is_dir())
        self.assertTrue((self.repo / ".agents" / "VERSION").is_file())
        self.assertTrue((self.repo / ".agents" / "scripts" / "_product.py").is_file())

    def test_recover_interrupted_update_restores_from_backup_when_rolled_back_engine_missing(self) -> None:
        self._answers()
        install(self.repo, KIT)
        ownership = lifecycle_module._read_ownership(self.repo)
        backup = lifecycle_module._backup(self.repo, ownership, "update", lifecycle_module._candidate_adapter_paths(self.repo))
        journal_path = self.repo / ".harness-setup" / "update-journal.json"
        write(journal_path, json.dumps({
            "schema_version": 1,
            "status": "ROLLED_BACK",
            "stage": "ROLLED_BACK",
            "backup": str(backup),
            "from_version": "1.0.47",
            "to_version": "1.0.48",
        }))
        shutil.rmtree(self.repo / ".agents", ignore_errors=True)
        self.assertFalse((self.repo / ".agents").exists())

        recovered = lifecycle_module.recover_interrupted_update(self.repo)
        self.assertIsNotNone(recovered)
        self.assertEqual("RECOVERED", recovered["status"])
        self.assertTrue((self.repo / ".agents").is_dir())
        self.assertTrue((self.repo / ".agents" / "VERSION").is_file())

    def test_update_refusal_includes_exact_cancel_command(self) -> None:
        self._answers()
        install(self.repo, KIT)
        plan_path = self.repo / ".agents/state/plans/task-active.json"
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        write(plan_path, json.dumps({"task_id": "task-active", "status": "IMPLEMENTING"}))
        write(self.repo / ".agents/state/active-task.json", json.dumps({
            "task_id": "task-active",
            "plan_path": ".agents/state/plans/task-active.json",
        }))
        with self.assertRaises(lifecycle_module.ValidationError) as ctx:
            lifecycle_module.update(self.repo, KIT)
        msg = str(ctx.exception)
        self.assertIn("task-active", msg)
        self.assertIn("workflow.py cancel --repo . --task-id task-active", msg)


class EndToEndWorkflowTests(RepoCase):
    def test_sensitive_final_approval_is_separate_and_snapshot_bound(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "tools": ["generic"],
            "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "sensitive-explicit"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Harden TLS", expected_surfaces="SECURITY,BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Security tests", device_strategy="Policy selected",
            risks="TLS regression", rollback="Restore source", external_write=[],
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="plan-message",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/A.kt", "internal val verifier: HostnameVerifier? = null\n")
        current = prepare_verification(Namespace(**common))
        store = EvidenceStore(state_root(self.repo))
        with self.assertRaises(ValidationError):
            store.read(current["delivery_snapshot_sha256"], current["run_id"], "sensitive_approval")
        with self.assertRaises(ValidationError):
            record_sensitive_approval(Namespace(
                **common, source="invalid_source", proof_reference="agent-text",
                enforcement_tier="RULE_ENFORCED",
            ))
        with self.assertRaises(ValidationError):
            record_sensitive_approval(Namespace(
                **common, source="conversation", proof_reference="   ",
                enforcement_tier="RULE_ENFORCED",
            ))
        with self.assertRaises(ValidationError):
            record_sensitive_approval(Namespace(
                **common, source="conversation", proof_reference="agent-text",
                enforcement_tier="HARD_ENFORCED",
            ))
        result = record_sensitive_approval(Namespace(
            **common, source="conversation", proof_reference="chat-confirmation",
            enforcement_tier="RULE_ENFORCED",
        ))
        self.assertEqual("PASS", result["status"])
        record = store.read(current["delivery_snapshot_sha256"], current["run_id"], "sensitive_approval")
        self.assertEqual("conversation", record["evidence"]["approval_source"])

    def test_approved_change_reaches_delivery_only_with_exact_evidence(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest",
            "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "e2e-approved"
        common = {"repo": str(self.repo), "task_id": task_id}
        plan = draft(Namespace(
            **common, outcome="Change business behavior", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore changed source",
        ))
        self.assertEqual("AWAITING_DEVELOPER_APPROVAL", plan["status"])
        approved = record_approval(Namespace(
            **common, source="conversation", proof_reference="test-message",
            enforcement_tier="RULE_ENFORCED",
        ))
        self.assertEqual("IMPLEMENTING", approved["status"])
        self.assertEqual("IMPLEMENTING", begin_task(Namespace(**common))["status"])
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class Changed\n")
        current = prepare_verification(Namespace(**common))
        self.assertEqual("generic", current["review_host"])
        self.assertEqual(1, current["review_protocol_version"])
        package, _ = build_package(self.repo, task_id)
        directory = self.repo / ".harness-setup/reviewer-fixtures"
        policy = json.loads(Path(current["policy"]).read_text(encoding="utf-8"))
        package_sha = sha256_file(package)
        reports: list[Path] = []
        for reviewer in policy["reviewers"]:
            report = directory / f"{reviewer}.json"
            write(report, json.dumps({
                "schema_version": 1, "reviewer": reviewer, "package_sha256": package_sha,
                "delivery_snapshot_sha256": current["delivery_snapshot_sha256"],
                "change_set_sha256": current["change_set_sha256"], "verdict": "PASS", "findings": [],
            }))
            reports.append(report)
        ingest(self.repo, task_id, reports)
        store = EvidenceStore(state_root(self.repo))
        evidence_common = dict(
            snapshot=current["delivery_snapshot_sha256"], run_id=current["run_id"],
            harness_version=HARNESS_VERSION, change_set=current["change_set_sha256"], status="PASS",
        )
        store.write(**evidence_common, name="unit_tests", producer="run_tests_gate", evidence={"executed": 1})
        store.write(**evidence_common, name="preflight", producer="preflight_check", evidence={})
        store.write(**evidence_common, name="assemble", producer="run_gradle_task", evidence={})
        ready = complete(Namespace(**common))
        self.assertEqual("READY_FOR_DELIVERY", ready["status"])
        self.assertEqual(current["delivery_snapshot_sha256"], ready["ready_delivery_snapshot_sha256"])

    def test_generic_v1_unchanged_response_reaches_final_verifier(self) -> None:
        from record_review import response_text_to_report
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest",
            "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "generic-v1-review"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(**common, outcome="Change business behavior", expected_surfaces="BUSINESS_LOGIC",
                        expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
                        risks="", rollback="Restore changed source"))
        record_approval(Namespace(**common, source="conversation", proof_reference="approve-generic-task",
                                  enforcement_tier="RULE_ENFORCED"))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class GenericChange\n")
        current = prepare_verification(Namespace(**common))
        self.assertEqual("generic", current["review_host"])
        self.assertEqual(1, current["review_protocol_version"])
        package, _ = build_package(self.repo, task_id)
        package_sha = sha256_file(package)
        policy = json.loads(Path(current["policy"]).read_text(encoding="utf-8"))
        self.assertTrue(policy["reviewers"])
        reports = []
        for reviewer in policy["reviewers"]:
            response = f"VERDICT: PASS\nNo issues found.\nEVIDENCE pkg={package_sha[:12]} cites=0"
            report = response_text_to_report(self.repo, task_id, reviewer, response)
            report["provenance"] = "reviewer_response_text"
            report["independent_execution_verified"] = False
            report_file = self.repo / ".harness-setup" / f"{reviewer}.json"
            write(report_file, json.dumps(report))
            reports.append(report_file)
        evidence_path = ingest(self.repo, task_id, reports)
        evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        self.assertEqual("PASS", evidence["status"])
        self.assertTrue(all(not report["independent_execution_verified"] for report in evidence["evidence"]["reports"]))
        store = EvidenceStore(state_root(self.repo))
        evidence_common = dict(snapshot=current["delivery_snapshot_sha256"], run_id=current["run_id"],
                               harness_version=HARNESS_VERSION, change_set=current["change_set_sha256"], status="PASS")
        store.write(**evidence_common, name="unit_tests", producer="run_tests_gate", evidence={"executed": 1})
        store.write(**evidence_common, name="preflight", producer="preflight_check", evidence={})
        store.write(**evidence_common, name="assemble", producer="run_gradle_task", evidence={})
        self.assertEqual("READY_FOR_DELIVERY", complete(Namespace(**common))["status"])

    def test_sensitive_approval_via_conversation_passes_verifier(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "sensitive-convo-e2e"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Harden Security", expected_surfaces="SECURITY,BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore source", external_write=[],
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/A.kt", "internal val verifier: HostnameVerifier? = null\n")
        current = prepare_verification(Namespace(**common))
        package, _ = build_package(self.repo, task_id)
        package_sha = sha256_file(package)
        directory = self.repo / ".harness-setup/reviewer-fixtures"
        policy = json.loads(Path(current["policy"]).read_text(encoding="utf-8"))
        reports: list[Path] = []
        for reviewer in policy["reviewers"]:
            report = directory / f"{reviewer}.json"
            write(report, json.dumps({
                "schema_version": 1, "reviewer": reviewer, "package_sha256": package_sha,
                "delivery_snapshot_sha256": current["delivery_snapshot_sha256"],
                "change_set_sha256": current["change_set_sha256"], "verdict": "PASS", "findings": [],
                "independent_execution_verified": True,
                "execution_proof": {"task_id": task_id, "run_id": current["run_id"]},
            }))
            reports.append(report)
        ingest(self.repo, task_id, reports)
        store = EvidenceStore(state_root(self.repo))
        evidence_common = dict(
            snapshot=current["delivery_snapshot_sha256"], run_id=current["run_id"],
            harness_version=HARNESS_VERSION, change_set=current["change_set_sha256"], status="PASS",
        )
        store.write(**evidence_common, name="unit_tests", producer="run_tests_gate", evidence={"executed": 1})
        store.write(**evidence_common, name="preflight", producer="preflight_check", evidence={})
        store.write(**evidence_common, name="assemble", producer="run_gradle_task", evidence={})
        record_sensitive_approval(Namespace(
            **common, source="conversation", proof_reference="chat-confirmed",
            enforcement_tier="RULE_ENFORCED",
        ))
        ready = complete(Namespace(**common))
        self.assertEqual("READY_FOR_DELIVERY", ready["status"])
        self.assertEqual(current["delivery_snapshot_sha256"], ready["ready_delivery_snapshot_sha256"])

    def test_record_review_cli_staged_verdicts_e2e(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest",
            "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
            "review_profile": "standard",
        }))
        install(self.repo, KIT)
        task_id = "e2e-review-cli"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Test review CLI", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore changed source",
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="test-msg",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/A.kt", "internal class ChangedReview\n")
        with mock.patch.dict(os.environ, {"HARNESS_REVIEW_PROFILE": "standard"}):
            current = prepare_verification(Namespace(**common))
        current["review_protocol_version"] = 1
        current_run_path = self.repo / ".agents" / "state" / "tasks" / task_id / "current-run.json"
        current_run_path.write_text(json.dumps(current), encoding="utf-8")
        package, _ = build_package(self.repo, task_id)
        package_sha = sha256_file(package)
        policy = json.loads(Path(current["policy"]).read_text(encoding="utf-8"))
        reviewers = policy["reviewers"]
        first_rev = reviewers[0]
        proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/record_review.py"), "--task", task_id, "--reviewer", first_rev, "--verdict", "PASS", "--evidence-pkg", package_sha[:12]],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("STAGED_REVIEW", proc.stdout)
        proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/record_review.py"), "--task", task_id, "--status"],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn(f"STAGED_REVIEWS=1/{len(reviewers)}", proc.stdout)
        for rev in reviewers[1:]:
            proc = subprocess.run(
                [sys.executable, str(self.repo / ".agents/scripts/record_review.py"), "--task", task_id, "--reviewer", rev, "--verdict", "PASS", "--evidence-pkg", package_sha[:12]],
                cwd=self.repo, capture_output=True, text=True, check=False,
            )
            self.assertEqual(0, proc.returncode, proc.stderr)
        self.assertIn("REVIEW_EVIDENCE=", proc.stdout)
        store = EvidenceStore(state_root(self.repo))
        review_record = store.read(current["delivery_snapshot_sha256"], current["run_id"], "reviews")
        self.assertEqual("PASS", review_record["status"])

    def test_review_package_deduplicates_tracked_added_files(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "test-pkg-dedup"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Test dedup", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[],
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        new_file = self.repo / "app/src/main/kotlin/NewFeature.kt"
        write(
            new_file,
            'package com.fixture\n\nclass NewFeature {\n    val api_key = "review-package-secret-123456"\n    fun hello() = 42\n}\n',
        )
        run_git(self.repo, "add", "app/src/main/kotlin/NewFeature.kt")
        prepare_verification(Namespace(**common))
        package_path, _ = build_package(self.repo, task_id)
        pkg_content = package_path.read_text(encoding="utf-8")
        self.assertIn("+++ b/app/src/main/kotlin/NewFeature.kt", pkg_content)
        self.assertNotIn("## NEW FILE app/src/main/kotlin/NewFeature.kt", pkg_content)
        self.assertNotIn("## NEW UNTRACKED FILE app/src/main/kotlin/NewFeature.kt", pkg_content)
        self.assertNotIn("review-package-secret-123456", pkg_content)
        self.assertIn("api_key = [REDACTED]", pkg_content)

    def test_check_strings_deletion_parity_in_diff_scope(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        base_strings = self.repo / "app/src/main/res/values/strings.xml"
        loc_strings = self.repo / "app/src/main/res/values-ar/strings.xml"
        write(base_strings, '<resources><string name="app_name">App</string><string name="logout">Logout</string></resources>\n')
        write(loc_strings, '<resources><string name="app_name">تطبيق</string><string name="logout">خروج</string></resources>\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "initial strings")
        # Delete 'logout' from base only
        write(base_strings, '<resources><string name="app_name">App</string></resources>\n')
        script = self.repo / ".agents/scripts/check_strings.py"
        proc = subprocess.run([sys.executable, str(script)], cwd=self.repo, capture_output=True, text=True, check=False)
        self.assertEqual(1, proc.returncode, "diff-scoped should catch deleted key missing in base vs ar")
        self.assertIn("logout", proc.stdout)
        # Now delete 'logout' from ar as well
        write(loc_strings, '<resources><string name="app_name">تطبيق</string></resources>\n')
        proc2 = subprocess.run([sys.executable, str(script)], cwd=self.repo, capture_output=True, text=True, check=False)
        self.assertEqual(0, proc2.returncode, proc2.stdout + proc2.stderr)

    def test_workflow_deliver_lifecycle(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "test-deliver-lifecycle"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Test delivery lifecycle", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        with self.assertRaises(ValidationError):
            deliver_task(Namespace(**common))

        write(self.repo / "app/src/main/kotlin/Deliv.kt", "package com.fixture\nclass Deliv\n")
        current = prepare_verification(Namespace(**common))
        with self.assertRaises(ValidationError):
            deliver_task(Namespace(**common))

        policy = json.loads(Path(current["policy"]).read_text(encoding="utf-8"))
        store = EvidenceStore(state_root(self.repo))
        evidence_common = dict(
            snapshot=current["delivery_snapshot_sha256"], run_id=current["run_id"],
            harness_version=HARNESS_VERSION, change_set=current["change_set_sha256"], status="PASS",
        )
        store.write(**evidence_common, name="unit_tests", producer="run_tests_gate", evidence={"executed": 1})
        store.write(**evidence_common, name="preflight", producer="preflight_check", evidence={})
        store.write(**evidence_common, name="assemble", producer="run_gradle_task", evidence={})
        store.write(**evidence_common, name="reviews", producer="review_orchestrator", evidence={"reviewers": policy.get("reviewers") or [], "is_truncated": False, "blocking_findings": []})
        complete(Namespace(**common))

        # DELIVERY-CLEAN-001: deliver_task requires clean tree unless explicitly allowed
        with self.assertRaises(ValidationError):
            deliver_task(Namespace(**common))

        run_git(self.repo, "add", "app/src/main/kotlin/Deliv.kt")
        run_git(self.repo, "commit", "-m", "deliver commit")

        res = deliver_task(Namespace(**common))
        self.assertEqual("DELIVERED", res["status"])
        self.assertIn("delivered_at", res)

        active_task = self.repo / ".agents/state/active-task.json"
        self.assertFalse(active_task.exists())

    def test_workflow_draft_collision_barrier_and_auto_delivery(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task1 = "task-one"
        common1 = {"repo": str(self.repo), "task_id": task1}
        draft(Namespace(
            **common1, outcome="Task 1", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common1, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common1))

        write(self.repo / "app/src/main/kotlin/DirtyFile.kt", "package com.fixture\nclass DirtyFile\n")

        task_temp = "task-temp"
        common_temp = {"repo": str(self.repo), "task_id": task_temp}
        with self.assertRaises(ValidationError) as ctx1:
            draft(Namespace(
                **common_temp, outcome="Task Temp", expected_surfaces="BUSINESS_LOGIC",
                expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
                risks="", rollback="Restore", external_write=[], force=False,
            ))
        self.assertIn("implementing", str(ctx1.exception).lower())

        current1 = prepare_verification(Namespace(**common1))
        policy1 = json.loads(Path(current1["policy"]).read_text(encoding="utf-8"))
        store = EvidenceStore(state_root(self.repo))
        evidence_common = dict(
            snapshot=current1["delivery_snapshot_sha256"], run_id=current1["run_id"],
            harness_version=HARNESS_VERSION, change_set=current1["change_set_sha256"], status="PASS",
        )
        store.write(**evidence_common, name="unit_tests", producer="run_tests_gate", evidence={"executed": 1})
        store.write(**evidence_common, name="preflight", producer="preflight_check", evidence={})
        store.write(**evidence_common, name="assemble", producer="run_gradle_task", evidence={})
        store.write(**evidence_common, name="reviews", producer="review_orchestrator", evidence={"reviewers": policy1.get("reviewers") or [], "is_truncated": False, "blocking_findings": []})
        complete(Namespace(**common1))

        with self.assertRaises(ValidationError) as ctx2:
            draft(Namespace(
                **common_temp, outcome="Task Temp", expected_surfaces="BUSINESS_LOGIC",
                expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
                risks="", rollback="Restore", external_write=[], force=False,
            ))
        # A broad legacy plan cannot prove disjoint ownership while another task is live.
        self.assertIn("ACTIVE_TASK_CONFLICT", str(ctx2.exception))

        with self.assertRaises(ValidationError) as ctx_forced:
            draft(Namespace(
                **common_temp, outcome="Task Temp Forced", expected_surfaces="BUSINESS_LOGIC",
                expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
                risks="", rollback="Restore", external_write=[], force=True,
            ))
        self.assertIn("ACTIVE_TASK_CONFLICT", str(ctx_forced.exception))

        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "commit task 1 files")

        task2 = "task-two"
        common2 = {"repo": str(self.repo), "task_id": task2}
        draft(Namespace(
            **common2, outcome="Task 2", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))

        task1_plan = read_json(task_dir(self.repo, task1) / "plan.json")
        self.assertEqual("DELIVERED", task1_plan["status"])

    def test_device_gating_blocks_implementing_and_enforces_prerequisites(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "test-device-gate"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Device test gate", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))

        allowed, reason = command_allowed(self.repo, "python .agents/scripts/run_device.py install-start")
        self.assertFalse(allowed)
        self.assertIn("device operation", reason.lower())

        proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/run_device.py"), "install-start"],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("implementing", (proc.stderr + proc.stdout).lower())

        write(self.repo / "app/src/main/kotlin/DevGate.kt", "package com.fixture\nclass DevGate\n")
        prepare_verification(Namespace(**common))

        proc2 = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/run_device.py"), "install-start"],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(0, proc2.returncode)
        self.assertIn("preflight", (proc2.stderr + proc2.stdout).lower())

    def test_developer_review_override(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)

        task_id = "test-override-allowed"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Logic change", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/Logic.kt", "package com.fixture\nclass Logic\n")
        current = prepare_verification(Namespace(**common))

        proc = subprocess.run(
            [
                sys.executable, str(self.repo / ".agents/scripts/record_review.py"),
                "--task", task_id,
                "--override-reviews",
                "--proof-reference", "Developer approved override in chat",
                "--source", "conversation",
            ],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertEqual(0, proc.returncode, proc.stderr + proc.stdout)
        self.assertIn("DEVELOPER_OVERRIDE", proc.stdout)

        store = EvidenceStore(state_root(self.repo))
        review_record = store.read(current["delivery_snapshot_sha256"], current["run_id"], "reviews")
        self.assertEqual("PASS", review_record["status"])
        self.assertTrue(review_record["evidence"].get("developer_override"))

        evidence_common = dict(
            snapshot=current["delivery_snapshot_sha256"], run_id=current["run_id"],
            harness_version=HARNESS_VERSION, change_set=current["change_set_sha256"], status="PASS",
        )
        store.write(**evidence_common, name="unit_tests", producer="run_tests_gate", evidence={"executed": 1})
        store.write(**evidence_common, name="preflight", producer="preflight_check", evidence={})
        store.write(**evidence_common, name="assemble", producer="run_gradle_task", evidence={})
        ready = complete(Namespace(**common))
        self.assertEqual("READY_FOR_DELIVERY", ready["status"])

        run_git(self.repo, "add", "app/src/main/kotlin/Logic.kt")
        run_git(self.repo, "commit", "-m", "commit logic for test-override-allowed")

        task_id_sec = "test-override-forbidden"
        common_sec = {"repo": str(self.repo), "task_id": task_id_sec}
        draft(Namespace(
            **common_sec, outcome="Security change", expected_surfaces="SECURITY,BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Security tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=True,
        ))
        record_approval(Namespace(
            **common_sec, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common_sec))
        write(self.repo / "app/src/main/kotlin/Sec.kt", "package com.fixture\nimport javax.net.ssl.HostnameVerifier\nclass Sec {\n    val v: HostnameVerifier? = null\n}\n")
        prepare_verification(Namespace(**common_sec))

        proc_sec = subprocess.run(
            [
                sys.executable, str(self.repo / ".agents/scripts/record_review.py"),
                "--task", task_id_sec,
                "--override-reviews",
                "--proof-reference", "Developer approved override in chat",
            ],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(0, proc_sec.returncode)
        self.assertIn("strictly forbidden", (proc_sec.stderr + proc_sec.stdout).lower())

    def test_review_override_forbidden_on_high_severity(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)

        task_id = "test-override-high-forbidden"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Room change", expected_surfaces="ROOM_SCHEMA,BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",

            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/Db.kt", "package com.fixture\nimport androidx.room.Database\n@Database(version = 1, entities = [])\nabstract class AppDb\n")
        current = prepare_verification(Namespace(**common))

        proc = subprocess.run(
            [
                sys.executable, str(self.repo / ".agents/scripts/record_review.py"),
                "--task", task_id,
                "--override-reviews",
                "--proof-reference", "Developer approved override in chat",
                "--source", "conversation",
            ],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("strictly forbidden for high severity", (proc.stderr + proc.stdout).lower())

    def test_device_prereq_blocks_stale_mutable_gate(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)

        task_id = "test-device-prereq-stale"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="UI change", expected_surfaces="COMPOSE_UI,BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/Screen.kt", "package com.fixture\nimport androidx.compose.runtime.Composable\n@Composable fun Screen() {}\n")
        current = prepare_verification(Namespace(**common))

        state = self.repo / ".agents/state"
        write(state / "gates/unit_tests.json", json.dumps({"status": "PASS", "head_sha": "stale-fake-head"}))

        from run_device import _check_device_prerequisites
        import argparse
        args = argparse.Namespace(action="install", force=False)
        with mock.patch("run_device.REPO", self.repo):
            code = _check_device_prerequisites(args)
            self.assertEqual(30, code)

    def test_device_prereq_blocks_tampered_rehashed_policy(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)

        task_id = "test-device-prereq-rehash"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Logic change", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/Logic.kt", "package com.fixture\nclass Logic { fun exec() = 42 }\n")
        current = prepare_verification(Namespace(**common))

        policy_file = Path(current["policy"])
        policy_data = json.loads(policy_file.read_text(encoding="utf-8"))
        self.assertIn("unit_tests", policy_data.get("gates", []))
        policy_data["gates"] = [g for g in policy_data["gates"] if g != "unit_tests"]

        clean_policy = {k: v for k, v in policy_data.items() if k != "policy_sha256"}
        from _vnext_common import canonical_sha256
        policy_data["policy_sha256"] = canonical_sha256(clean_policy)
        policy_file.write_text(json.dumps(policy_data, indent=2), encoding="utf-8")

        from run_device import _check_device_prerequisites
        import argparse
        args = argparse.Namespace(action="install", force=False)
        with mock.patch("run_device.REPO", self.repo):
            code = _check_device_prerequisites(args)
            self.assertEqual(30, code)

    def test_finding_validation_lifecycle_and_invariants(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
            "review_profile": "standard",
        }))
        install(self.repo, KIT)

        task_id = "test-finding-val-task"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Refactor", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", external_write=[], force=False,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/Worker.kt", "package com.fixture\nclass Worker {}\n")
        with mock.patch.dict(os.environ, {"HARNESS_REVIEW_PROFILE": "standard"}):
            current = prepare_verification(Namespace(**common))

        from workflow import record_finding_validation
        with self.assertRaises(ValidationError) as ctx:
            record_finding_validation(Namespace(**common, finding_id="F-1", status="BOGUS_STATUS", reason="test", evidence_reference=""))
        self.assertIn("invalid finding status", str(ctx.exception))

        with self.assertRaises(ValidationError) as ctx:
            record_finding_validation(Namespace(**common, finding_id="F-1", status="FALSE_POSITIVE", reason="", evidence_reference=""))
        self.assertIn("requires a non-empty technical reason", str(ctx.exception))

        res = record_finding_validation(Namespace(
            **common, finding_id="SEC-1", status="FALSE_POSITIVE",
            reason="Token only held transiently in request header",
            evidence_reference="Worker.kt:2",
        ))
        self.assertEqual(1, len(res["validations"]))
        self.assertEqual("FALSE_POSITIVE", res["validations"][0]["status"])

        res2 = record_finding_validation(Namespace(
            **common, finding_id="BUG-1", status="CONFIRMED",
            reason="Missing null check",
            evidence_reference="Worker.kt:3",
        ))
        self.assertEqual(2, len(res2["validations"]))

        from review_package import build_package
        pkg_path, meta = build_package(self.repo, task_id)
        pkg_text = pkg_path.read_text(encoding="utf-8")
        self.assertIn("## LEAD AGENT FINDING VALIDATIONS", pkg_text)
        self.assertIn("SEC-1", pkg_text)
        self.assertIn("FALSE_POSITIVE", pkg_text)

        from record_review import ingest, verdict_to_report
        run_id = current["run_id"]
        stage_dir = self.repo / f".agents/tasks/{task_id}/staged-reviews/{run_id}"
        stage_dir.mkdir(parents=True, exist_ok=True)
        rep = verdict_to_report(self.repo, task_id, "bug-test-reviewer-agent", "FINDINGS", message="Critical bug", severity="HIGH", evidence_pkg=meta["package_sha256"][:12])
        rep_file = stage_dir / "bug-test-reviewer-agent.json"
        rep_file.write_text(json.dumps(rep), encoding="utf-8")
        rep_reg = verdict_to_report(self.repo, task_id, "arch-regression-reviewer-agent", "PASS", evidence_pkg=meta["package_sha256"][:12])
        rep_reg_file = stage_dir / "arch-regression-reviewer-agent.json"
        rep_reg_file.write_text(json.dumps(rep_reg), encoding="utf-8")

        ev_path = ingest(self.repo, task_id, [rep_file, rep_reg_file])
        ev_data = read_json(ev_path)
        self.assertEqual("FAIL", ev_data["status"])
        self.assertEqual(1, len(ev_data["evidence"]["blocking_findings"]))
        self.assertEqual(2, len(ev_data["evidence"]["finding_validations"]))

    def test_classifier_detects_sensitive_outer_class_long_function(self) -> None:
        class_lines = ["package com.fixture", "import com.android.billingclient.api.BillingClient", "@BillingClient", "class PaymentHandler {"]
        for i in range(60):
            class_lines.append(f"    val dummy{i} = {i}")
        class_lines.append("    fun updateState(status: Int) {")
        class_lines.append("        val x = status + 1")
        class_lines.append("    }")
        class_lines.append("}")
        file_path = self.repo / "app/src/main/kotlin/PaymentHandler.kt"
        write(file_path, "\n".join(class_lines) + "\n")
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "add payment handler")

        mod_lines = list(class_lines)
        mod_lines[-3] = "        val x = status + 999"
        write(file_path, "\n".join(mod_lines) + "\n")

        classification = classify(self.repo)
        self.assertIn("BILLING", classification.get("surfaces", []))

    def test_classifier_does_not_propagate_unchanged_sensitive_imports(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/BillingManager.kt",
            "package com.fixture\nclass BillingManager { fun purchase() = Unit }\n",
        )
        target = self.repo / "app/src/main/kotlin/CampaignViewModel.kt"
        write(
            target,
            "package com.fixture\n"
            "import com.fixture.BillingManager\n"
            "class CampaignViewModel(private val billingManager: BillingManager) {\n"
            "    val campaignName = \"old\"\n"
            "}\n",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "sensitive dependency baseline")
        write(
            target,
            "package com.fixture\n"
            "import com.fixture.BillingManager\n"
            "class CampaignViewModel(private val billingManager: BillingManager) {\n"
            "    val campaignName = \"new\"\n"
            "}\n",
        )
        classification = classify(self.repo)
        self.assertNotIn("BILLING", classification.get("surfaces", []))

    def test_classifier_propagates_sensitive_dependency_when_changed_reference_uses_it(self) -> None:
        write(
            self.repo / "app/src/main/kotlin/BillingManager.kt",
            "package com.fixture\nclass BillingManager { fun purchase() = Unit }\n",
        )
        target = self.repo / "app/src/main/kotlin/CampaignViewModel.kt"
        write(
            target,
            "package com.fixture\n"
            "class CampaignViewModel {\n"
            "    fun refresh() = Unit\n"
            "}\n",
        )
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "non-sensitive baseline")
        write(
            target,
            "package com.fixture\n"
            "class CampaignViewModel(private val billingManager: BillingManager) {\n"
            "    fun refresh() = billingManager.purchase()\n"
            "}\n",
        )
        classification = classify(self.repo)
        self.assertIn("BILLING", classification.get("surfaces", []))

    def test_classifier_deterministic_paths(self) -> None:
        write(self.repo / "app/src/main/res/xml/network_security_config.xml", "<network-security-config />\n")
        write(self.repo / "app/proguard-rules.pro", "-keep class com.fixture.** { *; }\n")
        write(self.repo / "app/baseline-prof.txt", "HSPLcom/fixture/MainActivity;-><init>()V\n")
        c = classify(self.repo)
        self.assertIn("SECURITY", c.get("surfaces", []))
        self.assertIn("BUILD_CONFIG", c.get("surfaces", []))

    def test_check_strings_fails_on_missing_locale_file(self) -> None:
        write(self.repo / "app/src/main/res/values/strings.xml", '<resources><string name="app_name">App</string></resources>\n')
        write(self.repo / "app/src/main/res/values-ar/strings.xml", '<resources><string name="app_name">تطبيق</string></resources>\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "strings baseline")

        write(self.repo / "app/src/main/res/values/plurals.xml", '<resources><plurals name="items"><item quantity="one">1 item</item></plurals></resources>\n')

        import check_strings
        pairs = check_strings.discover_locale_pairs(res_dirs=[self.repo / "app/src/main/res"], repo=self.repo)
        self.assertTrue(any(p[0].name == "plurals.xml" and p[2] == "ar" for p in pairs))
        err_code = check_strings.main([], repo=self.repo)
        self.assertNotEqual(0, err_code)

    def test_check_strings_catches_deleted_locale_file(self) -> None:
        write(self.repo / "app/src/main/res/values/strings.xml", '<resources><string name="title">Title</string></resources>\n')
        write(self.repo / "app/src/main/res/values-ar/strings.xml", '<resources><string name="title">عنوان</string></resources>\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "baseline")

        (self.repo / "app/src/main/res/values-ar/strings.xml").unlink()

        import check_strings
        err_code = check_strings.main([], repo=self.repo)
        self.assertNotEqual(0, err_code)

    def test_check_strings_ignores_versioned_locale_overlay_for_full_parity(self) -> None:
        write(
            self.repo / "app/src/main/res/values/strings.xml",
            '<resources><string name="title">Title</string><string name="new_key">New</string></resources>\n',
        )
        write(
            self.repo / "app/src/main/res/values-ar/strings.xml",
            '<resources><string name="title">عنوان</string><string name="new_key">جديد</string></resources>\n',
        )
        write(
            self.repo / "app/src/main/res/values-ar-v35/colors.xml",
            '<resources><color name="accent">#000000</color></resources>\n',
        )
        import check_strings
        pairs = check_strings.discover_locale_pairs(
            res_dirs=[self.repo / "app/src/main/res"], repo=self.repo,
        )
        self.assertTrue(any(tag == "ar" for _, _, tag in pairs))
        self.assertFalse(any(tag == "ar-v35" for _, _, tag in pairs))


    def test_room_guard_detects_deleted_entity(self) -> None:
        write(self.repo / "app/src/main/kotlin/AppDatabase.kt", 'package com.fixture\nimport androidx.room.Database\n@Database(version = 1, entities = [OldItem::class])\nabstract class AppDatabase\n')
        write(self.repo / "app/src/main/kotlin/OldItem.kt", 'package com.fixture\nimport androidx.room.Entity\n@Entity\ndata class OldItem(val id: Int)\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "room baseline")

        (self.repo / "app/src/main/kotlin/OldItem.kt").unlink()

        from room_guard import check_room_working_tree
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertFalse(passed)
        self.assertIn("entity schema changed but version stayed 1", msg)

    def test_room_guard_detects_arbitrary_migration_variable_in_external_file(self) -> None:
        write(self.repo / "app/src/main/kotlin/AppDatabase.kt", 'package com.fixture\nimport androidx.room.Database\n@Database(version = 1, entities = [Item::class])\nabstract class AppDatabase\n')
        write(self.repo / "app/src/main/kotlin/Item.kt", 'package com.fixture\nimport androidx.room.Entity\n@Entity\ndata class Item(val id: Int)\n')
        run_git(self.repo, "add", ".")
        run_git(self.repo, "commit", "-qm", "room v1")

        write(self.repo / "app/src/main/kotlin/AppDatabase.kt", 'package com.fixture\nimport androidx.room.Database\n@Database(version = 2, entities = [Item::class])\nabstract class AppDatabase\n')
        write(self.repo / "app/src/main/kotlin/Migrations.kt", 'package com.fixture\nimport androidx.room.migration.Migration\nval customUsersMigration = object : Migration(1, 2) {}\n')

        from room_guard import check_room_working_tree
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertFalse(passed)
        self.assertIn("customUsersMigration", msg)

        write(self.repo / "app/src/main/kotlin/DatabaseModule.kt", 'package com.fixture\nfun provideDb(builder: Any) {\n    builder.addMigrations(customUsersMigration)\n}\n')
        passed, msg = check_room_working_tree(repo=self.repo)
        self.assertTrue(passed, msg)


    def test_fragment_and_adapter_classified_as_xml_ui(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        # Fragment file
        write(self.repo / "app/src/main/kotlin/EventsFragment.kt", (
            "package com.fixture\n"
            "import androidx.fragment.app.Fragment\n"
            "class EventsFragment : Fragment() {\n"
            "    fun setup() {}\n"
            "}\n"
        ))
        classification = classify(self.repo)
        self.assertIn("XML_UI", classification["surfaces"])
        policy = decide(classification, self.repo / ".agents/skills", project_kind="application")
        self.assertTrue(policy["device_required"])
        self.assertIn("device", policy["gates"])

        # Adapter file
        write(self.repo / "app/src/main/kotlin/EventsAdapter.kt", (
            "package com.fixture\n"
            "import androidx.recyclerview.widget.RecyclerView\n"
            "class EventsAdapter : RecyclerView.Adapter<RecyclerView.ViewHolder>() {\n"
            "    override fun getItemCount(): Int = 0\n"
            "}\n"
        ))
        classification2 = classify(self.repo)
        self.assertIn("XML_UI", classification2["surfaces"])

    def test_verification_recipes_covers_all_surfaces_and_fallback(self) -> None:
        from _verification_recipes import get_verification_recipes
        # Check device surfaces
        for surface in ("COMPOSE_UI", "XML_UI", "NAVIGATION", "ROOM_SCHEMA", "MANIFEST_PERMISSION", "FOREGROUND_SERVICE", "DEVICE_API"):
            recipes = get_verification_recipes([surface])
            self.assertTrue(len(recipes) > 0, f"Expected recipes for {surface}")
            self.assertEqual(surface, recipes[0]["surface"])
            self.assertTrue(len(recipes[0]["steps"]) >= 3)
        # Check pure logic recipe (Section 77)
        self.assertEqual("BUSINESS_LOGIC", get_verification_recipes(["BUSINESS_LOGIC"])[0]["surface"])
        # Check fallback for empty surfaces when fallback=True
        fallback = get_verification_recipes([], fallback=True)
        self.assertTrue(len(fallback) > 0)
        self.assertEqual("APPLICATION", fallback[0]["surface"])

    def test_record_review_verdict_requires_evidence_pkg(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "test-verdict-req-pkg"
        common = {"repo": str(self.repo), "task_id": task_id}
        draft(Namespace(
            **common, outcome="Test review CLI pkg req", expected_surfaces="BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", force=True,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/Logic.kt", "internal class SimpleLogic\n")
        current = prepare_verification(Namespace(**common))
        package, _ = build_package(self.repo, task_id)
        # Omission of --evidence-pkg must fail
        proc = subprocess.run(
            [sys.executable, str(self.repo / ".agents/scripts/record_review.py"), "--task", task_id, "--reviewer", "bug-test-reviewer-agent", "--verdict", "PASS"],
            cwd=self.repo, capture_output=True, text=True, check=False,
        )
        self.assertNotEqual(0, proc.returncode)
        self.assertIn("requires non-empty --evidence-pkg", proc.stderr + proc.stdout)

    def test_final_verifier_rejects_lead_agent_recorded_verdict_on_high_severity(self) -> None:
        write(self.repo / ".harness-setup/answers.json", json.dumps({
            "product": "Fixture", "application_id": "com.example.fixture",
            "launcher": "com.example.fixture/.MainActivity", "assemble": ":app:assembleDebug",
            "unit_test_task": ":app:testDebugUnitTest", "apk_path": "app/build/outputs/apk/debug/app-debug.apk",
            "tools": ["generic"], "pm_provider": "none", "zoho_mcp": "disable", "backup": True,
        }))
        install(self.repo, KIT)
        task_id = "test-high-self-review-reject"
        common = {"repo": str(self.repo), "task_id": task_id}
        # ROOM_SCHEMA is HIGH severity
        draft(Namespace(
            **common, outcome="Room schema change", expected_surfaces="ROOM_SCHEMA,BUSINESS_LOGIC",
            expected_modules="app", test_strategy="Unit tests", device_strategy="Policy selected",
            risks="", rollback="Restore", force=True,
        ))
        record_approval(Namespace(
            **common, source="conversation", proof_reference="chat-approved",
            enforcement_tier="RULE_ENFORCED",
        ))
        begin_task(Namespace(**common))
        write(self.repo / "app/src/main/kotlin/DbEntity.kt", "package com.fixture\nimport androidx.room.Entity\n@Entity\ndata class DbEntity(val id: Int)\n")
        current = prepare_verification(Namespace(**common))
        package, _ = build_package(self.repo, task_id)
        pkg_sha = sha256_file(package)
        policy = read_json(Path(current["policy"]))
        self.assertEqual("HIGH", policy["severity"])
        # Record review using --verdict is rejected immediately by record_review.py on HIGH severity
        for rev in policy["reviewers"]:
            proc = subprocess.run(
                [sys.executable, str(self.repo / ".agents/scripts/record_review.py"), "--task", task_id, "--reviewer", rev, "--verdict", "PASS", "--evidence-pkg", pkg_sha[:12]],
                cwd=self.repo, capture_output=True, text=True, check=False,
            )
            self.assertEqual(1, proc.returncode, proc.stderr + proc.stdout)
            self.assertIn("strictly prohibited", proc.stderr)

        store = EvidenceStore(state_root(self.repo))
        harness_ver = (self.repo / ".agents/VERSION").read_text(encoding="utf-8").strip()
        store.write(
            snapshot=current["delivery_snapshot_sha256"],
            run_id=current["run_id"],
            name="reviews",
            producer="review_orchestrator",
            harness_version=harness_ver,
            change_set=current["change_set_sha256"],
            status="PASS",
            evidence={
                "package_sha256": pkg_sha,
                "reviewers": policy["reviewers"],
                "reports": [
                    {"reviewer": rev, "verdict": "PASS", "provenance": "lead_agent_recorded_verdict"}
                    for rev in policy["reviewers"]
                ],
                "findings": [],
                "blocking_findings": [],
            },
        )

        from final_verifier import verify
        result = verify(
            self.repo,
            plan_path=self.repo / f".agents/state/tasks/{task_id}/plan.json",
            policy_path=Path(current["policy"]),
            manifest_path=Path(current["manifest"]),
            state_root=state_root(self.repo),
            run_id=current["run_id"],
        )
        self.assertEqual("BLOCKED", result["status"])
        self.assertTrue(any("self-certified by lead agent" in b for b in result["blocked_by"]), result["blocked_by"])

    def test_project_context_extraction(self) -> None:
        from project_context import extract_project_facts, render_project_context
        write(self.repo / "app/build.gradle.kts", 'plugins { id("com.google.dagger.hilt.android") }\ndependencies { implementation("androidx.room:room-runtime:2.6.1") }\n')
        write(self.repo / "app/src/main/kotlin/AppDatabase.kt", 'package com.fixture\nimport androidx.room.Database\nimport androidx.room.RoomDatabase\n@Database(entities = [User::class], version = 2)\nabstract class AppDatabase : RoomDatabase()\n')
        write(self.repo / "app/src/main/kotlin/UserDao.kt", 'package com.fixture\nimport androidx.room.Dao\n@Dao\ninterface UserDao\n')
        write(self.repo / "app/src/main/kotlin/BaseViewModel.kt", 'package com.fixture\nimport androidx.lifecycle.ViewModel\nabstract class BaseViewModel<S, E> : ViewModel()\n')
        write(self.repo / "app/src/main/kotlin/Theme.kt", 'package com.fixture.ui\nimport androidx.compose.runtime.Composable\n@Composable fun AppTheme() {}\n')
        write(self.repo / "app/src/main/kotlin/Network.kt", 'package com.fixture.net\nimport retrofit2.Retrofit\ninterface ApiService\n')

        facts_payload = extract_project_facts(self.repo)
        facts = facts_payload["facts"]
        self.assertEqual("hilt", facts["di"]["framework"])
        self.assertEqual("RESOLVED", facts["view_models"]["resolution"])
        self.assertEqual("BaseViewModel", facts["view_models"]["primary"]["symbol"])
        self.assertEqual("<S, E>", facts["view_models"]["primary"]["generics"])
        self.assertEqual(1, len(facts["persistence"]["room_databases"]))
        self.assertEqual("AppDatabase", facts["persistence"]["room_databases"][0]["symbol"])
        self.assertEqual(2, facts["persistence"]["room_databases"][0]["version"])
        self.assertEqual(1, len(facts["ui"]["themes"]))
        self.assertEqual("AppTheme", facts["ui"]["themes"][0]["symbol"])
        self.assertTrue(facts["capabilities"]["networking"]["detected"])

        views = render_project_context(facts_payload)
        self.assertIn("HILT", views["architecture.md"])
        self.assertIn("BaseViewModel", views["architecture.md"])
        self.assertIn("AppDatabase", views["persistence.md"])
        self.assertIn("AppTheme", views["ui.md"])
        self.assertIn("Networking", views["conventions.md"])

    def test_unresolved_base_viewmodels(self) -> None:
        from project_context import extract_project_facts
        write(self.repo / "app/src/main/kotlin/FirstVM.kt", 'package com.fixture\nimport androidx.lifecycle.ViewModel\nabstract class FirstVM : ViewModel()\n')
        write(self.repo / "app/src/main/kotlin/SecondVM.kt", 'package com.fixture\nimport androidx.lifecycle.ViewModel\nabstract class SecondVM : ViewModel()\n')
        facts = extract_project_facts(self.repo)["facts"]
        self.assertEqual("UNRESOLVED", facts["view_models"]["resolution"])
        self.assertIsNone(facts["view_models"]["primary"])
        self.assertEqual(2, len(facts["view_models"]["candidates"]))

    def test_database_less_project(self) -> None:
        from project_context import extract_project_facts, render_project_context
        facts_payload = extract_project_facts(self.repo)
        facts = facts_payload["facts"]
        self.assertEqual([], facts["persistence"]["room_databases"])
        views = render_project_context(facts_payload)
        self.assertIn("No Room `@Database` classes detected", views["persistence.md"])

    def test_preview_zero_mutations(self) -> None:
        from project_context import extract_project_facts
        write(self.repo / "app/src/main/kotlin/SomeClass.kt", "package com.fixture\nclass SomeClass\n")
        files_before = {p for p in self.repo.rglob("*") if ".git" not in p.parts}
        mtimes_before = {p: p.stat().st_mtime_ns for p in files_before if p.is_file()}

        extract_project_facts(self.repo, in_memory_graph=True)

        files_after = {p for p in self.repo.rglob("*") if ".git" not in p.parts}
        self.assertEqual(files_before, files_after)
        for p, mt in mtimes_before.items():
            self.assertEqual(mt, p.stat().st_mtime_ns)

    def test_fingerprint_stability(self) -> None:
        from project_context import extract_project_facts
        write(self.repo / "app/src/main/kotlin/BaseViewModel.kt", 'package com.fixture\nimport androidx.lifecycle.ViewModel\nabstract class BaseViewModel : ViewModel()\n')
        fp1 = extract_project_facts(self.repo)["context_fingerprint_sha256"]

        write(self.repo / "app/src/main/kotlin/Feature.kt", "package com.fixture\nfun compute() = 42\n")
        fp2 = extract_project_facts(self.repo)["context_fingerprint_sha256"]
        self.assertEqual(fp1, fp2)

        write(self.repo / "app/src/main/kotlin/Db.kt", 'package com.fixture\nimport androidx.room.Database\nimport androidx.room.RoomDatabase\n@Database(entities = [], version = 1)\nabstract class Db : RoomDatabase()\n')
        fp3 = extract_project_facts(self.repo)["context_fingerprint_sha256"]
        self.assertNotEqual(fp1, fp3)

    def test_mutation_barrier_project_notes(self) -> None:
        from pre_tool_safety import _safe_target
        safe, detail, _ = _safe_target(".agents/project-context/project-notes.md")
        self.assertFalse(safe)
        self.assertIn("developer-owned", detail)

        safe_override, detail_override, _ = _safe_target(".agents/project-context/legacy-overrides/test.md")
        self.assertFalse(safe_override)
        self.assertIn("developer-owned", detail_override)

    def test_corrective_patch_v1034_matrix(self) -> None:
        from doctor.engine import HarnessDoctor
        from mutation_guard import command_allowed
        from project_context import (
            extract_project_facts,
            render_project_context,
            write_project_context,
        )

        # 1. Canonical read-only commands allowed, generate/refresh mutation-controlled, internal script denied
        kit_cli = (KIT / "harness_cli.py").as_posix()
        self.assertTrue(command_allowed(self.repo, f'python "{kit_cli}" context preview')[0])
        self.assertTrue(command_allowed(self.repo, f'python "{kit_cli}" context status')[0])
        self.assertTrue(command_allowed(self.repo, "android-harness context preview")[0])
        self.assertTrue(command_allowed(self.repo, "android-harness context status")[0])
        self.assertTrue(command_allowed(self.repo, f'python "{kit_cli}" context note "Test note"')[0])
        self.assertTrue(command_allowed(self.repo, 'android-harness context note "Test note"')[0])

        self.assertFalse(command_allowed(self.repo, f'python "{kit_cli}" context generate')[0])
        self.assertFalse(command_allowed(self.repo, f'python "{kit_cli}" context refresh')[0])
        self.assertFalse(command_allowed(self.repo, "android-harness context generate")[0])
        self.assertFalse(command_allowed(self.repo, "android-harness context refresh")[0])
        self.assertFalse(command_allowed(self.repo, "python .agents/scripts/generate_project_context.py preview")[0])

        # 2. ViewModel resolution: multiple BaseViewModels => UNRESOLVED, primary = None (no name guessing)
        write(self.repo / "app/src/main/kotlin/BaseViewModel.kt", "package com.fixture\nimport androidx.lifecycle.ViewModel\nabstract class BaseViewModel : ViewModel()\n")
        write(self.repo / "app/src/main/kotlin/MVIViewModel.kt", "package com.fixture\nimport androidx.lifecycle.ViewModel\nabstract class MVIViewModel : ViewModel()\n")
        facts = extract_project_facts(self.repo)["facts"]
        self.assertEqual("UNRESOLVED", facts["view_models"]["resolution"])
        self.assertIsNone(facts["view_models"]["primary"])
        self.assertEqual(2, len(facts["view_models"]["candidates"]))

        # 3. >800 Kotlin files scan: files beyond 800 are scanned and indexed
        for i in range(850):
            write(self.repo / f"app/src/main/kotlin/pkg{i}/Stub{i}.kt", f"package com.fixture.pkg{i}\nclass Stub{i}\n")
        write(self.repo / "app/src/main/kotlin/pkg999/ZSpecialDao.kt", "package com.fixture.pkg999\nimport androidx.room.Dao\n@Dao\ninterface ZSpecialDao\n")
        facts_large = extract_project_facts(self.repo)["facts"]
        dao_symbols = [d["symbol"] for d in facts_large["persistence"]["room_daos"]]
        self.assertIn("ZSpecialDao", dao_symbols)

        # 4. Unknown UI framework: when no Compose and no XML layout evidence exists
        facts_clean = extract_project_facts(self.repo)["facts"]
        self.assertEqual("unknown", facts_clean["ui"]["framework"])
        views = render_project_context(facts_clean)
        self.assertIn("UI Paradigm**: UNKNOWN / no UI framework evidence detected", views["ui.md"])

        # 5. Doctor rendering consistency failure on tampered markdown view
        facts_payload = extract_project_facts(self.repo)
        write_project_context(self.repo, facts_payload)
        doc = HarnessDoctor(self.repo, run_selftest=False)
        doc.check_project_context()
        self.assertTrue(any(c.name == "Project Context Rendering Consistency" and c.status == "PASS" for c in doc.results))

        # Tamper with architecture.md
        arch_file = self.repo / ".agents" / "project-context" / "architecture.md"
        arch_file.write_text("# Tampered Content\n", encoding="utf-8")
        doc_tampered = HarnessDoctor(self.repo, run_selftest=False)
        doc_tampered.check_project_context()
        self.assertTrue(any(c.name == "Project Context Rendering Consistency" and c.status == "FAIL" for c in doc_tampered.results))

        # 6. write_project_context preserves existing project-notes.md
        notes_file = self.repo / ".agents" / "project-context" / "project-notes.md"
        notes_file.write_text("# Custom Developer Notes Preserved\n", encoding="utf-8")
        write_project_context(self.repo, facts_payload)
        self.assertEqual("# Custom Developer Notes Preserved\n", notes_file.read_text(encoding="utf-8"))


class HarnessExecutionBoundaryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.rules = (KIT / "agents" / "rules" / "harness-rules.md").read_text(encoding="utf-8")
        self.skill = (KIT / "agents" / "skills" / "android-harness" / "SKILL.md").read_text(encoding="utf-8")
        self.contract_path = KIT / "agents" / "skills" / "android-harness" / "references" / "command-contract.md"
        self.contract = self.contract_path.read_text(encoding="utf-8") if self.contract_path.is_file() else ""
        self.daily = (KIT / "agents" / "skills" / "android-harness" / "references" / "daily-scenarios.md").read_text(encoding="utf-8")
        self.quickstart = (KIT / "docs" / "quickstart.md").read_text(encoding="utf-8")

    def test_exec_boundary_001_authoritative_rule_present(self) -> None:
        """EXEC-BOUNDARY-001: Ensure authoritative instructions contain Harness Execution Boundary rule."""
        self.assertIn("HARNESS EXECUTION BOUNDARY", self.rules)
        self.assertIn(".agents/scripts/**` is an implementation detail", self.rules)
        self.assertIn("Do not inspect or recursively read harness Python implementation before executing a documented harness command", self.rules)
        self.assertIn("Use the documented public command contract and its output directly", self.rules)
        self.assertIn("Application source inspection remains unaffected", self.rules)

        self.assertIn("## Harness Execution Boundary", self.skill)
        self.assertIn(".agents/scripts/**` is an implementation detail", self.skill)
        self.assertIn("command-contract.md", self.skill)

    def test_exec_boundary_002_exceptions_documented(self) -> None:
        """EXEC-BOUNDARY-002: Ensure allowed exceptions are documented across rules, skill, and contract."""
        for text, name in [(self.rules, "harness-rules.md"), (self.skill, "SKILL.md"), (self.contract, "command-contract.md")]:
            self.assertTrue(
                "fails unexpectedly" in text or "command failure" in text or "fails unexpectedly" in text.lower(),
                f"Missing command failure exception in {name}",
            )
            self.assertTrue(
                "violates the documented contract" in text or "violates" in text,
                f"Missing contract violation exception in {name}",
            )
            self.assertTrue(
                "Doctor reports" in text or "corruption" in text or "inconsistency" in text,
                f"Missing Doctor inconsistency exception in {name}",
            )
            self.assertTrue(
                "developer explicitly asks" in text or "explicit" in text,
                f"Missing developer request exception in {name}",
            )

    def test_exec_boundary_003_public_command_contract_covers_workflow(self) -> None:
        """EXEC-BOUNDARY-003: Ensure public command contract covers the minimum normal workflow."""
        self.assertTrue(self.contract_path.is_file(), "command-contract.md must exist")
        self.assertGreater(len(self.contract), 500, "command-contract.md should be substantial")

        # Project discovery/graph
        self.assertIn("project_graph.py", self.contract)
        self.assertIn("--feature", self.contract)
        self.assertIn("--find", self.contract)

        # Classification & policy
        self.assertIn("harness.py policy --json", self.contract)

        # Workflow draft / approval / begin / prepare-verification / resume / complete / deliver / cancel
        for action in ("draft", "approve", "begin", "prepare-verification", "resume", "verify", "complete"):
            self.assertIn(f"harness.py task {action}", self.contract)

        # Preflight verification
        self.assertIn("preflight_check.py", self.contract)

        # Unit tests gate
        self.assertIn("run_tests_gate.py", self.contract)

        # Verification / review flow
        self.assertIn("record_review.py", self.contract)
        self.assertIn("review_package.py", self.contract)

        # Assemble & Device
        self.assertIn("run_device.py", self.contract)
        self.assertIn("run_gradle_task.py", self.contract)

        # Status / Doctor
        self.assertIn("doctor", self.contract)

        # Explicit instruction not to inspect implementation before execution
        self.assertIn("Do not inspect", self.contract)

    def test_exec_boundary_004_no_eager_script_inspection_directives(self) -> None:
        """EXEC-BOUNDARY-004: Ensure no normal-task instructions mandate pre-reading internal scripts before execution."""
        authoritative_docs = [
            (KIT / "agents" / "rules" / "harness-rules.md", self.rules),
            (KIT / "agents" / "skills" / "android-harness" / "SKILL.md", self.skill),
            (KIT / "agents" / "skills" / "android-harness" / "references" / "daily-scenarios.md", self.daily),
            (KIT / "docs" / "quickstart.md", self.quickstart),
        ]
        forbidden_phrases = [
            "read workflow.py before",
            "inspect workflow.py before",
            "open workflow.py before",
            "read project_graph.py before",
            "inspect project_graph.py before",
            "inspect the script before running",
            "read the implementation before running",
            "understand how the helper works before running",
            "inspect harness source before running",
            "recursively explore .agents/scripts",
        ]
        for doc_path, content in authoritative_docs:
            content_lower = content.lower()
            for phrase in forbidden_phrases:
                self.assertNotIn(
                    phrase,
                    content_lower,
                    f"Forbidden eager script inspection directive '{phrase}' found in {doc_path.name}",
                )

    def test_exec_boundary_005_workflow_guidance_and_walkthrough_timing(self) -> None:
        """Ensure workflow errors give actionable commands and walkthrough requires completed device install."""
        import workflow
        message = workflow.build_budget_exhausted_remediation({"severity": "HIGH"}, 20, 1, 20)
        self.assertIn("REVIEW_BUDGET_EXHAUSTED", message)
        self.assertIn("task review-budget", message)
        self.assertIn("workflow.py draft --repo . --task-id", workflow.__doc__)

        self.assertIn("Device verification & mobile walkthrough timing", self.rules)
        self.assertIn("run_device.py install-start", self.rules)
        self.assertIn("exit code 0", self.rules)


class VNextReviewAndDiscoveryResilienceTests(unittest.TestCase):
    """Tests for review parsing tolerance, JSONL harvesting, actionable BLOCKED errors, and command catalog."""

    def test_extract_evidence_and_verdict_tolerance(self) -> None:
        from record_review import _extract_evidence_and_verdict
        pkg = "4f27663ba9eb"

        # 1. Natural language prose with PASS and cites=0 -> PASS
        text1 = "PASS\nNo ANR risks or main thread blocking.\nEVIDENCE pkg=4f27663ba9eb cites=0"
        verdict, cites, pkg_out = _extract_evidence_and_verdict("security-perf-reviewer-agent", text1, pkg)
        self.assertEqual(verdict, "PASS")
        self.assertEqual(cites, 0)
        self.assertEqual(pkg_out, pkg)

        # 2. Token PASS with colon in EVIDENCE -> PASS
        text2 = "BUG_PASS\nAll checks clean.\nEVIDENCE: pkg=4f27663ba9eb cites=0"
        verdict, cites, pkg_out = _extract_evidence_and_verdict("bug-test-reviewer-agent", text2, pkg)
        self.assertEqual(verdict, "PASS")
        self.assertEqual(cites, 0)
        self.assertEqual(pkg_out, pkg)

        # 3. Explicit FAIL with findings -> FINDINGS
        text3 = "VERDICT: FAIL\nFound SQL injection vulnerability.\nEVIDENCE pkg=4f27663ba9eb cites=1"
        verdict, cites, pkg_out = _extract_evidence_and_verdict("security-perf-reviewer-agent", text3, pkg)
        self.assertEqual(verdict, "FINDINGS")
        self.assertEqual(cites, 1)

    def test_extract_transcript_response_jsonl(self) -> None:
        from record_review import _extract_transcript_response
        with tempfile.TemporaryDirectory() as td:
            t_path = Path(td) / "transcript.jsonl"
            lines = [
                json.dumps({"step_index": 0, "source": "USER_EXPLICIT", "type": "USER_INPUT", "content": "Review this"}),
                json.dumps({"step_index": 1, "source": "MODEL", "type": "PLANNER_RESPONSE", "content": "PASS\nEVIDENCE pkg=4f27663ba9eb cites=0"}),
            ]
            t_path.write_text("\n".join(lines), encoding="utf-8")
            content = _extract_transcript_response(t_path)
            self.assertIn("PASS", content)
            self.assertIn("EVIDENCE pkg=4f27663ba9eb cites=0", content)

    def test_mutation_guard_actionable_blocked_error(self) -> None:
        from mutation_guard import command_allowed
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td)
            plan_file = repo / ".agents" / "state" / "active-task.json"
            plan_file.parent.mkdir(parents=True, exist_ok=True)
            plan_data = {
                "plan_id": "plan-uuid-1234",
                "task_id": "test-task",
                "status": "BLOCKED",
                "blocked_reviewers": ["bug-test-reviewer-agent", "security-perf-reviewer-agent"],
            }
            plan_file.write_text(json.dumps({
                "task_id": "test-task",
                "plan_path": ".agents/state/tasks/test-task/plan.json",
            }), encoding="utf-8")
            task_dir = repo / ".agents" / "state" / "tasks" / "test-task"
            task_dir.mkdir(parents=True, exist_ok=True)
            (task_dir / "plan.json").write_text(json.dumps(plan_data), encoding="utf-8")

            allowed, reason = command_allowed(repo, "python .agents/scripts/run_gradle_task.py :app:assembleDebug")
            self.assertFalse(allowed)
            self.assertIn("Task test-task is BLOCKED", reason)
            self.assertIn("bug-test-reviewer-agent, security-perf-reviewer-agent", reason)
            self.assertIn("workflow.py resume --repo . --task-id test-task", reason)

    def test_preflight_alias_script_exists(self) -> None:
        script = KIT / "agents" / "scripts" / "preflight.py"
        self.assertTrue(script.is_file())
        content = script.read_text(encoding="utf-8")
        self.assertIn("import preflight_check", content)
        self.assertIn("preflight_check.main()", content)

    def test_harness_cli_pipeline_subcommands(self) -> None:
        parser = harness_cli.build_parser()
        # Test that subcommands are recognized
        for subcmd in ("preflight", "test", "assemble", "review", "device"):
            args = parser.parse_args([subcmd])
            self.assertEqual(args.command, subcmd)

    def test_rules_and_agent_docs_contain_command_catalog_and_anti_polling(self) -> None:
        files_to_check = [
            KIT / "agents" / "rules" / "harness-rules.md",
            KIT / "agents" / "tool-adapters" / "GEMINI.md.template",
            KIT / "agents" / "tool-adapters" / "AGENTS.md.template",
            KIT / "agents" / "skills" / "android-harness" / "references" / "command-contract.md",
        ]
        for f in files_to_check:
            self.assertTrue(f.is_file(), f"Missing file {f}")
            text = f.read_text(encoding="utf-8")
            self.assertIn("Canonical Command Catalog", text, f"Missing Canonical Command Catalog in {f.name}")
            self.assertTrue(
                "Zero-Polling" in text or "never poll" in text.lower(),
                f"Missing Zero-Polling rule in {f.name}",
            )

    def test_unauthorized_build_script_deletion_rejected(self) -> None:
        from fast_kt_lint import lint_build_script
        with tempfile.TemporaryDirectory(prefix="test_gradle_lint_") as td:
            build_file = Path(td) / "build.gradle"
            build_file.write_text(
                'apply plugin: "com.android.application"\n'
                'tasks.register("cleanScrapXml") {\n'
                '    doLast {\n'
                '        file("src/main/res/layout/temp.xml").delete()\n'
                '    }\n'
                '}\n',
                encoding="utf-8",
            )
            issues = lint_build_script(build_file)
            self.assertTrue(len(issues) > 0)
            self.assertEqual("UNAUTHORIZED_BUILD_SCRIPT_MUTATION", issues[0]["type"])

    def test_feature_cross_import_allowed_hubs_and_suppression(self) -> None:
        from fast_kt_lint import lint_file
        with tempfile.TemporaryDirectory(prefix="test_cross_import_") as td:
            feat_dir = Path(td) / "app" / "src" / "main" / "java" / "com" / "example" / "features" / "food"
            feat_dir.mkdir(parents=True)
            kt_file = feat_dir / "ScannerFragment.kt"
            kt_file.write_text(
                "package com.example.features.food\n\n"
                "import com.example.features.payment.PaymentActivity\n"
                "import com.example.features.main.HomeActivity\n"
                "import com.example.features.training.TrainingActivity\n"
                "import com.example.features.applicationOnboarding.OnBoardingActivity\n"
                "\n"
                "class ScannerFragment {\n"
                "    fun run() {}\n"
                "}\n",
                encoding="utf-8",
            )
            issues = lint_file(kt_file)
            cross_import_issues = [i for i in issues if i["type"] == "FEATURE_CROSS_IMPORT"]
            self.assertEqual(0, len(cross_import_issues))


class CleanInstallV2SpecificationTests(RepoCase):
    # -------------------------------------------------------------
    # 50. Wizard Tests
    # -------------------------------------------------------------
    def test_SETUP_V2_001_schema_version_is_2(self) -> None:
        from wizard.i18n import SCHEMA
        self.assertEqual(2, SCHEMA)

    def test_SETUP_V2_002_questions_payload_has_no_i3(self) -> None:
        import wizard.questions as wq
        qs = wq.questions_payload(self.repo, "en")
        q_ids = [q["id"] for q in qs]
        self.assertNotIn("i3", q_ids)

    def test_SETUP_V2_003_questions_payload_has_no_i15(self) -> None:
        import wizard.questions as wq
        qs = wq.questions_payload(self.repo, "en")
        q_ids = [q["id"] for q in qs]
        self.assertNotIn("i15", q_ids)

    def test_SETUP_V2_004_questions_payload_contains_no_review_model_policy(self) -> None:
        """REASON-INSTALL-001: questions payload has no review_model_policy"""
        import wizard.questions as wq
        qs = wq.questions_payload(self.repo, "en")
        q = next((q for q in qs if q["id"] == "review_model_policy"), None)
        self.assertIsNone(q)

    def test_SETUP_V2_005_questions_payload_omits_interactive_budget_and_merges_i22(self) -> None:
        """Interactive wizard omits review_call_budget (auto-default 20) and merges i10 into i22."""
        import wizard.questions as wq
        qs = wq.questions_payload(self.repo, "en")
        self.assertIsNone(next((q for q in qs if q["id"] == "review_call_budget"), None))
        self.assertIsNone(next((q for q in qs if q["id"] == "i10"), None))
        i22 = next(q for q in qs if q["id"] == "i22")
        self.assertEqual(["manual_only", "manual_auto", "disabled"], [opt["id"] for opt in i22["options"]])

    def test_SETUP_V2_006_normalized_answers_contain_no_allow_model_escalation(self) -> None:
        """REASON-INSTALL-003: normalized answers contain no allow_model_escalation"""
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertNotIn("allow_model_escalation", res)

    def test_SETUP_V2_007_review_call_budget_default_is_20(self) -> None:
        import wizard.questions as wq
        facts = {"repo": str(self.repo), "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize({"i0": "yes", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity"}, facts)
        self.assertEqual(20, res["model_call_budget"])
        self.assertEqual("none", res["pm_provider"])

    # -------------------------------------------------------------
    # 51. Schema Tests
    # -------------------------------------------------------------
    def test_SETUP_V2_008_raw_i3_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"i3": "never"})
        self.assertTrue(any("unknown question keys in answers payload: i3" in e for e in errors))

    def test_SETUP_V2_009_raw_i15_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"i15": "yes"})
        self.assertTrue(any("unknown question keys in answers payload: i15" in e for e in errors))

    def test_SETUP_V2_010_normalized_unit_tests_rejected(self) -> None:
        from wizard.schema import validate_answers_json
        errors = validate_answers_json({"schema": 2, "product": "P", "module": ":m", "unit_tests": "yes"})
        self.assertTrue(any("unknown normalized answers keys: unit_tests" in e for e in errors))

    def test_SETUP_V2_011_raw_review_model_policy_rejected_as_unknown(self) -> None:
        """REASON-CLEAN-004: installer asks no model escalation question and rejects it"""
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"review_model_policy": "inherit_only"})
        self.assertTrue(any("review_model_policy" in e for e in errors))

    def test_SETUP_V2_012_invalid_review_call_budget_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"review_call_budget": "50"})
        self.assertTrue(any("review_call_budget must be 12, 20, 30, or custom" in e for e in errors))

    def test_SETUP_V2_013_custom_budget_0_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"review_call_budget": "custom", "review_call_budget_text": "0"})
        self.assertTrue(any("between 12 and 100" in e for e in errors))

    def test_SETUP_V2_014_custom_budget_101_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"review_call_budget": "custom", "review_call_budget_text": "101"})
        self.assertTrue(any("between 12 and 100" in e for e in errors))

    def test_SETUP_V2_015_custom_budget_decimal_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"review_call_budget": "custom", "review_call_budget_text": "10.5"})
        self.assertTrue(any("whole number" in e for e in errors))

    def test_SETUP_V2_016_custom_budget_non_numeric_rejected(self) -> None:
        from wizard.schema import validate_raw_answers
        errors = validate_raw_answers({"review_call_budget": "custom", "review_call_budget_text": "ten"})
        self.assertTrue(any("whole number" in e for e in errors))

    # -------------------------------------------------------------
    # 52. Normalization Tests
    # -------------------------------------------------------------
    def test_SETUP_V2_017_git_policy_is_never(self) -> None:
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertEqual("never", res["git_policy"])

    def test_SETUP_V2_018_default_model_call_budget_is_20(self) -> None:
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertEqual(20, res["model_call_budget"])

    def test_SETUP_V2_019_default_normalized_answers_have_no_allow_model_escalation(self) -> None:
        """REASON-INSTALL-003: normalized answers contain no allow_model_escalation"""
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertNotIn("allow_model_escalation", res)

    def test_SETUP_V2_020_setup_answers_markdown_reviewer_lines(self) -> None:
        """SETUP_ANSWERS describes the selected host's actual review capability."""
        import wizard.questions as wq
        answers = {"model_call_budget": 10, "product": "TestApp"}
        wq.write_answers(self.repo, answers)
        md_file = self.repo / ".harness-setup" / "SETUP_ANSWERS.md"
        content = md_file.read_text(encoding="utf-8")
        self.assertIn("- Primary AI host: generic", content)
        self.assertIn("- Review protocol: V1 rule-enforced response ingestion", content)
        self.assertIn("- Reviewer model: host-managed; no guaranteed inheritance", content)
        self.assertIn("- Reviewer reasoning: host-capability-aware", content)
        self.assertIn("- Reviewer call safety cap: 10", content)
        self.assertNotIn("Reviewer model escalation", content)

    def test_SETUP_HOST_001_primary_host_and_protocol_matrix(self) -> None:
        import wizard.questions as wq
        from _installer_config import generate_product_py
        matrix = (
            (["antigravity"], "antigravity", True),
            (["gemini"], "gemini", False),
            (["generic"], "generic", False),
            (["antigravity", "generic"], "antigravity", True),
            ([], "generic", False),
        )
        for tools, primary, trusted in matrix:
            with self.subTest(tools=tools):
                answers = {"product": "TestApp", "tools": tools}
                wq.write_answers(self.repo, answers)
                text = (self.repo / ".harness-setup" / "SETUP_ANSWERS.md").read_text(encoding="utf-8")
                self.assertIn(f"- Primary AI host: {primary}", text)
                self.assertIn("trusted Antigravity Review V2" if trusted else "V1 rule-enforced response ingestion", text)
                product = generate_product_py(self.repo, answers).read_text(encoding="utf-8")
                self.assertIn(f"PRIMARY_AI_HOST = {primary!r}", product)

    def test_SETUP_V2_021_budget_30_maps_to_integer_30_and_below_12_is_refused(self) -> None:
        # Real app: a budget of 10 stopped a payment task after one finding (six reviewers per round).
        import wizard.questions as wq
        from wizard.schema import validate_raw_answers
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none", "review_call_budget": "30"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        self.assertEqual(30, wq.normalize(raw, facts)["model_call_budget"])
        with self.assertRaises(SystemExit):
            wq.normalize({**raw, "review_call_budget": "custom", "review_call_budget_text": "10"}, facts)
        self.assertTrue(any("between 12 and 100" in e for e in validate_raw_answers({"review_call_budget": "custom", "review_call_budget_text": "11"})))
        self.assertFalse(validate_raw_answers({"review_call_budget": "custom", "review_call_budget_text": "12"}))

    def test_SETUP_V2_022_budget_20_maps_to_integer_20(self) -> None:
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none", "review_call_budget": "20"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertEqual(20, res["model_call_budget"])

    def test_SETUP_V2_023_custom_12_maps_to_integer_12(self) -> None:
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none", "review_call_budget": "custom", "review_call_budget_text": "12"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertEqual(12, res["model_call_budget"])

    def test_SETUP_V2_024_normalized_output_contains_no_unit_tests(self) -> None:
        import wizard.questions as wq
        raw = {"i0": "yes", "i1": "Test", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i14": ["generic"], "i20": "none"}
        facts = {"repo": ".", "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res = wq.normalize(raw, facts)
        self.assertNotIn("unit_tests", res)

    # -------------------------------------------------------------
    # 53. Product Generation Tests
    # -------------------------------------------------------------
    def test_PRODUCT_V2_001_git_policy_never_in_product(self) -> None:
        import _installer_config as ic
        out = ic.generate_product_py(self.repo, {"schema": 2, "git_policy": "never", "product": "Test"})
        content = out.read_text(encoding="utf-8")
        self.assertTrue("GIT_POLICY = 'never'" in content or 'GIT_POLICY = "never"' in content)

    def test_PRODUCT_V2_002_an_older_budget_below_12_is_raised_to_12(self) -> None:
        import _installer_config as ic
        out = ic.generate_product_py(self.repo, {"schema": 2, "model_call_budget": 10, "product": "Test"})
        content = out.read_text(encoding="utf-8")
        self.assertIn("MODEL_CALL_BUDGET = 12", content)
        from review_policy import _configured_model_call_budget
        with mock.patch.dict(sys.modules, {"_product": type(sys)("_product")}):
            sys.modules["_product"].MODEL_CALL_BUDGET = 10
            self.assertEqual(12, _configured_model_call_budget(), "an installed 10 counts as 12 at runtime")

    def test_PRODUCT_V2_003_no_allow_model_escalation_in_product(self) -> None:
        """REASON-INSTALL-004: generated _product.py contains no ALLOW_MODEL_ESCALATION"""
        import _installer_config as ic
        out = ic.generate_product_py(self.repo, {"schema": 2, "product": "Test"})
        content = out.read_text(encoding="utf-8")
        self.assertNotIn("ALLOW_MODEL_ESCALATION", content)

    def test_PRODUCT_V2_004_keeps_model_call_budget(self) -> None:
        """REASON-INSTALL-005: generated _product.py keeps MODEL_CALL_BUDGET"""
        import _installer_config as ic
        out = ic.generate_product_py(self.repo, {"schema": 2, "model_call_budget": 20, "product": "Test"})
        content = out.read_text(encoding="utf-8")
        self.assertIn("MODEL_CALL_BUDGET = 20", content)
        self.assertNotIn("ALLOW_MODEL_ESCALATION", content)

    def test_PRODUCT_V2_005_device_verification_mode_manual_only(self) -> None:
        import _installer_config as ic
        out = ic.generate_product_py(self.repo, {"schema": 2, "device_verification": "manual_only", "product": "Test"})
        content = out.read_text(encoding="utf-8")
        self.assertTrue("DEVICE_VERIFICATION_MODE = 'manual_only'" in content or 'DEVICE_VERIFICATION_MODE = "manual_only"' in content)

    def test_PRODUCT_V2_006_device_verification_mode_disabled(self) -> None:
        import _installer_config as ic
        out = ic.generate_product_py(self.repo, {"schema": 2, "device_verification": "disabled", "product": "Test"})
        content = out.read_text(encoding="utf-8")
        self.assertTrue("DEVICE_VERIFICATION_MODE = 'disabled'" in content or 'DEVICE_VERIFICATION_MODE = "disabled"' in content)

    # -------------------------------------------------------------
    # 54. Device Policy Tests
    # -------------------------------------------------------------
    def test_DEVICE_V2_001_manual_only_and_ui_behavior(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_device_verification_mode", return_value="manual_only"):
            res = review_policy.decide(
                {"tier": "T2_FEATURE", "surfaces": ["COMPOSE_UI"], "ui_verification_class": "UI_BEHAVIOR", "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertTrue(res["intrinsic_device_required"])
            self.assertTrue(res["device_required"])
            self.assertIn("device", res["gates"])

    def test_DEVICE_V2_002_disabled_and_ui_behavior(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_device_verification_mode", return_value="disabled"):
            res = review_policy.decide(
                {"tier": "T2_FEATURE", "surfaces": ["COMPOSE_UI"], "ui_verification_class": "UI_BEHAVIOR", "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertTrue(res["intrinsic_device_required"])
            self.assertFalse(res["device_required"])
            self.assertNotIn("device", res["gates"])

    def test_DEVICE_V2_003_disabled_and_device_api(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_device_verification_mode", return_value="disabled"):
            res = review_policy.decide(
                {"tier": "T4_DATA_DEVICE", "surfaces": ["DEVICE_API"], "ui_verification_class": "DEVICE_BEHAVIOR", "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertNotIn("device", res["gates"])
            self.assertIn("preflight", res["gates"])
            self.assertIn("assemble", res["gates"])
            self.assertTrue(len(res["reviewers"]) > 0)

    def test_DEVICE_V2_004_disabled_and_critical_surfaces(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_device_verification_mode", return_value="disabled"):
            res = review_policy.decide(
                {"tier": "T5_CRITICAL", "surfaces": ["BILLING", "AUTH", "SECURITY"], "ui_verification_class": "DEVICE_BEHAVIOR", "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertNotIn("device", res["gates"])
            self.assertEqual("T5_CRITICAL", res["risk_tier"])
            self.assertTrue(len(res["reviewers"]) >= 3)

    def test_DEVICE_V2_005_manual_only_and_visual_micro(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_device_verification_mode", return_value="manual_only"):
            res = review_policy.decide(
                {"tier": "T1_LOW_RISK", "surfaces": ["COMPOSE_UI"], "severity": "LOW", "changed_files": 1, "changed_lines": 5, "details": {"COMPOSE_UI": {"reasons": ["VISUAL_ONLY"]}}},
                KIT / "agents" / "skills",
            )
            self.assertFalse(res["intrinsic_device_required"])
            self.assertFalse(res["device_required"])

    def test_DEVICE_V2_006_library_project(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_device_verification_mode", return_value="manual_only"):
            res = review_policy.decide(
                {"tier": "T2_FEATURE", "surfaces": ["COMPOSE_UI"], "ui_verification_class": "UI_BEHAVIOR", "classified_files": []},
                KIT / "agents" / "skills",
                project_kind="library",
            )
            self.assertFalse(res["intrinsic_device_required"])
            self.assertFalse(res["device_required"])

    # -------------------------------------------------------------
    # 55. Unit-Test Policy Tests
    # -------------------------------------------------------------
    def test_UNIT_V2_001_business_logic_requires_unit_tests(self) -> None:
        import review_policy
        res = review_policy.decide(
            {"tier": "T2_FEATURE", "surfaces": ["BUSINESS_LOGIC"], "classified_files": []},
            KIT / "agents" / "skills",
        )
        self.assertIn("unit_tests", res["gates"])

    def test_UNIT_V2_002_coroutines_requires_unit_tests(self) -> None:
        import review_policy
        res = review_policy.decide(
            {"tier": "T2_FEATURE", "surfaces": ["COROUTINES"], "classified_files": []},
            KIT / "agents" / "skills",
        )
        self.assertIn("unit_tests", res["gates"])

    def test_UNIT_V2_003_docs_only_no_unit_tests(self) -> None:
        import review_policy
        res = review_policy.decide(
            {"tier": "T0_TRIVIAL", "surfaces": ["DOCS"], "classified_files": []},
            KIT / "agents" / "skills",
        )
        self.assertNotIn("unit_tests", res["gates"])

    def test_UNIT_V2_004_visual_micro_compose_preserves_policy(self) -> None:
        import review_policy
        res = review_policy.decide(
            {"tier": "T1_LOW_RISK", "surfaces": ["COMPOSE_UI"], "severity": "LOW", "changed_files": 1, "changed_lines": 5, "details": {"COMPOSE_UI": {"reasons": ["VISUAL_ONLY"]}}},
            KIT / "agents" / "skills",
        )
        self.assertNotIn("unit_tests", res["gates"])

    # -------------------------------------------------------------
    # 56. Reviewer Settings Tests
    # -------------------------------------------------------------
    def test_REVIEW_SETUP_001_model_call_budget_consumed_by_policy(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_model_call_budget", return_value=15):
            res = review_policy.decide(
                {"tier": "T5_CRITICAL", "surfaces": ["BILLING", "AUTH", "SECURITY"], "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertEqual("PASS", res["status"])

    def test_REVIEW_SETUP_002_budget_exhausted_requires_decision(self) -> None:
        import review_policy
        with mock.patch.dict(os.environ, {"HARNESS_REVIEW_PROFILE": "standard"}), mock.patch("review_policy._configured_model_call_budget", return_value=1):
            res = review_policy.decide(
                {"tier": "T2_FEATURE", "surfaces": ["BUSINESS_LOGIC"], "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertEqual("USER_DECISION_REQUIRED", res["status"])

    def test_REVIEW_SETUP_003_budget_10_normal_behavior(self) -> None:
        import review_policy
        with mock.patch("review_policy._configured_model_call_budget", return_value=10):
            res = review_policy.decide(
                {"tier": "T2_FEATURE", "surfaces": ["BUSINESS_LOGIC"], "classified_files": []},
                KIT / "agents" / "skills",
            )
            self.assertEqual("PASS", res["status"])

    def test_REVIEW_SETUP_004_all_reviewers_inherit_model(self) -> None:
        from review_execution import resolve_execution_profile
        task_id = "t_setup_004"
        policy = {"reviewers": ["security-perf-reviewer-agent", "arch-regression-reviewer-agent"], "surfaces": ["AUTH"]}
        policy_file = self.repo / "policy.json"
        policy_file.write_text(json.dumps(policy), encoding="utf-8")
        current_file = self.repo / f".agents/state/tasks/{task_id}/current-run.json"
        current_file.parent.mkdir(parents=True, exist_ok=True)
        current_file.write_text(json.dumps({"task_id": task_id, "policy": str(policy_file), "delivery_snapshot_sha256": "snap", "run_id": "r1", "change_set_sha256": "cs"}), encoding="utf-8")
        plan_file = self.repo / f".agents/state/tasks/{task_id}/plan.json"
        plan_file.write_text(json.dumps({"task_id": task_id, "plan_sha256": "psha"}), encoding="utf-8")
        prof = resolve_execution_profile(self.repo, task_id, host="antigravity")
        self.assertEqual("INHERIT_PARENT_BY_OMISSION", prof["model_policy"])
        self.assertNotIn("allow_model_escalation", prof)
        for rev_info in prof["reviewers"].values():
            self.assertNotIn("required_model", rev_info)
            self.assertNotIn("preferred_model", rev_info)
            self.assertNotIn("fallback_model", rev_info)

    def test_REVIEW_SETUP_005_antigravity_dispatch_contract_null_reasoning(self) -> None:
        from review_execution import resolve_execution_profile
        task_id = "t_setup_005"
        policy = {"reviewers": ["security-perf-reviewer-agent", "arch-regression-reviewer-agent"], "surfaces": ["AUTH"], "severity": "HIGH"}
        policy_file = self.repo / "policy.json"
        policy_file.write_text(json.dumps(policy), encoding="utf-8")
        current_file = self.repo / f".agents/state/tasks/{task_id}/current-run.json"
        current_file.parent.mkdir(parents=True, exist_ok=True)
        current_file.write_text(json.dumps({"task_id": task_id, "policy": str(policy_file), "delivery_snapshot_sha256": "snap", "run_id": "r1", "change_set_sha256": "cs"}), encoding="utf-8")
        plan_file = self.repo / f".agents/state/tasks/{task_id}/plan.json"
        plan_file.write_text(json.dumps({"task_id": task_id, "plan_sha256": "psha"}), encoding="utf-8")
        prof = resolve_execution_profile(self.repo, task_id, host="antigravity")
        sec_rev = prof["reviewers"]["security-perf-reviewer-agent"]
        self.assertEqual("DEEP", sec_rev["reasoning_intent"])
        self.assertEqual("HOST_CONTROL_UNAVAILABLE", sec_rev["reasoning"]["resolution"])
        self.assertIsNone(sec_rev["dispatch_contract"]["reasoning_argument"])
        self.assertIsNone(sec_rev["dispatch_contract"]["reasoning_value"])

    def test_REVIEW_SETUP_006_legacy_env_routes_ignored(self) -> None:
        from review_execution import resolve_execution_profile
        task_id = "t_setup_006"
        policy = {"reviewers": ["security-perf-reviewer-agent", "arch-regression-reviewer-agent"], "surfaces": ["AUTH"]}
        policy_file = self.repo / "policy.json"
        policy_file.write_text(json.dumps(policy), encoding="utf-8")
        current_file = self.repo / f".agents/state/tasks/{task_id}/current-run.json"
        current_file.parent.mkdir(parents=True, exist_ok=True)
        current_file.write_text(json.dumps({"task_id": task_id, "policy": str(policy_file), "delivery_snapshot_sha256": "snap", "run_id": "r1", "change_set_sha256": "cs"}), encoding="utf-8")
        plan_file = self.repo / f".agents/state/tasks/{task_id}/plan.json"
        plan_file.write_text(json.dumps({"task_id": task_id, "plan_sha256": "psha"}), encoding="utf-8")
        with mock.patch.dict("os.environ", {"HARNESS_MODEL_ROUTES": json.dumps({"antigravity": {"STRONG": "pro"}}), "HARNESS_ALLOW_MODEL_ESCALATION": "1"}):
            prof = resolve_execution_profile(self.repo, task_id, host="antigravity")
            self.assertEqual("INHERIT_PARENT_BY_OMISSION", prof["model_policy"])
            self.assertNotIn("required_model", prof["reviewers"]["security-perf-reviewer-agent"])
            self.assertNotIn("preferred_model", prof["reviewers"]["security-perf-reviewer-agent"])

    # -------------------------------------------------------------
    # 57. Kit Location Regression Tests
    # -------------------------------------------------------------
    def test_KIT_LOC_001_default_kit_dir(self) -> None:
        self.assertEqual(Path.home() / ".android-harness" / "kit", harness_cli.KIT_DIR)

    def test_KIT_LOC_002_resolve_kit_no_nested_app_search(self) -> None:
        nested_dir = self.repo / "android-agent-harness"
        nested_dir.mkdir()
        write(nested_dir / "agents/VERSION", "1.0.59")
        write(nested_dir / "agents/scripts/lifecycle.py", "# dummy")
        prev = os.getcwd()
        os.chdir(self.repo)
        try:
            resolved = harness_cli.resolve_kit(None)
            self.assertNotEqual(nested_dir.resolve(), resolved.resolve())
        finally:
            os.chdir(prev)

    def test_KIT_LOC_003_resolve_kit_no_parent_search(self) -> None:
        parent_dir = self.repo.parent / "android-agent-harness"
        parent_dir.mkdir(parents=True, exist_ok=True)
        write(parent_dir / "agents/VERSION", "1.0.59")
        write(parent_dir / "agents/scripts/lifecycle.py", "# dummy")
        prev = os.getcwd()
        os.chdir(self.repo)
        try:
            resolved = harness_cli.resolve_kit(None)
            self.assertNotEqual(parent_dir.resolve(), resolved.resolve())
        finally:
            os.chdir(prev)
            shutil.rmtree(parent_dir, ignore_errors=True)

    def test_KIT_LOC_004_explicit_external_kit_accepted(self) -> None:
        resolved = harness_cli.resolve_kit(str(KIT))
        self.assertEqual(KIT.resolve(), resolved.resolve())

    def test_KIT_LOC_005_explicit_kit_inside_app_rejected_by_init(self) -> None:
        nested_kit = self.repo / "nested_kit"
        nested_kit.mkdir()
        args = Namespace(repo=str(self.repo), kit=str(nested_kit), answers_json=None, lang="en")
        with self.assertRaises(SystemExit) as ctx:
            harness_cli.cmd_init(args)
        self.assertIn("Harness kit checkout must live outside the Android project", str(ctx.exception))

    def test_KIT_LOC_006_kit_equal_repo_rejected(self) -> None:
        args = Namespace(repo=str(self.repo), kit=str(self.repo), answers_json=None, lang="en")
        with self.assertRaises(SystemExit) as ctx:
            harness_cli.cmd_init(args)
        self.assertIn("Harness kit checkout must live outside the Android project", str(ctx.exception))

    def test_KIT_LOC_007_symlinked_kit_resolving_inside_app_rejected(self) -> None:
        nested_target = self.repo / "kit_target"
        nested_target.mkdir()
        symlink_dir = self.repo.parent / "external_symlink"
        try:
            try:
                symlink_dir.symlink_to(nested_target, target_is_directory=True)
            except (OSError, NotImplementedError):
                return
            args = Namespace(repo=str(self.repo), kit=str(symlink_dir), answers_json=None, lang="en")
            with self.assertRaises(SystemExit) as ctx:
                harness_cli.cmd_init(args)
            self.assertIn("Harness kit checkout must live outside the Android project", str(ctx.exception))
        finally:
            if symlink_dir.is_symlink():
                symlink_dir.unlink()

    def test_KIT_LOC_008_manual_remediation_clone_has_explicit_dest(self) -> None:
        text = harness_cli._manual_remediation("1.0.59")
        self.assertIn(f'"{harness_cli.KIT_DIR}"', text)

    def test_KIT_LOC_009_manual_remediation_no_bare_clone(self) -> None:
        text = harness_cli._manual_remediation("1.0.59")
        self.assertNotIn(f"git clone {harness_cli.KIT_REPO_URL}\n", text)
        lines = [line.strip() for line in text.splitlines() if "git clone" in line]
        for line in lines:
            self.assertTrue(line.endswith(f'"{harness_cli.KIT_DIR}"'))

    # -------------------------------------------------------------
    # 58. Nested Checkout Tests
    # -------------------------------------------------------------
    def test_NESTED_KIT_001_clean_app_accepted(self) -> None:
        self.assertEqual([], harness_cli._find_nested_kit_checkouts(self.repo))

    def test_NESTED_KIT_002_nested_full_kit_init_fails(self) -> None:
        nested = self.repo / "android-agent-harness"
        nested.mkdir()
        (nested / ".git").mkdir()
        write(nested / "harness_cli.py", "# dummy")
        write(nested / "agents/VERSION", "1.0.59")
        write(nested / "agents/scripts/lifecycle.py", "# dummy")
        args = Namespace(repo=str(self.repo), kit=str(KIT), answers_json=None, lang="en")
        with self.assertRaises(SystemExit) as ctx:
            harness_cli.cmd_init(args)
        self.assertIn("Full Android Agent Harness checkout found inside target project", str(ctx.exception))

    def test_NESTED_KIT_003_renamed_child_with_kit_signature_init_fails(self) -> None:
        nested = self.repo / "custom-kit-folder"
        nested.mkdir()
        (nested / ".git").mkdir()
        write(nested / "harness_cli.py", "# dummy")
        write(nested / "agents/VERSION", "1.0.59")
        write(nested / "agents/scripts/lifecycle.py", "# dummy")
        args = Namespace(repo=str(self.repo), kit=str(KIT), answers_json=None, lang="en")
        with self.assertRaises(SystemExit) as ctx:
            harness_cli.cmd_init(args)
        self.assertIn("Full Android Agent Harness checkout found inside target project", str(ctx.exception))

    def test_NESTED_KIT_004_ordinary_folder_named_android_agent_harness_not_rejected(self) -> None:
        normal_dir = self.repo / "android-agent-harness"
        normal_dir.mkdir()
        write(normal_dir / "README.md", "# Docs")
        self.assertEqual([], harness_cli._find_nested_kit_checkouts(self.repo))

    def test_NESTED_KIT_005_lifecycle_direct_install_rejects_nested_kit(self) -> None:
        nested = self.repo / "android-agent-harness"
        nested.mkdir()
        (nested / ".git").mkdir()
        write(nested / "harness_cli.py", "# dummy")
        write(nested / "agents/VERSION", "1.0.59")
        write(nested / "agents/scripts/lifecycle.py", "# dummy")
        write(self.repo / ".harness-setup/answers.json", json.dumps({"schema": 2, "product": "Test"}))
        with self.assertRaises(ValidationError) as ctx:
            lifecycle_module.install(self.repo, KIT)
        self.assertIn("full harness kit checkout is nested", str(ctx.exception))

    def test_NESTED_KIT_006_doctor_reports_fail_for_nested_kit(self) -> None:
        from doctor.engine import HarnessDoctor
        nested = self.repo / "android-agent-harness"
        nested.mkdir()
        (nested / ".git").mkdir()
        write(nested / "harness_cli.py", "# dummy")
        write(nested / "agents/VERSION", "1.0.59")
        write(nested / "agents/scripts/lifecycle.py", "# dummy")
        doc = HarnessDoctor(self.repo)
        doc.check_file_structure()
        failures = [r for r in doc.results if r.status == "FAIL" and r.name == "Nested Kit Checkout"]
        self.assertEqual(1, len(failures))

    def test_NESTED_KIT_007_doctor_prints_exact_offending_path(self) -> None:
        from doctor.engine import HarnessDoctor
        nested = self.repo / "android-agent-harness"
        nested.mkdir()
        (nested / ".git").mkdir()
        write(nested / "harness_cli.py", "# dummy")
        write(nested / "agents/VERSION", "1.0.59")
        write(nested / "agents/scripts/lifecycle.py", "# dummy")
        doc = HarnessDoctor(self.repo)
        doc.check_file_structure()
        res = next(r for r in doc.results if r.name == "Nested Kit Checkout")
        self.assertIn(str(nested.resolve()), res.details)

    def test_NESTED_KIT_008_nested_kit_not_hidden_by_exclusions(self) -> None:
        import _repo_files
        self.assertNotIn("android-agent-harness/", _repo_files.HARNESS_INTERNAL_EXCLUSIONS)

    # -------------------------------------------------------------
    # 59. Mutation Guard Bootstrap Tests
    # -------------------------------------------------------------
    def test_KIT_GUARD_001_harness_cache_clone_allowed(self) -> None:
        import mutation_guard
        target = (Path.home() / ".android-harness" / "kit-stage-1.0.59-123").as_posix()
        self.assertTrue(mutation_guard._is_lifecycle_command(f"git clone --depth 1 https://github.com/test/repo.git {target}"))

    def test_KIT_GUARD_002_app_kit_stage_clone_denied(self) -> None:
        import mutation_guard
        self.assertFalse(mutation_guard._is_lifecycle_command("git clone --depth 1 https://github.com/test/repo.git ./kit-stage-1.0.59-123"))

    def test_KIT_GUARD_003_app_android_agent_harness_clone_denied(self) -> None:
        import mutation_guard
        self.assertFalse(mutation_guard._is_lifecycle_command("git clone --depth 1 https://github.com/test/repo.git ./android-agent-harness"))

    def test_KIT_GUARD_004_bare_name_kit_stage_denied(self) -> None:
        import mutation_guard
        self.assertFalse(mutation_guard._is_lifecycle_command("git clone --depth 1 https://github.com/test/repo.git kit-stage-1.0.60-123"))

    def test_KIT_GUARD_005_quoted_windows_userprofile_semantics(self) -> None:
        import mutation_guard
        cmd = (
            'git clone --depth 1 '
            'https://github.com/test/repo.git '
            '"%USERPROFILE%\\.android-harness\\kit-stage-1.0.60-123"'
        )
        if os.name == "nt":
            self.assertTrue(mutation_guard._is_lifecycle_command(cmd))
        else:
            self.assertFalse(mutation_guard._is_lifecycle_command(cmd))

    # -------------------------------------------------------------
    # 60. Install Output Regression Test
    # -------------------------------------------------------------
    def test_INSTALL_CLEAN_001_clean_install_output(self) -> None:
        temp_answers = self.repo / "temp_answers.json"
        write(
            temp_answers,
            json.dumps({
                "i0": "yes",
                "i1": "CleanApp",
                "i2": sys.executable,
                "i5": ":app",
                "i6": "com.example.clean.MainActivity",
                "i14": ["gemini"],
                "review_call_budget": "12",
                "i20": "none",
            }),
        )
        args = Namespace(repo=str(self.repo), kit=str(KIT), answers_json=str(temp_answers), lang="en")
        code = harness_cli.cmd_init(args)
        self.assertEqual(0, code)
        self.assertTrue((self.repo / ".agents").is_dir())
        self.assertTrue((self.repo / ".harness-setup").is_dir())
        self.assertEqual([], harness_cli._find_nested_kit_checkouts(self.repo))
        self.assertFalse((self.repo / "android-agent-harness").exists())

    # -------------------------------------------------------------
    # 61. Chat Installer Contract Tests
    # -------------------------------------------------------------
    def test_PROMPT_KIT_001_prompt_states_kit_external(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertTrue(
            "MUST NOT be inside `<app-root>`" in prompt_text
            or "MUST NOT be inside <app-root>" in prompt_text
        )
        self.assertIn("external to the app repository", prompt_text)

    def test_PROMPT_KIT_002_prompt_clone_has_explicit_dest(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertIn("git clone --depth 1 --branch v", prompt_text)
        self.assertIn("<staging-dir>", prompt_text)
        self.assertIn("Never run a clone command without an explicit destination", prompt_text)

    def test_PROMPT_KIT_003_prompt_never_recommends_nested_clone(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertTrue(
            "Never clone to `<app-root>/android-agent-harness" in prompt_text
            or "Never clone to <app-root>/android-agent-harness" in prompt_text
        )

    def test_PROMPT_KIT_004_prompt_identifies_setup_wizard_as_sole_authority(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertIn("The setup wizard payload is the sole interview authority", prompt_text)

    def test_PROMPT_VERSION_001_no_stale_staging_literal(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertNotIn("kit-stage-v1.0.59", prompt_text)

    # The prompt was clean-install only while Clean Install V2 (answers schema 2) had no in-place path from
    # schema-1 installs. Every install is schema 2 now and same-major update is transactional, so the prompt
    # detects the mode: it updates an existing install instead of telling the developer to uninstall it.
    def test_PROMPT_CLEAN_001_detects_install_or_update_and_never_deletes(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertIn("Pick the mode; never delete project files.", prompt_text)
        self.assertNotIn("uninstall it first", prompt_text)
        self.assertIn("UPDATE keeps the saved answers; skip to Phase 4.", prompt_text)
        self.assertIn("never delete or overwrite them", prompt_text)

    def test_PROMPT_CLEAN_002_update_uses_the_staged_pinned_kit(self) -> None:
        # --no-refresh: the kit was staged at this prompt's tag in Phase 2; refreshing could move it to another release.
        prompt_text = _chat_installer_text()
        self.assertIn("update --repo <app-root> --kit <kit-dir> --no-refresh", prompt_text)
        update_index = prompt_text.index("UPDATE: `python <kit-dir>/harness_cli.py update")
        self.assertLess(prompt_text.index("STOP AND WAIT FOR EXPLICIT DEVELOPER APPROVAL"), update_index)

    def test_PROMPT_CLEAN_003_no_replace_legacy_command(self) -> None:
        prompt_text = _chat_installer_text()
        self.assertNotIn("--replace-legacy", prompt_text)

    def test_QUICKSTART_KIT_001_quickstart_contains_no_kit_dot(self) -> None:
        qs_text = (KIT / "docs" / "quickstart.md").read_text(encoding="utf-8")
        self.assertNotIn("--kit .", qs_text)

    def test_QUESTION_META_001_i22_manual_auto_sets_install_confirm_allow(self) -> None:
        import wizard.questions as wq
        facts = {"repo": str(self.repo), "project_name": "Test", "modules": [":app"], "gradle": "gradlew", "python": sys.executable, "launcher": "com.example.MainActivity", "application_id": "com.example"}
        res_auto = wq.normalize({"i0": "yes", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i22": "manual_auto"}, facts)
        self.assertEqual("manual_only", res_auto["device_verification"])
        self.assertEqual("allow", res_auto["install_confirm"])
        res_conf = wq.normalize({"i0": "yes", "i2": sys.executable, "i5": ":app", "i6": "com.example.MainActivity", "i22": "manual_only"}, facts)
        self.assertEqual("confirm", res_conf["install_confirm"])

    def test_QUESTION_META_002_i20_recommends_zoho_only_when_zoho_config_detected(self) -> None:
        import wizard.questions as wq
        qs_plain = wq.questions_payload(self.repo, "en", {"repo": str(self.repo), "zoho_config": False})
        i20_plain = next(q for q in qs_plain if q["id"] == "i20")
        self.assertEqual("none", i20_plain["options"][0]["id"])
        qs_zoho = wq.questions_payload(self.repo, "en", {"repo": str(self.repo), "zoho_config": True})
        i20_zoho = next(q for q in qs_zoho if q["id"] == "i20")
        self.assertEqual("zoho_sprints", i20_zoho["options"][0]["id"])

    def test_CLASSIFIER_BASE_FRAGMENT_001_detects_custom_base_fragment_and_view_binding(self) -> None:
        from change_classifier import classify
        from review_policy import decide

        frag_rel = "app/src/main/java/com/example/clean/HealthConnectOnboardingFragment.kt"
        write(
            self.repo / frag_rel,
            "package com.example.clean\n\n"
            "class HealthConnectOnboardingFragment : BaseFragment<FragmentHealthConnectOnboardingBinding>() {\n"
            "    fun bindUi() {}\n"
            "}\n",
        )
        cls_res = classify(self.repo, task_changes=[{"path": frag_rel}], candidate_paths=[frag_rel], progress=False)
        surfaces = set(cls_res.get("surfaces") or [])
        self.assertIn("XML_UI", surfaces)
        self.assertIn("BUSINESS_LOGIC", surfaces)
        pol = decide(cls_res, KIT / "agents/skills")
        self.assertIn("device", pol.get("gates") or [])
        self.assertIn("assemble", pol.get("gates") or [])

    def test_READY_FOR_DELIVERY_DEVICE_001_allows_device_assemble_and_e2e_without_reopen(self) -> None:
        from mutation_guard import command_allowed

        plan_dir = self.repo / ".agents/state/tasks/ready-dev-test"
        plan_dir.mkdir(parents=True, exist_ok=True)
        plan_path = plan_dir / "plan.json"
        write(
            plan_path,
            json.dumps({
                "task_id": "ready-dev-test",
                "status": "READY_FOR_DELIVERY",
                "expected_files": ["app/src/main/kotlin/A.kt"],
                "expected_modules": ["app"],
                "expected_surfaces": ["BUSINESS_LOGIC"],
            }),
        )
        write(
            self.repo / ".agents/state/active-task.json",
            json.dumps({"task_id": "ready-dev-test", "plan_path": str(plan_path)}),
        )
        for cmd in (
            "python .agents/harness.py device install-start",
            "python .agents/harness.py assemble assembleDebug",
            "python .agents/harness.py e2e start",
            "python .agents/scripts/run_device.py install-start",
        ):
            allowed, reason = command_allowed(self.repo, cmd)
            self.assertTrue(allowed, f"Expected '{cmd}' to be allowed in READY_FOR_DELIVERY, got: {reason}")

    def test_DEVICE_NOT_CONNECTED_GUARD_001_emits_anti_hallucination_and_skips_next_step_override(self) -> None:
        import io
        import contextlib
        import run_device
        import agents.harness as harness_entry

        buf = io.StringIO()
        with (
            mock.patch.object(run_device, "matching_adb_serials", return_value=[]),
            mock.patch.object(run_device, "record_device") as rec_mock,
            mock.patch.object(run_device, "emit_env_failure"),
            contextlib.redirect_stdout(buf),
            contextlib.redirect_stderr(buf),
        ):
            with self.assertRaises(SystemExit) as ctx:
                run_device.require_serial(None, action="install-start")
        self.assertEqual(run_device.EXIT_ENV, ctx.exception.code)
        rec_mock.assert_called_once()
        self.assertEqual("install-start", rec_mock.call_args.args[0])
        self.assertEqual("ENV", rec_mock.call_args.args[1])
        output = buf.getvalue()
        self.assertIn("DEVICE_NOT_INSTALLED", output)
        self.assertIn("NEXT_ACTION=CONNECT_DEVICE_AND_RETRY", output)

        step_buf = io.StringIO()
        with contextlib.redirect_stdout(step_buf):
            harness_entry._print_next_step(step_args=["device", "install-start"], exit_code=30)
            harness_entry._print_next_step(step_args=["device", "install-start"], exit_code=0)
        self.assertEqual("", step_buf.getvalue())


    def test_v155_pass2_preflight_repo_override_verdict_rebase_sha_and_bcp47_locale(self) -> None:
        """Pass-2 regressions (P2-05..P2-08): preflight --repo isolation, V1 bug prose, rebase-merge, early SHA slip, BCP-47."""
        import _adb_core
        import preflight_check
        import review_orchestrator as ro
        from delivery_manifest import git_merge_in_progress
        from record_review import _extract_evidence_and_verdict

        # P2-06: Unstructured bug report prose without literal FAIL/HIGH keywords must not auto-PASS
        pkg = "4f27663ba9eb"
        v_bug, _, _ = _extract_evidence_and_verdict(
            "bug-test-reviewer-agent",
            "NullPointerException in Foo.bar() when input is null; causes crash on launch.\nEVIDENCE pkg=4f27663ba9eb",
            pkg,
        )
        self.assertEqual("FINDINGS", v_bug)
        v_after, _, _ = _extract_evidence_and_verdict(
            "bug-test-reviewer-agent",
            "EVIDENCE pkg=4f27663ba9eb cites=0\nPASS",
            pkg,
        )
        self.assertEqual("PASS", v_after)

        # P2-08a: Single repeated-digit slip in first 24 chars of review_package_sha256
        exp_sha = "aa1234567890abcdef1234567890abcdef1234567890abcdef00112233445566"
        self.assertEqual(64, len(exp_sha))
        self.assertTrue(ro._package_sha256_matches_or_single_repeat_typo(exp_sha[1:], exp_sha))
        self.assertTrue(ro._package_sha256_matches_or_single_repeat_typo("a" + exp_sha, exp_sha))
        self.assertFalse(ro._package_sha256_matches_or_single_repeat_typo("b" + exp_sha[2:], exp_sha))

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            target_repo = root / "target_app"
            caller_cwd = root / "caller_cwd"
            target_repo.mkdir()
            caller_cwd.mkdir()
            (target_repo / ".agents" / "state").mkdir(parents=True)
            (target_repo / "app" / "src" / "main" / "res" / "values").mkdir(parents=True)
            (target_repo / "app" / "src" / "main" / "res" / "values-b+ar+EG").mkdir(parents=True)
            (target_repo / "app" / "src" / "main" / "res" / "values-night").mkdir(parents=True)
            (target_repo / "app" / "src" / "main" / "res" / "values-car").mkdir(parents=True)
            (target_repo / "app" / "src" / "main" / "res" / "values" / "strings.xml").write_text(
                '<resources><string name="hello">Hello</string></resources>\n', encoding="utf-8"
            )
            (target_repo / "app" / "src" / "main" / "res" / "values-b+ar+EG" / "strings.xml").write_text(
                '<resources><string name="hello">أهلا</string></resources>\n', encoding="utf-8"
            )
            (target_repo / "app" / "src" / "main" / "res" / "values-night" / "strings.xml").write_text(
                '<resources><string name="hello">HelloDark</string></resources>\n', encoding="utf-8"
            )
            (target_repo / "app" / "src" / "main" / "res" / "values-car" / "strings.xml").write_text(
                '<resources><string name="hello">HelloCar</string></resources>\n', encoding="utf-8"
            )

            # P2-08b: BCP-47 locale indexed as 'ar'; non-locale qualifiers ('night', 'car') excluded
            s_idx = _adb_core.index_string_resources(target_repo)
            self.assertEqual("أهلا", s_idx.get("ar", {}).get("hello"))
            self.assertNotIn("b+ar+eg", s_idx)
            self.assertNotIn("night", s_idx)
            self.assertNotIn("car", s_idx)

            # P2-07: git_merge_in_progress detects paused interactive rebase (.git/rebase-merge) without REBASE_HEAD
            subprocess.run(["git", "init", "-q"], cwd=target_repo, check=True)
            subprocess.run(["git", "config", "user.email", "dev@example.com"], cwd=target_repo, check=True)
            subprocess.run(["git", "config", "user.name", "Dev"], cwd=target_repo, check=True)
            subprocess.run(["git", "add", "."], cwd=target_repo, check=True)
            subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=target_repo, check=True)
            git_dir_raw = subprocess.check_output(["git", "rev-parse", "--git-dir"], cwd=target_repo, text=True).strip()
            git_dir = Path(git_dir_raw) if Path(git_dir_raw).is_absolute() else (target_repo / git_dir_raw)
            (git_dir / "rebase-merge").mkdir()
            m_state = git_merge_in_progress(target_repo)
            self.assertTrue(m_state["merge_in_progress"], m_state)
            self.assertEqual("rebase-merge", m_state.get("rebase_state_dir"))
            (git_dir / "rebase-merge").rmdir()

            # P2-05: preflight_check.py --repo <target_repo> writes gate result into target_repo, never kit repo
            plan_dir = target_repo / ".agents" / "state" / "tasks" / "t1"
            plan_dir.mkdir(parents=True)
            plan_obj = {
                "task_id": "t1",
                "plan_id": "p1",
                "status": "IMPLEMENTING",
                "execution_nonce": "n1",
                "plan_sha256": "a" * 64,
                "approval": {"single_use_nonce": "n1", "plan_sha256": "a" * 64},
            }
            (plan_dir / "plan.json").write_text(json.dumps(plan_obj), encoding="utf-8")
            (target_repo / ".agents" / "state" / "active-task.json").write_text(
                json.dumps({"task_id": "t1", "plan_path": str(plan_dir / "plan.json")}), encoding="utf-8"
            )
            kit_res_file = Path(preflight_check.__file__).resolve().parents[2] / "agents" / "state" / "results" / "preflight.json"
            existed_before = kit_res_file.exists()
            pf_proc = subprocess.run(
                [sys.executable, str(preflight_check.__file__), "--repo", str(target_repo), "--skip-hook-selftest", "--json"],
                cwd=caller_cwd,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(0, pf_proc.returncode, pf_proc.stdout + pf_proc.stderr)
            self.assertTrue((target_repo / ".agents" / "state" / "results" / "preflight.json").is_file())
            if not existed_before:
                self.assertFalse(kit_res_file.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
