"""The offline bench changes transport, not signed-update policy."""
import json
import tempfile
import shutil
from pathlib import Path
import unittest
from unittest import mock

from rocknix.device import offline_stage
from tests import test_update_models as models
from rocknix import updates, update_release


class NativeStop(unittest.TestCase):
    def fixture(self, base, *, state='failed', main_pid='0', control_pid='0',
                group='', processes=(), initial='active'):
        host=offline_stage.NativeHost(dict(target={'model':'Anbernic RG34XX-SP'},
            current='releases/old',record={},hashes={
                'current/app/rocknix/updates.py':'a'*64,'updater/coordinator.py':'b'*64}),base)
        host.proc=base/'proc';host.proc.mkdir()
        (host.proc/'self').mkdir()
        hierarchy=base/'cgroup';hierarchy.mkdir()
        (hierarchy/'cgroup.controllers').write_text('cpu memory\n')
        (hierarchy/'system.slice/essway.service').mkdir(parents=True)
        (hierarchy/'system.slice/essway.service/cgroup.events').write_text('populated 0\nfrozen 0\n')
        (host.proc/'self/mountinfo').write_text(
            f'36 27 0:34 / {hierarchy} rw - cgroup2 cgroup2 rw\n')
        for pid,membership in processes:
            path=host.proc/str(pid);path.mkdir();(path/'cgroup').write_text(membership)
        def command(*args):
            if args==('systemctl','is-active','essway'):return initial
            if args==('systemctl','show','essway','--property=ControlGroup','--value'):
                return '/system.slice/essway.service'
            if args==('systemctl','show','essway','--property=ActiveState,MainPID,ControlPID,ControlGroup'):
                return f'ActiveState={state}\nMainPID={main_pid}\nControlPID={control_pid}\nControlGroup={group}'
            if args in (('systemctl','stop','essway'),('systemctl','start','essway')):return ''
            raise AssertionError(args)
        host.command=mock.Mock(side_effect=command)
        return host

    def test_failed_sigterm_stop_stages_and_restores_without_resetting_failure(self):
        # Observed launcher exit 143 leaves systemd failed, but no live manager.
        with tempfile.TemporaryDirectory() as name:
            host=self.fixture(Path(name),processes=[(1,'0::/init.scope\n')])
            with mock.patch.object(host,'pin',return_value='pinned'), \
                 mock.patch.object(host,'stage',return_value='staged') as stage:
                self.assertEqual(offline_stage.run(host),'staged')
                stage.assert_called_once_with('pinned')
            calls=host.command.call_args_list
            self.assertIn(mock.call('systemctl','stop','essway'),calls)
            self.assertEqual(calls[-1],mock.call('systemctl','start','essway'))
            self.assertFalse(any('reset-failed' in c.args for c in calls))

    def test_live_or_unverified_service_never_stages_and_always_restores(self):
        for values in ({'state':'active'},{'state':'activating'},
                {'state':'deactivating'},{'state':'unknown'},{'main_pid':'51'},
                {'control_pid':'52'},{'main_pid':''},{'group':'/other.service'},
                {'processes':[(53,'0::/system.slice/essway.service\n')]},
                {'processes':[(54,'1:name=systemd:/system.slice/essway.service/child\n')]},
                {'processes':[(55,'not cgroup evidence\n')]},
                {'processes':[(56,'2:cpu:/other.service\n')]}):
            with self.subTest(values=values),tempfile.TemporaryDirectory() as name:
                host=self.fixture(Path(name),**{'state':'inactive',**values})
                with mock.patch.object(host,'pin',return_value='pinned'), \
                     mock.patch.object(host,'stage') as stage:
                    with self.assertRaises(ValueError):offline_stage.run(host)
                    stage.assert_not_called()
                self.assertEqual(host.command.call_args_list[-1],mock.call('systemctl','start','essway'))

    def test_inactive_empty_cgroup_allows_stage_and_restores_after_stage_failure(self):
        with tempfile.TemporaryDirectory() as name:
            host=self.fixture(Path(name),state='inactive',group='/system.slice/essway.service',
                processes=[(1,'1:name=systemd:/system.slice/other.service\n')])
            with mock.patch.object(host,'pin',return_value='pinned'), \
                 mock.patch.object(host,'stage',side_effect=ValueError('stage failed')):
                with self.assertRaisesRegex(ValueError,'stage failed'):offline_stage.run(host)
            self.assertEqual(host.command.call_args_list[-1],mock.call('systemctl','start','essway'))

    def test_state_change_during_process_scan_refuses_stage_and_restores(self):
        with tempfile.TemporaryDirectory() as name:
            host=self.fixture(Path(name),processes=[(1,'0::/init.scope\n')])
            original=host.command.side_effect
            reads=0
            def command(*args):
                nonlocal reads
                value=original(*args)
                if '--property=ActiveState,MainPID,ControlPID,ControlGroup' in args:
                    reads+=1
                    if reads==2:return value.replace('ActiveState=failed','ActiveState=activating')
                return value
            host.command.side_effect=command
            with mock.patch.object(host,'pin',return_value='pinned'), \
                 mock.patch.object(host,'stage') as stage:
                with self.assertRaisesRegex(ValueError,'did not stop'):offline_stage.run(host)
                stage.assert_not_called()
            self.assertEqual(reads,2)
            self.assertEqual(host.command.call_args_list[-1],mock.call('systemctl','start','essway'))

    def test_missing_or_unreadable_evidence_refuses_stage_and_restores(self):
        for case in ('initial-group','stopped-properties','unreadable-process','empty-proc'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as name:
                host=self.fixture(Path(name),processes=[(1,'0::/init.scope\n')])
                original=host.command.side_effect
                def command(*args):
                    if case=='initial-group' and '--property=ControlGroup' in args:return ''
                    if case=='stopped-properties' and '--property=ActiveState,MainPID,ControlPID,ControlGroup' in args:
                        return 'ActiveState=failed\nMainPID=0'
                    return original(*args)
                host.command.side_effect=command
                if case=='unreadable-process':
                    (host.proc/'1/cgroup').unlink();(host.proc/'1/cgroup').mkdir()
                if case=='empty-proc':shutil.rmtree(host.proc/'1')
                with mock.patch.object(host,'pin',return_value='pinned'), \
                     mock.patch.object(host,'stage') as stage:
                    with self.assertRaises((ValueError,OSError)):offline_stage.run(host)
                    stage.assert_not_called()
                self.assertEqual(host.command.call_args_list[-1],mock.call('systemctl','start','essway'))

    def test_initially_inactive_service_is_not_started(self):
        with tempfile.TemporaryDirectory() as name:
            host=self.fixture(Path(name),initial='inactive')
            with mock.patch.object(host,'pin',return_value='pinned'), \
                 mock.patch.object(host,'stage') as stage:
                with self.assertRaisesRegex(ValueError,'initially be active'):offline_stage.run(host)
                stage.assert_not_called()
            self.assertEqual(host.command.call_args_list,[mock.call('systemctl','is-active','essway')])

    def test_forked_child_missed_by_proc_scan_is_rejected_by_kernel_population(self):
        with tempfile.TemporaryDirectory() as name:
            base=Path(name)
            host=self.fixture(base,processes=[(1,'0::/init.scope\n'),
                (53,'0::/system.slice/essway.service\n')])
            original=Path.iterdir
            def enumeration(path):
                result=list(original(path))
                if path==host.proc:
                    # Snapshot has parent 53 but not its new child 54. The
                    # parent exits before /proc/53/cgroup can be opened.
                    shutil.rmtree(host.proc/'53')
                    (host.proc/'54').mkdir()
                    (host.proc/'54/cgroup').write_text('0::/system.slice/essway.service/child\n')
                    (base/'cgroup/system.slice/essway.service/cgroup.events').write_text('populated 1\nfrozen 0\n')
                return iter(result)
            with mock.patch.object(Path,'iterdir',enumeration), \
                 mock.patch.object(host,'pin',return_value='pinned'), \
                 mock.patch.object(host,'stage') as stage:
                with self.assertRaisesRegex(ValueError,'populat'):offline_stage.run(host)
                stage.assert_not_called()
            self.assertEqual(host.command.call_args_list[-1],mock.call('systemctl','start','essway'))

    def test_native_population_evidence_must_be_present_unambiguous_and_empty(self):
        for case in ('populated','missing-event','missing-populated','duplicate',
                     'missing-hierarchy','missing-mount','ambiguous','non-root','symlink'):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as name:
                base=Path(name);host=self.fixture(base,processes=[(1,'0::/init.scope\n')])
                root=base/'cgroup';events=root/'system.slice/essway.service/cgroup.events'
                mountinfo=host.proc/'self/mountinfo'
                if case=='populated':events.write_text('populated 1\n')
                if case=='missing-event':events.unlink()
                if case=='missing-populated':events.write_text('frozen 0\n')
                if case=='duplicate':events.write_text('populated 0\npopulated 0\n')
                if case=='missing-hierarchy':(root/'cgroup.controllers').unlink()
                if case=='missing-mount':mountinfo.write_text('')
                if case=='ambiguous':mountinfo.write_text(mountinfo.read_text()*2)
                if case=='non-root':mountinfo.write_text(mountinfo.read_text().replace(' / ',' /nested ',1))
                if case=='symlink':
                    target=root/'system.slice/essway.service'
                    target.rename(root/'other');target.symlink_to('../other')
                with mock.patch.object(host,'pin',return_value='pinned'), \
                     mock.patch.object(host,'stage') as stage:
                    with self.assertRaises((ValueError,OSError)):offline_stage.run(host)
                    stage.assert_not_called()
                self.assertEqual(host.command.call_args_list[-1],mock.call('systemctl','start','essway'))

    def test_removed_kernel_group_is_safe_in_either_verified_hierarchy(self):
        for kind in ('cgroup2','cgroup'):
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as name:
                base=Path(name);host=self.fixture(base,processes=[(1,'0::/init.scope\n')])
                root=base/'cgroup'
                if kind=='cgroup':
                    (host.proc/'self/mountinfo').write_text(
                        f'36 27 0:34 / {root} rw - cgroup cgroup rw,name=systemd\n')
                    (root/'cgroup.procs').write_text('1\n')
                    with self.assertRaisesRegex(ValueError,'Retained v1'):
                        host.require_native_empty_group('/system.slice/essway.service')
                shutil.rmtree(root/'system.slice/essway.service')
                with mock.patch.object(host,'pin',return_value='pinned'), \
                     mock.patch.object(host,'stage',return_value='staged'):
                    self.assertEqual(offline_stage.run(host),'staged')

    def test_new_population_after_second_systemd_check_is_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            base=Path(name);host=self.fixture(base,processes=[(1,'0::/init.scope\n')])
            original=host.command.side_effect;reads=0
            def command(*args):
                nonlocal reads
                value=original(*args)
                if '--property=ActiveState,MainPID,ControlPID,ControlGroup' in args:
                    reads+=1
                    if reads==2:
                        (base/'cgroup/system.slice/essway.service/cgroup.events').write_text('populated 1\n')
                return value
            host.command.side_effect=command
            with mock.patch.object(host,'pin',return_value='pinned'), \
                 mock.patch.object(host,'stage') as stage:
                with self.assertRaisesRegex(ValueError,'populat'):offline_stage.run(host)
                stage.assert_not_called()

    def test_mount_change_during_native_read_is_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            base=Path(name);host=self.fixture(base,processes=[(1,'0::/init.scope\n')])
            original=Path.read_text
            def read(path,*args,**kwargs):
                result=original(path,*args,**kwargs)
                if path.name=='cgroup.events':
                    (host.proc/'self/mountinfo').write_text('')
                return result
            with mock.patch.object(Path,'read_text',read):
                with self.assertRaisesRegex(ValueError,'changed'):
                    host.require_native_empty_group('/system.slice/essway.service')


class OfflineStage(unittest.TestCase):
    def embedded_image(self, fixture):
        """Observed first-update shape: real rootfs, no shared runtimes yet."""
        image='image-0.62.1-d1ee73539f1d'
        (fixture.base/'releases/old').rename(fixture.base/'releases'/image)
        (fixture.base/'current').unlink()
        (fixture.base/'current').symlink_to('releases/'+image)
        record={'version':'0.62.1','sequence':620002}
        updates.atomic(fixture.manager.dir/'record.json',record)
        updates.atomic(fixture.base/'current/image.json',{
            'schema':1,'kind':'image','product':'cubby-rg353v',**record,
            'source_commit':'d1ee73539f1d'+'0'*28,'runtime_sha256':updates.RUNTIME})
        manifest={**fixture.manifest,'version':'0.62.1-rg34bench.1','sequence':620003}
        update_release.sign(manifest,fixture.output/'update.json',fixture.key)
        return manifest

    def test_first_signed_update_migrates_observed_embedded_image_runtime(self):
        fixture=models.ModelUpdates();fixture.setUp()
        try:
            with fixture.fixture():
                manifest=self.embedded_image(fixture)
                root=fixture.base/'current/rootfs'
                self.assertFalse(root.is_symlink())
                self.assertFalse((fixture.base/'runtimes').exists())
                runtime_inode=root.stat().st_ino
                before=(fixture.base/'current').readlink()
                record=(fixture.manager.dir/'record.json').read_bytes()
                image=(fixture.base/'current/image.json').read_bytes()
                trust={p.name:p.read_bytes() for p in (fixture.base/'updater').glob('*') if p.is_file()}
                transport=offline_stage.Transport((fixture.output/'update.json').read_bytes(),
                    (fixture.output/'update.json.sig').read_bytes(),fixture.output/'platform.zip')
                with mock.patch.object(updates,'fetch',transport.fetch), \
                     mock.patch.object(updates,'fetch_file',side_effect=AssertionError('runtime download')), \
                     mock.patch.object(fixture.manager,'layout',wraps=fixture.manager.layout) as layout:
                    result=offline_stage.stage_manager(fixture.manager,transport,baseline_runtime=updates.RUNTIME)
                self.assertEqual(result['phase'],'staged')
                self.assertTrue(root.is_symlink())
                self.assertEqual(root.resolve(),fixture.base/'runtimes'/updates.RUNTIME)
                self.assertEqual(root.stat().st_ino,runtime_inode)
                self.assertGreaterEqual(layout.call_count,1)
                self.assertEqual((fixture.base/'current').readlink(),before)
                self.assertEqual((fixture.manager.dir/'record.json').read_bytes(),record)
                self.assertEqual((fixture.base/'current/image.json').read_bytes(),image)
                self.assertEqual(trust,{p.name:p.read_bytes() for p in (fixture.base/'updater').glob('*') if p.is_file()})
                self.assertEqual((fixture.base/'state/save').read_bytes(),b'keep')
                resumed=updates.Manager(fixture.base,openssl=['openssl'],model_path=fixture.base/'model')
                self.assertEqual(resumed.phase,'staged')
                self.assertEqual(resumed.status()['version'],manifest['version'])
                self.assertFalse((fixture.base/'updates/pending.json').exists())
                self.assertFalse((fixture.base/'boot/activate.json').exists())
        finally:fixture.doCleanups()

    def test_invalid_candidate_does_not_migrate_embedded_image(self):
        for case in ('signature','model','replay','rejected','runtime'):
            with self.subTest(case=case):
                fixture=models.ModelUpdates();fixture.setUp()
                try:
                    with fixture.fixture():
                        manifest=self.embedded_image(fixture)
                        if case=='model':
                            spec=manifest['files'].pop(updates.HARDWARE_FILE)
                            manifest['archive']['unpacked_size']-=spec['size']
                            update_release.sign(manifest,fixture.output/'update.json',fixture.key)
                        if case=='runtime':
                            manifest['runtime']={'sha256':'a'*64,'url':'https://updates.example/runtime.tar.xz',
                                'size':1,'unpacked_size':1}
                            update_release.sign(manifest,fixture.output/'update.json',fixture.key)
                        if case=='replay':
                            updates.atomic(fixture.manager.dir/'record.json',{'sequence':manifest['sequence']})
                        if case=='rejected':
                            updates.atomic(fixture.manager.dir/'record.json',{'sequence':620002,
                                'rejected':[fixture.manager.release_id(manifest)]})
                        signature=(fixture.output/'update.json.sig').read_bytes() if case!='signature' else b'0'*64
                        transport=offline_stage.Transport((fixture.output/'update.json').read_bytes(),
                            signature,fixture.output/'platform.zip')
                        root=fixture.base/'current/rootfs';inode=root.stat().st_ino
                        with mock.patch.object(fixture.manager,'layout',wraps=fixture.manager.layout) as layout:
                            with self.assertRaises(ValueError):
                                offline_stage.stage_manager(fixture.manager,transport,baseline_runtime=updates.RUNTIME)
                        layout.assert_not_called()
                        self.assertFalse(root.is_symlink())
                        self.assertEqual(root.stat().st_ino,inode)
                        self.assertFalse((fixture.base/'runtimes').exists())
                        self.assertIsNone(transport.url)
                finally:fixture.doCleanups()

    def test_existing_pinned_runtime_allows_real_signed_platform_stage(self):
        fixture=models.ModelUpdates();fixture.setUp()
        try:
            with fixture.fixture():
                manifest=json.loads((fixture.output/'update.json').read_bytes())
                runtime=fixture.base/'runtimes'/manifest['runtime']['sha256']
                runtime.mkdir(parents=True)
                (runtime/'usr/bin').mkdir(parents=True)
                (runtime/'usr/bin/cog').write_bytes(b'fixture')
                shutil.rmtree(fixture.base/'current/rootfs')
                (fixture.base/'current/rootfs').symlink_to('../../runtimes/'+manifest['runtime']['sha256'])
                transport=offline_stage.Transport((fixture.output/'update.json').read_bytes(),
                    (fixture.output/'update.json.sig').read_bytes(),fixture.output/'platform.zip')
                trust={p.name:p.read_bytes() for p in (fixture.base/'updater').glob('*') if p.is_file()}
                with mock.patch.object(updates,'fetch',transport.fetch):
                    offline_stage.stage_manager(fixture.manager,transport,baseline_runtime=updates.RUNTIME)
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

    def test_native_stage_uses_loaded_baseline_and_restores_fetch(self):
        with tempfile.TemporaryDirectory() as name:
            base=Path(name)
            for path,body in {'update.json':b'feed','update.json.sig':b'0'*64,
                              'platform.zip':b'archive'}.items():
                (base/path).write_bytes(body)
            hashes={'current/app/rocknix/updates.py':'a'*64,'updater/coordinator.py':'b'*64}
            host=offline_stage.NativeHost(dict(target={'model':'Anbernic RG34XX-SP'},
                current='releases/old',record={},hashes=hashes),base)
            host.base=base
            module=mock.Mock();module.RUNTIME='c'*64
            manager=module.Manager.return_value
            manager.verify.return_value={'runtime':{'sha256':module.RUNTIME}}
            original=module.fetch
            for fails in (False,True):
                with self.subTest(fails=fails), \
                     mock.patch.object(offline_stage,'load',return_value=module) as load, \
                     mock.patch.object(offline_stage,'stage_manager',return_value='staged',
                        side_effect=ValueError('stage failed') if fails else None) as stage, \
                     mock.patch.object(host,'pin',return_value='pinned') as pin:
                    if fails:
                        with self.assertRaisesRegex(ValueError,'stage failed'):host.stage('pinned')
                        pin.assert_not_called()
                    else:
                        self.assertEqual(host.stage('pinned'),'staged')
                        pin.assert_called_once_with(allowed_candidate=manager.release_id.return_value)
                    load.assert_called_once_with(base/'current/app/rocknix/updates.py',
                        'cubby_installed_offline_updates',hashes['current/app/rocknix/updates.py'])
                    self.assertEqual(stage.call_args.args[0],manager)
                    self.assertEqual(stage.call_args.kwargs,{'baseline_runtime':module.RUNTIME})
                    self.assertIs(module.fetch,original)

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
        for case in ('good','signature','archive','model','replay','inventory','rejected'):
            with self.subTest(case=case):
                fixture=models.ModelUpdates();fixture.setUp()
                try:
                    with fixture.fixture(None if case=='model' else 'compatible'):
                        if case!='model':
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
                                offline_stage.stage_manager(fixture.manager,transport,baseline_runtime=updates.RUNTIME)
                                self.assertEqual(fixture.manager.phase,'staged')
                            else:
                                with self.assertRaises(ValueError):
                                    offline_stage.stage_manager(fixture.manager,transport,baseline_runtime=updates.RUNTIME)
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
