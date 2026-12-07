---
name: compose-inspector
description: Governs Jetpack Compose UI state hoisting, stability contracts (`@Immutable`/`@Stable`), recomposition safety, RTL/accessibility support, and component modularity (`GOD_FILE` guard). Don't use for pure backend, Gradle, or non-UI database tasks.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---

# Compose Inspector & Layout Verifier

## 1. Stability, State Hoisting & Lifecycle Collection
- Diagnose recomposition issues before adding `@Immutable` or `@Stable`; standard `List`/`Set`/`Map` interfaces are not immutable guarantees unless backed by immutable collections or defensive state models.
- Collect `StateFlow` in Compose with `collectAsStateWithLifecycle()`. Hoist state above stateless screen/section composables so previews and Robolectric/Compose UI tests run without ViewModels or network dependencies.
- Key lazy list items deterministically (`items(items, key = { it.id })`) and avoid heavy allocations or I/O inside composition.

## 2. Component Modularity (`GOD_FILE` Guard)
- Keep newly created production Kotlin UI files focused (`<= 450` pure code lines target; `fast_kt_lint` blocks **newly created** production files exceeding `650` pure code lines as `[GOD_FILE]`, excluding KDoc, comments, and blank lines; edits to existing files emit non-blocking advisories). Split distinct dialogs, sheets, cards, and state reducers into cohesive sibling files under `components/` when structuring new screens.

## 3. RTL (`ar`), Accessibility & Shared Back Navigation
- Use `Arrangement.spacedBy`, `padding(start = ..., end = ...)`, and `Icons.AutoMirrored` so Arabic RTL mirrors cleanly without hardcoded left/right biases.
- Provide `contentDescription` on interactive icons, preserve `48.dp` minimum touch targets, and verify `BackHandler` / navigation pop behavior across all entry callers.
