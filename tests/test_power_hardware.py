"""Ordinary logind sleep must not depend on unproven RTC/dark-wake support."""
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import Mock, patch

from tests.test_power import power, FakeHost, SETTINGS, battery
from tests import test_power_capabilities as capabilities
from rocknix.device import commissioning


class HardwareLifecycleTests(unittest.TestCase):
    def controller(self):
        host = FakeHost()
        # Any RTC interaction is a failure, including clearing another owner's alarm.
        host.set_alarm = Mock(side_effect=AssertionError('RTC not validated'))
        host.clear_alarm = Mock(side_effect=AssertionError('RTC not validated'))
        host.wake_counts = Mock(side_effect=AssertionError('IRQs not validated'))
        hub = power.EventHub()
        controller = power.Controller(host, hub, dict(SETTINGS), timed_wakes=False)
        return host, hub, controller

    def test_sleep_ack_precedes_freeze_and_logind_release_then_resume_is_bright(self):
        host, hub, controller = self.controller()
        hub.wait_ack = lambda seq, timeout: host.calls.append('ack')
        controller.prepare_for_sleep()
        self.assertEqual(host.calls, ['dark', 'ack', 'freeze', 'release'])
        self.assertEqual(controller.state, power.ASLEEP)
        host.slept += 1000
        controller.resumed()
        self.assertEqual(controller.state, power.AWAKE)
        self.assertTrue(host.lit)
        self.assertFalse(host.frozen)
        self.assertEqual([event['type'] for event in hub.events], ['sleep', 'wake'])
        self.assertNotIn('suspend', host.calls)

    def test_idle_uses_existing_busy_and_external_power_exclusions(self):
        for external, busy in ((True, False), (False, True), (False, False)):
            with self.subTest(external=external, busy=busy):
                host, hub, controller = self.controller()
                host.reading = battery(50, external=external)
                host.allowed = not busy
                host.clock += SETTINGS['idle_seconds'] + 1
                controller.tick()
                self.assertEqual('suspend' in host.calls, not external and not busy)

    def test_resume_signal_timeout_recovers_without_touching_rtc(self):
        host, hub, controller = self.controller()
        controller.prepare_for_sleep()
        host.clock += power.RESUME_TIMEOUT + 1
        controller.tick()
        self.assertEqual(controller.state, power.AWAKE)
        self.assertTrue(host.lit)
        self.assertFalse(host.frozen)

    def test_poweroff_failure_recovery_does_not_take_ownership_of_rtc(self):
        host, hub, controller = self.controller()
        controller.prepare_for_sleep()
        controller.power_off()
        self.assertIn('poweroff', host.calls)
        host.clock += power.POWEROFF_TIMEOUT + 1
        controller.tick()
        self.assertEqual(controller.state, power.AWAKE)
        self.assertTrue(host.lit)

    def test_unvalidated_route_never_classifies_a_wake_as_its_alarm(self):
        host, hub, controller = self.controller()
        controller.arm(10)
        host.wake_counts.assert_not_called()
        host.set_alarm.assert_not_called()
        host.clear_alarm.assert_not_called()
        controller.planned = 1
        controller.counts = {'power': 0, 'alarm': 0}
        controller.slept_at = host.now() - 60
        self.assertFalse(controller.our_alarm())

    def test_lid_switch_activity_resets_idle_without_requesting_suspend(self):
        activity, pressed = Mock(), Mock()
        watcher = power.InputWatcher(activity, pressed)
        watcher.handle('event-lid', None, 5, 0, 1)
        watcher.handle('event-lid', None, 5, 0, 0)
        self.assertEqual(activity.call_count, 2)
        pressed.assert_not_called()


class LidWakeTests(unittest.TestCase):
    def controller(self, *, timed_wakes=True):
        host, hub = FakeHost(), power.EventHub()
        controller = power.Controller(host, hub, dict(SETTINGS), timed_wakes=timed_wakes)
        watcher = power.InputWatcher(controller.input_activity, controller.power_pressed,
                                     on_lid_open=controller.lid_opened)
        return host, hub, controller, watcher

    def alarm_due(self, host, controller):
        host.slept += controller.planned
        host.counts['alarm'] += 1

    def test_lid_open_beats_due_rtc_without_becoming_a_power_key(self):
        host, hub, controller, watcher = self.controller()
        controller.prepare_for_sleep()
        self.alarm_due(host, controller)
        host.reading = battery(9)  # A human wake must not take the dark shutdown path.
        watcher.handle('lid', None, power.EV_SW, power.SW_LID, 0)
        self.assertFalse(controller.our_alarm())
        self.assertIsNone(controller.press_at)
        controller.resumed()
        self.assertEqual(controller.state, power.AWAKE)
        self.assertTrue(host.lit)
        self.assertFalse(host.frozen)
        self.assertEqual(hub.events[-1]['detail']['reason'], 'lid')
        self.assertNotIn('suspend', host.calls)
        self.assertNotIn('poweroff', host.calls)

    def test_lid_open_during_dark_resuspend_restores_on_next_resume(self):
        for before_prepare in (True, False):
            with self.subTest(before_prepare=before_prepare):
                host, hub, controller, watcher = self.controller()
                controller.prepare_for_sleep()
                self.alarm_due(host, controller)
                controller.resumed()
                self.assertEqual(controller.state, power.DARK)
                if before_prepare:
                    watcher.handle('lid', None, power.EV_SW, power.SW_LID, 0)
                controller.prepare_for_sleep()
                if not before_prepare:
                    watcher.handle('lid', None, power.EV_SW, power.SW_LID, 0)
                if before_prepare:
                    self.assertEqual(host.alarm, power.PRESSED_WAKE)
                self.alarm_due(host, controller)
                controller.resumed()
                self.assertEqual(controller.state, power.AWAKE)
                self.assertTrue(host.lit)
                self.assertFalse(host.frozen)
                self.assertEqual(hub.events[-1]['detail']['reason'], 'lid')
                self.assertEqual(host.calls.count('suspend'), 1)

    def test_lid_open_is_not_remembered_into_the_next_sleep(self):
        host, hub, controller, watcher = self.controller()
        controller.prepare_for_sleep()
        watcher.handle('lid', None, power.EV_SW, power.SW_LID, 0)
        controller.resumed()
        controller.prepare_for_sleep()
        self.alarm_due(host, controller)
        controller.resumed()
        self.assertEqual(controller.state, power.DARK)

    def test_lid_close_only_resets_idle_and_invalid_switch_events_do_nothing(self):
        host, hub, controller, watcher = self.controller()
        host.clock += SETTINGS['idle_seconds'] - 1
        watcher.handle('lid', None, power.EV_SW, power.SW_LID, 1)
        host.clock += 2
        controller.tick()
        self.assertNotIn('suspend', host.calls)
        self.assertIsNone(controller.press_at)
        activity, opened, pressed = Mock(), Mock(), Mock()
        watcher = power.InputWatcher(activity, pressed, on_lid_open=opened)
        watcher.handle('lid', None, power.EV_SW, power.SW_LID, 1)
        opened.assert_not_called()
        watcher.handle('lid', None, power.EV_SW, power.SW_LID, 2)
        watcher.handle('other-switch', None, power.EV_SW, 1, 0)
        activity.assert_called_once()
        pressed.assert_not_called()

    def test_nondeep_lid_resume_never_reads_irqs_or_touches_rtc(self):
        host, hub, controller, watcher = self.controller(timed_wakes=False)
        host.set_alarm = Mock(side_effect=AssertionError('RTC not validated'))
        host.clear_alarm = Mock(side_effect=AssertionError('RTC not validated'))
        host.wake_counts = Mock(side_effect=AssertionError('IRQs not validated'))
        controller.prepare_for_sleep()
        watcher.handle('lid', None, power.EV_SW, power.SW_LID, 0)
        controller.resumed()
        self.assertEqual(controller.state, power.AWAKE)
        self.assertTrue(host.lit)
        self.assertFalse(host.frozen)
        self.assertEqual(hub.events[-1]['detail']['reason'], 'lid')
        host.set_alarm.assert_not_called()
        host.clear_alarm.assert_not_called()
        host.wake_counts.assert_not_called()

    def test_runtime_dispatches_one_lid_open_event_before_resume(self):
        host, hub, events = FakeHost(), power.EventHub(), queue.Queue()
        input_watcher = power.InputWatcher

        def watcher(*args, **kwargs):
            real = input_watcher(*args, **kwargs)
            events.put('prepare')
            real.handle('lid', None, power.EV_SW, power.SW_LID, 0)
            # No separate generic input event may interleave with the lid signal.
            self.assertEqual(events.qsize(), 2)
            events.put('resumed')
            events.put('signals-lost')
            return real

        with patch.object(power, 'Host', return_value=host), \
             patch.object(power, 'deep_sleep_available', return_value=True), \
             patch.object(power, 'file_logger', return_value=lambda message: None), \
             patch.object(power.queue, 'Queue', return_value=events), \
             patch.object(power, 'InputWatcher', side_effect=watcher), \
             patch.object(power.threading, 'Thread'), patch.object(power.time, 'sleep'), \
             patch.object(power, 'watch_audio'):
            power.run(hub, '/not-used')
        self.assertEqual(hub.events[-1]['detail']['reason'], 'lid')
        self.assertTrue(host.lit)
        self.assertFalse(host.frozen)
        self.assertNotIn('suspend', host.calls)

    def test_resume_before_queued_lid_open_cannot_power_off(self):
        host, hub, events = FakeHost(), power.EventHub(), queue.Queue()
        original_watcher = power.InputWatcher

        def watcher(*args, **kwargs):
            real = original_watcher(*args, **kwargs)
            real.dark_wake_allowed = Mock(return_value=False)  # Kernel lid is already open.
            events.put('prepare')
            events.put('resumed')
            real.handle('lid', None, power.EV_SW, power.SW_LID, 0)
            events.put('signals-lost')
            return real

        original_prepare = power.Controller.prepare_for_sleep
        def prepare(controller):
            original_prepare(controller)
            self.alarm_due(host, controller)
            host.reading = battery(9)

        with patch.object(power, 'Host', return_value=host), \
             patch.object(power, 'deep_sleep_available', return_value=True), \
             patch.object(power, 'file_logger', return_value=lambda message: None), \
             patch.object(power.queue, 'Queue', return_value=events), \
             patch.object(power, 'InputWatcher', side_effect=watcher), \
             patch.object(power.Controller, 'prepare_for_sleep', prepare), \
             patch.object(power.threading, 'Thread'), patch.object(power.time, 'sleep'), \
             patch.object(power, 'watch_audio'):
            power.run(hub, '/not-used')
        self.assertNotIn('poweroff', host.calls)
        self.assertNotIn('suspend', host.calls)
        self.assertTrue(host.lit)

    def test_lid_opening_during_battery_read_aborts_destructive_dark_decision(self):
        for level in (9, 70):
            with self.subTest(level=level):
                host, hub, controller, watcher = self.controller()
                controller.prepare_for_sleep()
                self.alarm_due(host, controller)
                closed = [True]
                controller.dark_wake_allowed = lambda: closed[0]
                def reading():
                    closed[0] = False
                    return battery(level)
                host.battery = reading
                controller.resumed()
                self.assertEqual(controller.state, power.AWAKE)
                self.assertNotIn('poweroff', host.calls)
                self.assertNotIn('suspend', host.calls)

    def test_known_closed_lid_retains_true_alarm_and_unknown_evidence_ends_bright(self):
        for evidence in (True, False, None):
            with self.subTest(evidence=evidence):
                host, hub, controller, watcher = self.controller()
                controller.prepare_for_sleep()
                self.alarm_due(host, controller)
                host.reading = battery(9)
                controller.dark_wake_allowed = Mock(return_value=evidence)
                controller.resumed()
                self.assertEqual('poweroff' in host.calls, evidence is True)
                self.assertEqual(host.lit, evidence is not True)

    def test_nondeep_resume_never_probes_the_dark_wake_guard(self):
        host, hub, controller, watcher = self.controller(timed_wakes=False)
        controller.dark_wake_allowed = Mock(side_effect=AssertionError('not a timed wake'))
        controller.prepare_for_sleep()
        controller.resumed()
        controller.dark_wake_allowed.assert_not_called()
        self.assertEqual(controller.state, power.AWAKE)


class LidKernelEvidenceTests(unittest.TestCase):
    def fixture(self, root, bits='1'):
        names, devices = root / 'sys', root / 'dev'
        (names / 'event0/device/capabilities').mkdir(parents=True)
        (names / 'event0/device/capabilities/sw').write_text(bits)
        devices.mkdir()
        (devices / 'event0').write_bytes(b'')
        return power.InputWatcher(Mock(), Mock(), directory=str(devices), names=str(names))

    def test_closed_lid_is_required_but_no_lid_keeps_legacy_behavior(self):
        with tempfile.TemporaryDirectory() as directory:
            watcher = self.fixture(Path(directory))
            def closed(fd, request, values):
                self.assertEqual(request, 0x8001451b)  # Linux EVIOCGSW(1).
                values[0] = 1
            with patch.object(power.fcntl, 'ioctl', side_effect=closed):
                self.assertTrue(watcher.dark_wake_allowed())
            with patch.object(power.fcntl, 'ioctl', return_value=0):
                self.assertFalse(watcher.dark_wake_allowed())
            Path(watcher.names, 'event0/device/capabilities/sw').write_text('0')
            with patch.object(power.fcntl, 'ioctl') as ioctl:
                self.assertTrue(watcher.dark_wake_allowed())
                ioctl.assert_not_called()

    def test_missing_malformed_or_unreadable_evidence_fails_bright(self):
        with tempfile.TemporaryDirectory() as directory:
            watcher = self.fixture(Path(directory))
            with patch.object(power.fcntl, 'ioctl', side_effect=OSError('unavailable')):
                self.assertFalse(watcher.dark_wake_allowed())
            for bits in ('', 'not hex', '-1'):
                Path(watcher.names, 'event0/device/capabilities/sw').write_text(bits)
                self.assertFalse(watcher.dark_wake_allowed())
            Path(watcher.names, 'event0/device/capabilities/sw').unlink()
            self.assertFalse(watcher.dark_wake_allowed())
            self.assertFalse(power.InputWatcher(Mock(), Mock(), names='/does/not/exist').dark_wake_allowed())

    def test_advertised_lid_without_readable_event_device_fails_bright(self):
        with tempfile.TemporaryDirectory() as directory:
            watcher = self.fixture(Path(directory))
            Path(watcher.directory, 'event0').unlink()
            self.assertFalse(watcher.dark_wake_allowed())


class HardwareRouteTests(unittest.TestCase):
    def test_shared_readonly_collector_classifies_positive_other_route(self):
        with tempfile.TemporaryDirectory() as directory:
            device = capabilities.PowerCapabilitiesTests().fixture(Path(directory), mem_sleep='[s2idle] deep\n')
            command = Mock(return_value='[Sleep]\nAllowSuspend=yes\nSuspendState=mem standby freeze\n')
            result = commissioning.collect_power_capabilities(device.path, command)
            self.assertEqual(result['route'], 'hardware_other')
            self.assertEqual(result['validation']['rtc_wake'], 'unverified')
            command.assert_called_once_with('systemd-analyze', 'cat-config', 'systemd/sleep.conf')

    def test_unavailable_or_malformed_runtime_probe_fails_closed(self):
        with patch.object(power, 'collect_power_capabilities', side_effect=FileNotFoundError):
            self.assertFalse(power.hardware_other_available())
        for route in ('unknown', 'configured_fake', 'hardware_deep', None):
            with self.subTest(route=route), patch.object(power, 'collect_power_capabilities', return_value={'route': route}):
                self.assertFalse(power.hardware_other_available())
        with patch.object(power, 'collect_power_capabilities', return_value={'route': 'hardware_other'}):
            self.assertTrue(power.hardware_other_available())

    def test_runtime_other_route_gets_lifecycle_without_timed_wakes(self):
        host = FakeHost(); events = queue.Queue(); events.put('signals-lost')
        with patch.object(power, 'Host', return_value=host), \
             patch.object(power, 'deep_sleep_available', return_value=False), \
             patch.object(power, 'hardware_other_available', return_value=True), \
             patch.object(power, 'file_logger', return_value=lambda message: None), \
             patch.object(power, 'Controller', wraps=power.Controller) as controller, \
             patch.object(power.queue, 'Queue', return_value=events), \
             patch.object(power.threading, 'Thread'), patch.object(power.time, 'sleep'), \
             patch.object(power, 'watch_audio'):
            power.run(power.EventHub(), '/not-used')
        self.assertEqual(controller.call_args.kwargs, {'timed_wakes': False})
        self.assertFalse(host.delay)
        self.assertFalse(host.blocked)

    def test_legacy_deep_runtime_never_uses_new_route_probe_or_disables_timed_wakes(self):
        host = FakeHost(); events = queue.Queue(); events.put('signals-lost')
        with patch.object(power, 'Host', return_value=host), \
             patch.object(power, 'deep_sleep_available', return_value=True), \
             patch.object(power, 'hardware_other_available') as probe, \
             patch.object(power, 'file_logger', return_value=lambda message: None), \
             patch.object(power, 'Controller', wraps=power.Controller) as controller, \
             patch.object(power.queue, 'Queue', return_value=events), \
             patch.object(power.threading, 'Thread'), patch.object(power.time, 'sleep'), \
             patch.object(power, 'watch_audio'):
            power.run(power.EventHub(), '/not-used')
        probe.assert_not_called()
        self.assertEqual(controller.call_args.kwargs, {})

    def test_unknown_and_fake_routes_never_take_an_inhibitor_or_start_monitor(self):
        host = FakeHost()
        with patch.object(power, 'Host', return_value=host), \
             patch.object(power, 'deep_sleep_available', return_value=False), \
             patch.object(power, 'hardware_other_available', return_value=False), \
             patch.object(power, 'file_logger', return_value=lambda message: None), \
             patch.object(power.threading, 'Thread') as thread, \
             patch.object(power, 'watch_audio') as fallback:
            power.run(power.EventHub(), '/not-used')
        fallback.assert_called_once_with(host)
        thread.assert_not_called()
        self.assertFalse(host.delay)
        self.assertFalse(host.blocked)


if __name__ == '__main__': unittest.main()
