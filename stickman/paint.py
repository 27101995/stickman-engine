"""Painter: draws world-space shapes onto a (supersampled) canvas through a camera."""
import os
from functools import lru_cache

from PIL import ImageDraw, ImageFont

FONT_DIRS = [
    os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts"),
    "/usr/share/fonts/truetype/msttcorefonts",
    "/usr/share/fonts/truetype/dejavu",
    "/usr/share/fonts/dejavu",
    "/usr/share/fonts/truetype/liberation",
    "/usr/share/fonts/truetype/liberation2",
    "/Library/Fonts",
    "/System/Library/Fonts/Supplemental",
]
FONT_FILES = {
    "comic": ["comicbd.ttf", "Comic Sans MS Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "comic_regular": ["comic.ttf", "Comic Sans MS.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
    "bold": ["arialbd.ttf", "segoeuib.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "impact": ["impact.ttf", "Impact.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
}


@lru_cache(maxsize=256)
def font(name, size):
    size = max(4, int(round(size)))
    for fname in FONT_FILES.get(name, [name]):
        for d in FONT_DIRS:
            p = os.path.join(d, fname)
            if os.path.exists(p):
                return ImageFont.truetype(p, size)
        if os.path.exists(fname):
            return ImageFont.truetype(fname, size)
    return ImageFont.load_default(size)


class Painter:
    """World -> canvas transform.

    W, H     output frame size (pixels, before supersampling)
    sw, sh   stage size in world units (defaults to W, H); parallax layers pivot on its centre
    zoom     camera zoom relative to `fit` (the stage->frame scale)
    p        parallax factor (0 = fixed to the stage view, 1 = moves fully with the camera)
    """

    def __init__(self, img, W, H, ss, cx=None, cy=None, zoom=1.0, p=1.0, ox=0.0, oy=0.0,
                 fit=1.0, sw=None, sh=None):
        self.img = img
        self.draw = ImageDraw.Draw(img)
        self.W, self.H, self.ss = W, H, ss
        sw = W if sw is None else sw
        sh = H if sh is None else sh
        cx = sw / 2 if cx is None else cx
        cy = sh / 2 if cy is None else cy
        self.cx = sw / 2 + (cx - sw / 2) * p
        self.cy = sh / 2 + (cy - sh / 2) * p
        self.z = fit * (1 + (zoom - 1) * p)
        self.ox, self.oy = ox * p, oy * p

    # --- transforms -------------------------------------------------------
    def P(self, x, y):
        return (
            ((x - self.cx) * self.z + self.W / 2 + self.ox) * self.ss,
            ((y - self.cy) * self.z + self.H / 2 + self.oy) * self.ss,
        )

    def S(self, length):
        return length * self.z * self.ss

    def to_screen(self, x, y):
        """World -> output-pixel (not supersampled) coordinates."""
        px, py = self.P(x, y)
        return px / self.ss, py / self.ss

    def world_x_range(self, margin=0):
        left = self.cx - (self.W / 2 + self.ox) / self.z - margin
        right = self.cx + (self.W / 2 - self.ox) / self.z + margin
        return left, right

    def world_y_range(self, margin=0):
        top = self.cy - (self.H / 2 + self.oy) / self.z - margin
        bottom = self.cy + (self.H / 2 - self.oy) / self.z + margin
        return top, bottom

    # --- primitives (all sizes are world units) ---------------------------
    def line(self, pts, color, width, caps=True):
        sp = [self.P(*p) for p in pts]
        w = max(1, int(round(self.S(width))))
        self.draw.line(sp, fill=color, width=w, joint="curve")
        if caps and w > 2:
            r = w / 2.0
            for x, y in sp:
                self.draw.ellipse((x - r, y - r, x + r, y + r), fill=color)

    def circle(self, c, r, fill=None, outline=None, width=0):
        x, y = self.P(*c)
        rr = self.S(r)
        w = int(round(self.S(width))) if outline is not None else 0
        self.draw.ellipse((x - rr, y - rr, x + rr, y + rr), fill=fill, outline=outline, width=w)

    def ellipse(self, c, rx, ry, fill=None, outline=None, width=0):
        x, y = self.P(*c)
        ax, ay = self.S(rx), self.S(ry)
        w = int(round(self.S(width))) if outline is not None else 0
        self.draw.ellipse((x - ax, y - ay, x + ax, y + ay), fill=fill, outline=outline, width=w)

    def poly(self, pts, fill=None, outline=None, width=0):
        sp = [self.P(*p) for p in pts]
        if len(sp) < 3:
            return
        w = max(1, int(round(self.S(width)))) if outline is not None else 0
        self.draw.polygon(sp, fill=fill, outline=outline, width=w)
        if outline is not None and w > 2:
            r = w / 2.0
            for x, y in sp:
                self.draw.ellipse((x - r, y - r, x + r, y + r), fill=outline)

    def rect(self, x0, y0, x1, y1, fill=None, outline=None, width=0, radius=0):
        a = self.P(x0, y0)
        b = self.P(x1, y1)
        box = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        w = max(1, int(round(self.S(width)))) if outline is not None else 0
        if radius:
            self.draw.rounded_rectangle(box, radius=self.S(radius), fill=fill, outline=outline, width=w)
        else:
            self.draw.rectangle(box, fill=fill, outline=outline, width=w)

    def text(self, x, y, s, size, fill, face="comic", anchor="mm", stroke=0, stroke_fill=None):
        f = font(face, self.S(size))
        self.draw.text(
            self.P(x, y), s, font=f, fill=fill, anchor=anchor,
            stroke_width=int(round(self.S(stroke))), stroke_fill=stroke_fill,
        )

    def text_size(self, s, size, face="comic"):
        """Text bbox size in world units."""
        f = font(face, self.S(size))
        l, t, r, b = self.draw.textbbox((0, 0), s, font=f)
        return (r - l) / (self.z * self.ss), (b - t) / (self.z * self.ss)
