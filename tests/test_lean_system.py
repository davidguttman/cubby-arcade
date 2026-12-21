"""The bench variant is pinned separately. It cannot relabel stock firmware."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from rocknix import lean_system as lean


class LeanSystemTests(unittest.TestCase):
    def test_repack_rejects_unpinned_source_before_external_tools(self):
        with tempfile.TemporaryDirectory() as tmp, patch('subprocess.run') as run:
            source = Path(tmp)/'SYSTEM'
            source.write_bytes(b'not the release')
            with self.assertRaisesRegex(ValueError, 'upstream'):
                lean.repack(source, Path(tmp)/'lean')
            run.assert_not_called()

    def test_all_retained_paths_required_and_mount_units_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for path in lean.KEEP:
                (root/path).parent.mkdir(parents=True, exist_ok=True)
                (root/path).touch(mode=0o755)
            lean.check_tree(root)
            for path in ('usr/lib/libretro', 'usr/lib/wine',
                         'usr/lib/systemd/system/rocknix.target.wants/tmp-cores.mount'):
                with self.subTest(path=path):
                    left = root/path
                    left.parent.mkdir(parents=True, exist_ok=True)
                    left.symlink_to('dangling')
                    with self.assertRaisesRegex(ValueError, 'exclusion'):
                        lean.check_tree(root)
                    left.unlink()
            (root/'usr/lib/rocknix/fs-resize').unlink()
            with self.assertRaisesRegex(ValueError, 'fs-resize'):
                lean.check_tree(root)

    def test_bad_repack_cannot_be_accepted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'SYSTEM'
            path.write_bytes(b'unknown')
            with self.assertRaisesRegex(ValueError, 'lean'):
                lean.check_system(path)

    def test_256k_sorted_layout_validates_sort_file_and_profile_pins(self):
        self.assertEqual(lean.check_sort_file(), lean.STARTUP_SORT)
        lines = lean.STARTUP_SORT.read_text().splitlines()
        self.assertGreater(len(lines), 4000)
        self.assertEqual(lean.LAYOUTS['256k-sorted']['profile'], lean.PROFILE_256K)
        self.assertEqual(lean.PROFILES[lean.PROFILE_256K]['system_sha256'], lean.SYSTEM_256K_SHA256)
        self.assertEqual(lean.PROFILES[lean.PROFILE_256K]['sidecar_sha256'], lean.SIDECAR_256K_SHA256)
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / 'bad.sort'
            bad.write_text('usr/bin/sway -1000\n')
            with self.assertRaisesRegex(ValueError, 'sort recipe'):
                lean.check_sort_file(bad)
            with self.assertRaisesRegex(ValueError, 'layout'):
                lean.repack(Path(tmp) / 'SYSTEM', Path(tmp) / 'out', layout='unknown')
        cli = Path(lean.__file__).read_text()
        self.assertIn("default='256k-sorted'", cli)
