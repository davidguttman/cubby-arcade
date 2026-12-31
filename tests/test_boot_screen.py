"""The boot screen holds the art until the hub paints, and never holds up boot."""
import array
import argparse
import importlib.util
import mmap
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import unittest
from unittest import mock

from rocknix import boot_splash, network, update_release

ROOT = Path(__file__).resolve().parents[1]
BUNDLE = ROOT / 'runtime/native/rg353v/boot-screen'
spec = importlib.util.spec_from_file_location('boot_screen', BUNDLE / 'boot-screen.py')
boot_screen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(boot_screen)
ART = (bytes(range(250)) * 5000)[:boot_screen.STRIDE * boot_screen.HEIGHT]
FILL_PIXEL = bytes((*boot_screen.FILL, 255))
REAL_SELECT = boot_screen.select.select


class FakeCompositor(threading.Thread):
    """Just enough of a compositor to see what the overlay asks for."""

    def __init__(self, path, close_first=False, width=640):
        super().__init__(daemon=True)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(path))
        self.listener.listen()
        self.width = width
        self.close_first = close_first
        self.requests = []
        self.pool = None
        self.connections = 0
        self.names = {1: 'wl_compositor', 2: 'wl_shm', 3: 'zwlr_layer_shell_v1'}
        self.start()

    def run(self):
        while True:
            try:
                client, _ = self.listener.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self.serve, args=(client,), daemon=True).start()

    def global_event(self, registry, name, interface):
        text = interface.encode() + b'\0'
        body = struct.pack('<II', name, len(text)) + text + b'\0' * (-len(text) % 4) + struct.pack('<I', 4)
        return boot_screen.message(registry, 0, body)

    def serve(self, client):
        buffered = b''
        bound = {}
        layer = None
        while True:
            fds = array.array('i')
            try:
                data, ancillary, _, _ = client.recvmsg(65536, socket.CMSG_LEN(16))
            except OSError:
                return
            if not data:
                return
            for level, kind, payload in ancillary:
                if level == socket.SOL_SOCKET and kind == socket.SCM_RIGHTS:
                    fds.frombytes(payload)
            if fds:
                self.pool = fds[0]
            buffered += data
            while len(buffered) >= 8:
                obj, opcode, size = struct.unpack_from('<IHH', buffered)
                if len(buffered) < size:
                    break
                body = buffered[8:size]
                buffered = buffered[size:]
                self.requests.append((obj, opcode, body))
                if obj == 1 and opcode == 1:
                    registry = struct.unpack('<I', body)[0]
                    for name, interface in self.names.items():
                        client.sendall(self.global_event(registry, name, interface))
                elif obj == 1 and opcode == 0:
                    callback = struct.unpack('<I', body)[0]
                    client.sendall(boot_screen.message(callback, 0, struct.pack('<I', 0)))
                elif obj == 2 and opcode == 0:  # wl_registry.bind
                    length = struct.unpack_from('<I', body, 4)[0]
                    interface = body[8:7 + length].decode()
                    bound[interface] = struct.unpack_from('<I', body, 8 + length + (-length % 4) + 4)[0]
                elif obj == bound.get('zwlr_layer_shell_v1') and opcode == 0:
                    layer, _, self.output, self.layer_kind = struct.unpack_from('<IIII', body)
                elif layer and obj != layer and opcode == 6 and not getattr(self, 'configured', False):
                    # The first surface commit asks to be configured.
                    if self.close_first:
                        self.close_first = False
                        client.sendall(boot_screen.message(layer, 1))
                        layer = None
                    else:
                        self.configured = True
                        client.sendall(boot_screen.message(layer, 0, struct.pack('<III', 77, self.width, 480)))
                elif obj == layer and opcode == 6:
                    self.acked = struct.unpack('<I', body)[0]

    def close(self):
        self.listener.close()


def arguments(directory, limit=30.0):
    return argparse.Namespace(art=str(directory / 'art.raw'), runtime_dir=str(directory),
                              seconds_file=str(directory / 'seconds'), limit=limit,
                              relative=False, no_framebuffer=True, model_file=str(directory / 'model'))


class Clock:
    """Boot time that moves only as the screen waits, and acts at chosen moments."""

    def __init__(self, at=()):
        self.time = 5.0
        self.at = sorted(at, key=lambda item: item[0])

    def __call__(self):
        return self.time

    def sleep(self, seconds):
        self.time += seconds
        while self.at and self.at[0][0] <= self.time:
            self.at.pop(0)[1]()


class RG34XXSPDisplayTests(unittest.TestCase):
    def test_main_detects_native_model_and_rejects_unknown_before_rendering(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name);args=arguments(root)
            model=Path(args.model_file)
            model.write_bytes(b'Anbernic RG34XX-SP\0')
            with mock.patch.object(boot_screen.argparse.ArgumentParser,'parse_args',return_value=args), mock.patch.object(boot_screen,'run') as run:
                boot_screen.main()
                self.assertEqual(run.call_args.args[0].profile,'rg34xxsp')

    def test_rg34xxsp_overlay_requests_native_width_and_height(self):
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            raw=boot_splash.payload(ROOT,model='rg34xxsp')['splash-32.raw']
            (root/'art.raw').write_bytes(raw)
            compositor=FakeCompositor(root/'wayland-1',width=720)
            self.addCleanup(compositor.close)
            args=arguments(root);args.profile='rg34xxsp'
            ready=root/'cubby-ui-ready';clock=Clock([(9,ready.touch)])
            def waited(r,w,x,timeout):
                clock.sleep(timeout)
                return REAL_SELECT(r,w,x,.01)
            with mock.patch.object(boot_screen.select,'select',waited):
                self.assertTrue(boot_screen.run(args,now=clock,sleep=clock.sleep))
            buffers=[struct.unpack('<IiiiiI',body) for _,op,body in compositor.requests
                     if op==0 and len(body)==24 and body[12:16]==struct.pack('<i',480)]
            self.assertEqual(buffers[0][2:5],(720,480,2880))
            self.assertEqual(set(mmap.mmap(compositor.pool,len(raw))[3::4]),{255})
            damage = {struct.unpack('<iiii', body) for _, opcode, body in compositor.requests
                      if opcode == 2 and len(body) == 16}
            self.assertIn(boot_screen.BAR_BOX, damage)
            self.assertTrue(damage & set(boot_screen.RG34XXSP_STARS))


    def tearDown(self):
        if hasattr(boot_screen, 'configure_display'): boot_screen.configure_display('rg353v')

    def test_native_art_stars_bar_and_framebuffer_use_720_geometry(self):
        boot_screen.configure_display('rg34xxsp')
        raw = boot_splash.payload(ROOT, model='rg34xxsp')['splash-32.raw']
        self.assertEqual(boot_screen.STRIDE, 2880)
        self.assertEqual(boot_screen.BAR_X, 210)
        stars = boot_screen.stars_for(raw)
        self.assertEqual(stars, boot_screen.RG34XXSP_STARS)
        self.assertEqual(list(stars), boot_splash.find_stars(raw, model='rg34xxsp'))
        self.assertGreaterEqual(len(stars), 15)
        self.assertLessEqual(len(stars), 132)  # What the RG353V has always carried.
        self.assertGreaterEqual(sum(y < 120 for _, y, _, _ in stars), 15)
        self.assertEqual(boot_screen.RG34XXSP_STARS_ART_SHA256,
                         (ROOT / 'rocknix/splash/rg34xxsp/splash-32.sha256').read_text().split()[0])
        self.assertNotEqual(stars, tuple((x+40,y,w,h) for x,y,w,h in boot_screen.STARS))
        # A matching hash only activates the table for its own panel/model.
        self.assertEqual(boot_screen.stars_for(TwinkleTests.REAL_RAW), ())
        self.assertEqual(boot_screen.stars_for(raw[:-1] + b'!'), ())
        boot_screen.configure_display('rg353v')
        self.assertEqual(boot_screen.stars_for(raw), ())
        self.assertEqual(boot_screen.stars_for(TwinkleTests.REAL_RAW), boot_screen.STARS)
        boot_screen.configure_display('rg34xxsp')
        art = boot_screen.opaque(raw)
        for x, y, width, height in stars:
            self.assertLessEqual(x + width, 720)
            self.assertLess(y + height, 300)
            self.assertFalse(x + width > 225 and x < 485 and y + height > 120, 'on handheld/orbits')
            star = boot_screen.Star(art, (x, y, width, height))
            for row, (offset, pixels) in enumerate(star.at(boot_screen.TWINKLE_REST)):
                self.assertEqual(offset, (y + row) * 2880 + x * 4)
                self.assertEqual(pixels, art[offset:offset + width * 4])
            for _, pixels in star.at(0):
                self.assertEqual(set(pixels[3::4]), {255})
        for index, (x, y, width, height) in enumerate(stars):
            for other_x, other_y, other_width, other_height in stars[index + 1:]:
                self.assertFalse(x < other_x + other_width and other_x < x + width
                                 and y < other_y + other_height and other_y < y + height)
        bar = boot_screen.Bar(boot_screen.opaque(raw))
        self.assertEqual(bar.at(10)[3][0], 453*2880+210*4)
        with tempfile.TemporaryDirectory() as name:
            root=Path(name)
            for key,value in {'virtual_size':'720,480','bits_per_pixel':'32','stride':'2880','pan':'0,0','rotate':'0'}.items():
                (root/key).write_text(value)
            device=root/'fb';device.write_bytes(bytes(len(raw)))
            fb=boot_screen.Framebuffer(device,root);fb.show(raw);fb.close()
            self.assertEqual(device.read_bytes(),raw)
            (root/'stride').write_text('2560')
            with self.assertRaises(ValueError): boot_screen.Framebuffer(device,root)
        with self.assertRaises(ValueError): boot_screen.configure_display('unknown')

    def test_sparse_pixel_art_twinkle_changes_only_star_pixels(self):
        boot_screen.configure_display('rg34xxsp')
        raw = boot_splash.payload(ROOT, model='rg34xxsp')['splash-32.raw']
        art = boot_screen.opaque(raw)
        allowed = {((y + dy) * 720 + x + dx) * 4
                   for x, y, width, height in boot_screen.stars_for(raw)
                   for dy in range(height) for dx in range(width)}
        twinkle = boot_screen.Twinkle(art, boot_screen.stars_for(raw))
        frame = bytearray(art)
        for elapsed in (.3, 1.1, 2.7, 4.2):
            rows, boxes = twinkle.at(elapsed)
            for offset, pixels in rows:
                frame[offset:offset + len(pixels)] = pixels
            changed = {offset for offset in range(0, len(art), 4)
                       if frame[offset:offset + 4] != art[offset:offset + 4]}
            self.assertTrue(changed, 'star damage must actually change visible pixels')
            self.assertTrue(changed <= allowed, 'twinkle changed non-star artwork')
            self.assertTrue(any(offset // 2880 < 120 for offset in changed), 'top stars stayed still')
            self.assertEqual(set(frame[3::4]), {255})

    def test_native_art_progress_and_twinkle_animate_before_wayland(self):
        boot_screen.configure_display('rg34xxsp')
        raw = boot_splash.payload(ROOT, model='rg34xxsp')['splash-32.raw']
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'art.raw').write_bytes(raw)
            args = arguments(root); args.profile = 'rg34xxsp'; args.no_framebuffer = False
            ready = root / 'cubby-ui-ready'; clock = Clock([(9, ready.touch)])
            framebuffer = mock.Mock()
            with mock.patch.object(boot_screen, 'Framebuffer', return_value=framebuffer), \
                 mock.patch.object(boot_screen, 'unbind_text_console'):
                self.assertTrue(boot_screen.run(args, now=clock, sleep=clock.sleep))
            framebuffer.show.assert_called_once_with(boot_screen.opaque(raw))
            drawn = dict(row for call in framebuffer.draw.call_args_list for row in call.args[0])
            self.assertTrue(set(drawn) & {(y * 720 + x) * 4 for x, y, _, _ in boot_screen.RG34XXSP_STARS})
            offset, pixels = boot_screen.Bar(boot_screen.opaque(raw)).at(300)[3]
            self.assertEqual(drawn[offset], pixels)
            framebuffer.close.assert_called_once()


class ProgressTests(unittest.TestCase):
    def test_progress_rises_and_only_ready_completes_it(self):
        values = [boot_screen.fraction_at(second, 28) for second in range(0, 400)]
        self.assertEqual(values, sorted(values))
        self.assertAlmostEqual(boot_screen.fraction_at(28, 28), .9)
        self.assertLess(values[-1], 1)

    def test_bar_is_lit_up_to_the_filled_width_over_darkened_art(self):
        bar = boot_screen.Bar(ART)
        rows = bar.at(10)
        self.assertEqual(len(rows), boot_screen.BAR_H)
        offset, pixels = rows[3]
        self.assertEqual(offset, (boot_screen.BAR_Y + 3) * boot_screen.STRIDE + boot_screen.BAR_X * 4)
        self.assertEqual(len(pixels), boot_screen.BAR_W * 4)
        self.assertEqual(pixels[:40], FILL_PIXEL * 10)
        self.assertEqual(pixels[40:43], bytes(value // 3 for value in ART[offset + 40:offset + 43]))
        self.assertEqual(pixels[43], 255)
        self.assertEqual(bar.at(boot_screen.BAR_W)[3][1], FILL_PIXEL * boot_screen.BAR_W)
        self.assertNotIn(FILL_PIXEL, bar.at(0)[3][1][:4])

    def test_bar_keeps_rounded_corners_at_every_width(self):
        for filled in (0, 1, 150, boot_screen.BAR_W):
            top = boot_screen.Bar(ART).at(filled)[0]
            self.assertEqual(top[0], boot_screen.BAR_Y * boot_screen.STRIDE + (boot_screen.BAR_X + 1) * 4)
            self.assertEqual(len(top[1]), (boot_screen.BAR_W - 2) * 4)


class TwinkleTests(unittest.TestCase):
    REAL_RAW = (ROOT / 'rocknix/splash/splash-32.raw').read_bytes()
    REAL_ART = boot_screen.opaque(REAL_RAW)

    def test_star_table_matches_the_checked_in_art(self):
        checksum = (ROOT / 'rocknix/splash/splash-32.sha256').read_text().split()[0]
        self.assertEqual(boot_screen.STARS_ART_SHA256, checksum,
                         'Art changed: run rocknix/boot_splash.py stars rocknix/splash/splash-32.raw')
        self.assertEqual(list(boot_screen.STARS), boot_splash.find_stars(self.REAL_RAW))
        self.assertGreater(len(boot_screen.STARS), 50)

    def test_cards_with_the_older_art_keep_their_stars(self):
        # /flash is outside updates, so a card keeps the picture it was made with.
        older = {'8e63b06b54ea253f5216037b3e7ee9c2522b7bd33c3eee51d7fc2c634402c5cc': 132,
                 'c1a68e7d434448ea30bdd82cd71993991c7b126d64920d8f1d327a31f7655c4f': 32}
        self.assertEqual({digest: len(stars) for digest, stars in boot_screen.OLDER_STARS.items()}, older)

    def test_stars_stay_in_the_sky_and_apart(self):
        stars = boot_screen.STARS
        for x, y, width, height in stars:
            self.assertLessEqual(x + width, boot_screen.WIDTH)
            self.assertLess(y + height, boot_screen.BAR_Y)
            self.assertFalse(x + width > 417 and x < 586 and y + height > 116, 'on the handheld')
            self.assertFalse(x + width > 54 and x < 400 and y + height > 144, 'on the wordmark')
        for index, (x, y, width, height) in enumerate(stars):
            for other_x, other_y, other_width, other_height in stars[index + 1:]:
                self.assertFalse(x < other_x + other_width and other_x < x + width
                                 and y < other_y + other_height and other_y < y + height)

    def test_other_art_stays_still(self):
        self.assertEqual(boot_screen.stars_for(self.REAL_RAW), boot_screen.STARS)
        self.assertEqual(boot_screen.stars_for(ART), ())
        twinkle = boot_screen.Twinkle(boot_screen.opaque(ART), boot_screen.stars_for(ART))
        self.assertEqual(twinkle.at(3.0), ([], []))

    def test_every_star_rests_at_the_exact_art_and_fades_opaque(self):
        for box in boot_screen.STARS:
            star = boot_screen.Star(self.REAL_ART, box)
            for offset, pixels in star.at(boot_screen.TWINKLE_REST):
                self.assertEqual(pixels, self.REAL_ART[offset:offset + len(pixels)])
            # Alpha must stay set: anything else would show the window underneath.
            for _, pixels in star.at(0):
                self.assertEqual(set(pixels[3::4]), {255})
            for _, pixels in star.at(boot_screen.TWINKLE_LEVELS - 1):
                self.assertEqual(set(pixels[3::4]), {255})
            self.assertNotEqual(star.at(0), star.at(boot_screen.TWINKLE_REST))

    def test_a_fading_star_leaves_the_sky_around_it_alone(self):
        x, y, width, height = box = max(boot_screen.STARS, key=lambda star: star[2] * star[3])
        star = boot_screen.Star(self.REAL_ART, box)
        offset, pixels = star.at(0)[0]
        original = self.REAL_ART[offset:offset + len(pixels)]
        # The top row of a box is bare sky beside the star's top point.
        changes = [abs(a - b) for a, b in zip(pixels, original)]
        self.assertLessEqual(sorted(changes)[len(changes) // 2], 2)

    def test_twinkles_rise_and_fall_and_stars_keep_their_own_time(self):
        for index in (0, 7, 42):
            values = [boot_screen.twinkle_at(index, second / 10) for second in range(200)]
            self.assertAlmostEqual(max(values), boot_screen.TWINKLE_FLARE, places=1)
            self.assertAlmostEqual(min(values), boot_screen.TWINKLE_DIM, places=1)
            self.assertIn(1.0, values)
            self.assertTrue(all(abs(a - b) < .5 for a, b in zip(values, values[1:])), 'a smooth fade')
        rest = (1 - boot_screen.TWINKLE_DIM) / (boot_screen.TWINKLE_FLARE - boot_screen.TWINKLE_DIM)
        self.assertAlmostEqual(rest * (boot_screen.TWINKLE_LEVELS - 1), boot_screen.TWINKLE_REST)
        self.assertEqual(boot_screen.twinkle_level(1.0), boot_screen.TWINKLE_REST)
        self.assertEqual(boot_screen.twinkle_level(boot_screen.TWINKLE_DIM), 0)
        self.assertEqual(boot_screen.twinkle_level(boot_screen.TWINKLE_FLARE), boot_screen.TWINKLE_LEVELS - 1)
        at_once = [sum(boot_screen.twinkle_at(index, moment) < 1 for index in range(len(boot_screen.STARS)))
                   for moment in range(40)]
        self.assertTrue(all(0 < count < len(boot_screen.STARS) * .7 for count in at_once), at_once)

    def test_draws_only_the_stars_that_changed(self):
        twinkle = boot_screen.Twinkle(self.REAL_ART, boot_screen.STARS)
        rows, boxes = twinkle.at(10.0)
        self.assertTrue(boxes)
        self.assertLess(len(boxes), len(boot_screen.STARS))
        self.assertEqual(twinkle.at(10.0), ([], []))
        twinkle.forget()
        self.assertEqual(len(twinkle.at(10.0)[1]), len(boxes))


class FramebufferTests(unittest.TestCase):
    def sysfs(self, root, **overrides):
        values = {'virtual_size': '640,480', 'bits_per_pixel': '32', 'stride': '2560', 'pan': '0,0', 'rotate':'0'}
        for name, value in (values | overrides).items():
            (root / name).write_text(value + '\n')
        return root

    def test_writes_art_and_bar_to_the_framebuffer(self):
        with tempfile.TemporaryDirectory() as name:
            root = self.sysfs(Path(name))
            device = root / 'fb0'
            device.write_bytes(bytes(len(ART)))
            fb = boot_screen.Framebuffer(device, root)
            fb.show(ART)
            self.assertEqual(device.read_bytes(), ART)
            rows = boot_screen.Bar(ART).at(50)
            fb.draw(rows)
            fb.close()
            offset, pixels = rows[2]
            self.assertEqual(device.read_bytes()[offset:offset + len(pixels)], pixels)

    def test_refuses_any_other_layout(self):
        for overrides in ({'rotate': '1'}, {'bits_per_pixel': '16'}, {'stride': '1280'}, {'pan': '0,480'}, {'virtual_size': '640,960'}):
            with tempfile.TemporaryDirectory() as name:
                root = self.sysfs(Path(name), **overrides)
                (root / 'fb0').write_bytes(b'')
                with self.assertRaisesRegex(ValueError, 'Unsupported'):
                    boot_screen.Framebuffer(root / 'fb0', root)

    def test_unbinds_only_the_framebuffer_console(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for console, label in (('vtcon0', '(S) dummy device'), ('vtcon1', '(M) frame buffer device')):
                (root / console).mkdir()
                (root / console / 'name').write_text(label + '\n')
                (root / console / 'bind').write_text('1\n')
            boot_screen.unbind_text_console(root)
            self.assertEqual((root / 'vtcon0/bind').read_text(), '1\n')
            self.assertEqual((root / 'vtcon1/bind').read_text(), '0\n')


class OverlayTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        (self.directory / 'art.raw').write_bytes(ART)

    def run_screen(self, compositor, clock, limit=30.0):
        def waited(rlist, wlist, xlist, timeout):
            clock.sleep(timeout)
            return REAL_SELECT(rlist, wlist, xlist, 0.01)
        with mock.patch.object(boot_screen.select, 'select', waited):
            return boot_screen.run(arguments(self.directory, limit), now=clock, sleep=clock.sleep)

    def test_overlay_covers_the_screen_until_the_hub_paints(self):
        compositor = FakeCompositor(self.directory / 'wayland-1')
        self.addCleanup(compositor.close)
        ready = self.directory / 'cubby-ui-ready'
        self.assertTrue(self.run_screen(compositor, Clock([(9, ready.touch)])))
        self.assertEqual(compositor.layer_kind, boot_screen.OVERLAY_LAYER)
        self.assertEqual(compositor.acked, 77)
        pixels = mmap.mmap(compositor.pool, len(ART))
        filled = boot_screen.Bar(boot_screen.opaque(ART)).at(boot_screen.BAR_W)[3]
        self.assertEqual(pixels[filled[0]:filled[0] + len(filled[1])], filled[1])
        self.assertEqual(pixels[:4096], boot_screen.opaque(ART)[:4096])
        self.assertEqual(set(pixels[3:4096:4]), {255})
        # The buffer format must have alpha: an opaque overlay stops the hub painting.
        buffers = [struct.unpack('<IiiiiI', body) for _, opcode, body in compositor.requests
                   if opcode == 0 and len(body) == 24 and body[12:16] == struct.pack('<i', boot_screen.HEIGHT)]
        self.assertEqual(len(buffers), 1)
        self.assertEqual(buffers[0][5], boot_screen.ARGB8888)
        self.assertEqual(boot_screen.ARGB8888, 0)
        # An empty input region, so controls reach the hub underneath.
        kinds = [(opcode, body) for _, opcode, body in compositor.requests if opcode == 5 and len(body) == 4]
        self.assertTrue(kinds)
        self.assertGreater(float((self.directory / 'seconds').read_text()), 8)

    def test_overlay_redraws_the_stars_it_changes(self):
        real = (ROOT / 'rocknix/splash/splash-32.raw').read_bytes()
        (self.directory / 'art.raw').write_bytes(real)
        compositor = FakeCompositor(self.directory / 'wayland-1')
        self.addCleanup(compositor.close)
        ready = self.directory / 'cubby-ui-ready'
        self.assertTrue(self.run_screen(compositor, Clock([(9, ready.touch)])))
        damage = {struct.unpack('<iiii', body) for _, opcode, body in compositor.requests
                  if opcode == 2 and len(body) == 16}
        self.assertIn(boot_screen.BAR_BOX, damage)
        self.assertTrue(damage & set(boot_screen.STARS))
        pixels = mmap.mmap(compositor.pool, len(real))
        self.assertNotEqual(bytes(pixels), boot_screen.opaque(real))
        self.assertEqual(set(pixels[3::4]), {255})

    def test_connects_again_if_no_output_was_ready(self):
        compositor = FakeCompositor(self.directory / 'wayland-1', close_first=True)
        self.addCleanup(compositor.close)
        ready = self.directory / 'cubby-ui-ready'
        self.assertTrue(self.run_screen(compositor, Clock([(12, ready.touch)])))
        self.assertEqual(compositor.connections, 2)
        self.assertEqual(compositor.acked, 77)

    def test_a_hub_that_never_paints_still_reveals_recovery(self):
        compositor = FakeCompositor(self.directory / 'wayland-1')
        self.addCleanup(compositor.close)
        self.assertFalse(self.run_screen(compositor, Clock(), limit=8))
        self.assertFalse((self.directory / 'seconds').exists())

    def test_uses_the_last_boots_time_for_the_estimate(self):
        (self.directory / 'seconds').write_text('40.0\n')
        ready = self.directory / 'cubby-ui-ready'
        drawn = []
        real = boot_screen.Bar.at
        with mock.patch.object(boot_screen.Bar, 'at', lambda bar, filled: drawn.append(filled) or real(bar, filled)):
            clock = Clock([(20, ready.touch)])
            boot_screen.run(arguments(self.directory), now=clock, sleep=clock.sleep)
        self.assertLessEqual(max(drawn[:-1]), round(boot_screen.BAR_W * .9 * 20.2 / 40))
        self.assertEqual(drawn[-1], boot_screen.BAR_W)

    def test_runs_without_art_rather_than_failing_boot(self):
        (self.directory / 'art.raw').unlink()
        args = arguments(self.directory)
        (self.directory/'model').write_bytes(b'Anbernic RG353V\0')
        with mock.patch.object(boot_screen.argparse.ArgumentParser, 'parse_args', return_value=args):
            boot_screen.main()


class InstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.storage = Path(temporary.name) / 'storage'
        (self.storage / '.config/system.d').mkdir(parents=True)

    def test_installs_the_unit_and_repeats_harmlessly(self):
        for _ in range(2):
            network.install_boot_screen(ROOT, storage=self.storage)
            system = self.storage / '.config/system.d'
            self.assertEqual((system / network.BOOT_SCREEN_UNIT).read_bytes(),
                             (BUNDLE / network.BOOT_SCREEN_UNIT).read_bytes())
            self.assertEqual(os.readlink(system / 'sysinit.target.wants' / network.BOOT_SCREEN_UNIT),
                             '../' + network.BOOT_SCREEN_UNIT)

    def test_replaces_an_older_unit(self):
        unit = self.storage / '.config/system.d' / network.BOOT_SCREEN_UNIT
        unit.write_text('hand-installed prototype')
        network.install_boot_screen(ROOT, storage=self.storage)
        self.assertEqual(unit.read_bytes(), (BUNDLE / network.BOOT_SCREEN_UNIT).read_bytes())

    def release_script(self, root):
        script = root / 'cubby/releases/app-1/app/rocknix/network.py'
        script.parent.mkdir(parents=True)
        script.write_text('')
        return script

    def test_waits_for_the_release_to_pass_its_trial(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name).resolve()
            script = self.release_script(root)
            pending = root / 'cubby/updates/pending.json'
            pending.parent.mkdir()
            pending.write_text('{}')
            installs = []
            network.install_boot_screen_once_confirmed(
                script, sleep=lambda seconds: (self.assertEqual(installs, []), pending.unlink()),
                install=lambda app, storage: installs.append((app, storage)))
            self.assertEqual(installs, [(root / 'cubby/releases/app-1/app', root)])

    def test_a_failed_install_never_breaks_the_helper(self):
        with tempfile.TemporaryDirectory() as name:
            script = self.release_script(Path(name).resolve())
            network.install_boot_screen_once_confirmed(script, install=mock.Mock(side_effect=OSError('read-only')))

    def test_does_nothing_outside_an_installed_release(self):
        install = mock.Mock()
        network.install_boot_screen_once_confirmed(ROOT / 'rocknix/network.py', install=install)
        install.assert_not_called()


class ReleaseTests(unittest.TestCase):
    def test_update_packages_carry_the_boot_screen(self):
        for name in ('boot-screen.py', network.BOOT_SCREEN_UNIT):
            path = f'{network.BOOT_SCREEN_BUNDLE}/{name}'
            self.assertTrue((ROOT / path).is_file())
            self.assertEqual(update_release.app_path(path), path)

    def test_platform_package_carries_the_boot_screen(self):
        named = {name for name, _ in update_release.platform_entries(ROOT)}
        for name in ('boot-screen.py', network.BOOT_SCREEN_UNIT):
            self.assertIn(f'{network.BOOT_SCREEN_BUNDLE}/{name}', named)

    def test_unit_runs_from_the_current_release_and_stays_out_of_recovery(self):
        unit = (BUNDLE / network.BOOT_SCREEN_UNIT).read_text()
        self.assertIn('/storage/cubby/current/app/runtime/native/rg353v/boot-screen/boot-screen.py', unit)
        self.assertIn('ConditionPathExists=!/flash/CUBBY-DISABLED', unit)
        self.assertIn('ConditionPathExists=!/storage/cubby/DISABLED', unit)
        self.assertIn('Restart=no', unit)


class StartupClocksTests(unittest.TestCase):
    def make_sysfs(self, root, *, max_freq='1416000', boost='0', cpu_gov='ondemand',
                   gpu_gov='simple_ondemand', temp='42000', with_gpu=True):
        cpu = root / boot_screen.StartupClocks.CPU_DIR
        cpu.mkdir(parents=True)
        (cpu / 'scaling_max_freq').write_text(max_freq + '\n')
        (cpu / 'boost').write_text(boost + '\n')
        (cpu / 'scaling_governor').write_text(cpu_gov + '\n')
        if with_gpu:
            gpu = root / boot_screen.StartupClocks.GPU_DIR
            gpu.mkdir(parents=True)
            (gpu / 'available_governors').write_text('userspace powersave performance simple_ondemand\n')
            (gpu / 'governor').write_text(gpu_gov + '\n')
        thermal = root / boot_screen.StartupClocks.THERMAL
        thermal.parent.mkdir(parents=True)
        thermal.write_text(temp + '\n')
        (root / 'run/rocknix').mkdir(parents=True)
        return cpu, (root / boot_screen.StartupClocks.GPU_DIR) if with_gpu else None, thermal

    def test_boosts_cpu_and_panfrost_reasserts_after_autostart_and_restores_at_ui_ready(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            # H700 kernel boots on 'performance'; ROCKNIX autostart writes 'ondemand' at start.games.
            cpu, gpu, _ = self.make_sysfs(root, cpu_gov='performance')
            clocks = boot_screen.StartupClocks(root, limit=30.0)
            self.assertTrue(clocks.enter())
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'performance')
            self.assertEqual((gpu / 'governor').read_text().strip(), 'performance')
            self.assertTrue((root / boot_screen.StartupClocks.LOCK).is_file())
            # A second claim while active is refused.
            self.assertFalse(boot_screen.StartupClocks(root, limit=30.0).enter())
            # ROCKNIX autostart transitions CPU to ondemand when touching start.games; capture & reassert once.
            (cpu / 'scaling_governor').write_text('ondemand\n')
            (root / boot_screen.StartupClocks.START_GAMES).touch()
            clocks.tick(16.3, finished=False)
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'performance')
            self.assertEqual(clocks.cpu_prev, 'ondemand')
            self.assertTrue(clocks.reasserted)
            # Only one reassert is permitted so manual later changes are respected.
            (cpu / 'scaling_governor').write_text('powersave\n')
            clocks.tick(17.0, finished=False)
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'powersave')
            (cpu / 'scaling_governor').write_text('performance\n')
            # UI ready restores ROCKNIX's steady-state governors and removes the lock.
            clocks.tick(17.5, finished=True)
            self.assertFalse(clocks.active)
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'ondemand')
            self.assertEqual((gpu / 'governor').read_text().strip(), 'simple_ondemand')
            self.assertFalse((root / boot_screen.StartupClocks.LOCK).exists())

    def test_restores_on_thermal_or_timeout_and_refuses_unsafe_hardware_state(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            cpu, gpu, thermal = self.make_sysfs(root)
            # Thermal ceiling restores immediately.
            clocks = boot_screen.StartupClocks(root, limit=30.0)
            self.assertTrue(clocks.enter())
            thermal.write_text('60000\n')
            clocks.tick(12.0, finished=False)
            self.assertFalse(clocks.active)
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'ondemand')
            self.assertEqual((gpu / 'governor').read_text().strip(), 'simple_ondemand')
            # Refuses entry at >= 60C, non-1416000 max freq, boost != 0, or pre-existing symlink lock.
            self.assertFalse(boot_screen.StartupClocks(root, limit=30.0).enter())
            thermal.write_text('40000\n')
            (cpu / 'scaling_max_freq').write_text('1512000\n')
            self.assertFalse(boot_screen.StartupClocks(root, limit=30.0).enter())
            (cpu / 'scaling_max_freq').write_text('1416000\n')
            (cpu / 'boost').write_text('1\n')
            self.assertFalse(boot_screen.StartupClocks(root, limit=30.0).enter())
            (cpu / 'boost').write_text('0\n')
            (root / boot_screen.StartupClocks.LOCK).symlink_to('dangling')
            self.assertFalse(boot_screen.StartupClocks(root, limit=30.0).enter())
            (root / boot_screen.StartupClocks.LOCK).unlink()
            # Timeout restores cleanly even when GPU devfreq is absent.
            for child in gpu.iterdir():
                child.unlink()
            gpu.rmdir()
            clocks = boot_screen.StartupClocks(root, limit=20.0)
            self.assertTrue(clocks.enter())
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'performance')
            clocks.tick(20.1, finished=False)
            self.assertFalse(clocks.active)
            self.assertEqual((cpu / 'scaling_governor').read_text().strip(), 'ondemand')


if __name__ == '__main__':
    unittest.main()
