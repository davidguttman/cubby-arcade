"""SquashFS runtime packing, skeleton staging, and updater runtime installation."""
import hashlib
import io
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch

from rocknix import squash_runtime as sq, updates


class SquashRuntimeTests(unittest.TestCase):
    def make_fake_sq(self, path: Path, size: int = 256) -> str:
        body = sq.SQUASHFS_MAGIC + b'\x00' * (size - len(sq.SQUASHFS_MAGIC))
        path.write_bytes(body)
        return hashlib.sha256(body).hexdigest()

    def test_squashfs_detection_and_digest_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'rootfs.sq'
            digest = self.make_fake_sq(archive, 512)
            self.assertTrue(sq.is_squashfs_file(archive))
            self.assertEqual(sq.check_squash_runtime(archive, expected_sha256=digest), digest)
            with self.assertRaisesRegex(ValueError, 'digest'):
                sq.check_squash_runtime(archive, expected_sha256='0' * 64)
            # Symlinks, tiny files, and non-SquashFS magic are rejected.
            link = root / 'link.sq'
            link.symlink_to(archive)
            self.assertFalse(sq.is_squashfs_file(link))
            with self.assertRaisesRegex(ValueError, 'SquashFS'):
                sq.check_squash_runtime(link, expected_sha256=digest)
            tiny = root / 'tiny.sq'
            tiny.write_bytes(sq.SQUASHFS_MAGIC + b'\x00' * 16)
            self.assertFalse(sq.is_squashfs_file(tiny))
            tar_like = root / 'rootfs.tar.xz'
            tar_like.write_bytes(b'\xfd7zXZ\x00' + b'\x00' * 200)
            self.assertFalse(sq.is_squashfs_file(tar_like))

    def test_stage_runtime_skeleton_satisfies_unmounted_guard_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / 'source.sq'
            self.make_fake_sq(source, 512)
            target = root / 'runtimes/test'
            dest = sq.stage_runtime_skeleton(target, source)
            self.assertEqual(dest, target / 'rootfs.sq')
            self.assertEqual(stat.S_IMODE(dest.stat().st_mode), 0o444)
            for rel in sq.SKELETON_DIRS:
                self.assertTrue((target / rel).is_dir(), rel)
            for stub in ('usr/bin/python3', 'usr/bin/cog'):
                self.assertTrue(os.access(target / stub, os.X_OK), stub)
            # Refuses overwriting an already staged rootfs.sq.
            with self.assertRaisesRegex(ValueError, 'overwrite'):
                sq.stage_runtime_skeleton(target, source)

    def test_repack_rejects_unpinned_tarball_before_invoking_tools(self):
        with tempfile.TemporaryDirectory() as tmp, patch('subprocess.run') as run:
            bad = Path(tmp) / 'rootfs.tar.xz'
            bad.write_bytes(b'not the pinned rootfs')
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                sq.repack_runtime(bad, Path(tmp) / 'out.sq')
            run.assert_not_called()

    def test_updater_install_runtime_stages_squashfs_archive_and_passes_guard_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / 'cubby'
            for name in ('releases/old/app', 'runtimes', 'state', 'updates', 'updater'):
                (base / name).mkdir(parents=True)
            (base / 'current').symlink_to('releases/old')
            payload = sq.SQUASHFS_MAGIC + b'Z' * 1020
            digest = hashlib.sha256(payload).hexdigest()
            spec = {
                'sha256': digest,
                'url': 'https://updates.example/rootfs.sq',
                'size': len(payload),
                'unpacked_size': len(payload),
            }
            probed = []
            def verify_stage(stage_dir):
                probed.append(Path(stage_dir))
                self.assertTrue((Path(stage_dir) / 'rootfs.sq').is_file())
                self.assertTrue(os.access(Path(stage_dir) / 'usr/bin/python3', os.X_OK))
            manager = updates.Manager(base, probe=verify_stage)
            with patch.object(updates, 'open_url', return_value=io.BytesIO(payload)):
                manager.install_runtime(spec)
            self.assertEqual(len(probed), 1)
            installed = base / 'runtimes' / digest
            self.assertTrue(installed.is_dir())
            self.assertEqual((installed / 'rootfs.sq').read_bytes(), payload)
            for stub in ('usr/bin/python3', 'usr/bin/cog'):
                self.assertTrue(os.access(installed / stub, os.X_OK), stub)
            # A release pointing at this SquashFS runtime passes validate_release and launch.sh preflight.
            release = base / 'releases/app-2-bbbbbbbbbbbbbbbb'
            (release / 'app/rocknix').mkdir(parents=True)
            session_bytes = b'#!/bin/sh\nexit 0\n'
            (release / 'app/rocknix/session.sh').write_bytes(session_bytes)
            (release / 'app/rocknix/session.sh').chmod(0o755)
            manifest = {
                'schema': 2,
                'runtime': spec,
                'files': {
                    'rocknix/session.sh': {
                        'sha256': hashlib.sha256(session_bytes).hexdigest(),
                        'size': len(session_bytes),
                        'mode': 0o755,
                    },
                },
            }
            updates.atomic(release / 'release.json', manifest)
            (release / 'rootfs').symlink_to('../../runtimes/' + digest)
            manager.validate_release(release, manifest)
            self.assertTrue(os.access(release / 'rootfs/usr/bin/cog', os.X_OK))


if __name__ == '__main__':
    unittest.main()
