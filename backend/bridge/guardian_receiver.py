"""Command-line guardian integration receiver; not the Member 4 dashboard."""
import argparse
import asyncio
import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from websockets.asyncio.client import connect
from .alert_crypto import decrypt_alert


async def run(args):
    headers = {'Authorization': 'Bearer ' + os.environ['GUARDIAN_TOKEN']}
    with sqlite3.connect(args.ledger) as db:
        db.execute('CREATE TABLE IF NOT EXISTS received (event_id TEXT PRIMARY KEY)')
        async for socket in connect(args.url.rstrip('/') + '/ws/guardian', additional_headers=headers, proxy=None):
            try:
                async for raw in socket:
                    envelope = json.loads(raw)
                    if envelope.get('event_type') != 'encrypted_alert':
                        continue
                    event = decrypt_alert(envelope)  # Authentication must succeed before display or ACK.
                    inserted = db.execute('INSERT OR IGNORE INTO received VALUES (?)', (event['event_id'],)).rowcount
                    db.commit()
                    if inserted:
                        print(f"Received verified guardian alert: {event['risk_level']} ({event['risk_score']}/100).")
                    await socket.send(json.dumps(dict(schema_version='1.0', event_type='guardian_command', command_id=secrets.token_hex(16), session_id=event['session_id'], action='ACKNOWLEDGE_ALERT', issued_by=os.getenv('GUARDIAN_ID', 'guardian_001'), timestamp=datetime.now(timezone.utc).isoformat())))
            except Exception:
                print('Guardian connection or integrity check failed; unverified evidence was not displayed.')
                await asyncio.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', default='ws://127.0.0.1:8000')
    parser.add_argument('--ledger', default='guardian-received.db')
    asyncio.run(run(parser.parse_args()))


if __name__ == '__main__':
    main()
