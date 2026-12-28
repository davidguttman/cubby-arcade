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


def exercise(page, origin, width, captures, audio):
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
    indicator = page.locator('.headphones-indicator')
    wifi = page.locator('.wifi-indicator')
    battery = page.locator('.battery-indicator')
    wifi.wait_for()
    battery.wait_for()
    assert indicator.count() == 1 and indicator.is_hidden()
    positions = [item.bounding_box() for item in (wifi, battery)]
    assert page.locator('.settings-tile').count() == 0
    a, op, b = re.fullmatch(r"What's (\d) ([+×]) (\d)\?", question).groups()
    for digit in str(int(a) + int(b) if op == '+' else int(a) * int(b)):
        page.get_by_role('button', name=digit, exact=True).click()
    page.locator('.gate-submit').click()
    tile = page.get_by_role('button', name='Bluetooth headphones')
    phone = page.get_by_role('button', name='Parent app', exact=True)
    phone.wait_for()
    tiles = page.locator('.settings-tile')

    def check_menu(name, labels):
        assert tiles.all_inner_texts() == labels
        fits = 'p=>p.scrollHeight<=p.clientHeight && p.scrollWidth<=p.clientWidth'
        assert page.locator('.options-panel').evaluate(fits)
        assert tiles.evaluate_all(f'ts=>ts.every({fits})')
        capture(name)

    check_menu('settings', ['Wi-Fi', 'Updates', 'Players', 'Game feeds', 'Headphones', 'Parent app', 'Advanced', 'Power'])
    # Every tile in the main grid keeps a single line at the same type size.
    assert page.locator(".settings-tiles .setting-label").evaluate_all("""labels => {
        const size = getComputedStyle(labels[0]).fontSize;
        return labels.length === 8 && labels.every(label => getComputedStyle(label).fontSize === size &&
            label.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(label).lineHeight)));
    }""")
    positions_xy = tiles.evaluate_all('ts=>ts.map(t=>[t.offsetLeft,t.offsetTop])')
    columns, rows = (sorted(set(axis)) for axis in zip(*positions_xy))
    assert len(columns) == 4 and len(rows) == 2, positions_xy
    assert positions_xy == [[x, y] for y in rows for x in columns]
    assert tiles.first.evaluate('b=>b===document.activeElement')
    button(13)  # Down from Wi-Fi to headphones.
    assert tile.evaluate('b=>b===document.activeElement')
    button(15)
    assert phone.evaluate('b=>b===document.activeElement')
    button(0)
    page.get_by_role('button', name='Add a phone').wait_for()
    capture('phone')
    button(0)
    page.get_by_role('img', name='Pairing code').wait_for()
    assert page.locator('.phone-link').evaluate('d=>d.scrollHeight<=d.clientHeight && d.scrollWidth<=d.clientWidth')
    button(1)
    page.locator('.add-phone:focus').wait_for()
    button(1)
    assert phone.evaluate('b=>b===document.activeElement')
    button(15)
    advanced = page.get_by_role('button', name='Advanced', exact=True)
    assert advanced.evaluate('b=>b===document.activeElement')
    button(0)
    check_menu('advanced', ['Diagnostics', 'Controller setup', 'Game saves', 'Back'])
    diagnostics = page.get_by_role('button', name='Diagnostics')
    assert diagnostics.evaluate('b=>b===document.activeElement')
    button(0)
    page.wait_for_url(origin + '/adult/diagnostics')
    page.get_by_text('Turn on diagnostics', exact=True).wait_for()
    assert page.locator('#status').inner_text() == 'Off'
    page.keyboard.press('Escape')
    diagnostics.wait_for()
    assert diagnostics.evaluate('b=>b===document.activeElement')
    button(1)  # B goes up one level without asking the question again.
    assert advanced.evaluate('b=>b===document.activeElement')
    button(0)
    page.get_by_role('button', name='Back', exact=True).click()
    assert advanced.evaluate('b=>b===document.activeElement')
    button(14)
    button(14)
    assert tile.evaluate('b=>b===document.activeElement')
    button(0)
    page.wait_for_url(origin + '/adult/headphones')
    page.get_by_text('Cubby speaker').wait_for()
    capture('empty')
    button(0)  # Scan
    page.locator('.device button:focus').wait_for()
    capture('scan')
    button(0)  # Pair
    page.locator('.connected').wait_for()
    capture('paired')
    page.keyboard.press('Escape')
    tile.wait_for()
    assert tile.evaluate('b=>b===document.activeElement')
    indicator.wait_for()
    wifi.wait_for()
    battery.wait_for()
    assert indicator.get_attribute('aria-label') == 'Bluetooth headphones connected'
    assert indicator.inner_text() == ''
    box = indicator.bounding_box()
    nav = page.locator('.view-nav').bounding_box()
    assert nav['x'] + nav['width'] < box['x'] < box['x'] + box['width'] < positions[0]['x']
    assert [item.bounding_box() for item in (wifi, battery)] == positions
    capture('connected')
    # Lose and recover the audio sink without leaving the hub or unpairing.
    audio.route.side_effect = lambda preferred: None
    indicator.wait_for(state='hidden', timeout=8000)
    assert [item.bounding_box() for item in (wifi, battery)] == positions
    capture('disconnected')
    audio.route.side_effect = lambda preferred: preferred
    indicator.wait_for(timeout=8000)
    tile.click()
    page.locator('.connected').wait_for()
    # Reopening the page starts on Scan, not on the previously paired row.
    page.locator('#scan:focus').wait_for()
    page.wait_for_function('() => new Promise(resolve => requestAnimationFrame(() => resolve(true)))')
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
    print(width, 'gear → scan → pair → live HUD disconnect/reconnect → speaker → connect → forget → settings OK')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cdp', required=True)
    parser.add_argument('--screenshots', type=Path)
    args = parser.parse_args()
    with ExitStack() as stack:
        state = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(patch.object(server, 'mark_ui_ready'))
        stack.enter_context(patch.object(server.wifi, 'read_wifi', return_value={'available': True, 'connected': True}))
        stack.enter_context(patch.object(server.battery, 'read_battery', return_value={'available': True, 'level': 75, 'charging': False}))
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
        app.link.set_rooms = lambda me, rooms, relay: {}  # no real pairing relay
        web = stack.enter_context(server.make_server(app, 0))
        for listener in (host, web):
            threading.Thread(target=listener.serve_forever, daemon=True).start()
            stack.callback(listener.shutdown)
        browser = stack.enter_context(sync_playwright()).chromium.connect_over_cdp(args.cdp)
        for width, profile in ((640, 'rg353v'), (720, 'rg34xxsp')):
            app.device_profile = profile
            with browser.new_context() as context:
                exercise(context.new_page(), f'http://127.0.0.1:{web.server_port}', width, args.screenshots, audio)


if __name__ == '__main__':
    main()
