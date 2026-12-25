"""Native ROCKNIX BlueZ transport. One caller serializes radio operations."""
import json
import re
import subprocess

ADDRESS = re.compile(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')
SINK = '0000110b-0000-1000-8000-00805f9b34fb'


class RadioError(OSError):
    pass


def _run(program, *args, timeout=4):
    try:
        result = subprocess.run(['/usr/bin/' + program, *args], check=True, timeout=timeout,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
    except (OSError, subprocess.SubprocessError):
        raise RadioError('Bluetooth command failed') from None
    if len(result.stdout) > 1024 * 1024:
        raise RadioError('Too many Bluetooth devices')
    return result.stdout.decode('utf-8', errors='replace')


def _address(value):
    # bluetoothctl remove also accepts "*" (remove every device).
    if not isinstance(value, str) or not ADDRESS.fullmatch(value):
        raise RadioError('Invalid Bluetooth address')
    return value


def _inventory():
    # Do not parse untrusted remote aliases out of human-readable "info" text.
    raw = _run('busctl', '--system', '--auto-start=no', '--json=short', 'call',
               'org.bluez', '/', 'org.freedesktop.DBus.ObjectManager', 'GetManagedObjects')
    try:
        objects, = json.loads(raw)['data']
        adapters, devices = [], {}
        for path, interfaces in objects.items():
            if 'org.bluez.Adapter1' in interfaces:
                adapter = {k: v['data'] for k, v in interfaces['org.bluez.Adapter1'].items()}
                adapters.append({**adapter, 'path': path})
            if 'org.bluez.Device1' in interfaces:
                dev = {k: v['data'] for k, v in interfaces['org.bluez.Device1'].items()}
                devices[_address(dev['Address'])] = dev
        # Both models have a single radio; do not guess which USB adapter to use.
        adapter, = adapters
        return adapter, devices
    except (ValueError, KeyError, TypeError, AttributeError):
        raise RadioError('Bluetooth adapter unavailable') from None


def _candidate(device):
    # Before pairing, the BR/EDR inquiry may carry only the Class of Device.
    # Headset, hands-free, loudspeaker, headphones. Reject computers, phones
    # and peripherals even if the host advertises audio services.
    kind = device.get('Class', 0) & 0x1ffc
    icon = device.get('Icon', '')
    if kind >> 8 in (1, 2, 5) or icon in ('phone', 'computer') or icon.startswith('input-'):
        return False
    return (SINK in device.get('UUIDs', ()) or kind in (0x404, 0x408, 0x414, 0x418)
            or icon in ('audio-headset', 'audio-headphones', 'audio-speakers'))


def _name(device):
    label = device.get('Alias') or device.get('Name') or device['Address']
    return ' '.join(label.split())[:64] or device['Address']


def _backup():
    # bluetooth.service restores this backup before bluetoothd starts. The
    # ROCKNIX wrapper exits zero even if its tar command failed.
    if 'Bluetooth configuration backed up to ' not in _run('rocknix-bluetooth', 'save'):
        raise RadioError('Could not save Bluetooth configuration')


class Radio:
    def enable(self):
        # Avoid rocknix-bluetooth enable: that also changes the stock controller
        # preferences and starts a global agent that approves incoming requests.
        try:
            adapter, _ = _inventory()
        except RadioError:
            _run('systemctl', 'start', 'bluetooth.service', timeout=8)
            adapter, _ = _inventory()
        if not adapter.get('Powered'):
            _run('bluetoothctl', 'power', 'on')
        if adapter.get('Discoverable'):
            _run('bluetoothctl', 'discoverable', 'off')
        if adapter.get('Pairable'):
            _run('bluetoothctl', 'pairable', 'off')

    def scan(self):
        # --timeout keeps this client's discovery session alive and can exit 0
        # even on a discovery error. Ignore the initial dump of cached objects.
        output = _run('bluetoothctl', '--timeout', '10', 'scan', 'bredr', timeout=14)
        _, started, events = output.partition('Discovery started\n')
        if not started:
            raise RadioError('Bluetooth discovery failed')
        seen = set(re.findall(r'\] Device (' + ADDRESS.pattern + r') ', events))
        _, devices = _inventory()
        return {a: _name(d) for a, d in devices.items()
                if a in seen and not d.get('Paired') and _candidate(d)}

    def paired(self):
        _, devices = _inventory()
        return {a: _name(d) for a, d in devices.items()
                if d.get('Paired') and SINK in d.get('UUIDs', ())}

    def connected(self, address):
        _address(address)
        _, devices = _inventory()
        return devices.get(address, {}).get('Connected') is True

    def pair(self, address):
        _address(address)
        adapter, devices = _inventory()
        device = devices.get(address)
        if not device or device.get('Paired') or not _candidate(device):
            raise RadioError('No unpaired headphones')
        # BlueZ 5.83 uses NoInputNoOutput for an outbound Pair without an
        # agent. Linux needs bondable mode for a persistent BR/EDR key.
        # Close the window on timeout; also have BlueZ close it if this
        # release exits mid-pair (the firmware's default is forever).
        limit = ('busctl', '--system', 'set-property', 'org.bluez', adapter['path'],
                 'org.bluez.Adapter1', 'PairableTimeout', 'u')
        _run(*limit, '30')
        try:
            try:
                _run('bluetoothctl', 'pairable', 'on')
                _run('bluetoothctl', 'pair', address, timeout=20)
            finally:
                _run('bluetoothctl', 'pairable', 'off')
                _run(*limit, str(adapter.get('PairableTimeout', 0)))
            _, devices = _inventory()
            device = devices.get(address, {})
            if not device.get('Bonded') or SINK not in device.get('UUIDs', ()):
                raise RadioError('Headphones do not support stereo audio')
            _run('bluetoothctl', 'trust', address)
            _backup()
        except RadioError:
            # A timeout can land between bonding and service resolution.
            # Do not strand a bond that Cubby does not yet know about.
            if device.get('Paired') or _inventory()[1].get(address, {}).get('Paired'):
                self.forget(address)
            raise

    def connect(self, address):
        # An ACL or control connection alone doesn't produce a playback sink.
        _run('bluetoothctl', 'connect', _address(address), SINK, timeout=12)

    def disconnect(self, address):
        _run('bluetoothctl', 'disconnect', _address(address), timeout=8)

    def forget(self, address):
        _address(address)
        try:
            _run('bluetoothctl', 'remove', address)
        except RadioError:
            # Retrying a partially completed forget: the bond is already gone.
            if address in _inventory()[1]:
                raise
        _backup()
