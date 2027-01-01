#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.65.2", "pillow"]
# ///
"""Draws Cubby's look and writes it into the runtime.

    uv run --script scripts/look/build.py --browser-executable /usr/bin/chromium

source.json holds the icons as smooth shapes; this puts them on a pixel grid. sky.png is the quiet lake behind
everything, painted by image generation as a calm version of the boot screen. logo/ holds Cubby and the logo, and faces/
the players' pictures: characters from the games, drawn at one scale. The result is committed, so nothing here runs at
build or release time. It replaces what sits between the "look:" marks in hub.js, avatars.js,
parents.js and the stylesheets, and the icons of the phone page, the web demo and the Windows app. The font is IBM Plex Mono (OFL), cut to Latin letters and renamed as that licence asks.
"""
import argparse, base64, io, json, re, sys
from pathlib import Path
from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTLINED = {'wifi', 'update', 'players', 'headphones', 'phone', 'quit', 'diagnostics', 'controller', 'trash', 'back'}
PHONE = ('back', 'next', 'raise', 'lower', 'pencil', 'check')
TABS = {'home': 'home', 'games': 'library', 'feeds': 'store', 'settings': 'options'}
RASTER = '''async ({lines}) => {
  const canvas = n => { const c = document.createElement('canvas'); c.width = c.height = n; return c.getContext('2d', {willReadFrequently: true}); };
  const icons = {};
  for (const [name, d] of Object.entries(lines)) {
    const x = canvas(24); x.lineWidth = 2.9; x.lineCap = 'square'; x.lineJoin = 'miter'; x.stroke(new Path2D(d));
    const a = x.getImageData(0, 0, 24, 24).data; icons[name] = Array.from({length: 24}, (_, j) => Array.from({length: 24}, (_, i) => a[(j * 24 + i) * 4 + 3] > 120 ? 1 : 0));
  }
  return {icons};
}'''


def runs(cells):
    """Path data for the filled cells: one bar per run, joined with the rows below that match it."""
    bars = {}
    for y, row in enumerate(cells):
        x = 0
        while x < len(row):
            if not row[x]: x += 1; continue
            w = 1
            while x + w < len(row) and row[x + w]: w += 1
            key = (x, w)
            if key in bars and bars[key][-1][1] == y: bars[key][-1][1] = y + 1
            else: bars.setdefault(key, []).append([y, y + 1])
            x += w
    return ''.join(f'M{x} {a}h{w}v{b - a}h-{w}z' for (x, w), spans in bars.items() for a, b in spans)


def outline(cells):
    n = len(cells); on = lambda i, j: 0 <= i < n and 0 <= j < n and cells[j][i]
    return [[not cells[j][i] and any(on(i + u, j + v) for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1))) for i in range(n)] for j in range(n)]


def layers(rows, fills):
    colours = []
    for row in rows:
        for c in row:
            if c and c in fills and c not in colours: colours.append(c)
    return ''.join(f'<path fill="{fills[c]}" d="{runs([[x == c for x in row] for row in rows])}"/>' for c in colours)


def pixels(name):
    """A small picture as path data, one path per colour."""
    im = Image.open(HERE / name).convert('RGBA'); rows = [[im.getpixel((x, y)) for x in range(im.width)] for y in range(im.height)]
    rows = [['#%02x%02x%02x' % p[:3] if p[3] else '' for p in row] for row in rows]
    return layers(rows, {c: c for row in rows for c in row if c})


def tile(name, colour):
    """A player's picture: the character on a square of their own colour, in a dark frame, as a small PNG."""
    im = Image.open(HERE / 'faces' / f'{name}.png').convert('RGBA'); im = im.crop(im.getbbox()); px = im.load(); w, h = im.size
    dark = min((px[x, y][:3] for x in range(w) for y in range(h) if px[x, y][3]), key=sum)
    solid = lambda x, y: 0 <= x < w and 0 <= y < h and px[x, y][3] > 0
    for x, y in [(x, y) for x in range(w) for y in range(h) if solid(x, y)]:   # close any gap in the outline
        beside = sum(solid(x + u, y + v) for u, v in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        if beside < 4 and y < h - 1 and sum(px[x, y][:3]) > 260: px[x, y] = (0, 0, 0, 0) if beside < 3 else dark + (255,)
    out = Image.new('RGBA', (56, 56)); d = ImageDraw.Draw(out); d.rectangle((2, 0, 53, 55), '#1a0d2e'); d.rectangle((0, 2, 55, 53), '#1a0d2e'); d.rectangle((2, 2, 53, 53), colour)
    out.alpha_composite(im, ((56 - w) // 2, 54 - h)); d.rectangle((2, 54, 53, 55), '#1a0d2e')
    raw = io.BytesIO(); out.quantize(48, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE).save(raw, 'PNG', optimize=True)
    return 'data:image/png;base64,' + base64.b64encode(raw.getvalue()).decode()


def phone_icons(cubby):
    """The phone page's pictures: Cubby, the logo, and the app icons, which are Cubby on the lake's evening sky at a whole-number size."""
    icons, site = ROOT / 'parents/icons', ROOT / 'website'
    (icons / 'cubby.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 56 65" shape-rendering="crispEdges">{cubby}</svg>\n')
    (icons / 'favicon.svg').write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-5 0 65 65" shape-rendering="crispEdges">{cubby}</svg>\n')
    for place in (icons, site): (place / 'logo.png').write_bytes((HERE / 'logo/logo-wide.png').read_bytes())
    (site / 'favicon.svg').write_bytes((icons / 'favicon.svg').read_bytes())
    art = Image.open(HERE / 'logo/cubby.png').convert('RGBA'); sky = Image.open(HERE / 'sky.png').convert('RGB')
    for name, size, scale in (('icon-192', 192, 2), ('icon-512', 512, 6), ('maskable-512', 512, 4), ('apple-touch-icon', 180, 2)):
        # The sky's own pixels stay the size of Cubby's, so the icon is one picture.
        cells = -(-size // scale); view = sky.resize((sky.width * cells // 160, sky.height * cells // 160), Image.Resampling.NEAREST) if cells > 160 else sky
        left = (view.width - cells) // 2; bottom = view.height
        out = view.crop((left, bottom - cells, left + cells, bottom)).convert('RGBA')
        out.alpha_composite(art, ((cells - art.width) // 2, (cells - art.height) // 2))
        out = out.resize((cells * scale, cells * scale), Image.Resampling.NEAREST); cut = (cells * scale - size) // 2
        out.crop((cut, cut, cut + size, cut + size)).convert('RGB').quantize(64, dither=Image.Dither.NONE).save(icons / f'{name}.png', optimize=True)
        (site / f'{name.replace("maskable", "icon-maskable")}.png').write_bytes((icons / f'{name}.png').read_bytes())
    Image.open(icons / 'icon-512.png').convert('RGBA').save(ROOT / 'assets/desktop/icon.ico', sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])
    Image.open(icons / 'icon-192.png').convert('RGB').save(site / 'favicon.ico', sizes=[(16, 16), (32, 32), (48, 48)])


def frame(face, light, lip, edge='#1a0d2e', u=3):
    """A stretchable pixel frame: 12 units square, used as a border image with 3, 3, 4 and 3 unit edges."""
    def bar(x, y, w, h, c): return f"<path fill='{c}' d='M{x} {y}h{w}v{h}h-{w}z'/>"
    body = (f"<path fill='{edge}' d='M1 0h10v1h1v10h-1v1H1v-1H0V1h1z'/>" + bar(2, 1, 8, 10, face) + bar(1, 2, 10, 8, face))
    if light: body += bar(2, 1, 8, 1, light)
    if lip: body += bar(1, 9, 10, 1, lip) + bar(2, 10, 8, 1, lip)
    svg = (f"<svg xmlns='http://www.w3.org/2000/svg' width='{12 * u}' height='{12 * u}' viewBox='0 0 12 12' shape-rendering='crispEdges'>{body}</svg>")
    return 'url("data:image/svg+xml,' + svg.replace('#', '%23').replace('<', '%3C').replace('>', '%3E') + '")'


def data(name, kind): return f'url("data:{kind};base64,{base64.b64encode((HERE / "out" / name).read_bytes()).decode()}")'


def between(path, mark, text):
    file = ROOT / path; source = file.read_text()
    pattern = re.compile(r'(/\* look:' + mark + r' [^\n]*\*/\n).*?(/\* look:end \*/)', re.S)
    if not pattern.search(source): sys.exit(f'{path}: no look:{mark} mark')
    file.write_text(pattern.sub(lambda m: m[1] + text + '\n' + m[2], source))


def main(executable):
    from playwright.sync_api import sync_playwright
    source = json.loads((HERE / 'source.json').read_text())
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable); page = browser.new_page()
        drawn = page.evaluate(RASTER, {'lines': {**source['lines'], **source['phone']['lines']}}); browser.close()
    q = lambda text: "'" + text + "'"
    icons = ','.join(f'{name}:{q(runs(cells))}' for name, cells in drawn['icons'].items() if name in source['lines'])
    edges = ',\n '.join(f'{name}:{q(runs(outline(drawn["icons"][name])))}' for name in sorted(OUTLINED))
    cubby = pixels('logo/cubby.png')
    art = ',\n '.join(f'{name}:{q(layers([[c if c != "." else "" for c in row] for row in rows], source["palette"]))}' for name, rows in source['art'].items())
    between('runtime/core/hub.js', 'icons', f'const paths={{\n {icons}}};\nconst edges={{{edges}}};\nconst art={{{art}}};\nconst cubbyArt={q(cubby)};')
    faces = ',\n    '.join(f"{id}: {{name: '{name}', color: '{colour}', art: '{tile(file, colour)}'}}" for id, (name, colour, file) in source['faces'].items())
    between('runtime/core/avatars.js', 'faces', f'  const faces = {{\n    {faces}\n  }};')
    phone = ',\n    '.join(f'{name}: {q(runs(drawn["icons"][name]))}' for name in PHONE)
    tabs = ',\n    '.join(f'{tab}: {q(layers([[c if c != "." else "" for c in row] for row in {**source["art"], **source["phone"]["art"]}[name]], source["palette"]))}' for tab, name in TABS.items())
    between('parents/parents.js', 'icons', f'  const LINES = {{\n    {phone}}};\n  const PICTURES = {{\n    {tabs}}};')
    phone_icons(cubby)
    lost = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 192 128" shape-rendering="crispEdges"><path fill="#1a0d2e" d="M0 0h192v128H0z"/><g opacity=".4" transform="translate(68 31)">{cubby}</g></svg>'
    lost = lost.replace('"', "'").replace('#', '%23').replace('<', '%3C').replace('>', '%3E')
    lost = f'url("data:image/svg+xml,{lost}")'
    between('runtime/core/hub.css', 'lost', f'.hub img[data-art=failed]{{content:{lost};background:#1a0d2e {lost} center/cover no-repeat;image-rendering:auto}}')
    between('website/play.html', 'sky', f'html{{--sky:{data("../sky.png", "image/png")}}}')
    keys = {'key': ('#e8e0f7', '#fff', '#b2a2d6'), 'on': ('#f9f871', '#fffde0', '#d8b93c'), 'go': ('#ff6ec7', '#ffc0e6', '#d0308f'),
            'yes': ('#5ffbf1', '#d9fffc', '#2bb5b0'), 'no': ('#ff8f7f', '#ffc9c0', '#c4483a'), 'down': ('#b2a2d6', '#8672b4', ''),
            'panel': ('#e8e0f7', '#fff', ''), 'field': ('#fff', '', ''), 'dark': ('#2d1b4e', '', '')}
    # The rim is only an edge: the picture it frames shows through, with its corners trimmed.
    rim = ("<svg xmlns='http://www.w3.org/2000/svg' width='36' height='36' viewBox='0 0 12 12' shape-rendering='crispEdges'>"
           "<path fill='#1a0d2e' fill-rule='evenodd' d='M1 0h10v1h1v10h-1v1H1v-1H0V1h1zM2 1v1H1v8h1v1h8v-1h1V2h-1V1z'/></svg>")
    rim = 'url("data:image/svg+xml,' + rim.replace('#', '%23').replace('<', '%3C').replace('>', '%3E') + '")'
    sheet = (f'@font-face{{font-family:"Cubby Mono";src:{data("mono-SemiBold.woff2", "font/woff2")} format("woff2");font-weight:400 650}}\n'
             f'@font-face{{font-family:"Cubby Mono";src:{data("mono-Bold.woff2", "font/woff2")} format("woff2");font-weight:651 900}}\n'
             ':root{--void:#1a0d2e;--ink:#261642;--soft:#5b4a80;--face:#e8e0f7;--pink:#ff6ec7;--cyan:#5ffbf1;--yellow:#f9f871;--rose:#a3126f;--mono:"Cubby Mono",ui-monospace,Menlo,monospace;\n'
             + ''.join(f'--{n}:{frame(*c)};\n' for n, c in keys.items()) + f'--rim:{rim};\n--sky:{data("../sky.png", "image/png")}}}')
    for path in ('runtime/core/hub.css', 'rocknix/adult/network.css', 'parents/parents.css', 'website/style.css'): between(path, 'kit', sheet)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--browser-executable')
    main(parser.parse_args().browser_executable)
