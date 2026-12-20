"""Exercise the session and server together, without a chroot or a real browser."""
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from rocknix import server

ROOT = Path(__file__).resolve().parents[1]
SESSION = ('bash', 'rocknix/session.sh')
SP_SESSION = (*SESSION, 'Anbernic RG34XX-SP')


class ImportGateTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        self.state = root / 'state'
        self.state.mkdir()
        (self.state / 'session.log').write_text('before reset')
        self.network = root / 'run/cubby-network'
        self.network.mkdir(parents=True)
        self.socket = self.network / 'socket'
        self.ready = self.network / 'ready'
        self.bind(root / 'wayland-0')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            self.address = sock.getsockname()
        (root / 'cog').write_text('#!/bin/sh\necho "$WAYLAND_DISPLAY" > cog-started\n')
        (root / 'cog').chmod(0o755)
        (root / 'hosting').mkdir()
        (root / 'hosting/catalog.yaml').write_text('[]')
        (root / 'rocknix').mkdir()
        # Redirect both ends of the gate and the HTTP port; observe imports and
        # State construction separately so waiting only in the shell cannot pass.
        for name in ('session.sh', 'network.py', 'server.py'):
            source = (ROOT / 'rocknix' / name).read_text()
            source = source.replace('/opt/cubby', str(root)).replace('/run/host-runtime', str(root))
            source = source.replace('/var/lib/handheld', str(self.state)).replace('/run/cubby-network', str(self.network))
            source = source.replace('8080', str(self.address[1]))
            # Keep the timeout cases short without replacing the retry logic.
            source = source.replace('n<300', 'n<5').replace('n<50', 'n<10')
            source = source.replace('deadline = time.monotonic() + 5', 'deadline = time.monotonic() + 1')
            source = source.replace("if __name__ == '__main__':", """if __name__ == '__main__':
    Path('imports').write_text(f'{os.getpid()} {sys.flags.no_user_site}')
    start = threading.Thread.start
    def record_start(thread):
        Path('thread-started').touch()
        return start(thread)
    threading.Thread.start = record_start""")
            source = source.replace('self.device_profile = host_profile(model_path)',
                                    "Path('constructed').touch(); self.device_profile = host_profile(model_path)")
            (root / 'rocknix' / name).write_text(source)
        path = os.pathsep.join([str(root), str(Path(sys.executable).parent), os.environ['PATH']])
        self.env = dict(os.environ, PYTHONPATH=str(ROOT), PATH=path, WAYLAND_DISPLAY='wayland-0',
                        CUBBY_STATE=str(self.state), CUBBY_IMPORT_GATE='1')
        for key in ('PYTHONNOUSERSITE', 'CUBBY_TRIAL_ACTIVE', 'CUBBY_UPDATE_TRIAL',
                    'CUBBY_ENTRY_PROBE', 'CUBBY_NETWORK_SIMULATION'):
            self.env.pop(key, None)

    def bind(self, path):
        sock = socket.socket(socket.AF_UNIX)
        self.addCleanup(sock.close)
        sock.bind(str(path))

    def start(self, command=SESSION):
        self.process = subprocess.Popen(command, cwd=self.root, env=self.env,
                                        stderr=subprocess.PIPE, text=True, start_new_session=True)
        self.addCleanup(self.stop)
        for _ in range(300):
            path = self.root / 'imports'
            if path.exists() and path.read_text():
                self.pid, self.no_user_site = map(int, path.read_text().split())
                return
            if self.process.poll() is not None:
                self.fail(self.process.stderr.read())
            time.sleep(.01)
        self.fail('server imports did not overlap helper startup')

    def start_wrapper(self, *, bind_then_exit=False):
        # Run just the wrapper tail. Simulate the private mount with a symlink
        # and control the helper's socket and lifetime from the test.
        self.env.pop('CUBBY_IMPORT_GATE')
        self.network.rmdir()
        wrapper = (ROOT / 'rocknix/device/chroot-run.sh').read_text()
        wrapper = 'NETWORK_DIR=' + wrapper.split('NETWORK_DIR=', 1)[1]
        wrapper = wrapper.replace('/run/cubby-network.XXXXXX', '$ROOT/private.XXXXXX')
        wrapper = wrapper.replace('/usr/bin/python3 "$RELEASE/app/rocknix/network.py"', 'helper')
        wrapper = wrapper.replace('/opt/cubby/rocknix/session.sh', 'rocknix/session.sh')
        script = """
set -euo pipefail
ROOT=$PWD BASE=$PWD GRAPHICS_LIBRARY_PATH=
MODEL='Anbernic RG34XX-SP'
mount() { ln -s "$2" "$3"; }
chroot() { shift; exec "$@"; }
helper() {
  [[ $1 == --socket && "$ROOT/run/cubby-network" -ef "${2%/*}" ]] || exit 2
  echo "$BASHPID" > helper.pid
  exec sleep 20
}
"""
        if bind_then_exit:
            script = script.replace('exec sleep 20', '''exec python3 -c "
import socket, sys
sock = socket.socket(socket.AF_UNIX)
sock.bind(sys.argv[1])
sock.listen()
" "$2"''')
            # Leave a stale socket for the chroot, then let it run before the
            # wrapper's first readiness poll, independent of interpreter speed.
            wrapper = wrapper.replace('network_pid=$!', 'network_pid=$!\nwait "$network_pid"')
            wrapper = wrapper.replace('browser_pid=$!', '''browser_pid=$!
while [[ ! -s imports ]]; do sleep .01; done
sleep .2''')
        self.start(['bash', '-c', script + wrapper])
        self.helper_pid = int((self.root / 'helper.pid').read_text())
        self.assertEqual(self.network.stat().st_mode & 0o777, 0o700)

    def stop(self):
        if self.process.poll() is None:
            os.killpg(self.process.pid, signal.SIGTERM)
        self.process.communicate(timeout=3)

    def untouched(self):
        self.assertEqual(list(self.state.iterdir()), [self.state / 'session.log'])
        self.assertEqual((self.state / 'session.log').read_text(), 'before reset')
        self.no_server()

    def no_server(self):
        self.assertFalse((self.root / 'constructed').exists())
        self.assertFalse((self.root / 'thread-started').exists())
        self.assertFalse((self.root / 'cog-started').exists())
        with self.assertRaises(OSError):
            socket.create_connection(self.address, timeout=.2).close()

    def finish(self, status):
        _, err = self.process.communicate(timeout=8)
        self.assertEqual(self.process.returncode, status, err)
        with self.assertRaises(ProcessLookupError):
            os.kill(self.pid, 0)
        if hasattr(self, 'helper_pid'):
            with self.assertRaises(ProcessLookupError):
                os.kill(self.helper_pid, 0)
            self.assertFalse(list(self.root.glob('private.*')))
        return err

    def test_delayed_socket_allows_only_imports_then_normal_pid_checked_launch(self):
        self.start_wrapper()
        self.socket.touch()  # A file is not the native helper's reset barrier.
        time.sleep(.15)
        self.untouched()
        self.assertFalse(self.ready.exists())
        self.assertEqual(self.no_user_site, 1)
        self.socket.unlink()
        self.bind(self.socket)
        self.finish(0)
        self.assertTrue((self.root / 'constructed').exists())
        self.assertTrue((self.root / 'thread-started').exists())
        self.assertEqual((self.root / 'cog-started').read_text().strip(), 'wayland-0')
        self.assertEqual((self.state / 'session.previous.log').read_text(), 'before reset')
        self.assertIn('HTTP ready', (self.state / 'session.log').read_text())

    def test_sp_imports_before_both_reset_and_auto_display(self):
        self.env.pop('WAYLAND_DISPLAY')
        self.env.update(CUBBY_GUARD='1', CUBBY_UPDATE_TRIAL='')  # normal guarded boot
        (self.root / 'wayland-0').unlink()
        self.start_wrapper()
        self.assertEqual(self.no_user_site, 1)
        self.untouched()
        self.bind(self.socket)
        for _ in range(100):
            if (self.state / 'session.previous.log').exists():
                break
            time.sleep(.01)
        self.assertTrue(self.ready.is_file())
        self.assertEqual((self.state / 'session.previous.log').read_text(), 'before reset')
        self.no_server()
        self.bind(self.root / 'wayland-2')
        self.finish(0)
        self.assertEqual(int((self.root / 'imports').read_text().split()[0]), self.pid)
        self.assertEqual((self.root / 'cog-started').read_text().strip(), 'wayland-2')
        self.assertIn('HTTP ready', (self.state / 'session.log').read_text())

    def test_sp_regular_file_never_releases_imported_server(self):
        self.env.pop('WAYLAND_DISPLAY')
        (self.root / 'wayland-0').unlink()
        (self.root / 'wayland-0').touch()
        self.bind(self.socket)
        self.ready.touch()
        self.start(SP_SESSION)
        self.assertIn('Wayland readiness timed out', self.finish(1))
        self.no_server()

    def expect_sp_server_exit(self, message, *, withdraw=None):
        # Run main directly: the session's shorter wait would kill this process
        # before we could exercise the server's own deadline and helper recheck.
        self.env.pop('WAYLAND_DISPLAY')
        self.env['XDG_RUNTIME_DIR'] = str(self.root)
        (self.root / 'wayland-0').unlink()
        self.bind(self.socket)
        self.ready.touch()

        # Wake just before and exactly at the 30s deadline, or bring up
        # Wayland on the first retry after withdrawing helper readiness.
        start = 100
        wake_after = [29.95, 30] if withdraw is None else [.05]

        def retry(_):
            self.assertTrue(wake_after, 'server kept waiting past the gate')
            clock.monotonic.return_value = start + wake_after.pop(0)
            if withdraw is not None:
                withdraw.unlink()
                self.bind(self.root / 'wayland-1')

        with mock.patch.dict(os.environ, self.env, clear=True), \
                mock.patch.object(sys, 'argv', ['rocknix.server', '--wait-for-wayland']), \
                mock.patch.object(server.network, 'SOCKET', str(self.socket)), \
                mock.patch.object(server, 'time') as clock, \
                mock.patch.object(server, 'State') as state, \
                mock.patch.object(server, 'threading') as threads, \
                mock.patch.object(server, 'make_server') as http:
            clock.monotonic.return_value = start
            clock.sleep.side_effect = retry
            with self.assertRaisesRegex(SystemExit, message):
                server.main()
            self.assertFalse(wake_after, 'server stopped waiting too early')
            state.assert_not_called()
            threads.Thread.assert_not_called()
            http.assert_not_called()

    def test_sp_server_alone_times_out_waiting_for_wayland(self):
        self.expect_sp_server_exit('Wayland readiness timed out')

    def test_sp_server_rechecks_helper_approval_after_wayland_wait(self):
        self.expect_sp_server_exit('Network helper no longer ready', withdraw=self.ready)

    def test_sp_server_rechecks_helper_socket_after_wayland_wait(self):
        self.expect_sp_server_exit('Network helper no longer ready', withdraw=self.socket)

    def expect_normal_wait(self, command=SP_SESSION, **env):
        with self.subTest(command=command, env=env):
            result = subprocess.run(command, cwd=self.root, env=self.env | env,
                                    capture_output=True, text=True, timeout=3)
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertIn('Wayland readiness timed out', result.stderr)
            self.assertFalse((self.root / 'imports').exists())
            self.no_server()

    def test_sp_prepaint_recovery_waits_for_wayland_before_importing(self):
        self.env.pop('WAYLAND_DISPLAY')
        (self.root / 'wayland-0').unlink()
        self.bind(self.socket)
        self.ready.touch()
        self.start(SP_SESSION)
        self.assertIn('Wayland readiness timed out', self.finish(1))
        self.no_server()
        self.assertFalse((self.root / 'cubby-ui-ready').exists())

        # Recovery gets a new helper mount, but the same host runtime.
        self.network.rename(self.root / 'first-network')
        self.network.mkdir()
        self.bind(self.socket)
        self.ready.touch()
        (self.root / 'imports').rename(self.root / 'first-imports')
        self.expect_normal_wait()

    def test_sp_attempt_claim_fails_closed_on_dangling_symlink(self):
        self.env.pop('WAYLAND_DISPLAY')
        (self.root / 'wayland-0').unlink()
        self.bind(self.socket)
        self.ready.touch()
        marker = self.root / 'cubby-sp-import-attempted'
        target = self.root / 'missing'
        marker.symlink_to(target)
        self.expect_normal_wait()
        self.assertEqual(marker.readlink(), target)
        self.assertFalse(target.exists())

    def test_term_during_sp_wayland_wait_reaps_imported_server(self):
        self.env.pop('WAYLAND_DISPLAY')
        (self.root / 'wayland-0').unlink()
        self.bind(self.socket)
        self.ready.touch()
        self.start(SP_SESSION)
        self.process.terminate()
        self.finish(143)
        self.no_server()

    def test_only_normal_native_sp_boot_imports_without_a_display(self):
        self.env.pop('WAYLAND_DISPLAY')
        self.env['MODEL'] = 'Anbernic RG34XX-SP'  # inherited identity must not opt in
        (self.root / 'wayland-0').unlink()
        self.bind(self.socket)
        self.ready.touch()

        self.expect_normal_wait(SESSION)  # previous wrapper
        self.expect_normal_wait((*SESSION, 'Anbernic RG353V'))
        self.expect_normal_wait(CUBBY_IMPORT_GATE='')
        self.expect_normal_wait(WAYLAND_DISPLAY='wayland-missing')
        self.expect_normal_wait(CUBBY_TRIAL_ACTIVE='guard-token')
        self.expect_normal_wait(CUBBY_UPDATE_TRIAL='update-token')
        self.expect_normal_wait(CUBBY_ENTRY_PROBE='1')
        self.expect_normal_wait(CUBBY_NETWORK_SIMULATION='1')
        (self.root / 'cubby-ui-ready').touch()  # warm restart
        self.expect_normal_wait()
        self.assertFalse((self.root / 'cubby-sp-import-attempted').exists())

    def test_auto_display_is_selected_after_reset_if_compositor_restarted(self):
        self.check_compositor_restart(SESSION)

    def test_sp_auto_display_is_selected_after_reset_if_compositor_restarted(self):
        self.check_compositor_restart(SP_SESSION)

    def check_compositor_restart(self, command):
        self.env.pop('WAYLAND_DISPLAY')
        self.start(command)
        self.bind(self.socket)
        time.sleep(.15)
        self.untouched()  # A socket alone is not the wrapper's approval.
        (self.root / 'wayland-0').unlink()
        self.bind(self.root / 'wayland-1')
        self.ready.touch()
        self.finish(0)
        self.assertEqual((self.root / 'cog-started').read_text().strip(), 'wayland-1')

    def test_explicit_sp_display_lost_during_reset_never_falls_back(self):
        self.start(SP_SESSION)
        (self.root / 'wayland-0').unlink()
        self.bind(self.root / 'wayland-1')
        self.bind(self.socket)
        self.ready.touch()
        self.assertIn('Wayland readiness timed out', self.finish(1))
        self.assertFalse((self.root / 'cog-started').exists())

    def test_gated_session_still_requires_the_explicit_wayland_socket(self):
        self.check_missing_explicit_display(SESSION)

    def test_gated_sp_session_still_requires_the_explicit_wayland_socket(self):
        self.check_missing_explicit_display(SP_SESSION)

    def check_missing_explicit_display(self, command):
        self.bind(self.socket)
        self.ready.touch()
        self.env['WAYLAND_DISPLAY'] = 'wayland-missing'
        result = subprocess.run(command, cwd=self.root, env=self.env,
                                capture_output=True, text=True, timeout=3)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('Wayland readiness timed out', result.stderr)
        self.assertFalse((self.root / 'imports').exists())
        self.assertFalse((self.root / 'cog-started').exists())

    def test_standalone_launch_needs_no_helper(self):
        self.env.pop('CUBBY_IMPORT_GATE')
        self.start()
        self.finish(0)
        self.assertIn('HTTP ready', (self.state / 'session.log').read_text())
        self.assertTrue((self.root / 'cog-started').exists())

    def test_early_server_exit_stops_the_wait_without_logging(self):
        self.start()
        os.kill(self.pid, signal.SIGTERM)
        self.assertNotIn('Network helper readiness timed out', self.finish(1))
        self.untouched()

    def test_term_waiting_for_helper_reaps_early_server_without_logging(self):
        self.bind(self.socket)
        self.start()
        self.process.terminate()
        self.finish(143)
        self.untouched()

    def test_no_socket_session_times_out(self):
        self.ready.touch()
        self.start()
        self.assertIn('Network helper readiness timed out', self.finish(1))
        self.untouched()

    def test_server_alone_rejects_regular_file_and_times_out(self):
        self.socket.touch()
        self.ready.touch()
        self.start([sys.executable, '-s', '-m', 'rocknix.server'])
        self.assertIn('Network helper readiness timed out', self.finish(1))
        self.untouched()

    def test_native_helper_failure_reaps_session_and_removes_private_directory(self):
        self.start_wrapper()
        os.kill(self.helper_pid, signal.SIGTERM)
        self.assertIn('Cubby session: exit status=143', self.finish(1))
        self.untouched()

    def test_bind_then_exit_does_not_open_gate_before_wrapper_checks_helper(self):
        self.start_wrapper(bind_then_exit=True)
        self.assertTrue(self.socket.is_socket())
        self.assertFalse(self.ready.exists())
        self.assertIn('Cubby session: exit status=143', self.finish(1))
        self.untouched()


class LazyLinkTests(unittest.TestCase):
    def test_asyncio_is_only_loaded_for_rtc(self):
        # A fresh interpreter: the test runner itself may already use asyncio.
        subprocess.run([sys.executable, '-s', '-c', """
import sys
from rocknix.link import Link
relay = Link(installed=lambda: False)
relay.rooms['room'] = {}
assert relay.offer('room') == 'relay-only'
rtc = Link(installed=lambda: True, rtc=lambda: object())
assert 'asyncio' not in sys.modules
async def work():
    return 42
assert rtc.run(work()) == 42
assert 'asyncio' in sys.modules
rtc.loop.call_soon_threadsafe(rtc.loop.stop)
"""], cwd=ROOT, timeout=5, check=True)
