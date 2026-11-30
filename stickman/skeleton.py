"""Stick-figure skeleton: pose representation, forward kinematics and drawing.

Angle conventions (degrees). "Forward" is the direction the figure faces.
  lean   torso lean from upright, + = forward
  head   head tilt relative to torso, + = nod forward
  ls/rs  back/front upper-arm angle measured from straight DOWN, + = swing forward
         (90 = pointing forward, 180 = straight up)
  le/re  elbow bend, + = forearm rotates further forward
  lh/rh  back/front thigh angle from straight down, + = forward
  lk/rk  knee bend, + = shin folds backward (natural knee)
  dx/dy  body offset in units of figure height (dy + = up, applied after grounding)
  look   eye direction: 0 = profile toward facing, 1 = toward camera, 2 = away
"""
import math

from .util import lerp, mix, rgb, rot

KEYS = ("lean", "head", "ls", "le", "rs", "re", "lh", "lk", "rh", "rk", "dx", "dy", "look")

HEAD_R = 0.096
NECK = 0.028
TORSO = 0.30
UARM = 0.16
FARM = 0.15
THIGH = 0.215
SHIN = 0.215
SEAT_H = SHIN  # hip height above ground when sitting on a chair (fraction of height)


def P(**kw):
    d = dict.fromkeys(KEYS, 0.0)
    d.update(kw)
    return d


def blend(a, b, t):
    return {k: lerp(a.get(k, 0.0), b.get(k, 0.0), t) for k in KEYS}


def over(base, **kw):
    d = dict(base)
    d.update(kw)
    return d


def solve(pose, x, ground, H, f):
    """Forward kinematics -> dict of world points. Lowest body part rests on `ground`."""

    def v(theta, L):
        r = math.radians(theta)
        return (f * math.sin(r) * L, math.cos(r) * L)

    def ad(p, d):
        return (p[0] + d[0], p[1] + d[1])

    lean = pose["lean"]
    hip = (0.0, 0.0)
    neck = ad(hip, v(180 - lean, TORSO * H))
    shoulder = ad(hip, v(180 - lean, TORSO * H * 0.93))
    head_ang = lean + pose["head"]
    head = ad(neck, v(180 - head_ang, (NECK + HEAD_R) * H))
    l_elb = ad(shoulder, v(pose["ls"], UARM * H))
    l_hand = ad(l_elb, v(pose["ls"] + pose["le"], FARM * H))
    r_elb = ad(shoulder, v(pose["rs"], UARM * H))
    r_hand = ad(r_elb, v(pose["rs"] + pose["re"], FARM * H))
    l_knee = ad(hip, v(pose["lh"], THIGH * H))
    l_foot = ad(l_knee, v(pose["lh"] - pose["lk"], SHIN * H))
    r_knee = ad(hip, v(pose["rh"], THIGH * H))
    r_foot = ad(r_knee, v(pose["rh"] - pose["rk"], SHIN * H))

    contact = max(l_foot[1], r_foot[1], l_knee[1], r_knee[1], hip[1], head[1] + HEAD_R * H * 0.35)
    ox = x + pose["dx"] * H * f
    oy = ground - contact - pose["dy"] * H
    pts = dict(
        hip=hip, neck=neck, shoulder=shoulder, head=head,
        l_elbow=l_elb, l_hand=l_hand, r_elbow=r_elb, r_hand=r_hand,
        l_knee=l_knee, l_foot=l_foot, r_knee=r_knee, r_foot=r_foot,
    )
    out = {k: (p[0] + ox, p[1] + oy) for k, p in pts.items()}
    out["head_ang"] = head_ang
    out["r_farm"] = pose["rs"] + pose["re"]
    out["l_farm"] = pose["ls"] + pose["le"]
    return out


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------

class Style:
    def __init__(self, spec):
        spec = spec or {}
        self.color = rgb(spec.get("color", "#1d1d1f"))
        self.head_fill = rgb(spec.get("head_fill", "#ffffff"))
        self.solid_head = bool(spec.get("solid_head", False))
        self.width = float(spec.get("width", 0.036))
        self.height = float(spec.get("height", 190))
        acc = spec.get("accessories", spec.get("accessory", []))
        self.accessories = [acc] if isinstance(acc, str) else list(acc)
        self.acc_color = rgb(spec.get("accessory_color", spec.get("color", "#1d1d1f")))
        self.voice = spec.get("voice")
        self.pitch = float(spec.get("pitch", 1.0))
        self.rate = int(spec.get("rate", 0))
        self.name_tag = spec.get("label")


def head_mapper(pts, H, f):
    hx, hy = pts["head"]
    R = HEAD_R * H
    a = f * pts["head_ang"]

    def hp(u, v):
        x, y = rot(f * u * R, v * R, a)
        return (hx + x, hy + y)

    return hp, R


def draw_figure(pt, pts, style, f, H, face):
    """face: dict(mood, talk (0..1 mouth open), blink(bool), look, t, held)"""
    col = style.color
    back = mix(col, (255, 255, 255), 0.28)
    w = style.width * H
    hp, R = head_mapper(pts, H, f)

    # hair that sits behind the head
    for acc in style.accessories:
        if acc in ("long_hair", "ponytail"):
            _accessory(pt, acc, hp, R, style, pts, f, H, w, behind=True)

    pt.line([pts["shoulder"], pts["l_elbow"], pts["l_hand"]], back, w)
    pt.line([pts["hip"], pts["l_knee"], pts["l_foot"]], back, w)
    pt.line([pts["hip"], pts["neck"]], col, w)
    pt.line([pts["hip"], pts["r_knee"], pts["r_foot"]], col, w)

    if "tie" in style.accessories:
        _tie(pt, pts, style, w)
    if "cape" in style.accessories:
        _cape(pt, pts, style, f, H, face.get("t", 0))

    # head
    head_fill = col if style.solid_head else style.head_fill
    pt.circle(pts["head"], R, fill=head_fill, outline=col, width=w * 0.5)
    _face(pt, hp, R, style, face, w)
    for acc in style.accessories:
        if acc not in ("long_hair", "ponytail", "tie", "cape"):
            _accessory(pt, acc, hp, R, style, pts, f, H, w)

    held = face.get("held")
    if held:
        draw_held(pt, held, pts, f, H, w, face.get("t", 0))
    pt.line([pts["shoulder"], pts["r_elbow"], pts["r_hand"]], col, w)


def _curve(hp, c, w, v, k, n=9):
    out = []
    for i in range(n):
        x = -w + 2 * w * i / (n - 1)
        out.append(hp(c + x, v + k * (1 - (x / w) ** 2)))
    return out


def _face(pt, hp, R, style, face, w):
    mood = face.get("mood", "neutral") or "neutral"
    ink = (255, 255, 255) if style.solid_head else style.color
    look = face.get("look", 0.0)
    c = 0.38 - 0.38 * look  # horizontal centre of the face in head units
    eye_v = -0.12
    eyes = [c - 0.22, c + 0.22]
    lw = w * 0.45

    # eyes
    blink = face.get("blink", False)
    big = mood in ("surprised", "scared")
    er = 0.15 if big else 0.11
    for ex in eyes:
        if blink or mood in ("laugh",):
            if mood == "laugh":
                pt.line(_curve(hp, ex, 0.12, eye_v + 0.04, -0.1, 5), ink, lw)
            else:
                pt.line([hp(ex - 0.12, eye_v), hp(ex + 0.12, eye_v)], ink, lw)
        elif mood == "love":
            _heart(pt, hp(ex, eye_v), R * 0.2, (230, 40, 70))
        elif mood == "dizzy":
            a, b = hp(ex - 0.1, eye_v - 0.1), hp(ex + 0.1, eye_v + 0.1)
            pt.line([a, b], ink, lw * 0.8)
            a, b = hp(ex - 0.1, eye_v + 0.1), hp(ex + 0.1, eye_v - 0.1)
            pt.line([a, b], ink, lw * 0.8)
        else:
            pt.circle(hp(ex, eye_v), R * er, fill=ink)

    # brows
    if mood == "angry":
        pt.line([hp(eyes[0] - 0.14, eye_v - 0.32), hp(eyes[0] + 0.12, eye_v - 0.2)], ink, lw)
        pt.line([hp(eyes[1] - 0.12, eye_v - 0.2), hp(eyes[1] + 0.14, eye_v - 0.32)], ink, lw)
    elif mood in ("sad", "cry", "scared", "worried"):
        pt.line([hp(eyes[0] - 0.14, eye_v - 0.22), hp(eyes[0] + 0.12, eye_v - 0.32)], ink, lw)
        pt.line([hp(eyes[1] - 0.12, eye_v - 0.32), hp(eyes[1] + 0.14, eye_v - 0.22)], ink, lw)
    elif mood == "surprised":
        for ex in eyes:
            pt.line(_curve(hp, ex, 0.13, eye_v - 0.36, -0.06, 5), ink, lw)

    # mouth
    mv = 0.42
    talk = face.get("talk", 0.0)
    if talk > 0.02:
        base = 0.1 if mood in ("happy", "laugh", "love") else 0.06
        pt.ellipse(hp(c, mv + 0.02), R * 0.17, R * (base + 0.2 * talk), fill=ink)
    elif mood in ("happy", "love"):
        pt.line(_curve(hp, c, 0.26, mv - 0.06, 0.16), ink, lw)
    elif mood == "laugh":
        poly = _curve(hp, c, 0.28, mv - 0.08, 0.0, 2) + list(reversed(_curve(hp, c, 0.28, mv - 0.08, 0.28)))
        pt.poly(poly, fill=ink)
    elif mood in ("sad", "cry"):
        pt.line(_curve(hp, c, 0.22, mv + 0.1, -0.12), ink, lw)
    elif mood == "angry":
        pt.line(_curve(hp, c, 0.22, mv + 0.05, -0.06), ink, lw)
    elif mood in ("surprised", "scared"):
        pt.ellipse(hp(c, mv + 0.04), R * 0.11, R * 0.15, fill=ink)
    elif mood == "worried":
        pts = [hp(c - 0.24 + 0.08 * i, mv + 0.04 * (1 if i % 2 else -1)) for i in range(7)]
        pt.line(pts, ink, lw * 0.8)
    elif mood == "dizzy":
        pt.line([hp(c - 0.18, mv), hp(c - 0.06, mv + 0.06), hp(c + 0.06, mv - 0.02), hp(c + 0.18, mv + 0.05)], ink, lw)
    else:
        pt.line(_curve(hp, c, 0.18, mv, 0.04), ink, lw)

    if mood == "cry":
        tt = face.get("t", 0.0)
        for i, ex in enumerate(eyes):
            for k in range(2):
                ph = (tt * 1.6 + k * 0.5 + i * 0.25) % 1.0
                pt.ellipse(hp(ex, eye_v + 0.2 + ph * 0.9), R * 0.07, R * 0.11, fill=(60, 150, 255))
    if mood == "blush" or mood == "love":
        for ex in eyes:
            pt.ellipse(hp(ex, eye_v + 0.3), R * 0.13, R * 0.07, fill=(255, 150, 160))


def _heart(pt, c, s, color):
    pts = []
    for i in range(24):
        a = 2 * math.pi * i / 24
        x = 16 * math.sin(a) ** 3
        y = -(13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a))
        pts.append((c[0] + x * s / 16, c[1] + y * s / 16))
    pt.poly(pts, fill=color)


def _tie(pt, pts, style, w):
    n, h = pts["neck"], pts["hip"]
    dx, dy = h[0] - n[0], h[1] - n[1]
    L = math.hypot(dx, dy) or 1
    ux, uy = dx / L, dy / L
    px, py = -uy, ux
    s = L * 0.07
    top = (n[0] + ux * L * 0.08, n[1] + uy * L * 0.08)
    tip = (n[0] + ux * L * 0.55, n[1] + uy * L * 0.55)
    poly = [
        (top[0] - px * s * 0.6, top[1] - py * s * 0.6), (top[0] + px * s * 0.6, top[1] + py * s * 0.6),
        (tip[0] + px * s * 1.2 - ux * s * 2, tip[1] + py * s * 1.2 - uy * s * 2), tip,
        (tip[0] - px * s * 1.2 - ux * s * 2, tip[1] - py * s * 1.2 - uy * s * 2),
    ]
    pt.poly(poly, fill=(200, 30, 40))


def _cape(pt, pts, style, f, H, t):
    n, h = pts["neck"], pts["hip"]
    flap = math.sin(t * 6) * 0.03 * H
    poly = [n, (n[0] - f * 0.03 * H, n[1]),
            (h[0] - f * (0.16 * H + flap), h[1] + 0.12 * H), (h[0] - f * 0.02 * H, h[1] + 0.08 * H)]
    pt.poly(poly, fill=(205, 30, 45))


def _accessory(pt, acc, hp, R, style, pts, f, H, w, behind=False):
    col = style.acc_color
    if acc == "tophat":
        pt.poly([hp(-0.7, -0.8), hp(0.7, -0.8), hp(0.62, -1.9), hp(-0.62, -1.9)], fill=col)
        pt.line([hp(-1.15, -0.82), hp(1.15, -0.82)], col, w * 0.9)
        pt.line([hp(-0.66, -1.0), hp(0.66, -1.0)], (200, 40, 50), w * 0.6)
    elif acc == "cap":
        a0, a1 = math.pi + 0.5, 2 * math.pi - 0.35
        arc = [hp(math.cos(a) * 1.08, math.sin(a) * 1.08 - 0.06) for a in [a0 + i * (a1 - a0) / 12 for i in range(13)]]
        pt.poly(arc, fill=col)
        pt.poly([hp(0.55, -0.62), hp(1.6, -0.55), hp(1.55, -0.42), hp(0.6, -0.48)], fill=col)
    elif acc == "crown":
        y0, y1 = -0.85, -1.6
        pt.poly([hp(-0.7, y0), hp(0.7, y0), hp(0.8, y1), hp(0.4, -1.15), hp(0.0, y1),
                 hp(-0.4, -1.15), hp(-0.8, y1)], fill=(245, 195, 40), outline=(170, 120, 10), width=w * 0.3)
    elif acc == "bow":
        c = (-0.35, -0.95)
        pt.poly([hp(*c), hp(c[0] - 0.55, c[1] - 0.35), hp(c[0] - 0.55, c[1] + 0.3)], fill=(235, 60, 120))
        pt.poly([hp(*c), hp(c[0] + 0.5, c[1] - 0.4), hp(c[0] + 0.5, c[1] + 0.25)], fill=(235, 60, 120))
        pt.circle(hp(*c), R * 0.15, fill=(200, 30, 90))
    elif acc == "spiky_hair":
        for i in range(6):
            a = math.pi * (1.05 + i * 0.16)
            b = hp(math.cos(a) * 0.95, math.sin(a) * 0.95)
            tip = hp(math.cos(a + 0.12) * 1.45, math.sin(a + 0.12) * 1.45)
            pt.line([b, tip], col, w * 0.7)
    elif acc == "long_hair" and behind:
        pt.poly([hp(-1.05, -0.2), hp(-0.6, -1.0), hp(0.4, -1.05), hp(0.9, -0.5),
                 hp(0.3, -0.75), hp(-0.25, -0.3), hp(-0.55, 1.6), hp(-1.25, 1.5)], fill=col)
    elif acc == "ponytail" and behind:
        pt.poly([hp(-0.6, -0.95), hp(0.5, -1.02), hp(0.95, -0.55), hp(-0.2, -0.6), hp(-0.9, -0.2)], fill=col)
        tail = [hp(-0.95, -0.45), hp(-1.6, -0.2), hp(-1.75, 0.5), hp(-1.4, 0.95)]
        pt.line(tail, col, w * 1.6)
    elif acc == "glasses":
        for ex in (0.16, 0.6):
            pt.circle(hp(ex, -0.12), R * 0.24, outline=style.color, width=w * 0.35)
        pt.line([hp(0.4, -0.14), hp(0.36, -0.14)], style.color, w * 0.35)
    elif acc == "sunglasses":
        for ex in (0.16, 0.6):
            pt.ellipse(hp(ex, -0.1), R * 0.24, R * 0.17, fill=(20, 20, 25))
        pt.line([hp(-0.5, -0.18), hp(0.8, -0.18)], (20, 20, 25), w * 0.4)
    elif acc == "beard":
        pt.poly([hp(-0.55, 0.25), hp(0.2, 0.6), hp(0.95, 0.15), hp(0.8, 0.75), hp(0.3, 1.25), hp(-0.3, 0.85)], fill=col)
    elif acc == "mustache":
        pt.poly([hp(0.12, 0.28), hp(0.45, 0.22), hp(0.82, 0.3), hp(0.6, 0.38), hp(0.45, 0.32), hp(0.25, 0.4)], fill=col)
    elif acc == "headband":
        pt.line([hp(-0.98, -0.42), hp(0.98, -0.42)], (220, 40, 40), w * 0.8)
        pt.line([hp(-0.98, -0.42), hp(-1.6, -0.1)], (220, 40, 40), w * 0.6)


# ---------------------------------------------------------------------------
# Held items (front hand)
# ---------------------------------------------------------------------------

def draw_held(pt, held, pts, f, H, w, t):
    name, _, arg = str(held).partition(":")
    hx, hy = pts["r_hand"]
    th = math.radians(pts["r_farm"])
    d = (f * math.sin(th), math.cos(th))
    perp = (-d[1], d[0])
    color = None
    if arg.startswith("#"):
        color = rgb(arg)
    u = H / 190.0

    if name == "sword":
        a = (hx - d[0] * 8 * u, hy - d[1] * 8 * u)
        b = (hx + d[0] * 80 * u, hy + d[1] * 80 * u)
        pt.line([a, b], color or (170, 180, 195), w * 0.9)
        g1 = (hx + perp[0] * 9 * u, hy + perp[1] * 9 * u)
        g2 = (hx - perp[0] * 9 * u, hy - perp[1] * 9 * u)
        pt.line([g1, g2], (110, 80, 40), w * 0.8)
    elif name == "phone":
        pt.rect(hx - 5 * u, hy - 11 * u, hx + 5 * u, hy + 5 * u, fill=(30, 30, 35), radius=2 * u)
        pt.rect(hx - 3.5 * u, hy - 9 * u, hx + 3.5 * u, hy + 2 * u, fill=(120, 200, 255))
    elif name == "cup":
        pt.poly([(hx - 7 * u, hy - 14 * u), (hx + 7 * u, hy - 14 * u), (hx + 5 * u, hy + 3 * u), (hx - 5 * u, hy + 3 * u)],
                fill=color or (240, 240, 240), outline=(60, 60, 60), width=1.5 * u)
        for k in range(2):
            sx = hx - 2 * u + k * 5 * u
            wob = math.sin(t * 4 + k) * 2 * u
            pt.line([(sx, hy - 17 * u), (sx + wob, hy - 23 * u), (sx - wob, hy - 29 * u)], (190, 190, 190), 1.2 * u)
    elif name == "balloon":
        sway = math.sin(t * 1.3) * 10 * u
        top = (hx + sway, hy - 105 * u)
        pt.line([(hx, hy), (hx + sway * 0.4, hy - 50 * u), (top[0], top[1] + 24 * u)], (80, 80, 80), 1.2 * u)
        pt.ellipse(top, 20 * u, 24 * u, fill=color or (235, 50, 60))
        pt.ellipse((top[0] - 7 * u, top[1] - 9 * u), 4 * u, 6 * u, fill=(255, 190, 190))
    elif name == "pizza":
        tip = (hx + d[0] * 30 * u, hy + d[1] * 30 * u)
        a = (hx + perp[0] * 12 * u, hy + perp[1] * 12 * u)
        b = (hx - perp[0] * 12 * u, hy - perp[1] * 12 * u)
        pt.poly([a, b, tip], fill=(255, 200, 70), outline=(200, 120, 40), width=2 * u)
        pt.line([a, b], (190, 110, 40), 5 * u)
        for k in (0.35, 0.6):
            pt.circle((lerp(hx, tip[0], k) + perp[0] * 3 * u, lerp(hy, tip[1], k) + perp[1] * 3 * u), 3 * u, fill=(200, 40, 40))
    elif name == "flower":
        top = (hx, hy - 40 * u)
        pt.line([(hx, hy + 4 * u), top], (40, 150, 60), 2 * u)
        for k in range(6):
            a = k * math.pi / 3
            pt.circle((top[0] + math.cos(a) * 6 * u, top[1] + math.sin(a) * 6 * u), 5 * u, fill=color or (240, 80, 140))
        pt.circle(top, 4 * u, fill=(250, 210, 50))
    elif name == "umbrella":
        top = (hx, hy - 85 * u)
        pt.line([(hx, hy + 6 * u), top], (60, 60, 60), 2.5 * u)
        canopy = [(top[0] + math.cos(a) * 55 * u, top[1] + math.sin(a) * 30 * u)
                  for a in [math.pi + i * math.pi / 14 for i in range(15)]]
        pt.poly(canopy, fill=color or (60, 120, 230))
    elif name == "briefcase":
        pt.rect(hx - 16 * u, hy + 4 * u, hx + 16 * u, hy + 28 * u, fill=color or (110, 70, 40), radius=3 * u)
        pt.line([(hx - 5 * u, hy + 4 * u), (hx - 5 * u, hy), (hx + 5 * u, hy), (hx + 5 * u, hy + 4 * u)], (60, 40, 20), 2 * u)
    elif name == "ball":
        pt.circle((hx + d[0] * 9 * u, hy + d[1] * 9 * u), 10 * u, fill=color or (240, 120, 30), outline=(120, 60, 10), width=1.5 * u)
    elif name == "book":
        pt.rect(hx - 12 * u, hy - 16 * u, hx + 12 * u, hy + 2 * u, fill=color or (50, 90, 180), outline=(30, 40, 80), width=1.5 * u)
    elif name == "sign":
        top = (hx, hy - 70 * u)
        pt.line([(hx, hy + 10 * u), top], (120, 85, 50), 3 * u)
        tw, th_ = pt.text_size(arg or "!", 15 * u, "comic")
        bw = max(40 * u, tw / 2 + 10 * u)
        pt.rect(top[0] - bw, top[1] - 34 * u, top[0] + bw, top[1], fill=(250, 245, 230), outline=(80, 60, 40), width=2 * u)
        pt.text(top[0], top[1] - 17 * u, arg or "!", 15 * u, (30, 30, 30))
    elif name == "gift":
        pt.rect(hx - 13 * u, hy - 22 * u, hx + 13 * u, hy + 2 * u, fill=color or (220, 50, 70))
        pt.line([(hx, hy - 22 * u), (hx, hy + 2 * u)], (250, 210, 60), 3 * u)
        pt.line([(hx - 13 * u, hy - 10 * u), (hx + 13 * u, hy - 10 * u)], (250, 210, 60), 3 * u)
    elif name == "pizza_box":
        pt.rect(hx - 34 * u, hy - 12 * u, hx + 34 * u, hy, fill=color or (236, 220, 190), outline=(120, 90, 50), width=2 * u)
        pt.text(hx, hy - 6 * u, arg if arg and not arg.startswith("#") else "PIZZA", 9 * u, (200, 50, 40), "bold")
    elif name == "torch":
        top = (hx + d[0] * 0 - 0, hy - 30 * u)
        pt.line([(hx, hy + 6 * u), top], (110, 70, 30), 3 * u)
        fl = math.sin(t * 15) * 2 * u
        pt.poly([(top[0] - 7 * u, top[1]), (top[0] + 7 * u, top[1]), (top[0] + fl, top[1] - 22 * u)], fill=(255, 150, 30))
        pt.poly([(top[0] - 3 * u, top[1]), (top[0] + 3 * u, top[1]), (top[0] - fl, top[1] - 12 * u)], fill=(255, 230, 90))
