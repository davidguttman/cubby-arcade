from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace
import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]


def health(pid, ready=True):
    return json.dumps({'ready': ready, 'pid': pid}).encode()


def trickle(handler):
    try:
        for _ in range(40):
            handler.wfile.write(b' ')
            time.sleep(.05)
        handler.wfile.write(health(handler.server_pid))
    except OSError:
        pass  # The checker closed the connection before the body was complete.


class ReadinessTests(unittest.TestCase):
    def scenario(self, explicit='', sockets=(), regular=False, broken_logs=False, http=None, dead=False):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            runtime, state = root/'runtime', root/'state'
            runtime.mkdir(); state.mkdir()
            if broken_logs:
                (state/'session.log').mkdir()
                (state/'session.previous.log').mkdir()
            else:
                (state/'session.log').write_text('previous session event\n')
            if regular: (runtime/'wayland-0').touch()
            bindir = root/'bin'; bindir.mkdir()
            (bindir/'python3').write_text(
                '#!/bin/sh\nif [ "$1" = -m ]; then exec "$SERVER" 10; fi\n'
                'echo "$$" >> "$HOME/checker.pids"\nexec "$CHECKER" "$@"\n')
            (bindir/'cog').write_text('#!/bin/sh\nprintf "%s" "$WAYLAND_DISPLAY" > "$RESULT"\n')
            for item in bindir.iterdir(): item.chmod(0o755)
            script = (ROOT/'rocknix/session.sh').read_text().replace('/opt/cubby', str(root)).replace('/run/host-runtime', str(runtime)).replace('/var/lib/handheld', str(state))
            # Execute the real control flow, shortening only the retry window.
            script = script.replace('n<300', 'n<30').replace('sleep .1', 'sleep .01')
            if http:
                http.state = state
                started = ('server_pid=$!\n'
                           'echo "$server_pid" > "$HOME/server.pid"\n'
                           'echo "$$" > "$HOME/launcher.pid"')
                if dead:
                    started += '\nwait "$server_pid" || true'
                script = script.replace('server_pid=$!', started).replace('8080', str(http.server_port))
                script = script.replace('signal.alarm(30)', f'signal.alarm({http.deadline})')
            path = root/'session.sh'; path.write_text(script)
            holders = []
            def provide():
                for name, delay in sockets:
                    time.sleep(delay)
                    sock=socket.socket(socket.AF_UNIX)
                    sock.bind(str(runtime/name)); holders.append(sock)
            thread = threading.Thread(target=provide)
            thread.start()
            env = {**os.environ, 'PATH': str(bindir)+':'+os.environ['PATH'], 'RESULT': str(root/'result')}
            env['SERVER'] = '/bin/false' if dead else '/bin/sleep'
            env['CHECKER'] = sys.executable if http else '/bin/true'
            if http:
                # A proxy would see an absolute URL instead of just /health.
                env.update(http_proxy=f'http://127.0.0.1:{http.server_port}', no_proxy='', NO_PROXY='')
            env.pop('WAYLAND_DISPLAY', None)
            if explicit: env['WAYLAND_DISPLAY'] = str(runtime/explicit[1:]) if explicit.startswith('/') else explicit
            try:
                result = subprocess.run(['bash', str(path)], env=env, capture_output=True, text=True, timeout=3)
                thread.join()
                selected = (root/'result').read_text() if (root/'result').exists() else None
                logs = (state/'session.log').read_text() if (state/'session.log').is_file() else ''
                if not broken_logs:
                    self.assertEqual((state/'session.previous.log').read_text(), 'previous session event\n')
                if http:
                    self.checker_pids = [int(pid) for pid in (state/'checker.pids').read_text().splitlines()]
                    # A live or unreaped child is still visible to signal 0.
                    for pid in [int((state/'server.pid').read_text()), *self.checker_pids]:
                        with self.assertRaises(ProcessLookupError, msg=f'child {pid} still present'):
                            os.kill(pid, 0)
                return result, selected, logs
            finally:
                thread.join()
                for sock in holders: sock.close()

    def http_session(self, make_replies, *, dead=False, deadline=30):
        """Build replies after the launcher has started its server and recorded its PID."""
        paths = self.paths = []
        replies = self.replies = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args): pass

            def do_GET(self):
                self.server_pid = int((self.server.state/'server.pid').read_text())
                if not paths:
                    replies.extend(make_replies(self.server_pid))
                paths.append(self.path)
                status, body, *length = replies[min(len(paths), len(replies)) - 1]
                if status is None:
                    return  # Connection dropped before the response.
                self.send_response(status)
                if status == 302:
                    self.send_header('Location', '/redirected')
                if not callable(body):
                    self.send_header('Content-Length', str(length[0] if length else len(body)))
                self.end_headers()
                if callable(body):
                    body(self)
                else:
                    self.wfile.write(body)

        with HTTPServer(('127.0.0.1', 0), Handler) as http:
            http.deadline = deadline
            thread = threading.Thread(target=http.serve_forever, args=(.01,))
            thread.start()
            try:
                return self.scenario(sockets=[('wayland-0', 0)], http=http, dead=dead)
            finally:
                http.shutdown()
                thread.join()

    def test_health_reports_the_serving_process(self):
        from rocknix.server import make_server
        with make_server(SimpleNamespace(lock=threading.Lock()), port=0) as server:
            conn = HTTPConnection(*server.server_address, timeout=1)
            try:
                conn.request('GET', '/health')
                server.handle_request()
                with conn.getresponse() as response:
                    self.assertEqual(response.status, 200)
                    body = json.load(response)
                    self.assertIs(body['ready'], True)
                    self.assertIs(type(body.get('pid')), int, body)
                    self.assertEqual(body['pid'], os.getpid())
            finally:
                conn.close()

    def test_immediate_health_needs_only_one_request(self):
        result, display, logs = self.http_session(lambda pid: [(200, health(pid))])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(display, 'wayland-0')
        self.assertEqual(len(self.checker_pids), 1)
        self.assertEqual(self.paths, ['/health'])
        self.assertIn('HTTP ready', logs)

    def test_retries_quickly_until_direct_200_with_boolean_ready(self):
        def replies(pid):
            ready = health(pid)
            return [(200, health(pid, False)), (200, health(pid, 1)), (200, b'[]'),
                    (200, b'{'), (302, ready), (503, ready), (201, ready), (None, None),
                    (200, ready.ljust(1024) + b'x'), (200, ready, len(ready) + 1), (200, ready)]

        result, display, _ = self.http_session(replies)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(display, 'wayland-0')
        self.assertEqual(self.paths, ['/health'] * len(self.replies))
        self.assertEqual(len(self.checker_pids), 1)

    def test_rejects_old_listener_until_exact_integer_server_pid(self):
        def replies(pid):
            return [(200, b'{"ready": true}'), (200, health(os.getpid())),
                    (200, health(str(pid))), (200, health(float(pid))), (200, health(pid))]

        result, display, _ = self.http_session(replies)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(display, 'wayland-0')
        self.assertEqual(self.paths, ['/health'] * len(self.replies))
        self.assertEqual(len(self.checker_pids), 1)

    def test_term_to_launcher_interrupts_probe_and_reaps_children(self):
        def terminate(handler):
            launcher = int((handler.server.state/'launcher.pid').read_text())
            self.signalled = time.monotonic()
            os.kill(launcher, signal.SIGTERM)
            trickle(handler)

        result, display, logs = self.http_session(lambda _: [(200, terminate)])
        self.assertLess(time.monotonic() - self.signalled, 1)
        self.assertEqual(result.returncode, 143, result.stderr)
        self.assertIn('exit status=143', logs)
        self.assertIsNone(display)
        self.assertNotIn('HTTP ready', logs)
        self.assertEqual(self.paths, ['/health'])
        self.assertEqual(len(self.checker_pids), 1)

    def test_dead_server_rejects_other_listener_before_and_during_health(self):
        def die_during_request(handler):
            pid = handler.server_pid
            os.kill(pid, signal.SIGTERM)
            # Only reply once the launcher has reaped its child.
            for _ in range(100):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(.005)
            handler.wfile.write(health(pid))

        for dead in (True, False):
            with self.subTest(dead_before_probe=dead):
                def replies(pid):
                    return [(200, health(pid) if dead else die_during_request), (200, health(pid))]

                result, display, logs = self.http_session(replies, dead=dead)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn('server exited before HTTP readiness', result.stderr)
                self.assertIn('exit status=1', logs)
                self.assertIsNone(display)
                self.assertNotIn('HTTP ready', logs)
                self.assertEqual(self.paths, [] if dead else ['/health'])

    def test_trickling_response_cannot_extend_deadline(self):
        result, display, logs = self.http_session(lambda _: [(200, trickle)], deadline=1)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIsNone(display)
        self.assertNotIn('HTTP ready', logs)
        self.assertIn('exit status=1', logs)
        self.assertIn('HTTP readiness timed out', result.stderr)

    def test_delayed_auto_and_log(self):
        result, display, logs = self.scenario(sockets=[('wayland-1', .05)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(display, 'wayland-1')
        self.assertIn('HTTP ready', logs)
        self.assertIn('exit status=0', logs)

    def test_explicit_delayed_does_not_choose_other_socket(self):
        result, display, _ = self.scenario('wayland-2', [('wayland-1',0),('wayland-2',.05)])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(display, 'wayland-2')

    def test_missing_explicit_and_stale_file_timeout(self):
        for explicit, sockets, regular in [('',[],False),('',[],True),('wayland-2',[('wayland-1',0)],False)]:
            result, display, logs = self.scenario(explicit,sockets,regular)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIsNone(display)
            self.assertIn('readiness timed out', logs)
            self.assertIn('exit status=1', logs)

    def test_absolute_display_and_log_failure(self):
        result, display, _ = self.scenario('/wayland-2',[('wayland-2',.05)],broken_logs=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(display.endswith('/runtime/wayland-2'))

    def test_regular_file_ignored_for_delayed_auto_socket(self):
        result, display, _ = self.scenario(sockets=[('wayland-1',.05)],regular=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(display,'wayland-1')

    def test_trial_budget_covers_startup_phases(self):
        from rocknix import updates
        self.assertGreaterEqual(updates.TRIAL_STARTUP_TIMEOUT, 30+30+10+30)


if __name__=='__main__': unittest.main()
