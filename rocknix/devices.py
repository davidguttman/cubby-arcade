#!/usr/bin/env python3
"""Find the Cubbies plugged into this computer and reach each one by name.

Every unit takes the same IPv4 address on its USB link, so with two plugged in an
address alone reaches whichever link the computer prefers. A unit is the cable it
is on: this tool reads each link's USB serial, talks to the unit over that link's
own IPv6 link-local address, and checks that the unit on the far end reports the
same serial before it believes anything else it says.

    python -m rocknix.devices                    list what is plugged in
    python -m rocknix.devices --json             the same, for other tools
    python -m rocknix.devices ssh lex            a shell on that unit
    python -m rocknix.devices ssh lex -- uptime  one command on that unit

A unit is named by its Cubby name, its serial, its USB serial, its link, or one
of its players; any unambiguous start of one of those will do. Linux only.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

GADGET = ('1d6b', '0104')  # Linux USB gadget, as stock ROCKNIX registers it
# Doors in the order worth trying: recovery (independent of the running session),
# the stock shell, then management (which stops whenever the session does).
PORTS = (2223, 22, 2222)
CONFIG = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'cubby'
LINK_LOCAL = re.compile(r'^(fe80:[0-9a-f:]+)\s.*lladdr\s+\S+\s+(?!FAILED|INCOMPLETE)\S+', re.I)

# Runs on the unit, read only. Prints one JSON object.
PROBE = r'''
import glob, json, os, re, sqlite3
out = {}
def read(path):
    try:
        with open(path) as f: return f.read().strip()
    except OSError: return None
serials = [read(p) for p in glob.glob('/sys/kernel/config/usb_gadget/*/strings/0x409/serialnumber')]
out['usb_serial'] = next((s for s in serials if s), None)
out['hostname'] = read('/proc/sys/kernel/hostname')
base = '/storage/cubby'
try: out['version'] = json.loads(read(base + '/current/app/runtime/version.json'))['version']
except Exception:
    found = re.search(r'/download/v([0-9.]+)/', read(base + '/current/release.json') or '')
    out['version'] = found.group(1) if found else None
identity = None
for path, key in ((base + '/image-provenance/device.json', 'network_identity'), (base + '/identity/device.json', None)):
    try:
        value = json.loads(read(path)); value = value[key] if key else value
        if isinstance(value, dict) and isinstance(value.get('serial'), str): identity = value; break
    except Exception: pass
out['serial'] = identity and identity['serial']
try: out['name'] = json.loads(read(base + '/state/device-name.json'))['name']
except Exception: out['name'] = None
players = None
try:
    store = glob.glob(base + '/state/profile/wpe/storage/*/*/LocalStorage/localstorage.sqlite3')[0]
    db = sqlite3.connect('file:' + store + '?mode=ro', uri=True, timeout=2)
    row = db.execute("select value from ItemTable where key='cubby:profiles:v1'").fetchone(); db.close()
    if row:
        value = row[0].decode('utf-16-le') if isinstance(row[0], bytes) else row[0]
        players = [p.get('name') or str(p.get('avatar', '')).capitalize() for p in json.loads(value)['profiles']]
    else: players = ['Cubby']
except Exception: pass
out['players'] = players
print(json.dumps(out))
'''


def usb_links(sysfs=Path('/sys')):
    """Network links whose far end is a Cubby's USB gadget: [{link, usb_serial}]."""
    links = []
    for net in sorted((Path(sysfs) / 'class/net').glob('*')):
        try:
            usb = (net / 'device').resolve().parent
            ids = tuple((usb / name).read_text().strip().lower() for name in ('idVendor', 'idProduct'))
            if ids != GADGET:
                continue
            links.append({'link': net.name, 'usb_serial': (usb / 'serial').read_text().strip()})
        except OSError:
            continue
    return links


def peer_address(link, run=subprocess.run):
    """The unit's link-local address on this link, or None when nothing answers."""
    for attempt in range(2):
        try:
            result = run(['ip', '-6', 'neigh', 'show', 'dev', link], capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return None
        for line in result.stdout.splitlines():
            found = LINK_LOCAL.match(line.strip())
            if found:
                return found.group(1)
        if attempt == 0:  # Nothing known yet: ask every node on the link to speak up.
            try:
                run(['ping', '-6', '-c', '2', '-w', '2', 'ff02::1%' + link], capture_output=True, text=True, timeout=6)
            except (OSError, subprocess.TimeoutExpired):
                return None
    return None


def keys(identity):
    """One key or several. ssh offers each in turn, so nobody has to remember which
    unit was set up with which."""
    if not identity:
        return []
    return list(identity) if isinstance(identity, (list, tuple)) else [identity]


def ssh_command(unit, port, identity, remote=()):
    """One unit, one door. Host keys are pinned per unit and door, never per address:
    every unit answers at the same address."""
    CONFIG.mkdir(mode=0o700, parents=True, exist_ok=True)
    command = ['ssh', '-p', str(port), '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=accept-new',
               '-o', 'UserKnownHostsFile=' + str(CONFIG / 'known_hosts'),
               '-o', 'HostKeyAlias=cubby-%s-%d' % (unit['usb_serial'], port), '-o', 'ConnectTimeout=6', '-o', 'LogLevel=ERROR']
    for key in keys(identity):
        command += ['-i', str(key)]
    return command + ['root@%s%%%s' % (unit['address'], unit['link']), *remote]


def probe(unit, identity, run=subprocess.run, ports=PORTS):
    """Fill in what the unit says about itself. A unit that reports another USB serial
    than its link is not the unit we meant to reach, and nothing it says is kept."""
    unit.update(port=None, doors=[], reached=False)
    for port in ports:
        command = ssh_command(unit, port, identity, ['python3 -I -'])
        command.insert(1, '-oBatchMode=yes')
        try:
            result = run(command, input=PROBE, capture_output=True, text=True, timeout=25)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode:
            continue
        try:
            said = json.loads(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            continue
        if not isinstance(said, dict) or said.get('usb_serial') != unit['usb_serial']:
            unit['error'] = 'another unit answered on this link'
            continue
        unit['doors'].append(port)
        if not unit['reached']:
            unit.update({key: said.get(key) for key in ('version', 'serial', 'name', 'players', 'hostname')}, port=port, reached=True)
    return unit


def discover(identity=None, sysfs=Path('/sys'), run=subprocess.run, ports=PORTS):
    units = []
    for unit in usb_links(sysfs):
        unit['address'] = peer_address(unit['link'], run)
        if unit['address']:
            probe(unit, identity, run, ports)
        else:
            unit.update(port=None, doors=[], reached=False, error='nothing answers on this link')
        units.append(unit)
    return units


def label(unit):
    """What a person calls this unit: its Cubby name, else whose it looks like, else a serial."""
    if unit.get('name'):
        return unit['name']
    players = unit.get('players') or []
    if players and players != ['Cubby']:
        return players[0] + "'s (unnamed)"
    return unit.get('serial') or unit['usb_serial'][:8]


def resolve(units, who=None):
    """The one unit `who` means. No name is fine when only one is plugged in."""
    if not units:
        raise LookupError('No Cubby is plugged in.')
    if who is None:
        if len(units) == 1:
            return units[0]
        raise LookupError('Several Cubbies are plugged in; say which: ' + ', '.join(label(u) for u in units))
    want = who.strip().lower()

    # What a unit answers to, strongest first: what it is, then whose it is (its first
    # player), then anyone who plays on it. Siblings often play on each other's.
    def tiers(unit):
        players = [p for p in (unit.get('players') or []) if p and p != 'Cubby']
        return ([unit.get('name'), unit.get('serial'), unit.get('hostname'), unit['usb_serial'], unit['link']], players[:1], players[1:])
    for tier in range(3):
        for exact in (True, False):
            found = [unit for unit in units if any(
                (key.lower() == want if exact else key.lower().startswith(want)) for key in tiers(unit)[tier] if key)]
            if len(found) == 1:
                return found[0]
            if len(found) > 1:
                raise LookupError('"%s" fits more than one: %s' % (who, ', '.join(label(u) for u in found)))
    raise LookupError('No plugged-in Cubby is called "%s". Plugged in: %s' % (who, ', '.join(label(u) for u in units)))


def table(units):
    rows = [('NAME', 'SERIAL', 'VERSION', 'PLAYERS', 'LINK', 'DOORS')]
    for unit in units:
        if unit.get('reached'):
            rows.append((label(unit), unit.get('serial') or 'usb ' + unit['usb_serial'][:8], unit.get('version') or '?',
                         ', '.join(unit.get('players') or []) or '?', unit['link'], ' '.join(str(p) for p in unit['doors'])))
        else:
            rows.append(('(no answer)', 'usb ' + unit['usb_serial'][:8], '-', '-', unit['link'], unit.get('error') or 'no door opened with this key'))
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return '\n'.join('  '.join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows)


def default_identity():
    """The private keys that open these units. CUBBY_IDENTITY alone when it is set;
    otherwise ~/.config/cubby/identity and every key in ~/.config/cubby/keys/, so a unit
    set up with another key is still reached. sshd stops listening after a few refused
    keys: keep the folder to the handful in use."""
    named = os.environ.get('CUBBY_IDENTITY')
    if named and Path(named).is_file():
        return [Path(named)]
    found, seen = [], set()
    ring = CONFIG / 'keys'
    for candidate in [CONFIG / 'identity'] + (sorted(ring.iterdir()) if ring.is_dir() else []):
        if candidate.is_file() and candidate.suffix != '.pub' and candidate.resolve() not in seen:
            seen.add(candidate.resolve())
            found.append(candidate)
    return found or None


FEED = 'https://github.com/davidguttman/cubby-arcade/releases/download/cubby-device-stable/'
BENCH = '/storage/cubby/bench/usb-update'

# Runs on the unit. Only the transport is replaced: the unit's own installed updater checks the
# signature, sizes and hashes exactly as it does for a download. It stages; it activates nothing.
STAGE = r"""
import importlib.util, json, sys
from pathlib import Path
src = Path('%s'); files = {name: (src / name).read_bytes() for name in ('update.json', 'update.json.sig', 'platform.zip')}
path = Path('/storage/cubby/updater/coordinator.baseline.py')
if not path.is_file(): path = Path('/storage/cubby/updater/coordinator.py')
spec = importlib.util.spec_from_file_location('cubby_coordinator_usb', path); u = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True; spec.loader.exec_module(u)
def fetch(url, maximum, exact=None):
    data = files.get(url.rsplit('/', 1)[1])
    if data is None: raise OSError('not brought over the cable')
    if len(data) > maximum or (exact is not None and len(data) != exact): raise ValueError('Download has invalid size')
    return data
def refuse(*_, **__): raise OSError('no network in a cable update')
u.fetch, u.open_url = fetch, refuse
m = u.Manager('/storage/cubby')
said = m.check()
if said.get('phase') == 'available': said = m.stage()
print(json.dumps({'phase': said.get('phase'), 'version': said.get('version'), 'installed': said.get('installed')}))
""" % BENCH

ASK = r"""
import json, socket, sys
c = socket.socket(socket.AF_UNIX); c.settimeout(120); c.connect('/run/cubby-updater/socket')
c.sendall(json.dumps({'action': sys.argv[1]}).encode() + b'\n'); r = json.loads(c.makefile('rb').readline())
print(json.dumps({k: r.get(k) for k in ('phase', 'version', 'installed', 'error', 'restarting')}))
"""


def download(url, limit, opener=urllib.request.urlopen):
    if not url.startswith('https://'):
        raise ValueError('Update files come over HTTPS only')
    with opener(url, timeout=60) as reply:
        data = reply.read(limit + 1)
    if len(data) > limit:
        raise ValueError('Update file is too large')
    return data


def fetch_update(opener=urllib.request.urlopen):
    """The current signed update, checked here against its own manifest before anything is copied.
    The unit checks the signature; this computer only makes sure it carries what the manifest names."""
    raw = download(FEED + 'update.json', 1024 ** 2, opener)
    signature = download(FEED + 'update.json.sig', 64, opener)
    manifest = json.loads(raw)
    archive, runtime = manifest['archive'], manifest.get('runtime') or {}
    if runtime.get('url'):
        raise ValueError('This update carries a new runtime, which the cable update does not bring yet')
    data = download(archive['url'], 64 * 1024 ** 2, opener)
    if len(data) != archive['size'] or hashlib.sha256(data).hexdigest() != archive['sha256']:
        raise ValueError('The update archive is not the one its manifest names')
    return manifest['version'], {'update.json': raw, 'update.json.sig': signature, 'platform.zip': data}


def update(unit, identity, files, version, run=subprocess.run, out=print, sleep=time.sleep, find=None):
    """Bring one plugged-in unit to the current release over its cable, with no Wi-Fi."""
    def on(remote, **options):
        return run(ssh_command(unit, unit['port'], identity, remote), capture_output=True, **options)
    def said(result):
        try:
            return json.loads(result.stdout.decode().strip().splitlines()[-1])
        except (ValueError, IndexError, AttributeError):
            return {}
    name = label(unit)
    if unit.get('version') == version:
        out('%s is already on %s.' % (name, version))
        return True
    on(['mkdir -p %s' % BENCH])
    for file, data in files.items():
        if on(['cat > %s/%s' % (BENCH, file)], input=data).returncode:
            out('%s: could not copy %s.' % (name, file))
            return False
    staged = said(on(['python3 -I -'], input=STAGE.encode(), timeout=600))
    if staged.get('phase') != 'staged':
        on(['rm -rf %s' % BENCH])
        out('%s: its updater did not accept the update (%s).' % (name, staged.get('phase') or 'no answer'))
        return False
    # The running updater learns of a staged update when it starts, so restart the unit, then apply.
    on(['sync; (sleep 2; systemctl reboot) >/dev/null 2>&1 </dev/null &'])
    out('%s: %s is staged; restarting to install it…' % (name, version))
    def reached():
        for _ in range(40):
            sleep(6)
            again = next((each for each in (find() if find else []) if each.get('usb_serial') == unit['usb_serial'] and each.get('reached')), None)
            if again:
                unit.update(again)
                return True
        return False
    if not reached():
        out('%s did not come back after restarting.' % name)
        return False
    sleep(15)
    on(['python3 -I - apply'], input=ASK.encode(), timeout=180)
    for _ in range(40):
        sleep(8)
        try:
            now = said(on(['python3 -I - status'], input=ASK.encode(), timeout=60))
        except (OSError, subprocess.TimeoutExpired):
            continue
        if now.get('installed') == version and now.get('phase') == 'idle':
            on(['rm -rf /storage/cubby/bench'])
            out('%s is on %s.' % (name, version))
            return True
    out('%s did not settle on %s; check its updates page.' % (name, version))
    return False


def main(argv=None, run=subprocess.run, out=print, sysfs=Path('/sys')):
    parser = argparse.ArgumentParser(prog='python -m rocknix.devices', description='Find and reach the Cubbies plugged into this computer.')
    parser.add_argument('--identity', type=Path, help='private key (default: $CUBBY_IDENTITY, or ~/.config/cubby/identity and every key in ~/.config/cubby/keys/)')
    parser.add_argument('--json', action='store_true', help='print what was found as JSON')
    sub = parser.add_subparsers(dest='action')
    sub.add_parser('list', help='what is plugged in (the default)')
    shell = sub.add_parser('ssh', help='a shell, or one command, on a unit')
    shell.add_argument('who', nargs='?', help='name, serial, link or player; optional when one unit is plugged in')
    shell.add_argument('command', nargs=argparse.REMAINDER, help='after --, a command to run there')
    updating = sub.add_parser('update', help='bring a unit to the current release over its cable, with no Wi-Fi')
    updating.add_argument('who', nargs='?', help='name, serial, link or player; optional when one unit is plugged in')
    updating.add_argument('--all', action='store_true', help='every plugged-in unit')
    args = parser.parse_args(argv)
    identity = args.identity or default_identity()
    units = discover(identity, sysfs, run)
    if args.action == 'ssh':
        try:
            unit = resolve(units, args.who)
        except LookupError as error:
            print(error, file=sys.stderr)
            return 2
        if not unit.get('reached'):
            print('%s is plugged in but did not let this key in.' % label(unit), file=sys.stderr)
            return 1
        remote = args.command[1:] if args.command[:1] == ['--'] else args.command
        return run(ssh_command(unit, unit['port'], identity, remote)).returncode
    if args.action == 'update':
        try:
            chosen = [unit for unit in units if unit.get('reached')] if args.all else [resolve(units, args.who)]
        except LookupError as error:
            print(error, file=sys.stderr)
            return 2
        if not chosen or not all(unit.get('reached') for unit in chosen):
            print('No plugged-in Cubby let this key in.', file=sys.stderr)
            return 1
        try:
            version, files = fetch_update()
        except (OSError, ValueError, KeyError) as error:
            print('The update could not be fetched: %s' % error, file=sys.stderr)
            return 1
        done = [update(unit, identity, files, version, run, out, find=lambda: discover(identity, sysfs, run)) for unit in chosen]
        return 0 if all(done) else 1
    out(json.dumps(units, indent=1) if args.json else table(units) if units else 'No Cubby is plugged in.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
