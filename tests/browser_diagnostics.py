#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "pyyaml==6.0.3", "cryptography>=44"]
# ///
"""Exercise the real adult page with disposable state. Only --live contacts BounceByte."""
import argparse
import base64
import re
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from diagnostics.read import receive
from rocknix import server


def exercise(browser, state, origin, width, args):
    context = browser.new_context(viewport={'width': width, 'height': 480})
    page = context.new_page()
    page.set_default_timeout(12000)
    errors, unexpected, actions, posts = [], [], [], []

    def monitor(req):
        if req.url == origin + '/api/diagnostics':
            actions.append(req.post_data_json['action'])
        elif req.url.startswith('https://bouncebyte.dev/'):
            if req.method == 'POST':
                posts.append(req.post_data)
            assert not req.headers.get('referer')
        elif not req.url.startswith(origin + '/'):
            unexpected.append(req.url.split('/')[2])

    page.on('pageerror', lambda e: errors.append(str(e)))
    page.on('request', monitor)
    if args.live:
        # Only this disposable test device trusts the test reader.
        authority = ec.generate_private_key(ec.SECP256R1())
        public = authority.public_key().public_bytes(serialization.Encoding.X962,
                                                     serialization.PublicFormat.UncompressedPoint)
        def test_pin(route):
            response = route.fetch()
            body, count = re.subn(rb"const supportKey = '[\w-]{87}'",
                                  b"const supportKey = '" + base64.urlsafe_b64encode(public).rstrip(b'=') + b"'",
                                  response.body())
            assert count == 1
            route.fulfill(response=response, body=body)

        page.route(origin + '/adult/diagnostic-link.js', test_pin)
    else:
        page.route('https://bouncebyte.dev/**', lambda route: route.abort())

    def capture(name):
        assert page.evaluate('document.documentElement.scrollHeight<=innerHeight && document.documentElement.scrollWidth<=innerWidth')
        if args.captures:
            args.captures.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=args.captures / f'{width}-{name}.png')

    def code():
        page.locator('#code:not(:empty)').wait_for()
        phrase = page.locator('#code').inner_text()
        assert re.fullmatch(r'[a-z]{3,7} [a-z]{3,7} [a-z]{3,7}', phrase)
        assert len(set(phrase.split())) == 3
        return phrase

    def enter():
        question = page.locator('.gate-question').inner_text()
        a, op, b = re.fullmatch(r"What's (\d) ([+×]) (\d)\?", question).groups()
        for digit in str(int(a) + int(b) if op == '+' else int(a) * int(b)):
            page.get_by_role('button', name=digit, exact=True).click()
        page.locator('.gate-submit').click()
        page.get_by_role('button', name='Advanced', exact=True).click()
        page.get_by_role('button', name='Diagnostics', exact=True).click()
        page.wait_for_url(origin + '/adult/diagnostics')

    page.goto(origin + '/#options')
    enter()
    page.get_by_text('Turn on diagnostics', exact=True).wait_for()
    assert not page.evaluate('!!window.CubbyLink')
    assert actions == ['status']
    capture('off')
    page.keyboard.press('ArrowDown')
    page.keyboard.press('Enter')
    first = code()
    assert not posts and actions == ['status', 'enable']
    state.diagnostics.record('audio-stall')
    state.diagnostics.tick()
    assert first not in state.diagnostics.path.read_text()
    if args.live:
        page.get_by_text('One-time support code', exact=True).wait_for()
    else:
        page.get_by_text('Reconnecting… Check Wi-Fi.', exact=True).wait_for()
    capture('ready' if args.live else 'offline')
    page.keyboard.press('Escape')
    page.wait_for_url(origin + '/#options')
    page.get_by_role('button', name='Diagnostics', exact=True).click()
    second = code()
    assert first != second
    assert not posts and actions == ['status', 'enable', 'status']
    if args.live:
        page.get_by_text('One-time support code', exact=True).wait_for()
        report, confirmed = receive(second.upper().replace(' ', '-'), timeout=26, signing_key=authority)
        page.get_by_text('Report received', exact=True).wait_for()
        assert confirmed and report == state.diagnostics.snapshot()
        assert any(row[1] == 'audio-stall' for row in report['events'])
        assert actions.count('snapshot') == 1
        assert len(posts) >= 3 and all('audio-stall' not in item and second not in item for item in posts)
        assert not page.locator('#code').text_content()
        capture('received')
    page.locator('#action').click()
    page.get_by_text('Turn on diagnostics', exact=True).wait_for()
    assert actions[-1] == 'disable' and not state.diagnostics.path.exists()
    assert not page.locator('#code').text_content()
    assert not errors and not unexpected, (errors, unexpected)
    context.close()
    print(browser.browser_type.name, width, 'online' if args.live else 'offline', actions, len(posts), 'relay posts', flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--captures', type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        stack.enter_context(patch.object(server, 'mark_ui_ready'))
        state = server.State(ROOT, Path(stack.enter_context(tempfile.TemporaryDirectory())))
        state.fetch_feed = lambda url: []
        state.link.set_rooms = lambda *args: {}
        web = stack.enter_context(server.make_server(state, 0))
        threading.Thread(target=web.serve_forever, daemon=True).start()
        stack.callback(web.shutdown)
        pw = stack.enter_context(sync_playwright())
        for engine, width, model in [(pw.webkit, 640, 'rg353v'), (pw.chromium, 720, 'rg34xxsp')]:
            state.device_profile = state.diagnostics.model = model
            with engine.launch() as browser:
                exercise(browser, state, f'http://127.0.0.1:{web.server_port}', width, args)


if __name__ == '__main__':
    main()
