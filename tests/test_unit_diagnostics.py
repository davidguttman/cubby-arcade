import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
import shutil
import sys
import subprocess

from runtime.native.rg353v.diagnostics import Diagnostics
from rocknix.server import State, make_server

ROOT = Path(__file__).resolve().parents[1]


class LogTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data = Path(temp.name)
        self.path = self.data / 'diagnostics.json'
        self.now = 100000

    def log(self):
        return Diagnostics(self.data, 'rg353v', '0.78.0', clock=lambda: self.now, background=False)

    def test_no_opt_in_no_records_and_no_traffic(self):
        d = self.log()
        d.record('js-error')
        d.tick()
        self.assertEqual(d.status(), {'enabled': False})
        self.assertFalse(list(self.data.iterdir()))
        self.assertIsNone(d.snapshot())

    @patch('socket.create_connection', side_effect=AssertionError('recorder tried to connect'))
    def test_local_ring_has_no_network_or_persistent_secrets(self, connect):
        d = self.log()
        d.set_enabled(True)
        token = d.session
        for _ in range(80):
            self.now += 1
            d.record('ui-delay')
        d.tick()
        self.now += 3600
        d.tick()
        d = self.log()
        self.assertEqual(d.status(), {'enabled': True})
        self.assertNotEqual(d.session, token)
        self.assertEqual(json.loads(self.path.read_text()).keys(), {'enabled', 'events'})
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        d.tick()
        snapshot = d.snapshot()
        self.assertEqual(snapshot.keys(), {'version', 'model', 'events'})
        self.assertEqual(len(snapshot['events']), 64)
        self.assertEqual(snapshot['events'][-1][1], 'startup')
        self.assertEqual(snapshot['events'][-2][1], 'ui-delay')
        snapshot['events'][-1][1] = 'changed'
        self.assertEqual(d.snapshot()['events'][-1][1], 'startup')
        d.set_enabled(False)
        self.now += 400
        d.tick()
        self.assertFalse(list(self.data.iterdir()))
        self.assertIsNone(d.snapshot())
        self.assertFalse(self.log().status()['enabled'])
        d.set_enabled(True)
        self.assertEqual([e[1] for e in d.snapshot()['events']], ['enabled'])
        connect.assert_not_called()

    def test_migrate_old_opt_in_and_remove_credential_before_next_worker_tick(self):
        old = [self.now - 30, 'audio-stall', 'spell-castle', 120]
        self.path.write_text(json.dumps({'code': 'A' * 20, 'events': [
            [self.now - 86400, 'enabled', 'boot', 120], old]}))
        self.path.with_suffix('.tmp').write_text('{"code":"interrupted"')
        d = self.log()
        self.assertEqual(d.status(), {'enabled': True})
        self.assertFalse(self.path.with_suffix('.tmp').exists())
        self.assertEqual([row[1] for row in d.snapshot()['events']], ['audio-stall', 'startup'])
        # 0.76 and 0.77 require a code to opt in on boot, even on rollback.
        self.assertEqual(json.loads(self.path.read_text()), {'enabled': True, 'events': d.snapshot()['events']})
        self.assertEqual(self.log().snapshot()['events'][0], old)

    def test_missing_pulse_recovery_and_expiry(self):
        d = self.log()
        d.set_enabled(True)
        d.page('spell-castle')
        d.record('pulse')
        self.now += 20
        d.tick()
        d.record('pulse')
        self.now += 16
        d.record('pulse')
        d.tick()
        self.assertEqual([e[1] for e in d.snapshot()['events']], ['enabled', 'no-pulse', 'pulse-returned'])
        d.page('adult')
        self.now += 90000
        d.record('pad-lost')
        self.assertEqual([e[1] for e in d.snapshot()['events']], ['pad-lost'])
        d.tick()
        self.assertEqual(json.loads(self.path.read_text())['events'], d.snapshot()['events'])

    def test_do_not_revive_after_opt_out_io_error(self):
        d = self.log()
        d.set_enabled(True)
        d.tick()
        with patch.object(Path, 'unlink', side_effect=OSError('Read-only')):
            d.set_enabled(False)
        self.assertEqual(d.status(), {'enabled': False, 'clearFailed': True})
        self.now += 3600
        d.tick()
        self.assertIsNone(d.snapshot())
        d.set_enabled(False)
        self.assertEqual(d.status(), {'enabled': False})
        self.assertFalse(self.log().status()['enabled'])

    def test_malformed_opt_in_or_corrupt_history_stays_off(self):
        for bad in [
            {'enabled': 1, 'events': []}, {'enabled': False, 'events': []},
            {'code': 'A', 'events': []}, {'code': 'A' * 20, 'events': [], 'enabled': True},
            {'enabled': True, 'events': [[self.now, 'sensitive', 'game', None]]},
            {'code': 'A' * 20, 'events': [[self.now, 'audio-stall', 'player name', None]]},
        ]:
            with self.subTest(bad=bad):
                self.path.write_text(json.dumps(bad))
                d = self.log()
                self.assertEqual(d.status(), {'enabled': False})
                self.assertIsNone(d.snapshot())

    def test_unrecognized_data_cannot_leave_the_recorder(self):
        d = self.log()
        d.set_enabled(True)
        d.page('player name')
        d.record('audio-stall')
        self.assertIsNone(d.snapshot())


class Routes(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = State(ROOT, Path(temp.name))
        self.state.diagnostics.background = False
        self.httpd = make_server(self.state, port=0)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.origin = 'http://127.0.0.1:' + str(self.httpd.server_address[1])

    def request(self, path, body=None, page='/adult/diagnostics', token=None, dest=None):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        try:
            conn.request('POST' if body is not None else 'GET', path, json.dumps(body) if body is not None else None,
                         {'Origin': self.origin, 'Referer': self.origin + page, 'Content-Type':'application/json',
                          'X-Cubby-Session': token or self.state.diagnostic_token or self.state.adult_token,
                          **({'Sec-Fetch-Dest': dest} if dest else {})})
            reply = conn.getresponse()
            self.headers = reply.headers
            return reply.status, reply.read()
        finally:
            conn.close()

    def test_consent_and_probe_are_separate(self):
        path, start = '/api/diagnostics', {'action':'enable'}
        script = '/runtime/core/preferences.js'
        self.assertNotIn(b'CubbyDiagnosticSession', self.request(script)[1])
        self.assertEqual(self.request(path, start)[0], 403)
        self.assertEqual(self.request('/adult/diagnostics', dest='empty')[0], 403)
        status, html = self.request('/adult/diagnostics', dest='document')
        self.assertEqual(status, 200)
        self.assertIn(self.state.diagnostic_token.encode(), html)
        self.assertIn("connect-src 'self' https://bouncebyte.dev", self.headers['Content-Security-Policy'])
        self.assertIn(b'/adult/diagnostic-words.js', html)
        self.assertEqual(self.request('/adult/diagnostic-words.js')[0], 200)
        self.assertEqual(self.request('/adult/diagnostic-link.js')[0], 200)
        self.assertEqual(self.request(path, {'action': 'snapshot'})[0], 400)
        self.assertEqual(self.request(path, start, token=self.state.adult_token)[0], 403)
        self.assertEqual(self.request('/adult/diagnostics.js')[0], 200)
        self.assertEqual(self.request(path, start, '/games/test/index.html')[0], 403)
        self.assertEqual(self.request(path, start, token=self.state.token)[0], 403)
        self.assertEqual(self.request(path, start, '/adult/network')[0], 403)
        status, result = self.request(path, start)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(result), {'enabled': True})
        previous = self.state.diagnostic_token
        for page in [script, '/']:
            body = self.request(page)[1]
            self.assertIn(b'CubbyDiagnosticSession', body)
            self.assertNotIn(previous.encode(), body)
            self.assertNotIn(self.state.adult_token.encode(), body)
        token = self.state.diagnostics.session
        self.assertEqual(self.request(path, {'action':'status'}, token=token)[0], 403)
        event = '/api/diagnostic-event'
        for invalid in [{'event':'player name'}, {'event':'js-error','details':'ssid'}, {'event':'startup'}]:
            self.assertEqual(self.request(event, invalid, '/', token)[0], 400)
        self.assertEqual(self.request(event, {'event':'js-error'}, '/', self.state.token)[0], 403)
        self.assertEqual(self.request(event, {'event':'audio-stall'}, '/games/game/index.html', token)[0], 200)
        fetch = {'action': 'snapshot'}
        self.assertEqual(self.request(path, fetch, token=previous)[0], 403)
        self.request('/adult/diagnostics')
        for stale in (previous, self.state.adult_token, self.state.token, token):
            self.assertEqual(self.request(path, fetch, token=stale)[0], 403)
        for ref in ('/', '/games/game/index.html', '/adult/network'):
            self.assertEqual(self.request(path, fetch, ref)[0], 403)
        self.assertEqual(self.request(path, dict(fetch, extra=1))[0], 400)
        status, body = self.request(path, fetch)
        self.assertEqual(status, 200)
        self.assertEqual(self.headers['Cache-Control'], 'no-store')
        self.assertEqual(json.loads(body), self.state.diagnostics.snapshot())
        self.assertEqual(json.loads(body)['events'][-1][1], 'audio-stall')
        self.assertEqual(self.request(path, {'action':'disable'})[0], 200)
        self.assertEqual(self.request(path, fetch)[0], 400)
        self.request('/adult/updates')
        self.assertNotIn('bouncebyte', self.headers['Content-Security-Policy'])
        self.assertIn("default-src 'self'; img-src 'self' data:; font-src 'self' data:;", self.headers['Content-Security-Policy'])
        self.assertEqual(self.request(path, start)[0], 403)
        self.assertNotIn(b'CubbyDiagnosticSession', self.request(script)[1])
        self.assertEqual(self.request(event, {'event':'js-error'}, '/', token)[0], 403)

    def test_current_and_legacy_updates_carry_host_and_probe_not_collector(self):
        from rocknix.update_release import app_entries, platform_entries
        for entries in [app_entries, platform_entries]:
            files = dict(entries(ROOT))
            for name in ['diagnostic_schema.py', 'diagnostics.py']:
                self.assertIn('runtime/native/rg353v/' + name, files)
            for name in ['diagnostic-words.js', 'diagnostic-link.js', 'diagnostic-probe.js', 'diagnostics.html', 'diagnostics.js', 'diagnostics.css']:
                self.assertIn('rocknix/adult/' + name, files)
            self.assertNotIn('diagnostics/receiver.py', files)
            self.assertNotIn('diagnostics/read.py', files)
            self.assertIn('runtime/core/link.js', files)
            for name, source in files.items():
                if name.endswith(('.py', '.js', '.html')):
                    self.assertNotIn(b'cubby-diagnostics.spa.sh', source.read_bytes(), name)

            # An import from the checkout would hide absent legacy dependencies.
            with tempfile.TemporaryDirectory() as root:
                for name, source in files.items():
                    if not name.endswith('.py') and name != 'hosting/catalog.yaml':
                        continue
                    path = Path(root) / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, path)
                subprocess.run([sys.executable, '-I', '-c',
                                "import sys;sys.path.insert(0,'.');from rocknix.server import State;"
                                "s=State('.', 'data');assert not s.diagnostics.session"],
                               cwd=root, check=True, timeout=10)
