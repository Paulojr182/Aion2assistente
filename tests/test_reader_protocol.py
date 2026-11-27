import json,unittest
from aion.reader_protocol import parse_request


class ProtocolTests(unittest.TestCase):
    def data(self,**fields):return json.dumps({'id':'a'*32,'task':'status',**fields}).encode()
    def test_fixed_status_request(self):self.assertEqual(parse_request(self.data())['task'],'status')
    def test_shell_command_rejected(self):
        with self.assertRaises(ValueError):parse_request(self.data(task='powershell'))
    def test_memory_address_not_accepted(self):
        with self.assertRaises(ValueError):parse_request(self.data(address=12345))
    def test_file_path_not_accepted(self):
        with self.assertRaises(ValueError):parse_request(self.data(path='anything'))
    def test_oversized_request_rejected(self):
        with self.assertRaises(ValueError):parse_request(b' '*1025)
    def test_missing_id_rejected(self):
        with self.assertRaises(ValueError):parse_request(b'{"task":"status"}')
    def test_arbitrary_expression_rejected(self):
        with self.assertRaises(ValueError):parse_request(self.data(task='eval(1)'))
