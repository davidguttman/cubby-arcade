"""Read-only commissioning evidence is not a hardware suspend/wake test."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from rocknix.device import commissioning as native
from tests import test_commission_rg34


class PowerCapabilitiesTests(unittest.TestCase):
    def fixture(self, root, *, mode='mem', mem_sleep='s2idle [deep]\n', state='freeze mem disk\n'):
        device = test_commission_rg34.RG34CommissionTests().fixture(root)
        values = {'sys/power/mem_sleep': mem_sleep, 'sys/power/state': state,
                  'storage/.config/system/configs/system.cfg':
                      'root.password=do-not-report\nwifi.password=neither-this\n'
                      + (f'system.suspendmode={mode}\n' if mode is not None else '')}
        for name, value in values.items():
            path = root/name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(value)
        return device

    def probe(self, device, sleep='[Sleep]\nAllowSuspend=yes\nSuspendState=mem standby freeze\n'):
        with patch.object(device, 'command', return_value=sleep) as command:
            result = device.power_capabilities()
        command.assert_called_once_with('systemd-analyze', 'cat-config', 'systemd/sleep.conf')
        return result

    def test_explicit_mem_with_selected_deep_is_only_an_unverified_route(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            result = self.probe(device)
            self.assertEqual(result['route'], 'hardware_deep')
            self.assertEqual(result['kernel']['mem_sleep']['raw'], 's2idle [deep]\n')
            self.assertEqual(result['kernel']['mem_sleep']['selected'], 'deep')
            self.assertEqual(result['kernel']['state']['raw'], 'freeze mem disk\n')
            setting = result['suspendmode']
            self.assertEqual(setting['source'], '/storage/.config/system/configs/system.cfg')
            self.assertEqual(setting['reader'], '/etc/profile.d/001-functions:get_setting system.suspendmode')
            self.assertEqual((setting['key'], setting['value']), ('system.suspendmode', 'mem'))
            self.assertEqual(result['validation'], dict(suspend='unverified', rtc_wake='unverified', dark_wake='unverified'))
            self.assertNotIn('do-not-report', json.dumps(result))
            self.assertNotIn('neither-this', json.dumps(result))

    def test_other_hardware_and_only_explicit_off_means_configured_fake(self):
        cases = [('mem', '[s2idle] deep\n', 'freeze mem\n', 'yes', 'mem', 'hardware_other'),
                 ('freeze', 's2idle [deep]\n', 'freeze mem\n', 'yes', 'freeze mem', 'hardware_other'),
                 ('standby', 's2idle [deep]\n', 'standby mem\n', 'yes', 'standby mem', 'hardware_other'),
                 ('off', 's2idle [deep]\n', 'freeze mem\n', 'no', None, 'configured_fake')]
        for mode, mem, state, allow, suspend, route in cases:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                device = self.fixture(Path(directory), mode=mode, mem_sleep=mem, state=state)
                sleep = f'[Sleep]\nAllowSuspend={allow}\n' + (f'SuspendState={suspend}\n' if suspend else '')
                self.assertEqual(self.probe(device, sleep)['route'], route)

    def test_missing_malformed_or_conflicting_evidence_is_unknown_never_fake(self):
        cases = [dict(mode=None), dict(mode='unexpected'), dict(mode='mem\r'), dict(mode='mem\0'), dict(mem_sleep='deep s2idle\n'),
                 dict(mem_sleep='[deep] [s2idle]\n'), dict(mem_sleep='[bogus]\n'),
                 dict(mem_sleep='[deep] deep\n'), dict(state='freeze\n'), dict(state='not-a-state\n')]
        for values in cases:
            with self.subTest(values=values), tempfile.TemporaryDirectory() as directory:
                device = self.fixture(Path(directory), **values)
                self.assertEqual(self.probe(device)['route'], 'unknown')
        for sleep in ['', '[Sleep]\nAllowSuspend=no\n', '[Sleep]\nAllowSuspend=yes\nSuspendState=freeze mem\n',
                      '[Sleep]\nAllowSuspend=yes\nSuspendState=mem\nMemorySleepMode=s2idle\n',
                      '[Sleep]\nAllowSuspend=yes\nAllowSuspend=no\nSuspendState=mem\n',
                      '[Sleep]\nAllowSuspend=yes\nSuspendState=mem invalid\n']:
            with self.subTest(sleep=sleep), tempfile.TemporaryDirectory() as directory:
                self.assertEqual(self.probe(self.fixture(Path(directory)), sleep)['route'], 'unknown')
        for missing in ['sys/power/mem_sleep', 'sys/power/state', 'storage/.config/system/configs/system.cfg']:
            with self.subTest(missing=missing), tempfile.TemporaryDirectory() as directory:
                device = self.fixture(Path(directory)); device.path(missing).unlink()
                result = self.probe(device)
                self.assertEqual(result['route'], 'unknown')
                self.assertTrue(result['issues'])

    def test_pinned_get_setting_precedence_first_nonempty_and_conflicting_duplicates(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            config = device.path('/storage/.config/system/configs/system.cfg')
            config.write_text('system.system.suspendmode=\nsystem.suspendmode=mem\nglobal.system.suspendmode=off\n')
            result = self.probe(device)
            self.assertEqual(result['route'], 'hardware_deep')
            self.assertEqual(result['suspendmode']['value'], 'mem')
            config.write_text('system.system.suspendmode=off\nsystem.suspendmode=mem\n')
            result = self.probe(device, '[Sleep]\nAllowSuspend=no\n')
            self.assertEqual(result['route'], 'configured_fake')
            self.assertEqual(result['suspendmode']['key'], 'system.system.suspendmode')
            config.write_text('system.suspendmode=mem\nsystem.suspendmode=off\n')
            result = self.probe(device)
            self.assertEqual(result['route'], 'unknown')
            self.assertEqual(result['suspendmode']['value'], 'mem')
            self.assertIn('suspendmode_conflict', result['issues'])

    def test_fake_disabled_or_conflicting_enable_is_not_a_fake_route(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory), mode='off')
            config = device.path('/storage/.config/system/configs/system.cfg')
            for suffix in ('system.suspend.enable=0\n', 'system.suspend.enable=invalid\n',
                           'system.suspend.enable=1\nsystem.suspend.enable=0\n'):
                config.write_text('system.suspendmode=off\n' + suffix)
                self.assertEqual(self.probe(device, '[Sleep]\nAllowSuspend=no\n')['route'], 'unknown')
            config.write_text('system.suspendmode=off\nsystem.suspend.enable=1\n')
            result = self.probe(device, '[Sleep]\nAllowSuspend=no\n')
            self.assertEqual(result['route'], 'configured_fake')
            self.assertEqual(result['fake_suspend']['value'], '1')
            config.write_text('system.suspendmode=off\n')
            result = self.probe(device, '[Sleep]\nAllowSuspend=no\n')
            self.assertEqual(result['fake_suspend']['effective'], '1')
            self.assertEqual(result['fake_suspend']['default_source'], '/usr/bin/rocknix-fake-suspend')

    def test_sleep_provenance_is_narrow_and_differing_drop_ins_are_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            sleep = ('# /etc/systemd/sleep.conf\n[Sleep]\n#AllowSuspend=yes\n'
                     '# /etc/systemd/sleep.conf.d/sleep.conf\n[Sleep]\n'
                     'AllowSuspend=yes\nSuspendState=mem standby freeze\nUnrelated=do-not-report\n')
            result = self.probe(device, sleep)
            self.assertEqual(result['route'], 'hardware_deep')
            self.assertEqual(result['sleep']['settings']['SuspendState']['source'],
                             '/etc/systemd/sleep.conf.d/sleep.conf')
            self.assertNotIn('do-not-report', json.dumps(result))
            sleep += '# /etc/systemd/sleep.conf.d/override.conf\n[Sleep]\nSuspendState=freeze mem\n'
            self.assertEqual(self.probe(device, sleep)['route'], 'unknown')

    def test_continued_sleep_directives_are_unknown_never_configured_fake(self):
        for directive in ('SuspendState=mem', 'AllowSuspend=no', 'Unrelated=value'):
            with self.subTest(directive=directive), tempfile.TemporaryDirectory() as directory:
                device = self.fixture(Path(directory), mode='off')
                sleep = '[Sleep]\n' + directive + ' \\\nAllowSuspend=no\n'
                result = self.probe(device, sleep)
                self.assertEqual(result['route'], 'unknown')
                self.assertIn('sleep_continued', result['issues'])

    def test_rg353v_snapshot_does_not_add_power_probes_or_change_shape(self):
        from tests import test_commission
        with tempfile.TemporaryDirectory() as directory:
            device = test_commission.CommissionTests().native_readiness_fixture(Path(directory))
            client = MagicMock(); client.__enter__.return_value = client; client.connect_ex.return_value = 0
            with patch.object(device, 'command', return_value='') as command, \
                 patch.object(device, 'rpc', return_value={}), patch.object(device, 'power_capabilities') as power, \
                 patch.object(native.socket, 'socket', return_value=client):
                result = device.snapshot()
            self.assertEqual(set(result), {'identity', 'boot_id', 'checks', 'profile_ids'})
            power.assert_not_called()
            self.assertTrue(all(call.args[0] == 'systemctl' for call in command.call_args_list))

    def test_unavailable_sleep_probe_is_unknown(self):
        with tempfile.TemporaryDirectory() as directory:
            device = self.fixture(Path(directory))
            with patch.object(device, 'command', side_effect=FileNotFoundError()):
                result = device.power_capabilities()
            self.assertEqual(result['route'], 'unknown')
            self.assertEqual(result['sleep']['status'], 'unavailable')

    def test_guarded_snapshot_collects_read_only_evidence_after_target_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); device = self.fixture(root)
            before = {str(path.relative_to(root)): path.read_bytes() for path in root.rglob('*') if path.is_file()}
            client = MagicMock(); client.__enter__.return_value = client; client.connect_ex.return_value = 0
            def command(*args):
                if args == ('systemd-analyze', 'cat-config', 'systemd/sleep.conf'):
                    return '[Sleep]\nAllowSuspend=yes\nSuspendState=mem standby freeze\n'
                if args[0] == 'systemctl' and args[1] in ('show', '--failed'): return ''
                self.fail(f'non-read-only command: {args}')
            with patch.object(device, 'command', side_effect=command), patch.object(device, 'rpc', return_value={}), \
                 patch.object(native.socket, 'socket', return_value=client):
                result = device.snapshot()
            self.assertEqual(result['power']['route'], 'hardware_deep')
            after = {str(path.relative_to(root)): path.read_bytes() for path in root.rglob('*') if path.is_file()}
            self.assertEqual(before, after)
            device.expected['cid'] = 'd'*32
            with patch.object(device, 'power_capabilities') as probe:
                with self.assertRaisesRegex(ValueError, 'wrong_target'): device.snapshot()
                probe.assert_not_called()


if __name__ == '__main__': unittest.main()
