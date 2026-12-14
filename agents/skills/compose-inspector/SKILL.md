---
name: compose-inspector
description: Governs Jetpack Compose UI state hoisting, stability contracts (`@Immutable`/`@Stable`), recomposition safety, RTL/accessibility support, and component modularity (`GOD_FILE` guard). Don't use for pure backend, Gradle, or non-UI database tasks.
version: 2.2.1
kernel-major: 2
disable-slash-command: true
---

# Compose Inspector & Layout Verifier

## 1. Stability, State Hoisting & Lifecycle Collection
- Diagnose recomposition issues before adding `@Immutable` or `@Stable`; standard `List`/`Set`/`Map` interfaces are not immutable guarantees unless backed by immutable collections or defensive state models.
- Collect `StateFlow` in Compose with `collectAsStateWithLifecycle()`. Hoist state above stateless screen/section composables so previews and Robolectric/Compose UI tests run without ViewModels or network dependencies.
- Key lazy list items deterministically (`items(items, key = { it.id })`) and avoid heavy allocations or I/O inside composition.
- Never use `BoxWithConstraints` (`SubcomposeLayout`) inside `LazyColumn` items — draw custom proportion bars/tracks with `Canvas` + `drawWithCache`/`remember`; implement custom modifiers via `ModifierNodeElement` + `Modifier.Node` instead of deprecated `Modifier.composed { }`.
- Never hardcode `darkTheme = true`/`false` inside Light/Dark multi-preview `@Preview` functions; wrap standalone sheet/dialog previews in a themed canvas background; guard decorative `rememberInfiniteTransition` behind reduced motion without pausing functional/clinical countdown timers.

## 2. Component Modularity (`GOD_FILE` Guard)
- Keep newly created production Kotlin UI files focused (`<= 450` pure code lines target; `fast_kt_lint` blocks **newly created** production files exceeding `650` pure code lines as `[GOD_FILE]`, excluding KDoc, comments, blank lines, `package`/`import`, and `@Preview` functions; edits to existing files emit non-blocking advisories). Split distinct dialogs, sheets, cards, and state reducers into cohesive sibling files under `components/` when structuring new screens.

## 3. RTL (`ar`), Accessibility & Shared Back Navigation
- Use `Arrangement.spacedBy`, `padding(start = ..., end = ...)`, and `Icons.AutoMirrored` so Arabic RTL mirrors cleanly without hardcoded left/right biases.
- Provide `contentDescription` on interactive icons, preserve `48.dp` minimum touch targets, and verify `BackHandler` / navigation pop behavior across all entry callers.
- Wrap ratios/timers (`8/10`, `5:23`) in `LayoutDirection.Ltr` and wrap signed deltas/rates in Arabic RTL with LTR isolates (`\u2066...\u2069`); apply `.navigationBarsPadding().imePadding()` on full-screen footers and input sheets.

## 4. Motion, Tactile Craft & Anti-Slop
- **Animate with restraint**: Never animate high-frequency routine taps or keyboard actions; animate only to clarify spatial continuity, state transitions, or user feedback, and respect Reduced Motion for decorative loops.
- **Interruptible springs & asymmetric timing**: Prefer interruptible `spring(...)` over rigid `tween` for interactive gestures/presses; keep routine UI transitions `150–250ms` (never `> 300ms`) with exits faster than enters, and never animate entrances from `scale = 0f` (start at `0.92f..0.95f` + alpha).
- **GPU-only animation path & `Canvas` over Lottie**: Drive animated transforms and alpha inside `Modifier.graphicsLayer { ... }` so animation frames skip composition and layout. Prefer `Canvas` + `Modifier.drawWithCache` + `graphicsLayer` over Lottie for simple/medium loops (flames, halos, rings, pulses — zero per-frame allocations, live theme tinting); **never run Lottie inside repeated `LazyColumn` rows**, reserving Lottie strictly for complex multi-layer animations (max 1 active on screen, paused under Reduced Motion).
- **Tactile press craft**: Give interactive cards/buttons subtle press feedback (`~0.97f` scale + restrained haptics) without neon outer glows.
- **Visual discipline & `DESIGN.md`**: Consult the repo's `DESIGN.md` SSOT when present; keep one unmistakable primary CTA per screen/sheet; prefer dimension-matched skeleton shimmers over bare centered spinners for content loads; prefer grouped surfaces or hairline dividers over uniform nested card walls.
- **Missing or weak visual assets (PO approval first)**: Never ship placeholder boxes or improvised icons/art — propose a visual upgrade to the developer first (following `company-visual-craft` when available): Vector XML/`ImageVector` for UI icons (`<=32dp`) and minimal line/flat empty-state art, `image-generator` (Nano Banana) + optimized PNG (KMP Android+iOS, stepping down `--max-px` if `>250KB`) or WebP (Android-only) with zero embedded text or clinical anatomy for rich textured/editorial medallions & illustrations, and Compose `Canvas` (or Lottie JSON for complex multi-layer motion); preview before integrating.
