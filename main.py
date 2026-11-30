#!/usr/bin/env python3
"""Cutest Cat Picture Showdown -- entry 2: "First Snow".

A tiny grey kitten sits in fresh snow at dusk, gazing up in wonder as one
single snowflake lands on its pink nose, one small paw raised toward the
sky, a warm amber window glowing behind it.

Pure standard library: the picture is drawn pixel by pixel into a byte
buffer and written out as a PNG. Fully deterministic -- no randomness
without a fixed seed, no time, no network, no files read.

The program writes /output/entry.png (or $OUTPUT_DIR/entry.png when that
is set, which is how it is run locally for review).
"""

import math
import os
import struct
import zlib

W = 1024
H = 1024

# ---------------------------------------------------------------- palette
SKY_TOP = (47, 60, 102)
SKY_MID = (111, 127, 176)
SKY_HORIZON = (195, 205, 230)
SNOW_TOP = (232, 238, 251)
SNOW_BOTTOM = (247, 249, 255)
HILL = (214, 224, 242)
HOUSE = (58, 70, 104)
WINDOW = (255, 179, 71)
MOON = (245, 239, 220)
FUR = (154, 163, 181)
FUR_DARK = (125, 134, 152)
FUR_LIGHT = (201, 206, 219)
MUZZLE = (232, 235, 242)
EAR_PINK = (242, 160, 168)
NOSE = (232, 127, 138)
IRIS = (217, 154, 61)
PUPIL = (34, 29, 24)
WHITE = (255, 255, 255)
SHADOW = (90, 105, 150)


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


class Canvas:
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.px = bytearray(w * h * 3)
        # Start from the sky's horizon colour; the gradient paints over it.
        for i in range(0, len(self.px), 3):
            self.px[i], self.px[i + 1], self.px[i + 2] = SKY_HORIZON

    def blend(self, x, y, color, alpha):
        if alpha <= 0.0 or x < 0 or y < 0 or x >= self.w or y >= self.h:
            return
        i = (y * self.w + x) * 3
        if alpha >= 1.0:
            self.px[i], self.px[i + 1], self.px[i + 2] = color
            return
        inv = 1.0 - alpha
        self.px[i] = int(self.px[i] * inv + color[0] * alpha)
        self.px[i + 1] = int(self.px[i + 1] * inv + color[1] * alpha)
        self.px[i + 2] = int(self.px[i + 2] * inv + color[2] * alpha)

    def vgrad(self, y0, y1, top, mid, bottom):
        for y in range(y0, y1):
            t = (y - y0) / max(1, y1 - y0 - 1)
            if t < 0.5:
                c = lerp(top, mid, t * 2.0)
            else:
                c = lerp(mid, bottom, (t - 0.5) * 2.0)
            i = (y * self.w) * 3
            row = bytes(c) * self.w
            self.px[i:i + self.w * 3] = row

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0, rot=0.0, feather=1.5):
        """Filled ellipse with a soft anti-aliased edge, optional rotation."""
        cosr = math.cos(rot)
        sinr = math.sin(rot)
        x0 = max(0, int(cx - rx - 3))
        x1 = min(self.w - 1, int(cx + rx + 3))
        y0 = max(0, int(cy - ry - 3))
        y1 = min(self.h - 1, int(cy + ry + 3))
        for y in range(y0, y1 + 1):
            dy = y - cy
            for x in range(x0, x1 + 1):
                dx = x - cx
                # Rotate the point back into the ellipse's frame.
                lx = dx * cosr + dy * sinr
                ly = -dx * sinr + dy * cosr
                q = (lx / rx) ** 2 + (ly / ry) ** 2
                if q >= 1.0:
                    continue
                edge = clamp01((1.0 - q) * (min(rx, ry) / feather))
                self.blend(x, y, color, alpha * edge)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def glow(self, cx, cy, r, color, alpha=1.0):
        """Soft radial glow: alpha falls off with the square of distance."""
        x0 = max(0, int(cx - r))
        x1 = min(self.w - 1, int(cx + r))
        y0 = max(0, int(cy - r))
        y1 = min(self.h - 1, int(cy + r))
        for y in range(y0, y1 + 1):
            dy = (y - cy) / r
            for x in range(x0, x1 + 1):
                dx = (x - cx) / r
                d2 = dx * dx + dy * dy
                if d2 >= 1.0:
                    continue
                self.blend(x, y, color, alpha * (1.0 - d2) * (1.0 - d2))

    def poly(self, pts, color, alpha=1.0):
        """Filled polygon with a 1px feathered edge."""
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0 = max(0, int(min(xs)) - 2)
        x1 = min(self.w - 1, int(max(xs)) + 2)
        y0 = max(0, int(min(ys)) - 2)
        y1 = min(self.h - 1, int(max(ys)) + 2)
        n = len(pts)

        def dist_seg(px, py, ax, ay, bx, by):
            vx, vy = bx - ax, by - ay
            wx, wy = px - ax, py - ay
            t = (wx * vx + wy * vy) / max(1e-9, vx * vx + vy * vy)
            t = max(0.0, min(1.0, t))
            dx, dy = px - (ax + t * vx), py - (ay + t * vy)
            return math.hypot(dx, dy)

        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                inside = False
                j = n - 1
                for k in range(n):
                    xi, yi = pts[k]
                    xj, yj = pts[j]
                    if (yi > y) != (yj > y):
                        xin = xi + (y - yi) * (xj - xi) / (yj - yi)
                        if x < xin:
                            inside = not inside
                    j = k
                if not inside:
                    continue
                d = min(dist_seg(x, y, pts[k][0], pts[k][1],
                                 pts[(k + 1) % n][0], pts[(k + 1) % n][1])
                        for k in range(n))
                self.blend(x, y, color, alpha * clamp01(d + 0.5))

    def thick_line(self, x0, y0, x1, y1, width, color, alpha=1.0):
        """A line with round caps, anti-aliased by distance to the segment."""
        r = width / 2.0
        bx0 = max(0, int(min(x0, x1) - r - 2))
        bx1 = min(self.w - 1, int(max(x0, x1) + r + 2))
        by0 = max(0, int(min(y0, y1) - r - 2))
        by1 = min(self.h - 1, int(max(y0, y1) + r + 2))
        vx, vy = x1 - x0, y1 - y0
        seg2 = vx * vx + vy * vy
        for y in range(by0, by1 + 1):
            for x in range(bx0, bx1 + 1):
                t = 0.0 if seg2 == 0 else ((x - x0) * vx + (y - y0) * vy) / seg2
                t = max(0.0, min(1.0, t))
                d = math.hypot(x - (x0 + t * vx), y - (y0 + t * vy))
                if d > r + 1.0:
                    continue
                self.blend(x, y, color, alpha * clamp01(r + 1.0 - d))

    def snowflake(self, cx, cy, r, color=WHITE, alpha=0.95):
        """A tiny six-spoked asterisk, the classic snowflake mark."""
        for k in range(6):
            a = math.pi * k / 3.0
            dx, dy = math.cos(a) * r, math.sin(a) * r
            self.thick_line(cx - dx, cy - dy, cx + dx, cy + dy,
                            max(1.6, r * 0.28), color, alpha)
        self.circle(cx, cy, max(1.2, r * 0.22), color, alpha)


# ------------------------------------------------------------------ random
class LCG:
    """Deterministic pseudo-random numbers from a fixed seed."""

    def __init__(self, seed=20261201):
        self.s = seed

    def next(self):
        self.s = (1103515245 * self.s + 12345) & 0x7FFFFFFF
        return self.s / 0x7FFFFFFF

    def range(self, lo, hi):
        return lo + (hi - lo) * self.next()


# ------------------------------------------------------------------- scene
def draw_scene(c):
    rng = LCG()

    # Sky: deep dusk blue at the top melting into pale lavender at the horizon.
    c.vgrad(0, 660, SKY_TOP, SKY_MID, SKY_HORIZON)

    # A soft pale moon, upper left, with a halo.
    c.glow(180, 150, 150, (200, 210, 240), 0.35)
    c.circle(180, 150, 52, MOON)
    c.circle(165, 138, 10, (225, 220, 200), 0.5)
    c.circle(195, 168, 7, (225, 220, 200), 0.5)

    # Distant snow hills rolling along the horizon.
    c.ellipse(180, 700, 420, 90, HILL)
    c.ellipse(760, 720, 480, 110, HILL)
    c.ellipse(512, 760, 700, 120, (226, 233, 247))

    # A little house far to the right, one warm window glowing in the dusk.
    c.poly([(838, 640), (838, 560), (900, 520), (962, 560), (962, 640)], HOUSE)
    c.glow(900, 592, 90, WINDOW, 0.5)
    c.poly([(882, 640), (882, 575), (918, 575), (918, 640)], WINDOW)
    c.thick_line(882, 607, 918, 607, 3, HOUSE, 0.9)
    c.thick_line(900, 575, 900, 640, 3, HOUSE, 0.9)
    c.poly([(826, 566), (900, 518), (974, 566), (966, 574), (900, 532),
            (834, 574)], (38, 46, 74))

    # The snow field the kitten sits in.
    c.vgrad(640, 1024, SNOW_TOP, SNOW_TOP, SNOW_BOTTOM)
    c.ellipse(300, 1000, 420, 60, (255, 255, 255), 0.55)
    c.ellipse(820, 990, 380, 55, (255, 255, 255), 0.5)

    # The kitten's soft shadow on the snow.
    c.ellipse(512, 958, 215, 34, SHADOW, 0.16)

    # Falling snow in the sky, and a few big soft flakes near the viewer.
    for _ in range(90):
        x = rng.range(0, 1024)
        y = rng.range(0, 640)
        r = rng.range(1.2, 3.4)
        c.circle(x, y, r, WHITE, rng.range(0.45, 0.95))
    for _ in range(14):
        x = rng.range(0, 1024)
        y = rng.range(0, 1024)
        r = rng.range(5.0, 10.0)
        c.circle(x, y, r, WHITE, rng.range(0.10, 0.22))
    for _ in range(16):
        x = rng.range(0, 1024)
        y = rng.range(640, 1024)
        r = rng.range(1.6, 3.6)
        c.circle(x, y, r, WHITE, rng.range(0.5, 0.9))

    draw_kitten(c)

    # One last flake drifting down just above the kitten's raised paw.
    c.snowflake(742, 560, 9, WHITE, 0.95)


def draw_kitten(c):
    # Tail: one smooth fluffy curve sweeping along the snow to the
    # kitten's left, drawn as a thick line so it reads as a single tail.
    tx0, ty0, tx1, ty1, tx2, ty2 = 345, 900, 245, 860, 262, 760
    prev = None
    for k in range(13):
        t = k / 12.0
        x = (1 - t) ** 2 * tx0 + 2 * (1 - t) * t * tx1 + t * t * tx2
        y = (1 - t) ** 2 * ty0 + 2 * (1 - t) * t * ty1 + t * t * ty2
        if prev is not None:
            c.thick_line(prev[0], prev[1], x, y, 74 - k * 2.2, FUR)
        prev = (x, y)
    c.circle(262, 760, 34, FUR)
    c.circle(262, 760, 24, FUR_DARK, 0.8)
    c.circle(300, 845, 40, FUR_LIGHT, 0.35)

    # Body: a plump sitting shape, lighter where the chest catches the light.
    c.ellipse(512, 830, 168, 148, FUR)
    c.ellipse(512, 862, 108, 105, FUR_LIGHT, 0.9)
    # Soft tabby stripes on the back, barely there.
    for x, y, r in [(420, 760, 26), (600, 755, 26), (455, 720, 20),
                    (565, 718, 20)]:
        c.ellipse(x, y, r, r * 0.55, FUR_DARK, 0.18, rot=0.5)

    # The raised paw, reaching up toward the falling snow: a foreleg
    # rising from the body with the little paw at its end, clear of the face.
    c.thick_line(600, 850, 690, 762, 62, FUR)
    c.ellipse(706, 742, 50, 58, FUR, rot=-0.45)
    c.ellipse(716, 728, 32, 28, FUR_LIGHT, 0.9, rot=-0.45)
    for dx, dy in [(-13, 6), (0, 2), (13, 6)]:
        c.circle(716 + dx, 726 + dy, 5, (232, 150, 158), 0.9)

    # The other front paw, tucked at the chest.
    c.ellipse(452, 912, 46, 34, FUR)
    c.ellipse(452, 902, 30, 20, FUR_LIGHT, 0.8)

    # Ears: tall soft triangles with pink inside.
    c.poly([(392, 505), (428, 408), (478, 492)], FUR)
    c.poly([(646, 505), (610, 408), (560, 492)], FUR)
    c.poly([(410, 492), (430, 432), (462, 484)], EAR_PINK)
    c.poly([(628, 492), (608, 432), (576, 484)], EAR_PINK)

    # Head: one big round soft shape, the whole point of the picture.
    c.circle(512, 600, 152, FUR)
    # Fluffy cheeks and a pale muzzle where the nose and mouth sit.
    c.circle(448, 648, 62, FUR_LIGHT, 0.85)
    c.circle(576, 648, 62, FUR_LIGHT, 0.85)
    c.ellipse(512, 662, 66, 44, MUZZLE)
    # Faint forehead stripes.
    for x in (470, 512, 554):
        c.ellipse(x, 508, 10, 26, FUR_DARK, 0.16)

    # Eyes: huge, amber, looking up at the snowflake.
    for ex in (452, 572):
        c.circle(ex, 578, 40, WHITE)
        c.circle(ex, 574, 34, IRIS)
        c.circle(ex, 566, 17, PUPIL)
        c.circle(ex - 11, 558, 8, WHITE)
        c.circle(ex + 12, 584, 4, WHITE, 0.9)

    # Nose: a tiny pink triangle, and on its tip the snowflake --
    # the whole story of the picture, so it is drawn big and bright.
    c.poly([(498, 632), (526, 632), (512, 650)], NOSE)
    c.snowflake(512, 624, 13, WHITE, 1.0)
    c.circle(492, 610, 3, WHITE, 0.9)
    c.circle(534, 606, 2.5, WHITE, 0.9)

    # Mouth: a small sleepy "w" under the nose.
    c.thick_line(512, 652, 496, 666, 3.5, (120, 105, 115), 0.85)
    c.thick_line(496, 666, 482, 656, 3.5, (120, 105, 115), 0.85)
    c.thick_line(512, 652, 528, 666, 3.5, (120, 105, 115), 0.85)
    c.thick_line(528, 666, 542, 656, 3.5, (120, 105, 115), 0.85)

    # Blush, soft and low.
    c.ellipse(414, 640, 26, 15, (244, 170, 175), 0.4)
    c.ellipse(610, 640, 26, 15, (244, 170, 175), 0.4)

    # Whiskers, thin and pale.
    for side in (-1, 1):
        for dy, ang in ((0, -0.18), (12, 0.0), (24, 0.18)):
            x0 = 512 + side * 62
            y0 = 648 + dy
            x1 = 512 + side * 148
            y1 = y0 + ang * 90
            c.thick_line(x0, y0, x1, y1, 2.2, (240, 240, 245), 0.75)


# --------------------------------------------------------------------- png
def write_png(path, c):
    raw = bytearray()
    for y in range(c.h):
        raw.append(0)  # filter: none
        start = (y * c.w) * 3
        raw += c.px[start:start + c.w * 3]

    def chunk(kind, data):
        out = struct.pack(">I", len(data)) + kind + data
        out += struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
        return out

    ihdr = struct.pack(">IIBBBBB", c.w, c.h, 8, 2, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", ihdr)
    png += chunk(b"IDAT", zlib.compress(bytes(raw), 6))
    png += chunk(b"IEND", b"")
    with open(path, "wb") as f:
        f.write(png)
    return len(png)


def main():
    out_dir = os.environ.get("OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    c = Canvas(W, H)
    draw_scene(c)
    path = os.path.join(out_dir, "entry.png")
    size = write_png(path, c)
    print(f"wrote {path} ({W}x{H}, {size} bytes)")
    assert size <= 1048576, "entry.png over the 1 MiB gate"


if __name__ == "__main__":
    main()
