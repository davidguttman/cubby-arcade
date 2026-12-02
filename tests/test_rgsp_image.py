"""Model-specific firmware, boot preservation and independent RGSP image audits."""
import io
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


class RGSPImageTests(unittest.TestCase):
    def mbr(self):
        mbr = bytearray(512)
        mbr[446] = 0x80; mbr[450] = 0x0c; mbr[466] = 0x83
        struct.pack_into('<II', mbr, 454, 32768, 4194304)
        struct.pack_into('<II', mbr, 470, 4227072, 65536)
        mbr[510:] = b'\x55\xaa'
        return mbr

    def test_model_and_memory_are_explicit_and_pin_different_firmware(self):
        self.assertEqual(image.image_profile()['format'], 'gpt')
        for model, memory in [('rgsp', None), ('rgsp', 'lpddr3'), ('rg353v', 'ddr3'), ('rg-sp', 'ddr3')]:
            with self.subTest(model=model, memory=memory), self.assertRaises(ValueError):
                image.image_profile(model, memory)
        third = image.image_profile('rgsp', 'ddr3')
        fourth = image.image_profile('rgsp', 'ddr4')
        self.assertNotEqual(third['rocknix_sha256'], fourth['rocknix_sha256'])
        self.assertEqual(third['device_model'], 'Anbernic RG-SP')
        self.assertEqual(third['format'], 'mbr')
        self.assertIn('ddr3', third['overlay'])
        self.assertIsNone(fourth['overlay'])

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

    def plan(self, memory='ddr3'):
        with patch.object(image, 'source_provenance', return_value={'source_commit':'a'*40, 'source_dirty':False}):
            return production_image.source_plan(ROOT, model='rgsp', memory=memory)

    def test_production_plan_binds_actual_model_memory_boot_files_and_update_trust(self):
        for memory in ('ddr3', 'ddr4'):
            with self.subTest(memory=memory):
                plan = self.plan(memory)
                self.assertEqual(plan['model'], 'RGSP')
                self.assertEqual(plan['memory'], memory)
                self.assertEqual(plan['partition_format'], 'mbr')
                self.assertIn('dtb.img', plan['flash_files'])
                self.assertIn('cubby-boot-screen/service',plan['flash_files'])
                from rocknix.boot_splash import payload
                for name,data in payload(ROOT,model='rgsp').items():
                    self.assertEqual(plan['flash_files']['cubby-splash/'+name],hashlib.sha256(data).hexdigest())
                self.assertIn('RGSP-'+memory.upper(), production_image.image_name(plan))
                self.assertNotIn('cubby-wifi-recovery/service', plan['flash_files'])
                self.assertIn('cubby-device-identity/identity.py', plan['flash_files'])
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

    def test_rgsp_boot_hook_activates_identity_and_launcher_but_not_rg353v_recovery(self):
        hook = image.boot_hook(image.image_profile('rgsp', 'ddr3'))
        self.assertIn('Anbernic RG-SP', hook)
        self.assertIn('/storage/cubby/current/device/launch.sh', hook)
        self.assertIn('cubby-device-identity.service', hook)
        self.assertNotIn('cubby-usb-diagnostics', hook)
        self.assertNotIn('cubby-wifi-recovery', hook)

    def test_actual_pinned_rgsp_dtb_and_overlay_are_audited_not_just_labels(self):
        from pyfatfs.PyFatFS import PyFatFS
        source = ROOT/'.cache/rgsp-inputs/ddr3-flash.fat'
        if not source.exists(): self.skipTest('requires cached official DDR3 FAT')
        profile = image.image_profile('rgsp', 'ddr3')
        with PyFatFS(str(source), read_only=True) as flash:
            dtb = flash.readbytes(profile['dtb'])
            overlay = flash.readbytes(profile['overlay'])
            config = flash.readtext('/EXTLINUX/extlinux.conf')
        image.validate_rgsp_boot(profile, dtb, overlay, config)
        for tree, ov, cfg in [(dtb[:-1]+b'x', overlay, config), (dtb, overlay+b'x', config),
                              (dtb, overlay, config.replace('FDTOVERLAYS', '#FDTOVERLAYS')),
                              (dtb, overlay, config.replace('FDT /dtb.img', 'FDT /wrong.dtb'))]:
            with self.assertRaises(ValueError): image.validate_rgsp_boot(profile, tree, ov, cfg)
        with self.assertRaises(ValueError):
            image.validate_rgsp_boot(image.image_profile('rgsp', 'ddr4'), dtb, None, config)

    def test_actual_fat_model_overlay_kernel_and_config_tampering_are_rejected(self):
        from pyfatfs.PyFatFS import PyFatFS
        source = ROOT/'.cache/rgsp-inputs/ddr3-flash.fat'
        if not source.exists(): self.skipTest('requires cached official DDR3 FAT')
        profile = image.image_profile('rgsp', 'ddr3')
        with PyFatFS(str(source), read_only=True) as flash:
            dtb = flash.readbytes(profile['dtb']); overlay = flash.readbytes(profile['overlay'])
            config = flash.readtext('/EXTLINUX/extlinux.conf').encode()
        with tempfile.TemporaryDirectory() as directory:
            fat = Path(directory)/'flash.fat'
            with fat.open('wb') as stream: stream.truncate(16*1024**2)
            subprocess.run(['mkfs.vfat', str(fat)], check=True, capture_output=True)
            files = {'dtb.img':dtb, 'OVERLAYS/tree.dtbo':overlay, 'EXTLINUX/extlinux.conf':config,
                     'KERNEL':b'kernel fixture', 'SYSTEM':b'system fixture'}
            overlay_name = profile['overlay'].lstrip('/')
            files[overlay_name] = files.pop('OVERLAYS/tree.dtbo')
            firmware = {name:hashlib.sha256(files[name]).hexdigest() for name in ('KERNEL','SYSTEM')}
            with PyFatFS(str(fat)) as fs:
                fs.makedir('/OVERLAYS'); fs.makedir('/EXTLINUX')
                for name, data in files.items(): fs.writebytes('/'+name, data)
            with patch.object(production_image, 'H700_FIRMWARE_FILES', firmware):
                with PyFatFS(str(fat), read_only=True) as fs:
                    production_image.audit_rgsp_flash(fs, profile)
                for name in files:
                    with self.subTest(name=name):
                        with PyFatFS(str(fat)) as fs:
                            image.replace_fat_file(fs, '/'+name, b'tampered')
                        with PyFatFS(str(fat), read_only=True) as fs, self.assertRaises(ValueError):
                            production_image.audit_rgsp_flash(fs, profile)
                        with PyFatFS(str(fat)) as fs:
                            image.replace_fat_file(fs, '/'+name, files[name])

    def test_boot_gap_mutation_is_rejected_independently_of_mbr_layout(self):
        # Hash fixture scope remains explicit; the default pins are never loosened.
        prefix = bytearray(32768*512); prefix[:512] = self.mbr()
        profile = dict(image.image_profile('rgsp', 'ddr3'),
                       mbr_boot_sha256=hashlib.sha256(prefix[:440]+prefix[444:446]).hexdigest(),
                       boot_gap_sha256=hashlib.sha256(prefix[512:]).hexdigest())
        image.audit_boot_prefix(io.BytesIO(prefix), profile)
        prefix[8192] ^= 1
        with self.assertRaisesRegex(ValueError, 'bootloader'):
            image.audit_boot_prefix(io.BytesIO(prefix), profile)


if __name__ == '__main__': unittest.main()
