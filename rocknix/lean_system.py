"""Compact H700 SYSTEM repacking for RG34XXSP images. Keeps stock firmware pins separate."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile

from rocknix.image_profiles import H700_FIRMWARE_FILES

# These are reviewed output bytes, never obtained from the image receipt.
SYSTEM_SHA256 = "5eef48f224ac4c221a54bc2f0d77181ebe5fec479a626bbe793ccf29353e9b29"
SIDECAR_SHA256 = "cf23d982178384e4999c6b52390bda8719218bd0390f0a6aa3ae55565e66ed28"
PROFILE = 'h700-lean-bench-v2'

SYSTEM_256K_SHA256 = "09bb047dc95f9b6edeb17170c980c9edd042733fd59c046922a11e7bbf4a6379"
SIDECAR_256K_SHA256 = "c1baf767a387b2dd6fe296316bebf0f4dc1452414c7bc757785c3710989d13ae"
PROFILE_256K = 'h700-lean-bench-v2-256k'
STARTUP_SORT = Path(__file__).resolve().parent / 'patches/h700-startup.sort'
STARTUP_SORT_SHA256 = "70b330f3c081fbd1db912b24335d7e3423802eacbb16cf9e10709a076c812fca"

LAYOUTS = {
    '1m': {
        'layout': '1m',
        'profile': PROFILE,
        'block_size': '1M',
        'sorted': False,
        'system_sha256': SYSTEM_SHA256,
        'sidecar_sha256': SIDECAR_SHA256,
    },
    '256k-sorted': {
        'layout': '256k-sorted',
        'profile': PROFILE_256K,
        'block_size': '256K',
        'sorted': True,
        'system_sha256': SYSTEM_256K_SHA256,
        'sidecar_sha256': SIDECAR_256K_SHA256,
    },
}
PROFILES = {spec['profile']: spec for spec in LAYOUTS.values()}

# Only exact paths in the checksum-pinned release. Keep the ES rescue shell,
# theme and tools until Cubby recovery can replace /usr/bin/start_es.sh.
EXCLUDE = (
    'usr/lib/libretro', 'usr/lib/wine',
    'etc/binfmt.d/box32.conf', 'etc/binfmt.d/box64.conf', 'etc/binfmt.d/box86.conf',
    'etc/profile.d/098-box64.conf', 'etc/profile.d/098-box86.conf',
    'usr/config/game/configs/hypseus/fonts', 'usr/config/game/configs/hypseus/pics',
    'usr/config/game/configs/hypseus/sound',
    'usr/lib/autostart/common/010-pico8',
    'usr/lib/autostart/daemons/007-syncthing',
    'usr/lib/systemd/system/syncthing.service',
    'usr/bin/rocknix-report-stats', 'usr/lib/systemd/system/rocknix-report-stats.service',
    'usr/lib/systemd/system/rocknix-report-stats.timer',
    'usr/lib/systemd/system/timers.target.wants/rocknix-report-stats.timer',
    *('usr/lib/systemd/system/' + directory + 'tmp-' + name + '.mount'
      for name in ('assets', 'cores', 'database', 'joypads', 'overlays', 'shaders')
      for directory in ('', 'rocknix.target.wants/')),
    *('usr/share/' + name for name in (
        'box32 box64 box86 common-shaders glsl-shaders slang-shaders libretro '
        'libretro-database retroarch retroarch-assets retroarch-overlays '
        'scummvm soundfonts vice wine glmark2 daphne').split()),
    *('usr/config/' + name for name in (
        'PortMaster amiberry box64.box64rc box86.box86rc drastic dsperate duckstation '
        'flycast gzdoom hatari mednafen openbor ppsspp scummvm touchHLE vice yabasanshiro').split()),
    *('usr/bin/' + name for name in (
        'amiberry box64 box86 duckstation-sa flycast gzdoom hatarisa mednafen ppsspp '
        'rclone retroarch retroarch32 scummvm syncthing start_syncthing.sh touchHLE '
        'msidb msiexec notepad regedit regsvr32 '
        'wine wineboot winebuild winecfg wineconsole winecpp winedbg winedump winefile '
        'wineg++ winegcc winemaker winemine winepath wineserver winetricks yabasanshiro').split()),
)

KEEP = (
    'usr/lib/rocknix/fs-resize', 'usr/sbin/resize2fs', 'usr/sbin/parted', 'usr/sbin/fatlabel',
    'usr/bin/bash', 'usr/bin/python3', 'usr/sbin/sshd', 'usr/bin/ssh-keygen',
    'usr/bin/usbgadget', 'usr/bin/sway', 'usr/bin/pipewire', 'usr/bin/wpctl', 'usr/bin/nmcli',
    'usr/bin/autostart', 'usr/bin/start_es.sh', 'usr/bin/emulationstation',
    'usr/lib/dri/panfrost_dri.so', 'usr/lib/libgallium-26.2.4.so',
    'usr/lib/autostart/quirks/platforms/H700/030-suspend_mode',
    'usr/lib/autostart/quirks/platforms/H700/090-ui_service',
    'usr/lib/autostart/common/050-audio', 'usr/lib/autostart/common/081-usbgadget',
    'usr/lib/systemd/system/essway.service', 'usr/lib/systemd/system/rocknix-autostart.service',
)


def check_tree(root):
    for path in EXCLUDE:
        if os.path.lexists(root/path):
            raise ValueError('Failed lean exclusion: ' + path)
    for path in KEEP:
        if not (root/path).is_file():
            raise ValueError('Missing required H700 file: ' + path)


def sha256(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular SYSTEM file')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def check_sort_file(path=STARTUP_SORT):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or sha256(path) != STARTUP_SORT_SHA256:
        raise ValueError('Unexpected H700 startup sort recipe')
    return path


def check_system(path, *, layout=None):
    actual = sha256(Path(path))
    current = {'1m': (SYSTEM_SHA256, PROFILE), '256k-sorted': (SYSTEM_256K_SHA256, PROFILE_256K)}
    if layout is not None:
        if layout not in current:
            raise ValueError('Unknown lean SYSTEM layout: ' + str(layout))
        expected, profile = current[layout]
        if actual != expected:
            raise ValueError('Unexpected lean SYSTEM; check the pinned tools and recipe')
        return profile
    for expected, profile in current.values():
        if actual == expected:
            return profile
    raise ValueError('Unexpected lean SYSTEM; check the pinned tools and recipe')


def repack(source, output, *, layout='1m'):
    """Make a review candidate. Call check_system before use, even for a local build."""
    if layout not in LAYOUTS:
        raise ValueError('Unknown lean SYSTEM layout: ' + str(layout))
    spec = LAYOUTS[layout]
    sort_args = []
    if spec['sorted']:
        sort_args = ['-sort', str(check_sort_file())]
    if sha256(source) != H700_FIRMWARE_FILES['SYSTEM']:
        raise ValueError('Unknown upstream SYSTEM')
    if os.geteuid():
        raise ValueError('Use unshare --map-auto --map-root-user to preserve system ownership')
    if os.path.lexists(output):
        raise ValueError('Refusing existing lean SYSTEM output')
    with tempfile.TemporaryDirectory(prefix='repack-', dir=output.parent) as work:
        directory = Path(work)
        tree = directory/'root'
        subprocess.run(['unsquashfs', '-processors', '8', '-no-progress', '-strict-errors',
                        '-d', str(tree), '-no-wildcards', '-excludes', str(source), *EXCLUDE],
                       check=True)
        check_tree(tree)
        # Upstream has no xattrs; preserve modes, ownership, symlinks and
        # per-file mtimes. Set the superblock time to the original build time.
        with source.open('rb') as stream:
            stream.seek(8)
            built = int.from_bytes(stream.read(4), 'little')
        candidate = directory/'lean.squashfs'
        subprocess.run(['mksquashfs', 'root', str(candidate), '-noappend', '-no-progress',
                        '-exit-on-error', '-no-xattrs', '-processors', '8', '-mkfs-time', str(built),
                        '-comp', 'zstd', '-Xcompression-level', '19', '-b', spec['block_size'],
                        *sort_args], cwd=str(directory), check=True)
        os.link(candidate, output)


def extract_and_repack(upstream, memory, output, *, layout='1m'):
    """Extract the exact stock partition and build a standalone USB test payload."""
    if layout not in LAYOUTS:
        raise ValueError('Unknown lean SYSTEM layout: ' + str(layout))
    import gzip
    import shutil
    from pyfatfs.PyFatFS import PyFatFS
    from rocknix.image_profiles import image_profile, audit_boot_prefix, mbr_layout
    profile = image_profile('rg34xxsp', memory)
    if sha256(upstream) != profile['rocknix_sha256']:
        raise ValueError('Unexpected H700 input for ' + memory)
    with tempfile.TemporaryDirectory(prefix='extract-', dir=output.parent) as work:
        fat, original = Path(work)/'boot.fat', Path(work)/'SYSTEM'
        with gzip.open(upstream, 'rb') as source, fat.open('xb') as target:
            start, sectors = mbr_layout(source)[3][0]
            audit_boot_prefix(source, profile)
            source.seek(start * 512)
            for _ in range(sectors // 16384):
                target.write(source.read(8 * 1024**2))
        with PyFatFS(str(fat), read_only=True) as volume:
            with volume.openbin('/SYSTEM') as src, original.open('xb') as target:
                shutil.copyfileobj(src, target, 8 * 1024**2)
        repack(original, output, layout=layout)
    check_system(output, layout=layout)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rocknix', type=Path, required=True)
    parser.add_argument('--memory', choices=('ddr3', 'ddr4'), required=True)
    parser.add_argument('--layout', choices=tuple(LAYOUTS), default='256k-sorted')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    extract_and_repack(args.rocknix, args.memory, args.output, layout=args.layout)
    print(LAYOUTS[args.layout]['system_sha256'], args.output)
