"""One ephemeral, bearer-protected snapshot per Cubby. Run behind the TLS proxy."""
import hashlib
import http.server
import json
import re
import threading
import time
from collections import OrderedDict

from runtime.native.rg353v.diagnostic_schema import valid_snapshot

MAX_BYTES = 8192
MAX_UNITS = 1000
TTL = 24 * 60 * 60
REQUESTS_PER_SECOND = 60
MAX_CONNECTIONS = 16


def unique_object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError('Duplicate field')
    return value


class Handler(http.server.BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        # No access logs, even for malformed request lines.
        pass

    def reply(self, status, body=b''):
        self.send_response(status)
        self.send_header('Cache-Control', 'no-store')
        if status != 204:
            self.send_header('Content-Length', str(len(body)))
        if body:
            self.send_header('Content-Type', 'application/json')
        self.end_headers()
        if body:
            self.wfile.write(body)

    def send_error(self, code, *args, **kwargs):
        self.reply(code)

    def upload(self):
        if (self.headers.get('Content-Type', '').lower() != 'application/json'
                or 'Content-Encoding' in self.headers or 'Transfer-Encoding' in self.headers):
            return 415, None
        lengths = self.headers.get_all('Content-Length', [])
        if len(lengths) != 1 or not re.fullmatch('[0-9]{1,10}', lengths[0]):
            return 400, None
        size = int(lengths[0])
        if size > MAX_BYTES:
            return 413, None
        raw = self.rfile.read(size)
        try:
            value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique_object)
            if len(raw) == size and valid_snapshot(value):
                # Never retain the original input, even on success.
                return 200, json.dumps(value, separators=(',', ':')).encode()
        except (ValueError, RecursionError):
            pass
        return 400, None

    def request_snapshot(self):
        if self.path == '/health' and self.command == 'GET':
            return self.reply(200, b'{"ok":true}')
        if self.path != '/v1/snapshot':
            return self.reply(404)
        if not self.server.admit():
            return self.reply(429)
        auth = self.headers.get_all('Authorization', [])
        if len(auth) != 1 or not re.fullmatch('Bearer [A-Z2-7]{20}', auth[0]):
            return self.reply(401)
        key = hashlib.sha256(auth[0][7:].encode()).digest()
        snapshot = None
        if self.command == 'POST':
            status, snapshot = self.upload()
            if snapshot is None:
                return self.reply(status)
        self.reply(*self.server.exchange(self.command, key, snapshot))

    do_GET = do_POST = do_DELETE = request_snapshot


class Receiver(http.server.ThreadingHTTPServer):
    def __init__(self, address, clock=time.monotonic):
        super().__init__(address, Handler)
        self.clock = clock
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.lock = threading.Lock()
        self.window = self.clock()
        self.requests = 0
        self.snapshots = OrderedDict()

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        # Do not print transport errors, request data, or addresses to stderr.
        pass

    def admit(self):
        # Service-wide: no IP tracking or trust in forwarded addresses.
        with self.lock:
            now = self.clock()
            if now >= self.window + 1:
                self.window, self.requests = now, 0
            self.requests += 1
            return self.requests <= REQUESTS_PER_SECOND

    def prune(self, now):
        while self.snapshots and next(iter(self.snapshots.values()))[0] <= now:
            self.snapshots.popitem(last=False)

    def service_actions(self):
        # serve_forever runs this periodically, including when idle.
        with self.lock:
            self.prune(self.clock())

    def exchange(self, method, key, snapshot):
        with self.lock:
            now = self.clock()
            self.prune(now)
            if method == 'GET':
                return (200, self.snapshots[key][1]) if key in self.snapshots else (404,)
            if method == 'DELETE':
                self.snapshots.pop(key, None)
            else:
                if key not in self.snapshots and len(self.snapshots) >= MAX_UNITS:
                    return (503,)
                self.snapshots[key] = (now + TTL, snapshot)
                self.snapshots.move_to_end(key)
            return (204,)


if __name__ == '__main__':
    # Private container port only. TLS termination and request deadlines belong at the proxy.
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--bind', default='127.0.0.1')
    with Receiver((parser.parse_args().bind, 8080)) as server:
        server.serve_forever()
