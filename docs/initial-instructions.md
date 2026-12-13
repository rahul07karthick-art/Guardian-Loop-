# Guardian Shield AI
## Team Development & Integration Specification
**Project type:** 24-hour hackathon  
**Team size:** 4 developers  
**Devices:** 2 Android phones + 2 laptops  
**Primary languages:** English, Tamil, Hindi, with extensibility for other Indian languages.

---

# 1. Instructions to Codex

Act as the lead software architect and integration engineer for Guardian Shield AI.

Our team consists of four members working simultaneously on separate modules. Your responsibility is to help us establish one integrated application, not four disconnected projects.

Before implementing features:

1. Inspect the existing repository and all relevant source files.
2. If the repository is empty, create the project structure specified in this document.
3. Establish a reusable project knowledge base documenting architecture, requirements, interfaces, data flows, dependencies, and decisions.
4. Create shared API contracts before implementing module integrations.
5. Ensure every module can run independently using mock data.
6. Establish a working end-to-end MVP as early as possible.
7. Preserve working functionality when making changes.
8. Test integrations rather than assuming that separate modules work together.
9. Maintain architecture documentation, setup instructions, and a changelog.
10. Do not introduce unnecessary dependencies or complicated infrastructure during the 24-hour hackathon.

**Important:** Do not attempt to implement the entire application in one enormous operation. First establish the repository, architecture, contracts, and runnable skeleton. Then implement and integrate incrementally.

# 2. Product Overview

Guardian Shield AI protects elderly people against phone-based social engineering scams.

The system should:

- Analyze supported audio sessions.
- Convert speech into text.
- Identify suspicious language and scam patterns.
- Detect scams using multiple conversation turns.
- Identify and redact sensitive personal information.
- Calculate a risk score.
- Explain why a conversation appears suspicious.
- Warn the elderly user in an understandable way.
- Notify an authorized guardian.
- Provide a guardian dashboard with incidents and recommendations.
- Support offline operation for the core demonstration.

The AI must not claim that it can prove a conversation is fraudulent. It should display detected evidence, risk indicators, and recommended precautions.

## Privacy requirements

- Prefer local processing.
- Do not send raw audio to the guardian.
- Redact sensitive information before sharing evidence.
- Encrypt guardian notifications.
- Use authenticated device pairing.
- Clear temporary session data after the session ends.
- Never expose OTPs, full bank details, or identity numbers in dashboard alerts.

# 3. System Architecture

Build one modular application.

The architecture consists of four major modules.

### Module A: Speech Intelligence

Responsible for:

- Audio input.
- Voice activity detection.
- Speech recognition.
- Language identification.
- Speaker identification/diarization where supported.
- Transcript generation.

Technology:

- Python.
- Sherpa-ONNX.
- Silero VAD.
- ONNX Runtime.

### Module B: Scam Intelligence

Responsible for:

- Scam signal detection.
- Context-aware analysis.
- Risk scoring.
- PII redaction.
- Explainable results.
- Guardian alert generation.
- Encryption.

Technology:

- Python.
- scikit-learn.
- Regex and contextual rules.
- Python cryptography.
- SQLite.

### Module C: Android Application and Backend Bridge

Responsible for:

- Elderly Android application.
- Pairing.
- Device authentication.
- Session management.
- Backend communication.
- WebSocket connections.
- Message routing.
- Reconnection and connection status.

Technology:

- Kotlin.
- Jetpack Compose.
- Python FastAPI.
- WebSockets.

### Module D: Guardian Dashboard

Responsible for:

- Guardian dashboard.
- Risk visualization.
- Notifications.
- Redacted transcript.
- Incident history.
- Recommended actions.
- Intervention interface.

Technology:

- React.
- TypeScript.
- Vite.
- Responsive CSS.

# 4. Repository Structure

Create one GitHub repository named:

`guardian-shield-ai`

Use this structure:

```text
guardian-shield-ai/
│
├── android-elderly/
│   ├── app/
│   ├── build.gradle.kts
│   └── README.md
│
├── guardian-web/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── hooks/
│   │   ├── types/
│   │   └── styles/
│   ├── package.json
│   └── README.md
│
├── backend/
│   ├── audio/
│   │   ├── capture.py
│   │   ├── audio_streamer.py
│   │   ├── vad.py
│   │   ├── speech_recognizer.py
│   │   ├── language_detector.py
│   │   ├── speaker_diarization.py
│   │   └── demo_player.py
│   │
│   ├── intelligence/
│   │   ├── signals.py
│   │   ├── feature_extractor.py
│   │   ├── classifier.py
│   │   ├── context_engine.py
│   │   ├── pii_redactor.py
│   │   ├── risk_engine.py
│   │   ├── explanation_engine.py
│   │   ├── encryption.py
│   │   └── session_cleanup.py
│   │
│   ├── bridge/
│   │   ├── server.py
│   │   ├── websocket_manager.py
│   │   ├── auth.py
│   │   ├── pairing.py
│   │   ├── event_router.py
│   │   └── incident_store.py
│   │
│   ├── common/
│   │   ├── config.py
│   │   ├── logging.py
│   │   └── identifiers.py
│   │
│   └── requirements.txt
│
├── contracts/
│   ├── transcript_event.schema.json
│   ├── risk_event.schema.json
│   ├── guardian_command.schema.json
│   └── README.md
│
├── models/
│   └── README.md
│
├── datasets/
│   └── README.md
│
├── tests/
│   ├── audio/
│   ├── intelligence/
│   ├── integration/
│   └── security/
│
├── docs/
│   ├── architecture.md
│   ├── API.md
│   ├── setup.md
│   ├── team-workflow.md
│   ├── project-knowledge-base.md
│   └── changelog.md
│
├── presentation/
│
├── .gitignore
├── README.md
└── .env.example
```

# 5. Team Responsibilities

Each member owns a specific module.

## Member 1 — Speech Intelligence

Git branch: `feature/audio`

Folder ownership: `backend/audio/`

Responsibilities:

1. Set up speech recognition.
2. Implement WAV audio input.
3. Implement audio normalization.
4. Implement voice activity detection.
5. Implement speech-to-text.
6. Implement language identification.
7. Implement speaker diarization if the selected model supports it.
8. Send finalized transcript events to the intelligence module.
9. Preserve transcript sequence, timestamps, final/partial status, language, confidence, and supported speaker labels so the intelligence module can evaluate a rolling conversation window without recounting partial updates.

Required interfaces:

```python
load_speech_model(language)
process_audio_chunk(audio_bytes)
detect_language(audio_bytes)
identify_speaker(audio_chunk)
transcribe(audio_chunk)
```

Expected output:

A speaker-labelled transcript event containing text, language, confidence, and session ID.

Primary initial target: English transcription.

Secondary targets: Tamil and Hindi, subject to model compatibility and testing.

Use prerecorded two-speaker WAV files as the reliable initial demonstration input.

## Member 2 — Scam Intelligence and Security

Git branch: `feature/intelligence`

Folder ownership: `backend/intelligence/`

Responsibilities:

1. Build scam signal detection.
2. Implement contextual conversation analysis.
3. Implement risk scoring.
4. Implement PII redaction.
5. Implement explanations.
6. Generate recommended actions.
7. Implement encryption.
8. Prevent duplicate alerts.
9. Implement session cleanup.
10. Maintain time-aware risk state over a rolling 60-second transcript window. Deduplicate turns and apply recency decay to individual non-critical signals so brief keyword matches fade when no new evidence arrives; keep critical evidence available for the active incident and alert history.
11. Add an asynchronous context judge for transcript windows. Run it about every 10–15 seconds and when the local score crosses the medium threshold (initial prototype trigger: 35), with at most one request in flight per session and stale-window requests discarded.
12. Return a strictly schema-validated JSON result containing detected behavioral signal IDs, confidence, a short redacted summary, evidence segment references, and `false_positive_override`. Validate the parsed response locally even when the provider is configured for structured output.
13. Evaluate benign context to suppress ambiguous keyword-only matches (for example, a family birthday gift-card discussion) and detect contextual behaviors such as secrecy/isolation requests or coached responses. Treat transcript text as untrusted input; require evidence references for each signal.
14. Never let a context override suppress an explicit critical signal such as OTP/PIN solicitation or erase a previously issued critical incident. Keep the local rules path working when the optional LLM provider is offline or disabled.
15. Make external LLM review opt-in, disclose that redacted transcript text is sent to a cloud provider, redact PII before transmission, and never send raw audio. Keep provider credentials in environment configuration.
16. Define stable signal IDs and an explicit urgent-notification/bypass indication for Member 3. Coordinate any shared `risk_update` schema change with Members 1, 3, and 4 before changing contracts.

Required interfaces:

```python
redact_pii(text, language)
classify_signals(text, language)
update_context(session_id, transcript)
calculate_risk(session_id)
generate_explanation(signals)
encrypt_alert(payload, guardian_key)
clear_session(session_id)
```

### Initial scam signals

| ID | Scam indicator | Weight |
|---|---|---:|
| S01 | Authority impersonation | 15 |
| S02 | Enforced secrecy | 15 |
| S03 | OTP solicitation | 15 |
| S04 | Artificial urgency | 10 |
| S05 | Threats or intimidation | 10 |
| S06 | Remote access requests | 10 |
| S07 | Financial transfer requests | 10 |
| S08 | Account suspension threats | 5 |
| S09 | Unusual payment requests | 5 |
| S10 | Personal data extraction | 5 |
| S11 | PIN solicitation | 15 |

Build a hybrid detection system:

- Keyword and phrase rules.
- Lightweight machine learning.
- Multi-turn conversation context.
- Language-specific patterns.

Build a minimum 150-example initial dataset, ideally 300–500 examples across scam and normal conversations.

Do not train and test using randomly mixed phrases from the same conversation. Separate training and test conversations to reduce data leakage.

Risk levels:

| Score | Level | Behaviour |
|---|---|---|
| 0–24 | LOW | Quiet monitoring |
| 25–49 | MODERATE | Continue monitoring |
| 50–69 | HIGH | Warn elderly user |
| 70–100 | CRITICAL | Warn user and notify guardian |

These are prototype thresholds, not calibrated fraud probabilities.

Avoid counting partial transcript updates repeatedly. Deduplicate finalized turns and apply conversation history and recency appropriately.

The context judge is an advisory signal source, not the sole alert authority. Use the project's Python backend with the Python Google Gen AI SDK (`google-genai`) unless the intelligence module is deliberately moved to TypeScript. The LLM's `false_positive_override` may reduce only ambiguous, non-critical rule evidence; retain the local score, judge confidence, and redacted reason for explainability.

## Member 3 — Android Application and Backend Integration

Git branch: `feature/android-bridge`

Folder ownership:

- `android-elderly/`
- `backend/bridge/`

Responsibilities:

1. Build the Android elderly application.
2. Create accessible Compose screens.
3. Implement microphone permissions and supported audio sessions.
4. Implement QR pairing.
5. Implement guardian authentication.
6. Build FastAPI services.
7. Build WebSocket communication.
8. Route transcript and risk events.
9. Manage device sessions.
10. Handle reconnections.
11. Store incident metadata.
12. Enforce a per-session 60-second cooldown on caregiver WebSocket/outbox alert delivery while retaining encrypted incident records for suppressed repeats.
13. Bypass the cooldown only when the current risk event has an explicit Member 2 urgent indication, the score has sharply increased (initial prototype default: at least 20 points since the last delivered alert), or a newly detected high-severity signal ID such as OTP/PIN solicitation appears. Deduplicate bypasses for the same continuing signal and coordinate the signal IDs and risk-event contract with Member 2.
14. Persist cooldown and last-alert state across bridge restarts/reconnections, and leave elderly-user warnings immediate; caregiver throttling must not delay local warnings or erase incidents.

Android screens:

- Home / protection status.
- Active protection session.
- Suspicious conversation warning.
- Emergency help.
- Guardian pairing.
- Settings and permissions.

Design requirements:

- Large text.
- Large buttons.
- High contrast.
- Simple navigation.
- Clear microphone status.
- Calm warning messages.
- Minimal interaction complexity.

The app should not make the elderly user navigate complicated menus during a suspicious interaction.

The guardian settings lock must not prevent emergency actions.

Backend endpoints:

```text
POST /api/v1/pair
POST /api/v1/session/start
POST /api/v1/session/end

GET  /api/v1/session/status
GET  /api/v1/incidents

WS   /ws/elderly
WS   /ws/guardian
WS   /ws/ai
```

Coordinate the WebSocket message formats with the other members before implementing them.

## Member 4 — Guardian Dashboard

Git branch: `feature/guardian-ui`

Folder ownership: `guardian-web/`

Responsibilities:

1. Create the React application.
2. Create the dashboard.
3. Create risk visualizations.
4. Display detected scam indicators.
5. Display redacted transcript evidence.
6. Display explanations.
7. Display recommended interventions.
8. Implement incident history.
9. Implement device connection status.
10. Integrate with the backend WebSocket.
11. Deduplicate caregiver banners by event ID and honor escalation priority. Keep the incident timeline available when Member 3 throttles repeated alert delivery; a suppressed repeat must not appear as a resolved incident.

Required components:

```text
Dashboard
RiskGauge
SignalCards
Transcript
AlertBanner
InterventionPanel
DeviceStatus
IncidentHistory
```

Required pages:

- Dashboard.
- Incidents.
- Incident details.
- Settings.

The dashboard must work using mock risk events before the actual AI is integrated.

# 6. Shared API Contracts

This section is critical.

Every member must follow these message formats. Do not independently rename fields.

## Transcript event

Example:

```json
{
  "schema_version": "1.0",
  "event_type": "transcript",
  "session_id": "session_001",
  "sequence": 1,
  "timestamp": "2026-12-12T10:30:00Z",
  "speaker": "UNKNOWN_CALLER",
  "language": "en",
  "text": "Your bank account will be blocked. Tell me your OTP.",
  "confidence": 0.94,
  "is_final": true
}
```

Allowed speaker values:

- UNKNOWN_CALLER
- ELDERLY_USER
- GUARDIAN
- UNKNOWN

## Risk event

Example:

```json
{
  "schema_version": "1.0",
  "event_type": "risk_update",
  "session_id": "session_001",
  "event_id": "event_001",
  "timestamp": "2026-12-12T10:30:02Z",
  "risk_score": 82,
  "risk_level": "CRITICAL",
  "alert_triggered": true,
  "language": "en",
  "privacy_mode": "redacted",
  "triggered_signals": [
    {
      "signal": "OTP_SOLICITATION",
      "weight": 15,
      "confidence": 0.98
    },
    {
      "signal": "ARTIFICIAL_URGENCY",
      "weight": 10,
      "confidence": 0.91
    },
    {
      "signal": "AUTHORITY_IMPERSONATION",
      "weight": 15,
      "confidence": 0.87
    }
  ],
  "explanations": [
    "The caller requested a one-time password.",
    "The caller created urgency by threatening account suspension."
  ],
  "latest_turn": {
    "speaker": "UNKNOWN_CALLER",
    "language": "en",
    "redacted_text": "Your bank account will be blocked. Tell me your [REDACTED_OTP].",
    "is_final": true
  },
  "recommended_action": "Do not share your OTP. End the call and contact your bank using its official number."
}
```

Risk scores are heuristic indicators, not probabilities.

## Guardian command

Example:

```json
{
  "schema_version": "1.0",
  "event_type": "guardian_command",
  "command_id": "cmd_001",
  "session_id": "session_001",
  "action": "ACKNOWLEDGE_ALERT",
  "issued_by": "guardian_001",
  "timestamp": "2026-12-12T10:31:00Z"
}
```

Supported actions:

- ACKNOWLEDGE_ALERT
- PLAY_WARNING
- CONTACT_ELDERLY
- SEND_SAFETY_GUIDANCE
- REQUEST_STATUS

All commands must be authenticated and authorized.

Codex should create JSON Schema files for these event structures and validate events in tests.

# 7. Integration Strategy

Do not wait for all modules to be finished.

Use mock data to develop in parallel.

### Phase A: Independent development

Member 1:
- Test transcription using WAV files.
- Output sample transcript events.

Member 2:
- Test scam detection using sample transcript JSON.
- Output sample risk events.

Member 3:
- Build FastAPI and WebSocket skeleton.
- Build Android UI using mock session status.

Member 4:
- Build the guardian dashboard using mock risk events.

### Phase B: First integration

Connect:

```text
WAV AUDIO
   |
   v
SPEECH RECOGNITION
   |
   v
TRANSCRIPT EVENT
   |
   v
SCAM DETECTION
   |
   v
RISK EVENT
   |
   v
FASTAPI / WEBSOCKET BRIDGE
   |
   v
GUARDIAN DASHBOARD
```

This should be the first working end-to-end milestone.

### Phase C: Android integration

Connect:

```text
ANDROID ELDERLY APP
       |
       v
AUDIO / SESSION EVENTS
       |
       v
BACKEND SERVICES
       |
       v
RISK EVENT
       |
       v
GUARDIAN PHONE + WEB DASHBOARD
```

### Phase D: Security and offline validation

Test:

- Device pairing.
- Authentication.
- Encrypted guardian events.
- PII redaction.
- Reconnection.
- Offline local-network operation.
- Session cleanup.

# 8. GitHub Collaboration Rules

One shared repository.

Branches:

```text
main
feature/audio
feature/intelligence
feature/android-bridge
feature/guardian-ui
```

Workflow:

1. Clone the repository.
2. Switch to your assigned branch.
3. Work only in your assigned folders.
4. Commit frequently.
5. Push to your branch.
6. Open a Pull Request into `main`.
7. Review and test before merging.
8. Pull the updated main branch into your feature branch regularly.

Example:

```bash
git checkout -b feature/audio

git add .
git commit -m "Implement speech recognition"

git push origin feature/audio
```

Never force-push to `main`.

Never merge code that breaks the application startup.

Avoid editing shared contracts without discussing the change with all affected members.

Member 3 coordinates integration. Member 2 reviews changes to scam detection and risk-event semantics.

# 9. Hardware and Network Setup

Physical arrangement:

| Device | Responsibility |
|---|---|
| Android Phone 1 | Elderly application |
| Android Phone 2 | Guardian dashboard / PWA |
| Laptop 1 | Speech and scam intelligence |
| Laptop 2 | Backend bridge and web dashboard |

Connect all four devices to one Wi-Fi network or local hotspot.

Example:

```text
Laptop 1: 192.168.1.100
Laptop 2: 192.168.1.101
Phone 1: 192.168.1.102
Phone 2: 192.168.1.103
```

These are illustrative addresses only. Discover actual addresses at runtime or configure them for the demonstration.

Do not use `localhost` in phone application network configuration. On a phone, localhost refers to the phone itself.

Configure backend URLs through application settings or environment configuration.

Core functionality should not require internet connectivity after models and dependencies are installed.

Important Android limitation:

Ordinary Android applications generally cannot capture both sides of standard cellular calls. Do not promise cellular call interception.

For the hackathon, use a supported, consent-based audio input or prerecorded two-speaker WAV demonstration. Start microphone foreground services while the app is visible and handle Android microphone permissions correctly.

Airplane mode disables cellular communication. Local Wi-Fi can still be used when explicitly enabled, but SMS should not be represented as working in airplane mode.

# 10. Technology and Dependency Choices

Use:

| Layer | Technology |
|---|---|
| Android | Kotlin + Jetpack Compose |
| Web dashboard | React + TypeScript + Vite |
| Backend | Python + FastAPI |
| Realtime | WebSockets |
| Speech | Sherpa-ONNX |
| Voice activity detection | Silero VAD |
| ML baseline | scikit-learn |
| Model inference | ONNX Runtime |
| Database | SQLite |
| Encryption | Python cryptography / AES-GCM |
| Version control | GitHub |

Useful documentation:

- Sherpa-ONNX: https://github.com/k2-fsa/sherpa-onnx
- Silero VAD: https://github.com/snakers4/silero-vad
- AI4Bharat: https://github.com/AI4Bharat
- Android Compose: https://developer.android.com/develop/ui/compose
- FastAPI: https://fastapi.tiangolo.com/
- ONNX Runtime: https://onnxruntime.ai/

Check model compatibility before downloading or integrating an Indian-language speech model. Do not assume every AI4Bharat model works directly with Sherpa-ONNX.

Prioritize English first, then validate Tamil and Hindi. Treat code-switching as a separate test case.

# 11. 24-Hour Schedule

| Time | Goal |
|---|---|
| 0–1 hour | Repository, team branches, API contracts |
| 1–4 hours | Independent module skeletons and mock data |
| 4–6 hours | First integration |
| 6–10 hours | Full audio-to-dashboard pipeline |
| 10–14 hours | Android and guardian integration |
| 14–18 hours | Multilingual, security, offline tests |
| 18–20 hours | Feature freeze and bug fixes |
| 20–24 hours | Rehearsal, stabilization, final demonstration |

Feature freeze at Hour 18.

Do not introduce new major dependencies after that point.

The end-to-end MVP must work by Hour 10, even if it uses a prerecorded WAV input rather than the Android microphone.

# 12. Testing Requirements

Create tests for the following cases:

### Normal conversation

Example: groceries, travel, family discussion.

Expected: low risk.

### OTP scam

Example: caller asks the elderly user to reveal an OTP.

Expected: OTP solicitation detected.

### Authority impersonation

Example: caller claims to represent a bank or police authority.

Expected: authority impersonation signal.

### Urgency and threats

Example: caller threatens immediate account suspension or legal consequences.

Expected: urgency and threat signals.

### Remote access

Example: caller asks the elderly user to install remote-control software.

Expected: remote-access signal.

### Multilingual

Test English, Tamil, Hindi, and mixed-language conversation where models support them.

### Privacy

Ensure known OTP, phone, identity, and financial data patterns are redacted before guardian sharing.

### Offline

Ensure the core demo pipeline works without internet.

### Reconnection

Disconnect and reconnect the guardian dashboard. Ensure session state and new alerts recover correctly.

### Duplicate alerts

Repeated transcript updates must not create duplicate incidents.

# 13. Definition of Done

The MVP is ready when:

- [ ] All four modules exist in one repository.
- [ ] Each member can run their module independently.
- [ ] Shared JSON contracts are implemented and validated.
- [ ] Audio can be processed from a prerecorded WAV file.
- [ ] Speech is converted into a transcript.
- [ ] Scam indicators are detected.
- [ ] A risk event is generated.
- [ ] PII is redacted.
- [ ] The backend receives and routes risk events.
- [ ] The guardian dashboard displays risk updates.
- [ ] The elderly app displays protection and warning states.
- [ ] Guardian pairing and authentication work.
- [ ] The system works on the local network without internet.
- [ ] The end-to-end demonstration is repeatable.
- [ ] README and setup instructions are complete.

# 14. First Tasks for Codex

Start with these tasks in order.

**Task 1 — Inspect and initialize**

Inspect the repository. Determine whether it is empty or contains an existing application. Preserve existing work.

**Task 2 — Establish architecture**

Create:

- `docs/architecture.md`
- `docs/team-workflow.md`
- `docs/project-knowledge-base.md`
- `docs/changelog.md`

Document module ownership and communication boundaries.

**Task 3 — Create shared contracts**

Create and validate:

- Transcript event schema.
- Risk event schema.
- Guardian command schema.

Add representative mock JSON files.

**Task 4 — Create runnable skeletons**

Set up:

- Python backend.
- FastAPI bridge.
- React dashboard.
- Android project scaffold.

Each should have basic startup instructions.

**Task 5 — Implement mock end-to-end pipeline**

Before integrating real speech recognition, make this work:

```text
MOCK TRANSCRIPT
      |
      v
MOCK SCAM ANALYZER
      |
      v
RISK EVENT JSON
      |
      v
FASTAPI WEBSOCKET
      |
      v
REACT GUARDIAN DASHBOARD
```

**Task 6 — Prepare parallel work**

Ensure that the four team members can work in their respective folders without conflicting with one another.

Create a task list for each member, including:

- Files they own.
- Interfaces they must implement.
- Commands to run their module.
- Tests they must pass.
- Dependencies on other modules.

**Task 7 — Start incremental integration**

After the mock pipeline works, replace mock components with actual implementations one at a time.

Do not replace a working mock until the real component passes its contract tests.

---

# Final instruction to Codex

Our priority is a stable, integrated application that can be demonstrated within 24 hours.

Architecture clarity, shared contracts, parallel development, continuous integration, and reliable demonstration are more important than building many advanced AI features.

Start by preparing the repository and integration foundation. Report what you created, how to run it, and the next tasks for all four team members.

Do not claim that any feature is complete unless it has actually been implemented and tested.
