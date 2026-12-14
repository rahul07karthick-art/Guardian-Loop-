# Guardian Shield AI

Local-first scam-warning prototype with Android capture, an authenticated backend bridge, offline speech transcription, local scam intelligence, and encrypted guardian alerts. Member 4's guardian web dashboard is still a separate deliverable.

See [setup and Galaxy S24 USB checks](docs/setup.md), [API contracts](docs/API.md), [Android usage](android-elderly/README.md), and the original [instructions](docs/initial-instructions.md) plus [security requirements](docs/security-requirements.md).

Implemented: QR/manual one-time pairing and guardian-issued recovery; temporary guardian settings unlock; encrypted trusted contact and user-initiated dialer with an optional local Contacts tab; authenticated sessions and WebSockets; foreground microphone capture and bounded PCM routing; local Whisper transcription and speaker labeling; local rule/classifier scam signals, risk scoring and PII redaction; warnings and fixed guardian commands; reconnection; persistent sessions/incident metadata; AES-256-GCM guardian envelopes, queue expiry, acknowledgment and deduplication; explicit trusted-demo or TLS launcher; mock AI and guardian receiver for transport checks.

For an actual audio-to-risk demo, install the dependencies and models in [setup](docs/setup.md), then run the speech adapter with `GS_INTELLIGENCE_ADAPTER=backend.intelligence.adapter:handle`. The mock worker is visibly labeled and does not transcribe speech or detect scams. The phone does not intercept cellular-call audio directly or run background monitoring; consent-based speakerphone scanning or the opt-in Samsung captions path is required, and a local processor must be connected. These are prototype risk indicators, not proof or calibrated fraud probabilities.

See the [Galaxy S24 test record](docs/s24-device-test.md) for observed hardware results and remaining checks. The mock worker does not validate real scam detection.
