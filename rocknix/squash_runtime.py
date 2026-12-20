"""Deterministic Zstd SquashFS packing for the pinned WPE browser runtime."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOTFS_SHA256 = 'e1859403acf7593e5b2ad9b932092258302f415a093959de24fd402b7475ee92'
SQUASHFS_RUNTIME_SHA256 = 'cabb7e18811a3eff330d3973e9f538fc2ebc79069b6ce7be57fb98ec6b81f0d0'
SQUASHFS_RUNTIME_SIZE = 352964608
SQUASHFS_MAGIC = b'hsqs'
RUNTIME_PROFILE = 'wpe-squashfs-128k-v1'

REQUIRED_ENTRIES = (
    'usr/bin/python3',
    'usr/bin/bwrap',
    'usr/bin/cog',
    'usr/bin/openssl',
    'opt/cubby-cog-gtk4-kiosk/bin/cog',
    'usr/share/cubby-build/packages.tsv',
)

SKELETON_DIRS = (
    'dev',
    'proc',
    'sys',
    'etc',
    'opt/cubby',
    'var/lib/handheld',
    'run/host-runtime',
    'run/udev',
    'run/cubby-network',
    'run/cubby-updater',
    'usr/bin',
)


def sha256(path: Path) -> str:
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('Expected regular runtime file')
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def is_squashfs_file(path: Path) -> bool:
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size < 96:
        return False
    with path.open('rb') as stream:
        return stream.read(4) == SQUASHFS_MAGIC


def check_squash_runtime(path: Path, *, expected_sha256: str = SQUASHFS_RUNTIME_SHA256) -> str:
    path = Path(path)
    if not is_squashfs_file(path):
        raise ValueError('Expected regular SquashFS runtime archive')
    actual = sha256(path)
    if actual != expected_sha256:
        raise ValueError('Unexpected SquashFS runtime digest; check pinned rootfs and tools')
    if expected_sha256 == SQUASHFS_RUNTIME_SHA256 and path.stat().st_size != SQUASHFS_RUNTIME_SIZE:
        raise ValueError('Unexpected SquashFS runtime byte length')
    return actual


def stage_runtime_skeleton(target: Path, squashfs_source: Path, *, copy: bool = True) -> Path:
    """Populate a runtime directory with rootfs.sq and mountpoint placeholders.

    chroot-run.sh mounts rootfs.sq + a tmpfs upper layer over this directory
    inside its private mount namespace. Minimal usr/bin placeholders keep
    unmounted preflight checks in older guard.py and launch.sh compatible.
    """
    target, squashfs_source = Path(target), Path(squashfs_source)
    if not is_squashfs_file(squashfs_source):
        raise ValueError('Expected SquashFS runtime file')
    target.mkdir(parents=True, exist_ok=True)
    for rel in SKELETON_DIRS:
        (target / rel).mkdir(parents=True, exist_ok=True)
    stub = b'#!/bin/sh\nexit 126\n'
    for binary in ('usr/bin/python3', 'usr/bin/cog'):
        entry = target / binary
        entry.write_bytes(stub)
        entry.chmod(0o755)
    dest = target / 'rootfs.sq'
    if dest.exists() or dest.is_symlink():
        raise ValueError('Refusing to overwrite staged rootfs.sq')
    if copy:
        with squashfs_source.open('rb') as src, dest.open('xb') as out:
            shutil.copyfileobj(src, out, 8 * 1024**2)
    else:
        os.rename(squashfs_source, dest)
    dest.chmod(0o444)
    return dest


def repack_runtime(rootfs_tar_xz: Path, output: Path) -> str:
    """Build a byte-reproducible Zstd SquashFS image from the pinned runtime tarball."""
    rootfs_tar_xz, output = Path(rootfs_tar_xz), Path(output)
    if sha256(rootfs_tar_xz) != ROOTFS_SHA256:
        raise ValueError('Unexpected WPE rootfs archive SHA-256')
    if os.geteuid() != 0:
        raise ValueError('Use unshare --map-auto --map-root-user to preserve runtime ownership')
    if os.path.lexists(output):
        raise ValueError('Refusing existing SquashFS runtime output')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='squash-rt-', dir=output.parent) as work:
        directory = Path(work)
        tree = directory / 'rt'
        tree.mkdir()
        subprocess.run(['tar', '--numeric-owner', '-xJf', str(rootfs_tar_xz), '-C', str(tree)],
                       check=True)
        for required in REQUIRED_ENTRIES:
            if not (tree / required).exists():
                raise ValueError('Missing required runtime entry: ' + required)
        candidate = directory / 'rootfs.sq'
        subprocess.run([
            'mksquashfs', str(tree), str(candidate),
            '-noappend', '-no-progress', '-exit-on-error', '-no-xattrs',
            '-processors', '8', '-mkfs-time', '0',
            '-comp', 'zstd', '-Xcompression-level', '17', '-b', '128K',
        ], check=True)
        os.link(candidate, output)
    return check_squash_runtime(output)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rootfs', type=Path, required=True, help='Pinned rootfs-gtk4-kiosk.tar.xz')
    parser.add_argument('--output', type=Path, required=True, help='Destination .sq file')
    args = parser.parse_args()
    digest = repack_runtime(args.rootfs, args.output)
    print(digest, args.output)
