# Local setup and demo

Use Python 3.12, JDK 17, Android SDK 35. All commands below start at the repository root. Install dependencies and models before disconnecting internet; the bridge itself makes no external API requests.

## Install and provision

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt -r backend/audio/requirements.txt -r backend/intelligence/requirements.txt
backend/.venv/bin/python -m backend.bridge.provision
set -a
. ./.env
set +a
```

If this Linux installation lacks `ensurepip`, install the OS's Python venv package first. The current workspace already has a working `backend/.venv`.

Provisioning exclusively creates `.env` and `guardian.env` with owner-only permissions (POSIX mode `0600` or a Windows ACL for the current account); it refuses to overwrite existing credentials. Keep both out of Git. Privately copy only `guardian.env` to the authorized guardian machine before the demonstration. Never serve it over HTTP or put it in a web bundle. It contains the guardian bearer token and AES key. This is explicit pre-provisioning, not a custom key exchange protocol. Preserve the key while encrypted incidents exist; key loss makes them unrecoverable.

## Start the bridge

For ADB loopback or an isolated, trusted demo network:

```bash
backend/.venv/bin/python -m backend.bridge.run --trusted-local-demo
```

For trusted Wi-Fi use `--host 0.0.0.0` and the laptop's actual LAN IP. HTTP reveals credentials/audio to anyone able to observe that network; use TLS for untrusted networks:

```bash
backend/.venv/bin/python -m backend.bridge.run --host 0.0.0.0 --tls-cert /private/server-cert.pem --tls-key /private/server-key.pem
```

Use a certificate valid for the chosen bridge host and trusted by the client. No certificate validation bypass is implemented. Debug Android builds may trust user-installed CAs; release builds use system trust and block HTTP. Do not install a new system CA merely to test the USB demo; ADB reverse provides the local path described below. Run a single bridge worker because socket connections live in process memory.

## AI transport demo

In a second terminal, load `.env`, then:

```bash
backend/.venv/bin/python -m backend.bridge.ai_worker --mock
```

`--mock` emits a clearly labeled synthetic warning and does not transcribe or detect scams. For the local audio-to-risk path, download speech models once, then start the speech adapter with the project-trained intelligence hook:

```bash
backend/.venv/bin/python -m backend.audio.download_models --with-small --with-turbo
GS_INTELLIGENCE_ADAPTER=backend.intelligence.adapter:handle backend/.venv/bin/python -m backend.bridge.ai_worker --adapter backend.audio.adapter:handle
```

The model download is several gigabytes and is stored under the Git-ignored `models/` directory. It is only needed on the computer running the speech adapter. The speech adapter processes microphone audio locally, forwards transcript events to the elderly phone, and sends finalized turns to Member 2's local rules and trained NLP model. Neither speech nor scam analysis uses an external LLM API. Audio and transcripts remain memory-only; guardian events contain redacted evidence and travel through the existing encrypted bridge. For model-free scripted checks see `backend/audio/README.md` and `tests/audio`.

## Guardian transport receiver

In a third terminal, load `guardian.env`, then:

```bash
backend/.venv/bin/python -m backend.bridge.guardian_receiver
```

This receiver checks encrypted-message integrity, prints only risk level/score, stores processed event IDs in its local SQLite ledger, and acknowledges the session's pending alerts. It is an integration aid, not Member 4's web dashboard. For another machine pass `--url ws://<bridge-LAN-IP>:8000` on trusted Wi-Fi, or `wss://` with a trusted certificate. Critical alerts expire from the delivery queue after 24 hours; repeated transport deliveries are deduplicated by event ID. Never clear the receiver ledger casually.

## Guardian recovery and commands

The guardian CLI reads the owner-only `guardian.env` file itself. It refuses files readable by other users and never prints tokens or one-time codes. On the guardian computer, create private one-use QR files with:

```bash
backend/.venv/bin/python -m backend.bridge.guardian_cli enrollment --url https://bridge.example
backend/.venv/bin/python -m backend.bridge.guardian_cli settings-unlock --url https://bridge.example
```

Both grants expire after five minutes, and each QR file is created with owner-only permissions without overwriting an existing file. Keep the QR private and delete it after use. HTTP is accepted only for loopback addresses such as `http://127.0.0.1:8000`; remote bridge connections require HTTPS.

Send a fixed command and wait for its correlated safe result with:

```bash
backend/.venv/bin/python -m backend.bridge.guardian_cli command --url https://bridge.example --action REQUEST_STATUS
```

Available actions are `ACKNOWLEDGE_ALERT`, `PLAY_WARNING`, `CONTACT_ELDERLY`, `SEND_SAFETY_GUIDANCE`, and `REQUEST_STATUS`. The CLI resolves the unique active session ID privately from the guardian API; pass `--session-id` only when addressing a known historical alert. `device_connected` means an authenticated foreground phone WebSocket is connected; it does not indicate that the microphone or analysis is active. `forwarded` means the bridge sent the frame to a connected socket, not that a person saw it. Remote contact requests never dial, message, or start recording.

## Galaxy S24 USB acceptance test

Only proceed once the owner connects and authorizes the device for ADB. Check `adb devices`; do not change unrelated device settings, root, or wipe data. Use the debug APK for this test.

```bash
adb install -r android-elderly/app/build/outputs/apk/debug/app-debug.apk
adb reverse tcp:8000 tcp:8000
backend/.venv/bin/python -m backend.bridge.pairing_qr --url http://127.0.0.1:8000
```

Open `pairing-qr.svg` privately on the laptop, scan from the phone, review the address, and pair within five minutes of the first bridge start with that code. Then start a session and tap Record microphone after reading the consent notice. Leave the AI demo worker running to exercise the full audio-to-warning-to-encrypted-alert transport. If no AI client is connected, the bridge rejects audio and the phone stops capture.

A manual `http://127.0.0.1:8000` address plus code also works over ADB reverse. The laptop must remain attached; this address does not refer to the laptop over ordinary Wi-Fi.

Test grant/deny camera and microphone permissions; stop, background, rotate, disconnect USB/network, reconnect; verify two-minute capture limit, incident recovery, and duplicate suppression. Disconnect internet while retaining the USB or Wi-Fi path. The app cannot provide speech protection with no local processor or on-phone model. Reconnection does not restart the microphone without a tap.

After testing, remove the ADB reverse rule with `adb reverse --remove tcp:8000`, delete the pairing QR, and optionally revoke USB debugging authorization in device settings. Uninstall only with owner approval because it removes the device credential. See `docs/s24-device-test.md` for completed hardware checks and remaining gaps.

## Re-enrollment

For a lost credential or reinstall, keep the bridge database and issue a new `enrollment` QR with the guardian CLI. Pairing rotates the device credential, closes old device sockets, and preserves active sessions, incidents, and the AES key. The original `.env` bootstrap code works only before a guardian-issued grant is created; restarting cannot restore it. Never delete the full database merely to re-pair.

## Checks

```bash
backend/.venv/bin/python -m unittest discover -s tests/security -v
backend/.venv/bin/python -m unittest discover -s tests/integration -v
cd android-elderly
./gradlew :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease
```
