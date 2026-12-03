import json
from pathlib import Path
import queue
import tempfile
import unittest

from collector.login import BrowserWorker


class FakeResponse:
    status = 200
    url = 'https://www.autodl.com/api/v1/machine/search'

    def json(self):
        return {
            'code': 'Success',
            'token': 'credential-must-not-be-recorded',
            'data': {'list': [{
                'machine_id': 'one',
                'gpu_idle_num': 2,
                'private_value': 'credential-must-not-be-recorded',
                'machine_base_info': {'gpu_type': 'RTX 4090'},
            }]},
        }


class LoginDiagnosticsTests(unittest.TestCase):
    def test_response_diagnostics_exclude_values_and_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = BrowserWorker(Path(directory), queue.Queue(), queue.Queue())
            worker.observe('autodl', FakeResponse())
            text = (Path(directory) / 'autodl-observation.json').read_text(encoding='utf-8')
            value = json.loads(text)
            self.assertTrue(value['success'])
            self.assertEqual(value['row_count'], 1)
            self.assertIn('gpu_idle_num', value['row_keys'])
            self.assertNotIn('credential-must-not-be-recorded', text)
            self.assertNotIn('RTX 4090', text)

    def test_other_hosts_cannot_create_inventory_diagnostics(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = BrowserWorker(Path(directory), queue.Queue(), queue.Queue())
            response = FakeResponse()
            response.url = 'https://example.com/api/v1/machine/search'
            worker.observe('autodl', response)
            self.assertFalse(list(Path(directory).iterdir()))


if __name__ == '__main__':
    unittest.main()
