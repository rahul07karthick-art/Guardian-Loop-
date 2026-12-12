# Android elderly app

Build with JDK 17, Android SDK 35, and `./gradlew :app:assembleDebug`, or open this directory in Android Studio.

## Pair and connect

1. Run the bridge with a fresh random `PAIRING_CODE`, `GUARDIAN_TOKEN`, and `AI_TOKEN` in its environment. The configured code expires five minutes after backend startup and is accepted once per database.
2. Connect the phone to the bridge laptop's Wi-Fi. Enter `https://<bridge-host>` or, on an isolated trusted demo LAN, `http://<laptop-IP>:8000` and the pairing code. For an Android emulator, the host machine is typically reachable at `http://10.0.2.2:8000`.
3. Tap **Pair device**. The bridge issues a random elderly device token and stores only its hash. Android encrypts the token with a key in Android Keystore. Backup is disabled.
4. Start a session. Its identifier is saved locally. Incoming matching risk events with scores of 50 or more show the recommended action. `PLAY_WARNING` guardian commands show a calm precaution message.

WebSocket pings detect broken connections; retries use delays of 1, 2, 4, 8, 16, and 30 seconds. Reconnection refreshes session status and the latest warning. An interrupted end-session request is saved and retried on reconnection. When the app goes to the background its connection pauses; it reconnects on returning to the foreground. Session status is never presented as proof of active audio analysis.

## Limits and recovery

This iteration supports one elderly device and one pre-provisioned guardian. Pairing uses manual code entry; QR scanning is not implemented. This app does not record audio, perform local inference, or maintain a background monitoring service. It cannot provide offline protection when the backend is unreachable. The help button displays guidance and does not contact anyone.

Backend active sessions are in memory: after a backend restart, the app shows no confirmed active session and the user must start again. Incident records and paired credentials survive restart. Recovery restores the latest active-session risk rather than replaying every event. Guardian alert encryption and offline guardian delivery queues are still pending.

For a lost credential or reinstall, stop the backend and use an administrative SQLite connection to delete rows from `device_credentials` and `pairing_state` (preserve `incidents`). Set a new random pairing code, restart, and pair again. This revokes the previous elderly credential. Do not clear the phone's app data casually: it contains the only copy of its token. A failed credential save after code consumption also requires this recovery process.

Use TLS on untrusted networks. HTTP support exists for a controlled local demo and exposes pairing codes and credentials to network observers. Real-device Keystore, network loss, rotation, and process restart still require hardware validation.
