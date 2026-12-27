"""Handheld Bluetooth policy. Only the native helper touches BlueZ or Pulse.

One worker owns the device and files. The request thread can enqueue one
adult action or read the last snapshot even while BlueZ is pairing.
"""
import json
from pathlib import Path
import re
import tempfile
import threading
import time

ADDRESS = re.compile(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')
SLEEP_FLAGS = ('/run/cubby-power-dark', '/var/run/power-fake-suspend-active.flag',
               '/var/run/lid-closed.flag')


def sleeping():
    return any(Path(flag).exists() for flag in SLEEP_FLAGS)


class Headphones:
    def __init__(self, state, radio, audio):
        self.path = Path(state) / 'headphones.json'
        self.reset_path = Path(state).parent / 'headphones-reset.json'
        self.reset_pending = self.reset_path.is_file()
        self.radio, self.audio = radio, audio
        self.saved, self.nearby = {}, {}
        self.preferred = self.active = self.error = None
        self.pairing = None
        self.retry_at = 0
        self.pending = None
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stopped = False
        try:
            data = json.loads(self.path.read_bytes())
            self.saved = {k: v for k, v in data['saved'].items()
                          if ADDRESS.fullmatch(k) and isinstance(v, str)}
            pairing = data.get('pairing')
            if isinstance(pairing, str) and ADDRESS.fullmatch(pairing):
                self.pairing = pairing
            if data.get('preferred') in self.saved:
                self.preferred = data['preferred']
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            pass
        self.status = self._snapshot()

    def _save(self, saved, preferred, pairing=None):
        with tempfile.NamedTemporaryFile('w', dir=self.path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                json.dump({'saved': saved, 'preferred': preferred, 'pairing': pairing}, stream)
                stream.close()
                temp.replace(self.path)
            finally:
                temp.unlink(missing_ok=True)
        self.saved, self.preferred, self.pairing = saved, preferred, pairing

    def _snapshot(self):
        devices = [{'address': addr, 'name': name, 'paired': addr in self.saved}
                   for addr, name in {**self.saved, **self.nearby}.items()]
        return {'devices': devices, 'preferred': self.preferred,
                'active': self.active, 'error': self.error}

    def dispatch(self, request):
        if not isinstance(request, dict):
            raise ValueError('invalid_request')
        action, address = request.get('action'), request.get('address')
        if action in ('pair', 'connect', 'forget'):
            if (set(request) != {'action', 'address'} or not isinstance(address, str)
                    or not ADDRESS.fullmatch(address)):
                raise ValueError('invalid_request')
        elif action not in ('scan', 'speaker', 'status') or set(request) != {'action'}:
            raise ValueError('invalid_request')
        with self.lock:
            if action != 'status':
                if self.pending or self.reset_pending or self.pairing:
                    raise ValueError('busy')
                if address and not any(d['address'] == address and d['paired'] == (action != 'pair')
                                       for d in self.status['devices']):
                    raise ValueError('invalid_request')
                self.pending = action, address
                self.wake.set()
            return {**self.status, 'busy': self.pending[0] if self.pending else None}

    def _finish_reset(self):
        # Forget is idempotent: a lost radio or another power cycle can
        # interrupt this at any point, without ever reviving the old names.
        try:
            addresses = json.loads(self.reset_path.read_bytes())
            if isinstance(addresses, list):
                self.radio.enable()
                for address in addresses:
                    if isinstance(address, str) and ADDRESS.fullmatch(address):
                        self.radio.forget(address)
            self.reset_path.unlink(missing_ok=True)
        except OSError:
            self.error = 'unavailable'
            return
        except ValueError:
            self.reset_path.unlink(missing_ok=True)
        self.reset_pending = False
        self.error = None

    def _recover_pair(self):
        # Power may have gone away after BlueZ bonded but before we committed
        # its name. Never adopt anyone else's stock ROCKNIX pairings.
        self.radio.enable()
        paired = self.radio.paired()
        saved = self.saved.copy()
        if self.pairing in paired:
            saved[self.pairing] = paired[self.pairing]
        self.nearby.pop(self.pairing, None)
        self._save(saved, self.preferred)
        self.error = None

    def _set_active(self, address):
        # The speaker may already be playing while BlueZ spends seconds
        # reconnecting, disconnecting or forgetting the previous headset.
        if self.active != address:
            self.active = address
            with self.lock:
                self.status = self._snapshot()

    def _route(self):
        try:
            self._set_active(self.audio.route(self.preferred))
        except OSError:
            self._set_active(None)
            self.error = 'audio_failed'
            return
        if self.error == 'audio_failed' or (self.active and self.error == 'connect_failed'):
            self.error = None

    def _connect(self):
        # A BlueZ connection alone is not proof of an audio route. The sink
        # can appear a few seconds later, even after a connect error.
        try:
            self.radio.enable()
            self.radio.connect(self.preferred)
        except OSError:
            self.error = 'connect_failed'
        self.retry_at = time.monotonic() + 30
        if not sleeping():
            self._route()

    def _manual(self, action, address):
        self.error = None
        if action == 'scan':
            self.nearby = {}
            self.radio.enable()
            self.nearby = {k: v for k, v in self.radio.scan().items() if k not in self.saved}
            return
        if action == 'forget':
            self.radio.enable()
            # Preserve the bond and last speaker level for a retry if there
            # is no local sink yet (e.g. PipeWire is restarting on wake).
            if self.preferred == address:
                self._set_active(self.audio.route(None))
            self.radio.forget(address)
            saved = self.saved.copy()
            del saved[address]
            self._save(saved, self.preferred if address != self.preferred else None)
            self._route()
            self.audio.forget(address)
            return

        previous = self.preferred
        if action == 'pair':
            # Capture the existing speaker level before WirePlumber sees the new device.
            self._route()
            self.radio.enable()
            self._save(self.saved, self.preferred, pairing=address)
            try:
                self.radio.pair(address)
            except OSError:
                self._save(self.saved, self.preferred)
                raise
            self._save({**self.saved, address: self.nearby[address]}, address)
            del self.nearby[address]
        else:
            self._save(self.saved, address)  # None explicitly selects the speaker.
        # Sample any final volume press and move the live stream before
        # disconnecting (which destroys the old sink).
        self._route()
        if previous and previous != address:
            try:
                self.radio.disconnect(previous)
            except OSError:
                pass  # Already out of range, or BlueZ down. Still restore the local route.
        if address and self.active != address:
            self._connect()

    def step(self):
        if sleeping():
            return
        with self.lock:
            job = self.pending
        try:
            if self.reset_pending:
                self._finish_reset()
            elif self.pairing:
                self._recover_pair()
            elif job:
                self._manual(*job)
            elif self.saved:
                self._route()
                if self.preferred and not self.active and time.monotonic() >= self.retry_at:
                    self._connect()
        except OSError:
            if job and job[0] != 'speaker':
                self.error = job[0] + '_failed'
            else:
                self.error = 'unavailable' if self.pairing or self.reset_pending else 'audio_failed'
        with self.lock:
            if job:
                self.pending = None
            self.status = self._snapshot()

    def _run(self):
        while not self.stopped:
            self.wake.clear()
            self.step()
            # No radio or audio polling on a Cubby without saved headphones.
            if self.reset_pending or self.pairing:
                self.wake.wait(30)
            else:
                self.wake.wait(2 if self.saved or self.pending else None)

    def start(self):
        threading.Thread(target=self._run, name='headphones', daemon=True).start()

    def stop(self):
        self.stopped = True
        self.wake.set()
