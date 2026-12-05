---
trigger: glob
globs: "**/ui/**/*.kt, **/*Screen.kt, **/*Preview.kt, **/*Theme.kt, **/res/layout/*.xml"
description: Compose and Android UI layout, RTL, and preview guidance.
---
<!-- managed-by: android-agent-harness -->

Keep `.agents/rules/harness-rules.md` authoritative. Load `.agents/skills/compose-inspector/SKILL.md` for Jetpack Compose state, stability, and modularity (`<= 450` pure code lines target, `[GOD_FILE]` block at `> 650` on new files), and `.agents/skills/android-ui-diagnostics/SKILL.md` for optional `android-ui` preview rendering, `android-inspect` symbol lookups, or JVM `roborazzi` bounds checks. Verify loading/error/empty states, RTL (`ar`), dark/light contrast, and string-resource parity (`values/` + `values-ar/`). Previews never replace routed unit-test, review, or device gates.
