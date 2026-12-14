# Changelog

## 2026-12-14 — Member 1/2 integration

- Added Member 1's offline speech module, scripted/WAV demos, expected transcript fixtures, and audio tests from the `MEMBER-1` upload archive.
- Connected finalized speech transcripts to Member 2 through `backend.intelligence.adapter:handle`; session end clears both speech and intelligence state. Partial transcript sequences are discarded when the next final arrives.
- Added ASR variants for spaced/misheard OTP, `any desk`, and caller impersonation/threat phrases exercised by Member 1's sample transcript fixtures.
- Updated setup steps for the local speech-to-intelligence path. No external LLM/API is used.
- Merged the `MEMBER-2` branch into local `main`; downloaded speech dependencies and Git-ignored offline model files for local verification.
- Verified 16 intelligence tests, 10 security tests, 28 bridge/integration tests, 36 audio tests, and 6 real-model tests. A prerecorded English call produced a contract-valid urgent OTP risk event through the intelligence adapter.
- Updated the top-level README and S24 test record to distinguish host verification from an on-phone acceptance run.

## 2026-12-12

- Initialized local `main` with a FastAPI bridge skeleton, SQLite incident metadata, role-token authentication, and the three required WebSocket routes.
- Added a minimal accessible Android Compose home/help screen using mock state.
- Added shared transcript, risk, and guardian-command JSON Schemas and starter documentation.
- No changes have been pushed to the GitHub remote.

- Added schema and timestamp validation, active-session checks, command deduplication, and five-minute pairing expiry.
- WebSocket authentication now uses Authorization headers; browser ticket authentication remains open.
- Verified three bridge security tests and an Android debug APK build.

## Android connection, pairing, and reconnect iteration

- Added manual code pairing, hash-only backend credential storage, Android Keystore credential encryption, and disabled Android backups.
- Connected session controls and authenticated warning WebSocket; reconnect uses exponential delays and refreshes latest warning/session state.
- Persisted interrupted stop requests on Android. Connections pause in the background.
- Added paired-device recovery and persistent duplicate-risk coverage. Four backend tests pass; Android debug APK builds. No hardware verification yet.

## QR pairing and foreground audio capture

- Added QR-only camera scanning with review before pairing and a local SVG pairing generator. Default generated QR files are ignored by Git.
- Added runtime microphone permission handling, settings shortcut, and consent-based 16 kHz mono PCM capture to temporary WAV.
- Capture is bounded to two minutes and stops on foreground exit, session loss, or explicit stop; temporary audio is removed afterward.
- Seven backend tests pass, including QR payload validation. The WAV format unit test and Android debug build pass. Camera and microphone hardware acceptance checks remain pending.

## Member 3 integration and security completion pass

- Connected foreground PCM capture to bounded, authenticated audio transport and a pluggable AI worker. Added an explicit synthetic mock mode and live loopback demo test; no real speech models are claimed.
- Added AES-256-GCM guardian envelopes, numeric evidence redaction, encrypted incident payloads, persistent critical-alert outbox, 24-hour expiry, session ACKs, and a deduplicating guardian CLI receiver.
- Persisted session/sequence state and enrollment expiry; added one-use browser WebSocket tickets and an explicit trusted-demo/TLS launcher.
- Added private credential provisioning and separated debug HTTP/user-CA configuration from release HTTPS-only policy.
- Verified 14 Python tests, one Android WAV unit test, and debug/unsigned release builds. Phone acceptance remains pending; no changes pushed.

## Galaxy S24 hardware smoke test

- Installed and launched the debug APK on the authorized primary user. User completed QR pairing and consented microphone recording.
- Observed the mock warning, encrypted guardian delivery/ACK, background microphone release, empty temporary audio cache, and recovered connection/session/warning.
- Ended the test session and removed temporary USB routing/QR; retained the installed app and pairing. See `docs/s24-device-test.md` for remaining checks. No push performed.

## Guardian recovery, commands, and S24 follow-up

- Added guardian-issued enrollment and settings grants, safe same-bridge re-pairing, a temporary settings lock, encrypted trusted contact storage, and user-initiated dialing.
- Added fixed guardian command results and a local guardian CLI for grant QR creation and all five command actions.
- Confirmed the two-minute microphone limit, temporary file cleanup, real bridge loss indication, and reconnection without automatic recording on the S24. See `docs/s24-device-test.md` for the observed results and remaining hardware checks.
- Preserved the guardian settings panel through scanner orientation changes and moved camera permission handling into the app so denial gives a calm manual-pairing path.
- Verified camera and microphone denial with restored permissions, QR cancellation, rotation, process restart, and session cleanup on the S24.
- Verified a guardian settings QR unlock and manual relock on the S24, then moved QR confirmation ahead of the scan button so it appears where the scan action was.
