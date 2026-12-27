"""Headphone policy with simulated radio and audio; no host pairing or playback."""
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, call, patch

from rocknix import network
from runtime.native.rg353v import headphones

ROOT = Path(__file__).resolve().parents[1]
A, B = '11:22:33:44:55:66', 'AA:BB:CC:DD:EE:FF'


class HeadphonesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.state = Path(tmp.name) / "state"
        self.state.mkdir()
        self.radio = Mock()
        self.radio.scan.return_value = {A: 'Blue cans', B: 'Pods'}
        self.radio.paired.return_value = {}
        self.radio.connected.return_value = False
        self.audio = Mock()
        self.audio.route.side_effect = lambda preferred: preferred
        self.manager = self.make()

    def make(self):
        return headphones.Headphones(self.state, self.radio, self.audio)

    def do(self, action, address=None):
        request = {'action': action}
        if address is not None:
            request['address'] = address
        reply = self.manager.dispatch(request)
        self.assertEqual(reply['busy'], action)
        self.manager.step()
        reply = self.manager.dispatch({'action': 'status'})
        self.assertIsNone(reply['busy'])
        return reply

    def pair(self, address=A):
        self.do('scan')
        reply = self.do('pair', address)
        self.assertEqual(reply['active'], address)
        self.assertEqual(reply['preferred'], address)
        self.assertIsNone(reply['error'])
        self.assertIn({'name': 'Blue cans', 'address': A, 'paired': True}, reply['devices'])

    def test_unconfigured_device_never_touches_either_service(self):
        self.manager.step()
        self.assertEqual(self.manager.dispatch({'action': 'status'})['devices'], [])
        self.assertFalse(self.radio.mock_calls)
        self.assertFalse(self.audio.mock_calls)

    def test_only_current_scan_or_saved_addresses_are_accepted(self):
        for body in [[], {'action': ['scan']}, {'action': 'status', 'extra': 1}, {'action': 'run'},
                     {'action': 'pair', 'address': A}, {'action': 'forget', 'address': A},
                     {'action': 'connect', 'address': A}, {'action': 'connect', 'address': []}]:
            with self.assertRaises(ValueError):
                self.manager.dispatch(body)
        self.manager.dispatch({'action': 'scan'})
        with self.assertRaisesRegex(ValueError, 'busy'):
            self.manager.dispatch({'action': 'speaker'})
        self.manager.step()
        with self.assertRaises(ValueError):
            self.manager.dispatch({'action': 'connect', 'address': A})
        self.radio.scan.return_value = {}
        self.do('scan')
        with self.assertRaises(ValueError):
            self.manager.dispatch({'action': 'pair', 'address': A})

    def test_reconnect_after_reboot_and_disconnect_then_stay_on_speaker(self):
        self.pair()
        self.radio.paired.return_value = {A: 'Blue cans'}
        self.radio.reset_mock()
        self.audio.route.side_effect = [None, A]
        self.manager = self.make()
        self.manager.step()
        self.radio.connect.assert_called_once_with(A)
        self.assertEqual(self.manager.dispatch({'action': 'status'})['active'], A)
        self.audio.route.side_effect = lambda _: None
        self.manager.step()
        status = self.manager.dispatch({'action': 'status'})
        self.assertIsNone(status['active'])
        self.assertEqual(status['preferred'], A)
        self.audio.route.side_effect = lambda preferred: preferred
        self.manager.step()
        self.assertEqual(self.manager.dispatch({'action': 'status'})['active'], A)
        self.assertIsNone(self.do('speaker')['preferred'])
        self.radio.reset_mock()
        self.manager = self.make()
        self.manager.step()
        self.radio.connect.assert_not_called()
        self.assertEqual(self.do('connect', A)['active'], A)

    def test_lost_route_is_visible_before_slow_bluetooth_operations_finish(self):
        self.pair()
        during = []

        def read_during_radio_call(address):
            during.append(self.manager.dispatch({'action': 'status'})['active'])

        self.radio.connect.side_effect = read_during_radio_call
        self.radio.disconnect.side_effect = read_during_radio_call
        self.radio.forget.side_effect = read_during_radio_call
        self.audio.route.side_effect = lambda _: None
        self.manager.step()  # Lost the sink; retry while the headset is still preferred.
        self.audio.route.side_effect = lambda preferred: preferred
        self.manager.step()
        self.do('speaker')
        self.do('connect', A)
        self.do('forget', A)
        self.assertEqual(during, [None, None, None])

    def test_failed_connection_keeps_bond_and_retries_without_busy_loop(self):
        self.radio.connect.side_effect = OSError()
        self.audio.route.side_effect = lambda _: None
        self.do('scan')
        reply = self.do('pair', A)
        self.assertEqual(reply['preferred'], A)
        self.assertIsNone(reply['active'])
        self.assertEqual(reply['error'], 'connect_failed')
        self.manager.step()
        self.radio.connect.assert_called_once_with(A)
        self.assertIsNone(self.do('speaker')['preferred'])

    def test_sleep_pauses_routing_and_radio_until_awake(self):
        self.pair()
        self.manager = self.make()
        self.radio.reset_mock()
        self.audio.reset_mock()
        with patch.object(headphones, 'sleeping', return_value=True):
            self.manager.step()
        self.assertFalse(self.radio.mock_calls)
        self.assertFalse(self.audio.mock_calls)

    def test_forget_only_the_chosen_bond_and_reset_only_cubby_bonds(self):
        self.pair()
        self.radio.paired.return_value = {A: 'Blue cans'}
        self.pair(B)
        self.radio.paired.return_value = {A: 'Blue cans', B: 'Pods'}
        self.radio.forget.side_effect = OSError()
        self.assertEqual(self.do('forget', A)['error'], 'forget_failed')
        self.radio.forget.side_effect = None
        self.assertEqual(self.do('forget', A)['active'], B)
        self.radio.forget.assert_called_with(A)
        self.manager = self.make()
        self.assertEqual([x['address'] for x in self.manager.dispatch({'action':'status'})['devices']], [B])
        mark = self.state.parent / 'factory-reset'
        mark.touch()
        self.radio.reset_mock()
        with patch.object(network, 'headphone_manager', side_effect=AssertionError("blocked boot")):
            network.finish_factory_reset(self.state, Mock())
        self.assertFalse(list(self.state.iterdir()))
        self.assertFalse(mark.exists())
        job = self.state.parent / 'headphones-reset.json'
        self.assertEqual(json.loads(job.read_text()), [B])
        # A missing controller cannot stall a reset. Retry when it becomes available.
        self.radio.enable.side_effect = OSError()
        self.manager = self.make()
        self.manager.step()
        self.assertTrue(job.exists())
        self.radio.enable.side_effect = None
        self.manager.step()
        self.radio.forget.assert_called_once_with(B)
        self.assertFalse(job.exists())

    def test_cannot_leave_a_new_bond_if_preference_write_fails(self):
        self.do('scan')
        with patch.object(self.manager, '_save', side_effect=OSError()):
            reply = self.do('pair', A)
        self.assertEqual(reply['error'], 'pair_failed')
        self.assertFalse(reply['devices'][0]['paired'])
        self.radio.pair.assert_not_called()

    def test_interrupted_pair_is_recovered_without_adopting_other_bluez_bonds(self):
        self.do('scan')
        self.radio.pair.side_effect = SystemExit
        with self.assertRaises(SystemExit):
            self.do('pair', A)
        self.radio.paired.return_value = {A: 'Blue cans', B: 'Unrelated'}
        self.manager = self.make()
        self.manager.step()
        reply = self.manager.dispatch({'action': 'status'})
        self.assertEqual(reply['devices'], [{'address': A, 'name': 'Blue cans', 'paired': True}])
        self.assertIsNone(reply['preferred'])
        self.assertEqual(self.do('forget', A)['devices'], [])

    def test_last_forget_does_not_strand_an_unavailable_speaker(self):
        self.pair()
        self.audio.route.side_effect = OSError()
        reply = self.do('forget', A)
        self.assertEqual(reply['error'], 'forget_failed')
        self.radio.forget.assert_not_called()
        self.audio.forget.assert_not_called()
        self.audio.route.side_effect = lambda key: key
        self.assertIsNone(self.do('forget', A)['active'])
        self.audio.forget.assert_called_once_with(A)

    def test_manual_switch_samples_volume_before_disconnect(self):
        self.pair()
        calls = Mock()
        calls.attach_mock(self.radio, 'radio')
        calls.attach_mock(self.audio, 'audio')
        self.do('speaker')
        self.assertLess(calls.mock_calls.index(call.audio.route(None)),
                        calls.mock_calls.index(call.radio.disconnect(A)))

    def test_packaged_helper_loads_standalone(self):
        service = network.headphone_manager(self.state)
        self.assertEqual(service.dispatch({'action': 'status'})['devices'], [])

    def test_failed_scan_and_pair_are_recoverable(self):
        self.radio.scan.side_effect = OSError()
        self.assertEqual(self.do('scan')['error'], 'scan_failed')
        self.radio.scan.side_effect = None
        self.do('scan')
        self.radio.pair.side_effect = OSError()
        reply = self.do('pair', A)
        self.assertEqual(reply['error'], 'pair_failed')
        self.assertIsNone(reply['preferred'])
        self.radio.pair.side_effect = None
        self.pair()

    def test_real_native_socket_does_not_block_during_scan(self):
        release = threading.Event()
        def slow():
            release.wait(5)
            return {}
        self.radio.scan.side_effect = slow
        with network.HostServer(str(self.state/'socket'), network.HostHandler) as server:
            server.allowed_uid = os.geteuid()
            server.headphones = self.manager
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            self.manager.start()
            try:
                client = network.HostClient(str(self.state/'socket'))
                for action in ['scan', 'status']:
                    reply = client.dispatch({'action': 'headphones', 'request': {'action': action}})
                    self.assertEqual(reply['headphones']['busy'], 'scan')
                with self.assertRaisesRegex(network.NetworkError, 'invalid_request'):
                    client.dispatch({'action': 'headphones', 'request': {'action': 'power'}})
            finally:
                release.set()
                self.manager.stop()
                server.shutdown()
                thread.join()

    def test_both_update_layouts_ship_all_components(self):
        from rocknix.update_release import app_entries, platform_entries
        for entries in (app_entries, platform_entries):
            files = dict(entries(ROOT))
            for module in ('headphones', 'headphone_radio', 'headphone_audio'):
                self.assertIn('runtime/native/rg353v/' + module + '.py', files.keys())
            for ext in ('html', 'js', 'css'):
                self.assertIn('rocknix/adult/headphones.' + ext, files.keys())
