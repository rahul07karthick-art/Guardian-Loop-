# Member 3 Call Scan Design

Status: approved for implementation on 2026-12-13. Keep work local until the requested push to `main`.

## Intent

Let an elderly user explicitly start a foreground microphone scan during an ordinary cellular call on speakerphone. Guardian Shield must communicate that it hears room acoustics rather than capturing cellular call audio, and must say when caller speech is not available to the processing pipeline.

## Goals

- Detect an active cellular call and expose a user-started **Start call scan** action only during that call.
- Require the user's tap, consent acknowledgement, and microphone permission before capture.
- Reuse Member 3's paired session, authenticated PCM stream, warning delivery, and encrypted guardian alert path.
- Carry real transcription output back to the phone for live captions, and risk events through the existing bridge contract.
- Stop capture when the user stops, the call ends, the app leaves the foreground, the bridge/session is lost, or the current two-minute capture bound is reached.
- Report permission, call-state, processing, and caller-audio-unavailable conditions without claiming every call is protected.
- Keep the Samsung Call Captions prototype out of this design and leave its branch unchanged.
- Throttle repeated caregiver alert delivery with a persistent 60-second per-session cooldown while retaining each encrypted incident.
- Let a new alert bypass the cooldown for an explicit urgent priority from Member 2, a score increase of at least 20 points since the last delivered alert, or a newly appearing OTP/PIN solicitation signal.

## Non-goals

- Capturing cellular uplink/downlink with privileged Android audio sources.
- Background or automatic monitoring, call recording, or claiming caller identity from microphone input.
- Implementing Member 1's speech recognition or Member 2's scam model.
- Treating mock worker output as transcription or scam detection.
- Removing the existing two-minute capture bound in this iteration.
- Implementing Member 2's local scam model, LLM context judge, false-positive logic, or score decay.

## Constraints

- Main starts at `7a5f35c`; work must remain local until explicitly pushed to `main`.
- Android minimum SDK is 26 and target SDK is 35. Use cellular call-state APIs with compatible behavior for supported Android versions and request `READ_PHONE_STATE` only for this user-visible feature.
- `AudioRecord` microphone capture is best-effort acoustic capture of speakerphone output. The app cannot prove that speech belongs to the caller. No scan status may imply universal protection.
- PCM remains bounded and routed only to the authenticated AI role. Transcript display and guardian evidence must not expose raw PCM.
- Existing risk events keep their schema, redaction, encryption, and critical-alert threshold (`alert_triggered` and score >=70).
- The shared risk-event schema adds an optional `alert_priority` enum (`NORMAL`, `URGENT`); missing values are treated as `NORMAL` for older Member 2 adapters.
- Member 1/2 processing modules are not present on `main` or in the GitHub remote branches inspected. Member 3 work must define/implement transport support without claiming real inference is available until the real adapter is supplied.

## Approaches

1. **Local paired AI worker (selected):** keep audio processing behind the existing authenticated local AI socket. Member 3 adds scan controls and call lifecycle handling, accepts adapter-produced transcript events for phone captions, and preserves existing risk delivery. This reuses the current data path and keeps models out of the Android UI layer.
2. **On-device speech recognition:** add a speech model/runtime to Android, send transcript text to the bridge for scoring. This adds model packaging and app-side inference work and does not match the current PCM-to-local-worker integration point.

Approach 1 is selected. The real Member 1/2 model code remains outside this Member 3 change; mock behavior stays explicitly synthetic.

## Design

The phone registers for cellular call-state updates. During an active call, **Start call scan** presents the consent and speakerphone reminder. A confirmation starts/reuses the paired session if needed, requests microphone permission, and begins foreground capture only after the session is active. Capture uses the current bounded PCM stream. Stopping the scan ends a session created for the scan but preserves a session that was already active before the scan.

The bridge accepts transcript events from the authenticated AI role and forwards them only to the matching elderly session. Android displays non-empty transcript segments as live captions. The AI transport adapter may return a transcript event, risk event, both, or no event for an input chunk; the bridge continues to validate risk events and use the existing warning and encrypted alert path. Until a real transcription/scoring adapter is connected, the app reports processing unavailable and does not advertise scam detection.

For guardian delivery, the bridge stores every unique encrypted risk incident as it does today. A qualifying risk event enters the guardian outbox and is broadcast only when no alert was delivered for that session in the previous 60 seconds, unless `alert_priority` is `URGENT`, the risk score is at least 20 points above the last delivered alert, or a high-severity OTP/PIN signal appears in the current event but not in the previous risk update. A suppressed repeat remains in encrypted incident history and does not delay an elderly-user warning. Cooldown state is persisted in SQLite across process restarts and scoped to the session. Existing event-ID deduplication and 24-hour outbox expiry remain in force.

An active scan begins in an audio-check state. A non-empty transcript from the AI pipeline establishes that usable speech reached transcription. If no transcript arrives within a bounded initial interval, show **Caller audio unavailable** with guidance to check speakerphone and volume; say this is best-effort and caller identity is not verified. The caption speaker label remains whatever the transcript contract provides and is not treated as proof of caller identity.

## Open implementation calls

- Use `TelephonyCallback.CallStateListener` on API 31+ and the supported legacy listener on API 26-30; observe the default subscription and surface unavailable state if permission or subscription access prevents reliable call-state detection.
- Use a short initial transcript timeout (10 seconds) and reset the availability timer after a scan restart; do not infer speech from raw energy alone.
- Preserve current foreground-only capture and two-minute limit. Do not add a microphone foreground service in this iteration.

