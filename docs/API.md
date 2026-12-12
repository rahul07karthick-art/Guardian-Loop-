# Bridge API — single-pair prototype

All HTTP endpoints except `/health` and `/api/v1/pair` require `Authorization: Bearer <role token>`. WebSockets use the same header during their handshake. Browser WebSocket authentication via tickets is pending.

- `POST /api/v1/pair`: `{ "device_id": "<random UUID>", "pairing_code": "<one-time code>" }`. Returns `status`, `device_id`, and `device_token`. Save the token securely; the backend retains only its SHA-256 hash. The one-use code expires five minutes after backend startup.
- `POST /api/v1/session/start` and `/end`: elderly credential, body `{ "session_id": "<random UUID>" }`. Starting the same active session again is idempotent and preserves transcript sequence state.
- `GET /api/v1/session/status`: elderly credential; returns `{ "sessions": { "<id>": { "status": "active", "started_at": "..." } } }`.
- `GET /api/v1/incidents`: guardian credential; last 100 persisted redacted risk events.
- `/ws/elderly`, `/ws/guardian`, `/ws/ai`: respective role credential. AI and guardian credentials are provisioned in the backend environment; elderly credentials come from pairing.

On elderly WebSocket connection, the server sends `{"event_type":"connection_state","sessions":{...},"latest_risk":null}` (or the latest stored risk for an active session). Treat this as recovery state, not a new notification. Following messages use the shared schemas in `contracts/`. Live risk events and commands must refer to an active session; timestamps must be within five minutes of backend time. Keep device clocks synchronized.

The bridge supports one paired elderly device. It does not yet provide multi-device authorization, QR enrollment, guardian key provisioning, TLS termination, encrypted guardian payloads, or persistent active sessions. Evidence must already be redacted by the intelligence module. Schema validation cannot prove redaction.
