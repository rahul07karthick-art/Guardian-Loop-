# Local setup and demo

Use Python 3.12, JDK 17, Android SDK 35. All commands below start at the repository root. Install dependencies and models before disconnecting internet; the bridge itself makes no external API requests.

## Install and provision

```bash
python3 -m venv backend/.venv
backend/.venv/bin/python -m pip install -r backend/requirements-dev.txt
backend/.venv/bin/python -m backend.bridge.provision
set -a
. ./.env
set +a
```

If this Linux installation lacks `ensurepip`, install the OS's Python venv package first. The current workspace already has a working `backend/.venv`.

Provisioning exclusively creates `.env` and `guardian.env` with owner-only permissions; it refuses to overwrite existing credentials. Keep both out of Git. Privately copy only `guardian.env` to the authorized guardian machine before the demonstration. Never serve it over HTTP or put it in a web bundle. It contains the guardian bearer token and AES key. This is explicit pre-provisioning, not a custom key exchange protocol. Preserve the key while encrypted incidents exist; key loss makes them unrecoverable.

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

This mode emits a clearly labeled synthetic warning after the first microphone chunk. It DOES NOT transcribe or detect scams from recorded speech. For a real pipeline use `--adapter package.module:function`. That function receives an `audio_chunk` dictionary plus `pcm_bytes`, or a `session_ended` event. It returns a contract-compliant risk event or `None` (sync or async). Members 1 and 2 supply the speech/intelligence adapter and session cleanup; the bridge does not contain their models. AI audio is memory-only in the transport worker. Never log or persist PCM in the adapter.

## Guardian transport receiver

In a third terminal, load `guardian.env`, then:

```bash
backend/.venv/bin/python -m backend.bridge.guardian_receiver
```

This receiver checks encrypted-message integrity, prints only risk level/score, stores processed event IDs in its local SQLite ledger, and acknowledges the session's pending alerts. It is an integration aid, not Member 4's web dashboard. For another machine pass `--url ws://<bridge-LAN-IP>:8000` on trusted Wi-Fi, or `wss://` with a trusted certificate. Critical alerts expire from the delivery queue after 24 hours; repeated transport deliveries are deduplicated by event ID. Never clear the receiver ledger casually.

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

After testing, remove the ADB reverse rule with `adb reverse --remove tcp:8000`, delete the pairing QR, and optionally revoke USB debugging authorization in device settings. Uninstall only with owner approval because it removes the device credential. Hardware acceptance remains pending until performed on the phone.

## Re-enrollment

Stop the backend. For a lost credential or reinstall, an administrator can delete rows from `device_credentials` and `pairing_state`, set a fresh random `PAIRING_CODE` in `.env`, and restart. Preserve incidents, sessions, and the AES key. The new code gets its own persisted five-minute expiry; restarting with the same expired code does not renew it. Never delete the full database merely to re-pair.

## Checks

```bash
backend/.venv/bin/python -m unittest discover -s tests/security -v
backend/.venv/bin/python -m unittest discover -s tests/integration -v
cd android-elderly
./gradlew :app:testDebugUnitTest :app:assembleDebug :app:assembleRelease
```
