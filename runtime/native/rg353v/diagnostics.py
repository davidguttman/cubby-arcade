"""Local-only handheld fault recorder. No network, text logs, hardware IDs or user input."""
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from .diagnostic_schema import EVENTS, LIMIT, valid_snapshot

PROBE = {e for e in EVENTS if e.startswith(('audio-', 'js-', 'trash-'))} | {'pulse', 'ui-delay', 'pad-read-error', 'pad-lost', 'pad-returned', 'pad-wait'}
DAY = 86400


def memory():
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return min(65536, int(line.split()[1]) // 1024)
    except (OSError, IndexError, ValueError):
        pass
    return None


class Diagnostics:
    def __init__(self, data, model, version, *, clock=time.time, background=True):
        self.path = data / 'diagnostics.json'
        self.clock, self.background = clock, background
        self.model, self.version = model or 'unknown', version
        self.lock = threading.RLock()
        self.session = None
        self.area = 'boot'
        self.events = []
        self.last_pulse = None
        self.missing = False
        self.dirty = self.clear_failed = False
        # An interrupted write can leave the old upload code in this file.
        # It was never committed; never load it or let it block migration.
        try:
            self.path.with_suffix('.tmp').unlink(missing_ok=True)
        except OSError:
            pass
        try:
            with self.path.open('rb') as stream:
                raw = stream.read(8193)
            if len(raw) > 8192:
                return
            stored = json.loads(raw)
            if not isinstance(stored, dict):
                return
            legacy = stored.keys() == {'code', 'events'}
            if legacy:
                if not re.fullmatch('[A-Z2-7]{20}', stored['code']):
                    return
            elif stored.keys() != {'enabled', 'events'} or stored['enabled'] is not True:
                return
            if not valid_snapshot(self._snapshot(stored['events'])):
                return
        except (ValueError, OSError, TypeError, RecursionError):
            return
        self.events = stored['events']
        # Replace the 0.76/0.77 credential before returning. Those releases
        # require a code, so a rollback cannot restart automatic uploads.
        self.dirty = legacy
        self._start('startup')
        self.tick()

    def _snapshot(self, rows):
        return {'version': self.version, 'model': self.model, 'events': rows}

    def snapshot(self):
        """A detached report for an adult's request, never a live view of the log."""
        with self.lock:
            if not self.session:
                return None
            self._expire(int(self.clock()))
            report = self._snapshot([row.copy() for row in self.events])
            return report if valid_snapshot(report) else None

    def _start(self, event):
        self.session = secrets.token_hex(24)
        self.stop = threading.Event()
        self.record(event)
        if self.background:
            threading.Thread(target=self._run, args=(self.stop,), daemon=True).start()

    def _save(self):
        temp = self.path.with_suffix('.tmp')
        try:
            with open(temp, 'x') as f:
                os.fchmod(f.fileno(), 0o600)
                json.dump({'enabled': True, 'events': self.events}, f, separators=(',', ':'))
            temp.replace(self.path)
            self.dirty = False
        finally:
            temp.unlink(missing_ok=True)

    def set_enabled(self, enabled):
        with self.lock:
            if enabled == bool(self.session) and not self.clear_failed:
                return
            if enabled:
                self._save()  # Do not say yes or start a worker if consent cannot be saved.
                self.clear_failed = False
                self._start('enabled')
            else:
                self.stop.set()
                self.session = self.last_pulse = None
                self.events = []
                self.missing = self.dirty = False
                try:
                    self.path.unlink(missing_ok=True)
                    self.clear_failed = False
                except OSError:
                    self.clear_failed = True

    def status(self):
        with self.lock:
            if not self.session:
                return {'enabled': False, 'clearFailed': True} if self.clear_failed else {'enabled': False}
            return {'enabled': True}

    def page(self, area):
        with self.lock:
            self.area = area
            self.last_pulse, self.missing = None, False

    def record(self, event):
        if not self.session:
            return
        with self.lock:
            if not self.session:
                return
            now = int(self.clock())
            if event == 'pulse':
                self.last_pulse = now
                if not self.missing:
                    return
                self.missing, event = False, 'pulse-returned'
            if event not in EVENTS:
                return
            if self.events and self.events[-1][:3] == [now, event, self.area]:
                return
            self.events = self.events[-(LIMIT-1):] + [[now, event, self.area, memory()]]
            self.dirty = True

    def _run(self, stop):
        while not stop.wait(1):
            self.tick(stop)

    def _expire(self, now):
        rows = [e for e in self.events if now - DAY < e[0] <= now]
        if len(rows) != len(self.events):
            self.events, self.dirty = rows, True

    def tick(self, stop=None):
        with self.lock:
            if not self.session or (stop and stop.is_set()):
                return
            now = int(self.clock())
            if self.last_pulse is not None and not self.missing and now - self.last_pulse >= 15:
                self.missing = True
                self.record('no-pulse')
            self._expire(now)
            if self.dirty:
                try:
                    self._save()
                except OSError:
                    pass  # Fault recording must never take down the game.
