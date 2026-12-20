#!/usr/bin/python3
"""Handheld sleep: an idle timer, telling games, and powering off before the battery dies.

ROCKNIX owns suspend itself. This watches logind, so every route into sleep (power
button, idle timer, anything else) goes through one path. It holds logind's delay lock
to get a few seconds before each sleep, and treats resume as a question: did a person
wake this, or did our own alarm? Our alarm wakes must stay dark, so the display is
powered off through Sway first. The backlight alone is not enough: the panel driver
turns it back on during kernel resume.

Any doubt about a wake means a person woke it. Stdlib only; network.py starts this
outside the chroot. See docs/rg353v-power.md.
"""
from __future__ import annotations
import array
import fcntl
import glob
import importlib.util
import json
import os
from pathlib import Path
import queue
import select
import signal
import struct
import subprocess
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


urllib = _LazyModule('urllib', ('request',))

DEFAULTS = {
    'idle_seconds': 10 * 60,
    'sleep_on_external_power': False,
    'first_wake_seconds': 15 * 60,
    'low_percent': 10.0,
    'max_wake_seconds': 12 * 60 * 60,
    'external_wake_seconds': 60 * 60,
    'event_window_seconds': 2.0,
    'power_supply_dir': '/sys/class/power_supply',
    'poweroff_dry_run': False,
    'rtc_wake_verified': False,
}
SETTINGS_FILE = 'power.json'
LOG_FILE = 'power.log'
LOG_LIMIT = 64 * 1024
MIN_DROP_PERCENT = 0.05
MAX_READ_FAILURES = 3
WAKE_EARLY_TOLERANCE = 10
SUSPEND_START_TIMEOUT = 15
RESUME_TIMEOUT = 30
POWEROFF_TIMEOUT = 60
POWER_KEY_GRACE = 2
PRESSED_WAKE = 3
BUSY_RETRY = 5
EXTERNAL_CHECK = 5
INPUT_RESCAN = 5
AUDIO_CHECK = 1
AUDIO_TIMEOUT = .3
STOCK_SLEEP_MARKERS = ('/var/run/power-fake-suspend-active.flag', '/var/run/lid-closed.flag')
RUNTIME_DIR = '/run/0-runtime-dir'
MARKER = '/run/cubby-power-dark'
FROZEN = ('cog', 'WPEWebProcess', 'WPENetworkProce', 'WPEGPUProcess')
IGNORED_INPUT = ('Motion Sensors', 'vibrator', 'Headphones', 'Headset Jack')
EV_KEY, EV_ABS, EV_SW = 1, 3, 5
SW_LID = 0
KEY_POWER = 116
AXIS_ACTIVITY = 0.2


def load_settings(state_dir):
    """Defaults, plus only known keys of the right type, so a bad file can't stop sleep."""
    settings = dict(DEFAULTS)
    try:
        saved = json.loads((Path(state_dir) / SETTINGS_FILE).read_text())
    except (OSError, ValueError):
        return settings
    if isinstance(saved, dict):
        for key, value in saved.items():
            default = DEFAULTS.get(key)
            kinds = (int, float) if isinstance(default, (int, float)) and not isinstance(default, bool) else type(default)
            if key in DEFAULTS and isinstance(value, kinds) and (kinds is bool or not isinstance(value, bool)):
                settings[key] = value
    return settings


def read_number(path):
    try:
        return float(Path(path).read_text().strip())
    except (OSError, ValueError):
        return None


class Reading:
    def __init__(self, percent, external, critical=False):
        self.percent, self.external, self.critical = percent, external, critical

    def __repr__(self):
        return f'{self.percent:.2f}% external={self.external} critical={self.critical}'


def read_battery(supply_dir):
    """Charge counter when there is one, because capacity moves in whole percents."""
    root = Path(supply_dir)
    battery = root / 'battery'
    now, full = read_number(battery / 'charge_now'), read_number(battery / 'charge_full')
    percent = now * 100 / full if now is not None and full else read_number(battery / 'capacity')
    if percent is None:
        return None
    try:
        status = (battery / 'status').read_text().strip()
    except OSError:
        status = ''
    external = status in ('Charging', 'Full')
    for supply in root.iterdir() if root.is_dir() else ():
        if supply.name != 'battery' and read_number(supply / 'online') == 1 and not (supply / 'capacity').exists():
            external = True
    voltage, floor = read_number(battery / 'voltage_avg'), read_number(battery / 'voltage_min_design')
    # The counter can drift while asleep; a sagging cell is true whatever it says.
    critical = bool(voltage and floor and voltage <= floor)
    return Reading(max(0.0, min(100.0, percent)), external, critical)


class DrainPlan:
    """How long to sleep next. Times are seconds on any clock that counts sleep."""
    def __init__(self, settings):
        self.settings = settings
        self.baseline = None
        self.interval = settings['first_wake_seconds']
        self.failures = 0

    def start(self, reading, now):
        self.baseline = (now, reading.percent) if reading and not reading.external else None
        if reading and reading.external:
            return self.settings['external_wake_seconds']
        return self.settings['first_wake_seconds']

    def after_wake(self, reading, now):
        """('poweroff', None), or ('sleep', seconds), or ('sleep', None) to stop waking at all."""
        settings = self.settings
        if reading is None:
            self.failures += 1
            if self.failures >= MAX_READ_FAILURES:
                return 'sleep', None   # Blind wakes would only drain it. Sleep like stock.
            self.interval = min(self.interval * 2, settings['max_wake_seconds'])
            return 'sleep', self.interval
        self.failures = 0
        if reading.external:
            self.baseline, self.interval = None, settings['first_wake_seconds']
            return 'sleep', settings['external_wake_seconds']
        if reading.critical or reading.percent <= settings['low_percent']:
            return 'poweroff', None
        if self.baseline is None or reading.percent > self.baseline[1]:
            self.baseline, self.interval = (now, reading.percent), settings['first_wake_seconds']
            return 'sleep', self.interval
        started, level = self.baseline
        drop = level - reading.percent
        if drop < MIN_DROP_PERCENT or now <= started:
            # Too small to measure yet. Keep the baseline, so the next read spans more time.
            self.interval = min(self.interval * 2, settings['max_wake_seconds'])
            return 'sleep', self.interval
        remaining = (reading.percent - settings['low_percent']) * (now - started) / drop
        self.baseline, self.interval = (now, reading.percent), settings['first_wake_seconds']
        return 'sleep', int(max(settings['first_wake_seconds'], min(remaining, settings['max_wake_seconds'])))


class EventHub:
    """System events for pages. server.py long-polls this over the host socket."""
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.condition = threading.Condition()
        self.seq = 0
        self.events = []
        self.acked = 0
        self.last_wait = None

    def publish(self, kind, detail):
        with self.condition:
            self.seq += 1
            self.events = (self.events + [{'seq': self.seq, 'type': kind, 'detail': detail}])[-16:]
            self.condition.notify_all()
            return self.seq

    def wait(self, after, timeout):
        """Events after `after`. A negative `after` only learns where the stream is."""
        deadline = self.clock() + timeout
        with self.condition:
            self.last_wait = self.clock()
            if after < 0:
                return {'seq': self.seq, 'events': []}
            while self.seq <= after and self.clock() < deadline:
                self.condition.wait(min(1, max(0, deadline - self.clock())))
            self.last_wait = self.clock()
            return {'seq': self.seq, 'events': [e for e in self.events if e['seq'] > after]}

    def ack(self, seq):
        with self.condition:
            self.acked = max(self.acked, seq)
            self.condition.notify_all()

    def wait_ack(self, seq, timeout):
        """True if listeners finished. Returns at once when no host server is listening."""
        deadline = self.clock() + timeout
        with self.condition:
            if self.last_wait is None or self.clock() - self.last_wait > 60:
                return False
            while self.acked < seq and self.clock() < deadline:
                self.condition.wait(min(.1, max(0, deadline - self.clock())))
            return self.acked >= seq

    def dispatch(self, request):
        action = request.get('action')
        if action == 'system-wait':
            after, timeout = request.get('after'), request.get('timeout')
            if type(after) is not int or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 30:
                raise ValueError('Invalid wait')
            return self.wait(after, timeout)
        if action == 'system-ack' and type(request.get('seq')) is int:
            self.ack(request['seq'])
            return {'accepted': True}
        raise ValueError('Invalid system event request')


class WakeAlarm:
    """One positively selected RTC. Never clear an alarm this instance did not arm."""
    def __init__(self, root=Path('/sys/class/rtc')):
        candidates = [p for p in Path(root).glob('rtc*') if (p/'wakealarm').exists()]
        if len(candidates) != 1:
            raise ValueError('exactly_one_alarm_capable_rtc_required')
        self.rtc = candidates[0]
        self.name = (self.rtc/'name').read_text().strip()
        self.resolved = self.rtc.resolve()
        self.path = self.rtc/'wakealarm'
        self.kind = 'h700' if self.name == 'sun6i-rtc 7000000.rtc' else 'legacy'
        self.owned = None

    def unchanged(self):
        return self.rtc.resolve() == self.resolved and (self.rtc/'name').read_text().strip() == self.name

    def arm(self, seconds):
        try:
            if type(seconds) not in (int, float) or not 0 < seconds <= DEFAULTS['max_wake_seconds']:
                return False
            if not self.unchanged(): return False
            current = self.path.read_text().strip()
            if current and current != self.owned: return False
            if current: self.path.write_text('0')
            self.owned = None
            self.path.write_text(f'+{int(seconds)}')
            armed = self.path.read_text().strip()
            self.owned = armed if int(armed or '0') > 0 else None
            return bool(self.owned)
        except (OSError, ValueError):
            return False

    def clear(self):
        try:
            if self.owned and self.unchanged() and self.path.read_text().strip() == self.owned:
                self.path.write_text('0')
        except OSError:
            pass
        finally:
            self.owned = None


def parse_wake_counts(text, kind):
    """Only CPU counters count; IRQ numbers and controller identifiers do not."""
    lines = text.splitlines()
    if not lines: return None
    cpus = lines[0].split()
    if not cpus or any(not word.startswith('CPU') or not word[3:].isdigit() for word in cpus):
        return None
    counts = dict(power=0, alarm=0, **({'lid':0} if kind == 'h700' else {}))
    required = ({'axp20x-pek-dbr', 'axp20x-pek-dbf', '7000000.rtc', 'Lid Switch'}
                if kind == 'h700' else {'power','alarm'})
    seen = set()
    for line in lines[1:]:
        fields = line.split()
        if len(fields) < len(cpus)+2 or not fields[0].endswith(':'): continue
        values = fields[1:len(cpus)+1]
        if not all(value.isdigit() for value in values): continue
        tail = ' '.join(fields[len(cpus)+1:])
        if kind == 'h700':
            label = next((label for label in required if tail.endswith(' ' + label)), None)
            key = ('alarm' if label == '7000000.rtc' else 'lid' if label == 'Lid Switch' else 'power')
        else:
            label = 'alarm' if tail.endswith('RTC alarm') else 'power' if 'pwrkey' in tail else None
            key = label
        if label:
            if label in seen: return None  # Ambiguous inventory fails bright.
            seen.add(label); counts[key] += sum(map(int, values))
    return counts if seen == required else None


class Host:
    """Everything that touches the device, so the controller can be tested without one."""
    def __init__(self, settings, state_dir='/storage/cubby/state', log=None):
        self.settings = settings
        self.log = log or (lambda message: None)
        self.recovery_reported = False
        # Compatibility only: new sleeps no longer write a durable mute state.
        self.audio_marker = Path(state_dir) / 'power-audio.json'
        self.recovery_pending = False
        self.delay = self.block = None
        self.frozen = []
        self.rtc = None
        self.audio_checked_at = None
        self.audio_reported = False
        self.env = dict(os.environ, LC_ALL='C', XDG_RUNTIME_DIR=RUNTIME_DIR,
                        SWAYSOCK=RUNTIME_DIR + '/sway-ipc.0.sock')

    def run(self, *command, timeout=10):
        return subprocess.run(command, env=self.env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, text=True, timeout=timeout, check=False)

    @staticmethod
    def now():
        return time.clock_gettime(time.CLOCK_BOOTTIME)

    @staticmethod
    def monotonic():
        return time.monotonic()

    def inhibit(self, what, mode):
        # The child reads a pipe from this process, so a crash here releases the lock.
        return subprocess.Popen(['systemd-inhibit', f'--what={what}', f'--mode={mode}', '--who=Cubby',
                                 '--why=Cubby sleep handling', 'cat'], env=self.env, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    @staticmethod
    def release(process):
        if process:
            try:
                process.stdin.close()
                process.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()

    def take_delay_lock(self):
        if not self.delay:
            self.delay = self.inhibit('sleep', 'delay')

    def release_delay_lock(self):
        self.release(self.delay)
        self.delay = None

    def block_power_key(self):
        if not self.block:
            self.block = self.inhibit('handle-power-key', 'block')

    def unblock_power_key(self):
        self.release(self.block)
        self.block = None

    def go_dark(self):
        """True when the display really is off, which is what makes a dark wake possible."""
        self.recovery_pending = False
        try:
            Path(MARKER).write_text('dark\n')
            if self.run('pactl', 'set-sink-mute', '@DEFAULT_SINK@', 'true').returncode:
                return False
            return self.run('swaymsg', 'output * power off').returncode == 0
        except (OSError, ValueError, subprocess.SubprocessError):
            return False

    def light_up(self):
        self.recovery_pending = True
        self.retry_recovery()

    def recovery_failed(self, reason):
        if not self.recovery_reported:
            self.log(f'audio/display restore pending: {reason}; retrying while awake')
            self.recovery_reported = True

    def retry_recovery(self):
        """Retry only while awake; a failed restore must keep its recovery record."""
        if not self.recovery_pending or self.stock_sleeping():
            return
        try:
            display = self.run('swaymsg', 'output * power on')
            if not self.unmute_sink():
                self.recovery_failed('audio unmute not verified')
                return
            if display.returncode:
                self.recovery_failed('display command failed')
                return
            Path(MARKER).unlink(missing_ok=True)
            self.audio_marker.unlink(missing_ok=True)
            self.recovery_pending = False
            self.log('audio/display restored muted=False')
            self.recovery_reported = False
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            self.recovery_failed(str(error))

    def unmute_sink(self):
        """Never touch volume: zero is the user's silent setting."""
        if self.run('pactl', 'set-sink-mute', '@DEFAULT_SINK@', 'false', timeout=AUDIO_TIMEOUT).returncode:
            return False
        result = self.run('pactl', 'get-sink-mute', '@DEFAULT_SINK@', timeout=AUDIO_TIMEOUT)
        return result.returncode == 0 and result.stdout.strip() == 'Mute: no'

    def game_audio_active(self):
        # The hub's video previews are deliberately silent. Old servers omit this
        # field, which must leave their streams alone during a rolling update.
        with urllib.request.urlopen('http://127.0.0.1:8080/api/power-state',
                                    timeout=AUDIO_TIMEOUT) as response:
            state = json.loads(response.read())
        return isinstance(state, dict) and state.get('active_game') is True

    def game_streams(self):
        result = self.run('pactl', '--format=json', 'list', 'sink-inputs', timeout=AUDIO_TIMEOUT)
        if result.returncode:
            raise ValueError('game audio state unavailable')
        streams = json.loads(result.stdout)
        if not isinstance(streams, list) or not all(isinstance(item, dict) for item in streams):
            raise ValueError('invalid game audio state')
        return streams

    def unmute_game_streams(self):
        if not self.game_audio_active():
            return False
        changed = False
        for stream in self.game_streams():
            properties = stream.get('properties')
            index = stream.get('index')
            if (not isinstance(properties, dict) or properties.get('application.name') != 'Cog'
                    or stream.get('corked') is not False or stream.get('mute') is not True
                    or type(index) is not int or index < 0):
                continue
            # Recheck fake suspend before every mutation: its flags can appear
            # while the server or audio service is answering the query.
            if self.stock_sleeping():
                return changed
            if self.run('pactl', 'set-sink-input-mute', str(index), 'false',
                        timeout=AUDIO_TIMEOUT).returncode:
                raise ValueError('game audio unmute failed')
            remaining = next((item for item in self.game_streams() if item.get('index') == index), None)
            if remaining is not None and remaining.get('mute') is not False:
                raise ValueError('game audio unmute not verified')
            changed = True
        return changed

    def awake_audio(self):
        """One check per second, even with a flood of input events. Awake callers only."""
        if self.stock_sleeping():
            return
        now = self.monotonic()
        if self.audio_checked_at is not None and now - self.audio_checked_at < AUDIO_CHECK:
            return
        self.audio_checked_at = now
        self.retry_recovery()
        try:
            result = self.run('pactl', 'get-sink-mute', '@DEFAULT_SINK@', timeout=AUDIO_TIMEOUT)
            if result.returncode or result.stdout.strip() not in ('Mute: yes', 'Mute: no'):
                raise ValueError('audio state unavailable')
            muted = result.stdout.strip() == 'Mute: yes'
            if muted and not self.unmute_sink():
                raise ValueError('audio unmute not verified')
            streams_changed = self.unmute_game_streams()
            if muted or streams_changed or self.audio_reported:
                self.log('awake audio verified unmuted')
            self.audio_reported = False
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            if not self.audio_reported:
                self.log(f'awake audio check pending: {error}; retrying')
                self.audio_reported = True

    @staticmethod
    def stock_sleeping():
        # ROCKNIX fake suspend keeps the CPU running. These flags are set before
        # its suspend actions (including mute) and removed before resume actions.
        return any(Path(marker).exists() for marker in STOCK_SLEEP_MARKERS)

    def recover_from_crash(self):
        """Startup always unmutes; old markers only request display recovery too."""
        if Path(MARKER).exists() or self.audio_marker.exists():
            self.thaw()
            self.light_up()
        else:
            self.awake_audio()

    def session_pids(self):
        pids = []
        for path in glob.glob('/proc/[0-9]*/comm'):
            try:
                name = Path(path).read_text().strip()
            except OSError:
                continue
            if name in FROZEN:
                pids.append(int(path.split('/')[2]))
        return pids

    def freeze(self):
        self.frozen = self.session_pids()
        self.signal_all(self.frozen, signal.SIGSTOP)

    def thaw(self):
        self.signal_all(set(self.frozen) | set(self.session_pids()), signal.SIGCONT)
        self.frozen = []

    @staticmethod
    def signal_all(pids, number):
        for pid in pids:
            try:
                os.kill(pid, number)
            except OSError:
                pass

    def battery(self):
        return read_battery(self.settings['power_supply_dir'])

    def alarm_device(self):
        if self.rtc is None:
            self.rtc = WakeAlarm()
        return self.rtc

    def set_alarm(self, seconds):
        try:
            rtc = self.alarm_device()
            if rtc.kind == 'h700' and self.settings['rtc_wake_verified'] is not True: return False
            return rtc.arm(seconds)
        except (OSError, ValueError):
            return False

    def clear_alarm(self):
        if self.rtc is not None:
            self.rtc.clear()

    def wake_counts(self):
        try:
            rtc = self.alarm_device()
            return parse_wake_counts(Path('/proc/interrupts').read_text(), rtc.kind)
        except (OSError, ValueError):
            return None

    def request_suspend(self):
        try:
            return self.run('systemctl', 'suspend').returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def poweroff(self):
        if self.settings['poweroff_dry_run']:
            return
        self.run('systemctl', 'poweroff')

    @staticmethod
    def idle_allowed():
        """Never sleep on its own during an update, an install, or a device showing on a TV."""
        for status in glob.glob('/sys/class/drm/card*-HDMI-A-*/status'):
            try:
                if Path(status).read_text().strip() == 'connected':
                    return False
            except OSError:
                pass
        if Path('/storage/cubby/updates/pending.json').exists():
            return False
        try:
            with urllib.request.urlopen('http://127.0.0.1:8080/api/power-state', timeout=3) as response:
                return json.loads(response.read()).get('busy') is False
        except (OSError, ValueError):
            return False


AWAKE, ASLEEP, DARK, OFF = 'awake', 'asleep', 'dark', 'off'


class Controller:
    def __init__(self, host, hub, settings, log=lambda message: None, *, timed_wakes=True):
        self.host, self.hub, self.settings, self.log = host, hub, settings, log
        self.timed_wakes = timed_wakes
        self.state = AWAKE
        self.plan = DrainPlan(settings)
        self.activity = host.monotonic()
        self.press_at = None
        self.pressed_in_dark = False
        self.opened_in_dark = False
        self.dark_wake_allowed = lambda: True
        self.idle_requested = False
        self.requested_at = None
        self.asleep_at = None
        self.unblock_at = None
        self.busy_until = 0
        self.can_be_dark = False
        self.slept_at = None
        self.planned = None
        self.counts = None
        self.next_wake = None
        self.poweroff_at = None
        self.external_checked_at = None
        self.on_external = False
        host.take_delay_lock()

    def input_activity(self):
        self.activity = self.host.monotonic()

    def power_pressed(self):
        self.input_activity()
        self.press_at = self.host.monotonic()
        # Suspend is already on its way in either state, so it can't be called off here.
        if self.state in (DARK, ASLEEP):
            self.pressed_in_dark = True

    def lid_opened(self):
        self.input_activity()
        # logind owns lid actions. If re-suspend is already on its way, remember
        # the person for the next resume rather than issuing a competing action.
        if self.state in (DARK, ASLEEP):
            self.opened_in_dark = True

    def prepare_for_sleep(self):
        self.requested_at = None
        if self.state == AWAKE:
            reason = 'idle' if self.idle_requested else 'button' if self.recent_press() else 'system'
            self.idle_requested = False
            self.host.block_power_key()
            self.unblock_at = None
            self.can_be_dark = self.host.go_dark()
            seq = self.hub.publish('sleep', {'reason': reason})
            self.hub.wait_ack(seq, self.settings['event_window_seconds'])
            self.host.freeze()
            self.plan = DrainPlan(self.settings)
            reading = self.host.battery()
            self.log(f'sleep reason={reason} battery={reading}')
            self.next_wake = self.plan.start(reading, self.host.now())
            self.pressed_in_dark = False
            self.opened_in_dark = False
        elif self.state != DARK:
            return
        elif self.pressed_in_dark or self.opened_in_dark:
            self.next_wake = PRESSED_WAKE   # Someone is waiting. Come straight back, lit.
        if self.timed_wakes:
            self.arm(self.next_wake if self.can_be_dark else None)
        self.host.release_delay_lock()
        self.state = ASLEEP
        self.asleep_at = self.host.monotonic()

    def recent_press(self):
        return self.press_at is not None and self.host.monotonic() - self.press_at < POWER_KEY_GRACE

    def arm(self, seconds):
        if not self.timed_wakes:
            return
        self.counts = self.host.wake_counts()
        self.slept_at = self.host.now()
        self.planned = seconds if seconds and self.counts and self.host.set_alarm(seconds) else None
        if seconds and not self.planned:
            self.log('no timed wake: alarm or interrupt counts unavailable')
        if not self.planned:
            self.host.clear_alarm()

    def our_alarm(self):
        """A dark wake needs every sign to agree. Anything else was a person, or unknown."""
        if (not self.timed_wakes or self.planned is None or self.pressed_in_dark
                or self.opened_in_dark or not self.counts):
            return False
        if self.host.now() - self.slept_at < self.planned - WAKE_EARLY_TOLERANCE:
            return False
        counts = self.host.wake_counts()
        return bool(counts and counts['power'] == self.counts['power']
                    and counts.get('lid') == self.counts.get('lid') and counts['alarm'] > self.counts['alarm']
                    and self.dark_wake_allowed())

    def resumed(self):
        self.host.take_delay_lock()
        if self.state == OFF:
            return
        if self.state == ASLEEP and self.our_alarm():
            self.measure()
        elif self.state != AWAKE:
            self.wake('button' if self.pressed_in_dark else 'lid' if self.opened_in_dark else 'other')

    def measure(self):
        reading = self.host.battery()
        # Battery I/O can outlast delivery of a human wake. Reconcile current
        # kernel switch state again before either shutdown or another suspend.
        if not self.our_alarm():
            self.wake('other')
            return
        action, seconds = self.plan.after_wake(reading, self.host.now())
        self.log(f'dark wake battery={reading} action={action} next={seconds}')
        if action == 'poweroff':
            self.power_off()
            return
        self.state = DARK
        self.next_wake = seconds
        self.requested_at = self.host.monotonic()
        if not self.host.request_suspend():
            self.wake('other')

    def power_off(self):
        self.state = OFF
        self.poweroff_at = self.host.monotonic()
        if self.timed_wakes:
            self.host.clear_alarm()
        # Let the session stop cleanly. The display stays off and the sink stays muted.
        self.host.thaw()
        self.log('low battery: powering off')
        self.host.poweroff()

    def wake(self, reason):
        self.state = AWAKE
        self.requested_at = self.asleep_at = self.poweroff_at = None
        if self.timed_wakes:
            self.host.clear_alarm()
        self.host.thaw()
        self.host.light_up()
        self.input_activity()
        self.unblock_at = self.host.monotonic() + POWER_KEY_GRACE
        self.log(f'wake reason={reason}')
        self.hub.publish('wake', {'reason': reason})

    def tick(self):
        now = self.host.monotonic()
        if self.unblock_at is not None and now >= self.unblock_at:
            self.unblock_at = None
            self.host.unblock_power_key()
        # Any step that stalls ends bright, never stuck dark.
        if self.state == ASLEEP and self.asleep_at is not None and now - self.asleep_at > RESUME_TIMEOUT:
            self.log('no resume signal; waking')
            self.host.take_delay_lock()
            self.wake('other')
        elif self.state == DARK and self.requested_at is not None and now - self.requested_at > SUSPEND_START_TIMEOUT:
            self.log('suspend did not start; waking')
            self.wake('other')
        elif self.state == OFF and now - self.poweroff_at > POWEROFF_TIMEOUT:
            self.log('poweroff did not happen; waking')
            self.wake('other')
        elif self.state == AWAKE:
            self.host.awake_audio()
            self.check_idle(now)

    def check_idle(self, now):
        if self.requested_at is not None:
            if now - self.requested_at <= SUSPEND_START_TIMEOUT:
                return
            self.requested_at = None
            self.idle_requested = False
            self.input_activity()
            return
        if not self.settings['sleep_on_external_power']:
            # The fuel gauge is on a slow bus, so don't read it every tick.
            if self.external_checked_at is None or now - self.external_checked_at >= EXTERNAL_CHECK:
                self.external_checked_at = now
                reading = self.host.battery()
                self.on_external = bool(reading and reading.external)
            if self.on_external:
                self.input_activity()
                return
        if now - self.activity < self.settings['idle_seconds'] or now < self.busy_until:
            return
        if not self.host.idle_allowed():
            self.busy_until = now + BUSY_RETRY
            return
        self.log('idle: sleeping')
        self.idle_requested = True
        self.requested_at = now
        if not self.host.request_suspend():
            self.idle_requested = False
            self.requested_at = None
            self.input_activity()


class InputWatcher:
    """Real input from the kernel, below every page, so frozen game packages need nothing."""
    def __init__(self, on_activity, on_power, directory='/dev/input', names='/sys/class/input', *, on_lid_open=None):
        self.on_activity, self.on_power = on_activity, on_power
        self.on_lid_open = on_lid_open
        self.directory, self.names = directory, names
        self.devices = {}
        self.axes = {}

    def dark_wake_allowed(self):
        """A queued lid-open event may lag DBus resume: query the kernel now.

        Capability bit SW_LID, not a model/name heuristic, identifies a lid.
        No-lid devices retain their existing RTC path. Missing evidence or an
        open lid ends bright; this neither consumes evdev events nor suspends.
        """
        try:
            devices = list(Path(self.names).glob('event*'))
            if not devices:
                return False
            for device in devices:
                words = (device / 'device/capabilities/sw').read_text().split()
                bits = [int(word, 16) for word in words]
                if not bits or any(value < 0 for value in bits):
                    return False
                if not bits[-1] & (1 << SW_LID):
                    continue
                fd = os.open(str(Path(self.directory, device.name)), os.O_RDONLY | os.O_NONBLOCK)
                try:
                    switches = array.array('B', [0])
                    # Linux input.h EVIOCGSW(1): _IOC(_IOC_READ, 'E', 0x1b, 1).
                    fcntl.ioctl(fd, 0x8001451b, switches)
                    if not switches[0] & (1 << SW_LID):
                        return False
                finally:
                    os.close(fd)
            return True
        except (OSError, ValueError, UnicodeError):
            return False

    def rescan(self):
        for path in glob.glob(self.directory + '/event*'):
            if path in self.devices:
                continue
            try:
                name = Path(self.names, os.path.basename(path), 'device/name').read_text().strip()
            except OSError:
                name = ''
            if any(word in name for word in IGNORED_INPUT):
                continue
            try:
                self.devices[path] = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                pass

    def drop(self, path):
        fd = self.devices.pop(path, None)
        if fd is not None:
            os.close(fd)
        self.axes = {k: v for k, v in self.axes.items() if k[0] != path}

    @staticmethod
    def axis_range(fd, code):
        try:
            values = array.array('i', [0] * 6)
            fcntl.ioctl(fd, 0x80184540 + code, values)
            return values[2] - values[1]
        except OSError:
            return 0

    def handle(self, path, fd, kind, code, value):
        if kind == EV_KEY and value == 1:
            self.on_activity()
            if code == KEY_POWER:
                self.on_power()
        elif kind == EV_SW and code == SW_LID and value in (0, 1):
            # Both transitions reset idle; opening additionally identifies a
            # human wake, even when its interrupt coincides with an RTC alarm.
            if value == 0 and self.on_lid_open is not None:
                self.on_lid_open()
            else:
                self.on_activity()
        elif kind == EV_ABS:
            # Sticks jitter constantly at rest, so only a real move counts.
            span = self.axis_range(fd, code) if fd is not None else 0
            key = (path, code)
            if key not in self.axes:
                self.axes[key] = value
            elif span <= 2 or abs(value - self.axes[key]) >= span * AXIS_ACTIVITY:
                self.axes[key] = value
                self.on_activity()

    def read_ready(self, timeout):
        paths = {fd: path for path, fd in self.devices.items()}
        ready, _, _ = select.select(list(paths), [], [], timeout) if paths else ([], [], [])
        for fd in ready:
            path = paths[fd]
            try:
                data = os.read(fd, 24 * 64)
            except OSError:
                self.drop(path)
                continue
            for offset in range(0, len(data) - 23, 24):
                _, _, kind, code, value = struct.unpack_from('qqHHi', data, offset)
                self.handle(path, fd, kind, code, value)

    def run(self):
        rescan_at = 0
        while True:
            now = time.monotonic()
            if now >= rescan_at:
                self.rescan()
                rescan_at = now + INPUT_RESCAN
            if self.devices:
                self.read_ready(1)
            else:
                time.sleep(1)


def parse_sleep_signals(lines):
    """Yields True/False from dbus-monitor's text for PrepareForSleep."""
    seen = False
    for line in lines:
        if 'member=PrepareForSleep' in line:
            seen = True
        elif seen and line.strip().startswith('boolean'):
            seen = False
            yield line.strip().endswith('true')


def watch_sleep_signals(events):
    process = subprocess.Popen(['dbus-monitor', '--system', "type='signal',interface='org.freedesktop.login1.Manager',"
                                "member='PrepareForSleep'"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    for going in parse_sleep_signals(process.stdout):
        events.put('prepare' if going else 'resumed')
    events.put('signals-lost')


def file_logger(state_dir):
    path = Path(state_dir) / LOG_FILE

    def log(message):
        line = f'{time.strftime("%Y-%m-%dT%H:%M:%S%z")} {message}'
        print('Cubby power:', line, flush=True)
        try:
            if path.exists() and path.stat().st_size > LOG_LIMIT:
                path.replace(path.with_suffix('.previous.log'))
            with path.open('a') as stream:
                stream.write(line + '\n')
        except OSError:
            pass
    return log


def deep_sleep_available():
    """Stock fake suspend has its own flow, and a dark wake means nothing there."""
    try:
        return '[deep]' in Path('/sys/power/mem_sleep').read_text()
    except OSError:
        return False


def collect_power_capabilities():
    # Loaded by exact sibling path: network.py also loads this module standalone,
    # outside the chroot and without a package import path.
    spec = importlib.util.spec_from_file_location('cubby_power_evidence', Path(__file__).with_name('commissioning.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    def command(*args):
        return subprocess.run(args, check=True, capture_output=True, text=True, timeout=5).stdout
    return module.collect_power_capabilities(Path, command)


def hardware_other_available():
    """Only positive native hardware-route evidence permits ordinary lifecycle.

    This does NOT permit timed/dark wakes. Missing evidence, fake suspend and
    conflicting native configuration retain the stock-owned audio-only path.
    """
    try:
        return collect_power_capabilities().get('route') == 'hardware_other'
    except (OSError, UnicodeError, ValueError, subprocess.SubprocessError):
        return False


def watch_audio(host):
    """Keep the audio policy when stock sleep owns all power handling."""
    while True:
        host.awake_audio()
        time.sleep(1)


def run(hub, state_dir):
    """Runs for the life of the session. If anything here fails, stock ROCKNIX sleep remains."""
    settings = load_settings(state_dir)
    log = file_logger(state_dir)
    host = Host(settings, state_dir, log)
    host.recover_from_crash()
    timed_wakes = deep_sleep_available()
    if not timed_wakes and not hardware_other_available():
        log('hardware sleep route unavailable; leaving stock behaviour')
        # No inhibitors or sleep hooks: flags guard stock fake suspend, and
        # hardware suspend pauses this loop naturally.
        return watch_audio(host)
    events = queue.Queue()
    threading.Thread(target=watch_sleep_signals, args=(events,), daemon=True).start()
    time.sleep(1)   # Let the monitor subscribe before taking the lock it serves.
    controller = (Controller(host, hub, settings, log) if timed_wakes else
                  Controller(host, hub, settings, log, timed_wakes=False))
    watcher = InputWatcher(lambda: events.put('input'), lambda: events.put('power'),
                           on_lid_open=lambda: events.put('lid-open'))
    controller.dark_wake_allowed = watcher.dark_wake_allowed
    threading.Thread(target=watcher.run, daemon=True).start()
    log(f'started idle={settings["idle_seconds"]}s')
    handlers = {'prepare': controller.prepare_for_sleep, 'resumed': controller.resumed,
                'input': controller.input_activity, 'power': controller.power_pressed,
                'lid-open': controller.lid_opened}
    while True:
        try:
            event = events.get(timeout=1)
        except queue.Empty:
            event = None
        try:
            if event == 'signals-lost':
                log('sleep signals lost; leaving stock behaviour')
                if controller.state != AWAKE:
                    controller.wake('other')
                host.release_delay_lock()
                host.unblock_power_key()
                break
            if event:
                handlers[event]()
            controller.tick()
        except Exception as error:  # A bug here must never leave the screen off.
            log(f'error: {error!r}')
            if controller.state != AWAKE:
                controller.wake('other')
    watch_audio(host)
