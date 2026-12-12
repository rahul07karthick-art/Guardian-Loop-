# Member 3 remaining independent work — proposed design

Status: user-approved for implementation. Complete independent work locally; push only when explicitly requested.

## Purpose and scope

Complete the Android/bridge features that can be built without the speech, intelligence, or dashboard branches. Preserve the current tested foreground audio workflow and shared v1 event fields. Keep all work local; publish only on explicit request. Current baseline: 14 Python tests plus an Android WAV test and a successful Galaxy S24 smoke test. No phone is currently attached.

Real speech/scam models, a guardian account service, on-phone inference, background monitoring, and Member 4's dashboard remain outside this iteration. No automated phone calls, messages, microphone activation, root commands, data wipes, or edits to protected device profiles.

## Approaches

1. Recommended: extend current single-pair authentication with guardian-issued one-use recovery/settings QR codes and additive command results. Reuses existing FastAPI/SQLite/Keystore/QR components and pre-provisioned guardian credentials.
2. Full guardian login/account management: supports broader ownership management but adds authentication UI, account recovery, and migrations outside the current hackathon scope.

The recommendation was approved by the user. The implementation continues with the existing Kotlin Compose/Python stack and adds no cloud requirement.

## Recovery and enrollment

- Add guardian bearer-authenticated enrollment issuance, with a small laptop CLI that privately loads guardian.env and produces an owner-only QR. No guardian long-lived token is stored on the elderly phone.
- Issued enrollment grants are random, hashed in SQLite, expire after five minutes, and are redeemable once. A newly issued grant supersedes every outstanding enrollment code, including an unused env bootstrap code. Persist this precedence so a restart cannot restore the old bootstrap code. Initial env-based enrollment remains compatible for a never-paired installation; it cannot resurrect a superseded/consumed enrollment.
- Preserve the existing phone until a replacement grant is successfully redeemed. Commit new device hash, grant consumption, and previous-credential invalidation atomically. Explicitly close old authenticated sockets and reject frames from superseded credentials, including authorization/accept races.
- Preserve incident history, encryption key, outbox, and the one active session. A freshly paired phone adopts that backend's one active session and sequence state without restarting recording.
- Show a recovery path when stored credentials fail, or the old backend is unreachable. Require a fresh QR/code for a different backend origin. Never send an old bearer to a candidate origin or follow an HTTP redirect with credentials/pairing bodies.
- On re-pair, stop capture and invalidate old callbacks. Keep the old saved configuration until new credentials can be encrypted and committed; a failed candidate must leave the previous pairing available. A consumed grant followed by local storage failure must show a clear recovery message and allow a guardian to issue another grant.
- Add a persisted random bridge installation ID to authenticated session status. Store it in the encrypted Android record; legacy records learn it on the next successful connection. Origin aliases (USB loopback and Wi-Fi) may reach the same installation: recover its active session and never end it as an old session.
- For a different installation, do not reuse the old session ID. Only after candidate enrollment and durable local commit, attempt the old session-end request against the exact old origin with its old bearer, and only when the old installation is known to differ. A failed candidate must never end the old session. Unknown legacy identity or unreachable old origin produces an explicit metadata-cleanup notice; never send a new bearer to the old origin. The guardian can later re-enroll with the old bridge and end its session through the existing controls; no new remote shutdown action is introduced.
- A same-installation enrollment rotates the old server token at redemption, before Android can finish its local save. If saving fails, the old saved token is no longer usable: preserve it for diagnosis, report recovery required, and obtain a fresh grant. Do not claim failed local storage can roll back a committed server credential rotation.

## Settings and help

Keep the existing simple home/status controls. Add a secondary guardian-settings panel, not a redesign of the main warning flow:

    Home: connection / session / microphone status
      Record or stop microphone
      Start or end session
      Get help (always accessible)
      Guardian settings (locked)

    Guardian settings: scan temporary unlock QR
      Backend recovery / re-pair
      Trusted contact name and phone number
      Save / Cancel / Lock

- Issue settings codes through a separate guardian-authenticated operation. Bind hashed one-use grants to the current paired credential generation and purpose; expire after five minutes. Redeem only against the currently paired origin using the elderly credential.
- Successful redemption opens a five-minute in-memory editing session; enforce unlock inside the client write methods, not just Compose visibility. Relock on save, cancel, timeout, or backgrounding.
- Store optional trusted contact details inside the existing Keystore-encrypted blob; old installations default to no configured contact. Retain the contact on same-installation recovery; clear it on a different or unknown installation to avoid carrying a prior guardian contact into a new ownership context. Reconfiguration requires a settings unlock. Validate a bounded display name and a telephone number (digits, optional leading plus, common separators); no URI scheme, extension, control characters, or arbitrary intent content.
- Get help stays available while settings are locked or the bridge is offline. With a configured number, open ACTION_DIAL on a user tap so the person confirms the call; request no CALL_PHONE or contacts permission. If no dialer/contact exists, show calm guidance and a clear fallback.
- Recovery enrollment is also available from the locked screen because the guardian-issued enrollment itself authorizes replacement. Ordinary contact edits still require settings unlock.
- Generic validation errors must never echo pairing/unlock secrets, including FastAPI validation failures. Never log QR content or contact details.

## Guardian commands

Preserve guardian_command v1 unchanged. Add a separate documented guardian_command_result schema, delivered only to the originating guardian: schema_version, event_type, command_id, session_id, action, outcome; REQUEST_STATUS adds only session_active and device_connected booleans. No phone number, transcript, credentials, or microphone state in results. Socket presence is not proof of active audio analysis.

- REQUEST_STATUS: answer from the bridge; report session-active state and authenticated foreground device connection. Historical status requests remain subject to current session authorization; only historical ACKs retain the existing exception.
- SEND_SAFETY_GUIDANCE: display fixed calm precautions. No free-form command payload is added to v1.
- CONTACT_ELDERLY: display a neutral request to contact the guardian using a known channel. A remote command never opens a dialer, sends a message, or starts recording. The local Get help button handles user-initiated dialing.
- PLAY_WARNING: preserve current calm warning behavior.
- ACKNOWLEDGE_ALERT: atomically persist the command duplicate marker and clear that session's current queued alerts. Forward to the active phone for compatibility without clearing its risk warning or claiming a human has read it.
- The guardian laptop CLI also issues settings QR codes and sends all five command verbs with correlated result output, so acceptance does not depend on Member 4. It loads guardian.env privately and prints only whitelisted results.
- Fixed outcomes: status, acknowledged, forwarded, device_unavailable. After an ACK transaction commits, its result is always acknowledged even if best-effort phone forwarding fails; backend acknowledgment is independent of device availability. Forwarded means a WebSocket send succeeded, not displayed/read. Duplicates retain a generic rejection and must not clear a later alert. Commands are not queued for later surprise execution.
- Android processes only valid v1 commands for its active saved session while visible; isolate a testable reducer for action handling. Keep contact/receipt text distinct from risk guidance. Clear session-specific messages when the session ends. No command changes session or microphone state.
- On the backend, deduplication must be committed consistently with any local effect. Recipient failure must report unavailable without claiming delivery. Both REST and socket authorization remain single-pair scoped.

## Verification and handoff

1. Baseline security/integration tests before edits; use test-first changes for new behavior.
2. Recovery: guardian-role authorization, expiry/purpose/generation binding, concurrent redemption, supersession, restart persistence, old live socket rejection, history preservation, active-session adoption, failed re-pair, and no credentials on redirects.
3. Settings/help: locked writes rejected, expiry/background relock, migration, encrypted contact storage, number validation, and user-only dialer launch. Help and stop remain reachable without unlock/network.
4. Commands: sender-only result routing, exact safe result fields, offline recipients, stale/unauthorized/malformed inputs, duplicate ACK after a newer alert, Android session scoping, preserved warnings, and no automatic side effects.
5. Extend labeled mock fixtures for LOW/HIGH/CRITICAL, duplicates and processor failure; do not claim accuracy from fixtures.
6. Run Python tests, JVM tests, debug/release builds, and review before local commits. Improve setup/shutdown and handoff instructions. Do not overwrite private .env/guardian.env or modify real device permissions for software tests.
7. Remaining physical tests need an attached, authorized S24 and user-controlled permission/recording steps: denied permissions and recovery, scan cancellation, two-minute cap, repeated rotation/process restart, Wi-Fi loss and status visibility. Mark unperformed tests pending.

Implementation can be divided into recovery/backend, Android settings/help, and guardian command contracts/tests, with exclusive file ownership or sequential integration where BridgeClient/server overlap. Minor UI spacing, helper names, and test organization are left to the implementer. No push is authorized for this iteration.

## Review decisions

A separate read-only builder review raised enrollment precedence, alias handover ordering, contact ownership, ACK result semantics, and the guardian CLI entry point. The concrete rules above resolve these as implementer proposals. The user approved the design before product edits. The review did not uncover a need to change the project’s existing languages, local-first boundary, or one-pair scope.
