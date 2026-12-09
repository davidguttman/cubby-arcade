import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

from rocknix import bench_release


class BenchReleaseTests(unittest.TestCase):
    def test_checkout_sha_rejects_dirty_source_before_resolving_commit(self):
        with mock.patch.object(bench_release.subprocess,'check_output',return_value=' M changed.py\n') as git:
            with self.assertRaises(ValueError): bench_release.checkout_sha(Path('/fixture'))
            self.assertEqual(git.call_count,1)
        with mock.patch.object(bench_release.subprocess,'check_output',side_effect=['', 'a'*40+'\n']):
            self.assertEqual(bench_release.checkout_sha(Path('/fixture')),'a'*40)

    def test_context_requires_dispatch_branch_and_both_exact_shas(self):
        good=('workflow_dispatch','refs/heads/rg34xxsp-customer','a'*40,'a'*40,'a'*40)
        bench_release.validate_context(*good)
        for index,value in [(0,'push'),(1,'refs/heads/main'),(2,'A'*40),(3,'b'*40),(4,'b'*40),(2,'a'*39)]:
            args=list(good); args[index]=value
            with self.subTest(index=index,value=value),self.assertRaises(ValueError):
                bench_release.validate_context(*args)

    def fixture(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        base=Path(tmp.name); source=base/'source'; source.mkdir()
        (source/'package.json').write_text('{"version":"0.62.1"}')
        public=source/'rocknix/device/release-key.pem'; public.parent.mkdir(parents=True)
        private=base/'fixture.pem'
        subprocess.run(['openssl','genpkey','-algorithm','ED25519','-out',str(private)],check=True,capture_output=True)
        subprocess.run(['openssl','pkey','-in',str(private),'-pubout','-out',str(public)],check=True,capture_output=True)
        runner=base/'runner'; runner.mkdir()
        env=dict(GITHUB_EVENT_NAME='workflow_dispatch',GITHUB_REF='refs/heads/rg34xxsp-customer',
                 GITHUB_SHA='a'*40,APPROVED_SHA='a'*40,RUNNER_TEMP=str(runner),CUBBY_DEVICE_SIGNING_KEY=private.read_text())
        return source,base/'output',runner,env

    def test_good_candidates_receipt_and_private_key_cleanup(self):
        source,output,runner,env=self.fixture(); calls=[]
        def build(src,out,version,sequence,url,key):
            self.assertEqual(key.stat().st_mode&0o777,0o600)
            self.assertEqual(key.parent.stat().st_mode&0o777,0o700)
            self.assertNotIn('CUBBY_DEVICE_SIGNING_KEY',env)
            calls.append((version,sequence)); out.mkdir()
            for name in bench_release.FILES: (out/name).write_bytes(name.encode())
        with mock.patch.object(bench_release,'checkout_sha',return_value='a'*40),mock.patch.object(bench_release.update_release,'validate_hardware_source'),mock.patch.object(bench_release.update_release,'build',side_effect=build):
            bench_release.build(source,output,env)
            with self.assertRaises(FileExistsError): bench_release.build(source,output,dict(env,CUBBY_DEVICE_SIGNING_KEY='unused'))
        self.assertEqual(calls,[(f'0.62.1-rg34bench.{i}',620002+i) for i in range(1,4)])
        receipt=json.loads((output/'bench-receipt.json').read_text())
        self.assertEqual(receipt['source_commit'],'a'*40)
        self.assertEqual(len(receipt['files']),18)
        for name,info in receipt['files'].items():
            self.assertEqual(hashlib.sha256((output/name).read_bytes()).hexdigest(),info['sha256'])
        self.assertEqual(list(runner.iterdir()),[])
        self.assertNotIn('PRIVATE KEY',(output/'bench-receipt.json').read_text())

    def test_key_mismatch_and_builder_failure_clean_private_material(self):
        for mismatch in (True,False):
            source,output,runner,env=self.fixture()
            if mismatch: (source/'rocknix/device/release-key.pem').write_text('wrong public key')
            with mock.patch.object(bench_release,'checkout_sha',return_value='a'*40),mock.patch.object(bench_release.update_release,'validate_hardware_source'),mock.patch.object(bench_release.update_release,'build',side_effect=RuntimeError('build failed')) as builder:
                with self.assertRaises((ValueError,RuntimeError)): bench_release.build(source,output,env)
                self.assertEqual(builder.call_count,0 if mismatch else 1)
            self.assertEqual(list(runner.iterdir()),[])
            self.assertNotIn('CUBBY_DEVICE_SIGNING_KEY',env)

    def test_real_builder_produces_verifiable_good_platforms(self):
        source,output,runner,env=self.fixture()
        for name in bench_release.update_release.DEVICE_REQUIRED:
            path=source/'rocknix/device'/name; path.write_text('#!/bin/sh\n')
        for name in ('runtime/index.html','rocknix/server.py','rocknix/session.sh'):
            path=source/name; path.parent.mkdir(parents=True,exist_ok=True); path.write_text('fixture')
        with mock.patch.object(bench_release,'checkout_sha',return_value='a'*40):
            bench_release.build(source,output,env)
        for i in range(1,4):
            candidate=output/f'candidate-{i}'
            manifest=json.loads((candidate/'update.json').read_text())
            self.assertEqual(manifest['version'],f'0.62.1-rg34bench.{i}')
            self.assertEqual(manifest['sequence'],620002+i)
            self.assertLess(manifest['sequence'],630001)
            self.assertEqual(manifest['archive']['sha256'],hashlib.sha256((candidate/'platform.zip').read_bytes()).hexdigest())
            subprocess.run(['openssl','pkeyutl','-verify','-rawin','-pubin','-inkey',str(source/'rocknix/device/release-key.pem'),
                            '-in',str(candidate/'update.json'),'-sigfile',str(candidate/'update.json.sig')],check=True,capture_output=True)
        self.assertEqual(list(runner.iterdir()),[])

    def test_workflow_isolated_from_normal_jobs_and_secret_only_in_bench_builder(self):
        import yaml
        root=Path(__file__).resolve().parents[1]
        w=yaml.load((root/'.github/workflows/windows-desktop.yml').read_text(),Loader=yaml.BaseLoader)
        self.assertEqual(w['on']['workflow_dispatch']['inputs']['bench']['default'],'false')
        self.assertIn('approved_sha',w['on']['workflow_dispatch']['inputs'])
        self.assertIn('!inputs.bench',w['jobs']['validate']['if'])
        job=w['jobs']['bench']
        self.assertIn("github.event_name == 'workflow_dispatch'",job['if'])
        self.assertIn('inputs.bench',job['if'])
        gate=next(s for s in job['steps'] if 'APPROVED_SHA' in s.get('env',{}) and 'CUBBY_DEVICE_SIGNING_KEY' not in s.get('env',{}))
        self.assertIn('validate_context',gate['run'])
        self.assertLess(job['steps'].index(gate),job['steps'].index(next(s for s in job['steps'] if 'CUBBY_DEVICE_SIGNING_KEY' in s.get('env',{}))))
        self.assertEqual(job['permissions'],{'contents':'read'})
        self.assertNotIn('environment',job)
        signing=[s for s in job['steps'] if 'CUBBY_DEVICE_SIGNING_KEY' in s.get('env',{})]
        self.assertEqual(len(signing),1)
        self.assertIn('rocknix.bench_release',signing[0]['run'])
        self.assertEqual(w['jobs']['publish']['needs'],['validate','windows','linux','image'])
        upload=next(s for s in job['steps'] if s.get('uses','').startswith('actions/upload-artifact'))
        self.assertIn('bench-receipt.json',upload['with']['path'])
        self.assertNotIn('private',upload['with']['path'])
