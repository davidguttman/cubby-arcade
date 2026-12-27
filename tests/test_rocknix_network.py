"""No host networking: process and HTTP fixtures only."""
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch

from rocknix import network


class NetworkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_successful_connect_survives_stock_radio_boot_setting(self):
        import subprocess
        os_release = self.root / 'os-release'
        os_release.write_text('OS_NAME="ROCKNIX"\nOS_VERSION="20261101"\n')
        settings = {'wifi.enabled': '0'}
        calls = []
        def write_setting(argv, **kwargs):
            calls.append((argv, kwargs))
            settings['wifi.enabled'] = argv[-1]
            return subprocess.CompletedProcess(argv, 0)
        adapter = network.NetworkManager(profiles=self.root / 'profiles')
        adapter.command = lambda *args, **kwargs: ''
        adapter.scan = lambda: [{'ssid': 'Private home', 'bssid': 'AA:BB:CC:DD:EE:FF',
                                'security': 'WPA2', 'supported': True}]
        persist = network.persist_wifi_enabled
        with patch.object(network, 'persist_wifi_enabled', side_effect=lambda: persist(os_release)), \
             patch.object(network.subprocess, 'run', side_effect=write_setting), \
             patch.object(network, 'internet_available', return_value=True):
            self.assertTrue(adapter.connect('AA:BB:CC:DD:EE:FF', 'secret pass')['internet'])
        # Stock 080-network disables the radio at boot if this flag is zero.
        self.assertEqual(settings['wifi.enabled'], '1')
        self.assertEqual(calls[0][0], ['/usr/bin/rocknix-settings', '--command', 'write',
                                     '--key', 'wifi.enabled', '--value', '1'])
        self.assertNotIn('secret pass', repr(calls))
        self.assertNotIn('Private home', repr(calls))

    def test_native_setting_failure_does_not_report_persistent_connection(self):
        adapter = network.NetworkManager(profiles=self.root)
        calls = []
        adapter.command = lambda *args, **kwargs: calls.append(args) or ''
        adapter.scan = lambda: [{'ssid': 'Cafe', 'bssid': 'AA:BB:CC:DD:EE:FF',
                                'security': 'WPA2', 'supported': True}]
        with patch.object(network, 'persist_wifi_enabled', side_effect=network.NetworkError('unavailable')):
            with self.assertRaisesRegex(network.NetworkError, '^connection_failed$'):
                adapter.connect('AA:BB:CC:DD:EE:FF', 'secret pass')
        self.assertFalse(list(self.root.glob('*.nmconnection')))
        self.assertIn('delete', repr(calls))

    def test_native_setting_is_never_written_for_failed_connection(self):
        adapter = network.NetworkManager(profiles=self.root)
        adapter.scan = lambda: [{'ssid': 'Cafe', 'bssid': 'AA:BB:CC:DD:EE:FF',
                                'security': 'WPA2', 'supported': True}]
        adapter.command = lambda *args, **kwargs: (_ for _ in ()).throw(network.NetworkError('connection_failed'))
        with patch.object(network, 'persist_wifi_enabled') as persist:
            with self.assertRaises(network.NetworkError):
                adapter.connect('AA:BB:CC:DD:EE:FF', 'secret pass')
        persist.assert_not_called()

    def test_native_setting_skips_other_hosts_and_bounds_private_command_failure(self):
        import subprocess
        os_release = self.root / 'os-release'
        os_release.write_text('NAME="Other Linux"\n')
        with patch.object(network.subprocess, 'run') as run:
            network.persist_wifi_enabled(os_release)
        run.assert_not_called()
        os_release.write_text('OS_NAME="ROCKNIX"\n')
        for failure in [subprocess.CompletedProcess([], 1), OSError('private'),
                        subprocess.TimeoutExpired('private', 10)]:
            kwargs = {'side_effect': failure} if isinstance(failure, Exception) else {'return_value': failure}
            with patch.object(network.subprocess, 'run', **kwargs) as run:
                with self.assertRaisesRegex(network.NetworkError, '^unavailable$'):
                    network.persist_wifi_enabled(os_release)
                self.assertEqual(run.call_args.kwargs['stdout'], subprocess.DEVNULL)
                self.assertEqual(run.call_args.kwargs['stderr'], subprocess.DEVNULL)
                self.assertEqual(run.call_args.kwargs['timeout'], 10)

    def test_nmcli_escaped_fields_and_enterprise_rejection(self):
        rows = network.parse_scan('*:Cafe\\:One:AA\\:BB\\:CC\\:DD\\:EE\\:FF:82:WPA2\n'
                                  ':Enterprise:11\\:22\\:33\\:44\\:55\\:66:50:WPA2 802.1X\n')
        self.assertEqual(rows[0]['ssid'], 'Cafe:One')
        self.assertEqual(rows[0]['bssid'], 'AA:BB:CC:DD:EE:FF')
        self.assertTrue(rows[0]['supported'])
        self.assertFalse(rows[1]['supported'])

    def test_profile_has_private_permissions_secrets_not_argv_and_persists(self):
        adapter = network.NetworkManager(profiles=self.root)
        calls = []
        adapter.command = lambda *args, **kw: calls.append(args) or ''
        adapter.scan = lambda: [{'ssid': 'Cafe\\; x', 'bssid': 'AA:BB:CC:DD:EE:FF',
                                'security': 'WPA2', 'supported': True}]
        with patch.object(network, 'internet_available', return_value=True):
            result = adapter.connect('AA:BB:CC:DD:EE:FF', 'secret pass')
        self.assertTrue(result['internet'])
        profile, = list(self.root.glob('*.nmconnection'))
        self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
        self.assertIn(r'psk=secret\spass', profile.read_text())
        self.assertNotIn('secret pass', repr(calls))
        self.assertIn('connection.autoconnect', repr(calls))

    def test_joining_a_network_again_leaves_one_saved_login_for_it_and_touches_no_other(self):
        adapter = network.NetworkManager(profiles=self.root)
        calls = []
        adapter.command = lambda *args, **kw: calls.append(args) or ''
        home = 'ssid=' + ''.join(str(b) + ';' for b in b'Home')
        (self.root / 'cubby-11111111-1111-4111-8111-111111111111.nmconnection').write_text('[connection]\nid=old\n[wifi]\nmode=infrastructure\n' + home + '\n[wifi-security]\npsk=old\spassword\n')
        (self.root / 'cubby-22222222-2222-4222-8222-222222222222.nmconnection').write_text('[wifi]\nssid=' + ''.join(str(b) + ';' for b in b'Grandma') + '\n')
        (self.root / 'someone-elses.nmconnection').write_text('[wifi]\n' + home + '\n')
        (self.root / 'cubby-phone-setup.nmconnection').write_text('[wifi]\n' + home + '\n')
        adapter.scan = lambda: [{'ssid': 'Home', 'bssid': 'AA:BB:CC:DD:EE:FF', 'security': 'WPA2', 'supported': True}]
        with patch.object(network, 'internet_available', return_value=True):
            adapter.connect('AA:BB:CC:DD:EE:FF', 'new password')
        left = sorted(path.name for path in self.root.glob('*.nmconnection'))
        self.assertEqual(len(left), 4)
        self.assertNotIn('cubby-11111111-1111-4111-8111-111111111111.nmconnection', left, 'the earlier login for this network is gone')
        for kept in ('cubby-22222222-2222-4222-8222-222222222222.nmconnection', 'someone-elses.nmconnection', 'cubby-phone-setup.nmconnection'):
            self.assertIn(kept, left)
        self.assertIn(('connection', 'delete', 'uuid', '11111111-1111-4111-8111-111111111111'), calls)
        # A join that fails leaves the earlier, working login alone.
        (self.root / 'cubby-33333333-3333-4333-8333-333333333333.nmconnection').write_text('[wifi]\n' + home + '\n')
        def failing(*args, **kw):
            if args[:2] == ('--wait', '90'): raise network.NetworkError('connection_failed')
            return ''
        adapter.command = failing
        with self.assertRaises(network.NetworkError):
            adapter.connect('AA:BB:CC:DD:EE:FF', 'wrong password')
        self.assertTrue((self.root / 'cubby-33333333-3333-4333-8333-333333333333.nmconnection').exists())

    def test_connection_failure_removes_only_owned_profile_and_hides_secrets(self):
        adapter = network.NetworkManager(profiles=self.root)
        keep = self.root / 'adult.nmconnection'
        keep.write_text('old')
        adapter.scan = lambda: [{'ssid': 'Cafe', 'bssid': 'AA:BB:CC:DD:EE:FF',
                                'security': 'WPA2', 'supported': True}]
        def command(*args, **kw):
            if 'up' in args:
                raise network.NetworkError('connection_failed')
            return ''
        adapter.command = command
        with self.assertRaisesRegex(network.NetworkError, '^connection_failed$'):
            adapter.connect('AA:BB:CC:DD:EE:FF', 'secret pass')
        self.assertEqual(list(self.root.iterdir()), [keep])

    def test_captive_portal_does_not_complete_onboarding(self):
        manager = network.Onboarding(network.Simulation(), self.root)
        manager.adapter.online = False
        self.assertFalse(manager.finish()['complete'])
        self.assertFalse(manager.complete)
        manager.adapter.online = True
        self.assertTrue(manager.finish()['complete'])
        manager.adapter.online = False
        self.assertTrue(manager.status()['complete'])
        self.assertFalse(manager.status()['internet'])

    def test_bad_requests_cannot_be_shell_commands_or_change_unknown_network(self):
        adapter = network.NetworkManager(profiles=self.root)
        adapter.scan = lambda: []
        for request in [('$(touch evil)', 'secret pass'), ('AA:BB:CC:DD:EE:FF', 'x\nsecret')]:
            with self.assertRaises(network.NetworkError): adapter.connect(*request)
        manager = network.Onboarding(network.Simulation(), self.root)
        with self.assertRaises(network.NetworkError): manager.dispatch({'action': 'shell', 'command': 'id'})
        with self.assertRaises(network.NetworkError): manager.dispatch({'action': 'scan', 'extra': True})

    def test_generated_profile_is_accepted_by_real_nmcli_offline_parser(self):
        import shutil
        import subprocess
        executable = shutil.which('nmcli')
        if not executable:
            self.skipTest('nmcli offline parser not installed on development host')
        adapter = network.NetworkManager(profiles=self.root)
        adapter.scan = lambda: [{'ssid': 'Cafe ; unicode é', 'bssid': 'AA:BB:CC:DD:EE:FF',
                                'security': 'WPA2', 'supported': True}]
        adapter.command = lambda *args, **kwargs: ''
        with patch.object(network, 'internet_available', return_value=True):
            adapter.connect('AA:BB:CC:DD:EE:FF', r'secret \\; key')
        profile, = self.root.glob('*.nmconnection')
        result = subprocess.run([executable, '--offline', 'connection', 'modify', 'connection.id', 'fixture'],
                                input=profile.read_bytes(), capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, 'Offline NM parser rejected the generated profile')

    def test_tls_catalog_probe_rejects_portal_redirect_oversize_and_bad_json(self):
        import io
        def probe(data, status=200):
            response = io.BytesIO(data)
            response.status = status
            opener = type('Opener', (), {'open': lambda *_args, **_kwargs: response})()
            with patch.object(network, 'local_addresses_only', return_value=False), \
                    patch.object(network.urllib.request, 'build_opener', return_value=opener):
                return network.internet_available()
        self.assertFalse(probe(b'<html>Log in</html>'))
        self.assertFalse(probe(b'[]'))
        self.assertFalse(probe(b'{}'))
        self.assertFalse(probe(b' ' * (1024*1024+1)))
        self.assertFalse(probe(b'[{"id":"game","manifest_url":"https://example.test/manifest.json"}]', 302))
        self.assertTrue(probe(b'[{"id":"game","manifest_url":"https://example.test/manifest.json"}]'))
        with self.assertRaises(network.NetworkError):
            network.NoRedirect().redirect_request(None, None, 302, None, None, 'https://portal.invalid')

    def test_command_does_not_return_error_output_or_include_credentials_in_exceptions(self):
        import subprocess
        adapter = network.NetworkManager(profiles=self.root)
        error = subprocess.CompletedProcess(['nmcli'], 1, stdout=b'sensitive output', stderr=b'private')
        with patch.object(network.subprocess, 'run', return_value=error) as run:
            with self.assertRaisesRegex(network.NetworkError, '^connection_failed$'):
                adapter.command('device', 'status')
            self.assertEqual(run.call_args.kwargs['stderr'], subprocess.DEVNULL)
            self.assertEqual(run.call_args.kwargs['stdin'], subprocess.DEVNULL)


class Radio:
    """A radio that hosts or looks, never both, like the real one."""
    simulation = False

    def __init__(self, right='correct horse'):
        self.right, self.hosting, self.online, self.hosted, self.tried = right, False, False, [], []
        self.rows = [{'ssid': 'Home', 'bssid': '02:00:00:00:00:01', 'signal': 80, 'security': 'WPA2', 'supported': True, 'connected': False},
                     {'ssid': 'Office', 'bssid': '02:00:00:00:00:02', 'signal': 60, 'security': 'WPA2 802.1X', 'supported': False, 'connected': False}]

    def scan(self):
        if self.hosting:
            raise network.NetworkError('connection_failed')
        return self.rows

    def status(self):
        return {'internet': self.online, 'simulation': False}

    def host(self, password, ssid=None):
        self.hosting = True
        self.named = ssid
        self.hosted.append(password)
        return None  # no sockets in this test

    def unhost(self):
        self.hosting = False

    def connect(self, bssid, password):
        self.tried.append(bssid)
        if self.hosting or password != self.right:
            raise network.NetworkError('connection_failed')
        self.online = True
        return self.status()


class PhoneSetupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.radio = Radio()
        named = patch.object(network.socket, 'gethostname', return_value='cubby-ad0102ce5658')
        named.start(); self.addCleanup(named.stop)
        self.manager = network.Onboarding(self.radio, self.temp.name)
        self.phone = self.manager.phone

    def test_the_screen_gets_a_code_that_joins_a_phone_and_a_fresh_password_each_time(self):
        said = self.manager.dispatch({'action': 'phone-start'})
        self.assertEqual(said['phone'], 'hosting')
        # The network is this Cubby's own: the end of its serial, so two new ones in a house differ.
        self.assertEqual((said['ssid'], self.radio.named), ('Cubby-5658', 'Cubby-5658'))
        self.assertEqual(said['code'], 'WIFI:T:WPA;S:Cubby-5658;P:%s;;' % self.radio.hosted[0])
        self.assertEqual([network.setup_ssid(name) for name in ('cubby-0123456789ab', 'rocknix', 'cubby-XYZ')], ['Cubby-89AB', 'Cubby-Setup', 'Cubby-Setup'])
        self.assertRegex(self.radio.hosted[0], r'^[a-z]+-[a-z]+-\d{4}$')
        self.assertEqual(self.manager.dispatch({'action': 'phone-status'})['code'], said['code'])
        self.assertNotIn('error', said)  # HostClient reads an 'error' key as a failed request
        self.manager.dispatch({'action': 'phone-stop'})
        self.assertFalse(self.radio.hosting)
        self.assertNotIn('code', self.manager.dispatch({'action': 'phone-status'}))
        self.manager.dispatch({'action': 'phone-start'})
        self.assertEqual(len(self.radio.hosted), 2)

    def test_the_page_lists_only_networks_a_cubby_can_join_and_escapes_their_names(self):
        self.radio.rows.append(dict(self.radio.rows[0], ssid='<b>&"x', bssid='02:00:00:00:00:03'))
        self.phone.start()
        page = self.phone.page().decode()
        self.assertIn('value="Home" checked', page)
        self.assertNotIn('Office', page)
        self.assertIn('&lt;b&gt;&amp;&quot;x', page)
        self.assertNotIn(self.radio.hosted[0], page)

    def test_the_right_password_joins_finishes_setup_and_stops_hosting(self):
        self.phone.start()
        self.assertTrue(self.phone.chosen('Home', 'correct horse', delay=0))
        self.assertFalse(self.phone.chosen('Home', 'again', delay=0))  # one attempt at a time
        for _ in range(200):
            if self.phone.state == 'joined': break
            time.sleep(.01)
        self.assertEqual(self.phone.describe()['phone'], 'joined')
        self.assertFalse(self.radio.hosting)
        self.assertTrue(self.manager.complete)
        self.assertEqual(self.radio.tried, ['02:00:00:00:00:01'])

    def test_the_screen_hears_each_step_of_a_join_and_none_after_it(self):
        self.phone.start()
        self.assertNotIn('step', self.phone.describe())
        said, scan, connect, finish = [], self.radio.scan, self.radio.connect, self.manager.finish
        def heard(work):
            def run(*args):
                said.append(self.phone.describe().get('step'))
                return work(*args)
            return run
        self.radio.scan, self.radio.connect, self.manager.finish = heard(scan), heard(connect), heard(finish)
        self.phone.state, self.phone.step = 'joining', 'finding'
        self.phone.join('Home', 'correct horse', 0, sleep=lambda _: None)
        self.assertEqual(said, ['finding', 'connecting', 'checking'])
        self.assertNotIn('step', self.phone.describe())

    def test_a_wrong_password_brings_the_setup_network_back_saying_so(self):
        self.phone.start()
        self.phone.join('Home', 'wrong', 0, sleep=lambda _: None)
        said = self.phone.describe()
        self.assertEqual((said['phone'], said['retry']), ('hosting', True))
        self.assertTrue(self.radio.hosting)
        self.assertFalse(self.manager.complete)
        self.assertIn('didn’t work', self.phone.page().decode())
        self.assertEqual(self.radio.hosted[0], self.radio.hosted[1])  # the same code still joins the phone

    def test_set_up_later_ends_first_time_setup_without_wifi_and_stops_hosting(self):
        self.phone.start()
        self.assertEqual(self.manager.dispatch({'action': 'skip'}), {'internet': False, 'complete': True, 'simulation': False})
        self.assertTrue(self.manager.complete)
        self.assertFalse(self.radio.hosting)
        self.assertEqual(self.phone.state, 'off')

    def test_a_network_the_cubby_did_not_find_is_refused_and_the_controller_ends_phone_setup(self):
        self.phone.start()
        self.assertFalse(self.phone.chosen('Elsewhere', 'x', delay=0))
        self.assertFalse(self.phone.chosen('Office', 'x', delay=0))
        self.assertEqual(self.manager.dispatch({'action': 'scan'})['networks'], self.radio.rows)
        self.assertEqual(self.phone.state, 'off')
        with self.assertRaises(network.NetworkError):
            self.manager.dispatch({'action': 'phone-start', 'ssid': 'x'})

    def test_real_sign_in_page_answers_any_address_and_takes_the_form(self):
        import urllib.request
        self.phone.start()
        server = network.SetupServer(('127.0.0.1', 0), network.SetupHandler)
        server.setup = self.phone
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
        base = 'http://127.0.0.1:%d' % server.server_port
        for path in ('/', '/hotspot-detect.html', '/generate_204'):
            with urllib.request.urlopen(base + path, timeout=5) as reply:
                self.assertEqual(reply.status, 200)
                self.assertIn(b'Pick your home Wi-Fi', reply.read())
        with patch.object(self.phone, 'chosen', return_value=True) as chosen:
            with urllib.request.urlopen(base + '/join', data=b'ssid=Home&password=a+b%26c', timeout=5) as reply:
                self.assertIn('Joining'.encode(), reply.read())
        chosen.assert_called_once_with('Home', 'a b&c')
        with urllib.request.urlopen(base + '/join', data=b'x' * 4000, timeout=5) as reply:
            self.assertIn(b'Pick your home Wi-Fi', reply.read())

    def test_a_cubby_whose_radio_has_never_been_on_waits_for_it_before_looking_or_hosting(self):
        manager = network.NetworkManager(Path(self.temp.name) / 'profiles', Path(self.temp.name) / 'setup')
        states, calls, slept = iter(['unavailable', 'unavailable', 'disconnected']), [], []
        def command(*arguments, timeout=20):
            calls.append(arguments)
            if arguments[:3] == ('-t', '-f', 'DEVICE,TYPE,STATE'):
                return 'lo:loopback:unmanaged\nwlan0:wifi:%s\n' % next(states)
            return ''
        with patch.object(manager, 'command', side_effect=command):
            self.assertEqual(manager.ready(sleep=slept.append), 'wlan0')
        self.assertEqual(calls[0], ('radio', 'wifi', 'on'))
        self.assertEqual(slept, [1, 1], 'waited while the device was not usable')
        with patch.object(manager, 'command', side_effect=lambda *a, **k: 'wlan0:wifi:unavailable\n' if a[:1] == ('-t',) else ''):
            with self.assertRaises(network.NetworkError):
                manager.ready(sleep=lambda _: None, tries=3)
        # Starting phone setup readies the radio first, and looks again when the first look is empty.
        order, looks = [], iter([[], self.radio.rows])
        self.radio.ready = lambda: order.append('ready')
        self.radio.scan = lambda: (order.append('scan'), next(looks))[1]
        with patch.object(network.time, 'sleep', lambda _: None):
            said = self.phone.start()
        self.assertEqual(order, ['ready', 'scan', 'scan'])
        self.assertEqual(said['phone'], 'hosting')
        self.assertIn('value="Home"', self.phone.page().decode())

    def test_setup_network_profile_is_private_keeps_its_password_out_of_argv_and_is_removed(self):
        calls = []
        manager = network.NetworkManager(Path(self.temp.name) / 'profiles', Path(self.temp.name) / 'setup')
        def command(*arguments, timeout=20):
            calls.append(arguments)
            return ('wlan0:wifi:disconnected\n' if 'DEVICE,TYPE,STATE' in arguments else 'wlan0:wifi\n') if 'status' in arguments else ''
        started = Mock()
        with patch.object(manager, 'command', side_effect=command):
            self.assertEqual(manager.host('amber-fern-1234', run=started, ssid='Cubby-5658'), '10.42.0.1')
            profile = Path(self.temp.name) / 'profiles/cubby-phone-setup.nmconnection'
            text = profile.read_text()
            self.assertEqual(profile.stat().st_mode & 0o777, 0o600)
            self.assertIn('ssid=' + ''.join(str(b) + ';' for b in b'Cubby-5658'), text)
            self.assertIn('mode=ap', text); self.assertIn('psk=amber-fern-1234', text); self.assertIn('autoconnect=false', text)
            self.assertFalse(any('amber-fern-1234' in part for call in calls for part in call))
            self.assertEqual(started.call_args.args[0][:2], ['/usr/bin/busybox', 'udhcpd'])
            manager.unhost()
        self.assertFalse(profile.exists())
        started.return_value.terminate.assert_called_once()


class FactoryResetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name) / 'cubby'
        self.state = self.base / 'state'
        (self.state / 'profile/wpe').mkdir(parents=True)
        (self.state / 'games/trail-mix').mkdir(parents=True)
        (self.state / 'profile/wpe/localstorage').write_text('players, saves, paired phones')
        (self.state / 'network-onboarded.json').write_text('{"schema": 1, "complete": true}')
        (self.base / 'updates').mkdir()
        (self.base / 'updates/record.json').write_text('{"sequence": 680001}')
        self.profiles = Path(self.temp.name) / 'profiles'
        self.profiles.mkdir()
        for name in ('cubby-11111111-1111-4111-8111-111111111111', 'cubby-phone-setup', 'someone-elses'):
            (self.profiles / (name + '.nmconnection')).write_text('[wifi]\n')
        self.adapter = network.NetworkManager(self.profiles)
        self.calls = []
        self.adapter.command = lambda *args, **kw: self.calls.append(args) or ''

    def test_asking_only_leaves_a_mark_and_restarts_so_nothing_is_erased_under_the_running_session(self):
        manager = network.Onboarding(network.Simulation(), self.state)
        ran = []
        with patch.object(network.threading, 'Timer', lambda delay, fn, args: Mock(start=lambda: ran.append(args))):
            self.assertEqual(network.request_factory_reset(manager), {'accepted': True})
        self.assertEqual(ran, [('reboot',)])
        self.assertTrue((self.base / 'factory-reset').is_file())
        self.assertTrue((self.state / 'profile/wpe/localstorage').exists(), 'still there until the next start')

    def test_the_next_start_erases_what_a_family_put_there_and_keeps_cubbys_own_software(self):
        self.assertFalse(network.finish_factory_reset(self.state, self.adapter), 'no mark, nothing touched')
        self.assertTrue((self.state / 'games/trail-mix').exists())
        (self.base / 'factory-reset').write_text('1\n')
        self.assertTrue(network.finish_factory_reset(self.state, self.adapter, sleep=lambda _: None))
        self.assertEqual(list(self.state.iterdir()), [], 'players, saves, games, paired phones and the setup mark')
        self.assertEqual(sorted(path.name for path in self.profiles.iterdir()), ['someone-elses.nmconnection'], 'only the Wi-Fi logins Cubby made')
        self.assertIn(('connection', 'delete', 'uuid', '11111111-1111-4111-8111-111111111111'), self.calls)
        self.assertTrue((self.base / 'updates/record.json').exists(), 'the installed version is not forgotten')
        self.assertFalse((self.base / 'factory-reset').exists(), 'once: the next start is an ordinary one')
        self.assertFalse(network.Onboarding(network.Simulation(), self.state).complete, 'so first-time setup opens')

    def test_a_network_manager_that_is_not_ready_does_not_keep_the_logins(self):
        (self.base / 'factory-reset').write_text('1\n')
        def refuse(*args, **kw): raise network.NetworkError('unavailable')
        self.adapter.command = refuse
        self.assertTrue(network.finish_factory_reset(self.state, self.adapter, sleep=lambda _: None))
        self.assertEqual(sorted(path.name for path in self.profiles.iterdir()), ['someone-elses.nmconnection'])


class NetworkHttpTests(unittest.TestCase):
    def setUp(self):
        import threading
        from rocknix.server import State, make_server
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.manager = network.Onboarding(network.Simulation(), self.root)
        self.state = State(Path(__file__).resolve().parents[1], self.root, self.manager)
        self.server = make_server(self.state, 0)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.shutdown)
        self.origin = 'http://127.0.0.1:' + str(self.server.server_address[1])

    def request(self, method, path, body=None, **headers):
        import http.client
        defaults = {'Origin': self.origin, 'Referer': self.origin + '/adult/network',
                    'Content-Type': 'application/json', 'X-Cubby-Session': self.state.adult_token}
        defaults.update(headers)
        client = http.client.HTTPConnection(*self.server.server_address, timeout=5)
        client.request(method, path, json.dumps(body) if body is not None else None, headers=defaults)
        response = client.getresponse()
        result = response.status, dict(response.getheaders()), response.read()
        client.close()
        return result

    def test_headphones_have_a_separate_adult_session_route(self):
        referer = self.origin + '/adult/headphones'
        status, headers, page = self.request('GET', '/adult/headphones')
        self.assertEqual(status, 200)
        self.assertEqual(headers['X-Frame-Options'], 'DENY')
        self.assertIn(self.state.adult_token.encode(), page)
        self.assertIn(b'/rocknix/gamepad.js', page)
        for name in ('headphones.js', 'headphones.css'):
            self.assertEqual(self.request('GET', '/adult/' + name)[0], 200)
        self.assertEqual(self.request('GET', '/runtime/native/rg353v/headphones.py')[0], 404)
        scan = {'action': 'scan'}
        body = {'action': 'headphones', 'request': scan}
        client = self.state.network = Mock()
        client.dispatch.return_value = {'headphones': {'busy': 'scan', 'error': None}}
        for wrong in [{'Referer': self.origin + path} for path in
                      ('/adult/network', '/adult/updates', '/', '/games/demo/index.html')] + [
                      {'Origin': 'http://other.test'}, {'X-Cubby-Session': self.state.token}]:
            self.assertEqual(self.request('POST', '/api/headphones', scan,
                                           **{'Referer': referer, **wrong})[0], 403)
        self.assertEqual(self.request('POST', '/api/network', body)[0], 400)
        self.state.active_game = 'demo'
        self.assertEqual(self.request('POST', '/api/headphones', scan, Referer=referer)[0], 409)
        client.dispatch.assert_not_called()
        self.state.active_game = None
        status, headers, data = self.request('POST', '/api/headphones', scan, Referer=referer)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data), {'busy': 'scan', 'error': None})
        client.dispatch.assert_called_once_with(body)
        self.assertFalse(self.state.network_busy)

    def test_headphone_indicator_only_reports_an_active_audio_route(self):
        client = self.state.network = Mock()
        address = '11:22:33:44:55:66'
        status = {'devices': [{'name': 'Private', 'address': address, 'paired': True}],
                  'preferred': address, 'active': None}
        client.dispatch.return_value = {'headphones': status}
        path = '/api/headphones/status'
        self.assertEqual(self.request('GET', path, Host='evil.example')[0], 403)
        client.dispatch.assert_not_called()
        for active, connected in [(None, False), (address, True), (True, False), ('', False)]:
            status['active'] = active
            code, _, data = self.request('GET', path + '?action=scan', Referer=self.origin + '/',
                                         **{'X-Cubby-Session': ''})
            self.assertEqual(code, 200)
            self.assertEqual(json.loads(data), {'connected': connected})
            client.dispatch.assert_called_once_with({'action': 'headphones', 'request': {'action': 'status'}})
            client.dispatch.reset_mock()
        self.assertNotEqual(self.request('POST', path, {'action': 'scan'})[0], 200)
        client.dispatch.assert_not_called()

    def test_headphone_indicator_hides_when_helper_unavailable(self):
        client = self.state.network = Mock()
        client.dispatch.side_effect = [network.NetworkError('unavailable'), {}, {'headphones': None}]
        for _ in range(3):
            self.assertEqual(json.loads(self.request('GET', '/api/headphones/status')[2]), {'connected': False})
        self.state.network = None
        self.assertEqual(json.loads(self.request('GET', '/api/headphones/status')[2]), {'connected': False})

    def test_network_reply_is_sent_only_after_the_busy_flag_clears(self):
        from rocknix.server import Handler
        seen = []
        original = Handler.json_response
        def spy(handler, value, status=200):
            seen.append(self.state.network_busy)
            original(handler, value, status)
        with patch.object(Handler, 'json_response', spy):
            self.assertEqual(self.request('POST', '/api/network', {'action': 'status'})[0], 200)
        self.assertEqual(seen, [False])

    def test_first_run_cannot_bypass_with_play_or_game_url_and_offline_reboot_allowed(self):
        for path in ['/', '/play', '/runtime/index.html', '/games/demo/0.1/index.html']:
            status, headers, _ = self.request('GET', path)
            self.assertEqual(status, 303)
            self.assertEqual(headers['Location'], '/adult/network')
        status, headers, page = self.request('GET', '/adult/network')
        self.assertEqual(status, 200)
        self.assertEqual(headers['Cache-Control'], 'no-store')
        self.assertEqual(headers['X-Frame-Options'], 'DENY')
        self.assertIn(self.state.adult_token.encode(), page)
        self.assertEqual(self.request('POST', '/api/network', {'action': 'finish'})[0], 200)
        self.assertTrue(self.state.onboarding_required)
        self.assertEqual(self.request('POST', '/api/network', {'action': 'connect',
                         'bssid': '02:00:00:00:00:01', 'password': 'cubby-test'})[0], 200)
        self.assertEqual(self.request('POST', '/api/network', {'action': 'finish'})[0], 200)
        self.assertFalse(self.state.onboarding_required)
        self.manager.adapter.online = False
        status, _, page = self.request('GET', '/')
        self.assertEqual(status, 200)
        self.assertNotIn(self.state.adult_token.encode(), page)

    def test_game_token_cross_site_iframe_and_invalid_operations_rejected(self):
        for headers in [dict(Referer=self.origin + '/games/demo/index.html'),
                        {'X-Cubby-Session': self.state.token}, dict(Origin='http://evil.test')]:
            self.assertEqual(self.request('POST', '/api/network', {'action': 'scan'}, **headers)[0], 403)
        for body in [{'action': 'shell'}, {'action': 'scan', 'extra': 'bad'}]:
            self.assertEqual(self.request('POST', '/api/network', body)[0], 400)
        self.state.active_game = 'demo'
        self.assertEqual(self.request('POST', '/api/network', {'action': 'connect',
                         'bssid': '02:00:00:00:00:01', 'password': 'cubby-test'})[0], 409)


class HostSocketTests(unittest.TestCase):
    def test_real_unix_request_protocol_and_private_listener(self):
        import threading
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'socket'
            manager = network.Onboarding(network.Simulation(), directory)
            with network.HostServer(str(path), network.HostHandler) as server:
                server.manager = manager
                server.allowed_uid = os.geteuid()
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    client = network.HostClient(str(path))
                    self.assertTrue(client.dispatch({'action': 'scan'})['simulation'])
                    with self.assertRaisesRegex(network.NetworkError, '^invalid_request$'):
                        client.dispatch({'action': 'shell', 'command': 'id'})
                    self.assertFalse(client.dispatch({'action': 'finish'})['complete'])
                    client.dispatch({'action': 'connect', 'bssid': '02:00:00:00:00:01', 'password': 'cubby-test'})
                    self.assertTrue(client.dispatch({'action': 'finish'})['complete'])
                    with patch('rocknix.network.threading.Timer') as timer:
                        self.assertEqual(client.dispatch({'action': 'power', 'mode': 'reboot'}), {'accepted': True})
                        timer.assert_called_once_with(.3, network.run_power, ('reboot',))
                        timer.return_value.start.assert_called_once_with()
                        for request in ({'action': 'power'}, {'action': 'power', 'mode': 'halt'},
                                        {'action': 'power', 'mode': 'reboot', 'force': True}):
                            with self.assertRaisesRegex(network.NetworkError, '^invalid_request$'):
                                client.dispatch(request)
                        timer.assert_called_once()
                finally:
                    server.shutdown()
                    thread.join()

    def test_power_runs_only_the_named_systemctl_verb(self):
        with patch('rocknix.network.subprocess.run') as run:
            run.return_value.returncode = 0
            network.run_power('poweroff')
        self.assertEqual(run.call_args.args[0], ['/usr/bin/systemctl', '--no-block', 'poweroff'])

if __name__ == '__main__': unittest.main()
