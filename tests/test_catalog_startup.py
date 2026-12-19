"""The bundled handheld catalog takes the fast safe path before cache overrides."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import yaml

from rocknix.server import State

ROOT = Path(__file__).resolve().parents[1]


class CatalogStartup(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.data = Path(temporary.name)

    def startup(self, app=ROOT):
        return State(app, self.data, model_path=self.data / 'model').catalog

    def test_prefers_native_safe_loader_and_preserves_bundled_entries_in_order(self):
        text = (ROOT / 'hosting/catalog.yaml').read_text()
        expected = yaml.safe_load(text)
        native = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)
        with patch.object(yaml, 'CSafeLoader', wraps=native, create=True) as loader:
            self.assertEqual(self.startup(), expected)
            loader.assert_called_once_with(text)

    def test_without_libyaml_uses_safe_loader(self):
        text = (ROOT / 'hosting/catalog.yaml').read_text()
        expected = yaml.safe_load(text)
        with patch.dict(vars(yaml)):
            vars(yaml).pop('CSafeLoader', None)
            with patch.object(yaml, 'SafeLoader', wraps=yaml.SafeLoader) as loader:
                self.assertEqual(self.startup(), expected)
                loader.assert_called_once_with(text)

    def test_only_valid_json_cache_overrides_the_bundle(self):
        entries = self.startup()
        cache = self.data / 'catalog.json'
        cache.write_text(json.dumps(entries[-1:]))
        self.assertEqual(self.startup(), entries[-1:])
        cache.write_text('[{}]')
        self.assertEqual(self.startup(), entries)

    def test_bad_bundle_fails_before_cache_without_retry(self):
        (self.data / 'catalog.json').write_text('[]')
        bundle = self.data / 'hosting/catalog.yaml'
        bundle.parent.mkdir()
        for text, error in (('[', yaml.YAMLError), ('!!python/tuple []', yaml.constructor.ConstructorError),
                            ('- {}', ValueError)):
            bundle.write_text(text)
            with self.subTest(text=text), patch.object(yaml, 'load', wraps=yaml.load) as load:
                with self.assertRaises(error):
                    self.startup(self.data)
                load.assert_called_once()
