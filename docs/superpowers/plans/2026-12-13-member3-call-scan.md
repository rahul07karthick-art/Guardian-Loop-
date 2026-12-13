# Member 3 Call Scan Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Add an explicit, foreground speakerphone call scan to Member 3's Android app and carry AI-produced captions through the existing local bridge.

**Architecture:** Android detects cellular call state, gates a consented microphone scan on a user tap, and reuses the paired session and bounded PCM stream. The authenticated AI worker can return transcript and risk events; the bridge validates and routes captions to the phone. The bridge also persists a per-session guardian-alert cooldown while retaining every encrypted incident and immediate elderly warnings. No speech or scam model is added here.

**Tech Stack:** Kotlin, Jetpack Compose, Android Telephony APIs, AudioRecord, Python FastAPI WebSockets, existing JSON Schemas.

**Spec:** `docs/superpowers/specs/2026-12-13-member3-call-scan-design.md`

## Global Constraints

- Use microphone acoustics; do not claim cellular call audio capture.
- Require an active cellular call, explicit user start, consent acknowledgement, and microphone permission.
- Capture only while foregrounded; stop on user stop, call end, app background, session/bridge loss, or the existing two-minute limit.
- Show `Caller audio unavailable` if no non-empty transcript arrives within 10 seconds of scan start; never infer caller identity from microphone audio.
- Do not treat mock worker output as transcription or scam detection.
- Preserve existing risk schema, redaction, encryption, guardian alert threshold, and alert delivery behavior.
- Add optional `alert_priority` (`NORMAL` or `URGENT`); older risk events without it behave as `NORMAL`.
- Suppress repeated guardian alerts for 60 seconds per session, except urgent priority, a >=20-point score rise since the last delivered alert, or a newly appearing OTP/PIN solicitation signal.
- Keep all qualifying unique incidents encrypted in history even when guardian alert delivery is suppressed.
- Leave `codex/samsung-caption-prototype` unchanged and push only after local implementation and review are complete, as requested.

## Review Focus

- Permission revoked or denied during call: capture stays off and shows a clear permission state.
- Call ends or changes to ringing/idle during a scan: microphone stops promptly and no stale scan is displayed.
- App backgrounds or phone session/AI socket disconnects: capture stops and the UI reports interruption.
- Empty/late transcript events: no false caption or claim that caller speech was heard; unavailable state appears after 10 seconds.
- Duplicate/out-of-order transcript or risk events: bridge rejects invalid sequence data and does not create duplicate alerts.
- Repeated qualifying risk events within cooldown: preserve incidents, suppress only guardian delivery, and allow the specified urgent bypasses.

---

### Task 1: Cellular call state and user-started scan UI

**Files:**
- Create: `android-elderly/app/src/main/java/com/guardianshield/app/CellularCallMonitor.kt`
- Modify: `android-elderly/app/src/main/AndroidManifest.xml`
- Modify: `android-elderly/app/src/main/java/com/guardianshield/app/MainActivity.kt`
- Test: `android-elderly/app/src/test/java/com/guardianshield/app/CallScanPolicyTest.kt`

**Interfaces:**
- Produces a lifecycle-managed monitor that reports `IDLE`, `RINGING`, `OFFHOOK`, or `UNAVAILABLE` to `MainActivity`.
- `MainActivity` shows `Start call scan` only while paired, foregrounded, and cellular call state is `OFFHOOK`.
- Permission denial or call-state access failure produces a clear unavailable message; no automatic capture.

- [x] Write `CallScanPolicyTest` cases for IDLE/RINGING/OFFHOOK/UNAVAILABLE mapping and scan eligibility; run `cd android-elderly && ./gradlew :app:testDebugUnitTest --tests com.guardianshield.app.CallScanPolicyTest` and confirm it fails because the policy is not implemented.
- [x] Add `READ_PHONE_STATE` permission and implement API 31+ `TelephonyCallback.CallStateListener` plus the legacy listener for API 26-30 and a pure state mapper satisfying `CallScanPolicyTest`.
- [x] Add microphone permission flow and a consent/speakerphone confirmation before capture starts.
- [x] Render scan states for ready, starting, active/audio-check, caller-audio-unavailable, interrupted, and stopped.
- [x] On a transcript timeout of 10 seconds with no non-empty transcript, show `Caller audio unavailable` and speakerphone/volume guidance.

### Task 2: Scan session and microphone lifecycle

**Files:**
- Modify: `android-elderly/app/src/main/java/com/guardianshield/app/MainActivity.kt`
- Modify: `android-elderly/app/src/main/java/com/guardianshield/app/MicrophoneCapture.kt`
- Modify: `android-elderly/app/src/main/java/com/guardianshield/app/BridgeClient.kt`
- Test: `android-elderly/app/src/test/java/com/guardianshield/app/CallScanPolicyTest.kt`

**Interfaces:**
- Scan start reuses an active bridge session or creates one before starting PCM capture.
- Scan stop ends only a session created by that scan; a session already active before scanning remains active.
- Capture continues to use 16 kHz mono PCM, existing queue limits, and two-minute duration bound.

- [x] Expose session readiness to scan startup so microphone capture never begins before the authenticated active session is ready.
- [x] Stop capture when call state leaves `OFFHOOK`, app backgrounds, bridge/session becomes inactive, or the user stops.
- [x] Ensure callbacks from an ended scan cannot update a later scan's state.
- [x] Add and pass a pure ownership test showing scan stop ends a scan-created session but preserves a pre-existing session.
- [x] Preserve manual help, pairing, guardian settings, and existing microphone demo behavior outside call scans.

### Task 3: AI transcript transport and live captions

**Files:**
- Modify: `backend/bridge/server.py`
- Modify: `backend/bridge/ai_worker.py`
- Modify: `contracts/risk_event.schema.json`
- Test: `tests/integration/test_pipeline.py`
- Test: `tests/integration/test_live_workers.py`
- Modify: `android-elderly/app/src/main/java/com/guardianshield/app/BridgeClient.kt`
- Modify: `android-elderly/app/src/main/java/com/guardianshield/app/MainActivity.kt`
- Modify: `docs/API.md`
- Modify: `docs/setup.md`

**Interfaces:**
- Adapter output accepts `None`, one contract-compliant `transcript` or `risk_update` event, or a list containing both event types.
- `alert_priority` is optional and accepts `NORMAL` or `URGENT`; missing fields default to `NORMAL` behavior.
- Transcript events use `contracts/transcript_event.schema.json`; risk events continue to use `contracts/risk_event.schema.json`.
- The bridge accepts AI `transcript` events, validates timestamps/session/sequence, and forwards only to elderly clients in the matching session. It does not persist transcripts or send them to guardians.
- Android displays incoming non-empty transcript text as captions; speaker labels are advisory. Existing risk events continue to show warnings and encrypted guardian alerts.

- [x] Add AI transcript-event acceptance and validation while preserving role allowlists and session sequencing.
- [x] Write bridge integration coverage proving an AI transcript event is validated and delivered only to the matching elderly session; run the targeted test and confirm failure before changing the server.
- [x] Route accepted transcript events to the elderly socket without storing them or forwarding them to the guardian.
- [x] Write worker coverage for adapter output as a single event, a list of transcript+risk events, and `None`; run it and confirm the list case fails before implementation.
- [x] Extend the worker adapter response handling to send one or multiple supported event objects; retain explicit mock labeling and behavior.
- [x] Add optional `alert_priority` to the strict risk schema and ensure existing risk events remain valid.
- [x] Add Android transcript handling and visible live-caption state, clearing it when the scan ends.
- [x] Document the adapter event contract and explicitly state that real speech/scam models are not included in Member 3's branch.

### Task 4: Persistent guardian alert cooldown

**Files:**
- Modify: `backend/bridge/server.py`
- Modify: `contracts/risk_event.schema.json`
- Test: `tests/integration/test_pipeline.py`
- Modify: `docs/API.md`

**Interfaces:**
- Every unique qualifying risk incident is encrypted and persisted, including events whose immediate guardian delivery is suppressed.
- Guardian delivery is per-session, 60 seconds after the previous delivered alert. Bypass for `alert_priority: URGENT`, a >=20-point score increase from the last delivered alert, or a newly appearing `OTP_SOLICITATION`/`PIN_SOLICITATION` or `S03`/`S11` signal.
- Cooldown state is stored in SQLite and survives bridge restart; repeated active critical signals do not bypass repeatedly.
- Elderly warnings remain immediate and unchanged.

- [x] Write integration cases for cooldown suppression retaining incidents; bypass on urgent priority, score jump, and a new high-severity signal; no bypass for a continuing signal; and cooldown recovery after restart. Run targeted tests and confirm the cooldown case fails before implementation.
- [x] Add optional `alert_priority` enum (`NORMAL`, `URGENT`) to risk schema; treat missing values as `NORMAL`.
- [x] Persist last delivered alert time/score and the previous processed signal set per session; remove cooldown state when the session ends.
- [x] Apply cooldown after encrypted incident insertion but before guardian outbox insertion/broadcast; preserve elderly warning broadcast and event-ID deduplication.
- [x] Document 60-second cooldown, exceptions, persistent behavior, and the fact that this throttles bridge WebSocket/outbox delivery rather than mobile push notifications.

### Task 5: Local verification and delivery

**Files:**
- Review all files changed in Tasks 1-4.

- [x] Confirm the current branch and staged diff contain only the approved Member 3 work and the two design artifacts.
- [x] Run `cd android-elderly && ./gradlew :app:assembleDebug` and resolve compilation failures.
- [x] Run `backend/.venv/bin/python -m unittest discover -s tests/integration -v` and `backend/.venv/bin/python -m unittest discover -s tests/security -v` and resolve regressions.
- [x] Review the final diff for any Samsung prototype changes, mock-as-real claims, transcript persistence, or push to a non-`main` remote branch.
- [x] Commit the design, plan, implementation, schema, and tests on `codex/member3-call-scan`; merge the completed work to `main` and push the requested Member 3 changes to `origin/main`.

