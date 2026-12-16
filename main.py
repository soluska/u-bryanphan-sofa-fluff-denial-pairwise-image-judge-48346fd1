#!/usr/bin/env python3
"""Sofa Fluff Denial: a golden retriever pleading innocent.

One original editorial-cartoon picture, drawn entirely in code with a
small standard-library rasterizer (no Pillow in the grader image, no
external assets, no network). Rendered at 2x and box-downsampled for
smooth edges, then encoded as a 1024x1024 PNG with zlib. Deterministic:
two runs write identical bytes to /output/entry.png (or
$MAKEFUN_OUTPUT_DIR/entry.png when set, for local runs).

The joke, readable at a glance: a golden retriever sits bolt upright and
proud in the middle of a sofa whose cushion has plainly just exploded.
White stuffing covers the sofa, the floor, the air, and the dog itself --
a puff sits on its head like a wig and one escapes the corner of its
mouth -- while its eyes slide sideways, brows raised, under a speech
bubble asking "WHAT CUSHION?"
"""
import binascii
import math
import os
import random
import struct
import zlib

W = H = 1024
SS = 2  # supersampling factor

# ---------------------------------------------------------------- palette
INK = (58, 38, 34)            # warm near-black outline
WALL_TOP = (255, 226, 186)    # warm cream wall
WALL_BOT = (250, 199, 155)
FLOOR = (172, 112, 70)
FLOOR_D = (138, 84, 48)
FLOOR_L = (196, 138, 88)
RUG = (196, 74, 70)
RUG_D = (160, 52, 54)
RUG_L = (226, 120, 104)
SOFA = (38, 116, 128)         # deep teal sofa, contrasts the gold dog
SOFA_D = (26, 86, 98)
SOFA_L = (66, 150, 158)
SOFA_XL = (96, 178, 182)
CUSHION = (240, 168, 64)      # surviving mustard cushion
CUSHION_D = (204, 128, 40)
GOLD = (232, 164, 72)         # retriever coat
GOLD_L = (248, 196, 110)
GOLD_D = (196, 124, 44)
GOLD_XD = (160, 94, 34)
CREAM = (255, 240, 210)       # chest / muzzle
FLUFF = (255, 253, 248)
FLUFF_SH = (214, 226, 236)    # blue-grey fluff shadow
PINK = (244, 150, 150)
RED = (208, 64, 56)
LEAF = (84, 148, 88)
LEAF_D = (58, 116, 66)
WHITE = (255, 255, 255)


class Canvas:
    """Tiny RGB rasterizer on a bytearray, coordinates in logical pixels."""

    def __init__(self, w, h):
        self.w, self.h = w * SS, h * SS
        self.px = bytearray(self.w * self.h * 3)

    def _span(self, yy, x0, x1, color, alpha):
        if yy < 0 or yy >= self.h:
            return
        x0, x1 = max(0, x0), min(self.w - 1, x1)
        if x1 < x0:
            return
        if alpha >= 1.0:
            self.px[(yy * self.w + x0) * 3:(yy * self.w + x1 + 1) * 3] = \
                bytes(color) * (x1 - x0 + 1)
        else:
            keep = 1.0 - alpha
            for xx in range(x0, x1 + 1):
                i = (yy * self.w + xx) * 3
                self.px[i] = int(self.px[i] * keep + color[0] * alpha)
                self.px[i + 1] = int(self.px[i + 1] * keep + color[1] * alpha)
                self.px[i + 2] = int(self.px[i + 2] * keep + color[2] * alpha)

    def gradient(self, top, bot, y0=0, y1=H):
        for ly in range(y0, y1):
            t = (ly - y0) / max(1, y1 - y0 - 1)
            c = bytes(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
            for yy in range(ly * SS, (ly + 1) * SS):
                self.px[yy * self.w * 3:(yy + 1) * self.w * 3] = c * self.w

    def rect(self, x0, y0, x1, y1, color, alpha=1.0):
        for yy in range(int(y0 * SS), int(y1 * SS)):
            self._span(yy, int(x0 * SS), int(x1 * SS) - 1, color, alpha)

    def ellipse(self, cx, cy, rx, ry, color, alpha=1.0):
        if rx <= 0 or ry <= 0:
            return
        y_lo, y_hi = int((cy - ry) * SS), int((cy + ry) * SS)
        for yy in range(y_lo, y_hi + 1):
            dy = (yy / SS - cy) / ry
            if abs(dy) >= 1.0:
                continue
            dx = rx * math.sqrt(1.0 - dy * dy)
            self._span(yy, int((cx - dx) * SS), int((cx + dx) * SS),
                       color, alpha)

    def circle(self, cx, cy, r, color, alpha=1.0):
        self.ellipse(cx, cy, r, r, color, alpha)

    def polygon(self, pts, color, alpha=1.0):
        ys = [p[1] for p in pts]
        y_lo, y_hi = int(min(ys) * SS), int(max(ys) * SS)
        n = len(pts)
        for yy in range(y_lo, y_hi + 1):
            y = yy / SS
            xs = []
            for i in range(n):
                x1, y1 = pts[i]
                x2, y2 = pts[(i + 1) % n]
                if (y1 <= y < y2) or (y2 <= y < y1):
                    xs.append(x1 + (y - y1) / (y2 - y1) * (x2 - x1))
            xs.sort()
            for i in range(0, len(xs) - 1, 2):
                self._span(yy, int(xs[i] * SS), int(xs[i + 1] * SS),
                           color, alpha)

    def rounded_rect(self, x0, y0, x1, y1, r, color, alpha=1.0):
        r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
        self.rect(x0 + r, y0, x1 - r, y1, color, alpha)
        self.rect(x0, y0 + r, x1, y1 - r, color, alpha)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r),
                       (x0 + r, y1 - r), (x1 - r, y1 - r)):
            self.circle(cx, cy, r, color, alpha)

    def capsule(self, x0, y0, x1, y1, width, color, alpha=1.0):
        """Thick line segment with round caps."""
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / length * width / 2, dx / length * width / 2
        self.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny),
                      (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], color, alpha)
        self.circle(x0, y0, width / 2, color, alpha)
        self.circle(x1, y1, width / 2, color, alpha)

    def arc(self, cx, cy, rx, ry, a0, a1, width, color, alpha=1.0):
        steps = max(8, int(abs(a1 - a0) * max(rx, ry) / 6))
        prev = None
        for i in range(steps + 1):
            a = a0 + (a1 - a0) * i / steps
            p = (cx + rx * math.cos(a), cy + ry * math.sin(a))
            if prev is not None:
                self.capsule(prev[0], prev[1], p[0], p[1], width, color, alpha)
            prev = p

    def outlined_ellipse(self, cx, cy, rx, ry, fill, line=5):
        self.ellipse(cx, cy, rx + line, ry + line, INK)
        self.ellipse(cx, cy, rx, ry, fill)

    def outlined_rounded(self, x0, y0, x1, y1, r, fill, line=5):
        self.rounded_rect(x0 - line, y0 - line, x1 + line, y1 + line,
                          r + line, INK)
        self.rounded_rect(x0, y0, x1, y1, r, fill)

    def outlined_polygon(self, pts, fill, line=5):
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        big = []
        for x, y in pts:
            d = math.hypot(x - cx, y - cy) or 1.0
            big.append((x + (x - cx) / d * line, y + (y - cy) / d * line))
        self.polygon(big, INK)
        self.polygon(pts, fill)

    def downsample(self):
        out = bytearray(W * H * 3)
        for y in range(H):
            for x in range(W):
                r = g = b = 0
                for dy in range(SS):
                    base = ((y * SS + dy) * self.w + x * SS) * 3
                    for dx in range(SS):
                        i = base + dx * 3
                        r += self.px[i]
                        g += self.px[i + 1]
                        b += self.px[i + 2]
                o = (y * W + x) * 3
                n = SS * SS
                out[o], out[o + 1], out[o + 2] = r // n, g // n, b // n
        return bytes(out)


# ------------------------------------------------------------ 5x7 bitmap font
FONT = {
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "?": ["01110", "10001", "00001", "00010", "00100", "00000", "00100"],
    " ": ["00000"] * 7,
}


def draw_text(cv, text, cx, cy, scale, color):
    """Centered bitmap text; scale = pixels per font cell."""
    width = len(text) * 6 * scale - scale
    x = cx - width / 2
    y = cy - 7 * scale / 2
    for ch in text:
        glyph = FONT[ch]
        for row in range(7):
            for col in range(5):
                if glyph[row][col] == "1":
                    cv.rounded_rect(x + col * scale, y + row * scale,
                                    x + (col + 1) * scale,
                                    y + (row + 1) * scale,
                                    scale * 0.32, color)
        x += 6 * scale


# ------------------------------------------------------------------- helpers
def puff(cv, cx, cy, r, rng, outline=True):
    """One cloud of cushion stuffing: overlapping white lobes."""
    lobes = [(0, 0, 1.0)]
    for _ in range(6):
        a = rng.uniform(0, math.tau)
        d = rng.uniform(0.35, 0.75)
        lobes.append((math.cos(a) * d, math.sin(a) * d * 0.72,
                      rng.uniform(0.45, 0.7)))
    if outline:
        for dx, dy, s in lobes:
            cv.circle(cx + dx * r, cy + dy * r + 3, r * s + 4, INK)
    for dx, dy, s in lobes:
        cv.circle(cx + dx * r, cy + dy * r + 4, r * s, FLUFF_SH)
    for dx, dy, s in lobes:
        cv.circle(cx + dx * r, cy + dy * r - 2, r * s * 0.94, FLUFF)
    # soft underside shading so big puffs read as stuffing, not snowballs
    if r >= 34:
        cv.ellipse(cx, cy + r * 0.52, r * 0.62, r * 0.3, FLUFF_SH, alpha=0.5)
        cv.ellipse(cx - r * 0.3, cy - r * 0.34, r * 0.3, r * 0.18, WHITE)


def feather(cv, cx, cy, length, angle, rng):
    """A single drifting feather / tuft with a centre shaft."""
    dx, dy = math.cos(angle), math.sin(angle)
    nx, ny = -dy, dx
    pts = []
    for t in (0.0, 0.3, 0.62, 0.88, 1.0):
        wdt = length * 0.20 * math.sin(math.pi * min(1.0, t * 1.12))
        pts.append((cx + dx * length * (t - 0.5) + nx * wdt,
                    cy + dy * length * (t - 0.5) + ny * wdt))
    for t in (0.88, 0.62, 0.3, 0.0):
        wdt = length * 0.20 * math.sin(math.pi * min(1.0, t * 1.12))
        pts.append((cx + dx * length * (t - 0.5) - nx * wdt,
                    cy + dy * length * (t - 0.5) - ny * wdt))
    cv.outlined_polygon(pts, FLUFF, line=3)
    cv.capsule(cx - dx * length * 0.55, cy - dy * length * 0.55,
               cx + dx * length * 0.48, cy + dy * length * 0.48,
               3, FLUFF_SH)


def burst_lines(cv, cx, cy, rng, count=9, r0=60, r1=110):
    """Cartoon explosion ticks radiating from the torn cushion."""
    for i in range(count):
        a = -math.pi * 0.95 + i * (math.pi * 1.15 / max(1, count - 1))
        a += rng.uniform(-0.06, 0.06)
        rr0 = r0 * rng.uniform(0.85, 1.1)
        rr1 = r1 * rng.uniform(0.9, 1.25)
        cv.capsule(cx + math.cos(a) * rr0, cy + math.sin(a) * rr0 * 0.8,
                   cx + math.cos(a) * rr1, cy + math.sin(a) * rr1 * 0.8,
                   7, INK)


# --------------------------------------------------------------------- scene
def draw_room(cv, rng):
    cv.gradient(WALL_TOP, WALL_BOT, 0, 780)
    # wallpaper dots, subtle
    for gy in range(48, 760, 96):
        for gx in range(48 + (gy // 96 % 2) * 48, 1024, 96):
            cv.circle(gx, gy, 5, (255, 240, 214), alpha=0.55)
    # floor
    cv.rect(0, 780, W, H, FLOOR)
    for i, y in enumerate(range(812, H, 54)):
        cv.rect(0, y, W, y + 5, FLOOR_D)
        for x in range((i * 173) % 340, W, 340):
            cv.rect(x, y - 49, x + 5, y, FLOOR_D)
    cv.rect(0, 772, W, 786, FLOOR_L)
    cv.rect(0, 786, W, 792, INK)
    # rug under the sofa, already collecting fluff
    cv.outlined_ellipse(512, 912, 448, 96, RUG, line=5)
    cv.ellipse(512, 912, 392, 74, RUG_L)
    cv.ellipse(512, 912, 322, 54, RUG)
    for i in range(28):
        a = i / 28 * math.tau
        cv.circle(512 + math.cos(a) * 356, 912 + math.sin(a) * 64, 7, CREAM)
    # crooked picture frame, knocked askew by the blast
    cx, cy, ang = 150, 168, -0.14
    def rot(x, y):
        return (cx + x * math.cos(ang) - y * math.sin(ang),
                cy + x * math.sin(ang) + y * math.cos(ang))
    cv.outlined_polygon([rot(-92, -72), rot(92, -72), rot(92, 72),
                         rot(-92, 72)], (120, 76, 44), line=5)
    cv.polygon([rot(-76, -56), rot(76, -56), rot(76, 56), rot(-76, 56)],
               (178, 222, 232))
    # tiny painted dog portrait inside, serenely unbothered
    px, py = rot(0, 6)
    cv.circle(px, py - 14, 30, GOLD)
    cv.ellipse(px - 30, py - 8, 12, 24, GOLD_D)
    cv.ellipse(px + 30, py - 8, 12, 24, GOLD_D)
    cv.ellipse(px, py + 4, 17, 12, CREAM)
    cv.circle(px - 11, py - 20, 4, INK)
    cv.circle(px + 11, py - 20, 4, INK)
    cv.ellipse(px, py - 2, 7, 5, INK)
    cv.polygon([rot(-40, 56), rot(40, 56), rot(24, 30), rot(-24, 30)], RED)
    # houseplant at the far left that also took shrapnel, leaves askew
    cv.polygon([(18, 786), (104, 786), (92, 706), (30, 706)], INK)
    cv.polygon([(25, 779), (97, 779), (87, 713), (35, 713)], RED)
    cv.rect(24, 700, 98, 716, RUG_D)
    for a, ln in ((-2.35, 105), (-1.95, 140), (-1.5, 155), (-1.05, 128)):
        ex, ey = 61 + math.cos(a) * ln, 706 + math.sin(a) * ln
        cv.capsule(61, 706, ex, ey, 8, LEAF_D)
        # pointed leaf: two arcs meeting at the tip
        mx, my = (61 + ex) / 2, (706 + ey) / 2
        nx, ny = -math.sin(a), math.cos(a)
        cv.outlined_polygon(
            [(61, 706), (mx + nx * 24, my + ny * 24), (ex, ey),
             (mx - nx * 24, my - ny * 24)], LEAF, line=3)
        cv.capsule(61, 706, ex, ey, 3, LEAF_D)
    puff(cv, 61, 560, 24, rng)


def draw_sofa(cv, rng):
    # shadow
    cv.ellipse(512, 856, 440, 44, INK, alpha=0.18)
    # backrest
    cv.outlined_rounded(128, 372, 896, 700, 64, SOFA, line=6)
    cv.rounded_rect(152, 392, 872, 520, 48, SOFA_L)
    # back cushions: left intact, middle behind dog, right is the victim
    cv.outlined_rounded(168, 408, 392, 628, 42, SOFA_L, line=5)
    cv.outlined_rounded(632, 408, 856, 628, 42, SOFA_D, line=5)
    # tufting buttons on the intact cushion
    for bx in (228, 280, 332):
        for by in (472, 548):
            cv.circle(bx, by, 8, SOFA_D)
            cv.circle(bx - 2, by - 2, 3, SOFA_XL)
    # seat base
    cv.outlined_rounded(120, 648, 904, 824, 40, SOFA, line=6)
    cv.rounded_rect(144, 664, 880, 724, 30, SOFA_L)
    cv.rect(144, 768, 880, 800, SOFA_D)
    # seat cushions
    cv.outlined_rounded(196, 636, 496, 736, 34, SOFA_XL, line=5)
    cv.outlined_rounded(528, 636, 828, 736, 34, SOFA_L, line=5)
    # arms
    cv.outlined_rounded(84, 500, 224, 812, 56, SOFA, line=6)
    cv.outlined_rounded(800, 500, 940, 812, 56, SOFA, line=6)
    cv.ellipse(154, 512, 62, 30, SOFA_L)
    cv.ellipse(870, 512, 62, 30, SOFA_L)
    cv.arc(154, 512, 62, 30, math.pi, math.tau, 5, INK)
    cv.arc(870, 512, 62, 30, math.pi, math.tau, 5, INK)
    # wooden legs
    for lx in (168, 828):
        cv.polygon([(lx - 18, 820), (lx + 18, 820), (lx + 12, 876),
                    (lx - 12, 876)], INK)
        cv.polygon([(lx - 12, 824), (lx + 12, 824), (lx + 8, 868),
                    (lx - 8, 868)], FLOOR_D)
    # surviving mustard throw cushion, leaning away from the blast
    pts = [(238, 540), (348, 512), (376, 622), (262, 652)]
    cv.outlined_polygon(pts, CUSHION, line=6)
    cv.polygon([(262, 556), (340, 534), (360, 614), (282, 636)], CUSHION_D)
    cv.polygon([(278, 564), (332, 548), (346, 606), (294, 622)], CUSHION)
    cv.circle(312, 584, 9, RED)


def draw_exploded_cushion(cv, rng):
    """The victim: a torn teal cushion shell erupting stuffing, right side."""
    cx, cy = 742, 560
    # pale starburst behind the blast so "exploded" reads instantly
    star = []
    for i in range(24):
        a = i / 24 * math.tau
        rr = 196 if i % 2 == 0 else 138
        star.append((cx + math.cos(a) * rr, cy - 34 + math.sin(a) * rr * 0.82))
    cv.polygon(star, (255, 214, 120), alpha=0.85)
    burst_lines(cv, cx, cy - 30, rng)
    # two jagged shell halves flapping open
    left = [(648, 470), (724, 520), (688, 566), (730, 610), (660, 668),
            (626, 560)]
    right = [(836, 462), (782, 528), (828, 572), (780, 622), (848, 672),
             (868, 556)]
    cv.outlined_polygon(left, SOFA_L, line=6)
    cv.outlined_polygon(right, SOFA, line=6)
    cv.polygon([(660, 500), (706, 534), (680, 566), (708, 600), (668, 640),
                (646, 562)], SOFA_XL)
    # erupting stuffing core
    puff(cv, cx, cy - 66, 74, rng)
    puff(cv, cx - 58, cy + 6, 62, rng)
    puff(cv, cx + 62, cy + 2, 66, rng)
    puff(cv, cx, cy + 58, 70, rng)
    puff(cv, cx - 8, cy - 8, 58, rng)
    # torn seam stitching along both shell halves
    for x, y in ((664, 512), (688, 548), (672, 590), (690, 626)):
        cv.capsule(x, y, x + 16, y + 10, 5, CREAM)
    for x, y in ((820, 504), (798, 542), (814, 584), (796, 620)):
        cv.capsule(x, y, x - 16, y + 10, 5, CREAM)
    # a limp zipper dangling from the right shell, teeth and pull tab
    cv.capsule(842, 640, 866, 712, 9, INK)
    for i in range(5):
        cv.circle(847 + i * 5, 656 + i * 14, 4, CUSHION)
    cv.outlined_rounded(852, 708, 880, 744, 8, CUSHION, line=4)
    # fabric scraps flying off
    for sx, sy, a in ((612, 420, 0.5), (884, 404, -0.4), (906, 620, 0.9)):
        pts = []
        for dx, dy in ((-34, -16), (30, -24), (38, 14), (-8, 26), (-36, 8)):
            pts.append((sx + dx * math.cos(a) - dy * math.sin(a),
                        sy + dx * math.sin(a) + dy * math.cos(a)))
        cv.outlined_polygon(pts, SOFA_L, line=4)


def draw_dog(cv, rng):
    cx = 486  # dog sits left of centre; the crime scene is on its left... 
    # (viewer right) -- proud, upright, chest out
    # tail, wagging up out to the left over the sofa back, fluff stuck to it;
    # motion arcs sell the wag the dog is pretending is not happening
    cv.arc(cx - 268, 540, 40, 58, 2.4, 4.4, 6, INK, alpha=0.55)
    cv.arc(cx - 296, 540, 40, 72, 2.5, 4.3, 6, INK, alpha=0.4)
    # curved plume: segments along a rising arc, tapering, feathery underside
    tail_pts = [(cx - 104, 700), (cx - 176, 668), (cx - 224, 612),
                (cx - 244, 548), (cx - 238, 492)]
    for width, color in ((58, INK), (46, GOLD)):
        for (x0, y0), (x1, y1) in zip(tail_pts, tail_pts[1:]):
            cv.capsule(x0, y0, x1, y1, width, color)
    for (x0, y0), (x1, y1) in zip(tail_pts[1:], tail_pts[2:]):
        cv.capsule(x0 - 6, y0 + 8, x1 - 6, y1 + 8, 30, GOLD_L)
    cv.capsule(cx - 244, 548, cx - 238, 492, 30, CREAM)
    puff(cv, cx - 240, 472, 25, rng)
    # haunches
    cv.outlined_ellipse(cx - 118, 688, 86, 78, GOLD, line=6)
    cv.outlined_ellipse(cx + 118, 688, 86, 78, GOLD, line=6)
    # hind paws splayed on the seat
    for sx in (-1, 1):
        cv.outlined_ellipse(cx + sx * 168, 748, 58, 30, GOLD_L, line=5)
        for t in (-1, 0, 1):
            cv.capsule(cx + sx * 168 + t * 26, 730,
                       cx + sx * 168 + t * 26, 748, 5, GOLD_XD)
    # torso: proud upright triangle of golden fur
    torso = [(cx - 128, 736), (cx - 104, 520), (cx - 62, 448),
             (cx + 62, 448), (cx + 104, 520), (cx + 128, 736)]
    cv.outlined_polygon(torso, GOLD, line=6)
    # cream chest bib
    chest = [(cx - 66, 730), (cx - 52, 540), (cx - 30, 470), (cx + 30, 470),
             (cx + 52, 540), (cx + 66, 730)]
    cv.polygon(chest, CREAM)
    # chest fur zigzags
    for i, y in enumerate(range(540, 716, 44)):
        wdt = 44 - i * 3
        cv.polygon([(cx - wdt, y), (cx, y + 26), (cx + wdt, y),
                    (cx + wdt - 12, y + 12), (cx, y + 34),
                    (cx - wdt + 12, y + 12)], (244, 222, 184))
    # front legs planted straight, paws together, very formal
    for sx in (-1, 1):
        cv.outlined_rounded(cx + sx * 58 - 30, 580, cx + sx * 58 + 30, 744,
                            28, GOLD_L, line=5)
        cv.outlined_ellipse(cx + sx * 58, 750, 44, 24, CREAM, line=5)
        for t in (-1, 0, 1):
            cv.capsule(cx + sx * 58 + t * 22, 738, cx + sx * 58 + t * 22,
                       754, 5, GOLD_XD)
    # fur strokes on the shoulders
    for sx in (-1, 1):
        for i in range(4):
            y = 500 + i * 46
            cv.capsule(cx + sx * (88 - i * 4), y, cx + sx * (104 - i * 4),
                       y + 30, 6, GOLD_D)
    # ---- head, held high
    hy = 348
    # ears first, long floppy retriever ears
    for sx in (-1, 1):
        # rounded floppy ear: sampled teardrop, wide at top, soft tip below
        ear = []
        for i in range(17):
            t = i / 16
            a = math.pi * (0.5 + t)  # sweep down the outer side
            ex = cx + sx * (112 + 44 * math.sin(t * math.pi) ** 0.7)
            ey = hy - 92 + t * 216
            ear.append((ex, ey))
        for i in range(16, -1, -1):
            t = i / 16
            ear.append((cx + sx * (76 + 10 * math.sin(t * math.pi)),
                        hy - 80 + t * 196))
        cv.outlined_polygon(ear, GOLD_D, line=6)
        inner = [(cx + sx * 104, hy - 52), (cx + sx * 134, hy - 10),
                 (cx + sx * 128, hy + 62), (cx + sx * 102, hy + 90),
                 (cx + sx * 92, hy + 20)]
        cv.polygon(inner, GOLD_XD)
        for i in range(3):
            cv.capsule(cx + sx * (112 + i * 10), hy - 20 + i * 8,
                       cx + sx * (108 + i * 10), hy + 66, 5, GOLD_D)
    # skull
    cv.outlined_ellipse(cx, hy, 128, 116, GOLD, line=6)
    cv.ellipse(cx, hy - 58, 88, 48, GOLD_L, alpha=0.75)
    # cheek ruffs
    for sx in (-1, 1):
        cv.polygon([(cx + sx * 104, hy + 30), (cx + sx * 140, hy + 92),
                    (cx + sx * 84, hy + 108)], GOLD_L)
    # muzzle
    cv.outlined_ellipse(cx, hy + 62, 74, 52, CREAM, line=5)
    cv.ellipse(cx, hy + 44, 52, 30, WHITE)
    # nose, big and glossy
    cv.outlined_ellipse(cx, hy + 34, 34, 24, INK, line=4)
    cv.ellipse(cx - 12, hy + 26, 12, 7, (120, 104, 100))
    cv.capsule(cx, hy + 56, cx, hy + 74, 6, INK)
    # mouth: tiny flat denial line, shifted guiltily to one side,
    # with one puff of stuffing escaping the corner
    cv.arc(cx - 26, hy + 66, 30, 16, 0.25, math.pi - 0.7, 7, INK)
    cv.arc(cx + 30, hy + 66, 24, 13, 0.7, math.pi - 0.4, 7, INK)
    puff(cv, cx + 78, hy + 92, 21, rng)
    # eyes sliding sideways toward the cushion, whites showing
    for sx in (-1, 1):
        ex = cx + sx * 56
        cv.outlined_ellipse(ex, hy - 26, 30, 34, WHITE, line=5)
        # iris pushed hard toward viewer-right (the crime scene)
        cv.circle(ex + 17, hy - 32, 15, (96, 58, 32))
        cv.circle(ex + 17, hy - 32, 8, INK)
        cv.circle(ex + 12, hy - 39, 5, WHITE)
        # upper lid, half-mast with innocence
        cv.arc(ex, hy - 30, 31, 33, math.pi * 1.08, math.pi * 1.92, 8, GOLD_D)
    # brows raised high in theatrical innocence, one higher than the other;
    # drawn after the eyes and kept clear of the fluff wig so they read
    cv.arc(cx - 58, hy - 66, 36, 22, math.pi * 1.10, math.pi * 1.90, 11, INK)
    cv.arc(cx + 58, hy - 76, 36, 22, math.pi * 1.10, math.pi * 1.90, 11, INK)
    # blush, because of course
    cv.ellipse(cx - 96, hy + 34, 22, 13, PINK, alpha=0.65)
    cv.ellipse(cx + 96, hy + 34, 22, 13, PINK, alpha=0.65)
    # the incriminating fluff wig, perched high so the brows stay visible
    puff(cv, cx - 30, hy - 132, 42, rng)
    puff(cv, cx + 34, hy - 124, 26, rng)
    # one nervous sweat drop flying off -- the denial is not effortless
    dx, dy = cx - 172, hy - 92
    drop = [(dx, dy - 46)]
    for i in range(13):
        a = -math.pi / 2 + i / 12 * math.pi  # right side, tip to bottom
        drop.append((dx + 21 * math.sin(a + math.pi / 2) * (0.35 + 0.65 * i / 12),
                     dy - 46 + (i / 12) * 74))
    for i in range(12, -1, -1):
        a = -math.pi / 2 + i / 12 * math.pi
        drop.append((dx - 21 * math.sin(a + math.pi / 2) * (0.35 + 0.65 * i / 12),
                     dy - 46 + (i / 12) * 74))
    cv.outlined_polygon(drop, (140, 200, 232), line=4)
    cv.circle(dx - 7, dy + 8, 6, WHITE)
    # red collar with a gold tag: a respectable citizen
    cv.arc(cx, hy + 96, 88, 52, 0.15, math.pi - 0.15, 26, INK)
    cv.arc(cx, hy + 96, 88, 52, 0.15, math.pi - 0.15, 17, RED)
    cv.outlined_ellipse(cx, hy + 152, 20, 20, CUSHION, line=4)
    cv.circle(cx, hy + 152, 7, CUSHION_D)


def draw_fluff_field(cv, rng):
    """Stuffing absolutely everywhere, denser near the blast."""
    # airborne puffs and feathers
    spots = [(196, 300, 34), (300, 196, 28), (648, 210, 30), (770, 300, 38),
             (906, 250, 30), (120, 440, 30), (920, 452, 34), (560, 130, 24),
             (392, 120, 22), (838, 130, 24), (250, 420, 24), (700, 404, 26)]
    for x, y, r in spots:
        puff(cv, x, y, r, rng)
    for x, y, ln, a in ((268, 262, 74, 0.7), (712, 168, 82, -0.5),
                        (880, 348, 70, 1.1), (156, 548, 66, -0.9),
                        (648, 286, 56, 0.3), (428, 180, 64, -1.2),
                        (952, 560, 62, 0.6), (96, 640, 58, 1.4)):
        feather(cv, x, y, ln, a, rng)
    # motion swooshes
    for x, y, a0 in ((330, 330, 2.6), (806, 220, 3.4), (180, 380, 2.2)):
        cv.arc(x, y, 54, 30, a0, a0 + 1.5, 6, INK, alpha=0.55)
    # drifts on the seat and arms, kept clear of the formal front paws
    for x, y, r in ((252, 700, 40), (330, 742, 32), (648, 736, 38),
                    (152, 540, 34), (872, 548, 36), (596, 686, 28)):
        puff(cv, x, y, r, rng)
    # drifts on the rug and floor, smaller so the rug still reads as a rug
    for x, y, r in ((188, 888, 40), (338, 930, 44), (516, 900, 36),
                    (694, 932, 46), (846, 884, 40), (104, 958, 32),
                    (928, 954, 34), (428, 970, 34), (614, 864, 30)):
        puff(cv, x, y, r, rng)
    # paw-print trail pressed into the floor fluff, leading away from
    # the sofa -- the dog has clearly never been near it
    for x, y, s in ((392, 892, 1.15), (466, 924, 1.0), (552, 892, 1.15)):
        cv.ellipse(x, y, 18 * s, 14 * s, CREAM, alpha=0.8)
        for dx, dy in ((-20, -14), (-7, -21), (7, -21), (20, -14)):
            cv.ellipse(x + dx * s, y + dy * s, 7 * s, 9 * s, CREAM,
                       alpha=0.8)
    # loose single feathers on the floor
    for x, y, a in ((262, 862, 0.4), (760, 868, -0.7), (520, 950, 1.2),
                    (140, 812, -0.3), (896, 812, 0.9)):
        feather(cv, x, y, 56, a, rng)


def draw_speech(cv):
    # bubble top-right, tail pointing down-left at the dog's mouth
    cv.polygon([(712, 172), (596, 392), (772, 198)], INK)
    cv.polygon([(720, 166), (618, 368), (768, 190)], WHITE)
    cv.outlined_rounded(628, 40, 990, 200, 44, WHITE, line=6)
    draw_text(cv, "WHAT", 809, 90, 8, INK)
    draw_text(cv, "CUSHION?", 809, 152, 7, INK)


def render():
    rng = random.Random(48346)
    cv = Canvas(W, H)
    draw_room(cv, rng)
    draw_sofa(cv, rng)
    draw_exploded_cushion(cv, rng)
    draw_dog(cv, rng)
    draw_fluff_field(cv, rng)
    draw_speech(cv)
    return cv.downsample()


def encode_png(rgb):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", binascii.crc32(tag + data) & 0xFFFFFFFF))

    raw = bytearray()
    stride = W * 3
    for y in range(H):
        raw.append(0)
        raw += rgb[y * stride:(y + 1) * stride]
    ihdr = struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
            chunk(b"IDAT", zlib.compress(bytes(raw), 9)) +
            chunk(b"IEND", b""))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    data = encode_png(render())
    with open(os.path.join(out_dir, "entry.png"), "wb") as fh:
        fh.write(data)
    print(f"wrote {out_dir}/entry.png ({len(data)} bytes, {W}x{H})")


if __name__ == "__main__":
    main()
