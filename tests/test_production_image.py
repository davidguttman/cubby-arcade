"""A production image must be current, inspectable, and recoverable without Cubby."""
from pathlib import Path
import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

try:
    from pyfatfs.PyFatFS import PyFatFS
except ImportError:
    PyFatFS = None

class ProductionImageTests(unittest.TestCase):
    def module(self):
        from rocknix import production_image
        return production_image

    def test_source_plan_refuses_dirty_or_missing_commit_and_stale_version(self):
        module = self.module()
        for provenance in [{'source_commit': None, 'source_dirty': False},
                           {'source_commit': 'a'*40, 'source_dirty': True}]:
            with patch.object(module.image, 'source_provenance', return_value=provenance):
                with self.assertRaisesRegex(ValueError, 'clean committed'):
                    module.source_plan(ROOT)
        with patch.object(module.image, 'source_provenance', return_value={'source_commit':'a'*40,'source_dirty':False}):
            with self.assertRaisesRegex(ValueError, 'version'):
                module.source_plan(ROOT, expected_version='0.0.1')

    def test_plan_identifies_version_commit_and_every_required_asset(self):
        module = self.module()
        with patch.object(module.image, 'source_provenance', return_value={'source_commit':'a'*40,'source_dirty':False}):
            plan = module.source_plan(ROOT)
        self.assertEqual(plan['version'], json.loads((ROOT/'package.json').read_text())['version'])
        self.assertEqual(plan['source_commit'], 'a'*40)
        self.assertFalse(plan['hardware_validated'])
        self.assertIn('cubby-splash/load.sh', plan['flash_files'])
        self.assertIn('rocknix/updates.py', plan['app_files'])
        self.assertEqual(plan['device_modes']['launch.sh'], 0o755)
        self.assertIn('runtime/native/rg353v/boot-screen/boot-screen.py', plan['app_files'])
        self.assertIn(plan['version'], module.image_name(plan))
        release_id = 'image-' + plan['version'] + '-' + plan['source_commit'][:12]
        self.assertIn('cubby/updates/record.json', plan['storage_files'])
        self.assertIn('cubby/releases/' + release_id + '/image.json', plan['storage_files'])

    def test_recovery_works_without_current_release_and_does_not_initialize_usb(self):
        spec = importlib.util.spec_from_file_location('image_management', ROOT/'rocknix/device/management.py')
        management = importlib.util.module_from_spec(spec); spec.loader.exec_module(management)
        with tempfile.TemporaryDirectory() as directory:
            base=Path(directory)/'storage/cubby'
            worker=management.RecoveryManagement(base, flash=Path(directory)/'flash')
            self.assertTrue(worker.confirmed())
            self.assertTrue(worker.restore_usb())
            self.assertNotIn('state', worker.private.parts)
            self.assertEqual(worker.port, 2223)
            self.assertNotEqual(worker.private, base/'management/private')

    def test_provisioned_key_rejects_private_material(self):
        module=self.module()
        with tempfile.TemporaryDirectory() as directory:
            key=Path(directory)/'key'; key.write_text('-----BEGIN OPENSSH PRIVATE KEY-----\n')
            with self.assertRaisesRegex(ValueError, 'public key'):
                module.public_keys(key)

    def test_exact_old_updater_client_is_rejected_before_build(self):
        module=self.module()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); (root/'rocknix').mkdir()
            source=(ROOT/'rocknix/updates.py').read_text()
            current = "if 'phase' not in result and result.get('error') is not None:"
            self.assertEqual(source.count(current), 1)
            (root/'rocknix/updates.py').write_text(source.replace(current, "if 'error' in result:"))
            with self.assertRaises(Exception) as error:
                module.validate_updater(root)
            self.assertEqual(type(error.exception).__name__,'Rejected')

    def test_independent_recovery_prepares_unique_identity_without_a_release(self):
        spec=importlib.util.spec_from_file_location('recovery_management',ROOT/'rocknix/device/management.py')
        management=importlib.util.module_from_spec(spec); spec.loader.exec_module(management)
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); base=root/'storage/cubby'; flash=root/'flash'
            key=root/'client'
            subprocess.run(['ssh-keygen','-q','-t','ed25519','-N','','-f',str(key)],check=True)
            (flash/'cubby-setup').mkdir(parents=True)
            (flash/'cubby-setup/authorized_keys').write_bytes(key.with_suffix('.pub').read_bytes())
            worker=management.RecoveryManagement(base,flash=flash)
            try:
                worker.prepare(key.with_suffix('.pub').read_text())
                self.assertIn('Port 2223',worker.config.read_text())
                self.assertIn('AuthenticationMethods publickey',worker.config.read_text())
                self.assertFalse((base/'current').exists())
                host=worker.host_key.read_bytes(); worker.prepare(key.with_suffix('.pub').read_text())
                self.assertEqual(host,worker.host_key.read_bytes())
            finally:
                worker.close()

    @unittest.skipUnless(PyFatFS and all(shutil.which(tool) for tool in ('mkfs.vfat', 'mkfs.ext4', 'debugfs')),
                         'requires pyfatfs, dosfstools and e2fsprogs')
    def test_active_device_and_current_pointer_are_audited(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); fat = root/'flash.fat'; storage = root/'storage.ext4'
            with fat.open('wb') as stream: stream.truncate(16*1024**2)
            subprocess.run(['mkfs.vfat', str(fat)], check=True, capture_output=True)
            seed = root/'seed'; cubby = seed/'cubby'; release = cubby/'releases/image-test'
            source = release/'app/rocknix/device'; source.mkdir(parents=True)
            active = release/'device'; active.mkdir()
            launcher = b'#!/bin/sh\nexit 0\n'
            for path in (source/'launch.sh', active/'launch.sh'):
                path.write_bytes(launcher); path.chmod(0o755)
            current = cubby/'current'; current.symlink_to('releases/image-test')
            plan = {'flash_files':{}, 'app_files':{'rocknix/device/launch.sh':module.digest(launcher)},
                    'device_modes':{'launch.sh':0o755}}
            def audit(release_id="image-test"):
                with storage.open('wb') as stream: stream.truncate(16*1024**2)
                subprocess.run(['mkfs.ext4','-q','-F','-d',str(seed),str(storage)],
                               check=True, capture_output=True)
                module.audit_partitions(fat, storage, release_id, plan)
            audit()
            # Neither an empty nor an omitted storage inventory can bypass the active copy.
            for inventory in (None, {}):
                if inventory is not None: plan['storage_files'] = inventory
                (active/'launch.sh').write_bytes(b'broken launcher')
                with self.assertRaisesRegex(ValueError, 'device/launch.sh'): audit()
                (active/'launch.sh').write_bytes(launcher)
            (active/'launch.sh').chmod(0o644)
            with self.assertRaisesRegex(ValueError, 'mode'): audit()
            (active/'launch.sh').chmod(0o755)
            plan.pop('device_modes')
            with self.assertRaisesRegex(ValueError, 'mode inventory'): audit()
            plan['device_modes'] = {'launch.sh':0o755}
            (active/'launch.sh').unlink()
            (active/'launch.sh').symlink_to('../app/rocknix/device/launch.sh')
            with self.assertRaisesRegex(ValueError, 'mode'): audit()
            (active/'launch.sh').unlink(); (active/'launch.sh').write_bytes(launcher)
            (active/'launch.sh').chmod(0o755)
            for target in ('releases/missing', '/cubby/releases/image-test', 'releases/image-test/../image-test'):
                current.unlink(); current.symlink_to(target)
                with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'current'): audit()
            current.unlink(); current.write_text('releases/image-test')
            with self.assertRaisesRegex(ValueError, 'current'): audit()
            current.unlink()
            with self.assertRaisesRegex(ValueError, 'current'): audit()
            # Exercise ext4's block-backed (not fast-inode) symlink encoding too.
            long_id = 'image-' + 'a'*80
            release.rename(release.with_name(long_id))
            current.symlink_to('releases/'+long_id)
            audit(long_id)

    @unittest.skipUnless(PyFatFS and all(shutil.which(tool) for tool in ('mkfs.vfat', 'mkfs.ext4', 'debugfs')),
                         'requires pyfatfs, dosfstools and e2fsprogs')
    def test_filesystem_audit_detects_actual_packaged_corruption(self):
        module=self.module()
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); fat=root/'flash.fat'; storage=root/'storage.ext4'
            with fat.open('wb') as stream:stream.truncate(16*1024**2)
            subprocess.run(['mkfs.vfat',str(fat)],check=True,capture_output=True)
            with PyFatFS(str(fat)) as filesystem:filesystem.writebytes('/post-sysroot.sh',b'good hook')
            seed=root/'seed'; app=seed/'cubby/releases/image-test/app/runtime'; app.mkdir(parents=True)
            (seed/'cubby/current').symlink_to('releases/image-test')
            (app/'version.json').write_bytes(b'{"version":"1.0.0"}')
            with storage.open('wb') as stream:stream.truncate(16*1024**2)
            subprocess.run(['mkfs.ext4','-q','-F','-d',str(seed),str(storage)],check=True,capture_output=True)
            plan={'flash_files':{'post-sysroot.sh':module.digest(b'good hook')},
                  'app_files':{'runtime/version.json':module.digest(b'{"version":"1.0.0"}')}}
            module.audit_partitions(fat,storage,'image-test',plan)
            with PyFatFS(str(fat)) as filesystem:
                filesystem.makedir('/cubby-setup')
                filesystem.writebytes('/cubby-setup/authorized_keys',b'unlisted key')
            with self.assertRaisesRegex(ValueError,'provisioned'):
                module.audit_partitions(fat,storage,'image-test',plan,public=True)
            with PyFatFS(str(fat)) as filesystem:
                filesystem.remove('/cubby-setup/authorized_keys')
            with PyFatFS(str(fat)) as filesystem:filesystem.writebytes('/post-sysroot.sh',b'bad! hook')
            with self.assertRaisesRegex(ValueError,'post-sysroot'):
                module.audit_partitions(fat,storage,'image-test',plan)
            plan['flash_files']={}
            plan['app_files']['runtime/version.json']=module.digest(b'wrong')
            with self.assertRaisesRegex(ValueError,'runtime/version.json'):
                module.audit_partitions(fat,storage,'image-test',plan)

    @unittest.skipUnless(PyFatFS and all(shutil.which(tool) for tool in ('mkfs.vfat', 'mkfs.ext4', 'debugfs')),
                         'requires pyfatfs, dosfstools and e2fsprogs')
    def test_actual_filesystem_audit_rejects_missing_or_stale_update_floor(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); fat = root/'flash.fat'; storage = root/'storage.ext4'
            with fat.open('wb') as stream: stream.truncate(16*1024**2)
            subprocess.run(['mkfs.vfat', str(fat)], check=True, capture_output=True)
            seed = root/'seed'; cubby = seed/'cubby'; release = cubby/'releases/image-test'
            release.mkdir(parents=True)
            (cubby/'current').symlink_to('releases/image-test')
            module.image.provision_image_identity(cubby, release,
                                                 {'version':'0.35.0', 'source_commit':'a'*40})
            names = ('cubby/updates/record.json', 'cubby/releases/image-test/image.json')
            expected = {name: module.digest((seed/name).read_bytes()) for name in names}
            plan = {'flash_files':{}, 'app_files':{}, 'storage_files':expected}
            def pack():
                with storage.open('wb') as stream: stream.truncate(16*1024**2)
                subprocess.run(['mkfs.ext4','-q','-F','-d',str(seed),str(storage)],
                               check=True, capture_output=True)
            pack(); module.audit_partitions(fat, storage, 'image-test', plan)
            for name in names:
                original = (seed/name).read_bytes()
                (seed/name).write_text('{"version":"0.34.0","sequence":0}')
                pack()
                with self.assertRaisesRegex(ValueError, name):
                    module.audit_partitions(fat, storage, 'image-test', plan)
                (seed/name).unlink(); pack()
                with self.assertRaisesRegex(ValueError, name):
                    module.audit_partitions(fat, storage, 'image-test', plan)
                (seed/name).write_bytes(original)

    @unittest.skipUnless(PyFatFS and all(shutil.which(tool) for tool in ('mkfs.vfat', 'mkfs.ext4', 'debugfs')),
                         'requires pyfatfs, dosfstools and e2fsprogs')
    def test_actual_image_rejects_customer_data_even_without_manifest_entries(self):
        module = self.module()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); fat = root/'flash.fat'; storage = root/'storage.ext4'
            with fat.open('wb') as stream: stream.truncate(16*1024**2)
            subprocess.run(['mkfs.vfat', str(fat)], check=True, capture_output=True)
            seed = root/'seed'; (seed/'cubby/state').mkdir(parents=True)
            (seed/'cubby/releases/image-test').mkdir(parents=True)
            (seed/'cubby/current').symlink_to('releases/image-test')
            # Required updater records are not customer state.
            (seed/'cubby/updates').mkdir()
            (seed/'cubby/updates/record.json').write_text('{"version":"0.35.0"}')
            plan = {'flash_files':{}, 'app_files':{}}
            def audit():
                with storage.open('wb') as stream: stream.truncate(16*1024**2)
                subprocess.run(['mkfs.ext4','-q','-F','-d',str(seed),str(storage)],
                               check=True, capture_output=True)
                module.audit_partitions(fat, storage, 'image-test', plan)
            audit()
            for path in ('cubby/state/games/trail-mix/release.json',
                         'cubby/state/saves/test.json', 'cubby/state/profiles.json',
                         'cubby/state/network.json', '.config/NetworkManager/system-connections/bench',
                         '.cache/browser/cookies', '.ssh/ssh_host_ed25519_key',
                         'cubby/management/private/ssh_host_ed25519_key'):
                with self.subTest(path=path):
                    contamination = seed/path
                    contamination.parent.mkdir(parents=True, exist_ok=True)
                    contamination.write_text('must not ship')
                    try:
                        with self.assertRaisesRegex(ValueError, 'customer state'):
                            audit()
                    finally:
                        contamination.unlink()
                        parent = contamination.parent
                        while parent not in (seed, seed/'cubby', seed/'cubby/state'):
                            parent.rmdir(); parent = parent.parent
            (seed/'cubby/state').rmdir()
            (seed/'cubby/state').symlink_to('updates')
            with self.assertRaisesRegex(ValueError, 'customer state'):
                audit()
