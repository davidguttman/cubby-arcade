"""Rebuild the pinned RG34XXSP boot volume in a fresh, smaller regular file."""
import hashlib
from pathlib import Path
import shutil
import subprocess

from rocknix.image_profiles import LEAN_MBR_PARTS


def system_md5(system: Path) -> bytes:
    """Legacy ROCKNIX metadata only. Firmware trust uses independent SHA-256 pins."""
    with system.open('rb') as stream:
        digest = hashlib.file_digest(stream, lambda: hashlib.md5(usedforsecurity=False))
    return f'{digest.hexdigest()}  target/SYSTEM\n'.encode('ascii')


def compact_fat(original: Path, target: Path, system: Path) -> None:
    """Copy audited stock contents, replacing SYSTEM and its legacy sidecar.

    The image builder subsequently installs the Cubby hooks, personalizes
    the volume label and serial, then refreshes FSInfo and checks the FAT.
    """
    if any(path.is_symlink() or not path.is_file() for path in (original, system)):
        raise ValueError('Expected regular FAT and SYSTEM input files')
    start, sectors = LEAN_MBR_PARTS[0]
    with target.open('xb') as out:
        out.truncate(sectors * 512)
    # dosfstools rounds down to whole tracks. Choose a track size that
    # divides the partition exactly so the FAT fills its entire extent.
    subprocess.run(['mkfs.fat', '--invariant', '-F', '32', '-S', '512', '-s', '8',
                    '-g', '64/32', '-h', str(start), '-n', 'ROCKNIX', str(target.absolute())],
                   check=True, capture_output=True)

    from pyfatfs.PyFatFS import PyFatFS
    with PyFatFS(str(original), read_only=True) as src, PyFatFS(str(target)) as dst:
        if not src.isfile('/SYSTEM') or not src.isfile('/SYSTEM.MD5'):
            raise ValueError('Missing pinned H700 SYSTEM or legacy checksum')
        for name in src.walk.dirs():
            dst.makedir(name)
        for name in src.walk.files():
            if name == '/SYSTEM.MD5':
                dst.writebytes(name, system_md5(system))
            else:
                source = system.open('rb') if name == '/SYSTEM' else src.openbin(name)
                with source, dst.openbin(name, 'x') as out:
                    shutil.copyfileobj(source, out, 8 * 1024**2)
            # FAT flags and timestamps, not the original cluster locations.
            old, new = src._get_dir_entry(name), dst._get_dir_entry(name)
            for field in ('attr', 'crttimetenth', 'crttime', 'crtdate', 'lstaccessdate', 'wrttime', 'wrtdate'):
                setattr(new, field, getattr(old, field))
            dst.fs.update_directory_entry(new.get_parent_dir())
