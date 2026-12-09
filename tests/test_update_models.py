"""Signed model compatibility is enforced before offering or activating RG34XXSP updates."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from rocknix import updates, update_release
from tests import test_rocknix_updates as legacy

CAPABILITY = 'runtime/native/rg353v/hardware.json'

class ModelUpdates(unittest.TestCase):
    setUp = legacy.UpdateTests.setUp

    def signing(self):
        raw, signature = legacy.UpdateTests.signing(self)
        if self.capability is not None:
            path = self.source / CAPABILITY
            path.parent.mkdir(parents=True, exist_ok=True)
            value = self.capability
            if value in ('compatible','malformed-json','unsupported-model'):
                root=Path(__file__).resolve().parents[1]
                for name in updates.RG34XXSP_SUPPORT:
                    actual=name.replace(updates.DEVICE_BUNDLE+'/', 'rocknix/device/')
                    path=self.source/actual;path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes((root/actual).read_bytes())
                for name in updates.DEVICE_REQUIRED:
                    path=self.source/'rocknix/device'/name
                    path.parent.mkdir(parents=True,exist_ok=True)
                    path.write_bytes((root/'rocknix/device'/name).read_bytes());path.chmod(0o755)
                value = {'schema':1, 'models':{'Anbernic RG34XX-SP':{
                    'runtime_sha256':[updates.RUNTIME],
                    'files':{name:hashlib.sha256((self.source/name.replace(updates.DEVICE_BUNDLE+'/', 'rocknix/device/')).read_bytes()).hexdigest() for name in updates.RG34XXSP_SUPPORT}}}}
            path=self.source/CAPABILITY
            if self.capability == 'unsupported-model':
                value['models']={'Anbernic RG353V':value['models']['Anbernic RG34XX-SP']}
            path.write_text('{' if self.capability == 'malformed-json' else json.dumps(value))
            self.output = self.base/'signed-model'
            with mock.patch.object(update_release, 'validate_hardware_source'):
                self.manifest = update_release.build(self.source,self.output,'1.0.0',1,
                    'https://updates.example/app.zip',self.key)
            manifest='update.json' if (self.output/'update.json').exists() else 'manifest.json'
            raw=(self.output/manifest).read_bytes()
            signature=(self.output/(manifest+'.sig')).read_bytes()
            self.manifest=json.loads(raw)
        return raw, signature

    def fixture(self, capability='compatible', model='Anbernic RG34XX-SP'):
        self.capability=capability
        path=self.base/'model';path.write_bytes(model.encode()+b'\0')
        self.manager=updates.Manager(self.base, model_path=path)
        context=legacy.UpdateTests.prepare_stage(self)
        if (self.output/'platform.zip').exists():
            self.responses['https://updates.example/platform.zip']=(self.output/'platform.zip').read_bytes()
        return context

    def test_legacy_rg34xxsp_manifest_is_not_offered(self):
        with self.fixture(None):
            with self.assertRaisesRegex(ValueError, 'hardware|model|RG34XXSP'):
                self.manager.check()
            self.assertNotEqual(self.manager.status()['phase'],'available')

    def test_same_installed_signed_version_stays_idle_without_model_claim(self):
        with self.fixture(None):
            updates.atomic(self.manager.dir/'record.json',{'sequence':1,'version':'1.0.0'})
            updates.atomic(self.base/'current/release.json',{'sequence':1})
            self.assertEqual(self.manager.check()['phase'],'idle')

    def older_feed(self):
        manifest={**self.manifest,'version':'0.59.6','sequence':590007}
        path=self.base/'older-manifest.json'
        update_release.sign(manifest,path,self.key)
        raw,signature=path.read_bytes(),path.with_name(path.name+'.sig').read_bytes()
        self.responses['https://updates.example/manifest.json']=raw
        self.responses['https://updates.example/manifest.json.sig']=signature
        record={'version':'0.60.0','sequence':600001}
        updates.atomic(self.manager.dir/'record.json',record)
        return raw,signature,record

    def test_signed_older_feed_is_idle_without_lowering_image_floor(self):
        with self.fixture(None):
            raw,signature,record=self.older_feed()
            result=self.manager.check()
            self.assertEqual(result['phase'],'idle')
            self.assertIsNone(result['error'])
            self.assertIsNone(result['version'])
            self.assertEqual(self.manager.read_record(),record)
            self.assertFalse((self.manager.dir/'platform-candidate.json').exists())
            self.assertFalse((self.manager.dir/'platform-manifest.raw').exists())
            self.assertEqual((self.base/'state/save').read_bytes(),b'keep')

    def test_older_feed_still_requires_a_valid_signature(self):
        with self.fixture(None):
            raw,signature,record=self.older_feed()
            self.responses['https://updates.example/manifest.json.sig']=b'0'*64
            with self.assertRaisesRegex(ValueError,'signature'):
                self.manager.check()
            self.assertEqual(self.manager.read_record(),record)
            self.assertNotEqual(self.manager.phase,'available')

    def test_ignored_older_feed_cannot_stage_or_apply(self):
        with self.fixture(None):
            raw,signature,record=self.older_feed()
            self.manager.check()
            with self.assertRaisesRegex(ValueError,'Replayed'):
                self.manager.verify(raw,signature)
            # Retained or injected candidate metadata must not turn the
            # check-only exception into permission to install an old release.
            (self.manager.dir/'platform-manifest.raw').write_bytes(raw)
            (self.manager.dir/'platform-manifest.sig').write_bytes(signature)
            updates.atomic(self.manager.dir/'platform-candidate.json',json.loads(raw))
            with self.assertRaisesRegex(ValueError,'Replayed'):
                self.manager.stage()
            self.manager.phase='staged'
            with self.assertRaisesRegex(ValueError,'Replayed'):
                self.manager.apply()
            self.assertEqual(self.manager.read_record(),record)
            self.assertEqual((self.base/'current').readlink(),Path('releases/old'))

    def test_legacy_rg353v_still_stages(self):
        with self.fixture(None, 'Anbernic RG353V'):
            self.manager.check();self.manager.stage();self.manager.apply()
            self.assertEqual(self.manager.phase,'trial')

    def test_compatible_rg34xxsp_updates_stage_resume_apply(self):
        with self.fixture():
            self.manager.check();self.manager.stage()
            resumed=updates.Manager(self.base,openssl=['openssl'],model_path=self.base/'model')
            self.assertEqual(resumed.phase,'staged')
            resumed.apply()
            self.assertEqual(resumed.phase,'trial')

    def test_malformed_or_unsupported_declaration_cannot_stage(self):
        for declaration in ({'schema':2,'models':{}}, {'schema':1,'models':{}}, 'malformed-json', 'unsupported-model'):
            with self.subTest(declaration=declaration):
                # Separate fixtures keep immutable release outputs independent.
                other=ModelUpdates();other.setUp()
                try:
                    with other.fixture(declaration):
                        with self.assertRaises(ValueError):other.manager.check();other.manager.stage()
                finally:other.doCleanups()

    def test_changed_declaration_cannot_resume_or_apply(self):
        with self.fixture():
            self.manager.check();self.manager.stage()
            release=self.base/'releases'/self.manager.release_id(self.manifest)
            (release/'app'/CAPABILITY).write_text('{}')
            resumed=updates.Manager(self.base,openssl=['openssl'],model_path=self.base/'model')
            self.assertNotEqual(resumed.phase,'staged')
            with self.assertRaises(ValueError):self.manager.apply()

    def test_staged_missing_inventory_cannot_bypass_resume_or_apply(self):
        with self.fixture():
            self.manager.check();self.manager.stage()
            # Even a newly authenticated old-style manifest cannot revive a
            # retained staged directory by changing the candidate record.
            manifest=dict(self.manifest);manifest['files']=dict(manifest['files'])
            spec=manifest['files'].pop(CAPABILITY)
            manifest['archive']={**manifest['archive'],
                'unpacked_size':manifest['archive']['unpacked_size']-spec['size']}
            update_release.sign(manifest,self.manager.dir/'platform-manifest.raw',self.key)
            # sign() uses a suffix; the updater retains its established name.
            (self.manager.dir/'platform-manifest.sig').write_bytes(
                (self.manager.dir/'platform-manifest.raw.sig').read_bytes())
            updates.atomic(self.manager.dir/'platform-candidate.json',manifest)
            resumed=updates.Manager(self.base,openssl=['openssl'],model_path=self.base/'model')
            self.assertNotEqual(resumed.phase,'staged')
            with self.assertRaises(ValueError):self.manager.apply()

    def test_signed_model_claim_checks_schema_required_assets_and_runtime(self):
        with self.fixture():
            declaration=json.loads((self.source/CAPABILITY).read_bytes())
            for change in ('model','runtime','files','schema'):
                value=json.loads(json.dumps(declaration))
                support=value['models']['Anbernic RG34XX-SP']
                if change=='model':value['models']={'Anbernic RG353V':support}
                elif change=='runtime':support['runtime_sha256']=['0'*64]
                elif change=='files':support['files'].pop('rocknix/updates.py')
                else:value['schema']=True
                with self.subTest(change=change),self.assertRaises(ValueError):
                    updates.validate_hardware(value,self.manifest,'Anbernic RG34XX-SP')

    def test_capability_file_bindings_must_match_signed_inventory(self):
        with self.fixture():
            m=dict(self.manifest);m['files']=dict(m['files'])
            m['files']['rocknix/server.py']={**m['files']['rocknix/server.py'],'sha256':'0'*64}
            declaration=json.loads((self.source/CAPABILITY).read_bytes())
            with self.assertRaises(ValueError):updates.validate_hardware(declaration,m,'Anbernic RG34XX-SP')

class ReleaseHardware(unittest.TestCase):
    def test_reviewed_source_contract_matches_real_release(self):
        root=Path(__file__).resolve().parents[1]
        update_release.validate_hardware_source(root,update_release.runtime_spec(root))

    def test_legacy_archive_contains_server_native_identity_dependency(self):
        root=Path(__file__).resolve().parents[1]
        entries=dict(update_release.app_entries(root))
        self.assertIn('runtime/native/rg353v/hardware.py',entries)
        # A dependency absent from this legacy whitelist cannot be imported by
        # the new server, even when platform.zip also happens to contain it.
        with tempfile.TemporaryDirectory() as t:
            archive=Path(t)/'app.zip'
            update_release.write_archive(archive,list(entries.items()),'0.60.0')
            import zipfile,subprocess,sys
            with zipfile.ZipFile(archive) as bundle:bundle.extractall(t)
            result=subprocess.run([sys.executable,'-c',
                "from runtime.native.rg353v.hardware import host_profile; assert host_profile('/nonexistent') is None"],
                cwd=t,capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)

    def test_stale_source_binding_rejects_rg34xxsp_claim(self):
        root=Path(__file__).resolve().parents[1]
        declaration=json.loads((root/CAPABILITY).read_bytes())
        with tempfile.TemporaryDirectory() as t:
            source=Path(t)
            for name in declaration['models']['Anbernic RG34XX-SP']['files']:
                actual=name.replace(updates.DEVICE_BUNDLE+'/', 'rocknix/device/')
                path=source/actual;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes((root/actual).read_bytes())
            path=source/CAPABILITY;path.parent.mkdir(parents=True,exist_ok=True)
            path.write_text(json.dumps(declaration))
            (source/'rocknix/server.py').write_bytes(b'# regressed')
            with self.assertRaisesRegex(ValueError,'hardware|binding|source'):
                update_release.validate_hardware_source(source,update_release.runtime_spec(root))
