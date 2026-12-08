"""A Cubby's name, set by a grown-up from a paired phone, and its serial, shown where a grown-up looks."""
import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from rocknix.server import State, device_name, make_server

ROOT = Path(__file__).resolve().parents[1]


class DeviceNameTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        logger = patch('rocknix.server.Handler.log_message')
        logger.start()
        self.addCleanup(logger.stop)
        self.data = Path(temporary.name)
        self.state = State(ROOT, self.data)
        self.httpd = make_server(self.state, port=0)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.origin = 'http://127.0.0.1:' + str(self.httpd.server_address[1])

    def request(self, method, path, body=None, token=None):
        connection = http.client.HTTPConnection(*self.httpd.server_address, timeout=10)
        headers = {'Origin': self.origin, 'Referer': self.origin + '/', 'Content-Type': 'application/json',
                   'X-Cubby-Session': self.state.token if token is None else token}
        try:
            connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()

    def page(self):
        status, body = self.request('GET', '/adult/updates')
        self.assertEqual(status, 200)
        return body.decode()

    def test_a_name_is_one_short_line(self):
        self.assertEqual(device_name("  Fox's \t Buddy \n"), "Fox's Buddy")
        self.assertEqual(device_name(''), '')
        for bad in (None, 7, 'x' * 41, 'a\x00b', 'a\x7fb'):
            with self.assertRaises(ValueError):
                device_name(bad)

    def test_the_hub_sets_the_name_and_the_updates_page_shows_it_with_the_serial(self):
        self.assertIn('<p id="unit" class="note"></p>', self.page())  # nothing known: an empty line the page hides
        (self.data / 'device-identity.json').write_text(json.dumps({'serial': 'CB-0123456789AB', 'hostname': 'cubby-0123456789ab'}))
        self.assertIn('<p id="unit" class="note">CB-0123456789AB</p>', self.page())
        status, body = self.request('POST', '/api/device-name', {'name': '  <Fox> & Lex  '})
        self.assertEqual((status, json.loads(body)), (200, {'name': '<Fox> & Lex'}))
        self.assertEqual(json.loads((self.data / 'device-name.json').read_text()), {'name': '<Fox> & Lex'})
        self.assertIn('<p id="unit" class="note">&lt;Fox&gt; &amp; Lex · CB-0123456789AB</p>', self.page())
        # No name again: the file goes, the serial stays.
        self.assertEqual(self.request('POST', '/api/device-name', {'name': ''})[0], 200)
        self.assertFalse((self.data / 'device-name.json').exists())
        self.assertIn('<p id="unit" class="note">CB-0123456789AB</p>', self.page())

    def test_only_the_hub_may_name_it_and_only_with_a_name(self):
        for body in ({'name': 'x' * 41}, {'name': 3}, {}, {'name': 'ok', 'more': 1}, ['ok']):
            self.assertEqual(self.request('POST', '/api/device-name', body)[0], 400, body)
        self.assertEqual(self.request('POST', '/api/device-name', {'name': 'ok'}, token='wrong')[0], 403)
        self.assertEqual(self.request('POST', '/api/device-name', {'name': 'ok'}, token=self.state.adult_token)[0], 403)
        self.assertFalse((self.data / 'device-name.json').exists())

    def test_a_copied_serial_that_is_not_one_is_not_shown(self):
        (self.data / 'device-identity.json').write_text(json.dumps({'serial': '<b>CB-1</b>', 'hostname': 'x'}))
        self.assertIn('<p id="unit" class="note"></p>', self.page())


if __name__ == '__main__':
    unittest.main()
