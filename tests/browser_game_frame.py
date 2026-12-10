#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright", "pillow"]
# ///
"""The game frame on both Buddy panels, through the real host injection.

Each page is a game entrypoint like the shipped play.html files: the vendored
screen.css, the game's own canvas rule (3:2 for a moved game, 4:3 for one not
yet moved), a whole-number fit() that writes an inline width, and everything
runtime/game_shell.py injects. The panel is the browser viewport, so no real
handheld is needed.

A 3:2 test canvas is a 160x120 4:3 frame (yellow border) with a 10px red band
on each side. On the new Buddy (720x480) it fills the screen whole; on the old
Buddy (640x480) it fills the height, centred, and both red bands are cut off.
A 4:3 canvas fills the old Buddy and is pillarboxed at full height on the new.

    tests/browser_game_frame.py [--shots DIR]
"""
import argparse
import asyncio
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from runtime import game_shell  # noqa: E402

ORIGIN = 'https://frame.test'
WIDE_RULE = 'canvas#screen{width:min(100vw,calc(100vh * 3 / 2));width:min(100vw,calc(100dvh * 3 / 2));aspect-ratio:3/2}'
SQUARE_RULE = 'canvas#screen{width:min(100vw,calc(100vh * 4 / 3));width:min(100vw,calc(100dvh * 4 / 3));aspect-ratio:4/3}'
DRAW = '''const c=document.getElementById('screen'),x=c.getContext('2d'),band=(c.width-160)/2;
function paint(){const band=(c.width-160)/2;x.fillStyle='#d01818';x.fillRect(0,0,c.width,c.height);
x.fillStyle='#203a68';x.fillRect(band,0,160,120);x.fillStyle='#ffd23a';x.fillRect(band,0,160,1);x.fillRect(band,119,160,1);x.fillRect(band,0,1,120);x.fillRect(band+159,0,1,120);
for(let i=0;i<8;i++){x.fillStyle=i%2?'#ffffff':'#3ad06a';x.fillRect(band+20+i*15,52,8,16);}}
paint();window.paint=paint;
// The shipped games' whole-number fit, which writes an inline width.
function fit(){c.style.width='';const n=Math.floor(c.getBoundingClientRect().width/c.width);if(n>=1)c.style.width=c.width*n+'px';}
addEventListener('resize',fit);fit();'''


def game(width, rule):
    page = (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<link rel="stylesheet" href="core/screen.css"><style>{rule}</style>'
            f'<canvas id="screen" width="{width}" height="120"></canvas><script>{DRAW}</script></html>')
    return game_shell.inject(page.encode()).decode()


PAGES = {
    'wide.html': game(180, WIDE_RULE),          # a moved 3:2 game
    'wide-core.html': game(180, ''),            # a 3:2 game relying on core/screen.css alone
    'square.html': game(160, SQUARE_RULE),      # a 4:3 game not yet moved
}


async def route(request):
    path = request.request.url[len(ORIGIN):].split('?')[0]
    name = path.rsplit('/', 1)[-1]
    if path.startswith('/runtime/core/'):
        kind = 'text/css' if path.endswith('.css') else 'text/javascript'
        return await request.fulfill(content_type=kind, body=(ROOT / path.lstrip('/')).read_text())
    if path.startswith('/games/demo/core/screen.css'):
        return await request.fulfill(content_type='text/css', body=(ROOT / 'runtime/core/screen.css').read_text())
    if path.startswith('/games/demo/') and name in PAGES:
        return await request.fulfill(content_type='text/html', body=PAGES[name])
    return await request.fulfill(status=404, body='')


def colour(image, x, y):
    return image.getpixel((x, y))[:3]


def near(actual, expected, slack=40):
    return all(abs(a - b) <= slack for a, b in zip(actual, expected))


RED, BLUE, YELLOW, BLACKISH = (0xd0, 0x18, 0x18), (0x20, 0x3a, 0x68), (0xff, 0xd2, 0x3a), (0x10, 0x16, 0x14)

# panel, page, expected canvas rect, expected mode, pixel probes (x, y, colour)
CASES = [
    ((720, 480), 'wide.html', (0, 0, 720, 480), 'fit', [(2, 240, RED), (717, 240, RED), (41, 240, YELLOW), (60, 240, BLUE)]),
    ((720, 480), 'wide-core.html', (0, 0, 720, 480), 'fit', [(2, 240, RED), (717, 240, RED)]),
    ((640, 480), 'wide.html', (-40, 0, 720, 480), 'crop', [(1, 240, YELLOW), (638, 240, YELLOW), (20, 240, BLUE), (320, 2, YELLOW)]),
    ((640, 480), 'wide-core.html', (-40, 0, 720, 480), 'crop', [(1, 240, YELLOW), (638, 240, YELLOW)]),
    ((720, 480), 'square.html', (40, 0, 640, 480), 'fit', [(20, 240, BLACKISH), (700, 240, BLACKISH), (41, 240, YELLOW), (678, 240, YELLOW)]),
    ((640, 480), 'square.html', (0, 0, 640, 480), 'fit', [(1, 240, YELLOW), (638, 240, YELLOW), (20, 240, BLUE)]),
]


async def exercise(shots):
    from PIL import Image
    from playwright.async_api import async_playwright
    failures = []
    async with async_playwright() as automation:
        browser = await automation.chromium.launch(headless=True, args=['--mute-audio'])
        try:
            for (width, height), name, rect, mode, probes in CASES:
                context = await browser.new_context(viewport={'width': width, 'height': height})
                await context.route(ORIGIN + '/**', route)
                page = await context.new_page()
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                await page.goto(f'{ORIGIN}/games/demo/{name}')
                await page.wait_for_timeout(200)
                state = await page.evaluate('''()=>{const c=document.getElementById('screen'),r=c.getBoundingClientRect(),s=getComputedStyle(c);
                  return {rect:[r.left,r.top,r.width,r.height].map(v=>Math.round(v*100)/100),mode:document.documentElement.dataset.cubbyFrame,
                  rendering:s.imageRendering,fit:s.objectFit,scrollX:scrollX,scrollW:document.documentElement.scrollWidth}}''')
                image = Image.open(io.BytesIO(await page.screenshot()))
                label = f'{width}x{height} {name}'
                print(label, state)
                if tuple(state['rect']) != rect:
                    failures.append(f'{label}: rect {state["rect"]} != {rect}')
                if state['mode'] != mode:
                    failures.append(f'{label}: mode {state["mode"]} != {mode}')
                if state['rendering'] != 'pixelated':
                    failures.append(f'{label}: image-rendering {state["rendering"]}')
                if state['scrollX'] != 0:
                    failures.append(f'{label}: page scrolled to {state["scrollX"]}')
                if abs(state['rect'][2] / state['rect'][3] - (180 if 'wide' in name else 160) / 120) > 1e-3:
                    failures.append(f'{label}: canvas stretched {state["rect"]}')
                for x, y, want in probes:
                    got = colour(image, x, y)
                    if not near(got, want):
                        failures.append(f'{label}: pixel ({x},{y}) {got} != {want}')
                if shots:
                    image.save(Path(shots) / f'{width}x{height}-{name.removesuffix(".html")}.png')
                if errors:
                    failures.append(f'{label}: page errors {errors}')
                await context.close()

            # The decision follows the canvas: a game that grows its canvas from
            # 4:3 to 3:2 at run time is cropped from then on, and back again.
            context = await browser.new_context(viewport={'width': 640, 'height': 480})
            await context.route(ORIGIN + '/**', route)
            page = await context.new_page()
            await page.goto(f'{ORIGIN}/games/demo/square.html')
            await page.evaluate('()=>{const c=document.getElementById("screen");c.width=180;paint();}')
            await page.wait_for_timeout(100)
            grown = await page.evaluate('()=>[document.documentElement.dataset.cubbyFrame,Math.round(document.getElementById("screen").getBoundingClientRect().left)]')
            print('640x480 canvas grown to 180x120:', grown)
            if grown != ['crop', -40]:
                failures.append(f'grown canvas {grown}')
            await page.evaluate('()=>{const c=document.getElementById("screen");c.width=160;paint();}')
            await page.wait_for_timeout(100)
            shrunk = await page.evaluate('()=>[document.documentElement.dataset.cubbyFrame,Math.round(document.getElementById("screen").getBoundingClientRect().width)]')
            print('back to 160x120:', shrunk)
            if shrunk != ['fit', 640]:
                failures.append(f'shrunk canvas {shrunk}')
            await context.close()

            # A phone in portrait with the touch deck: never cropped, fits above the deck.
            context = await browser.new_context(viewport={'width': 390, 'height': 844}, has_touch=True, is_mobile=True)
            await context.route(ORIGIN + '/**', route)
            page = await context.new_page()
            await page.goto(f'{ORIGIN}/games/demo/wide.html')
            await page.wait_for_timeout(300)
            phone = await page.evaluate('''()=>{const c=document.getElementById('screen'),r=c.getBoundingClientRect();
              return {mode:document.documentElement.dataset.cubbyFrame,osd:document.documentElement.hasAttribute('data-cubby-osd'),rect:[r.left,r.top,r.width,r.height]}}''')
            print('390x844 phone with touch deck:', phone)
            if phone['mode'] != 'fit' or phone['rect'][0] < 0 or phone['rect'][0] + phone['rect'][2] > 390:
                failures.append(f'phone {phone}')
            if shots:
                await page.screenshot(path=str(Path(shots) / '390x844-phone-wide.png'))
            await context.close()
        finally:
            await browser.close()
    if failures:
        print('FAIL'); [print(' ', f) for f in failures]; sys.exit(1)
    print('PASS')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--shots')
    asyncio.run(exercise(parser.parse_args().shots))
