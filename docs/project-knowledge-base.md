# Project knowledge base

## Goal

Build an offline-capable, privacy-conscious scam warning prototype for older adults, with a guardian alert path. Risk scores are heuristic signals, not proof or calibrated fraud probabilities.

## Ownership

- Member 1: `backend/audio/`, speech recognition and transcript events.
- Member 2: `backend/intelligence/`, scam detection, risk scoring, redaction, explanations, and security logic.
- Member 3: `android-elderly/`, `backend/bridge/`, Android session experience and event routing.
- Member 4: `guardian-web/`, guardian incident dashboard.

## Shared interfaces

Use the event formats in `contracts/`. Transcript events use `event_type: transcript`; risk events use `risk_update`; guardian commands use `guardian_command`. Do not change field names without coordinating with affected members. The bridge validates schemas, timestamps, and active sessions before routing.

## Current decisions

- Keep the demo local-first and use local network addresses between devices.
- Start with a mock Android UI and an authenticated bridge before integrating audio or scam analysis.
- Store incident records in SQLite; store only redacted evidence in risk event payloads.
- Use environment variables for local backend credentials; never place secrets in Android or web client bundles or commit `.env`.
- Do not claim ordinary cellular call interception. Use an explicitly supported audio source or prerecorded audio for the demonstration.

## Open integration work

Android pairing, authenticated sessions, and foreground reconnect are implemented. QR scanning and foreground local microphone capture are implemented. Next connect speech recognition, AI and dashboard clients; implement redaction enforcement, encryption, TLS for untrusted networks, and reconnect/history recovery before treating the bridge as production-safe.
