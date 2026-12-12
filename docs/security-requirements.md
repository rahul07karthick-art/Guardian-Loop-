# Security and Offline-First Engineering Requirements

These requirements are mandatory for Guardian Shield AI.

## A. API keys and secrets management

1. Never hardcode API keys, passwords, tokens, private keys, or database credentials in source code.
2. Never commit `.env`, keystores, signing keys, private certificates, or credentials to GitHub.
3. Create `.env.example` containing placeholder values only.
4. Use environment variables for backend secrets.
5. Add secret files and local configuration files to `.gitignore`.
6. Do not put private API keys inside Android or React application code. Client-side environment variables are not secret.
7. Do not expose backend credentials through API responses, application logs, error messages, or browser developer tools.
8. If an optional external AI API is used, requests must go through an authenticated backend service. Never embed its secret key in the mobile or web application.
9. Prefer local inference models that do not require API keys.
10. If a credential is accidentally committed, treat it as compromised and rotate it. Removing it from the latest commit is not sufficient.

## B. Device authentication and communication security

1. Pair elderly and guardian devices using a one-time QR code or pairing token.
2. Pairing tokens must expire and must not be reusable.
3. Authenticate WebSocket connections.
4. Authorize every guardian command against the paired device and session.
5. Use TLS when communicating over networks that are not fully trusted.
6. Do not treat possession of a local IP address as authentication.
7. Use cryptographically secure random identifiers and tokens.
8. Protect against replayed messages using event IDs, timestamps, sequence numbers, and session validation.
9. Store sensitive credentials using Android Keystore on Android.
10. Protect backend encryption keys with appropriate OS-level secret storage or environment-based deployment configuration.

## C. Encryption and privacy

1. Encrypt sensitive guardian notifications using authenticated encryption such as AES-256-GCM.
2. Use unique nonces for every encryption operation. Never reuse a nonce with the same key.
3. Authenticate encrypted messages and validate their integrity before processing.
4. Do not transmit raw audio to the guardian.
5. Redact OTPs, phone numbers, bank information, and identity numbers before sharing transcript evidence.
6. Avoid storing full transcripts unless explicitly needed for the demonstration and disclosed to the user.
7. Do not log audio, OTPs, credentials, or unredacted personal information.
8. Delete temporary audio buffers and session-specific sensitive data when a session ends.
9. Keep only the minimum incident metadata needed for the guardian history.

For the hackathon prototype, use pre-paired devices and a clearly documented key provisioning process. Do not invent a secure key exchange protocol.

## D. Offline-first architecture

The core application must work without internet access.

The following functions must be available offline after initial installation and model setup:

- Audio input from supported sources.
- Speech recognition using locally installed models.
- Language identification where supported by local models.
- Scam signal detection.
- Context-aware risk scoring.
- PII redaction.
- Elderly user warnings.
- Local incident history.
- Guardian alerts over the same local Wi-Fi network.

Do not make external cloud APIs mandatory for any core feature.

### Network modes

**Mode 1: Internet available**

- Core processing remains local.
- Optional external services may be used only when explicitly configured.
- No cloud dependency is required for core protection.

**Mode 2: Internet unavailable, local Wi-Fi available**

- Both phones and laptops communicate over the local network.
- Backend, AI models, and dashboard run locally.
- Guardian alerts continue over local WebSockets.
- No external DNS, cloud authentication, or internet API should be required.

**Mode 3: Internet and local network unavailable**

- The elderly phone must retain local protection features supported by its installed models and app.
- Local warnings and incident storage should continue.
- Guardian notification cannot be guaranteed until a communication path becomes available.
- Queue eligible encrypted alerts locally and deliver them after reconnection, with expiry and duplicate prevention.

## E. Offline installation and model preparation

1. Download required model files before the demonstration.
2. Store supported model files locally.
3. Verify model checksums where available.
4. Do not download models during a live demo.
5. Do not assume that an installed application can operate offline if its model files are missing.
6. Provide a setup script or documented installation procedure for both laptops.
7. Cache required web application assets so the guardian dashboard can reopen without internet access.
8. Ensure Android permissions and model files are ready before the demo.

## F. Offline verification tests

Test the following:

- Disable internet while keeping local Wi-Fi enabled.
- Confirm speech recognition still works.
- Confirm scam detection still works.
- Confirm the guardian dashboard receives risk events.
- Confirm the Android application displays warnings.
- Disconnect the guardian device temporarily and reconnect it.
- Confirm queued alerts are delivered once, not repeatedly.
- Restart the backend and verify that persistent incident metadata is recovered.
- Confirm no external API requests are required by the core pipeline.

## G. Security acceptance criteria

- No committed secrets.
- No private API keys in Android or React bundles.
- No unauthenticated guardian WebSocket access.
- No unauthorized guardian commands.
- No unredacted OTP in guardian alerts or application logs.
- Encryption integrity checks pass.
- Replayed event IDs are rejected or safely deduplicated.
- Core demonstration works without internet.
- Loss of connectivity is communicated clearly rather than falsely reporting that a guardian has been notified.

Codex must create security tests for these requirements and document any limitation that cannot be fully implemented during the hackathon.