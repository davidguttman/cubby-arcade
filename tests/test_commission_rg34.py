import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, MagicMock

from rocknix.device import commissioning as native
from rocknix import commission


class RG34CommissionTests(unittest.TestCase):
    def fixture(self, root):
        device = native.Device(root, fixture=True)
        device.expected = dict(model='Anbernic RG34XX-SP', version='0.62.1',
            commit='a'*40, cid='c'*32, serial='CB-123456ABCDEF',
            flash='/dev/mmcblk1p1', storage='/dev/mmcblk1p2')
        files = {
            'proc/device-tree/model': 'Anbernic RG34XX-SP\0',
            'proc/mounts': '/dev/mmcblk1p1 /flash vfat ro 0 0\n/dev/mmcblk1p2 /storage ext4 rw 0 0\n',
            'sys/class/block/mmcblk1/device/cid': 'c'*32,
            'sys/class/block/mmcblk1/device/type': 'SD',
            'sys/class/block/mmcblk1/removable': '1',
            'storage/cubby/current/image.json': json.dumps(dict(version='0.62.1', source_commit='a'*40)),
            'storage/cubby/image-provenance/device.json': json.dumps(dict(device_cid=None,
                network_identity=dict(serial='CB-123456ABCDEF', hostname='cubby-123456abcdef'))),
            'run/cubby-splash.status': 'rendered 720x480 success',
            'proc/sys/kernel/random/boot_id': 'boot-one',
        }
        for name, value in files.items():
            path = root/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(value)
        return device

    def test_sd_identity_does_not_require_emmc_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            actual = device.validate()
            self.assertEqual(actual['model'], device.expected['model'])
            self.assertEqual(actual['cid'], 'c'*32)
            self.assertIsNone(actual['bound_cid'])
            self.assertEqual(actual['storage_type'], 'SD')

    def test_observed_fixed_slot_sd_requires_explicit_removable_enrollment(self):
        # This unit's physical SD slot reports removable=0. SD/CID, not this
        # kernel flag, establishes media type; pin the observed flag separately.
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            device.path('sys/class/block/mmcblk1/removable').write_text('0')
            with self.assertRaises(ValueError): device.validate()
            device.expected['removable'] = '0'
            self.assertEqual(device.validate()['removable'], '0')
            actual = device.identity()
            for key, value in [('storage_type', 'MMC'), ('cid', 'd'*32),
                               ('model', 'Anbernic RG353V'), ('serial', 'CB-000000000000'),
                               ('storage', '/dev/mmcblk0p2'), ('bound_cid', 'c'*32),
                               ('removable', '1')]:
                with self.subTest(mismatch=key):
                    self.assertFalse(native.target_matches(dict(actual, **{key:value}), device.expected))
            for value in (None, '', '2', 0, False, 'unknown'):
                with self.subTest(expected_removable=value):
                    self.assertFalse(native.target_matches(actual, dict(device.expected, removable=value)))
            device.path('sys/class/block/mmcblk1/removable').unlink()
            with self.assertRaises(OSError): device.validate()

    def test_explicit_removable_one_pins_existing_sd_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            device.expected['removable'] = '1'
            self.assertEqual(device.validate()['removable'], '1')
            device.path('sys/class/block/mmcblk1/removable').write_text('0')
            with self.assertRaises(ValueError): device.validate()

    def test_wrong_or_ambiguous_sd_target_fails_before_action(self):
        cases = {
            'proc/device-tree/model': 'Anbernic RG353V\0',
            'sys/class/block/mmcblk1/device/type': 'MMC',
            'sys/class/block/mmcblk1/removable': '0',
            'sys/class/block/mmcblk1/device/cid': 'd'*32,
            'proc/mounts': '/dev/mmcblk1p1 /flash vfat ro 0 0\n/dev/mmcblk0p2 /storage ext4 rw 0 0\n',
            'storage/cubby/image-provenance/device.json': json.dumps(dict(device_cid='c'*32,
                network_identity=dict(serial='CB-123456ABCDEF', hostname='cubby-123456abcdef'))),
        }
        for name, value in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as directory:
                device = self.fixture(Path(directory)); device.path(name).write_text(value)
                with patch.object(device, 'stop') as stop:
                    with self.assertRaises(ValueError): device.handoff([])
                    stop.assert_not_called()

    def test_snapshot_uses_model_artwork_and_local_management_not_usb_address(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            client = MagicMock(); client.__enter__.return_value = client
            client.connect_ex.return_value = 0
            with patch.object(device, 'rpc', return_value={}), \
                 patch.object(device, 'command', return_value=''), \
                 patch.object(native.socket, 'socket', return_value=client):
                snapshot = device.snapshot()
            self.assertTrue(snapshot['checks']['artwork'])
            self.assertFalse(snapshot['checks']['controller_presence'])
            self.assertFalse(snapshot['checks']['updater'])
            client.connect_ex.assert_called_once_with(('127.0.0.1', 2222))
            commission.validate_snapshot(snapshot, device.expected)
            with self.assertRaises(commission.Blocked): commission.checked_snapshot(snapshot)
            wrong = dict(snapshot, identity=dict(snapshot['identity'], cid='d'*32))
            with self.assertRaises(commission.Blocked): commission.validate_snapshot(wrong, device.expected)

    def test_expected_identity_requires_enrolled_card_serial_and_exact_mount_pair(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory)); actual = device.identity()
            for key in device.expected:
                expected = dict(device.expected); del expected[key]
                with self.subTest(missing=key):
                    self.assertFalse(native.target_matches(actual, expected))
            for key, value in [('serial', 'CB-000000000000'), ('model', 'Anbernic RG35XX-SP'),
                               ('storage', '/dev/mmcblk0p2'), ('cid', 'invalid')]:
                with self.subTest(key=key):
                    self.assertFalse(native.target_matches(actual, dict(device.expected, **{key:value})))
            device.path('/proc/mounts').write_text(device.path('/proc/mounts').read_text()
                + '/dev/mmcblk0p2 /storage ext4 rw 0 0\n')
            with self.assertRaisesRegex(ValueError, 'ambiguous_mounts'): device.validate()


if __name__ == '__main__': unittest.main()
