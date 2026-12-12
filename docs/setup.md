# Setup

## Backend bridge

Requires Python 3.10 or newer.

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env
```

Edit `../.env` and use distinct, random values for both role tokens and the pairing code. Load the file into the environment, then run:

```bash
set -a
. ../.env
set +a
uvicorn bridge.server:app --host 0.0.0.0 --port 8000
```

The health check is `http://127.0.0.1:8000/health`. Other devices on the demo Wi-Fi should use the laptop's LAN IP, not `localhost`. Keep the server on a trusted local network; this prototype does not provide TLS.

## Android

Open `android-elderly/` in Android Studio with a compatible Android SDK (API 35). Run the `app` configuration on an Android device or emulator. See `android-elderly/README.md` for manual code pairing and reconnect behavior. QR pairing and consent-based foreground microphone capture are available; speech analysis is not wired.
