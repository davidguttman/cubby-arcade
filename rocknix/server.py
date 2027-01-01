"""Device-local Cubby host; reviewed publishers only, no arbitrary URL API.

Games are trusted application code, not an isolation boundary. Cross-site callers
and direct game-frame requests cannot invoke the adult package-management API.
"""
import http.server
import hashlib
import html
import io
import json
import os
import re
from pathlib import Path
import secrets
import signal
import socket
import sys
import tempfile
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

import yaml

from runtime import battery, catalog, packages, server as assets, wifi
from rocknix import network, updates
try:
    from rocknix import link
except ImportError:  # legacy app.zip, whose coordinator accepts modules under runtime/
    from runtime.native.rg353v import link
from runtime.native.rg353v.hardware import host_profile
from runtime.native.rg353v.diagnostics import Diagnostics, PROBE

UPDATE_CHECK_SECONDS = 15 * 60
UPDATE_RETRY_SECONDS = 5 * 60
UPDATE_FIRST_CHECK_SECONDS = 60
SYSTEM_EVENT_WAIT = 25


def feed_url(value):
    """Transport validation only; ordering, caching and pin policy are shared JS."""
    if (not isinstance(value, str) or len(value) > 2048
            or not re.match(r'^https://[^/]', value, re.I)
            or re.search(r'[\\\x00-\x20\x7f#]|%(?![0-9a-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|20|7f|5c)', value, re.I)):
        raise ValueError('Invalid feed URL')
    catalog.check_url(value)
    return value


def feed_entries(entries):
    catalog.validate_registry(entries)
    for entry in entries:
        for key in ('manifest_url', 'artwork', 'attract'):
            if key in entry:
                feed_url(entry[key])
        for url in entry.get('screenshots', []):
            feed_url(url)
    return entries



# ---- the web process, started afresh ----
# Keeps the handheld's one WebKit web process from carrying a whole session's garbage.
#
# Every game launched leaves the web process a few MB bigger (measured on the RG34XXSP: ~5 MB a launch, 229 -> 364 MB
# over 27 launches), and WebKit cannot hand a fragmented heap back. On a 1 GB unit with no swap a long session ends
# in freezes. Cog runs with --webprocess-failure=restart: if the web process goes away, Cog starts a fresh one and
# loads the page again. So once a child has left a game for the hub and the process has grown past LIMIT, the server
# ends it; the hub comes back with the memory returned (296 -> 213 MB, 138 MB more available, on the RG34XXSP).
#
# Starting a web process takes seconds and its first picture is plain white. On the RG34XXSP nobody sees that: the hub
# is told a fresh start is due, asks for it (/api/web-refresh) once the shelf is up and no button has been pressed for
# QUIET_MS, and Cog keeps the shelf's picture up until the new page has painted (rocknix/patches/cog-0.18.4-wl-hold.patch).
# A child who starts another game first just plays it, and the next return asks again. Past URGENT there is no waiting
# for quiet. The RG353V's Cog can't keep a picture up, so there the process still ends as the game is left.
#
# A web process that dies on its own (a game crashed it) used to end the session and come back on the hub. With
# restart, Cog would load the crashed game again; check_game() sends that reload to the hub instead.

WEB_LIMIT = 280 * 1024 * 1024
WEB_URGENT = 360 * 1024 * 1024
WEB_QUIET_MS = 2000
WEB_NAME = 'WPEWebProcess'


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
            if (entry / 'comm').read_text().strip() != WEB_NAME:
                continue
            rss = next((int(line.split()[1]) * 1024 for line in (entry / 'status').read_text().splitlines() if line.startswith('VmRSS:')), 0)
        except (OSError, ValueError, IndexError):
            continue
        if best is None or rss > best[1]:
            best = (int(entry.name), rss)
    return best


class FreshWebProcess:
    def __init__(self, proc=Path('/proc'), limit=WEB_LIMIT, kill=os.kill, later=None):
        self.proc, self.limit, self.kill = proc, limit, kill
        self.later = later or (lambda seconds, fn: threading.Timer(seconds, fn).start())
        self.seen = None      # the web process pid last seen serving a page
        self.ended = set()    # pids this ended on purpose
        self.pending = False  # one reset at a time
        self.due = None       # the grown pid the hub may ask to have ended
        self.lock = threading.Lock()

    def _current(self):
        found = web_process(self.proc)
        return found[0] if found else None

    def offer(self):
        """The hub is being served right after a game. How long it must be quiet before asking for refresh(), or None."""
        found = web_process(self.proc)
        with self.lock:
            self.seen = found[0] if found else self.seen
            grown = found and not self.pending and found[1] > self.limit
            self.due = found[0] if grown else None
            return (0 if found[1] > WEB_URGENT else WEB_QUIET_MS) if grown else None

    def refresh(self):
        """The hub asks, with its picture up and nobody pressing: end the process it was offered for, once."""
        with self.lock:
            due, self.due = self.due, None
        return due is not None and due == self._current() and self.left_game()

    def left_game(self):
        """End a grown web process once the answer to its page is on its way."""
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
                if (self.proc / str(pid) / 'comm').read_text().strip() == WEB_NAME:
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

class SystemEvents:
    """Sleep and wake for game pages. Pages long-poll this; the host helper feeds it."""
    LISTENING_SECONDS = 35

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.condition = threading.Condition()
        self.seq = 0
        self.events = []
        self.polled_at = None

    def add(self, seq, events):
        with self.condition:
            self.seq = max(self.seq, seq)
            self.events = (self.events + events)[-16:]
            self.condition.notify_all()

    def listening(self):
        with self.condition:
            return self.polled_at is not None and self.clock() - self.polled_at < self.LISTENING_SECONDS

    def wait(self, after, timeout):
        deadline = self.clock() + timeout
        with self.condition:
            self.polled_at = self.clock()
            if after >= 0:
                while self.seq <= after and self.clock() < deadline:
                    self.condition.wait(min(1, max(0, deadline - self.clock())))
            self.polled_at = self.clock()
            return {'seq': self.seq, 'events': [e for e in self.events if e['seq'] > after] if after >= 0 else []}


class State:
    def __init__(self, app, data, network_adapter=None, *, model_path="/proc/device-tree/model"):
        self.device_profile = host_profile(model_path)
        self.app, self.data = Path(app), Path(data)
        self.data.mkdir(parents=True, exist_ok=True)
        self.diagnostics = Diagnostics(self.data, self.device_profile, app_version(self))
        self.games = self.data / 'games'
        self.token = secrets.token_hex(32)
        self.adult_token = secrets.token_hex(32)
        self.diagnostic_token = None
        self.network = network_adapter
        self.updater = None
        self.lock = threading.RLock()
        self.active_game = None
        self.fresh = FreshWebProcess()
        self.busy = False
        self.unpacking = False
        self.network_busy = False
        self.pending = {}
        self.status = {}
        self.system_events = SystemEvents()
        self.link = link.Link()
        self.developer = False
        self.fetched_feeds = {}
        self.media_lock = threading.Lock()
        self.media_downloads = {}
        self.media_reserved = 0
        self.media_temporaries = set()
        self._file_cache = {}
        self._hub_template_cache = None
        loader = getattr(yaml, 'CSafeLoader', yaml.SafeLoader)
        self.catalog = catalog.validate_registry(yaml.load(
            (self.app / 'hosting/catalog.yaml').read_text(), Loader=loader))
        try:
            self.catalog = catalog.validate_registry(json.loads((self.data / 'catalog.json').read_text()))
        except (OSError, ValueError, TypeError):
            pass

    def read_cached(self, path):
        path = Path(path)
        st = path.stat()
        key = str(path)
        sig = (st.st_mtime_ns, st.st_size)
        entry = self._file_cache.get(key)
        if entry is not None and entry[0] == sig:
            return entry[1]
        data = path.read_bytes()
        self._file_cache[key] = (sig, data)
        return data

    def preferences_bundle(self):
        session = self.diagnostics.session
        probe = b''
        if session:
            probe = (('window.CubbyDiagnosticSession=' + json.dumps(session) + ';\n').encode()
                     + self.read_cached(self.app / 'rocknix/adult/diagnostic-probe.js') + b'\n')
        return probe + (('window.CubbyDeviceProfile=' + json.dumps(self.device_profile) + ';\n').encode()
                + self.read_cached(self.app / 'rocknix/gamepad.js') + b'\n'
                + self.read_cached(self.app / 'runtime/core/preferences.js'))

    @staticmethod
    def _escape_inline_script(raw):
        return re.sub(rb'</(script)', rb'<\\/\1', raw, flags=re.IGNORECASE)

    @staticmethod
    def _escape_inline_style(raw):
        return re.sub(rb'</(style)', rb'<\\/\1', raw, flags=re.IGNORECASE)

    def hub_html(self, token, bootstrap_json):
        content = self.read_cached(self.app / 'runtime/index.html')

        def inline_css(match):
            href = match.group(1).decode()
            target = self.app / href.lstrip('/')
            if not target.is_file():
                return match.group(0)
            return b'<style data-href="' + match.group(1) + b'">' + self._escape_inline_style(self.read_cached(target)) + b'</style>'

        def inline_js(match):
            src = match.group(1).decode()
            if src == '/runtime/core/preferences.js':
                try:
                    raw = self.preferences_bundle()
                except OSError:
                    return match.group(0)
            else:
                target = self.app / src.lstrip('/')
                if not target.is_file():
                    return match.group(0)
                raw = self.read_cached(target)
            return b'<script data-src="' + match.group(1) + b'">' + self._escape_inline_script(raw) + b'</script>'

        content = re.sub(rb'<link rel="stylesheet" href="(/runtime/core/[^"]+)">', inline_css, content)
        content = re.sub(rb'<script src="(/runtime/core/[^"]+)"></script>', inline_js, content)
        bridge_path = self.app / 'rocknix/bridge.js'
        if bridge_path.is_file():
            bridge_tag = (b'<script data-src="/rocknix/bridge.js">'
                          + self._escape_inline_script(self.read_cached(bridge_path))
                          + b'</script>')
        else:
            bridge_tag = b'<script src="/rocknix/bridge.js"></script>'
        ready_path = self.app / 'rocknix/adult/ready.js'
        if ready_path.is_file():
            ready_tag = (b'<script data-src="/adult/ready.js" data-token="' + token.encode() + b'">'
                         + self._escape_inline_script(self.read_cached(ready_path))
                         + b'</script>')
        else:
            ready_tag = ('<script src="/adult/ready.js" data-token="' + token + '"></script>').encode()
        safe_token = json.dumps(token).replace('<', '\\u003c')
        boot_tag = ('<script>window.CubbyDeviceToken=' + safe_token
                    + ';window.CubbyBootstrap=' + bootstrap_json + ';</script>').encode()
        return content.replace(b'</head>', boot_tag + bridge_tag + ready_tag + b'</head>', 1)

    def warm_core_scripts(self):
        """Cache small host-injected game scripts in memory after Hub first paint."""
        for name in ('handheld-embed.js', 'host-osd.js', 'game-shell.js', 'link.js',
                     'profiles.js', 'input.js', 'audio-cache.js', 'controls.js',
                     'platform.js', 'sdk.js'):
            try:
                target = self.app / 'runtime/core' / name
                if target.is_file():
                    self.read_cached(target)
            except OSError:
                pass

    def warm_game(self, game_id, budget=16 * 1024 * 1024):
        """Advise Linux asynchronously to page in the launching game's assets."""
        if not hasattr(os, 'posix_fadvise') or not hasattr(os, 'POSIX_FADV_WILLNEED'):
            return
        try:
            release = (self.games / game_id / 'current').resolve(strict=True)
        except OSError:
            return
        total = 0
        exts = {'.js', '.css', '.json', '.html', '.png', '.jpg', '.jpeg', '.webp', '.ogg', '.mp3', '.wav'}
        try:
            for asset in sorted(release.rglob('*')):
                if self.active_game != game_id or total >= budget:
                    return
                if asset.name == 'manifest.json' or asset.suffix.lower() not in exts or not asset.is_file():
                    continue
                try:
                    fd = os.open(asset, os.O_RDONLY)
                    try:
                        size = os.fstat(fd).st_size
                        if 0 < size <= 4 * 1024 * 1024:
                            os.posix_fadvise(fd, 0, size, os.POSIX_FADV_WILLNEED)
                            total += size
                    finally:
                        os.close(fd)
                except OSError:
                    pass
        except OSError:
            pass

    def warm_installed_games(self):
        """Advise Linux asynchronously to page in installed game entrypoints and scripts."""
        if self.active_game is not None or not hasattr(os, 'posix_fadvise') or not hasattr(os, 'POSIX_FADV_WILLNEED'):
            return
        try:
            for game in sorted(self.games.glob('*/current')):
                if self.active_game is not None:
                    return
                try:
                    release = game.resolve(strict=True)
                except OSError:
                    continue
                for asset in release.rglob('*'):
                    if self.active_game is not None:
                        return
                    if asset.suffix.lower() in {'.html', '.js', '.css', '.png', '.jpg', '.jpeg'} and asset.is_file():
                        try:
                            with asset.open('rb') as stream:
                                size = os.fstat(stream.fileno()).st_size
                                if 0 < size <= 4 * 1024 * 1024:
                                    os.posix_fadvise(stream.fileno(), 0, size, os.POSIX_FADV_WILLNEED)
                        except OSError:
                            pass
        except OSError:
            pass

    def media_offers(self):
        # Only server-validated built-in/cached feeds may authorize downloads.
        with self.lock:
            return list(self.catalog) + [offer for entries in self.fetched_feeds.values() for offer in entries]

    def library(self):
        games = []
        offers = self.media_offers()
        for game, manifest in packages.library_entries(self.games):
            try:
                media = {}
                for offer in offers:
                    if offer['id'] != game['game']:
                        continue
                    for name, item in offer.get('media', {}).items():
                        source = manifest.get('attract' if name == 'attract' else 'artwork')
                        if source and manifest['files'].get(source) == item['source_sha256']:
                            media.setdefault(name, dict(item, url='/media/' + item['sha256']))
                if media:
                    game['media'] = media
            except (OSError, ValueError, TypeError, KeyError):
                pass  # Original installed assets always remain usable.
            games.append(game)
        return games

    def media_descriptor(self, digest):
        if not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('Invalid media identity')
        for offer in self.media_offers():
            for name, item in offer.get('media', {}).items():
                if item['sha256'] == digest:
                    return name, item
        raise ValueError('Media not offered')

    def media_file(self, digest):
        name, item = self.media_descriptor(digest)
        folder = self.data / 'media'
        catalog.file_manifest.no_symlinks(Path(self.data.anchor), self.data)
        catalog.file_manifest.no_symlinks(self.data, folder)
        folder.mkdir(exist_ok=True)
        target = folder / digest
        if target.is_symlink():
            raise ValueError('Invalid media cache entry')
        def verified(path):
            return (not path.is_symlink() and path.is_file() and path.stat().st_size == item['size']
                    and hashlib.sha256(path.read_bytes()).hexdigest() == digest)
        if verified(target):
            return target
        # Deduplicate in-flight requests by digest, not one global network lock:
        # an offline miss must never hold up cached artwork or other requests.
        with self.media_lock:
            if digest not in self.media_downloads:
                if len(self.media_downloads) >= 64:
                    raise ValueError('Media cache busy')
                self.media_downloads[digest] = [threading.Lock(), 0]
            job = self.media_downloads[digest]
            job[1] += 1
        job[0].acquire()
        try:
            if verified(target):
                return target
            target.unlink(missing_ok=True)
            with self.media_lock:
                # Reserve before IO so concurrent downloads share one64MiB
                # budget, including temporary bytes. Only derivatives evict.
                # Exact mkstemp names left by an interrupted prior process are
                # disposable cache bytes too. Never scavenge unknown names or
                # active downloads (their full size is already reserved).
                files = sorted((path for path in folder.iterdir()
                                if re.fullmatch(r'[0-9a-f]{64}(?:-[a-z0-9_]{8}\.tmp)?', path.name)
                                and path not in self.media_temporaries and path.is_file() and not path.is_symlink()),
                               key=lambda p: p.stat().st_mtime)
                total = sum(path.stat().st_size for path in files)
                for old in files:
                    if total + self.media_reserved + item['size'] <= 64 * 1024 * 1024:
                        break
                    total -= old.stat().st_size
                    old.unlink()
                if total + self.media_reserved + item['size'] > 64 * 1024 * 1024:
                    raise ValueError('Media cache busy')
                self.media_reserved += item['size']
            temporary = None
            try:
                with self.media_lock:
                    descriptor, filename = tempfile.mkstemp(prefix=digest + '-', suffix='.tmp', dir=folder)
                    os.close(descriptor)
                    temporary = Path(filename)
                    self.media_temporaries.add(temporary)
                catalog.download(item['url'], temporary, catalog.MEDIA_LIMITS[name],
                                 expected_size=item['size'], digest=digest, allow_redirects=False, timeout=3)
                if not verified(temporary):
                    raise ValueError('Media integrity mismatch')
                with self.media_lock:
                    temporary.replace(target)
            finally:
                with self.media_lock:
                    if temporary:
                        temporary.unlink(missing_ok=True)
                        self.media_temporaries.discard(temporary)
                    self.media_reserved -= item['size']
            return target
        finally:
            job[0].release()
            with self.media_lock:
                job[1] -= 1
                if not job[1]:
                    del self.media_downloads[digest]

    @property
    def onboarding_required(self):
        if self.network is None:
            return False
        try:
            return json.loads((self.data / 'network-onboarded.json').read_text()) != {'schema': 1, 'complete': True}
        except (OSError, ValueError):
            return True

    def read_feed_state(self):
        file = self.data / 'game-feeds.json'
        try:
            if file.stat().st_size > 20 * 1024 * 1024:
                raise ValueError('Feed state too large')
            value = json.loads(file.read_bytes())
        except FileNotFoundError:
            return None
        cache = value.get('cache', {}) if isinstance(value, dict) else {}
        for url, entries in (cache.items() if isinstance(cache, dict) else []):
            try:
                feed_url(url)
                self.fetched_feeds[url] = feed_entries(entries)
            except (ValueError, TypeError):
                pass
        return value

    def write_feed_state(self, value):
        encoded = json.dumps(value).encode()
        if len(encoded) > 20 * 1024 * 1024:
            raise ValueError('Feed state too large')
        temporary = self.data / 'game-feeds.tmp'
        with self.lock:
            temporary.write_bytes(encoded)
            temporary.replace(self.data / 'game-feeds.json')

    def write_device_name(self, value):
        """What a grown-up calls this Cubby (set from a paired phone). Kept with the
        customer's own state: a handoff clears it with the players it names."""
        name = device_name(value)
        path = self.data / 'device-name.json'
        with self.lock:
            if name:
                temporary = self.data / 'device-name.tmp'
                temporary.write_text(json.dumps({'name': name}))
                temporary.replace(path)
            else:
                path.unlink(missing_ok=True)
        return name

    def device_label(self):
        """Name and serial, for a grown-up telling two units apart. Either may be missing."""
        parts = []
        try:
            parts.append(device_name(json.loads((self.data / 'device-name.json').read_text())['name']))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        parts.append(self.device_serial())
        return ' · '.join(part for part in parts if part)

    def device_serial(self):
        try:
            serial = json.loads((self.data / 'device-identity.json').read_text())['serial']
            if isinstance(serial, str) and re.fullmatch(r'CB-[0-9A-F]{12}', serial):
                return serial
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def fetch_feed(self, url):
        feed_url(url)
        entries = feed_entries(catalog.load(url))
        with self.lock:
            self.fetched_feeds[url] = entries
        return entries

    def selected_offer(self, key, offer):
        # key is what the hub calls this install; the offer is for the game it names.
        game_id = packages.game_of(key)
        if not isinstance(offer, dict) or offer.get('id') != game_id or offer.get('_key', key) != key:
            raise ValueError('Invalid selected offer')
        feed_entries([offer])
        source = offer.get('_source')
        if not isinstance(source, dict):
            raise ValueError('Missing game source')
        url = feed_url(source.get('feed_url'))
        manifest = feed_url(source.get('manifest_url'))
        if manifest != offer['manifest_url'] or not any(
                entry['id'] == game_id and entry.get('manifest_url') == manifest
                for entry in self.fetched_feeds.get(url, [])):
            raise ValueError('Game source not offered')
        return offer.copy()

    def install(self, entry, key=None, background=False):
        """Download and verify now; switch versions only outside gameplay."""
        game_id = entry['id'] if key is None else key
        if not background:
            self.diagnostics.record('install-start')
        try:
            with self.lock:
                self.status[game_id] = {'phase': 'downloading'}

            def offered(version):
                with self.lock:
                    self.status[game_id] = {'phase': 'downloading', 'version': version}

            manifest = catalog.stage_entry(entry, self.games, developer=self.developer, key=game_id, on_version=offered)
            if manifest is None:
                self.install_legacy(entry, game_id)
                return
            with self.lock:
                self.pending[game_id] = manifest['version']
                self.status[game_id] = {'phase': 'pending', 'version': manifest['version']}
                self.activate_pending()
        except Exception:
            self.diagnostics.record('install-failed')
            # Details belong to adult logs, never the wordless child UI.
            import traceback
            traceback.print_exc()
            with self.lock:
                # Which version could not be had stays known, for a paired phone to show.
                self.status[game_id] = {**self.status.get(game_id, {}), 'phase': 'error'}
        finally:
            with self.lock:
                self.busy = False
                if not background and self.status.get(game_id, {}).get('phase') != 'error':
                    self.diagnostics.record('install-finished')

    def install_legacy(self, entry, key=None):
        """A ZIP release unpacks straight into place, so no game may run meanwhile."""
        with self.lock:
            if self.active_game:
                raise ValueError('Game running; the next check retries')
            self.unpacking = True
        try:
            result = catalog.install_entry(entry, self.games, developer=self.developer, key=key)
        finally:
            with self.lock:
                self.unpacking = False
        with self.lock:
            self.status[entry['id'] if key is None else key] = {'phase': 'installed', 'version': result['version']}

    def activate_pending(self):
        """Caller holds the lock. Launching takes it too, so a game can't start mid-switch."""
        if self.active_game:
            return
        for game_id, version in self.pending.items():
            try:
                catalog.activate_release(self.games, game_id, version)
                self.status[game_id] = {'phase': 'installed', 'version': version}
            except OSError:
                # The hub still has to open. The stage is kept, so the next check retries.
                import traceback
                traceback.print_exc()
                self.status[game_id] = {'phase': 'error'}
        self.pending.clear()


class Handler(assets.Handler):
    @property
    def state(self):
        return self.server.state

    @property
    def origin(self):
        return 'http://127.0.0.1:' + str(self.server.server_address[1])

    def valid_host(self):
        return self.headers.get('Host') == self.origin.removeprefix('http://')

    def _offline(self):
        if self.state.developer:
            return False
        try:
            return network.local_addresses_only(proc_fallback=True)
        except TypeError:
            return network.local_addresses_only()

    def json_response(self, value, status=200):
        content = json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(content)))
        if self.path == '/api/diagnostics':
            self.send_header('Cache-Control', 'no-store')
        if status >= 400:
            self.send_header('Connection', 'close')
        self.end_headers()
        self.wfile.write(content)

    def translate_path(self, path):
        raw = urlsplit(path).path
        path = unquote(raw)
        if path.startswith('/media/'):
            resolved = getattr(self, '_media_paths', {})
            if path in resolved:
                return resolved[path]
            try:
                result = str(self.state.media_file(path.removeprefix('/media/')))
            except (OSError, ValueError, KeyError):
                result = str(self.state.app / '.missing-runtime-asset')
            resolved[path] = result
            self._media_paths = resolved
            return result
        if path in {'/adult/network.js', '/adult/network.css', '/adult/updates.js', '/adult/ready.js',
                    '/adult/headphones.js', '/adult/headphones.css',
                    '/adult/diagnostic-words.js', '/adult/diagnostic-link.js',
                    '/adult/diagnostics.js', '/adult/diagnostics.css'}:
            return str(self.state.app / 'rocknix/adult' / path.rsplit('/', 1)[1])
        if path.startswith('/games/'):
            target, _ = self.game_asset(self.state.games, raw)
            return str(target or self.state.app / '.missing-runtime-asset')
        if path in {'/rocknix/bridge.js', '/rocknix/gamepad.js'}:
            return str(self.state.app / path.lstrip('/'))
        # Reuse the VM server's explicit shared-core allowlist, never expose
        # arbitrary app files or Python implementation source.
        result = Path(super().translate_path(raw))
        try:
            relative = result.relative_to(assets.ROOT)
        except ValueError:
            relative = Path('.missing-runtime-asset')
        return str(self.state.app / relative)

    def guess_type(self, path):
        if urlsplit(self.path).path.startswith('/media/'):
            try:
                name, item = self.state.media_descriptor(urlsplit(self.path).path.removeprefix('/media/'))
                return super().guess_type(urlsplit(item['url']).path) or ('video/mp4' if name == 'attract' else 'image/jpeg')
            except ValueError:
                pass
        return super().guess_type(path)

    def ready_script(self, token):
        return ('<script src="/adult/ready.js" data-token="' + token + '"></script>').encode()

    def send_head(self):
        # The shared range helper and stdlib file server both translate a
        # non-range path. Resolve/download only once per HTTP request, including
        # failures; reset for the next keep-alive request.
        self._media_paths = {}
        raw = urlsplit(self.path).path
        path = unquote(raw)
        if path == '/runtime/core/preferences.js':
            # Both the hub and delivered game pages load this host module. Keep
            # the profile ahead of module initialization without modifying any
            # immutable game bytes or changing ordinary browser-host defaults.
            content = self.state.preferences_bundle()
            self.range_length = None
            self.send_response(200)
            self.send_header('Content-Type', 'text/javascript; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            return io.BytesIO(content)
        if path.startswith('/runtime/core/') and path.endswith(('.js', '.css')):
            target = Path(self.translate_path(raw))
            if target.is_file():
                content = self.state.read_cached(target)
                self.range_length = None
                self.send_response(200)
                ctype = 'text/css; charset=utf-8' if path.endswith('.css') else 'text/javascript; charset=utf-8'
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(len(content)))
                self.end_headers()
                return io.BytesIO(content)
        if path in {'/adult/network', '/adult/updates', '/adult/headphones', '/adult/diagnostics'}:
            support = path == '/adult/diagnostics'
            if support and self.headers.get('Sec-Fetch-Dest', 'document') != 'document':
                self.send_error(403)
                return None
            page_token = secrets.token_hex(32) if support else self.state.adult_token
            if self.command == 'GET':
                self.state.diagnostic_token = page_token if support else None
                self.state.diagnostics.page('adult')
            content = (self.state.app / ('rocknix' + path + '.html')).read_bytes().replace(
                b'__ADULT_SESSION__', page_token.encode()).replace(
                    b'__DEVICE__', html.escape(self.state.device_label()).encode()).replace(
                    b'<head>', b'<head><script src="/rocknix/gamepad.js"></script>', 1).replace(
                    b'</head>', self.ready_script(self.state.adult_token)+b'</head>')
            self.range_length = None
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Frame-Options', 'DENY')
            # Pictures and type may be written into the stylesheet itself; nothing else may.
            policy = "default-src 'self'; img-src 'self' data:; font-src 'self' data:; frame-ancestors 'none'; object-src 'none'"
            if support:
                policy += "; connect-src 'self' https://bouncebyte.dev"
                self.send_header('Referrer-Policy', 'same-origin')
            self.send_header('Content-Security-Policy', policy)
            self.end_headers()
            return io.BytesIO(content)
        if self.state.onboarding_required and (path in {'/', '/play', '/play/', '/runtime/index.html'}
                                               or path.startswith('/games/')):
            self.send_response(303)
            self.send_header('Location', '/adult/network')
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Length', '0')
            self.end_headers()
            return None
        if path in {'/', '/play', '/play/', '/runtime/index.html'}:
            with self.state.lock:
                if self.command == 'GET':
                    self.state.diagnostic_token = None
                    self.state.diagnostics.page('hub')
                    self.state.diagnostics.record('hub')
                    left = self.state.active_game is not None
                    self.state.active_game = None
                    self.state.activate_pending()
                else:
                    left = False
                boot_payload = {'catalog': self.state.catalog, 'status': self.state.status}
                try:
                    boot_payload['feeds'] = self.state.read_feed_state()
                except (OSError, ValueError, TypeError):
                    pass
                boot_payload['library'] = self.state.library()
                bootstrap = json.dumps(boot_payload, separators=(',', ':')).replace('<', '\\u003c')
            if left:
                if self.state.device_profile == 'rg34xxsp':
                    quiet = self.state.fresh.offer()
                    if quiet is not None:
                        bootstrap = bootstrap[:-1] + ',"webRefresh":' + str(quiet) + '}'
                elif self.state.fresh.left_game():
                    self.state.diagnostics.record('web-refresh')
            content = self.state.hub_html(self.state.token, bootstrap)
            self.range_length = None
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(content)))
            self.end_headers()
            return io.BytesIO(content)
        if self.command == 'GET' and path.startswith('/games/'):
            with self.state.lock:
                _, launch = self.game_asset(self.state.games, raw)
                if launch and not self.state.fresh.check_game():
                    self.state.diagnostics.record('web-crash')
                    # The web process died under this game and Cog is loading it again: back to the hub, as a crash always was.
                    self.send_response(303)
                    self.send_header('Location', '/')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return None
                if launch:
                    # A background download doesn't touch what's running: only unpacking
                    # a legacy ZIP and network changes hold a launch back.
                    if self.state.unpacking or self.state.network_busy:
                        self.send_error(409, 'Package operation in progress')
                        return None
                    self.state.diagnostic_token = None
                    self.state.active_game = launch
                    self.state.diagnostics.page('spell-castle' if launch == 'spell-castle' else 'game')
                    self.state.diagnostics.record('game')
                    if self.state.device_profile == 'rg34xxsp':
                        threading.Thread(target=self.state.warm_game, args=(launch,), daemon=True).start()
        return super().send_head()

    def do_HEAD(self):
        if not self.valid_host():
            self.send_error(403)
            return
        super().do_HEAD()

    def do_GET(self):
        if not self.valid_host():
            self.send_error(403)
            return
        path = urlsplit(self.path).path
        with self.state.lock:
            if path in {'/library', '/api/library'}:
                self.json_response(self.state.library())
                return
            if path in {'/catalog', '/api/catalog'}:
                self.json_response(self.state.catalog)
                return
            if path == '/api/status':
                self.json_response(self.state.status)
                return
        if path == '/api/battery':
            self.json_response(battery.read_battery())
            return
        if path == '/api/wifi':
            self.json_response(wifi.read_wifi())
            return
        if path == '/api/headphones/status':
            # Read the helper's cached audio route, not the saved preference.
            # Names, addresses and controls stay on the adult endpoint.
            connected = False
            if self.state.network:
                try:
                    snapshot = self.state.network.dispatch({'action': 'headphones', 'request': {'action': 'status'}})
                    active = snapshot['headphones']['active']
                    connected = isinstance(active, str) and bool(network.BSSID.fullmatch(active))
                except (network.NetworkError, KeyError, TypeError):
                    pass
            self.json_response({'connected': connected})
            return
        if path == '/api/version':
            self.json_response({'version': app_version(self.state)})
            return
        if path == '/api/update-attention':
            self.json_response({'attention': update_attention(self.state), **update_summary(self.state)})
            return
        if path == '/api/power-state':
            self.json_response({'busy': power_busy(self.state),
                                'active_game': self.state.active_game is not None})
            return
        if path == '/api/system-events':
            try:
                after = int(parse_qs(urlsplit(self.path).query).get('after', ['-1'])[0])
            except ValueError:
                after = -1
            self.json_response(self.state.system_events.wait(after, SYSTEM_EVENT_WAIT))
            return
        if path == '/api/link':
            serial = self.state.device_serial()
            self.json_response({'available': self.state.link.available, **({'serial': serial} if serial else {})})
            return
        if path == '/api/link/events':
            query = parse_qs(urlsplit(self.path).query)
            try:
                after = int(query.get('after', ['0'])[0])
            except ValueError:
                after = 0
            self.json_response(self.state.link.read(query.get('boot', [''])[0], after, SYSTEM_EVENT_WAIT))
            return
        if path == '/health':
            self.json_response({'ready': True, 'pid': os.getpid()})
            return
        # Skip assets.Handler.do_GET, whose library is the VM's global path.
        http.server.SimpleHTTPRequestHandler.do_GET(self)

    def diagnostic_request(self):
        recorder = self.state.diagnostics
        consent = self.path == '/api/diagnostics'
        token = self.state.diagnostic_token if consent else recorder.session
        ref = self.headers.get('Referer', '')
        hub = {self.origin + path for path in ('/', '/play', '/play/', '/runtime/index.html')}
        allowed = (ref == self.origin + '/adult/diagnostics' if consent else
                   ref in hub or ref.startswith(self.origin + '/games/'))
        if (not self.valid_host() or self.headers.get('Origin') != self.origin or not allowed
                or not token or self.headers.get('X-Cubby-Session') != token
                or self.headers.get('Content-Type') != 'application/json'):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 96:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if consent:
                if token != self.state.diagnostic_token:
                    raise ValueError
                if body == {'action': 'snapshot'}:
                    result = recorder.snapshot()
                    if result is None:
                        raise ValueError
                else:
                    if body in ({'action': 'enable'}, {'action': 'disable'}):
                        recorder.set_enabled(body['action'] == 'enable')
                    elif body != {'action': 'status'}:
                        raise ValueError
                    result = recorder.status()
            else:
                if not isinstance(body, dict) or set(body) != {'event'} or body['event'] not in PROBE:
                    raise ValueError
                with recorder.lock:
                    if token != recorder.session:
                        raise ValueError
                    recorder.record(body['event'])
                result = {}
        except (ValueError, TypeError, OSError):
            self.json_response({'error': 'unavailable'}, 400)
            return
        self.json_response(result)

    def do_POST(self):
        if self.path in {'/api/diagnostics', '/api/diagnostic-event'}:
            self.diagnostic_request()
            return
        if self.path == '/api/system-events/ack':
            self.system_event_ack()
            return
        if self.path.startswith('/api/link/'):
            self.link_request()
            return
        if self.path in {'/api/update', '/api/ui-ready'}:
            ready = self.path == '/api/ui-ready'
            expected_token = self.state.adult_token
            allowed = {self.origin+'/adult/updates'}
            if ready:
                allowed |= {self.origin+'/', self.origin+'/play', self.origin+'/play/',
                            self.origin+'/runtime/index.html', self.origin+'/adult/network',
                            self.origin+'/adult/headphones', self.origin+'/adult/diagnostics'}
                expected_token = (self.state.adult_token if self.headers.get('Referer','').startswith(self.origin+'/adult/') else self.state.token)
            if (not self.valid_host() or self.headers.get('Origin') != self.origin
                    or self.headers.get('Referer') not in allowed
                    or self.headers.get('X-Cubby-Session') != expected_token
                    or self.headers.get('Content-Type') != 'application/json'):
                self.send_error(403); return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 128: raise ValueError('Invalid request')
                body = json.loads(self.rfile.read(size))
                if ready:
                    if body != {}: raise ValueError('Invalid readiness')
                    mark_ui_ready()
                    trial = os.environ.get('CUBBY_UPDATE_TRIAL')
                    if trial and self.state.updater:
                        self.state.updater.dispatch({'action':'ready','token':trial})
                    if self.state.device_profile == 'rg34xxsp':
                        threading.Thread(target=self.state.warm_core_scripts, daemon=True).start()
                        warmer = threading.Timer(10.0, self.state.warm_installed_games)
                        warmer.daemon = True
                        warmer.start()
                    self.json_response({'accepted':True}); return
                if not isinstance(body,dict) or set(body)!={'action'} or body['action'] not in {'status','check','download','apply'}:
                    raise ValueError('Invalid action')
                if not self.state.updater:
                    self.json_response({'phase':'unconfigured','configured':False}); return
                with self.state.lock:
                    if body['action']=='apply':
                        if self.state.active_game or self.state.busy or self.state.network_busy:
                            self.json_response({'error':'busy'},409); return
                        self.state.busy=True
                        try: result=self.state.updater.dispatch(body)
                        except updates.Rejected:
                            self.state.busy=False; raise
                        # A dropped connection is ambiguous: the coordinator
                        # may still activate. Keep gameplay blocked until restart.
                    else: result=self.state.updater.dispatch(body)
                self.json_response(result)
            except (OSError,ValueError,TypeError):
                self.json_response({'error':'Update operation unavailable. Check update status before retrying.'},400)
            return
        if self.path in {'/api/network', '/api/headphones'}:
            headphones = self.path == '/api/headphones'
            page = '/adult/headphones' if headphones else '/adult/network'
            if (not self.valid_host() or self.headers.get('Origin') != self.origin
                    or self.headers.get('Referer') != self.origin + page
                    or self.headers.get('X-Cubby-Session') != self.state.adult_token
                    or self.headers.get('Content-Type') != 'application/json'):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 2048:
                    raise ValueError('Invalid size')
                request = json.loads(self.rfile.read(size))
                if not self.state.network:
                    raise network.NetworkError('unavailable')
                with self.state.lock:
                    if self.state.active_game or self.state.busy or self.state.network_busy:
                        self.json_response({'error': 'busy'}, 409)
                        return
                    self.state.network_busy = True
                try:
                    if headphones:
                        result = self.state.network.dispatch({'action': 'headphones', 'request': request})['headphones']
                    else:
                        if not isinstance(request, dict) or request.get('action') == 'headphones':
                            raise network.NetworkError('invalid_request')
                        result = self.state.network.dispatch(request)
                finally:
                    with self.state.lock:
                        self.state.network_busy = False
                # Reply only once free: the Wi-Fi page sends its next request immediately.
                self.json_response(result)
            except network.NetworkError as error:
                self.json_response({'error': str(error) if str(error) in network.ERRORS else 'unavailable'}, 400)
            except (ValueError, TypeError, OSError):
                self.json_response({'error': 'invalid_request'}, 400)
            return
        if (not self.valid_host() or self.headers.get('Origin') != self.origin
                or self.headers.get('Referer') not in {self.origin + '/', self.origin + '/play',
                                                       self.origin + '/play/',
                                                       self.origin + '/runtime/index.html'}
                or self.headers.get('X-Cubby-Session') != self.state.token
                or self.headers.get('Content-Type') != 'application/json'):
            self.send_error(403)
            return
        if self.path == '/api/power':
            self.request_power()
            return
        if self.path == '/api/web-refresh':
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 16 or json.loads(self.rfile.read(size)) != {}:
                    raise ValueError('Invalid request')
            except (ValueError, TypeError):
                self.json_response({'error': 'invalid request'}, 400)
                return
            with self.state.lock:
                installing = any(item.get('phase') in {'checking', 'downloading'} for item in self.state.status.values())
                if installing or self.state.active_game or self.state.busy or self.state.network_busy:
                    self.json_response({'error': 'busy'}, 409)
                    return
                started = self.state.fresh.refresh()
                if started:
                    self.state.diagnostics.record('web-refresh')
            self.json_response({'accepted': started})
            return
        if self.path == '/api/factory-reset':
            # From the hub's save page, behind the adult question and two confirmations there.
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 16 or json.loads(self.rfile.read(size)) != {}:
                    raise ValueError('Invalid request')
                with self.state.lock:
                    installing = any(item.get('phase') in {'checking', 'downloading'} for item in self.state.status.values())
                    if installing or self.state.active_game or self.state.busy or self.state.network_busy:
                        self.json_response({'error': 'busy'}, 409)
                        return
                if not self.state.network:
                    raise network.NetworkError('unavailable')
                self.state.network.dispatch({'action': 'factory-reset'})
                self.json_response({'accepted': True})
            except network.NetworkError:
                self.json_response({'error': 'unavailable'}, 503)
            except (ValueError, TypeError):
                self.json_response({'error': 'invalid request'}, 400)
            return
        if self.path == '/api/update-now':
            # From the hub, for a paired phone's grown-up: the whole of check, download and apply.
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 16 or json.loads(self.rfile.read(size)) != {}:
                    raise ValueError('Invalid request')
                self.json_response({'accepted': start_update(self.state)})
            except (ValueError, TypeError):
                self.json_response({'error': 'invalid request'}, 400)
            return
        if self.path == '/api/device-name':
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 < size <= 1024:
                    raise ValueError('Invalid name request size')
                body = json.loads(self.rfile.read(size))
                if not isinstance(body, dict) or set(body) != {'name'}:
                    raise ValueError('Invalid name request')
                self.json_response({'name': self.state.write_device_name(body['name'])})
            except (ValueError, TypeError, OSError):
                self.json_response({'error': 'invalid name'}, 400)
            return
        if self.path.startswith('/api/feeds/'):
            self.feed_operation()
            return
        if self.path not in {'/api/install', '/api/uninstall'}:
            self.send_error(404)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= (65536 if self.path == '/api/install' else 256):
                raise ValueError('Invalid request size')
            request = json.loads(self.rfile.read(size))
            if (not isinstance(request, dict) or 'id' not in request
                    or set(request) - ({'id', 'offer', 'update'} if self.path == '/api/install' else {'id'})
                    or ('update' in request and request['update'] is not True)):
                raise ValueError('Invalid game request')
            game_id = request['id']
            if not isinstance(game_id, str) or not packages.KEY.fullmatch(game_id):
                raise ValueError('Invalid ID')
            with self.state.lock:
                if self.state.onboarding_required:
                    self.json_response({'error': 'onboarding required'}, 409)
                    return
                if self.state.busy or self.state.active_game or self.state.network_busy:
                    self.json_response({'error': 'busy'}, 409)
                    return
                if self.path == '/api/install':
                    if request.get('update') and (
                            not any(game['id'] == game_id for game in packages.library(self.state.games))
                            or self._offline()):
                        self.json_response({'skipped': True})
                        return
                    entry = (self.state.selected_offer(game_id, request['offer']) if 'offer' in request else
                             next((item.copy() for item in self.state.catalog if item['id'] == game_id), None))
                    if not entry:
                        raise ValueError('Unknown publisher')
                    self.state.busy = True
                    self.state.status[game_id] = {'phase': 'checking'}
                    threading.Thread(target=self.state.install, args=(entry, game_id, bool(request.get('update'))), daemon=True).start()
                    self.json_response({'accepted': True}, 202)
                else:
                    self.state.diagnostics.record('remove-start')
                    try:
                        catalog.remove(game_id, self.state.games)
                    except (ValueError, OSError):
                        self.state.diagnostics.record('remove-failed')
                        raise
                    self.state.diagnostics.record('remove-finished')
                    self.state.status.pop(game_id, None)
                    self.json_response({'removed': True})
        except (ValueError, TypeError, OSError, KeyError):
            self.json_response({'error': 'invalid operation'}, 400)


    def feed_operation(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            limit = 20 * 1024 * 1024 if self.path == '/api/feeds/write' else 4096
            if not 0 < size <= limit:
                raise ValueError('Invalid feed request size')
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError('Invalid feed request')
            if self.path == '/api/feeds/read' and body == {}:
                self.json_response(self.state.read_feed_state())
            elif self.path == '/api/feeds/write':
                self.state.write_feed_state(body)
                self.json_response({'saved': True})
            elif self.path == '/api/feeds/fetch' and set(body) == {'url'}:
                if self._offline():
                    raise ValueError('Offline')
                with self.state.lock:
                    if self.state.active_game or self.state.busy or self.state.network_busy:
                        self.json_response({'error': 'busy'}, 409)
                        return
                self.json_response(self.state.fetch_feed(body['url']))
            else:
                raise ValueError('Unknown feed operation')
        except (ValueError, TypeError, OSError, KeyError):
            self.json_response({'error': 'invalid feed operation'}, 400)

    def link_request(self):
        """The page's link code asking the pipe to carry something (rocknix/link.py)."""
        if (not self.valid_host() or self.headers.get('Origin') != self.origin
                or self.headers.get('Content-Type') != 'application/json'):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 20000:   # one small sealed message and its room
                raise ValueError('Invalid size')
            self.json_response(self.state.link.request(self.path.removeprefix('/api/link/'), json.loads(self.rfile.read(size))))
        except (ValueError, TypeError, KeyError):
            self.json_response({'error': 'invalid request'}, 400)
        except link.Refused as error:
            self.json_response({'error': 'unavailable', 'status': error.status, 'retry': error.retry}, 503)
        except Exception:
            # Relay unreachable: the page tries again.
            self.json_response({'error': 'unavailable'}, 503)

    def system_event_ack(self):
        if not self.valid_host() or self.headers.get('Origin') != self.origin:
            self.send_error(403)
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 128:
                raise ValueError('Invalid size')
            seq = json.loads(self.rfile.read(size)).get('seq')
            if type(seq) is not int:
                raise ValueError('Invalid sequence')
            if self.state.network:
                self.state.network.dispatch({'action': 'system-ack', 'seq': seq})
            self.json_response({'accepted': True})
        except (ValueError, TypeError, AttributeError, OSError, network.NetworkError):
            self.json_response({'error': 'invalid request'}, 400)

    def request_power(self):
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= 64:
                raise ValueError('Invalid request size')
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict) or set(request) != {'mode'} or request['mode'] not in network.POWER_MODES:
                raise ValueError('Invalid power request')
            with self.state.lock:
                # Let installs and Wi-Fi changes finish writing. Not state.busy: a failed
                # update apply leaves it set until restart, which this request must allow.
                installing = any(item.get('phase') in {'checking', 'downloading'}
                                 for item in self.state.status.values())
                if installing or self.state.active_game or self.state.network_busy:
                    self.json_response({'error': 'busy'}, 409)
                    return
            if not self.state.network:
                raise network.NetworkError('unavailable')
            self.state.network.dispatch({'action': 'power', 'mode': request['mode']})
            self.json_response({'accepted': True})
        except network.NetworkError:
            self.json_response({'error': 'unavailable'}, 503)
        except (ValueError, TypeError):
            self.json_response({'error': 'invalid operation'}, 400)


class DaemonThreadingHTTPServer(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def make_server(state, port=8080, sock=None):
    if sock is None:
        instance = DaemonThreadingHTTPServer(('127.0.0.1', port), Handler)
    else:
        instance = DaemonThreadingHTTPServer(sock.getsockname(), Handler, bind_and_activate=False)
        instance.socket = sock
        instance.server_address = sock.getsockname()
    instance.state = state
    return instance


def mark_ui_ready():
    """Tell the host's boot screen a page has painted, so it can step aside."""
    try:
        (Path(os.environ.get('XDG_RUNTIME_DIR', '/run/host-runtime')) / 'cubby-ui-ready').touch()
    except OSError:
        pass


def device_name(value):
    """A short single line a person typed, or '' for no name."""
    if not isinstance(value, str):
        raise ValueError('Invalid device name')
    name = ' '.join(value.split())
    if len(name) > 40 or any(ord(char) < 32 or ord(char) == 127 for char in name):
        raise ValueError('Invalid device name')
    return name


def app_version(state):
    """The release's version stamp; None for a build that wasn't released."""
    try:
        return json.loads((state.app / 'runtime/version.json').read_text())['version']
    except (OSError, ValueError, KeyError, TypeError):
        return None


def update_attention(state):
    """Whether an adult has an update to act on. Never fails the hub."""
    if not state.updater:
        return False
    try:
        return state.updater.dispatch({'action': 'status'}).get('phase') in {'available', 'staged'}
    except (OSError, ValueError, TypeError):
        return False


def update_summary(state):
    """What is installed and what is on offer, for the hub to tell a paired phone. Never fails the hub."""
    try:
        said = state.updater.dispatch({'action': 'status'}) if state.updater else {}
    except (OSError, ValueError, TypeError):
        said = {}
    installed, version, phase = said.get('installed'), said.get('version'), said.get('phase')
    return {'installed': installed if isinstance(installed, str) else None,
            'available': version if isinstance(version, str) and phase in {'available', 'downloading', 'staged'} and version != installed else None,
            'phase': phase if isinstance(phase, str) else None, 'updating': bool(getattr(state, 'update_running', False))}


def start_update(state, sleep=time.sleep, thread=threading.Thread):
    """Check, download and apply in turn, as the updates page does with three presses. One at a time.
    Nothing is applied under a game, an install or a Wi-Fi change: it waits a while for the Cubby
    to be free and gives up quietly if it never is. The updater keeps every one of its own rules."""
    with state.lock:
        if not state.updater or getattr(state, 'update_running', False):
            return False
        state.update_running = True

    def phase():
        return state.updater.dispatch({'action': 'status'}).get('phase')

    def work():
        try:
            if phase() in {'idle', 'error', None}:
                state.updater.dispatch({'action': 'check'})
            for _ in range(60):
                if phase() != 'checking': break
                sleep(2)
            if phase() == 'available':
                state.updater.dispatch({'action': 'download'})
            for _ in range(450):
                if phase() != 'downloading': break
                sleep(2)
            for _ in range(150):
                if phase() != 'staged': return
                with state.lock:
                    installing = any(item.get('phase') in {'checking', 'downloading'} for item in state.status.values())
                    free = not (installing or state.active_game or state.busy or state.network_busy)
                    if free: state.busy = True
                if free:
                    try: state.updater.dispatch({'action': 'apply'})
                    except Exception:
                        with state.lock: state.busy = False
                        raise
                    return
                sleep(4)
        except Exception as error:  # the updates page still shows where things stand
            print('Cubby update from a phone stopped:', type(error).__name__, file=sys.stderr)
        finally:
            with state.lock: state.update_running = False
    thread(target=work, daemon=True).start()
    return True


def check_for_update(state):
    """Ask the updater to look at the feed; True once it has been consulted.

    Only from idle or a past failure: checking again would demote a staged
    update and overwrite the record of a rollback. Offline stays silent, so a
    handheld away from Wi-Fi doesn't report an update failure to the adult.
    """
    try:
        if state.network_busy or not state.network or not state.updater:
            return False
        if not state.network.dispatch({'action': 'status'}).get('internet'):
            return False
        if state.updater.dispatch({'action': 'status'}).get('phase') in {'idle', 'error'}:
            state.updater.dispatch({'action': 'check'})
        return True
    except (OSError, ValueError, TypeError, network.NetworkError):
        return False


def power_busy(state):
    """Work the idle timer must not interrupt. Button sleep is the person's own call."""
    if state.busy or state.network_busy:
        return True
    if not state.updater:
        return False
    try:
        return state.updater.dispatch({'action': 'status'}).get('phase') in {'checking', 'downloading', 'trial'}
    except (OSError, ValueError, TypeError):
        return False    # A failed update reports as an error, and that's not work in progress.


def relay_system_events(state, wait=time.sleep, keep_going=lambda: True):
    """Carry sleep and wake from the host helper to game pages, acking at once when none listens."""
    seq = -1
    while keep_going():
        try:
            reply = state.network.dispatch({'action': 'system-wait', 'after': seq, 'timeout': 20})
            seq = reply['seq']
            state.system_events.add(seq, reply['events'])
            if reply['events'] and not state.system_events.listening():
                state.network.dispatch({'action': 'system-ack', 'seq': seq})
        except (network.NetworkError, KeyError, TypeError):
            wait(5)


def watch_for_updates(state, wait=time.sleep):
    wait(UPDATE_FIRST_CHECK_SECONDS)
    while True:
        wait(UPDATE_CHECK_SECONDS if check_for_update(state) else UPDATE_RETRY_SECONDS)


def main():
    # The native helper binds only after factory reset. Imports can run earlier,
    # but even reading cached state must wait for the wrapper's liveness check.
    if os.environ.get('CUBBY_IMPORT_GATE') == '1':
        deadline = time.monotonic() + 5
        helper = Path(network.SOCKET)
        ready = helper.with_name('ready')
        while not (ready.is_file() and helper.is_socket()):
            if time.monotonic() >= deadline:
                sys.exit('Network helper readiness timed out')
            time.sleep(.05)
        if sys.argv[1:] == ['--wait-for-wayland']:
            # Only the SP auto-display path starts without a socket. Check after
            # reset, leaving display selection and export to the session.
            runtime = Path(os.environ['XDG_RUNTIME_DIR'])
            deadline = time.monotonic() + 30
            while not any(path.is_socket() for path in runtime.glob('wayland-*')):
                if time.monotonic() >= deadline:
                    sys.exit('Wayland readiness timed out after 30 seconds')
                time.sleep(.02)
            if not (ready.is_file() and helper.is_socket()):
                sys.exit('Network helper no longer ready')
    prebound = None
    if getattr(make_server, '__module__', '') == __name__:
        try:
            prebound = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            prebound.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            prebound.bind(('127.0.0.1', 8080))
            prebound.listen(32)
        except OSError:
            if prebound is not None:
                prebound.close()
                prebound = None
            try:
                (Path(os.environ.get('XDG_RUNTIME_DIR', '/run/host-runtime')) / 'cubby-http-bound-failed').touch()
            except OSError:
                pass
    try:
        state = State(Path(__file__).resolve().parents[1],
                      Path(os.environ.get('CUBBY_STATE', '/var/lib/handheld')),
                      network_adapter=network.HostClient())
        if (state.device_profile == 'rg34xxsp' and state.app == Path('/opt/cubby')
                and state.data == Path('/var/lib/handheld')
                and os.environ.get('XDG_CACHE_HOME') == '/var/lib/handheld/cache'
                and os.environ.get('CUBBY_IMPORT_GATE') == '1'
                and 'CUBBY_ENTRY_PROBE' not in os.environ
                and not any(os.environ.get(key) for key in
                            ('CUBBY_TRIAL_ACTIVE', 'CUBBY_UPDATE_TRIAL', 'CUBBY_NETWORK_SIMULATION'))):
            try:
                from runtime.native.rg353v.sp_media import seed
                seed(state.data)
            except Exception:
                pass  # Optional, including on releases without the bundled index.
        state.updater = updates.HostClient()
        if os.environ.get('CUBBY_NETWORK_SIMULATION') == '1':
            state.network = network.Onboarding(network.Simulation(), state.data)
        threading.Thread(target=watch_for_updates, args=(state,), daemon=True).start()
        threading.Thread(target=relay_system_events, args=(state,), daemon=True).start()
        httpd = make_server(state, sock=prebound) if prebound is not None else make_server(state)
        prebound = None
    finally:
        if prebound is not None:
            prebound.close()
    httpd.serve_forever()


if __name__ == '__main__':
    main()
