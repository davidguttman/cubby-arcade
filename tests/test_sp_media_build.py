"""The offline SP registry builder must never run an unpinned runtime."""
import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('media_build', ROOT / 'scripts/build-sp-media-index.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class MediaBuildTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.archive = self.directory / 'wrong.tar.xz'
        self.archive.write_bytes(b'not a trusted runtime')
        self.output = self.directory / 'registry.gz'
        self.args = [str(self.archive), '--output', str(self.output)]

    @mock.patch('os.geteuid', return_value=1000)
    def test_wrong_archive_is_rejected_before_extract_or_exec(self, _):
        with mock.patch('subprocess.run') as run, self.assertRaisesRegex(ValueError, 'SHA256'):
            builder.main(self.args)
        run.assert_not_called()
        self.assertFalse(self.output.exists())

    @mock.patch('os.geteuid', return_value=1000)
    def test_manifest_alone_cannot_authorize_a_different_runtime(self, _):
        (self.directory / 'rocknix').mkdir()
        digest = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        (self.directory / 'rocknix/runtime.json').write_text(json.dumps({'sha256': digest}))
        with mock.patch.object(builder, 'ROOT', self.directory), mock.patch.object(builder, 'build') as build:
            with self.assertRaisesRegex(ValueError, 'runtime.json SHA256'):
                builder.main(self.args)
            build.assert_not_called()

    @mock.patch('os.geteuid', return_value=1000)
    def test_unpacked_tree_cannot_be_passed_to_the_scanner(self, _):
        with mock.patch.object(builder, 'build') as build:
            with self.assertRaisesRegex(ValueError, 'regular runtime archive'):
                builder.main([str(self.directory), '--verify'])
            build.assert_not_called()

    @mock.patch('os.geteuid', return_value=1000)
    def test_wrong_scan_never_reaches_publication(self, _):
        with mock.patch.object(builder, 'build', return_value=b'wrong registry'):
            with self.assertRaisesRegex(ValueError, 'unexpected registry'):
                builder.main(self.args)
        self.assertFalse(self.output.exists())

    @mock.patch('os.geteuid', return_value=0)
    def test_refuse_root(self, _):
        with self.assertRaisesRegex(ValueError, 'root'):
            builder.main(self.args)

    def test_only_the_verified_gio_stat_word_is_normalized(self):
        modules = SimpleNamespace(st_mtime=1793737990, st_size=170, st_ctime=1797728336)
        path = b'/usr/lib/aarch64-linux-gnu/gio/modules\0'
        part = bytes.fromhex('408e6f36') + path
        self.assertEqual(builder.canonical_registry(b'prev' + part + b'next', modules),
                         b'prev' + bytes.fromhex('45486e36') + path + b'next')
        for bad in (b'', b'xxxx' + path, part * 2):
            with self.assertRaisesRegex(ValueError, 'GIO'):
                builder.canonical_registry(bad, modules)

    def test_registry_is_the_exact_sp_scan_without_host_state(self):
        self.assertEqual(json.loads((ROOT / 'rocknix/runtime.json').read_bytes())['sha256'], builder.RUNTIME)
        packed = builder.BUNDLE.read_bytes()
        self.assertEqual(len(packed), 100808)
        self.assertEqual(packed[:8], bytes.fromhex('1f8b080000000000'))  # no filename, mtime zero
        data = gzip.decompress(packed)
        self.assertEqual(len(data), 1396555)
        self.assertEqual(builder.pack(data), packed)
        with self.assertRaisesRegex(ValueError, 'unexpected registry'):
            builder.pack(data[:-1] + bytes([data[-1] ^ 1]))
        paths = re.findall(rb'/lib/aarch64-linux-gnu/gstreamer-1\.0/libgst[\w-]+\.so\0', data)
        self.assertEqual(len(paths), 258)
        self.assertEqual(len(set(paths)), 258)
        self.assertEqual(data.count(b'Plugin for blacklisted file'), 1)
        self.assertIn(b'libgstonnx.so\0Plugin for blacklisted file\0', data)
        for prefix in (b'/home/', b'/mnt/', b'/storage/', b'/run/', b'/tmp/', b'/root/'):
            self.assertNotIn(prefix, data)

    def test_publish_never_replaces_files_or_symlinks(self):
        builder.publish(self.output, b'original')
        link = self.directory / 'link'
        link.symlink_to(self.output)
        for destination in (self.output, link):
            with self.assertRaises(FileExistsError):
                builder.publish(destination, b'other')
        self.assertEqual(self.output.read_bytes(), b'original')
        self.assertEqual(set(self.directory.iterdir()), {self.output, link, self.archive})

    @mock.patch('os.geteuid', return_value=1000)
    def test_verify_never_rewrites_a_different_bundle(self, _):
        data = gzip.decompress(builder.BUNDLE.read_bytes())
        self.output.write_bytes(b'other')
        with mock.patch.object(builder, 'BUNDLE', self.output), mock.patch.object(builder, 'build', return_value=data):
            with self.assertRaisesRegex(ValueError, 'differs'):
                builder.main([str(self.archive), '--verify'])
        self.assertEqual(self.output.read_bytes(), b'other')
