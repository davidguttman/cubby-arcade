#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=44"]
# ///
"""Read one live report with a support signing key and a private three-word prompt."""
import argparse
import base64
import datetime
import getpass
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
from time import monotonic
import urllib.request
import warnings

from cryptography.exceptions import InvalidTag, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rocknix.link import Link, Refused
from runtime.native.rg353v.diagnostic_schema import valid_snapshot

RELAY = 'https://bouncebyte.dev'


def encode(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')


def derive(secret, label, size):
    return HKDF(algorithm=hashes.SHA256(), length=size, salt=b'', info=label).derive(secret)


def require_signer(key):
    if not isinstance(key, ec.EllipticCurvePrivateKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError('Expected a P-256 support signing key.')
    return key


def load_signing_key(path):
    try:
        with path.open('rb') as stream:
            mode = os.fstat(stream.fileno()).st_mode
            if not stat.S_ISREG(mode) or mode & 0o077:
                raise ValueError('Use a private signing key file (mode 0600).')
            data = stream.read()
    except OSError:
        raise ValueError('Cannot read the support signing key.') from None
    try:
        key = serialization.load_pem_private_key(data, password=None)
    except (ValueError, TypeError, UnsupportedAlgorithm):
        raise ValueError('Expected a PEM support signing key.') from None
    return require_signer(key)


class Channel:
    """The words locate a room. Only a fresh key exchange protects the report."""

    def __init__(self, code, signing_key):
        words = re.split(r'[\s,-]+', code.strip().removesuffix('.').strip())
        if (len(words) != 3 or not all(re.fullmatch('[A-Za-z]{3,7}', word) for word in words)
                or len({word.lower() for word in words}) != 3):
            raise ValueError('Expected three different words from the Diagnostics screen.')
        context = b'cubby-diagnostics-v2:' + ' '.join(words).lower().encode('ascii')
        self.room = derive(context, b'cubby-link room v1', 16).hex()
        self.key = ec.generate_private_key(ec.SECP256R1())
        public = self.key.public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        self.signed = context + b':' + public
        signature = require_signer(signing_key).sign(self.signed, ec.ECDSA(hashes.SHA256()))
        # WebCrypto takes the two fixed-width integers, not a DER signature.
        r, s = utils.decode_dss_signature(signature)
        self.hello = 'R.' + encode(public) + '.' + encode(r.to_bytes(32) + s.to_bytes(32))
        self.cipher = None

    def accept(self, data):
        if self.cipher is not None or not re.fullmatch(r'D\.[A-Za-z0-9_-]{87}', data):
            return False
        device = base64.urlsafe_b64decode(data[2:] + '=')
        if encode(device) != data[2:]:
            return False
        try:
            peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), device)
            shared = self.key.exchange(ec.ECDH(), peer)
        except ValueError:
            return False
        self.cipher = AESGCM(derive(self.signed + device + shared, b'cubby-link signal v1', 32))
        return True

    def seal(self, message):
        iv = secrets.token_bytes(12)
        sealed = self.cipher.encrypt(iv, json.dumps(message, separators=(',', ':')).encode(), None)
        return encode(iv + sealed)

    def open(self, data):
        try:
            blob = base64.b64decode(data + '=' * (-len(data) % 4), altchars=b'-_', validate=True)
            return json.loads(self.cipher.decrypt(blob[:12], blob[12:], None))
        except (InvalidTag, ValueError, RecursionError):
            return None


def receive(code, timeout=60, *, signing_key, link=None):
    """Return (validated snapshot, receipt confirmed). Never queue work after the session."""
    channel = Channel(code, signing_key)
    me, request = secrets.token_hex(8), secrets.token_hex(8)
    outgoing = {'type': 'get', 'id': request}
    deadline = monotonic() + timeout

    def open_until_deadline(req, timeout):
        return urllib.request.urlopen(req, timeout=min(timeout, max(.1, deadline - monotonic())))

    transport = link or Link(opener=open_until_deadline)
    after = next_send = 0
    connected = sent = False
    report = None
    try:
        transport.set_rooms(me, [channel.room], RELAY)
        while (now := monotonic()) < deadline:
            if connected and now >= next_send:
                delay = 3
                sent = True
                try:
                    packet = channel.hello if channel.cipher is None else channel.seal(outgoing)
                    transport.send(channel.room, packet)
                except Refused as error:
                    delay = max(delay, error.retry)
                except (OSError, HTTPException):
                    pass  # Delivery is uncertain. Retry the same request, not a new one.
                next_send = monotonic() + delay
            until = min(deadline, next_send) if connected else deadline
            batch = transport.read(transport.boot, after, max(0, until - monotonic()))
            after = batch['seq']
            for event in batch['events']:
                if event['type'] in ('open', 'close'):
                    connected = event['type'] == 'open'
                    continue
                if not sent or event['type'] != 'message' or not isinstance(event.get('data'), str):
                    continue
                if channel.cipher is None:
                    if channel.accept(event['data']):
                        sent, next_send = False, 0
                    continue
                message = channel.open(event['data'])
                if not isinstance(message, dict) or message.get('id') != request:
                    continue
                if report is not None:
                    if message == {'type': 'done', 'id': request}:
                        return report, True
                    continue
                receipt = message.get('receipt')
                if (message.get('type') != 'report' or not isinstance(receipt, str)
                        or not re.fullmatch('[0-9a-f]{16}', receipt)
                        or not valid_snapshot(message.get('snapshot'))):
                    continue
                report = message['snapshot']
                outgoing = {'type': 'ack', 'id': request, 'receipt': receipt}
                sent, next_send = False, 0
                deadline = min(deadline, monotonic() + 7)
    finally:
        transport.set_rooms(me, [], RELAY)
    if report is None:
        raise TimeoutError('No report. Check Wi-Fi. Reopen Diagnostics and use the new code.')
    return report, False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--signing-key', type=Path, required=True, help='Private support key file (P-256 PEM)')
    args = parser.parse_args(argv)
    try:
        signing_key = load_signing_key(args.signing_key)
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            code = getpass.getpass('One-time support code: ')
        report, confirmed = receive(code, signing_key=signing_key)
    except (EOFError, getpass.GetPassWarning):
        raise SystemExit('Enter the code at a private terminal prompt.') from None
    except (ValueError, TimeoutError) as error:
        raise SystemExit(str(error)) from None
    if not confirmed:
        print('Report received, but Cubby did not confirm the receipt. Close Diagnostics.', file=sys.stderr)
    print(report['model'], report['version'] or 'development')
    for when, event, area, free in report['events']:
        print(datetime.datetime.fromtimestamp(when, datetime.timezone.utc).isoformat(), area, event,
              '' if free is None else f'{free} MiB available')


if __name__ == '__main__':
    main()
