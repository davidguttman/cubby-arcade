"""Cold-boot hints exercise a fake card and clock, never the host's page cache."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from rocknix import image, update_release, updates

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = Path('runtime/native/rg353v/boot-screen')
COMMAND = '/storage/cubby/current/app/runtime/native/rg353v/boot-screen/boot-screen.py'
CGROUP = '0::/system.slice/cubby-boot-screen.service\n'
SEED = '372a9f5882690fa347fa2badbd913c08cfdf13bb633bfcd0854cb2de185b0c31'

spec = importlib.util.spec_from_file_location('boot_screen', ROOT / BUNDLE / 'boot-screen.py')
screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(screen)
# Keep OS patches local to this private module, not other threads in the suite.
screen.os = SimpleNamespace(**vars(os))
screen.os.environ = {}


class EntryTests(unittest.TestCase):
    def test_non_service_or_missing_cgroup_never_starts_a_thread(self):
        for group in ('', '0::/user.slice/cubby-boot-screen.service\n',
                      '1:name=systemd:/system.slice/cubby-boot-screen.service\n',
                      CGROUP.rstrip() + '/child\n', CGROUP + '0::/other\n', FileNotFoundError()):
            with self.subTest(group=group), mock.patch.object(sys, 'argv', [COMMAND]), \
                    mock.patch.object(Path, 'read_bytes', return_value=b'Anbernic RG34XX-SP\0'), \
                    mock.patch.object(Path, 'read_text', autospec=True, side_effect=[group]) as read, \
                    mock.patch.object(screen, 'run') as run, mock.patch.object(threading, 'Thread') as worker:
                screen.main()
                run.assert_called_once()
                worker.assert_not_called()
                read.assert_called_once_with(Path('/proc/self/cgroup'))

    def test_only_the_unmodified_sp_service_command_starts_a_daemon(self):
        unit = (ROOT / BUNDLE / 'cubby-boot-screen.service').read_text()
        self.assertIn(f'ExecStart=/usr/bin/python3 {COMMAND}\n', unit)
        for model, args, expected in [
                (updates.RG34XXSP_MODEL, [COMMAND], True),
                ('Anbernic RG353V', [COMMAND], False),
                ('Unknown', [COMMAND], False),
                (updates.RG34XXSP_MODEL, ['boot-screen.py'], False),
                *[(updates.RG34XXSP_MODEL, [COMMAND, *flags], False) for flags in
                  (['--relative'], ['--no-framebuffer'], ['--model-file', 'model'],
                   ['--runtime-dir', 'test'], ['--limit', '1'])]]:
            with self.subTest(model=model, args=args), mock.patch.object(sys, 'argv', args), \
                    mock.patch.object(Path, 'read_text', return_value=CGROUP), \
                    mock.patch.object(Path, 'read_bytes', return_value=model.encode() + b'\0'), \
                    mock.patch.object(screen, 'run') as run, mock.patch.object(threading, 'Thread') as worker:
                screen.main()
                run.assert_called_once()
                if expected:
                    worker.assert_called_once_with(target=screen.warm_browser, daemon=True)
                    worker.return_value.start.assert_called_once()
                    worker.return_value.join.assert_not_called()
                else:
                    worker.assert_not_called()

    @mock.patch.object(Path, 'read_text', return_value=CGROUP)
    def test_main_can_return_while_the_worker_is_still_blocked(self, _):
        started, release, done = threading.Event(), threading.Event(), threading.Event()

        def blocked():
            started.set()
            release.wait(2)
            done.set()

        with mock.patch.object(sys, 'argv', [COMMAND]), \
                mock.patch.object(Path, 'read_bytes', return_value=b'Anbernic RG34XX-SP\0'), \
                mock.patch.object(screen, 'run') as run, mock.patch.object(screen, 'warm_browser', blocked):
            try:
                screen.main()
                run.assert_called_once()
                self.assertTrue(started.wait(1))
                self.assertFalse(done.is_set())
            finally:
                release.set()
                done.wait(1)

    @mock.patch.object(Path, 'read_text', return_value=CGROUP)
    def test_startup_and_worker_failures_never_stop_the_screen(self, _):
        with mock.patch.object(sys, 'argv', [COMMAND]), \
                mock.patch.object(Path, 'read_bytes', return_value=b'Anbernic RG34XX-SP\0'), \
                mock.patch.object(screen, 'run') as run, \
                mock.patch.object(threading.Thread, 'start', side_effect=[RuntimeError(), MemoryError()]) as start:
            screen.main()
            screen.main()
            self.assertEqual(start.call_count, 2)
            self.assertEqual(run.call_count, 2)
        with mock.patch.object(screen.os, 'nice', side_effect=OSError('unavailable')):
            self.assertEqual(screen.warm_browser(), 0)

    def test_daemon_does_not_load_code_from_a_redirected_sibling(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(sys, 'dont_write_bytecode', False), \
                mock.patch.object(screen.os, 'nice') as nice, mock.patch.object(screen.os, 'write') as log, \
                mock.patch.object(screen, '__file__', str(Path(tmp) / 'app/boot-screen.py')), \
                mock.patch.object(screen, 'warm', return_value=1234) as warm:
            outside = Path(tmp) / 'outside'
            outside.mkdir()
            (Path(tmp) / 'app').symlink_to(outside)
            helper = outside / 'sp_readahead.py'
            helper.write_text('import os\nos.write(1, b"unexpected code")\ndef warm(): return 9999')
            size = screen.warm_browser()
            warm.assert_called_once_with()
            self.assertEqual(size, 1234)
            self.assertGreater(nice.call_args.args[0], 0)
            log.assert_called_once_with(1, b'Cubby SP readahead: 1234 bytes hinted\n')
            self.assertEqual(list(outside.iterdir()), [helper])
            self.assertFalse(sys.dont_write_bytecode)

    def test_signed_bundles_include_screen_and_unmodified_public_map(self):
        for entries in (update_release.app_entries, update_release.platform_entries):
            files = dict(entries(ROOT))
            for name in ('boot-screen.py', 'sp_readahead.json'):
                self.assertEqual(files[str(BUNDLE / name)], ROOT / BUNDLE / name)
        data = json.loads((ROOT / BUNDLE / 'sp_readahead.json').read_bytes())
        self.assertEqual(data['runtime_sha256'], updates.RUNTIME)
        self.assertEqual(len(data['files']), 63)
        canonical = json.dumps(data, separators=(',', ':')) + '\n'
        self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(), SEED)


class HintTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.base = self.root / 'storage/cubby'
        self.release = self.base / 'releases/image-0.35.0-aaaaaaaaaaaa'
        self.runtime = self.release / 'rootfs'
        self.runtime.mkdir(parents=True)
        (self.base / 'current').symlink_to(self.release.relative_to(self.base))
        self.meta = image.image_update_identity({'version': '0.35.0', 'source_commit': 'a' * 40})
        (self.release / 'image.json').write_text(json.dumps(self.meta))
        self.map = self.release / 'app' / BUNDLE / 'sp_readahead.json'
        self.map.parent.mkdir(parents=True)
        self.map.write_bytes((ROOT / BUNDLE / self.map.name).read_bytes())
        self.data = json.loads(self.map.read_bytes())
        self.expected = []
        for name, size, ranges in self.data['files']:
            path = self.runtime / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('wb') as file:
                file.truncate(size)
            inode = path.stat().st_ino
            for start, end in ranges:
                limit = min(size, end * 4096)
                for offset in range(start * 4096, limit, 256 * 1024):
                    self.expected.append((inode, offset, min(256 * 1024, limit - offset)))
        self.ready = self.root / 'var/run/0-runtime-dir/cubby-ui-ready'
        self.ready.parent.mkdir(parents=True)
        self.mem = self.root / 'proc/meminfo'
        self.mem.parent.mkdir()
        self.mem.write_text('MemTotal: 950000 kB\nMemAvailable: 640000 kB\n')
        self.mountinfo = self.root / 'proc/self/mountinfo'
        self.mountinfo.parent.mkdir()
        dev = self.base.stat().st_dev
        self.device = f'{os.major(dev)}:{os.minor(dev)}'
        self.mount = f'36 21 {self.device} / /storage rw,noatime shared:4 - ext4 /dev/mmcblk0p2 rw,data=ordered\n'
        self.mountinfo.write_text('21 0 7:0 / / ro - squashfs /dev/loop0 ro\n' + self.mount)
        self.age = 7.0
        self.hints = []
        self.on_hint = lambda: None

        def clock(kind):
            self.assertEqual(kind, time.CLOCK_BOOTTIME)
            return self.age

        def sleep(delay):
            self.age += delay

        def advise(fd, offset, size, advice):
            self.assertEqual(advice, os.POSIX_FADV_WILLNEED)
            self.assertGreaterEqual(self.age, 8.5)
            self.assertLess(self.age, 22.5)
            self.hints.append((os.fstat(fd).st_ino, offset, size))
            self.on_hint()

        worker_time = SimpleNamespace(CLOCK_BOOTTIME=time.CLOCK_BOOTTIME, clock_gettime=clock, sleep=sleep)
        self.enterContext(mock.patch.object(screen, 'time', worker_time))
        self.enterContext(mock.patch.object(screen.os, 'posix_fadvise', advise))

    def test_unrelated_thread_sleep_does_not_advance_worker_clock(self):
        def on_hint():
            if len(self.hints) == 1:
                other = threading.Thread(target=time.sleep, args=(0.001,))
                other.start()
                other.join()

        self.on_hint = on_hint
        self.assertEqual(screen.warm(self.root), 204447440)
        self.assertEqual(self.age, 8.5)

    def test_only_writable_primary_ext4_storage_is_eligible(self):
        self.mountinfo.unlink()
        self.assertEqual(screen.warm(self.root), 0)
        for mount in ('', 'bad mountinfo', self.mount + self.mount,
                      self.mount.replace('/storage', '/storage2'), self.mount.replace(' / /', ' /subdir /'),
                      self.mount.replace('rw,noatime', 'ro,noatime'), self.mount.replace('rw,data', 'ro,data'),
                      self.mount.replace('rw,noatime', 'noatime'), self.mount.replace('rw,data', 'data'),
                      self.mount.replace('ext4', 'vfat'), self.mount.replace('mmcblk0p2', 'mmcblk1p2'),
                      self.mount.replace(self.device, '999:999')):
            with self.subTest(mount=mount):
                self.mountinfo.write_text(mount)
                self.assertEqual(screen.warm(self.root), 0)
                self.assertFalse(self.hints)
                self.assertEqual(self.age, 7.0)

    def test_storage_must_still_be_writable_after_waiting(self):
        def remount(delay):
            self.age += delay
            self.mountinfo.write_text(self.mount.replace('rw,noatime', 'ro,noatime'))

        with mock.patch.object(screen.time, 'sleep', side_effect=remount) as sleep:
            self.assertEqual(screen.warm(self.root), 0)
            sleep.assert_called_once_with(1.5)
            self.assertFalse(self.hints)

    def test_metadata_directories_and_runtime_files_must_stay_on_storage(self):
        fstat = os.fstat
        for path in (self.base, self.release, self.map.parent, self.map,
                     self.runtime / 'usr', self.runtime / self.data['files'][0][0]):
            inode = path.stat().st_ino

            def crossed(fd):
                info = fstat(fd)
                if info.st_ino == inode:
                    return os.stat_result((*info[:2], info.st_dev + 1, *info[3:]))
                return info

            with self.subTest(path=path), mock.patch.object(screen.os, 'fstat', crossed):
                self.assertEqual(screen.warm(self.root), 0)
                self.assertFalse(self.hints)

    def test_exact_ranges_and_eof_no_app_or_card_writes(self):
        def inventory():
            return {path: path.lstat().st_mtime_ns for path in self.root.rglob('*')}
        read = os.read
        allowed = {(self.release / 'image.json').stat().st_ino, self.map.stat().st_ino}

        def metadata_only(fd, size):
            self.assertIn(os.fstat(fd).st_ino, allowed)
            return read(fd, size)

        before = inventory()
        with mock.patch.object(screen.os, 'read', metadata_only):
            self.assertEqual(screen.warm(self.root), 204447440)
        self.assertEqual(self.age, 8.5)
        self.assertEqual(self.hints, self.expected)
        self.assertEqual(sum(size for _, _, size in self.hints), 204447440)
        self.assertEqual(inventory(), before)

    def share(self):
        shared = self.base / 'runtimes' / updates.RUNTIME
        shared.parent.mkdir()
        self.runtime.rename(shared)
        self.runtime.symlink_to('../../runtimes/' + updates.RUNTIME)
        return shared

    def test_migrated_image_and_both_installed_update_formats(self):
        self.mountinfo.write_text(f'36 21 {self.device} / /storage rw - ext4 /dev/mmcblk0p2 rw\n')
        self.share()
        screen.warm(self.root)
        self.assertEqual(self.hints, self.expected)
        (self.release / 'image.json').unlink()
        for schema, kind, runtime in [(1, 'app', {'runtime_sha256': updates.RUNTIME}),
                                      (2, 'platform', {'runtime': {'sha256': updates.RUNTIME}})]:
            meta = dict(schema=schema, kind=kind, product='cubby-rg353v', architecture='aarch64',
                        version='0.36.0', sequence=36000, archive={'sha256': 'b' * 64},
                        supervisor_api=schema, channel='stable', rocknix='20261101', **runtime)
            new = self.base / 'releases' / updates.Manager.release_id(meta)
            self.release = self.release.rename(new)
            (self.base / 'current').unlink()
            (self.base / 'current').symlink_to(new.relative_to(self.base))
            (new / 'release.json').write_text(json.dumps(meta))
            self.hints.clear()
            screen.warm(self.root)
            self.assertEqual(self.hints, self.expected)
            self.hints.clear()
            for invalid in (json.dumps(meta).replace(updates.RUNTIME, '0' * 64),
                            json.dumps(dict(meta, architecture='other')), json.dumps(dict(meta, sequence=4))):
                (new / 'release.json').write_text(invalid)
                screen.warm(self.root)
                self.assertFalse(self.hints, 'unrecognised update identity')

    def test_no_work_during_resize_disable_reset_activation_trial_or_ready(self):
        for marker in ('storage/.please_resize_me', 'flash/CUBBY-DISABLED', 'storage/cubby/DISABLED',
                       'storage/cubby/updates/pending.json', 'storage/cubby/boot/activate.json',
                       'storage/cubby/boot/trial-attempted', 'storage/cubby/factory-reset',
                       'var/run/0-runtime-dir/cubby-ui-ready'):
            with self.subTest(marker=marker):
                path = self.root / marker
                path.parent.mkdir(exist_ok=True, parents=True)
                path.symlink_to('missing')  # Even a dangling marker means skip.
                screen.warm(self.root)
                self.assertFalse(self.hints)
                path.unlink()
        for key in ('CUBBY_TRIAL_ACTIVE', 'CUBBY_UPDATE_TRIAL', 'CUBBY_ENTRY_PROBE'):
            with mock.patch.dict(screen.os.environ, {key: '1'}):
                screen.warm(self.root)
                self.assertFalse(self.hints)

    def test_low_or_unknown_available_memory_and_late_boot_skip(self):
        with mock.patch.object(screen.time, 'sleep', lambda _: setattr(self, 'age', 22.5)):
            screen.warm(self.root)  # A late wake is not a fresh 14-second budget.
        self.assertEqual(self.age, 22.5)
        screen.warm(self.root)
        self.age = 9
        for value in ('MemFree: 900000 kB', 'MemAvailable: 307200 kB', 'MemAvailable: 900000 bytes', ''):
            self.mem.write_text(value)
            screen.warm(self.root)
        self.assertFalse(self.hints)

    def test_deadline_and_ui_ready_interrupt_even_a_large_file(self):
        for stop in (lambda: setattr(self, 'age', 22.5), self.ready.touch):
            self.hints.clear()
            self.age = 10
            self.on_hint = stop
            screen.warm(self.root)
            self.assertEqual(self.hints, self.expected[:1])

    def test_activation_interrupts_hints_and_memory_is_rechecked_during_large_files(self):
        pending = self.base / 'updates/pending.json'
        pending.parent.mkdir()
        self.on_hint = pending.touch
        screen.warm(self.root)
        self.assertEqual(len(self.hints), 1)
        pending.unlink()
        self.hints.clear()

        def pressure():
            if len(self.hints) == 1:
                self.mem.write_text('MemAvailable: 102400 kB')
        self.on_hint = pressure
        screen.warm(self.root)
        self.assertLessEqual(sum(size for _, _, size in self.hints), 4 * 1024**2)

    def test_hint_failure_and_missing_or_symlinked_metadata_fail_closed(self):
        with mock.patch.object(screen.os, 'posix_fadvise', side_effect=OSError('not supported')) as advise:
            screen.warm(self.root)
            advise.assert_called_once()
        for path in (self.map, self.release / 'image.json'):
            outside = path.rename(self.root / 'outside')
            screen.warm(self.root)
            path.symlink_to(outside)
            screen.warm(self.root)
            path.unlink()
            outside.rename(path)
        self.assertFalse(self.hints)

    def test_map_cannot_be_redirected_by_a_symlinked_app_directory(self):
        app = self.release / 'app'
        elsewhere = app.rename(self.root / 'elsewhere')
        app.symlink_to(elsewhere)
        self.assertEqual(screen.warm(self.root), 0)
        self.assertFalse(self.hints)

    def test_bad_image_or_unrecognised_runtime_link_never_hints(self):
        path = self.release / 'image.json'
        for bad in ({'product': 'other'}, {'schema': True}, {'kind': 'app'}, {'runtime_sha256': '0'*64},
                    {'source_commit': 'bad'}):
            path.write_text(json.dumps(dict(self.meta, **bad)))
            screen.warm(self.root)
            self.assertFalse(self.hints)
        path.write_text(json.dumps(self.meta))
        shared = self.share()
        self.runtime.unlink()
        self.runtime.symlink_to(shared)  # Resolvable, but not the updater's exact link.
        screen.warm(self.root)
        self.assertFalse(self.hints)

    def test_do_not_warm_a_different_valid_release_after_sleep(self):
        current = self.base / 'current'
        current.unlink()
        current.symlink_to('releases/image-0.34.0-bbbbbbbbbbbb')

        def switched(delay):
            self.age += delay
            current.unlink()
            current.symlink_to(self.release.relative_to(self.base))

        with mock.patch.object(screen.time, 'sleep', side_effect=switched) as sleep:
            screen.warm(self.root)
            sleep.assert_called_once_with(1.5)
        self.assertEqual(len(self.hints), 0)

    def test_release_switch_or_noncanonical_current_stops_immediately(self):
        current = self.base / 'current'

        def switch():
            current.unlink()
            current.symlink_to(self.release)  # Same directory, not the canonical link.
        self.on_hint = switch
        screen.warm(self.root)
        self.assertEqual(self.hints, self.expected[:1])
        self.hints.clear()
        screen.warm(self.root)
        self.assertFalse(self.hints)

    def test_even_in_bounds_map_edits_do_not_broaden_the_verified_plan(self):
        self.data['files'][-1][2][0][1] += 1
        self.map.write_text(json.dumps(self.data))
        screen.warm(self.root)
        self.assertEqual(len(self.hints), 0)

    def test_bad_plan_is_rejected_before_any_hint(self):
        self.map.write_text(json.dumps(dict(self.data, runtime_sha256='f' * 64)))
        screen.warm(self.root)
        self.assertFalse(self.hints)
        for bad in (['../state/save', 30, [[0, 1]]], ['/usr/bin/bash', 30, [[0, 1]]],
                    ['usr/bin/bash', 30, [[0, 2]]], ['usr/bin/bash', 30, [[-1, 1]]],
                    ['usr/bin/bash', 30, [[0, False]]], ['usr/bin/bash', 30, [[0, 1], [0, 1]]],
                    ['usr/bin/bash', 256 * 1024**2, [[0, 65536]]]):
            self.data['files'][-1] = bad
            self.map.write_text(json.dumps(self.data))
            screen.warm(self.root)
            self.assertFalse(self.hints)

    def test_wrong_size_cannot_report_success_after_an_earlier_valid_file(self):
        second = self.runtime / self.data['files'][1][0]
        second.write_bytes(b'')
        self.assertEqual(screen.warm(self.root), 0)
        self.assertNotIn(second.stat().st_ino, {ino for ino, _, _ in self.hints})

    def test_invalid_files_and_symlinked_ancestors_cannot_escape(self):
        first = self.runtime / self.data['files'][0][0]
        outside = self.root / 'outside'
        first.rename(outside)
        first.symlink_to(outside)
        screen.warm(self.root)
        first.unlink()
        first.touch()
        screen.warm(self.root)
        first.unlink()
        first.mkdir()
        screen.warm(self.root)
        first.rmdir()
        outside.rename(first)
        (self.runtime / 'usr').rename(outside)
        (self.runtime / 'usr').symlink_to(outside)
        screen.warm(self.root)
        self.assertFalse(self.hints)

    def test_wayland_module_skips_gtk4_and_prioritizes_core_runtime_before_llvm(self):
        wl = self.release / screen.WL_MODULE
        wl.parent.mkdir(parents=True)
        wl.write_bytes(b'\x7fELF')
        skipped = {
            (self.runtime / name).stat().st_ino
            for name, _, _ in self.data['files']
            if name.startswith(screen.WL_SKIP_LIBS)
        }
        self.assertTrue(skipped)
        read = os.read
        allowed = {(self.release / 'image.json').stat().st_ino, self.map.stat().st_ino}
        def metadata_only(fd, size):
            self.assertIn(os.fstat(fd).st_ino, allowed)
            return read(fd, size)
        with mock.patch.object(screen.os, 'read', metadata_only):
            hinted_bytes = screen.warm(self.root)
        ordered_files = sorted(
            (item for item in self.data['files'] if not item[0].startswith(screen.WL_SKIP_LIBS)),
            key=screen._wl_order,
        )
        expected = []
        for name, size, ranges in ordered_files:
            inode = (self.runtime / name).stat().st_ino
            for start, end in ranges:
                limit = min(size, end * 4096)
                for offset in range(start * 4096, limit, 256 * 1024):
                    expected.append((inode, offset, min(256 * 1024, limit - offset)))
        self.assertEqual(self.hints, expected)
        self.assertEqual(hinted_bytes, sum(size for _, _, size in expected))
        # python3.13 is hinted ahead of libWPEWebKit, and libWPEWebKit ahead of libLLVM.
        first_seen = {}
        for index, (ino, _, _) in enumerate(self.hints):
            first_seen.setdefault(ino, index)
        py_ino = (self.runtime / 'usr/bin/python3.13').stat().st_ino
        wpe_ino = (self.runtime / 'usr/lib/aarch64-linux-gnu/libWPEWebKit-2.0.so.1.5.8').stat().st_ino
        llvm_ino = (self.runtime / 'usr/lib/aarch64-linux-gnu/libLLVM.so.19.1').stat().st_ino
        self.assertLess(first_seen[py_ino], first_seen[wpe_ino])
        self.assertLess(first_seen[wpe_ino], first_seen[llvm_ino])

    def test_squashfs_runtime_hints_archive_in_image_and_platform_update_layouts(self):
        sq = self.runtime / 'rootfs.sq'
        with sq.open('wb') as stream:
            stream.truncate(700 * 1024)
        self.assertEqual(screen.warm(self.root), 700 * 1024)
        self.assertEqual(self.hints, [
            (sq.stat().st_ino, 0, 256 * 1024),
            (sq.stat().st_ino, 256 * 1024, 256 * 1024),
            (sq.stat().st_ino, 512 * 1024, 188 * 1024),
        ])
        # Also test a schema-2 platform update using SQUASHFS_RUNTIME in shared runtimes/.
        self.hints.clear()
        self.age = 7.0
        shared = self.base / 'runtimes' / screen.SQUASHFS_RUNTIME
        shared.parent.mkdir()
        self.runtime.rename(shared)
        self.runtime.symlink_to('../../runtimes/' + screen.SQUASHFS_RUNTIME)
        (self.release / 'image.json').unlink()
        meta = dict(schema=2, kind='platform', product='cubby-rg353v', architecture='aarch64',
                    version='0.70.0', sequence=700001, archive={'sha256': 'b' * 64},
                    supervisor_api=2, channel='stable', rocknix='20261101',
                    runtime={'sha256': screen.SQUASHFS_RUNTIME})
        new = self.base / 'releases' / updates.Manager.release_id(meta)
        self.release = self.release.rename(new)
        (self.base / 'current').unlink()
        (self.base / 'current').symlink_to(new.relative_to(self.base))
        (new / 'release.json').write_text(json.dumps(meta))
        self.assertEqual(screen.warm(self.root), 700 * 1024)
        self.assertEqual(len(self.hints), 3)
