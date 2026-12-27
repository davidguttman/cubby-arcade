"""uv run --with cryptography python -m unittest tests.test_diagnostic_read"""
import base64
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from rocknix.link import Refused

if importlib.util.find_spec('cryptography'):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec, utils
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from diagnostics import read
else:
    read = None

ROOT = Path(__file__).resolve().parents[1]
CODE = 'apple river moon'
CONTEXT = b'cubby-diagnostics-v2:apple river moon'
RECEIPT = 'ace0' * 4
SNAPSHOT = {'model': 'rg353v', 'version': '0.77.0', 'events': [[100, 'audio-stall', 'game', 75]]}


class Pipe:
    """A private stream and fake clock. No sockets, actual seals."""
    boot = 'only'

    def __init__(self, answer, *, greet=None):
        self.answer = answer
        self.signing_key = ec.generate_private_key(ec.SECP256R1())
        self.room = read.derive(CONTEXT, b'cubby-link room v1', 16).hex()
        self.greet = greet or self.handshake
        self.hellos = []
        self.events, self.posts, self.subscriptions = [], [], []
        self.now = 0

    def set_rooms(self, me, rooms, relay):
        self.subscriptions.append((me, rooms, relay))
        if rooms:
            self.events.append({'type': 'open'})

    def send(self, room, data):
        assert room == self.room
        if data.startswith('R.'):
            self.hellos.append((self.now, data))
            return self.greet(data)
        raw = base64.urlsafe_b64decode(data + '=' * (-len(data) % 4))
        msg = json.loads(self.cipher.decrypt(raw[:12], raw[12:], None))
        self.posts.append((self.now, msg))
        self.answer(msg)

    def handshake(self, hello):
        _, reader, signature = hello.split('.')
        public = base64.urlsafe_b64decode(reader + '=')
        raw = base64.urlsafe_b64decode(signature + '==')
        signed = CONTEXT + b':' + public
        self.signing_key.public_key().verify(
            utils.encode_dss_signature(int.from_bytes(raw[:32]), int.from_bytes(raw[32:])),
            signed, ec.ECDSA(hashes.SHA256()))
        key = ec.generate_private_key(ec.SECP256R1())
        device = key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        shared = key.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), public))
        self.cipher = AESGCM(read.derive(signed + device + shared, b'cubby-link signal v1', 32))
        self.reply('D.' + read.encode(device))

    def reply(self, value):
        if isinstance(value, str):
            data = value
        else:
            iv = secrets.token_bytes(12)
            data = read.encode(iv + self.cipher.encrypt(iv, json.dumps(value).encode(), None))
        self.events.append({'type': 'message', 'data': data})

    def read(self, boot, after, timeout):
        events, self.events = self.events, []
        if not events:
            assert timeout > 0
            self.now += timeout
        return {'seq': after + len(events), 'events': events}

    def receive(self, timeout=60):
        with patch.object(read, 'monotonic', lambda: self.now):
            return read.receive(' Apple,  RIVER-moon. ', timeout=timeout, signing_key=self.signing_key, link=self)


@unittest.skipUnless(read, 'Reader dependency: uv run --with cryptography')
class ReaderTest(unittest.TestCase):
    def setUp(self):
        self.key = ec.generate_private_key(ec.SECP256R1())

    @unittest.skipUnless(shutil.which('node'), 'Node is needed for browser interoperability')
    def test_cross_read_with_device_crypto(self):
        channel = read.Channel(CODE, self.key)
        verify = read.encode(self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        script = """
const {webcrypto, createECDH} = require('node:crypto');
const api = require('./runtime/core/link.js').createCrypto(webcrypto);
const data = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const context = Buffer.from('cubby-diagnostics-v2:' + data.code);
const [tag, reader, signature] = data.hello.split('.');
const pub = Buffer.from(reader, 'base64url');
const signed = Buffer.concat([context, Buffer.from(':'), pub]);
const ecdh = createECDH('prime256v1'), device = ecdh.generateKeys();
const key = Buffer.concat([signed, device, ecdh.computeSecret(pub)]).toString('base64url');
(async () => console.log(JSON.stringify({
    valid: tag === 'R' && await webcrypto.subtle.verify({name:'ECDSA', hash:'SHA-256'},
        await webcrypto.subtle.importKey('raw', Buffer.from(data.verify, 'base64url'),
            {name:'ECDSA',namedCurve:'P-256'}, false, ['verify']),
        Buffer.from(signature, 'base64url'), signed),
    room: await api.room(context.toString('base64url')),
    hello: 'D.' + device.toString('base64url'),
    reply: await api.seal(key, data.report)
})))();
"""
        result = subprocess.run(['node', '-e', script], cwd=ROOT, text=True, capture_output=True,
                                input=json.dumps(dict(code=CODE, hello=channel.hello, verify=verify, report=SNAPSHOT)),
                                check=True, timeout=10)
        js = json.loads(result.stdout)
        self.assertEqual(js['room'], channel.room)
        self.assertTrue(js['valid'])
        self.assertTrue(channel.accept(js['hello']))
        self.assertFalse(channel.accept(js['hello']))
        self.assertEqual(channel.open(js['reply']), SNAPSHOT)
        other = read.Channel('APPLE   river MOON', self.key)
        self.assertEqual(other.room, channel.room)
        self.assertNotEqual(other.hello.split('.')[1], channel.hello.split('.')[1])
        self.assertTrue(other.accept(js['hello']))
        self.assertIsNone(other.open(js['reply']))

    def test_not_a_valid_code_never_connects(self):
        with patch.object(read, 'Link') as link:
            for code in ('ABC', 'ABCD2345EFGH67IJKLMN', 'apple river', 'apple ri moon', 'apple elephant moon',
                         'Apple river APPLE', 'apple river mo0n', 'apple river moon sun', 'äpple river moon'):
                with self.assertRaises(ValueError):
                    read.receive(code, signing_key=self.key)
            with self.assertRaises(ValueError):
                read.receive(CODE, signing_key=ec.generate_private_key(ec.SECP384R1()))
            link.assert_not_called()

    def test_same_signed_hello_until_a_valid_device_response(self):
        def greet(hello):
            if len(pipe.hellos) == 1:
                raise Refused(429, 5)
            if len(pipe.hellos) == 2:
                for value in ['D.', 'D.x', 'D.' + 'A' * 87, 'D.' + read.encode(b'\x04' + bytes(64)),
                              'D.' + 'A' * 87 + '=', hello, 'bad', '']:
                    pipe.reply(value)
            else:
                pipe.handshake(hello)

        def answer(message):
            if message['type'] == 'get':
                pipe.reply(dict(type='report', id=message['id'], receipt=RECEIPT, snapshot=SNAPSHOT))
            else:
                pipe.reply(dict(type='done', id=message['id']))

        pipe = Pipe(answer, greet=greet)
        self.assertEqual(pipe.receive(), (SNAPSHOT, True))
        hello = pipe.hellos[0][1]
        self.assertRegex(hello, r'^R\.[A-Za-z0-9_-]{87}\.[A-Za-z0-9_-]{86}$')
        self.assertEqual(pipe.hellos, [(0, hello), (5, hello), (8, hello)])
        self.assertEqual([when for when, _ in pipe.posts], [8, 8])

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
        self.assertEqual(pipe.subscriptions, [(me, [pipe.room], 'https://bouncebyte.dev'),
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

    def key_file(self, key):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'key.pem'
        path.touch(mode=0o600)
        path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        return path

    def test_cli_refuses_bad_or_exposed_key_before_prompting(self):
        path = self.key_file(self.key)
        path.chmod(0o640)
        invalid = self.key_file(self.key)
        invalid.write_bytes(b'not a PEM')
        with patch.object(read.getpass, 'getpass') as prompt:
            for bad in (path, invalid, self.key_file(ec.generate_private_key(ec.SECP384R1())),
                        path.with_suffix('.missing')):
                with self.assertRaises(SystemExit) as failed:
                    read.main(['--signing-key', str(bad)])
                self.assertNotIn('PRIVATE KEY', str(failed.exception))
            prompt.assert_not_called()

    def test_cli_only_prints_report_and_warns_if_unconfirmed(self):
        path = self.key_file(self.key)
        out, err = io.StringIO(), io.StringIO()
        with patch.object(read.getpass, 'getpass', return_value=CODE) as prompt, \
                patch.object(read, 'receive', return_value=(SNAPSHOT, False)) as receive, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            read.main(['--signing-key', str(path)])
        prompt.assert_called_once_with('One-time support code: ')
        self.assertEqual(receive.call_args.kwargs['signing_key'].public_key(), self.key.public_key())
        self.assertNotIn(CODE, out.getvalue() + err.getvalue())
        self.assertNotIn('PRIVATE KEY', out.getvalue() + err.getvalue())
        self.assertIn('audio-stall', out.getvalue())
        self.assertIn('did not confirm', err.getvalue())
