"""Rebuild the SP's AArch64 GStreamer registry offline (Linux, Python 3.11+).

Requires GNU tar with xz, a static-capable host cc, bwrap and qemu-aarch64-static.
Run as a normal user: uv run --offline --no-project scripts/build-sp-media-index.py
rootfs-gtk4-kiosk.tar.xz --verify (or --output NEW_FILE to write a new copy).
QEMU may report SIGILL while probing libgstonnx.so, the one disabled plugin.
Core dumps are disabled; only the exact expected registry is accepted.
"""
import argparse
import ctypes
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / 'runtime/native/rg353v/sp-media-registry.gz'
RUNTIME = 'e1859403acf7593e5b2ad9b932092258302f415a093959de24fd402b7475ee92'
REGISTRY = 'ad3f69ba74826a24ac5912c339a6aea18a676b4364640e280b32a604e70e1ba3'
COMPRESSED = '7971f0dcee8999e59b0a9a6ae3d20eafdd2e011a50f7707ee632c5551d894de0'

GIO = '/usr/lib/aarch64-linux-gnu/gio/modules'

# GStreamer execs a separate scanner. Forward its argv without a shell or
# requiring a host-wide binfmt handler for AArch64 executables.
SCANNER = b"""
#include <unistd.h>
int main(int argc, char **argv) {
    if (argc < 2 || argc > 9) return 2;
    char *args[14] = {"/run/qemu", "-cpu", "cortex-a53",
        "/usr/lib/aarch64-linux-gnu/gstreamer1.0/gstreamer-1.0/gst-plugin-scanner"};
    for (int i = 1; i < argc; ++i) args[3+i] = argv[i];
    execv(args[0], args);
    return 3;
}
"""

INIT = """import ctypes, sys
gst = ctypes.CDLL('libgstreamer-1.0.so.0')
sys.exit(not gst.gst_init_check(None, None, None))
"""


def check_archive(snapshot):
    snapshot.seek(0)
    if hashlib.file_digest(snapshot, 'sha256').hexdigest() != RUNTIME:
        raise ValueError('wrong runtime archive SHA256')
    snapshot.seek(0)


def canonical_registry(data, modules):
    # GStreamer 1.26.2 stores a little-endian stat hash before this external
    # dependency. Directory size depends on the filesystem; ctime changes on
    # every extraction. Verify the live value before fixing just this word to
    # the reference scan's value. A different target stat can rescan GIO.
    stat_hash = ((int(modules.st_mtime) << 5) + (modules.st_size << 3)) ^ int(modules.st_ctime)
    path = GIO.encode() + b'\0'
    field = (stat_hash & 0xffffffff).to_bytes(4, 'little') + path
    if data.count(field) != 1:
        raise ValueError('unexpected GIO dependency stat hash')
    return data.replace(field, (0x366e4845).to_bytes(4, 'little') + path, 1)


def build(archive, work):
    root, output, cpu = work / 'root', work / 'output', work / 'cpu'
    for directory in (root, output, cpu):
        directory.mkdir()
    for name in ('possible', 'online', 'present'):
        (cpu / name).write_text('0-3\n')
    host = {'PATH': os.environ.get('PATH', os.defpath), 'TMPDIR': str(work), 'LANG': 'C'}
    # Snapshot once, so changing the supplied path cannot swap the bytes
    # between verification and extraction. Never accept an unpacked tree.
    with archive.open('rb') as source, tempfile.TemporaryFile(dir=work) as snapshot:
        shutil.copyfileobj(source, snapshot)
        check_archive(snapshot)
        subprocess.run(['tar', '-xJf', '-', '--no-same-owner', '-C', root],
                       stdin=snapshot, env=host, check=True)
        check_archive(snapshot)

    qemu = shutil.which('qemu-aarch64-static')
    if not qemu:
        raise FileNotFoundError('qemu-aarch64-static not found')
    subprocess.run(['cc', '-static', '-O2', '-x', 'c', '-', '-o', work / 'scan'],
                   input=SCANNER, env=host, check=True)
    subprocess.run([
        'bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--cap-drop', 'ALL',
        '--ro-bind', root, '/', '--dev', '/dev', '--proc', '/proc',
        '--tmpfs', '/tmp', '--tmpfs', '/run', '--tmpfs', '/sys',
        '--ro-bind', cpu, '/sys/devices/system/cpu',
        '--ro-bind', work / 'scan', '/run/scan', '--ro-bind', qemu, '/run/qemu',
        '--bind', output, '/run/output', '--chdir', '/', '--clearenv',
        '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'HOME', '/tmp',
        '--setenv', 'XDG_CACHE_HOME', '/tmp', '--setenv', 'XDG_DATA_HOME', '/tmp',
        '--setenv', 'XDG_CONFIG_HOME', '/tmp', '--setenv', 'LANG', 'C', '--setenv', 'TZ', 'UTC',
        '--setenv', 'GST_PLUGIN_SYSTEM_PATH_1_0', '/lib/aarch64-linux-gnu/gstreamer-1.0',
        '--setenv', 'GST_PLUGIN_PATH_1_0', '', '--setenv', 'GST_PLUGIN_SCANNER_1_0', '/run/scan',
        '--setenv', 'GST_REGISTRY', '/run/output/registry.aarch64.bin',
        '/run/qemu', '-cpu', 'cortex-a53', '/usr/bin/python3', '-I', '-B', '-c', INIT,
    ], env=host, stdin=subprocess.DEVNULL, check=True)
    data = (output / 'registry.aarch64.bin').read_bytes()
    return canonical_registry(data, (root / GIO.lstrip('/')).stat())


def pack(data):
    digest = hashlib.sha256(data).hexdigest()
    if digest != REGISTRY:
        raise ValueError(f'unexpected registry: {len(data)} bytes, SHA256 {digest}')
    buffer = io.BytesIO()
    with gzip.GzipFile(filename='', fileobj=buffer, mode='wb', mtime=0, compresslevel=9) as stream:
        stream.write(data)
    result = buffer.getvalue()
    if hashlib.sha256(result).hexdigest() != COMPRESSED:
        raise ValueError('unexpected gzip SHA256; check host zlib')
    return result


def publish(path, data):
    # Atomic no-replace, including when a symlink or a racing writer is present.
    with tempfile.NamedTemporaryFile(dir=path.parent) as temporary:
        temporary.write(data)
        temporary.flush()
        os.fchmod(temporary.fileno(), 0o644)
        os.link(temporary.name, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('archive', type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify', action='store_true', help='compare with the checked-in gzip')
    mode.add_argument('--output', type=Path, help='create this file; never overwrite')
    args = parser.parse_args(argv)
    if os.geteuid() == 0:
        raise ValueError('do not run as root')
    if json.loads((ROOT / 'rocknix/runtime.json').read_bytes()).get('sha256') != RUNTIME:
        raise ValueError('runtime.json SHA256 differs from the audited runtime')
    if not args.archive.is_file():
        raise ValueError('expected a regular runtime archive, not an unpacked rootfs')
    if args.output and os.path.lexists(args.output):
        raise FileExistsError(f'refusing to overwrite {args.output}')
    cache = Path.home() / '.cache/kamaji-tools'
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=cache, prefix='sp-media-') as work:
        data = build(args.archive, Path(work))
    result = pack(data)
    if args.verify:
        if result != BUNDLE.read_bytes():
            raise ValueError(f'{BUNDLE} differs from the rebuilt index')
    else:
        publish(args.output, result)
    print(f'registry: {len(data)} bytes SHA256 {REGISTRY}')
    print(f'gzip: {len(result)} bytes SHA256 {COMPRESSED}')


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if ctypes.CDLL(None).prctl(38, 1, 0, 0, 0):  # PR_SET_NO_NEW_PRIVS
        raise SystemExit('cannot set no_new_privs')
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error))
