import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from rocknix.network import NetworkError, Onboarding, Simulation
from rocknix.updates import app_path
from runtime import server as assets
from tests import sample_game
from rocknix.server import State, app_version, check_for_update, make_server, relay_system_events, start_update, update_attention, update_summary


ROOT = Path(__file__).resolve().parents[1]


class SessionTests(unittest.TestCase):
    def test_session_launches_the_cog_the_release_carries(self):
        # Exercise the actual launcher without requiring the handheld's Wayland
        # compositor or ARM browser. Only external processes and mount paths are
        # substituted. The runtime's stock Cog holds audio until a touch, so
        # the session must never fall through to it.
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            socket_path = temporary / 'wayland-0'
            result = temporary / 'launched'
            bundled = temporary / 'app/runtime/native/rg353v'
            stock = temporary / 'opt-cog'
            tools = temporary / 'tools'
            for folder, name, body in [
                (bundled, 'cog', 'printf "bundled %s\\n" "$*" > "$RESULT"\n'),
                (stock, 'cog', 'printf "stock %s\\n" "$*" > "$RESULT"\n'),
                (tools, 'python3', 'if [ "$1" = -m ]; then exec sleep 30; fi\nexit 0\n'),
            ]:
                folder.mkdir(parents=True)
                executable = folder / name
                executable.write_text('#!/bin/sh\n' + body)
                executable.chmod(0o755)
            with socket.socket(socket.AF_UNIX) as compositor:
                compositor.bind(str(socket_path))
                script = (ROOT / 'rocknix/session.sh').read_text()
                script = script.replace('/opt/cubby-cog-gtk4-kiosk/bin', str(stock))
                script = script.replace('/opt/cubby', str(temporary / 'app'))
                script = script.replace('/run/host-runtime', str(temporary))
                script = script.replace('/var/lib/handheld', str(temporary / 'state'))
                environment = dict(os.environ, PATH=str(tools) + ':' + os.environ['PATH'],
                                   WAYLAND_DISPLAY='wayland-0', RESULT=str(result))
                subprocess.run(['bash', '-c', script], env=environment, check=True, timeout=5)
            launched = result.read_text()
            self.assertTrue(launched.startswith('bundled '), launched)
            self.assertIn('--webprocess-failure=restart', launched)   # a crashed game's reload goes to the hub (rocknix/webprocess.py)

    def _run_session(self, model, *, with_wl_module=True, early_gate=False, fail_health=False):
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            runtime_dir = temporary / 'runtime'
            runtime_dir.mkdir()
            net_dir = temporary / 'net'
            net_dir.mkdir()
            (net_dir / 'ready').touch()
            socket_path = runtime_dir / 'wayland-1'
            net_sock = net_dir / 'socket'
            result = temporary / 'launched.json'
            cog_pid_file = temporary / 'cog.pid'
            bundled = temporary / 'app/runtime/native/rg353v'
            tools = temporary / 'tools'
            bundled.mkdir(parents=True)
            tools.mkdir(parents=True)
            if with_wl_module:
                wl_dir = bundled / 'cog-wl'
                wl_dir.mkdir()
                (wl_dir / 'libcogplatform-wl.so').write_bytes(b'\x7fELF')
            cog_body = (
                '#!' + sys.executable + '\n'
                'import json, os, pathlib, sys, time\n'
                'pathlib.Path(os.environ["COG_PID_FILE"]).write_text(str(os.getpid()))\n'
                'pathlib.Path(os.environ["RESULT"]).write_text(json.dumps({\n'
                '  "argv": sys.argv[1:],\n'
                '  "ld_library_path": os.environ.get("LD_LIBRARY_PATH"),\n'
                '  "platform": os.environ.get("COG_PLATFORM_NAME"),\n'
                '  "moduledir": os.environ.get("COG_MODULEDIR"),\n'
                '  "fullscreen": os.environ.get("COG_PLATFORM_WL_VIEW_FULLSCREEN"),\n'
                '  "width": os.environ.get("COG_PLATFORM_WL_VIEW_WIDTH"),\n'
                '  "height": os.environ.get("COG_PLATFORM_WL_VIEW_HEIGHT"),\n'
                '  "kiosk": os.environ.get("COG_PLATFORM_GTK4_KIOSK"),\n'
                '}))\n'
                + ('time.sleep(10)\n' if fail_health else '')
            )
            (bundled / 'cog').write_text(cog_body)
            (bundled / 'cog').chmod(0o755)
            py_body = (
                '#!/bin/sh\n'
                'if [ "$1" = "-s" ]; then shift; fi\n'
                'if [ "$1" = "-m" ]; then exec sleep 30; fi\n'
                + ('sleep 0.25; exit 7\n' if fail_health else 'exit 0\n')
            )
            (tools / 'python3').write_text(py_body)
            (tools / 'python3').chmod(0o755)
            with socket.socket(socket.AF_UNIX) as compositor, socket.socket(socket.AF_UNIX) as helper:
                compositor.bind(str(socket_path))
                helper.bind(str(net_sock))
                script = (ROOT / 'rocknix/session.sh').read_text()
                script = script.replace('/opt/cubby', str(temporary / 'app'))
                script = script.replace('/run/host-runtime', str(runtime_dir))
                script = script.replace('/run/cubby-network', str(net_dir))
                script = script.replace('/var/lib/handheld', str(temporary / 'state'))
                environment = dict(
                    os.environ,
                    PATH=str(tools) + ':' + os.environ['PATH'],
                    LD_LIBRARY_PATH='/opt/cubby-cog-gtk4-kiosk/lib/aarch64-linux-gnu',
                    RESULT=str(result),
                    COG_PID_FILE=str(cog_pid_file),
                )
                environment.pop('WAYLAND_DISPLAY', None)
                for key in list(environment):
                    if key.startswith('CUBBY_'):
                        environment.pop(key, None)
                if early_gate:
                    environment['CUBBY_IMPORT_GATE'] = '1'
                proc = subprocess.run(['bash', '-c', script, 'session.sh', model],
                                      env=environment, capture_output=True, text=True, timeout=5)
            recorded = json.loads(result.read_text()) if result.exists() else None
            cog_pid = int(cog_pid_file.read_text()) if cog_pid_file.exists() else None
            return proc, recorded, cog_pid

    def test_rg34xxsp_uses_native_wayland_platform_without_gtk4_library_path(self):
        proc, recorded, _ = self._run_session('Anbernic RG34XX-SP', with_wl_module=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('--platform=wl', recorded['argv'])
        self.assertNotIn('--platform=gtk4', recorded['argv'])
        self.assertEqual(recorded['ld_library_path'], '')
        self.assertEqual(recorded['platform'], 'wl')
        self.assertTrue(recorded['moduledir'].endswith('/runtime/native/rg353v/cog-wl'))
        self.assertEqual((recorded['fullscreen'], recorded['width'], recorded['height'], recorded['kiosk']),
                         ('1', '720', '480', '1'))

    def test_rg353v_and_missing_wayland_module_keep_gtk4_platform_and_library_path(self):
        for model, with_wl in (('Anbernic RG353V', True), ('Anbernic RG34XX-SP', False)):
            with self.subTest(model=model, with_wl=with_wl):
                proc, recorded, _ = self._run_session(model, with_wl_module=with_wl)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertIn('--platform=gtk4', recorded['argv'])
                self.assertEqual(recorded['ld_library_path'], '/opt/cubby-cog-gtk4-kiosk/lib/aarch64-linux-gnu')
                self.assertEqual(recorded['platform'], 'gtk4')
                self.assertIsNone(recorded['moduledir'])

    def test_cold_sp_session_overlaps_wayland_cog_and_reaps_it_if_health_fails(self):
        proc, recorded, cog_pid = self._run_session(
            'Anbernic RG34XX-SP', with_wl_module=True, early_gate=True, fail_health=True)
        self.assertEqual(proc.returncode, 7)
        self.assertIsNotNone(recorded, 'overlapped cog should start once Wayland is ready')
        self.assertIn('--platform=wl', recorded['argv'])
        self.assertIsNotNone(cog_pid)
        with self.assertRaises(ProcessLookupError):
            os.kill(cog_pid, 0)


class BundledCogTests(unittest.TestCase):
    COG = ROOT / 'runtime/native/rg353v/cog'

    def test_release_carries_an_arm64_cog_with_the_autoplay_policy(self):
        body = self.COG.read_bytes()
        self.assertEqual(body[:4], b'\x7fELF')
        self.assertEqual(int.from_bytes(body[18:20], 'little'), 183)  # EM_AARCH64
        for marker in [b'website-policies', b'autoplay', b'COG_PLATFORM_GTK4_KIOSK']:
            self.assertIn(marker, body)
        self.assertTrue(self.COG.stat().st_mode & 0o111)

    def test_updater_accepts_the_path_on_existing_devices(self):
        # updates.py is a baseline file that app releases cannot replace.
        self.assertEqual(app_path('runtime/native/rg353v/cog'), 'runtime/native/rg353v/cog')

    def test_kiosk_recipe_stays_valid_because_autoplay_is_a_separate_patch(self):
        recipe = (ROOT / 'rocknix/build-kiosk-rootfs.sh').read_text()
        self.assertNotIn('cog-0.18.4-autoplay.patch', recipe)
        pinned = re.search(r'^PATCH_SHA=(\w+)$', recipe, re.MULTILINE).group(1)
        kiosk = (ROOT / 'rocknix/patches/cog-0.18.4-gtk4-kiosk.patch').read_bytes()
        self.assertEqual(hashlib.sha256(kiosk).hexdigest(), pinned)

    def test_binary_is_not_served_to_pages(self):
        handler = object.__new__(assets.Handler)
        served = handler.translate_path('/runtime/native/rg353v/cog')
        self.assertTrue(served.endswith('.missing-runtime-asset'), served)

    def test_release_carries_arm64_wayland_platform_module_matching_pinned_recipe(self):
        module = ROOT / 'runtime/native/rg353v/cog-wl/libcogplatform-wl.so'
        body = module.read_bytes()
        self.assertEqual(body[:4], b'\x7fELF')
        self.assertEqual(int.from_bytes(body[16:18], 'little'), 3)    # ET_DYN
        self.assertEqual(int.from_bytes(body[18:20], 'little'), 183)  # EM_AARCH64
        self.assertTrue(module.stat().st_mode & 0o111)
        rel = 'runtime/native/rg353v/cog-wl/libcogplatform-wl.so'
        self.assertEqual(app_path(rel), rel)
        handler = object.__new__(assets.Handler)
        served = handler.translate_path('/' + rel)
        self.assertTrue(served.endswith('.missing-runtime-asset'), served)
        recipe = (ROOT / 'rocknix/build-cog-wl.sh').read_text()
        patch_sha = re.search(r'^PATCH_SHA=(\w+)$', recipe, re.MULTILINE).group(1)
        module_sha = re.search(r'^MODULE_SHA=(\w+)$', recipe, re.MULTILINE).group(1)
        patch_bytes = (ROOT / 'rocknix/patches/cog-0.18.4-wl-teardown.patch').read_bytes()
        self.assertEqual(hashlib.sha256(patch_bytes).hexdigest(), patch_sha)
        hold_sha = re.search(r'^HOLD_PATCH_SHA=(\w+)$', recipe, re.MULTILINE).group(1)
        hold_bytes = (ROOT / 'rocknix/patches/cog-0.18.4-wl-hold.patch').read_bytes()
        self.assertEqual(hashlib.sha256(hold_bytes).hexdigest(), hold_sha)
        self.assertIn(b'cubby-ui-ready', body, 'it waits for the page to say it has painted')
        self.assertEqual(hashlib.sha256(body).hexdigest(), module_sha)
        hardware = json.loads((ROOT / 'runtime/native/rg353v/hardware.json').read_text())
        self.assertEqual(hardware['models']['Anbernic RG34XX-SP']['files'][rel], module_sha)


class VersionTests(unittest.TestCase):
    def test_reads_the_release_stamp_and_tolerates_unreleased_builds(self):
        with tempfile.TemporaryDirectory() as directory:
            class Holder: app = Path(directory)
            self.assertIsNone(app_version(Holder))
            (Holder.app / 'runtime').mkdir()
            (Holder.app / 'runtime/version.json').write_text('not json')
            self.assertIsNone(app_version(Holder))
            (Holder.app / 'runtime/version.json').write_text('{"version": "1.2.3"}')
            self.assertEqual(app_version(Holder), '1.2.3')


class UpdateWatchTests(unittest.TestCase):
    class Updater:
        def __init__(self, phase): self.phase, self.actions = phase, []
        def dispatch(self, body):
            self.actions.append(body['action'])
            return {'phase': self.phase}

    def state(self, phase='idle', internet=True, busy=False):
        class Holder: pass
        holder = Holder()
        adapter = Simulation(); adapter.online = internet
        self.directory = tempfile.TemporaryDirectory(); self.addCleanup(self.directory.cleanup)
        # The real Onboarding interface, so a renamed or missing call fails here.
        holder.updater, holder.network, holder.network_busy = self.Updater(phase), Onboarding(adapter, self.directory.name), busy
        return holder

    def test_checks_only_when_online_from_idle_or_past_failure(self):
        for phase in ('idle', 'error'):
            state = self.state(phase)
            self.assertTrue(check_for_update(state))
            self.assertIn('check', state.updater.actions)

    def test_never_demotes_staged_update_or_overwrites_rollback(self):
        for phase in ('available', 'staged', 'rolled_back', 'checking', 'downloading', 'trial', 'unconfigured'):
            state = self.state(phase)
            self.assertTrue(check_for_update(state))
            self.assertNotIn('check', state.updater.actions)

    def test_offline_or_connecting_stays_silent_and_retries(self):
        for state in (self.state(internet=False), self.state(busy=True)):
            self.assertFalse(check_for_update(state))
            self.assertEqual(state.updater.actions, [])

    def test_unreachable_updater_means_retry_and_no_badge(self):
        state = self.state()
        def fail(_): raise OSError('socket gone')
        state.updater.dispatch = fail
        self.assertFalse(check_for_update(state))
        self.assertFalse(update_attention(state))

    def test_attention_only_for_actionable_phases(self):
        for phase, expected in (('available', True), ('staged', True), ('idle', False),
                                ('error', False), ('rolled_back', False), ('trial', False)):
            self.assertIs(update_attention(self.state(phase)), expected)


class PhoneUpdateTests(unittest.TestCase):
    """A paired phone's grown-up asks for the update: the server walks the updater through it."""
    class Updater:
        def __init__(self, phase='idle', version=None): self.phase, self.version, self.asked = phase, version, []
        def dispatch(self, request):
            action = request['action']
            if action != 'status': self.asked.append(action)
            if action == 'check': self.phase, self.version = 'available', '0.68.0'
            if action == 'download': self.phase = 'staged'
            if action == 'apply': self.phase = 'trial'
            return {'phase': self.phase, 'version': self.version, 'installed': '0.67.0'}

    class Now:
        def __init__(self, target, daemon): self.target = target
        def start(self): self.target()

    def state(self, updater):
        import threading, types
        return types.SimpleNamespace(lock=threading.Lock(), updater=updater, status={}, active_game=None, busy=False, network_busy=False)

    def test_checks_downloads_and_applies_in_turn_and_says_what_is_installed_and_on_offer(self):
        updater = self.Updater(); state = self.state(updater)
        self.assertEqual(update_summary(state), {'installed': '0.67.0', 'available': None, 'phase': 'idle', 'updating': False})
        self.assertTrue(start_update(state, sleep=lambda _: None, thread=self.Now))
        self.assertEqual(updater.asked, ['check', 'download', 'apply'])
        self.assertTrue(state.busy)   # as the updates page leaves it: nothing else starts under an apply
        self.assertFalse(state.update_running)

    def test_never_applies_under_a_game_and_one_run_at_a_time(self):
        updater = self.Updater('staged', '0.68.0'); state = self.state(updater); state.active_game = 'trail-mix'
        self.assertEqual(update_summary(state)['available'], '0.68.0')
        self.assertTrue(start_update(state, sleep=lambda _: None, thread=self.Now))
        self.assertEqual(updater.asked, [], 'waited for the game, then gave up without applying')
        state.update_running = True
        self.assertFalse(start_update(state, sleep=lambda _: None, thread=self.Now))
        state.update_running = False; state.updater = None
        self.assertFalse(start_update(state)); self.assertEqual(update_summary(state)['installed'], None)


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        model=Path(self.tmp.name)/'model'
        model.write_bytes(b'Anbernic RG353V\0')
        self.state = State(ROOT, Path(self.tmp.name), model_path=model)
        package = sample_game.build(Path(self.tmp.name) / 'sample.game.zip')
        payload = package.read_bytes()
        self.state.catalog = [{'id': 'sample-game', 'title': 'Fixture', 'version': sample_game.VERSION,
                               'url': package.as_uri(), 'size': len(payload),
                               'sha256': hashlib.sha256(payload).hexdigest()}]
        self.state.developer = True
        logger = patch('rocknix.server.Handler.log_message')
        logger.start()
        self.addCleanup(logger.stop)
        self.httpd = make_server(self.state, port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.httpd.shutdown)
        self.origin = 'http://127.0.0.1:' + str(self.httpd.server_address[1])

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        defaults = {'Origin': self.origin, 'Referer': self.origin + '/',
                    'Content-Type': 'application/json', 'X-Cubby-Session': self.state.token}
        defaults.update(headers or {})
        connection.request(method, path, body=json.dumps(body) if body is not None else None,
                           headers=defaults)
        response = connection.getresponse()
        result = response.status, response.read()
        connection.close()
        return result

    def test_painted_page_tells_the_boot_screen_to_step_aside(self):
        with tempfile.TemporaryDirectory() as runtime, patch.dict(os.environ, {'XDG_RUNTIME_DIR': runtime}):
            marker = Path(runtime) / 'cubby-ui-ready'
            self.assertEqual(self.request('POST', '/api/ui-ready', {}, {'X-Cubby-Session': 'wrong'})[0], 403)
            self.assertFalse(marker.exists())
            self.assertEqual(self.request('POST', '/api/ui-ready', {})[0], 200)
            self.assertTrue(marker.exists())

    def test_power_state_reports_work_the_idle_timer_must_not_interrupt(self):
        def busy():
            status, body = self.request('GET', '/api/power-state')
            self.assertEqual(status, 200)
            return json.loads(body)['busy']
        self.assertFalse(busy())
        for flag in ('busy', 'network_busy'):
            setattr(self.state, flag, True)
            self.assertTrue(busy(), flag)
            setattr(self.state, flag, False)
        class Updater:
            phase = 'idle'
            def dispatch(self, request):
                if self.phase == 'broken':
                    raise ValueError('Updater unavailable')
                return {'phase': self.phase}
        self.state.updater = Updater()
        for phase, expected in [('idle', False), ('available', False), ('staged', False), ('error', False), ('broken', False),
                                ('checking', True), ('downloading', True), ('trial', True)]:
            self.state.updater.phase = phase
            self.assertEqual(busy(), expected, phase)

    def test_power_state_identifies_gameplay_for_audio_recovery(self):
        self.assertIs(json.loads(self.request('GET', '/api/power-state')[1])['active_game'], False)
        self.state.active_game = 'trail-mix'
        self.assertIs(json.loads(self.request('GET', '/api/power-state')[1])['active_game'], True)

    def test_pages_hear_system_events_by_long_polling(self):
        status, body = self.request('GET', '/api/system-events?after=-1')
        self.assertEqual((status, json.loads(body)), (200, {'seq': 0, 'events': []}))
        event = {'seq': 1, 'type': 'sleep', 'detail': {'reason': 'idle'}}
        threading.Timer(.05, self.state.system_events.add, (1, [event])).start()
        started = time.monotonic()
        status, body = self.request('GET', '/api/system-events?after=0')
        self.assertEqual((status, json.loads(body)), (200, {'seq': 1, 'events': [event]}))
        self.assertLess(time.monotonic() - started, 2)
        # A page that loads later starts from now, not from history.
        self.assertEqual(json.loads(self.request('GET', '/api/system-events?after=-1')[1]), {'seq': 1, 'events': []})
        self.assertEqual(self.request('GET', '/api/system-events?after=-1', headers={'Host': 'evil.test'})[0], 403)

    def test_a_page_ack_reaches_the_host_and_only_from_this_origin(self):
        calls = []
        class Host:
            def dispatch(self, request):
                calls.append(request)
                return {'accepted': True}
        self.state.network = Host()
        self.assertEqual(self.request('POST', '/api/system-events/ack', {'seq': 3})[0], 200)
        self.assertEqual(calls, [{'action': 'system-ack', 'seq': 3}])
        self.assertEqual(self.request('POST', '/api/system-events/ack', {'seq': 4}, {'Origin': 'http://evil.test'})[0], 403)
        for body in ({'seq': 'x'}, {}, [1]):
            self.assertEqual(self.request('POST', '/api/system-events/ack', body)[0], 400, body)
        self.assertEqual(len(calls), 1)

    def test_relay_acks_at_once_when_no_page_listens_and_waits_when_one_does(self):
        event = {'seq': 1, 'type': 'sleep', 'detail': {}}
        for listening, acks in ((False, [{'action': 'system-ack', 'seq': 1}]), (True, [])):
            with self.subTest(listening=listening):
                state = State(ROOT, Path(self.tmp.name))
                calls = []
                class Host:
                    def dispatch(self, request):
                        calls.append(request)
                        if request['action'] == 'system-wait' and request['after'] < 0:
                            return {'seq': 0, 'events': []}
                        if request['action'] == 'system-wait':
                            return {'seq': 1, 'events': [event]}
                        return {'accepted': True}
                state.network = Host()
                if listening:
                    state.system_events.wait(-1, 0)
                rounds = iter([True, True, False])
                relay_system_events(state, keep_going=lambda: next(rounds))
                self.assertEqual([c for c in calls if c['action'] == 'system-ack'], acks)
                self.assertEqual(state.system_events.seq, 1)

    def test_relay_survives_a_host_without_system_events(self):
        state = State(ROOT, Path(self.tmp.name))
        waits = []
        class Host:
            def dispatch(self, request):
                raise NetworkError('unavailable')
        state.network = Host()
        rounds = iter([True, True, False])
        relay_system_events(state, wait=waits.append, keep_going=lambda: next(rounds))
        self.assertEqual(waits, [5, 5])

    def test_power_is_hub_only_and_waits_for_writes(self):
        calls = []
        class Host:
            def dispatch(self, request):
                calls.append(request)
                return {'accepted': True}
        self.assertEqual(self.request('POST', '/api/power', {'mode': 'reboot'})[0], 503)
        self.state.network = Host()
        for headers in ({'X-Cubby-Session': 'wrong'}, {'Origin': 'http://evil.test'},
                        {'Referer': self.origin + '/games/sample-game/play.html'},
                        {'X-Cubby-Session': self.state.adult_token}):
            self.assertEqual(self.request('POST', '/api/power', {'mode': 'reboot'}, headers)[0], 403, headers)
        for body in ({'mode': 'halt'}, {'mode': 'reboot', 'force': True}, {}, ['reboot']):
            self.assertEqual(self.request('POST', '/api/power', body)[0], 400, body)
        for flag in ('active_game', 'network_busy'):
            setattr(self.state, flag, True)
            self.assertEqual(self.request('POST', '/api/power', {'mode': 'poweroff'})[0], 409, flag)
            setattr(self.state, flag, False if flag != 'active_game' else None)
        self.state.status['sample-game'] = {'phase': 'downloading'}
        self.assertEqual(self.request('POST', '/api/power', {'mode': 'poweroff'})[0], 409)
        self.state.status['sample-game'] = {'phase': 'installed', 'version': '1'}
        self.assertEqual(calls, [])
        # A failed update apply keeps busy set until restart, so restart has to work.
        self.state.busy = True
        self.assertEqual(self.request('POST', '/api/power', {'mode': 'reboot'})[0], 200)
        self.assertEqual(calls.pop(), {'action': 'power', 'mode': 'reboot'})
        self.state.busy = False
        status, body = self.request('POST', '/api/power', {'mode': 'poweroff'})
        self.assertEqual((status, json.loads(body)), (200, {'accepted': True}))
        self.assertEqual(calls, [{'action': 'power', 'mode': 'poweroff'}])
        class Broken:
            def dispatch(self, request):
                raise NetworkError('unavailable')
        self.state.network = Broken()
        self.assertEqual(self.request('POST', '/api/power', {'mode': 'reboot'})[0], 503)

    def install(self):
        self.assertEqual(self.request('POST', '/api/install', {'id': 'sample-game'})[0], 202)
        for _ in range(100):
            status = json.loads(self.request('GET', '/api/status')[1]).get('sample-game', {})
            if status.get('phase') not in {'checking', 'downloading', 'verifying'}:
                return status
            time.sleep(.01)
        self.fail('Install did not finish')

    def test_battery_endpoint_is_device_host_read_only_and_uncached(self):
        value = {'available': True, 'level': 14, 'charging': True}
        with patch('rocknix.server.battery.read_battery', return_value=value) as reader:
            connection = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
            try:
                connection.request('GET', '/api/battery')
                response = connection.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader('Cache-Control'), 'no-store')
                self.assertEqual(json.loads(response.read()), value)
            finally:
                connection.close()
            reader.assert_called_once_with()
            self.assertEqual(self.request('GET', '/api/battery', headers={'Host': 'evil.example'})[0], 403)
        with patch('rocknix.server.battery.read_battery', return_value={'available': False}):
            self.assertEqual(json.loads(self.request('GET', '/api/battery')[1]), {'available': False})
        self.assertNotEqual(self.request('POST', '/api/battery', {})[0], 200)

    def test_wifi_endpoint_is_device_host_read_only_and_never_asks_the_helper(self):
        value = {'available': True, 'connected': False}
        with patch('rocknix.server.wifi.read_wifi', return_value=value) as reader:
            status, body = self.request('GET', '/api/wifi')[:2]
            self.assertEqual((status, json.loads(body)), (200, value))
            reader.assert_called_once_with()
            self.assertEqual(self.request('GET', '/api/wifi', headers={'Host': 'evil.example'})[0], 403)
        self.assertNotEqual(self.request('POST', '/api/wifi', {})[0], 200)

    def test_host_profile_uses_actual_model_and_unknown_is_not_rg353v(self):
        from rocknix.device_profile import host_profile
        model=Path(self.tmp.name)/'test-model'
        for name,expected in [('Anbernic RG34XX-SP','rg34xxsp'),('Anbernic RG353V','rg353v'),('Other',None)]:
            model.write_bytes(name.encode()+b'\0')
            self.assertEqual(host_profile(model),expected)
            self.state.device_profile=host_profile(model)
            script=self.request('GET','/runtime/core/preferences.js')[1]
            self.assertTrue(script.startswith(('window.CubbyDeviceProfile='+json.dumps(expected)+';').encode()))
        self.assertIsNone(host_profile(model.with_name('absent')))

    def test_shared_hub_and_explicit_local_install_roundtrip_preserves_saves(self):
        page = self.request('GET', '/')[1]
        profile = b'window.CubbyDeviceProfile="rg353v"'
        preferences = self.request('GET', '/runtime/core/preferences.js')[1]
        self.assertTrue(preferences.startswith(profile))
        adapter = (ROOT / 'rocknix/gamepad.js').read_bytes()
        self.assertIn(adapter, preferences)
        self.assertTrue(preferences.endswith((ROOT / 'runtime/core/preferences.js').read_bytes()))
        connection = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        try:
            connection.request('GET', '/runtime/core/preferences.js')
            response = connection.getresponse()
            self.assertEqual(response.getheader('Cache-Control'), 'no-store')
            response.read()
        finally:
            connection.close()
        self.assertIn(b'/runtime/core/preferences.js', page)
        self.assertIn(b'/rocknix/bridge.js', page)
        self.assertLess(page.index(b'/rocknix/bridge.js'), page.index(b'browser-bootstrap.js'))
        self.assertEqual(json.loads(self.request('GET', '/library')[1]), [])
        self.assertEqual(len(json.loads(self.request('GET', '/catalog')[1])), 1)
        self.assertEqual(self.install()['phase'], 'installed')
        library = json.loads(self.request('GET', '/library')[1])
        self.assertEqual(library[0]['id'], 'sample-game')
        game = self.request('GET', library[0]['entrypoint'])
        self.assertEqual(game[0], 200)
        self.assertIn(b'data-handheld-system', game[1])
        self.assertIn(b'/runtime/core/preferences.js', game[1])
        self.assertTrue(self.request('GET', '/runtime/core/preferences.js')[1].startswith(profile))
        # Players: the game page gets the launching player's storage, and the hub its pictures.
        self.assertIn(b'<script data-cubby-profile src="/runtime/core/profiles.js"></script>', game[1])
        # keyboard.js/.css: the one on-screen keyboard, for player names and the Wi-Fi password.
        for name in ('game-feeds.js', 'profiles.js', 'avatars.js', 'keyboard.js', 'keyboard.css',
                     'friends.js', 'friend-link.js', 'friend-presence.js'):
            served = self.request('GET', '/runtime/core/' + name)
            self.assertEqual((served[0], served[1]), (200, (ROOT / 'runtime/core' / name).read_bytes()))
        self.assertLess(page.index(b'/runtime/core/profiles.js'), page.index(b'/runtime/core/platform.js'))
        self.assertLess(page.index(b'/runtime/core/game-feeds.js'), page.index(b'/runtime/core/platform.js'))
        self.assertEqual(self.request('POST', '/api/uninstall', {'id': 'sample-game'})[0], 409)
        self.request('GET', '/')
        save = self.state.data / 'profile' / 'save'
        save.parent.mkdir()
        save.write_text('keep')
        self.assertEqual(self.request('POST', '/api/uninstall', {'id': 'sample-game'})[0], 200)
        self.assertEqual(json.loads(self.request('GET', '/library')[1]), [])
        self.assertEqual(save.read_text(), 'keep')

    def test_adult_pages_install_device_face_mapping_before_controller_scripts(self):
        adapter = self.request('GET', '/rocknix/gamepad.js')
        self.assertEqual(adapter, (200, (ROOT / 'rocknix/gamepad.js').read_bytes()))
        for name in ('network', 'updates'):
            page = self.request('GET', '/adult/' + name)[1]
            self.assertLess(page.index(b'/rocknix/gamepad.js'),
                            page.index(('/adult/' + name + '.js').encode()))
        # The Wi-Fi password is typed on Cubby's one shared on-screen keyboard.
        page = self.request('GET', '/adult/network')[1]
        self.assertLess(page.index(b'/runtime/core/keyboard.js'), page.index(b'/adult/network.js'))
        self.assertEqual(self.request('GET', '/runtime/core/keyboard.js'),
                         (200, (ROOT / 'runtime/core/keyboard.js').read_bytes()))

    def test_mutations_require_same_origin_hub_and_token_and_reviewed_id(self):
        for headers in [{'Origin': 'https://evil.invalid'}, {'Host': 'evil.invalid'},
                        {'Referer': self.origin + '/games/sample-game/index.html'},
                        {'X-Cubby-Session': 'wrong'}, {'Content-Type': 'text/plain'}]:
            self.assertEqual(self.request('POST', '/api/install', {'id': 'sample-game'}, headers)[0], 403)
            for route in ['read', 'write', 'fetch']:
                self.assertEqual(self.request('POST', '/api/feeds/' + route, {}, headers)[0], 403)
        for body in [{'id': '../oops'}, {'id': 'not-reviewed'},
                     {'id': 'sample-game', 'url': 'https://evil.invalid'}]:
            self.assertEqual(self.request('POST', '/api/install', body)[0], 400)
        self.assertEqual(self.request('GET', '/rocknix/server.py')[0], 404)
        self.assertEqual(self.request('GET', '/runtime/../server.py')[0], 404)

    def test_integrity_failure_does_not_install_or_rewrite_existing_games(self):
        self.state.catalog[0]['sha256'] = '0' * 64
        with patch('traceback.print_exc'):
            self.assertEqual(self.install()['phase'], 'error')
        self.assertEqual(json.loads(self.request('GET', '/library')[1]), [])

    def test_concurrent_install_blocks_launch_and_uninstall(self):
        self.assertEqual(self.install()['phase'], 'installed')
        entered, release = threading.Event(), threading.Event()
        from rocknix import server
        original = server.catalog.install_entry
        def slow(*args, **kwargs):
            entered.set()
            release.wait(5)
            return original(*args, **kwargs)
        with patch.object(server.catalog, 'install_entry', slow):
            self.request('POST', '/api/install', {'id': 'sample-game'})
            self.assertTrue(entered.wait(2))
            try:
                self.assertEqual(self.request('GET', '/games/sample-game/play.html')[0], 409)
                self.assertEqual(self.request('POST', '/api/uninstall', {'id': 'sample-game'})[0], 409)
            finally:
                release.set()

    def test_hub_response_inlines_core_assets_and_bootstrap_payload(self):
        tricky = '<!-- <script>evil()</Script> -->'
        self.state.write_feed_state({
            'schema': 1,
            'config': {'schema': 1, 'feeds': [{'name': tricky, 'url': 'https://play.cubbyarcade.com/catalog', 'enabled': True}]},
            'cache': {},
            'sources': {},
        })
        status, body = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertIn(b'<style data-href="/runtime/core/hub.css">', body)
        self.assertIn(b'<script data-src="/runtime/core/hub.js">', body)
        self.assertIn(b'window.CubbyBootstrap=', body)
        marker = b'window.CubbyBootstrap='
        start = body.index(marker) + len(marker)
        end = body.index(b';</script>', start)
        raw_bootstrap = body[start:end]
        self.assertNotIn(b'<', raw_bootstrap)
        payload = json.loads(raw_bootstrap.decode())
        self.assertEqual(set(payload), {'catalog', 'status', 'feeds', 'library'})
        self.assertEqual(payload['feeds']['config']['feeds'][0]['name'], tricky)
        self.assertIsInstance(payload['catalog'], list)
        self.assertIsInstance(payload['library'], list)
        self.assertIn(b'<script data-src="/rocknix/bridge.js">', body[end:])

    def test_oversized_post_error_closes_keepalive_connection_to_prevent_desync(self):
        import http.client
        smuggled = 'x' * 1100 + '\r\nGET /api/library HTTP/1.1\r\nHost: ' + self.origin.removeprefix('http://') + '\r\n\r\n'
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        try:
            conn.request('POST', '/api/device-name', body=smuggled, headers={
                'Origin': self.origin,
                'Referer': self.origin + '/',
                'X-Cubby-Session': self.state.token,
                'Content-Type': 'application/json',
            })
            resp = conn.getresponse()
            self.assertEqual(resp.status, 400)
            self.assertEqual(resp.getheader('Connection', '').lower(), 'close')
            resp.read()
        finally:
            conn.close()

    def test_offline_background_update_skips_without_spawning_install(self):
        from rocknix import server
        self.assertEqual(self.install()['phase'], 'installed')
        self.state.developer = False
        with patch.object(server.network.subprocess, 'check_output', side_effect=FileNotFoundError()), \
                patch.object(server.network, 'proc_local_addresses_only', return_value=True):
            status, body = self.request('POST', '/api/install', {'id': 'sample-game', 'update': True})
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body), {'skipped': True})
            fetch_status, _ = self.request('POST', '/api/feeds/fetch', {'url': 'https://play.cubbyarcade.com/catalog'})
            self.assertEqual(fetch_status, 400)

    def test_lazy_module_proxies_forward_unittest_mock_patching(self):
        import subprocess, sys
        check = (
            'from unittest.mock import patch\n'
            'with patch("runtime.file_manifest.argparse.ArgumentParser") as m1:\n'
            '    import runtime.file_manifest as fm\n'
            '    assert fm.argparse.ArgumentParser is m1\n'
            'with patch("runtime.catalog.urllib.request") as m2:\n'
            '    import runtime.catalog as cat\n'
            '    assert cat.urllib.request is m2\n'
        )
        subprocess.run([sys.executable, '-c', check], cwd=ROOT, check=True, timeout=10)

    def test_warm_core_scripts_and_single_game_fadvise_are_bounded_to_active_launch(self):
        from rocknix import server
        self.state.warm_core_scripts()
        for name in ('handheld-embed.js', 'profiles.js', 'link.js'):
            target = ROOT / 'runtime/core' / name
            self.assertIn(str(target), self.state._file_cache)
            self.assertEqual(self.state._file_cache[str(target)][1], target.read_bytes())
        self.assertEqual(self.install()['phase'], 'installed')
        hinted = []
        def record_advise(fd, offset, size, advice):
            self.assertEqual(advice, os.POSIX_FADV_WILLNEED)
            hinted.append((os.fstat(fd).st_ino, offset, size))
        self.state.active_game = 'sample-game'
        with patch.object(server.os, 'posix_fadvise', side_effect=record_advise):
            self.state.warm_game('sample-game')
            self.assertTrue(hinted)
            self.assertLessEqual(sum(size for _, _, size in hinted), 16 * 1024 * 1024)
            # Switching away or passing an unknown game id performs no further work.
            hinted.clear()
            self.state.active_game = 'other-game'
            self.state.warm_game('sample-game')
            self.assertEqual(hinted, [])
            self.state.active_game = 'missing-game'
            self.state.warm_game('missing-game')
            self.assertEqual(hinted, [])

class FeedIOTests(unittest.TestCase):
    def test_raw_feed_io_is_persistent_without_refresh_or_merge_policy(self):
        from rocknix import server
        with tempfile.TemporaryDirectory() as directory:
            state = State(ROOT, directory)
            urls = ['https://first.test/catalog', 'https://other.test/catalog']
            entries = list(state.catalog)
            # Fetches are independent; last-good caching is the shared core's job.
            with patch.object(server.catalog, 'load', side_effect=[entries, [], ValueError('bad')]):
                self.assertEqual(state.fetch_feed(urls[0]), entries)
                self.assertEqual(state.fetch_feed(urls[1]), [])
                with self.assertRaises(ValueError): state.fetch_feed(urls[0])
            self.assertEqual(state.fetched_feeds[urls[0]], entries)
            invalid = [dict(entries[0], manifest_url='https://bad.test/\\bad')]
            with patch.object(server.catalog, 'load', return_value=invalid):
                with self.assertRaises(ValueError): state.fetch_feed(urls[0])
            self.assertEqual(state.fetched_feeds[urls[0]], entries)
            saved = {'schema': 1, 'config': {'schema': 1, 'feeds': []},
                     'cache': {urls[0]: entries}, 'sources': {}}
            state.write_feed_state(saved)
            restarted = State(ROOT, directory)
            self.assertEqual(restarted.read_feed_state(), saved)
            self.assertEqual(restarted.fetched_feeds[urls[0]], entries)
            for url in ['http://first.test/catalog', 'https://u:p@first.test/catalog',
                        'https://first.test/#bad', 'https://first.test/\\bad']:
                with self.assertRaises(ValueError): state.fetch_feed(url)
            self.assertFalse(hasattr(server, 'watch_catalog'))
