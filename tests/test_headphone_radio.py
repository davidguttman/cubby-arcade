"""ROCKNIX BlueZ command contract, without an adapter or real D-Bus calls."""
import json
import subprocess
import unittest
from unittest.mock import patch

from runtime.native.rg353v.headphone_radio import Radio, RadioError

HEADSET = '10:20:30:40:50:60'
BUDS = 'AA:BB:CC:DD:EE:FF'
SINK = '0000110b-0000-1000-8000-00805f9b34fb'
SAVED = 'INFO: Bluetooth configuration backed up to /storage/roms/backups/bluetooth.tar\n'
SOURCE = '0000110a-0000-1000-8000-00805f9b34fb'


def inventory(*devices, powered=True, discoverable=False, pairable=False):
    # busctl --json=short GetManagedObjects returns one object dictionary,
    # with each variant property wrapped individually.
    def variants(props):
        return {k: {'data': value} for k, value in props.items()}

    objects = {'/org/bluez/hci0': {'org.bluez.Adapter1': variants(
        dict(Powered=powered, Discoverable=discoverable, Pairable=pairable))}}
    for device in devices:
        path = '/org/bluez/hci0/dev_' + device['Address'].replace(':', '_')
        objects[path] = {'org.bluez.Device1': variants(device)}
    return json.dumps({'type': 'a{oa{sa{sv}}}', 'data': [objects]})


def headset(**props):
    return dict({'Address': HEADSET, 'Alias': 'Ear Candy', 'Class': 0x240418,
                 'Paired': False}, **props)


class RadioTests(unittest.TestCase):
    def setUp(self):
        self.radio = Radio()
        mock = patch('runtime.native.rg353v.headphone_radio.subprocess.run')
        self.run = mock.start()
        self.addCleanup(mock.stop)
        self.calls = []

    def replies(self, *results):
        replies = iter(results)

        def run(argv, *, timeout, **kwargs):
            self.assertTrue(0 < timeout <= 25)
            self.assertNotIn('shell', kwargs)
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
            self.assertTrue(argv[0].startswith('/usr/bin/'))
            self.calls.append((argv[0].split('/')[-1], *argv[1:]))
            reply = next(replies)
            if isinstance(reply, BaseException):
                raise reply
            return subprocess.CompletedProcess(argv, 0, reply.encode())
        self.run.side_effect = run

    def test_enable_starts_service_on_demand_and_never_advertises(self):
        self.replies(subprocess.CalledProcessError(1, 'busctl'), '',
                     inventory(powered=False, discoverable=True, pairable=True), '', '', '',
                     inventory())
        self.radio.enable()
        self.assertEqual(self.calls[1], ('systemctl', 'start', 'bluetooth.service'))
        self.assertIn(('bluetoothctl', 'power', 'on'), self.calls)
        self.assertIn(('bluetoothctl', 'discoverable', 'off'), self.calls)
        self.assertIn(('bluetoothctl', 'pairable', 'off'), self.calls)
        self.radio.enable()
        self.assertEqual(len(self.calls), 7)
        self.assertEqual(self.calls[-1][0], 'busctl')

    def test_scan_shows_fresh_stereo_and_headset_candidates_not_phones_or_gamepads(self):
        phone, pad, stale = '00:00:00:00:00:01', '00:00:00:00:00:02', '00:00:00:00:00:03'
        scan = (f'[NEW] Device {stale} Old\nDiscovery started\n'
                f'[\033[0;92mNEW\033[0m] Device {HEADSET} Ear Candy\n'
                f'[CHG] Device {BUDS} RSSI: -49\n[NEW] Device {phone} Phone\n'
                f'[NEW] Device {pad} Gamepad\n')
        self.replies(scan, inventory(
            headset(), dict(Address=BUDS, Name='In-ear\nBuds', Icon='audio-headset'),
            dict(Address=phone, Icon='phone', UUIDs=[SOURCE]),
            dict(Address=pad, Class=0x2508, Icon='input-gaming'),
            headset(Address=stale)))
        self.assertEqual(self.radio.scan(), {HEADSET: 'Ear Candy', BUDS: 'In-ear Buds'})
        self.assertEqual(self.calls[0], ('bluetoothctl', '--timeout', '10', 'scan', 'bredr'))

    def test_failed_discovery_is_not_a_successful_empty_list(self):
        self.replies('Failed to start discovery: org.bluez.Error.Failed\n')
        with self.assertRaises(RadioError):
            self.radio.scan()

    def test_list_only_paired_audio_sinks_and_check_connection(self):
        devices = inventory(headset(Paired=True, Connected=True, UUIDs=[SINK]),
                            dict(Address=BUDS, Paired=True, UUIDs=[SOURCE]))
        self.replies(devices, devices, inventory())
        self.assertEqual(self.radio.paired(), {HEADSET: 'Ear Candy'})
        self.assertTrue(self.radio.connected(HEADSET))
        self.assertFalse(self.radio.connected(HEADSET))

    def test_pair_trusts_only_after_a2dp_and_bond_are_confirmed(self):
        self.replies(inventory(headset()), '', '', '', '', '',
                     inventory(headset(Paired=True, Bonded=True, UUIDs=[SINK])), '', SAVED)
        self.radio.pair(HEADSET)
        limit = ('busctl', '--system', 'set-property', 'org.bluez', '/org/bluez/hci0',
                 'org.bluez.Adapter1', 'PairableTimeout', 'u')
        self.assertEqual(self.calls[1], (*limit, '30'))
        self.assertEqual(self.calls[5], (*limit, '0'))
        self.assertEqual(self.calls[2:5], [('bluetoothctl', 'pairable', 'on'),
                                          ('bluetoothctl', 'pair', HEADSET),
                                          ('bluetoothctl', 'pairable', 'off')])
        self.assertEqual(self.calls[-2:], [('bluetoothctl', 'trust', HEADSET),
                                           ('rocknix-bluetooth', 'save')])

    def test_no_a2dp_after_pair_does_not_leave_a_trusted_device(self):
        self.replies(inventory(headset()), '', '', '', '', '',
                     inventory(headset(Paired=True, Bonded=True, UUIDs=[SOURCE])), '', SAVED)
        with self.assertRaises(RadioError):
            self.radio.pair(HEADSET)
        self.assertNotIn(('bluetoothctl', 'trust', HEADSET), self.calls)
        self.assertIn(('bluetoothctl', 'remove', HEADSET), self.calls)

    def test_pair_timeout_still_closes_pairing(self):
        self.replies(inventory(headset()), '', '', subprocess.TimeoutExpired('pair', 20), '', '', inventory(headset()))
        with self.assertRaises(RadioError):
            self.radio.pair(HEADSET)
        self.assertIn(('bluetoothctl', 'pairable', 'off'), self.calls)

    def test_connect_profile_disconnect_and_persist_removal(self):
        self.replies('', '', '', SAVED)
        self.radio.connect(HEADSET)
        self.radio.disconnect(HEADSET)
        self.radio.forget(HEADSET)
        self.assertEqual(self.calls, [('bluetoothctl', 'connect', HEADSET, SINK),
                                      ('bluetoothctl', 'disconnect', HEADSET),
                                      ('bluetoothctl', 'remove', HEADSET),
                                      ('rocknix-bluetooth', 'save')])

    def test_error_after_partial_bond_does_not_strand_it_outside_cubby(self):
        self.replies(inventory(headset()), '', '', subprocess.TimeoutExpired('pair', 20),
                     '', '', inventory(headset(Paired=True, Bonded=True)), '', SAVED)
        with self.assertRaises(RadioError):
            self.radio.pair(HEADSET)
        self.assertEqual(self.calls[-2:], [('bluetoothctl', 'remove', HEADSET),
                                           ('rocknix-bluetooth', 'save')])

    def test_forget_recovers_after_backup_failure_if_already_removed(self):
        # rocknix-bluetooth unconditionally exits zero, even when tar failed.
        self.replies('', '', subprocess.CalledProcessError(1, 'remove'), inventory(), SAVED)
        with self.assertRaises(RadioError):
            self.radio.forget(HEADSET)
        self.radio.forget(HEADSET)
        self.assertEqual(self.calls[-1], ('rocknix-bluetooth', 'save'))

    def test_bad_addresses_fail_before_any_process(self):
        for address in ('*', HEADSET + '\n', '--help', None):
            for method in ('connected', 'pair', 'connect', 'disconnect', 'forget'):
                with self.assertRaises(RadioError):
                    getattr(self.radio, method)(address)
        self.run.assert_not_called()

    def test_bad_inventory_missing_binary_and_rejected_operation_are_bounded_errors(self):
        self.replies('{', '{"data":[null]}', FileNotFoundError(),
                     subprocess.CalledProcessError(1, 'connect'))
        for action in (self.radio.paired, self.radio.paired, self.radio.paired,
                       lambda: self.radio.connect(HEADSET)):
            with self.assertRaises(RadioError):
                action()
