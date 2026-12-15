# Android Agent Harness chat installer
> **Kit Repository**: `https://github.com/rabee-elkholy/android-agent-harness.git`
> **Kit version**: `v2.2.13`

Never bypass hooks. Keep files in English. Run commands directly; ask for explicit confirmation before mutating files or running kit bootstrap/install. Short on purpose: the kit prints Phases 3-5.

## Phase 1: Read-only discovery
Pick the mode; never delete project files.
- INSTALL: no `.agents` and no `.harness-setup`. An app-owned `.agents`: STOP, the developer moves it first.
- UPDATE: `.harness-setup/ownership-v2.json` exists. If `.agents/VERSION` matches or is newer than `<version>`, STOP (up to date).
- LEGACY UPGRADE (`v1.x` -> `v2.0.0`): `.harness-setup/ownership-v1.json` exists -> use `init --replace-legacy` in Phase 4.
Require a root Gradle Wrapper for Android/KMP projects.

## Phase 2: Kit bootstrap approval
`<cache-root>` is `~/.android-harness`; `<kit-dir>` is `<cache-root>/kit` at detached `v2.2.13`; `<staging-dir>` is `<cache-root>/kit-stage-<version>-<nonce>`. Both MUST NOT be inside `<app-root>`; both stay external to the app repository. Never run a clone command without an explicit destination. Never clone to `<app-root>/android-agent-harness` or `<app-root>/kit`.
**STOP AND WAIT FOR EXPLICIT KIT BOOTSTRAP APPROVAL.** Permits cache operations only, not app installation/removal. Then run:
1. `git clone --depth 1 --branch v2.2.13 --single-branch https://github.com/rabee-elkholy/android-agent-harness.git <staging-dir>`
2. `python <staging-dir>/harness_cli.py kit-promote --staging <staging-dir>` (checks `describe --tags --exact-match`, keeps the old kit as `<kit-dir>.previous`)
3. `python <kit-dir>/harness_cli.py chat-steps --repo <app-root>`: follow the Phases 3-5 it prints.
END OF PAGE (Phases 1-2).
