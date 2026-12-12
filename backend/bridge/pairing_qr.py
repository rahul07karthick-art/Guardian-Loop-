"""Generate a sensitive local pairing QR from the bridge's configured code."""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import qrcode
from qrcode.image.svg import SvgPathFillImage


def payload(url: str, code: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValueError('Use a bridge origin without path, credentials, query, or fragment')
    if not 8 <= len(code) <= 128:
        raise ValueError('PAIRING_CODE must contain 8 to 128 characters')
    return json.dumps(dict(schema_version='1.0', type='guardian_pairing', backend_url=url, pairing_code=code))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True, help='Bridge origin reachable from the phone')
    parser.add_argument('--output', default='pairing-qr.svg')
    args = parser.parse_args()
    try:
        data = payload(args.url.rstrip('/'), os.environ.get('PAIRING_CODE', ''))
    except ValueError as error:
        parser.error(str(error))
    # Exclusive creation avoids accidentally overwriting an existing sensitive file.
    with os.fdopen(os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as output:
        qrcode.make(data, image_factory=SvgPathFillImage).save(output)
    print('Pairing QR saved locally. Display privately and delete after pairing.')


if __name__ == '__main__':
    main()
