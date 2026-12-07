---
name: kotlin-coroutines-expert
description: Governs structured concurrency, `CoroutineScope` lifetimes, `StateFlow`/`SharedFlow` state modeling, cancellation safety, dispatcher injection, and `kotlinx-coroutines-test` (`runTest`) verification. Don't use for static XML resources or non-concurrent code.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---

# Kotlin Coroutines & Reactive Flow Expert

## 1. Structured Concurrency & Dispatcher Injection
- Launch coroutines exclusively in lifecycle-bound scopes (`viewModelScope`, `lifecycleScope` with `repeatOnLifecycle`, or injected application scopes) — **never `GlobalScope`**.
- Inject `CoroutineDispatcher`s (`Dispatchers.IO`, `Dispatchers.Default`, `Dispatchers.Main.immediate`) via constructor/DI rather than hardcoding them inside repositories or use cases.
- Use `coroutineScope` for fail-together parallel decomposition and `supervisorScope` when child failures must be isolated.

## 2. Cancellation & Flow Safety
- **Never swallow `CancellationException`**: rethrow immediately (`catch (e: CancellationException) { throw e }`) or catch specific domain/IO exceptions.
- Expose read-only `StateFlow<UiState>` via `asStateFlow()` or `stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), initial)` and one-shot events via bounded `Channel(Channel.BUFFERED)` or state-backed consumables.

## 3. Deterministic Coroutine Testing
- Use `runTest` (`kotlinx-coroutines-test`) with `StandardTestDispatcher` / `MainDispatcherRule` (`Dispatchers.setMain`); never use `runBlocking` or `Thread.sleep` in `*Test.kt`.
