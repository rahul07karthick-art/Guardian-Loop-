import json
import os
import tempfile
import unittest
from pathlib import Path

from backend.bridge.guardian_cli import load_guardian_env, make_command, bridge_origin, safe_result, choose_session_id
from backend.bridge.private_files import secure_private_file


class GuardianCliTests(unittest.TestCase):
    def test_command_contains_only_v1_fixed_fields(self):
        command = make_command('REQUEST_STATUS', 'session-one', 'guardian_001', 'command-one')
        self.assertEqual(set(command), {'schema_version', 'event_type', 'command_id', 'session_id', 'action', 'issued_by', 'timestamp'})
        self.assertEqual(command['action'], 'REQUEST_STATUS')
        self.assertEqual(safe_result(dict(event_type='guardian_command_result', command_id='command-one', action='REQUEST_STATUS', outcome='status', session_active=True, device_connected=False, microphone_active=True)),
            {'event_type': 'guardian_command_result', 'command_id': 'command-one', 'action': 'REQUEST_STATUS', 'outcome': 'status', 'session_active': True, 'device_connected': False})
        with self.assertRaises(ValueError):
            make_command('CALL_ELDERLY', 'session-one', 'guardian_001', 'command-two')

    def test_guardian_env_must_be_private(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'guardian.env'
            path.write_text('GUARDIAN_TOKEN=private-token\nGUARDIAN_ID=guardian_001\n')
            secure_private_file(path)
            self.assertEqual(load_guardian_env(path)['GUARDIAN_TOKEN'], 'private-token')
            if os.name == 'nt':
                import subprocess
                subprocess.run(['icacls', str(path), '/grant', '*S-1-5-32-545:(R)'], check=True,
                               capture_output=True, text=True)
            else:
                path.chmod(0o644)
            with self.assertRaises(PermissionError):
                load_guardian_env(path)

    def test_bridge_origin_blocks_cleartext_remote_hosts_and_redirect_paths(self):
        self.assertEqual(bridge_origin('http://127.0.0.1:8000'), 'http://127.0.0.1:8000')
        self.assertEqual(bridge_origin('https://bridge.example:8443'), 'https://bridge.example:8443')
        for value in ('http://bridge.example:8000', 'https://user:pass@bridge.example', 'https://bridge.example/path'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bridge_origin(value)

    def test_cli_uses_only_one_active_session_and_refuses_ambiguous_state(self):
        self.assertEqual(choose_session_id({'sessions': [{'session_id': 'only', 'status': 'active'}]}), 'only')
        with self.assertRaises(ValueError):
            choose_session_id({'sessions': []})
        with self.assertRaises(ValueError):
            choose_session_id({'sessions': [{'session_id': 'one'}, {'session_id': 'two'}]})


if __name__ == '__main__':
    unittest.main()
