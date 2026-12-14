# Android elderly app

Build with JDK 17, Android SDK 35, and `./gradlew :app:assembleDebug`, or open this directory in Android Studio.

## Pair and connect

1. Run the bridge with a fresh random `PAIRING_CODE`, `GUARDIAN_TOKEN`, and `AI_TOKEN` in its environment. The configured code expires five minutes after backend startup and is accepted once per database.
2. Connect the phone to the bridge laptop's Wi-Fi. Enter `https://<bridge-host>` or, on an isolated trusted demo LAN, `http://<laptop-IP>:8000` and the pairing code. For an Android emulator, the host machine is typically reachable at `http://10.0.2.2:8000`.
3. Tap **Pair device**. The bridge issues a random elderly device token and stores only its hash. Android encrypts the token with a key in Android Keystore. Backup is disabled.
4. Start a session. Its identifier is saved locally. Incoming matching risk events with scores of 50 or more show the recommended action. `PLAY_WARNING` guardian commands show a calm precaution message.

WebSocket pings detect broken connections; retries use delays of 1, 2, 4, 8, 16, and 30 seconds. Reconnection refreshes session status and the latest warning. An interrupted end-session request is saved and retried on reconnection. When the app goes to the background its connection pauses; it reconnects on returning to the foreground. Session status is never presented as proof of active audio analysis.

## Limits and recovery

This iteration supports one elderly device and one pre-provisioned guardian. The home screen uses a Samsung-inspired keypad with saved Light and Dark themes, a prominent green call action, plus Help and Protection controls. Calling opens the system phone app for confirmation; return to Guardian Shield during the call to start a consent-based scan. Pairing supports manual code entry or QR scanning with camera permission. This app records consent-based room audio while visible; it does not perform local inference or maintain a background monitoring service. It cannot provide offline protection when the backend is unreachable. Get help remains available offline; with an optional trusted contact it opens the dialer only after the user's tap.

The Contacts tab offers two paths. **Choose one contact privately** uses Android's system phone-number picker without full address-book permission. **Allow contacts access** enables an in-app searchable list, requiring Android's broader `READ_CONTACTS` grant. The app queries only names and phone numbers when that tab is open; it keeps the list in memory, clears it when the tab closes or permission is revoked, and does not send it to the backend or save it to app storage. Selecting a number fills the keypad and never places a call. Numbers with extensions or unusual formats require review in the phone app.

Backend session and sequence state, encrypted incidents, paired credentials, and the guardian outbox now survive restart. Elderly recovery restores the latest active-session warning; guardian recovery resends unacknowledged alerts with expiry and event-ID deduplication.

For a lost credential or reinstall, issue a fresh guardian enrollment QR with the CLI in the root setup guide. Successful pairing rotates the old device credential while preserving incidents and the active session. A failed local credential save after grant consumption requires another fresh QR. Do not clear the phone's app data casually: it contains its encrypted credential.

Use TLS on untrusted networks. HTTP support exists for a controlled local demo and exposes pairing codes and credentials to network observers. See the S24 test record for hardware observations and remaining checks.

## QR pairing

With the same `PAIRING_CODE` environment loaded as the running backend, run from the repository root:

```bash
backend/.venv/bin/python -m backend.bridge.pairing_qr --url http://192.168.1.101:8000
```

Replace the example IP with the bridge's actual address. Open the generated `pairing-qr.svg` privately on the laptop. On Android, tap **Scan pairing QR**, grant camera permission, scan, review the address, then tap **Pair device**. The QR contains the one-time code, not a long-lived device credential. It does not extend the backend's five-minute expiry. Delete the SVG after pairing; the default filename is ignored by Git. Use a fresh filename or delete the old SVG before generating again. A cancelled scan or denied camera permission leaves manual pairing available.

The QR JSON has `schema_version: "1.0"`, `type: "guardian_pairing"`, `backend_url` (origin only), and `pairing_code`. No arbitrary URL is opened automatically.

## Speakerphone call scan

While paired and connected, enable phone-state access so the app can show whether a cellular call is active. During an active call, tap **Start call scan**, read the consent notice, put the call on speakerphone, and continue only after everyone has consented. The user must grant microphone permission. Capture stops when the user stops it, the call ends, the app leaves the foreground, the processor/session is lost, or the existing two-minute limit is reached. The screen says when no speech reaches transcription after the initial availability check. This is best-effort acoustic capture: Android does not expose both sides of a cellular call to ordinary apps, the caller may not be audible, and caller identity is not verified. The scan does not claim every call is protected.

Live captions require a Member 1 speech adapter that returns events conforming to `contracts/transcript_event.schema.json`. Scam warnings and caregiver alerts require Member 2's real risk events. Member 3's `--mock` worker only emits a clearly labeled synthetic warning and must not be treated as speech recognition or scam detection. Guardian alerts are delivered through the existing encrypted bridge outbox; repeated alerts are cooled down for 60 seconds per session unless marked urgent, risk rises by at least 20 points, or a new OTP/PIN solicitation signal appears.

### Optional Samsung caption source

On a Samsung phone, **Set up Samsung captions** opens Android Accessibility settings. Enabling Guardian Shield there grants broad screen access; the service restricts its reader to caption views in Samsung Phone. During an active call, tap **Start Samsung caption scan**, switch to Samsung Phone, and turn on Call Captions. Guardian Shield reads visible caption text, labels transcript events `SAMSUNG_CAPTIONS`, and sends them to the paired AI adapter for Member 2's risk scoring. The microphone scan and Samsung scan are separate choices so one utterance is not submitted twice. Stop the scan in Guardian Shield or end the call. The service reports when captions do not appear; Samsung caption view IDs and availability may vary with device software. An S24 feasibility probe observed caption text, but this integrated flow still needs a physical device acceptance check.

## Microphone capture

Start a connected session, then tap **Record microphone** after reading the consent notice. Grant microphone permission in the Android prompt. Permission denial keeps recording off; the app offers a settings shortcut for a permission that has been blocked permanently. Starting a session alone never starts recording.

Capture uses 16 kHz, mono, signed 16-bit PCM in a temporary WAV inside the app's private cache. Stop using **Stop microphone**. Capture also stops at two minutes, when the session loses its confirmed active state, or when the app leaves the foreground (including rotation). The temporary file is deleted after stopping; leftover files from abrupt process termination are cleared when the capture controller next starts. Deletion is ordinary filesystem removal, not secure erasure. PCM chunks are sent only to the paired backend and authenticated AI processor. They are never routed to guardians, stored as incidents, logged, or backed up. The backend rejects audio if no AI processor is connected. Android bounds its outgoing queue and stops capture on a processing error. The transport adapter can host the team’s speech/intelligence modules; the included `--mock` worker is explicitly synthetic and does not analyze speech.

## Hardware acceptance checks

- Scan the generated QR on a phone; verify the reviewed address and one-use pairing behavior.
- Deny camera permission and cancel a scan; verify manual entry still works.
- Deny microphone permission, deny repeatedly, then grant from Settings; verify the status remains off until an explicit record action.
- Record, stop, background, rotate, revoke permission, and disconnect Wi-Fi during capture; verify microphone release and temporary file cleanup.
- Record to the two-minute cap; verify automatic stop. Repeat with the microphone in use by another app.
- Confirm emergency guidance remains accessible throughout.

For encrypted guardian setup, audio transport, and TLS, follow the current [root setup guide](../docs/setup.md). The [S24 test record](../docs/s24-device-test.md) separates completed physical checks from remaining ones.
