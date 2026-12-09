"""Captured H700 wake inventory must never masquerade as legacy RTC evidence."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import stat
from types import SimpleNamespace
from tests.test_power import power, FakeHost, SETTINGS, battery
from tests.test_sleep_probe import probe

H700 = '''           CPU0       CPU1       CPU2       CPU3
 18: 0 0 0 0 GICv2 136 Level 7000000.rtc
 34: 0 0 0 0 axp717_irq_chip 8 Edge axp20x-pek-dbr
 35: 0 0 0 0 axp717_irq_chip 9 Edge axp20x-pek-dbf
177: 1 0 0 0 sunxi_pio_edge 103 Edge Lid Switch
'''

class RtcTests(unittest.TestCase):
    def rtc(self, root, number, name, alarm=None):
        p=root/f'rtc{number}';p.mkdir();(p/'name').write_text(name)
        if alarm is not None:(p/'wakealarm').write_text(alarm)
        return p

    def test_selects_only_alarm_capable_rtc_not_system_time_rtc(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.rtc(root,0,'rtc-pcf8563 0-0051')
            p=self.rtc(root,1,'sun6i-rtc 7000000.rtc','')
            rtc=power.WakeAlarm(root)
            self.assertEqual(rtc.path,p/'wakealarm');self.assertEqual(rtc.kind,'h700')

    def test_missing_or_ambiguous_alarm_is_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t)
            with self.assertRaises(ValueError):power.WakeAlarm(root)
            self.rtc(root,0,'rk808-rtc','');self.rtc(root,1,'sun6i-rtc 7000000.rtc','')
            with self.assertRaises(ValueError):power.WakeAlarm(root)

    def test_relative_arm_preserves_foreign_alarm_and_cleans_only_owned(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);p=self.rtc(root,1,'sun6i-rtc 7000000.rtc','12345')
            rtc=power.WakeAlarm(root)
            self.assertFalse(rtc.arm(15));rtc.clear();self.assertEqual((p/'wakealarm').read_text(),'12345')
            (p/'wakealarm').write_text('')
            # A plain-file fixture records the relative command rather than emulating RTC calendar time.
            self.assertTrue(rtc.arm(15));self.assertEqual((p/'wakealarm').read_text(),'+15')
            (p/'wakealarm').write_text('999');rtc.clear();self.assertEqual((p/'wakealarm').read_text(),'999')

    def test_identity_change_prevents_alarm_cleanup(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);p=self.rtc(root,1,'sun6i-rtc 7000000.rtc','')
            rtc=power.WakeAlarm(root);self.assertTrue(rtc.arm(15))
            (p/'name').write_text('replacement');rtc.clear()
            self.assertEqual((p/'wakealarm').read_text(),'+15')

    def test_zero_or_malformed_alarm_readback_is_not_a_success(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);self.rtc(root,1,'sun6i-rtc 7000000.rtc','')
            for value in ('0','', 'not-an-alarm'):
                rtc=power.WakeAlarm(root)
                rtc.path=Mock();rtc.path.read_text.side_effect=['',value]
                self.assertFalse(rtc.arm(15));self.assertIsNone(rtc.owned)

    def test_h700_irq_counts_cpu_columns_only_and_requires_all_sources(self):
        self.assertEqual(power.parse_wake_counts(H700,'h700'),{'power':0,'alarm':0,'lid':1})
        for absent in ['7000000.rtc','axp20x-pek-dbr','axp20x-pek-dbf','Lid Switch']:
            text='\n'.join(l for l in H700.splitlines() if not l.endswith(absent))
            self.assertIsNone(power.parse_wake_counts(text,'h700'))
        self.assertIsNone(power.parse_wake_counts('CPU0\n1: 0 x nope','legacy'))

    def test_legacy_counts_still_recognize_characterized_labels(self):
        text='CPU0 CPU1\n 3: 2 3 rk808 99 Edge rk805 pwrkey\n 4: 4 5 rk808 100 Edge RTC alarm'
        self.assertEqual(power.parse_wake_counts(text,'legacy'),{'power':5,'alarm':9})

    def test_power_input_selection_uses_capability_not_name(self):
        self.assertEqual(probe.select_power([dict(event='event0',name='axp20x-pek',phys='m1kbd/input2',key=1<<116)])['event'],'event0')

    def test_opened_power_device_is_revalidated_not_trusted_from_name(self):
        with patch.object(probe.os, 'fstat', return_value=SimpleNamespace(st_mode=stat.S_IFCHR)), \
             patch.object(probe.fcntl, 'ioctl', return_value=0):
            with self.assertRaisesRegex(ValueError, 'lacks_power_key'):
                probe.verify_power_fd(99)
        def key(fd, request, bits): bits[116//8] |= 1 << (116%8)
        with patch.object(probe.os, 'fstat', return_value=SimpleNamespace(st_mode=stat.S_IFCHR)), \
             patch.object(probe.fcntl, 'ioctl', side_effect=key):
            probe.verify_power_fd(99)

    def test_h700_runtime_alarm_requires_explicit_characterization(self):
        host=power.Host(dict(SETTINGS));host.rtc=Mock(kind='h700');host.rtc.arm.return_value=True
        self.assertFalse(host.set_alarm(15));host.rtc.arm.assert_not_called()
        host.settings['rtc_wake_verified']=1
        self.assertFalse(host.set_alarm(15));host.rtc.arm.assert_not_called()
        host.settings['rtc_wake_verified']=True
        self.assertTrue(host.set_alarm(15));host.rtc.arm.assert_called_once_with(15)

    def test_alarm_cleanup_does_not_clear_expired_or_replaced_alarm(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);p=self.rtc(root,0,'rk808-rtc','')
            rtc=power.WakeAlarm(root);self.assertTrue(rtc.arm(15))
            rtc.clear();self.assertEqual((p/'wakealarm').read_text(),'0')
            (p/'wakealarm').write_text('');self.assertTrue(rtc.arm(15))
            (p/'wakealarm').write_text('');rtc.clear()
            self.assertEqual((p/'wakealarm').read_text(),'')
            for invalid in (0,-1,True,float('nan'),float('inf')):
                self.assertFalse(rtc.arm(invalid))

    def test_native_probe_owns_a_separate_bounded_h700_recovery_alarm(self):
        host=probe.NativeHost();host.rtc=Mock(kind='h700');host.rtc.arm.return_value=True
        host.alarm=Path('/fixture/rtc1/wakealarm')
        host.power.parse_wake_counts=Mock(side_effect=[dict(power=0,alarm=0,lid=1),dict(power=0,alarm=1,lid=1)])
        host.command=Mock();host.key=Mock();host.status=lambda:dict(display=True,audio=True,cog=True)
        with patch.object(probe, 'Path') as paths, \
             patch.object(probe.time, 'clock_gettime', side_effect=[0,31,31]), \
             patch.object(probe.time, 'monotonic', side_effect=[0,1]):
            paths.return_value.read_text.return_value='fixture interrupts'
            paths.return_value.exists.return_value=False
            self.assertEqual(host.suspend_and_wake(90),30)
        host.rtc.arm.assert_called_once_with(30)
        host.command.assert_called_once_with('systemctl','suspend','--no-block')
        self.assertEqual(host.wake_evidence['after']['alarm'],1)
        host.close();host.rtc.clear.assert_called_once()

    def test_human_irq_during_battery_io_prevents_shutdown(self):
        host=FakeHost();host.counts['lid']=0
        c=power.Controller(host,power.EventHub(),dict(SETTINGS));c.prepare_for_sleep()
        host.slept+=c.planned;host.counts['alarm']+=1
        def changed():host.counts['lid']+=1;return battery(9)
        host.battery=changed;c.resumed()
        self.assertEqual(c.state,power.AWAKE);self.assertNotIn('poweroff',host.calls)

if __name__=='__main__':unittest.main()
