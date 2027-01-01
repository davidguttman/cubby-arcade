import signal, tempfile, unittest
from pathlib import Path
from rocknix import server as webprocess

MB = 1024 * 1024

class WebProcessTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(); self.proc = Path(self.dir.name); self.killed = []; self.timers = []
        self.fresh = webprocess.FreshWebProcess(proc=self.proc, limit=280 * MB, kill=lambda pid, sig: self.killed.append((pid, sig)), later=lambda s, fn: self.timers.append(fn))
    def tearDown(self): self.dir.cleanup()
    def web(self, pid, mb, name='WPEWebProcess'):
        d = self.proc / str(pid); d.mkdir(exist_ok=True); (d / 'comm').write_text(name + '\n'); (d / 'status').write_text(f'Name:\t{name}\nVmRSS:\t{mb * 1024} kB\n')
    def gone(self, pid):
        for f in (self.proc / str(pid)).iterdir(): f.unlink()
        (self.proc / str(pid)).rmdir()

    def test_the_biggest_web_process_is_found(self):
        self.web(10, 1); self.web(11, 300); self.web(12, 900, 'python3')
        self.assertEqual(webprocess.web_process(self.proc), (11, 300 * MB))

    def test_a_small_one_is_left_alone(self):
        self.web(11, 250); self.assertFalse(self.fresh.left_game()); self.assertEqual(self.timers, [])

    def test_a_grown_one_is_ended_after_the_hub_page_and_its_replacement_is_not_a_crash(self):
        self.web(11, 300); self.assertTrue(self.fresh.left_game())
        self.assertEqual(self.killed, []); self.timers[0](); self.assertEqual(self.killed, [(11, signal.SIGKILL)])
        self.gone(11); self.web(12, 220)
        self.assertTrue(self.fresh.check_game(), 'the fresh process launching a game is fine')

    def test_a_web_process_that_died_under_a_game_sends_its_reload_to_the_hub(self):
        self.web(11, 240); self.assertTrue(self.fresh.check_game())
        self.gone(11); self.web(12, 200)
        self.assertFalse(self.fresh.check_game(), 'a crash: back to the hub')
        self.assertTrue(self.fresh.check_game(), 'and the next launch goes ahead')

    def test_one_reset_at_a_time_and_never_a_pid_that_is_no_longer_the_web_process(self):
        self.web(11, 300); self.assertTrue(self.fresh.left_game()); self.assertFalse(self.fresh.left_game(), 'a second hub request schedules nothing')
        self.gone(11); self.web(11, 50, 'cog')   # the pid now belongs to something else
        self.timers[0](); self.assertEqual(self.killed, [])
        self.assertEqual(len(self.timers), 1)

    def test_the_hub_is_offered_a_fresh_start_and_nothing_ends_until_it_asks(self):
        self.web(11, 250); self.assertIsNone(self.fresh.offer()); self.assertFalse(self.fresh.refresh(), 'a small one is left alone')
        self.web(11, 300); self.assertEqual(self.fresh.offer(), webprocess.WEB_QUIET_MS); self.assertEqual(self.timers, [])
        self.assertTrue(self.fresh.refresh()); self.timers[0](); self.assertEqual(self.killed, [(11, signal.SIGKILL)])
        self.gone(11); self.web(12, 200)
        self.assertFalse(self.fresh.refresh(), 'one offer, one fresh start')
        self.assertTrue(self.fresh.check_game(), 'and it is not taken for a crash')

    def test_a_very_big_one_does_not_wait_for_quiet(self):
        self.web(11, 400); self.assertEqual(self.fresh.offer(), 0)

    def test_an_offer_never_reaches_a_later_web_process(self):
        self.web(11, 300); self.fresh.offer(); self.gone(11); self.web(12, 300)
        self.assertFalse(self.fresh.refresh()); self.assertEqual(self.timers, [])

if __name__ == '__main__': unittest.main()
