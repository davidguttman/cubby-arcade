"""No DNS timeout during first setup on a disconnected native handheld."""
import subprocess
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
