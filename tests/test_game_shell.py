"""System controls are a host transformation, never an installed package edit."""
import unittest
from runtime import game_shell


class GameShellTests(unittest.TestCase):
    def test_system_script_precedes_even_first_game_script_and_is_idempotent(self):
        source = b'<!DOCTYPE html><script>playWithoutSDK()</script><canvas></canvas>'
        result = game_shell.inject(source)
        self.assertTrue(result.startswith(b'<!DOCTYPE html>' + game_shell.SPLASH.encode() + game_shell.TAG.encode()))
        self.assertLess(result.index(b'handheld-embed.js'), result.index(b'host-osd.js'))
        self.assertLess(result.index(b'host-osd.js'), result.index(b'game-shell.js'))
        self.assertLess(result.index(b'data-handheld-system'), result.index(b'playWithoutSDK'))
        self.assertEqual(game_shell.inject(result), result)
        prefixed = b'<!-- game -->\n' + source
        self.assertTrue(game_shell.inject(prefixed).startswith(b'<!-- game -->\n<!DOCTYPE html>' + game_shell.SPLASH.encode() + game_shell.TAG.encode()))
        self.assertEqual(game_shell.inject(b'<canvas></canvas>'), game_shell.SPLASH.encode() + game_shell.TAG.encode() + b'<canvas></canvas>')

    def test_splash_accepts_cached_media_cover_urls_and_rejects_external_schemes(self):
        import re
        match = re.search(r"!(\/\^.*\/)\.test\(u\)", game_shell.SPLASH)
        self.assertIsNotNone(match)
        pattern = re.compile(match.group(1)[1:-1].replace(r'\/', '/'))
        self.assertTrue(pattern.search('/games/trail-mix/cover.png'))
        self.assertTrue(pattern.search('/media/abc123.jpg'))
        self.assertTrue(pattern.search('data:image/jpeg;base64,/9j/4AAQ'))
        self.assertFalse(pattern.search('https://evil.example/cover.png'))
        self.assertFalse(pattern.search('javascript:alert(1)'))
