#!/usr/bin/env python3
"""Smoke-test a pinned SYSTEM on one enrolled SP without booting or installing it."""
import argparse
import hashlib
import inspect
import json
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rocknix import devices


# These stdlib-only functions also run on the SP, sent via the recovery door.
def snapshot(serial, usb, root=Path('/')):
    def read(name):
        return (root / name).read_text().strip('\0\n ')

    # ROCKNIX configures both CDC and MTP with the same serial, but only
    # the gadget bound to the USB device controller is on the wire.
    gadgets = [p.parent/'strings/0x409/serialnumber'
               for p in root.glob('sys/kernel/config/usb_gadget/*/UDC') if p.read_text().strip()]
    identity = json.loads(read('storage/cubby/image-provenance/device.json')).get('network_identity')
    if not identity:
        identity = json.loads(read('storage/cubby/identity/device.json'))
    if (read('proc/device-tree/model') != 'Anbernic RG34XX-SP' or identity['serial'] != serial
            or [p.read_text().strip() for p in gadgets] != [usb]):
        raise ValueError('Wrong SP, Cubby serial or USB link')
    rows = [line.split() for line in read('proc/self/mounts').splitlines()]
    flash, storage = [[row for row in rows if row[1] == point] for point in ('/flash', '/storage')]
    if len(flash) != 1 or len(storage) != 1:
        raise ValueError('Missing or ambiguous SP mounts')
    card = re.fullmatch(r'/dev/(mmcblk[0-9]+)p1', flash[0][0])
    if (not card or storage[0][0] != '/dev/' + card[1] + 'p2' or 'ro' not in flash[0][3].split(',')
            or read('sys/class/block/' + card[1] + '/device/type') != 'SD'):
        raise ValueError('Not one SD with a read-only boot partition')
    cid = read('sys/class/block/' + card[1] + '/device/cid')
    if not re.fullmatch('[0-9a-f]{32}', cid):
        raise ValueError('Invalid SD CID')
    services = ['essway', 'cubby-recovery-management']
    states = subprocess.check_output(['systemctl', 'is-active', *services], text=True, timeout=10).splitlines()
    if states != ['active', 'active']:
        raise ValueError('Launcher and recovery must both be active')
    return dict(cid=cid, boot_id=read('proc/sys/kernel/random/boot_id'), services=dict(zip(services, states)))


def smoke(image, target):
    subprocess.run(['mount', '-t', 'squashfs', '-o', 'loop,ro,nodev,nosuid', str(image), str(target)],
                   check=True, timeout=15)
    try:
        mount, = (row.split() for row in Path('/proc/self/mounts').read_text().splitlines()
                  if row.split()[1] == str(target))
        if (not re.fullmatch('/dev/loop[0-9]+', mount[0]) or mount[2] != 'squashfs'
                or not {'ro', 'nodev', 'nosuid'}.issubset(mount[3].split(','))):
            raise ValueError('Unexpected candidate mount')
        results = {}
        for tool in ('python3', 'sway', 'pipewire', 'nmcli'):
            args = ['-I', '-B', '-c', 'import hashlib,json,socket,ssl,sys; print(sys.version)'] \
                if tool == 'python3' else ['--version']
            output = subprocess.check_output(['/usr/sbin/chroot', str(target), '/usr/bin/' + tool, *args],
                                             text=True, timeout=15,
                                             env={'PATH': '/usr/bin:/usr/sbin'})
            results[tool] = output.strip()
        return results
    finally:
        subprocess.run(['umount', str(target)], check=True, timeout=15)


def require_idle(state, update, base=Path('/storage/cubby')):
    if (state.get('busy') is not False or state.get('active_game') is not False
            or update.get('phase') != 'idle' or update.get('updating') is not False
            or not update.get('installed')
            or any((base/p).exists() for p in ('updates/pending.json', 'boot/activate.json', 'DISABLED'))):
        raise ValueError('Launcher busy, unready or changing release')


def api(name):
    with urllib.request.urlopen('http://127.0.0.1:8080/api/' + name, timeout=3) as result:
        return json.load(result)


def trial_command(image, target, unit):
    # 143 is the supervisor forwarding an intentional SIGTERM on return.
    # The temporary unit conflicts with the normal launcher, not Sway or
    # USB recovery. PID 1 restores essway even if the cable goes away.
    properties = ('Conflicts=essway.service', 'After=essway.service', 'Requires=sway.service',
                  'OnSuccess=essway.service', 'OnFailure=essway.service',
                  'RuntimeMaxSec=75s', 'TimeoutStopSec=10s', 'SuccessExitStatus=143',
                  'EnvironmentFile=/etc/profile')
    enter = '''mount -t squashfs -o loop,ro,nodev,nosuid "$1" "$2"
mount --bind "$2/usr" /usr
test ! -e /usr/lib/libretro
exec /storage/cubby/current/device/launch.sh'''
    return ['systemd-run', '--unit=' + unit, '--collect', '--service-type=exec',
            '--working-directory=/storage', '--setenv=HOME=/storage', '--expand-environment=no',
            *('--property=' + p for p in properties), '/usr/bin/unshare', '--mount',
            '--propagation', 'private', '/bin/sh', '-ec', enter, 'trial', str(image), str(target)]


def wait_ui(service, marker, version, candidate):
    start = time.monotonic()
    while time.monotonic() - start < 48:
        time.sleep(0.5)
        try:
            pid = subprocess.check_output(['systemctl', 'show', '-p', 'MainPID', '--value', service],
                                          text=True, timeout=5).strip()
            if not pid.isdecimal() or int(pid) < 2:
                continue
            root = Path('/proc')/pid/'root'
            # Prove which /usr this session actually sees, not just which
            # service was requested. A fresh UI paint must follow the swap.
            if (not (root/'usr/bin/python3').is_file()
                    or (root/'usr/lib/libretro').exists() == candidate
                    or Path('/run/0-runtime-dir/cubby-ui-ready').stat().st_mtime_ns == marker):
                continue
            if api('version')['version'] == version:
                require_idle(api('power-state'), api('update-attention'))
                return round(time.monotonic() - start, 2)
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            continue
    raise RuntimeError('No fresh, healthy Cubby UI for ' + service)


def trial(image, target):
    marker = Path('/run/0-runtime-dir/cubby-ui-ready')
    previous = marker.stat().st_mtime_ns
    update = api('update-attention')
    require_idle(api('power-state'), update)
    if (not Path('/usr/lib/libretro').is_dir() or Path('/flash/CUBBY-DISABLED').exists()
            or not Path('/storage/cubby/current/device/launch.sh').is_file()):
        raise ValueError('Expected stock H700 as the fallback')
    unit = 'cubby-lean-' + image.parent.name.split('-')[-1] + '.service'
    version = update['installed']
    try:
        subprocess.run(trial_command(image, target, unit), check=True, timeout=30)
        elapsed = wait_ui(unit, previous, version, True)
        previous = marker.stat().st_mtime_ns
    finally:
        # Starting essway also stops our temporary unit via Conflicts=.
        # This is idempotent if the device already handled an early exit.
        subprocess.run(['systemctl', 'start', 'essway.service'], check=True, timeout=40)
    restored = wait_ui('essway.service', previous, version, False)
    return dict(version=version, candidate_ready_s=elapsed, restored_ready_s=restored)


def stage(storage, stream, digest, size, launcher=False):
    if shutil.disk_usage(storage).free < size + 64 * 1024**2:
        raise ValueError('Insufficient spare SD space')
    with tempfile.TemporaryDirectory(dir=storage, prefix='.cubby-smoke-') as temp:
        image, target = Path(temp) / 'SYSTEM', Path(temp) / 'root'
        target.mkdir()
        with image.open('xb') as out:
            while chunk := stream.read(1024**2):
                if out.tell() + len(chunk) > size:
                    raise ValueError('Oversized SYSTEM')
                out.write(chunk)
        with image.open('rb') as source:
            if image.stat().st_size != size or hashlib.file_digest(source, 'sha256').hexdigest() != digest:
                raise ValueError('Transferred SYSTEM mismatch')
        results = smoke(image, target)
        if launcher:
            results['launcher'] = trial(image, target)
        return results


def remote(serial, usb, expected=None, digest=None, size=None, launcher=False):
    before = snapshot(serial, usb)
    if expected is None:
        return before
    if expected != before:
        raise ValueError('Card, boot or service changed before transfer')
    # Refuse a second simultaneous upload/trial on this SP. Lock the
    # abstract local socket name; never create a persistent bench file or service.
    with socket.socket(socket.AF_UNIX) as lock:
        lock.bind('\0cubby-sp-bench')
        if snapshot(serial, usb) != expected:
            raise ValueError('Bench target changed before locking')
        results = stage(Path('/storage'), sys.stdin.buffer, digest, size, launcher)
    after = snapshot(serial, usb)
    if before != after:
        raise ValueError('Card, boot or service changed during smoke test')
    return dict(serial=serial, sha256=digest, before=before, probes=results, after=after)


def command(unit, identity, script):
    cmd = devices.ssh_command(unit, 2223, identity, [script])
    cmd[cmd.index('StrictHostKeyChecking=accept-new')] = 'StrictHostKeyChecking=yes'
    return ['ssh', '-F', '/dev/null', '-oBatchMode=yes', '-oGlobalKnownHostsFile=/dev/null',
            '-oUpdateHostKeys=no', *cmd[1:]]


def invoke(unit, identity, serial, expected=None, digest=None, source=None, launcher=False):
    script = ('import hashlib, json, re, shutil, signal, socket, subprocess, sys, tempfile, time, urllib.request\nfrom pathlib import Path\n'
              'signal.signal(signal.SIGHUP, lambda *_: sys.exit(1))\n'
              'signal.signal(signal.SIGALRM, lambda *_: sys.exit(1))\nsignal.alarm(300)\n')
    script += '\n'.join(inspect.getsource(f) for f in (snapshot, smoke, require_idle, api, trial_command, wait_ui, trial, stage, remote))
    size = None
    if source:
        size = source.seek(0, 2)
        source.seek(0)
    payload = json.dumps([serial, unit['usb_serial'], expected, digest, size, launcher])
    script += '\nprint(json.dumps(remote(*json.loads(sys.argv[1]))))'
    args = ['python3', '-I', '-B', '-c', script, payload]
    if source:
        args = ['unshare', '--mount', '--propagation', 'private', *args]
    result = subprocess.run(command(unit, identity, shlex.join(args)), stdin=source or subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=330 if source else 25)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or 'No response from pinned USB recovery')
    return json.loads(result.stdout.strip().splitlines()[-1])


def bench(serial, system, launcher=False):
    from rocknix import lean_system
    if not re.fullmatch('CB-[0-9A-F]{12}', serial):
        raise ValueError('Select an exact Cubby serial')
    lean_system.check_system(system)
    identity = devices.default_identity()
    matches = []
    for unit in devices.usb_links():
        if not re.fullmatch('[0-9a-fA-F]{32}', unit['usb_serial']):
            continue
        unit['address'] = devices.peer_address(unit['link'])
        if unit['address']:
            try:
                matches.append((unit, invoke(unit, identity, serial)))
            except RuntimeError:
                continue
    if len(matches) != 1:
        raise ValueError('Expected one healthy SP matching the serial and pinned recovery host key')
    unit, expected = matches[0]
    with system.open('rb') as source:
        return invoke(unit, identity, serial, expected, lean_system.SYSTEM_SHA256, source, launcher)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--serial', required=True)
    parser.add_argument('--system', type=Path, required=True)
    parser.add_argument('--launcher-trial', action='store_true',
                        help='Briefly restart idle Cubby with the candidate /usr, then restore it')
    args = parser.parse_args()
    print(json.dumps(bench(args.serial, args.system, args.launcher_trial), indent=2))
