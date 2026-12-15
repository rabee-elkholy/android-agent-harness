# Quickstart

## Requirements

- Python 3.10 or newer
- Git checkout
- Root Gradle Wrapper in the **Native Android** or **KMM / KMP** project (`:app`, `:composeApp`, `:androidApp`, `:shared`) for Gradle/test/APK gates
- ADB connected physical device or emulator when using `device` / `debug` / `e2e`

## Chat installation (recommended)

Open your Android/KMP project root in **Google Antigravity** (Orchestrator or single-model session) and paste:

```text
Read https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.13/docs/install-or-update-prompt.md and follow all instructions.
```

What happens automatically and non-destructively:
1. Clones the pinned `v2.0.0` release into `~/.android-harness/kit` (outside your app repository).
2. Runs the non-destructive setup wizard, installs `.agents/`, `AGENTS.md`, `GEMINI.md` (when selected), and records ownership in `.harness-setup/ownership-v2.json`.
3. Runs `doctor --install-check --json` to verify hook schema, Python executable resolution, release checksums, and the always-on instruction budget (`<= 8 KB`).

## Terminal installation (alternative)

```bash
# 1. Install or upgrade from a local kit checkout
python ~/.android-harness/kit/harness_cli.py init --repo /path/to/app --kit ~/.android-harness/kit
python ~/.android-harness/kit/harness_cli.py doctor --install-check --repo /path/to/app --kit ~/.android-harness/kit --json

# 2. Upgrading a v1.x installation cleanly to v2.0.0
python ~/.android-harness/kit/harness_cli.py init --repo /path/to/app --kit ~/.android-harness/kit --replace-legacy
```

## Daily Commands Inside Your App Repo

```bash
python .agents/harness.py check                 # fast zero-token lint, strings, Room, KMP, drift check
python .agents/harness.py check --staged        # check staged files only
python .agents/harness.py pre-commit --install  # optional Git pre-commit hook running check --staged
python .agents/harness.py test --impacted       # run impacted JVM unit tests
python .agents/harness.py assemble              # serialized debug APK build
python .agents/harness.py device install-start --build
python .agents/harness.py debug logs --lines 200
python .agents/harness.py doctor --json
```

See [Tool Support](https://raw.githubusercontent.com/rabee-elkholy/android-agent-harness/v2.2.13/docs/tool-support.md) and [Architecture](architecture.md) for details.
