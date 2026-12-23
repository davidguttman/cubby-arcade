#!/usr/bin/env python3
"""Build the cloud launcher from source plus verified, independent game releases."""
import argparse
import json
from pathlib import Path
import sys
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import vm
import web
from runtime import catalog

PLAY_ORIGIN = 'https://play.cubbyarcade.com'


def legacy_manifests(urls):
    """Freeze only compatibility endpoints; current catalogs use publisher URLs.

    Resolve at the final publisher URL before exporting: a static copy must not
    reinterpret relative download paths against Cubby's unrelated origin.
    Invalid or unavailable metadata fails the build, never creates a fake offer.
    """
    result = {}
    with tempfile.TemporaryDirectory(prefix='cubby-metadata-') as temporary:
        for game, url in urls.items():
            target = Path(temporary) / 'manifest.json'
            final_url = catalog.download(url, target, catalog.MAX_RELEASE)
            result[game] = catalog.validate_release(json.loads(target.read_bytes()), game,
                                                    manifest_url=final_url)
    return result


def build(output=None):
    """The one site this repository publishes: play.cubbyarcade.com."""
    output = Path(output) if output is not None else ROOT / '.cache/play'
    # Build/cache outputs stay in this checkout, not the development VM's state.
    vm.fetch_games()
    current = vm.build_example(ROOT / '.cache/packages')
    urls = web.default_manifest_urls()
    snapshots = legacy_manifests(urls)
    result = web.build(output, [current],
                       base_url=PLAY_ORIGIN,
                       manifest_urls=urls, registry=web.default_registry(),
                       browser_root=True)
    for game, document in snapshots.items():
        destination = result / 'store' / game / 'manifest.json'
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(document, sort_keys=True) + '\n')
    # Native cache keys remain /index.html, but native transport is a distinct
    # physical file. Root is the page that wraps the hub in a picture of a Cubby Buddy.
    shutil.copyfile(result / 'site/play.html', result / 'index.html')
    shutil.copyfile(result / 'site/favicon.ico', result / 'favicon.ico')
    # web.build includes only the generic phone dashboard and install assets.
    # Game-owned companions come from installed manifests, never per-game rewrites.
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--output', type=Path)
    # The play service's build command still passes this; there is no other surface.
    parser.add_argument('--surface', choices=('play',), default='play', help=argparse.SUPPRESS)
    print(build(parser.parse_args().output))
