import tempfile
import unittest
from pathlib import Path

from backend.bridge.private_files import is_private_file
from backend.bridge.provision import write_private


class ProvisionTests(unittest.TestCase):
    def test_provisioned_credentials_are_private_and_never_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'guardian.env'
            values = {'GUARDIAN_TOKEN': 'test-token', 'GUARDIAN_ID': 'guardian_001'}

            write_private(path, values)

            self.assertTrue(is_private_file(path))
            self.assertEqual(path.read_text(), 'GUARDIAN_TOKEN=test-token\nGUARDIAN_ID=guardian_001\n')
            with self.assertRaises(FileExistsError):
                write_private(path, {'GUARDIAN_TOKEN': 'replacement'})


if __name__ == '__main__':
    unittest.main()
