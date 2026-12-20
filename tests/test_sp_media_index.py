"""SP first boot: exercise real registry bytes, never the host's cache or network."""
import errno
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

from rocknix import server
from runtime.native.rg353v import sp_media as media


class StartupTests(unittest.TestCase):
    def start(self, profile='rg34xxsp', app='/opt/cubby', data='/var/lib/handheld', **env):
        events = []
        state = SimpleNamespace(device_profile=profile, app=Path(app), data=Path(data))
        normal = dict(CUBBY_IMPORT_GATE='1', CUBBY_UPDATE_TRIAL='',
                      XDG_CACHE_HOME='/var/lib/handheld/cache')

        def seed(path):
            events.append(('seed', path))
            raise RuntimeError('optional hook')

        with mock.patch.dict(os.environ, normal | env, clear=True), \
                mock.patch.object(Path, 'is_file', side_effect=lambda: events.append('ready') or True), \
                mock.patch.object(Path, 'is_socket', side_effect=lambda: events.append('socket') or True), \
                mock.patch.object(server, 'State', side_effect=lambda *a, **k: events.append('state') or state), \
                mock.patch.object(server.network, 'Onboarding'), mock.patch.object(server.updates, 'HostClient'), \
                mock.patch.object(server.network, 'HostClient'), mock.patch.object(server.threading, 'Thread'), \
                mock.patch.object(media, 'seed', seed), \
                mock.patch.object(server, 'make_server') as make:
            make.return_value.serve_forever.side_effect = lambda: events.append('serve')
            server.main()
        return events

    def test_after_reset_before_http_and_optional_failure_does_not_block_boot(self):
        self.assertEqual(self.start(), ['ready', 'socket', 'state', ('seed', Path('/var/lib/handheld')), 'serve'])

    def test_unready_reset_gate_prevents_state_and_seed(self):
        with mock.patch.dict(os.environ, CUBBY_IMPORT_GATE='1'), \
                mock.patch.object(Path, 'is_file', return_value=False), \
                mock.patch.object(server.time, 'monotonic', side_effect=[0, 6]), \
                mock.patch.object(server, 'State') as state, mock.patch.object(media, 'seed') as seed:
            with self.assertRaisesRegex(SystemExit, 'readiness timed out'):
                server.main()
            state.assert_not_called()
            seed.assert_not_called()

    def test_only_normal_sp_chroot_entry(self):
        for change in [dict(profile='rg353v'), dict(profile=None), dict(app='/host'), dict(data='/host'),
                       dict(XDG_CACHE_HOME='/host'), dict(CUBBY_IMPORT_GATE=''), dict(CUBBY_ENTRY_PROBE='1'),
                       dict(CUBBY_TRIAL_ACTIVE='token'), dict(CUBBY_UPDATE_TRIAL='token'),
                       dict(CUBBY_NETWORK_SIMULATION='1')]:
            with self.subTest(change=change):
                self.assertEqual(self.start(**change)[-2:], ['state', 'serve'])

    def test_state_constructor_alone_does_not_seed(self):
        with tempfile.TemporaryDirectory() as data, mock.patch.object(server, 'host_profile', return_value='rg34xxsp'), \
                mock.patch.object(media, 'seed') as seed:
            server.State(Path(__file__).resolve().parents[1], data)
            seed.assert_not_called()


class SeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.plugins = Path(directory.name)
        metadata = []
        for i in range(258):
            plugin = cls.plugins / f'libgst{i:03}.so'
            plugin.touch()
            os.utime(plugin, (100, 100))
            metadata.append((plugin.name, 0, 100))
        cls.digest = hashlib.sha256(json.dumps(metadata).encode()).hexdigest()

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.data = self.root / 'state'
        self.data.mkdir()
        self.cache = self.data / 'cache/gstreamer-1.0'
        self.index = self.cache / 'registry.aarch64.bin'
        self.stamp = self.root / 'packages.tsv'
        stamp = b'a' * 14492
        self.stamp.write_bytes(stamp)
        patch = mock.patch.multiple(media, STAMP=self.stamp, STAMP_SHA=hashlib.sha256(stamp).hexdigest(),
                                    PLUGINS=self.plugins, PLUGINS_SHA=self.digest)
        patch.start()
        self.addCleanup(patch.stop)

    def require_publication(self):
        # Probe the test filesystem independently of seed; some Linux mounts
        # cannot publish anonymous files, so only skip the success-path tests.
        if not getattr(os, 'O_TMPFILE', 0) or not hasattr(os, 'link'):
            self.skipTest('no anonymous file publication')
        try:
            directory = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
            self.addCleanup(os.close, directory)
            fd = os.open('.', os.O_TMPFILE | os.O_WRONLY, 0o600, dir_fd=directory)
            self.addCleanup(os.close, fd)
            os.link(f'/proc/self/fd/{fd}', 'probe', dst_dir_fd=directory, follow_symlinks=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest(str(error))

    def test_missing_cache_gets_only_verified_private_index(self):
        self.require_publication()
        media.seed(self.data)
        self.assertEqual(self.index.read_bytes(), gzip.decompress(media.BUNDLE.read_bytes()))
        self.assertEqual(self.index.stat().st_mode & 0o777, 0o600)
        self.assertEqual(set(self.data.rglob('*')), {self.data / 'cache', self.cache, self.index})

    def test_existing_even_empty_or_dangling_never_starts_runtime_check(self):
        self.cache.mkdir(parents=True)
        with mock.patch.object(media, '_registry') as registry:
            for create in (self.index.touch, lambda: self.index.write_bytes(b'local'),
                           lambda: self.index.symlink_to(self.stamp),
                           lambda: self.index.symlink_to(self.root / 'missing')):
                create()
                before = self.index.lstat()
                media.seed(self.data)
                self.assertEqual(self.index.lstat(), before)
                self.index.unlink()
            registry.assert_not_called()

    def test_no_symlink_in_cache_hierarchy(self):
        outside = self.root / 'outside'
        outside.mkdir()
        self.data.rmdir()
        for path in (self.data, self.data / 'cache', self.cache):
            with self.subTest(path=path):
                path.symlink_to(outside)
                media.seed(self.data)
                self.assertEqual(list(outside.iterdir()), [])
                path.unlink()
                path.mkdir()

    def test_recheck_cache_directory_after_validation(self):
        self.cache.mkdir(parents=True)
        outside = self.root / 'outside'
        outside.mkdir()

        def swap():
            self.cache.rmdir()
            self.cache.symlink_to(outside)
            return b'raw'

        with mock.patch.object(media, '_registry', swap):
            media.seed(self.data)
        self.assertEqual(list(outside.iterdir()), [])

    def test_missing_wrong_oversized_or_nonregular_stamp(self):
        self.stamp.unlink()
        for contents in (None, b'x' * 14492, b'a' * 14493, 'fifo'):
            if contents == 'fifo':
                self.stamp.unlink()
                os.mkfifo(self.stamp)
            elif contents:
                self.stamp.write_bytes(contents)
            media.seed(self.data)
            self.assertFalse(self.index.exists())

    def test_plugin_count_and_metadata_must_match(self):
        plugin = self.plugins / 'libgst000.so'
        try:
            plugin.unlink()
            media.seed(self.data)
            self.assertFalse(self.index.exists())
            plugin.touch()
            os.utime(plugin, (101, 101))
            media.seed(self.data)
            self.assertFalse(self.index.exists())
        finally:
            plugin.touch()
            os.utime(plugin, (100, 100))

    def test_bundle_checked_before_inflation_and_raw_hash_checked_before_publication(self):
        packed = media.BUNDLE.read_bytes()
        other = self.root / 'other.gz'
        with mock.patch.object(media, 'BUNDLE', other), mock.patch.object(media, '_inflate') as inflate:
            for contents in (packed[:-1], packed + b'x', packed[:-1] + b'x'):
                other.write_bytes(contents)
                media.seed(self.data)
                self.assertFalse(self.index.exists())
            inflate.assert_not_called()
        with mock.patch.object(media, 'RAW_SHA', 'bad'):
            media.seed(self.data)
            self.assertFalse(self.index.exists())

    def test_creator_race_does_not_clobber_or_leave_temporary(self):
        self.require_publication()
        link = os.link

        def race(*args, **kwargs):
            self.index.write_bytes(b'newer')
            link(*args, **kwargs)

        with mock.patch.object(os, 'link', side_effect=race):
            media.seed(self.data)
        self.assertEqual(self.index.read_bytes(), b'newer')
        self.assertEqual(list(self.cache.iterdir()), [self.index])

    def test_no_named_source_to_swap_before_publication(self):
        self.require_publication()
        link = os.link
        raw = b'verified'

        def swap(source, *args, **kwargs):
            for entry in self.cache.iterdir():
                entry.unlink()
                entry.symlink_to(self.stamp)
            link(source, *args, **kwargs)
            self.assertFalse(self.index.is_symlink())
            self.assertEqual(list(self.cache.iterdir()), [self.index])
            self.assertEqual(self.index.read_bytes(), raw)
            self.assertEqual(self.index.stat().st_mode & 0o777, 0o600)

        with mock.patch.object(media, '_registry', return_value=raw), \
                mock.patch.object(os, 'link', side_effect=swap) as publish:
            media.seed(self.data)
        publish.assert_called_once()
        self.assertEqual(list(self.cache.iterdir()), [self.index])

    def test_missing_tmpfile_flag_skips_before_writing(self):
        with mock.patch.object(os, 'O_TMPFILE', 0, create=True):
            media.seed(self.data)
        self.assertEqual(list(self.data.iterdir()), [])

    def test_filesystem_without_tmpfile_never_uses_a_named_fallback(self):
        real_open = os.open

        def unsupported(name, flags, *args, **kwargs):
            if name == '.':
                raise OSError(errno.EOPNOTSUPP, 'no anonymous files')
            self.assertFalse(flags & os.O_CREAT)
            return real_open(name, flags, *args, **kwargs)

        self.cache.mkdir(parents=True)
        with mock.patch.object(os, 'open', unsupported):
            media.seed(self.data)
        self.assertEqual(list(self.cache.iterdir()), [])

    def test_missing_proc_or_link_support_leaves_no_files(self):
        self.cache.mkdir(parents=True)
        errors = [OSError(code, 'unavailable') for code in (errno.ENOENT, errno.EPERM, errno.EOPNOTSUPP)]
        for error in [*errors, NotImplementedError('no linkat')]:
            with self.subTest(error=error), mock.patch.object(os, 'link', side_effect=error):
                media.seed(self.data)
                self.assertEqual(list(self.cache.iterdir()), [])

    def test_short_write_or_failed_flush_never_publishes(self):
        self.require_publication()
        for count in (2, 3):
            with self.subTest(count=count), mock.patch.object(media, '_registry', return_value=b'raw'), \
                    mock.patch.object(os, 'fdopen') as fdopen, mock.patch.object(os, 'link') as publish:
                writer = fdopen.return_value
                writer.__enter__.return_value.write.return_value = count
                if count == 3:
                    writer.__exit__.side_effect = OSError(errno.ENOSPC, 'flush failed')
                media.seed(self.data)
                writer.__enter__.return_value.write.assert_called_once_with(b'raw')
                publish.assert_not_called()

    def test_failed_write_closes_partial_anonymous_file(self):
        self.require_publication()
        fdopen = os.fdopen
        opened = []

        def fail(fd, mode, **kwargs):
            opened.append(fd)
            with fdopen(fd, mode, **kwargs) as target:
                target.write(b'partial')
                raise OSError(errno.ENOSPC, 'full')

        with mock.patch.object(media, '_registry', return_value=b'raw'), mock.patch.object(os, 'fdopen', fail):
            media.seed(self.data)
        self.assertEqual(list(self.cache.iterdir()), [])
        self.assertEqual(len(opened), 1)
        with self.assertRaises(OSError) as error:
            os.fstat(opened[0])
        self.assertEqual(error.exception.errno, errno.EBADF)

    def test_full_or_read_only_storage_is_optional(self):
        self.cache.mkdir(parents=True)
        with mock.patch.object(os, 'mkdir', side_effect=OSError(errno.EROFS, 'read only')):
            media.seed(self.data)
        self.assertFalse(self.index.exists())
        with mock.patch.object(os, 'link', side_effect=OSError(errno.ENOSPC, 'full')):
            media.seed(self.data)
        self.assertEqual(list(self.cache.iterdir()), [])
