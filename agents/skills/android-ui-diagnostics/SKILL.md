---
name: android-ui-diagnostics
description: Runs Compose preview discovery/rendering (`android-ui`) for visual UI verification, live Android Studio symbol/docs inspection (`android-inspect`), and headless JVM Roborazzi bounds checks. Don't use as a substitute for unit-test or device verification.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---

# Android UI, Studio Inspection & Roborazzi Diagnostics

Self-contained zero-hop guide for Antigravity `android-cli-plugin` visual Compose preview verification and headless JVM layout checks. Never auto-install SDK tools or start emulators without explicit request.

## 1. Compose Preview Loop (`android-ui`)
1. Probe once when inspecting UI: `python .agents/harness.py android-ui capabilities --json`.
2. Discover module previews: `python .agents/harness.py android-ui list --reference :<module> [--filter ScreenName]`.
3. Render bounded representative states (loading/content/error, RTL `ar`, dark/light, font scale): `python .agents/harness.py android-ui render --fqn <PreviewFqn>` and inspect rendered PNGs.

## 2. Semantic Symbol & Official Docs Lookup (`android-inspect`)
Requires installed Android CLI (and running Android Studio for workspace index queries):
- `python .agents/harness.py android-inspect capabilities` / `studio-status`
- `python .agents/harness.py android-inspect declaration <Symbol> --file <path>` / `usages <fqn>` / `analyze <path>`
- `python .agents/harness.py android-inspect docs-search "<query>"` -> `docs-fetch kb://android/<id>` (never send private source or logs in queries).

## 3. Roborazzi Headless JVM `.uitree.json` Bounds Check
When `io.github.takahirom.roborazzi` is present (`python .agents/harness.py roborazzi capabilities --json`), run `python .agents/harness.py roborazzi verify` (or `roborazzi inspect-tree`) to catch zero-size controls, RTL clipping, and sibling overlap on the JVM before APK assembly.

## 4. Full-Height Screen & Neural UI Map (`ui-map`)
For full-height scrollable screens, popups/sheets, shared components, states, navigation flows, and post-edit visual diffs, load `.agents/skills/ui-neural-map/SKILL.md` and run `python .agents/harness.py ui-map sync` -> `ui-map diff --montage` (or `ui-map open` to browse `.agents/ui-map/ui-map.html`).
