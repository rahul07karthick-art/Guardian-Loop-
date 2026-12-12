# Guardian Shield AI

Privacy-first scam protection prototype for older adults. This repository starts with Member 3's local FastAPI bridge and Android Compose home screen. Other modules can be added on their assigned branches.

## Run the bridge

Follow [backend setup](backend/README.md). Configure distinct random `GUARDIAN_TOKEN`, `ELDERLY_TOKEN`, and one-time `PAIRING_CODE` values in an ignored `.env` file.

## Current status

- FastAPI health, one-time configured pairing-code endpoint, session endpoints, SQLite incident metadata, and role-token-protected WebSockets are scaffolded.
- Android screen is a UI mock. No microphone recording or pairing flow is implemented yet.
- The bridge routes transcript events to AI clients, risk updates to elderly and guardian clients, and allowed guardian commands to the elderly client.
- Pairing and device credential provisioning are prototype-only. HTTPS/TLS, encrypted alert payloads, device-specific authorization and reconnection state recovery remain before any untrusted-network use.

See [contracts](contracts/README.md) and [team workflow](docs/team-workflow.md).
