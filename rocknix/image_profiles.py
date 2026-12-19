"""Explicit pinned firmware profiles; no probing/fallback between partition formats."""
import hashlib
import io
import re
import struct

from rocknix.device_profile import fdt_properties

RG34XXSP_DTBS = {
    'standard': ('sun50i-h700-anbernic-rg34xx-sp.dtb', 'f7fe1d6e1099b4db46f4bdb9fe73d2ed9cdd0c52da69465f932971bd8da99f58'),
    'v2': ('sun50i-h700-anbernic-rg34xx-sp-v2-panel.dtb', '345e4cd1477c3137b391b2e013401dc1b4a881bd22d32204686c185770c1bc54'),
}
DDR3_OVERLAY = '/OVERLAYS/sun50i-h700-anbernic-rg35xx-2024-ddr3.dtbo'
DDR3_OVERLAY_SHA256 = 'e474b4b60aeaad6c785fa01de4693f3ed0a3a2aa7d20dd640bb1452fbeca5072'
MBR_BOOT_SHA256 = '826e41038409f3996cf13cf3ea74ff160b62cd5c6ac6be79e2369d52d0b148f4'
H700_FIRMWARE_FILES = {
    'KERNEL':'556b883ee1b6ec6fbaded481bb173f9a98caa80c8f8437e28431af411b2e6013',
    'SYSTEM':'34ffff4a7247e119ce502045771ebd8debcfb377dfdc8ea9e6eeab055c2916fd',
}
H700 = {
    'ddr3': ('6c5567f5e29a041a1ae1a94c3737c640f5345b77fbaffa4010e8e8ebc6546af1',
             '7d2e8363110544fbe62a5800149fd7374bb63e03aca36407470c737b397b62b9'),
    'ddr4': ('46ec25c30be24fff5f154460f988e53c0311e115fd72ee7b861b55e59c553a07',
             '9fb0473a72dc0aa0b237be8e96c189661e943fb233675f7afde914eafb1fe297'),
}


def image_profile(model='rg353v', memory=None, panel=None):
    if model == 'rg353v' and memory is None and panel is None:
        return {'id':'rg353v', 'model':'RG353V', 'format':'gpt',
                'device_model':'Anbernic RG353V',
                'rocknix_sha256':'b573c9656d85bca5fa1aba038aac6cfabd92345d28a55cd74725cc98c618c775'}
    if model != 'rg34xxsp' or memory not in H700 or panel not in (None, 'standard', 'v2'):
        raise ValueError('Select rg353v without memory, or rg34xxsp with explicit ddr3/ddr4 memory and a known panel')
    firmware, boot_gap = H700[memory]
    panel = panel or 'standard'
    dtb, dtb_hash = RG34XXSP_DTBS[panel]
    return {'id':'rg34xxsp', 'model':'RG34XXSP', 'memory':memory, 'panel':panel, 'format':'mbr',
            'device_model':'Anbernic RG34XX-SP', 'rocknix_sha256':firmware,
            'dtb':'/device_trees/'+dtb, 'dtb_sha256':dtb_hash,
            'overlay':DDR3_OVERLAY if memory == 'ddr3' else None,
            'boot_gap_sha256':boot_gap, 'mbr_boot_sha256':MBR_BOOT_SHA256}


def profile_from_plan(plan):
    if plan.get('model', 'RG353V') == 'RG353V':
        if plan.get('memory') is not None or plan.get('panel') is not None or plan.get('partition_format', 'gpt') != 'gpt':
            raise ValueError('Invalid RG353V firmware profile')
        return image_profile()
    if plan.get('model') != 'RG34XXSP' or plan.get('partition_format') != 'mbr':
        raise ValueError('Invalid image model/partition profile')
    profile = image_profile('rg34xxsp', plan.get('memory'), plan.get('panel'))
    if plan.get('boot_gap_sha256') != profile['boot_gap_sha256']:
        raise ValueError('Unexpected pinned memory/bootloader profile')
    return profile


def validate_rg34xxsp_boot(profile, dtb, overlay, config):
    if hashlib.sha256(dtb).hexdigest() != profile['dtb_sha256']:
        raise ValueError('Unexpected pinned RG34XXSP DTB')
    properties = fdt_properties(dtb)
    if properties.get(('/', 'model')) != b'Anbernic RG34XX-SP\0':
        raise ValueError('Wrong RG34XXSP device-tree model')
    fields = {}
    for line in config.splitlines():
        parts = line.strip().split(None, 1)
        if parts and parts[0].upper() in ('LINUX', 'FDT', 'FDTOVERLAYS', 'APPEND'):
            if len(parts) != 2 or parts[0].upper() in fields:
                raise ValueError('Ambiguous RG34XXSP boot configuration')
            fields[parts[0].upper()] = parts[1]
    if fields.get('FDT') != '/dtb.img' or fields.get('LINUX') != '/KERNEL':
        raise ValueError('Wrong RG34XXSP kernel/device-tree boot configuration')
    if profile['overlay']:
        if (fields.get('FDTOVERLAYS') != profile['overlay'].replace('/OVERLAYS/', '/overlays/')
                or overlay is None or hashlib.sha256(overlay).hexdigest() != DDR3_OVERLAY_SHA256):
            raise ValueError('Wrong RG34XXSP DDR3 overlay or boot configuration')
    elif 'FDTOVERLAYS' in fields or overlay is not None:
        raise ValueError('Unexpected RG34XXSP DDR4 overlay')
    labels = re.fullmatch(r'boot=LABEL=([A-Z0-9]+) disk=LABEL=([A-Z0-9]+) quiet console=ttyS0,115200 console=tty0 systemd.debug_shell=ttyS0', fields.get('APPEND', ''))
    if not labels or config != rg34xxsp_boot_config(profile, {'boot_label':labels[1], 'storage_label':labels[2]}):
        raise ValueError('Unexpected RG34XXSP boot configuration')


def rg34xxsp_boot_config(profile, identities):
    text = ('LABEL ROCKNIX\n  LINUX /KERNEL\n  FDT /dtb.img\n'
            f"  APPEND boot=LABEL={identities['boot_label']} disk=LABEL={identities['storage_label']} quiet console=ttyS0,115200 console=tty0 systemd.debug_shell=ttyS0\n")
    if profile['overlay']:
        text += '  FDTOVERLAYS '+profile['overlay'].replace('/OVERLAYS/', '/overlays/')+'\n'
    return text


# (start, count) in 512-byte sectors. Both leave the 16 MiB boot prefix intact.
_STOCK_MBR_PARTS = ((32768, 4194304), (4227072, 65536))
_SECTORS_PER_MIB = 1024**2 // 512
_LEAN_FAT = (_STOCK_MBR_PARTS[0][0], 448 * _SECTORS_PER_MIB)
LEAN_MBR_PARTS = (_LEAN_FAT, (sum(_LEAN_FAT), 1536 * _SECTORS_PER_MIB))


def mbr_layout(source, *, generated=False, lean=False):
    if lean and not generated:
        raise ValueError('Compact MBR geometry is only valid for generated images')
    source.seek(0)
    mbr = bytearray(source.read(512))
    if len(mbr) != 512 or mbr[510:] != b'\x55\xaa':
        raise ValueError('Expected pinned H700 MBR image')
    parts = []
    expected = LEAN_MBR_PARTS if lean else _STOCK_MBR_PARTS
    for index, (flag, kind) in enumerate(((0x80, 0x0c), (0, 0x83))):
        start, count = expected[index]
        entry = mbr[446+16*index:462+16*index]
        actual_start, actual_count = struct.unpack_from('<II', entry, 8)
        variable_storage = generated and not lean and index == 1
        if (entry[0] != flag or entry[4] != kind or actual_start != start
                or (not variable_storage and actual_count != count)):
            raise ValueError('Unexpected H700 MBR partition geometry')
        parts.append((actual_start, actual_count))
    if any(mbr[478:510]):
        raise ValueError('Unexpected extra H700 MBR partition')
    if generated:
        source.seek(0, 2)
        if (not 65536 <= parts[1][1] <= 64*1024**3//512
                or source.tell() != sum(parts[1])*512):
            raise ValueError('Invalid generated H700 MBR geometry')
    # Match the shared layout tuple's partition position; GPT entries stay absent.
    return mbr, None, None, parts


def generated_mbr_layout(source, *, lean=False):
    return mbr_layout(source, generated=True, lean=lean)


def grow_mbr(destination, layout, storage_sectors, *, identities, lean=False):
    if not 65536 <= storage_sectors <= 64*1024**3//512:
        raise ValueError('Invalid STORAGE extent')
    signature = identities.get('mbr_disk_signature', '')
    if not re.fullmatch('[a-f0-9]{8}', signature) or signature == '00000000':
        raise ValueError('Invalid MBR disk signature')
    mbr = bytearray(layout[0])
    storage_start = layout[3][1][0]
    if lean:
        if storage_sectors != LEAN_MBR_PARTS[1][1]:
            raise ValueError('Compact MBR requires the fixed bench STORAGE extent')
        if mbr_layout(io.BytesIO(mbr))[3] != layout[3]:
            raise ValueError('Compact MBR requires the original H700 layout')
        # The pinned stock CHS geometry (4 heads, 32 sectors/track) already
        # saturates at 64 MiB. Only the LBA fields change beyond that point.
        storage_start = LEAN_MBR_PARTS[1][0]
        struct.pack_into('<I', mbr, 458, LEAN_MBR_PARTS[0][1])
        struct.pack_into('<I', mbr, 470, storage_start)
    mbr[440:444] = bytes.fromhex(signature)
    struct.pack_into('<I', mbr, 474, storage_sectors)
    destination.seek(0); destination.write(mbr)
    destination.truncate((storage_start+storage_sectors)*512)


def audit_boot_prefix(source, profile):
    source.seek(0)
    prefix = source.read(32768*512)
    if (len(prefix) != 32768*512
            or hashlib.sha256(prefix[:440]+prefix[444:446]).hexdigest() != profile['mbr_boot_sha256']
            or hashlib.sha256(prefix[512:]).hexdigest() != profile['boot_gap_sha256']):
        raise ValueError('Pinned H700 bootloader/prefix differs')


def stock_boot0_memory(source):
    """Inspect redundant vendor H700 boot0 copies, not a later Linux DTB.

    Type codes are the vendor boot0's embedded legend: 3=DDR3, 4=DDR4,
    7=LPDDR3, 8=LPDDR4. ROCKNIX names its LPDDR3/LPDDR4 assets DDR3/DDR4.
    Only a saved stock prefix from the working unit is suitable evidence.
    """
    offsets = (8192, 262144)
    copies = []
    for offset in offsets:
        source.seek(offset)
        header = source.read(0x40)
        if len(header) != 0x40 or header[4:12] != b'eGON.BT0':
            raise ValueError('Missing stock boot0 copy or bad magic')
        length = struct.unpack_from('<I', header, 16)[0]
        if not 0x40 <= length <= 128*1024 or length % 4:
            raise ValueError('Invalid stock boot0 length')
        source.seek(offset)
        data = source.read(length)
        if len(data) != length:
            raise ValueError('Truncated stock boot0 copy')
        copies.append(data)
    if copies[0] != copies[1]:
        raise ValueError('Stock boot0 copies disagree')
    clock, dram_type = struct.unpack_from('<II', copies[0], 0x38)
    if dram_type not in (3, 4, 7, 8) or not 1 <= clock <= 2000:
        raise ValueError('Unknown stock boot0 DRAM type or clock')
    return {'memory':'ddr3' if dram_type in (3, 7) else 'ddr4',
            'dram_type':dram_type, 'dram_clock_mhz':clock,
            'boot0_offsets':list(offsets),
            'boot0_sha256':hashlib.sha256(copies[0]).hexdigest()}
