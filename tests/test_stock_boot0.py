"""Memory selection comes from early boot0, never the later stock DTB."""
import io
import struct
import tempfile
import unittest
from pathlib import Path

from rocknix import image_profiles, production_image


class StockBoot0Tests(unittest.TestCase):
    def prefix(self, dram_type=7):
        data = bytearray(262144 + 65536)
        for offset in (8192, 262144):
            data[offset+4:offset+12] = b'eGON.BT0'
            struct.pack_into('<I', data, offset+16, 65536)
            struct.pack_into('<II', data, offset+0x38, 672, dram_type)
        # A later stock device tree's misleading type=8 must not select DDR4.
        data.extend(b'dram_type\0' + struct.pack('>I', 8))
        return data

    def test_boot0_lpddr3_overrides_misleading_later_dtb(self):
        evidence = image_profiles.stock_boot0_memory(io.BytesIO(self.prefix()))
        self.assertEqual(evidence['memory'], 'ddr3')
        self.assertEqual(evidence['dram_type'], 7)
        self.assertEqual(evidence['dram_clock_mhz'], 672)
        self.assertEqual(evidence['boot0_offsets'], [8192, 262144])

    def test_lpddr4_maps_to_ddr4(self):
        self.assertEqual(image_profiles.stock_boot0_memory(io.BytesIO(self.prefix(8)))['memory'], 'ddr4')

    def test_bad_magic_truncation_disagreement_unknown_type_fail_closed(self):
        cases = []
        for offset in (8192, 262144):
            bad = self.prefix(); bad[offset+4] ^= 1; cases.append(bad)
        bad = self.prefix(); struct.pack_into('<I', bad, 262144+0x3c, 8); cases.append(bad)
        bad = self.prefix(); struct.pack_into('<I', bad, 262144+0x38, 600); cases.append(bad)
        bad = self.prefix(); struct.pack_into('<I', bad, 8192+16, 1); cases.append(bad)
        cases.extend([self.prefix()[:262144+100], self.prefix(99)])
        for case in cases:
            with self.subTest(length=len(case)), self.assertRaises(ValueError):
                image_profiles.stock_boot0_memory(io.BytesIO(case))

    def test_production_build_rejects_missing_evidence_before_build(self):
        with self.assertRaisesRegex(ValueError, 'stock boot0'):
            production_image.build('unused', 'unused', 'unused', model='rg34xxsp', memory='ddr3')

    def test_requested_memory_must_match_regular_saved_stock_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'stock.bin'; path.write_bytes(self.prefix())
            self.assertEqual(production_image.validate_stock_memory('rg34xxsp', 'ddr3', path)['dram_type'], 7)
            with self.assertRaisesRegex(ValueError, 'differs'):
                production_image.validate_stock_memory('rg34xxsp', 'ddr4', path)
            link = Path(directory)/'link'; link.symlink_to(path)
            with self.assertRaisesRegex(ValueError, 'regular'):
                production_image.validate_stock_memory('rg34xxsp', 'ddr3', link)
            with self.assertRaises(ValueError):
                production_image.validate_stock_memory('rg353v', None, path)


if __name__ == '__main__': unittest.main()
