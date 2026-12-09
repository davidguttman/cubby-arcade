"""The offline bench changes transport, not signed-update policy."""
import json
import tempfile
import shutil
from pathlib import Path
import unittest
from unittest import mock

from rocknix.device import offline_stage
from tests import test_update_models as models
from rocknix import updates


class OfflineStage(unittest.TestCase):
    def test_existing_pinned_runtime_allows_real_signed_platform_stage(self):
        fixture=models.ModelUpdates();fixture.setUp()
        try:
            with fixture.fixture():
                manifest=json.loads((fixture.output/'update.json').read_bytes())
                runtime=fixture.base/'runtimes'/manifest['runtime']['sha256']
                runtime.mkdir(parents=True)
                (runtime/'usr/bin').mkdir(parents=True)
                (runtime/'usr/bin/cog').write_bytes(b'fixture')
                import shutil
                shutil.rmtree(fixture.base/'current/rootfs')
                (fixture.base/'current/rootfs').symlink_to('../../runtimes/'+manifest['runtime']['sha256'])
                transport=offline_stage.Transport((fixture.output/'update.json').read_bytes(),
                    (fixture.output/'update.json.sig').read_bytes(),fixture.output/'platform.zip')
                trust={p.name:p.read_bytes() for p in (fixture.base/'updater').glob('*') if p.is_file()}
                with mock.patch.object(updates,'fetch',transport.fetch):
                    offline_stage.stage_manager(fixture.manager,transport)
                self.assertEqual(fixture.manager.phase,'staged')
                self.assertEqual(trust,{p.name:p.read_bytes() for p in (fixture.base/'updater').glob('*') if p.is_file()})
                self.assertEqual((fixture.base/'current').readlink(),Path('releases/old'))
                resumed=updates.Manager(fixture.base,openssl=['openssl'],model_path=fixture.base/'model')
                self.assertEqual(resumed.phase,'staged')
        finally:fixture.doCleanups()

    def test_load_exact_file_does_not_write_installed_bytecode(self):
        with tempfile.TemporaryDirectory() as name:
            path=Path(name)/'installed.py';path.write_text('VALUE=42')
            self.assertEqual(offline_stage.load(path,'offline_test').VALUE,42)
            self.assertFalse((Path(name)/'__pycache__').exists())
            with self.assertRaisesRegex(ValueError,'source changed'):
                offline_stage.load(path,'offline_test','0'*64)

    def test_native_pin_requires_enrollment_hashes_state_and_no_foreign_trial(self):
        with tempfile.TemporaryDirectory() as name:
            base=Path(name);(base/'releases/old/app/rocknix').mkdir(parents=True)
            (base/'current').symlink_to('releases/old')
            (base/'updater').mkdir();(base/'updates').mkdir();(base/'boot').mkdir()
            hashes={}
            for path in ('current/app/rocknix/updates.py','updater/coordinator.py'):
                (base/path).write_bytes(b'trusted source');hashes[path]=offline_stage.sha(base/path)
            record={'version':'0.62.1','sequence':620002}
            (base/'updates/record.json').write_text(json.dumps(record))
            expected=dict(target={'cid':'enrolled','model':'Anbernic RG34XX-SP'},current='releases/old',record=record,hashes=hashes)
            host=offline_stage.NativeHost(expected,base/'artifacts');host.base=base
            identity=mock.Mock();identity.Device.return_value.validate.return_value={'cid':'enrolled'}
            with mock.patch.object(offline_stage,'load',return_value=identity):
                before=host.pin()
                self.assertEqual(identity.Device.return_value.expected,expected['target'])
                (base/'updates/pending.json').write_text('{}')
                with self.assertRaisesRegex(ValueError,'Pending'):host.pin()
                (base/'updates/pending.json').unlink()
                (base/'updates/platform-candidate.json').write_text(json.dumps({'sequence':620003,'archive':{'sha256':'a'*64}}))
                with self.assertRaisesRegex(ValueError,'Unrelated'):host.pin()
                self.assertEqual(host.pin(allowed_candidate='app-620003-'+'a'*16),before)
                (base/'updates/platform-candidate.json').unlink()
                (base/'updates/record.json').write_text('{}')
                with self.assertRaisesRegex(ValueError,'record'):host.pin()
                (base/'updates/record.json').write_text(json.dumps(record))
                (base/'updater/coordinator.py').write_bytes(b'tampered')
                with self.assertRaisesRegex(ValueError,'hash'):host.pin()
                identity.Device.return_value.validate.side_effect=ValueError('wrong target')
                with self.assertRaisesRegex(ValueError,'target'):host.pin()

    def test_changed_state_after_stop_restores_app(self):
        host=mock.Mock();host.pin.side_effect=['before','changed']
        with self.assertRaisesRegex(ValueError,'changed'):offline_stage.run(host)
        host.stage.assert_not_called();host.start.assert_called_once()

    def test_unexpected_download_is_denied(self):
        transport=offline_stage.Transport(b'manifest',b'0'*64,Path('/unused'))
        with self.assertRaisesRegex(ValueError,'unexpected'):
            transport.fetch('https://unexpected.example/runtime',100)

    def test_real_signed_model_staging_and_failures(self):
        for case in ('good','signature','archive','model','replay','runtime','inventory','rejected'):
            with self.subTest(case=case):
                fixture=models.ModelUpdates();fixture.setUp()
                try:
                    with fixture.fixture(None if case=='model' else 'compatible'):
                        if case not in ('runtime','model'):
                            runtime=fixture.base/'runtimes'/fixture.manifest['runtime']['sha256']
                            (runtime/'usr/bin').mkdir(parents=True)
                            (runtime/'usr/bin/cog').write_bytes(b'fixture')
                            shutil.rmtree(fixture.base/'current/rootfs')
                            (fixture.base/'current/rootfs').symlink_to('../../runtimes/'+fixture.manifest['runtime']['sha256'])
                        if case=='replay':
                            updates.atomic(fixture.manager.dir/'record.json',{'sequence':1})
                        raw=(fixture.output/('update.json' if (fixture.output/'update.json').exists() else 'manifest.json')).read_bytes()
                        sig=(fixture.output/('update.json.sig' if (fixture.output/'update.json.sig').exists() else 'manifest.json.sig')).read_bytes()
                        archive=fixture.output/('platform.zip' if (fixture.output/'platform.zip').exists() else 'app.zip')
                        if case=='inventory':
                            manifest=json.loads(raw);manifest['files']['runtime/index.html']['sha256']='0'*64
                            target=fixture.output/'bad-inventory.json'
                            from rocknix import update_release
                            update_release.sign(manifest,target,fixture.key)
                            raw=target.read_bytes();sig=target.with_name(target.name+'.sig').read_bytes()
                        if case=='rejected':
                            manifest=json.loads(raw)
                            updates.atomic(fixture.manager.dir/'record.json',{'sequence':0,'rejected':[fixture.manager.release_id(manifest)]})
                        if case=='archive': archive.write_bytes(b'corrupt')
                        if case=='signature': sig=b'0'*64
                        transport=offline_stage.Transport(raw,sig,archive)
                        before=(fixture.base/'current').readlink()
                        with mock.patch.object(updates,'fetch',transport.fetch):
                            if case=='good':
                                offline_stage.stage_manager(fixture.manager,transport)
                                self.assertEqual(fixture.manager.phase,'staged')
                            else:
                                with self.assertRaises(ValueError):
                                    offline_stage.stage_manager(fixture.manager,transport)
                        self.assertEqual((fixture.base/'current').readlink(),before)
                        self.assertEqual((fixture.base/'state/save').read_bytes(),b'keep')
                finally: fixture.doCleanups()

    def test_stop_and_restart_even_when_staging_fails(self):
        host=mock.Mock(); host.pin.return_value='pinned'
        host.stage.side_effect=ValueError('signature rejected')
        with self.assertRaisesRegex(ValueError,'signature'):
            offline_stage.run(host)
        self.assertEqual(host.method_calls,[mock.call.pin(),mock.call.stop(),mock.call.pin(),mock.call.stage('pinned'),mock.call.start()])

    def test_preflight_failure_never_stops(self):
        host=mock.Mock();host.pin.side_effect=ValueError('wrong unit')
        with self.assertRaises(ValueError):offline_stage.run(host)
        host.stop.assert_not_called();host.start.assert_not_called()
