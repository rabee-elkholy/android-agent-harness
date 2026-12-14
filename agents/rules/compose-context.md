---
trigger: glob
globs: "**/ui/**/*.kt, **/presentation/**/*.kt, **/*Screen.kt, **/*Sheet.kt, **/*Dialog.kt, **/*Preview.kt, **/*Theme.kt, **/res/layout/*.xml"
description: Compose and Android UI layout, RTL, and preview guidance.
---
<!-- managed-by: android-agent-harness -->

Keep `.agents/rules/harness-rules.md` authoritative. Load `.agents/skills/compose-inspector/SKILL.md` for Jetpack Compose state, stability, and modularity (`<= 450` pure code lines target, `[GOD_FILE]` block at `> 650` on new files), and `.agents/skills/android-ui-diagnostics/SKILL.md` for optional `android-ui` preview rendering, `android-inspect` symbol lookups, or JVM `roborazzi` bounds checks. Verify loading/error/empty states, RTL (`ar`), dark/light contrast, and string-resource parity (`values/` + `values-ar/`). Previews never replace unit tests or device/UI checks.

- **Performance & Custom Modifiers:** Never use `BoxWithConstraints` (`SubcomposeLayout`) inside `LazyColumn` items — draw custom proportion bars/tracks with `Canvas` + `drawWithCache`/`remember`; implement custom modifiers via `ModifierNodeElement` + `Modifier.Node` (never deprecated `Modifier.composed { }`).
- **Previews & Motion:** Never hardcode `darkTheme = true`/`false` inside Light/Dark multi-preview `@Preview` functions; wrap standalone sheet/dialog previews in a themed canvas background; guard decorative `rememberInfiniteTransition` behind reduced motion without pausing functional/clinical countdown timers.
- **RTL, Numerals & 360dp Edge-to-Edge:** Wrap ratios/timers (`8/10`, `5:23`) in `LocalLayoutDirection provides LayoutDirection.Ltr` and wrap signed deltas/rates in Arabic RTL with LTR isolates (`\u2066...\u2069`); never apply negative `letterSpacing` or fake italics to Arabic text; localize units and transitions via `strings.xml`; apply `.navigationBarsPadding().imePadding()` on full-screen footers and input sheets; avoid packing 2+ badges beside a trailing CTA in one unweighted `Row` on `360dp` viewports; use non-deprecated M3 `Slider(state = SliderState(...))` and `SwipeToDismissBox(onDismiss = ...)`.
