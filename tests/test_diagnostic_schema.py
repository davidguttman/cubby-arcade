import unittest

from runtime.native.rg353v.diagnostic_schema import valid_snapshot


class SchemaTest(unittest.TestCase):
    def test_only_coarse_data(self):
        safe = dict(model='rg353v', version='0.75.0', events=[[123, 'audio-stall', 'spell-castle', 270]])
        self.assertTrue(valid_snapshot(safe))
        for update in [dict(serial='a'), dict(version='secret'), dict(model='SSID'),
                       dict(events=safe['events'] * 65), dict(events=[[1, 'js-error', 'hub', True]]),
                       dict(events=[[1, 'secret', 'game', None]]), dict(events=[[1, 'js-error', [], 1]])]:
            self.assertFalse(valid_snapshot({**safe, **update}))
