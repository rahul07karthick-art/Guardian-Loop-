# Android elderly app

Build with JDK 17, Android SDK 35, and `./gradlew :app:assembleDebug`, or open this directory in Android Studio.

## Pair and connect

1. Run the bridge with a fresh random `PAIRING_CODE`, `GUARDIAN_TOKEN`, and `AI_TOKEN` in its environment. The configured code expires five minutes after backend startup and is accepted once per database.
2. Connect the phone to the bridge laptop's Wi-Fi. Enter `https://<bridge-host>` or, on an isolated trusted demo LAN, `http://<laptop-IP>:8000` and the pairing code. For an Android emulator, the host machine is typically reachable at `http://10.0.2.2:8000`.
3. Tap **Pair device**. The bridge issues a random elderly device token and stores only its hash. Android encrypts the token with a key in Android Keystore. Backup is disabled.
4. Start a session. Its identifier is saved locally. Incoming matching risk events with scores of 50 or more show the recommended action. `PLAY_WARNING` guardian commands show a calm precaution message.

WebSocket pings detect broken connections; retries use delays of 1, 2, 4, 8, 16, and 30 seconds. Reconnection refreshes session status and the latest warning. An interrupted end-session request is saved and retried on reconnection. When the app goes to the background its connection pauses; it reconnects on returning to the foreground. Session status is never presented as proof of active audio analysis.

## Limits and recovery

This iteration supports one elderly device and one pre-provisioned guardian. Pairing supports manual code entry or QR scanning with camera permission. This app records consent-based room audio while visible; it does not perform local inference or maintain a background monitoring service. It cannot provide offline protection when the backend is unreachable. The help button displays guidance and does not contact anyone.

Backend active sessions are in memory: after a backend restart, the app shows no confirmed active session and the user must start again. Incident records and paired credentials survive restart. Recovery restores the latest active-session risk rather than replaying every event. Guardian alert encryption and offline guardian delivery queues are still pending.

For a lost credential or reinstall, stop the backend and use an administrative SQLite connection to delete rows from `device_credentials` and `pairing_state` (preserve `incidents`). Set a new random pairing code, restart, and pair again. This revokes the previous elderly credential. Do not clear the phone's app data casually: it contains the only copy of its token. A failed credential save after code consumption also requires this recovery process.

Use TLS on untrusted networks. HTTP support exists for a controlled local demo and exposes pairing codes and credentials to network observers. Real-device Keystore, network loss, rotation, and process restart still require hardware validation.

## QR pairing

With the same `PAIRING_CODE` environment loaded as the running backend, run from the repository root:

```bash
backend/.venv/bin/python -m backend.bridge.pairing_qr --url http://192.168.1.101:8000
```

Replace the example IP with the bridge's actual address. Open the generated `pairing-qr.svg` privately on the laptop. On Android, tap **Scan pairing QR**, grant camera permission, scan, review the address, then tap **Pair device**. The QR contains the one-time code, not a long-lived device credential. It does not extend the backend's five-minute expiry. Delete the SVG after pairing; the default filename is ignored by Git. Use a fresh filename or delete the old SVG before generating again. A cancelled scan or denied camera permission leaves manual pairing available.

The QR JSON has `schema_version: "1.0"`, `type: "guardian_pairing"`, `backend_url` (origin only), and `pairing_code`. No arbitrary URL is opened automatically.

## Microphone capture

Start a connected session, then tap **Record microphone** after reading the consent notice. Grant microphone permission in the Android prompt. Permission denial keeps recording off; the app offers a settings shortcut for a permission that has been blocked permanently. Starting a session alone never starts recording.

Capture uses 16 kHz, mono, signed 16-bit PCM in a temporary WAV inside the app's private cache. Stop using **Stop microphone**. Capture also stops at two minutes, when the session loses its confirmed active state, or when the app leaves the foreground (including rotation). The temporary file is deleted after stopping; leftover files from abrupt process termination are cleared when the capture controller next starts. Deletion is ordinary filesystem removal, not secure erasure. No audio is uploaded, logged, backed up, or shared with guardians. Speech recognition integration is a later step; this iteration exercises microphone capture locally.

## Hardware acceptance checks (pending)

- Scan the generated QR on a phone; verify the reviewed address and one-use pairing behavior.
- Deny camera permission and cancel a scan; verify manual entry still works.
- Deny microphone permission, deny repeatedly, then grant from Settings; verify the status remains off until an explicit record action.
- Record, stop, background, rotate, revoke permission, and disconnect Wi-Fi during capture; verify microphone release and temporary file cleanup.
- Record to the two-minute cap; verify automatic stop. Repeat with the microphone in use by another app.
- Confirm emergency guidance remains accessible throughout.
