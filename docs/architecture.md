# Architecture

Member 3 owns Android and `backend/bridge`. The speech, intelligence, and web dashboard folders will be supplied on the other members’ branches. Shared event schemas live in `contracts/`.

```text
Android microphone -- PCM chunks --> authenticated bridge --> AI adapter
Android warning    <-- risk event -- authenticated bridge <-- risk event
Guardian receiver  <-- AES-GCM ---- persistent alert outbox
```

Android uses one-time QR/code enrollment, Keystore-encrypted credentials, authenticated sessions, and foreground WebSocket connections with backoff. Capture is explicit, limited to two minutes, and stops on lifecycle exit, session loss, or processor failure. Raw audio goes only to the AI role. No cellular call capture or background service exists.

The single-process bridge keeps active socket sets in memory. SQLite persists paired-device token hashes, enrollment expiry, session sequence state, encrypted incidents, deduplicated command IDs, short-lived connection tickets, and the expiring guardian outbox. Session end removes its sequence state and sends the AI adapter a cleanup event.

Guardian keys and role credentials are provisioned privately before the demo. Evidence is encrypted with AES-256-GCM and a fresh random nonce, with authenticated envelope metadata. The bridge adds numeric evidence redaction; Member 2 still owns complete contextual/multilingual redaction. Guardian reconnect uses persistent event-ID deduplication plus acknowledgments, rather than claiming exactly-once network delivery.

The launcher requires explicit trusted-local-demo mode or TLS certificate/key configuration. Release Android builds block HTTP; debug builds allow the isolated USB/LAN demo and user-installed development CAs. No trust-all certificate bypass exists.

`ai_worker --mock` exercises transport only. A `--adapter module:function` hook accepts the team’s inference pipeline. Real models, scam calibration, multilingual evaluation, and Member 4’s dashboard are not implemented in this branch. The S24 smoke test and follow-up checks are recorded in `docs/s24-device-test.md`; some hardware acceptance scenarios remain open.
