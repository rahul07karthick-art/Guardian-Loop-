# Member 3 Independent Work Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete Member 3 recovery, settings/help, and guardian command handling without depending on teammate branches.

**Architecture:** Extend the existing FastAPI/SQLite bridge and Kotlin/Compose Android client. Preserve single-pair authentication, v1 commands, local encryption, foreground-only recording, and fixed safe command behavior.

**Tech Stack:** Python 3, FastAPI, SQLite, Kotlin, Jetpack Compose, Android Keystore, existing JSON schemas.

**Spec:** `docs/superpowers/specs/2026-12-12-member3-completion-design.md`

## Global Constraints

- Keep work local; do not push.
- Keep the existing single-pair model and v1 guardian command unchanged.
- Do not persist guardian credentials on Android or add call/messaging/microphone permissions.
- Recording remains foreground and user initiated.
- Never log or echo pairing grants, unlock grants, or contact details.

## Review Focus

- Concurrent/replayed enrollment grants and live sockets from rotated credentials are rejected.
- Recovery preserves the active session, incident history, encryption key, and outbox.
- Invalid candidate origins never receive existing credentials and failed pairing does not destroy the stored config.
- Settings writes remain locked after timeout/background and trusted contact data remains encrypted.
- Duplicate ACKs cannot clear later alerts; unavailable devices never yield a false delivery claim.

---

### Task 1: Backend recovery and secure enrollment

**Files:** `backend/bridge/server.py`, `backend/bridge/pairing_qr.py`, `backend/bridge/provision.py`, backend API/security tests, API docs.

**Interfaces:** Add guardian-authenticated, one-use five-minute enrollment issuance and settings-unlock issuance; authenticated status reports a persisted installation ID. Enrollment redemption remains the existing pairing route.

- [ ] Add failing API tests for grant issuance, expiry, supersession, concurrent redemption, restart persistence, credential rotation, old socket rejection, and history/session preservation.
- [ ] Run focused tests and confirm expected failures.
- [ ] Implement hashed grants, atomic redemption/rotation, installation ID, and revoke stale sockets without changing persisted incidents/outbox/session state.
- [ ] Add generic validation responses that do not reflect secret inputs; verify no redirect or error path logs credentials.
- [ ] Run focused and full backend tests.

### Task 2: Android recovery, locked settings, and Get Help

**Files:** `android-elderly/app/src/main/java/com/guardianshield/app/BridgeClient.kt`, `MainActivity.kt`, new focused Kotlin source/test files, README.

**Interfaces:** Extend encrypted `DeviceStore` with installation identity and optional contact fields. Keep pairing grants scoped to the selected existing origin; return only sanitized statuses to UI.

- [ ] Add failing JVM tests for locked writes, unlock expiry/relock, phone validation, action reducer safety, and session scoping.
- [ ] Run tests and confirm expected failures.
- [ ] Implement durable candidate pairing, same-installation session adoption, and best-effort old-session cleanup only after successful pairing to a known different installation.
- [ ] Implement five-minute in-memory settings unlock, encrypted trusted contact storage, locked recovery entry, and visible offline Get Help.
- [ ] Open only `ACTION_DIAL` after a local user tap; add no phone or contacts permission.
- [ ] Run JVM tests and debug/release builds.

### Task 3: Command results and guardian CLI

**Files:** `backend/bridge/server.py`, `backend/bridge/guardian_receiver.py` or small sibling CLI module, command/result schemas, `MainActivity.kt`, command tests/docs.

**Interfaces:** Add sender-only `guardian_command_result` with outcomes `status`, `acknowledged`, `forwarded`, `device_unavailable`; REQUEST_STATUS adds only `session_active` and `device_connected` booleans.

- [ ] Add failing tests for sender-only results, offline recipient outcomes, atomic ACK deduplication, replay after a newer alert, and strict safe result fields.
- [ ] Implement atomic ACK effects and the five fixed command behaviors; never queue commands for later delivery.
- [ ] Add a guardian CLI for enrollment/settings QR issuance and all five commands, loading guardian.env privately and printing only whitelisted outcomes.
- [ ] Add a testable Android command reducer that keeps remote contact requests separate from local dialing, preserves warning state, and ignores stale sessions.
- [ ] Run Python tests, JVM tests, debug/release builds, and check documented physical-test items; leave S24-only checks pending while no device is attached.

---

## Closing checks

- Confirm no teammate-owned source folders were changed.
- Confirm secrets, private environment files, databases, and QR artifacts are not staged or committed.
- Keep all changes local and report the final test/build evidence and any S24-only checks still pending.
