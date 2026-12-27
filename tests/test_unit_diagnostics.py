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
        self.sent = []
        self.now = 100000

    def log(self):
        return Diagnostics(self.data, 'rg353v', '0.76.0', send=lambda *args: self.sent.append(args),
                           clock=lambda: self.now, background=False)

    def test_no_opt_in_no_records_and_no_traffic(self):
        d = self.log()
        d.record('js-error')
        d.tick()
        self.assertEqual(d.status(), {'enabled': False})
        self.assertFalse(list(self.data.iterdir()))
        self.assertFalse(self.sent)

    def test_persistent_bounded_retry_and_revoke(self):
        d = self.log()
        d.set_enabled(True)
        code = d.status()['code']
        self.assertRegex(code, '^[A-Z2-7]{20}$')
        for i in range(80):
            self.now += 1
            d.record('ui-delay')
        d.send = lambda *_: (_ for _ in ()).throw(OSError('offline'))
        d.tick()
        self.assertEqual(d.status()['delivery'], 'retry')
        d = self.log()
        self.assertEqual(d.status()['code'], code)
        d.tick()
        key, snapshot = self.sent[-1]
        self.assertEqual(key, code)
        self.assertEqual(len(snapshot['events']), 64)
        self.assertEqual(snapshot['events'][-1][1], 'startup')
        self.assertEqual(snapshot['events'][-2][1], 'ui-delay')
        d.set_enabled(False)
        self.now += 400
        d.tick()
        self.assertFalse(list(self.data.iterdir()))
        self.assertEqual(len(self.sent), 1)
        self.assertFalse(self.log().status()['enabled'])
        d.set_enabled(True)
        self.assertNotEqual(code, d.status()['code'])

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
        self.assertEqual([e[1] for e in self.sent[-1][1]['events']][-2:], ['no-pulse','pulse-returned'])
        self.assertNotIn('pulse', [e[1] for e in self.sent[-1][1]['events']])
        d.page('adult')
        self.now += 90000
        d.record('enabled')
        d.tick()
        self.assertEqual(len(self.sent[-1][1]['events']), 1)

    def test_do_not_send_unchanged_ring_or_revive_after_opt_out_io_error(self):
        d = self.log()
        d.set_enabled(True)
        d.tick()
        self.now += 60
        d.tick()
        self.assertEqual(len(self.sent), 1)
        with patch.object(Path, 'unlink', side_effect=OSError('Read-only')):
            d.set_enabled(False)
        self.assertEqual(d.status(), {'enabled': False, 'clearFailed': True})
        self.now += 3600
        d.tick()
        self.assertEqual(len(self.sent), 1)
        d.set_enabled(False)
        self.assertEqual(d.status(), {'enabled': False})
        self.assertFalse(self.log().status()['enabled'])

    def test_corrupt_file_never_becomes_a_post(self):
        d = self.log()
        d.set_enabled(True)
        d.tick()
        path, = self.data.iterdir()
        path.write_text(path.read_text().replace('enabled', 'sensitive'))
        broken = self.log()
        self.assertFalse(broken.status()['enabled'])
        broken.tick()
        self.assertEqual(len(self.sent), 1)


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

    def request(self, path, body=None, page='/adult/diagnostics', token=None):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        try:
            conn.request('POST' if body is not None else 'GET', path, json.dumps(body) if body is not None else None,
                         {'Origin': self.origin, 'Referer': self.origin + page, 'Content-Type':'application/json',
                          'X-Cubby-Session': token or self.state.adult_token})
            reply = conn.getresponse()
            return reply.status, reply.read()
        finally:
            conn.close()

    def test_consent_and_probe_are_separate(self):
        path, start = '/api/diagnostics', {'action':'enable'}
        script = '/runtime/core/preferences.js'
        self.assertNotIn(b'CubbyDiagnosticSession', self.request(script)[1])
        self.assertEqual(self.request('/adult/diagnostics')[0], 200)
        self.assertEqual(self.request('/adult/diagnostics.js')[0], 200)
        self.assertEqual(self.request(path, start, '/games/test/index.html')[0], 403)
        self.assertEqual(self.request(path, start, token=self.state.token)[0], 403)
        self.assertEqual(self.request(path, start, '/adult/network')[0], 403)
        status, result = self.request(path, start)
        self.assertEqual(status, 200)
        code = json.loads(result)['code'].encode()
        for page in [script, '/']:
            body = self.request(page)[1]
            self.assertIn(b'CubbyDiagnosticSession', body)
            self.assertNotIn(code, body)
            self.assertNotIn(self.state.adult_token.encode(), body)
        token = self.state.diagnostics.session
        self.assertEqual(self.request(path, {'action':'status'}, token=token)[0], 403)
        event = '/api/diagnostic-event'
        for invalid in [{'event':'player name'}, {'event':'js-error','details':'ssid'}, {'event':'startup'}]:
            self.assertEqual(self.request(event, invalid, '/', token)[0], 400)
        self.assertEqual(self.request(event, {'event':'js-error'}, '/', self.state.token)[0], 403)
        self.assertEqual(self.request(event, {'event':'audio-stall'}, '/games/game/index.html', token)[0], 200)
        self.assertEqual(self.request(path, {'action':'disable'})[0], 200)
        self.assertNotIn(b'CubbyDiagnosticSession', self.request(script)[1])
        self.assertEqual(self.request(event, {'event':'js-error'}, '/', token)[0], 403)

    def test_current_and_legacy_updates_carry_host_and_probe_not_collector(self):
        from rocknix.update_release import app_entries, platform_entries
        for entries in [app_entries, platform_entries]:
            files = dict(entries(ROOT))
            for name in ['diagnostic_schema.py', 'diagnostics.py']:
                self.assertIn('runtime/native/rg353v/' + name, files)
            for name in ['diagnostic-probe.js', 'diagnostics.html', 'diagnostics.js', 'diagnostics.css']:
                self.assertIn('rocknix/adult/' + name, files)
            self.assertNotIn('diagnostics/receiver.py', files)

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
