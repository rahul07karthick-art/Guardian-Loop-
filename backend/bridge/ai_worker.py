"""Local AI transport adapter. Mock mode is explicit and does not analyze audio."""
import argparse
import asyncio
import base64
import importlib
import inspect
import json
import os
import secrets
from datetime import datetime, timezone
from websockets.asyncio.client import connect


def mock_risk(session_id):
    return dict(schema_version='1.0', event_type='risk_update', session_id=session_id, event_id=secrets.token_hex(16), timestamp=datetime.now(timezone.utc).isoformat(), risk_score=80, risk_level='CRITICAL', alert_triggered=True, language='en', privacy_mode='redacted', triggered_signals=[dict(signal='OTP_SOLICITATION', weight=15, confidence=1.0)], explanations=['MOCK DEMO: synthetic OTP solicitation fixture; audio was not analyzed.'], latest_turn=dict(speaker='UNKNOWN', language='en', redacted_text='MOCK DEMO: Please share [REDACTED_OTP].', is_final=True), recommended_action='MOCK DEMO: Do not share passwords or one-time codes.')


async def send_adapter_results(socket, result):
    if result is None:
        return
    for event in result if isinstance(result, list) else [result]:
        await socket.send(json.dumps(event))


async def run(args):
    adapter = None
    if args.adapter:
        module, name = args.adapter.split(':', 1)
        adapter = getattr(importlib.import_module(module), name)
    headers = {'Authorization': 'Bearer ' + os.environ['AI_TOKEN']}
    emitted = set()
    async for socket in connect(args.url.rstrip('/') + '/ws/ai', additional_headers=headers, proxy=None, max_size=65536):
        try:
            async for raw in socket:
                event = json.loads(raw)
                if event['event_type'] == 'session_ended':
                    emitted.discard(event['session_id'])
                    if adapter:
                        result = adapter(event)
                        if inspect.isawaitable(result):
                            await result
                    continue
                if event['event_type'] == 'transcript':
                    if adapter:
                        result = adapter(event)
                        if inspect.isawaitable(result):
                            result = await result
                        await send_adapter_results(socket, result)
                    continue
                if event['event_type'] != 'audio_chunk':
                    continue
                # The adapter receives PCM bytes in memory; never write or log raw audio here.
                pcm = base64.b64decode(event['audio_base64'], validate=True)
                result = None
                if adapter:
                    result = adapter(dict(event, pcm_bytes=pcm))
                    if inspect.isawaitable(result):
                        result = await result
                elif event['session_id'] not in emitted:
                    result = mock_risk(event['session_id'])
                    emitted.add(event['session_id'])
                await send_adapter_results(socket, result)
        except Exception:
            # Do not log exceptions from adapters that may contain personal data.
            print('AI connection/adapter failed; reconnecting. No audio retained.')
            await asyncio.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--mock', action='store_true', help='Generate synthetic warning once per session; no speech recognition')
    mode.add_argument('--adapter', help='module:function consuming audio_chunk plus pcm_bytes or a transcript event, returning transcript/risk events or None')
    parser.add_argument('--url', default='ws://127.0.0.1:8000')
    asyncio.run(run(parser.parse_args()))


if __name__ == '__main__':
    main()
