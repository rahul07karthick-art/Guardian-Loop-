"""Generate a sensitive local pairing QR from the bridge's configured code."""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

import qrcode
from qrcode.image.svg import SvgPathFillImage

from .private_files import secure_private_file


def payload(url: str, code: str, kind: str = 'guardian_pairing') -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValueError('Use a bridge origin without path, credentials, query, or fragment')
    if not 8 <= len(code) <= 128:
        raise ValueError('PAIRING_CODE must contain 8 to 128 characters')
    if kind == 'guardian_pairing':
        return json.dumps(dict(schema_version='1.0', type=kind, backend_url=url, pairing_code=code))
    if kind == 'guardian_settings_unlock':
        return json.dumps(dict(schema_version='1.0', type=kind, backend_url=url, unlock_code=code))
    raise ValueError('Unsupported private QR type')


def save_qr(data: str, output: str | Path) -> None:
    path = Path(output)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        secure_private_file(path)
        with os.fdopen(descriptor, 'wb') as handle:
            descriptor = -1
            qrcode.make(data, image_factory=SvgPathFillImage).save(handle)
    except Exception:
        if descriptor >= 0:
            os.close(descriptor)
        path.unlink(missing_ok=True)
        raise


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
    save_qr(data, args.output)
    print('Pairing QR saved locally. Display privately and delete after pairing.')


if __name__ == '__main__':
    main()
