"""Run the signed launcher's GPU policy without mounting anything on the host."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / 'rocknix/device/chroot-run.sh'


class DeviceGraphicsTests(unittest.TestCase):
    def run_policy(self, body):
        prologue = LAUNCHER.read_text().split('RELEASE=$1', 1)[0]
        return subprocess.run(['bash', '-c', prologue + '\n' + body],
                              text=True, capture_output=True, timeout=5)

    def test_exact_supported_models_choose_their_kernel_graphics_driver(self):
        for model, driver in [('Anbernic RG353V', 'kbase'),
                              ('Anbernic RG-SP', 'panfrost'),
                              ('Anbernic RG35XX SP', 'panfrost')]:
            with self.subTest(model=model):
                result = self.run_policy(f'graphics_driver "{model}"')
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), driver)

    def test_unknown_models_are_not_treated_as_a_supported_gpu(self):
        for model in ('', 'Anbernic RG353VS', 'Anbernic RG-SP unknown'):
            with self.subTest(model=model):
                result = self.run_policy(f'graphics_driver "{model}"')
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('unsupported device', result.stderr)

    def test_gpu_setup_uses_only_matching_libraries_and_sandbox_adapter(self):
        # Shell functions stub all filesystem/device effects, but execute the
        # real policy and checksum loop, including its real pinned inventory.
        mocks = '''
ROOT=/runtime
RELEASE=/release
function [() {
  if [[ "$1" == -c || "$1" == -d || "$1" == -f || "$1" == -e ]]; then return 0; fi
  if [[ "$1" == ! && "$2" == -L ]]; then return 0; fi
  builtin [ "$@"
}
mkdir() { :; }
touch() { :; }
readlink() { printf '%s\\n' "$2"; }
mount() { printf 'mount %s\\n' "$*"; }
sha256sum() { cat >/dev/null; }
'''
        for driver in ('kbase', 'panfrost'):
            with self.subTest(driver=driver):
                result = self.run_policy(mocks + f'\nconfigure_graphics {driver}\nprintf "path %s\\n" "$GRAPHICS_LIBRARY_PATH"')
                self.assertEqual(result.returncode, 0, result.stderr)
                if driver == 'kbase':
                    self.assertIn('/usr/lib/rocknix-gpu/libmali.so.1', result.stdout)
                    self.assertIn('/release/device/bwrap-dma-heap.py', result.stdout)
                    self.assertIn('path /usr/lib/rocknix-gpu:/opt/cubby-cog-gtk4-kiosk/lib/aarch64-linux-gnu', result.stdout)
                    self.assertEqual(result.stdout.count('remount,bind,ro'), 5)
                else:
                    self.assertNotIn('mount ', result.stdout)
                    self.assertEqual(result.stdout.strip(), 'path /opt/cubby-cog-gtk4-kiosk/lib/aarch64-linux-gnu')

    def test_panfrost_requires_drm_and_does_not_accept_kbase_devices(self):
        result = self.run_policy('''
function [() { return 1; }
configure_graphics panfrost
''')
        self.assertNotEqual(result.returncode, 0)

    def test_kbase_requires_both_kernel_devices_before_binding_libraries(self):
        for missing in ('/dev/mali0', '/dev/dma_heap/system'):
            with self.subTest(missing=missing):
                result = self.run_policy('''
ROOT=/runtime
RELEASE=/release
function [() { [[ "$2" != "''' + missing + '''" ]]; }
mkdir() { echo UNEXPECTED_BIND; }
configure_graphics kbase
''')
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn('UNEXPECTED_BIND', result.stdout)

    def test_unknown_model_stops_launcher_before_any_mount(self):
        with tempfile.TemporaryDirectory() as directory:
            tools = Path(directory)
            for name, body in {'cat': 'printf "Unknown handheld"',
                               'mount': 'echo UNEXPECTED_MOUNT; exit 97'}.items():
                path = tools / name
                path.write_text('#!/bin/sh\n' + body + '\n'); path.chmod(0o755)
            result = subprocess.run(['bash', str(LAUNCHER), '/nonexistent-release'],
                                    env={**os.environ, 'PATH': str(tools) + ':' + os.environ['PATH']},
                                    text=True, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('unsupported device', result.stderr)
            self.assertNotIn('UNEXPECTED_MOUNT', result.stdout)
