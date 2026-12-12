# Single-pair bridge API

All HTTP endpoints except `/health` and `/api/v1/pair` require `Authorization: Bearer <role token>`. Device token hashes, session sequence state, encrypted incidents, and the guardian outbox persist in SQLite. One elderly device and one pre-provisioned guardian are supported. Use a single server worker.

- `POST /api/v1/pair`: `{ "device_id": "<random UUID>", "pairing_code": "<one-time code>" }`. Returns `status`, `device_id`, and `device_token`. Android encrypts the device token with a Keystore key; backend stores its SHA-256 hash. Pairing is one-use per database enrollment; code expiry is persisted and cannot be renewed by restarting.
- `POST /api/v1/session/start` and `/end`: elderly credential, body `{ "session_id": "<random UUID>" }`. Start is idempotent for the same session and preserves sequence numbers. A second concurrent session returns 409. End deletes session state and tells AI adapters to clear their session data.
- `GET /api/v1/session/status`: elderly credential, returns `{ "sessions": { "<id>": { "status": "active", "started_at": "...", "audio_sequence": 1 } } }`.
- `GET /api/v1/incidents`: guardian credential, last 100 encrypted risk envelopes, newest first. Guardian decrypts locally with the pre-provisioned AES key. There is no plaintext evidence endpoint for the guardian.
- `POST /api/v1/guardian/ws-ticket`: guardian bearer credential; returns a random single-use `ticket` valid for 30 seconds. Browser clients can use `/ws/guardian?ticket=...`; long-lived bearer tokens must not go in URLs. No CORS policy is enabled; a browser dashboard must use a same-origin deployment or a deliberately restricted CORS configuration.
- `/ws/elderly`, `/ws/guardian`, `/ws/ai`: use a role bearer header during the handshake. Guardian also accepts the short-lived ticket. An elderly socket receives `connection_state` with active sessions and the latest decrypted risk for an active session. Guardian receives `guardian_ready` then unacknowledged, unexpired encrypted critical alerts.

## Audio input

`audio_chunk.schema.json` defines one frame: `schema_version`, `event_type: audio_chunk`, `session_id`, `sequence`, UTC `timestamp`, `encoding: pcm_s16le`, `sample_rate: 16000`, `channels: 1`, and `audio_base64`. PCM is signed 16-bit little endian, mono, at most 32,000 decoded bytes per event (one second); Android sends roughly 100 ms per event. Empty, odd-sized, stale, inactive-session, duplicate, and out-of-order chunks are rejected. If no AI socket is connected, audio is rejected rather than silently reporting analysis.

Raw audio is routed only to authenticated AI sockets. It is not put in incident records or delivered to guardians. Transport buffers are bounded in the launcher and Android. Real AI processing must implement the adapter contract in `docs/setup.md`; the `--mock` worker explicitly emits synthetic data and does not analyze speech.

## Guardian encryption and delivery

`encrypted_alert.schema.json` defines the wire/history envelope. Canonical JSON of the header (`schema_version`, `event_type`, `event_id`, `session_id`, `timestamp`, sorted keys, separators comma/colon) is AES-GCM associated data. Nonce is 12 random bytes, Base64 encoded; ciphertext is Base64 of encrypted risk JSON plus the 16-byte tag. Use the pre-provisioned 32-byte `GUARDIAN_ALERT_KEY`. Verify integrity before parsing/displaying the decrypted event. Never embed that key in client source or build assets.

The bridge performs conservative numeric evidence redaction before encrypting and storing risk events; the intelligence module still owns complete multilingual redaction. Unknown nested fields are schema-rejected. Encrypted evidence is stored, not complete conversation transcripts. Critical risk events (`alert_triggered` and score >=70) enter a persistent 24-hour outbox. WebSocket reconnect recovers unacknowledged alerts. `ACKNOWLEDGE_ALERT` clears pending alerts for its session, including ended sessions with incident history. ACK command IDs are deduplicated. Delivery can repeat after interruption: receivers must persist processed event IDs and ACK duplicates without showing a second notification.

All live events require timestamps within five minutes of server time. Sequence state survives restart. Guardian commands require the configured guardian identity and an active session, except historical acknowledgments. Action execution still depends on the elderly client: only `PLAY_WARNING` currently produces a visible precaution message. Other actions are routed for later UI integration; no phone calls or emergency messages are sent automatically.
