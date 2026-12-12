# Changelog

## 2026-12-12

- Initialized local `main` with a FastAPI bridge skeleton, SQLite incident metadata, role-token authentication, and the three required WebSocket routes.
- Added a minimal accessible Android Compose home/help screen using mock state.
- Added shared transcript, risk, and guardian-command JSON Schemas and starter documentation.
- No changes have been pushed to the GitHub remote.

- Added schema and timestamp validation, active-session checks, command deduplication, and five-minute pairing expiry.
- WebSocket authentication now uses Authorization headers; browser ticket authentication remains open.
- Verified three bridge security tests and an Android debug APK build.
