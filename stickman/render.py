"""Frame renderer and ffmpeg video writer."""
import multiprocessing as mp
import shutil
import subprocess
import sys
import time

from PIL import Image

from .paint import Painter
from .skeleton import HEAD_R, draw_figure, solve
from .timeline import camera_at
from .util import clamp, rgb
from .world import (GROUND_FRAC, Background, draw_bubble, draw_caption, draw_effect, draw_prop, draw_title, wrap,
                    layout_bubble)

TYPE_CPS = 38.0


class Renderer:
    def __init__(self, movie, ss=2):
        self.m = movie
        self.ss = ss
        self._bg = {}

    def _background(self, scene):
        k = id(scene)
        if k not in self._bg:
            self._bg[k] = Background(scene.bg, self.m.SW, self.m.SH, self.m.W, self.m.H)
        return self._bg[k]

    def frame(self, t):
        scene, lt = self.m.scene_at(t)
        if scene.kind == "title":
            img = self._title(scene, lt)
        else:
            img = self._story(scene, lt)
        if self.ss > 1:
            img = img.reduce(self.ss)
        a = 1.0
        if scene.fade_in > 0:
            a = min(a, lt / scene.fade_in)
        if scene.fade_out > 0:
            a = min(a, (scene.duration - lt) / scene.fade_out)
        a = clamp(a)
        if a < 1.0:
            img = Image.blend(Image.new("RGB", img.size, (0, 0, 0)), img, a)
        return img

    # ------------------------------------------------------------------
    def _ui(self, img):
        """Painter in UI units: output pixels / m.ui, origin at the top-left of the frame."""
        W, H, u = self.m.W, self.m.H, self.m.ui
        return Painter(img, W, H, self.ss, cx=W / (2 * u), cy=H / (2 * u), zoom=u)

    def _title(self, scene, lt):
        W, H, ss, u = self.m.W, self.m.H, self.ss, self.m.ui
        tt = scene.title
        img = Image.new("RGB", (W * ss, H * ss), rgb(tt["bg"]))
        draw_title(self._ui(img), W / u, H / u, tt["text"], tt.get("subtitle"), lt, scene.duration, rgb(tt["color"]))
        return img

    def _story(self, scene, lt):
        m = self.m
        W, H, ss = m.W, m.H, self.ss
        gy = m.gy
        bg = self._background(scene)
        img = bg.sky_image(ss).copy()
        cx, cy, z, ox, oy = camera_at(scene, lt, m)

        def mk(p):
            return Painter(img, W, H, ss, cx, cy, z, p, ox, oy, fit=m.fit, sw=m.SW, sh=m.SH)

        bg.draw_layers(mk, lt)
        main = mk(1.0)
        bg.draw_ground(main)
        for prop in scene.props:
            if prop.get("layer") != "front":
                draw_prop(main, prop, gy, lt)

        heads = {}
        order = sorted(scene.tracks.values(), key=lambda tr: 0)
        for tr in order:
            if not tr.visible_at(lt):
                continue
            pose = tr.pose(lt)
            f = tr.facing_at(lt)
            pts = solve(pose, tr.x_at(lt), gy, tr.H, f)
            face = {"mood": tr.mood_at(lt), "talk": tr.talk_at(lt), "blink": tr.blink_at(lt),
                    "look": pose.get("look", 0.0), "t": lt, "held": tr.hold_at(lt)}
            draw_figure(main, pts, tr.style, f, tr.H, face)
            heads[tr.name] = (pts["head"], f, tr.H)

        for prop in scene.props:
            if prop.get("layer") == "front":
                draw_prop(main, prop, gy, lt)

        for s, d, who, kind, text, color, ex, ey in scene.effects:
            if s <= lt < s + d:
                if who:
                    if who not in heads:
                        continue
                    pos, f, hh = heads[who]
                else:
                    pos, f, hh = (ex, ey), 1, 190.0
                draw_effect(main, kind, (lt - s) / d, lt - s, pos, hh, f, text, rgb(color) if color else None)

        self._bubbles(img, scene, lt, main, heads)

        for s, e, text in scene.captions:
            if s <= lt < e:
                a = clamp(min((lt - s) / 0.25, (e - lt) / 0.25))
                u = m.ui
                draw_caption(img, W / u, H / u, ss, text, a, self._ui,
                             bottom=(H / u) * 0.8 if m.portrait else None)
        if scene.header:
            self._header(img, scene.header)
        return img

    def _header(self, img, text):
        u = self.m.ui
        Wu, Hu = self.m.W / u, self.m.H / u
        pt = self._ui(img)
        size = 46 if self.m.portrait else 34
        lines = wrap(pt, text, size, "impact", Wu * 0.88)
        y = Hu * 0.11 if self.m.portrait else 34
        for line in lines:
            pt.text(Wu / 2, y, line, size, (255, 255, 255), "impact", stroke=4, stroke_fill=(20, 20, 24))
            y += size * 1.12

    def _bubbles(self, img, scene, lt, main, heads):
        u = self.m.ui
        W = self.m.W / u  # all bubble layout is in UI units
        ui = self._ui(img)
        placed = []
        for b in sorted(scene.bubbles, key=lambda b: b["start"]):
            if not (b["start"] <= lt < b["end"]) or b["who"] not in heads:
                continue
            (hx, hy), f, hh = heads[b["who"]]
            ax, ay = main.to_screen(hx, hy - HEAD_R * hh * 1.25)
            ax, ay = ax / u, ay / u
            lay = layout_bubble(ui, b["text"], b["style"])
            w, h = lay["w"], lay["h"]
            gap = 44 if b["style"] != "shout" else 56
            m = 38 if b["style"] == "shout" else 14
            x0 = clamp(ax - w / 2 + f * 30, m, W - m - w)
            y1 = ay - gap
            y0 = y1 - h
            for (px0, py0, px1, py1) in placed:
                if x0 < px1 + 8 and x0 + w > px0 - 8 and y0 < py1 + 8 and y1 > py0 - 8:
                    # move sideways away from the other bubble, else stack above
                    if ax >= (px0 + px1) / 2 and px1 + 12 + w <= W - 14:
                        x0 = px1 + 12
                    elif ax < (px0 + px1) / 2 and px0 - 12 - w >= 14:
                        x0 = px0 - 12 - w
                    else:
                        y1 = py0 - 12
                        y0 = y1 - h
            if y0 < m - 4:
                y0 = m - 4
                y1 = y0 + h
            placed.append((x0, y0, x0 + w, y1))
            el = lt - b["start"]
            dur = b["end"] - b["start"]
            n = max(1, len(b["text"]))
            reveal = clamp(el / max(0.25, min(n / TYPE_CPS, 0.6 * dur)))
            pop = clamp(el / 0.18)
            out = clamp((b["end"] - lt) / 0.12)
            draw_bubble(ui, lay, (x0, y0, x0 + w, y1), (ax, ay), b["style"], reveal, min(pop, out))


# ---------------------------------------------------------------------------
# Parallel rendering
# ---------------------------------------------------------------------------

_R = None


def _init(movie, ss):
    global _R
    _R = Renderer(movie, ss)


def _render_bytes(t):
    return _R.frame(t).tobytes()


def find_ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError:
        raise SystemExit("ffmpeg not found. Install it and put it on PATH (or `pip install imageio-ffmpeg`).")


def render_video(movie, out, ss=2, workers=1, audio=None, music=None, music_volume=0.18,
                 t0=0.0, t1=None, crf=20, log=print):
    W, H, fps = movie.W, movie.H, movie.fps
    t1 = movie.duration if t1 is None else min(t1, movie.duration)
    n = max(1, int(round((t1 - t0) * fps)))
    times = [t0 + i / fps for i in range(n)]
    ff = find_ffmpeg()
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-"]
    inputs = 1
    a_idx = m_idx = None
    if audio:
        cmd += ["-ss", f"{t0:.3f}", "-i", audio]
        a_idx = inputs
        inputs += 1
    if music:
        cmd += ["-stream_loop", "-1", "-i", music]
        m_idx = inputs
        inputs += 1
    if a_idx is not None and m_idx is not None:
        cmd += ["-filter_complex",
                f"[{m_idx}:a]volume={music_volume}[m];[{a_idx}:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                "-map", "0:v", "-map", "[a]"]
    elif m_idx is not None:
        cmd += ["-filter_complex", f"[{m_idx}:a]volume={music_volume}[a]", "-map", "0:v", "-map", "[a]"]
    elif a_idx is not None:
        cmd += ["-map", "0:v", "-map", f"{a_idx}:a"]
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if a_idx is not None or m_idx is not None:
        cmd += ["-c:a", "aac", "-b:a", "160k", "-t", f"{t1 - t0:.3f}"]
    cmd.append(out)

    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    start = time.time()
    last = 0

    def tick(i):
        nonlocal last
        now = time.time()
        if now - last > 1.0 or i == n:
            last = now
            el = now - start
            eta = el / max(1, i) * (n - i)
            sys.stdout.write(f"\r  frames {i}/{n}  ({i / max(el, 1e-6):.1f} fps, ~{eta:.0f}s left)   ")
            sys.stdout.flush()

    try:
        if workers > 1:
            ctx = mp.get_context("spawn")
            with ctx.Pool(workers, initializer=_init, initargs=(movie, ss)) as pool:
                for i, b in enumerate(pool.imap(_render_bytes, times, chunksize=6), 1):
                    proc.stdin.write(b)
                    tick(i)
        else:
            r = Renderer(movie, ss)
            for i, t in enumerate(times, 1):
                proc.stdin.write(r.frame(t).tobytes())
                tick(i)
    finally:
        proc.stdin.close()
        proc.wait()
    sys.stdout.write("\n")
    if proc.returncode != 0:
        raise SystemExit(f"ffmpeg failed with code {proc.returncode}")
    log(f"  done in {time.time() - start:.0f}s -> {out}")
