"""Never trust a bench image or receipt as stock firmware."""
import copy
from pathlib import Path
import unittest
from unittest.mock import patch

from rocknix import image, lean_system, production_image as prod
from rocknix.image_profiles import H700_FIRMWARE_FILES, DDR3_OVERLAY

ROOT = Path(__file__).resolve().parents[1]


class LeanImageTests(unittest.TestCase):
    def plan(self, memory='ddr4', panel='standard', lean=True):
        clean = {'source_commit': 'b'*40, 'source_dirty': False}
        with patch.object(image, 'source_provenance', return_value=clean):
            return prod.source_plan(ROOT, model='rg34xxsp', memory=memory, panel=panel, lean_bench=lean)

    def test_pin_lean_separately_keep_memory_boot_checks(self):
        a, b, stock = self.plan(), self.plan('ddr3','v2'), self.plan(lean=False)
        for plan in (a, b):
            self.assertIn('LEAN-BENCH', prod.image_name(plan))
            self.assertFalse(plan['hardware_validated'])
            self.assertEqual(plan['system_profile'], lean_system.PROFILE)
            self.assertEqual(plan['flash_files']['SYSTEM'], lean_system.SYSTEM_SHA256)
            self.assertEqual(plan['flash_files']['SYSTEM.MD5'], lean_system.SIDECAR_SHA256)
            self.assertEqual(plan['flash_files']['KERNEL'], H700_FIRMWARE_FILES['KERNEL'])
            prod.validate_system_profile(plan, lean_bench=True)
        self.assertNotEqual(a['boot_gap_sha256'], b['boot_gap_sha256'])
        self.assertIn(DDR3_OVERLAY[1:], b['flash_files'])
        self.assertNotIn(DDR3_OVERLAY[1:], a['flash_files'])
        self.assertNotIn('LEAN', prod.image_name(stock))
        self.assertNotIn('system_profile', stock)
        self.assertNotEqual(lean_system.SYSTEM_SHA256, H700_FIRMWARE_FILES['SYSTEM'])
        self.assertEqual(stock['flash_files']['SYSTEM'], H700_FIRMWARE_FILES['SYSTEM'])
        for plan, lean in ((a, False), (stock, True)):
            with self.assertRaises(ValueError):
                prod.validate_system_profile(plan, lean_bench=lean)

    def test_lean_rejects_omissions_substitutions_or_certification(self):
        good = self.plan()
        for name in ('KERNEL','SYSTEM','SYSTEM.MD5'):
            for value in (None, 'a'*64):
                plan = copy.deepcopy(good)
                if value is None:
                    del plan['flash_files'][name]
                else:
                    plan['flash_files'][name] = value
                with self.assertRaises(ValueError):
                    prod.validate_system_profile(plan, lean_bench=True)
        for change in ({'system_profile':'custom'}, {'model':'RG353V'}, {'hardware_validated':True}):
            with self.assertRaises(ValueError):
                prod.validate_system_profile({**good, **change}, lean_bench=True)

    def test_no_lean_on_gpt_or_wrong_storage(self):
        with self.assertRaisesRegex(ValueError, 'RG34XXSP'):
            prod.source_plan(ROOT, lean_bench=True)
        with self.assertRaisesRegex(ValueError, '2 GiB'):
            prod.build('not-used','none','none',model='rg34xxsp',memory='ddr4',
                       storage_gib=6,lean_system_path=Path('SYSTEM'))

    def test_resize_marker_must_be_a_regular_file_in_final_ext4(self):
        import stat
        for mode in (0, stat.S_IFLNK, stat.S_IFDIR):
            with self.assertRaisesRegex(ValueError, 'resize'):
                prod.validate_lean_storage({'.please_resize_me':mode})
        prod.validate_lean_storage({'.please_resize_me':stat.S_IFREG|0o644})
