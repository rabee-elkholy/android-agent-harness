"""Canonical public command catalog for the Android Agent Harness v2 CLI."""
from __future__ import annotations

PUBLIC_COMMANDS: tuple[tuple[str, str], ...] = (
    ("check", "Fast stateless Android/KMP static, lint, strings, and architecture gate (alias: preflight)"),
    ("preflight", "Alias for check"),
    ("test", "Impacted or full JVM unit tests with serialized Gradle execution"),
    ("compile", "Scoped Kotlin/Java compile verification via serialized Gradle"),
    ("assemble", "Serialized APK build via run_gradle_task.py"),
    ("gradle", "Serialized custom Gradle/KMP tasks via run_gradle_task.py with bounded output"),
    ("device", "Physical device / emulator / iOS Simulator install, start, status, uninstall"),
    ("debug", "Stateless ADB logcat, crash capture, and live debugging tools"),
    ("e2e", "Autonomous phone E2E flow runner over ADB/UIAutomator"),
    ("qa", "Feature QA dossier packer, persistent impact-aware test ledger, UX review & dual reports"),
    ("maestro", "Maestro YAML flow discovery and runner"),
    ("android-ui", "Headless Android UI / Compose preview screenshot renderer"),
    ("android-inspect", "Indexed Kotlin symbol inspector and official docs search"),
    ("roborazzi", "JVM screenshot regression verification via Roborazzi"),
    ("ui-map", "Full-height Roborazzi screen & neural UI map (init, sync, diff, status, query, open)"),
    ("health", "Zero-token repo health score, SARIF/BuildHealth, and LeakCanary checks"),
    ("graph", "Project module and symbol dependency graph queries"),
    ("dep-inspect", "Dependency bytecode API surface inspector"),
    ("symbol", "Deterministic Kotlin/Java symbol search and safe scoped edit"),
    ("context", "Generate or inspect .agents/project-context modules and architecture drift"),
    ("workspace", "Companion workspace path matching and git safety checks"),
    ("baseline", "Capture build, test, or visual baselines"),
    ("pre-commit", "Install, uninstall, or inspect the optional Git pre-commit hook"),
    ("doctor", "Diagnose kit integrity, Python config, hooks, Gradle, ADB, and instruction budget"),
    ("repair", "Repair managed harness files, hooks, and adapters in place"),
    ("version", "Print the installed harness version"),
    ("update-info", "Print install and upgrade instructions for this repository"),
    ("commands", "List all public harness v2 commands"),
)


def get_public_commands() -> list[dict[str, str]]:
    """Return the canonical ordered list of command/description dictionaries."""
    return [{"command": cmd, "description": desc} for cmd, desc in PUBLIC_COMMANDS]
