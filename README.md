# Guardian Shield AI — Member 3 foundation

Android and backend bridge for a local scam-warning hackathon prototype. Work is saved locally on `main`; publish only after the owner's review. Members 1, 2, and 4 will add speech, intelligence, and guardian dashboard modules on their branches.

See [setup and Galaxy S24 USB checks](docs/setup.md), [API contracts](docs/API.md), [Android usage](android-elderly/README.md), and the original [instructions](docs/initial-instructions.md) plus [security requirements](docs/security-requirements.md).

Implemented: QR/manual one-time pairing; Android Keystore credential encryption; authenticated sessions and WebSockets; foreground microphone capture and bounded PCM routing to AI; warnings; reconnection; persistent sessions/incident metadata; AES-256-GCM guardian envelopes, queue expiry, acknowledgment and deduplication; browser connection tickets; explicit trusted-demo or TLS launcher; isolated mock AI and guardian receiver for integration.

The mock worker is visibly labeled and does not transcribe speech or detect scams. Real models/classification and the guardian web UI remain other modules. The phone does not intercept cellular calls or run a background monitoring service. On-phone offline inference is not installed; the phone needs a local processor. No claim of protection is made when that processor is unavailable.

Verified: 14 Python tests, one Android WAV format test, debug and unsigned release builds. The [Galaxy S24 basic USB smoke test](docs/s24-device-test.md) passed; denial paths, the full recording cap, and extended behavior checks remain pending. No changes have been pushed.
