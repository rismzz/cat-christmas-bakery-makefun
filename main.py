#!/usr/bin/env python3
"""A cat secretly running a Christmas bakery.

Stdlib-only procedural illustration: a supersampled scanline rasteriser
(2x, box-downsampled for anti-aliasing) paints a warm storybook bakery
at 3 a.m. -- a tabby chef caught mid-shift behind the counter, ovens
glowing, a CLOSED sign up, flour paw-prints everywhere.
Writes /output/entry.png (1024x1024, < 1 MiB) when run by the harness;
falls back to ./entry.png for local runs.
"""
import math
import os
import struct
import zlib

S = 2                      # supersample factor
W = H = 1024
SW, SH = W * S, H * S
px = bytearray(SW * SH * 3)

# ---------------------------------------------------------------- raster core
def _blend(x, y, c, a):
    if 0 <= x < SW and 0 <= y < SH:
        i = (y * SW + x) * 3
        if a >= 255:
            px[i], px[i + 1], px[i + 2] = c
        else:
            ia = 255 - a
            px[i] = (c[0] * a + px[i] * ia) // 255
            px[i + 1] = (c[1] * a + px[i + 1] * ia) // 255
            px[i + 2] = (c[2] * a + px[i + 2] * ia) // 255

def span(y, x0, x1, c, a=255):
    """Fill one supersampled scanline segment (coords already scaled)."""
    if y < 0 or y >= SH:
        return
    x0 = max(0, x0); x1 = min(SW - 1, x1)
    if x1 < x0:
        return
    i = (y * SW + x0) * 3
    j = (y * SW + x1 + 1) * 3
    if a >= 255:
        px[i:j] = bytes(c) * (x1 - x0 + 1)
    else:
        # C-speed alpha blend via per-channel translation tables
        key = (c, a)
        tables = _TABLES.get(key)
        if tables is None:
            ia = 255 - a
            tables = [bytes((c[ch] * a + v * ia) // 255 for v in range(256))
                      for ch in range(3)]
            _TABLES[key] = tables
        seg = px[i:j]
        for ch in range(3):
            seg[ch::3] = seg[ch::3].translate(tables[ch])
        px[i:j] = seg

_TABLES = {}

def rect(x, y, w, h, c, a=255):
    for yy in range(int(y * S), int((y + h) * S)):
        span(yy, int(x * S), int((x + w) * S) - 1, c, a)

def rrect(x, y, w, h, r, c, a=255):
    for yy in range(int(y * S), int((y + h) * S)):
        fy = yy / S
        dy = min(fy - y, y + h - fy)
        inset = 0.0
        if dy < r:
            inset = r - math.sqrt(max(0.0, r * r - (r - dy) ** 2))
        span(yy, int((x + inset) * S), int((x + w - inset) * S) - 1, c, a)

def ellipse(cx, cy, rx, ry, c, a=255):
    for yy in range(int((cy - ry) * S), int((cy + ry) * S) + 1):
        fy = (yy / S - cy) / ry
        if abs(fy) > 1:
            continue
        dx = rx * math.sqrt(1 - fy * fy)
        span(yy, int((cx - dx) * S), int((cx + dx) * S), c, a)

def circle(cx, cy, r, c, a=255):
    ellipse(cx, cy, r, r, c, a)

def poly(points, c, a=255):
    ys = [p[1] for p in points]
    for yy in range(int(min(ys) * S), int(max(ys) * S) + 1):
        fy = yy / S
        nodes = []
        n = len(points)
        for i in range(n):
            x1, y1 = points[i]; x2, y2 = points[(i + 1) % n]
            if (y1 <= fy < y2) or (y2 <= fy < y1):
                nodes.append(x1 + (fy - y1) * (x2 - x1) / (y2 - y1))
        nodes.sort()
        for i in range(0, len(nodes) - 1, 2):
            span(yy, int(nodes[i] * S), int(nodes[i + 1] * S), c, a)

def line(x1, y1, x2, y2, w, c, a=255):
    steps = max(2, int(math.hypot(x2 - x1, y2 - y1) * 2))
    for i in range(steps + 1):
        t = i / steps
        circle(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t, w / 2, c, a)

def curve(points, w, c, a=255):
    """Catmull-Rom-ish smooth polyline through points."""
    pts = [points[0]] + list(points) + [points[-1]]
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for j in range(25):
            t = j / 25; t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t +
                       (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
                       (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t +
                       (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
                       (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            circle(x, y, w / 2, c, a)

def outline_ellipse(cx, cy, rx, ry, w, c, a=255):
    steps = 90
    prev = None
    for i in range(steps + 1):
        t = i / steps * 2 * math.pi
        p = (cx + rx * math.cos(t), cy + ry * math.sin(t))
        if prev:
            line(prev[0], prev[1], p[0], p[1], w, c, a)
        prev = p

def vgrad(x, y, w, h, top, bot):
    for yy in range(int(y * S), int((y + h) * S)):
        t = (yy / S - y) / h
        c = tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3))
        span(yy, int(x * S), int((x + w) * S) - 1, c)

def glow(cx, cy, r, c, peak=90):
    steps = 30
    for i in range(steps, 0, -1):
        ellipse(cx, cy, r * i / steps, r * i / steps, c,
                max(2, int(peak * (1 - i / (steps + 1)))))

# ---------------------------------------------------------------- tiny font
FONT = {
 'A': "01110 10001 10001 11111 10001 10001 10001",
 'B': "11110 10001 10001 11110 10001 10001 11110",
 'C': "01110 10001 10000 10000 10000 10001 01110",
 'D': "11100 10010 10001 10001 10001 10010 11100",
 'E': "11111 10000 10000 11110 10000 10000 11111",
 'F': "11111 10000 10000 11110 10000 10000 10000",
 'G': "01110 10001 10000 10111 10001 10001 01111",
 'H': "10001 10001 10001 11111 10001 10001 10001",
 'I': "01110 00100 00100 00100 00100 00100 01110",
 'J': "00111 00010 00010 00010 00010 10010 01100",
 'K': "10001 10010 10100 11000 10100 10010 10001",
 'L': "10000 10000 10000 10000 10000 10000 11111",
 'M': "10001 11011 10101 10101 10001 10001 10001",
 'N': "10001 11001 10101 10011 10001 10001 10001",
 'O': "01110 10001 10001 10001 10001 10001 01110",
 'P': "11110 10001 10001 11110 10000 10000 10000",
 'Q': "01110 10001 10001 10001 10101 10010 01101",
 'R': "11110 10001 10001 11110 10100 10010 10001",
 'S': "01111 10000 10000 01110 00001 00001 11110",
 'T': "11111 00100 00100 00100 00100 00100 00100",
 'U': "10001 10001 10001 10001 10001 10001 01110",
 'V': "10001 10001 10001 10001 10001 01010 00100",
 'W': "10001 10001 10001 10101 10101 10101 01010",
 'X': "10001 01010 00100 00100 00100 01010 10001",
 'Y': "10001 10001 01010 00100 00100 00100 00100",
 'Z': "11111 00001 00010 00100 01000 10000 11111",
 '0': "01110 10001 10011 10101 11001 10001 01110",
 '1': "00100 01100 00100 00100 00100 00100 01110",
 '2': "01110 10001 00001 00110 01000 10000 11111",
 '3': "11111 00010 00100 00010 00001 10001 01110",
 '4': "00010 00110 01010 10010 11111 00010 00010",
 '5': "11111 10000 11110 00001 00001 10001 01110",
 '6': "00110 01000 10000 11110 10001 10001 01110",
 '7': "11111 00001 00010 00100 01000 01000 01000",
 '8': "01110 10001 10001 01110 10001 10001 01110",
 '9': "01110 10001 10001 01111 00001 00010 01100",
 ' ': "00000 00000 00000 00000 00000 00000 00000",
 '.': "00000 00000 00000 00000 00000 01100 01100",
 '!': "00100 00100 00100 00100 00100 00000 00100",
 '-': "00000 00000 00000 01110 00000 00000 00000",
 "'": "00100 00100 01000 00000 00000 00000 00000",
 '(': "00010 00100 01000 01000 01000 00100 00010",
 ')': "01000 00100 00010 00010 00010 00100 01000",
 '*': "00000 10101 01110 11111 01110 10101 00000",
}
def text_w(s, scale):
    return len(s) * 6 * scale - scale

def text(s, x, y, scale, c, align='left', a=255):
    s = s.upper()
    if align == 'center':
        x -= text_w(s, scale) / 2
    elif align == 'right':
        x -= text_w(s, scale)
    for ch in s:
        glyph = FONT.get(ch, FONT[' ']).split()
        for gy, row in enumerate(glyph):
            for gx, bit in enumerate(row):
                if bit == '1':
                    rect(x + gx * scale, y + gy * scale, scale, scale, c, a)
        x += 6 * scale

# ---------------------------------------------------------------- palette
INK    = (62, 34, 22)
WALL_T = (24, 62, 58);  WALL_B = (16, 44, 44)
WOOD_D = (92, 52, 30);  WOOD = (138, 82, 44);  WOOD_L = (184, 120, 66)
CREAM  = (250, 238, 210); PAPER = (246, 226, 182)
RED    = (178, 44, 40);   RED_D = (128, 30, 32)
GREEN  = (38, 104, 62);   GREEN_L = (66, 146, 84)
GOLD   = (240, 178, 64);  GOLD_L = (252, 214, 120)
ORANGE = (238, 138, 52);  ORANGE_D = (196, 96, 34);  ORANGE_L = (252, 182, 104)
WHITE  = (255, 250, 240)
NIGHT  = (18, 30, 66);    NIGHT_L = (42, 62, 118)

def star(cx, cy, r, c):
    pts = []
    for i in range(10):
        ang = -math.pi / 2 + i * math.pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
    poly(pts, c)

def heart(cx, cy, r, c):
    circle(cx - r * 0.45, cy - r * 0.2, r * 0.55, c)
    circle(cx + r * 0.45, cy - r * 0.2, r * 0.55, c)
    poly([(cx - r * 0.95, cy), (cx + r * 0.95, cy), (cx, cy + r * 1.15)], c)

def gingerbread(cx, cy, s, icing=WHITE):
    """A little gingerbread person, s = half-height."""
    brown = (150, 88, 40)
    circle(cx, cy - s * 0.72, s * 0.34, brown)
    line(cx, cy - s * 0.42, cx, cy + s * 0.35, s * 0.52, brown)
    line(cx - s * 0.58, cy - s * 0.30, cx + s * 0.58, cy - s * 0.30, s * 0.27, brown)
    line(cx, cy + s * 0.3, cx - s * 0.45, cy + s * 0.95, s * 0.36, brown)
    line(cx, cy + s * 0.3, cx + s * 0.45, cy + s * 0.95, s * 0.36, brown)
    circle(cx - s * 0.12, cy - s * 0.78, s * 0.05, icing)
    circle(cx + s * 0.12, cy - s * 0.78, s * 0.05, icing)
    for i, col in enumerate([RED, GREEN_L, GOLD]):
        circle(cx, cy - s * 0.22 + i * s * 0.24, s * 0.07, col)

def croissant(cx, cy, s):
    for i, dx in enumerate([-0.85, -0.45, 0, 0.45, 0.85]):
        r = s * (0.34 - abs(dx) * 0.16)
        ellipse(cx + dx * s, cy + abs(dx) * s * 0.28, r, r * 0.8,
                (216, 142, 62) if i % 2 else (232, 164, 80))
    ellipse(cx, cy - s * 0.08, s * 0.3, s * 0.12, (246, 196, 110))

def cupcake(cx, cy, s, frosting):
    poly([(cx - s * 0.55, cy), (cx + s * 0.55, cy),
          (cx + s * 0.42, cy + s * 0.8), (cx - s * 0.42, cy + s * 0.8)], RED)
    for i in range(-2, 3):
        line(cx + i * s * 0.2, cy + s * 0.06, cx + i * s * 0.16,
             cy + s * 0.74, 3, RED_D)
    ellipse(cx, cy - s * 0.12, s * 0.58, s * 0.34, frosting)
    ellipse(cx, cy - s * 0.42, s * 0.4, s * 0.3, frosting)
    circle(cx, cy - s * 0.78, s * 0.17, RED)
    circle(cx - s * 0.05, cy - s * 0.84, s * 0.05, WHITE)

def pie(cx, cy, s):
    ellipse(cx, cy, s, s * 0.42, (196, 122, 54))
    ellipse(cx, cy - s * 0.1, s * 0.9, s * 0.36, (226, 158, 80))
    for dx in (-0.5, 0, 0.5):
        line(cx + dx * s - s * 0.28, cy - s * 0.32, cx + dx * s + s * 0.28,
             cy + s * 0.12, s * 0.13, (240, 184, 96))
    star(cx, cy - s * 0.12, s * 0.2, (250, 210, 130))

def loaf(cx, cy, s):
    rrect(cx - s, cy - s * 0.55, 2 * s, s * 0.95, s * 0.42, (206, 134, 58))
    ellipse(cx, cy - s * 0.42, s * 0.92, s * 0.4, (232, 168, 86))
    for dx in (-0.55, 0, 0.55):
        line(cx + dx * s - s * 0.16, cy - s * 0.62, cx + dx * s + s * 0.16,
             cy - s * 0.34, 5, (250, 216, 150))

def paw_print(cx, cy, s, c, a=200, rot=0.0):
    def rotp(dx, dy):
        return (cx + dx * math.cos(rot) - dy * math.sin(rot),
                cy + dx * math.sin(rot) + dy * math.cos(rot))
    x, y = rotp(0, s * 0.25)
    ellipse(x, y, s * 0.62, s * 0.5, c, a)
    for dx, dy in [(-0.62, -0.35), (-0.22, -0.58), (0.22, -0.58), (0.62, -0.35)]:
        x, y = rotp(dx * s, dy * s)
        ellipse(x, y, s * 0.2, s * 0.27, c, a)

# ---------------------------------------------------------------- the bakery
def room():
    vgrad(0, 0, W, 820, WALL_T, WALL_B)
    # wallpaper dots, barely there
    for gy in range(60, 800, 92):
        for gx in range(46 + (gy // 92 % 2) * 46, 1024, 92):
            circle(gx, gy, 4, (255, 240, 200), 26)
    # floorboards
    vgrad(0, 812, W, 212, (122, 72, 40), (78, 42, 24))
    for i in range(9):
        x = i * 140 - 60
        line(x, 1024, x + 190, 812, 5, (60, 32, 18), 160)
    for y in (862, 922, 982):
        line(0, y, W, y, 4, (60, 32, 18), 120)
    rect(0, 800, W, 14, WOOD_D)
    # warm pool of lamplight behind the cat
    glow(512, 430, 470, (255, 196, 110), 64)

def window():
    # arched snowy window, left: it is the middle of the night outside
    rrect(52, 104, 252, 356, 90, WOOD_D)
    rrect(68, 120, 220, 324, 76, NIGHT)
    vgrad(68, 120, 220, 220, NIGHT_L, NIGHT)
    circle(238, 188, 34, (250, 240, 205))          # moon
    circle(224, 178, 30, NIGHT_L)
    for sx, sy in [(104, 160), (150, 210), (118, 268), (262, 268), (196, 146)]:
        star(sx, sy, 7, (255, 246, 210))
    ellipse(120, 452, 130, 62, (226, 238, 250))    # snow hills
    ellipse(262, 462, 120, 70, (240, 246, 252))
    for tx, ts in [(112, 46), (168, 34), (252, 40)]:   # snowy pines
        for k in range(3):
            wdt = ts * (1 - k * 0.26)
            poly([(tx - wdt, 428 - k * ts * 0.62), (tx + wdt, 428 - k * ts * 0.62),
                  (tx, 428 - (k + 1.25) * ts * 0.62)], (22, 66, 58))
        poly([(tx - ts * 0.4, 428 - ts * 1.7), (tx + ts * 0.4, 428 - ts * 1.7),
              (tx, 428 - ts * 2.25)], (240, 246, 252))
    import random
    rng = random.Random(7)
    for _ in range(90):                            # falling snow
        circle(rng.uniform(76, 280), rng.uniform(128, 436),
               rng.uniform(1.6, 3.6), WHITE, 220)
    rect(172, 120, 12, 324, WOOD_D)                # mullions
    rect(68, 276, 220, 12, WOOD_D)
    # garland over the arch
    curve([(52, 150), (120, 96), (196, 84), (272, 104), (308, 156)], 17, GREEN)
    for gx, gy, col in [(86, 118, RED), (150, 94, GOLD), (216, 90, RED),
                        (276, 122, GOLD)]:
        circle(gx, gy, 9, col); circle(gx - 3, gy - 3, 3, WHITE)

def sign_and_lights():
    # the shop sign -- everybody else is asleep
    line(392, 0, 392, 44, 5, INK); line(640, 0, 640, 44, 5, INK)
    rrect(330, 42, 372, 76, 16, WOOD_D)
    rrect(340, 52, 352, 56, 12, (66, 38, 24))
    text("MIDNIGHT BAKERY", 516, 68, 3.6, GOLD_L, 'center')
    star(348, 80, 8, GOLD); star(684, 80, 8, GOLD)
    # string lights sagging across the room
    bulbs = [RED, GOLD, GREEN_L, (110, 180, 240), (244, 130, 180)]
    for (x1, x2, sag) in [(0, 340, 66), (692, 1024, 66)]:
        pts = []
        for i in range(21):
            t = i / 20
            pts.append((x1 + (x2 - x1) * t, 26 + sag * 4 * t * (1 - t)))
        curve(pts, 4, INK)
        for i in range(1, 10):
            t = i / 10
            bx = x1 + (x2 - x1) * t
            by = 26 + sag * 4 * t * (1 - t)
            col = bulbs[i % len(bulbs)]
            glow(bx, by + 16, 26, col, 70)
            rect(bx - 4, by, 8, 10, INK)
            circle(bx, by + 18, 9, col)
            circle(bx - 3, by + 14, 3, WHITE)

def clock():
    # 3 a.m. -- the secret shift
    circle(884, 146, 60, WOOD_D)
    circle(884, 146, 51, CREAM)
    for i in range(12):
        a = i * math.pi / 6
        circle(884 + 41 * math.sin(a), 146 - 41 * math.cos(a),
               5 if i % 3 == 0 else 3, INK)
    line(884, 146, 884, 110, 9, INK)               # minute hand up
    line(884, 146, 916, 146, 11, RED)              # hour hand on 3
    circle(884, 146, 8, INK)

def menu_board():
    rrect(52, 498, 230, 132, 10, WOOD_D)
    rrect(62, 508, 210, 112, 8, (34, 48, 44))
    text("TONIGHT", 167, 518, 2.8, GOLD_L, 'center')
    line(92, 544, 242, 544, 3, GOLD, 180)
    for i, item in enumerate(["GINGERBREAD", "MINCE PIES", "CATNIP COCOA"]):
        text(item, 84, 556 + i * 24, 2.1, CREAM)
        star(74, 564 + i * 24, 5, GOLD)

def oven():
    # brick oven, right, glowing: something is already baking
    rrect(742, 392, 248, 380, 26, (146, 74, 52))
    for row in range(9):
        y = 420 + row * 40
        line(748, y, 984, y, 4, (110, 52, 38), 170)
        for k in range(4):
            x = 792 + k * 58 + (row % 2) * 29
            if x < 984:
                line(x, y, x, y + 40, 4, (110, 52, 38), 170)
    glow(866, 540, 180, (255, 150, 60), 80)
    # arched mouth, raised so the fire reads above the counter
    ellipse(866, 538, 88, 92, (52, 26, 18))
    rect(778, 538, 176, 104, (52, 26, 18))
    ellipse(866, 550, 74, 78, (120, 44, 16))
    rect(792, 550, 148, 92, (120, 44, 16))
    ellipse(866, 616, 70, 32, (246, 140, 44))      # fire bed
    for fx, fh in [(820, 58), (852, 88), (884, 70), (912, 48)]:
        poly([(fx - 17, 632), (fx + 17, 632), (fx, 632 - fh)], (252, 178, 62))
        poly([(fx - 9, 632), (fx + 9, 632), (fx, 632 - fh * 0.62)], (255, 226, 140))
    loaf(866, 592, 42)                             # tonight's loaf
    rrect(756, 640, 220, 18, 8, WOOD_D)            # hearth shelf
    # chimney pipe + wreath above
    rect(930, 300, 40, 104, (104, 58, 44))
    rect(920, 288, 60, 20, (84, 44, 34))
    outline_ellipse(812, 330, 40, 40, 20, GREEN)
    outline_ellipse(812, 330, 40, 40, 8, GREEN_L)
    for i in range(8):
        a = i * math.pi / 4
        circle(812 + 40 * math.cos(a), 330 + 40 * math.sin(a), 6, RED)
    poly([(800, 366), (824, 366), (812, 392)], RED)   # bow tails
    circle(812, 366, 8, RED_D)
    # baking timer dinging on the shelf
    circle(788, 622, 17, GOLD); circle(788, 622, 12, CREAM)
    line(788, 622, 788, 612, 4, INK); line(788, 622, 796, 626, 4, INK)
    for dx, dy in [(-26, -22), (0, -32), (26, -22)]:
        line(788 + dx * 0.6, 622 + dy * 0.6, 788 + dx, 622 + dy, 5, GOLD_L)

def cat():
    """The proprietor, caught. Big, central, unmistakably in charge."""
    cx = 500
    # tail curling round the counter edge, tip flicking
    curve([(620, 640), (700, 660), (742, 600), (724, 520), (664, 492)],
          44, ORANGE)
    curve([(620, 640), (700, 660), (742, 600), (724, 520), (664, 492)],
          44, ORANGE_D, 0)
    for tx, ty in [(726, 566), (712, 522)]:
        line(tx - 16, ty + 12, tx + 14, ty - 14, 13, ORANGE_D)
    circle(664, 492, 24, CREAM)
    # body in a baker's apron over a red jumper
    ellipse(cx, 620, 172, 168, RED)
    poly([(cx - 118, 520), (cx + 118, 520), (cx + 142, 700), (cx - 142, 700)],
         CREAM)
    poly([(cx - 118, 520), (cx + 118, 520), (cx + 126, 596), (cx - 126, 596)],
         (242, 228, 196))
    line(cx - 84, 470, cx - 104, 528, 15, CREAM)   # apron straps
    line(cx + 84, 470, cx + 104, 528, 15, CREAM)
    rrect(cx - 62, 576, 124, 66, 12, (236, 218, 182))   # pocket
    line(cx - 62, 576, cx + 62, 576, 6, (196, 172, 130))
    line(cx - 62, 576, cx - 62, 636, 5, (196, 172, 130))
    line(cx + 62, 576, cx + 62, 636, 5, (196, 172, 130))
    gingerbread(cx, 610, 24)                       # peeking from the pocket
    # flour dusted all over the apron: evidence
    for fx, fy, fr in [(cx - 96, 566, 26), (cx + 88, 640, 30), (cx - 40, 676, 22)]:
        ellipse(fx, fy, fr, fr * 0.6, WHITE, 120)
    # left arm: presenting a tray of gingerbread men, very professionally
    curve([(cx - 140, 556), (cx - 210, 566), (cx - 240, 516)], 52, RED)
    ellipse(cx - 248, 508, 28, 22, ORANGE)         # paw under tray
    ellipse(cx - 252, 486, 88, 15, (196, 200, 208))    # tray
    ellipse(cx - 252, 481, 88, 13, (226, 230, 238))
    gingerbread(186, 446, 32); gingerbread(248, 438, 36); gingerbread(310, 446, 32)
    # right arm raised: one paw up -- "shhh"
    curve([(cx + 138, 552), (cx + 212, 512), (cx + 196, 428)], 52, RED)
    ellipse(cx + 194, 408, 30, 36, ORANGE)
    for i in range(3):                             # toe beans
        ellipse(cx + 178 + i * 17, 382, 8, 11, (244, 150, 150))
    ellipse(cx + 195, 412, 14, 17, (244, 150, 150))
    # ears (one flopped under the hat band)
    poly([(cx - 138, 330), (cx - 158, 196), (cx - 52, 258)], ORANGE)
    poly([(cx + 138, 330), (cx + 158, 196), (cx + 52, 258)], ORANGE)
    poly([(cx - 128, 306), (cx - 140, 224), (cx - 72, 262)], (244, 150, 150))
    poly([(cx + 128, 306), (cx + 140, 224), (cx + 72, 262)], (244, 150, 150))
    # head
    ellipse(cx, 382, 158, 140, ORANGE)
    ellipse(cx, 452, 96, 66, CREAM)                # muzzle/chin
    ellipse(cx - 104, 440, 34, 24, (250, 160, 120), 150)   # blush
    ellipse(cx + 104, 440, 34, 24, (250, 160, 120), 150)
    # tabby stripes
    for dx in (-58, 0, 58):
        curve([(cx + dx, 258), (cx + dx * 1.08, 292), (cx + dx * 1.12, 318)],
              13, ORANGE_D)
    for sx, sy, ex, ey in [(-150, 386, -112, 398), (-146, 430, -110, 432),
                           (150, 386, 112, 398), (146, 430, 110, 432)]:
        line(cx + sx, sy, cx + ex, ey, 12, ORANGE_D)
    # chef hat, slightly too big, holly tucked in the band
    ellipse(cx - 74, 196, 66, 58, WHITE)
    ellipse(cx + 74, 196, 66, 58, WHITE)
    ellipse(cx, 168, 84, 72, WHITE)
    ellipse(cx - 30, 150, 40, 30, (255, 255, 255))
    rrect(cx - 128, 222, 256, 52, 16, (244, 238, 226))
    line(cx - 128, 262, cx + 128, 262, 6, (214, 202, 180))
    for hx, hy, hr in [(cx + 104, 240, 11), (cx + 124, 252, 10), (cx + 106, 260, 9)]:
        circle(hx, hy, hr, RED); circle(hx - 3, hy - 3, 3, WHITE)
    ellipse(cx + 132, 232, 20, 9, GREEN_L)
    # caught-in-the-act face: huge eyes locked on the viewer
    for ex in (cx - 62, cx + 62):
        ellipse(ex, 382, 37, 44, WHITE)
        ellipse(ex, 388, 27, 34, (44, 92, 52))
        ellipse(ex, 390, 15, 24, (20, 26, 20))
        circle(ex - 9, 372, 9, WHITE)
        circle(ex + 10, 404, 5, WHITE)
    curve([(cx - 96, 322), (cx - 62, 308), (cx - 28, 320)], 10, ORANGE_D)  # brows up
    curve([(cx + 28, 320), (cx + 62, 308), (cx + 96, 322)], 10, ORANGE_D)
    poly([(cx - 15, 436), (cx + 15, 436), (cx, 452)], (226, 96, 104))      # nose
    ellipse(cx, 474, 14, 16, (122, 48, 44))        # small "o" mouth: busted
    ellipse(cx, 481, 8, 7, (244, 140, 150))
    for wy in (428, 446, 464):                     # whiskers, flour-dusted
        line(cx - 92, wy, cx - 178, wy - 12 + (wy - 428), 5, WHITE, 230)
        line(cx + 92, wy, cx + 178, wy - 12 + (wy - 428), 5, WHITE, 230)
    ellipse(cx - 70, 300, 30, 16, WHITE, 110)      # flour on the forehead
    # speech bubble: the whole secret in four words
    rrect(668, 196, 300, 96, 34, WHITE)
    poly([(700, 282), (742, 282), (664, 336)], WHITE)
    text("YOU SAW", 818, 216, 4.4, INK, 'center')
    text("NOTHING.", 818, 254, 4.4, RED_D, 'center')

def counter():
    # counter front with a glass display of tonight's work
    rrect(72, 676, 880, 196, 14, WOOD_D)
    rrect(84, 688, 856, 172, 10, WOOD)
    for x in range(150, 940, 118):                 # panel grooves
        line(x, 700, x, 848, 5, WOOD_D, 150)
    # display case, left
    rrect(104, 700, 396, 148, 12, (52, 36, 26))
    rrect(114, 710, 376, 128, 9, (66, 92, 96))
    vgrad(114, 710, 376, 128, (96, 130, 132), (52, 80, 88))
    rect(114, 776, 376, 8, WOOD_L)                 # shelf
    croissant(176, 748, 44); pie(282, 750, 46)
    cupcake(392, 726, 34, (250, 196, 214)); cupcake(452, 726, 34, CREAM)
    gingerbread(168, 812, 30); loaf(272, 818, 42)
    cupcake(382, 796, 30, (150, 96, 60)); croissant(452, 814, 36)
    poly([(150, 710), (240, 710), (170, 838), (114, 838)], WHITE, 46)  # glass shine
    poly([(300, 710), (340, 710), (262, 838), (236, 838)], WHITE, 34)
    # CLOSED sign hanging on the counter -- officially, nobody is here
    line(618, 692, 646, 722, 5, INK); line(842, 692, 814, 722, 5, INK)
    rrect(596, 718, 268, 104, 14, RED_D)
    rrect(606, 728, 248, 84, 10, RED)
    text("CLOSED", 730, 742, 6, WHITE, 'center')
    text("(SHHH)", 730, 790, 2.6, GOLD_L, 'center')
    # counter top slab
    rrect(56, 646, 912, 40, 12, WOOD_L)
    rect(56, 646, 912, 10, (214, 154, 92))
    # flour dust + paw prints across the top: the paper trail
    for fx, fy, fr in [(150, 664, 60), (430, 668, 74), (700, 664, 58), (900, 668, 44)]:
        ellipse(fx, fy, fr, 11, WHITE, 130)
    paw_print(356, 664, 17, WHITE, 235, 0.4)
    paw_print(452, 658, 15, WHITE, 220, -0.3)
    paw_print(646, 666, 16, WHITE, 235, 0.2)
    # rolling pin + mixing bowl + mug of cocoa on top
    line(112, 666, 252, 658, 27, (226, 188, 138))
    line(92, 668, 118, 666, 14, WOOD_D); line(244, 659, 272, 657, 14, WOOD_D)
    ellipse(356, 640, 52, 20, (70, 110, 140))
    poly([(304, 636), (408, 636), (380, 676), (332, 676)], (70, 110, 140))
    ellipse(356, 634, 46, 15, CREAM)               # dough
    line(380, 600, 356, 634, 12, WOOD_L)           # spoon
    rrect(540, 606, 46, 42, 8, RED)                # cocoa mug
    outline_ellipse(594, 627, 15, 14, 8, RED)
    ellipse(563, 608, 21, 7, (110, 62, 34))
    curve([(552, 592), (544, 576), (554, 560)], 6, WHITE, 170)   # steam
    curve([(574, 592), (582, 576), (572, 560)], 6, WHITE, 170)

def foreground():
    # flour sack, left, already raided
    poly([(96, 1024), (104, 900), (150, 862), (226, 862), (262, 906), (268, 1024)],
         (232, 216, 182))
    ellipse(186, 868, 62, 22, (246, 238, 216))
    ellipse(186, 862, 46, 15, WHITE)
    text("FLOUR", 186, 934, 4, WOOD_D, 'center')
    paw_print(186, 990, 20, (196, 170, 128), 255, 0.2)
    ellipse(300, 1006, 66, 15, WHITE, 150)         # spilled flour
    paw_print(330, 1000, 16, WHITE, 240, -0.5)
    paw_print(428, 982, 15, WHITE, 210, 0.3)
    paw_print(520, 1008, 16, WHITE, 235, -0.2)
    # the accomplice: a mouse in a Santa hat, hauling a cookie bigger than it is
    mx, my = 792, 952
    curve([(mx + 52, my + 26), (mx + 118, my + 34), (mx + 142, my - 6)],
          9, (244, 170, 170))
    ellipse(mx, my, 58, 44, (168, 164, 176))
    ellipse(mx + 6, my + 16, 38, 28, (222, 218, 226))
    circle(mx - 34, my - 42, 24, (168, 164, 176))  # ears
    circle(mx + 22, my - 50, 22, (168, 164, 176))
    circle(mx - 34, my - 42, 13, (244, 170, 170))
    circle(mx + 22, my - 50, 12, (244, 170, 170))
    ellipse(mx - 44, my - 6, 34, 30, (184, 180, 192))   # head
    circle(mx - 52, my - 14, 7, INK)
    circle(mx - 54, my - 17, 2.5, WHITE)
    circle(mx - 78, my + 2, 7, (226, 96, 104))     # nose
    for wy in (-2, 6):
        line(mx - 72, my + wy, mx - 116, my + wy - 6, 3, WHITE, 220)
    poly([(mx - 62, my - 34), (mx - 6, my - 44), (mx - 44, my - 96)], RED)  # Santa hat
    rrect(mx - 66, my - 46, 64, 16, 8, WHITE)
    circle(mx - 44, my - 98, 13, WHITE)
    # the cookie, nearly as big as the mouse
    circle(mx - 118, my + 6, 46, (206, 150, 84))
    circle(mx - 118, my + 6, 46, (206, 150, 84))
    outline_ellipse(mx - 118, my + 6, 46, 46, 7, (170, 112, 52))
    for dx, dy in [(-22, -18), (8, -26), (24, 4), (-8, 16), (-30, 18), (16, 26)]:
        circle(mx - 118 + dx, my + 6 + dy, 7, (92, 52, 30))
    line(mx - 40, my + 18, mx - 82, my + 10, 15, (168, 164, 176))   # pushing paw
    ellipse(mx + 30, my + 42, 24, 11, (150, 146, 160))              # feet
    ellipse(mx - 26, my + 44, 24, 11, (150, 146, 160))
    # scattered crumbs + a dropped candy cane
    for cx_, cy_ in [(612, 990), (648, 1010), (586, 1016), (700, 986)]:
        circle(cx_, cy_, 5, (206, 150, 84))
    curve([(906, 1020), (906, 946), (920, 922), (946, 926), (948, 952)],
          17, WHITE)
    for t in range(6):
        y = 1012 - t * 15
        line(897, y, 915, y - 9, 9, RED)
    # vignette to tuck the corners into the night
    for i in range(10):
        inset = i * 26
        a = 10
        rect(0, 0, W, inset, (8, 16, 20), a)
        rect(0, H - inset, W, inset, (8, 16, 20), a)
        rect(0, 0, inset, H, (8, 16, 20), a)
        rect(W - inset, 0, inset, H, (8, 16, 20), a)

def draw():
    room()
    window()
    sign_and_lights()
    clock()
    menu_board()
    oven()
    cat()
    counter()
    foreground()

# ---------------------------------------------------------------- PNG out
def write_png(path):
    raw = bytearray()
    for y in range(H):
        raw.append(0)
        for x in range(W):
            r = g = b = 0
            for dy in range(S):
                base = ((y * S + dy) * SW + x * S) * 3
                for dx in range(S):
                    i = base + dx * 3
                    r += px[i]; g += px[i + 1]; b += px[i + 2]
            n = S * S
            raw += bytes((r // n, g // n, b // n))
    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
           + chunk(b"IEND", b""))
    with open(path, "wb") as f:
        f.write(png)
    return len(png)

def main():
    draw()
    out = "/output/entry.png" if os.path.isdir("/output") else "entry.png"
    size = write_png(out)
    print(f"wrote {out}: {W}x{H}, {size} bytes")

if __name__ == "__main__":
    main()

