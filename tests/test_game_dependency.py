import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import vm


class GameDependencyTests(unittest.TestCase):
    def test_lock_without_a_complete_package_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            lock = Path(directory) / 'games.lock.json'
            lock.write_text(json.dumps({'schema_version': 1, 'game': 'demo', 'repository': 'owner/game',
                                        'commit': 'a' * 40, 'assets': []}))
            with patch.object(vm, 'GAME_LOCK', lock), self.assertRaisesRegex(SystemExit, 'complete pinned package'):
                vm.fetch_games()

    def test_os_bundle_has_no_game(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(vm, 'STATE', Path(directory)):
            with tarfile.open(vm.bundle()) as archive:
                names = archive.getnames()
        self.assertIn('runtime/index.html', names)
        self.assertTrue(all(name.split('/')[0] in ('runtime', 'guest') for name in names))
        self.assertFalse([name for name in names if name.endswith('.game.zip')])


class RepositoryBoundaryTests(unittest.TestCase):
    def test_this_repo_carries_no_games_packaging_or_marketing(self):
        # Games live in their own repositories, print and store art in cubby-art,
        # and the marketing site (cubbyarcade.com) in its own Ploy repository.
        for path in ('examples', 'output', 'packaging', 'hosting/releases', 'assets/steam', 'website/index.html'):
            self.assertFalse((vm.HERE / path).exists(), path + ' does not belong in this repository')


if __name__ == '__main__':
    unittest.main()
