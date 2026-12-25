#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "pyyaml==6.0.3"]
# ///
"""Adult gate → real HTTP and native socket → simulated BlueZ / audio. No device access."""
import argparse
from contextlib import ExitStack
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
from unittest.mock import Mock, patch

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from rocknix import network, server
from runtime.native.rg353v.headphones import Headphones


def exercise(page, origin, width, captures):
    page.set_viewport_size({'width': width, 'height': 480})
    page.set_default_timeout(6000)
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.add_init_script("""
        window.pad = {connected:true, axes:[0,0], buttons:Array.from({length:16},()=>({pressed:false}))};
        Object.defineProperty(navigator,'getGamepads',{configurable:true,value:()=>[window.pad]});
    """)

    def button(i):
        page.evaluate('i=>window.pad.buttons[i].pressed=true', i)
        page.wait_for_timeout(85)
        page.evaluate('i=>window.pad.buttons[i].pressed=false', i)
        page.wait_for_timeout(85)

    def capture(name):
        assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
        if captures:
            captures.mkdir(exist_ok=True, parents=True)
            page.screenshot(path=captures/f'{width}-{name}.png')

    page.goto(origin + '/#options')
    question = page.locator('.gate-question').inner_text()
    assert page.locator('.settings-tile').count() == 0
    a, op, b = re.fullmatch(r"What's (\d) ([+×]) (\d)\?", question).groups()
    for digit in str(int(a) + int(b) if op == '+' else int(a) * int(b)):
        page.get_by_role('button', name=digit, exact=True).click()
    page.locator('.gate-submit').click()
    tile = page.get_by_role('button', name='Bluetooth headphones')
    tile.wait_for()
    capture('settings')
    assert page.locator('.options-panel').evaluate('p=>p.scrollHeight<=p.clientHeight')
    tile.click()
    page.wait_for_url(origin + '/adult/headphones')
    page.get_by_text('Cubby speaker').wait_for()
    capture('empty')
    button(0)  # Scan
    page.locator('.device button:focus').wait_for()
    capture('scan')
    button(0)  # Pair
    page.locator('.connected').wait_for()
    capture('paired')
    button(12)
    button(12)
    assert page.locator('#speaker').evaluate('b=>b===document.activeElement')
    button(0)
    page.get_by_text('Cubby speaker').wait_for()
    page.get_by_text('Connect', exact=True).click()
    page.locator('.connected').wait_for()
    button(15)
    button(0)
    page.locator('#confirm[open]').wait_for()
    capture('forget')
    button(15)
    button(0)
    page.locator('.connected').wait_for(state='detached')
    page.get_by_text('Cubby speaker').wait_for()
    page.keyboard.press('Escape')
    tile.wait_for()
    assert not errors, errors
    print(width, 'gear → scan → pair → speaker → connect → forget → settings OK')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cdp', required=True)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        state = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(server, 'mark_ui_ready'))
        host = stack.enter_context(network.HostServer(str(state/'socket'), network.HostHandler))
        host.allowed_uid = os.geteuid()
        host.manager = network.Onboarding(network.Simulation(), state)
        host.manager.skip()
        radio, audio = Mock(), Mock()
        radio.scan.return_value = {'11:22:33:44:55:66': 'Blue headphones', 'AA:BB:CC:DD:EE:FF': 'Pocket Buds'}
        audio.route.side_effect = lambda preferred: preferred
        host.headphones = Headphones(state, radio, audio)
        host.headphones.start()
        stack.callback(host.headphones.stop)
        app = server.State(ROOT, state, network.HostClient(str(state/'socket')))
        app.fetch_feed = lambda url: []  # no remote catalogs
        web = stack.enter_context(server.make_server(app, 0))
        for listener in (host, web):
            threading.Thread(target=listener.serve_forever, daemon=True).start()
            stack.callback(listener.shutdown)
        browser = stack.enter_context(sync_playwright()).chromium.connect_over_cdp(args.cdp)
        for width in (640, 720):
            with browser.new_context() as context:
                exercise(context.new_page(), f'http://127.0.0.1:{web.server_port}', width, args.screenshots)


if __name__ == '__main__':
    main()
