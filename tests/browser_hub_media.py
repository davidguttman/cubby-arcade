#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.65.2"]
# ///
"""Real shared hub: games are 3:2, so the hub's picture boxes are 3:2.

A 3:2 game's cover fills the stage, its shelf card and the remove-game picture with no
bands; an older 4:3 game's cover is shown whole (pillarboxed), never stretched.
No server or remote media is needed. --screenshots DIR saves a frame per screen size,
and --wide/--square take real cover files instead of the flat test pictures.
"""
import argparse
import asyncio
import base64
import json
import mimetypes
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZES = [(720, 480, 'rg34xxsp'), (640, 480, 'rg353v'), (1280, 800, None), (390, 844, None)]


def flat(width, height, fill):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">'
           f'<rect width="{width}" height="{height}" fill="{fill}"/></svg>')
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg.encode()).decode()


def picture(path, fallback):
    if not path:
        return fallback
    kind = mimetypes.guess_type(path)[0] or 'image/png'
    return f'data:{kind};base64,' + base64.b64encode(Path(path).read_bytes()).decode()


def fixture(profile, wide, square):
    css = ''.join((ROOT / 'runtime/core' / name).read_text() for name in ('screen.css', 'hub.css'))
    scripts = ''.join('<script>' + (ROOT / 'runtime/core' / name).read_text() + '</script>'
                      for name in ('preferences.js', 'input.js', 'hub.js'))
    games = [{'id': 'wide', 'artwork': wide, 'entrypoint': '/games/wide'},
             {'id': 'square', 'artwork': square, 'entrypoint': '/games/square'}]
    games += [{'id': f'game-{i}', 'artwork': wide if i % 2 else square, 'entrypoint': f'/games/{i}'} for i in range(4)]
    setup = ('window.CubbyDeviceProfile=' + json.dumps(profile) + ';' if profile else '') + 'const games=' + json.dumps(games) + ''';
    window.HandheldPlatform={createPlatform:()=>({capabilities:{uninstall:true},library:async()=>games.map(g=>({...g})),catalog:async()=>games.map(g=>({...g})),uninstall:async()=>{}})};
    window.hub=HandheldHub.mount(document.querySelector('#hub'));
    '''
    return ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><style>' + css
            + '</style><body class="hub"><main id="hub"></main>' + scripts + '<script>' + setup + '</script>')


MEASURE = '''(el) => {
  const r=el.getBoundingClientRect(),s=getComputedStyle(el);
  const out={width:r.width,height:r.height,fit:s.objectFit};
  if(el.tagName==='IMG'&&el.naturalWidth){
    const box=r.width/r.height,own=el.naturalWidth/el.naturalHeight;
    out.own=own;
    // What object-fit draws inside the box.
    if(s.objectFit==='contain'){out.drawnWidth=own>box?r.width:r.height*own;out.drawnHeight=own>box?r.width/own:r.height;}
    else if(s.objectFit==='cover'){out.drawnWidth=r.width;out.drawnHeight=r.height;}
    else{out.drawnWidth=r.width;out.drawnHeight=r.height;out.stretched=Math.abs(box-own)>0.01;}
  }
  return out;
}'''


def close(a, b, tolerance=1.5):
    return abs(a - b) <= tolerance


def check_box(name, box, *, fills):
    assert close(box['width'] / box['height'], 1.5, 0.02), f'{name}: box is not 3:2: {box}'
    if 'own' not in box:
        return
    assert box['fit'] in ('contain', 'cover'), f'{name}: picture can stretch: {box}'
    if fills:
        assert close(box['drawnWidth'], box['width']) and close(box['drawnHeight'], box['height']), f'{name}: 3:2 picture is banded: {box}'
    elif box['fit'] == 'contain':
        assert close(box['drawnHeight'], box['height']) and box['drawnWidth'] < box['width'] - 4, f'{name}: 4:3 picture not shown whole: {box}'


async def exercise(screenshots, wide_path, square_path, executable=None):
    from playwright.async_api import async_playwright
    wide = picture(wide_path, flat(1620, 1080, '#e9a23b'))
    square = picture(square_path, flat(1440, 1080, '#3bb8e9'))
    async with async_playwright() as automation:
        browser = await automation.chromium.launch(headless=True, executable_path=executable)
        try:
            for width, height, profile in SIZES:
                page = await browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce')
                html = fixture(profile, wide, square)
                await page.route('https://media.test/', (lambda body: lambda route: route.fulfill(content_type='text/html', body=body))(html))
                await page.goto('https://media.test/')
                await page.locator('.game-card').nth(5).wait_for()
                await page.evaluate("hub.show('store')")
                for game, fills in (('wide', True), ('square', False)):
                    card = page.locator(f'.game-card[data-game-id="{game}"]').first
                    await card.locator('img').evaluate('(img)=>img.decode()')
                    check_box(f'{width}x{height} {game} card', await card.locator('img').evaluate(MEASURE), fills=fills)
                    await card.click()
                    poster = page.locator('.detail:not([hidden]) .stage img').first
                    await poster.wait_for()
                    await page.wait_for_function('(img)=>img.complete&&img.naturalWidth>0', arg=await poster.element_handle())
                    await page.wait_for_timeout(350)
                    stage = await page.locator('.detail:not([hidden]) .stage').evaluate(MEASURE)
                    check_box(f'{width}x{height} {game} stage', stage, fills=fills)
                    check_box(f'{width}x{height} {game} poster', await poster.evaluate(MEASURE), fills=fills)
                    layout = await page.evaluate('''() => {
                      const hero=document.querySelector('.hero').getBoundingClientRect(),stage=document.querySelector('.detail:not([hidden]) .stage').getBoundingClientRect();
                      const actions=document.querySelector('.detail-actions').getBoundingClientRect();
                      return {hero:[hero.left,hero.top,hero.right,hero.bottom],stage:[stage.left,stage.top,stage.right,stage.bottom],
                        actions:[actions.left,actions.top,actions.right,actions.bottom],page:[document.body.scrollWidth,innerWidth]};
                    }''')
                    h, s, a = layout['hero'], layout['stage'], layout['actions']
                    assert s[0] >= h[0] - 1 and s[2] <= h[2] + 1 and s[1] >= h[1] - 1 and s[3] <= h[3] + 1, f'{width}x{height}: stage leaves the hero {layout}'
                    assert a[2] - a[0] >= 80 and (a[0] >= s[2] - 1 or a[1] >= s[3] - 1), f'{width}x{height}: actions squeezed or overlapping {layout}'
                    assert layout['page'][0] <= layout['page'][1], f'{width}x{height}: page scrolls sideways {layout}'
                    if screenshots:
                        screenshots.mkdir(parents=True, exist_ok=True)
                        await page.screenshot(path=str(screenshots / f'store-{game}-{width}x{height}.png'))
                    await page.locator('.uninstall-game').click()
                    removal = page.locator('.uninstall-picture img')
                    await removal.wait_for()
                    await page.wait_for_function('(img)=>img.complete&&img.naturalWidth>0', arg=await removal.element_handle())
                    check_box(f'{width}x{height} {game} remove picture', await removal.evaluate(MEASURE), fills=True)
                    if screenshots and game == 'wide' and profile:
                        await page.screenshot(path=str(screenshots / f'remove-{game}-{width}x{height}.png'))
                    await page.locator('.cancel-uninstall').click()
                    await page.keyboard.press('Escape')
                    await page.wait_for_timeout(100)
                # Feed covers on the feeds page use the same picture shape.
                feed = await page.evaluate('''(art) => {
                  const box=document.createElement('div');box.className='feed-covers';document.querySelector('#hub').append(box);
                  const img=new Image();img.src=art;box.append(img);return img.decode().then(()=>img);
                }''', wide)
                covers = await page.locator('.feed-covers img').last.evaluate(MEASURE)
                check_box(f'{width}x{height} feed cover', covers, fills=True)
                print(f'{width}x{height} ({profile or "browser"}): 3:2 stage/card/remove/feed boxes; 3:2 fills, 4:3 whole')
                await page.close()
        finally:
            await browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--wide', help='a 3:2 cover file')
    parser.add_argument('--square', help='a 4:3 cover file')
    parser.add_argument('--browser-executable')
    args = parser.parse_args()
    asyncio.run(exercise(args.screenshots, args.wide, args.square, args.browser_executable))
