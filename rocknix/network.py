"""Narrow host Wi-Fi bridge for pinned ROCKNIX NetworkManager+iwd.

Only this stdlib helper runs outside the WPE chroot. No shell, arbitrary paths,
URLs or NM properties may be supplied by its client. Its UNIX socket directory
is root-only and is bind-mounted into the chroot. Explicitly provisioned devices
may separately start key-only native management; consumer images do not.
"""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time


class _LazyModule:
    def __init__(self, name, sub=()):
        object.__setattr__(self, '_name', name)
        object.__setattr__(self, '_sub', sub)

    def _load(self):
        mod = __import__(self._name)
        for s in self._sub:
            __import__(f'{self._name}.{s}')
        globals()[self._name] = mod
        return mod

    def __getattr__(self, attr):
        return getattr(self._load(), attr)

    def __setattr__(self, attr, val):
        setattr(self._load(), attr, val)

    def __delattr__(self, attr):
        delattr(self._load(), attr)


argparse = _LazyModule('argparse')
html = _LazyModule('html')
http = _LazyModule('http', ('server',))
ipaddress = _LazyModule('ipaddress')
shutil = _LazyModule('shutil')
tempfile = _LazyModule('tempfile')
urllib = _LazyModule('urllib', ('parse', 'request'))
uuid = _LazyModule('uuid')


def _build_setup_http():
    class SetupServer(http.server.ThreadingHTTPServer):
        daemon_threads = True
        allow_reuse_address = True
        setup = None

    class SetupHandler(http.server.BaseHTTPRequestHandler):
        """The one page on the setup network. Whatever address a phone asks for, it gets this."""
        timeout = 10

        def reply(self, body):
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            self.reply(self.server.setup.page())

        def do_POST(self):
            try:
                size = int(self.headers.get('Content-Length') or 0)
                if not 0 < size <= 2048:
                    raise ValueError
                fields = urllib.parse.parse_qs(self.rfile.read(size).decode('utf-8'), keep_blank_values=True, max_num_fields=4)
                accepted = self.server.setup.chosen(fields.get('ssid', [''])[0], fields.get('password', [''])[0])
            except (ValueError, UnicodeError):
                accepted = False
            self.reply(self.server.setup.joining_page() if accepted else self.server.setup.page())

        def log_message(self, *_):
            pass  # Nothing a phone sends is written down.

    globals()['SetupServer'] = SetupServer
    globals()['SetupHandler'] = SetupHandler
    return SetupServer, SetupHandler


def _build_no_redirect():
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise NetworkError('unavailable')

    globals()['NoRedirect'] = NoRedirect
    return NoRedirect


def __getattr__(name):
    if name in ('SetupServer', 'SetupHandler'):
        _build_setup_http()
        return globals()[name]
    if name == 'NoRedirect':
        return _build_no_redirect()
    raise AttributeError(name)

CATALOG = 'https://play.cubbyarcade.com/catalog'
SOCKET = '/run/cubby-network/socket'
BSSID = re.compile(r'(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}')
ERRORS = {'invalid_request', 'connection_failed', 'busy', 'unavailable', 'unsupported_network'}
POWER_MODES = {'poweroff', 'reboot'}
BOOT_SCREEN_BUNDLE = 'runtime/native/rg353v/boot-screen'
BOOT_SCREEN_UNIT = 'cubby-boot-screen.service'
# Wi-Fi from a phone: the Cubby hosts this network for as long as setup takes.
SETUP_PROFILE, SETUP_ADDRESS = 'cubby-phone-setup', '10.42.0.1'


def setup_ssid(hostname=None):
    """This Cubby's own setup network: `Cubby-` and the last four characters of its serial,
    which is also the end of its network name. Two new Cubbies in one house never share one."""
    found = re.fullmatch(r'cubby-[0-9a-f]{8}([0-9a-f]{4})', hostname if hostname is not None else socket.gethostname())
    return 'Cubby-' + found.group(1).upper() if found else 'Cubby-Setup'


class NetworkError(Exception):
    pass


def split_nmcli(line):
    fields, text, escaped = [], '', False
    for char in line:
        if escaped:
            text += char
            escaped = False
        elif char == '\\':
            escaped = True
        elif char == ':':
            fields.append(text)
            text = ''
        else:
            text += char
    fields.append(text)
    return fields


def parse_scan(output):
    result, seen = [], set()
    for line in output.splitlines():
        row = split_nmcli(line)
        if len(row) != 5:
            continue
        active, ssid, bssid, strength, security = row
        if not ssid or len(ssid.encode('utf-8')) > 32 or not BSSID.fullmatch(bssid):
            continue
        if any(ord(char) < 32 for char in ssid) or bssid in seen:
            continue
        seen.add(bssid)
        result.append({'ssid': ssid, 'bssid': bssid, 'signal': int(strength) if strength.isdigit() else 0,
                       'security': security, 'connected': active == '*',
                       'supported': ('802.1X' not in security and 'WEP' not in security
                                     and (security in ('', '--') or 'WPA' in security))})
    return sorted(result, key=lambda row: (not row['connected'], -row['signal']))


def proc_local_addresses_only(proc=Path('/proc/net')):
    """Chroot-safe local-only check via /proc/net when iproute2 is absent."""
    try:
        proc = Path(proc)
        trie = (proc / 'fib_trie').read_text()
        marker = '\nLocal:\n'
        idx = trie.find(marker)
        if idx >= 0:
            local_section = trie[idx + len(marker):]
        elif trie.startswith('Local:\n'):
            local_section = trie[len('Local:\n'):]
        else:
            return False
        loopback = False
        for raw_line in local_section.splitlines():
            line = raw_line.strip()
            if not line:
                continue
            if not line.startswith(('+-- ', '|-- ', '/')):
                break
            if line.startswith('|-- '):
                addr = ipaddress.IPv4Address(line[4:].strip())
                if addr.is_loopback:
                    loopback = True
                elif not addr.is_link_local:
                    return False
        inet6 = proc / 'if_inet6'
        if inet6.is_file():
            for line in inet6.read_text().splitlines():
                fields = line.split()
                if len(fields) < 6 or len(fields[0]) != 32:
                    return False
                addr6 = ipaddress.IPv6Address(bytes.fromhex(fields[0]))
                if addr6.is_loopback:
                    loopback = True
                elif not addr6.is_link_local:
                    return False
        return loopback
    except (OSError, ValueError):
        return False


def local_addresses_only(*, proc_fallback=False):
    """Avoid a resolver timeout when even a source address is absent.

    The SP can have a connected USB cable and only link-local addresses.
    Never infer internet access from an address, or cache a negative result.
    Unfamiliar output or an unavailable utility falls back to the HTTPS probe.
    """
    if proc_fallback and not Path('/usr/sbin/ip').is_file():
        return proc_local_addresses_only()
    try:
        lines = subprocess.check_output(['/usr/sbin/ip', '-o', 'address', 'show'],
                                        stderr=subprocess.DEVNULL, text=True, timeout=1)
        loopback = False
        for line in lines.splitlines():
            fields = line.split()
            if len(fields) < 4 or fields[2] not in ('inet', 'inet6'):
                return False
            addr = ipaddress.ip_interface(fields[3]).ip
            if addr.is_loopback:
                loopback = True
            elif not addr.is_link_local:
                return False
        return loopback
    except FileNotFoundError:
        return proc_local_addresses_only() if proc_fallback else False
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def internet_available():
    """Check the real catalog over certificate-validated HTTPS, not NM's state.

    Redirects, HTML captive portals and malformed/oversized JSON are not online.
    No caller-supplied probe URL, proxy override or TLS bypass is accepted.
    """
    if local_addresses_only():
        return False
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _build_no_redirect()())
        with opener.open(CATALOG, timeout=8) as response:
            content = response.read(1024 * 1024 + 1)
            if response.status != 200 or len(content) > 1024 * 1024:
                return False
            entries = json.loads(content)
            return (isinstance(entries, list) and bool(entries) and len(entries) <= 1000
                    and all(isinstance(entry, dict) and isinstance(entry.get('id'), str)
                            and isinstance(entry.get('manifest_url'), str)
                            and entry['manifest_url'].startswith('https://') for entry in entries))
    except (OSError, ValueError, NetworkError):
        return False


def escape_keyfile(value):
    # GLib KeyFile escapes; SSID itself uses the unambiguous byte-array syntax.
    return value.replace('\\', '\\\\').replace(' ', '\\s')


def persist_wifi_enabled(os_release=Path('/etc/os-release')):
    """Match stock late autostart's radio flag after an adult connects.

    The native pinned image identifies itself with OS_NAME, not freedesktop ID.
    Desktop fixtures must never invoke ROCKNIX's settings writer. Only the
    non-secret enabled flag belongs here; NM continues to own credentials.
    """
    try:
        native = any(line in {'OS_NAME="ROCKNIX"', "OS_NAME='ROCKNIX'", 'OS_NAME=ROCKNIX'}
                     for line in os_release.read_text().splitlines())
        if not native:
            return
        result = subprocess.run(['/usr/bin/rocknix-settings', '--command', 'write',
                                 '--key', 'wifi.enabled', '--value', '1'],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, timeout=10, check=False,
                                env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
        if result.returncode:
            raise NetworkError('unavailable')
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise NetworkError('unavailable') from None


class NetworkManager:
    simulation = False

    def __init__(self, profiles=Path('/storage/.config/NetworkManager/system-connections'), setup=Path('/run/cubby-network/setup')):
        self.profiles, self.setup, self.dhcp = Path(profiles), Path(setup), None

    def command(self, *arguments, timeout=20):
        try:
            result = subprocess.run(['/usr/bin/nmcli', '--colors', 'no', *arguments],
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=timeout, check=False,
                                    env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
            if result.returncode or len(result.stdout) > 256 * 1024:
                raise NetworkError('connection_failed')
            return result.stdout.decode('utf-8', errors='replace')
        except (OSError, subprocess.TimeoutExpired):
            raise NetworkError('unavailable') from None

    def interface(self):
        output = self.command('-t', '-f', 'DEVICE,TYPE', 'device', 'status')
        for line in output.splitlines():
            row = split_nmcli(line)
            if len(row) == 2 and row[1] == 'wifi' and re.fullmatch(r'[a-zA-Z0-9_-]{1,32}', row[0]):
                return row[0]
        raise NetworkError('unavailable')

    def ready(self, sleep=time.sleep, tries=15):
        """Turn the radio on and wait until the Wi-Fi device can be used. A Cubby that has never been
        on Wi-Fi starts with its radio off, and for a few seconds after it is switched on the device
        can neither look for networks nor host one. Returns the device's name."""
        self.command('radio', 'wifi', 'on')
        for attempt in range(tries):
            for line in self.command('-t', '-f', 'DEVICE,TYPE,STATE', 'device', 'status').splitlines():
                row = split_nmcli(line)
                if len(row) == 3 and row[1] == 'wifi' and re.fullmatch(r'[a-zA-Z0-9_-]{1,32}', row[0]) \
                        and row[2] not in ('unavailable', 'unmanaged'):
                    return row[0]
            if attempt < tries - 1:
                sleep(1)
        raise NetworkError('unavailable')

    def scan(self):
        interface = self.interface()
        self.command('radio', 'wifi', 'on')
        # Rescan on the selected Wi-Fi interface only; never touch Ethernet/USB.
        return parse_scan(self.command('-t', '--escape', 'yes', '-f',
                         'IN-USE,SSID,BSSID,SIGNAL,SECURITY', 'device', 'wifi', 'list',
                         'ifname', interface, '--rescan', 'yes', timeout=25))

    def status(self):
        return {'internet': internet_available(), 'simulation': False}

    def connect(self, bssid, password):
        if (not isinstance(bssid, str) or not BSSID.fullmatch(bssid)
                or not isinstance(password, str) or len(password) > 64
                or any(ord(char) < 32 or ord(char) > 126 for char in password)):
            raise NetworkError('invalid_request')
        entry = next((row for row in self.scan() if row['bssid'].lower() == bssid.lower()), None)
        if entry is None:
            raise NetworkError('invalid_request')
        if not entry['supported']:
            raise NetworkError('unsupported_network')
        secured = entry['security'] not in ('', '--')
        sae = 'WPA3' in entry['security'] and 'WPA2' not in entry['security']
        if secured and not (8 <= len(password) <= 63 or (not sae and re.fullmatch('[0-9a-fA-F]{64}', password))):
            raise NetworkError('invalid_request')
        if not secured and password:
            raise NetworkError('invalid_request')
        identity = str(uuid.uuid4())
        # NM's pinned configuration persists keyfiles here. Credentials never
        # occur in subprocess argv, logs, our state JSON, or browser storage.
        self.profiles.mkdir(parents=True, exist_ok=True)
        profile = self.profiles / ('cubby-' + identity + '.nmconnection')
        content = (f'[connection]\nid=cubby-{identity}\nuuid={identity}\ntype=wifi\nautoconnect=false\n'
                   '[wifi]\nmode=infrastructure\nssid=' + ''.join(str(b) + ';' for b in entry['ssid'].encode())
                   + '\n[ipv4]\nmethod=auto\n[ipv6]\nmethod=auto\n')
        if secured:
            method = 'sae' if sae else 'wpa-psk'
            content += f'[wifi-security]\nkey-mgmt={method}\npsk-flags=0\npsk={escape_keyfile(password)}\n'
        created = False
        try:
            with open(profile, 'x', opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
                created = True
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            self.command('connection', 'load', str(profile))
            self.command('--wait', '90', 'connection', 'up', 'uuid', identity, timeout=95)
            self.command('connection', 'modify', 'uuid', identity, 'connection.autoconnect', 'yes')
            persist_wifi_enabled()
        except (OSError, NetworkError):
            if created:
                try:
                    self.command('connection', 'delete', 'uuid', identity)
                except NetworkError:
                    pass
                profile.unlink(missing_ok=True)
            raise NetworkError('connection_failed') from None
        try:
            self.forget_others(profile, entry['ssid'])
        except OSError:
            pass  # The new login works; tidying the old ones is retried at the next join.
        return self.status()


    def forget_all(self, sleep=time.sleep):
        """Every Wi-Fi login this helper made, for a factory reset. NetworkManager may still be
        starting when this runs early in a session, so it is asked a few times; the files go
        whatever it answers."""
        for profile in sorted(self.profiles.glob('cubby-*.nmconnection')):
            if profile.is_symlink():
                continue
            name = profile.stem
            for attempt in range(5):
                try:
                    self.command('connection', 'delete', *(('id', name) if name == SETUP_PROFILE else ('uuid', name.removeprefix('cubby-'))))
                    break
                except NetworkError:
                    sleep(1)
            profile.unlink(missing_ok=True)

    def forget_others(self, kept, ssid):
        """One saved login per network. An earlier one for the same network (an old password, or the
        same one typed again) would compete with this one after a restart, and with two the Cubby has
        been seen not to rejoin at all. Only logins this helper made are touched."""
        wanted = 'ssid=' + ''.join(str(b) + ';' for b in ssid.encode())
        for other in sorted(self.profiles.glob('cubby-*.nmconnection')):
            if other == kept or other.stem == SETUP_PROFILE or other.is_symlink():
                continue
            try:
                same = wanted in other.read_text().splitlines()
            except (OSError, UnicodeError):
                continue
            if not same:
                continue
            try:
                self.command('connection', 'delete', 'uuid', other.stem.removeprefix('cubby-'))
            except NetworkError:
                pass  # Not loaded: the file is still removed.
            other.unlink(missing_ok=True)

    def host(self, password, run=None, ssid=None):
        """Host the setup network and hand joining phones an address. Returns the
        address the sign-in page is served on. The radio cannot scan or stay on another
        network while it hosts: scan first."""
        interface = self.ready()
        self.unhost()
        self.profiles.mkdir(parents=True, exist_ok=True)
        profile = self.profiles / (SETUP_PROFILE + '.nmconnection')
        content = (f'[connection]\nid={SETUP_PROFILE}\nuuid={uuid.uuid4()}\ntype=wifi\nautoconnect=false\n'
                   f'interface-name={interface}\n[wifi]\nmode=ap\nband=bg\nssid='
                   + ''.join(str(b) + ';' for b in (ssid or setup_ssid()).encode())
                   + f'\n[wifi-security]\nkey-mgmt=wpa-psk\npsk={escape_keyfile(password)}\n'
                   f'[ipv4]\nmethod=manual\naddress1={SETUP_ADDRESS}/24\n[ipv6]\nmethod=disabled\n')
        try:
            with open(profile, 'x', opener=lambda path, flags: os.open(path, flags, 0o600)) as stream:
                stream.write(content)
            self.command('connection', 'load', str(profile))
            try:
                self.command('--wait', '30', 'connection', 'up', 'id', SETUP_PROFILE, timeout=35)
            except NetworkError:  # a radio only just switched on can refuse once
                time.sleep(2)
                self.command('--wait', '30', 'connection', 'up', 'id', SETUP_PROFILE, timeout=35)
            leases = self.setup
            leases.mkdir(mode=0o700, parents=True, exist_ok=True)
            (leases / 'leases').write_bytes(b'')
            (leases / 'udhcpd.conf').write_text(
                f'interface {interface}\nstart 10.42.0.10\nend 10.42.0.60\nmax_leases 32\n'
                f'lease_file {leases}/leases\noption subnet 255.255.255.0\noption router {SETUP_ADDRESS}\n'
                f'option dns {SETUP_ADDRESS}\noption lease 600\n')
            self.dhcp = (run or subprocess.Popen)(['/usr/bin/busybox', 'udhcpd', '-f', str(leases / 'udhcpd.conf')],
                                                  stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                  stderr=subprocess.DEVNULL, close_fds=True)
        except (OSError, NetworkError) as error:
            print('Cubby setup network did not start:', type(error).__name__, file=sys.stderr)
            self.unhost()
            raise NetworkError('unavailable') from None
        return SETUP_ADDRESS

    def unhost(self):
        dhcp, self.dhcp = self.dhcp, None
        if dhcp is not None:
            dhcp.terminate()
            try:
                dhcp.wait(timeout=5)
            except subprocess.TimeoutExpired:
                dhcp.kill()
        try:
            self.command('connection', 'delete', 'id', SETUP_PROFILE)
        except NetworkError:
            pass  # Not hosting.
        (self.profiles / (SETUP_PROFILE + '.nmconnection')).unlink(missing_ok=True)


class Simulation:
    """Explicit desktop fixture. Never detects or changes the host's network."""
    simulation = True

    def __init__(self):
        self.online = False

    def scan(self):
        return [{'ssid': 'Cubby simulation Wi-Fi', 'bssid': '02:00:00:00:00:01',
                 'signal': 95, 'security': 'WPA2', 'supported': True, 'connected': self.online}]

    def status(self):
        return {'internet': self.online, 'simulation': True}

    def connect(self, bssid, password):
        if bssid != '02:00:00:00:00:01' or password != 'cubby-test':
            raise NetworkError('connection_failed')
        self.online = True
        return self.status()

    def forget_all(self, sleep=None):
        self.online = False

    def host(self, password, ssid=None):
        return None  # No radio, so no sign-in page: the screen and its requests are what is simulated.

    def unhost(self):
        pass


def setup_page(body):
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Connect your Cubby</title><style>body{margin:0;font:17px/1.4 -apple-system,system-ui,sans-serif;background:#1f1633;color:#fff4e6}'
            'main{max-width:26rem;margin:0 auto;padding:28px 20px}h1{font-size:28px;margin:0 0 4px}p{color:#cdbfe6;margin:0 0 20px}.bad{color:#ff8f7f}'
            '.net{display:flex;align-items:center;gap:12px;background:#2e2248;border-radius:14px;padding:14px 16px;margin:0 0 8px}'
            '.net input{width:20px;height:20px;accent-color:#ffc94d}.net small{margin-left:auto;color:#cdbfe6}'
            'input[type=text]{width:100%;box-sizing:border-box;font:inherit;padding:14px 16px;border-radius:14px;border:0;margin:12px 0}'
            'button{width:100%;font:inherit;font-weight:700;padding:16px;border:0;border-radius:14px;background:#ffc94d;color:#3a2410}</style><main>'
            + body + '</main></html>').encode()


class PhoneSetup:
    """A grown-up puts the Cubby on Wi-Fi from their phone instead of the controller.

    The Cubby looks for networks, then hosts its own for a while; its screen shows a
    code that joins a phone to it. Every web address on that network opens one page:
    pick the home network, type its password. The Cubby then stops hosting and joins
    with the same `connect` the controller uses. A wrong password brings the setup
    network back, saying so. The password is held only for that one attempt.

    The phone shows that page in a small sign-in window which closes when this network
    goes. That is fine: pairing with Cubby's app is a separate step on the Cubby's first
    screen, in the phone's real browser, before or after this one.
    """
    def __init__(self, onboarding):
        self.onboarding, self.adapter = onboarding, onboarding.adapter
        self.state, self.error, self.password, self.networks = 'off', False, '', []
        self.ssid = setup_ssid()
        self.step = ''  # what `join` is doing now, so the screen can say so: finding, connecting, checking
        self.server = self.names = None
        self.guard = threading.Lock()

    def describe(self):
        # Never a key called 'error': the client on the other side of the socket reads that as a failed request.
        result = {'phone': self.state, 'retry': self.error, 'complete': self.onboarding.complete,
                  'simulation': self.adapter.simulation}
        if self.state == 'joining' and self.step:
            result['step'] = self.step
        if self.state == 'hosting':
            result.update(ssid=self.ssid, code='WIFI:T:WPA;S:%s;P:%s;;' % (self.ssid, self.password))
        return result

    def start(self):
        with self.guard:
            if self.state in ('hosting', 'joining'):
                return self.describe()
            # A new Cubby's radio is off: switch it on and let it settle before looking. The first look
            # after that can come back empty, so look again rather than tell a phone there is no Wi-Fi.
            if hasattr(self.adapter, 'ready'):
                self.adapter.ready()
            found = []
            for attempt in range(3):
                found = self.adapter.scan()
                if found:
                    break
                time.sleep(2 if attempt < 2 else 0)
            self.networks = [row for row in found if row['supported']]
            self.password = '-'.join(secrets.choice(('amber', 'berry', 'cocoa', 'daisy', 'ember', 'fern', 'honey', 'maple',
                                                      'olive', 'peach', 'robin', 'sunny')) for _ in range(2)) \
                + '-' + str(secrets.randbelow(9000) + 1000)
            self.error = False
            try:
                self.host()
            except Exception as error:  # Said once for the adult log; the screen falls back to the controller.
                print('Cubby phone setup did not start:', type(error).__name__, error, file=sys.stderr)
                raise
            return self.describe()

    def host(self):
        address = self.adapter.host(self.password, ssid=self.ssid)
        if address:
            try:
                self.names = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.names.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self.names.settimeout(1)  # so a closed socket is let go of, not held by a waiting thread
                self.names.bind((address, 53))
                threading.Thread(target=self.answer_names, args=(self.names, address), daemon=True).start()
                setup_cls, handler_cls = _build_setup_http()
                self.server = setup_cls((address, 80), handler_cls)
                self.server.setup = self
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
            except OSError as error:
                print('Cubby phone setup page did not start:', error, file=sys.stderr)
                self.unhost()
                raise NetworkError('unavailable') from None
        self.state = 'hosting'

    def unhost(self):
        server, names, self.server, self.names = self.server, self.names, None, None
        if server:
            server.shutdown()
            server.server_close()
        if names:
            names.close()
        self.adapter.unhost()

    @staticmethod
    def answer_names(sock, address):
        """Every name is this Cubby, so a phone's own check for a sign-in page finds ours."""
        while True:
            try:
                data, peer = sock.recvfrom(512)
                end = 12
                while data[end]:
                    end += data[end] + 1
                wanted = int.from_bytes(data[end + 1:end + 3], 'big')
                answer = (b'\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x03\x00\x04' + socket.inet_aton(address)) if wanted == 1 else b''
                sock.sendto(data[:2] + b'\x81\x80\x00\x01' + (b'\x00\x01' if answer else b'\x00\x00')
                            + b'\x00\x00\x00\x00' + data[12:end + 5] + answer, peer)
            except (IndexError, TimeoutError):
                if sock.fileno() < 0:
                    return
            except OSError:
                return

    def page(self):
        seen, rows = set(), ''
        for row in self.networks:
            if row['ssid'] in seen:
                continue
            rows += '<label class="net"><input type="radio" name="ssid" value="%s"%s><span>%s</span><small>%s</small></label>' % (
                html.escape(row['ssid'], True), '' if seen else ' checked', html.escape(row['ssid']),
                'open' if row['security'] in ('', '--') else '')
            seen.add(row['ssid'])
        if not rows:
            return setup_page('<h1>Connect your Cubby</h1><p>Your Cubby found no Wi-Fi nearby. Move it closer to your router, '
                              'then on the Cubby choose the controller and try again.</p>')
        return setup_page('<h1>Connect your Cubby</h1><p>Pick your home Wi-Fi. Your Cubby found these nearby.</p>'
                          + ('<p class="bad">That didn’t work. Check the password and try again.</p>' if self.error else '')
                          + '<form method="post" action="/join">' + rows
                          + '<input type="text" name="password" placeholder="Wi-Fi password" autocapitalize="off" autocorrect="off" '
                          'autocomplete="off" spellcheck="false" maxlength="64"><button>Connect</button></form>')

    def joining_page(self):
        return setup_page('<h1>Joining…</h1><p>This window is about to close, and your phone will go back to its own Wi-Fi.</p>'
                          '<p>Watch your Cubby’s screen. If it shows its Wi-Fi code again, the password didn’t work: join <b>'
                          + html.escape(self.ssid) + '</b> again and retry.</p>')

    def chosen(self, ssid, password, delay=3):
        """From the sign-in page. Answers at once; the join happens after the reply is out."""
        with self.guard:
            if self.state != 'hosting' or not any(row['ssid'] == ssid for row in self.networks):
                return False
            self.state, self.step = 'joining', 'finding'
        threading.Thread(target=self.join, args=(ssid, password, delay), daemon=True).start()
        return True

    def join(self, ssid, password, delay=3, sleep=time.sleep):
        sleep(delay)
        with self.onboarding.lock:
            joined = False
            try:
                self.unhost()
                rows = []
                for _ in range(8):  # The radio needs a moment to see networks again after hosting.
                    try:
                        rows = [row for row in self.adapter.scan() if row['ssid'] == ssid and row['supported']]
                    except NetworkError:
                        rows = []
                    if rows:
                        break
                    sleep(2)
                self.step = 'connecting'
                for row in rows[:3]:
                    try:
                        self.adapter.connect(row['bssid'], password)
                        joined = True
                        break
                    except NetworkError:
                        continue
                if joined:
                    self.step = 'checking'
                    self.onboarding.finish()
            finally:
                password = None
                with self.guard:
                    self.step = ''
                    if joined:
                        self.state, self.error = 'joined', False
                    else:
                        self.error = True
                        try:
                            self.host()
                        except NetworkError:
                            self.state = 'off'

    def stop(self):
        with self.guard:
            if self.state == 'hosting':
                self.unhost()
            if self.state != 'joining':
                self.state, self.error, self.password = 'off', False, ''
            return self.describe()


class Onboarding:
    def __init__(self, adapter, state):
        self.adapter, self.state = adapter, Path(state)
        self.lock = threading.Lock()
        self.phone = PhoneSetup(self)

    @property
    def complete(self):
        try:
            return json.loads((self.state / 'network-onboarded.json').read_text()) == {'schema': 1, 'complete': True}
        except (OSError, ValueError):
            return False

    def status(self):
        return dict(self.adapter.status(), complete=self.complete)

    def mark(self):
        self.state.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(prefix='.network-onboarded-', dir=self.state)
        try:
            with os.fdopen(fd, 'w') as stream:
                json.dump({'schema': 1, 'complete': True}, stream)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.state / 'network-onboarded.json')
        finally:
            Path(temporary).unlink(missing_ok=True)

    def finish(self):
        result = self.status()
        if result['internet']:
            self.mark()
            result['complete'] = True
        return result

    def skip(self):
        """An adult chose to set up later. First-time setup is over without Wi-Fi: Cubby opens with
        whatever is installed, and Wi-Fi (phone or controller) stays on the gear tab's Wi-Fi tile."""
        self.mark()
        return {'internet': False, 'complete': True, 'simulation': self.adapter.simulation}

    def dispatch(self, request):
        if not isinstance(request, dict):
            raise NetworkError('invalid_request')
        action = request.get('action')
        if action == 'status' and set(request) == {'action'}:
            return self.status()
        if action == 'phone-status' and set(request) == {'action'}:
            return self.phone.describe()
        if action not in {'scan', 'connect', 'finish', 'skip', 'phone-start', 'phone-stop'}:
            raise NetworkError('invalid_request')
        expected = {'action', 'bssid', 'password'} if action == 'connect' else {'action'}
        if set(request) != expected:
            raise NetworkError('invalid_request')
        if not self.lock.acquire(blocking=False):
            raise NetworkError('busy')
        try:
            if action == 'phone-start':
                return self.phone.start()
            # The radio hosts or looks, never both: the controller's actions end phone setup.
            self.phone.stop()
            if action == 'phone-stop':
                return self.phone.describe()
            if action == 'skip':
                return self.skip()
            if action == 'scan':
                return {'networks': self.adapter.scan(), 'simulation': self.adapter.simulation}
            if action == 'connect':
                return self.adapter.connect(request['bssid'], request['password'])
            return self.finish()
        finally:
            self.lock.release()


class HostClient:
    def __init__(self, path=SOCKET):
        self.path = path

    def dispatch(self, request):
        try:
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(240)
                client.connect(self.path)
                client.sendall(json.dumps(request).encode() + b'\n')
                with client.makefile('rb') as stream:
                    response = json.loads(stream.readline(256 * 1024 + 1))
            if 'error' in response:
                raise NetworkError(response['error'] if response['error'] in ERRORS else 'unavailable')
            return response
        except (OSError, ValueError):
            raise NetworkError('unavailable') from None


def run_power(mode):
    result = subprocess.run(['/usr/bin/systemctl', '--no-block', mode], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30, check=False)
    if result.returncode:
        print('Cubby power request failed:', mode, result.returncode, file=sys.stderr)


def request_power(request, delay=.3):
    """Power off or restart the host.

    This helper runs outside the chroot, from the running release. Shutdown stops
    this service at once, so answer before starting it.
    """
    if set(request) != {'action', 'mode'} or request['mode'] not in POWER_MODES:
        raise NetworkError('invalid_request')
    threading.Timer(delay, run_power, (request['mode'],)).start()
    return {'accepted': True}


FACTORY_MARK = 'factory-reset'


def request_factory_reset(manager, delay=.3, run=run_power):
    """An adult asked, twice, for this Cubby to start again as new. Nothing is erased under the
    running session, whose browser would write its storage back on the way down: a mark is left
    beside the state, the Cubby restarts, and the erasing happens before the next session starts."""
    manager.phone.stop()
    mark = manager.state.parent / FACTORY_MARK
    with open(mark, 'w') as stream:
        stream.write('1\n')
        stream.flush()
        os.fsync(stream.fileno())
    threading.Timer(delay, run, ('reboot',)).start()
    return {'accepted': True}


def finish_factory_reset(state, adapter, sleep=time.sleep):
    """At the start of a session, before its browser: if the mark is there, remove everything a
    family put on this Cubby. Players, saves, installed games and paired phones all live under
    the state directory; saved Wi-Fi is the logins this helper made. Cubby's own software, its
    serial and its update record are elsewhere and stay. The mark goes last, so an interrupted
    reset is finished at the next start. Returns whether a reset was carried out."""
    state = Path(state)
    mark = state.parent / FACTORY_MARK
    if not mark.is_file() or mark.is_symlink():
        return False
    adapter.forget_all(sleep=sleep)
    if state.is_dir() and not state.is_symlink():
        # BlueZ can take longer than the entire boot gate to start. Keep only
        # addresses for deferred removal, never hold up erasing family data.
        prefs = state / 'headphones.json'
        if prefs.is_file() and not prefs.is_symlink():
            try:
                data = json.loads(prefs.read_bytes())
                addresses = [a for a in [*data['saved'], data.get('pairing')]
                             if isinstance(a, str) and BSSID.fullmatch(a)]
                if addresses:
                    replace_file(state.parent / 'headphones-reset.json', json.dumps(addresses).encode())
            except (OSError, ValueError, TypeError, KeyError):
                print('Cubby could not queue Bluetooth reset', file=sys.stderr)
        for entry in state.iterdir():
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
    os.sync()
    mark.unlink(missing_ok=True)
    return True


class HostHandler(socketserver.StreamRequestHandler):
    def handle(self):
        # Mode 0700 directory plus root peer check: even a local non-root user
        # cannot bypass the adult HTTP flow by sending requests to the socket.
        _, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if uid != self.server.allowed_uid:
            return
        self.request.settimeout(5)
        try:
            line = self.rfile.readline(4097)
            if len(line) > 4096 or not line.endswith(b'\n'):
                raise NetworkError('invalid_request')
            request = json.loads(line)
            if isinstance(request, dict) and request.get('action') == 'power':
                result = request_power(request)
            elif isinstance(request, dict) and request.get('action') == 'headphones':
                if set(request) != {'action', 'request'}:
                    raise NetworkError('invalid_request')
                if not self.server.headphones:
                    raise NetworkError('unavailable')
                try:
                    result = {'headphones': self.server.headphones.dispatch(request['request'])}
                except ValueError as error:
                    raise NetworkError(str(error)) from None
            elif request == {'action': 'factory-reset'}:
                result = request_factory_reset(self.server.manager)
            elif isinstance(request, dict) and str(request.get('action')).startswith('system-'):
                if not self.server.events:
                    raise NetworkError('unavailable')
                result = self.server.events.dispatch(request)
            else:
                result = self.server.manager.dispatch(request)
        except NetworkError as error:
            result = {'error': str(error) if str(error) in ERRORS else 'unavailable'}
        except (OSError, ValueError, TypeError):
            result = {'error': 'invalid_request'}
        self.wfile.write(json.dumps(result).encode() + b'\n')


def replace_file(path, body):
    temporary = path.with_name(path.name + '.new')
    try:
        with temporary.open('wb') as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def install_boot_screen(app, storage=Path('/storage')):
    """Put this release's boot screen unit in place for the next boot.

    The early loader on /flash is deliberately left alone: initramfs sources it,
    so a bad write there can stop the device booting and no rollback can reach it.
    """
    bundle = app / BOOT_SCREEN_BUNDLE
    system = storage / '.config/system.d'
    unit = (bundle / BOOT_SCREEN_UNIT).read_bytes()
    if not (system / BOOT_SCREEN_UNIT).is_file() or (system / BOOT_SCREEN_UNIT).read_bytes() != unit:
        replace_file(system / BOOT_SCREEN_UNIT, unit)
    wants = system / 'sysinit.target.wants'
    wants.mkdir(exist_ok=True)
    if not (wants / BOOT_SCREEN_UNIT).is_symlink():
        (wants / BOOT_SCREEN_UNIT).symlink_to('../' + BOOT_SCREEN_UNIT)


def install_boot_screen_once_confirmed(script=None, sleep=time.sleep, install=install_boot_screen):
    """Install from a release only after it passes its trial. Never breaks this helper."""
    try:
        here = Path(script or __file__).resolve()
        app, release = here.parents[1], here.parents[2]
        if release.parent.name != 'releases':
            return
        base = release.parents[1]
        while (base / 'updates/pending.json').exists():
            sleep(30)
        install(app, storage=base.parent)
    except Exception as error:  # Retried from the next session.
        print('Cubby boot screen was not installed:', error, file=sys.stderr)


class HostServer(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    events = None


def bridge_to_guarded_updates(wait=60, sleep=time.sleep):
    """Carry a device installed by the old baseline coordinator onto signed whole-device updates.

    This is the only code from an update that such a device runs outside its
    chroot, and it runs from the release, so it waits for that release to pass
    its own trial. updates.py sits beside this file. Network setup must keep
    working whatever happens here.
    """
    try:
        here = Path(__file__).resolve()
        release, base = here.parents[2], here.parents[4]
        if release.parent.name != 'releases':
            return
        spec = importlib.util.spec_from_file_location('cubby_updates', here.with_name('updates.py'))
        updates = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(updates)
        while updates.bridge(base, release) == 'waiting':
            sleep(wait)
    except Exception as error:  # Retried from the next session; never breaks this helper.
        print('Cubby update bridge did not finish:', error, file=sys.stderr)


def headphone_manager(state):
    directory = Path(__file__).resolve().parents[1] / 'runtime/native/rg353v'

    def load(name):
        spec = importlib.util.spec_from_file_location(name, directory / (name + '.py'))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return load('headphones').Headphones(state, load('headphone_radio').Radio(),
                                         load('headphone_audio').Audio(Path(state)))


def start_power(server, state_dir):
    """Idle sleep and low-battery shutdown. If this fails, stock ROCKNIX sleep still works."""
    here = Path(__file__).resolve()
    candidates = [here.parents[1] / 'runtime/native/rg353v/device/power.py', here.with_name('device') / 'power.py']
    path = next((p for p in candidates if p.is_file()), None)
    if not path:
        return
    try:
        spec = importlib.util.spec_from_file_location('cubby_power', path)
        power = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(power)
        server.events = power.EventHub()
    except Exception as error:
        print('Cubby power did not start:', error, file=sys.stderr)
        return

    def run():
        try:
            if not Path('/run/cubby-power-dark').exists():
                for _ in range(18):
                    if Path('/run/0-runtime-dir/cubby-ui-ready').exists():
                        break
                    time.sleep(0.2)
            power.run(server.events, state_dir)
        except Exception as error:
            print('Cubby power stopped:', error, file=sys.stderr)
    threading.Thread(target=run, daemon=True).start()


def start_identity(state):
    """Every unit knows which one it is, including ones installed before the boot service that names them."""
    here = Path(__file__).resolve()
    candidates = [here.parents[1] / 'runtime/native/rg353v/device/identity.py', here.with_name('device') / 'identity.py']
    path = next((p for p in candidates if p.is_file()), None)
    if not path:
        return None
    try:
        spec = importlib.util.spec_from_file_location('cubby_identity', path)
        identity = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(identity)
        return identity.start(state)
    except Exception as error:
        print('Cubby identity did not start:', error, file=sys.stderr)
        return None


def start_management():
    """Legacy signed apps can opt provisioned units into native repair access."""
    here = Path(__file__).resolve()
    candidates = [here.parents[1] / 'runtime/native/rg353v/device/management.py',
                  here.with_name('device') / 'management.py']
    path = next((p for p in candidates if p.is_file()), None)
    if not path:
        return None
    try:
        spec = importlib.util.spec_from_file_location('cubby_management', path)
        management = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(management)
        return management.start(here.parents[1])
    except Exception as error:
        print('Cubby optional management did not start:', error, file=sys.stderr)
        return None


def _deferred(delay, fn, *args):
    time.sleep(delay)
    fn(*args)


def main():
    argv = sys.argv[1:]
    if (len(argv) == 4 and argv[0] == '--socket' and argv[2] == '--state'
            and not argv[1].startswith('-') and not argv[3].startswith('-')):
        socket_arg, state_arg = argv[1], argv[3]
        if os.geteuid() != 0:
            print('Host network helper requires device root', file=sys.stderr)
            sys.exit(2)
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument('--socket', default=SOCKET)
        parser.add_argument('--state', default='/storage/cubby/state')
        parsed = parser.parse_args()
        if os.geteuid() != 0:
            parser.error('Host network helper requires device root')
        socket_arg, state_arg = parsed.socket, parsed.state
    path = Path(socket_arg)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    # Before the socket exists: the session's browser starts once it does, and must find a Cubby already erased.
    try:
        if finish_factory_reset(state_arg, NetworkManager()):
            print('Cubby factory reset: done', file=sys.stderr)
    except Exception as error:  # Never keeps a Cubby from starting; the mark stays and it is tried again.
        print('Cubby factory reset did not finish:', type(error).__name__, file=sys.stderr)
    # Invoked once per private essway mount namespace. No reuse of another
    # session's listener: chroot-run owns and removes exactly this socket.
    with HostServer(str(path), HostHandler) as server:
        os.chmod(path, 0o600)
        server.allowed_uid = 0
        server.manager = Onboarding(NetworkManager(), state_arg)
        threading.Thread(target=_deferred, args=(15.0, bridge_to_guarded_updates), daemon=True).start()
        threading.Thread(target=_deferred, args=(15.0, install_boot_screen_once_confirmed), daemon=True).start()
        start_power(server, state_arg)
        server.headphones = None
        try:
            server.headphones = headphone_manager(state_arg)
            server.headphones.start()
        except Exception as error:
            print('Cubby headphones unavailable:', type(error).__name__, file=sys.stderr)
        id_delay = 10.0 if (Path(state_arg) / 'device-identity.json').is_file() else 0.0
        threading.Thread(target=_deferred if id_delay else start_identity,
                         args=(id_delay, start_identity, state_arg) if id_delay else (state_arg,), daemon=True).start()
        # chroot-run terminates this helper when its browser exits. Reap the
        # optional listener too, rather than leaving an orphan on each restart.
        previous = signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
        management = None
        try:
            management = start_management()
            server.serve_forever()
        finally:
            signal.signal(signal.SIGTERM, previous)
            try:
                server.manager.phone.stop()  # Never leave the setup network up behind a closed browser.
            except Exception as error:
                print('Cubby phone setup did not stop:', error, file=sys.stderr)
            if server.headphones:
                server.headphones.stop()
            if management:
                management.close()


if __name__ == '__main__':
    main()
