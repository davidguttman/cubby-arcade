"""uv run --with cryptography python -m unittest tests.test_diagnostic_read"""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch

from rocknix.link import Refused

if importlib.util.find_spec('cryptography'):
    from diagnostics import read
else:
    read = None

ROOT = Path(__file__).resolve().parents[1]
CODE = 'ABCD2345EFGH67IJKLMN'
RECEIPT = 'ace0' * 4
SNAPSHOT = {'model': 'rg353v', 'version': '0.77.0', 'events': [[100, 'audio-stall', 'game', 75]]}


class Pipe:
    """A private stream and fake clock. No sockets, actual seals."""
    boot = 'only'

    def __init__(self, answer):
        self.answer = answer
        self.peer = read.Channel(CODE)
        self.events, self.posts, self.subscriptions = [], [], []
        self.now = 0

    def set_rooms(self, me, rooms, relay):
        self.subscriptions.append((me, rooms, relay))
        if rooms:
            self.events.append({'type': 'open'})

    def send(self, room, data):
        assert room == self.peer.room
        msg = self.peer.open(data)
        self.posts.append((self.now, msg))
        self.answer(msg)

    def reply(self, value):
        data = self.peer.seal(value) if not isinstance(value, str) else value
        self.events.append({'type': 'message', 'data': data})

    def read(self, boot, after, timeout):
        events, self.events = self.events, []
        if not events:
            assert timeout > 0
            self.now += timeout
        return {'seq': after + len(events), 'events': events}

    def receive(self, timeout=60):
        with patch.object(read, 'monotonic', lambda: self.now):
            return read.receive('abcd-2345 efgh 67ij klmn', timeout=timeout, link=self)


@unittest.skipUnless(read, 'Reader dependency: uv run --with cryptography')
class ReaderTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is needed for browser interoperability')
    def test_cross_read_with_device_crypto(self):
        channel = read.Channel(CODE)
        request = {'type': 'get', 'id': RECEIPT}
        script = """
const api = require('./runtime/core/link.js').createCrypto(require('node:crypto').webcrypto);
const data = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const key = btoa('cubby-diagnostics-v1:' + data.code);
(async () => console.log(JSON.stringify({
    room: await api.room(key),
    got: await api.open(key, data.blob),
    reply: await api.seal(key, data.report)
})))();
"""
        result = subprocess.run(['node', '-e', script], cwd=ROOT, text=True, capture_output=True,
                                input=json.dumps(dict(code=CODE, blob=channel.seal(request), report=SNAPSHOT)),
                                check=True, timeout=10)
        js = json.loads(result.stdout)
        self.assertEqual(js['room'], channel.room)
        self.assertEqual(js['got'], request)
        self.assertEqual(channel.open(js['reply']), SNAPSHOT)
        self.assertIsNone(read.Channel('A' * 20).open(js['reply']))

    def test_not_a_valid_code_never_connects(self):
        with patch.object(read, 'Link') as link:
            for code in ('ABC', '1' * 20, 'a' * 21, 'A' * 19 + '0'):
                with self.assertRaises(ValueError):
                    read.receive(code)
            link.assert_not_called()

    def test_lost_replies_and_retry_after_keep_one_request_and_receipt(self):
        def answer(message):
            n = len(pipe.posts)
            if n == 1:
                raise Refused(429, 5)
            if n == 2:
                raise OSError('offline')
            if n == 3:
                pipe.reply(dict(type='report', id=message['id'], receipt=RECEIPT, snapshot=SNAPSHOT))
                pipe.reply(dict(type='done', id=message['id']))  # Before any acknowledgement.
            if n == 5:
                pipe.reply(dict(type='done', id=message['id']))

        pipe = Pipe(answer)
        self.assertEqual(pipe.receive(), (SNAPSHOT, True))
        request = pipe.posts[0][1]['id']
        self.assertRegex(request, r'^[a-f0-9]{16}$')
        get = {'type': 'get', 'id': request}
        ack = {'type': 'ack', 'id': request, 'receipt': RECEIPT}
        self.assertEqual(pipe.posts, [(0, get), (5, get), (8, get), (8, ack), (11, ack)])
        me = pipe.subscriptions[0][0]
        self.assertEqual(pipe.subscriptions, [(me, [pipe.peer.room], 'https://bouncebyte.dev'),
                                              (me, [], 'https://bouncebyte.dev')])

    def test_no_ack_for_untrusted_replayed_or_out_of_schema_data(self):
        def answer(message):
            report = dict(type='report', id=message['id'], receipt=RECEIPT, snapshot=SNAPSHOT)
            pipe.reply('not a seal')
            pipe.reply('a' * 128)
            pipe.reply([1, 2])
            pipe.reply({**report, 'id': 'stale'})
            pipe.reply({**report, 'receipt': False})
            pipe.reply({**report, 'type': 'other'})
            pipe.reply({**report, 'snapshot': {**SNAPSHOT, 'player': 'private'}})
            pipe.events.append({'type': 'close'})

        pipe = Pipe(answer)
        with self.assertRaises(TimeoutError):
            pipe.receive(timeout=10)
        self.assertEqual(pipe.now, 10)
        self.assertEqual([message['type'] for _, message in pipe.posts], ['get'])
        self.assertFalse(pipe.subscriptions[-1][1])

    def test_missing_done_keeps_first_report_then_closes(self):
        def answer(message):
            snapshot = {**SNAPSHOT, 'events': []} if message['type'] == 'ack' else SNAPSHOT
            pipe.reply(dict(type='report', id=message['id'], receipt=RECEIPT, snapshot=snapshot))
            pipe.reply(dict(type='done', id='other'))

        pipe = Pipe(answer)
        self.assertEqual(pipe.receive(), (SNAPSHOT, False))
        self.assertEqual([message['type'] for _, message in pipe.posts], ['get', 'ack', 'ack', 'ack'])
        self.assertEqual(pipe.now, 7)
        self.assertFalse(pipe.subscriptions[-1][1])

    def test_cli_only_prints_report_and_warns_if_unconfirmed(self):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(read.getpass, 'getpass', return_value=CODE), \
                patch.object(read, 'receive', return_value=(SNAPSHOT, False)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            read.main()
        self.assertNotIn(CODE, out.getvalue() + err.getvalue())
        self.assertIn('audio-stall', out.getvalue())
        self.assertIn('did not confirm', err.getvalue())
