# Architecture

Member 3 owns Android and `backend/bridge`. The speech, intelligence, and web dashboard folders will be supplied on the other members’ branches. Shared event schemas live in `contracts/`.

```text
Android microphone -- PCM chunks --> authenticated bridge --> AI adapter
Android warning    <-- risk event -- authenticated bridge <-- risk event
Guardian receiver  <-- AES-GCM ---- persistent alert outbox
```

Android uses one-time QR/code enrollment, Keystore-encrypted credentials, authenticated sessions, and foreground WebSocket connections with backoff. The user may start a consent-based call scan during a detected cellular call. It uses the microphone to acoustically hear speakerphone sound; it cannot capture cellular-call audio directly, identify the caller, or guarantee that caller speech reaches the microphone. Call detection and scan stop when unavailable, the call ends, the app leaves foreground, the session/processor disconnects, or the two-minute capture limit is reached. Speech captions and scam analysis require the adapter to return Member 1 transcripts and Member 2 risk events; the included mock worker remains synthetic and does not analyze speech. Raw audio goes only to the AI role.

On Samsung phones, the user may instead opt into an Accessibility reader for visible Samsung Phone Call Captions. It sends source-labeled transcript events through the elderly socket to the same AI adapter; it does not record room audio or store caption text. The two scan modes are mutually exclusive. The Samsung path stops when the call ends or the user turns it off and reports when caption text is unavailable. It depends on Samsung Phone's caption views and needs physical acceptance testing after device updates.

The single-process bridge keeps active socket sets in memory. SQLite persists paired-device token hashes, enrollment expiry, session sequence state, encrypted incidents, deduplicated command IDs, short-lived connection tickets, per-session guardian alert cooldown state, and the expiring guardian outbox. Transcript events are routed to the elderly phone for captions but are not persisted or sent to guardians. Guardian repeat alerts have a 60-second cooldown, with urgent, sharp-score-increase, and newly appearing OTP/PIN signal bypasses; suppressed alerts remain in encrypted incident history while elderly warnings stay immediate. Session end removes sequence and cooldown state and sends the AI adapter a cleanup event.

Guardian keys and role credentials are provisioned privately before the demo. Evidence is encrypted with AES-256-GCM and a fresh random nonce, with authenticated envelope metadata. The bridge adds numeric evidence redaction; Member 2 still owns complete contextual/multilingual redaction. Guardian reconnect uses persistent event-ID deduplication plus acknowledgments, rather than claiming exactly-once network delivery.

The launcher requires explicit trusted-local-demo mode or TLS certificate/key configuration. Release Android builds block HTTP; debug builds allow the isolated USB/LAN demo and user-installed development CAs. No trust-all certificate bypass exists.

`ai_worker --mock` exercises transport only. A `--adapter module:function` hook accepts the team’s inference pipeline. Real models, scam calibration, multilingual evaluation, and Member 4’s dashboard are not implemented in this branch. The S24 smoke test and follow-up checks are recorded in `docs/s24-device-test.md`; some hardware acceptance scenarios remain open.
