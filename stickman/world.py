"""Backgrounds, props, effects, speech bubbles, captions and title cards."""
import math

from PIL import Image

from .skeleton import SEAT_H, _heart
from .util import clamp, ease_out, ease_out_back, lerp, mix, rand, rgb, smooth

GROUND_FRAC = 0.80
INK = (40, 40, 44)

# ---------------------------------------------------------------------------
# Backgrounds
# ---------------------------------------------------------------------------

PRESETS = {
    "white": dict(sky=("#ffffff", "#ffffff"), ground="#ffffff", line="#222222", layers=[]),
    "paper": dict(sky=("#fbf7ee", "#f3ecdc"), ground="#efe6d2", line="#3a3630", layers=[]),
    "park": dict(sky=("#7cc7ff", "#e4f5ff"), ground="#7cc85a", line="#4f9a3a",
                 layers=[("sun", 0.04), ("clouds", 0.15), ("hills", 0.35), ("trees_far", 0.55)]),
    "city": dict(sky=("#8ec5ff", "#eaf4ff"), ground="#9a9a9f", line="#5d5d63",
                 layers=[("clouds", 0.12), ("city_far", 0.3), ("city_near", 0.6)]),
    "sunset": dict(sky=("#ff7e5f", "#feb47b"), ground="#6b5b4b", line="#3f342a",
                   layers=[("sun_low", 0.04), ("city_far_dark", 0.3)]),
    "night": dict(sky=("#070b26", "#2b2f6b"), ground="#26351f", line="#121a0e",
                  layers=[("stars", 0.03), ("moon", 0.05), ("hills_dark", 0.35)]),
    "room": dict(sky=("#f4e4c4", "#ead2a5"), ground="#a8764a", line="#6e4b2b",
                 layers=[("wainscot", 1.0)]),
    "office": dict(sky=("#e3eaf0", "#d3dde6"), ground="#8f9aa3", line="#5d666d",
                   layers=[("office_window", 1.0)]),
    "desert": dict(sky=("#ffcf7a", "#fff3d2"), ground="#e9bd6c", line="#b98b3e",
                   layers=[("sun_big", 0.04), ("dunes", 0.35)]),
    "beach": dict(sky=("#62c1ff", "#d8f1ff"), ground="#f2d9a0", line="#d1b06b",
                  layers=[("sun", 0.04), ("clouds", 0.12), ("sea", 0.4)]),
    "snow": dict(sky=("#a8c0d8", "#e9f1f8"), ground="#fbfdff", line="#b8c8d8",
                 layers=[("mountains", 0.25), ("snowfall", 0.0)]),
    "space": dict(sky=("#000005", "#14082b"), ground="#5a5a66", line="#2b2b33",
                  layers=[("stars", 0.03), ("planet", 0.06)]),
}


class Background:
    def __init__(self, spec, W, H, OW=None, OH=None):
        """W, H: stage size (world units). OW, OH: output frame size (for the sky gradient)."""
        if isinstance(spec, str) or spec is None:
            spec = {"preset": spec or "white"}
        base = dict(PRESETS.get(spec.get("preset", "white"), PRESETS["white"]))
        if spec.get("preset") not in PRESETS and spec.get("preset") is not None:
            # unknown preset string may be a solid colour
            try:
                c = rgb(spec["preset"])
                base = dict(sky=(c, c), ground=mix(c, (0, 0, 0), 0.15), line=mix(c, (0, 0, 0), 0.5), layers=[])
            except ValueError:
                pass
        sky = spec.get("sky", base["sky"])
        if isinstance(sky, str):
            sky = (sky, sky)
        self.sky = (rgb(sky[0]), rgb(sky[1]))
        self.ground = rgb(spec.get("ground", base["ground"]))
        self.line = rgb(spec.get("line", base["line"]))
        self.layers = base["layers"] if "layers" not in spec else [(n, p) for n, p in spec["layers"]]
        self.W, self.H = W, H
        self.OW, self.OH = OW or W, OH or H
        self.gy = H * GROUND_FRAC
        self._sky_cache = {}

    def sky_image(self, ss):
        if ss not in self._sky_cache:
            w, h = int(self.OW * ss), int(self.OH * ss)
            col = Image.new("RGB", (1, 256))
            for i in range(256):
                col.putpixel((0, i), mix(self.sky[0], self.sky[1], i / 255.0))
            self._sky_cache[ss] = col.resize((w, h), Image.BILINEAR)
        return self._sky_cache[ss]

    def draw_layers(self, make_painter, t):
        for name, p in self.layers:
            fn = LAYERS.get(name)
            if fn:
                fn(make_painter(p), self, t)

    def draw_ground(self, pt):
        left, right = pt.world_x_range(50)
        pt.rect(left, self.gy, right, self.gy + self.H * 2, fill=self.ground)
        pt.line([(left, self.gy), (right, self.gy)], self.line, 3, caps=False)


def _tiles(pt, spacing, margin=300):
    left, right = pt.world_x_range(margin)
    k0 = int(math.floor(left / spacing))
    k1 = int(math.ceil(right / spacing))
    return range(k0, k1 + 1)


def _cloud(pt, x, y, s, col=(255, 255, 255)):
    for dx, dy, r in ((0, 0, 30), (32, -12, 34), (66, 0, 28), (30, 10, 30)):
        pt.circle((x + dx * s, y + dy * s), r * s, fill=col)


def L_sun(pt, bg, t):
    pt.circle((bg.W * 0.82, bg.H * 0.18), 48, fill=(255, 226, 90))
    pt.circle((bg.W * 0.82, bg.H * 0.18), 62, outline=(255, 236, 140), width=6)


def L_sun_big(pt, bg, t):
    pt.circle((bg.W * 0.75, bg.H * 0.25), 80, fill=(255, 240, 160))
    pt.circle((bg.W * 0.75, bg.H * 0.25), 62, fill=(255, 214, 90))


def L_sun_low(pt, bg, t):
    pt.circle((bg.W * 0.3, bg.gy - 230), 70, fill=(255, 214, 130))


def L_moon(pt, bg, t):
    c = (bg.W * 0.8, bg.H * 0.18)
    pt.circle(c, 40, fill=(245, 245, 225))
    pt.circle((c[0] + 18, c[1] - 10), 34, fill=mix(bg.sky[0], bg.sky[1], 0.15))


def L_stars(pt, bg, t):
    top = min(0.0, pt.world_y_range(20)[0])
    span = bg.gy * 0.85 - top
    n = max(2, int(span / 240))
    for k in _tiles(pt, 60, 100):
        for j in range(n):
            x = k * 60 + rand("sx", k, j) * 60
            y = top + rand("sy", k, j) * span
            tw = 0.6 + 0.4 * math.sin(t * 2 + k * 1.7 + j)
            r = 1.2 + 1.6 * rand("sr", k, j) * tw
            pt.circle((x, y), r, fill=(255, 255, 230))


def L_planet(pt, bg, t):
    c = (bg.W * 0.25, bg.H * 0.25)
    pt.circle(c, 70, fill=(230, 140, 80))
    pt.ellipse(c, 120, 18, outline=(240, 200, 150), width=5)


def L_clouds(pt, bg, t):
    for k in _tiles(pt, 420):
        x = k * 420 + rand("cx", k) * 200 + t * 8
        y = bg.H * (0.1 + 0.18 * rand("cy", k))
        _cloud(pt, x, y, 0.8 + 0.5 * rand("cs", k))


def L_hills(pt, bg, t, col=(108, 186, 86), amp=55, base=40):
    left, right = pt.world_x_range(100)
    pts = [(left, bg.gy + 5)]
    x = left
    while x <= right + 40:
        y = bg.gy - base - amp * (0.5 + 0.5 * math.sin(x / 210.0)) - 20 * math.sin(x / 77.0 + 1)
        pts.append((x, y))
        x += 30
    pts.append((right + 40, bg.gy + 5))
    pt.poly(pts, fill=col)


def L_hills_dark(pt, bg, t):
    L_hills(pt, bg, t, col=(22, 38, 30))


def L_mountains(pt, bg, t):
    for k in _tiles(pt, 360):
        x = k * 360 + rand("mx", k) * 120
        h = 180 + 150 * rand("mh", k)
        pt.poly([(x - 260, bg.gy + 2), (x, bg.gy - h), (x + 260, bg.gy + 2)], fill=(132, 152, 178))
        pt.poly([(x - 55, bg.gy - h + 55 * 0.95), (x, bg.gy - h), (x + 55, bg.gy - h + 55 * 0.95),
                 (x + 20, bg.gy - h + 70), (x - 15, bg.gy - h + 60)], fill=(250, 252, 255))


def L_trees_far(pt, bg, t):
    for k in _tiles(pt, 260):
        x = k * 260 + rand("tx", k) * 140
        s = 0.55 + 0.3 * rand("ts", k)
        pt.rect(x - 5 * s, bg.gy - 80 * s, x + 5 * s, bg.gy + 2, fill=(110, 85, 60))
        for dx, dy, r in ((0, -110, 42), (-28, -88, 32), (28, -88, 32)):
            pt.circle((x + dx * s, bg.gy + dy * s), r * s, fill=(76, 150, 70))


def _city(pt, bg, spacing, hmin, hvar, col, win, tag):
    for k in _tiles(pt, spacing):
        x = k * spacing
        w = spacing * (0.7 + 0.25 * rand(tag, "w", k))
        h = hmin + hvar * rand(tag, "h", k)
        pt.rect(x, bg.gy - h, x + w, bg.gy + 2, fill=col)
        if win:
            cols = max(1, int(w // 26))
            rows = int(h // 34)
            for i in range(cols):
                for j in range(rows - 1):
                    if rand(tag, k, i, j) < 0.7:
                        wx = x + 10 + i * 26
                        wy = bg.gy - h + 14 + j * 34
                        pt.rect(wx, wy, wx + 12, wy + 18, fill=win)


def L_city_far(pt, bg, t):
    _city(pt, bg, 130, 180, 200, (176, 196, 222), None, "far")


def L_city_far_dark(pt, bg, t):
    _city(pt, bg, 120, 150, 200, (120, 70, 80), None, "fard")


def L_city_near(pt, bg, t):
    _city(pt, bg, 190, 140, 160, (120, 132, 156), (250, 236, 170), "near")


def L_dunes(pt, bg, t):
    L_hills(pt, bg, t, col=(232, 184, 100), amp=45, base=10)


def L_sea(pt, bg, t):
    left, right = pt.world_x_range(100)
    pt.rect(left, bg.gy - 70, right, bg.gy + 2, fill=(46, 140, 210))
    x = left
    while x < right:
        y = bg.gy - 70 + 3 * math.sin(x / 40 + t * 2)
        pt.line([(x, y), (x + 20, y)], (220, 240, 255), 2, caps=False)
        x += 55


def L_snowfall(pt, bg, t):
    left, right = pt.world_x_range(10)
    top, bottom = pt.world_y_range(10)
    w, h = right - left, bottom - top
    n = int(90 * max(1.0, h / bg.H))
    for i in range(n):
        x = left + (rand("fx", i) * w + 25 * math.sin(t + i)) % w
        y = top + (rand("fy", i) * h + t * (40 + 40 * rand("fv", i))) % h
        pt.circle((x, y), 1.5 + 2 * rand("fr", i), fill=(255, 255, 255))


def L_wainscot(pt, bg, t):
    left, right = pt.world_x_range(100)
    pt.rect(left, bg.gy - 110, right, bg.gy, fill=mix(bg.sky[1], (120, 80, 40), 0.25))
    pt.line([(left, bg.gy - 110), (right, bg.gy - 110)], mix(bg.sky[1], (80, 50, 20), 0.45), 4, caps=False)


def L_office_window(pt, bg, t):
    for k in _tiles(pt, 700):
        x = k * 700 + 120
        pt.rect(x, bg.gy - 380, x + 260, bg.gy - 170, fill=(170, 215, 245), outline=(120, 130, 140), width=6)
        pt.line([(x + 130, bg.gy - 380), (x + 130, bg.gy - 170)], (120, 130, 140), 5)


LAYERS = {
    "sun": L_sun, "sun_big": L_sun_big, "sun_low": L_sun_low, "moon": L_moon, "stars": L_stars,
    "planet": L_planet, "clouds": L_clouds, "hills": L_hills, "hills_dark": L_hills_dark,
    "mountains": L_mountains, "trees_far": L_trees_far, "city_far": L_city_far,
    "city_far_dark": L_city_far_dark, "city_near": L_city_near, "dunes": L_dunes, "sea": L_sea,
    "snowfall": L_snowfall, "wainscot": L_wainscot, "office_window": L_office_window,
}

# ---------------------------------------------------------------------------
# Props (sizes are for scale 1, matching a 190px tall figure)
# ---------------------------------------------------------------------------


def draw_prop(pt, spec, gy, t):
    kind = spec.get("type")
    x = float(spec.get("x", 0))
    s = float(spec.get("scale", 1.0))
    f = -1 if spec.get("flip") else 1
    y = gy - float(spec.get("y", 0))
    col = rgb(spec["color"]) if spec.get("color") else None
    fn = PROPS.get(kind)
    if fn is None:
        raise KeyError(f"unknown prop '{kind}'. Known: {', '.join(sorted(PROPS))}")
    fn(pt, x, y, s, f, col, spec, t)


def P_tree(pt, x, y, s, f, col, spec, t):
    pt.poly([(x - 12 * s, y), (x + 12 * s, y), (x + 8 * s, y - 120 * s), (x - 8 * s, y - 120 * s)], fill=(120, 84, 52))
    c = col or (70, 160, 70)
    for dx, dy, r in ((0, -175, 62), (-48, -140, 46), (48, -140, 46), (-25, -205, 40), (28, -200, 42)):
        pt.circle((x + dx * s, y + dy * s), r * s, fill=c)
    for dx, dy, r in ((-20, -185, 18), (30, -150, 14)):
        pt.circle((x + dx * s, y + dy * s), r * s, fill=mix(c, (255, 255, 255), 0.18))


def P_pine(pt, x, y, s, f, col, spec, t):
    pt.rect(x - 9 * s, y - 40 * s, x + 9 * s, y, fill=(110, 76, 46))
    c = col or (40, 120, 70)
    for i, (w, h) in enumerate(((75, 40), (60, 95), (45, 145))):
        base = y - (35 + i * 48) * s
        pt.poly([(x - w * s, base), (x + w * s, base), (x, base - 85 * s)], fill=c)


def P_palm(pt, x, y, s, f, col, spec, t):
    pts = [(x + math.sin(i / 6) * 20 * s * f, y - i * 24 * s) for i in range(9)]
    pt.line(pts, (150, 110, 60), 14 * s)
    top = pts[-1]
    for a in (-160, -120, -60, -20, -90):
        r = math.radians(a)
        tip = (top[0] + math.cos(r) * 90 * s, top[1] + math.sin(r) * 40 * s + 40 * s)
        mid = (top[0] + math.cos(r) * 50 * s, top[1] + math.sin(r) * 40 * s - 10 * s)
        pt.line([top, mid, tip], col or (50, 150, 70), 12 * s)


def P_bush(pt, x, y, s, f, col, spec, t):
    c = col or (80, 165, 75)
    for dx, dy, r in ((-30, -22, 28), (0, -35, 34), (32, -22, 28)):
        pt.circle((x + dx * s, y + dy * s), r * s, fill=c)


def P_flower(pt, x, y, s, f, col, spec, t):
    top = (x, y - 34 * s)
    pt.line([(x, y), top], (50, 140, 60), 3 * s)
    for k in range(5):
        a = k * 2 * math.pi / 5
        pt.circle((top[0] + math.cos(a) * 7 * s, top[1] + math.sin(a) * 7 * s), 6 * s, fill=col or (240, 90, 130))
    pt.circle(top, 5 * s, fill=(250, 210, 50))


def P_rock(pt, x, y, s, f, col, spec, t):
    pt.poly([(x - 50 * s, y), (x - 40 * s, y - 30 * s), (x - 5 * s, y - 45 * s), (x + 35 * s, y - 35 * s), (x + 52 * s, y)],
            fill=col or (140, 140, 148), outline=INK, width=2.5)


def P_cactus(pt, x, y, s, f, col, spec, t):
    c = col or (70, 150, 80)
    pt.line([(x, y), (x, y - 150 * s)], c, 30 * s)
    pt.line([(x, y - 70 * s), (x - 40 * s, y - 70 * s), (x - 40 * s, y - 115 * s)], c, 20 * s)
    pt.line([(x, y - 95 * s), (x + 36 * s, y - 95 * s), (x + 36 * s, y - 130 * s)], c, 20 * s)


def P_house(pt, x, y, s, f, col, spec, t):
    w, h = 130 * s, 150 * s
    pt.rect(x - w, y - h, x + w, y, fill=col or (240, 214, 170), outline=INK, width=3)
    pt.poly([(x - w - 20 * s, y - h), (x, y - h - 110 * s), (x + w + 20 * s, y - h)], fill=(190, 70, 60), outline=INK, width=3)
    pt.rect(x - 25 * s, y - 95 * s, x + 25 * s, y, fill=(130, 85, 50), outline=INK, width=3)
    pt.circle((x + 14 * s, y - 45 * s), 4 * s, fill=(250, 210, 60))
    for wx in (x - w + 25 * s, x + w - 85 * s):
        pt.rect(wx, y - 125 * s, wx + 60 * s, y - 70 * s, fill=(170, 215, 245), outline=INK, width=3)
        pt.line([(wx + 30 * s, y - 125 * s), (wx + 30 * s, y - 70 * s)], INK, 2.5)


def P_building(pt, x, y, s, f, col, spec, t):
    h = float(spec.get("height", 340)) * s
    w = 90 * s
    pt.rect(x - w, y - h, x + w, y, fill=col or (150, 160, 180), outline=INK, width=3)
    j = 0
    wy = y - h + 20 * s
    while wy < y - 70 * s:
        for i in range(4):
            wx = x - w + 16 * s + i * 42 * s
            lit = rand("bw", x, i, j) < 0.6
            pt.rect(wx, wy, wx + 24 * s, wy + 30 * s, fill=(250, 235, 160) if lit else (90, 105, 130))
        wy += 46 * s
        j += 1
    pt.rect(x - 22 * s, y - 60 * s, x + 22 * s, y, fill=(80, 90, 110), outline=INK, width=2)


def P_lamp(pt, x, y, s, f, col, spec, t):
    pt.line([(x, y), (x, y - 230 * s), (x + f * 30 * s, y - 240 * s)], (60, 64, 70), 7 * s)
    pt.poly([(x + f * 14 * s, y - 238 * s), (x + f * 50 * s, y - 238 * s), (x + f * 40 * s, y - 222 * s), (x + f * 24 * s, y - 222 * s)],
            fill=(60, 64, 70))
    pt.circle((x + f * 32 * s, y - 220 * s), 8 * s, fill=(255, 236, 150))


def P_bench(pt, x, y, s, f, col, spec, t):
    c = col or (150, 100, 55)
    seat = y - SEAT_H * 190 * s
    pt.rect(x - 75 * s, seat - 6 * s, x + 75 * s, seat + 4 * s, fill=c, outline=INK, width=2)
    pt.rect(x - 75 * s, seat - 50 * s, x + 75 * s, seat - 30 * s, fill=c, outline=INK, width=2)
    for lx in (x - 62 * s, x + 62 * s):
        pt.line([(lx, seat), (lx, y)], (60, 60, 64), 6 * s)
        pt.line([(lx, seat - 6 * s), (lx, seat - 50 * s)], (60, 60, 64), 5 * s)


def P_chair(pt, x, y, s, f, col, spec, t):
    c = col or (170, 110, 60)
    seat = y - SEAT_H * 190 * s
    back = x - f * 26 * s
    pt.line([(back, y), (back, seat - 75 * s)], c, 7 * s)
    pt.line([(x + f * 26 * s, y), (x + f * 26 * s, seat)], c, 7 * s)
    pt.rect(x - 30 * s, seat - 4 * s, x + 30 * s, seat + 6 * s, fill=c, outline=INK, width=2)


def P_stool(pt, x, y, s, f, col, spec, t):
    c = col or (170, 110, 60)
    seat = y - SEAT_H * 190 * s
    pt.line([(x - 18 * s, y), (x - 12 * s, seat)], c, 6 * s)
    pt.line([(x + 18 * s, y), (x + 12 * s, seat)], c, 6 * s)
    pt.rect(x - 24 * s, seat - 4 * s, x + 24 * s, seat + 5 * s, fill=c, outline=INK, width=2)


def P_sofa(pt, x, y, s, f, col, spec, t):
    c = col or (90, 120, 190)
    seat = y - SEAT_H * 190 * s
    w = 120 * s
    pt.rect(x - w, seat - 70 * s, x + w, seat, fill=mix(c, (0, 0, 0), 0.12), outline=INK, width=2.5, radius=12 * s)
    pt.rect(x - w, seat - 8 * s, x + w, y - 8 * s, fill=c, outline=INK, width=2.5, radius=8 * s)
    for ax in (x - w, x + w):
        pt.rect(ax - 16 * s, seat - 30 * s, ax + 16 * s, y - 8 * s, fill=c, outline=INK, width=2.5, radius=8 * s)
    for lx in (x - w + 10 * s, x + w - 10 * s):
        pt.line([(lx, y - 8 * s), (lx, y)], INK, 5 * s)


def P_table(pt, x, y, s, f, col, spec, t):
    c = col or (160, 105, 60)
    top = y - 80 * s
    w = float(spec.get("width", 80)) * s
    pt.rect(x - w, top - 8 * s, x + w, top, fill=c, outline=INK, width=2.5)
    for lx in (x - w + 10 * s, x + w - 10 * s):
        pt.line([(lx, top), (lx, y)], mix(c, (0, 0, 0), 0.3), 7 * s)


def P_desk(pt, x, y, s, f, col, spec, t):
    P_table(pt, x, y, s, f, col, spec, t)
    top = y - 88 * s
    pt.rect(x - 40 * s, top - 62 * s, x + 40 * s, top - 12 * s, fill=(40, 44, 52), outline=INK, width=2.5, radius=4 * s)
    glow = 0.5 + 0.5 * math.sin(t * 3)
    pt.rect(x - 34 * s, top - 56 * s, x + 34 * s, top - 18 * s, fill=mix((90, 170, 240), (140, 210, 255), glow))
    pt.line([(x, top - 12 * s), (x, top)], (40, 44, 52), 6 * s)
    pt.rect(x - 30 * s, top - 3 * s, x + 30 * s, top, fill=(70, 70, 76))


def P_bed(pt, x, y, s, f, col, spec, t):
    c = col or (120, 150, 220)
    pt.rect(x - 110 * s, y - 45 * s, x + 110 * s, y - 15 * s, fill=c, outline=INK, width=2.5, radius=6 * s)
    pt.rect(x - 120 * s, y - 85 * s, x - 108 * s, y, fill=(140, 95, 55), outline=INK, width=2)
    pt.rect(x + 108 * s, y - 60 * s, x + 120 * s, y, fill=(140, 95, 55), outline=INK, width=2)
    pt.ellipse((x - 85 * s, y - 52 * s), 24 * s, 11 * s, fill=(250, 250, 250), outline=INK, width=2)


def P_tv(pt, x, y, s, f, col, spec, t):
    pt.rect(x - 60 * s, y - 50 * s, x + 60 * s, y, fill=(120, 85, 55), outline=INK, width=2)
    pt.rect(x - 75 * s, y - 150 * s, x + 75 * s, y - 60 * s, fill=(30, 30, 36), outline=INK, width=3, radius=6 * s)
    k = (math.sin(t * 2.3) + 1) / 2
    pt.rect(x - 67 * s, y - 142 * s, x + 67 * s, y - 68 * s, fill=mix((70, 120, 200), (200, 120, 200), k))
    pt.line([(x, y - 60 * s), (x, y - 50 * s)], INK, 5 * s)


def P_door(pt, x, y, s, f, col, spec, t):
    pt.rect(x - 42 * s, y - 185 * s, x + 42 * s, y, fill=col or (150, 100, 60), outline=INK, width=3)
    pt.circle((x + f * 28 * s, y - 90 * s), 5 * s, fill=(240, 200, 60))


def P_window(pt, x, y, s, f, col, spec, t):
    top = y - 300 * s
    pt.rect(x - 70 * s, top, x + 70 * s, top + 120 * s, fill=col or (170, 215, 245), outline=(240, 240, 240), width=7)
    pt.line([(x, top), (x, top + 120 * s)], (240, 240, 240), 5)
    pt.line([(x - 70 * s, top + 60 * s), (x + 70 * s, top + 60 * s)], (240, 240, 240), 5)


def P_picture(pt, x, y, s, f, col, spec, t):
    top = y - 280 * s
    pt.rect(x - 50 * s, top, x + 50 * s, top + 70 * s, fill=(200, 230, 250), outline=(120, 80, 40), width=6)
    pt.poly([(x - 46 * s, top + 66 * s), (x - 10 * s, top + 25 * s), (x + 15 * s, top + 50 * s), (x + 30 * s, top + 35 * s),
             (x + 46 * s, top + 66 * s)], fill=(90, 160, 90))
    pt.circle((x + 28 * s, top + 18 * s), 7 * s, fill=(250, 210, 60))


def P_plant(pt, x, y, s, f, col, spec, t):
    pt.poly([(x - 20 * s, y - 40 * s), (x + 20 * s, y - 40 * s), (x + 14 * s, y), (x - 14 * s, y)], fill=(190, 100, 60), outline=INK, width=2)
    for a in (-60, -30, 0, 30, 60):
        r = math.radians(a - 90)
        tip = (x + math.cos(r) * 55 * s, y - 40 * s + math.sin(r) * 55 * s)
        pt.line([(x, y - 40 * s), tip], col or (60, 150, 70), 9 * s)


def P_sign(pt, x, y, s, f, col, spec, t):
    text = str(spec.get("text", "SIGN"))
    pt.line([(x, y), (x, y - 120 * s)], (120, 85, 50), 8 * s)
    tw, th = pt.text_size(text, 22 * s, "comic")
    w = max(60 * s, tw / 2 + 16 * s)
    pt.rect(x - w, y - 175 * s, x + w, y - 115 * s, fill=col or (250, 245, 225), outline=(90, 60, 30), width=3)
    pt.text(x, y - 145 * s, text, 22 * s, INK)


def P_car(pt, x, y, s, f, col, spec, t):
    c = col or (220, 60, 60)
    pt.rect(x - 120 * s, y - 70 * s, x + 120 * s, y - 25 * s, fill=c, outline=INK, width=3, radius=16 * s)
    pt.poly([(x - 70 * s, y - 70 * s), (x - 45 * s, y - 115 * s), (x + 45 * s, y - 115 * s), (x + 75 * s, y - 70 * s)], fill=c, outline=INK, width=3)
    pt.poly([(x - 58 * s, y - 72 * s), (x - 40 * s, y - 106 * s), (x - 4 * s, y - 106 * s), (x - 4 * s, y - 72 * s)], fill=(180, 220, 245))
    pt.poly([(x + 4 * s, y - 72 * s), (x + 4 * s, y - 106 * s), (x + 40 * s, y - 106 * s), (x + 62 * s, y - 72 * s)], fill=(180, 220, 245))
    for wx in (x - 70 * s, x + 70 * s):
        pt.circle((wx, y - 22 * s), 22 * s, fill=(30, 30, 34))
        pt.circle((wx, y - 22 * s), 9 * s, fill=(180, 180, 190))


def P_fence(pt, x, y, s, f, col, spec, t):
    w = float(spec.get("width", 300)) * s
    c = col or (235, 225, 205)
    px = x - w / 2
    while px <= x + w / 2:
        pt.poly([(px - 8 * s, y), (px - 8 * s, y - 70 * s), (px, y - 80 * s), (px + 8 * s, y - 70 * s), (px + 8 * s, y)], fill=c, outline=INK, width=1.5)
        px += 30 * s
    for yy in (y - 25 * s, y - 55 * s):
        pt.rect(x - w / 2, yy - 4 * s, x + w / 2, yy + 4 * s, fill=c, outline=INK, width=1.5)


def P_mailbox(pt, x, y, s, f, col, spec, t):
    pt.line([(x, y), (x, y - 75 * s)], (110, 80, 50), 7 * s)
    pt.rect(x - 24 * s, y - 105 * s, x + 24 * s, y - 75 * s, fill=col or (60, 90, 200), outline=INK, width=2, radius=10 * s)
    pt.line([(x + 22 * s, y - 100 * s), (x + 22 * s, y - 122 * s), (x + 36 * s, y - 116 * s)], (220, 40, 40), 4 * s)


def P_box(pt, x, y, s, f, col, spec, t):
    c = col or (200, 150, 90)
    pt.rect(x - 35 * s, y - 60 * s, x + 35 * s, y, fill=c, outline=INK, width=2.5)
    pt.line([(x - 35 * s, y - 45 * s), (x + 35 * s, y - 45 * s)], mix(c, (0, 0, 0), 0.25), 3 * s)


def P_trash(pt, x, y, s, f, col, spec, t):
    pt.poly([(x - 24 * s, y - 70 * s), (x + 24 * s, y - 70 * s), (x + 19 * s, y), (x - 19 * s, y)], fill=col or (120, 130, 135), outline=INK, width=2)
    pt.rect(x - 28 * s, y - 78 * s, x + 28 * s, y - 70 * s, fill=(90, 100, 104), outline=INK, width=2)


def P_campfire(pt, x, y, s, f, col, spec, t):
    pt.line([(x - 30 * s, y - 4 * s), (x + 30 * s, y - 12 * s)], (110, 70, 40), 9 * s)
    pt.line([(x - 30 * s, y - 12 * s), (x + 30 * s, y - 4 * s)], (110, 70, 40), 9 * s)
    for i, (c, w, h) in enumerate((((255, 120, 30), 24, 70), ((255, 190, 50), 15, 48), ((255, 240, 150), 7, 26))):
        fl = math.sin(t * 11 + i) * 6 * s
        pt.poly([(x - w * s, y - 8 * s), (x + w * s, y - 8 * s), (x + fl, y - (8 + h) * s)], fill=c)


def P_tent(pt, x, y, s, f, col, spec, t):
    c = col or (230, 130, 50)
    pt.poly([(x - 110 * s, y), (x, y - 140 * s), (x + 110 * s, y)], fill=c, outline=INK, width=3)
    pt.poly([(x - 30 * s, y), (x, y - 140 * s), (x + 30 * s, y)], fill=mix(c, (0, 0, 0), 0.35))


def P_cake(pt, x, y, s, f, col, spec, t):
    pt.rect(x - 30 * s, y - 34 * s, x + 30 * s, y, fill=col or (245, 200, 220), outline=INK, width=2, radius=4 * s)
    pt.line([(x - 30 * s, y - 20 * s), (x + 30 * s, y - 20 * s)], (230, 90, 140), 4 * s)
    for cx in (x - 14 * s, x, x + 14 * s):
        pt.line([(cx, y - 34 * s), (cx, y - 50 * s)], (90, 160, 240), 3 * s)
        pt.ellipse((cx, y - 56 * s + math.sin(t * 12 + cx) * s), 3 * s, 5 * s, fill=(255, 190, 40))


def P_cloud(pt, x, y, s, f, col, spec, t):
    _cloud(pt, x, y - 300 * s, s, col or (255, 255, 255))


def P_podium(pt, x, y, s, f, col, spec, t):
    pt.poly([(x - 45 * s, y), (x - 35 * s, y - 110 * s), (x + 35 * s, y - 110 * s), (x + 45 * s, y)], fill=col or (120, 80, 50), outline=INK, width=3)
    pt.line([(x + 10 * s, y - 110 * s), (x + 25 * s, y - 140 * s)], (50, 50, 50), 3 * s)
    pt.circle((x + 26 * s, y - 143 * s), 5 * s, fill=(50, 50, 50))


PROPS = {
    "tree": P_tree, "pine": P_pine, "palm": P_palm, "bush": P_bush, "flower": P_flower, "rock": P_rock,
    "cactus": P_cactus, "house": P_house, "building": P_building, "lamp": P_lamp, "bench": P_bench,
    "chair": P_chair, "stool": P_stool, "sofa": P_sofa, "table": P_table, "desk": P_desk, "bed": P_bed,
    "tv": P_tv, "door": P_door, "window": P_window, "picture": P_picture, "plant": P_plant, "sign": P_sign,
    "car": P_car, "fence": P_fence, "mailbox": P_mailbox, "box": P_box, "trash": P_trash,
    "campfire": P_campfire, "tent": P_tent, "cake": P_cake, "cloud": P_cloud, "podium": P_podium,
}

# ---------------------------------------------------------------------------
# Effects (anchored on a character's head, world space)
# ---------------------------------------------------------------------------

FX_DUR = {"pow": 0.7, "bam": 0.7, "hearts": 1.6, "question": 1.5, "exclaim": 1.0, "sweat": 1.4, "zzz": 2.5,
          "sparkle": 1.2, "anger": 1.4, "dizzy": 2.0, "notes": 2.0, "text": 1.5, "lightbulb": 1.5, "dust": 0.7,
          "speed": 0.8, "tears": 2.0}


def _star_poly(c, r1, r2, n=10, rot=0.0):
    pts = []
    for i in range(n * 2):
        a = rot + math.pi * i / n
        r = r1 if i % 2 == 0 else r2
        pts.append((c[0] + math.cos(a) * r, c[1] + math.sin(a) * r))
    return pts


def draw_effect(pt, kind, u, el, head, H, f, text=None, color=None):
    """u: 0..1 progress, el: seconds elapsed."""
    hx, hy = head
    k = H / 190.0
    R = 0.078 * H
    fade = 1 - smooth((u - 0.8) / 0.2)
    if kind in ("pow", "bam"):
        c = (hx + f * 60 * k, hy + 40 * k)
        sc = ease_out_back(min(1, u / 0.35)) * fade
        if sc <= 0.01:
            return
        pt.poly(_star_poly(c, 60 * k * sc, 34 * k * sc, 11, 0.3), fill=color or (255, 220, 40), outline=(220, 40, 30), width=4 * k)
        pt.text(c[0], c[1], text or ("POW!" if kind == "pow" else "BAM!"), 26 * k * sc, (220, 40, 30), "impact",
                stroke=2 * k * sc, stroke_fill=(255, 255, 255))
    elif kind == "hearts":
        for i in range(3):
            v = clamp(u * 1.3 - i * 0.15)
            if 0 < v < 1:
                c = (hx + f * (10 + i * 22) * k + math.sin(el * 4 + i) * 8 * k, hy - R - (20 + v * 90) * k)
                _heart(pt, c, (9 + 5 * (1 - v)) * k, color or (235, 50, 90))
    elif kind == "question":
        bob = math.sin(el * 5) * 5 * k
        sc = ease_out_back(min(1, u / 0.25)) * fade
        if sc > 0.01:
            pt.text(hx + f * 10 * k, hy - R - 45 * k + bob, text or "?", 52 * k * sc, color or (40, 90, 220), "impact",
                    stroke=3 * k, stroke_fill=(255, 255, 255))
    elif kind == "exclaim":
        sc = ease_out_back(min(1, u / 0.2)) * fade
        if sc > 0.01:
            pt.text(hx + f * 10 * k, hy - R - 45 * k, text or "!", 58 * k * sc, color or (230, 40, 40), "impact",
                    stroke=3 * k, stroke_fill=(255, 255, 255))
    elif kind == "lightbulb":
        sc = ease_out_back(min(1, u / 0.25)) * fade
        if sc > 0.01:
            c = (hx, hy - R - 50 * k)
            for i in range(8):
                a = i * math.pi / 4 + el
                pt.line([(c[0] + math.cos(a) * 26 * k * sc, c[1] + math.sin(a) * 26 * k * sc),
                         (c[0] + math.cos(a) * 36 * k * sc, c[1] + math.sin(a) * 36 * k * sc)], (255, 200, 40), 3 * k)
            pt.circle(c, 18 * k * sc, fill=(255, 235, 90), outline=INK, width=2 * k)
            pt.rect(c[0] - 8 * k * sc, c[1] + 15 * k * sc, c[0] + 8 * k * sc, c[1] + 26 * k * sc, fill=(150, 150, 150))
    elif kind == "sweat":
        c = (hx - f * (R + 6 * k), hy - R * 0.3 + u * 25 * k)
        pt.poly([(c[0], c[1] - 14 * k), (c[0] + 7 * k, c[1]), (c[0], c[1] + 6 * k), (c[0] - 7 * k, c[1])], fill=(110, 190, 255))
    elif kind == "zzz":
        for i in range(3):
            v = (el * 0.6 + i / 3.0) % 1.0
            pt.text(hx + f * (15 + v * 50) * k, hy - R - v * 80 * k, "Z", (14 + 14 * v) * k, color or (70, 90, 160), "impact")
    elif kind == "sparkle":
        for i in range(5):
            a = i * 2 * math.pi / 5 + el
            r = (R + 25 * k) * (0.8 + 0.4 * u)
            c = (hx + math.cos(a) * r, hy + math.sin(a) * r)
            sz = 9 * k * abs(math.sin(el * 6 + i)) * fade
            if sz > 0.5:
                pt.poly(_star_poly(c, sz, sz * 0.35, 4), fill=color or (255, 215, 40))
    elif kind == "anger":
        c = (hx + f * R * 0.9, hy - R * 0.9)
        sc = (0.8 + 0.2 * math.sin(el * 14)) * fade * 8 * k
        for a in (45, 135, 225, 315):
            r = math.radians(a)
            pt.line([(c[0] + math.cos(r) * sc * 0.4, c[1] + math.sin(r) * sc * 0.4),
                     (c[0] + math.cos(r) * sc * 1.4, c[1] + math.sin(r) * sc * 1.4)], (230, 30, 30), 3 * k)
    elif kind == "dizzy":
        for i in range(3):
            a = el * 5 + i * 2 * math.pi / 3
            c = (hx + math.cos(a) * R * 1.4, hy - R * 1.1 + math.sin(a) * R * 0.35)
            pt.poly(_star_poly(c, 8 * k, 3.5 * k, 5, a), fill=(255, 215, 40))
    elif kind == "notes":
        for i in range(3):
            v = (el * 0.5 + i / 3.0) % 1.0
            c = (hx + f * (20 + 30 * v) * k + math.sin(el * 3 + i) * 10 * k, hy - R - v * 90 * k)
            pt.ellipse(c, 6 * k, 4.5 * k, fill=color or (60, 60, 70))
            pt.line([(c[0] + 5 * k, c[1]), (c[0] + 5 * k, c[1] - 20 * k), (c[0] + 13 * k, c[1] - 15 * k)], color or (60, 60, 70), 2 * k)
    elif kind == "dust":
        for i in range(5):
            a = math.pi + i * math.pi / 4
            r = (10 + 50 * ease_out(u)) * k
            c = (hx + math.cos(a) * r * 1.6, hy + math.sin(a) * r * 0.3)
            pt.circle(c, (12 - 9 * u) * k, fill=mix((200, 190, 170), (255, 255, 255), u))
    elif kind == "speed":
        for i in range(4):
            yy = hy + (i * 40 - 10) * k
            x0 = hx - f * (40 + 60 * u) * k
            pt.line([(x0, yy), (x0 - f * 70 * k, yy)], (120, 120, 130), 3 * k)
    elif kind == "tears":
        for side in (-1, 1):
            for j in range(3):
                v = (el * 1.5 + j / 3.0) % 1.0
                pt.ellipse((hx + side * R * (0.6 + v * 0.8) + f * R * 0.3, hy - R * 0.1 + v * v * R * 2.5), 3 * k, 5 * k, fill=(80, 160, 255))
    elif kind == "text":
        sc = ease_out_back(min(1, u / 0.25)) * fade
        if sc > 0.01:
            pt.text(hx, hy - R - 50 * k - u * 30 * k, text or "!", 30 * k * sc, color or (240, 80, 40), "impact",
                    stroke=2 * k, stroke_fill=(255, 255, 255))


# ---------------------------------------------------------------------------
# Screen-space UI: speech bubbles, captions, title cards
# ---------------------------------------------------------------------------

def wrap(pt, text, size, face, max_w):
    lines = []
    for para in str(text).split("\n"):
        words = para.split()
        cur = ""
        for w in words:
            trial = (cur + " " + w).strip()
            if pt.text_size(trial, size, face)[0] <= max_w or not cur:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def layout_bubble(pt, text, style):
    size = 30 if style == "shout" else 24
    face = "impact" if style == "shout" else "comic"
    lines = wrap(pt, text, size, face, 330)
    lh = size * 1.22
    w = max(pt.text_size(l, size, face)[0] for l in lines) if lines else 40
    return dict(lines=lines, size=size, face=face, lh=lh, w=w + 34, h=lh * len(lines) + 24)


def draw_bubble(pt, lay, box, anchor, style, reveal, pop):
    x0, y0, x1, y1 = box
    cx = (x0 + x1) / 2
    ax, ay = anchor
    s = 0.6 + 0.4 * ease_out_back(pop)
    # scale the bubble around its tail during the pop-in
    def S(p):
        return (ax + (p[0] - ax) * s, ay + (p[1] - ay) * s)

    white, ink = (255, 255, 255), (25, 25, 28)
    if style == "think":
        for i, r in enumerate((5, 8, 11)):
            t = (i + 1) / 4.0
            pt.circle(S((lerp(ax, cx, t), lerp(ay, y1, t))), r * s, fill=white, outline=ink, width=2.5)
        a, b = S((x0, y0)), S((x1, y1))
        pt.rect(a[0], a[1], b[0], b[1], fill=white, outline=ink, width=3, radius=min(b[1] - a[1], b[0] - a[0]) / 2.2)
    elif style == "shout":
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        rx, ry = (x1 - x0) / 2 + 22, (y1 - y0) / 2 + 18
        pts = []
        n = 26
        for i in range(n):
            a = 2 * math.pi * i / n
            r = 1.0 if i % 2 == 0 else 0.82
            pts.append(S((mx + math.cos(a) * rx * r, my + math.sin(a) * ry * r)))
        tail = [S((cx - 14, y1 + 6)), S((ax, ay)), S((cx + 14, y1 + 6))]
        pt.poly(tail, fill=(255, 250, 200), outline=ink, width=3)
        pt.poly(pts, fill=(255, 250, 200), outline=ink, width=3)
    else:
        tx = clamp(ax, x0 + 22, x1 - 22)
        tail = [S((tx - 12, y1 - 3)), S((ax, ay)), S((tx + 12, y1 - 3))]
        a, b = S((x0, y0)), S((x1, y1))
        pt.rect(a[0], a[1], b[0], b[1], fill=white, outline=ink, width=3, radius=16 * s)
        pt.poly(tail, fill=white, outline=ink, width=3)
        pt.line([S((tx - 10, y1 - 1.5)), S((tx + 10, y1 - 1.5))], white, 3, caps=False)
    if pop < 0.6:
        return
    total = sum(len(l) for l in lay["lines"])
    shown = int(round(total * reveal))
    y = y0 + 12 + lay["lh"] / 2
    for line in lay["lines"]:
        part = line[: max(0, shown)]
        shown -= len(line)
        if part:
            lx = cx - lay["w"] / 2 + 17
            pt.text(lx, y, part, lay["size"], ink, lay["face"], anchor="lm")
        y += lay["lh"]


def draw_caption(img, W, H, ss, text, alpha, painter_factory, bottom=None):
    """Subtitle bar, drawn with translucency. W, H are UI units; `bottom` is the bar's lower edge."""
    from PIL import Image as _I
    layer = _I.new("RGBA", img.size, (0, 0, 0, 0))
    pt = painter_factory(layer)
    lines = wrap(pt, text, 26, "bold", W * 0.82)
    lh = 34
    h = lh * len(lines) + 22
    w = max(pt.text_size(l, 26, "bold")[0] for l in lines) + 48
    y0 = (H - 26 if bottom is None else bottom) - h
    pt.rect(W / 2 - w / 2, y0, W / 2 + w / 2, y0 + h, fill=(0, 0, 0, int(165 * alpha)), radius=12)
    y = y0 + 11 + lh / 2
    for l in lines:
        pt.text(W / 2, y, l, 26, (255, 255, 255, int(255 * alpha)), "bold")
        y += lh
    img.paste(layer, (0, 0), layer)


def draw_title(pt, W, H, text, sub, t, dur, color):
    u_in = ease_out(t / 0.6)
    size = 72.0
    w = pt.text_size(text, size, "impact")[0]
    if w > W * 0.9:  # shrink long titles to fit the frame
        size *= W * 0.9 / w
        w = W * 0.9
    y = H * 0.45 + (1 - u_in) * 40
    pt.text(W / 2, y, text, size, color, "impact", stroke=0)
    if sub:
        a = smooth((t - 0.4) / 0.6)
        if a > 0:
            ssize = 30.0
            sw = pt.text_size(sub, ssize, "comic")[0]
            if sw > W * 0.9:
                ssize *= W * 0.9 / sw
            pt.text(W / 2, H * 0.45 + size * 0.97, sub, ssize, color, "comic")
    lw = w * ease_out((t - 0.2) / 0.8)
    if lw > 2:
        pt.line([(W / 2 - lw / 2, y + size * 0.67), (W / 2 + lw / 2, y + size * 0.67)], color, 5)
