# Guardian Shield AI

Privacy-first scam protection prototype for older adults. This repository starts with Member 3's local FastAPI bridge and Android Compose client. Other modules can be added on their assigned branches.

## Run the bridge

Follow [backend setup](backend/README.md). Configure distinct random `GUARDIAN_TOKEN`, `AI_TOKEN`, and one-time `PAIRING_CODE` values in an ignored `.env` file.

## Current status

The bridge pairs one elderly device using an expiring one-time code and issues its credential. Android stores the credential using Keystore encryption, opens authenticated HTTP/WebSocket connections, starts/ends sessions, displays warnings, and retries dropped connections while visible. See [Android setup and limitations](android-elderly/README.md) and [API](docs/API.md).

Audio capture, local inference, QR scanning, encrypted guardian notifications, and a background monitoring service remain pending. Use only on an isolated demo LAN until TLS is configured. The bridge validates schemas but depends on the intelligence module to redact evidence.

Checks: four backend security/recovery tests and an Android debug APK build. Hardware behavior has not been verified.
