"""Build good-only signed acceptance artifacts; never publish a feed or release.

Run only via the gated manual Actions bench job. Artifact download requires
authentication; these URLs are deliberately non-delivering placeholders, not a
second update feed. A signed-offline harness must retain normal updater checks.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from rocknix import update_release

FILES=('app.zip','manifest.json','manifest.json.sig','platform.zip','update.json','update.json.sig')


def validate_context(event,ref,approved,github_sha,actual_sha):
    if (event!='workflow_dispatch' or ref!='refs/heads/rg34xxsp-customer'
            or not re.fullmatch('[0-9a-f]{40}',approved)
            or approved!=github_sha or approved!=actual_sha):
        raise ValueError('Bench requires manual approved exact RG34 branch checkout')


def checkout_sha(source):
    def git(*args):
        return subprocess.check_output(['git','-C',str(source),*args],text=True).strip()
    if git('status','--porcelain'): raise ValueError('Bench source must be clean')
    return git('rev-parse','HEAD')


def build(source,output,env):
    source,output=Path(source).resolve(),Path(output).resolve()
    validate_context(env.get('GITHUB_EVENT_NAME',''),env.get('GITHUB_REF',''),
                     env.get('APPROVED_SHA',''),env.get('GITHUB_SHA',''),checkout_sha(source))
    secret=env.pop('CUBBY_DEVICE_SIGNING_KEY','')
    if not secret: raise ValueError('Missing bench signing key')
    if output.exists(): raise FileExistsError('Refusing to overwrite bench artifacts')
    if json.loads((source/'package.json').read_text())['version']!='0.62.1':
        raise ValueError('Acceptance sequence plan requires explicit review for a new base version')
    update_release.validate_hardware_source(source,update_release.runtime_spec(source))
    runner=Path(env['RUNNER_TEMP']).resolve()
    if runner.is_relative_to(source): raise ValueError('Signing temporary directory must be outside source')
    with tempfile.TemporaryDirectory(prefix='cubby-bench-signing-',dir=runner) as directory:
        directory=Path(directory); directory.chmod(0o700)
        key=directory/'private.pem'
        fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream: stream.write(secret)
        secret=None
        public=subprocess.run(['openssl','pkey','-in',str(key),'-pubout'],check=True,capture_output=True).stdout
        if public!=(source/'rocknix/device/release-key.pem').read_bytes():
            raise ValueError('Bench signing key does not match tracked release key')
        output.mkdir(parents=True)
        for i in range(1,4):
            candidate=output/f'candidate-{i}'
            update_release.build(source,candidate,f'0.62.1-rg34bench.{i}',620002+i,
                                 f'https://bench.invalid/{env["GITHUB_SHA"]}/candidate-{i}/app.zip',key)
            if {p.name for p in candidate.iterdir()}!=set(FILES):
                raise ValueError('Unexpected bench output inventory')
        files={p.relative_to(output).as_posix():dict(sha256=hashlib.sha256(p.read_bytes()).hexdigest(),size=p.stat().st_size)
               for p in sorted(output.glob('candidate-*/*'))}
        receipt=dict(schema=1,source_commit=env['GITHUB_SHA'],purpose='good-only signed acceptance candidates',
                     production_feed_verified=False,files=files)
        (output/'bench-receipt.json').write_text(json.dumps(receipt,sort_keys=True,indent=2)+'\n')


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,default=Path('.'))
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    build(args.source,args.output,os.environ)
