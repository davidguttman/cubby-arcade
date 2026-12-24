import tempfile
from pathlib import Path
import unittest

from runtime.wifi import read_wifi


class WifiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def interface(self, name, state, marker='wireless'):
        folder = self.root / name
        folder.mkdir(exist_ok=True)
        (folder / 'operstate').write_text(state + '\n')
        if marker:
            (folder / marker).mkdir(exist_ok=True)

    def test_link_state_follows_the_kernel(self):
        for marker in ('wireless', 'phy80211'):
            for state, connected in [('up', True), ('down', False), ('dormant', False)]:
                with self.subTest(marker=marker, state=state):
                    self.interface('wlan0', state, marker)
                    self.assertEqual(read_wifi(self.root), {'available': True, 'connected': connected})

    def test_other_links_are_not_wifi(self):
        self.interface('lo', 'unknown', None)
        self.interface('usb0', 'up', None)
        self.assertEqual(read_wifi(self.root), {'available': False})
        self.interface('wlan0', 'down')
        self.assertEqual(read_wifi(self.root), {'available': True, 'connected': False})

    def test_second_radio_counts_and_unreported_state_is_not_guessed(self):
        self.interface('wlan0', 'unknown')
        self.assertEqual(read_wifi(self.root), {'available': False})
        self.interface('wlan1', 'up')
        self.assertEqual(read_wifi(self.root), {'available': True, 'connected': True})

    def test_missing_state_is_unavailable(self):
        self.assertEqual(read_wifi(self.root / 'missing'), {'available': False})
        (self.root / 'wlan0' / 'wireless').mkdir(parents=True)
        self.assertEqual(read_wifi(self.root), {'available': False})
