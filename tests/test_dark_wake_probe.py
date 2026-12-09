"""Native policy acceptance must not turn bench assumptions into hardware proof."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

PATH = Path(__file__).resolve().parents[1]/'rocknix/device/dark_wake_probe.py'

class DarkProbeTests(unittest.TestCase):
    def module(self):
        spec=importlib.util.spec_from_file_location('dark_probe', PATH)
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        return module

    def test_requires_reviewed_installed_runtime_not_only_siblings(self):
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); native=root/'runtime/native/rg353v/device'; native.mkdir(parents=True)
            (root/'rocknix').mkdir(); (root/'rocknix/network.py').write_bytes(b'network')
            (native/'power.py').write_bytes(b'old'); (native/'commissioning.py').write_bytes(b'commission')
            expected={'runtime/native/rg353v/device/power.py':m.digest(b'new'),
                      'runtime/native/rg353v/device/commissioning.py':m.digest(b'commission'),
                      'rocknix/network.py':m.digest(b'network')}
            with self.assertRaisesRegex(ValueError,'installed_runtime_mismatch'):
                m.verify_runtime(root, expected)
            (native/'power.py').write_bytes(b'new')
            self.assertEqual(m.verify_runtime(root,expected),native/'power.py')
            with self.assertRaises(ValueError): m.verify_runtime(root,{})

    def test_old_rtc_proof_requires_actual_alarm_without_human_interrupt(self):
        m=self.module()
        proof=dict(passed=True,suspended_seconds=27,preflight={'rtc':{'path':'/sys/class/rtc/rtc1/wakealarm','kind':'h700'}},
                   rtc_wake_evidence={'before':{'alarm':0,'power':0,'lid':1},'after':{'alarm':1,'power':0,'lid':1}})
        m.verify_prior_proof(proof,'/sys/class/rtc/rtc1/wakealarm')
        proof['rtc_wake_evidence']['after']['lid']=2
        with self.assertRaises(ValueError): m.verify_prior_proof(proof,'/sys/class/rtc/rtc1/wakealarm')

    def test_policy_evidence_requires_actual_suspend_irqs_and_matching_action(self):
        m=self.module()
        before={'alarm':0,'power':0,'lid':1}; after={'alarm':1,'power':0,'lid':1}
        log='dark wake battery=70.00% external=False critical=False action=sleep next=30'
        self.assertTrue(m.policy_evidence('resuspend',4,before,after,log,True))
        self.assertFalse(m.policy_evidence('resuspend',0,before,after,log,True))
        self.assertFalse(m.policy_evidence('resuspend',4,before,dict(after,lid=2),log,True))
        self.assertFalse(m.policy_evidence('resuspend',4,before,after,log,False))
        self.assertFalse(m.policy_evidence('low-battery',4,before,after,log,True))

    def test_settings_exclusive_cleanup_preserves_replacement_and_fixture(self):
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); path=root/'power.json'
            with m.bench_settings(path,'low-battery') as settings:
                self.assertTrue(settings['poweroff_dry_run']); self.assertTrue(settings['rtc_wake_verified'])
                self.assertEqual((Path(settings['power_supply_dir'])/'battery/capacity').read_text(),'9')
            self.assertFalse(path.exists()); self.assertEqual(list(root.iterdir()),[])
            path.write_text('owned by somebody else')
            with self.assertRaises(FileExistsError):
                with m.bench_settings(path,'resuspend'): pass
            self.assertEqual(path.read_text(),'owned by somebody else')

class FakeHost:
    def __init__(self,path,fail=False):
        self.settings=path/'power.json'; self.alarm=path/'alarm'; self.alarm.write_text('')
        self.events=[]; self.fail=fail
    def preflight(self): self.events.append('preflight'); return {'requires_physical_lid_close':True}
    def restart(self): self.events.append('restart')
    def observe(self,mode):
        self.events.append('observe')
        if self.fail: raise TimeoutError('no physical lid close')
        return {'real_suspend':True}
    def restore(self): self.events.append('restore')
    def status(self): return {'display_on':True,'unmuted':True,'cog':True}
    def close(self): self.events.append('close')

class RunTests(unittest.TestCase):
    def module(self): return DarkProbeTests().module()
    def test_preflight_failure_has_no_settings_or_restart(self):
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            h=FakeHost(Path(tmp))
            def refuse(): raise ValueError('old runtime')
            h.preflight=refuse
            with self.assertRaises(ValueError): m.run_probe(h,'resuspend')
            self.assertEqual(h.events,['close']); self.assertFalse(h.settings.exists())
    def test_failed_evidence_still_restores_and_removes_only_owned_settings(self):
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            h=FakeHost(Path(tmp),True)
            with self.assertRaises(TimeoutError): m.run_probe(h,'resuspend')
            self.assertEqual(h.events,['preflight','restart','observe','restore','restart','close'])
            self.assertFalse(h.settings.exists())
    def test_success_labels_simulated_battery_and_physical_limit(self):
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            h=FakeHost(Path(tmp)); result=m.run_probe(h,'low-battery')
            self.assertTrue(result['passed']); self.assertTrue(result['simulated_battery'])
            self.assertFalse(result['physical_switch_verified']); self.assertFalse(h.settings.exists())

    def test_foreign_alarm_fails_acceptance_but_restores_app_and_owned_settings(self):
        m=self.module()
        with tempfile.TemporaryDirectory() as tmp:
            h=FakeHost(Path(tmp)); h.command=Mock()
            awake=Mock(); h.power=Mock(DEFAULTS={}); h.power.Host.return_value=awake
            def observe(mode):
                h.alarm.write_text('12345')
                return {'real_suspend':True}
            h.observe=observe
            h.restore=lambda:m.NativeHost.restore(h)
            with self.assertRaisesRegex(ValueError,'unrecognized_alarm_preserved'):
                m.run_probe(h,'resuspend')
            self.assertEqual(h.alarm.read_text(),'12345')
            self.assertFalse(h.settings.exists())
            self.assertEqual(h.events,['preflight','restart','restart','close'])
            awake.thaw.assert_called_once_with(); awake.light_up.assert_called_once_with()

class ExtraGuards(unittest.TestCase):
    def test_alarm_appearing_after_preflight_is_never_adopted_or_cleared(self):
        m=DarkProbeTests().module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); alarm=root/'alarm'; alarm.write_text('12345')
            log=root/'power.log'; log.write_text('')
            h=object.__new__(m.NativeHost)
            h.alarm=alarm; h.log=log
            h.closed=lambda:False
            h.command=Mock()
            awake=Mock()
            h.power=Mock(DEFAULTS={}); h.power.Host.return_value=awake
            # An alarm appeared after the empty preflight check. Observing it
            # supplies no evidence of ownership, even if it looks plausible.
            with patch.object(m.time,'sleep',side_effect=TimeoutError('end observation')):
                with self.assertRaises(TimeoutError): h.observe('resuspend')
            with self.assertRaisesRegex(ValueError,'unrecognized_alarm_preserved'):
                h.restore()
            self.assertEqual(alarm.read_text(),'12345')
            h.command.assert_called_once_with('systemctl','stop','essway.service')
            awake.thaw.assert_called_once_with()
            awake.light_up.assert_called_once_with()

    def test_empty_alarm_restores_without_writing_it(self):
        m=DarkProbeTests().module()
        h=object.__new__(m.NativeHost); h.command=Mock()
        h.alarm=Mock(); h.alarm.read_text.return_value=''
        awake=Mock(); h.power=Mock(DEFAULTS={}); h.power.Host.return_value=awake
        h.restore()
        h.alarm.write_text.assert_not_called()
        awake.thaw.assert_called_once_with(); awake.light_up.assert_called_once_with()

    def test_changed_fixture_and_settings_are_preserved(self):
        m=DarkProbeTests().module()
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'power.json'
            with self.assertRaisesRegex(ValueError,'changed_settings'):
                with m.bench_settings(path,'resuspend'):
                    path.write_text('replacement')
            self.assertEqual(path.read_text(),'replacement')
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'power.json'
            with self.assertRaisesRegex(ValueError,'changed_fixture'):
                with m.bench_settings(path,'resuspend') as settings:
                    (Path(settings['power_supply_dir'])/'battery/capacity').write_text('55')
            self.assertFalse(path.exists())
            self.assertEqual(len(list(Path(tmp).glob('dark-probe-*'))),1)

    def test_symlinked_runtime_payload_outside_release_is_refused(self):
        m=DarkProbeTests().module()
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'app'; native=root/'runtime/native/rg353v/device'; native.mkdir(parents=True)
            (root/'rocknix').mkdir(); (root/'rocknix/network.py').write_bytes(b'network')
            outside=Path(tmp)/'power.py'; outside.write_bytes(b'power')
            (native/'power.py').symlink_to(outside); (native/'commissioning.py').write_bytes(b'commission')
            expected={m.NATIVE+'power.py':m.digest(b'power'),m.NATIVE+'commissioning.py':m.digest(b'commission'),
                      'rocknix/network.py':m.digest(b'network')}
            with self.assertRaisesRegex(ValueError,'runtime_mismatch'): m.verify_runtime(root,expected)
