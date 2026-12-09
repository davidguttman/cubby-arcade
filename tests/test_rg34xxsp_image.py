"""Model-specific firmware, boot preservation and independent RG34XXSP image audits."""
import io
import os
import json
import hashlib
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from rocknix import image, production_image

ROOT = Path(__file__).resolve().parents[1]


class RG34XXSPImageTests(unittest.TestCase):
    def mbr(self):
        mbr = bytearray(512)
        mbr[446] = 0x80; mbr[450] = 0x0c; mbr[466] = 0x83
        struct.pack_into('<II', mbr, 454, 32768, 4194304)
        struct.pack_into('<II', mbr, 470, 4227072, 65536)
        mbr[510:] = b'\x55\xaa'
        return mbr

    def test_model_memory_and_panel_are_explicit_and_pinned(self):
        self.assertEqual(image.image_profile()['format'], 'gpt')
        for model, memory in [('rg34xxsp', None), ('rg34xxsp', 'unknown'), ('rg353v', 'ddr4'), ('rgsp', 'ddr4')]:
            with self.subTest(model=model, memory=memory), self.assertRaises(ValueError):
                image.image_profile(model, memory)
        standard = image.image_profile('rg34xxsp', 'ddr4')
        alternate = image.image_profile('rg34xxsp', 'ddr4', 'v2')
        self.assertEqual(standard['device_model'], 'Anbernic RG34XX-SP')
        self.assertEqual(standard['format'], 'mbr')
        self.assertIsNone(standard['overlay'])
        self.assertNotEqual(standard['dtb_sha256'], alternate['dtb_sha256'])
        self.assertEqual(standard['rocknix_sha256'], alternate['rocknix_sha256'])
        ddr3 = image.image_profile('rg34xxsp', 'ddr3')
        self.assertNotEqual(ddr3['rocknix_sha256'], standard['rocknix_sha256'])
        self.assertNotEqual(ddr3['boot_gap_sha256'], standard['boot_gap_sha256'])
        self.assertEqual(ddr3['dtb_sha256'], standard['dtb_sha256'])
        self.assertIsNotNone(ddr3['overlay'])
        for model,memory,panel in [('rg353v',None,'v2'),('rg34xxsp','ddr4','unknown')]:
            with self.assertRaises(ValueError):image.image_profile(model,memory,panel)

    def test_private_management_is_optional_without_an_emmc_cid(self):
        plan = self.plan()
        production_image.bind_plan(plan, None, b'operator public key')
        self.assertNotIn('device_cid', plan)
        plan['flash_files']['cubby-setup/authorized_keys'] = 'a'*64
        with self.assertRaisesRegex(ValueError, 'provisioned'):
            production_image.validate_binding(plan, public=True)
        hook = image.boot_hook(image.image_profile('rg34xxsp', 'ddr4'))
        self.assertIn('/flash/cubby-setup/authorized_keys', hook)
        self.assertIn('cubby-recovery-management.service', hook)
        self.assertLess(hook.index('cubby-recovery-management.service'), hook.index('CUBBY-DISABLED'))
        with self.assertRaisesRegex(ValueError, 'SD-only'):
            production_image.bind_plan(self.plan(), 'a'*32, b'public key')

    def test_mbr_growth_preserves_boot_code_gap_and_partition_metadata(self):
        mbr = self.mbr()
        layout = image.mbr_layout(io.BytesIO(mbr))
        identities = image.media_identities('mbr')
        with tempfile.TemporaryFile() as target:
            target.write(mbr)
            target.seek(8192); target.write(b'loader-evidence')
            image.grow_mbr(target, layout, 4*1024**3//512, identities=identities)
            target.seek(0); changed = target.read(512)
            for start, end in [(0, 440), (444, 474), (478, 512)]:
                self.assertEqual(changed[start:end], mbr[start:end])
            self.assertEqual(changed[440:444].hex(), identities['mbr_disk_signature'])
            target.seek(8192); self.assertEqual(target.read(15), b'loader-evidence')
            self.assertEqual(image.generated_mbr_layout(target)[3][1], (4227072, 4*1024**3//512))
            target.seek(474); target.write(struct.pack('<I', 65536))
            with self.assertRaisesRegex(ValueError, 'geometry'):
                image.generated_mbr_layout(target)

    def test_mbr_parser_rejects_extra_partitions_types_overlap_and_signatures(self):
        for offset in (510, 446, 450, 466, 470, 478):
            bad = self.mbr(); bad[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                image.mbr_layout(io.BytesIO(bad))
        with self.assertRaisesRegex(ValueError, 'GPT'):
            image.gpt_layout(io.BytesIO(self.mbr()+bytes(512)))

    def plan(self, memory='ddr4', panel='standard'):
        with patch.object(image, 'source_provenance', return_value={'source_commit':'a'*40, 'source_dirty':False}):
            return production_image.source_plan(ROOT, model='rg34xxsp', memory=memory, panel=panel)

    def test_production_plan_binds_actual_model_memory_boot_files_and_update_trust(self):
        for panel in ('standard', 'v2'):
            memory = 'ddr4'
            with self.subTest(panel=panel):
                plan = self.plan(memory, panel)
                self.assertEqual(plan['model'], 'RG34XXSP')
                self.assertEqual(plan['memory'], memory)
                self.assertEqual(plan['partition_format'], 'mbr')
                self.assertIn('dtb.img', plan['flash_files'])
                self.assertIn('cubby-boot-screen/service',plan['flash_files'])
                from rocknix.boot_splash import payload
                for name,data in payload(ROOT,model='rg34xxsp').items():
                    self.assertEqual(plan['flash_files']['cubby-splash/'+name],hashlib.sha256(data).hexdigest())
                for depth in (16, 32):
                    name = f'splash-{depth}.raw'
                    native = (ROOT / 'rocknix/splash/rg34xxsp' / name).read_bytes()
                    self.assertEqual(plan['flash_files']['cubby-splash/' + name], hashlib.sha256(native).hexdigest())
                self.assertIn('RG34XXSP-'+memory.upper(), production_image.image_name(plan))
                self.assertNotIn('cubby-wifi-recovery/service', plan['flash_files'])
                self.assertIn('cubby-device-identity/identity.py', plan['flash_files'])
                for name in ('start.sh', 'status.py', 'service'):
                    self.assertIn('cubby-usb-diagnostics/' + name, plan['flash_files'])
                self.assertIn('cubby/updater/config.json', plan['storage_files'])
                self.assertIn('cubby/updater/coordinator.py', plan['storage_files'])
                self.assertFalse(plan['hardware_validated'])
                production_image.bind_plan(plan, None, None)
                production_image.validate_binding(plan, public=True)
                self.assertIn('mbr_disk_signature', plan['media_identities'])
                self.assertNotIn('disk_guid', plan['media_identities'])
                plan['media_identities']['mbr_disk_signature'] = '00000000'
                with self.assertRaisesRegex(ValueError, 'media identities'):
                    production_image.validate_binding(plan)

    def test_rg34xxsp_boot_hook_activates_usb_diagnostics_independent_of_cubby(self):
        hook = image.boot_hook(image.image_profile('rg34xxsp', 'ddr4'))
        self.assertIn('Anbernic RG34XX-SP', hook)
        self.assertIn('/storage/cubby/current/device/launch.sh', hook)
        self.assertIn('cubby-device-identity.service', hook)
        self.assertIn('cubby-usb-diagnostics', hook.split('[ ! -e /flash/CUBBY-DISABLED ]')[0])
        self.assertNotIn('cubby-wifi-recovery', hook)

    def test_ddr3_plan_pins_overlay_and_matching_boot_config(self):
        from rocknix.image_profiles import DDR3_OVERLAY_SHA256, profile_from_plan, rg34xxsp_boot_config
        plan = self.plan('ddr3')
        profile = profile_from_plan(plan)
        self.assertEqual(plan['flash_files'][profile['overlay'].lstrip('/')], DDR3_OVERLAY_SHA256)
        production_image.bind_plan(plan, None, None)
        config = rg34xxsp_boot_config(profile, plan['media_identities'])
        self.assertIn('FDTOVERLAYS /overlays/', config)
        self.assertEqual(plan['flash_files']['EXTLINUX/extlinux.conf'], hashlib.sha256(config.encode()).hexdigest())

    def test_actual_ddr3_firmware_prefix_and_overlay_match_selected_profile(self):
        import gzip
        from pyfatfs.PyFatFS import PyFatFS
        upstream = Path(os.environ.get('CUBBY_H700_DDR3', str(ROOT/'.cache/rg34xxsp-inputs/ROCKNIX-H700.aarch64-20261101-DDR3.img.gz')))
        fat = Path(os.environ.get('CUBBY_H700_DDR3_FLASH', str(ROOT/'.cache/rg34xxsp-inputs/ddr3-flash.fat')))
        if not upstream.exists() or not fat.exists(): self.skipTest('requires cached official DDR3 image and FAT')
        profile = image.image_profile('rg34xxsp', 'ddr3')
        with upstream.open('rb') as source:
            self.assertEqual(hashlib.file_digest(source, 'sha256').hexdigest(), profile['rocknix_sha256'])
        with gzip.open(upstream, 'rb') as source:
            image.audit_boot_prefix(source, profile)
        with PyFatFS(str(fat), read_only=True) as flash:
            dtb = flash.readbytes(profile['dtb']); overlay = flash.readbytes(profile['overlay'])
            config = flash.readtext('/EXTLINUX/extlinux.conf')
        image.validate_rg34xxsp_boot(profile, dtb, overlay, config)
        for bad_overlay, bad_config in [(None, config), (overlay[:-1]+b'x', config),
                                         (overlay, config.replace('  FDTOVERLAYS', '  #FDTOVERLAYS'))]:
            with self.assertRaises(ValueError):
                image.validate_rg34xxsp_boot(profile, dtb, bad_overlay, bad_config)
        with self.assertRaises(ValueError):
            image.validate_rg34xxsp_boot(image.image_profile('rg34xxsp', 'ddr4'), dtb, overlay, config)

    def test_actual_pinned_rg34xxsp_dtb_and_overlay_are_audited_not_just_labels(self):
        from pyfatfs.PyFatFS import PyFatFS
        source = Path(os.environ.get('CUBBY_H700_FLASH', str(ROOT/'.cache/rg34xxsp-inputs/ddr4-flash.fat')))
        if not source.exists(): self.skipTest('requires CUBBY_H700_FLASH pointing to official DDR4 FAT')
        profile = image.image_profile('rg34xxsp', 'ddr4')
        with PyFatFS(str(source), read_only=True) as flash:
            dtb = flash.readbytes(profile['dtb'])
            overlay = None
            config = flash.readtext('/EXTLINUX/extlinux.conf')
            wrong_model = flash.readbytes('/device_trees/sun50i-h700-anbernic-rg-sp.dtb')
        image.validate_rg34xxsp_boot(profile, dtb, overlay, config)
        with self.assertRaises(ValueError):
            image.validate_rg34xxsp_boot(profile, wrong_model, None, config)
        for tree, ov, cfg in [(dtb[:-1]+b'x', overlay, config), (dtb, b'extra', config),
                              (dtb, overlay, config.replace('FDT /dtb.img', 'FDT /wrong.dtb'))]:
            with self.assertRaises(ValueError): image.validate_rg34xxsp_boot(profile, tree, ov, cfg)
        with self.assertRaises(ValueError):
            image.validate_rg34xxsp_boot(image.image_profile('rg34xxsp', 'ddr4', 'v2'), dtb, None, config)

    def test_actual_fat_model_overlay_kernel_and_config_tampering_are_rejected(self):
        from pyfatfs.PyFatFS import PyFatFS
        source = Path(os.environ.get('CUBBY_H700_FLASH', str(ROOT/'.cache/rg34xxsp-inputs/ddr4-flash.fat')))
        if not source.exists(): self.skipTest('requires CUBBY_H700_FLASH pointing to official DDR4 FAT')
        profile = image.image_profile('rg34xxsp', 'ddr4')
        with PyFatFS(str(source), read_only=True) as flash:
            dtb = flash.readbytes(profile['dtb']); overlay = None
            config = flash.readtext('/EXTLINUX/extlinux.conf').encode()
        with tempfile.TemporaryDirectory() as directory:
            fat = Path(directory)/'flash.fat'
            with fat.open('wb') as stream: stream.truncate(16*1024**2)
            subprocess.run(['mkfs.vfat', str(fat)], check=True, capture_output=True)
            files = {'dtb.img':dtb, 'EXTLINUX/extlinux.conf':config,
                     'KERNEL':b'kernel fixture', 'SYSTEM':b'system fixture'}
            firmware = {name:hashlib.sha256(files[name]).hexdigest() for name in ('KERNEL','SYSTEM')}
            with PyFatFS(str(fat)) as fs:
                fs.makedir('/OVERLAYS'); fs.makedir('/EXTLINUX')
                for name, data in files.items(): fs.writebytes('/'+name, data)
            with patch.object(production_image, 'H700_FIRMWARE_FILES', firmware):
                with PyFatFS(str(fat), read_only=True) as fs:
                    production_image.audit_rg34xxsp_flash(fs, profile)
                for name in files:
                    with self.subTest(name=name):
                        with PyFatFS(str(fat)) as fs:
                            image.replace_fat_file(fs, '/'+name, b'tampered')
                        with PyFatFS(str(fat), read_only=True) as fs, self.assertRaises(ValueError):
                            production_image.audit_rg34xxsp_flash(fs, profile)
                        with PyFatFS(str(fat)) as fs:
                            image.replace_fat_file(fs, '/'+name, files[name])

    def test_boot_gap_mutation_is_rejected_independently_of_mbr_layout(self):
        # Hash fixture scope remains explicit; the default pins are never loosened.
        prefix = bytearray(32768*512); prefix[:512] = self.mbr()
        profile = dict(image.image_profile('rg34xxsp', 'ddr4'),
                       mbr_boot_sha256=hashlib.sha256(prefix[:440]+prefix[444:446]).hexdigest(),
                       boot_gap_sha256=hashlib.sha256(prefix[512:]).hexdigest())
        image.audit_boot_prefix(io.BytesIO(prefix), profile)
        prefix[8192] ^= 1
        with self.assertRaisesRegex(ValueError, 'bootloader'):
            image.audit_boot_prefix(io.BytesIO(prefix), profile)


if __name__ == '__main__': unittest.main()
