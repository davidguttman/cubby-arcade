"""Route Cog on the ROCKNIX host, outside the browser chroot. Stdlib only."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import tempfile


class AudioError(OSError):
    pass


class _Sleeping(Exception):
    pass


# power.py owns mute and resume. Fake suspend keeps the CPU (and us) running.
SLEEP_MARKERS = ('/run/cubby-power-dark', '/var/run/power-fake-suspend-active.flag',
                 '/var/run/lid-closed.flag')
ADDRESS = re.compile(r'(?:[0-9A-F]{2}:){5}[0-9A-F]{2}')
INITIAL_VOLUME = 25


def _run(*args):
    if any(Path(marker).exists() for marker in SLEEP_MARKERS):
        raise _Sleeping
    env = dict(os.environ, LC_ALL='C', XDG_RUNTIME_DIR='/run/0-runtime-dir')
    result = subprocess.run(args, env=env, check=True, timeout=1, stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return result.stdout.strip()


def _list(kind):
    result = json.loads(_run('pactl', '--format=json', 'list', kind))
    if not isinstance(result, list) or not all(isinstance(item, dict) for item in result):
        raise ValueError('Invalid audio inventory')
    return result


def _stereo(sink, address):
    name = sink['name']
    if not name.startswith('bluez_output.'):
        return False
    props = sink.get('properties', {})
    identity = props.get('api.bluez5.address') or name.split('.')[1].replace('_', ':')
    # ROCKNIX disables the hands-free backend. Some versions omit the profile.
    profile = props.get('api.bluez5.profile', 'a2dp-sink').replace('_', '-')
    return identity.upper() == address and profile.startswith('a2dp-sink')


def _level(sink):
    values = (int(v['value_percent'].removesuffix('%')) for v in sink['volume'].values())
    return max(0, min(100, max(values)))


class Audio:
    """One serialized caller. A preference is not an output until PipeWire sees it."""

    def __init__(self, state_dir):
        self.path = Path(state_dir) / 'headphone-volumes.json'
        self.current = None
        try:
            saved = json.loads(self.path.read_text())
        except (OSError, ValueError):
            saved = {}
        self.levels = {}
        if isinstance(saved, dict):
            self.levels = {key: value for key, value in saved.items()
                           if (key == 'speaker' or ADDRESS.fullmatch(key))
                           and type(value) is int and 0 <= value <= 100}

    def _save(self, levels):
        if levels == self.levels:
            return
        # After the last forget there is no more polling. Keep the speaker
        # level just long enough to switch back; stock buttons own it thereafter.
        if not levels.keys() - {'speaker'}:
            self.path.unlink(missing_ok=True)
        else:
            fd, temp = tempfile.mkstemp(dir=self.path.parent, prefix='.headphone-volumes-')
            try:
                with os.fdopen(fd, 'w') as out:
                    json.dump(levels, out)
                Path(temp).replace(self.path)
            finally:
                Path(temp).unlink(missing_ok=True)
        self.levels = levels

    def forget(self, address):
        try:
            self._save({key: value for key, value in self.levels.items() if key != address})
        except OSError as error:
            raise AudioError('Cannot forget volume') from error

    def route(self, preferred: str | None) -> str | None:
        try:
            return self._route(preferred)
        except _Sleeping:
            return self.current[0] if self.current and self.current[0] != 'speaker' else None
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as error:
            raise AudioError('Audio routing unavailable') from error

    def _route(self, preferred):
        sinks = _list('sinks')
        speaker = next((s for s in sinks if s['name'].startswith('alsa_output.')
                        and 'hdmi' not in s['name'].lower()), None)
        headset = next((s for s in sinks if preferred and _stereo(s, preferred)), None)
        default = _run('pactl', 'get-default-sink')
        # HDMI and USB are stock ROCKNIX routes, not the built-in speaker.
        # Don't move their streams or persist their volumes as a speaker level.
        if (not headset and not default.startswith('bluez_output.')
                and any(s['name'] == default and s is not speaker for s in sinks)):
            self.current = None
            return None
        target = headset or speaker
        if not target:
            raise ValueError('No playback sink')
        key = preferred if headset else 'speaker'
        name = target['name']
        identity = key, name, target['index']

        # Read physical button changes while the old sink still exists. A dropped
        # link can remove it without warning; the last poll then supplies its level.
        levels = self.levels.copy()
        if speaker and 'speaker' not in levels:
            levels['speaker'] = _level(speaker)
        if self.current:
            old_key, old_name, old_index = self.current
            old = next((s for s in sinks if (s['name'], s['index']) == (old_name, old_index)), None)
            if old and old_key in levels:
                levels[old_key] = _level(old)
        live = _level(target)
        if key not in levels:
            levels[key] = min(live, INITIAL_VOLUME, levels.get('speaker', INITIAL_VOLUME))

        if self.current != identity or default != name:
            level = levels[key]
            # Lower a new sink *before* handing it a running game. The stock
            # module-switch-on-connect may already have made it the default.
            if live != level:
                _run('pactl', 'set-sink-volume', name, f'{level}%')
            if default != name:
                _run('pactl', 'set-default-sink', name)
                if _run('pactl', 'get-default-sink') != name:
                    raise ValueError('Sink not ready')
            if headset or self.current or default != name or live != level:
                # The + / - buttons read one global audio.volume, not the sink.
                # Use the firmware helper so the next press starts here.
                _run('/usr/bin/volume', str(level))
            for stream in _list('sink-inputs'):
                if (stream.get('properties', {}).get('application.name') == 'Cog'
                        and type(stream.get('index')) is int and stream['index'] >= 0
                        and stream.get('sink') != target['index']):
                    _run('pactl', 'move-sink-input', str(stream['index']), name)
        self._save(levels)
        self.current = identity
        return preferred if headset else None
