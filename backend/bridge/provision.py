"""Create local single-pair credentials. Does not overwrite existing files."""
import base64
import os
import secrets


def write_private(path, values):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as output:
        for name, value in values.items():
            output.write(f'{name}={value}\n')


def main():
    if os.path.exists('.env') or os.path.exists('guardian.env'):
        raise SystemExit('Existing credentials found. Keep them; provisioning never overwrites keys.')
    guardian = dict(GUARDIAN_TOKEN=secrets.token_urlsafe(32), GUARDIAN_ALERT_KEY=base64.b64encode(secrets.token_bytes(32)).decode(), GUARDIAN_ID='guardian_001')
    write_private('.env', dict(guardian, AI_TOKEN=secrets.token_urlsafe(32), PAIRING_CODE=secrets.token_urlsafe(32), DATABASE_PATH='backend/guardian.db'))
    write_private('guardian.env', guardian)
    print('Created private .env and guardian.env. Provision guardian.env privately to the guardian machine before the demo; never commit or serve either file.')


if __name__ == '__main__':
    main()
