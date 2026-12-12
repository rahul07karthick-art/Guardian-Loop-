# Shared event contracts

Use schema version `1.0`. Transcript, risk, and guardian command field names follow the initial specification. `audio_chunk` adds bounded PCM transport from Android to AI, and `encrypted_alert` wraps risk events for guardian transport/history. Coordinate these additions with the other members before merging their branches.

The bridge validates schemas, timestamps, role permissions, active sessions, and event sequencing. See [API](../docs/API.md) for authentication, AES-GCM associated data, acknowledgments, and replay behavior. Browser clients obtain a one-use 30-second guardian WebSocket ticket; no long-lived credential belongs in a URL.
