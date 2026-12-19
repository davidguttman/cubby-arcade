import hashlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import sp_bench as bench


SERIAL = 'CB-0123456789AB'
USB = '1' * 32
PAYLOAD = b'squashfs fixture'
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class SPBenchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.files = {
            'proc/self/mounts': '/dev/mmcblk0p1 /flash vfat ro 0 0\n/dev/mmcblk0p2 /storage ext4 rw 0 0\n',
            'sys/class/block/mmcblk0/device/cid': '2' * 32,
            'sys/class/block/mmcblk0/device/type': 'SD',
            'sys/kernel/config/usb_gadget/g/strings/0x409/serialnumber': USB,
            'sys/kernel/config/usb_gadget/g/UDC': 'musb-hdrc.5.auto',
            'sys/kernel/config/usb_gadget/mtp/strings/0x409/serialnumber': USB,
            'sys/kernel/config/usb_gadget/mtp/UDC': '\n',
            'proc/device-tree/model': 'Anbernic RG34XX-SP\0',
            'proc/sys/kernel/random/boot_id': 'boot-a',
            'storage/cubby/image-provenance/device.json': json.dumps({'network_identity': {'serial': SERIAL}}),
        }
        for path, data in self.files.items():
            (self.root / path).parent.mkdir(exist_ok=True, parents=True)
            (self.root / path).write_text(data)

    def test_snapshot_requires_same_card_usb_serial_model_and_services(self):
        with patch('subprocess.check_output', return_value='active\nactive\n') as status:
            state = bench.snapshot(SERIAL, USB, self.root)
            self.assertEqual(state['boot_id'], 'boot-a')
            for relative, value in [
                ('proc/self/mounts', self.files['proc/self/mounts'].replace('mmcblk0p2', 'mmcblk1p2')),
                ('proc/self/mounts', self.files['proc/self/mounts'] * 2),
                ('sys/kernel/config/usb_gadget/mtp/UDC', 'another'),
                ('sys/kernel/config/usb_gadget/g/UDC', ''),
                ('sys/class/block/mmcblk0/device/type', 'MMC'),
                ('sys/class/block/mmcblk0/device/cid', 'short'),
                ('proc/device-tree/model', 'Anbernic RG353V'),
            ]:
                path = self.root / relative
                path.write_text(value)
                with self.subTest(relative=relative), self.assertRaises(ValueError):
                    bench.snapshot(SERIAL, USB, self.root)
                path.write_text(self.files[relative])
            for serial, usb in [(SERIAL[:8], USB), (SERIAL, '0' * 32)]:
                with self.assertRaises(ValueError):
                    bench.snapshot(serial, usb, self.root)
            status.return_value = 'active\ninactive\n'
            with self.assertRaises(ValueError):
                bench.snapshot(SERIAL, USB, self.root)

    def test_recovery_only_strict_pinning(self):
        unit = {'link': 'usb0', 'usb_serial': USB, 'address': 'fe80::123'}
        with patch.object(bench.devices, 'CONFIG', self.root):
            cmd = bench.command(unit, ['/key'], 'probe')
        self.assertEqual(cmd[cmd.index('-p') + 1], '2223')
        self.assertIn('HostKeyAlias=cubby-%s-2223' % USB, cmd)
        self.assertIn('StrictHostKeyChecking=yes', cmd)
        self.assertNotIn('StrictHostKeyChecking=accept-new', cmd)
        self.assertIn('root@fe80::123%usb0', cmd)

    def test_upload_checks_before_mount_and_cleans_up_on_error(self):
        for data in [PAYLOAD[:-1], b'q' * len(PAYLOAD)]:
            with patch.object(bench, 'smoke') as smoke, self.assertRaises(ValueError):
                bench.stage(self.root, io.BytesIO(data), SHA, len(PAYLOAD))
            smoke.assert_not_called()
        with patch.object(bench, 'smoke', side_effect=RuntimeError('probe failed')), self.assertRaises(RuntimeError):
            bench.stage(self.root, io.BytesIO(PAYLOAD), SHA, len(PAYLOAD))
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ['proc', 'storage', 'sys'])

    def test_failed_probe_unmounts_candidate(self):
        loop, target = '/dev/loop2', self.root / 'root'
        failure = subprocess.CalledProcessError(1, 'chroot')
        with patch('subprocess.run') as run, patch('subprocess.check_output', side_effect=failure), \
                patch.object(Path, 'read_text', return_value=f'{loop} {target} squashfs ro,nosuid,nodev 0 0\n'):
            with self.assertRaises(subprocess.CalledProcessError):
                bench.smoke(self.root / 'SYSTEM', target)
            cmds = [call.args[0] for call in run.call_args_list]
            self.assertIn('loop,ro,nodev,nosuid', cmds[0])
            self.assertEqual(cmds[-1], ['umount', str(target)])

    def test_changed_boot_or_card_aborts_before_staging(self):
        before = {'boot_id': 'boot-a', 'cid': '2' * 32}
        for after in (dict(before, cid='3' * 32), dict(before, boot_id='b')):
            with patch.object(bench, 'snapshot', return_value=after), patch.object(bench, 'stage') as stage:
                with self.assertRaises(ValueError):
                    bench.remote(SERIAL, USB, before, SHA, len(PAYLOAD))
                stage.assert_not_called()

    def test_no_space_no_staging(self):
        with patch('shutil.disk_usage') as disk, patch('tempfile.TemporaryDirectory') as directory:
            disk.return_value.free = len(PAYLOAD)
            with self.assertRaisesRegex(ValueError, 'space'):
                bench.stage(self.root, io.BytesIO(PAYLOAD), SHA, len(PAYLOAD))
            directory.assert_not_called()

    def test_local_pin_before_any_usb_discovery_and_no_ambiguous_writes(self):
        from rocknix import lean_system
        path = self.root / 'SYSTEM'
        path.write_bytes(PAYLOAD)
        links = [{'link': 'usb0', 'usb_serial': USB}, {'link': 'usb1', 'usb_serial': '2' * 32}]
        with patch.object(bench.devices, 'usb_links', return_value=links) as discover, \
                patch.object(bench.devices, 'peer_address', return_value='fe80::123'), \
                patch.object(bench.devices, 'default_identity', return_value=['/key']), \
                patch.object(bench, 'invoke', return_value={}) as invoke:
            with self.assertRaises(ValueError):
                bench.bench(SERIAL, path)
            discover.assert_not_called()
            with patch.object(lean_system, 'SYSTEM_SHA256', SHA), self.assertRaises(ValueError):
                bench.bench(SERIAL, path)
            self.assertEqual([len(c.args) for c in invoke.call_args_list], [3, 3])

    def test_smoke_script_runs_in_private_namespace(self):
        import shlex
        unit = {'link': 'usb0', 'usb_serial': USB, 'address': 'fe80::123'}
        with patch.object(bench.devices, 'CONFIG', self.root), patch('subprocess.run') as run:
            run.return_value = subprocess.CompletedProcess([], 0, '{}', '')
            bench.invoke(unit, ['/key'], SERIAL, {'boot_id': 'boot-a'}, SHA, io.BytesIO(PAYLOAD))
            args = shlex.split(run.call_args.args[0][-1])
            self.assertEqual(args[:4], ['unshare', '--mount', '--propagation', 'private'])
            self.assertEqual(json.loads(args[-1]), [SERIAL, USB, {'boot_id': 'boot-a'}, SHA, len(PAYLOAD), False])
            compile(args[-2], 'remote', 'exec')

    def test_busy_device_cannot_be_interrupted(self):
        safe = {'busy': False, 'active_game': False}
        update = {'phase': 'idle', 'updating': False, 'installed': '0.69.1'}
        for state, status in [
            ({}, update), (dict(safe, busy=True), update), (dict(safe, active_game=True), update),
            (safe, {}), (safe, dict(update, phase='trial')), (safe, dict(update, updating=True)),
        ]:
            with self.subTest(state=state, status=status), self.assertRaises(ValueError):
                bench.require_idle(state, status, self.root)
        bench.require_idle(safe, update, self.root)
        (self.root/'updates').mkdir()
        (self.root/'updates/pending.json').touch()
        with self.assertRaises(ValueError):
            bench.require_idle(safe, update, self.root)

    def test_trial_has_deadline_and_schedules_stock_launcher_on_both_outcomes(self):
        args = bench.trial_command(self.root/'SYSTEM', self.root/'root', 'cubby-lean-test')
        for value in ('After=essway.service', 'Conflicts=essway.service', 'OnSuccess=essway.service',
                      'OnFailure=essway.service', 'RuntimeMaxSec=75s'):
            self.assertIn('--property=' + value, args)
        self.assertIn('--propagation', args)
        self.assertNotIn('/flash', ' '.join(args))
        self.assertIn('exec /storage/cubby/current/device/launch.sh', ' '.join(args))

    def test_launch_failure_still_requests_the_original_service(self):
        state = {'busy': False, 'active_game': False}
        update = {'phase': 'idle', 'updating': False, 'installed': '0.69.1'}
        with patch.object(bench, 'api', side_effect=[update, state]), \
                patch.object(Path, 'exists', return_value=False), \
                patch.object(Path, 'is_dir', return_value=True), \
                patch.object(Path, 'is_file', return_value=True), \
                patch.object(Path, 'stat'), patch('subprocess.run') as run, \
                patch.object(bench, 'wait_ui', side_effect=RuntimeError('no UI')):
            with self.assertRaisesRegex(RuntimeError, 'no UI'):
                bench.trial(self.root/'SYSTEM', self.root/'root')
            self.assertIn('--property=SuccessExitStatus=143', run.call_args_list[0].args[0])
            self.assertEqual(run.call_args.args[0], ['systemctl', 'start', 'essway.service'])
