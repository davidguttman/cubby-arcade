"""Keeps the handheld's one WebKit web process from carrying a whole session's garbage.

Every game launched leaves the web process a few MB bigger (measured on the RG34XXSP: ~5 MB a launch, 229 -> 364 MB
over 27 launches), and WebKit cannot hand a fragmented heap back. On a 1 GB unit with no swap a long session ends
in freezes. Cog runs with --webprocess-failure=restart: if the web process goes away, Cog starts a fresh one and
loads the page again. So when a child leaves a game for the hub and the process has grown past LIMIT, the server
ends it a moment after the hub page is sent; the hub comes back in about a second with the memory returned (296 ->
213 MB, 138 MB more available, on the RG34XXSP).

A web process that dies on its own (a game crashed it) used to end the session and come back on the hub. With
restart, Cog would load the crashed game again; check_game() sends that reload to the hub instead.
"""
import os
import signal
import threading
from pathlib import Path

LIMIT = 280 * 1024 * 1024
NAME = 'WPEWebProcess'


def web_process(proc=Path('/proc')):
    """(pid, rss bytes) of the biggest WebKit web process, or None."""
    best = None
    try:
        entries = list(proc.iterdir())
    except OSError:
        return None
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            if (entry / 'comm').read_text().strip() != NAME:
                continue
            rss = next((int(line.split()[1]) * 1024 for line in (entry / 'status').read_text().splitlines() if line.startswith('VmRSS:')), 0)
        except (OSError, ValueError, IndexError):
            continue
        if best is None or rss > best[1]:
            best = (int(entry.name), rss)
    return best


class Fresh:
    def __init__(self, proc=Path('/proc'), limit=LIMIT, kill=os.kill, later=None):
        self.proc, self.limit, self.kill = proc, limit, kill
        self.later = later or (lambda seconds, fn: threading.Timer(seconds, fn).start())
        self.seen = None      # the web process pid last seen serving a page
        self.ended = set()    # pids this ended on purpose
        self.pending = False  # one reset at a time
        self.lock = threading.Lock()

    def _current(self):
        found = web_process(self.proc)
        return found[0] if found else None

    def left_game(self):
        """The hub is being served right after a game: end a grown web process once the page is on its way."""
        found = web_process(self.proc)
        with self.lock:
            self.seen = found[0] if found else self.seen
            if self.pending or not found or found[1] <= self.limit:
                return False
            self.pending = True
            self.ended.add(found[0])
        pid = found[0]

        def end():
            try:
                # Still that web process? (it may have gone, and its pid with it): never signal anything else.
                if (self.proc / str(pid) / 'comm').read_text().strip() == NAME:
                    self.kill(pid, signal.SIGKILL)
                    print('Cubby web process: %d at %d MB started afresh' % (pid, found[1] // (1024 * 1024)), flush=True)
            except OSError:
                pass
            finally:
                with self.lock:
                    self.pending = False
        self.later(0.3, end)
        return True

    def check_game(self):
        """A game page is asked for. False: the web process was replaced without this asking (a crash), go to the hub."""
        pid = self._current()
        with self.lock:
            before, self.seen = self.seen, pid
            if before is None or pid is None or pid == before or before in self.ended:
                self.ended.discard(before)
                return True
            return False
