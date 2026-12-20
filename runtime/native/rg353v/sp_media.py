"""Optional, first-boot GStreamer registry for the pinned RG34XX-SP runtime."""
from contextlib import ExitStack, contextmanager, suppress
import hashlib
import json
import os
from pathlib import Path
import stat

STAMP = Path('/usr/share/cubby-build/packages.tsv')
STAMP_SHA = '2ef31416d3bad3f5073588dd9290054673575419343278370825e3caa4a48edd'
PLUGINS = Path('/lib/aarch64-linux-gnu/gstreamer-1.0')
PLUGINS_SHA = 'b889c1bcf959c16430ab53055c396d5afcf83e5d6769fcfa6681ed6528a942c6'
BUNDLE = Path(__file__).with_name('sp-media-registry.gz')
BUNDLE_SHA = '7971f0dcee8999e59b0a9a6ae3d20eafdd2e011a50f7707ee632c5551d894de0'
RAW_SHA = 'ad3f69ba74826a24ac5912c339a6aea18a676b4364640e280b32a604e70e1ba3'
INDEX = 'registry.aarch64.bin'


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _verified(path, size, digest):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size != size:
            return None
        data = os.read(fd, size + 1)
        return data if len(data) == size and _sha(data) == digest else None
    finally:
        os.close(fd)


def _inflate(packed):
    import gzip
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(packed)) as source:
        return source.read(1396555 + 1)


def _registry():
    if not _verified(STAMP, 14492, STAMP_SHA):
        return None
    plugins = []
    with os.scandir(PLUGINS) as entries:
        for i, entry in enumerate(entries):
            if i >= 512:  # Bound the scan even on an unexpected runtime.
                return None
            if entry.name.startswith('libgst') and entry.name.endswith('.so'):
                info = entry.stat(follow_symlinks=False)
                if not stat.S_ISREG(info.st_mode):
                    return None
                plugins.append((entry.name, info.st_size, int(info.st_mtime)))
    if len(plugins) != 258 or _sha(json.dumps(sorted(plugins)).encode()) != PLUGINS_SHA:
        return None
    packed = _verified(BUNDLE, 100808, BUNDLE_SHA)
    if packed:
        raw = _inflate(packed)
        if len(raw) == 1396555 and _sha(raw) == RAW_SHA:
            return raw
    return None


@contextmanager
def _cache(data, *, create=False):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:
        fd = os.open(data, flags)
        stack.callback(os.close, fd)
        for name in ('cache', 'gstreamer-1.0'):
            if create:
                with suppress(FileExistsError):  # session.sh may create cache too.
                    os.mkdir(name, 0o700, dir_fd=fd)
            fd = os.open(name, flags, dir_fd=fd)
            stack.callback(os.close, fd)
        yield fd


def seed(data):
    """Only fill a missing index. GStreamer owns every subsequent refresh."""
    with suppress(OSError, NotImplementedError):  # Let GStreamer generate it on failure.
        with suppress(FileNotFoundError):
            with _cache(data) as directory:
                os.stat(INDEX, dir_fd=directory, follow_symlinks=False)
                return
        tmpfile = getattr(os, 'O_TMPFILE', 0)
        if not tmpfile or not hasattr(os, 'link'):
            return
        raw = _registry()
        if raw is None:
            return
        with _cache(data, create=True) as directory:
            # A named temporary could be swapped before link. Keep the inode
            # anonymous until linkat publishes it without replacing a winner.
            fd = os.open('.', os.O_WRONLY | tmpfile, 0o600, dir_fd=directory)
            try:
                with os.fdopen(fd, 'wb', closefd=False) as target:
                    if target.write(raw) != len(raw):
                        return
                # Closing the buffered writer flushes it but leaves fd pinned.
                os.link(f'/proc/self/fd/{fd}', INDEX, dst_dir_fd=directory, follow_symlinks=True)
            finally:
                os.close(fd)
