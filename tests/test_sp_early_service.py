"""SP early UI dispatch: synthetic card, boot clock and manager; no host services."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest import mock

from rocknix.device import guard
from rocknix.image_profiles import RG34XXSP_DTBS
from rocknix.updates import Manager

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path('runtime/native/rg353v/boot-screen')
COMMAND = '/storage/cubby/current/app/runtime/native/rg353v/boot-screen/boot-screen.py'
LAUNCH = '/storage/cubby/current/device/launch.sh'
DROP = '/run/systemd/system/essway.service.d/90-cubby.conf'
THP = '/usr/lib/systemd/system/service.d/10-rocknix-thp.conf'
ESSWAY_THP = '/usr/lib/systemd/system/essway.service.d/20-thp.conf'
START = ['systemctl', '--no-block', '--job-mode=fail', 'start', 'essway.service']
spec = importlib.util.spec_from_file_location('early_screen', ROOT / BUNDLE / 'boot-screen.py')
screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)
screen.os = SimpleNamespace(**vars(os))
screen.sys = SimpleNamespace(argv=[COMMAND])
STOCK_PINS = screen.SP_FILES


class ManagedBoot(unittest.TestCase):
    def put(self, name, data):
        path = self.root / name.lstrip('/')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.now = 10.
        self.calls = []
        self.start_error = None
        self.start_code = 0
        self.polls = ['active']
        self.states = ['active'] * 4
        self.change = lambda: None
        self.fields = {}
        for unit, path in [('essway', LAUNCH), ('sway', '/usr/bin/sway.sh')]:
            self.fields[unit] = dict(
                Id=unit + '.service', LoadState='loaded', ActiveState='inactive', SubState='dead',
                NeedDaemonReload='no', Job='', NRestarts='0', Result='success',
                FragmentPath='/usr/lib/systemd/system/' + unit + '.service',
                DropInPaths=f'{THP} {ESSWAY_THP} {DROP}' if unit == 'essway' else THP,
                ExecStart=f'{{ path={path} ; argv[]={path} ; ignore_errors=no ; start_time=[n/a] ; '
                          'stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }',
                Requires='sysinit.target sway.service system.slice' if unit == 'essway' else 'sysinit.target system.slice',
                After=('sway.service system.slice sysinit.target basic.target systemd-journald.socket -.mount storage.mount'
                       if unit == 'essway' else
                       'multi-user.target basic.target seatd.service storage.mount systemd-journald.socket '
                       'system.slice sysinit.target rocknix-automount.service -.mount'))
        self.enterContext(mock.patch.object(subprocess, 'run', side_effect=self.manager))
        self.log = self.enterContext(mock.patch.object(screen.os, 'write'))
        self.enterContext(mock.patch.object(screen, 'time', SimpleNamespace(sleep=self.sleep)))
        self.enterContext(mock.patch.object(screen, 'age', side_effect=lambda: self.now))
        screen.os.environ = {}
        screen.os.geteuid = screen.os.getuid = lambda: 0
        screen.os.uname = lambda: SimpleNamespace(machine='aarch64')
        self.enterContext(mock.patch.object(screen, 'NATIVE_ROOT', self.root))
        self.advise = self.enterContext(mock.patch.object(screen, 'advise', return_value=77))
        self.model = self.put('proc/device-tree/model', b'Anbernic RG34XX-SP\0')
        self.group = self.put('proc/self/cgroup', '0::/system.slice/cubby-boot-screen.service\n')
        self.cmdline = self.put('proc/cmdline', 'boot=LABEL=BOOT disk=LABEL=DATA quiet console=ttyS0,115200 '
                                               'console=tty0 systemd.debug_shell=ttyS0\n')
        self.firmware = self.put('etc/os-release', 'OS_NAME="ROCKNIX"\nOS_VERSION="20261101"\n')
        self.mem = self.put('proc/meminfo', 'MemAvailable: 650000 kB\n')
        dev = self.root.stat().st_dev
        self.mount = self.put('proc/self/mountinfo',
                              f'36 21 {os.major(dev)}:{os.minor(dev)} / /storage rw - ext4 /dev/mmcblk0p2 rw\n')
        self.base = self.root / 'storage/cubby'
        self.current = 'releases/image-0.35.0-aaaaaaaaaaaa'
        self.release = self.base / self.current
        (self.release / 'rootfs').mkdir(parents=True)
        self.trust = self.release / 'trust'
        self.trust.mkdir()
        (self.base / 'current').symlink_to(self.current)
        self.meta = self.release / 'image.json'
        self.meta.write_text(json.dumps(dict(schema=1, kind='image', product='cubby-rg353v', sequence=35000,
                                             source_commit='a'*40, version='0.35.0', runtime_sha256=screen.RUNTIME)))
        self.plan = self.release / screen.MAP
        self.plan.parent.mkdir(parents=True)
        self.plan.write_bytes((ROOT / BUNDLE / self.plan.name).read_bytes())
        self.runtime_files = []
        for name, size, _ in json.loads(self.plan.read_bytes())['files']:
            file = self.release / 'rootfs' / name
            file.parent.mkdir(exist_ok=True, parents=True)
            with file.open('wb') as stream:
                stream.truncate(size)
            self.runtime_files.append(file)
        # Use the real updater installation so path, mode and payload drift fail this fixture.
        self.coordinator = self.base / 'updater/coordinator.py'
        self.guard = self.base / 'boot/guard.py'
        bundled_guard = self.release / 'app/runtime/native/rg353v/device/guard.py'
        self.session = self.release / 'app/rocknix/session.sh'
        self.updates = self.session.with_name('updates.py')
        self.splash = self.plan.with_name('boot-screen.py')
        self.launcher = self.release / 'device/launch.sh'
        self.chroot = self.launcher.with_name('chroot-run.sh')
        for dest, src in ((bundled_guard, 'rocknix/device/guard.py'), (self.session, 'rocknix/session.sh'),
                          (self.updates, 'rocknix/updates.py'), (self.splash, BUNDLE / 'boot-screen.py'),
                          (self.launcher, 'rocknix/device/launch.sh'), (self.chroot, 'rocknix/device/chroot-run.sh')):
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / src, dest)
        Manager(self.base, model_path=self.model).install_boot(self.release)
        self.executables = (self.launcher, self.guard, self.coordinator, self.session, self.chroot, self.splash)
        self.drop = self.put(DROP, '[Service]\nExecStart=\nExecStart=' + LAUNCH + '\n')
        self.put('run/systemd/system/cubby-boot-screen.service', (ROOT / BUNDLE / 'cubby-boot-screen.service').read_bytes())
        self.pulse = self.put('run/0-runtime-dir/pulse/native', '')
        self.socket_inode = self.pulse.stat().st_ino

        def fake_stat(*args, **kwargs):
            info = os.stat(*args, **kwargs)
            if info.st_ino == self.socket_inode:
                return os.stat_result((stat.S_IFSOCK, *info[1:]))
            return info

        self.enterContext(mock.patch.object(screen.os, 'stat', side_effect=fake_stat))
        (self.root / 'var').mkdir()
        (self.root / 'var/run').symlink_to('../run')
        # Only the private DTB and the older bench scripts lack source fixtures.
        self.dtb = self.put('flash/dtb.img', b'V' * 50460)
        self.synthetic = {
            self.dtb.read_bytes(): RG34XXSP_DTBS['v2'][1],
            b'bench session': '29c64c156b9349b1165ba34d2cfcd5af6b0c786c65260f73fc90d590019e57ed',
            b'bench chroot': '9d270a6c105c80ae62fda08a898d5a77da16c224501564c3736b3dadba9476ed',
        }

        def sha256(data):
            if data in self.synthetic:
                return SimpleNamespace(hexdigest=lambda: self.synthetic[data])
            return hashlib.sha256(data)

        self.enterContext(mock.patch.object(screen, 'hashlib', SimpleNamespace(sha256=sha256)))
        for card, driver in [('card0', 'panfrost'), ('card1', 'sun4i-drm')]:
            link = self.root / 'sys/class/drm' / card / 'device/driver'
            link.parent.mkdir(parents=True)
            (self.root / driver).mkdir()
            link.symlink_to(self.root / driver)
        self.hdmi = self.put('sys/class/drm/card1-HDMI-A-1/status', 'disconnected\n')
        self.dsi = self.put('sys/class/drm/card1-DSI-1/status', 'connected\n')
        # Stand in for private stock config; exercise the same byte-for-byte comparisons.
        self.essway_thp = self.put(ESSWAY_THP, b'[Service]\nMemoryTHP=system\n')
        pins = STOCK_PINS.copy()
        for name in pins:
            if name == ESSWAY_THP:
                continue  # Exercise the actual stock pin for these known bytes.
            file = self.put(name, 'stock ' + name)
            pins[name] = hashlib.sha256(file.read_bytes()).hexdigest()
        self.enterContext(mock.patch.object(screen, 'SP_FILES', pins))

    def manager(self, command, **kwargs):
        self.calls.append((command, kwargs))
        if command[1] == 'is-active':
            states = self.states
            if len(command) == 3:
                states = [self.polls.pop(0) if len(self.polls) > 1 else self.polls[0]]
            return subprocess.CompletedProcess(command, 0 if 'active' in states else 3, '\n'.join(states) + '\n')
        if command[1] == 'show':
            data = '\n\n'.join('\n'.join(k + '=' + v for k, v in fields.items())
                                for fields in self.fields.values())
            self.change()
            return subprocess.CompletedProcess(command, 0, data + '\n')
        if self.start_error:
            raise self.start_error
        return subprocess.CompletedProcess(command, self.start_code, '')

    def sleep(self, delay):
        self.now += delay

    def dispatch(self):
        self.calls.clear()
        self.log.reset_mock()
        with mock.patch.object(threading, 'Thread') as thread:
            screen.warm(self.root)
            if thread.called:
                self.assertTrue(thread.call_args.kwargs['daemon'])
                thread.return_value.start.assert_called_once()
                thread.return_value.join.assert_not_called()
                self.assertFalse(self.calls)
                thread.call_args.kwargs['target'](*thread.call_args.kwargs['args'])
        return [command for command, _ in self.calls if command[1] not in ('show', 'is-active')]

    def test_only_one_bounded_request_through_the_managed_graph(self):
        self.polls = ['inactive', 'activating', 'active']
        self.assertEqual(self.dispatch(), [START])
        self.assertEqual([cmd[1] for cmd, _ in self.calls],
                         ['is-active'] * 4 + ['show', '--no-block'])
        self.assertEqual(self.calls[-2][0][-2:], ['essway.service', 'sway.service'])
        self.assertGreater(self.now, 10.)
        self.assertLess(self.now, 13.8)
        self.log.assert_called_once_with(1, b'Cubby SP: queued managed UI\n')
        self.assertIn(['systemctl', 'is-active', 'graphical.target', 'seatd.service',
                       'pipewire-pulse.service', 'dbus.service'], [c for c, _ in self.calls])
        for command, kwargs in self.calls:
            self.assertEqual(command[0], 'systemctl')
            self.assertEqual(kwargs['executable'], '/usr/bin/systemctl')
            self.assertFalse(kwargs.get('shell'))
            self.assertTrue(0 < kwargs['timeout'] <= 1)
        self.advise.assert_called_once()

    def test_existing_guards_precede_daemon_and_failures_never_delay_hints(self):
        for path in (self.mount, self.meta, self.plan, self.mem, self.model, self.group):
            old = path.read_bytes()
            path.write_bytes(b'unknown')
            with self.subTest(path=path), mock.patch.object(threading, 'Thread') as worker:
                screen.warm(self.root)
                worker.assert_not_called()
            path.write_bytes(old)
        with mock.patch.object(threading, 'Thread', side_effect=RuntimeError):
            self.assertEqual(screen.warm(self.root), 77)
        with mock.patch.object(screen, 'NATIVE_ROOT', Path('/')), mock.patch.object(threading, 'Thread') as worker:
            self.assertEqual(screen.warm(self.root), 77)
            worker.assert_not_called()
        self.assertFalse(self.calls)

    def test_ineligible_target_deadline_and_failed_queries_stay_stock(self):
        for state in ('inactive', 'failed', 'unknown', ''):
            self.now, self.polls = 13.45, [state]
            self.assertFalse(self.dispatch())
            self.assertLessEqual(self.now, 13.8)
        self.now, self.polls = 13.8, ['active']
        self.assertFalse(self.dispatch())
        self.assertFalse(self.calls)
        self.now = 10
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('systemctl', 1)):
            with mock.patch.object(subprocess, 'run', side_effect=error) as run:
                self.assertFalse(self.dispatch())
                run.assert_called_once()
        for index in range(4):
            self.states = ['active'] * 4
            self.states[index] = 'inactive'
            self.assertFalse(self.dispatch())

    def test_essway_requires_stock_thp_dropin_in_manager_and_on_disk(self):
        for drops in (f'{THP} {DROP}', f'{THP} /run/other.conf {DROP}', f'{THP} {ESSWAY_THP} {DROP} /run/other.conf'):
            with self.subTest(drops=drops), mock.patch.dict(self.fields['essway'], DropInPaths=drops):
                self.assertFalse(self.dispatch())
        self.essway_thp.write_bytes(b'[Service]\nMemoryTHP=always\n')
        self.assertFalse(self.dispatch())
        self.essway_thp.unlink()
        self.assertFalse(self.dispatch())

    def test_changed_units_or_stale_state_never_start(self):
        for name, fields in self.fields.items():
            for key, value in [('Id', 'other.service'), ('ActiveState', 'activating'), ('SubState', 'running'),
                               ('Job', '23'), ('Result', 'exit-code'), ('NRestarts', '1'),
                               ('LoadState', 'masked'), ('NeedDaemonReload', 'yes'), ('FragmentPath', '/tmp/x'),
                               ('DropInPaths', THP + ' /run/other.conf'),
                               ('ExecStart', fields['ExecStart'].replace(' ; ignore_errors=', ' --other ; ignore_errors=')),
                               ('ExecStart', fields['ExecStart'] * 2),
                               ('ExecStart', fields['ExecStart'].replace('pid=0', 'pid=23'))]:
                with self.subTest(unit=name, key=key), mock.patch.dict(fields, {key:value}):
                    self.assertFalse(self.dispatch())

    def test_exact_dependencies_per_property_in_any_order(self):
        for unit, fields in self.fields.items():
            for prop in ('Requires', 'After'):
                deps = fields[prop].split()
                with mock.patch.dict(fields, {prop: ' '.join(reversed(deps))}):
                    self.assertEqual(self.dispatch(), [START])
                for dep in deps:
                    with self.subTest(unit=unit, prop=prop, missing=dep), mock.patch.dict(
                            fields, {prop: ' '.join(d for d in deps if d != dep)}):
                        self.assertFalse(self.dispatch())
            for dep in set(fields['After'].split()) - set(fields['Requires'].split()):
                with self.subTest(unit=unit, misplaced=dep), mock.patch.dict(
                        fields, Requires=fields['Requires'] + ' ' + dep):
                    self.assertFalse(self.dispatch())

    def test_only_exact_regular_v2_panel_dtb_is_eligible(self):
        stock = self.dtb.read_bytes()
        standard = b'S' * len(stock)
        self.synthetic[standard] = RG34XXSP_DTBS['standard'][1]
        self.synthetic[stock[:-1]] = RG34XXSP_DTBS['v2'][1]  # Isolate length from the digest.
        for value in (standard, b'?' * len(stock), stock[:-1]):
            with self.subTest(panel=value[:1], size=len(value)):
                self.dtb.write_bytes(value)
                self.assertFalse(self.dispatch())
        self.dtb.write_bytes(stock)
        other = self.dtb.rename(self.dtb.with_suffix('.other'))
        self.assertFalse(self.dispatch())
        self.dtb.symlink_to(other)
        self.assertFalse(self.dispatch())
        self.dtb.unlink()
        self.dtb.mkdir()
        self.assertFalse(self.dispatch())

    def test_only_matching_bench_or_current_script_pairs(self):
        self.assertEqual(self.dispatch(), [START])
        session = self.session.read_bytes()
        self.session.write_bytes(b'bench session')
        self.assertFalse(self.dispatch())
        self.chroot.write_bytes(b'bench chroot')
        self.assertEqual(self.dispatch(), [START])
        self.session.write_bytes(session)
        self.assertFalse(self.dispatch())

    def test_launch_chain_requires_owner_execute_except_imported_updates(self):
        self.updates.chmod(0o644)
        self.assertEqual(self.dispatch(), [START])
        for path in self.executables:
            with self.subTest(path=path):
                path.chmod(0o655)
                self.assertFalse(self.dispatch())
                path.chmod(0o755)

    def test_guard_must_select_the_current_release_coordinator(self):
        with mock.patch.object(guard, 'BASE', self.base):
            self.assertEqual(Path(guard.session_command()[2]), self.updates)
            other = self.base / 'releases/other/trust'
            other.parent.mkdir()
            self.trust.rename(other)
            baseline = self.coordinator.with_name('coordinator.baseline.py')
            self.assertTrue(baseline.is_file())
            self.assertEqual(Path(guard.session_command()[2]), baseline)
            self.assertFalse(self.dispatch())
            other.rename(self.trust)
            self.assertEqual(self.dispatch(), [START])

    def test_trust_must_be_a_real_directory_in_this_release(self):
        self.trust.rmdir()
        for target in ('missing', 'app', self.base / 'updater'):
            with self.subTest(target=target):
                self.trust.symlink_to(target)
                self.assertFalse(self.dispatch())
            self.trust.unlink()
        self.trust.touch()
        self.assertFalse(self.dispatch())

    def test_trust_on_a_different_device_is_ineligible(self):
        trust = self.trust.stat()

        def fstat(fd):
            info = os.fstat(fd)
            if os.path.samestat(info, trust):
                return os.stat_result((*info[:2], info.st_dev + 1, *info[3:]))
            return info

        with mock.patch.object(screen.os, 'fstat', side_effect=fstat):
            self.assertFalse(self.dispatch())

    def test_recheck_trust_after_manager_query(self):
        self.change = self.trust.rmdir
        self.assertFalse(self.dispatch())
        self.assertFalse(self.trust.exists())
        self.advise.assert_called_once()

    def test_unbridged_factory_coordinator_keeps_normal_startup(self):
        # image.py initially copies the 0644 updates module, not the guarded trampoline.
        shutil.copy2(self.updates, self.coordinator)
        self.guard.unlink()
        self.assertFalse(self.dispatch())

    def test_splash_must_be_regular_nonempty_and_bounded(self):
        other = self.splash.rename(self.splash.with_suffix('.other'))
        self.splash.symlink_to(other)
        self.assertFalse(self.dispatch())
        self.splash.unlink()
        other.rename(self.splash)
        for value in (b'', b'x' * 65537):
            with self.subTest(size=len(value)):
                self.splash.write_bytes(value)
                self.assertFalse(self.dispatch())

    def test_unknown_display_paths_or_firmware_and_redirected_files_fail_closed(self):
        for file in (self.cmdline, self.firmware, self.hdmi, self.dsi, self.drop, self.launcher,
                     self.session, self.chroot, self.coordinator, self.guard, self.updates,
                     *(self.root / name.lstrip('/') for name in screen.SP_FILES)):
            with self.subTest(file=file):
                old = file.read_bytes()
                file.write_bytes(old + b'custom')
                self.assertFalse(self.dispatch())
                file.write_bytes(old)
                if file not in (self.cmdline, self.hdmi, self.dsi):
                    other = file.rename(file.with_suffix('.other'))
                    file.symlink_to(other)
                    self.assertFalse(self.dispatch())
                    file.unlink()
                    other.rename(file)
        self.put('sys/class/drm/card2-DP-1/status', 'disconnected')
        self.assertFalse(self.dispatch())

    def test_recheck_markers_even_dangling_ones_at_dispatch(self):
        for name in (*screen.SKIP, 'flash/CUBBY-USB-DISABLED', 'flash/CUBBY-MANAGEMENT-DISABLED',
                     'storage/.config/autostart.sh', 'run/0-runtime-dir/wayland-0',
                     'run/0-runtime-dir/wayland-1', 'run/0-runtime-dir/sway-ipc.0.123.sock',
                     'run/cubby-launch-failures', 'run/sway/sway-daemon.conf',
                     'run/rocknix/start.desktop', 'storage/.config/boot.hint', 'storage/.update/SYSTEM',
                     'run/rocknix/desktop.hint', 'flash/boot.hint', 'flash/CUBBY-OTHER-DISABLED',
                     'storage/.config/custom_start.sh', 'storage/.please_reset_me',
                     'run/systemd/system/essway.service.d/88-extra.conf', 'run/systemd/system/essway.service',
                     'storage/.config/system.d/sway.service', 'storage/.config/system.d/service.d'):
            with self.subTest(marker=name):
                path = self.root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                self.change = lambda: path.symlink_to('absent')
                self.assertFalse(self.dispatch())
                self.assertTrue(path.is_symlink())
                path.unlink()

    def test_recheck_release_card_memory_display_and_clock_after_manager_query(self):
        for path in (self.mount, self.meta, self.mem, self.plan, self.drop, self.hdmi, self.launcher,
                     self.dtb, self.session, self.chroot, self.coordinator, self.guard, self.updates):
            with self.subTest(path=path):
                old = path.read_bytes()
                self.change = lambda: path.write_bytes(b'changed')
                self.assertFalse(self.dispatch())
                self.assertEqual(path.read_bytes(), b'changed')
                path.write_bytes(old)
        for key in screen.TRIAL_ENV:
            self.change = lambda: screen.os.environ.update({key: ''})
            self.assertFalse(self.dispatch())
            screen.os.environ.clear()
        self.change = lambda: setattr(self, 'now', 14.7)
        self.assertFalse(self.dispatch())
        self.now = 10.
        self.change = lambda: (self.base / 'current').unlink()
        self.assertFalse(self.dispatch())

    def test_reject_ambiguous_or_non_native_contexts(self):
        for name, func in [('geteuid', lambda: 1), ('getuid', lambda: 1),
                           ('uname', lambda: SimpleNamespace(machine='other'))]:
            with self.subTest(name=name), mock.patch.object(screen.os, name, func):
                self.assertFalse(self.dispatch())
                self.assertFalse(self.calls)
        with mock.patch.object(screen.sys, 'argv', [COMMAND, '--relative']):
            self.assertFalse(self.dispatch())
            self.assertFalse(self.calls)
        for key in ('CUBBY_BASE', 'CUBBY_STOCK', 'WAYLAND_DISPLAY', 'DISPLAY', 'SWAYSOCK', 'WLR_DRM_DEVICES'):
            with self.subTest(key=key), mock.patch.dict(screen.os.environ, {key: 'override'}):
                self.assertFalse(self.dispatch())

    def test_conflicting_job_is_not_replaced_or_retried_and_hints_continue(self):
        self.start_code = 1
        self.assertEqual(self.dispatch(), [START])
        self.log.assert_not_called()
        self.advise.assert_called_once()

    def test_no_success_log_or_retry_after_failed_start(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('systemctl', 1)):
            self.start_error = error
            self.assertEqual(self.dispatch(), [START])
            self.log.assert_not_called()

    def test_inconsistent_firmware_metadata_or_missing_flash_is_never_eligible(self):
        stock = self.firmware.read_text()
        for changed in ('VERSION_ID="20261201"', 'NAME="Other"', 'ID=other', 'OS_VERSION="20261101"'):
            with self.subTest(changed=changed):
                self.firmware.write_text(stock + changed + '\n')
                self.assertFalse(self.dispatch())
        self.firmware.write_text(stock)
        flash = self.root / 'flash'
        other = flash.rename(self.root / 'alternate')
        self.assertFalse(self.dispatch())
        flash.symlink_to(other)
        self.assertFalse(self.dispatch())

    def test_redirected_marker_parents_and_missing_audio_readiness(self):
        for path in ('boot', 'updates'):
            directory = self.base / path
            original = directory.rename(directory.with_suffix('.original'))
            directory.symlink_to('missing')
            self.assertFalse(self.dispatch())
            directory.unlink()
            original.rename(directory)
        self.socket_inode = -1
        self.assertFalse(self.dispatch())
        self.pulse.unlink()
        self.assertFalse(self.dispatch())

    def test_unexpected_dependency_and_unknown_driver(self):
        for fields in self.fields.values():
            for key in ('Requires', 'After'):
                with mock.patch.dict(fields, {key: fields[key] + ' custom.service'}):
                    self.assertFalse(self.dispatch())
        driver = self.root / 'sys/class/drm/card0/device/driver'
        driver.unlink()
        driver.symlink_to(self.root / 'sun4i-drm')
        self.assertFalse(self.dispatch())

    def test_bundled_updated_launcher_only_accepts_the_documented_link(self):
        archive = 'b' * 64
        new = self.base / ('releases/app-35000-' + archive[:16])
        self.release.rename(new)
        (self.base / 'current').unlink()
        (self.base / 'current').symlink_to(new.relative_to(self.base))
        (new / 'image.json').unlink()
        (new / 'release.json').write_text(json.dumps(dict(
            schema=2, kind='platform', product='cubby-rg353v', sequence=35000, channel='stable',
            architecture='aarch64', rocknix='20261101', supervisor_api=2,
            archive={'sha256': archive}, runtime={'sha256': screen.RUNTIME})))
        runtime = self.base / 'runtimes' / screen.RUNTIME
        runtime.parent.mkdir()
        (new / 'rootfs').rename(runtime)
        (new / 'rootfs').symlink_to('../../runtimes/' + screen.RUNTIME)
        device = new / 'device'
        bundled = new / 'app/runtime/native/rg353v/device'
        for script in device.iterdir():
            script.rename(bundled / script.name)
        device.rmdir()
        device.symlink_to('app/runtime/native/rg353v/device')
        self.assertEqual(self.dispatch(), [START])
        (new / 'trust').rmdir()
        self.assertFalse(self.dispatch())
        (new / 'trust').mkdir()
        device.unlink()
        device.symlink_to('app/runtime/native/rg353v/boot-screen/../device')
        self.assertFalse(self.dispatch())

    def test_reject_late_missing_runtime_and_launcher_components(self):
        for file in (self.runtime_files[-1], *self.executables, self.updates):
            with self.subTest(path=file):
                moved = file.with_suffix('.away')
                self.change = lambda: file.rename(moved)
                self.assertFalse(self.dispatch())
                moved.rename(file)
        self.launcher.chmod(0o644)
        self.change = lambda: None
        self.assertFalse(self.dispatch())

    def test_redirected_dropin_parent_boot_service_or_non_primary_runtime(self):
        parent = self.drop.parent
        alternate = parent.rename(parent.with_name('other'))
        parent.symlink_to(alternate)
        self.assertFalse(self.dispatch())
        parent.unlink()
        alternate.rename(parent)
        persistent = self.put('storage/.config/system.d/cubby-boot-screen.service', 'other')
        self.assertFalse(self.dispatch())
        persistent.unlink()
        rootfs = self.release / 'rootfs'

        def replace_runtime():
            rootfs.rename(rootfs.with_name('old'))
            rootfs.mkdir()

        self.change = replace_runtime
        self.assertFalse(self.dispatch())

    def test_pinned_stock_manifest(self):
        # Canonical path-to-SHA map of the measured stock inputs. No private files needed.
        self.assertEqual(hashlib.sha256(json.dumps(STOCK_PINS, sort_keys=True).encode()).hexdigest(),
                         '2a6f16342c17d370b97ccc509c90aa803fabdfc2bfe0e2724259462f05410430')

    def test_poller_does_not_hold_read_ahead_open(self):
        entered, resume, done = threading.Event(), threading.Event(), threading.Event()
        worker = screen.early_service

        def guarded_worker(*args):
            try:
                worker(*args)
            finally:
                done.set()

        def paused(*args, **kwargs):
            entered.set()
            if not resume.wait(2):
                raise subprocess.TimeoutExpired('systemctl', 1)
            return self.manager(*args, **kwargs)

        with mock.patch.object(screen, 'early_service', guarded_worker), mock.patch.object(
                subprocess, 'run', side_effect=paused):
            try:
                self.assertEqual(screen.warm(self.root), 77)
                self.advise.assert_called_once()
                self.assertTrue(entered.wait(1))
                self.assertFalse(done.is_set())
            finally:
                resume.set()
                self.assertTrue(done.wait(2))
        self.assertEqual([cmd for cmd, _ in self.calls if cmd == START], [START])

    def test_poll_reply_arriving_at_cutoff_cannot_authorize_a_request(self):
        def late(*args, **kwargs):
            self.now = 13.8
            return self.manager(*args, **kwargs)

        self.now = 13.75
        with mock.patch.object(subprocess, 'run', side_effect=late):
            self.assertFalse(self.dispatch())
            self.assertEqual(len(self.calls), 1)
            self.assertAlmostEqual(self.calls[0][1]['timeout'], .05)

    def test_only_time_left_is_available_for_start(self):
        self.change = lambda: setattr(self, 'now', 14.65)
        self.assertEqual(self.dispatch(), [START])
        self.assertAlmostEqual(self.calls[-1][1]['timeout'], .05)
