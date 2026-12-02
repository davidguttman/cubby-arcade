"""Explicit pinned firmware profiles; no probing/fallback between partition formats."""
import hashlib
import re
import struct

from rocknix.device_profile import fdt_properties

RGSP_DTB = '/device_trees/sun50i-h700-anbernic-rg-sp.dtb'
RGSP_DTB_SHA256 = 'ab40c038c785ac5ff9133194dcd6e18a7d979b9d41f6eaff92ff1c590f323057'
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


def image_profile(model='rg353v', memory=None):
    if model == 'rg353v' and memory is None:
        return {'id':'rg353v', 'model':'RG353V', 'format':'gpt',
                'device_model':'Anbernic RG353V',
                'rocknix_sha256':'b573c9656d85bca5fa1aba038aac6cfabd92345d28a55cd74725cc98c618c775'}
    if model != 'rgsp' or memory not in H700:
        raise ValueError('Select rg353v without memory, or rgsp with explicit ddr3/ddr4 memory')
    firmware, boot_gap = H700[memory]
    return {'id':'rgsp', 'model':'RGSP', 'memory':memory, 'format':'mbr',
            'device_model':'Anbernic RG-SP', 'rocknix_sha256':firmware,
            'dtb':RGSP_DTB, 'dtb_sha256':RGSP_DTB_SHA256,
            'overlay':DDR3_OVERLAY if memory == 'ddr3' else None,
            'boot_gap_sha256':boot_gap, 'mbr_boot_sha256':MBR_BOOT_SHA256}


def profile_from_plan(plan):
    if plan.get('model', 'RG353V') == 'RG353V':
        if plan.get('memory') is not None or plan.get('partition_format', 'gpt') != 'gpt':
            raise ValueError('Invalid RG353V firmware profile')
        return image_profile()
    if plan.get('model') != 'RGSP' or plan.get('partition_format') != 'mbr':
        raise ValueError('Invalid image model/partition profile')
    profile = image_profile('rgsp', plan.get('memory'))
    if plan.get('boot_gap_sha256') != profile['boot_gap_sha256']:
        raise ValueError('Unexpected pinned memory/bootloader profile')
    return profile


def validate_rgsp_boot(profile, dtb, overlay, config):
    if hashlib.sha256(dtb).hexdigest() != profile['dtb_sha256']:
        raise ValueError('Unexpected pinned RGSP DTB')
    properties = fdt_properties(dtb)
    if properties.get(('/', 'model')) != b'Anbernic RG-SP\0':
        raise ValueError('Wrong RGSP device-tree model')
    fields = {}
    for line in config.splitlines():
        parts = line.strip().split(None, 1)
        if parts and parts[0].upper() in ('LINUX', 'FDT', 'FDTOVERLAYS', 'APPEND'):
            if len(parts) != 2 or parts[0].upper() in fields:
                raise ValueError('Ambiguous RGSP boot configuration')
            fields[parts[0].upper()] = parts[1]
    if fields.get('FDT') != '/dtb.img' or fields.get('LINUX') != '/KERNEL':
        raise ValueError('Wrong RGSP kernel/device-tree boot configuration')
    if profile['overlay']:
        if (fields.get('FDTOVERLAYS') != profile['overlay'].replace('/OVERLAYS/', '/overlays/') or overlay is None
                or hashlib.sha256(overlay).hexdigest() != DDR3_OVERLAY_SHA256):
            raise ValueError('Wrong DDR3 overlay or boot configuration')
    elif 'FDTOVERLAYS' in fields or overlay is not None:
        raise ValueError('Unexpected DDR4 overlay')
    labels = re.fullmatch(r'boot=LABEL=([A-Z0-9]+) disk=LABEL=([A-Z0-9]+) quiet console=ttyS0,115200 console=tty0 systemd.debug_shell=ttyS0', fields.get('APPEND', ''))
    if not labels or config != rgsp_boot_config(profile, {'boot_label':labels[1], 'storage_label':labels[2]}):
        raise ValueError('Unexpected RGSP boot configuration')


def rgsp_boot_config(profile, identities):
    text = ('LABEL ROCKNIX\n  LINUX /KERNEL\n  FDT /dtb.img\n'
            f"  APPEND boot=LABEL={identities['boot_label']} disk=LABEL={identities['storage_label']} quiet console=ttyS0,115200 console=tty0 systemd.debug_shell=ttyS0\n")
    if profile['overlay']:
        text += '  FDTOVERLAYS '+profile['overlay'].replace('/OVERLAYS/', '/overlays/')+'\n'
    return text


def mbr_layout(source, *, generated=False):
    source.seek(0)
    mbr = bytearray(source.read(512))
    if len(mbr) != 512 or mbr[510:] != b'\x55\xaa':
        raise ValueError('Expected pinned H700 MBR image')
    parts = []
    for index, (flag, kind, start, count) in enumerate(((0x80, 0x0c, 32768, 4194304),
                                                     (0, 0x83, 4227072, 65536))):
        entry = mbr[446+16*index:462+16*index]
        actual_start, actual_count = struct.unpack_from('<II', entry, 8)
        if (entry[0] != flag or entry[4] != kind or actual_start != start
                or (not generated and actual_count != count)
                or (generated and index == 0 and actual_count != count)):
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


def generated_mbr_layout(source):
    return mbr_layout(source, generated=True)


def grow_mbr(destination, layout, storage_sectors, *, identities):
    if not 65536 <= storage_sectors <= 64*1024**3//512:
        raise ValueError('Invalid STORAGE extent')
    signature = identities.get('mbr_disk_signature', '')
    if not re.fullmatch('[a-f0-9]{8}', signature) or signature == '00000000':
        raise ValueError('Invalid MBR disk signature')
    mbr = bytearray(layout[0])
    mbr[440:444] = bytes.fromhex(signature)
    struct.pack_into('<I', mbr, 474, storage_sectors)
    destination.seek(0); destination.write(mbr)
    destination.truncate((layout[3][1][0]+storage_sectors)*512)


def audit_boot_prefix(source, profile):
    source.seek(0)
    prefix = source.read(32768*512)
    if (len(prefix) != 32768*512
            or hashlib.sha256(prefix[:440]+prefix[444:446]).hexdigest() != profile['mbr_boot_sha256']
            or hashlib.sha256(prefix[512:]).hexdigest() != profile['boot_gap_sha256']):
        raise ValueError('Pinned H700 bootloader/prefix differs')
