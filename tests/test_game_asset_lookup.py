"""Game requests select one installed release, never the rest of the shelf."""
import http.client
import http.server
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

from rocknix import server as device
from runtime import catalog, file_manifest, game_shell, packages, server as vm

ROOT = Path(__file__).resolve().parents[1]
COPY = 'demo~0123456789ab'


class GameAssets(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        model = Path(temporary.name) / 'model'
        model.write_bytes(b'Anbernic RG34XX-SP\0')
        self.state = device.State(ROOT, temporary.name, model_path=model)
        self.state.fresh = Mock()
        self.games = self.state.games
        self.plain = self.install('demo', '1')
        self.copy = self.install(COPY, '2')
        for change in (patch.object(vm, 'GAMES', self.games), patch.object(vm.Handler, 'log_message')):
            change.start()
            self.addCleanup(change.stop)
        self.device = device.make_server(self.state, port=0)
        self.vm = http.server.ThreadingHTTPServer(('127.0.0.1', 0), vm.Handler)
        for server in (self.device, self.vm):
            thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
            thread.start()
            self.addCleanup(server.server_close)
            self.addCleanup(thread.join)
            self.addCleanup(server.shutdown)

    def install(self, key, version):
        release = self.games / key / 'releases' / version
        (release / 'js').mkdir(parents=True)
        (release / 'play.html').write_text('<!doctype html>' + version)
        (release / 'other.html').write_text('<!doctype html>other')
        (release / 'cover.svg').write_text('<svg/>' + version)
        (release / 'trailer.mp4').write_bytes(b'0123456789')
        for i in range(10):
            (release / 'js' / f'level {i}.js').write_text('//' + version)
        manifest = file_manifest.generate(release, key.split('~')[0], version, 'play.html', 'cover.svg',
                                          attract='trailer.mp4')
        (release / 'manifest.json').write_bytes(file_manifest.encode(file_manifest.inventory(manifest)))
        catalog.activate_release(self.games, key, version)
        return release

    def request(self, server, path, method='GET', headers=None, connection=None):
        client = connection or http.client.HTTPConnection(*server.server_address, timeout=5)
        try:
            client.request(method, path, headers=headers or {})
            response = client.getresponse()
            body = response.read()
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            return response.status, response.headers, body
        finally:
            if connection is None:
                client.close()

    def test_one_manifest_per_get_independent_of_shelf_size(self):
        for i in range(5):
            self.install(f'other-{i}', '1')
        paths = ['play.html?launch=1', 'cover.svg', 'trailer.mp4'] + [f'js/level%20{i}.js' for i in range(10)]
        for server in (self.device, self.vm):
            with self.subTest(host=server.RequestHandlerClass.__module__):
                reads = []
                original = Path.open

                def track(path, *args, **kwargs):
                    if path.name == 'manifest.json':
                        reads.append(path)
                    return original(path, *args, **kwargs)

                counts = []
                with patch.object(Path, 'open', track), patch.object(packages, 'library', wraps=packages.library) as scan:
                    for path in paths:
                        before = len(reads)
                        status, _, body = self.request(server, f'/games/{COPY}/{path}')
                        self.assertEqual(status, 200)
                        counts.append(len(reads) - before)
                        if path.startswith('play.html'):
                            self.assertEqual(body, game_shell.inject(b'<!doctype html>2'))
                self.assertEqual(counts, [1] * len(paths))
                self.assertEqual(set(reads), {self.copy / 'manifest.json'})
                scan.assert_not_called()
        self.assertEqual(self.state.active_game, COPY)
        self.state.fresh.check_game.assert_called_once_with()

    def test_invalid_keys_and_missing_assets_do_not_rescan(self):
        # Even an otherwise valid release in a malformed directory is not an install.
        (self.games / COPY).rename(self.games / 'demo~bad')
        with patch.object(packages, 'validate_manifest', wraps=packages.validate_manifest) as validate:
            for server in (self.device, self.vm):
                for path, expected in (('demo~bad/play.html', 0), ('demo/missing.js', 1)):
                    with self.subTest(host=server.RequestHandlerClass.__module__, path=path):
                        validate.reset_mock()
                        self.assertEqual(self.request(server, '/games/' + path)[0], 404)
                        self.assertEqual(validate.call_count, expected)

    def test_launch_and_delivery_select_the_same_release(self):
        self.install('demo', '3')
        catalog.activate_release(self.games, 'demo', '1')

        def switch():
            catalog.activate_release(self.games, 'demo', '3')
            return True

        self.state.fresh.check_game.side_effect = switch
        self.assertEqual(self.request(self.device, '/games/demo/play.html')[2], game_shell.inject(b'<!doctype html>1'))
        self.assertEqual(self.request(self.device, '/games/demo/cover.svg')[2], b'<svg/>3')

    def test_head_and_ranges_do_not_launch_or_switch_a_game(self):
        for server in (self.device, self.vm):
            status, headers, body = self.request(server, '/games/demo/play.html', 'HEAD')
            self.assertEqual((status, headers['Content-Type'], body), (200, 'text/html; charset=utf-8', b''))
            self.assertEqual(int(headers['Content-Length']), len(game_shell.inject(b'<!doctype html>1')))
            with patch.object(packages, 'validate_manifest', wraps=packages.validate_manifest) as validate:
                status, headers, body = self.request(server, '/games/demo/cover.svg', 'HEAD')
                self.assertEqual((status, headers['Content-Type'], body), (200, 'image/svg+xml', b''))
                self.assertEqual(validate.call_count, 1)
            for method in ('HEAD', 'GET'):
                status, headers, body = self.request(server, '/games/demo/trailer.mp4', method, {'Range': 'bytes=2-4'})
                self.assertEqual((status, headers['Content-Type'], headers['Content-Range']),
                                 (206, 'video/mp4', 'bytes 2-4/10'))
                self.assertEqual(body, b'234' if method == 'GET' else b'')
        self.assertIsNone(self.state.active_game)
        self.state.fresh.check_game.assert_not_called()

    def test_only_a_valid_entrypoint_applies_launch_gates(self):
        page = f'/games/{COPY}/play.html?from=%2F'
        self.state.fresh.check_game.return_value = False
        self.assertEqual(self.request(self.device, '/games/demo/other.html')[0], 200)
        self.state.fresh.check_game.assert_not_called()
        status, headers, _ = self.request(self.device, page)
        self.assertEqual((status, headers['Location']), (303, '/'))
        self.state.fresh.check_game.return_value = True
        for flag in ('unpacking', 'network_busy'):
            setattr(self.state, flag, True)
            self.assertEqual(self.request(self.device, page)[0], 409)
            self.assertEqual(self.request(self.device, '/games/demo/cover.svg')[0], 200)
            self.assertIsNone(self.state.active_game)
            setattr(self.state, flag, False)
        self.state.busy = True  # An ordinary download may run during a launch.
        self.assertEqual(self.request(self.device, page)[0], 200)
        self.assertEqual(self.state.active_game, COPY)
        self.assertEqual(self.request(self.device, '/', 'HEAD')[0], 200)
        self.assertEqual(self.state.active_game, COPY)
        # The RG34XXSP's page is told a fresh web process is due, and asks for it itself.
        self.state.device_profile = 'rg34xxsp'
        self.state.fresh.offer.return_value = 2000
        status, _, body = self.request(self.device, '/')
        self.assertEqual(status, 200)
        self.assertIn(b'"webRefresh":2000}', body)
        self.assertIsNone(self.state.active_game)
        self.state.fresh.left_game.assert_not_called()
        self.assertNotIn(b'"webRefresh":', self.request(self.device, '/')[2], 'only right after a game')
        # The RG353V can't keep a picture up: its web process ends as the game is left.
        self.state.device_profile = 'rg353v'
        self.assertEqual(self.request(self.device, page)[0], 200)
        self.assertNotIn(b'"webRefresh":', self.request(self.device, '/')[2])
        self.state.fresh.left_game.assert_called_once_with()

    def test_keep_alive_rechecks_current_after_activation_and_rollback(self):
        self.install('demo', '3')
        path = '/games/demo/js/level%200.js'
        with patch.object(vm.Handler, 'protocol_version', 'HTTP/1.1'):
            for server in (self.device, self.vm):
                client = http.client.HTTPConnection(*server.server_address, timeout=5)
                try:
                    for version in ('1', '3', '1'):
                        with self.state.lock:
                            catalog.activate_release(self.games, 'demo', version)
                        status, _, body = self.request(server, path, connection=client)
                        self.assertEqual((status, body), (200, b'//' + version.encode()))
                        self.assertIsNotNone(client.sock)
                finally:
                    client.close()

    def assert_missing(self, path):
        for server in (self.device, self.vm):
            with self.subTest(host=server.RequestHandlerClass.__module__, path=path):
                self.assertEqual(self.request(server, path)[0], 404)
        self.assertIsNone(self.state.active_game)
        self.state.fresh.check_game.assert_not_called()

    def test_private_paths_traversal_and_encoded_separators_are_not_assets(self):
        (self.plain / 'private').write_text('private')
        for name in ('demo/manifest.json', 'demo/private', 'demo/', 'demo/js/', 'demo~bad/play.html',
                     '../play.html', '%2e%2e/play.html', 'demo/%2e%2e/play.html', 'demo/js//level%200.js',
                     'demo/js%2flevel%200.js', 'demo/js%5Clevel%200.js', 'demo%2Fplay.html'):
            self.assert_missing('/games/' + name)
        self.assert_missing('/games%2Fdemo/play.html')

    def test_rejects_invalid_or_mismatched_manifest_even_on_a_copy(self):
        source = self.copy / 'manifest.json'
        manifest = json.loads(source.read_text())
        for invalid in (dict(manifest, id='other'), dict(manifest, version='1'), dict(manifest, version='..'),
                        dict(manifest, files={**manifest['files'], 'cover.svg': 'bad'}), None):
            with self.subTest(version=invalid and invalid['version']):
                source.write_text(json.dumps(invalid))
                self.assert_missing(f'/games/{COPY}/play.html')

    def test_a_declared_file_cannot_be_a_directory_or_symlink_to_private_bytes(self):
        target = self.plain / 'play.html'
        target.unlink()
        target.mkdir()
        self.assert_missing('/games/demo/play.html')
        target.rmdir()
        for other in (self.plain / 'manifest.json', self.copy / 'play.html'):
            target.symlink_to(other)
            self.assert_missing('/games/demo/play.html')
            target.unlink()

    def test_current_and_inventory_cannot_escape_the_named_install(self):
        game = self.games / COPY
        current = game / 'current'
        current.unlink()
        current.symlink_to('current')
        self.assert_missing(f'/games/{COPY}/play.html')
        current.unlink()
        current.symlink_to(self.plain)
        self.assert_missing(f'/games/{COPY}/play.html')
        current.unlink()
        (game / 'releases').rename(game / 'old')
        (game / 'releases').symlink_to(self.plain.parent)
        current.symlink_to('releases/1')
        self.assert_missing(f'/games/{COPY}/play.html')
        game.rename(self.games / 'retired')
        game.symlink_to(self.games / 'demo')
        self.assert_missing(f'/games/{COPY}/play.html')
        source = self.plain / 'manifest.json'
        source.rename(self.state.data / 'outside')
        source.symlink_to(self.state.data / 'outside')
        self.assert_missing('/games/demo/play.html')
