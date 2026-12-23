"""Package tests/fixtures/sample-game the way a real game ships.

Cubby's own checks need *a* game, never a particular one: published games live in
their own repositories. `python tests/sample_game.py OUT.game.zip` writes it.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'tests/fixtures/sample-game'
CORE = ('controls.js', 'input.js', 'platform.js', 'preferences.js', 'screen.css', 'sdk.js')
ID, VERSION = 'sample-game', '1.0.0'


def build(destination):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    files = {path.name: path.read_bytes() for path in sorted(SOURCE.iterdir()) if path.is_file()}
    files.update({'core/' + name: (ROOT / 'runtime/core' / name).read_bytes() for name in CORE})
    manifest = dict(schema_version=1, id=ID, version=VERSION, runtime='web',
                    entrypoint='play.html', artwork='cover.svg',
                    files={name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())})
    files['manifest.json'] = (json.dumps(manifest, sort_keys=True, indent=2) + '\n').encode()
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, data)
    return destination


if __name__ == '__main__':
    print(build(sys.argv[1]))
