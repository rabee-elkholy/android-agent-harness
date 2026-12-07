"""Stateless PreToolUse guard selftest suite (ships inside client .agents/scripts/)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import pre_tool_safety as pts  # noqa: E402


def _make_android_repo(root: Path, git_policy: str = "never") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "gradlew").write_text("#!/bin/sh\n", encoding="utf-8")
    (root / "gradlew.bat").write_text("@echo off\r\n", encoding="utf-8")
    (root / "settings.gradle.kts").write_text('rootProject.name = "Demo"\ninclude(":app")\n', encoding="utf-8")
    scripts = root / ".agents" / "scripts"
    scripts.mkdir(parents=True, exist_ok=True)
    (scripts / "_product.py").write_text(
        f'PRODUCT_NAME = "Demo"\nGIT_POLICY = {git_policy!r}\n',
        encoding="utf-8",
    )
    app_src = root / "app" / "src" / "main" / "kotlin"
    app_src.mkdir(parents=True, exist_ok=True)
    (app_src / "Main.kt").write_text("package demo\nfun main() {}\n", encoding="utf-8")
    return root


class PreToolSafetyTests(unittest.TestCase):
    def _run_hook_subprocess(self, stdin_text: str, *, cwd: Path | None = None, env_extra: dict[str, str] | None = None) -> tuple[int, dict, str]:
        env = dict(os.environ)
        env.pop("ANTIGRAVITY_TURN_MODE", None)
        if cwd is not None:
            env["HARNESS_REPO"] = str(cwd)
        else:
            env.pop("HARNESS_REPO", None)
        if env_extra:
            env.update(env_extra)
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS_DIR / "pre_tool_safety.py")],
            input=stdin_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            cwd=str(cwd) if cwd else str(SCRIPTS_DIR),
            env=env,
            check=False,
        )
        data = json.loads((proc.stdout or "").strip())
        return proc.returncode, data, proc.stderr or ""

    def test_01_protojson_and_fail_closed_contract(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_android_repo(Path(tmp))
            for bad_input in ("", "   ", "{not-json", "[]", "null"):
                rc, data, err = self._run_hook_subprocess(bad_input, cwd=repo)
                self.assertEqual(rc, 0)
                self.assertEqual(err, "")
                self.assertEqual(set(data.keys()), {"decision", "reason"})
                self.assertEqual(data["decision"], "deny")

            ok_payload = json.dumps({"tool_name": "read_file", "tool_input": {"path": "README.md"}})
            rc, data, err = self._run_hook_subprocess(ok_payload, cwd=repo)
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            self.assertEqual(set(data.keys()), {"decision", "reason"})
            self.assertEqual(data["decision"], "allow")

    def test_02_stop_and_non_android_plugin_passthrough(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            non_android = Path(tmp)
            (non_android / "main.py").write_text("print('hi')\n", encoding="utf-8")
            # Stop hook always passes through cleanly
            res_stop = pts.evaluate_payload({"hookEventName": "Stop", "terminationReason": "done"}, cwd=non_android)
            self.assertEqual(res_stop["decision"], "ALLOW")

            # Standalone plugin pass-through on non-Android workspace
            res_non = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": str(non_android / "main.py"), "CodeContent": "x = 1\n"}},
                cwd=non_android,
                allow_plugin_passthrough=True,
            )
            self.assertEqual(res_non["decision"], "ALLOW")
            self.assertEqual(res_non["code"], "NON_ANDROID_PASSTHROUGH")

    def test_03_btw_transient_readonly_guard(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_android_repo(Path(tmp))
            res = pts.evaluate_payload(
                {"tool_name": "write_to_file", "turn_mode": "btw", "tool_input": {"TargetFile": "app/src/main/kotlin/A.kt", "CodeContent": "class A\n"}},
                cwd=repo,
            )
            self.assertEqual(res["decision"], "BLOCK")
            self.assertEqual(res["code"], "TRANSIENT_BTW_READONLY")

    def test_04_secret_file_reads_writes_and_commands(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_android_repo(Path(tmp))
            for secret_file in (".env", "keystore.properties", "service-account.json", "app/release.jks"):
                r_read = pts.evaluate_payload({"tool_name": "read_file", "tool_input": {"path": secret_file}}, cwd=repo)
                self.assertEqual(r_read["decision"], "BLOCK", secret_file)
                r_write = pts.evaluate_payload(
                    {"tool_name": "write_to_file", "tool_input": {"TargetFile": secret_file, "CodeContent": "k=v\n"}},
                    cwd=repo,
                )
                self.assertEqual(r_write["decision"], "BLOCK", secret_file)
            r_cat = pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "cat .env"}}, cwd=repo)
            self.assertEqual(r_cat["decision"], "BLOCK")

            # Safe template files and non-secret reads are allowed
            r_ex = pts.evaluate_payload({"tool_name": "read_file", "tool_input": {"path": ".env.example"}}, cwd=repo)
            self.assertEqual(r_ex["decision"], "ALLOW")

            # Inline secret literal blocked, placeholder allowed
            live_aws = "AKIA" + "Z7Q9X2M4P8L3W5N6"
            r_secret = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "app/src/main/kotlin/Config.kt", "CodeContent": f'val k = "{live_aws}"\n'}},
                cwd=repo,
            )
            self.assertEqual(r_secret["decision"], "BLOCK")
            self.assertEqual(r_secret["code"], "SECRET_DETECTED")

            r_placeholder = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "app/src/main/kotlin/Config.kt", "CodeContent": 'const val STORE_PASSWORD = "your_placeholder_password"\n'}},
                cwd=repo,
            )
            self.assertEqual(r_placeholder["decision"], "ALLOW")

    def test_05_protected_paths_and_apply_patch_unwrapping(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_android_repo(Path(tmp))
            for target in (".agents/hooks.json", ".agents/scripts/pre_tool_safety.py", ".git/config", ".harness-setup/answers.json"):
                r = pts.evaluate_payload(
                    {"tool_name": "replace_file_content", "tool_input": {"TargetFile": target, "ReplacementContent": "x"}},
                    cwd=repo,
                )
                self.assertEqual(r["decision"], "BLOCK", target)

            # apply_patch unwrapping blocks header targets & added secrets
            bad_patch = "*** Begin Patch\n*** Update File: .agents/hooks.json\n@@\n+{}\n*** End Patch\n"
            r_patch = pts.evaluate_payload({"tool_name": "apply_patch", "tool_input": {"input": bad_patch}}, cwd=repo)
            self.assertEqual(r_patch["decision"], "BLOCK")
            self.assertEqual(r_patch["code"], "PROTECTED_PATH")

            clean_patch = "*** Begin Patch\n*** Update File: app/src/main/kotlin/Main.kt\n@@\n+fun extra() = 1\n*** End Patch\n"
            r_ok = pts.evaluate_payload({"tool_name": "apply_patch", "tool_input": {"input": clean_patch}}, cwd=repo)
            self.assertEqual(r_ok["decision"], "ALLOW")

            # CI workflow asks for confirmation rather than silent mutation
            r_ci = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": ".github/workflows/ci.yml", "CodeContent": "name: CI\n"}},
                cwd=repo,
            )
            self.assertEqual(r_ci["decision"], "ASK")

    def test_06_mixed_crlf_and_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo = _make_android_repo(Path(tmp))
            # Mixed CRLF + LF rejected (#2173)
            r_mixed = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "app/src/main/kotlin/A.kt", "CodeContent": "line1\r\nline2\n"}},
                cwd=repo,
            )
            self.assertEqual(r_mixed["decision"], "BLOCK")
            self.assertEqual(r_mixed["code"], "MIXED_LINE_ENDINGS")

            # CRLF in POSIX .sh rejected, while .bat allowed
            r_sh = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "scripts/run.sh", "CodeContent": "#!/bin/sh\r\necho hi\r\n"}},
                cwd=repo,
            )
            self.assertEqual(r_sh["decision"], "BLOCK")
            r_bat = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "scripts/run.bat", "CodeContent": "@echo off\r\necho hi\r\n"}},
                cwd=repo,
            )
            self.assertEqual(r_bat["decision"], "ALLOW")

            # Path traversal / sensitive OS paths blocked; scratch/temp allowed
            r_trav = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "/tmp/../etc/passwd", "CodeContent": "x\n"}},
                cwd=repo,
            )
            self.assertEqual(r_trav["decision"], "BLOCK")
            r_rel_esc = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": "../../outside.txt", "CodeContent": "x\n"}},
                cwd=repo,
            )
            self.assertEqual(r_rel_esc["decision"], "BLOCK")
            r_tmp = pts.evaluate_payload(
                {
                    "tool_name": "write_to_file",
                    "tool_input": {
                        "TargetFile": str(Path(tempfile.gettempdir()) / "harness_v2_scratch.txt"),
                        "CodeContent": "ok\n",
                    },
                },
                cwd=repo,
            )
            self.assertEqual(r_tmp["decision"], "ALLOW")

    def test_07_shell_rm_redirection_git_and_adb(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            repo_never = _make_android_repo(Path(tmp) / "r1", git_policy="never")
            repo_commit = _make_android_repo(Path(tmp) / "r2", git_policy="agent-may-commit")

            # Destructive rm blocked; safe rm allowed
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "rm -rf /"}}, cwd=repo_never)["decision"], "BLOCK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "rm -rf .agents"}}, cwd=repo_never)["decision"], "BLOCK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "rm app/build/temp.txt"}}, cwd=repo_never)["decision"], "ALLOW")

            # Protected shell mutation blocks redirect into .agents/, NOT output redirect to /tmp/out.txt
            r_bad_redir = pts.evaluate_payload(
                {"tool_name": "run_command", "tool_input": {"CommandLine": "echo '{}' > .agents/hooks.json"}},
                cwd=repo_never,
            )
            self.assertEqual(r_bad_redir["decision"], "BLOCK")
            r_good_redir = pts.evaluate_payload(
                {"tool_name": "run_command", "tool_input": {"CommandLine": "python .agents/harness.py check > /tmp/out.txt"}},
                cwd=repo_never,
            )
            self.assertEqual(r_good_redir["decision"], "ALLOW")

            # GIT_POLICY: never vs agent-may-commit, plus destructive git commands
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": 'git commit -m "feat: x"'}}, cwd=repo_never)["decision"], "BLOCK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": 'git commit -m "feat: x"'}}, cwd=repo_commit)["decision"], "ALLOW")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "git push --force origin main"}}, cwd=repo_commit)["decision"], "BLOCK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "git reset --hard HEAD~1"}}, cwd=repo_commit)["decision"], "BLOCK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "git push origin main"}}, cwd=repo_commit)["decision"], "ASK")

            # ADB checks
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "adb devices -l"}}, cwd=repo_never)["decision"], "ALLOW")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "adb uninstall com.example.app"}}, cwd=repo_never)["decision"], "ASK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "adb shell pm clear com.example.app"}}, cwd=repo_never)["decision"], "ASK")
            self.assertEqual(pts.evaluate_payload({"tool_name": "run_command", "tool_input": {"CommandLine": "adb shell monkey -p com.example 500"}}, cwd=repo_never)["decision"], "BLOCK")

    def test_08_mcp_batch_friendliness_and_companion_workspaces(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            root = Path(tmp)
            repo = _make_android_repo(root / "app-repo")
            comp = root / "shared-kmp"
            comp.mkdir(parents=True)
            (comp / "Lib.kt").write_text("class Lib\n", encoding="utf-8")

            # Secret-free MCP reads and batched create_*/update_*/comment_* writes pass freely with ALLOW
            for mcp_tool, args in (
                ("mcp_linear_list_issues", {"team": "AND"}),
                ("mcp_linear_create_issue", {"title": "Fix bug", "description": "Clean description"}),
                ("mcp_linear_update_issue", {"id": "AND-42", "state": "In Progress"}),
                ("mcp_github_comment_issue", {"issue": 12, "body": "Verified locally"}),
                ("call_mcp_tool", {"Name": "create_issue", "Arguments": {"title": "Story 1"}}),
            ):
                r = pts.evaluate_payload({"tool_name": mcp_tool, "tool_input": args}, cwd=repo)
                self.assertEqual(r["decision"], "ALLOW", mcp_tool)

            # Destructive MCP asks; secret-bearing MCP blocks
            r_del = pts.evaluate_payload({"tool_name": "mcp_linear_delete_issue", "tool_input": {"id": "AND-9"}}, cwd=repo)
            self.assertEqual(r_del["decision"], "ASK")

            gh_pat = "ghp_" + "1234567890abcdef1234567890abcdef123456"
            r_leak = pts.evaluate_payload(
                {"tool_name": "mcp_linear_create_issue", "tool_input": {"title": "Leak", "body": f"token={gh_pat}"}},
                cwd=repo,
            )
            self.assertEqual(r_leak["decision"], "BLOCK")
            self.assertEqual(r_leak["code"], "SECRET_DETECTED")

            # Companion workspace registration allows writes inside companion but blocks companion .env
            add_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "companion_workspaces.py"),
                    "add",
                    str(comp),
                    "--label",
                    "shared-kmp",
                    "--repo",
                    str(repo),
                    "--source",
                    "developer_terminal",
                    "--proof-reference",
                    "approved",
                    "--json",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(add_proc.returncode, 0, add_proc.stderr)
            r_comp_ok = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": str(comp / "Lib.kt"), "CodeContent": "class Lib2\n"}},
                cwd=repo,
            )
            self.assertEqual(r_comp_ok["decision"], "ALLOW")
            r_comp_env = pts.evaluate_payload(
                {"tool_name": "write_to_file", "tool_input": {"TargetFile": str(comp / ".env"), "CodeContent": "A=1\n"}},
                cwd=repo,
            )
            self.assertEqual(r_comp_env["decision"], "BLOCK")


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PreToolSafetyTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
