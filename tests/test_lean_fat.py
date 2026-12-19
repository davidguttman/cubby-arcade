"""Real compact boot volume tests; never need a mounted filesystem."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from rocknix import image, lean_fat, production_image as prod

try:
    from pyfatfs.PyFatFS import PyFatFS
except ImportError:
    PyFatFS = None


class LeanFatTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.original = Path(folder.name) / 'original.fat'
        self.target = Path(folder.name) / 'compact.fat'
        self.system = Path(folder.name) / 'lean SYSTEM'
        self.system.write_bytes(b'abc')

    def test_upstream_checksum_format(self):
        self.assertEqual(lean_fat.system_md5(self.system),
                         b'900150983cd24fb0d6963f7d28e17f72  target/SYSTEM\n')

    def test_refuses_existing_output_and_nonregular_input(self):
        self.original.write_bytes(b'untouched')
        with self.assertRaises(FileExistsError):
            lean_fat.compact_fat(self.original, self.original, self.system)
        self.assertEqual(self.original.read_bytes(), b'untouched')
        link = self.system.with_suffix('.link')
        link.symlink_to(self.system)
        with self.assertRaises(ValueError):
            lean_fat.compact_fat(self.original, self.target, link)
        self.assertFalse(self.target.exists())

    @unittest.skipUnless(PyFatFS and shutil.which('mkfs.fat') and shutil.which('fsck.fat'),
                         'requires pyfatfs and dosfstools')
    def test_compact_volume_replaces_only_system_and_its_checksum(self):
        with self.original.open('xb') as out:
            out.truncate(64 * 1024**2)
        subprocess.run(['mkfs.fat', '-F', '32', str(self.original)], check=True, capture_output=True)
        files = {'/KERNEL': b'k' * 9010, '/KERNEL.MD5': b'unchanged',
                 '/device_trees/long-device-name.dtb': b'dtb',
                 '/EXTLINUX/extlinux.conf': b'unchanged config', '/empty': b''}
        with PyFatFS(str(self.original)) as src:
            for name in ('/device_trees', '/device_trees/empty', '/EXTLINUX'):
                src.makedir(name)
            for name, data in files.items():
                src.writebytes(name, data)
            src.writebytes('/SYSTEM', b'old')
            src.writebytes('/SYSTEM.MD5', b'stale')
            entry = src._get_dir_entry('/KERNEL')
            entry.attr = 0x21
            src.fs.update_directory_entry(entry.get_parent_dir())
        with self.original.open('rb') as stream:
            before = hashlib.file_digest(stream, 'sha256').hexdigest()
        self.system.write_bytes(b'new' * 3000000 + b'end')
        lean_fat.compact_fat(self.original, self.target, self.system)
        with self.original.open('rb') as stream:
            self.assertEqual(hashlib.file_digest(stream, 'sha256').hexdigest(), before)
        self.assertEqual(self.target.stat().st_size, 448 * 1024**2)
        image.finalize_fat(self.target)
        with PyFatFS(str(self.target), read_only=True) as dst:
            boot = dst.fs.bpb_header
            self.assertEqual(boot['BPB_HiddSec'], 32768)
            self.assertEqual(boot['BPB_TotSec32'], 917504)
            self.assertEqual(boot['BS_FilSysType'], b'FAT32   ')
            prod.audit_lean_fat(dst.fs)
            self.assertEqual(dst._get_dir_entry('/KERNEL').attr, 0x21)
            self.assertEqual(dst.listdir('/device_trees/empty'), [])
            files['/SYSTEM'] = self.system.read_bytes()
            files['/SYSTEM.MD5'] = lean_fat.system_md5(self.system)
            self.assertEqual(set(dst.walk.files()), set(files))
            for name, data in files.items():
                self.assertEqual(dst.readbytes(name), data, name)

            # Change only the in-memory table; padding entries are not free space.
            clusters = (917504 - dst.fs.first_data_sector) // boot['BPB_SecPerClus']
            minimum = 64 * 1024**2 // dst.fs.bytes_per_cluster
            dst.fs.fat[2:2+clusters] = [0] * minimum + [1] * (clusters - minimum)
            prod.audit_lean_fat(dst.fs)
            dst.fs.fat[2] = 1
            with self.assertRaisesRegex(ValueError, '64 MiB'):
                prod.audit_lean_fat(dst.fs)
            boot['BPB_TotSec32'] -= 1
            with self.assertRaisesRegex(ValueError, 'geometry'):
                prod.audit_lean_fat(dst.fs)
