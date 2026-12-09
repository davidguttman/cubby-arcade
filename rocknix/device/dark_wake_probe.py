#!/usr/bin/env python3
"""Opt-in H700 dark-policy bench test; simulated battery, real suspend/RTC.

Run detached under a systemd unit capped at 180 seconds. This never installs a
runtime, proves physical switches, or measures real battery drain. A previously
verified RTC is the only recovery source while the kernel is actually asleep.
"""
import argparse
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import tempfile
import time

_spec=importlib.util.spec_from_file_location('cubby_sleep_probe',Path(__file__).with_name('sleep_probe.py'))
base=importlib.util.module_from_spec(_spec); _spec.loader.exec_module(base)
NATIVE='runtime/native/rg353v/device/'
REQUIRED={NATIVE+'power.py', NATIVE+'commissioning.py', 'rocknix/network.py'}


def digest(value):
    return hashlib.sha256(value).hexdigest()


def verify_runtime(root, expected):
    """Bind the installed network-selected helper, not just the bench sibling."""
    root=Path(root).resolve()
    if set(expected)!=REQUIRED:
        raise ValueError('reviewed_runtime_inventory_required')
    for name, value in expected.items():
        path=root/name
        if not path.resolve().is_relative_to(root) or digest(path.read_bytes())!=value:
            raise ValueError('installed_runtime_mismatch:'+name)
    return root/NATIVE/'power.py'


def verify_prior_proof(proof, rtc):
    try:
        before=proof['rtc_wake_evidence']['before']; after=proof['rtc_wake_evidence']['after']
        valid=(proof['passed'] is True and proof['suspended_seconds']>3
               and proof['preflight']['rtc']['path']==rtc
               and proof['preflight']['rtc']['kind']=='h700'
               and after['alarm']>before['alarm']
               and all(after[k]==before[k] for k in ('lid','power')))
    except (KeyError,TypeError): valid=False
    if not valid: raise ValueError('retained_rtc_only_proof_required')


def policy_evidence(mode, suspended, before, after, log, dark):
    try:
        irqs=(after['alarm']>before['alarm'] and all(after[k]==before[k] for k in ('power','lid')))
    except (KeyError,TypeError): return False
    action='sleep' if mode=='resuspend' else 'poweroff'
    return bool(suspended>3 and irqs and dark and 'dark wake battery=' in log
                and f'action={action}' in log
                and (mode!='low-battery' or 'low battery: powering off' in log))


@contextmanager
def bench_settings(path, mode):
    """Own every byte exclusively; preserve changed/replaced files for inspection."""
    if mode not in ('resuspend','low-battery'): raise ValueError('invalid_mode')
    path=Path(path)
    if path.exists() or path.is_symlink(): raise FileExistsError('existing_settings_preserved')
    if any(p.is_symlink() for p in path.parents): raise ValueError('symlinked_settings_parent')
    fixture=Path(tempfile.mkdtemp(prefix='dark-probe-',dir=path.parent))
    payloads={'battery/capacity':'70' if mode=='resuspend' else '9','battery/status':'Discharging'}
    for name,value in payloads.items():
        target=fixture/name; target.parent.mkdir(exist_ok=True); target.write_text(value)
    settings=dict(base.SETTINGS, poweroff_dry_run=True, rtc_wake_verified=True,
                  power_supply_dir=str(fixture))
    payload=json.dumps(settings,sort_keys=True).encode()
    owned=None
    try:
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        owned=os.fstat(fd)
        with os.fdopen(fd,'wb') as stream: stream.write(payload); stream.flush(); os.fsync(stream.fileno())
        yield settings
    finally:
        if owned is not None:
            current=path.lstat()
            if ((current.st_dev,current.st_ino)!=(owned.st_dev,owned.st_ino)
                    or not stat.S_ISREG(current.st_mode) or path.read_bytes()!=payload):
                raise ValueError('changed_settings_and_fixture_preserved')
            path.unlink()
        # Never recursively remove a fixture somebody changed or populated.
        if set(p.relative_to(fixture).as_posix() for p in fixture.rglob('*') if p.is_file())!=set(payloads):
            raise ValueError('changed_fixture_preserved')
        for name,value in payloads.items():
            target=fixture/name
            if target.is_symlink() or target.read_text()!=value: raise ValueError('changed_fixture_preserved')
        for name in payloads: (fixture/name).unlink()
        (fixture/'battery').rmdir(); fixture.rmdir()


class NativeHost(base.NativeHost):
    def __init__(self, expected, proof, unit):
        super().__init__()
        self.expected=expected; self.proof=proof; self.unit=unit

    def preflight(self):
        if not os.environ.get('INVOCATION_ID') or os.environ.get('SSH_CONNECTION'):
            raise ValueError('detached_systemd_required')
        invocation=self.command('systemctl','show',self.unit,'-p','InvocationID','--value')
        if invocation!=os.environ['INVOCATION_ID']:
            raise ValueError('runtime_cap_must_belong_to_this_probe')
        limit=self.command('systemctl','show',self.unit,'-p','RuntimeMaxUSec','--value')
        # systemd renders this value in seconds for this narrow cap.
        if limit not in ('2min 30s','3min','150s','180s'):
            raise ValueError('systemd_runtime_cap_150_to_180_seconds_required')
        installed=verify_runtime('/storage/cubby/current/app',self.expected)
        if digest(Path(self.power.__file__).read_bytes())!=digest(installed.read_bytes()):
            raise ValueError('bench_and_installed_power_must_match')
        if digest(Path(self.power.__file__).with_name('commissioning.py').read_bytes())!=self.expected[NATIVE+'commissioning.py']:
            raise ValueError('bench_and_installed_commissioning_must_match')
        result=super().preflight()
        if self.rtc.kind!='h700': raise ValueError('characterized_h700_only')
        verify_prior_proof(self.proof,str(self.alarm))
        if self.counts() is None: raise ValueError('characterized_h700_irqs_required')
        lids=[]
        for event in Path('/sys/class/input').glob('event*'):
            bits=(event/'device/capabilities/sw').read_text().split()
            if bits and int(bits[-1],16)&1: lids.append(event.name)
        if not lids: raise ValueError('real_kernel_lid_required')
        self.watcher=self.power.InputWatcher(lambda:None,lambda:None)
        result.update(runtime_hashes=self.expected,requires_physical_lid_close=True,
                      physical_switch_verified=False,simulated_battery=True)
        return result

    def counts(self):
        return self.power.parse_wake_counts(Path('/proc/interrupts').read_text(),'h700')

    def closed(self):
        return self.watcher.dark_wake_allowed()

    def dark_status(self, mode):
        outputs=json.loads(self.command('swaymsg','-t','get_outputs','-r'))
        dark=not any(row.get('active') and row.get('power') for row in outputs)
        muted=self.command('pactl','get-sink-mute','@DEFAULT_SINK@')=='Mute: yes'
        processes=[]
        for p in Path('/proc').glob('[0-9]*'):
            try:
                if (p/'comm').read_text().strip() in self.power.FROZEN:
                    processes.append((p/'status').read_text().split('State:',1)[1].splitlines()[0].strip().startswith('T'))
            except (OSError,IndexError): pass
        stopped=bool(processes) and all(processes)
        return dict(display_off=dark,muted=muted,processes_stopped=stopped,
                    accepted=dark and muted and (stopped or mode=='low-battery'))

    def observe(self,mode,timeout=90):
        start_boot=time.clock_gettime(time.CLOCK_BOOTTIME); start_mono=time.monotonic()
        before=None; initial=self.log.read_text(); proof=None
        first_suspend=None
        while time.clock_gettime(time.CLOCK_BOOTTIME)-start_boot<timeout:
            suspended=(time.clock_gettime(time.CLOCK_BOOTTIME)-start_boot)-(time.monotonic()-start_mono)
            if before is None:
                if suspended>3:
                    raise ValueError('closed_lid_pre_suspend_irq_baseline_missing')
                if self.closed():
                    before=self.counts()  # Exclude the deliberate physical closing interrupt.
                    if before is None: raise ValueError('missing_pre_suspend_irq_baseline')
            text=self.log.read_text()
            if not text.startswith(initial): raise ValueError('power_log_rotation_lost_boundary')
            fresh=text[len(initial):]
            if suspended>3 and not self.closed(): raise ValueError('human_or_unknown_lid_wake_not_dark_proof')
            status=self.dark_status(mode) if 'dark wake battery=' in fresh else None
            if proof is None and status and policy_evidence(mode,suspended,before,self.counts(),fresh,status['accepted']):
                proof=dict(suspended_seconds=suspended,before=before,after=self.counts(),power_log=fresh,dark=status)
                first_suspend=suspended
                if mode=='low-battery':
                    if self.alarm.read_text().strip(): raise ValueError('dry_poweroff_alarm_not_cleared')
                    return proof
            if proof and mode=='resuspend' and suspended-first_suspend>3:
                proof['second_suspend_seconds']=suspended-first_suspend
                self.key()  # Verified open kernel power input; single runtime alarm owner.
                deadline=time.clock_gettime(time.CLOCK_BOOTTIME)+20
                while time.clock_gettime(time.CLOCK_BOOTTIME)<deadline:
                    if not Path(self.power.MARKER).exists() and all(self.status().values()):
                        return proof
                    time.sleep(.1)
                raise TimeoutError('bright_recovery_after_second_suspend_not_verified')
            time.sleep(.05)
        raise TimeoutError('closed_lid_dark_policy_not_verified')

    def restore(self):
        # The dry-run OFF state intentionally ignores keys. End that helper first,
        # then restore native display/audio without waiting 60s for its fallback.
        self.command('systemctl','stop','essway.service')
        host=self.power.Host(dict(self.power.DEFAULTS))
        host.thaw(); host.light_up()
        # Only the running power helper knows which alarm it armed. Merely
        # observing a value cannot transfer that ownership to this probe.
        # Successful runs recover through that helper and leave the alarm empty;
        # any remaining alarm is preserved, even on a timeout or interruption.
        if self.alarm.read_text().strip():
            raise ValueError('unrecognized_alarm_preserved')

    def close(self):
        # Never base.close(): it must not clear another owner's alarm.
        if self.fd is not None: os.close(self.fd); self.fd=None


def run_probe(host,mode):
    prepared=False
    try:
        preflight=host.preflight()
        with bench_settings(host.settings,mode):
            prepared=True
            try:
                host.restart()
                print(json.dumps(dict(stage='ready_for_physical_lid_close', mode=mode)),flush=True)
                evidence=host.observe(mode)
            finally:
                host.restore()
        host.restart()
        awake=host.status()
        if not all(awake.values()) or host.alarm.read_text().strip():
            raise ValueError('default_restoration_not_verified')
        return dict(passed=True,mode=mode,simulated_battery=True,physical_switch_verified=False,
                    preflight=preflight,evidence=evidence,restored=awake)
    finally:
        try:
            if prepared and not host.settings.exists() and not host.settings.is_symlink():
                host.restart()
        finally: host.close()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['preflight','run'])
    parser.add_argument('--mode',choices=['resuspend','low-battery'],required=True)
    parser.add_argument('--reviewed-runtime',type=Path,required=True)
    parser.add_argument('--rtc-proof',type=Path,required=True)
    parser.add_argument('--unit',required=True)
    args=parser.parse_args()
    host=NativeHost(json.loads(args.reviewed_runtime.read_text()),json.loads(args.rtc_proof.read_text()),args.unit)
    def stop(signum,frame): raise InterruptedError('probe_interrupted')
    signal.signal(signal.SIGTERM,stop); signal.signal(signal.SIGINT,stop)
    try:
        if args.action=='preflight':
            try: result=host.preflight()
            finally: host.close()
        else: result=run_probe(host,args.mode)
        print(json.dumps(result,indent=2),flush=True)
    except Exception as error:
        print(json.dumps(dict(passed=False,error=str(error),simulated_battery=True)),flush=True)
        raise SystemExit(1)

if __name__=='__main__': main()
