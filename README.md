# Guardian Shield AI — Member 3 foundation

Android and backend bridge for a local scam-warning hackathon prototype. Members 1, 2, and 4 will add speech, intelligence, and guardian dashboard modules on their branches.

See [setup and Galaxy S24 USB checks](docs/setup.md), [API contracts](docs/API.md), [Android usage](android-elderly/README.md), and the original [instructions](docs/initial-instructions.md) plus [security requirements](docs/security-requirements.md).

Implemented: QR/manual one-time pairing and guardian-issued recovery; temporary guardian settings unlock; encrypted trusted contact and user-initiated dialer; authenticated sessions and WebSockets; foreground microphone capture and bounded PCM routing to AI; warnings and fixed guardian commands; reconnection; persistent sessions/incident metadata; AES-256-GCM guardian envelopes, queue expiry, acknowledgment and deduplication; browser connection tickets; explicit trusted-demo or TLS launcher; isolated mock AI and guardian receiver for integration.

The mock worker is visibly labeled and does not transcribe speech or detect scams. Real models/classification and the guardian web UI remain other modules. The phone does not intercept cellular calls or run a background monitoring service. On-phone offline inference is not installed; the phone needs a local processor. No claim of protection is made when that processor is unavailable.

See the [Galaxy S24 test record](docs/s24-device-test.md) for observed hardware results and remaining checks. The mock worker does not validate real scam detection.
