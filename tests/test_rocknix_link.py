"""The handheld's link pipe carries what the page tells it to, and nothing else."""
import email.message
import http.client
import io
import json
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from rocknix import link
from rocknix.server import State, make_server

ROOT = Path(__file__).resolve().parents[1]
ROOM, OTHER, ME, PEER = 'a' * 32, 'b' * 32, '1' * 16, '2' * 16
RELAY = 'https://relay.test'


def refused(status, retry=None):
    headers = email.message.Message()
    if retry is not None:
        headers['Retry-After'] = str(retry)
    return urllib.error.HTTPError(RELAY, status, 'no', headers, io.BytesIO(b''))


class Stream:
    """An event stream fed by the test. An exception in it is how the relay hangs up."""
    def __init__(self):
        self.lines = queue.Queue()

    def feed(self, *lines):
        for line in lines:
            self.lines.put(line)
        return self

    def readline(self, limit):
        line = self.lines.get(timeout=5)
        if isinstance(line, Exception):
            raise line
        return line[:limit]

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class Relay:
    """Stands in for urlopen: each connection to a room takes its next answer."""
    def __init__(self):
        self.gets, self.posts, self.answers, self.post_error = [], [], {}, None

    def __call__(self, request, timeout=None):
        if isinstance(request, str):
            self.gets.append((request, timeout))
            answers = self.answers.get(request.rsplit('/', 1)[1]) or []
            answer = answers.pop(0) if answers else Stream()
            if isinstance(answer, Exception):
                raise answer
            return answer
        if self.post_error:
            raise self.post_error
        self.posts.append((request.full_url, request.get_method(), request.data.decode()))
        return io.BytesIO(b'')


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.relay, self.waits, self.go = Relay(), [], threading.Semaphore(0)

        def wait(stop, seconds):
            self.waits.append(seconds)
            self.go.acquire(timeout=5)
        self.link = link.Link(opener=self.relay, wait=wait)
        self.addCleanup(self.go.release, 50)
        self.addCleanup(lambda: self.link.set_rooms(ME, [], RELAY))

    def events(self, count, after=0):
        """The first `count` events after a cursor, without their numbers."""
        found = []
        while len(found) < count:
            reply = self.link.read(self.link.boot, after, 2)
            self.assertTrue(reply['events'], found)
            found, after = found + reply['events'], reply['seq']
        return [{k: v for k, v in event.items() if k != 'seq'} for event in found]

    def test_what_others_post_reaches_the_page_and_our_own_echo_does_not(self):
        stream = Stream().feed(b':ok\n', b'\n', f'data: {ME}.mine\n'.encode(), b'\n', b':heartbeat\n', b'data: nonsense\n',
                               b'data: \xff\xfe.x\n', f'data: {PEER}.sealed\n'.encode(), b'\n')
        self.relay.answers[ROOM] = [stream]
        self.assertEqual(list(self.link.set_rooms(ME, [ROOM], RELAY)), [ROOM])
        self.assertEqual(self.events(2), [{'type': 'open', 'room': ROOM}, {'type': 'message', 'room': ROOM, 'data': 'sealed'}])
        self.assertEqual(self.relay.gets, [(f'{RELAY}/{ROOM}', link.READ_SECONDS)])
        # A later page asking again is told the line is open and how long ago the phone spoke.
        now = self.link.set_rooms(ME, [ROOM], RELAY)[ROOM]
        self.assertTrue(now['open'])
        self.assertLess(now['heard'], 2000)
        self.assertEqual(len(self.relay.gets), 1)
        self.assertEqual(self.link.request('send', {'room': ROOM, 'data': 'back'}), {})
        self.assertEqual(self.relay.posts, [(f'{RELAY}/{ROOM}', 'POST', f'{ME}.back')])

    def test_a_hang_up_is_followed_by_a_new_connection_at_once_only_when_the_last_one_held(self):
        clock = [0.0]
        streams = [Stream(), Stream(), Stream()]
        self.relay.answers[ROOM] = list(streams)
        with patch('rocknix.link.time.monotonic', lambda: clock[0]):
            self.link.set_rooms(ME, [ROOM], RELAY)
            streams[0].feed(b':ok\n')
            self.events(1)
            clock[0] = 300.0
            streams[0].feed(http.client.IncompleteRead(b''))
            self.assertEqual(self.events(2), [{'type': 'open', 'room': ROOM}, {'type': 'close', 'room': ROOM}])
            self.go.release()
            streams[1].feed(b':ok\n', b'')
            self.assertEqual([event['type'] for event in self.events(4)], ['open', 'close', 'open', 'close'])
            self.go.release()
            streams[2].feed(b':ok\n', ConnectionResetError())
            self.events(6)
            self.until(lambda: len(self.waits) == 3)
        self.assertLess(self.waits[0], 1.1)
        self.assertTrue(2 <= self.waits[1] < 2.6 and 4 <= self.waits[2] < 5.1, self.waits)

    def until(self, check):
        for _ in range(200):
            if check():
                return
            threading.Event().wait(0.01)
        self.fail('timed out')

    def test_refusals_are_waited_out_and_no_network_is_noticed_soon(self):
        self.relay.answers[ROOM] = [refused(429, 90), refused(503), refused(429, 1)] + [refused(429, 1)] * 5 + [OSError('no network')]
        self.link.set_rooms(ME, [ROOM], RELAY)
        self.go.release(8)
        self.until(lambda: len(self.waits) == 9)
        self.assertGreaterEqual(self.waits[0], 90)
        self.assertTrue(4 <= self.waits[1] < 5.1, self.waits)
        self.assertTrue(8 <= self.waits[2] < 10.1, 'its own number is a minimum')
        self.assertTrue(60 <= self.waits[7] <= 75)
        self.assertLess(self.waits[8], 19)

    def test_removing_a_room_or_changing_relay_stops_listening(self):
        streams = {ROOM: Stream(), OTHER: Stream()}
        self.relay.answers = {room: [stream] for room, stream in streams.items()}
        self.link.set_rooms(ME, [ROOM, OTHER], RELAY)
        for stream in streams.values():
            stream.feed(b':ok\n')
        self.events(2)
        self.assertEqual(sorted(self.link.set_rooms(ME, [OTHER], RELAY)), [OTHER])
        streams[ROOM].feed(f'data: {PEER}.late\n'.encode())
        streams[OTHER].feed(f'data: {PEER}.here\n'.encode())
        self.assertEqual(self.events(3)[2], {'type': 'message', 'room': OTHER, 'data': 'here'})
        with self.assertRaises(ValueError):
            self.link.request('send', {'room': ROOM, 'data': 'x'})
        self.link.set_rooms(ME, [OTHER], 'https://other.test')
        self.until(lambda: self.relay.gets[-1][0] == f'https://other.test/{OTHER}')

    def test_a_cursor_from_an_earlier_run_starts_over_and_bad_requests_are_refused(self):
        self.link.emit({'type': 'open', 'room': ROOM})
        self.assertEqual(len(self.link.read('another-boot', 99, 0)['events']), 1)
        self.assertEqual(self.link.read(self.link.boot, 1, 0), {'boot': self.link.boot, 'seq': 1, 'events': []})
        for action, body in [('rooms', {'me': 'me', 'rooms': [], 'relay': RELAY}), ('rooms', {'me': ME, 'rooms': ['short'], 'relay': RELAY}),
                             ('rooms', {'me': ME, 'rooms': [ROOM], 'relay': 'http://192.168.1.4:8790'}), ('rooms', {'me': ME, 'rooms': [ROOM] * 17, 'relay': RELAY}),
                             ('send', {'room': ROOM, 'data': 'x'}), ('answer', {'room': ROOM}), ('launch', {}), ('send', [])]:
            with self.assertRaises(ValueError, msg=(action, body)):
                self.link.request(action, body)
        self.link.set_rooms(ME, [ROOM], RELAY)
        for data in ['', None, 'x' * (link.MAX_POST - 16)]:
            with self.assertRaises(ValueError):
                self.link.request('send', {'room': ROOM, 'data': data})
        self.link.request('send', {'room': ROOM, 'data': 'x' * (link.MAX_POST - 17)})

    def test_a_cubby_with_nothing_paired_loads_no_network_code_and_starts_no_thread(self):
        subprocess.run([sys.executable, '-s', '-c', """
import sys, threading
from rocknix.link import Link
pipe = Link()
assert pipe.set_rooms('1' * 16, [], 'https://relay.test') == {}
assert pipe.read(pipe.boot, 0, 0)['events'] == []
assert threading.active_count() == 1
for name in ('urllib.request', 'http.client', 'ssl', 'asyncio'):
    assert name not in sys.modules, name
"""], cwd=ROOT, timeout=10, check=True)


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = State(ROOT, Path(self.tmp.name))
        self.relay = Relay()
        self.state.link = link.Link(opener=self.relay)
        self.addCleanup(lambda: self.state.link.set_rooms(ME, [], RELAY))
        logger = patch('rocknix.server.Handler.log_message')
        logger.start()
        self.addCleanup(logger.stop)
        self.httpd = make_server(self.state, port=0)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.httpd.shutdown)
        self.origin = 'http://127.0.0.1:' + str(self.httpd.server_address[1])

    def request(self, method, path, body=None, headers=None):
        connection = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        defaults = {'Origin': self.origin, 'Content-Type': 'application/json'}
        defaults.update(headers or {})
        connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=defaults)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        try:
            return response.status, json.loads(data)
        except ValueError:
            return response.status, data

    def test_link_only_gets_a_valid_cubby_serial_for_sticker_requests(self):
        record = self.state.data / "device-identity.json"
        record.parent.mkdir(exist_ok=True, parents=True)
        record.write_text(json.dumps({"serial": "invalid"}))
        self.assertEqual(self.request("GET", "/api/link")[1], {"available": True})
        record.write_text(json.dumps({"serial": "CB-012345ABCDEF", "hostname": "private"}))
        self.assertEqual(self.request("GET", "/api/link")[1], {"available": True, "serial": "CB-012345ABCDEF"})

    def test_the_page_can_reach_the_pipe_and_other_origins_cannot(self):
        self.assertEqual(self.request('GET', '/api/link'), (200, {'available': True}))
        rooms = {'me': ME, 'rooms': [ROOM], 'relay': RELAY}
        self.assertEqual(self.request('POST', '/api/link/rooms', rooms), (200, {'rooms': {ROOM: {'open': False, 'heard': None}}}))
        self.assertEqual(self.request('POST', '/api/link/rooms', rooms, {'Origin': 'https://elsewhere.test'})[0], 403)
        self.assertEqual(self.request('POST', '/api/link/rooms', rooms, {'Content-Type': 'text/plain'})[0], 403)
        self.assertEqual(self.request('POST', '/api/link/rooms', {'me': 'bad'}), (400, {'error': 'invalid request'}))
        self.assertEqual(self.request('POST', '/api/link/send', {'room': ROOM, 'data': 'x' * 16000}), (200, {}))
        self.assertEqual(self.relay.posts[-1][2], ME + '.' + 'x' * 16000)
        # The page decides how long to rest, so it hears what the relay said.
        self.relay.post_error = refused(429, 7)
        self.assertEqual(self.request('POST', '/api/link/send', {'room': ROOM, 'data': 'x'}), (503, {'error': 'unavailable', 'status': 429, 'retry': 7}))
        self.relay.post_error = OSError('no network')
        self.assertEqual(self.request('POST', '/api/link/send', {'room': ROOM, 'data': 'x'}), (503, {'error': 'unavailable'}))
        self.state.link.emit({'type': 'open', 'room': ROOM})
        status, body = self.request('GET', '/api/link/events?boot=' + self.state.link.boot + '&after=0')
        self.assertEqual((status, [event['type'] for event in body['events']]), (200, ['open']))

    def test_the_hub_and_game_pages_load_the_link_and_the_settings_list_offers_phones(self):
        page = self.request('GET', '/')[1]
        self.assertLess(page.index(b'/runtime/core/link.js'), page.index(b'/runtime/core/hub.js'))
        self.assertLess(page.index(b'/runtime/core/qr.js'), page.index(b'/runtime/core/hub.js'))
        for name in ('link.js', 'qr.js'):
            self.assertEqual(self.request('GET', '/runtime/core/' + name), (200, (ROOT / 'runtime/core' / name).read_bytes()))
        # Phone management is the shared hub's own tile, not a bridge entry.
        hub = self.request('GET', '/runtime/core/hub.js')[1]
        self.assertIn(b"Parent app", hub)
        self.assertIn(b"openPhones,'manage-link'", hub)


if __name__ == '__main__':
    unittest.main()
