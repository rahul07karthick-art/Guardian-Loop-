# Local backend bridge

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example ../.env  # replace every placeholder before running
set -a; . ../.env; set +a
uvicorn bridge.server:app --host 0.0.0.0 --port 8000 --reload
```

Open `http://<laptop-LAN-IP>:8000/docs` on the laptop or local network. `/health` is a basic liveness endpoint. Never expose this prototype to an untrusted network.
