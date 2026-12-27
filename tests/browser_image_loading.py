#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.65.2"]
# ///
"""Real shared hub: what a game picture's box shows before its cover arrives.

Cover requests are held, then answered or refused. While held, every picture box (shelf
card, circular copy, stage, feed strip) draws the waiting Cubby house; refused, the
sleeping one; answered, the cover, in exactly the same box. Browsing between covers that
were already fetched never flashes the house. The handheld and reduced motion show it still.
No server or remote media is needed. --screenshots DIR saves each state per screen size.
"""
import argparse
import asyncio
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SIZES = [(720, 480, 'rg34xxsp', False), (640, 480, 'rg353v', False), (1280, 800, None, False), (1280, 800, None, True)]
COLOURS = ['#e9a23b', '#3bb8e9', '#d9534f', '#5fd6a4', '#b06ad9', '#f2d14b', '#4b7bf2', '#f28b4b']
FEED = 'https://feed.test/catalog'


def cover(index):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="540" height="360"><rect width="540" height="360" fill="{COLOURS[index % 8]}"/>'
            f'<circle cx="{150 + 40 * (index % 5)}" cy="200" r="90" fill="#fff" opacity=".85"/></svg>')


def fixture(profile):
    css = ''.join((ROOT / 'runtime/core' / name).read_text() for name in ('screen.css', 'hub.css'))
    scripts = ''.join('<script>' + (ROOT / 'runtime/core' / name).read_text() + '</script>'
                      for name in ('preferences.js', 'input.js', 'game-feeds.js', 'hub.js'))
    games = [{'id': f'g{i}', 'artwork': f'/art/{i}/full.svg', 'entrypoint': f'/games/{i}', 'manifest_url': f'/m/{i}.json',
              'media': {'thumbnail': {'url': f'/art/{i}/thumb.svg'}, 'artwork': {'url': f'/art/{i}/hero.svg'}},
              '_source': {'feed_url': FEED}} for i in range(8)]
    setup = ('window.CubbyDeviceProfile=' + json.dumps(profile) + ';' if profile else '') + 'const games=' + json.dumps(games) + ''';
    const feeds={schema:1,feeds:[{name:'Cubby',url:''' + json.dumps(FEED) + ''',enabled:true}]};
    window.HandheldPlatform={createPlatform:()=>({capabilities:{uninstall:true,install:true},library:async()=>games.slice(0,5).map(g=>({...g})),
      catalog:async()=>games.map(g=>({...g})),uninstall:async()=>{},install:async()=>{},feedConfig:async()=>feeds,setFeedConfig:async x=>x,feedStatus:async()=>({})})};
    window.hub=HandheldHub.mount(document.querySelector('#hub'));
    '''
    return ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><style>' + css
            + '</style><body class="hub"><main id="hub"></main>' + scripts + '<script>' + setup + '</script>')


# Every game picture on screen: where its box is and what it is drawing.
REPORT = '''() => [...document.querySelectorAll('.shelf img,.stage img,.feed-covers img')].filter(img=>img.offsetParent).map(img=>{
  const r=img.getBoundingClientRect(),s=getComputedStyle(img),box=img.closest('.game-card,.shelf-copy,.stage,.feed-covers');
  return {where:box.className.split(' ')[0],art:img.dataset.art||'',box:[r.left,r.top,r.width,r.height].map(n=>Math.round(n*10)/10),
    content:s.content.slice(0,24),animation:s.animationName,loaded:img.complete&&img.naturalWidth>0,alt:img.alt};
})'''


class Covers:
    """Holds every cover request until told what to do with it."""

    def __init__(self):
        self.mode, self.held = 'hold', []

    async def handle(self, route):
        if self.mode == 'hold':
            self.held.append(route)
        elif self.mode == 'refuse':
            await route.abort()
        else:
            await route.fulfill(content_type='image/svg+xml', body=cover(int(route.request.url.split('/art/')[1].split('/')[0])))

    async def some(self, count):
        """Answer only the first few held covers; the rest stay on their way."""
        now, self.held = self.held[:count], self.held[count:]
        for route in now:
            await route.fulfill(content_type='image/svg+xml', body=cover(int(route.request.url.split('/art/')[1].split('/')[0])))

    async def settle(self, mode):
        self.mode, held, self.held = mode, self.held, []
        for route in held:
            await self.handle(route)


# How many shelf cards are drawn, and whether the one under the cursor is among the hidden.
SHELF = """() => {const cards=[...document.querySelectorAll('.shelf .game-card')],hidden=c=>getComputedStyle(c).visibility==='hidden';
  return {drawn:cards.filter(c=>!hidden(c)).length,hidden_selected:cards.filter(c=>hidden(c)&&(c.classList.contains('is-selected')||c===document.activeElement)).length};}"""


def boxes(report):
    return [(item['where'], item['box']) for item in report]


async def open_hub(browser, width, height, profile, reduced, covers, view):
    page = await browser.new_page(viewport={'width': width, 'height': height}, reduced_motion='reduce' if reduced else 'no-preference')
    html = fixture(profile)
    await page.route('https://media.test/art/**', covers.handle)
    await page.route('https://media.test/', lambda route: route.fulfill(content_type='text/html', body=html))
    # Held pictures keep the page from ever finishing its load.
    await page.goto('https://media.test/' + ('#options' if view == 'feeds' else ''), wait_until='commit')
    if view == 'feeds':
        a, op, b = (await page.locator('.gate-question').inner_text()).removeprefix("What's ").removesuffix('?').split()
        for digit in str(int(a) + int(b) if op == '+' else int(a) * int(b)):
            await page.locator('.gate-pad').get_by_role('button', name=digit, exact=True).click()
        await page.locator('.gate-submit').click()
        await page.locator('.advanced-settings').click()
        await page.locator('.manage-feeds').click()
        await page.locator('.feed-covers img').first.wait_for(state='attached')
    else:
        await page.locator('.game-card').nth(3).wait_for(state='attached')
        if view == 'store':
            await page.evaluate("hub.show('store')")
            await page.locator('.game-card').nth(6).wait_for(state='attached')
    await page.wait_for_timeout(500)  # past the stage's own entrance
    return page


async def settled(page, state):
    await page.wait_for_function('(state)=>[...document.querySelectorAll(".shelf img,.stage img,.feed-covers img")].filter(i=>i.offsetParent).every(i=>state.includes(i.dataset.art))', arg=state)


async def exercise(screenshots, executable=None, engine='chromium'):
    from playwright.async_api import async_playwright
    async with async_playwright() as automation:
        browser = await getattr(automation, engine).launch(headless=True, executable_path=executable)
        try:
            for width, height, profile, reduced in SIZES:
                label = f'{width}x{height} ({profile or "browser"}{", reduced motion" if reduced else ""})'
                still = bool(profile) or reduced

                async def save(page, name):
                    if screenshots and not reduced:
                        screenshots.mkdir(parents=True, exist_ok=True)
                        await page.screenshot(path=str(screenshots / f'{name}-{width}x{height}.png'))

                for view in ('store', 'library', 'feeds'):
                    # Waiting, then the covers arrive.
                    covers = Covers()
                    page = await open_hub(browser, width, height, profile, reduced, covers, view)
                    waiting = await page.evaluate(REPORT)
                    assert len(waiting) >= (3 if view == 'feeds' else 4), f'{label} {view}: pictures missing {waiting}'
                    for item in waiting:
                        assert item['art'] == 'loading' and not item['loaded'], f'{label} {view}: not waiting {item}'
                        assert item['content'].startswith('url("data:image/svg+xml'), f'{label} {view}: no waiting picture {item}'
                        assert item['alt'] == '', f'{label} {view}: words {item}'
                        assert item['animation'] == 'none', f'{label} {view}: the ring turns by itself; the picture does not pulse {item}'
                        assert abs(item['box'][2] / item['box'][3] - 1.5) < 0.03, f'{label} {view}: box is not 3:2 {item}'
                    await save(page, f'{view}-waiting')
                    if view != 'feeds':
                        # Only the child-facing views are wordless. Game feeds opens over labeled adult settings.
                        assert await page.evaluate('document.documentElement.innerText.trim()') in ('', 'Cubby'), f'{label} {view}: words on screen'
                        # On the shelf a cover still on its way draws no square at all; only the card under the cursor shows the house.
                        assert await page.evaluate(SHELF) == {'drawn': 1, 'hidden_selected': 0}, f'{label} {view}: empty squares on the shelf {await page.evaluate(SHELF)}'
                        await covers.some(6)
                        await page.wait_for_timeout(700)
                        partly = await page.evaluate(SHELF)
                        assert partly['drawn'] > 1 and partly['hidden_selected'] == 0, f'{label} {view}: covers did not appear as they arrived {partly}'
                        assert boxes(await page.evaluate(REPORT)) == boxes(waiting), f'{label} {view}: the shelf moved as covers arrived'
                        await save(page, f'{view}-streaming')
                    await covers.settle('answer')
                    await settled(page, ['shown', 'ready'])
                    await page.wait_for_timeout(320)  # past a card's own entrance, which scales it for a moment
                    arrived = await page.evaluate(REPORT)
                    assert boxes(arrived) == boxes(waiting), f'{label} {view}: layout moved when covers arrived\n{boxes(waiting)}\n{boxes(arrived)}'
                    for item in arrived:
                        assert item['loaded'] and item['content'] == 'normal', f'{label} {view}: cover not drawn {item}'
                        assert item['animation'] == ('none' if still else 'art-in'), f'{label} {view}: arrival motion {item}'
                    await page.wait_for_timeout(350)
                    if view != 'feeds':
                        assert await page.evaluate("[...document.querySelectorAll('.shelf .game-card,.shelf .shelf-copy')].filter(c=>c.offsetParent&&getComputedStyle(c).visibility==='hidden').length") == 0, f'{label} {view}: a card stayed hidden after its cover arrived'
                    await save(page, f'{view}-arrived')

                    if view != 'feeds':
                        # Covers already fetched: browsing must never flash the house on the stage.
                        await page.evaluate('''() => {window.seen=[];new MutationObserver(()=>seen.push(document.querySelector('.detail .stage img').dataset.art))
                          .observe(document.querySelector('.detail .stage img'),{attributes:true,attributeFilter:['data-art']});}''')
                        for key in ('ArrowRight', 'ArrowRight', 'ArrowLeft', 'ArrowRight'):
                            await page.keyboard.press(key)
                            await page.wait_for_timeout(120)
                        await page.wait_for_timeout(300)
                        assert 'loading' not in await page.evaluate('seen'), f'{label} {view}: the house flashed between fetched covers'
                    await page.close()

                    # Refused: the sleeping house, in the same boxes.
                    covers = Covers()
                    covers.mode = 'refuse'
                    page = await open_hub(browser, width, height, profile, reduced, covers, view)
                    await settled(page, ['failed'])
                    failed = await page.evaluate(REPORT)
                    assert boxes(failed) == boxes(waiting), f'{label} {view}: layout differs when covers fail'
                    if view != 'feeds':
                        assert await page.evaluate("[...document.querySelectorAll('.shelf .game-card')].filter(c=>getComputedStyle(c).visibility==='hidden').length") == 0, f'{label} {view}: a game whose cover failed is off the shelf'
                    for item in failed:
                        assert item['content'].startswith('url("data:image/svg+xml') and item['animation'] == 'none', f'{label} {view}: failed picture {item}'
                    assert failed[0]['content'] and await page.evaluate('''() => {const a=document.createElement('img'),b=document.createElement('img');a.dataset.art='loading';b.dataset.art='failed';
                      document.querySelector('#hub').append(a,b);const differ=getComputedStyle(a).content!==getComputedStyle(b).content;a.remove();b.remove();return differ;}'''), f'{label}: failed looks like waiting'
                    await save(page, f'{view}-failed')
                    await page.close()
                print(f'{label}: waiting, arrived and failed pictures share one box in Store, Library and feeds; no flash between fetched covers')
        finally:
            await browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--screenshots', type=Path)
    parser.add_argument('--browser-executable')
    parser.add_argument('--engine', default='chromium', choices=('chromium', 'webkit', 'firefox'))
    args = parser.parse_args()
    asyncio.run(exercise(args.screenshots, args.browser_executable, args.engine))
