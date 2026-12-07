---
name: android-security-billing
description: Enforces security, authentication, cryptography, PendingIntent/Manifest hardening, sensitive user data protection, and Google Play Billing verification rules. Don't use for non-sensitive UI styling or pure layout tweaks.
version: 2.0.0
kernel-major: 2
disable-slash-command: true
---

# Android Security, Authentication, and Billing

Activated when the classifier selects `AUTH`, `BILLING`, `CRYPTO`, `SECURITY`, `SENSITIVE_DATA`, or `MANIFEST_PERMISSION`.

## Mandatory Controls
- Treat authentication, Play Billing purchase verification/acknowledgement, and cryptographic formats as public contracts.
- Never log credentials, tokens, authorization headers, PII, or unredacted billing payloads; keep secrets outside repository files and evidence logs.
- Validate exported components, deep-link `Intent` inputs, `FileProvider` URI grants, and explicit `PendingIntent` mutability (`FLAG_IMMUTABLE` by default).
- Never weaken TLS, certificate pinning, signature verification, or token expiry checks to pass tests.
- Cover success, user cancellation, network retry, duplicate delivery, expired session, and provider error seams in unit tests without executing live charges.
