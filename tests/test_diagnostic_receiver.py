"""The private snapshot receiver, on loopback with generated fixture keys."""
import contextlib
import http.client
import io
import json
import threading
import unittest
from unittest.mock import patch

from diagnostics import receiver

CODE = 'A' * 20
OTHER = '7' * 20
SNAPSHOT = {'model': 'rg353v', 'version': '0.75.0', 'events': [[1737829984, 'audio-stall', 'spell-castle', 136]]}


class ReceiverTests(unittest.TestCase):
    def setUp(self):
        self.now = 1000
        self.server = receiver.Receiver(('127.0.0.1', 0), clock=lambda: self.now)
        self.addCleanup(self.server.server_close)
        threading.Thread(target=self.server.serve_forever, args=(.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def request(self, method, data=None, code=CODE, *, path='/v1/snapshot', headers=None):
        client = http.client.HTTPConnection(*self.server.server_address, timeout=3)
        try:
            fields = {'Content-Type': 'application/json'}
            if code is not None:
                fields['Authorization'] = 'Bearer ' + code
            fields.update(headers or {})
            body = data if isinstance(data, bytes) or data is None else json.dumps(data)
            client.request(method, path, body=body, headers=fields)
            response = client.getresponse()
            self.assertIn('no-store', response.getheader('Cache-Control', ''))
            data = response.read()
            if data:
                self.assertEqual(response.getheader('Content-Type'), 'application/json')
            return response.status, json.loads(data) if data else None
        finally:
            client.close()

    def test_only_the_newest_snapshot_per_capability_and_no_listing(self):
        self.assertEqual(self.request('GET', path='/health', code=None)[0], 200)
        self.assertEqual(self.request('GET', path='/v1/')[0], 404)
        self.assertEqual(self.request('POST', SNAPSHOT), (204, None))
        self.assertEqual(self.request('GET', code=OTHER), (404, None))
        self.assertEqual(self.request('GET'), (200, SNAPSHOT))
        next_snapshot = dict(SNAPSHOT, model='rg34xxsp', version=None, events=[[0, 'ui-delay', 'hub', None]])
        self.assertEqual(self.request('POST', next_snapshot)[0], 204)
        self.assertEqual(self.request('GET'), (200, next_snapshot))
        self.assertNotIn(CODE, repr(self.server.snapshots))
        for code in (OTHER, CODE, CODE):
            self.assertEqual(self.request('DELETE', code=code), (204, None))
            self.assertEqual(self.request('GET')[0], 200 if code == OTHER else 404)

    def test_expiry_runs_even_without_another_request_and_reads_do_not_extend_it(self):
        self.request('POST', SNAPSHOT)
        self.now += 5
        self.request('POST', SNAPSHOT, code=OTHER)
        self.now += 86400 - 6
        self.assertEqual(self.request('GET')[0], 200)
        self.now += 1
        self.server.service_actions()
        self.assertEqual(len(self.server.snapshots), 1)
        self.assertEqual(self.request('GET')[0], 404)
        self.assertEqual(self.request('GET', code=OTHER)[0], 200)

    def test_credentials_are_mandatory_and_requests_are_never_logged(self):
        log = io.StringIO()
        with contextlib.redirect_stderr(log):
            for code in (None, '', CODE[:-1], CODE + 'A', '0' * 20, CODE.lower()):
                for method in ('GET', 'DELETE', 'POST'):
                    self.assertEqual(self.request(method, code=code)[0], 401)
            self.assertEqual(self.request('GET', path='/v1/snapshot?code=' + CODE)[0], 404)
            self.assertEqual(self.request('PATCH', path='/untrusted')[0], 501)
            self.assertEqual(self.request('POST', b'private text')[0], 400)
            self.assertEqual(self.request('POST', SNAPSHOT)[0], 204)
        self.assertEqual(log.getvalue(), '')

    def test_bad_uploads_do_not_replace_the_last_good_snapshot(self):
        self.request('POST', SNAPSHOT)
        for data in [dict(SNAPSHOT, name='Fox'), dict(SNAPSHOT, model='other'),
                     dict(SNAPSHOT, events=[[1, 'secret', 'hub', 100]]),
                     dict(SNAPSHOT, events=SNAPSHOT['events'] * 65),
                     b'{"model":"extra",' + json.dumps(SNAPSHOT).encode()[1:],
                     b'[]', b'[', b'[' * 4096 + b']' * 4096, b'\xff']:
            self.assertEqual(self.request('POST', data)[0], 400)
        self.assertEqual(self.request('POST', b' ' * 8193)[0], 413)
        self.assertEqual(self.request('POST', SNAPSHOT, headers={'Content-Type': 'text/plain'})[0], 415)
        self.assertEqual(self.request('POST', SNAPSHOT, headers={'Content-Encoding': 'gzip'})[0], 415)
        self.assertEqual(self.request('GET'), (200, SNAPSHOT))

    def test_capacity_does_not_evict_a_different_unit_or_prevent_updates(self):
        with patch.object(receiver, 'MAX_UNITS', 1):
            self.assertEqual(self.request('POST', SNAPSHOT)[0], 204)
            self.assertEqual(self.request('POST', SNAPSHOT, code=OTHER)[0], 503)
            self.assertEqual(self.request('POST', SNAPSHOT)[0], 204)
            self.now += 86400
            self.assertEqual(self.request('POST', SNAPSHOT, code=OTHER)[0], 204)
            self.assertEqual(self.request('GET')[0], 404)

    def test_excess_connections_are_closed_without_starting_another_worker(self):
        with self.server.slots:
            for _ in range(receiver.MAX_CONNECTIONS - 1):
                self.assertTrue(self.server.slots.acquire(blocking=False))
            try:
                with self.assertRaises((http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError)):
                    self.request('GET')
            finally:
                for _ in range(receiver.MAX_CONNECTIONS - 1):
                    self.server.slots.release()
        self.assertEqual(self.request('GET', path='/health')[0], 200)

    def test_request_rate_is_bounded_without_tracking_addresses(self):
        with patch.object(receiver, 'REQUESTS_PER_SECOND', 1):
            self.assertEqual(self.request('POST', SNAPSHOT)[0], 204)
            self.assertEqual(self.request('GET', code=OTHER)[0], 429)
            self.now += 1
            self.assertEqual(self.request('GET')[0], 200)
