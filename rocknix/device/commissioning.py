"""Narrow native commissioning actions. Invoked over pinned recovery SSH only."""
import configparser
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import uuid


class Device:
    def __init__(self, root=Path('/'), *, fixture=False):
        self.root = Path(root)
        if self.root != Path('/') and not fixture:
            raise ValueError('non_native_root')
        self.fixture = fixture
        self.expected = {}
        self.profiles = self.root/'storage/.config/NetworkManager/system-connections'

    def command(self, *args):
        if self.fixture:
            raise ValueError('fixture_command_not_mocked')
        return subprocess.run(args, check=True, capture_output=True, text=True,
                              timeout=120).stdout.strip()

    def path(self, name): return self.root/name.lstrip('/')

    def identity(self):
        if not self.fixture and ('ROCKNIX' not in Path('/etc/os-release').read_text()
                                 or os.geteuid() != 0):
            raise ValueError('native_root_required')
        if 'release_manifest' in self.expected:
            image = json.loads(self.path('/storage/cubby/image-provenance/build.json').read_text())
            image = dict(version=image['product_version'], source_commit=image['source_commit'])
            active = self.release_identity(self.expected['release_manifest'])
        else:
            image = json.loads(self.path('/storage/cubby/current/image.json').read_text())
            active = None
        binding = json.loads(self.path('/storage/cubby/image-provenance/device.json').read_text())
        mounts = {row.split()[1]: row.split()[0]
                  for row in self.path('/proc/mounts').read_text().splitlines()}
        if self.expected.get('model') == 'Anbernic RG34XX-SP':
            # Pin the actual removable card, not a nonexistent eMMC binding.
            # Both mountpoints must be the expected partitions of one SD card.
            rows = [row.split() for row in self.path('/proc/mounts').read_text().splitlines()]
            if any(sum(row[1] == mount for row in rows) != 1 for mount in ('/flash', '/storage')):
                raise ValueError('commissioning_ambiguous_mounts')
            flash = mounts.get('/flash', '')
            match = re.fullmatch(r'/dev/(mmcblk[0-9]+)p1', flash)
            if not match or mounts.get('/storage') != '/dev/' + match[1] + 'p2':
                raise ValueError('commissioning_wrong_storage')
            card = self.path('/sys/class/block/' + match[1])
            network = binding.get('network_identity', {})
            serial = network.get('serial', '')
            if (not re.fullmatch(r'CB-[0-9A-F]{12}', serial)
                    or network.get('hostname') != 'cubby-' + serial[3:].lower()):
                raise ValueError('commissioning_invalid_serial')
            return dict(version=image['version'], commit=image['source_commit'],
                model=self.path('/proc/device-tree/model').read_text().rstrip('\0\n'),
                cid=(card/'device/cid').read_text().strip(), bound_cid=binding['device_cid'],
                serial=serial, storage_type=(card/'device/type').read_text().strip(),
                removable=(card/'removable').read_text().strip(),
                flash=flash, storage=mounts['/storage'], **({'active_release':active} if active else {}))
        return dict(version=image['version'], commit=image['source_commit'],
                    cid=self.path('/sys/block/mmcblk0/device/cid').read_text().strip(),
                    bound_cid=binding['device_cid'], flash=mounts.get('/flash'),
                    storage=mounts.get('/storage'), **({'active_release':active} if active else {}))

    def release_identity(self, expected):
        """The operator supplies a previously verified immutable signed manifest.

        Compare its complete metadata and every installed app byte, not a claimed
        source commit absent from the signed format. Original image provenance
        remains separately required by identity()/validate().
        """
        current = self.path('/storage/cubby/current')
        if current.is_symlink():
            target = os.readlink(current)
            if not re.fullmatch(r'releases/[A-Za-z0-9][A-Za-z0-9._-]{0,127}', target):
                raise ValueError('unsafe_active_release')
            for path in (current.parent/'releases', current.parent/target):
                if path.is_symlink() or not path.is_dir(): raise ValueError('unsafe_active_release')
        metadata = current/'release.json'
        if not regular(metadata) or json.loads(metadata.read_text()) != expected:
            raise ValueError('active_release_manifest_mismatch')
        app = current/'app'
        if app.is_symlink() or not app.is_dir(): raise ValueError('unsafe_active_app')
        found = set()
        for path in app.rglob('*'):
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode): continue
            if not stat.S_ISREG(mode): raise ValueError('unsafe_active_file')
            name = path.relative_to(app).as_posix(); found.add(name)
            spec = expected['files'].get(name)
            if (not spec or path.stat().st_size != spec['size']
                    or stat.S_IMODE(mode) != spec['mode']
                    or hashlib.sha256(path.read_bytes()).hexdigest() != spec['sha256']):
                raise ValueError('active_release_file_mismatch')
        if found != set(expected['files']): raise ValueError('active_release_inventory_mismatch')
        return release_identity(expected)

    def validate(self):
        actual = self.identity()
        if not target_matches(actual, self.expected):
            raise ValueError('commissioning_wrong_target')
        return actual

    def rpc(self, kind, request, *, timeout=180):
        paths = glob.glob('/run/cubby-network.*/socket') if kind == 'network' else ['/run/cubby-updater/socket']
        if len(paths) != 1: raise ValueError('ambiguous_service_socket')
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(timeout); client.connect(paths[0])
            client.sendall(json.dumps(request).encode()+b'\n')
            result = json.loads(client.makefile('r').readline(1024*1024))
        if not isinstance(result, dict) or result.get('error'):
            raise ValueError('service_action_failed')
        return result

    def profile_ids(self):
        for ancestor in (self.profiles, *self.profiles.parents):
            if ancestor == self.root: break
            if ancestor.is_symlink(): raise ValueError('unsafe_profile_directory')
        result = []
        for entry in self.profiles.glob('cubby-*.nmconnection'):
            uid = entry.name[len('cubby-'):-len('.nmconnection')]
            if not regular(entry) or str(uuid.UUID(uid)) != uid:
                raise ValueError('ambiguous_bench_profiles')
            config = configparser.ConfigParser(interpolation=None)
            config.read(entry)
            if config.get('connection', 'uuid') != uid:
                raise ValueError('profile_identity_mismatch')
            result.append(uid)
        return sorted(result)

    def snapshot(self):
        # Target identity/binding and persistent state validation are terminal.
        # Only the subsequent read-only service/presence probes can be not-ready.
        identity = self.validate()
        update = readiness_value(lambda: self.rpc('updater', {'action': 'status'}, timeout=2), {})
        splash = readiness_value(lambda: self.path('/run/cubby-splash.status').read_text(), '')
        with socket.socket() as client:
            client.settimeout(2)
            management = client.connect_ex(('127.0.0.1' if identity.get('model') == 'Anbernic RG34XX-SP'
                                             else '169.254.170.2', 2222)) == 0
        failed = readiness_value(lambda: self.command('systemctl', '--failed', '--no-legend', '--plain'), 'unavailable')
        progress = readiness_value(lambda: self.command('systemctl', 'show', 'cubby-boot-screen.service', '-p', 'Result', '--value'), '')
        dimensions = '720x480' if identity.get('model') == 'Anbernic RG34XX-SP' else '640x480'
        checks = dict(no_failed_units=not failed, artwork=splash.startswith('rendered ' + dimensions + ' '),
                      boot_progress=progress == 'success', management=management,
                      updater=(update.get('installed') == self.expected.get('release_manifest', self.expected)['version']
                               and update.get('configured') is True and update.get('error') is None
                               and update.get('phase') == 'idle'
                               and not self.path('/storage/cubby/updates/pending.json').exists()),
                      controller_presence=any(
                          any(word in readiness_value(name.read_text, '').lower() for word in ('joypad','gamepad','controller'))
                          for name in self.path('/sys/class/input').glob('event*/device/name')),
                      audio_presence=bool(list(self.path('/dev/snd').glob('pcm*'))),
                      power_presence=self.path('/sys/class/power_supply/battery').exists())
        return dict(identity=identity, boot_id=self.path('/proc/sys/kernel/random/boot_id').read_text().strip(),
                    checks=checks, profile_ids=self.profile_ids())

    def bench(self, request):
        self.validate()
        before = self.profile_ids()
        # Host checkpoint includes the baseline before connect. A crash cannot
        # quietly adopt a profile subsequently created by another actor.
        if before != request['baseline']: raise ValueError('profile_baseline_changed')
        scan = self.rpc('network', {'action':'scan'})
        choices = [row for row in scan['networks'] if row['ssid'] == request['ssid'] and row['supported']]
        if not choices: raise ValueError('bench_network_unavailable')
        entry = max(choices, key=lambda row:row['signal'])
        result = self.rpc('network', {'action':'connect', 'bssid':entry['bssid'], 'password':request['password']})
        after = self.profile_ids()
        created = sorted(set(after)-set(before))
        if len(created) != 1 or set(before)-set(after): raise ValueError('ambiguous_bench_profiles')
        enabled = self.command('rocknix-settings','--command','load','--key','wifi.enabled') == '1'
        if not result.get('internet') or not enabled: raise ValueError('bench_connection_not_persistent')
        return dict(profile_ids=created, wifi_enabled=True, internet=True)

    def wifi(self):
        self.validate()
        status = self.rpc('network', {'action':'status'})
        return dict(internet=status.get('internet') is True,
                    wifi_enabled=self.command('rocknix-settings','--command','load','--key','wifi.enabled') == '1',
                    profile_ids=self.profile_ids())

    def stop(self): self.command('systemctl','stop','essway.service')
    def start(self): self.command('systemctl','start','essway.service')

    def handoff(self, owned):
        self.validate()
        if self.path('/storage/cubby/updates/pending.json').exists():
            raise ValueError('update_trial_blocks_handoff')
        state = self.path('/storage/cubby/state')
        safe_tree(state, self.path('/storage'))
        profiles = self.profile_ids()
        if set(profiles)-set(owned): raise ValueError('unowned_cubby_profile_blocks_handoff')
        for uid in owned:
            if not isinstance(uid, str) or str(uuid.UUID(uid)) != uid: raise ValueError('invalid_profile_id')
        self.stop()
        # Recheck after process shutdown; do not follow links on either pass.
        self.validate(); safe_tree(state, self.path('/storage'))
        for uid in owned:
            path = self.profiles/f'cubby-{uid}.nmconnection'
            if path.exists():
                if not regular(path): raise ValueError('unsafe_profile')
                self.command('nmcli','connection','delete','uuid',uid)
                path.unlink(missing_ok=True)
        for entry in state.iterdir():
            if entry.is_dir(): shutil.rmtree(entry)
            else: entry.unlink()
        clean = not list(state.iterdir()) and not self.profile_ids()
        if not clean: raise ValueError('handoff_not_clean')
        os.sync()
        self.start()
        return dict(clean=True, launcher_restarted=True, removed_profile_ids=owned)


def target_matches(actual, expected):
    """Validate observed identity, preserving the bound RG353V contract by default.

    RG34 expectations are enrolled by an operator over pinned recovery SSH.
    A serial or source commit alone never authorizes a different physical card.
    """
    if not isinstance(actual, dict) or not isinstance(expected, dict): return False
    if any(not isinstance(expected.get(key), str) or not expected[key]
           or actual.get(key) != expected[key] for key in ('version', 'commit', 'cid')):
        return False
    if ('release_manifest' in expected and actual.get('active_release')
            != release_identity(expected['release_manifest'])): return False
    model = expected.get('model')
    if model == 'Anbernic RG34XX-SP':
        flash = expected.get('flash', '')
        match = re.fullmatch(r'/dev/(mmcblk[0-9]+)p1', flash) if isinstance(flash, str) else None
        return bool(match and expected.get('storage') == '/dev/' + match[1] + 'p2'
            and re.fullmatch(r'[a-f0-9]{32}', expected['cid'])
            and isinstance(expected.get('serial'), str)
            and re.fullmatch(r'CB-[0-9A-F]{12}', expected['serial'])
            and all(actual.get(key) == expected[key] for key in ('model', 'serial', 'flash', 'storage'))
            and 'bound_cid' in actual and actual['bound_cid'] is None
            and actual.get('storage_type') == 'SD' and actual.get('removable') == '1')
    return (model in (None, 'Anbernic RG353V')
            and actual.get('bound_cid') == expected['cid']
            and actual.get('flash') == '/dev/mmcblk0p1'
            and actual.get('storage') == '/dev/mmcblk0p2')


def release_identity(manifest):
    return dict(version=manifest['version'], sequence=manifest['sequence'],
                manifest_sha256=hashlib.sha256(json.dumps(manifest, sort_keys=True,
                    separators=(',', ':')).encode()).hexdigest())


def readiness_value(probe, unavailable):
    """Expected startup absence is false readiness, not a native identity error.

    Permission, invalid data and service error replies are deliberately not
    swallowed. Call only for read-only probes, after target validation.
    """
    try: return probe()
    except (FileNotFoundError, ConnectionRefusedError, ConnectionResetError,
            TimeoutError, subprocess.TimeoutExpired, subprocess.CalledProcessError):
        return unavailable


def regular(path): return stat.S_ISREG(path.lstat().st_mode)


def game_selector(entry, state):
    """Only the installer's games/<id>/current -> releases/<version> link.

    Check both target components with lstat, never resolve or walk a link.
    rmtree unlinks this selector rather than traversing it during handoff.
    """
    parts = entry.relative_to(state).parts
    if (len(parts) != 3 or parts[0] != 'games' or parts[2] != 'current'
            or not re.fullmatch(r'[a-z0-9][a-z0-9.-]{0,79}', parts[1])
            or '..' in parts[1]):
        return False
    target = os.readlink(entry)
    if not re.fullmatch(r'releases/[a-z0-9][a-z0-9.-]{0,79}', target) or '..' in target:
        return False
    try:
        return all(stat.S_ISDIR(component.lstat().st_mode)
                   for component in (entry.parent/'releases', entry.parent/target))
    except FileNotFoundError:
        return False


def safe_tree(path, boundary):
    for ancestor in [path, *path.parents]:
        if ancestor == boundary.parent: break
        if ancestor.is_symlink(): raise ValueError('unsafe_state_symlink')
    if not path.is_dir(): raise ValueError('missing_state_directory')
    for entry in path.rglob('*'):
        mode = entry.lstat().st_mode
        if stat.S_ISLNK(mode) and game_selector(entry, path):
            continue
        if not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
            raise ValueError('unsafe_state_entry')


def main():
    try:
        request = json.load(sys.stdin)
        device = Device(); device.expected=request['expected']
        action=request['action']; data=request['data']
        if action == 'snapshot': result=device.snapshot()
        elif action == 'bench': result=device.bench(data)
        elif action == 'wifi': result=device.wifi()
        elif action == 'handoff': result=device.handoff(data['profile_ids'])
        elif action == 'reboot':
            device.validate(); device.command('systemctl','--no-block','reboot'); result={'reboot_requested':True}
        else: raise ValueError('invalid_action')
        print(json.dumps(result))
    except Exception:
        # Never echo request, socket errors, native command output, or credentials.
        print(json.dumps({'error':'native_commissioning_failed'})); sys.exit(1)


if __name__ == '__main__': main()
