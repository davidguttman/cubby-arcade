"""ROCKNIX has many Pulse sinks but one shared starting point for its volume keys."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from runtime.native.rg353v import headphone_audio as audio

MAC = '12:34:56:78:9A:BC'
OTHER = 'AA:BB:CC:DD:EE:FF'
SPEAKER = 'alsa_output.platform-sound.stereo-fallback'


def sink(index, name, level, **props):
    return {'index': index, 'name': name, 'properties': props,
            'volume': {'mono': {'value': round(level * 65536 / 100), 'value_percent': f'{level}%'}}}


def phones(index=41, level=100, address=MAC, profile='a2dp-sink'):
    return sink(index, 'bluez_output.' + address.replace(':', '_') + '.1', level,
                **{'api.bluez5.profile': profile, 'api.bluez5.address': address})


def stream(index, target, app='Cog'):
    return {'index': index, 'sink': target, 'properties': {'application.name': app}}


class AudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = Path(temp.name)
        self.speaker = sink(27, SPEAKER, 65)
        self.sinks = [sink(25, 'alsa_output.platform-hdmi.stereo', 95), self.speaker]
        self.default = SPEAKER
        self.streams = [stream(90, 27), stream(92, 27, 'other')]
        self.calls = []
        self.volume = 65  # system.cfg's shared audio.volume
        self.process = self.enterContext(patch.object(subprocess, 'run', side_effect=self.run_command))
        self.audio = audio.Audio(self.state)

    def run_command(self, argv, **kw):
        self.assertEqual(kw['env']['XDG_RUNTIME_DIR'], '/run/0-runtime-dir')
        self.assertLessEqual(kw['timeout'], 2)
        self.assertFalse(kw.get('shell'))
        self.calls.append(tuple(argv))
        output = ''
        if argv[0] == '/usr/bin/volume':
            self.volume = int(argv[1])
            self.set_volume(self.default, self.volume)
        else:
            self.assertEqual(argv[0], 'pactl')
            command, *args = argv[1:]
            if command == '--format=json':
                output = json.dumps({'sinks': self.sinks, 'sink-inputs': self.streams}[args[1]])
            elif command == 'get-default-sink':
                output = self.default + '\n'
            elif command == 'set-default-sink':
                self.default, = args
            elif command == 'set-sink-volume':
                self.set_volume(args[0], int(args[1].removesuffix('%')))
            elif command == 'move-sink-input':
                target = next(s for s in self.sinks if s['name'] == args[1])
                next(s for s in self.streams if str(s['index']) == args[0])['sink'] = target['index']
            else:
                self.fail(f'unexpected command: {argv}')
        return subprocess.CompletedProcess(argv, 0, output)

    def set_volume(self, name, level):
        entry = next(s for s in self.sinks if s['name'] == name)
        entry['volume'] = sink(0, '', level)['volume']

    def test_wait_for_matching_stereo_sink_then_move_only_cog(self):
        self.sinks += [phones(35, address=OTHER), phones(37, profile='headset-head-unit')]
        self.assertIsNone(self.audio.route(MAC))
        self.assertEqual(self.default, SPEAKER)
        self.sinks[-1] = target = phones()
        self.streams += [stream(93, 35), stream(98, 41)]
        self.assertEqual(self.audio.route(MAC), MAC)
        self.assertEqual(self.default, target['name'])
        self.assertLessEqual(self.volume, 30)
        self.assertGreater(self.volume, 0)
        self.assertEqual([s['sink'] for s in self.streams], [41, 27, 41, 41])
        self.assertLess(self.calls.index(('pactl', 'set-sink-volume', self.default, f'{self.volume}%')),
                        self.calls.index(('pactl', 'set-default-sink', self.default)))

    def test_automatic_switch_disconnect_reconnect_and_zero_volume_persist(self):
        self.assertIsNone(self.audio.route(None))
        self.sinks.append(phones())
        self.default = self.sinks[-1]['name']  # ROCKNIX loads module-switch-on-connect.
        self.assertEqual(self.audio.route(MAC), MAC)
        self.assertLessEqual(self.volume, 30)
        self.volume = 0
        self.set_volume(self.default, 0)
        self.audio.route(MAC)
        self.sinks.pop()  # lost link; no final read of the disappeared sink is possible
        self.assertIsNone(self.audio.route(MAC))
        self.assertEqual((self.default, self.volume, self.streams[0]['sink']), (SPEAKER, 65, 27))
        self.sinks.append(phones(44))
        self.audio = audio.Audio(self.state)
        self.assertEqual(self.audio.route(MAC), MAC)
        self.assertEqual(self.volume, 0)
        self.assertEqual(self.streams[0]['sink'], 44)
        self.assertIsNone(self.audio.route(None))
        self.assertEqual(self.volume, 65)

    def test_separate_devices_and_forget(self):
        self.audio.route(None)
        self.sinks += [phones(), phones(42, address=OTHER)]
        self.audio.route(MAC)
        self.set_volume(self.default, 45)  # button press just before switching
        self.audio.route(OTHER)
        self.assertLessEqual(self.volume, 30)
        self.audio.route(MAC)
        self.assertEqual(self.volume, 45)
        self.audio.route(None)
        self.audio.forget(MAC)
        self.assertNotIn(MAC, ''.join(p.read_text() for p in self.state.iterdir()))
        self.audio = audio.Audio(self.state)
        self.audio.route(MAC)
        self.assertLessEqual(self.volume, 30)

    def test_restore_speaker_after_boot_with_headphones_volume_in_system_cfg(self):
        self.set_volume(SPEAKER, 0)
        self.audio.route(None)
        self.sinks.append(phones())
        self.audio.route(MAC)
        self.set_volume(self.default, 40)
        self.audio.route(MAC)
        self.sinks.pop()
        self.default = SPEAKER
        self.set_volume(SPEAKER, 40)  # 050-audio restores the last device's volume.
        self.assertIsNone(audio.Audio(self.state).route(MAC))
        self.assertEqual(self.volume, 0)

    def test_steady_state_avoids_rewrites_and_does_not_fight_buttons(self):
        self.audio.route(None)
        self.sinks.append(phones())
        self.audio.route(MAC)
        self.set_volume(self.default, 35)
        self.calls.clear()
        self.audio.route(MAC)
        with patch.object(Path, 'replace', side_effect=AssertionError('wrote on stable poll')):
            self.audio.route(MAC)
        self.assertEqual(self.calls.count(('pactl', '--format=json', 'list', 'sinks')), 2)
        self.assertTrue(all(call[1] in ('--format=json', 'get-default-sink') for call in self.calls))
        self.assertLessEqual(len(self.calls), 4)

    def test_host_hdmi_selection_is_not_a_speaker_or_overridden_by_a_saved_pair(self):
        self.audio.route(None)
        self.default = self.sinks[0]['name']
        self.calls.clear()
        self.audio.route(MAC)
        self.assertEqual(self.default, self.sinks[0]['name'])
        self.assertEqual(self.audio.levels['speaker'], 65)
        self.assertFalse(any('set-' in str(c) or 'volume' in c[0] for c in self.calls))
        self.default = SPEAKER
        self.audio.route(None)
        self.assertEqual(self.volume, 65)

    def test_sleep_does_not_switch_sinks_or_unmute(self):
        self.sinks.append(phones())
        with patch.object(Path, 'exists', lambda p: str(p) == '/var/run/lid-closed.flag'):
            self.assertIsNone(self.audio.route(MAC))
        self.assertFalse(self.calls)

    def test_sleep_flag_appearing_during_probe_prevents_changes(self):
        self.sinks.append(phones())
        with patch.object(Path, 'exists', lambda p: bool(self.calls) and str(p) == '/run/cubby-power-dark'):
            self.assertIsNone(self.audio.route(MAC))
        self.assertEqual(self.calls, [('pactl', '--format=json', 'list', 'sinks')])
        self.assertEqual(self.audio.route(MAC), MAC)

    def test_failed_move_retries_even_if_new_sink_is_already_default(self):
        self.audio.route(None)
        self.sinks.append(phones())
        def fail_move(argv, **kw):
            if argv[1] == 'move-sink-input':
                raise subprocess.CalledProcessError(1, argv)
            return self.run_command(argv, **kw)
        self.process.side_effect = fail_move
        with self.assertRaises(audio.AudioError):
            self.audio.route(MAC)
        self.assertEqual(self.default, self.sinks[-1]['name'])
        self.assertEqual(self.streams[0]['sink'], 27)
        self.process.side_effect = self.run_command
        self.assertEqual(self.audio.route(MAC), MAC)
        self.assertEqual(self.streams[0]['sink'], 41)

    def test_module_switch_cannot_override_explicit_speaker_choice(self):
        self.audio.route(None)
        self.sinks.append(phones())
        self.default = self.sinks[-1]['name']
        self.streams[0]['sink'] = 41
        self.assertIsNone(self.audio.route(None))
        self.assertEqual((self.default, self.volume, self.streams[0]['sink']), (SPEAKER, 65, 27))

    def test_old_speaker_only_state_must_not_override_new_button_changes(self):
        self.audio.route(None)
        self.sinks.append(phones())
        self.audio.route(MAC)
        self.audio.forget(MAC)
        self.audio.route(None)
        self.sinks.pop()
        # No polling while unpaired. Stock volume remains authoritative.
        self.set_volume(SPEAKER, 0)
        self.volume = 0
        self.assertIsNone(audio.Audio(self.state).route(None))
        self.assertEqual(self.volume, 0)

    def test_missing_sink_bad_replies_and_timeouts_are_recoverable(self):
        self.sinks = [sink(1, 'auto_null', 100), phones(address=OTHER)]
        with self.assertRaises(audio.AudioError):
            self.audio.route(MAC)
        self.process.side_effect = [subprocess.TimeoutExpired('pactl', .5),
                                    subprocess.CompletedProcess([], 0, 'malformed')]
        for _ in range(2):
            with self.assertRaises(audio.AudioError):
                self.audio.route(None)
        self.process.side_effect = self.run_command
        self.sinks = [self.speaker]
        self.assertIsNone(self.audio.route(None))
