#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.65.2", "pillow"]
# ///
"""Draws Cubby's look and writes it into the runtime.

    uv run --script scripts/look/build.py --browser-executable /usr/bin/chromium

source.json holds the icons and faces as smooth shapes; this puts them on a pixel grid. The result is committed, so
nothing here runs at build or release time. It replaces what sits between the "look:" marks in hub.js, avatars.js and
the three stylesheets. The font is IBM Plex Mono (OFL), cut to Latin letters and renamed as that licence asks.
"""
import argparse, base64, json, re, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUTLINED = {'wifi', 'update', 'players', 'headphones', 'phone', 'quit', 'diagnostics', 'controller', 'trash', 'back'}
RASTER = '''async ({lines, faces}) => {
  const canvas = n => { const c = document.createElement('canvas'); c.width = c.height = n; return c.getContext('2d', {willReadFrequently: true}); };
  const icons = {}, tokens = {};
  for (const [name, d] of Object.entries(lines)) {
    const x = canvas(24); x.lineWidth = 2.9; x.lineCap = 'square'; x.lineJoin = 'miter'; x.stroke(new Path2D(d));
    const a = x.getImageData(0, 0, 24, 24).data; icons[name] = Array.from({length: 24}, (_, j) => Array.from({length: 24}, (_, i) => a[(j * 24 + i) * 4 + 3] > 120 ? 1 : 0));
  }
  const N = 36, S = 10;
  for (const [id, face] of Object.entries(faces)) {
    let s = face.svg; if (!/xmlns=/.test(s)) s = s.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
    const im = new Image(); im.src = 'data:image/svg+xml,' + encodeURIComponent(s.replace('<svg', '<svg width="360" height="360"')); await im.decode();
    const x = canvas(N * S); x.drawImage(im, 0, 0); const a = x.getImageData(0, 0, N * S, N * S).data;
    tokens[id] = Array.from({length: N}, (_, j) => Array.from({length: N}, (_, i) => {
      const seen = {}; // The colour most of the square has, so edges stay hard.
      for (let v = 0; v < S; v++) for (let u = 0; u < S; u++) { const p = ((j * S + v) * N * S + i * S + u) * 4, k = a[p + 3] < 128 ? '' : [a[p], a[p + 1], a[p + 2]].map(c => c.toString(16).padStart(2, '0')).join(''); seen[k] = (seen[k] || 0) + 1; }
      return Object.entries(seen).sort((p, q) => q[1] - p[1])[0][0];
    }));
  }
  return {icons, tokens};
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
    subprocess.run([sys.executable, HERE / 'sky.py'], check=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=executable); page = browser.new_page()
        drawn = page.evaluate(RASTER, {'lines': source['lines'], 'faces': source['faces']}); browser.close()
    q = lambda text: "'" + text + "'"
    icons = ','.join(f'{name}:{q(runs(cells))}' for name, cells in drawn['icons'].items())
    edges = ',\n '.join(f'{name}:{q(runs(outline(drawn["icons"][name])))}' for name in sorted(OUTLINED))
    n = 36; token = runs([[(x - 17.5) ** 2 + (y - 17.5) ** 2 <= 18.05 ** 2 for x in range(n)] for y in range(n)])
    art = ',\n '.join(f'{name}:{q(layers([[c if c != "." else "" for c in row] for row in rows], source["palette"]))}' for name, rows in source['art'].items())
    between('runtime/core/hub.js', 'icons', f'const paths={{\n {icons}}};\nconst edges={{{edges}}};\nconst art={{{art}}};\nconst token={q(token)};')
    faces = ',\n    '.join(f"{id}: {{name: '{f['name']}', color: '{f['color']}', art: '{layers(drawn['tokens'][id], {c: '#' + c for row in drawn['tokens'][id] for c in row if c})}'}}" for id, f in source['faces'].items())
    between('runtime/core/avatars.js', 'faces', f'  const faces = {{\n    {faces}\n  }};')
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
             + ''.join(f'--{n}:{frame(*c)};\n' for n, c in keys.items()) + f'--rim:{rim};\n--sky:{data("sky.png", "image/png")};--sky-wide:{data("sky-wide.png", "image/png")}}}')
    for path in ('runtime/core/hub.css', 'rocknix/adult/network.css', 'parents/parents.css'): between(path, 'kit', sheet)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__); parser.add_argument('--browser-executable')
    main(parser.parse_args().browser_executable)
