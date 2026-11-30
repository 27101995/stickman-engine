"""Small math / colour helpers shared by the engine."""
import math
import zlib

from PIL import ImageColor


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def lerp(a, b, t):
    return a + (b - a) * t


def linear(t):
    return clamp(t)


def smooth(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ease_in(t):
    t = clamp(t)
    return t * t


def ease_out(t):
    t = clamp(t)
    return 1 - (1 - t) * (1 - t)


def ease_out_back(t, s=1.70158):
    t = clamp(t) - 1
    return 1 + t * t * ((s + 1) * t + s)


EASE = {
    "linear": linear,
    "smooth": smooth,
    "in": ease_in,
    "out": ease_out,
    "back": ease_out_back,
}


def rgb(c, default=(0, 0, 0)):
    """Accept '#rrggbb', '#rgb', CSS names or (r,g,b)."""
    if c is None:
        return default
    if isinstance(c, (tuple, list)):
        return tuple(int(v) for v in c[:3])
    return ImageColor.getrgb(str(c))[:3]


def mix(c1, c2, t):
    return tuple(int(round(lerp(a, b, t))) for a, b in zip(c1, c2))


def rand(*keys):
    """Deterministic pseudo-random float in [0,1) from any keys."""
    h = zlib.crc32("|".join(str(k) for k in keys).encode("utf8"))
    return (h & 0xFFFFFF) / float(0x1000000)


def rot(x, y, deg):
    r = math.radians(deg)
    c, s = math.cos(r), math.sin(r)
    return x * c - y * s, x * s + y * c


def wave(t, speed=1.0, phase=0.0):
    return math.sin(t * speed * 2 * math.pi + phase)
