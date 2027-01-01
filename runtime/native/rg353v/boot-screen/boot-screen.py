#!/usr/bin/python3
"""Hold Cubby's boot art on screen, with a progress bar, until the hub has painted.

Nothing else draws between the early splash and the hub, so without this the
handheld shows black, then a white window. Two surfaces cover that time:

- Before Sway: the kernel framebuffer. The text console is unbound first, because
  systemd's console reset and ROCKNIX's boot messages would otherwise wipe the art.
- Once Sway runs: an overlay layer surface above every window, so Cog's blank
  window never shows. The overlay takes no input and is gone when this exits.

The stars twinkle on both surfaces. Each one is a few small rows redrawn from levels
worked out once at the start, so the animation costs little while the system boots.

Stdlib only: it runs on the host, outside the chroot, early in boot. Any failure
just leaves the screen to whatever is underneath. It must never hold up boot.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager, ExitStack
import hashlib
import math
import mmap
import os
from pathlib import Path
import re
import select
import socket
import stat
import struct
import sys
import tempfile
import time

WIDTH, HEIGHT = 640, 480
STRIDE = WIDTH * 4
BAR_X, BAR_Y, BAR_W, BAR_H = 170, 450, 300, 8
FILL = (0x45, 0xbb, 0xff)  # BGR of the hub's yellow, matching the pixel byte order.
# A format with alpha, on purpose. Sway stops sending frame callbacks to windows
# under an opaque surface, and then the hub never gets far enough to report it
# has painted, so this would wait for a signal it was itself preventing.
ARGB8888 = 0
OVERLAY_LAYER = 3
DEFAULT_SECONDS = 28.0  # Measured kernel start to hub paint on an RG353V.
FRAME_SECONDS = 0.05
BAR_BOX = (BAR_X, BAR_Y, BAR_W, BAR_H)

# The art lives on /flash, outside updates, so a device can hold art other than this.
# The stars below only fit this exact art. Other art just stays still.
# Both come from `rocknix/boot_splash.py stars rocknix/splash/splash-32.raw`.
STARS_ART_SHA256 = '319555f5e52427a2ef250454017f0b91ffa5d329fdb12079932215ef8b9fcdb4'
STARS = (
    (200, 5, 5, 5), (396, 5, 5, 5), (508, 6, 4, 4), (113, 7, 4, 4), (56, 8, 4, 4),
    (457, 8, 4, 4), (172, 10, 7, 7), (569, 10, 7, 7), (265, 11, 5, 4), (356, 11, 7, 8),
    (146, 13, 4, 4), (605, 15, 4, 5), (203, 16, 37, 37), (90, 17, 7, 8), (303, 17, 5, 5),
    (496, 17, 5, 5), (5, 18, 6, 5), (249, 18, 4, 4), (589, 19, 4, 4), (43, 20, 5, 5),
    (384, 21, 5, 5), (447, 21, 5, 5), (539, 22, 5, 4), (587, 23, 37, 37), (329, 27, 4, 4),
    (470, 27, 6, 6), (280, 30, 5, 5), (113, 33, 4, 4), (156, 34, 4, 4), (411, 34, 13, 13),
    (1, 36, 5, 5), (59, 36, 5, 5), (20, 38, 38, 38), (576, 39, 4, 4), (126, 40, 12, 12),
    (518, 40, 12, 12), (262, 41, 4, 5), (360, 45, 5, 5), (391, 46, 4, 4), (170, 50, 4, 4),
    (282, 50, 3, 4), (311, 50, 7, 6), (336, 50, 4, 5), (490, 50, 4, 4), (556, 50, 5, 4),
    (95, 55, 4, 4), (446, 55, 5, 5), (13, 57, 4, 4), (71, 57, 5, 4), (191, 57, 5, 5),
    (399, 61, 5, 5), (586, 61, 4, 5), (234, 63, 4, 4), (291, 63, 5, 5), (541, 63, 3, 4),
    (474, 67, 4, 4), (151, 68, 5, 5), (261, 68, 11, 10), (114, 70, 5, 5), (207, 70, 4, 4),
    (579, 72, 6, 5), (79, 73, 4, 5), (420, 73, 4, 4), (506, 73, 5, 5), (347, 76, 5, 5),
    (21, 78, 4, 3), (7, 79, 4, 3), (179, 79, 4, 4), (546, 79, 5, 5), (228, 81, 6, 6),
    (442, 81, 7, 7), (314, 83, 6, 5), (344, 83, 36, 35), (606, 83, 5, 5), (199, 84, 4, 4),
    (90, 86, 12, 12), (484, 86, 4, 4), (131, 88, 4, 4), (393, 89, 4, 4), (501, 95, 4, 4),
    (23, 96, 5, 4), (620, 106, 4, 4), (13, 118, 5, 5), (26, 130, 7, 6), (630, 130, 7, 6),
    (9, 143, 5, 5), (603, 144, 6, 5), (28, 169, 5, 4), (0, 170, 7, 12), (626, 174, 5, 5),
    (608, 179, 5, 5), (23, 218, 5, 5), (608, 225, 5, 5), (0, 233, 5, 5), (638, 259, 2, 7),
    (619, 264, 5, 5), (8, 269, 5, 5),
)
# Native 3:2 RG34XXSP art; never offset the RG353V table onto a different composition.
RG34XXSP_STARS_ART_SHA256 = 'edcb3d8865dc87a46f1a7a119d3fc9727747ad0b7b0ad7a71b21674b73e03eb6'
RG34XXSP_STARS = (
    (240, 5, 5, 5), (436, 5, 5, 5), (548, 6, 4, 4), (153, 7, 4, 4), (12, 8, 4, 5),
    (96, 8, 4, 4), (497, 8, 4, 4), (212, 10, 7, 7), (609, 10, 7, 7), (305, 11, 5, 4),
    (396, 11, 7, 8), (186, 13, 4, 4), (645, 15, 4, 5), (243, 16, 37, 37), (130, 17, 7, 8),
    (343, 17, 5, 5), (536, 17, 5, 5), (698, 17, 5, 5), (45, 18, 6, 5), (289, 18, 4, 4),
    (629, 19, 4, 4), (83, 20, 5, 5), (424, 21, 5, 5), (487, 21, 5, 5), (579, 22, 5, 4),
    (647, 23, 37, 37), (23, 26, 5, 4), (369, 27, 4, 4), (510, 27, 6, 6), (320, 30, 5, 5),
    (153, 33, 4, 4), (196, 34, 4, 4), (451, 34, 13, 13), (98, 36, 6, 5), (46, 38, 38, 38),
    (616, 39, 4, 4), (166, 40, 12, 12), (558, 40, 12, 12), (302, 41, 4, 5), (695, 41, 5, 4),
    (400, 45, 5, 5), (431, 46, 4, 4), (14, 48, 4, 4), (210, 50, 4, 4), (322, 50, 3, 4),
    (351, 50, 7, 6), (376, 50, 4, 5), (530, 50, 4, 4), (596, 50, 5, 4), (135, 55, 4, 4),
    (486, 55, 5, 5), (111, 57, 5, 4), (231, 57, 5, 5), (439, 61, 5, 5), (646, 61, 4, 5),
    (274, 63, 4, 4), (331, 63, 5, 5), (581, 63, 3, 4), (514, 67, 4, 4), (684, 67, 4, 4),
    (191, 68, 5, 5), (301, 68, 11, 10), (700, 68, 7, 7), (23, 70, 7, 7), (154, 70, 5, 5),
    (247, 70, 4, 4), (619, 72, 6, 5), (119, 73, 4, 5), (460, 73, 4, 4), (546, 73, 5, 5),
    (85, 75, 4, 4), (387, 76, 5, 5), (11, 77, 5, 5), (47, 78, 4, 4), (219, 79, 4, 4),
    (586, 79, 5, 5), (268, 81, 6, 6), (482, 81, 7, 7), (354, 83, 6, 5), (384, 83, 36, 35),
    (646, 83, 5, 5), (239, 84, 4, 4), (130, 86, 12, 12), (524, 86, 4, 4), (171, 88, 4, 4),
    (433, 89, 4, 4), (680, 90, 5, 5), (541, 95, 4, 4), (63, 96, 5, 4), (690, 102, 5, 5),
    (35, 106, 6, 5), (660, 106, 4, 4), (704, 110, 4, 5), (12, 117, 4, 5), (53, 118, 5, 5),
    (687, 124, 5, 5), (670, 130, 7, 6), (32, 136, 4, 4), (700, 140, 5, 5), (49, 143, 5, 5),
    (685, 147, 4, 3), (16, 152, 5, 5), (696, 169, 6, 6), (34, 170, 13, 12), (666, 174, 5, 5),
    (648, 179, 5, 5), (13, 190, 4, 5), (685, 195, 10, 11), (33, 201, 5, 4), (63, 218, 5, 5),
    (15, 222, 5, 5), (648, 225, 5, 5), (707, 228, 4, 5), (40, 233, 5, 5), (697, 239, 5, 5),
    (23, 248, 7, 7), (678, 259, 7, 7), (659, 264, 5, 5), (11, 269, 5, 5), (48, 269, 5, 5),
)
# Cards made before the violet lake art keep the picture they were written with, since /flash is outside updates.
# Their stars keep twinkling too.
OLDER_STARS = {
    # RG353V: the orbiting console.
    '8e63b06b54ea253f5216037b3e7ee9c2522b7bd33c3eee51d7fc2c634402c5cc': (
        (536, 7, 4, 3), (89, 8, 4, 4), (282, 10, 3, 4), (385, 10, 6, 7), (477, 10, 7, 7),
        (152, 11, 4, 4), (201, 11, 5, 4), (33, 13, 3, 4), (510, 16, 4, 3), (61, 18, 7, 7),
        (453, 19, 4, 4), (617, 20, 4, 4), (173, 21, 3, 4), (265, 22, 4, 4), (413, 22, 7, 7),
        (497, 22, 4, 3), (585, 23, 10, 9), (131, 24, 9, 8), (106, 27, 3, 3), (536, 27, 4, 4),
        (19, 29, 5, 5), (512, 29, 8, 8), (40, 33, 4, 3), (62, 37, 29, 30), (542, 37, 29, 29),
        (116, 44, 3, 3), (483, 44, 4, 3), (623, 44, 3, 4), (29, 56, 5, 5), (611, 58, 6, 5),
        (503, 68, 4, 3), (18, 70, 4, 4), (122, 71, 4, 4), (580, 72, 4, 4), (105, 75, 4, 3),
        (520, 81, 7, 8), (17, 82, 4, 5), (619, 84, 4, 4), (566, 86, 3, 4), (111, 91, 4, 4),
        (588, 94, 8, 8), (52, 98, 11, 10), (548, 99, 4, 4), (79, 102, 3, 4), (122, 103, 4, 4),
        (20, 105, 4, 4), (516, 105, 4, 3), (106, 113, 8, 8), (528, 115, 10, 11), (558, 119, 3, 3),
        (621, 121, 4, 4), (584, 123, 4, 4), (21, 124, 3, 4), (498, 127, 3, 4), (128, 133, 22, 22),
        (77, 135, 4, 4), (621, 135, 3, 3), (35, 137, 4, 4), (451, 138, 3, 4), (564, 138, 5, 5),
        (180, 139, 3, 4), (609, 143, 4, 3), (95, 147, 5, 5), (437, 148, 4, 3), (472, 148, 18, 17),
        (521, 150, 4, 4), (238, 151, 4, 4), (114, 157, 4, 4), (24, 159, 5, 5), (543, 161, 4, 4),
        (603, 161, 5, 5), (158, 167, 3, 3), (52, 173, 4, 4), (459, 174, 4, 4), (76, 175, 11, 10),
        (577, 179, 12, 11), (509, 181, 3, 4), (527, 182, 4, 4), (618, 185, 4, 4), (555, 188, 4, 3),
        (133, 189, 3, 4), (173, 192, 5, 4), (30, 193, 5, 5), (492, 196, 4, 3), (65, 201, 4, 4),
        (604, 207, 4, 4), (113, 208, 4, 4), (504, 208, 3, 3), (477, 211, 4, 4), (13, 213, 4, 3),
        (56, 217, 4, 4), (171, 218, 4, 4), (414, 218, 8, 8), (567, 218, 5, 5), (142, 221, 3, 4),
        (91, 223, 4, 4), (545, 224, 4, 3), (492, 231, 3, 3), (615, 232, 4, 4), (590, 234, 4, 5),
        (200, 235, 4, 4), (527, 235, 11, 10), (76, 243, 4, 5), (193, 243, 3, 4), (476, 244, 3, 3),
        (117, 247, 10, 10), (36, 251, 4, 4), (553, 251, 3, 3), (507, 255, 4, 4), (487, 260, 3, 4),
        (56, 264, 3, 4), (619, 264, 4, 4), (18, 266, 3, 4), (518, 276, 6, 5), (601, 277, 8, 8),
        (40, 282, 11, 10), (560, 282, 4, 4), (139, 289, 4, 4), (537, 294, 4, 4), (512, 303, 3, 4),
        (66, 306, 5, 4), (28, 309, 3, 4), (605, 314, 4, 5), (572, 317, 4, 5), (495, 319, 10, 10),
        (50, 321, 4, 4), (99, 322, 11, 11), (472, 330, 3, 4), (66, 336, 4, 3), (482, 341, 3, 3),
        (535, 343, 11, 10), (459, 348, 4, 4),
    ),
    # RG34XXSP: the same scene, open.
    'c1a68e7d434448ea30bdd82cd71993991c7b126d64920d8f1d327a31f7655c4f': (
        (219, 17, 5, 4), (603, 17, 4, 4), (131, 19, 5, 5), (473, 19, 4, 4), (523, 23, 10, 10),
        (35, 30, 4, 5), (687, 30, 4, 4), (190, 32, 10, 10), (72, 39, 10, 10), (640, 46, 12, 11),
        (159, 48, 5, 5), (578, 49, 5, 4), (669, 61, 4, 4), (117, 69, 4, 5), (540, 73, 5, 5),
        (50, 74, 4, 4), (598, 88, 4, 5), (145, 91, 10, 10), (671, 105, 5, 4), (24, 107, 4, 5),
        (96, 107, 5, 5), (567, 109, 4, 5), (514, 119, 5, 4), (183, 122, 5, 4), (40, 155, 5, 5),
        (688, 155, 5, 5), (502, 166, 5, 4), (180, 178, 5, 5), (73, 220, 4, 4), (615, 231, 5, 4),
        (694, 250, 5, 4), (589, 281, 4, 5),
    ),
}
TWINKLE_DIM = 0.1  # A star's brightness at the bottom of a twinkle.
TWINKLE_FLARE = 1.45  # And at the top, where it flares brighter than the art.
TWINKLE_LEVELS = 16
TWINKLE_REST = 10  # The level that is the art itself: (1 - DIM) / (FLARE - DIM) * (LEVELS - 1).
TWINKLE_SHARE = 0.5  # How much of its cycle a star spends twinkling. It rests for the rest.
TWINKLE_SKY = 3  # Light this close to the sky would change by one step at most, so it is left alone.
TWINKLE_SOFT = 16  # Light this close to the sky fades less, so a star's box never shows.


def configure_display(profile):
    """Select one known panel before allocating or touching a framebuffer."""
    global WIDTH, STRIDE, BAR_X, BAR_BOX
    if profile not in ('rg353v', 'rg34xxsp'):
        raise ValueError('Unsupported boot screen model')
    WIDTH = 720 if profile == 'rg34xxsp' else 640
    STRIDE = WIDTH * 4
    BAR_X = (WIDTH - BAR_W) // 2
    BAR_BOX = (BAR_X, BAR_Y, BAR_W, BAR_H)


def fraction_at(elapsed, expected):
    """Boot progress. Reaches 90% at the expected time, then creeps without ever finishing."""
    expected = max(expected, 1.0)
    if elapsed <= expected:
        return max(0.0, 0.9 * elapsed / expected)
    return 0.9 + 0.09 * (1 - math.exp((expected - elapsed) / 15))


def opaque(art):
    """The art with every pixel's alpha set. The rasters leave that byte zero."""
    pixels = bytearray(art)
    pixels[3::4] = b'\xff' * (len(pixels) // 4)
    return bytes(pixels)


class Bar:
    """The progress bar composited onto the art, rendered once per row."""

    def __init__(self, art):
        self.rows = []
        for row in range(BAR_H):
            # Rounded ends: the corner pixels stay as bare art.
            inset = 1 if row in (0, BAR_H - 1) else 0
            offset = (BAR_Y + row) * STRIDE + (BAR_X + inset) * 4
            under = art[offset:offset + (BAR_W - inset * 2) * 4]
            track = bytearray(value // 3 for value in under)
            track[3::4] = b'\xff' * (len(track) // 4)
            track = bytes(track)
            self.rows.append((offset, inset, bytes((*FILL, 255)) * (BAR_W - inset * 2), track))

    def at(self, filled):
        """(byte offset, pixels) per row, with the first `filled` pixels lit."""
        rows = []
        for offset, inset, fill, track in self.rows:
            split = max(0, filled - inset) * 4
            rows.append((offset, fill[:split] + track[split:]))
        return rows


def twinkle_at(index, elapsed):
    """A star's brightness, 1 at rest. It fades, then flares, then settles.

    Each has its own pace, so they never pulse together.
    """
    pace = 2.5 + (index * 0.381966 % 1) * 3.0
    phase = (elapsed / pace + index * 0.618034) % 1
    if phase >= TWINKLE_SHARE:
        return 1.0
    swing = math.sin(2 * math.pi * phase / TWINKLE_SHARE)
    return 1 - (1 - TWINKLE_DIM) * swing if swing > 0 else 1 - (TWINKLE_FLARE - 1) * swing


def twinkle_level(brightness):
    return round((brightness - TWINKLE_DIM) / (TWINKLE_FLARE - TWINKLE_DIM) * (TWINKLE_LEVELS - 1))


def stars_for(art):
    """The star boxes, if this is the art they were found in."""
    digest, stars = ((RG34XXSP_STARS_ART_SHA256, RG34XXSP_STARS) if WIDTH == 720
                     else (STARS_ART_SHA256, STARS))
    found = hashlib.sha256(art).hexdigest()
    return stars if found == digest else OLDER_STARS.get(found, ())


class Star:
    """One star's box, with its rows at each brightness worked out the first time they're needed."""

    def __init__(self, art, box):
        x, y, width, height = self.box = box
        self.offsets = [(y + row) * STRIDE + x * 4 for row in range(height)]
        self.rows = [art[offset:offset + width * 4] for offset in self.offsets]
        edge = self.rows[0] + self.rows[-1] + b''.join(row[:4] + row[-4:] for row in self.rows)
        self.sky = [sorted(edge[channel::4])[len(edge) // 8] for channel in range(3)]
        self.cells = [[row[start:start + 4] for start in range(0, len(row), 4)] for row in self.rows]
        self.colours = {pixel for row in self.cells for pixel in row}
        self.lit = max(1, max(pixel[channel] - self.sky[channel] for pixel in self.colours for channel in range(3)))
        self.levels = {}

    def at(self, level):
        if level not in self.levels:
            self.levels[level] = list(zip(self.offsets, self.faded(level)))
        return self.levels[level]

    def faded(self, level):
        """Fade towards the sky around the star, or flare away from it.

        Dim light changes most, so a fading star's points draw in and a flaring star's reach out.
        A fading star takes its dark outline with it. A flare only adds light, so the
        outline and any colour below the sky stay as drawn.
        """
        brightness = TWINKLE_DIM + (TWINKLE_FLARE - TWINKLE_DIM) * level / (TWINKLE_LEVELS - 1)
        sky, lit = self.sky, self.lit
        # The art has few colours, so each is worked out once: this runs while the browser is starting.
        made, keeps = {}, {}
        for pixel in self.colours:
            change = [pixel[channel] - sky[channel] for channel in range(3)]
            strength = max(change) if brightness > 1 else max(map(abs, change))
            if strength <= TWINKLE_SKY:
                continue
            keep = keeps.get(strength)
            if keep is None:
                keep = brightness ** (1 + 2 * (1 - min(strength, lit) / lit))
                keep = keeps[strength] = 1 - min(1, strength / TWINKLE_SOFT) * (1 - keep)
            new = bytearray(pixel)
            for channel in range(3):
                if brightness > 1 and change[channel] <= 0:
                    continue
                new[channel] = min(255, max(0, round(sky[channel] + change[channel] * keep)))
            made[pixel] = bytes(new)
        return [b''.join([made.get(pixel, pixel) for pixel in row]) for row in self.cells]


class Twinkle:
    """The stars, drawn only when one has changed brightness."""

    def __init__(self, art, boxes):
        self.stars = [Star(art, box) for box in boxes]
        self.forget()

    def forget(self):
        """A fresh copy of the art went up, so every star is back to full brightness."""
        self.shown = [TWINKLE_REST] * len(self.stars)

    def at(self, elapsed):
        """(rows, boxes) for the stars that changed since the last call."""
        rows, boxes = [], []
        for index, star in enumerate(self.stars):
            level = twinkle_level(twinkle_at(index, elapsed))
            if self.shown[index] != level:
                self.shown[index] = level
                rows += star.at(level)
                boxes.append(star.box)
        return rows, boxes


class Framebuffer:
    """The kernel framebuffer, written with the same path as the early splash's dd."""

    def __init__(self, device='/dev/fb0', sysfs='/sys/class/graphics/fb0'):
        sys = Path(sysfs)
        if (sys.joinpath('virtual_size').read_text().strip() != f'{WIDTH},{HEIGHT}'
                or sys.joinpath('bits_per_pixel').read_text().strip() != '32'
                or sys.joinpath('stride').read_text().strip() != str(STRIDE)
                or sys.joinpath('pan').read_text().strip() != '0,0'
                or sys.joinpath('rotate').read_text().strip() != '0'):
            raise ValueError('Unsupported framebuffer')
        self.fd = os.open(device, os.O_RDWR)

    def show(self, art):
        if len(art) != STRIDE * HEIGHT:
            raise ValueError('Unexpected framebuffer art size')
        os.pwrite(self.fd, art, 0)

    def draw(self, rows):
        for offset, pixels in rows:
            os.pwrite(self.fd, pixels, offset)

    def close(self):
        os.close(self.fd)


def unbind_text_console(vtconsole='/sys/class/vtconsole'):
    """Stop the text console drawing on the framebuffer. Sway never needs it."""
    for console in Path(vtconsole).glob('vtcon*'):
        if 'frame buffer' in console.joinpath('name').read_text():
            console.joinpath('bind').write_text('0\n')


def message(obj, opcode, args=b''):
    return struct.pack('<IHH', obj, opcode, 8 + len(args)) + args


def wl_string(text):
    data = text.encode() + b'\0'
    return struct.pack('<I', len(data)) + data + b'\0' * (-len(data) % 4)


class Overlay:
    """A minimal Wayland client: one shared-memory overlay surface over the whole output."""

    def __init__(self, path, art):
        self.art = art
        self.runtime_dir = Path(path).parent
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.setblocking(False)
        self.sock.connect(str(path))
        self.incoming = b''
        self.ids = 1
        self.globals = {}
        self.mapped = False
        self.closed = False
        self.layer = None
        self.registry = self.new_id()
        self.sync = self.new_id()
        self.send(message(1, 1, struct.pack('<I', self.registry)))
        self.send(message(1, 0, struct.pack('<I', self.sync)))

    def new_id(self):
        self.ids += 1
        return self.ids

    def send(self, data, fds=()):
        ancillary = [(socket.SOL_SOCKET, socket.SCM_RIGHTS, struct.pack(f'{len(fds)}i', *fds))] if fds else []
        self.sock.setblocking(True)
        try:
            self.sock.sendmsg([data], ancillary)
        finally:
            self.sock.setblocking(False)

    def bind(self, interface, version):
        name, advertised = self.globals[interface]
        new = self.new_id()
        self.send(message(self.registry, 0, struct.pack('<I', name) + wl_string(interface)
                          + struct.pack('<II', min(version, advertised), new)))
        return new

    def create_surface(self):
        compositor = self.bind('wl_compositor', 1)
        shm = self.bind('wl_shm', 1)
        shell = self.bind('zwlr_layer_shell_v1', 1)
        self.surface = self.new_id()
        self.send(message(compositor, 0, struct.pack('<I', self.surface)))
        region = self.new_id()  # An empty input region: input goes to whatever is below.
        self.send(message(compositor, 1, struct.pack('<I', region)))
        self.send(message(self.surface, 5, struct.pack('<I', region)))
        size = len(self.art)
        pool = self.new_id()
        with tempfile.TemporaryFile(dir=self.runtime_dir) as shared:  # Unlinked, on tmpfs.
            os.ftruncate(shared.fileno(), size)
            self.pixels = mmap.mmap(shared.fileno(), size)
            self.pixels[:] = self.art
            self.send(message(shm, 0, struct.pack('<Ii', pool, size)), [shared.fileno()])
        self.buffer = self.new_id()
        self.send(message(pool, 0, struct.pack('<IiiiiI', self.buffer, 0, WIDTH, HEIGHT, STRIDE, ARGB8888)))
        self.layer = self.new_id()
        self.send(message(shell, 0, struct.pack('<IIII', self.layer, self.surface, 0, OVERLAY_LAYER)
                          + wl_string('cubby-boot-screen')))
        self.send(message(self.layer, 0, struct.pack('<II', WIDTH, HEIGHT)))
        self.send(message(self.surface, 6))

    def pump(self):
        """Handle whatever the compositor has sent. Raises once the connection is gone."""
        try:
            data = self.sock.recv(65536)
        except BlockingIOError:
            return
        if not data:
            raise ConnectionError('Compositor closed')
        self.incoming += data
        while len(self.incoming) >= 8:
            obj, opcode, size = struct.unpack_from('<IHH', self.incoming)
            if len(self.incoming) < size:
                return
            self.event(obj, opcode, self.incoming[8:size])
            self.incoming = self.incoming[size:]

    def event(self, obj, opcode, body):
        if obj == 1 and opcode == 0:
            raise ConnectionError('Compositor rejected the overlay')
        if obj == self.registry and opcode == 0:
            name, length = struct.unpack_from('<II', body)
            version = struct.unpack_from('<I', body, 8 + length + (-length % 4))[0]
            self.globals[body[8:7 + length].decode()] = (name, version)
        elif obj == self.sync and opcode == 0:
            self.create_surface()
        elif obj == self.layer and opcode == 0:
            serial, width, height = struct.unpack_from('<III', body)
            if width not in (0, WIDTH) or height not in (0, HEIGHT):
                raise ValueError('Unsupported compositor geometry')
            self.send(message(self.layer, 6, struct.pack('<I', serial)))
            self.commit_frame([(0, 0, WIDTH, HEIGHT)])
            self.mapped = True
        elif obj == self.layer and opcode == 1:
            self.closed = True  # No output yet. The caller connects again.

    def commit_frame(self, boxes):
        self.send(message(self.surface, 1, struct.pack('<Iii', self.buffer, 0, 0))
                  + b''.join(message(self.surface, 2, struct.pack('<iiii', *box)) for box in boxes)
                  + message(self.surface, 6))

    def draw(self, rows, boxes):
        for offset, pixels in rows:
            self.pixels[offset:offset + len(pixels)] = pixels
        if self.mapped:
            self.commit_frame(boxes)

    def close(self):
        self.sock.close()


class StartupClocks:
    """Bounded cold-boot CPU/Panfrost performance boost, restored at UI-ready or limit."""

    CPU_DIR = 'sys/devices/system/cpu/cpufreq/policy0'
    GPU_DIR = 'sys/devices/platform/soc/1800000.gpu/devfreq/1800000.gpu'
    THERMAL = 'sys/class/thermal/thermal_zone0/temp'
    LOCK = 'run/cubby-boot-clocks'
    START_GAMES = 'run/rocknix/start.games'

    def __init__(self, root=Path('/'), limit=40.0, max_temp=60000):
        self.root = Path(root)
        self.limit = limit
        self.max_temp = max_temp
        self.active = False
        self.reasserted = False
        self.cpu_prev = None
        self.gpu_prev = None
        self.lock_path = self.root / self.LOCK

    def _temp_ok(self):
        try:
            return int((self.root / self.THERMAL).read_text().strip()) < self.max_temp
        except (OSError, ValueError):
            return False

    def enter(self):
        try:
            cpu = self.root / self.CPU_DIR
            if ((cpu / 'scaling_max_freq').read_text().strip() != '1416000'
                    or (cpu / 'boost').read_text().strip() != '0'
                    or not self._temp_ok()):
                return False
            cpu_gov = (cpu / 'scaling_governor').read_text().strip()
            if not cpu_gov:
                return False
            gpu = self.root / self.GPU_DIR
            gpu_gov = None
            try:
                if 'performance' in (gpu / 'available_governors').read_text().split():
                    gpu_gov = (gpu / 'governor').read_text().strip() or None
            except OSError:
                gpu_gov = None
            flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
            fd = os.open(self.lock_path, flags, 0o600)
            try:
                os.write(fd, f'{cpu_gov} {gpu_gov or ""}\n'.encode())
            finally:
                os.close(fd)
            self.cpu_prev = cpu_gov
            self.gpu_prev = gpu_gov
            self.active = True
            if cpu_gov != 'performance':
                (cpu / 'scaling_governor').write_text('performance\n')
            if gpu_gov and gpu_gov != 'performance':
                try:
                    (gpu / 'governor').write_text('performance\n')
                except OSError:
                    self.gpu_prev = None
            return True
        except OSError:
            return False

    def tick(self, elapsed, finished):
        if not self.active:
            return
        if finished or elapsed > self.limit or not self._temp_ok():
            self.restore()
            return
        if not self.reasserted and present(self.root / self.START_GAMES):
            try:
                gov_path = self.root / self.CPU_DIR / 'scaling_governor'
                current_gov = gov_path.read_text().strip()
                if current_gov and current_gov != 'performance':
                    self.cpu_prev = current_gov
                    gov_path.write_text('performance\n')
                    self.reasserted = True
            except OSError:
                pass

    def restore(self):
        if not self.active:
            return
        self.active = False
        cpu = self.root / self.CPU_DIR / 'scaling_governor'
        gpu = self.root / self.GPU_DIR / 'governor'
        if self.cpu_prev:
            try:
                if cpu.read_text().strip() == 'performance':
                    cpu.write_text(self.cpu_prev + '\n')
            except OSError:
                pass
        if self.gpu_prev:
            try:
                if gpu.read_text().strip() == 'performance':
                    gpu.write_text(self.gpu_prev + '\n')
            except OSError:
                pass
        try:
            self.lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def run(args, now=None, sleep=time.sleep):
    now = now or (lambda: time.clock_gettime(time.CLOCK_BOOTTIME))
    configure_display(getattr(args, 'profile', 'rg353v'))
    art = Path(args.art).read_bytes()
    if len(art) != STRIDE * HEIGHT:
        raise ValueError('Unexpected art size')
    stars = stars_for(art)
    art = opaque(art)
    try:
        expected = float(Path(args.seconds_file).read_text())
    except (OSError, ValueError):
        expected = DEFAULT_SECONDS
    bar = Bar(art)
    twinkle = Twinkle(art, stars)
    begin = now() if args.relative else 0.0
    socket_path = Path(args.runtime_dir) / 'wayland-1'
    ready = Path(args.runtime_dir) / 'cubby-ui-ready'

    fb = None
    if not args.no_framebuffer and not socket_path.exists():
        try:
            unbind_text_console()
            fb = Framebuffer()
            fb.show(art)
        except (OSError, ValueError) as error:
            print('Cubby boot screen: framebuffer unavailable:', error, flush=True)
            fb = None

    overlay = None
    drawn = -1
    finished = False
    clocks = StartupClocks(NATIVE_ROOT, limit=min(args.limit, 40.0))
    if (not args.relative and native_sp(NATIVE_ROOT) and age() < 35.0
            and not any(present(NATIVE_ROOT / path) for path in SKIP + SP_SKIP)):
        clocks.enter()
    try:
        while True:
            elapsed = now() - begin
            finished = ready.exists()
            clocks.tick(elapsed, finished)
            if finished or elapsed > args.limit:
                break
            if overlay is None and socket_path.exists():
                try:
                    overlay = Overlay(socket_path, art)
                except OSError:
                    overlay = None
            if overlay is not None:
                try:
                    overlay.pump()
                except (OSError, struct.error, KeyError, ValueError) as error:
                    print('Cubby boot screen: reconnecting:', error, flush=True)
                    overlay.close()
                    overlay = None
                else:
                    if overlay.closed:
                        overlay.close()
                        overlay = None
                    elif overlay.mapped and fb is not None:
                        fb.close()
                        fb = None
                        drawn = -1  # The overlay's buffer has no bar on it yet.
                        twinkle.forget()
            filled = round(BAR_W * fraction_at(elapsed, expected))
            rows, boxes = twinkle.at(elapsed)
            if filled != drawn:
                rows += bar.at(filled)
                boxes.append(BAR_BOX)
                drawn = filled
            if rows:
                if fb is not None:
                    fb.draw(rows)
                if overlay is not None and overlay.mapped:
                    overlay.draw(rows, boxes)
            if overlay is not None and not overlay.mapped:
                select.select([overlay.sock], [], [], FRAME_SECONDS)
            else:
                sleep(FRAME_SECONDS)  # Not select: the compositor answers every frame, and would set the pace.
        if finished:
            rows = bar.at(BAR_W)
            if overlay is not None and overlay.mapped:
                overlay.draw(rows, [BAR_BOX])
            elif fb is not None:
                fb.draw(rows)
            sleep(0.15)
            if not args.relative:
                write_seconds(args.seconds_file, now() - begin)
    finally:
        clocks.restore()
        if overlay is not None:
            overlay.close()
        if fb is not None:
            fb.close()
    return finished


def write_seconds(path, seconds):
    temporary = f'{path}.tmp'
    try:
        Path(temporary).write_text(f'{seconds:.1f}\n')
        os.replace(temporary, path)
    except OSError as error:
        print('Cubby boot screen: could not save boot time:', error, flush=True)


# RG34XXSP only: advise the browser's cold pages while the boot art runs.
# Half-open 4 KiB ranges in measured priority order, from the signed app.
RUNTIME = 'e1859403acf7593e5b2ad9b932092258302f415a093959de24fd402b7475ee92'
SQUASHFS_RUNTIME = 'cabb7e18811a3eff330d3973e9f538fc2ebc79069b6ce7be57fb98ec6b81f0d0'
MAP = 'app/runtime/native/rg353v/boot-screen/sp_readahead.json'
# SHA-256 of the measured seed (compact JSON with one trailing newline).
SEED = '372a9f5882690fa347fa2badbd913c08cfdf13bb633bfcd0854cb2de185b0c31'
START, STOP = 8.5, 22.5
BLOCK, CHUNK = 4096, 256 * 1024
LIMIT = 200 * 1024**2
MIN_AVAILABLE_KB = 384 * 1024
SKIP = ('var/run/0-runtime-dir/cubby-ui-ready',
        'storage/.please_resize_me', 'flash/CUBBY-DISABLED', 'storage/cubby/DISABLED',
        'storage/cubby/updates/pending.json', 'storage/cubby/boot/activate.json',
        'storage/cubby/boot/trial-attempted', 'storage/cubby/factory-reset')
TRIAL_ENV = ('CUBBY_ENTRY_PROBE', 'CUBBY_TRIAL_ACTIVE', 'CUBBY_UPDATE_TRIAL')


def age():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def present(path, parent=None):
    try:
        os.stat(path, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def available(root):
    with (root / 'proc/meminfo').open('rb') as info:
        for line in info:
            if line.startswith(b'MemAvailable:'):
                _, amount, unit = line.split()
                return unit == b'kB' and int(amount) >= MIN_AVAILABLE_KB
    return False


def primary_storage(root, storage):
    """Match the pinned directory to ROCKNIX's writable primary card, not rescue."""
    with (root / 'proc/self/mountinfo').open() as mounts:
        entries = [fields for fields in map(str.split, mounts) if fields[4:5] == ['/storage']]
    if len(entries) != 1:
        return False
    fields = entries[0]
    dev = os.fstat(storage).st_dev
    # Optional mountinfo fields precede the separator. Both mount and superblock
    # must be writable; a read-only bind can otherwise look like a healthy card.
    return (len(fields) >= 10 and fields[2] == f'{os.major(dev)}:{os.minor(dev)}'
            and fields[3] == '/' and fields[-4:-1] == ['-', 'ext4', '/dev/mmcblk0p2']
            and all('rw' in flags and 'ro' not in flags
                    for flags in (fields[5].split(','), fields[-1].split(','))))


@contextmanager
def opened(parent, path, *, directory=False):
    """Pin each component. Below /storage, never follow a link or change devices."""
    device = os.fstat(parent).st_dev if parent is not None else None
    parts = Path(path).parts
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY
    with ExitStack() as stack:
        for index, part in enumerate(parts):
            is_dir = directory or index < len(parts) - 1
            if not is_dir and not stat.S_ISREG(os.stat(part, dir_fd=parent, follow_symlinks=False).st_mode):
                raise ValueError
            parent = os.open(part, flags | (os.O_DIRECTORY if is_dir else 0), dir_fd=parent)
            stack.callback(os.close, parent)
            info = os.fstat(parent)
            if (device is not None and info.st_dev != device) or (not is_dir and not stat.S_ISREG(info.st_mode)):
                raise ValueError
        yield parent


def metadata(parent, path, limit=64 * 1024):
    import json
    with opened(parent, path) as fd:
        size = os.fstat(fd).st_size
        if size > limit:
            raise ValueError
        return json.loads(os.read(fd, size))


def runtime_directory(base, current, release):
    """The image embeds rootfs until the updater moves it to the shared store."""
    image = present('image.json', release)
    if image == present('release.json', release):
        raise ValueError
    meta = metadata(release, 'image.json' if image else 'release.json', 2 * 1024**2)
    schema = meta['schema']
    if (meta['product'] != 'cubby-rg353v' or type(schema) is not int
            or type(meta['sequence']) is not int or meta['sequence'] <= 0):
        raise ValueError
    if image:
        commit = meta['source_commit']
        if (schema != 1 or meta['kind'] != 'image' or not re.fullmatch('[a-f0-9]{40}|[a-f0-9]{64}', commit)
                or current != 'releases/image-' + meta['version'] + '-' + commit[:12]):
            raise ValueError
    else:
        archive = meta['archive']['sha256']
        name = 'releases/app-' + str(meta['sequence']) + '-' + archive[:16]
        if ((schema, meta['kind']) not in ((1, 'app'), (2, 'platform'))
                or meta['architecture'] != 'aarch64' or meta['rocknix'] != '20261101'
                or type(meta['supervisor_api']) is not int or meta['supervisor_api'] != schema
                or meta['channel'] != 'stable'
                or not re.fullmatch('[a-f0-9]{64}', archive) or current not in (name, name + '-p2')):
            raise ValueError
    runtime_sha = meta['runtime']['sha256'] if schema == 2 else meta['runtime_sha256']
    if runtime_sha not in (RUNTIME, SQUASHFS_RUNTIME) or (runtime_sha == SQUASHFS_RUNTIME and schema != 2):
        raise ValueError
    if image and stat.S_ISDIR(os.stat('rootfs', dir_fd=release, follow_symlinks=False).st_mode):
        return opened(release, 'rootfs', directory=True)
    if os.readlink('rootfs', dir_fd=release) != '../../runtimes/' + runtime_sha:
        raise ValueError
    return opened(base, 'runtimes/' + runtime_sha, directory=True)


def plan(release):
    import json
    data = metadata(release, MAP)
    if data['runtime_sha256'] != RUNTIME:
        raise ValueError
    total = 0
    for name, size, ranges in data['files']:
        if (not re.fullmatch(r'usr/(bin|lib/aarch64-linux-gnu)/[a-zA-Z0-9][a-zA-Z0-9_.+-]*', name)
                or type(size) is not int or not ranges):
            raise ValueError
        previous = 0
        for start, end in ranges:
            if (type(start) is not int or type(end) is not int
                    or not previous <= start < end <= (size + BLOCK - 1) // BLOCK):
                raise ValueError
            previous = end
            total += min(size, end * BLOCK) - start * BLOCK
    canonical = json.dumps(data, separators=(',', ':')) + '\n'
    if total > LIMIT or hashlib.sha256(canonical.encode()).hexdigest() != SEED:
        raise ValueError
    return data['files']


WL_MODULE = 'app/runtime/native/rg353v/cog-wl/libcogplatform-wl.so'
WL_SKIP_LIBS = (
    'usr/lib/aarch64-linux-gnu/libgtk-4.so.',
    'usr/lib/aarch64-linux-gnu/libvulkan.so.',
    'usr/lib/aarch64-linux-gnu/libflite_',
    'usr/lib/aarch64-linux-gnu/libSvtAv1Enc.so.',
    'usr/lib/aarch64-linux-gnu/librav1e.so.',
    'usr/lib/aarch64-linux-gnu/libaom.so.',
)


def _wl_order(entry):
    name, size, _ = entry
    if 'libLLVM.' in name or 'libz3.' in name:
        return 2
    if size >= 25 * 1024**2:
        return 1
    return 0


def advise(root, base, current, runtime, files, markers, *, skip_gtk=False):
    total = chunks = 0
    if skip_gtk:
        files = sorted((item for item in files if not item[0].startswith(WL_SKIP_LIBS)), key=_wl_order)
    for name, size, ranges in files:
        if age() >= STOP:
            break
        with opened(runtime, name) as fd:
            if os.fstat(fd).st_size != size:
                return 0
            for start, end in ranges:
                limit = min(size, end * BLOCK)
                for offset in range(start * BLOCK, limit, CHUNK):
                    # Recheck headroom at least every 4 MiB, even within libLLVM.
                    if chunks % 16 == 0 and not available(root):
                        return total
                    if (any(map(present, markers)) or os.readlink('current', dir_fd=base) != current
                            or not START <= age() < STOP):
                        return total
                    length = min(CHUNK, limit - offset)
                    os.posix_fadvise(fd, offset, length, os.POSIX_FADV_WILLNEED)
                    total += length
                    chunks += 1
    return total


def advise_squashfs(root, base, current, runtime, markers):
    total = chunks = 0
    with opened(runtime, 'rootfs.sq') as fd:
        size = os.fstat(fd).st_size
        if size < 96:
            return 0
        limit = min(size, LIMIT)
        for offset in range(0, limit, CHUNK):
            if chunks and chunks % 4 == 0 and age() < TARGET_BY:
                time.sleep(0.006)
            if chunks % 16 == 0 and not available(root):
                return total
            if (any(map(present, markers)) or os.readlink('current', dir_fd=base) != current
                    or not START <= age() < STOP):
                return total
            length = min(CHUNK, limit - offset)
            os.posix_fadvise(fd, offset, length, os.POSIX_FADV_WILLNEED)
            total += length
            chunks += 1
    return total


# ROCKNIX still launches this service normally. Bring its existing job
# forward only on the exact H700 kiosk profile we measured.
NATIVE_ROOT = Path('/')
SP_ENTRY = 'app/runtime/native/rg353v/boot-screen/boot-screen.py'
SP_COMMAND = '/storage/cubby/current/' + SP_ENTRY
BOOT_GROUP = '0::/system.slice/cubby-boot-screen.service'
LAUNCH = '/storage/cubby/current/device/launch.sh'
CUBBY_DROP = '/run/systemd/system/essway.service.d/90-cubby.conf'
THP_DROP = '/usr/lib/systemd/system/service.d/10-rocknix-thp.conf'
ESSWAY_THP_DROP = '/usr/lib/systemd/system/essway.service.d/20-thp.conf'
TARGET_BY, REQUEST_BY = 13.8, 14.7
SP_PANEL_V2 = '345e4cd1477c3137b391b2e013401dc1b4a881bd22d32204686c185770c1bc54'
# (session.sh, chroot-run.sh) from the 0.69.0 bench and df0dd05, never mixed.
SP_SCRIPT_PAIRS = {
    ('29c64c156b9349b1165ba34d2cfcd5af6b0c786c65260f73fc90d590019e57ed',
     '9d270a6c105c80ae62fda08a898d5a77da16c224501564c3736b3dadba9476ed'),
    ('2d79a956ce00f248def270ca2e26a1731164c103779d0b2f84c553b1f6a2410a',
     'e175a3b7a7b54bc32047d0fe86b471c34de4cbab319f6e002ce1b8230f2bdc63'),
    ('10b10a81afea78a6370d2c990433a8b839f0fd8e23edb58bb3011d3907b892b0',
     'e18b479a97167437d84034ee7c598612d14b689f11db6619665a0d2a5a972e0e'),
}
SP_FILES = {
    '/storage/.config/sway/config': '9145fef849ddba103bee2b4ab7ddb5a0005049fc27f1156b5eaf00890f8e2a46',
    '/storage/.config/profile.d/095-sway': 'f029b5650687367c148b990b86f34149ad84f67e2a46523030c174d158dc4bed',
    '/storage/.config/sway/sway-daemon.conf': '191802f435c30338265133ba3190e2259a28c2c6b26fba50f033a3ed13d4d2f0',
    '/usr/bin/sway.sh': '1b42a41b82b189817eb91aaf818e17fc2ff466f7835b053e39452a6e88e53830',
    '/usr/lib/sway/sway-config': '73e65f98e6559b7a8f4d162f4d89eec71930276e48c7b9bafb056b52e36c3cc3',
    '/usr/lib/autostart/common/111-sway-init': '78d379ef13479062e65df6aaf585f363958ce3c6346dd63c2b0155e15f4ff97b',
    '/usr/lib/systemd/system/sway.service': '78d786d6ce920ac0105972ea453a2bbde87e288278187e7a4807ecc76ae5743b',
    '/usr/lib/systemd/system/essway.service': 'd26f1743082e843fbd42b3b2668fb5fd00c4368c366e918ed7892c373c7f3b9b',
    THP_DROP: '47a1be300fac3b17dcae2181f08f4305b58735d4d39a5223ba1fe341f9c78ccf',
    ESSWAY_THP_DROP: 'd0eeb69fcd72ebb09beec75d37cceca9871f57c5f47bbe89d36427e265c5fa95',
}
SP_SKIP = ('flash/CUBBY-USB-DISABLED', 'flash/CUBBY-MANAGEMENT-DISABLED', 'flash/CUBBY-WIFI-RECOVERY-DISABLED',
           'run/cubby-launch-failures', 'run/sway/sway-daemon.conf', 'run/rocknix/start.desktop',
           'storage/.please_reset_me', 'storage/.config/boot.hint', 'storage/.config/autostart.sh',
           'storage/.config/autostart', 'storage/.config/custom_start.sh',
           'storage/.config/system.d/essway.service.d')
# Also exclude an override added since the manager last loaded its unit files.
SP_SKIP += tuple(f'{directory}/{entry}'
                 for directory in ('storage/.config/system.d', 'run/systemd/system')
                 for entry in ('sway.service', 'essway.service', 'sway.service.d', 'service.d',
                               'cubby-boot-screen.service.d'))


def native_sp(root):
    return (root == NATIVE_ROOT and sys.argv == [SP_COMMAND] and os.getuid() == os.geteuid() == 0
            and os.uname().machine == 'aarch64'
            and not any(k.startswith(('CUBBY_', 'WLR_')) or k in ('DISPLAY', 'SWAYSOCK', 'WAYLAND_DISPLAY')
                        for k in os.environ)
            and (root / 'proc/device-tree/model').read_bytes() == b'Anbernic RG34XX-SP\0'
            and (root / 'proc/self/cgroup').read_text().splitlines() == [BOOT_GROUP])


def small_file(path, parent=None, executable=False):
    with opened(parent, path) as fd:
        info = os.fstat(fd)
        if info.st_size > 65536 or (executable and not info.st_mode & stat.S_IXUSR):
            raise ValueError
        data = os.read(fd, info.st_size + 1)
        if len(data) != info.st_size:
            raise ValueError
        return data


def stock_display(root):
    dtb = small_file(root / 'flash/dtb.img')
    if len(dtb) != 50460 or hashlib.sha256(dtb).hexdigest() != SP_PANEL_V2:
        return False
    drm = root / 'sys/class/drm'
    cards = {p.name for p in drm.iterdir() if re.match(r'card\d+', p.name)}
    if cards != {'card0', 'card1', 'card1-DSI-1', 'card1-HDMI-A-1'}:
        return False
    if ((drm / 'card0/device/driver').resolve(strict=True).name != 'panfrost'
            or (drm / 'card1/device/driver').resolve(strict=True).name != 'sun4i-drm'
            or (drm / 'card1-DSI-1/status').read_text().strip() != 'connected'
            or (drm / 'card1-HDMI-A-1/status').read_text().strip() != 'disconnected'):
        return False
    for name, digest in SP_FILES.items():
        if hashlib.sha256(small_file(root / name[1:])).hexdigest() != digest:
            return False
    drop = root / CUBBY_DROP[1:]
    with opened(None, drop.parent, directory=True) as directory:
        if (os.listdir(directory) != [drop.name]
                or small_file(drop.name, directory) != f'[Service]\nExecStart=\nExecStart={LAUNCH}\n'.encode()):
            return False
    boot = small_file(root / 'run/systemd/system/cubby-boot-screen.service')
    installed = root / 'storage/.config/system.d/cubby-boot-screen.service'
    return (hashlib.sha256(boot).hexdigest() == '93f7d9dbc0640423df045c55c66c4405ed7c3e63e79ff223e0fdfe20afe47912'
            and (not present(installed) or small_file(installed) == boot))


def normal_session(root):
    # A dangling link must never turn a pending marker into a false negative.
    for path in ('flash', 'storage/cubby/boot', 'storage/cubby/updates', 'storage/.config/system.d',
                 'run/sway', 'run/rocknix', 'storage/.update'):
        if path == 'flash' or present(root / path):
            with opened(None, root / path, directory=True) as directory:
                if path == 'storage/.update' and os.listdir(directory):
                    return False
                if path in ('flash', 'run/rocknix', 'run/sway') and any(
                        name.lower().endswith('.hint') or re.fullmatch(r'CUBBY-.*DISABLED', name.upper())
                        for name in os.listdir(directory)):
                    return False
    with opened(None, root / 'run/0-runtime-dir', directory=True) as session:
        if (not os.path.samestat(os.fstat(session), (root / 'var/run/0-runtime-dir').stat())
                or any(name.startswith(('wayland-', 'sway-ipc.', 'cubby-ui-ready')) for name in os.listdir(session))):
            return False
        with opened(session, 'pulse', directory=True) as pulse:
            return stat.S_ISSOCK(os.stat('native', dir_fd=pulse, follow_symlinks=False).st_mode)


def launcher_ready(base, current, release):
    # An image carries device/ directly. The updater links it into this
    # release's signed app; never follow an arbitrary link or an old fallback.
    device = 'device'
    if current.startswith('releases/app-'):
        device = os.readlink(device, dir_fd=release)
        if device != 'app/runtime/native/rg353v/device':
            return False
    # The splash cannot pin its own digest. Only the guarded updater layout
    # qualifies; an unbridged factory coordinator keeps the normal startup path.
    if not small_file(SP_ENTRY, release, executable=True):
        return False
    checks = (
        (release, device + '/launch.sh', True, 'b75ebc8c17db64245c6c7e124dacf84ce6e12516a5df3fdc6c4d63adb61f3266'),
        (base, 'boot/guard.py', True, 'b155cb0d230dc9d6336fd4933f92f3d25c4e4c3a1a6fd2876d3944c1c1a4f01d'),
        (base, 'updater/coordinator.py', True, '28aa4c0407a0a6df27bbb0eef2e05cadb90c5420f8f5327dfca583c5d5a727c8'),
    )
    updates_pins = (
        '416dbf151e35af1a9155324625c02d8143854b66ebaf48e483022e886897e422',
        '001b2988992ee3d050457312a205961583a1d338261c554b1d56fc8825422ab4',
    )
    # Without release-local trust, guard.session_command selects the unpinned baseline.
    with opened(release, 'trust', directory=True):
        for parent, path, executable, digest in checks:
            if hashlib.sha256(small_file(path, parent, executable=executable)).hexdigest() != digest:
                return False
        if hashlib.sha256(small_file('app/rocknix/updates.py', release)).hexdigest() not in updates_pins:
            return False
        pair = tuple(hashlib.sha256(small_file(path, release, executable=True)).hexdigest()
                     for path in ('app/rocknix/session.sh', device + '/chroot-run.sh'))
        return pair in SP_SCRIPT_PAIRS


def stock_firmware(root):
    # Only the boot/storage labels vary between cards. Never source a shell file.
    lines = small_file(root / 'etc/os-release').decode().splitlines()
    entries = [line.split('=', 1) for line in lines if line and not line.startswith('#')]
    values = dict(entries)
    expected = {'OS_NAME': 'ROCKNIX', 'OS_VERSION': '20261101',
                'NAME': 'ROCKNIX', 'ID': 'rocknix', 'VERSION_ID': '20261101'}
    return (len(entries) == len(values) and {'OS_NAME', 'OS_VERSION'} <= values.keys()
            and all(values[key] in (v, f'"{v}"') for key, v in expected.items() if key in values)
            and re.fullmatch(r'boot=LABEL=[A-Z0-9]+ disk=LABEL=[A-Z0-9]+ quiet console=ttyS0,115200 '
                             r'console=tty0 systemd\.debug_shell=ttyS0\n?', (root / 'proc/cmdline').read_text()))


def stock_boot(root, current, identity):
    if not native_sp(root) or not stock_firmware(root):
        return False
    with opened(None, root / 'storage', directory=True) as storage, opened(storage, 'cubby', directory=True) as base:
        with opened(base, current, directory=True) as release, runtime_directory(base, current, release) as runtime:
            if not all(os.path.samestat(os.fstat(fd), old) for fd, old in zip((storage, release, runtime), identity)):
                return False
            if present('rootfs.sq', runtime):
                plan(release)
                with opened(runtime, 'rootfs.sq') as fd:
                    if os.fstat(fd).st_size < 96:
                        return False
            else:
                for name, size, _ in plan(release):
                    with opened(runtime, name) as fd:
                        if os.fstat(fd).st_size != size:
                            return False
            if not launcher_ready(base, current, release):
                return False
        return (stock_display(root) and normal_session(root) and primary_storage(root, storage) and available(root)
                and not any(present(root / path) for path in SKIP + SP_SKIP)
                and os.readlink('current', dir_fd=base) == current)


def systemctl(*args, deadline=REQUEST_BY):
    import subprocess
    now = age()
    if not START <= now < deadline:
        raise ValueError
    result = subprocess.run(['systemctl', *args], executable='/usr/bin/systemctl',
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            text=True, env={'LC_ALL': 'C', 'SYSTEMD_COLORS': '0'}, timeout=min(0.8, deadline - now))
    if result.returncode and not (args == ('is-active', 'graphical.target') and result.returncode == 3
                                 and result.stdout in ('inactive\n', 'activating\n')):
        raise ValueError
    return result.stdout.splitlines()


def managed_units():
    """Require fresh, never-started stock units with exactly the known effective overrides."""
    properties = ('Id,LoadState,ActiveState,SubState,NeedDaemonReload,Job,NRestarts,Result,'
                  'FragmentPath,DropInPaths,ExecStart,Requires,After')
    lines = systemctl('show', '--all', '--property=' + properties, 'essway.service', 'sway.service')
    records = '\n'.join(lines).split('\n\n')
    if len(records) != 2:
        return False
    units = (('essway.service', LAUNCH, [THP_DROP, ESSWAY_THP_DROP, CUBBY_DROP]),
             ('sway.service', '/usr/bin/sway.sh', [THP_DROP]))
    for record, (unit, command, drops) in zip(records, units):
        props = dict(line.split('=', 1) for line in record.splitlines())
        if (len(props) != len(record.splitlines()) or set(props) != set(properties.split(','))
                or props['Id'] != unit or props['FragmentPath'] != '/usr/lib/systemd/system/' + unit
                or sorted(props['DropInPaths'].split()) != sorted(drops)
                or props['LoadState'] != 'loaded' or props['ActiveState'] != 'inactive'
                or props['SubState'] != 'dead' or props['Result'] != 'success'
                or props['NeedDaemonReload'] != 'no' or props['Job'] not in ('', '0') or props['NRestarts'] != '0'
                or props['ExecStart'] != (f'{{ path={command} ; argv[]={command} ; ignore_errors=no ; '
                                         'start_time=[n/a] ; stop_time=[n/a] ; pid=0 ; code=(null) ; status=0/0 }')):
            return False
        # Compare the measured effective relationships separately, including implicit units.
        requires = {'sysinit.target', 'system.slice'}
        after = requires | {'-.mount', 'storage.mount', 'systemd-journald.socket', 'basic.target'}
        if unit == 'essway.service':
            requires.add('sway.service')
            after.add('sway.service')
        else:
            after.update(('multi-user.target', 'rocknix-automount.service', 'seatd.service'))
        if set(props['Requires'].split()) != requires or set(props['After'].split()) != after:
            return False
    return True


def early_service(root, current, identity):
    try:
        if not native_sp(root):
            return
        for _ in range(32):
            if (any(present(root / path) for path in SKIP + SP_SKIP)
                    or os.readlink(root / 'storage/cubby/current') != current):
                return
            state = systemctl('is-active', 'graphical.target', deadline=TARGET_BY)
            if state == ['active'] and age() < TARGET_BY:
                break
            remaining = TARGET_BY - age()
            if state not in (['inactive'], ['activating']) or remaining <= 0:
                return
            time.sleep(min(0.18, remaining))
        else:
            return
        if (stock_boot(root, current, identity)
                and systemctl('is-active', 'graphical.target', 'seatd.service', 'pipewire-pulse.service',
                              'dbus.service') == ['active'] * 4
                and managed_units() and stock_boot(root, current, identity)):
            systemctl('--no-block', '--job-mode=fail', 'start', 'essway.service')
            os.write(1, b'Cubby SP: queued managed UI\n')
    except Exception:
        pass  # No retry: ROCKNIX remains responsible for normal startup.


def warm(root=Path('/')):
    """Worker entry. Unknown or changing layouts and unavailable hints are harmless."""
    try:
        markers = tuple(str(root / mark) for mark in SKIP)
        if age() >= STOP or any(key in os.environ for key in TRIAL_ENV):
            return 0
        with opened(None, root / 'storage', directory=True) as storage:
            if not primary_storage(root, storage) or any(map(present, markers)):
                return 0
            with opened(storage, 'cubby', directory=True) as base:
                current = os.readlink('current', dir_fd=base)
                if not re.fullmatch(r'releases/[a-zA-Z0-9][a-zA-Z0-9._-]{0,127}', current):
                    return 0
                delay = START - age()
                if delay > 0:
                    time.sleep(delay)
                if (not START <= age() < STOP or any(map(present, markers))
                        or (delay > 0 and not primary_storage(root, storage))
                        or os.readlink('current', dir_fd=base) != current or not available(root)):
                    return 0
                with opened(base, current, directory=True) as release:
                    with runtime_directory(base, current, release) as runtime:
                        files = plan(release)
                        try:
                            if START <= age() < TARGET_BY and native_sp(root):
                                import threading
                                identity = tuple(map(os.fstat, (storage, release, runtime)))
                                threading.Thread(target=early_service, args=(root, current, identity), daemon=True).start()
                        except Exception:
                            pass  # Optional dispatch must not interrupt readahead.
                        if present('rootfs.sq', runtime):
                            return advise_squashfs(root, base, current, runtime, markers)
                        return advise(root, base, current, runtime, files, markers,
                                      skip_gtk=present(WL_MODULE, release))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return 0


def warm_browser():
    """Optional SP cold-start work. Linux nice applies only to this daemon thread."""
    try:
        os.nice(12)
        size = warm()
        if size:
            os.write(1, f'Cubby SP readahead: {size} bytes hinted\n'.encode())
        return size
    except Exception:
        return 0  # Never let optional work interrupt the boot screen.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--art', default='/flash/cubby-splash/splash-32.raw')
    parser.add_argument('--runtime-dir', default='/var/run/0-runtime-dir')
    parser.add_argument('--seconds-file', default='/storage/cubby/state/boot-seconds')
    parser.add_argument('--limit', type=float, default=60.0,
                        help='Give up after this long, so a failed hub still reveals recovery.')
    parser.add_argument('--relative', action='store_true', help='Time from now, not kernel start (testing).')
    parser.add_argument('--no-framebuffer', action='store_true')
    parser.add_argument('--model-file', default='/proc/device-tree/model')
    args = parser.parse_args()
    try:
        model = Path(args.model_file).read_bytes().rstrip(b'\0').decode('ascii')
        args.profile = {'Anbernic RG353V':'rg353v', 'Anbernic RG34XX-SP':'rg34xxsp'}.get(model)
        # Only the installed, argument-free service invocation, never a test run.
        if args.profile == 'rg34xxsp' and sys.argv == [SP_COMMAND]:
            try:
                groups = Path('/proc/self/cgroup').read_text().splitlines()
                if groups == [BOOT_GROUP]:
                    import threading
                    threading.Thread(target=warm_browser, daemon=True).start()
            except Exception:
                pass  # Even if a thread cannot start, show the art.
        run(args)
    except (OSError, ValueError) as error:
        print('Cubby boot screen stopped:', error, flush=True)


if __name__ == '__main__':
    main()
