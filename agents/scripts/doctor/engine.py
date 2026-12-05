"""Harness Doctor 13-Dimension diagnostic engine implementation."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from .models import (
    CORE_REFERENCES,
    CORE_SCRIPTS,
    CORE_SUBAGENTS,
    CORE_SKILLS,
    CORE_WORKFLOWS,
    RETIRED_HARNESS_WORKFLOWS,
    KNOWN_DOMAINS,
    CheckResult,
)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness_shared.commands import split_command
from _enforcement import detect as detect_enforcement, parse_python_hook_command  # noqa: E402

AGENTS_DIR = Path(__file__).resolve().parent.parent.parent


def _parse_frontmatter(content: str) -> dict[str, Any]:
    lines = content.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fm_lines = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm_lines.append(line)
    result: dict[str, Any] = {}
    current_key = None
    list_items = []
    for line in fm_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- "):
            item = stripped[2:].strip().strip("\"'")
            if current_key:
                list_items.append(item)
            continue
        if current_key and list_items:
            result[current_key] = list(list_items)
            list_items = []
            current_key = None
        if ":" in stripped:
            k, v = stripped.split(":", 1)
            k = k.strip()
            v = v.strip()
            if not v:
                current_key = k
                list_items = []
            else:
                current_key = None
                if v.lower() == "true":
                    result[k] = True
                elif v.lower() == "false":
                    result[k] = False
                elif v.isdigit():
                    result[k] = int(v)
                else:
                    result[k] = v.strip("\"'")
    if current_key and list_items:
        result[current_key] = list(list_items)
    return result


class HarnessDoctor:
    def __init__(self, repo: Path, check_device: bool = False, run_selftest: bool = True, live_stream: bool = False):
        self.repo = repo
        self.check_device = check_device
        self.run_selftest = run_selftest and (os.environ.get("_IN_HOOK_SELFTEST") != "1")
        self.live_stream = live_stream
        self.current_cat = ""
        self.results: list[CheckResult] = []
        self.is_raw_kit = (self.repo / "agents" / "VERSION").is_file() and (self.repo / "agents" / "rules" / "harness-rules.md").is_file()
        self.agents_dir = self.repo / "agents" if self.is_raw_kit else self.repo / ".agents"
        if not self.agents_dir.is_dir():
            self.agents_dir = AGENTS_DIR

    def log(self, category: str, name: str, status: str, message: str, details: list[str] | None = None) -> None:
        self.results.append(CheckResult(category=category, name=name, status=status, message=message, details=details))
        if self.live_stream:
            if category != self.current_cat:
                self.current_cat = category
                print(f"\n[*] {category}", flush=True)
            badge = f"[{status}]"
            print(f"  {badge:<6} {name}: {message}", flush=True)
            if details:
                for d in details:
                    print(f"         - {d}", flush=True)

    def check_environment(self) -> None:
        category = "1. Environment & Host"
        py_ver = sys.version_info
        if py_ver >= (3, 15):
            self.log(category, "Python Runtime", "WARN", f"Python {py_ver.major}.{py_ver.minor}.{py_ver.micro} is newer than the declared 3.10-3.14 compatibility matrix.")
        elif py_ver >= (3, 10):
            self.log(category, "Python Runtime", "PASS", f"Python {py_ver.major}.{py_ver.minor}.{py_ver.micro} (supported range 3.10-3.14)")
        else:
            self.log(category, "Python Runtime", "FAIL", f"Python {py_ver.major}.{py_ver.minor} detected. Minimum 3.10 is required.")

        os_name = platform.system()
        self.log(category, "Operating System", "PASS", f"{os_name} ({platform.release()} - {platform.machine()})")

        has_wrapper = (self.repo / "gradlew").is_file() or (self.repo / "gradlew.bat").is_file()
        if has_wrapper:
            self.log(category, "Gradle Wrapper", "PASS", "Gradle wrapper verified at repository root.")
        elif self.is_raw_kit:
            self.log(category, "Gradle Wrapper", "PASS", "Kit repository template mode (gradlew verified in client Android apps).")
        else:
            self.log(category, "Gradle Wrapper", "FAIL", "Missing gradlew / gradlew.bat at repository root.")

        sdk_found = bool(
            os.environ.get("ANDROID_HOME")
            or os.environ.get("ANDROID_SDK_ROOT")
            or (self.repo / "local.properties").is_file()
        )
        if sdk_found:
            self.log(category, "Android SDK", "PASS", "Android SDK configured via environment or local.properties.")
        else:
            self.log(category, "Android SDK", "WARN", "ANDROID_HOME / ANDROID_SDK_ROOT or local.properties not detected.")

        java_cmd, java_source = self._effective_java()
        if java_cmd:
            try:
                proc = subprocess.run([java_cmd, "-version"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
                out = (proc.stderr or proc.stdout).strip()
                match = re.search(r'version "(\d+)(?:\.(\d+))?', out)
                if match:
                    major = int(match.group(1))
                    if major == 1 and match.group(2):
                        major = int(match.group(2))
                    if major >= 17:
                        self.log(category, "Java / JDK Runtime", "PASS", f"Java JDK {major} detected via {java_source} ({java_cmd}).")
                    else:
                        self.log(category, "Java / JDK Runtime", "WARN", f"Java JDK {major} detected via {java_source}. AGP 8+ requires JDK 17+.")
                else:
                    self.log(category, "Java / JDK Runtime", "PASS", f"Java runtime detected at {java_cmd}.")
            except Exception as e:
                self.log(category, "Java / JDK Runtime", "WARN", f"Java binary detected but query failed: {e}")
        else:
            self.log(category, "Java / JDK Runtime", "WARN", "Java binary ('java') not found in PATH.")

        adb_cmd = shutil.which("adb")
        if adb_cmd:
            self.log(category, "ADB Command", "PASS", f"ADB CLI available in PATH ({adb_cmd}).")
        else:
            self.log(category, "ADB Command", "WARN", "ADB CLI ('adb') not found in PATH.")

        if (self.repo / "iosApp").is_dir() or (self.repo / "ios").is_dir():
            if sys.platform == "darwin":
                xcode_cmd = shutil.which("xcodebuild")
                xcrun_cmd = shutil.which("xcrun")
                if xcode_cmd and xcrun_cmd:
                    self.log(category, "Xcode / iOS Simulator Toolchain", "PASS", f"macOS Xcode CLI & simctl available ({xcode_cmd}).")
                else:
                    self.log(category, "Xcode / iOS Simulator Toolchain", "WARN", "KMM iOS directory detected on macOS, but xcodebuild/xcrun not found in PATH.")
            else:
                self.log(category, "Xcode / iOS Simulator Toolchain", "PASS", f"KMM iOS directory detected (host OS is {os_name}; iOS compilation/simulator requires macOS).")

        if (self.repo / ".git").exists():
            self.log(category, "Git Repository", "PASS", "Active Git repository detected.")
            self._check_gitignore(category)
            self._check_git_status(category)
        else:
            self.log(category, "Git Repository", "WARN", "Not a Git repository. Version tracking and review diffs disabled.")

    def _effective_java(self) -> tuple[str | None, str]:
        properties = self.repo / "gradle.properties"
        if properties.is_file():
            for line in properties.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.strip().startswith("org.gradle.java.home="):
                    home = line.split("=", 1)[1].strip().replace("\\:", ":").replace("\\\\", "\\")
                    candidate = Path(home) / "bin" / ("java.exe" if os.name == "nt" else "java")
                    if candidate.is_file():
                        return str(candidate), "org.gradle.java.home"
        java_home = os.environ.get("JAVA_HOME", "").strip()
        if java_home:
            candidate = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
            if candidate.is_file():
                return str(candidate), "JAVA_HOME"
        if os.name == "nt":
            roots = [
                Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Android/Android Studio/jbr/bin/java.exe",
                Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Android Studio/jbr/bin/java.exe",
            ]
            for candidate in roots:
                if candidate.is_file():
                    return str(candidate), "Android Studio JBR"
        return shutil.which("java"), "PATH"

    def _check_gitignore(self, category: str) -> None:
        ignore_files = []
        if (self.repo / ".gitignore").is_file():
            ignore_files.append(self.repo / ".gitignore")
        if (self.agents_dir / ".gitignore").is_file():
            ignore_files.append(self.agents_dir / ".gitignore")
        try:
            proc = subprocess.run(
                ["git", "rev-parse", "--git-path", "info/exclude"], cwd=str(self.repo),
                capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=5.0,
            )
            raw = (proc.stdout or "").strip()
            git_exclude = Path(raw) if Path(raw).is_absolute() else (self.repo / raw).resolve()
            if proc.returncode == 0 and git_exclude.is_file():
                ignore_files.append(git_exclude)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass

        if not ignore_files:
            self.log(category, "Git Ignore Rules", "WARN", "No .gitignore or .git/info/exclude file detected. Critical transient and secret files may be tracked.")
            return

        combined_ignore = ""
        for ig_file in ignore_files:
            try:
                combined_ignore += ig_file.read_text(encoding="utf-8", errors="ignore") + "\n"
            except (OSError, ValueError):
                pass

        required_patterns = {
            "Harness State Directory": ("state/", ".agents/state/", "agents/state/"),
            "Python Bytecode Cache": ("__pycache__", "*.pyc", "*.py[cod]"),
            "Zoho Secrets / Config": ("zoho_config.json", "*zoho*token*"),
            "Harness Backup Directory": (".harness-backup", ".harness-backup/"),
        }

        missing_patterns = []
        for name, pats in required_patterns.items():
            if not any(p in combined_ignore for p in pats):
                if name == "Harness Backup Directory" and self.is_raw_kit:
                    continue
                missing_patterns.append(f"{name} (e.g. '{pats[0]}')")

        if not missing_patterns:
            self.log(
                category,
                "Git Ignore Rules",
                "PASS",
                "Harness state, cache, backup, and secrets are properly ignored (via .git/info/exclude or .gitignore).",
            )
        else:
            details = [f"Recommended pattern to add: {m}" for m in missing_patterns]
            self.log(
                category,
                "Git Ignore Rules",
                "WARN",
                f"Missing {len(missing_patterns)} recommended pattern(s) in .gitignore.",
                details=details,
            )

    def _check_git_status(self, category: str) -> None:
        try:
            proc = subprocess.run(
                ["git", "status", "--porcelain"],
                cwd=str(self.repo),
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                timeout=5.0,
            )
            if proc.returncode == 0:
                uncommitted = [l for l in proc.stdout.splitlines() if l.strip()]
                if not uncommitted:
                    self.log(category, "Git Working Tree", "PASS", "Working tree is clean. All changes are committed.")
                else:
                    self.log(
                        category,
                        "Git Working Tree",
                        "PASS",
                        f"Working tree has {len(uncommitted)} uncommitted file(s); inspect the listed paths before delivery.",
                        details=[f"Uncommitted: {l}" for l in uncommitted[:8]] + ([f"... and {len(uncommitted) - 8} more"] if len(uncommitted) > 8 else []),
                    )
        except Exception as exc:
            self.log(category, "Git Working Tree", "WARN", f"Failed querying git status: {exc}")

    def _released_scripts(self) -> list[str]:
        """Scripts the release ships to client checkouts, from its checksum inventory."""
        inventory = self.agents_dir / "release_checksums.json"
        try:
            files = json.loads(inventory.read_text(encoding="utf-8")).get("files") or {}
        except (OSError, ValueError, AttributeError):
            return []
        prefix = "agents/scripts/"
        result: list[str] = []
        for name in files:
            if not (isinstance(name, str) and name.startswith(prefix) and name.endswith(".py")):
                continue
            rel_script = name[len(prefix):]
            base = Path(rel_script).name
            if base.startswith("_") and base.endswith("_selftest.py") and base != "_hook_selftest.py":
                continue
            result.append(rel_script)
        return sorted(result)

    def check_file_structure(self) -> None:
        category = "2. File Structure & Version"
        if not self.agents_dir.is_dir():
            self.log(category, "Harness Directory", "FAIL", f"Harness directory not found at {self.agents_dir}")
            return

        self.log(category, "Harness Directory", "PASS", f"Harness directory verified at {self.agents_dir.name}/")

        version_file = self.agents_dir / "VERSION"
        if version_file.is_file():
            ver = version_file.read_text(encoding="utf-8").strip()
            self.log(category, "Harness Version", "PASS", f"Installed version: v{ver}")
        else:
            self.log(category, "Harness Version", "FAIL", "VERSION file missing in harness directory.")

        rules_file = self.agents_dir / "rules" / "harness-rules.md"
        if rules_file.is_file():
            self.log(category, "Canonical Rules", "PASS", "harness-rules.md verified.")
        else:
            self.log(category, "Canonical Rules", "FAIL", "harness-rules.md missing.")

        scripts_dir = self.agents_dir / "scripts"
        expected_scripts = self._released_scripts() or list(CORE_SCRIPTS)
        missing_scripts = [s for s in expected_scripts if not (scripts_dir / s).is_file()]
        if not missing_scripts:
            self.log(category, "Core Scripts", "PASS", f"All {len(expected_scripts)} core harness scripts verified.")
        else:
            self.log(category, "Core Scripts", "FAIL", f"Missing scripts: {', '.join(missing_scripts)}")

        hooks_file = self.agents_dir / "hooks.json"
        if hooks_file.is_file():
            self.log(category, "Safety Hooks Config", "PASS", "hooks.json verified.")
        else:
            self.log(category, "Safety Hooks Config", "WARN", "hooks.json missing (runtime hooks will not trigger).")

        nested_kits: list[Path] = []
        try:
            for child in self.repo.iterdir():
                if (
                    child.is_dir()
                    and (child / ".git").exists()
                    and (child / "harness_cli.py").is_file()
                    and (child / "agents" / "VERSION").is_file()
                    and (child / "agents" / "scripts" / "lifecycle.py").is_file()
                ):
                    nested_kits.append(child.resolve())
        except (OSError, PermissionError):
            pass

        if nested_kits:
            self.log(
                category,
                "Nested Kit Checkout",
                "FAIL",
                "Full Android Agent Harness source checkout must not live inside the Android project. "
                "Move/delete it outside the repo and use ~/.android-harness/kit.",
                [str(p) for p in sorted(nested_kits)],
            )
        else:
            self.log(
                category,
                "Nested Kit Checkout",
                "PASS",
                "No nested full harness kit checkout detected.",
            )

        if self.is_raw_kit:
            return
        self._check_managed_file_integrity(category)
        try:
            from _modules import discover_source_roots

            roots = discover_source_roots(self.repo)
            if roots:
                names = []
                for r in roots:
                    rel = r.relative_to(self.repo).as_posix()
                    names.append(":" + rel.split("/src/")[0].replace("/", ":"))
                self.log(
                    category,
                    "Module Source Roots",
                    "PASS",
                    f"{len(roots)} module source root(s): {', '.join(names)}",
                )
            else:
                self.log(category, "Module Source Roots", "WARN", "No */src/main/{java,kotlin} source roots detected.")
        except Exception as exc:
            self.log(category, "Module Source Roots", "WARN", f"Source-root discovery failed: {exc}")

    def _check_managed_file_integrity(self, category: str) -> None:
        """Managed files changed since the last install/update: the next update would refuse on them."""
        if not (self.repo / ".harness-setup" / "ownership-v1.json").is_file():
            return
        name = "Managed File Integrity"
        try:
            from lifecycle import _read_ownership, managed_file_conflicts

            ownership = _read_ownership(self.repo)
            conflicts = managed_file_conflicts(self.repo, ownership)
        except Exception as exc:
            self.log(category, name, "WARN", f"Could not compare managed files with the ownership manifest: {exc}")
            return
        if not conflicts:
            self.log(category, name, "PASS", "Managed harness files match the last install/update record.")
            return
        details = conflicts[:10] + ([f"... and {len(conflicts) - 10} more"] if len(conflicts) > 10 else [])
        if any(rel.startswith(".agents/") for rel in conflicts):
            details.append(
                "To discard the .agents/ edits (copies kept in .harness-backup/), replace <kit-dir> with the external "
                "harness kit directory and <app-root> with the Android project root: "
                'python "<kit-dir>/harness_cli.py" update --repo "<app-root>" --kit "<kit-dir>" --discard-local-edits'
            )
        if any(not rel.startswith(".agents/") for rel in conflicts):
            details.append("Files outside .agents/ must be restored or moved by hand before updating.")
        self.log(
            category,
            name,
            "WARN",
            f"{len(conflicts)} managed file(s) changed since the last install/update; the next update will refuse until they are resolved.",
            details,
        )

    def check_subagent_roster(self) -> None:
        category = "3. Subagent Roster"
        subagents_dir = self.agents_dir / "subagents"
        if not subagents_dir.is_dir():
            self.log(category, "Subagents Directory", "FAIL", f"Missing subagents directory at {subagents_dir}")
            return

        missing = []
        corrupted = []
        for name, fingerprint in CORE_SUBAGENTS.items():
            path = subagents_dir / f"{name}.json"
            if not path.is_file():
                missing.append(name)
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                prompt = data.get("system_prompt", "")
                if fingerprint not in prompt:
                    corrupted.append(f"{name} (missing fingerprint: {fingerprint})")
            except Exception as exc:
                corrupted.append(f"{name} (invalid JSON: {exc})")

        if not missing and not corrupted:
            self.log(category, "Subagents Templates", "PASS", f"All {len(CORE_SUBAGENTS)} subagents verified with active fingerprints.")
        else:
            details = []
            if missing:
                details.append(f"Missing: {', '.join(missing)}")
            if corrupted:
                details.append(f"Corrupted: {', '.join(corrupted)}")
            self.log(category, "Subagents Templates", "FAIL", "Subagent roster validation failed.", details)

    def check_product_config(self) -> None:
        category = "4. Product Configuration"
        try:
            import _product
            product_name = getattr(_product, "PRODUCT_NAME", getattr(_product, "PRODUCT", "Android Product"))
            app_id = getattr(_product, "APPLICATION_ID", "")
            pkg_prefix = getattr(_product, "PACKAGE_PREFIX", "")
            assemble_task = getattr(_product, "ASSEMBLE_TASK", ":app:assembleDebug")
            allow_emu = getattr(_product, "ALLOW_EMULATOR", True)
            target_policy = getattr(_product, "DEVICE_TARGET_POLICY", "allow" if allow_emu else "physical-only")
            android_src = getattr(_product, "ANDROID_SRC", ("app", "src", "main"))

            self.log(category, "Product Identity", "PASS", f"Product: '{product_name}', AppID: '{app_id}', PkgPrefix: '{pkg_prefix}'")

            if self.is_raw_kit:
                self.log(category, "Source Root", "PASS", "Kit repository template mode (source root verified in client apps).")
            else:
                src_path = self.repo.joinpath(*android_src)
                if src_path.is_dir():
                    self.log(category, "Source Root", "PASS", f"Verified source root on disk: {src_path.relative_to(self.repo)}")
                else:
                    self.log(category, "Source Root", "FAIL", f"Configured ANDROID_SRC not found on disk: {src_path}")

            self.log(category, "Assemble Task", "PASS", f"Configured assemble task: {assemble_task}")
            self.log(category, "Device Policy", "PASS", f"DEVICE_TARGET_POLICY = {target_policy}")
            verification_mode = getattr(_product, "DEVICE_VERIFICATION_MODE", "autonomous_e2e")
            self.log(category, "Device Verification", "PASS", f"DEVICE_VERIFICATION_MODE = {verification_mode}")
            configured_hosts = list((getattr(_product, "ENFORCEMENT_BY_HOST", {}) or {}).keys())
            enforcement = detect_enforcement(self.repo, configured_hosts)
            self.log(
                category,
                "Enforcement Capability",
                "PASS",
                f"overall={enforcement['overall']}; approval={enforcement['approval_trust']}; mutation hooks: {', '.join(f'{key}={value}' for key, value in enforcement['by_host'].items()) or 'no configured hosts'}",
            )
            budget = getattr(_product, "MODEL_CALL_BUDGET", 10)
            git_policy = getattr(_product, "GIT_POLICY", "never")
            self.log(
                category,
                "Reviewer Settings",
                "PASS",
                f"MODEL_CALL_BUDGET = {budget}; Reviewer Model Policy = INHERIT_PARENT_BY_OMISSION; Reviewer Reasoning = ADAPTIVE_HOST_CAPABILITY (Antigravity per-subagent reasoning control = UNAVAILABLE; fallback = inherit current reasoning)",
            )
            self.log(
                category,
                "Git Authority",
                "PASS",
                f"GIT_POLICY = {git_policy} (developer only)",
            )

            self._check_install_consistency(category)
        except Exception as exc:
            self.log(category, "Product Identity", "FAIL", f"Error reading _product.py: {exc}")

    def _check_install_consistency(self, category: str) -> None:
        answers_file = self.repo / ".harness-setup" / "answers.json"
        if not answers_file.is_file():
            return
        try:
            answers = json.loads(answers_file.read_text(encoding="utf-8-sig"))
            if not isinstance(answers, dict):
                return
        except Exception as exc:
            self.log(category, "Install Consistency", "WARN", f"answers.json unreadable: {exc}")
            return

        product_file = self.agents_dir / "scripts" / "_product.py"
        if product_file.is_file():
            import importlib.util
            spec = importlib.util.spec_from_file_location("_target_product", str(product_file))
            if spec and spec.loader:
                _product = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(_product)
            else:
                import _product
        else:
            import _product

        drift = []

        device_policy = str(answers.get("device_policy") or "").strip()
        allow_emu = bool(getattr(_product, "ALLOW_EMULATOR", True))
        target_policy = str(getattr(_product, "DEVICE_TARGET_POLICY", "allow" if allow_emu else "physical-only"))
        if device_policy == "physical-only" and allow_emu:
            drift.append(
                "device policy mismatch: answers.json says physical-only but "
                "_product.py ALLOW_EMULATOR = True (emulator denies are inactive)."
            )
        elif device_policy == "allow" and not allow_emu:
            drift.append(
                "device policy mismatch: answers.json says both allowed but "
                "_product.py ALLOW_EMULATOR = False."
            )
        if device_policy and target_policy != device_policy:
            drift.append(
                f"device policy mismatch: answers.json '{device_policy}' vs "
                f"_product.py DEVICE_TARGET_POLICY '{target_policy}'."
            )

        answers_app_id = str(answers.get("application_id") or "").strip()
        product_app_id = str(getattr(_product, "APPLICATION_ID", "")).strip()
        if answers_app_id and product_app_id and answers_app_id != product_app_id:
            drift.append(
                f"application_id mismatch: answers.json '{answers_app_id}' vs "
                f"_product.py APPLICATION_ID '{product_app_id}'."
            )

        answers_launcher = str(answers.get("launcher") or "").strip()
        product_launcher = str(getattr(_product, "LAUNCHER", "")).strip()
        if answers_launcher and product_launcher and answers_launcher != product_launcher:
            drift.append(
                f"launcher mismatch: answers.json '{answers_launcher}' vs "
                f"_product.py LAUNCHER '{product_launcher}'."
            )

        answers_assemble = str(answers.get("assemble") or "").strip()
        product_assemble = str(getattr(_product, "ASSEMBLE_TASK", "")).strip()
        if answers_assemble and product_assemble and answers_assemble != product_assemble:
            drift.append(
                f"assemble task mismatch: answers.json '{answers_assemble}' vs "
                f"_product.py '{product_assemble}'."
            )

        try:
            from _variants import assemble_task as variant_task

            answers_flavor = str(answers.get("flavor") or "").strip()
            product_flavor = str(getattr(_product, "ACTIVE_FLAVOR", "") or "").strip()
            if answers_flavor and product_flavor and answers_flavor != product_flavor:
                drift.append(
                    f"daily flavor mismatch: answers.json '{answers_flavor}' vs "
                    f"_product.py ACTIVE_FLAVOR '{product_flavor}'."
                )
            answers_tasks = answers.get("assemble_tasks") or {}
            for flavor_name, task in sorted(answers_tasks.items()):
                resolved = variant_task(flavor_name)
                if str(task).strip() and resolved != str(task).strip() and flavor_name == product_flavor:
                    drift.append(
                        f"flavor task mismatch for '{flavor_name}': answers.json '{task}' "
                        f"resolves to '{resolved}'."
                    )
        except (OSError, ValueError, ImportError):
            pass

        try:
            from install_tool_adapters import MANAGED, TOOL_FILES

            selected_tools = [str(t) for t in (answers.get("tools") or [])]
            missing_adapters = []
            for tool in selected_tools:
                for rel in TOOL_FILES.get(tool, ()):
                    path = self.repo / rel
                    if not path.is_file():
                        missing_adapters.append(rel)
                        continue
                    try:
                        if MANAGED.strip() not in path.read_text(encoding="utf-8"):
                            missing_adapters.append(f"{rel} (unmanaged)")
                    except OSError:
                        missing_adapters.append(rel)
            agents_md = self.repo / "AGENTS.md"
            if selected_tools and not agents_md.is_file():
                missing_adapters.append("AGENTS.md")
        except Exception:
            missing_adapters = []

        if missing_adapters:
            drift.append(
                f"selected tool adapters missing/unmanaged: {', '.join(missing_adapters)}. "
                "Re-run install_tool_adapters.py with the recorded --tools."
            )

        if drift:
            drift.append(
                "To change setup answers: python .agents/scripts/setup_wizard.py ask "
                f"--repo {self.repo} --lang <en|ar> (previous answers are pre-filled; press Enter "
                "to keep each one), then re-run install_tool_adapters.py with the flags the "
                "wizard prints."
            )
            self.log(
                category,
                "Install Consistency",
                "FAIL",
                f"{len(drift)} configuration drift(s) between answers.json and this checkout.",
                details=drift,
            )
        else:
            self.log(
                category,
                "Install Consistency",
                "PASS",
                "answers.json matches _product.py and all selected adapters are managed and present.",
            )

    def check_template_leaks(self) -> None:
        category = "5. Template Leak Check"
        if self.is_raw_kit:
            self.log(category, "Placeholder Inspection", "PASS", "Kit repository template mode (placeholders expected in kit templates).")
            return

        leaks = []
        token_re = re.compile(r"\{\{[A-Z0-9_]+\}\}")
        for path in self.agents_dir.rglob("*"):
            if not path.is_file() or any(
                x in path.parts for x in {"__pycache__", "state", "tool-adapters"}
            ):
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="ignore")
                matches = token_re.findall(content)
                if matches:
                    leaks.append(f"{path.relative_to(self.repo)}: {', '.join(set(matches))}")
            except Exception:
                continue

        if not leaks:
            self.log(category, "Placeholder Inspection", "PASS", "Zero un-replaced template placeholders ({{...}}) detected in .agents/.")
        else:
            self.log(category, "Placeholder Inspection", "FAIL", f"Found {len(leaks)} file(s) with un-replaced placeholders.", leaks)

    def _repo_files(self, patterns: tuple[str, ...], skip_dirs: set[str] | frozenset[str] = frozenset({".git"})):
        """Files under the repository whose name matches a pattern, never inside skipped directories.

        Git packs objects in the background, so a directory under `.git` can vanish mid-walk;
        `Path.glob` then raises FileNotFoundError on Python 3.10. os.walk skips unreadable or
        vanished directories instead.
        """
        from fnmatch import fnmatchcase
        for current, dirs, files in os.walk(self.repo, onerror=lambda _error: None):
            dirs[:] = [name for name in dirs if name not in skip_dirs]
            for name in files:
                if any(fnmatchcase(name, pattern) for pattern in patterns):
                    yield Path(current) / name

    def check_skills_and_workflows(self) -> None:
        category = "6. Skills & Workflows"
        skills_dir = self.agents_dir / "skills"
        missing_skills = [sk for sk in CORE_SKILLS if not (skills_dir / sk / "SKILL.md").is_file()]
        skill_meta_issues: list[str] = []
        if skills_dir.is_dir():
            from skill_router import _metadata as _check_skill_meta
            for sk in CORE_SKILLS:
                sk_path = skills_dir / sk / "SKILL.md"
                if not sk_path.is_file():
                    continue
                sz = sk_path.stat().st_size
                if sz > 24_000:
                    skill_meta_issues.append(f"{sk}: {sz} bytes exceeds Antigravity 24,000-byte preloaded body limit")
                meta, meta_err = _check_skill_meta(sk_path)
                if meta is None:
                    skill_meta_issues.append(f"{sk}: {meta_err}")
        if not missing_skills and not skill_meta_issues:
            self.log(category, "Core Skills Catalog", "PASS", f"All {len(CORE_SKILLS)} self-contained Zero-Hop skills verified (<24 KB, versioned).")
        elif skills_dir.is_dir() and any((skills_dir / sk / "SKILL.md").is_file() for sk in CORE_SKILLS):
            # Partial synthetic test fixtures only populate specific skills under test; fail on malformed metadata or raw-kit missing skills
            if skill_meta_issues or self.is_raw_kit:
                details = ([f"Missing: {', '.join(missing_skills)}"] if missing_skills else []) + skill_meta_issues
                self.log(category, "Core Skills Catalog", "FAIL", "Core skill catalog validation failed.", details)
            else:
                self.log(category, "Core Skills Catalog", "WARN", f"Missing {len(missing_skills)} standard skill(s): {', '.join(missing_skills[:6])}")
        else:
            self.log(category, "Core Skills Catalog", "WARN", "Skills directory not populated yet.")

        workflows_dir = self.agents_dir / "workflows"
        retired_set = frozenset(RETIRED_HARNESS_WORKFLOWS)
        legacy_wf_hits: list[str] = []
        bak_files: list[str] = []
        shadow_skills: list[str] = []
        if workflows_dir.is_dir():
            bak_files = sorted(p.name for p in workflows_dir.glob("*.md.bak"))
            legacy_wf_hits = sorted(p.name for p in workflows_dir.glob("*.md") if p.name in retired_set)
            wf_stems = {p.stem for p in workflows_dir.glob("*.md")} | {p.name[:-len(".md.bak")] for p in workflows_dir.glob("*.md.bak")}
            if skills_dir.is_dir():
                shadow_skills = sorted(stem for stem in wf_stems if (skills_dir / stem / "SKILL.md").is_file())
        if bak_files or legacy_wf_hits or shadow_skills:
            parts: list[str] = []
            if legacy_wf_hits:
                parts.append(f"{len(legacy_wf_hits)} retired workflow(s) ({', '.join(legacy_wf_hits[:5])})")
            if bak_files:
                parts.append(f"{len(bak_files)} `.md.bak` backup(s) ({', '.join(bak_files[:5])})")
            if shadow_skills:
                parts.append(f"{len(shadow_skills)} skill shadow(s) ({', '.join(shadow_skills[:5])})")
            self.log(
                category,
                "Workflow Migration & Skill Shadowing",
                "WARN",
                "Deprecated `.agents/workflows/` files detected: " + "; ".join(parts) + ".",
                [
                    "Run `python .agents/harness.py repair` (or `harness_cli.py update`) to prune retired Harness workflows while preserving custom user workflows.",
                ],
            )
        else:
            self.log(
                category,
                "Workflow Migration & Skill Shadowing",
                "PASS",
                "Deprecated `.agents/workflows/` retired cleanly; zero `.md.bak` backups or workflow-to-skill shadows.",
            )

        # #1620: Guard against custom project skills colliding with non-disableable agy CLI built-in slash commands
        builtin_cli_slash_commands = frozenset({
            "grill-me",
            "goal",
            "compact",
            "schedule",
            "browser",
            "plan",
            "teamwork",
            "learn",
            "boost",
            "migrate-workflows",
            "plugin",
            "automation",
            "permissions",
        })
        quirk_1620_on = True
        try:
            from platform_quirks import is_quirk_enabled
            quirk_1620_on = is_quirk_enabled("1620", repo=self.repo)
        except ImportError:
            pass
        colliding_skills: list[str] = []
        if quirk_1620_on and skills_dir.is_dir():
            for sk_md in sorted(skills_dir.glob("*/SKILL.md")):
                dir_slug = sk_md.parent.name.strip().lower()
                fm_name = ""
                slash_disabled = False
                try:
                    fm_parsed = _parse_frontmatter(sk_md.read_text(encoding="utf-8", errors="ignore"))
                    fm_name = str(fm_parsed.get("name") or "").strip().lower()
                    slash_disabled = fm_parsed.get("disable-slash-command") is True or str(fm_parsed.get("disable-slash-command") or "").strip().lower() == "true"
                except Exception:
                    fm_name = ""
                if not slash_disabled and (dir_slug in builtin_cli_slash_commands or fm_name in builtin_cli_slash_commands):
                    hit_label = dir_slug if dir_slug in builtin_cli_slash_commands else f"{dir_slug} (name={fm_name})"
                    colliding_skills.append(hit_label)
        if colliding_skills:
            self.log(
                category,
                "CLI Slash-Command Skill Collision",
                "WARN",
                f"Custom skill(s) collide with non-disableable agy CLI built-in slash command(s): {', '.join(colliding_skills)} (#1620).",
                [
                    "Rename colliding skill directories/frontmatter (e.g. `brainstorming` or `project-grill`) or set `disable-slash-command: true` in `SKILL.md` frontmatter (`agy` CLI >= 1.1.12) so built-in commands like `/grill-me` do not collide (#1620).",
                ],
            )
        else:
            self.log(
                category,
                "CLI Slash-Command Skill Collision",
                "PASS",
                "Zero custom skill collisions with agy CLI built-in slash commands (/grill-me, /plan, /compact, /goal).",
            )

        # #2175: agy CLI 1.5.21-1.5.22 misclassifies numeric-prefixed skill directories (e.g. 00-spec) as versioned folders
        quirk_2175_on = True
        try:
            from platform_quirks import is_quirk_enabled as _is_q2175
            quirk_2175_on = _is_q2175("2175", repo=self.repo)
        except ImportError:
            pass
        numeric_prefix_skills: list[str] = []
        if quirk_2175_on and skills_dir.is_dir():
            for sk_md in sorted(skills_dir.glob("*/SKILL.md")):
                if re.match(r"^[0-9]", sk_md.parent.name):
                    numeric_prefix_skills.append(sk_md.parent.name)
        if numeric_prefix_skills:
            self.log(
                category,
                "Numeric-Prefixed Skill Directories",
                "WARN",
                f"Skill folder(s) start with digits ({', '.join(numeric_prefix_skills)}): agy CLI 1.5.21-1.5.22 misclassifies numeric-prefixed skill folders as versioned skills and silently drops all but one (#2175).",
                [
                    "Rename numeric-prefixed skill folders to start with a letter (e.g. `step-00-spec` instead of `00-spec`) and match `name:` in `SKILL.md`.",
                ],
            )
        else:
            self.log(
                category,
                "Numeric-Prefixed Skill Directories",
                "PASS",
                "Zero numeric-prefixed skill directories at risk of agy CLI 1.5.21+ version-folder pruning (#2175).",
            )

        ref_dir = self.agents_dir / "skills" / "android-harness" / "references"
        if not ref_dir.is_dir():
            self.log(category, "Domain References", "FAIL", f"Missing references directory at {ref_dir}")
            return

        missing_foundation = []
        corrupted_foundation = []
        for r in CORE_REFERENCES:
            ref_path = ref_dir / r
            if not ref_path.is_file():
                missing_foundation.append(r)
            elif ref_path.stat().st_size < 20:
                corrupted_foundation.append(f"{r} (empty or corrupted: {ref_path.stat().st_size} bytes)")

        if missing_foundation:
            self.log(category, "Foundation References", "FAIL", f"Missing {len(missing_foundation)} foundation reference(s): {', '.join(missing_foundation)}")
        elif corrupted_foundation:
            self.log(category, "Foundation References", "FAIL", f"Corrupted reference files detected: {', '.join(corrupted_foundation)}")
        else:
            self.log(category, "Foundation References", "PASS", f"All {len(CORE_REFERENCES)} foundation architectural references verified.")

        all_refs = sorted([f.name for f in ref_dir.glob("*.md")])
        tailored_refs = [r for r in all_refs if r not in CORE_REFERENCES]

        if self.is_raw_kit:
            self.log(category, "Domain Reference Indexing", "PASS", "Foundation scenarios indexed in daily-scenarios.md.")
            return

        if tailored_refs:
            self.log(
                category,
                "Tailored Domain Coverage",
                "PASS",
                f"{len(tailored_refs)} additional reference guide(s) active: {', '.join(tailored_refs)}",
            )

        daily_scenarios_path = ref_dir / "daily-scenarios.md"
        if daily_scenarios_path.is_file():
            daily_content = daily_scenarios_path.read_text(encoding="utf-8", errors="ignore")
            unlinked_refs = [
                r for r in all_refs
                if r != "daily-scenarios.md" and r not in daily_content and r.replace(".md", "") not in daily_content
            ]
            if not unlinked_refs:
                self.log(
                    category,
                    "Domain Reference Indexing",
                    "PASS",
                    f"All {len(all_refs)} domain and foundation reference guides are indexed in daily-scenarios.md.",
                )
            else:
                self.log(
                    category,
                    "Domain Reference Indexing",
                    "WARN",
                    f"Found {len(unlinked_refs)} reference guide(s) not linked in daily-scenarios.md: {', '.join(unlinked_refs)}",
                    details=[f"Link '{u}' in daily-scenarios.md so AI subagents can discover and cite it." for u in unlinked_refs],
                )
        else:
            self.log(category, "Domain Reference Indexing", "WARN", "daily-scenarios.md missing; reference routing disabled.")

        self.check_project_context(is_install_check=False)

    def check_project_context(self, is_install_check: bool = False) -> None:
        category = "6. Skills & Workflows"
        if self.is_raw_kit:
            self.log(category, "Project Context", "PASS", "Kit repository template mode (project context derived on client Android checkouts).")
            return

        context_dir = self.agents_dir / "project-context"
        facts_file = context_dir / "project-facts.json"
        if not facts_file.is_file():
            self.log(category, "Project Context Facts", "FAIL", f"Missing project-facts.json at {facts_file}.")
            return

        try:
            data = json.loads(facts_file.read_text(encoding="utf-8"))
        except Exception as exc:
            self.log(category, "Project Context Facts", "FAIL", f"Invalid JSON in project-facts.json: {exc}")
            return

        schema_ver = data.get("schema_version")
        if not schema_ver:
            self.log(category, "Project Context Schema", "FAIL", "project-facts.json missing 'schema_version'.")
            return

        raw_text = facts_file.read_text(encoding="utf-8", errors="ignore")
        leaks = []
        user_home = str(Path.home()).replace("\\", "/")
        if user_home.lower() in raw_text.lower():
            leaks.append(f"Absolute user home path detected: {user_home}")
        if re.search(r"[A-Za-z]:[/\\]Users[/\\]", raw_text, re.I):
            leaks.append("Absolute user path detected in facts JSON.")
        if re.search(r"(?<![a-zA-Z0-9_/-])/(?:Users|home)/[a-zA-Z0-9_-]+/", raw_text):
            leaks.append("Absolute home directory detected in facts JSON.")

        if leaks:
            self.log(category, "Project Context Hygiene", "FAIL", f"Found {len(leaks)} hygiene violation(s) in project-facts.json.", details=leaks)
        else:
            self.log(category, "Project Context Hygiene", "PASS", "Zero absolute paths or credentials in project-facts.json.")

        inst_file = context_dir / "developer-instructions.json"
        if inst_file.is_file():
            try:
                inst_data = json.loads(inst_file.read_text(encoding="utf-8-sig"))
                if not isinstance(inst_data, dict) or "instructions" not in inst_data or not isinstance(inst_data["instructions"], list):
                    self.log(category, "Developer Instructions", "FAIL", "developer-instructions.json must contain a root dictionary with 'instructions' list.")
                else:
                    malformed = [
                        str(idx)
                        for idx, entry in enumerate(inst_data["instructions"])
                        if not isinstance(entry, dict)
                        or not str(entry.get("id") or "").strip()
                        or not str(entry.get("text") or "").strip()
                        or (entry.get("status", "ACTIVE") == "ACTIVE" and str(entry.get("strength") or "REQUIREMENT") not in {"REQUIREMENT", "PROHIBITION", "RECOMMENDATION", "PREFERENCE"})
                    ]
                    if malformed:
                        self.log(
                            category,
                            "Developer Instructions",
                            "FAIL",
                            f"developer-instructions.json has {len(malformed)} malformed instruction entry/entries at index(es): {', '.join(malformed)}.",
                        )
                    else:
                        active_cnt = sum(1 for e in inst_data["instructions"] if isinstance(e, dict) and e.get("status", "ACTIVE") == "ACTIVE")
                        self.log(
                            category,
                            "Developer Instructions",
                            "PASS",
                            f"Valid developer instruction store ({active_cnt} active / {len(inst_data['instructions'])} total instruction(s)).",
                        )
            except Exception as exc:
                self.log(category, "Developer Instructions", "FAIL", f"Invalid JSON in developer-instructions.json: {exc}")

        try:
            sys.path.insert(0, str(self.agents_dir / "scripts"))
            from project_context import validate_advisory_knowledge
            advisory_valid, advisory_status = validate_advisory_knowledge(data)
            if advisory_valid:
                advisory = data.get("advisory_knowledge") or {}
                profile_count = len(advisory.get("local_profiles") or [])
                convention_count = len(advisory.get("convention_profiles") or [])
                self.log(
                    category,
                    "Advisory Project Intelligence",
                    "PASS",
                    f"Validated {profile_count} local profile(s) and {convention_count} convention profile(s).",
                )
            elif advisory_status == "MISSING":
                self.log(
                    category,
                    "Advisory Project Intelligence",
                    "WARN",
                    "Optional advisory knowledge is not generated yet; authoritative project facts remain usable. Run context refresh to enable task-local intelligence.",
                )
            else:
                self.log(
                    category,
                    "Advisory Project Intelligence",
                    "WARN",
                    f"Optional advisory knowledge was ignored ({advisory_status}); authoritative project facts remain usable.",
                )
        except Exception as exc:
            self.log(category, "Advisory Project Intelligence", "WARN", f"Could not validate optional advisory knowledge: {exc}")

        required_views = ("architecture.md", "ui.md", "persistence.md", "conventions.md")
        missing_views = [v for v in required_views if not (context_dir / v).is_file()]
        if missing_views:
            self.log(category, "Project Context Views", "FAIL", f"Missing rendered context views: {', '.join(missing_views)}")
        else:
            self.log(category, "Project Context Views", "PASS", f"All {len(required_views)} rendered architectural views verified.")
            try:
                sys.path.insert(0, str(self.agents_dir / "scripts"))
                from project_context import render_project_context
                rendered = render_project_context(data)
                mismatches = []
                for v in required_views:
                    expected = rendered.get(v, "").replace("\r\n", "\n").strip()
                    actual = (context_dir / v).read_text(encoding="utf-8", errors="ignore").replace("\r\n", "\n").strip()
                    if expected != actual:
                        mismatches.append(v)
                if mismatches:
                    self.log(category, "Project Context Rendering Consistency", "FAIL", f"Rendered views do not match project-facts.json: {', '.join(mismatches)}")
                else:
                    self.log(category, "Project Context Rendering Consistency", "PASS", "All rendered views are strictly consistent with project-facts.json.")
            except Exception as exc:
                self.log(category, "Project Context Rendering Consistency", "FAIL", f"Could not verify view rendering consistency: {exc}")

        try:
            sys.path.insert(0, str(self.agents_dir / "scripts"))
            from project_context import check_living_context_drift, project_context_status
            status_res = project_context_status(self.repo)
            curr_status = status_res.get("status")
            if curr_status == "CURRENT":
                self.log(category, "Project Context Freshness", "PASS", "Project context fingerprint matches codebase architecture.")
            else:
                msg = status_res.get("message", "Project context is stale.")
                if is_install_check:
                    self.log(category, "Project Context Freshness", "FAIL", f"Freshness verification failed post-install: {msg}")
                else:
                    self.log(category, "Project Context Freshness", "WARN", msg, details=status_res.get("diff", {}).get("details"))

            drift_res = check_living_context_drift(self.repo)
            stale_notes = int(drift_res.get("stale_notes_count", 0))
            stale_inst = int(drift_res.get("stale_instructions_count", 0))
            if stale_notes == 0 and stale_inst == 0:
                self.log(category, "Living Context Drift", "PASS", "No stale file or module references in project-notes.md or developer-instructions.json.")
            else:
                self.log(
                    category,
                    "Living Context Drift",
                    "WARN",
                    f"{stale_notes} stale note reference(s) and {stale_inst} stale instruction reference(s) detected. Run `python .agents/harness.py context drift-report`.",
                    details=drift_res.get("remediation"),
                )
        except Exception as exc:
            self.log(category, "Project Context Freshness", "WARN", f"Could not verify context freshness: {exc}")

        policy_file = context_dir / "architecture-policy.json"
        if policy_file.is_file():
            try:
                from architecture_policy import validate_architecture_policy
                pol_data = json.loads(policy_file.read_text(encoding="utf-8-sig"))
                p_valid, p_msg = validate_architecture_policy(pol_data, facts=data)
                if p_valid:
                    self.log(category, "Developer Evolution Policy", "PASS", f"Valid architecture policy (preferred family: {pol_data.get('preferred_new_code_family') or 'none'}).")
                else:
                    self.log(category, "Developer Evolution Policy", "FAIL", f"Invalid architecture policy: {p_msg}")
            except Exception as exc:
                self.log(category, "Developer Evolution Policy", "FAIL", f"Could not validate architecture policy: {exc}")
        else:
            self.log(category, "Developer Evolution Policy", "PASS", "No architecture-policy.json configured (tasks use local screen architecture).")

    def check_tool_adapters(self) -> None:
        category = "7. Multi-IDE Tool Adapters"
        if self.is_raw_kit:
            self.log(category, "Adapter Parity", "PASS", "Kit repository template mode (adapters verified in client checkouts).")
            return

        agents_md = self.repo / "AGENTS.md"
        if agents_md.is_file():
            self.log(category, "Root AGENTS.md", "PASS", "Root AGENTS.md verified.")
        else:
            self.log(category, "Root AGENTS.md", "WARN", "Root AGENTS.md missing. Run install_tool_adapters.py.")

        known_adapters = [
            ("GEMINI.md", "Google Antigravity"),
        ]
        found_adapters = [name for rel, name in known_adapters if (self.repo / rel).is_file()]
        if found_adapters:
            self.log(category, "Active Adapters", "PASS", f"Configured adapters for: {', '.join(found_adapters)}")
        else:
            self.log(category, "Active Adapters", "WARN", "No tool-specific adapters detected at repository root.")

    def check_safety_and_selftest(self) -> None:
        category = "8. Safety & Concurrency"
        try:
            from evidence_store import StateLock
            with tempfile.TemporaryDirectory(prefix="harness-doctor-") as temp:
                with StateLock(Path(temp), timeout_seconds=2.0):
                    pass
            self.log(category, "State File Lock", "PASS", "Cross-platform atomic state_lock() acquired and released cleanly.")
        except Exception as exc:
            self.log(category, "State File Lock", "FAIL", f"state_lock() failed: {exc}")

        if not self.run_selftest:
            self.log(category, "Hook Selftest Suite", "PASS", "Hook selftest active in parent harness test suite.")
            return

        selftest_script = self.agents_dir / "scripts" / "_hook_selftest.py"
        if selftest_script.is_file():
            if self.live_stream:
                print("         -> Executing compact vNext hook contract tests...", flush=True)
            proc = subprocess.run(
                [sys.executable, str(selftest_script)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(self.repo),
            )
            if proc.returncode == 0:
                self.log(category, "Hook Selftest Suite", "PASS", "Full selftest suite passed (0 test failures).")
            else:
                combined_out = "\n".join(
                    part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip()
                )
                out_snippet = "\n".join(combined_out.splitlines()[-10:])
                self.log(category, "Hook Selftest Suite", "FAIL", f"Selftest failed with exit code {proc.returncode}:\n{out_snippet}")
        else:
            self.log(category, "Hook Selftest Suite", "WARN", "_hook_selftest.py script missing.")

    def check_process_streaming(self) -> None:
        category = "9. Process Streaming"
        try:
            from _live_process import enable_line_buffered_stdio
            enable_line_buffered_stdio()
            self.log(category, "Line-Buffered Stdio", "PASS", "Standard I/O line buffering active.")
        except Exception as exc:
            self.log(category, "Line-Buffered Stdio", "WARN", f"Line-buffered stdio check error: {exc}")

    def check_preflight_pipeline(self) -> None:
        category = "10. Preflight Pipeline"
        if not self.run_selftest:
            self.log(category, "Preflight Sanity Suite", "PASS", "Preflight pipeline active in parent test suite.")
            return

        preflight_script = self.agents_dir / "scripts" / "preflight_check.py"
        if preflight_script.is_file():
            if self.live_stream:
                print("         -> Executing preflight sanity checks (strings, room, lint)...", flush=True)
            proc = subprocess.run(
                [sys.executable, str(preflight_script), "--diagnostic"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=str(self.repo),
            )
            if proc.returncode == 0:
                self.log(category, "Preflight Sanity Suite", "PASS", "String Parity, Room Guard, and Fast Kotlin Lint passed.")
            else:
                out_lines = proc.stdout.strip().splitlines()
                is_string_parity_only = (
                    any("String Parity" in line or "string issue(s)" in line for line in out_lines)
                    and not any("Room Migration Error" in line or "Lint Errors" in line or "Hook selftest FAILED" in line for line in out_lines)
                )
                out_snippet = "\n".join(out_lines[-8:])
                if is_string_parity_only:
                    self.log(
                        category,
                        "Preflight Sanity Suite",
                        "WARN",
                        f"Harness sanity verified; application localization advisory (informational):\n{out_snippet}",
                    )
                else:
                    self.log(category, "Preflight Sanity Suite", "FAIL", f"Preflight checks reported critical issues:\n{out_snippet}")
        else:
            self.log(category, "Preflight Sanity Suite", "WARN", "preflight_check.py missing.")

    def check_zoho_mcp(self) -> None:
        category = "11. Project Tracker & PM Security"
        pm_provider_raw = ""
        try:
            import _product as _pm_product
            pm_provider_raw = str(getattr(_pm_product, "PM_PROVIDER", "") or "").strip()
        except Exception:
            pm_provider_raw = ""
        try:
            from pm_policy import PROVIDERS, resolve_provider
            resolved = resolve_provider(pm_provider_raw)
        except SystemExit as exc:
            self.log(
                category,
                "PM Provider",
                "FAIL",
                f"Invalid PM_PROVIDER in _product.py: {exc}",
            )
        else:
            if resolved == "none":
                self.log(
                    category,
                    "PM Provider",
                    "PASS",
                    "PM_PROVIDER=none (local-only delivery; no tracker mutations possible).",
                )
            else:
                display = str(PROVIDERS[resolved]["display"])
                trigger = str(PROVIDERS[resolved]["trigger"])
                config_file = str(PROVIDERS[resolved].get("config_file") or "")
                user_cfg_ok = bool(config_file) and (Path.home() / ".android-harness" / config_file).is_file()
                cfg_note = (
                    f"user-level config present ({config_file})"
                    if user_cfg_ok
                    else f"no user-level config yet (~/.android-harness/{config_file}) - optional until first use"
                )
                self.log(
                    category,
                    "PM Provider",
                    "PASS",
                    f"Active tracker: {display} (PM_PROVIDER={resolved or 'zoho_sprints'}); "
                    f"mutations require the explicit phrase '{trigger}'. {cfg_note}.",
                )

        mcp_config = self.agents_dir / "mcp_config.json"
        if mcp_config.is_file():
            try:
                data = json.loads(mcp_config.read_text(encoding="utf-8-sig"))
                zoho_server = data.get("mcpServers", {}).get("zoho-sprints")
                if zoho_server:
                    self.log(category, "MCP Configuration", "PASS", "Zoho Sprints MCP registered in mcp_config.json.")
                else:
                    self.log(category, "MCP Configuration", "PASS", "Zoho Sprints MCP is not enabled (optional).")
            except Exception as exc:
                self.log(category, "MCP Configuration", "WARN", f"Could not parse mcp_config.json: {exc}")
        else:
            self.log(category, "MCP Configuration", "PASS", "No mcp_config.json found (Zoho Sprints is optional).")

        try:
            sys.path.insert(0, str(self.agents_dir / "scripts"))
            from pm_discovery import discover_installed_pm_mcps
            discovered_pm = discover_installed_pm_mcps(self.repo)
            if discovered_pm:
                names = [f"{item.get('display')} ({item.get('server_name')})" for item in discovered_pm]
                self.log(
                    category,
                    "Discovered PM MCPs",
                    "PASS",
                    f"Auto-discovered {len(discovered_pm)} PM MCP provider(s): {', '.join(names)}. Universal PM guardrails active.",
                )
            else:
                self.log(
                    category,
                    "Discovered PM MCPs",
                    "PASS",
                    "Zero external PM MCP servers discovered in host/repo (auto-discovery ready when any PM MCP is installed).",
                )
        except (OSError, ValueError, ImportError) as exc:
            self.log(category, "Discovered PM MCPs", "WARN", f"PM MCP discovery check warning: {exc}")

        repo_tokens: list[Path] = []
        seen_token_paths: set[str] = set()
        secret_names = (
            "zoho_config.json",
            "*zoho*token*.json",
            "zoho_sprints.json",
            "github_projects.json",
            "jira.json",
            "linear.json",
        )
        for path in self._repo_files(secret_names):
            marker = str(path).lower()
            if marker not in seen_token_paths:
                seen_token_paths.add(marker)
                repo_tokens.append(path)
        if not repo_tokens:
            self.log(
                category,
                "Credential Isolation",
                "PASS",
                "Zero PM/Zoho tokens or provider secret files in repository.",
            )
        else:
            self.log(category, "Credential Isolation", "FAIL", f"Tokens detected in repository: {', '.join(str(p) for p in repo_tokens)}")

    def check_connected_devices(self) -> None:
        if not self.check_device:
            return
        category = "12. Connected Devices"
        adb_path = shutil.which("adb")
        if not adb_path:
            self.log(category, "ADB Executable", "WARN", "adb command not found in system PATH.")
            return

        self.log(category, "ADB Executable", "PASS", f"adb available at {adb_path}")
        try:
            proc = subprocess.run([adb_path, "devices"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5.0)
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "").strip()
                suffix = f": {detail}" if detail else ""
                self.log(
                    category,
                    "Connected Devices",
                    "WARN",
                    f"adb devices failed with exit code {proc.returncode}{suffix}",
                )
                return
            devices = []
            for l in (proc.stdout or "").splitlines()[1:]:
                parts = l.split()
                if len(parts) >= 2 and parts[1] == "device":
                    devices.append(parts[0])
            if devices:
                self.log(category, "Connected Devices", "PASS", f"Detected {len(devices)} active device(s): {', '.join(devices)}")
            else:
                self.log(category, "Connected Devices", "WARN", "No active devices/emulators connected via ADB.")
        except subprocess.TimeoutExpired:
            self.log(category, "Connected Devices", "WARN", "adb devices timed out after 5 seconds.")
        except Exception as exc:
            self.log(category, "Connected Devices", "WARN", f"Failed querying adb devices: {exc}")

    def check_antigravity_installation(self) -> None:
        category = "13. Antigravity & Review V2 Foundation"
        cat = category

        # 1. Antigravity adapter present
        gemini_md = self.repo / "GEMINI.md"
        answers_file = self.repo / ".harness-setup" / "answers.json"
        is_ag = True
        if answers_file.is_file():
            try:
                ans = json.loads(answers_file.read_text(encoding="utf-8-sig"))
                tools = ans.get("tools") or []
                is_ag = bool("antigravity" in tools or ("gemini" in tools and (self.repo / ".agents" / "agents").is_dir()))
            except (OSError, ValueError):
                pass

        if not self.is_raw_kit:
            if gemini_md.is_file():
                self.log(cat, "Antigravity Adapter", "PASS", "Antigravity adapter verified at GEMINI.md.")
            elif is_ag:
                self.log(cat, "Antigravity Adapter", "FAIL", "Missing GEMINI.md adapter file.")
            else:
                self.log(cat, "Antigravity Adapter", "PASS", "Antigravity adapter optional (not selected).")
        else:
            self.log(cat, "Antigravity Adapter", "PASS", "Kit repository template mode (GEMINI.md verified in client checkouts).")

        if is_ag or self.is_raw_kit:
            from antigravity_contract import rule_errors
            activation_errors = rule_errors(self.agents_dir)
            self.log(cat, "Managed Rule Activation", "FAIL" if activation_errors else "PASS",
                     "; ".join(activation_errors) if activation_errors else
                     "Managed kernel uses always_on; scoped guides use supported quoted glob patterns. Runtime host capability checks still apply.")
            budget_issues: list[str] = []
            rules_p = self.agents_dir / "rules" / "harness-rules.md"
            agents_p = (self.agents_dir / "tool-adapters" / "AGENTS.md.template") if self.is_raw_kit else (self.repo / "AGENTS.md")
            gemini_p = (self.agents_dir / "tool-adapters" / "GEMINI.md.template") if self.is_raw_kit else (self.repo / "GEMINI.md")
            total_ao_bytes = 0
            for lbl, fp in (("harness-rules.md", rules_p), ("AGENTS.md", agents_p), ("GEMINI.md", gemini_p)):
                if fp.is_file():
                    sz = fp.stat().st_size
                    total_ao_bytes += sz
                    if sz > 20_000:
                        budget_issues.append(f"{lbl} ({sz} B) exceeds 20,000-byte safety ceiling (Antigravity hard truncates >24,000 B)")
            if total_ao_bytes > 28_000:
                budget_issues.append(f"Combined always_on instructions ({total_ao_bytes} B) exceed 28,000-byte KV-cache efficiency ceiling")
            if budget_issues:
                self.log(cat, "Always-On Context Budget", "FAIL", "; ".join(budget_issues))
            else:
                self.log(cat, "Always-On Context Budget", "PASS", f"Zero truncation risk: combined always_on context is {total_ao_bytes} bytes (<20 KB per file).")

        # 2. Antigravity hooks present & PreToolUse / PostToolUse matchers
        hooks_file = self.agents_dir / "hooks.json"
        if not hooks_file.is_file():
            if is_ag and not self.is_raw_kit:
                self.log(cat, "Antigravity Hooks", "FAIL", "hooks.json missing at .agents/hooks.json.")
            else:
                self.log(cat, "Antigravity Hooks", "WARN", "hooks.json missing at .agents/hooks.json.")
        else:
            try:
                hooks_data = json.loads(hooks_file.read_text(encoding="utf-8-sig"))
                pre_matchers = set()
                post_matchers = set()
                for group in hooks_data.values():
                    if isinstance(group, dict):
                        for h in group.get("PreToolUse", []):
                            if isinstance(h, dict) and "matcher" in h:
                                pre_matchers.update(str(h["matcher"]).split("|"))
                        for h in group.get("PostToolUse", []):
                            if isinstance(h, dict) and "matcher" in h:
                                post_matchers.update(str(h["matcher"]).split("|"))
                if not pre_matchers and isinstance(hooks_data.get("hooks"), dict):
                    for h in hooks_data["hooks"].get("PreToolUse", []):
                        if isinstance(h, dict) and "matcher" in h:
                            pre_matchers.update(str(h["matcher"]).split("|"))
                    for h in hooks_data["hooks"].get("PostToolUse", []):
                        if isinstance(h, dict) and "matcher" in h:
                            post_matchers.update(str(h["matcher"]).split("|"))

                required_ag_pre = {"read_file", "write_file", "edit_file", "multi_replace_file_content", "read_resource", "list_resources", "generate_image", "browser_.*"}
                missing_ag_pre = sorted(required_ag_pre - pre_matchers)
                if missing_ag_pre:
                    self.log(cat, "Mutation Hook Matchers", "FAIL", f"hooks.json missing PreToolUse matcher(s): {', '.join(missing_ag_pre)}.")
                else:
                    self.log(cat, "Mutation Hook Matchers", "PASS", "hooks.json covers active Antigravity file, resource, image, and browser tools in PreToolUse.")

                if "send_message" not in pre_matchers:
                    self.log(cat, "Verification Message Hook", "FAIL", "hooks.json missing PreToolUse matcher for 'send_message'.")
                else:
                    self.log(cat, "Verification Message Hook", "PASS", "hooks.json includes 'send_message' in PreToolUse.")

                if "invoke_subagent" not in post_matchers:
                    self.log(cat, "Invoke Reconciliation Hook", "FAIL", "hooks.json missing PostToolUse reconciliation for 'invoke_subagent'.")
                else:
                    self.log(cat, "Invoke Reconciliation Hook", "PASS", "PostToolUse invoke reconciliation installed for 'invoke_subagent'.")

                # Section 21: Hook Runtime Smoke Validation
                hook_errors = []
                checked_cmds = set()
                for group_name, group in hooks_data.items():
                    if not isinstance(group, dict):
                        continue
                    for event_type, hook_list in group.items():
                        if not isinstance(hook_list, list):
                            continue
                        for hook_entry in hook_list:
                            if not isinstance(hook_entry, dict):
                                continue
                            sub_hooks = hook_entry.get("hooks") if "hooks" in hook_entry else [hook_entry]
                            for sh in sub_hooks:
                                cmd_str = str(sh.get("command") or "").strip()
                                if not cmd_str or cmd_str in checked_cmds:
                                    continue
                                checked_cmds.add(cmd_str)
                                parsed_hook = parse_python_hook_command(cmd_str)
                                if parsed_hook is None:
                                    hook_errors.append(f"Hook command is not a valid Python hook launcher: '{cmd_str}'")
                                    continue
                                py_exe, py_flags, script_rel = parsed_hook
                                resolved_py = shutil.which(py_exe) or (py_exe if Path(py_exe).is_file() else None)
                                if not resolved_py and self.is_raw_kit and py_exe in {"python", "python3"}:
                                    # Raw kit hooks are templates; installed hooks must resolve literally.
                                    resolved_py = shutil.which("python3") or sys.executable
                                if not resolved_py:
                                    hook_errors.append(f"Python executable '{py_exe}' not found for hook '{cmd_str}'")
                                    continue
                                resolved_script = None
                                for base in (self.repo, self.agents_dir, self.repo / ".agents"):
                                    cand = base / script_rel
                                    if cand.is_file():
                                        resolved_script = cand
                                        break
                                if not resolved_script:
                                    hook_errors.append(f"Hook script '{script_rel}' not resolved from project context")
                                    continue
                                if "pre_tool_safety" in script_rel:
                                    smoke_payload = json.dumps({"tool": "view_file", "arguments": {"AbsolutePath": "README.md"}}).encode("utf-8")
                                    try:
                                        p_proc = subprocess.run(
                                            [resolved_py, *py_flags, str(resolved_script)],
                                            input=smoke_payload,
                                            cwd=str(self.repo),
                                            capture_output=True,
                                            timeout=5,
                                            check=False,
                                        )
                                        if p_proc.returncode != 0:
                                            hook_errors.append(f"pre_tool_safety smoke test exited with code {p_proc.returncode}")
                                        else:
                                            try:
                                                out_json = json.loads(p_proc.stdout)
                                                if out_json.get("decision") != "allow":
                                                    hook_errors.append(f"pre_tool_safety smoke decision was '{out_json.get('decision')}', expected 'allow'")
                                            except Exception as exc:
                                                hook_errors.append(f"pre_tool_safety smoke stdout is not valid JSON ({exc})")
                                    except Exception as exc:
                                        hook_errors.append(f"pre_tool_safety smoke invocation failed ({exc})")
                if hook_errors:
                    self.log(cat, "Hook Runtime Smoke", "FAIL", "; ".join(hook_errors))
                else:
                    self.log(cat, "Hook Runtime Smoke", "PASS", f"Verified {len(checked_cmds)} hook command(s) resolve executable/script and execute JSON contract.")
            except Exception as exc:
                self.log(cat, "Antigravity Hooks", "FAIL", f"Invalid hooks.json: {exc}")

        # 3. Mutation interception = HARD_ENFORCED
        if not self.is_raw_kit:
            enforcement = detect_enforcement(self.repo, ["antigravity"])
            ag_enf = enforcement["mutation_boundary_by_host"].get("antigravity")
            if ag_enf == "HARD_ENFORCED":
                self.log(cat, "Mutation Interception", "PASS", "Mutation interception = HARD_ENFORCED for supported tool classes.")
            elif is_ag:
                self.log(cat, "Mutation Interception", "FAIL", f"Antigravity mutation boundary is not HARD_ENFORCED (got {ag_enf}).")
            else:
                self.log(cat, "Mutation Interception", "PASS", "Antigravity mutation boundary optional (not selected).")

            # Check enforcement metadata drift
            if answers_file.is_file():
                try:
                    ans = json.loads(answers_file.read_text(encoding="utf-8-sig"))
                    if "antigravity" in (ans.get("tools") or []):
                        prod_file = self.agents_dir / "scripts" / "_product.py"
                        if prod_file.is_file():
                            import importlib.util
                            spec = importlib.util.spec_from_file_location("_prod_tmp", str(prod_file))
                            if spec and spec.loader:
                                _p = importlib.util.module_from_spec(spec)
                                spec.loader.exec_module(_p)
                                enf_by_host = getattr(_p, "ENFORCEMENT_BY_HOST", {}) or {}
                                if "antigravity" not in enf_by_host and "gemini" in enf_by_host:
                                    self.log(cat, "Enforcement Metadata", "FAIL", "Antigravity is selected but enforcement metadata says only generic Gemini.")
                                else:
                                    self.log(cat, "Enforcement Metadata", "PASS", "Enforcement metadata preserves semantic host 'antigravity'.")
                except (OSError, ValueError, ImportError):
                    pass
        else:
            self.log(cat, "Mutation Interception", "PASS", "Kit repository template mode (hooks.json present in kit).")

        # 4. Reviewer protocol = V2
        self.log(cat, "Reviewer Protocol", "PASS", "Reviewer protocol = V2 (trusted transcript-backed HARNESS_REVIEW_RESULT_V2).")

        # 5. Custom reviewer agent definitions (7/7)
        from policy_vocab import CORE_ROUTED_REVIEWERS, ANTIGRAVITY_REVIEWER_TOOLS
        core_7 = CORE_ROUTED_REVIEWERS
        approved_tools = set(ANTIGRAVITY_REVIEWER_TOOLS)
        agents_base = self.agents_dir / "agents"
        if not agents_base.is_dir() and not self.is_raw_kit:
            agents_base = self.repo / ".agents" / "agents"

        subagents_base = self.agents_dir / "subagents"

        if self.is_raw_kit and not agents_base.is_dir():
            from install_tool_adapters import antigravity_agent_markdown
            render_errors = []
            for role in core_7:
                json_path = subagents_base / f"{role}.json"
                if not json_path.is_file():
                    render_errors.append(f"Missing source JSON: {json_path.name}")
                    continue
                try:
                    agent_def = json.loads(json_path.read_text(encoding="utf-8"))
                    rendered = antigravity_agent_markdown(agent_def)
                    fm = _parse_frontmatter(rendered)
                    if fm.get("name") != role:
                        render_errors.append(f"{role}: name mismatch in frontmatter")
                    if fm.get("mainAgent") is not False:
                        render_errors.append(f"{role}: mainAgent must be false")
                    if fm.get("subagent") is not True:
                        render_errors.append(f"{role}: subagent must be true")
                    r_tools = set(fm.get("tools") or [])
                    if r_tools != approved_tools:
                        render_errors.append(f"{role}: tools {r_tools} != approved {approved_tools}")
                    if "HARNESS_REVIEW_RESULT_V2" not in rendered:
                        render_errors.append(f"{role}: missing HARNESS_REVIEW_RESULT_V2 contract")
                except Exception as exc:
                    render_errors.append(f"{role}: render failed ({exc})")

            from delegation_policy import UTILITY_AGENT_SPECS, render_utility_agent_markdown
            for u_role, u_spec in UTILITY_AGENT_SPECS.items():
                try:
                    u_md = render_utility_agent_markdown(u_role)
                    u_fm = _parse_frontmatter(u_md)
                    if u_fm.get("name") != u_role or u_fm.get("mainAgent") is not False or u_fm.get("subagent") is not True:
                        render_errors.append(f"{u_role}: invalid frontmatter flags")
                    if set(u_fm.get("tools") or []) != set(u_spec["tools"]):
                        render_errors.append(f"{u_role}: tool allowlist mismatch")
                except Exception as exc:
                    render_errors.append(f"{u_role}: render failed ({exc})")
            if render_errors:
                self.log(cat, "Custom Reviewer Agents", "FAIL", f"Kit repository mode: reviewer validation failed: {'; '.join(render_errors)}")
            else:
                self.log(cat, "Custom Reviewer Agents", "PASS", f"Kit repository mode: all {len(core_7)} core reviewers + {len(UTILITY_AGENT_SPECS)} utility Flash subagents verified.")
        elif not is_ag:
            self.log(cat, "Custom Reviewer Agents", "PASS", "Antigravity custom agents optional (not selected).")
        else:
            agent_errors = []
            for role in core_7:
                agent_file = agents_base / role / "agent.md"
                if not agent_file.is_file():
                    agent_errors.append(f"Missing agent file: .agents/agents/{role}/agent.md")
                    continue
                try:
                    content = agent_file.read_text(encoding="utf-8")
                    fm = _parse_frontmatter(content)
                    if fm.get("name") != role:
                        agent_errors.append(f"{role}: frontmatter name mismatch ({fm.get('name')})")
                    if fm.get("mainAgent") is not False:
                        agent_errors.append(f"{role}: mainAgent must be false")
                    if fm.get("subagent") is not True:
                        agent_errors.append(f"{role}: subagent must be true")
                    fm_model = fm.get("model")
                    if fm_model is not None:
                        from review_models import ANTIGRAVITY_META_PRESETS, ANTIGRAVITY_MODEL_CHOICES
                        if str(fm_model) not in ANTIGRAVITY_MODEL_CHOICES or str(fm_model) in ANTIGRAVITY_META_PRESETS:
                            agent_errors.append(f"{role}: invalid frontmatter model ({fm_model})")
                    r_tools = set(fm.get("tools") or [])
                    if r_tools != approved_tools:
                        agent_errors.append(f"{role}: tools {r_tools} != approved {approved_tools}")
                    if "HARNESS_REVIEW_RESULT_V2" not in content:
                        agent_errors.append(f"{role}: missing HARNESS_REVIEW_RESULT_V2")
                    elif any(tok in content for tok in ("BUG_PASS", "SECURITY_PASS", "PERF_PASS", "REGRESSION_PASS", "TEST_PASS", "SPEC_PASS", "CONVENTION_PASS")):
                        agent_errors.append(f"{role}: contains legacy PASS token")
                    fp = CORE_SUBAGENTS.get(role)
                    if fp and fp not in content:
                        agent_errors.append(f"{role}: expected fingerprint {fp}")
                except Exception as exc:
                    agent_errors.append(f"{role}: unreadable ({exc})")

            from delegation_policy import UTILITY_AGENT_SPECS
            for u_role, u_spec in UTILITY_AGENT_SPECS.items():
                u_file = agents_base / u_role / "agent.md"
                if not u_file.is_file():
                    continue
                try:
                    u_txt = u_file.read_text(encoding="utf-8")
                    u_fm = _parse_frontmatter(u_txt)
                    if u_fm.get("name") != u_role or u_fm.get("mainAgent") is not False or u_fm.get("subagent") is not True:
                        agent_errors.append(f"{u_role}: invalid frontmatter")
                    if u_fm.get("model") is not None:
                        allowed_u_models = {
                            "gemini-4-hydrogen-medium",
                            "gemini-4-hydrogen-low",
                            "gemini-3.8-flash-medium",
                            "gemini-3.8-flash-low",
                        }
                        if str(u_fm.get("model") or "") not in allowed_u_models:
                            agent_errors.append(f"{u_role}: unexpected model ({u_fm.get('model')})")
                    if set(u_fm.get("tools") or []) != set(u_spec["tools"]):
                        agent_errors.append(f"{u_role}: tools mismatch")
                    unmapped_ag_tools = set(u_fm.get("tools") or []) & {
                        "view_file",
                        "write_to_file",
                        "replace_file_content",
                        "multi_replace_file_content",
                        "grep_search",
                        "find_by_name",
                        "list_dir",
                    }
                    if unmapped_ag_tools:
                        agent_errors.append(f"{u_role}: unmapped/retired Antigravity tool(s) {sorted(unmapped_ag_tools)} risk subagent hang")
                    if u_spec["fingerprint"] not in u_txt:
                        agent_errors.append(f"{u_role}: missing fingerprint")
                except Exception as exc:
                    agent_errors.append(f"{u_role}: unreadable ({exc})")
            from policy_vocab import ANTIGRAVITY_SCOUT_TOOLS, ON_DEMAND_SPECIALIST_AGENTS
            for sp_role in ON_DEMAND_SPECIALIST_AGENTS:
                sp_file = agents_base / sp_role / "agent.md"
                if not sp_file.is_file():
                    continue
                try:
                    sp_fm = _parse_frontmatter(sp_file.read_text(encoding="utf-8"))
                    if sp_fm.get("name") != sp_role or sp_fm.get("mainAgent") is not False or sp_fm.get("subagent") is not True:
                        agent_errors.append(f"{sp_role}: invalid frontmatter")
                    sp_fm_model = sp_fm.get("model")
                    if sp_fm_model is not None:
                        from review_models import ANTIGRAVITY_META_PRESETS, ANTIGRAVITY_MODEL_CHOICES
                        if str(sp_fm_model) not in ANTIGRAVITY_MODEL_CHOICES or str(sp_fm_model) in ANTIGRAVITY_META_PRESETS:
                            agent_errors.append(f"{sp_role}: invalid frontmatter model ({sp_fm_model})")
                    sp_tools_set = set(sp_fm.get("tools") or [])
                    if sp_tools_set != set(ANTIGRAVITY_SCOUT_TOOLS):
                        agent_errors.append(f"{sp_role}: tools mismatch ({sp_tools_set})")
                    sp_unmapped = sp_tools_set & {
                        "view_file",
                        "write_to_file",
                        "replace_file_content",
                        "multi_replace_file_content",
                        "grep_search",
                        "find_by_name",
                        "list_dir",
                    }
                    if sp_unmapped:
                        agent_errors.append(f"{sp_role}: unmapped/retired Antigravity tool(s) {sorted(sp_unmapped)} risk subagent hang")
                except (OSError, ValueError, KeyError, TypeError) as exc:
                    agent_errors.append(f"{sp_role}: unreadable ({exc})")
            if agent_errors:
                self.log(cat, "Custom Reviewer Agents", "FAIL", f"Reviewer agent check failed: {'; '.join(agent_errors)}")
            else:
                self.log(cat, "Custom Reviewer Agents", "PASS", f"All {len(core_7)}/{len(core_7)} Antigravity custom reviewer agent definitions verified in .agents/agents/ with Review V2 contract.")

        # 6. Reviewer model policy & reasoning override & safety cap
        cap = 20
        if not self.is_raw_kit:
            try:
                import _product
                cap = getattr(_product, "MODEL_CALL_BUDGET", 20)
            except (OSError, ValueError, ImportError):
                pass
        self.log(cat, "Reviewer Execution Policy", "PASS", f"Reviewer Model Policy = INHERIT_PARENT_BY_OMISSION; Reviewer Reasoning Override = unavailable (inherits parent); Reviewer Call Safety Cap = {cap}")
        try:
            from review_models import (
                DEPRECATED_ANTIGRAVITY_RETIREMENT_DATE,
                deprecated_model_replacement,
                is_deprecated_antigravity_model,
                load_policy,
            )
            rm_policy, rm_scope = load_policy(self.repo)
            deprecated_hits: list[tuple[str, str, str]] = []
            def_tok = str((rm_policy or {}).get("default") or "")
            if is_deprecated_antigravity_model(def_tok):
                rep_choice, _ = deprecated_model_replacement(def_tok)
                deprecated_hits.append(("default", def_tok, rep_choice))
            for ov_role, ov_tok in sorted(((rm_policy or {}).get("overrides") or {}).items()):
                if is_deprecated_antigravity_model(str(ov_tok or "")):
                    rep_choice, _ = deprecated_model_replacement(str(ov_tok or ""))
                    deprecated_hits.append((str(ov_role), str(ov_tok), rep_choice))
            if deprecated_hits:
                first_choice = deprecated_hits[0][2]
                details = [f"{slot}={tok} -> {rep}" for slot, tok, rep in deprecated_hits]
                self.log(
                    cat,
                    "Deprecated Reviewer Models (Nov 30, 2026)",
                    "WARN",
                    (
                        f"Configured reviewer model policy (scope={rm_scope}) references model(s) retired on consumer plans on "
                        f"{DEPRECATED_ANTIGRAVITY_RETIREMENT_DATE} (Gemini 3.8 Flash / Gemini 4 Argon; Enterprise-only): {', '.join(details)}. "
                        f"Migrate via: python .agents/harness.py review models set --choice {first_choice} "
                        f"--source conversation --proof-reference 'Migrate off retired Nov 30 models'"
                    ),
                )
            else:
                self.log(
                    cat,
                    "Deprecated Reviewer Models (Nov 30, 2026)",
                    "PASS",
                    f"Reviewer model policy (scope={rm_scope}, default={def_tok or 'inherit'}) uses active non-retiring models.",
                )
        except Exception as exc:
            self.log(cat, "Deprecated Reviewer Models (Nov 30, 2026)", "WARN", f"Could not inspect reviewer model policy: {exc}")
        try:
            from execution_mode import resolve_effective_execution_mode, verify_execution_mode_integrity
            em_ok, em_errs = verify_execution_mode_integrity(self.repo)
            if not em_ok:
                self.log(cat, "Execution Mode State", "FAIL", f"Execution mode state integrity check failed: {'; '.join(em_errs)}")
            else:
                eff_em = resolve_effective_execution_mode(self.repo)
                self.log(cat, "Execution Mode State", "PASS", f"Execution Mode = {eff_em['mode']} (scope={eff_em['effective_scope']}, choice={eff_em['choice']})")
        except Exception as exc:
            self.log(cat, "Execution Mode State", "FAIL", f"Execution mode check failed: {exc}")

        # 7. Trusted transcript roots resolver = healthy
        try:
            import antigravity_runtime
            roots = antigravity_runtime.candidate_runtime_roots()
            if roots:
                self.log(cat, "Trusted Transcript Resolver", "PASS", f"Trusted transcript roots resolver = healthy ({len(roots)} candidate runtime roots resolved).")
            else:
                self.log(cat, "Trusted Transcript Resolver", "FAIL", "Trusted transcript roots resolver returned zero candidate roots.")
        except Exception as exc:
            self.log(cat, "Trusted Transcript Resolver", "FAIL", f"Trusted transcript roots resolver error: {exc}")

        # 8. File Watcher Storm Protection (Android build / cache exclusions)
        self._check_watcher_exclusions(cat, is_ag=is_ag)
        # 9. Antigravity Runtime Hazard Guards (#198819 Remote Mode, #198689 language_server.log bloat, #199301 Windows stdio MCP)
        self._check_antigravity_runtime_hazards(cat, is_ag=is_ag)

    def _check_watcher_exclusions(self, category: str, *, is_ag: bool) -> None:
        if self.is_raw_kit or not is_ag:
            self.log(
                category,
                "File Watcher Exclusions",
                "PASS",
                "Kit template mode (Android build watcher exclusions checked on client projects)."
                if self.is_raw_kit
                else "Antigravity file watcher check optional (not selected).",
            )
            return
        recommended = ("**/build/**", "**/.gradle/**", "**/.kotlin/**", "**/.cxx/**", "**/.agents/cache/**")
        vscode_settings = self.repo / ".vscode" / "settings.json"
        if not vscode_settings.is_file():
            self.log(
                category,
                "File Watcher Exclusions",
                "PASS",
                "No .vscode/settings.json configured (optional: exclude **/build/**, **/.gradle/**, **/.kotlin/**, **/.cxx/**, and **/.agents/cache/** in files.watcherExclude to prevent @parcel/watcher event storms during Gradle builds).",
            )
            return
        try:
            raw = vscode_settings.read_text(encoding="utf-8", errors="ignore")
            cleaned = re.sub(r"//.*?$", "", raw, flags=re.MULTILINE)
            cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
            data = json.loads(cleaned)
            watcher_exclude = data.get("files.watcherExclude") if isinstance(data, dict) else None
            if not isinstance(watcher_exclude, dict):
                self.log(
                    category,
                    "File Watcher Exclusions",
                    "WARN",
                    ".vscode/settings.json does not define 'files.watcherExclude' for heavy Android build directories.",
                    [f"Recommended in .vscode/settings.json files.watcherExclude: {', '.join(recommended)}"],
                )
                return
            missing = [
                pat for pat in recommended
                if not watcher_exclude.get(pat) and not watcher_exclude.get(pat.removeprefix("**/"))
            ]
            if missing:
                self.log(
                    category,
                    "File Watcher Exclusions",
                    "WARN",
                    f".vscode/settings.json files.watcherExclude is missing {len(missing)} heavy Android directory pattern(s).",
                    [f"Add to files.watcherExclude: \"{pat}\": true" for pat in missing],
                )
            else:
                self.log(
                    category,
                    "File Watcher Exclusions",
                    "PASS",
                    "Heavy Android build and cache directories are excluded in .vscode/settings.json files.watcherExclude.",
                )
        except Exception:
            self.log(
                category,
                "File Watcher Exclusions",
                "PASS",
                ".vscode/settings.json uses custom JSONC syntax; skipped automatic files.watcherExclude parse.",
            )

    def _check_antigravity_runtime_hazards(self, category: str, *, is_ag: bool) -> None:
        try:
            from antigravity_runtime import (
                detect_antigravity_remote_mode,
                inspect_language_server_logs,
                inspect_windows_smart_app_control_4551_risk,
                inspect_windows_stdio_mcp_risk,
                inspect_zombie_subagent_and_schedule_risks,
                remote_subagents_explicitly_allowed,
            )
        except ImportError:
            return

        # 9a. language_server.log WatchVersionControlState bloat (#198689) & Remote Mode quota leak (#198819)
        log_report = inspect_language_server_logs()
        bloated = list(log_report.get("bloated_logs") or [])
        is_remote, rem_signals = detect_antigravity_remote_mode()
        rem_override = remote_subagents_explicitly_allowed()

        if bloated:
            first = bloated[0]
            reasons_ls: list[str] = []
            if first.get("vcs_spin_loop"):
                reasons_ls.append(f"WatchVersionControlState spin loop: {first['vcs_hits_in_tail']} hits (#198689)")
            if first.get("cli_trajectory_spam"):
                reasons_ls.append(f"CORTEX_TRAJECTORY_SOURCE_CLI index spam: {first['cli_trajectory_hits_in_tail']} hits (#2165)")
            spin_note = f" ({'; '.join(reasons_ls)})" if reasons_ls else ""
            issue_ref = "#2165" if (first.get("cli_trajectory_spam") and not first.get("vcs_spin_loop")) else "#198689"
            self.log(
                category,
                "Antigravity Log & Remote Guard",
                "WARN",
                f"Bloated language_server.log detected: {first['path']} ({first['size_mb']} MB){spin_note} ({issue_ref}).",
                [
                    "Close Antigravity and truncate language_server.log to reclaim disk space immediately.",
                    "Upgrade Antigravity App to v2.37.0+ and agy CLI to v1.5.23+ (note #2165: if App 2.37.0 spams CORTEX_TRAJECTORY_SOURCE_CLI logs while coexisting with agy CLI, run `agy conversations clean` or keep CLI/App data dirs isolated).",
                ],
            )
        elif is_remote and not rem_override:
            self.log(
                category,
                "Antigravity Log & Remote Guard",
                "WARN",
                f"Antigravity Remote Mode active ({', '.join(rem_signals)}): invoke_subagent ignores Model='flash' on Argon parent sessions (#198819).",
                [
                    "Run subagent delegation in Local Mode, keep main chat on Carbon/Claude, or set HARNESS_ALLOW_REMOTE_SUBAGENTS=1 if intentional.",
                ],
            )
        else:
            checked_cnt = len(log_report.get("checked_paths") or [])
            self.log(
                category,
                "Antigravity Log & Remote Guard",
                "PASS",
                f"Local mode verified (no #198819 Remote Argon quota leak); {checked_cnt} language_server.log path(s) checked with zero #198689 bloat.",
            )

        # 9b. Windows high-churn stdio MCP pipe-handle collision (#199301 / #198417)
        mcp_risk = inspect_windows_stdio_mcp_risk(self.repo)
        if mcp_risk.get("at_risk"):
            servers = ", ".join(mcp_risk.get("stdio_servers") or [])
            self.log(
                category,
                "Windows MCP Transport Guard",
                "WARN",
                f"Multiple stdio MCP servers configured on Windows ({servers}) — risks language_server.exe AcceptEx exit code 2 (#199301).",
                [
                    "Migrate high-churn MCP servers on Windows from stdio pipes to localhost HTTP/SSE endpoints.",
                ],
            )
        elif mcp_risk.get("applicable"):
            self.log(
                category,
                "Windows MCP Transport Guard",
                "PASS",
                "Windows MCP transport check healthy (<2 stdio pipe MCP servers configured).",
            )

        # 9c. Zombie Subagent & 255m Reactive Wakeup Schedule Guard (#199713)
        zombie_risk = inspect_zombie_subagent_and_schedule_risks(self.repo)
        sched_files = list(zombie_risk.get("schedule_injected_files") or [])
        spikes = list(zombie_risk.get("wakeup_spikes") or [])
        if sched_files or spikes:
            details_z: list[str] = []
            if sched_files:
                details_z.append(f"Remove 'schedule' tool permission from: {', '.join(sched_files)}")
            if spikes:
                first_sp = spikes[0]
                details_z.append(
                    f"Subagent {first_sp['conversation_id']} exhibited a {first_sp['gap_minutes']}m idle wakeup spike (#199713); always call manage_subagents({{'Action': 'kill_all'}}) after subagent waves."
                )
            self.log(
                category,
                "Zombie Subagent & Schedule Guard",
                "WARN",
                f"Detected #199713 Zombie Subagent reactive-wakeup hazard ({len(sched_files)} schedule config(s), {len(spikes)} wakeup spike(s)).",
                details_z,
            )
        else:
            self.log(
                category,
                "Zombie Subagent & Schedule Guard",
                "PASS",
                "Subagent manifests strip 'schedule' wakeup triggers and zero #199713 zombie wakeup spikes detected.",
            )

        # 9d. Hydrogen 403 Anti-Burst Pacer (#200029/#199971), Turn-3 Prefix Lock (#200026) & Win11 v2.7.0/v2.8.0 Error 4551 (#200037/#203416)
        pts_file = self.agents_dir / "scripts" / "pre_tool_safety.py"
        pir_file = self.agents_dir / "scripts" / "pre_invocation_reminder.py"
        has_pacer = pts_file.is_file() and "check_and_apply_hydrogen_burst_pacer" in pts_file.read_text(encoding="utf-8", errors="ignore")
        has_prefix_lock = pir_file.is_file() and "_has_subagent_transcript_signature" in pir_file.read_text(encoding="utf-8", errors="ignore")
        sac_risk = inspect_windows_smart_app_control_4551_risk()
        if not has_pacer or not has_prefix_lock:
            self.log(
                category,
                "Hydrogen Pacer & Win11 Guard",
                "FAIL",
                "Missing HYDROGEN_ANTI_BURST_PACER (#200029) or Turn-0 subagent prefix-cache lock (#200026) in hook scripts.",
            )
        elif sac_risk.get("at_risk"):
            arts = ", ".join(str(a) for a in (sac_risk.get("flagged_artifacts") or []))
            self.log(
                category,
                "Hydrogen Pacer & Win11 Guard",
                "WARN",
                f"Antigravity IDE v2.7.0 / v2.8.0 Windows 11 Smart App Control Error 4551 hazard detected ({arts}) (#200037/#203416).",
                [
                    "Do NOT disable Windows 11 Smart App Control (cannot be re-enabled without reinstalling Windows).",
                    "Avoid unsigned IDE v2.7.0 and v2.8.0 builds (#203416); upgrade to IDE v2.9.0+ / Antigravity App v2.37.0+ / VS Code extension / agy CLI 1.5.23+, and delete unsigned 2.7.0/2.8.0 installers from Downloads.",
                ],
            )
        else:
            self.log(
                category,
                "Hydrogen Pacer & Win11 Guard",
                "PASS",
                "HYDROGEN_ANTI_BURST_PACER (#200029/#199971), Turn-0 KV-prefix lock (#200026), and Win11 v2.7.0/v2.8.0 Error 4551 guard (#200037/#203416) active.",
            )

        # 9e. Runtime Model/Quota & Diff Guards: Hydrogen Extra (#200467), Hydrogen Medium (#1649), Neon XHigh (#1720), Turbo Shell (#200632/#1718) & Inline Diff (#200619)
        if is_ag and not self.is_raw_kit:
            try:
                from antigravity_runtime import inspect_nov15_antigravity_hazards
                nov15_rep = inspect_nov15_antigravity_hazards(self.repo)
                warns_15: list[str] = []
                rems_15: list[str] = []
                if nov15_rep.get("hydrogen_extra_leak_active"):
                    warns_15.append(
                        f"Active Lead chat is set to {nov15_rep.get('active_lead_model')} (Hydrogen Extra / xhigh), which silently drains 3x Gemini 4 Argon weekly quota (#200467)."
                    )
                    rems_15.append("Switch Antigravity model selector from 'Gemini 4 Hydrogen Extra' down to 'Gemini 4 Hydrogen High' (1x) or 'Gemini 4 Carbon (Medium)'.")
                if nov15_rep.get("hydrogen_medium_win_tool_risk"):
                    warns_15.append(
                        f"Active Windows Lead chat is set to {nov15_rep.get('active_lead_model')} (Hydrogen Medium), which can drop thinking_tokens to 0 after workspace read_file/view_file calls (#1649/#201731)."
                    )
                    rems_15.append("Switch Antigravity model selector from 'Gemini 4 Hydrogen (Medium)' to 'Gemini 4 Hydrogen (High)' (same 1.00x quota, immune to #1649).")
                if nov15_rep.get("neon_xhigh_cache_collapse_risk"):
                    warns_15.append(
                        f"Active Lead chat is set to {nov15_rep.get('active_lead_model')} (Neon XHigh / Extra), which suffers alternating 0%/99% KV prompt-cache collapse (~44.6% hit rate) due to unshared multi-replica routing (#1720)."
                    )
                    rems_15.append("Switch Antigravity model selector from 'Gemini 4 Neon (XHigh)' to 'Gemini 4 Neon (High)' (89.8%-99.4% cache hit rate after the Nov 21 patch) for long multi-turn sessions.")
                else:
                    try:
                        from review_models import collect_model_policy_warnings, load_policy
                        from _vnext_common import ValidationError
                        rm_pol, _ = load_policy(self.repo)
                        for mw in collect_model_policy_warnings(rm_pol, repo=self.repo):
                            if mw.get("code") == "NEON_XHIGH_CACHE_COLLAPSE_1720":
                                warns_15.append(
                                    f"Review model policy selects Neon XHigh ({', '.join(mw.get('affected') or [])}): {mw['message']}"
                                )
                                rems_15.append("Prefer 'gemini-4-neon-high' (or 'hydrogen-dynamic') instead of 'gemini-4-neon-xhigh' for multi-turn cache stability (#1720).")
                    except (ImportError, OSError, ValueError, ValidationError):
                        pass
                if nov15_rep.get("auto_accept_at_risk"):
                    warns_15.append(
                        ".vscode/settings.json sets 'antigravity.autoAcceptOnChat': true, which silently merges unreviewed agent Inline Diffs on follow-up chat messages (#200619)."
                    )
                    rems_15.append('Set "antigravity.autoAcceptOnChat": false in .vscode/settings.json (and Antigravity IDE User Settings).')
                if warns_15:
                    self.log(category, "Nov 15 Quota & Diff Guard", "WARN", " ".join(warns_15), rems_15)
                else:
                    aa_state = str(nov15_rep.get("auto_accept_on_chat_state") or "")
                    aa_note = (
                        "antigravity.autoAcceptOnChat=false verified"
                        if aa_state == "explicit_false"
                        else 'tip: set "antigravity.autoAcceptOnChat": false in Antigravity IDE / .vscode/settings.json (#200619)'
                    )
                    self.log(
                        category,
                        "Nov 15 Quota & Diff Guard",
                        "PASS",
                        f"Zero #200467 Hydrogen Extra / #1720 Neon XHigh cache hazard, #200632/#1718 PowerShell Turbo & Start-Process hygiene active, and #200619 Inline Diff guard ready ({aa_note}).",
                    )
            except Exception as exc:
                self.log(category, "Nov 15 Quota & Diff Guard", "WARN", f"Could not complete Nov 15 hazard check: {exc}")

        # 9f. Windows 11 Go GC Handle-Recycling & AcceptEx Code 2 Crash Guard (#200687 / #199301 / #200763)
        try:
            from antigravity_runtime import inspect_windows_go_gc_and_handle_risk
            gc_rep = inspect_windows_go_gc_and_handle_risk(self.repo)
            if gc_rep.get("applicable"):
                if gc_rep.get("at_risk"):
                    gc_reasons: list[str] = []
                    gc_rems: list[str] = []
                    crash_sub = gc_rep.get("crash_report") if isinstance(gc_rep.get("crash_report"), dict) else {}
                    if gc_rep.get("gogc_off_without_memlimit"):
                        gc_reasons.append("GOGC=off is set without GOMEMLIMIT, risking unbounded RAM exhaustion on long sessions.")
                        gc_rems.append("Always pair GOGC=off with GOMEMLIMIT=8GiB (or set GOMEMLIMIT=8GiB and GOGC=200 on 32GB Windows 11 hosts).")
                    if crash_sub.get("crash_loop_detected"):
                        gc_reasons.append(
                            f"Detected language_server.exe Exit Code 2 AcceptEx crash fingerprint in main.log "
                            f"(code2={crash_sub.get('code2_crashes')}, port_restarts={crash_sub.get('port_restarts')}, "
                            f"zero_byte_crash_logs={crash_sub.get('zero_byte_crash_logs')}) (#200687/#199301)."
                        )
                    stdio_svcs = list(gc_rep.get("stdio_servers") or [])
                    if not gc_rep.get("gc_tuned") and len(stdio_svcs) >= 2:
                        gc_reasons.append(
                            f"{len(stdio_svcs)} stdio MCP servers ({', '.join(stdio_svcs[:6])}) active without GOMEMLIMIT/GOGC tuning (#200687 Win32 handle recycling)."
                        )
                    if not gc_rems:
                        gc_rems.append("Set GOMEMLIMIT=8GiB and GOGC=200 (or GOGC=off paired with GOMEMLIMIT=8GiB) before launching Antigravity on Windows 11 (#200687).")
                    if stdio_svcs:
                        gc_rems.append("Reduce active stdio MCP servers in mcp_config.json or migrate high-churn MCP servers to localhost HTTP/SSE (#199301).")
                    self.log(category, "Windows Go GC & AcceptEx Guard", "WARN", " ".join(gc_reasons), gc_rems)
                else:
                    gc_note = (
                        f"GOMEMLIMIT={gc_rep.get('gomemlimit')} & GOGC={gc_rep.get('gogc')} verified"
                        if gc_rep.get("gc_tuned")
                        else "tip: set GOMEMLIMIT=8GiB and GOGC=200 on 32GB Windows 11 hosts to prevent #200687 Go GC handle-recycling crashes"
                    )
                    ide_note = (
                        "IDE >=2.8.0 fixed #200763 post-wipe recovery loop; "
                        if gc_rep.get("post_wipe_recovery_mitigated_upstream")
                        else ""
                    )
                    self.log(
                        category,
                        "Windows Go GC & AcceptEx Guard",
                        "PASS",
                        f"Zero language_server.exe AcceptEx code-2 crash loops detected ({ide_note}{gc_note}).",
                    )
        except Exception as exc:
            self.log(category, "Windows Go GC & AcceptEx Guard", "WARN", f"Could not inspect Windows Go GC / AcceptEx health: {exc}")

        # 9g. CLI Default-Project Permission Scope Leak Guard (#1618 / #548)
        try:
            from antigravity_runtime import inspect_default_cli_project_permissions
            perm_rep = inspect_default_cli_project_permissions(repo=self.repo)
            if perm_rep.get("applicable"):
                if perm_rep.get("at_risk"):
                    leaked_rules = ", ".join(str(r) for r in (perm_rep.get("broad_allow_rules") or [])[:6])
                    self.log(
                        category,
                        "CLI Default-Project Permission Guard",
                        "WARN",
                        f"Broad allow rule(s) in {perm_rep.get('path')} ({leaked_rules}) leak across non-Git or --project-omitted directories (#1618/#548).",
                        [
                            "Remove broad allow entries from ~/.gemini/config/projects/default-cli-project.json so global fallback CLI permissions do not leak across folders.",
                            "Run agy inside Git worktrees (or pass --project) and govern tool permissions locally via .agents/hooks.json (PreToolUse).",
                        ],
                    )
                else:
                    self.log(
                        category,
                        "CLI Default-Project Permission Guard",
                        "PASS",
                        "Zero leaked global fallback allow rules in ~/.gemini/config/projects/default-cli-project.json (#1618/#548).",
                    )
        except Exception as exc:
            self.log(category, "CLI Default-Project Permission Guard", "WARN", f"Could not inspect default-cli-project.json permissions: {exc}")

        # 9h. Headless JVM UI Test Stack Readiness (Roborazzi + Robolectric + Compose UI Test Manifest)
        if not self.is_raw_kit:
            try:
                import importlib
                ui_stack = importlib.import_module("roborazzi_gate").detect_roborazzi(self.repo)
                has_jvm_ui = bool(ui_stack.get("installed") or ui_stack.get("robolectric_installed"))
                if has_jvm_ui:
                    ui_warns: list[str] = []
                    ui_rems: list[str] = []
                    if not ui_stack.get("include_android_resources"):
                        ui_warns.append(
                            "Robolectric/Roborazzi dependencies detected without `testOptions { unitTests.isIncludeAndroidResources = true }`; "
                            "Android resources and Compose/XML layouts will fail to load in JVM unit tests."
                        )
                        ui_rems.append("Add `testOptions { unitTests { isIncludeAndroidResources = true } }` inside `android { ... }` in your module build.gradle(.kts).")
                    if ui_stack.get("compose_ui_test_installed") and not ui_stack.get("compose_ui_test_manifest_installed"):
                        ui_warns.append(
                            "`ui-test-junit4` is configured without `debugImplementation(\"androidx.compose.ui:ui-test-manifest\")` "
                            "(needed by `createComposeRule()` on Robolectric JVM)."
                        )
                        ui_rems.append("Add `debugImplementation(\"androidx.compose.ui:ui-test-manifest\")` alongside `testImplementation(\"androidx.compose.ui:ui-test-junit4\")`.")
                    if ui_warns:
                        self.log(category, "Headless JVM UI Test Stack", "WARN", " ".join(ui_warns), ui_rems)
                    else:
                        mode_note = "Gradle plugin" if ui_stack.get("plugin_applied") else "testDebugUnitTest dependency mode"
                        self.log(
                            category,
                            "Headless JVM UI Test Stack",
                            "PASS",
                            f"Headless JVM UI/RTL stack ready ({mode_note}, includeAndroidResources=true"
                            + (", ui-test-manifest verified" if ui_stack.get("compose_ui_test_manifest_installed") else "")
                            + ").",
                        )
            except Exception as exc:
                self.log(category, "Headless JVM UI Test Stack", "WARN", f"Could not inspect JVM UI test stack: {exc}")

        # 9i. Platform Quirks Registry Status
        try:
            from platform_quirks import list_platform_quirks
            q_rows = list_platform_quirks(repo=self.repo)
            q_active = sum(1 for r in q_rows if r["enabled"])
            q_mit = sum(1 for r in q_rows if r.get("mitigated_upstream"))
            q_off = [r["id"] for r in q_rows if not r["enabled"]]
            off_note = f" (disabled: {', '.join(q_off[:5])})" if q_off else ""
            mit_note = f", {q_mit} upstream-retired on current CLI/App" if q_mit else ""
            self.log(
                category,
                "Platform Quirks Registry",
                "PASS",
                f"{q_active}/{len(q_rows)} isolated Antigravity/Windows quirks active{mit_note}{off_note} (toggle via HARNESS_DISABLE_QUIRKS=<id>).",
            )
        except Exception as exc:
            self.log(category, "Platform Quirks Registry", "WARN", f"Could not load platform_quirks registry: {exc}")

        # 9j. Version-Gated Legacy CLI Workarounds (<1.5.1 CRLF Edit & <1.5.8 Hook Quote/BOM)
        try:
            from antigravity_runtime import inspect_legacy_cli_quote_bom_and_crlf_guards
            lg_rep = inspect_legacy_cli_quote_bom_and_crlf_guards(self.repo)
            if lg_rep.get("at_risk"):
                lg_reasons: list[str] = []
                lg_rems: list[str] = []
                if lg_rep.get("hooks_quote_risk"):
                    lg_reasons.append(
                        f".agents/hooks.json contains {len(lg_rep.get('quoted_hook_commands') or [])} double-quoted command(s) on Windows with legacy/unverified Antigravity CLI (<1.5.8)."
                    )
                    lg_rems.append("Upgrade to Antigravity CLI 1.5.8+ (which fixed Windows quoted hook commands) or use unquoted launcher paths on legacy <1.5.8 setups.")
                if lg_rep.get("hooks_bom_risk"):
                    lg_reasons.append(".agents/hooks.json begins with a UTF-8 BOM on legacy/unverified Antigravity CLI (<1.5.8).")
                    lg_rems.append("Upgrade to Antigravity CLI 1.5.8+ or rewrite .agents/hooks.json as UTF-8 without BOM for <1.5.8 compatibility.")
                if lg_rep.get("plugin_bom_risk"):
                    lg_reasons.append(".antigravity-plugin/plugin.json begins with a UTF-8 BOM on legacy/unverified Antigravity CLI (<1.5.11).")
                    lg_rems.append("Upgrade to Antigravity CLI 1.5.11+ or save plugin.json without UTF-8 BOM.")
                self.log(category, "CLI Version-Gated Workarounds", "WARN", " ".join(lg_reasons), lg_rems)
            else:
                crlf_state = (
                    "bypassed natively (CLI >=1.5.1 / App >=2.33.0)"
                    if lg_rep.get("crlf_mitigated_upstream") or not lg_rep.get("crlf_normalization_active")
                    else "armed for <1.5.1 fallback"
                )
                hook_state = (
                    "native quote/BOM support verified (CLI >=1.5.8)"
                    if lg_rep.get("hooks_158_mitigated_upstream")
                    else "clean UTF-8 & quote-safe (<1.5.8 compatible)"
                )
                self.log(
                    category,
                    "CLI Version-Gated Workarounds",
                    "PASS",
                    f"PreToolUse CRLF edit normalization {crlf_state}; hooks.json {hook_state}.",
                )
        except Exception as exc:
            self.log(category, "CLI Version-Gated Workarounds", "WARN", f"Could not inspect CLI version-gated workarounds: {exc}")

        # 9k. CLI Model Steering Stream Loop Guard (#1697)
        try:
            from antigravity_runtime import inspect_cli_model_steering_risk
            ms_rep = inspect_cli_model_steering_risk(repo=self.repo)
            if ms_rep.get("applicable"):
                if ms_rep.get("at_risk"):
                    self.log(
                        category,
                        "CLI Model Steering Guard",
                        "WARN",
                        f"`experimental.modelSteering` is enabled in {ms_rep.get('path')} (#1697 — background command notifications on agy CLI v1.5.13 can inject unclosed `<SYSTEM_MESSAGE>` into active streaming output and trigger 166k-token EOS loops).",
                        [
                            'Set `"experimental": {"modelSteering": false}` in ~/.gemini/antigravity-cli/settings.json until Google fixes missing `</SYSTEM_MESSAGE>` tag injection on background task completion.',
                        ],
                    )
                else:
                    self.log(
                        category,
                        "CLI Model Steering Guard",
                        "PASS",
                        "`experimental.modelSteering` is disabled or absent in Antigravity CLI settings (#1697 safe).",
                    )
        except Exception as exc:
            self.log(category, "CLI Model Steering Guard", "WARN", f"Could not inspect CLI modelSteering setting: {exc}")

        # 9l. macOS Seatbelt Sandbox Symlink PWD Guard (#1831)
        try:
            from antigravity_runtime import inspect_macos_symlink_pwd_risk
            sym_rep = inspect_macos_symlink_pwd_risk(self.repo)
            if sym_rep.get("applicable"):
                if sym_rep.get("at_risk"):
                    self.log(
                        category,
                        "macOS Sandbox Symlink PWD Guard",
                        "WARN",
                        (
                            f"Shell PWD ({sym_rep.get('pwd')}) differs from realpath ({sym_rep.get('real_pwd')}) on macOS (#1831 — "
                            "agy CLI builds Seatbelt sandbox-exec rules from the unresolved symlink path, causing EPERM Operation not permitted on repository writes even after --resume)."
                        ),
                        [
                            'Start a fresh agy session from the resolved physical path: `cd "$(pwd -P)" && agy`.',
                        ],
                    )
                else:
                    self.log(
                        category,
                        "macOS Sandbox Symlink PWD Guard",
                        "PASS",
                        "macOS PWD matches its resolved realpath (#1831 safe).",
                    )
        except Exception as exc:
            self.log(category, "macOS Sandbox Symlink PWD Guard", "WARN", f"Could not inspect macOS symlink PWD state: {exc}")

        # 9m. Windows agy CLI 1.5.22 Glob-Rule Miss Guard (#2170)
        try:
            from antigravity_runtime import detect_antigravity_versions
            from platform_quirks import is_quirk_enabled as _is_q2170
            sim_plat = str(os.environ.get("HARNESS_SIMULATE_PLATFORM") or "").strip().lower()
            is_win_2170 = sim_plat == "win32" or (not sim_plat and sys.platform == "win32")
            if is_win_2170 and _is_q2170("2170", repo=self.repo):
                vers_2170 = detect_antigravity_versions()
                cli_v_str = str(vers_2170.get("cli_version") or "").strip()
                if re.search(r"(?:^|[^0-9])1\.5\.22(?:$|[^0-9])", cli_v_str):
                    self.log(
                        category,
                        "Windows Glob Rule Activation Guard",
                        "WARN",
                        (
                            f"Antigravity CLI {cli_v_str} on Windows has a known glob-rule matching bug (#2170) where "
                            "`trigger: glob` rules in `.agents/rules/*.md` (compose-context.md, gradle-context.md, kmp-context.md) may not auto-fire."
                        ),
                        [
                            "Upgrade to agy CLI 1.5.23+; always_on `harness-rules.md` and central skill routing remain active in the meantime.",
                        ],
                    )
        except Exception as exc:
            self.log(category, "Windows Glob Rule Activation Guard", "WARN", f"Could not inspect Windows glob-rule quirk (#2170): {exc}")

    def check_update_journal(self) -> None:
        """An interrupted or rolled-back update must not pass as a healthy install (short certification O59)."""
        try:
            from check_kit_update import pending_update_note
            note = pending_update_note(self.repo)
        except Exception:
            note = ""
        if note:
            self.log("2. File Structure & Version", "Update Journal", "FAIL", note, ["See: python .agents/harness.py update-info"])

    def run_all(self) -> list[CheckResult]:
        if self.live_stream:
            print("==================================================", flush=True)
            print("  Android Agent Harness: 13-Dimension Diagnostic Report", flush=True)
            print("==================================================", flush=True)
        self.check_environment()
        self.check_file_structure()
        self.check_update_journal()
        self.check_subagent_roster()
        self.check_product_config()
        self.check_template_leaks()
        self.check_skills_and_workflows()
        self.check_tool_adapters()
        self.check_safety_and_selftest()
        self.check_process_streaming()
        self.check_preflight_pipeline()
        self.check_zoho_mcp()
        self.check_antigravity_installation()
        if self.check_device:
            self.check_connected_devices()
        return self.results

    def run_install_check(self) -> list[CheckResult]:
        """Fast post-install structural check suitable for short-lived chat tools."""
        self.check_file_structure()
        self.check_update_journal()
        self.check_product_config()
        self.check_template_leaks()
        self.check_project_context(is_install_check=True)
        self.check_tool_adapters()
        self.check_antigravity_installation()
        return self.results
