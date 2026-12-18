"""Store discovery never implies a bundled/installed game."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import web
from hosting import build as hosting_build


def archive(root, game):
    target = root / (game + '.zip')
    payload = {'play.html': b'<canvas/>', 'cover.png': b'art'}
    manifest = dict(schema_version=1, id=game, version='1', runtime='web',
                    entrypoint='play.html', artwork='cover.png',
                    files={k: hashlib.sha256(v).hexdigest() for k, v in payload.items()})
    with zipfile.ZipFile(target, 'w') as output:
        for name, data in payload.items(): output.writestr(name, data)
        output.writestr('manifest.json', json.dumps(manifest))
    return target


class StoreDistribution(unittest.TestCase):
    def test_yaml_catalog_is_safely_parsed_and_registry_validated(self):
        documents = [
            'not-a-registry',
            '- id: missing-metadata\n',
            '- [unterminated\n',
            '!!python/object/apply:builtins.str [unsafe]\n',
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'hosting').mkdir()
            source = root / 'hosting/catalog.yaml'
            for document in documents:
                source.write_text(document)
                with self.subTest(document=document), patch.object(web, 'HERE', root):
                    with self.assertRaises(ValueError):
                        web.default_registry()

    def test_default_fallback_lists_every_offer_but_no_payloads(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = web.build(Path(tmp) / 'site', registry=web.default_registry())
            self.assertEqual(json.loads((site / 'library').read_text()), [])
            self.assertEqual([e['id'] for e in json.loads((site / 'catalog').read_text())],
                             ['trail-mix', 'fox-barrister', 'small-change', 'owl-the-way-home', 'spell-castle', 'waddle-wars', 'wonder-patch'])
            beta = json.loads((site / 'beta/catalog').read_text())
            self.assertEqual([e['id'] for e in beta], ['line-cutter', 'good-bribes-only', 'ruby-june-museum'])
            # Adult marketing metadata is optional; its validation/round-trip
            # is covered by test_catalog_metadata. Keep discovery fields exact.
            marketing_fields = {'tagline', 'teaches', 'ages', 'web_url', 'kind', 'added'}
            self.assertEqual({key: value for key, value in beta[0].items()
                              if key not in marketing_fields | {'media'}}, {
                'id': 'line-cutter', 'title': 'Line Cutter',
                'manifest_url': 'https://linecutter.cubbyarcade.com/store/line-cutter/manifest.json',
                'moved_from': ['https://linecutter.david.app/store/line-cutter/manifest.json'],
                'artwork': 'https://linecutter.cubbyarcade.com/store/line-cutter/0.7.2/files/cover.png',
                'attract': 'https://linecutter.cubbyarcade.com/store/line-cutter/0.7.2/files/trailer-handheld.webm',
            })
            # Every offer's store media is the 3:2 set the hub's boxes take
            # (cubby-kit media apply): 216x144 shelf, 720x480 hero, 360x240 trailer.
            for entry in json.loads((site / 'catalog').read_text()) + beta:
                with self.subTest(game=entry['id']):
                    media = entry['media']
                    self.assertEqual(set(media), {'thumbnail', 'artwork', 'attract'})
                    self.assertIn('/c_fit,w_216,h_144,', media['thumbnail']['url'])
                    self.assertIn('/c_fit,w_720,h_480,', media['artwork']['url'])
                    self.assertIn('-attract360-', media['attract']['url'])
                    self.assertEqual(media['thumbnail']['source_sha256'], media['artwork']['source_sha256'])
            trail = next(e for e in json.loads((site / 'catalog').read_text()) if e['id'] == 'trail-mix')
            self.assertEqual(trail['manifest_url'], 'https://trailmix.cubbyarcade.com/arcade/manifest.json')
            self.assertEqual(trail['moved_from'], ['https://trailmix.david.app/arcade/manifest.json'])
            self.assertEqual(trail['artwork'], 'https://trailmix.cubbyarcade.com/discovery/cover.png')
            self.assertEqual(trail['attract'], 'https://trailmix.cubbyarcade.com/discovery/trailer.webm')
            fox = next(e for e in json.loads((site / 'catalog').read_text()) if e['id'] == 'fox-barrister')
            self.assertEqual(fox['title'], 'Fox Barrister')
            self.assertEqual(fox['manifest_url'], 'https://foxbarrister.cubbyarcade.com/arcade/manifest.json')
            self.assertEqual(fox['artwork'], 'https://foxbarrister.cubbyarcade.com/discovery/cover.png')
            self.assertEqual(fox['attract'], 'https://foxbarrister.cubbyarcade.com/discovery/trailer.webm')
            # Games that moved from david.app hosts say where their installs came from.
            moved = {'line-cutter', 'trail-mix', 'fox-barrister', 'small-change', 'owl-the-way-home', 'good-bribes-only', 'spell-castle'}
            for item in json.loads((site / 'catalog').read_text()) + beta:
                if item['id'] not in moved:
                    continue
                with self.subTest(game=item['id']):
                    self.assertRegex(item['manifest_url'], r'^https://[a-z]+\.cubbyarcade\.com/')
                    self.assertEqual(item['moved_from'], [item['manifest_url'].replace('.cubbyarcade.com/', '.david.app/', 1)])
            self.assertFalse((site / 'games').exists())
            self.assertFalse((site / 'store').exists())

    def test_every_embed_starter_is_offered_by_a_built_in_feed(self):
        # A starter with no offer can only fail; it must be listed by Cubby's own
        # stable or beta catalog, which the shared core searches for starters.
        import re
        source = Path('runtime/core/browser-bootstrap.js').read_text()
        starters = set(re.findall(r"'([a-z0-9-]+)'", re.search(r"starterAllowlist=\[([^]]+)\]", source).group(1)))
        self.assertEqual(starters, {'line-cutter', 'fox-barrister', 'owl-the-way-home', 'spell-castle'})
        offered = {e['id'] for e in web.default_registry() + web.default_beta_registry()}
        self.assertLessEqual(starters, offered)

    def test_host_retains_historical_archives_without_listing_or_preinstalling_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = archive(root, 'little-camp')
            line = archive(root, 'line-cutter')
            with patch.object(hosting_build, 'retained_archives', return_value=[old]), \
                 patch.object(hosting_build.vm, 'fetch_games'), \
                 patch.object(hosting_build.vm, 'build_example', return_value=line), \
                 patch.object(hosting_build, 'legacy_manifests', return_value={}):
                site = hosting_build.build(root / 'site')
            self.assertEqual(json.loads((site / 'library').read_text()), [])
            self.assertFalse((site / 'games').exists())
            self.assertEqual([e['id'] for e in json.loads((site / 'catalog').read_text())],
                             ['trail-mix', 'fox-barrister', 'small-change', 'owl-the-way-home', 'spell-castle', 'waddle-wars', 'wonder-patch'])
            self.assertEqual([e['id'] for e in json.loads((site / 'beta/catalog').read_text())],
                             ['line-cutter', 'good-bribes-only', 'ruby-june-museum'])
            self.assertEqual((site / 'store/little-camp/1/little-camp-1.game.zip').read_bytes(), old.read_bytes())
            self.assertFalse((site / 'store/trail-mix').exists())
            self.assertTrue((site / 'store/line-cutter/1/line-cutter-1.game.zip').is_file())
            cloud = json.loads((site / 'hub-manifest.json').read_text())
            data = (site / 'catalog').read_bytes()
            self.assertEqual(cloud['files']['/catalog']['sha256'], hashlib.sha256(data).hexdigest())

    def test_only_published_historical_archives_are_retained(self):
        retained = hosting_build.retained_archives()
        self.assertEqual({p.name for p in retained}, {
            'line-cutter-0.2.0.game.zip', 'line-cutter-0.2.1.game.zip',
            'little-camp-0.1.0.game.zip',
        })
        self.assertFalse((hosting_build.ROOT / 'hosting/releases/trail-mix').exists())
