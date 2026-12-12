"""Single-process local bridge launcher with an explicit transport mode."""
import argparse
import os
from pathlib import Path
import sys
from .alert_crypto import key


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    transport = parser.add_mutually_exclusive_group(required=True)
    transport.add_argument('--trusted-local-demo', action='store_true', help='Allow HTTP on an isolated trusted LAN or ADB loopback')
    transport.add_argument('--tls-cert', help='Trusted TLS certificate PEM')
    parser.add_argument('--tls-key', help='TLS private key PEM')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    try:
        key()
        for name in ('GUARDIAN_TOKEN', 'AI_TOKEN', 'PAIRING_CODE'):
            value = os.environ.get(name, '')
            if len(value) < 32 or value.startswith('replace-'):
                raise ValueError(f'Provision a random {name} of at least 32 characters')
        if args.tls_cert and (not args.tls_key or not Path(args.tls_cert).is_file() or not Path(args.tls_key).is_file()):
            raise ValueError('Provide readable TLS certificate and key files')
    except ValueError as error:
        parser.error(str(error))
    command = [sys.executable, '-m', 'uvicorn', 'backend.bridge.server:app', '--host', args.host, '--port', str(args.port), '--workers', '1', '--no-access-log', '--ws-max-size', '65536', '--ws-max-queue', '4']
    if args.tls_cert:
        command += ['--ssl-certfile', args.tls_cert, '--ssl-keyfile', args.tls_key]
    os.execv(sys.executable, command)


if __name__ == '__main__':
    main()
