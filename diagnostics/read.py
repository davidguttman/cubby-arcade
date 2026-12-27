#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["cryptography>=44"]
# ///
"""Read one live report with a private prompt. No account, pairing or stored key."""
import base64
import datetime
import getpass
from http.client import HTTPException
import json
from pathlib import Path
import re
import secrets
import sys
from time import monotonic
import urllib.request
import warnings

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rocknix.link import Link, Refused
from runtime.native.rg353v.diagnostic_schema import valid_snapshot

RELAY = 'https://bouncebyte.dev'


class Channel:
    """Match runtime/core/link.js createCrypto, with a diagnostics-only secret."""

    def __init__(self, code):
        code = re.sub(r'[\s-]', '', code)
        if not re.fullmatch(r'[A-Za-z2-7]{20}', code):
            raise ValueError('Expected five groups of four letters or digits.')

        def derive(label, size):
            return HKDF(algorithm=hashes.SHA256(), length=size, salt=b'', info=label).derive(
                b'cubby-diagnostics-v1:' + code.upper().encode('ascii'))

        self.room = derive(b'cubby-link room v1', 16).hex()
        self.cipher = AESGCM(derive(b'cubby-link signal v1', 32))

    def seal(self, message):
        iv = secrets.token_bytes(12)
        sealed = self.cipher.encrypt(iv, json.dumps(message, separators=(',', ':')).encode(), None)
        return base64.urlsafe_b64encode(iv + sealed).rstrip(b'=').decode('ascii')

    def open(self, data):
        try:
            blob = base64.b64decode(data + '=' * (-len(data) % 4), altchars=b'-_', validate=True)
            return json.loads(self.cipher.decrypt(blob[:12], blob[12:], None))
        except (InvalidTag, ValueError, RecursionError):
            return None


def receive(code, timeout=60, *, link=None):
    """Return (validated snapshot, receipt confirmed). Never queue work after the session."""
    channel = Channel(code)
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
                    transport.send(channel.room, channel.seal(outgoing))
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
                if not sent or event['type'] != 'message':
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


def main():
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', getpass.GetPassWarning)
            code = getpass.getpass('One-time support code: ')
        report, confirmed = receive(code)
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
