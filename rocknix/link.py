"""The handheld's end of Cubby Link: a pipe, and nothing more.

It keeps listening to the relay (https://bouncebyte.dev) while the page changes,
so nothing is missed as the child moves between the hub and games, and posts what
the page hands it. It never sees a pairing secret and cannot read what it carries;
`runtime/core/link.js` in the page decides everything.
"""
import json
import re
import secrets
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


urllib = _LazyModule('urllib', ('error', 'request'))


def _default_urlopen(*args, **kwargs):
    return urllib.request.urlopen(*args, **kwargs)

ROOM = re.compile(r'^[0-9a-f]{32}$')
MEMBER = re.compile(r'^[0-9a-f]{16}$')
RELAY = re.compile(r'^(https://[a-z0-9.-]+(:\d+)?|http://127\.0\.0\.1:\d+)$')
MAX_EVENTS = 200
MAX_ROOMS = 16
MAX_POST = 16384       # the relay's own limit
READ_SECONDS = 35      # it sends a heartbeat every 15, so this is a dead line
STEADY_SECONDS = 60


class Refused(Exception):
    """The relay answered, and the answer was no."""
    def __init__(self, status, retry):
        super().__init__(f'Relay refused: {status}')
        self.status, self.retry = status, retry


def refusal(error):
    """(status, seconds to wait at least) for an HTTP error; (None, 0) for anything else."""
    status = getattr(error, 'code', None)
    if not isinstance(status, int):
        return None, 0
    try:
        retry = min(max(int(error.headers.get('Retry-After') or 0), 0), 86400)
    except (AttributeError, TypeError, ValueError):
        retry = 0
    return status, retry


class Link:
    def __init__(self, opener=_default_urlopen, wait=threading.Event.wait):
        self.boot = secrets.token_hex(8)
        self.opener, self.wait = opener, wait
        self.available = True
        self.changed = threading.Condition()
        self.events, self.seq = [], 0
        self.me, self.relay = None, None
        self.rooms = {}        # room -> {'stop': Event, 'open': bool, 'heard': when the other side last spoke}

    # --- events for the page ---
    def emit(self, event):
        with self.changed:
            self.seq += 1
            self.events = (self.events + [{'seq': self.seq, **event}])[-MAX_EVENTS:]
            self.changed.notify_all()

    def read(self, boot, after, timeout):
        """Events after `after`. A cursor from an earlier run of this process starts over."""
        if boot != self.boot:
            after = 0
        deadline = time.monotonic() + timeout
        with self.changed:
            while True:
                events = [event for event in self.events if event['seq'] > after]
                remaining = deadline - time.monotonic()
                if events or remaining <= 0:
                    return {'boot': self.boot, 'seq': events[-1]['seq'] if events else after, 'events': events}
                self.changed.wait(remaining)

    # --- the relay ---
    def set_rooms(self, me, rooms, relay):
        """Listen to exactly these rooms. Says where each stands, for a page that has just opened."""
        if not MEMBER.match(me or '') or len(rooms) > MAX_ROOMS or any(not ROOM.match(room) for room in rooms):
            raise ValueError('Invalid rooms')
        if rooms and not RELAY.match(relay or ''):
            raise ValueError('Invalid relay')
        with self.changed:
            same = (me, relay) == (self.me, self.relay)
            for room in [room for room in self.rooms if not same or room not in rooms]:
                self.rooms.pop(room)['stop'].set()
            self.me, self.relay = me, relay
            for room in rooms:
                if room not in self.rooms:
                    entry = self.rooms[room] = {'stop': threading.Event(), 'open': False, 'heard': None}
                    threading.Thread(target=self.listen, args=(room, entry, me, relay), daemon=True).start()
            now = time.monotonic()
            return {room: {'open': entry['open'],
                           'heard': None if entry['heard'] is None else int((now - entry['heard']) * 1000)}
                    for room, entry in self.rooms.items()}

    def listen(self, room, entry, me, relay):
        fails = 0
        while not entry['stop'].is_set():
            began, status, retry = time.monotonic(), None, 0
            try:
                with self.opener(f'{relay}/{room}', timeout=READ_SECONDS) as reply:
                    self.follow(room, entry, me, reply)
            except Exception as error:   # the relay hangs up mid-line every five minutes; this thread must outlive anything
                status, retry = refusal(error)
            if entry['stop'].is_set():
                return
            if entry['open']:
                entry['open'] = False
                self.emit({'type': 'close', 'room': room})
            # The usual hang-up: come straight back. Anything else, ever slower, but no network at all is
            # only this device's trouble, so notice quickly when it returns.
            fails = 0 if time.monotonic() - began > STEADY_SECONDS else fails + 1
            pause = max(retry, min(60 if status else 15, 2 * 2 ** min(fails - 1, 10))) if fails else 0.2
            self.wait(entry['stop'], pause * (1 + secrets.randbelow(250) / 1000) + (0 if fails else secrets.randbelow(800) / 1000))

    def follow(self, room, entry, me, reply):
        """Read one event stream until it ends. Each message is one `data:` line."""
        while True:
            line = reply.readline(MAX_POST + 64)
            if not line or entry['stop'].is_set():
                return
            if not entry['open']:
                entry['open'] = True
                self.emit({'type': 'open', 'room': room})
            if line.startswith(b'data:'):
                sender, _, data = line[5:].strip().decode('ascii', 'replace').partition('.')
                if data and MEMBER.match(sender) and sender != me:   # what this device posts comes back to it
                    entry['heard'] = time.monotonic()
                    self.emit({'type': 'message', 'room': room, 'data': data})

    def send(self, room, data):
        if room not in self.rooms:
            raise ValueError('Unknown room')
        if not isinstance(data, str) or not data or len(data) + 17 > MAX_POST:
            raise ValueError('Invalid data')
        request = urllib.request.Request(f'{self.relay}/{room}', method='POST', headers={'Content-Type': 'text/plain'},
                                         data=f'{self.me}.{data}'.encode())
        try:
            with self.opener(request, timeout=10) as reply:
                reply.read(1024)
        except urllib.error.HTTPError as error:
            raise Refused(*refusal(error)) from None

    def request(self, action, body):
        """One page request. Raises ValueError for anything malformed."""
        if not isinstance(body, dict):
            raise ValueError('Invalid request')
        if action == 'rooms':
            return {'rooms': self.set_rooms(body.get('me'), body.get('rooms') or [], body.get('relay'))}
        if action == 'send':
            self.send(body.get('room'), body.get('data'))
            return {}
        raise ValueError('Unknown action')
