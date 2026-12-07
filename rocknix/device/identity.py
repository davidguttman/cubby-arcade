#!/usr/bin/python3
"""Stable per-unit identity, independent of releases and customer state."""
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile


def new_identity():
    suffix = secrets.token_hex(6)
    return {'serial': 'CB-' + suffix.upper(), 'hostname': 'cubby-' + suffix}


def validate_identity(value):
    if (not isinstance(value, dict) or set(value) != {'serial', 'hostname'}
            or not isinstance(value['serial'], str)
            or not re.fullmatch(r'CB-[0-9A-F]{12}', value['serial'])
            or value['hostname'] != 'cubby-' + value['serial'][3:].lower()):
        raise ValueError('Invalid device network identity')
    return value


def ensure_identity(record):
    """Generic public images personalize on first boot; bound images are audited."""
    record = Path(record)
    if record.is_symlink() or not record.is_file():
        raise ValueError('Missing regular device provenance record')
    value = json.loads(record.read_text())
    if not isinstance(value, dict):
        raise ValueError('Invalid device provenance record')
    if 'network_identity' in value:
        return validate_identity(value['network_identity'])
    if value.get('device_cid') is not None:
        raise ValueError('Bound device lacks audited network identity')
    network = new_identity()
    value['network_identity'] = network
    fd, name = tempfile.mkstemp(prefix='.device-', dir=record.parent)
    try:
        with os.fdopen(fd, 'w') as output:
            json.dump(value, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.replace(name, record)
        directory = os.open(record.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return network


def atomic(path, value, mode=0o644):
    path = Path(path)
    fd, name = tempfile.mkstemp(prefix='.identity-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as output:
            json.dump(value, output, sort_keys=True)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def stored_identity(base):
    """This unit's identity wherever it was written, or None.

    An image that carries one keeps it in its audited provenance record. A unit
    installed before identities existed keeps the one it made for itself beside
    the releases, in `identity/device.json`."""
    base = Path(base)
    try:
        record = json.loads((base/'image-provenance/device.json').read_text())
    except (OSError, ValueError):
        record = None
    # An identity the image carries is the only one, even when it is wrong: a bad
    # audited record is an error to surface, never something to paper over locally.
    if isinstance(record, dict) and 'network_identity' in record:
        return validate_identity(record['network_identity'])
    try:
        return validate_identity(json.loads((base/'identity/device.json').read_text()))
    except OSError:
        return None


def ensure_unit_identity(base=Path('/storage/cubby')):
    """Every running Cubby has an identity. One that predates them makes its own,
    once, outside every release and outside customer state, so updates and a clean
    handoff keep it. The audited image record is never written here."""
    base = Path(base)
    found = stored_identity(base)
    if found:
        return found
    directory = base/'identity'
    if directory.is_symlink() or (directory/'device.json').is_symlink():
        raise ValueError('Identity path must not be a symlink')
    directory.mkdir(mode=0o755, exist_ok=True)
    atomic(directory/'device.json', new_identity())
    return stored_identity(base)


def publish(identity, state):
    """A copy the sandboxed launcher can read (it sees state, never the record).
    Rewritten on every start, so a handoff that clears state loses nothing."""
    atomic(Path(state)/'device-identity.json', {'serial': identity['serial'], 'hostname': identity['hostname']})


def apply_hostname(hostname, run=subprocess.run, current=socket.gethostname):
    """Name a unit the boot service never named. ROCKNIX's own setting makes it
    stick across boots; the kernel name and Avahi make it true now. True when changed."""
    if not re.fullmatch(r'cubby-[0-9a-f]{12}', hostname):
        raise ValueError('Invalid device hostname')
    if current() == hostname:
        return False
    run(['/bin/sh', '-c', '. /etc/profile.d/001-functions && set_setting system.hostname "$1"', 'sh', hostname],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15)
    run(['/usr/bin/hostname', hostname], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    try:  # Avahi follows at the next boot when it cannot be told now.
        run(['/usr/bin/avahi-set-host-name', hostname], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return True


def start(state, base=Path('/storage/cubby'), run=subprocess.run, current=socket.gethostname):
    """Called by the native network helper as Cubby starts. Each step stands alone:
    a unit that cannot be renamed still has, and shows, its serial."""
    identity = ensure_unit_identity(base)
    for step in (lambda: publish(identity, state), lambda: apply_hostname(identity['hostname'], run, current)):
        try:
            step()
        except Exception as error:
            print('Cubby identity step skipped:', error, file=sys.stderr)
    return identity


if __name__ == '__main__':
    print(ensure_identity('/storage/cubby/image-provenance/device.json')['hostname'])
