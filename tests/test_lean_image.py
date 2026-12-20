"""Never trust a bench image or receipt as stock firmware."""
import copy
import json
from pathlib import Path
import struct
import tempfile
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

    def test_verifier_rejects_stock_bench_mismatch_and_retired_v1_before_unpacking(self):
        self.assertEqual(lean_system.PROFILE, 'h700-lean-bench-v2')
        with tempfile.TemporaryDirectory() as directory:
            artifact, manifest = Path(directory)/'image.gz', Path(directory)/'image.json'
            artifact.touch()
            for profile, lean in ((lean_system.PROFILE, False), (None, True), ('h700-lean-bench-v1', True)):
                plan = {'model': 'RG34XXSP', 'hardware_validated': False, 'flash_files': prod.firmware_pins(bool(profile))}
                if profile:
                    plan['system_profile'] = profile
                manifest.write_text(json.dumps(plan))
                with self.subTest(profile=profile, lean=lean), self.assertRaisesRegex(ValueError, 'bench'):
                    prod.verify(artifact, manifest, expected_version='1.0.0', lean_bench=lean)

    def test_lean_verifier_requires_media_identities_before_hashing_image(self):
        plan = self.plan()
        with tempfile.TemporaryDirectory() as directory:
            artifact, manifest = Path(directory)/'image.gz', Path(directory)/'image.json'
            artifact.touch()
            for change in ({}, {'media_identities': None}, {'media_identities': {}}, {'media_identities': ['bad']}):
                manifest.write_text(json.dumps({**plan, **change}))
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'media identities'), patch.object(
                        prod.hashlib, 'file_digest', side_effect=AssertionError('Unexpected image hash')):
                    prod.verify(artifact, manifest, expected_version=plan['version'], lean_bench=True)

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
        for size in (2, 6):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, '--storage-gib'):
                prod.build('not-used','none','none',model='rg34xxsp',memory='ddr4',
                           storage_gib=size,lean_system_path=Path('SYSTEM'))

    def test_lean_build_requires_media_identities_before_reading_inputs(self):
        plan = self.plan()
        with patch.object(image.os, 'geteuid', return_value=0), patch.object(
                lean_system, 'check_system', side_effect=AssertionError('Unexpected SYSTEM check')):
            for change in ({}, {'media_identities': None}, {'media_identities': {}}):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, 'media identities'):
                    image.build(Path('upstream'), Path('rootfs'), Path('output'),
                                model='rg34xxsp', memory='ddr4', production_plan={**plan, **change},
                                lean_system_path=Path('SYSTEM'))

    def test_storage_extent_is_fixed_for_lean_but_stock_remains_configurable(self):
        self.assertEqual(image.storage_sectors(None, lean=True), 3145728)
        for size in (0, 1.5, 2, 6):
            with self.subTest(size=size), self.assertRaisesRegex(ValueError, '--storage-gib'):
                image.storage_sectors(size, lean=True)
        for size in (None, 4, 64):
            self.assertEqual(image.storage_sectors(size, lean=False), (size or 6) * 1024**3 // 512)
        for size in (3, 65):
            with self.assertRaises(ValueError):
                image.storage_sectors(size, lean=False)

    def test_ext4_must_fill_the_seed_and_leave_256_mib_available(self):
        superblock = bytearray(256)
        struct.pack_into('<I', superblock, 24, 2)  # 4 KiB blocks
        blocks, minimum = 1536 * 256, 256 * 256
        struct.pack_into('<III', superblock, 4, blocks, 0, minimum)
        prod.audit_lean_ext4(superblock)
        for total, reserved, free in ((blocks-1, 0, minimum), (blocks, 0, minimum-1), (blocks, 1, minimum)):
            struct.pack_into('<III', superblock, 4, total, reserved, free)
            with self.subTest(total=total, reserved=reserved, free=free), self.assertRaises(ValueError):
                prod.audit_lean_ext4(superblock)

    def test_resize_marker_must_be_a_regular_file_in_final_ext4(self):
        import stat
        for mode in (0, stat.S_IFLNK, stat.S_IFDIR):
            with self.assertRaisesRegex(ValueError, 'resize'):
                prod.validate_lean_storage({'.please_resize_me':mode})
        prod.validate_lean_storage({'.please_resize_me':stat.S_IFREG|0o644})

    def test_256k_sorted_and_squashfs_runtime_bench_plans_keep_stock_separation(self):
        from rocknix import squash_runtime
        clean = {'source_commit': 'b'*40, 'source_dirty': False}
        with patch.object(image, 'source_provenance', return_value=clean):
            plan = prod.source_plan(
                ROOT, model='rg34xxsp', memory='ddr3', panel='v2',
                lean_bench=True, system_profile=lean_system.PROFILE_256K,
                squashfs_rootfs=True,
            )
            with self.assertRaisesRegex(ValueError, '--lean-system'):
                prod.source_plan(ROOT, model='rg34xxsp', memory='ddr3', panel='v2',
                                 lean_bench=False, squashfs_rootfs=True)
        self.assertEqual(plan['system_profile'], lean_system.PROFILE_256K)
        self.assertEqual(plan['runtime_profile'], squash_runtime.RUNTIME_PROFILE)
        self.assertEqual(plan['flash_files']['SYSTEM'], lean_system.SYSTEM_256K_SHA256)
        self.assertEqual(plan['flash_files']['SYSTEM.MD5'], lean_system.SIDECAR_256K_SHA256)
        sq_entry = [k for k in plan['storage_files'] if k.endswith('/rootfs/rootfs.sq')]
        self.assertEqual(len(sq_entry), 1)
        self.assertEqual(plan['storage_files'][sq_entry[0]], squash_runtime.SQUASHFS_RUNTIME_SHA256)
        prod.validate_system_profile(plan, lean_bench=True)
        with self.assertRaisesRegex(ValueError, 'stock'):
            prod.validate_system_profile(plan, lean_bench=False)
        with self.assertRaisesRegex(ValueError, 'SquashFS'):
            prod.validate_system_profile({**plan, 'runtime_profile': 'tampered'}, lean_bench=True)
