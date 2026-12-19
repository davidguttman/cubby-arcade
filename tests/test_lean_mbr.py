"""Compact RG34XXSP images are an explicit, fixed geometry, not a looser stock parser."""
import io
import struct
import tempfile
import unittest

from rocknix.image_profiles import generated_mbr_layout, grow_mbr, mbr_layout


SEED_SECTORS = 3145728


class LeanMBRTests(unittest.TestCase):
    def setUp(self):
        source = bytearray(512)
        source[:440] = b'X'*440
        source[446:454] = bytes.fromhex('800041000c03e0ff')
        source[462:470] = bytes.fromhex('0003e0ff8303e0ff')
        struct.pack_into('<II', source, 454, 32768, 4194304)
        struct.pack_into('<II', source, 470, 4227072, 65536)
        source[510:] = b'\x55\xaa'
        self.layout = mbr_layout(io.BytesIO(source))
        self.ids = {'mbr_disk_signature': '1234abcd'}
        self.disk = tempfile.TemporaryFile()
        self.addCleanup(self.disk.close)

    def test_compact_round_trip_preserves_boot_prefix_and_stock_input(self):
        original = bytes(self.layout[0])
        self.disk.seek(8192)
        self.disk.write(b'boot0')
        grow_mbr(self.disk, self.layout, SEED_SECTORS, identities=self.ids, lean=True)
        mbr, _, _, parts = generated_mbr_layout(self.disk, lean=True)
        self.assertEqual(parts, [(32768, 917504), (950272, 3145728)])
        self.assertEqual(self.disk.seek(0, 2), 2000 * 1024**2)
        self.assertEqual(mbr[:440], original[:440])
        self.assertEqual(mbr[440:444].hex(), '1234abcd')
        self.assertEqual(mbr[444:454], original[444:454])
        self.assertEqual(mbr[462:470], original[462:470])
        self.assertEqual(mbr[478:], original[478:])
        self.disk.seek(8192)
        self.assertEqual(self.disk.read(5), b'boot0')
        self.assertEqual(self.layout[0], original)

    def test_profiles_are_not_interchangeable(self):
        grow_mbr(self.disk, self.layout, 4194304, identities=self.ids)
        with self.assertRaises(ValueError):
            generated_mbr_layout(self.disk, lean=True)
        grow_mbr(self.disk, self.layout, SEED_SECTORS, identities=self.ids, lean=True)
        with self.assertRaises(ValueError):
            generated_mbr_layout(self.disk)
        with self.assertRaises(ValueError):
            mbr_layout(self.disk)
        with self.assertRaises(ValueError):
            mbr_layout(self.disk, lean=True)

    def test_bad_compact_inputs_do_not_write(self):
        for size in (SEED_SECTORS - 1, SEED_SECTORS + 1, 4194304):
            with self.subTest(size=size), self.assertRaises(ValueError):
                grow_mbr(self.disk, self.layout, size, identities=self.ids, lean=True)
        with self.assertRaises(ValueError):
            grow_mbr(self.disk, self.layout, SEED_SECTORS,
                     identities={'mbr_disk_signature': '00000000'}, lean=True)
        self.layout[0][470] ^= 1
        with self.assertRaises(ValueError):
            grow_mbr(self.disk, self.layout, SEED_SECTORS, identities=self.ids, lean=True)
        self.assertEqual(self.disk.seek(0, 2), 0)

    def test_rejects_v1_and_same_total_with_wrong_partition_boundary(self):
        header = bytearray(self.layout[0])
        struct.pack_into('<I', header, 458, 1048576)  # v1: 512 MiB FAT
        for storage_mib in (2048, 1472):
            struct.pack_into('<II', header, 470, 1081344, storage_mib * 2048)
            self.disk.seek(0)
            self.disk.write(header)
            self.disk.truncate((16 + 512 + storage_mib) * 1024**2)
            with self.subTest(storage_mib=storage_mib), self.assertRaises(ValueError):
                generated_mbr_layout(self.disk, lean=True)

    def test_compact_audit_rejects_modified_partitions_and_bad_length(self):
        grow_mbr(self.disk, self.layout, SEED_SECTORS, identities=self.ids, lean=True)
        self.disk.seek(0)
        header = self.disk.read(512)
        for offset in (446, 450, 454, 458, 462, 466, 470, 474, 478, 510):
            changed = bytearray(header)
            changed[offset] ^= 1
            self.disk.seek(0)
            self.disk.write(changed)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                generated_mbr_layout(self.disk, lean=True)
        self.disk.seek(0)
        self.disk.write(header)
        length = self.disk.seek(0, 2)
        for size in (length - 1, length + 1):
            self.disk.truncate(size)
            with self.subTest(size=size), self.assertRaises(ValueError):
                generated_mbr_layout(self.disk, lean=True)
        # Even a file that exactly matches its partition table must not vary
        # the compact storage extent, unlike the ordinary generated layout.
        self.disk.seek(474)
        self.disk.write(struct.pack('<I', SEED_SECTORS + 1))
        self.disk.truncate(length + 512)
        with self.assertRaises(ValueError):
            generated_mbr_layout(self.disk, lean=True)
