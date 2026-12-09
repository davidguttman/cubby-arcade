#!/usr/bin/env python3
"""Opt-in signed OFFLINE bench staging. Never activates or confirms an update.

Run from a separate bench directory over pinned recovery SSH. Only transport is
replaced; the exact installed coordinator retains all update policy. This is not
an acceptance test of production HTTPS distribution.
"""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess


def load(path, name, expected_sha=None):
    # Execute source bytes directly: neither read nor write unbound .pyc files.
    path=Path(path);raw=path.read_bytes()
    if expected_sha is not None and hashlib.sha256(raw).hexdigest()!=expected_sha:
        raise ValueError('Installed source changed before import')
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec)
    exec(compile(raw,str(path),'exec'),module.__dict__)
    return module


def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class Transport:
    def __init__(self, raw, signature, archive):
        if len(raw)>1024**2 or len(signature)!=64: raise ValueError('Invalid offline feed bounds')
        self.raw,self.signature,self.archive=raw,signature,Path(archive)
        self.url=None

    def feed(self, config): return self.raw,self.signature

    def fetch(self, url, limit, expected=None, **kwargs):
        if self.url is None or url!=self.url: raise ValueError('unexpected offline download')
        size=self.archive.stat().st_size
        if size>limit or (expected is not None and size!=expected):
            raise ValueError('Offline archive size mismatch')
        return self.archive.read_bytes()


def stage_manager(manager, transport, *, baseline_runtime):
    # Authenticate first, then authorize this ONE archive URL. Never parse an
    # unauthenticated URL to broaden the transport mapping.
    manifest=manager.verify(transport.raw,transport.signature)
    runtime=manifest.get('runtime')
    if (manifest.get('schema')!=2 or not runtime
            or runtime.get('sha256')!=baseline_runtime):
        raise ValueError('Pinned existing runtime required')
    # Reject incompatible inventory before changing the installed layout. An
    # untouched composed image still embeds its baseline runtime: only the exact
    # installed coordinator may migrate it, using its ordinary layout policy.
    manager.require_hardware_inventory(manifest)
    manager.layout()
    if (not (manager.base/'runtimes'/runtime['sha256']).is_dir()
            or (manager.base/'current/rootfs').resolve()!=(manager.base/'runtimes'/runtime['sha256']).resolve()):
        raise ValueError('Pinned existing runtime required')
    transport.url=manifest['archive']['url']
    manager.fetch_feed=transport.feed
    result=manager.check()
    if result['phase']!='available': raise ValueError('New signed candidate required')
    manager.stage()
    if manager.phase!='staged': raise ValueError('Normal staging failed')
    return manager.status()


def run(host):
    pinned=host.pin()
    try:
        host.stop()
        if host.pin()!=pinned: raise ValueError('Installed state changed while stopping')
        return host.stage(pinned)
    finally:
        host.start()


class NativeHost:
    def __init__(self, expected, artifacts):
        self.base=Path('/storage/cubby'); self.expected=expected;self.artifacts=Path(artifacts)
        self.proc=Path('/proc')
        self.was_active=False
        if set(expected)!={'target','current','record','hashes'}:
            raise ValueError('Explicit enrolled state and hashes required')
        if expected['target'].get('model')!='Anbernic RG34XX-SP':
            raise ValueError('Explicit enrolled RG34 target required')
        if set(expected['hashes'])!={'current/app/rocknix/updates.py','updater/coordinator.py'}:
            raise ValueError('Installed coordinator bindings required')

    def command(self,*args):
        return subprocess.run(args,check=True,capture_output=True,text=True,timeout=120).stdout.strip()

    def pin(self, *, allowed_candidate=None):
        commissioning=load(Path(__file__).with_name('commissioning.py'),'cubby_offline_identity')
        device=commissioning.Device();device.expected=self.expected['target'];device.validate()
        current=os.readlink(self.base/'current')
        if not re.fullmatch(r'releases/[A-Za-z0-9][A-Za-z0-9._-]{0,127}',current):
            raise ValueError('Unsafe current link')
        if current!=self.expected['current']: raise ValueError('Wrong installed release')
        if (self.base/'current').resolve().parent!=(self.base/'releases').resolve():
            raise ValueError('Unsafe release directory')
        for name,digest in self.expected['hashes'].items():
            if not re.fullmatch('[a-f0-9]{64}',digest) or sha(self.base/name)!=digest:
                raise ValueError('Installed coordinator hash changed')
        record=json.loads((self.base/'updates/record.json').read_bytes())
        if record!=self.expected['record']: raise ValueError('Installed record changed')
        if (self.base/'updates/pending.json').exists() or (self.base/'boot/activate.json').exists():
            raise ValueError('Pending trial or activation')
        candidate=self.base/'updates/platform-candidate.json'
        if candidate.exists():
            value=json.loads(candidate.read_bytes())
            release='app-'+str(value['sequence'])+'-'+value['archive']['sha256'][:16]
            if (value['sequence']>record['sequence'] and release not in record.get('rejected',[])
                    and release!=allowed_candidate):
                raise ValueError('Unrelated staged candidate')
        # Snapshot signed app metadata and trust. Runtime layout is allowed to
        # undergo the ordinary updater's baseline migration, not release edits.
        files={}
        for name in ('current/image.json','current/release.json','current/trust','updater/config.json','updater/release-key.pem'):
            path=self.base/name
            paths=path.rglob('*') if path.is_dir() else [path]
            for p in paths:
                if p.is_file(): files[p.relative_to(self.base).as_posix()]=sha(p)
        return dict(current=current,record=record,hashes=self.expected['hashes'],trust=files)

    def stop(self):
        self.was_active=self.command('systemctl','is-active','essway')=='active'
        if not self.was_active: raise ValueError('essway must initially be active')
        group=self.command('systemctl','show','essway','--property=ControlGroup','--value')
        if not group.startswith('/') or group=='/' or any(p in ('','.','..') for p in group[1:].split('/')):
            raise ValueError('Missing essway control group evidence')
        self.command('systemctl','stop','essway')
        # A launcher terminated by SIGTERM can leave Result=exit-code and
        # ActiveState=failed. Preserve that diagnostic; only process absence,
        # not reset-failed or disabling restart policy, makes staging safe.
        def stopped():
            raw=self.command('systemctl','show','essway',
                '--property=ActiveState,MainPID,ControlPID,ControlGroup')
            pairs=[line.split('=',1) for line in raw.splitlines()]
            if (any(len(p)!=2 for p in pairs) or len(pairs)!=4
                    or {p[0] for p in pairs}!={'ActiveState','MainPID','ControlPID','ControlGroup'}):
                raise ValueError('Missing essway stopped-state evidence')
            state=dict(pairs)
            if (state['ActiveState'] not in ('inactive','failed')
                    or state['MainPID']!='0' or state['ControlPID']!='0'
                    or state['ControlGroup'] not in ('',group)):
                raise ValueError('essway did not stop')
        stopped()
        self.require_empty_service_group(group)
        stopped()

    def require_empty_service_group(self, group):
        # Read actual membership, including descendants, in either systemd's
        # v1 hierarchy or unified v2. ControlGroup can disappear from systemd
        # after stop, so compare against the captured pre-stop path.
        observed=False
        for process in self.proc.iterdir():
            if not process.name.isdecimal(): continue
            try: raw=(process/'cgroup').read_text()
            except FileNotFoundError: continue  # The process exited during scan.
            systemd=False
            for line in raw.splitlines():
                fields=line.split(':',2)
                if len(fields)!=3 or not fields[0].isdecimal() or not fields[2].startswith('/'):
                    raise ValueError('Invalid process cgroup evidence')
                hierarchy,controllers,path=fields
                if (hierarchy=='0' and not controllers) or 'name=systemd' in controllers.split(','):
                    systemd=True;observed=True
                    if path==group or path.startswith(group+'/'):
                        raise ValueError('essway service process remains')
            if not systemd: raise ValueError('Missing process systemd cgroup evidence')
        if not observed: raise ValueError('Missing process systemd cgroup evidence')

    def start(self):
        if self.was_active: self.command('systemctl','start','essway')

    def stage(self,pinned):
        module=load(self.base/'current/app/rocknix/updates.py','cubby_installed_offline_updates',
                    self.expected['hashes']['current/app/rocknix/updates.py'])
        transport=Transport((self.artifacts/'update.json').read_bytes(),
                            (self.artifacts/'update.json.sig').read_bytes(),self.artifacts/'platform.zip')
        manager=module.Manager(self.base)
        manifest=manager.verify(transport.raw,transport.signature)
        runtime=manifest.get('runtime',{})
        if runtime.get('sha256')!=module.RUNTIME: raise ValueError('Pinned runtime mismatch')
        original=module.fetch
        try:
            module.fetch=transport.fetch
            result=stage_manager(manager,transport,baseline_runtime=module.RUNTIME)
        finally: module.fetch=original
        if self.pin(allowed_candidate=manager.release_id(manifest))!=pinned: raise ValueError('Installed state changed before activation')
        return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expect',type=Path,required=True)
    parser.add_argument('--artifacts',type=Path,required=True)
    parser.add_argument('--stage-signed-offline-bench',action='store_true',required=True)
    args=parser.parse_args()
    if any(k.startswith('CUBBY_') for k in os.environ):
        raise ValueError('Run in a clean environment without updater overrides')
    if os.geteuid()!=0 or 'ROCKNIX' not in Path('/etc/os-release').read_text():
        raise ValueError('Native ROCKNIX root required')
    if Path(__file__).resolve().is_relative_to(Path('/storage/cubby/current').resolve()):
        raise ValueError('Run helper outside installed release')
    with open('/run/cubby-offline-stage.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        print(json.dumps(run(NativeHost(json.loads(args.expect.read_bytes()),args.artifacts))))


if __name__=='__main__': main()
