"""Per-unit identity is not customer state, and reaches native networking early."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rocknix import image, production_image
from rocknix.device import identity

ROOT = Path(__file__).resolve().parents[1]


class DeviceIdentityTests(unittest.TestCase):
    def test_random_unique_serial_matches_dns_hostname(self):
        first, second = identity.new_identity(), identity.new_identity()
        self.assertNotEqual(first, second)
        self.assertRegex(first['serial'], r'^CB-[0-9A-F]{12}$')
        self.assertEqual(first['hostname'], 'cubby-' + first['serial'][3:].lower())

    def test_runtime_identity_survives_handoff_and_update_pointer_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            cubby = Path(directory)/'cubby'
            record = cubby/'image-provenance/device.json'
            record.parent.mkdir(parents=True)
            record.write_text(json.dumps({'device_cid': None, 'media_identities': {}}))
            first = identity.ensure_identity(record)
            (cubby/'state').mkdir()
            (cubby/'state').rmdir()  # Same state directory removed by handoff.
            (cubby/'current').symlink_to('releases/next-version')
            with patch.object(identity, 'new_identity', side_effect=AssertionError('regenerated')):
                self.assertEqual(identity.ensure_identity(record), first)
            self.assertEqual(json.loads(record.read_text())['network_identity'], first)

    def test_bound_image_record_includes_and_audits_identity(self):
        with patch.object(image, 'source_provenance', return_value={'source_commit':'a'*40,'source_dirty':False}):
            plan = production_image.bind_plan(production_image.source_plan(ROOT), 'b'*32, b'public key')
        record = image.media_identity_record(plan)
        self.assertIn('network_identity', record)
        self.assertEqual(record['network_identity'], plan['network_identity'])
        production_image.validate_binding(plan)
        broken = copy.deepcopy(plan)
        broken['network_identity']['hostname'] = 'cubby-different'
        with self.assertRaises(ValueError):
            production_image.validate_binding(broken)
        broken = copy.deepcopy(plan)
        broken['network_identity']['serial'] = 'CB-'+'A'*12
        broken['network_identity']['hostname'] = 'cubby-'+'a'*12
        with self.assertRaisesRegex(ValueError, 'audited'):
            production_image.validate_binding(broken)

    def test_invalid_or_missing_bound_identity_is_never_silently_replaced(self):
        with tempfile.TemporaryDirectory() as directory:
            record = Path(directory)/'device.json'
            for network in [None, {'serial':'CB-ABCDEF123456','hostname':'wrong'},
                            {'serial':'CB-ABCDEF123456','hostname':'cubby-abcdef123456\nother'}]:
                value = {'device_cid':'b'*32}
                if network is not None: value['network_identity'] = network
                record.write_text(json.dumps(value))
                before = record.read_bytes()
                with self.assertRaises(ValueError): identity.ensure_identity(record)
                self.assertEqual(record.read_bytes(), before)

    def test_bound_plan_requires_network_identity_even_with_matching_record_digest(self):
        plan = production_image.bind_plan({'storage_files': {}}, 'b'*32, b'public key')
        del plan['network_identity']
        plan['storage_files']['cubby/image-provenance/device.json'] = production_image.digest(
            json.dumps(image.media_identity_record(plan), sort_keys=True).encode())
        with self.assertRaisesRegex(ValueError, 'network identity'):
            production_image.validate_binding(plan)

    def test_a_unit_from_before_identities_makes_its_own_once_beside_the_releases(self):
        with tempfile.TemporaryDirectory() as directory:
            for record in (None, {'device_cid': 'b'*32, 'media_identities': {}}):  # no image record at all; a bound one with no identity
                cubby = Path(directory)/('bound' if record else 'bare')
                cubby.mkdir()
                if record:
                    (cubby/'image-provenance').mkdir()
                    (cubby/'image-provenance/device.json').write_text(json.dumps(record))
                    before = (cubby/'image-provenance/device.json').read_bytes()
                self.assertIsNone(identity.stored_identity(cubby))
                first = identity.ensure_unit_identity(cubby)
                self.assertRegex(first['serial'], r'^CB-[0-9A-F]{12}$')
                self.assertEqual(json.loads((cubby/'identity/device.json').read_text()), first)
                (cubby/'state').mkdir()
                (cubby/'state').rmdir()  # Handoff clears state; the identity is not in it.
                (cubby/'current').symlink_to('releases/next-version')
                with patch.object(identity, 'new_identity', side_effect=AssertionError('regenerated')):
                    self.assertEqual(identity.ensure_unit_identity(cubby), first)
                if record:  # The audited record is never written at run time.
                    self.assertEqual((cubby/'image-provenance/device.json').read_bytes(), before)

    def test_an_identity_the_image_carries_wins_and_a_bad_one_is_never_papered_over(self):
        with tempfile.TemporaryDirectory() as directory:
            cubby = Path(directory)
            (cubby/'image-provenance').mkdir()
            carried = identity.new_identity()
            (cubby/'image-provenance/device.json').write_text(json.dumps({'device_cid': None, 'network_identity': carried}))
            with patch.object(identity, 'new_identity', side_effect=AssertionError('regenerated')):
                self.assertEqual(identity.ensure_unit_identity(cubby), carried)
            self.assertFalse((cubby/'identity').exists())
            (cubby/'image-provenance/device.json').write_text(json.dumps({'device_cid': 'b'*32, 'network_identity': {'serial': 'CB-ABCDEF123456', 'hostname': 'wrong'}}))
            with self.assertRaises(ValueError):
                identity.ensure_unit_identity(cubby)
            self.assertFalse((cubby/'identity').exists())
            (cubby/'image-provenance/device.json').unlink()
            (cubby/'identity').symlink_to(directory)
            with self.assertRaisesRegex(ValueError, 'symlink'):
                identity.ensure_unit_identity(cubby)

    def test_starting_publishes_the_serial_to_the_launcher_and_names_an_unnamed_unit(self):
        with tempfile.TemporaryDirectory() as directory:
            cubby, state, calls, name = Path(directory)/'cubby', Path(directory)/'cubby/state', [], ['stock']
            state.mkdir(parents=True)
            def run(command, **options):
                calls.append(command)
                if command[0] == '/usr/bin/hostname': name[0] = command[1]
            unit = identity.start(state, cubby, run=run, current=lambda: name[0])
            self.assertEqual(json.loads((state/'device-identity.json').read_text()), unit)
            self.assertEqual([command[0] for command in calls], ['/bin/sh', '/usr/bin/hostname', '/usr/bin/avahi-set-host-name'])
            self.assertEqual(calls[0][-1], unit['hostname'])
            self.assertIn('set_setting system.hostname "$1"', calls[0][2])
            # Already named (by the boot service, or by an earlier start): nothing is run again.
            calls.clear()
            self.assertEqual(identity.start(state, cubby, run=run, current=lambda: name[0]), unit)
            self.assertEqual(calls, [])
            # A unit that cannot be renamed still shows its serial.
            (state/'device-identity.json').unlink()
            def refuse(command, **options): raise OSError('read-only')
            self.assertEqual(identity.start(state, cubby, run=refuse, current=lambda: 'stock'), unit)
            self.assertEqual(json.loads((state/'device-identity.json').read_text())['serial'], unit['serial'])
            with self.assertRaises(ValueError):
                identity.apply_hostname('cubby-x; reboot', run=run, current=lambda: 'stock')

    def test_service_orders_after_stock_config_and_before_hostname_and_dhcp(self):
        unit = (ROOT/'rocknix/device/cubby-device-identity.service').read_text()
        self.assertIn('DefaultDependencies=no', unit)
        self.assertIn('After=local-fs.target userconfig.service', unit)
        self.assertIn('Before=network-base.service NetworkManager.service avahi-daemon.service', unit)
        script = (ROOT/'rocknix/device/device-identity-start.sh').read_text()
        self.assertIn('set_setting system.hostname', script)
        self.assertNotIn('current/', script)
        self.assertIn('cubby-device-identity.service', image.BASE_BOOT_HOOK)


if __name__ == '__main__': unittest.main()
