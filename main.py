"""Contest entry: a tiny kitchen robot with a hilariously lopsided loaf of sourdough."""

import math
import os
import random
import struct
import zlib

SIZE = 1024
SS = 2
W = SIZE * SS

CREAM = (248, 244, 236)
METAL = (172, 182, 194)
METAL_DARK = (128, 140, 154)
DARK = (46, 54, 70)
CRUST = (198, 126, 60)
CRUST_LIGHT = (228, 164, 92)
CRUST_DARK = (144, 82, 36)
FLOUR = (255, 250, 242)


def mix(a, b, t):
    return (
        int(round(a[0] + (b[0] - a[0]) * t)),
        int(round(a[1] + (b[1] - a[1]) * t)),
        int(round(a[2] + (b[2] - a[2]) * t)),
    )


def arc(cx, cy, rx, ry, a0, a1, n=20):
    return [
        (
            cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / (n - 1))),
            cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / (n - 1))),
        )
        for i in range(n)
    ]


class Canvas:
    """Tiny software rasteriser on a supersampled buffer with a camera zoom."""

    def __init__(self, color):
        self.buf = bytearray(bytes(color) * (W * W))
        self.k = 1.0
        self.cx = SIZE / 2.0
        self.cy = SIZE / 2.0

    def _sx(self, x):
        return (self.cx + (x - self.cx) * self.k) * SS

    def _sy(self, y):
        return (self.cy + (y - self.cy) * self.k) * SS

    def _span(self, y, x0, x1, color, alpha):
        if x0 < 0:
            x0 = 0
        if x1 > W:
            x1 = W
        if x0 >= x1:
            return
        row = y * W * 3
        a = row + x0 * 3
        b = row + x1 * 3
        if alpha is None:
            self.buf[a:b] = bytes(color) * (x1 - x0)
        else:
            buf = self.buf
            cr, cg, cb = color
            for i in range(a, b, 3):
                buf[i] += int((cr - buf[i]) * alpha)
                buf[i + 1] += int((cg - buf[i + 1]) * alpha)
                buf[i + 2] += int((cb - buf[i + 2]) * alpha)

    def rect(self, x, y, w, h, color, alpha=None):
        x0 = int(round(self._sx(x)))
        y0 = int(round(self._sy(y)))
        x1 = int(round(self._sx(x + w)))
        y1 = int(round(self._sy(y + h)))
        if y0 < 0:
            y0 = 0
        if y1 > W:
            y1 = W
        for yy in range(y0, y1):
            self._span(yy, x0, x1, color, alpha)

    def _ellipse_raw(self, cx, cy, rx, ry, color, alpha=None):
        if rx <= 0 or ry <= 0:
            return
        y0 = max(0, int(cy - ry) - 1)
        y1 = min(W, int(cy + ry) + 2)
        for yy in range(y0, y1):
            t = (yy + 0.5 - cy) / ry
            if -1.0 <= t <= 1.0:
                dx = rx * math.sqrt(1.0 - t * t)
                self._span(yy, int(round(cx - dx)), int(round(cx + dx)) + 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=None):
        k = self.k * SS
        self._ellipse_raw(self._sx(cx), self._sy(cy), rx * k, ry * k, color, alpha)

    def circle(self, cx, cy, r, color, alpha=None):
        self.ellipse(cx, cy, r, r, color, alpha)

    def poly(self, pts, color, alpha=None):
        sp = [(self._sx(x), self._sy(y)) for x, y in pts]
        ys = [p[1] for p in sp]
        y0 = max(0, int(math.floor(min(ys))))
        y1 = min(W, int(math.ceil(max(ys))) + 1)
        n = len(sp)
        for yy in range(y0, y1):
            yc = yy + 0.5
            xs = []
            for i in range(n):
                ax, ay = sp[i]
                bx, by = sp[(i + 1) % n]
                if (ay <= yc < by) or (by <= yc < ay):
                    xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                lo = int(math.ceil(xs[i] - 0.5))
                hi = int(math.floor(xs[i + 1] - 0.5)) + 1
                self._span(yy, lo, hi, color, alpha)

    def line(self, x0, y0, x1, y1, width, color, alpha=None):
        ax, ay = self._sx(x0), self._sy(y0)
        bx, by = self._sx(x1), self._sy(y1)
        r = max(0.6, width * self.k * SS * 0.5)
        dist = math.hypot(bx - ax, by - ay)
        steps = max(1, int(dist / max(0.8, r * 0.55)))
        for i in range(steps + 1):
            t = i / steps
            self._ellipse_raw(ax + (bx - ax) * t, ay + (by - ay) * t, r, r, color, alpha)

    def path(self, pts, width, color, alpha=None):
        for i in range(len(pts) - 1):
            self.line(pts[i][0], pts[i][1], pts[i + 1][0], pts[i + 1][1], width, color, alpha)

    def rrect(self, x, y, w, h, r, color, alpha=None):
        r = min(r, w / 2.0, h / 2.0)
        self.rect(x + r, y, w - 2 * r, h, color, alpha)
        self.rect(x, y + r, w, h - 2 * r, color, alpha)
        for cx, cy in (
            (x + r, y + r),
            (x + w - r, y + r),
            (x + r, y + h - r),
            (x + w - r, y + h - r),
        ):
            self.circle(cx, cy, r, color, alpha)

    def vgrad(self, y0, y1, c0, c1):
        py0 = max(0, int(round(self._sy(y0))))
        py1 = min(W, int(round(self._sy(y1))))
        span = max(1, py1 - py0)
        for py in range(py0, py1):
            self._span(py, 0, W, mix(c0, c1, (py - py0) / span), None)

    def soft(self, cx, cy, r, color, alpha=0.08, layers=8):
        for i in range(layers):
            self.circle(cx, cy, r * (1.0 - i / float(layers)), color, alpha)


def draw():
    c = Canvas((246, 190, 138))
    c.k = 1.18
    c.cx = 512.0
    c.cy = 590.0

    # warm kitchen wall and a soft halo behind the robot
    c.vgrad(120, 880, (250, 202, 152), (204, 110, 68))
    c.soft(505, 470, 340, (255, 240, 210), 0.06, 9)

    # tiled backsplash hint
    for i in range(8):
        c.rect(80, 320 + i * 62, 900, 1.6, (255, 226, 190), 0.07)
    for i in range(12):
        c.rect(110 + i * 78, 320, 1.6, 220, (255, 226, 190), 0.06)

    # counter
    c.rect(-40, 858, 1120, 200, (120, 70, 42))
    c.rect(-40, 858, 1120, 26, (162, 104, 64))
    c.rect(-40, 858, 1120, 4, (224, 168, 114))
    for i in range(10):
        c.rect(-40, 896 + i * 14, 1120, 1.6, (96, 54, 32), 0.22)
    c.soft(505, 890, 250, (64, 36, 22), 0.09, 6)

    # rolling pin on the left
    c.rect(140, 806, 176, 42, (198, 146, 92))
    c.ellipse(140, 827, 14, 21, (176, 126, 78))
    c.ellipse(316, 827, 14, 21, (176, 126, 78))
    c.rect(112, 817, 34, 20, (166, 116, 72))
    c.rect(310, 817, 34, 20, (166, 116, 72))
    c.rect(148, 812, 160, 6, (232, 186, 132), 0.7)
    c.rect(148, 838, 160, 6, (118, 76, 42), 0.3)
    c.soft(228, 856, 70, (60, 34, 20), 0.12, 5)

    # flour jar on the right
    c.rect(800, 686, 96, 24, (168, 114, 68))
    c.ellipse(848, 686, 48, 11, (190, 136, 84))
    c.rrect(798, 706, 100, 148, 22, (240, 230, 212))
    c.rect(806, 722, 16, 118, (255, 250, 238), 0.4)
    c.rect(798, 774, 100, 16, (208, 170, 130), 0.55)
    c.soft(848, 862, 54, (70, 40, 24), 0.10, 5)

    # legs and feet
    c.ellipse(505, 858, 140, 15, (72, 42, 26), 0.32)
    c.line(468, 700, 468, 824, 38, METAL)
    c.line(542, 700, 542, 824, 38, METAL)
    c.line(461, 716, 461, 814, 9, METAL_DARK, 0.35)
    c.line(535, 716, 535, 814, 9, METAL_DARK, 0.35)
    c.rrect(436, 818, 64, 36, 15, (96, 106, 122))
    c.rrect(510, 818, 64, 36, 15, (96, 106, 122))
    c.rect(442, 822, 50, 6, (142, 154, 170), 0.5)
    c.rect(516, 822, 50, 6, (142, 154, 170), 0.5)

    # torso, hip and neck behind the loaf
    c.rrect(424, 470, 162, 280, 34, (232, 236, 240))
    c.rect(436, 500, 26, 220, (206, 212, 220), 0.55)
    c.rrect(438, 706, 134, 96, 28, (234, 238, 242))
    c.rect(448, 726, 20, 66, (208, 214, 222), 0.5)
    c.rect(484, 462, 42, 40, (150, 162, 178))

    # head
    c.rrect(415, 312, 180, 162, 44, (240, 244, 248))
    c.rect(415, 434, 180, 40, (204, 212, 220), 0.3)
    c.circle(414, 394, 13, (150, 162, 176))
    c.circle(596, 394, 13, (150, 162, 176))
    c.circle(414, 394, 6, (110, 122, 138))
    c.circle(596, 394, 6, (110, 122, 138))

    # face screen
    c.rrect(432, 330, 146, 128, 30, (252, 253, 254))
    c.circle(469, 384, 27, DARK)
    c.circle(543, 384, 27, DARK)
    c.circle(461, 375, 9, (255, 255, 255))
    c.circle(535, 375, 9, (255, 255, 255))
    c.circle(477, 393, 4, (255, 255, 255), 0.8)
    c.circle(551, 393, 4, (255, 255, 255), 0.8)
    c.path([(446, 346), (466, 337), (486, 342)], 6, (96, 108, 126))
    c.path([(524, 342), (544, 337), (564, 346)], 6, (96, 108, 126))
    c.path([(478, 422), (492, 436), (506, 439), (520, 436), (534, 422)], 7, (76, 88, 106))
    c.ellipse(442, 414, 16, 11, (242, 146, 128), 0.45)
    c.ellipse(570, 414, 16, 11, (242, 146, 128), 0.45)

    # antenna
    c.line(505, 314, 505, 278, 6, (120, 132, 148))
    c.soft(505, 268, 40, (255, 150, 110), 0.07, 5)
    c.circle(505, 268, 14, (232, 96, 68))
    c.circle(501, 264, 5, (255, 216, 200))

    # loaf: lopsided sourdough
    c.ellipse(505, 618, 214, 124, CRUST_DARK)
    c.ellipse(330, 570, 101, 99, CRUST_DARK)
    c.ellipse(700, 694, 94, 68, CRUST_DARK)
    c.ellipse(505, 610, 208, 118, CRUST)
    c.ellipse(329, 562, 96, 93, CRUST)
    c.ellipse(698, 688, 89, 63, CRUST)

    c.ellipse(492, 580, 168, 78, CRUST_LIGHT, 0.55)
    c.ellipse(318, 536, 74, 60, CRUST_LIGHT, 0.5)
    c.ellipse(690, 670, 62, 38, CRUST_LIGHT, 0.32)
    c.ellipse(520, 700, 186, 64, (110, 58, 24), 0.26)
    c.ellipse(756, 726, 60, 28, (110, 58, 24), 0.2)
    c.path(arc(505, 610, 205, 115, 22, 148), 5, (118, 64, 28), 0.22)

    # scoring slashes with shadow lips
    for pts, w in (
        ([(398, 594), (426, 556), (456, 545)], 11),
        ([(468, 606), (502, 570), (534, 559)], 11),
        ([(592, 596), (628, 572), (658, 568)], 9),
        ([(268, 598), (300, 562), (330, 553)], 9),
        ([(250, 552), (284, 520), (322, 512)], 8),
    ):
        c.path([(p[0] + 3, p[1] + 7) for p in pts], w, (122, 66, 30), 0.5)
        c.path(pts, w, (246, 230, 200), 0.92)

    # flour dusting on the crust
    for cx, cy, rx, ry in ((430, 522, 54, 16), (322, 524, 40, 14), (600, 542, 46, 13), (698, 658, 30, 9)):
        c.ellipse(cx, cy, rx, ry, FLOUR, 0.35)

    # arms and mitts gripping the loaf
    c.line(302, 646, 244, 758, 42, METAL)
    c.circle(248, 762, 16, METAL_DARK)
    c.line(742, 702, 806, 800, 42, METAL)
    c.circle(810, 804, 16, METAL_DARK)
    c.circle(306, 642, 28, CREAM)
    c.circle(740, 698, 28, CREAM)
    c.line(290, 636, 298, 656, 3, (200, 192, 178), 0.9)
    c.line(308, 634, 316, 654, 3, (200, 192, 178), 0.9)
    c.line(724, 692, 732, 712, 3, (200, 192, 178), 0.9)
    c.line(742, 690, 750, 710, 3, (200, 192, 178), 0.9)
    c.ellipse(306, 662, 30, 12, FLOUR, 0.28)
    c.ellipse(742, 718, 30, 12, FLOUR, 0.24)

    # crumbs tumbling off the loaf
    for cx, cy, r in ((602, 770, 6.2), (624, 798, 4.6), (586, 818, 3.4), (650, 782, 3.6), (566, 806, 2.8)):
        c.ellipse(cx, cy, r, r * 0.8, (186, 112, 50))
    c.ellipse(470, 556, 118, 44, (255, 212, 150), 0.18)

    # warm window light down the robot's lit side
    c.path(arc(505, 420, 93, 85, 146, 214, 10), 4.2, (255, 238, 208), 0.30)
    c.path([(431, 322), (452, 314), (488, 312)], 3.4, (255, 244, 222), 0.32)

    # flour puff and dust motes in the air
    rng = random.Random(4242)
    for x, y, r in (
        (800, 470, 62),
        (856, 512, 44),
        (746, 508, 38),
        (830, 440, 34),
        (886, 486, 26),
    ):
        c.soft(x, y, r, FLOUR, 0.045, 6)
    for i in range(190):
        x = rng.uniform(150, 900)
        y = rng.uniform(220, 866)
        c.circle(x, y, rng.uniform(0.9, 3.4), FLOUR, rng.uniform(0.3, 0.85))
    for i in range(70):
        a = rng.uniform(0, 2 * math.pi)
        d = rng.uniform(0, 1) ** 0.6 * 120
        c.circle(812 + math.cos(a) * d, 476 + math.sin(a) * d * 0.8, rng.uniform(1.6, 4.4), FLOUR, rng.uniform(0.3, 0.75))

    # flour smudges on the robot and the counter
    for cx, cy, rx, ry in ((470, 322, 34, 12), (446, 342, 22, 9), (562, 322, 26, 10), (436, 468, 26, 14)):
        c.ellipse(cx, cy, rx, ry, FLOUR, 0.35)
    c.ellipse(505, 866, 78, 12, FLOUR, 0.38)
    c.ellipse(384, 862, 48, 8, FLOUR, 0.3)
    c.ellipse(660, 864, 42, 8, FLOUR, 0.26)
    for i in range(16):
        c.circle(rng.uniform(330, 700), rng.uniform(858, 882), rng.uniform(2.4, 5.2), (214, 152, 88), 0.65)
    return c


def downsample(c):
    out = bytearray(SIZE * SIZE * 3)
    sw3 = W * 3
    buf = c.buf
    for y in range(SIZE):
        r0 = (2 * y) * sw3
        r1 = r0 + sw3
        o = y * SIZE * 3
        for x in range(SIZE):
            i0 = r0 + x * 6
            i1 = r1 + x * 6
            out[o] = (buf[i0] + buf[i0 + 3] + buf[i1] + buf[i1 + 3]) >> 2
            out[o + 1] = (buf[i0 + 1] + buf[i0 + 4] + buf[i1 + 1] + buf[i1 + 4]) >> 2
            out[o + 2] = (buf[i0 + 2] + buf[i0 + 5] + buf[i1 + 2] + buf[i1 + 5]) >> 2
            o += 3
    return bytes(out)


def png(rgb, w, h):
    def chunk(tag, data):
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    stride = w * 3
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        raw += rgb[y * stride : (y + 1) * stride]
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 6))
        + chunk(b"IEND", b"")
    )


def main():
    data = png(downsample(draw()), SIZE, SIZE)
    for target in ("/output/entry.png", "entry.png"):
        try:
            folder = os.path.dirname(target)
            if folder:
                os.makedirs(folder, exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(data)
        except OSError:
            pass


if __name__ == "__main__":
    main()
