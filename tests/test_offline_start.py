"""No DNS timeout during first setup on a disconnected native handheld."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from rocknix import network

LOCAL = """1: lo    inet 127.0.0.1/8 scope host lo
1: lo    inet6 ::1/128 scope host
2: gadget    inet 169.254.170.2/16 scope global gadget
2: gadget    inet6 fe80::10/64 scope link
"""


class OfflineStartTests(unittest.TestCase):
    def test_local_addresses_only_skip_dns_without_changing_onboarding_state(self):
        with patch.object(network.subprocess, 'check_output', return_value=LOCAL), \
                patch.object(network.urllib.request, 'build_opener') as opener:
            self.assertFalse(network.internet_available())
            opener.assert_not_called()

    def test_an_uplink_or_uncertainty_still_requires_https(self):
        for output in (LOCAL + '3: wlan0 inet 192.168.4.19/24 scope global wlan0',
                       LOCAL + '3: eth0 inet6 2001:db8::5/64 scope global',
                       LOCAL + 'unrecognized line', '', '2: gadget inet 169.254.170.2/16',
                       LOCAL + '4: wlan0 inet ?????'):
            with self.subTest(output=output), patch.object(network.subprocess, 'check_output', return_value=output), \
                    patch.object(network.urllib.request, 'build_opener', side_effect=OSError) as opener:
                self.assertFalse(network.internet_available())
                opener.assert_called_once()

    def test_missing_or_slow_ip_utility_preserves_normal_probe(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired('ip', 1)):
            with patch.object(network.subprocess, 'check_output', side_effect=error), \
                    patch.object(network.urllib.request, 'build_opener', side_effect=OSError) as opener:
                self.assertFalse(network.internet_available())
                opener.assert_called_once()

    def test_chroot_proc_fallback_detects_offline_usb_gadget_without_iproute2(self):
        local_trie = (
            'Main:\n  +-- 0.0.0.0/0 1 0 0\n'
            'Local:\n'
            '  +-- 0.0.0.0/0 2 0 2\n'
            '     +-- 127.0.0.0/8 2 0 2\n'
            '        |-- 127.0.0.1\n'
            '           /32 host LOCAL\n'
            '     +-- 169.254.0.0/16 2 0 1\n'
            '        |-- 169.254.170.2\n'
            '           /32 host LOCAL\n'
        )
        local_inet6 = (
            'fe8000000000000080ba1cfffe9278b1 05 40 20 80   gadget\n'
            '00000000000000000000000000000001 01 80 10 80       lo\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            proc = Path(tmp)
            (proc / 'fib_trie').write_text(local_trie)
            (proc / 'if_inet6').write_text(local_inet6)
            self.assertTrue(network.proc_local_addresses_only(proc))
            orig = network.proc_local_addresses_only
            with patch.object(network.subprocess, 'check_output', side_effect=FileNotFoundError()), \
                    patch.object(network, 'proc_local_addresses_only', side_effect=lambda: orig(proc)):
                self.assertFalse(network.local_addresses_only())
                self.assertTrue(network.local_addresses_only(proc_fallback=True))
            # A routable IPv4 or IPv6 address or missing/malformed table returns False.
            (proc / 'fib_trie').write_text(local_trie + '     |-- 192.168.4.19\n        /32 host LOCAL\n')
            self.assertFalse(network.proc_local_addresses_only(proc))
            (proc / 'fib_trie').write_text(local_trie)
            (proc / 'if_inet6').write_text(local_inet6 + '20010db8000000000000000000000005 03 40 00 80 wlan0\n')
            self.assertFalse(network.proc_local_addresses_only(proc))
            (proc / 'if_inet6').write_text('malformed\n')
            self.assertFalse(network.proc_local_addresses_only(proc))
