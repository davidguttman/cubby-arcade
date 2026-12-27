"""Opt-in handheld fault recorder. No stdout, text logs, hardware IDs or user input."""
import base64
import json
import os
import re
import secrets
import threading
import time
from pathlib import Path

from .diagnostic_schema import EVENTS, LIMIT, valid_snapshot

ENDPOINT = 'https://cubby-diagnostics.spa.sh/v1/snapshot'
PROBE = {e for e in EVENTS if e.startswith(('audio-', 'js-', 'trash-'))} | {'pulse', 'ui-delay', 'pad-read-error', 'pad-lost', 'pad-returned', 'pad-wait'}
DAY = 86400


def upload(key, snapshot):
    # Never follow a redirect carrying the unit's private report or code.
    from http.client import HTTPSConnection
    from urllib.parse import urlsplit
    url = urlsplit(ENDPOINT)
    conn = HTTPSConnection(url.hostname, timeout=8)
    try:
        conn.request('POST', url.path, json.dumps(snapshot, separators=(',', ':')),
                     {'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        if conn.getresponse().status != 204:
            raise OSError('Report not accepted')
    finally:
        conn.close()


def memory():
    try:
        for line in Path('/proc/meminfo').read_text().splitlines():
            if line.startswith('MemAvailable:'):
                return min(65536, int(line.split()[1]) // 1024)
    except (OSError, IndexError, ValueError):
        pass
    return None


class Diagnostics:
    def __init__(self, data, model, version, *, send=upload, clock=time.time, background=True):
        self.path = data / 'diagnostics.json'
        self.send, self.clock, self.background = send, clock, background
        self.model, self.version = model or 'unknown', version
        self.lock = threading.RLock()
        self.session = self.code = None
        self.area = 'boot'
        self.events = []
        self.last_pulse = None
        self.missing = False
        self.dirty = self.clear_failed = False
        try:
            with self.path.open('rb') as stream:
                stored = json.loads(stream.read(8193))
            code, events = stored['code'], stored['events']
            if (not re.fullmatch('[A-Z2-7]{20}', code) or not valid_snapshot(self._snapshot(events))):
                return
        except (ValueError, KeyError, OSError, TypeError, RecursionError):
            return
        self.events = events
        self._start(code, 'startup')

    def _snapshot(self, rows):
        return {'version': self.version, 'model': self.model, 'events': rows}

    def _start(self, code, event):
        self.code, self.session = code, secrets.token_hex(24)
        self.delivery, self.next_try, self.failures = 'pending', 0, 0
        self.refresh_after = 0
        self.stop = threading.Event()
        self.record(event)
        if self.background:
            threading.Thread(target=self._run, args=(self.stop,), daemon=True).start()

    def _save(self):
        temp = self.path.with_suffix('.tmp')
        try:
            with open(temp, 'x') as f:
                os.fchmod(f.fileno(), 0o600)
                json.dump({'code': self.code, 'events': self.events}, f, separators=(',', ':'))
            temp.replace(self.path)
            self.dirty = False
        finally:
            temp.unlink(missing_ok=True)

    def set_enabled(self, enabled):
        with self.lock:
            if enabled == bool(self.session) and not self.clear_failed:
                return
            if enabled:
                code = base64.b32encode(secrets.token_bytes(13)).decode()[:20]
                self.code = code
                self._save()  # Do not say yes or start a worker if consent cannot be saved.
                self.clear_failed = False
                self._start(code, 'enabled')
            else:
                self.stop.set()
                self.code = self.session = self.last_pulse = None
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
            return {'enabled': True, 'code': self.code, 'delivery': self.delivery}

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

    def tick(self, stop=None):
        with self.lock:
            if not self.session or (stop and stop.is_set()):
                return
            now = int(self.clock())
            if self.last_pulse is not None and not self.missing and now - self.last_pulse >= 15:
                self.missing = True
                self.record('no-pulse')
            rows = [e for e in self.events if now - DAY < e[0] <= now]
            if len(rows) != len(self.events):
                self.events, self.dirty = rows, True
            if self.dirty:
                try:
                    self._save()
                except OSError:
                    pass  # Fault recording must never take down the game.
                if self.delivery == 'sent':
                    self.delivery = 'pending'
            # A quiet unit only refreshes after 30 minutes (the service is memory-only).
            if not rows or now < self.next_try or (self.delivery == 'sent' and now < self.refresh_after):
                return
            snapshot = self._snapshot(rows)
            if not valid_snapshot(snapshot):
                return
            code = self.code
        # Keep gameplay, consent and page heartbeats independent of network latency.
        try:
            self.send(code, snapshot)
            ok = True
        except Exception:
            ok = False
        with self.lock:
            if self.code != code:
                return
            self.failures = 0 if ok else min(6, self.failures + 1)
            self.delivery = ('pending' if self.dirty else 'sent') if ok else 'retry'
            self.refresh_after = now + 1800
            self.next_try = now + (10 if ok else min(300, 5 * 2**self.failures))
