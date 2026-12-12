# Backend bridge

Follow the repository-root [setup guide](../docs/setup.md). Provision credentials once, load the ignored `.env`, and use:

```bash
backend/.venv/bin/python -m backend.bridge.run --trusted-local-demo
```

Run from the repository root. For LAN access add `--host 0.0.0.0` only on a trusted demo network; use `--tls-cert` and `--tls-key` on untrusted networks. The launcher validates secret configuration, suppresses access logs, bounds WebSocket messages, and uses one worker. Never put secrets in mobile/web bundles.
