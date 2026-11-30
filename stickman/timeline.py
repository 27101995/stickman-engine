"""Turns a JSON story script into resolved per-scene timelines."""
import math

from . import actions as A
from .skeleton import KEYS, Style, blend
from .util import EASE, clamp, lerp, rand, smooth
from .audio import FX_SFX
from .world import FX_DUR, GROUND_FRAC

BLEND = 0.22
UPPER = ("ls", "le", "rs", "re", "head", "look")
TRANSITION_DUR = 0.8


class Seg:
    __slots__ = ("start", "end", "action", "params", "state_before", "state_after", "move")

    def __init__(self, start, end, action, params, state_before, state_after, move=None):
        self.start, self.end, self.action = start, end, action
        self.params, self.state_before, self.state_after, self.move = params, state_before, state_after, move


class Move:
    __slots__ = ("start", "end", "x0", "x1", "ease")

    def __init__(self, start, end, x0, x1, ease="linear"):
        self.start, self.end, self.x0, self.x1, self.ease = start, end, x0, x1, ease


def _step(lst, t):
    v = lst[0][1]
    for tt, val in lst:
        if tt <= t + 1e-9:
            v = val
        else:
            break
    return v


class Track:
    def __init__(self, name, style, cast):
        self.name = name
        self.style = style
        self.H = style.height * float(cast.get("scale", 1.0))
        self.x0 = float(cast.get("x", 640))
        f = cast.get("facing", 1)
        self.f0 = -1 if f in ("left", -1, "-1") else 1
        self.state0 = {"sit": "sitting", "sitting": "sitting", "floor": "floor", "lying": "lying",
                       "lie": "lying"}.get(cast.get("state", "standing"), "standing")
        self.body = []
        self.moves = []
        self.facing = [(0.0, self.f0)]
        self.mood = [(0.0, cast.get("mood", "neutral"))]
        self.hold = [(0.0, cast.get("hold"))]
        self.speaking = []  # (start, end, envelope, env_rate)
        self.boundaries = []
        self.blink_period = 3.0 + 2.0 * rand("blink", name)
        self.blink_off = 5.0 * rand("blinko", name)
        self.visible = [(0.0, not cast.get("hidden", False))]

    # --- queries --------------------------------------------------------
    def x_at(self, t):
        x = self.x0
        for m in self.moves:
            if t >= m.end:
                x = m.x1
            elif t >= m.start:
                u = (t - m.start) / max(1e-6, m.end - m.start)
                return lerp(m.x0, m.x1, EASE.get(m.ease, EASE["linear"])(u))
        return x

    def facing_at(self, t):
        return _step(self.facing, t)

    def mood_at(self, t):
        return _step(self.mood, t)

    def hold_at(self, t):
        return _step(self.hold, t)

    def visible_at(self, t):
        return _step(self.visible, t)

    def state_at(self, t):
        st = self.state0
        for s in self.body:
            if s.end <= t + 1e-6 and s.state_after:
                st = s.state_after
        return st

    def free(self, t0, t1):
        """Return sub-intervals of [t0,t1) not covered by body segments."""
        spans = [(t0, t1)]
        for s in self.body:
            nxt = []
            for a, b in spans:
                if s.end <= a or s.start >= b:
                    nxt.append((a, b))
                    continue
                if s.start > a:
                    nxt.append((a, s.start))
                if s.end < b:
                    nxt.append((s.end, b))
            spans = nxt
        return spans

    def add_seg(self, seg):
        self.body.append(seg)
        self.body.sort(key=lambda s: s.start)
        self.boundaries = sorted({b for s in self.body for b in (s.start, s.end)})

    def _eval(self, seg, t):
        ctx = {"H": self.H, "params": seg.params, "state": seg.state_before, "dist": 0.0}
        if seg.move is not None:
            ctx["dist"] = abs(self.x_at(t) - seg.move.x0)
        p = A.evaluate(seg.action, t - seg.start, max(1e-3, seg.end - seg.start), ctx)
        st = seg.state_before
        if A.ACTIONS[seg.action].upper and st in ("sitting", "floor", "lying", "prone"):
            base = A.evaluate(A.IDLE_FOR[st], t, 1.0, ctx)
            if st not in ("lying", "prone"):
                for k in UPPER:
                    base[k] = p[k]
            return base
        return p

    def raw_pose(self, t):
        active = [s for s in self.body if s.start <= t < s.end]
        if not active:
            st = self.state_at(t)
            return A.evaluate(A.IDLE_FOR[st], t, 1.0, {"H": self.H, "params": {}, "state": st})
        if len(active) == 1:
            return self._eval(active[0], t)
        movers = [s for s in active if s.move is not None or s.action in ("walk", "run", "sneak", "march")]
        others = [s for s in active if s not in movers]
        if movers and others:
            base = self._eval(movers[-1], t)
            top = self._eval(others[-1], t)
            for k in UPPER:
                base[k] = top[k]
            return base
        return self._eval(active[-1], t)

    def pose(self, t):
        p = self.raw_pose(t)
        b = None
        for x in self.boundaries:
            if x <= t:
                b = x
            else:
                break
        if b is not None and b > 0 and t - b < BLEND:
            prev = self.raw_pose(b - 1e-3)
            p = blend(prev, p, smooth((t - b) / BLEND))
        return p

    def talk_at(self, t):
        for s, e, env, rate in self.speaking:
            if s <= t < e:
                if env:
                    i = int((t - s) * rate)
                    if 0 <= i < len(env):
                        return env[i]
                    return 0.0
                el = t - s
                return clamp(0.25 + 0.75 * abs(math.sin(el * 11)) * (0.6 + 0.4 * math.sin(el * 2.7)))
        return 0.0

    def blink_at(self, t):
        return ((t + self.blink_off) % self.blink_period) < 0.13


class Scene:
    def __init__(self):
        self.kind = "story"
        self.start = 0.0
        self.duration = 0.0
        self.bg = "white"
        self.props = []
        self.tracks = {}
        self.bubbles = []
        self.effects = []
        self.captions = []
        self.cam0 = {}
        self.cam_segs = []
        self.shakes = []
        self.sfx = []
        self.voices = []  # (t, key, gain)
        self.fade_in = 0.35
        self.fade_out = 0.35
        self.title = None
        self.base_zoom = 1.2
        self.auto_camera = False
        self.header = None


# Scripts are always written on a 1280x720 stage; the output frame can be any size/aspect.
STAGE_W, STAGE_H = 1280, 720


class Movie:
    def __init__(self, W, H, fps, scenes, meta):
        self.W, self.H, self.fps = W, H, fps
        self.SW, self.SH = STAGE_W, STAGE_H
        self.gy = STAGE_H * GROUND_FRAC
        self.portrait = H > W
        self.fit = min(W / STAGE_W, H / STAGE_H)  # stage -> frame scale at camera zoom 1
        self.ui = min(W, H) / 720.0 * (1.2 if self.portrait else 1.0)  # bubble / caption / title scale
        self.scenes = scenes
        self.duration = sum(s.duration for s in scenes)
        self.meta = meta

    def scene_at(self, t):
        for s in self.scenes:
            if t < s.start + s.duration:
                return s, t - s.start
        s = self.scenes[-1]
        return s, s.duration - 1e-3


# ---------------------------------------------------------------------------
# Speech helpers (shared with the audio pre-pass)
# ---------------------------------------------------------------------------

SPEECH_KEYS = ("say", "think", "shout")


def auto_say_dur(text):
    words = len(str(text).split())
    return max(1.6, 0.9 + 0.36 * words)


def voice_key(text, voice, style_kind):
    """Stable identity of one synthesized line."""
    return (str(text), voice.get("voice") or "", int(voice.get("rate", 0)), float(voice.get("pitch", 1.0)), style_kind)


def char_voice(chars, who, narrator=False):
    spec = chars.get(who, {}) if not narrator else who
    return {"voice": spec.get("voice"), "rate": spec.get("rate", 0), "pitch": spec.get("pitch", 1.0)}


def collect_lines(script):
    """All (key) speech lines in the script, for batch TTS."""
    chars = script.get("characters", {})
    narrator = script.get("narrator", {"voice": "male"})
    out = []
    for sc in script.get("scenes", []):
        for ev in sc.get("events", []):
            for k in SPEECH_KEYS:
                if k in ev:
                    for who in _whos(ev):
                        out.append(voice_key(ev[k], char_voice(chars, who), k))
            if "narrate" in ev:
                out.append(voice_key(ev["narrate"], char_voice({}, narrator, True), "narrate"))
    return out


def _whos(ev):
    w = ev.get("who")
    if w is None:
        return []
    return list(w) if isinstance(w, (list, tuple)) else [w]


# ---------------------------------------------------------------------------
# Builder
# ---------------------------------------------------------------------------

def build(script, speech=None):
    """speech: dict voice_key -> (seconds, envelope, env_rate) from the TTS pass (optional)."""
    speech = speech or {}
    W = int(script.get("width", 1280))
    H = int(script.get("height", 720))
    fps = int(script.get("fps", 30))
    chars = script.get("characters", {})
    styles = {n: Style(s) for n, s in chars.items()}
    narrator = script.get("narrator", {"voice": "male"})
    gy = STAGE_H * GROUND_FRAC
    auto_default = script.get("auto_camera", H > W)
    scenes = []
    t_global = 0.0
    for idx, sc in enumerate(script.get("scenes", [])):
        scene = _build_scene(sc, idx, STAGE_W, STAGE_H, gy, chars, styles, narrator, speech)
        scene.base_zoom = float(sc.get("zoom", script.get("zoom", 1.2)))
        scene.auto_camera = bool(sc.get("auto_camera", auto_default))
        scene.header = sc.get("header", script.get("header"))  # hook text pinned to the top of the frame
        scene.start = t_global
        t_global += scene.duration
        scenes.append(scene)
    if not scenes:
        raise ValueError("script has no scenes")
    return Movie(W, H, fps, scenes, {"title": script.get("title", ""), "music": script.get("music"),
                                       "music_volume": script.get("music_volume", 0.18)})


def _resolve_x(spec, tr, tracks, t, W):
    if isinstance(spec, (int, float)):
        return float(spec)
    if isinstance(spec, str):
        if spec in ("offscreen_left", "exit_left"):
            return -0.12 * W
        if spec in ("offscreen_right", "exit_right"):
            return 1.12 * W
        if spec == "center":
            return W / 2
        if spec in tracks:
            spec = {"char": spec}
        else:
            raise ValueError(f"bad 'to' target {spec!r}")
    if isinstance(spec, dict) and "char" in spec:
        other = tracks[spec["char"]]
        ox = other.x_at(t)
        mx = tr.x_at(t)
        gap = float(spec.get("gap", 0.42 * (tr.H + other.H) / 2))
        side = -1 if mx < ox else 1
        if "side" in spec:
            side = -1 if spec["side"] == "left" else 1
        return ox + side * gap
    raise ValueError(f"bad x spec {spec!r}")


def _build_scene(sc, idx, W, H, gy, chars, styles, narrator, speech):
    scene = Scene()
    scene.fade_in = scene.fade_out = 0.0 if sc.get("transition") == "cut" else float(sc.get("fade", 0.35))
    if sc.get("type") == "title":
        scene.kind = "title"
        scene.title = {"text": sc.get("text", ""), "subtitle": sc.get("subtitle"),
                       "bg": sc.get("bg", "#111318"), "color": sc.get("color", "#ffffff")}
        scene.duration = float(sc.get("duration", 3.0))
        scene.fade_in = scene.fade_out = float(sc.get("fade", 0.5))
        for ev in sc.get("events", []):
            if "narrate" in ev:
                key = voice_key(ev["narrate"], char_voice({}, narrator, True), "narrate")
                scene.voices.append((float(ev.get("at", 0.3)), key, 1.0))
        return scene

    scene.bg = sc.get("background", sc.get("bg", "white"))
    scene.props = sc.get("props", [])
    cast = sc.get("cast", {})
    for name, cspec in cast.items():
        if name not in styles:
            styles[name] = Style({})
        scene.tracks[name] = Track(name, styles[name], cspec or {})
    tracks = scene.tracks
    cam = dict(sc.get("camera", {}))
    scene.cam0 = dict(cam)
    cam_state = dict(cam)

    cursor = 0.0
    prev_start = 0.0
    last_end = 0.0

    for ev in sc.get("events", []):
        if set(ev.keys()) <= {"wait"}:
            cursor += float(ev["wait"])
            last_end = max(last_end, cursor)
            continue
        whos = _whos(ev)
        for w in whos:
            if w not in tracks:
                raise ValueError(f"scene {idx + 1}: '{w}' is not in the cast")
        nonblocking = not whos and not any(k in ev for k in ("narrate", "wait"))
        if "at" in ev:
            start = float(ev["at"])
        elif ev.get("parallel"):
            start = prev_start
        else:
            start = cursor
        start += float(ev.get("delay", 0.0))
        end = start + float(ev.get("dur", 0.0)) if nonblocking else start

        for who in whos:
            end = max(end, _char_event(ev, who, start, scene, tracks, W, gy, chars, speech))

        # scene-wide things
        if "narrate" in ev:
            key = voice_key(ev["narrate"], char_voice({}, narrator, True), "narrate")
            d = _speech_dur(ev, key, speech, has_action=False)
            scene.voices.append((start, key, 1.0))
            scene.captions.append((start, start + d, ev["narrate"]))
            end = max(end, start + d)
        if "caption" in ev:
            d = float(ev.get("dur", 3.0))
            scene.captions.append((start, start + d, ev["caption"]))
            end = max(end, start + d)
        if "camera" in ev:
            d = float(ev.get("dur", 1.0))
            target = dict(cam_state)
            spec = ev["camera"]
            if isinstance(spec, str):
                spec = {"follow": spec}
            if "x" in spec or "focus" in spec:
                target.pop("follow", None)
            if "follow" in spec or "focus" in spec:
                target.pop("x", None)
            if "follow" in spec:
                target.pop("focus", None)
            target.update(spec)
            scene.cam_segs.append((start, start + d, dict(cam_state), target, ev.get("ease", "smooth")))
            cam_state = target
            end = max(end, start + d)
        if "shake" in ev:
            d = float(ev.get("dur", 0.5))
            scene.shakes.append((start, start + d, float(ev["shake"])))
            end = max(end, start + d)
        if "sfx" in ev and not whos:
            scene.sfx.append((start, ev["sfx"]))
        if "fx" in ev and not whos:
            kind = ev["fx"]
            d = float(ev.get("fx_dur", FX_DUR.get(kind, 1.2)))
            scene.effects.append((start, d, None, kind, ev.get("text"), ev.get("color"),
                                  float(ev.get("x", W / 2)), float(ev.get("y", gy - 200))))

        prev_start = start
        if ev.get("nowait") or (nonblocking and not ev.get("block")):
            last_end = max(last_end, end)
        else:
            cursor = max(cursor, end) if (ev.get("parallel") or "at" in ev) else end
            last_end = max(last_end, end)

    # talking body animation wherever a speaker is otherwise idle
    for tr in tracks.values():
        for s, e, _, _ in tr.speaking:
            for a, b in tr.free(s, e):
                if b - a > 0.35:
                    st = tr.state_at(a)
                    if st == "standing" or st in ("sitting", "floor"):
                        tr.add_seg(Seg(a, b, A.TALK_FOR[st], {}, st, None))

    scene.duration = float(sc.get("duration", max(cursor, last_end) + float(sc.get("hold", 1.0))))
    return scene


def _speech_dur(ev, key, speech, has_action):
    info = speech.get(key)
    if info:
        d = info[0] + 0.45
        if not has_action and "dur" in ev:
            d = max(d, float(ev["dur"]))
        return max(1.0, d)
    if not has_action and "dur" in ev:
        return float(ev["dur"])
    if "say_dur" in ev:
        return float(ev["say_dur"])
    return auto_say_dur(key[0])


def _char_event(ev, who, start, scene, tracks, W, gy, chars, speech):
    tr = tracks[who]
    end = start
    t0 = start
    if "mood" in ev:
        tr.mood.append((t0, ev["mood"]))
        tr.mood.sort(key=lambda m: m[0])
    if "hold" in ev:
        tr.hold.append((t0, ev["hold"]))
        tr.hold.sort(key=lambda m: m[0])
    if "show" in ev:
        tr.visible.append((t0, bool(ev["show"])))
        tr.visible.sort(key=lambda m: m[0])
    if "x" in ev and "do" not in ev:  # teleport
        tr.moves.append(Move(t0, t0 + 1e-3, tr.x_at(t0), float(ev["x"])))
        tr.moves.sort(key=lambda m: m.start)
    if "face" in ev:
        fv = ev["face"]
        if fv in ("left", -1):
            nf = -1
        elif fv in ("right", 1):
            nf = 1
        elif fv in ("turn", "other", "back"):
            nf = -tr.facing_at(t0)
        elif fv in tracks:
            nf = 1 if tracks[fv].x_at(t0) >= tr.x_at(t0) else -1
        else:
            raise ValueError(f"bad face value {fv!r}")
        tr.facing.append((t0, nf))
        tr.facing.sort(key=lambda m: m[0])

    if "do" in ev:
        name, act = A.get(ev["do"])
        st = tr.state_at(t0)
        need = act.requires
        if need == "standing" and st != "standing":
            trans = A.STATE_TRANSITION[st]
            tr.add_seg(Seg(t0, t0 + TRANSITION_DUR, trans, {}, st, "standing"))
            t0 += TRANSITION_DUR
            st = "standing"
        elif need in ("sitting", "lying") and st != need:
            if st != "standing":
                tr.add_seg(Seg(t0, t0 + TRANSITION_DUR, A.STATE_TRANSITION[st], {}, st, "standing"))
                t0 += TRANSITION_DUR
            into = "sit" if need == "sitting" else "lie_down"
            tr.add_seg(Seg(t0, t0 + TRANSITION_DUR, into, {}, "standing", need))
            t0 += TRANSITION_DUR
            st = need

        move = None
        scale = tr.H / 190.0
        if act.move and ("to" in ev or "by" in ev):
            x0 = tr.x_at(t0)
            x1 = x0 + float(ev["by"]) if "by" in ev else _resolve_x(ev["to"], tr, tracks, t0, W)
            speed = float(ev.get("speed", act.speed * scale)) or 1.0
            if "dur" in ev:
                dur = float(ev["dur"])
            elif name == "jump":
                dur = act.dur
            else:
                dur = max(0.4, abs(x1 - x0) / speed)
            if name == "jump":
                move = Move(t0 + 0.22 * dur, t0 + 0.82 * dur, x0, x1, "linear")
            else:
                move = Move(t0, t0 + dur, x0, x1, ev.get("ease", "linear"))
            tr.moves.append(move)
            tr.moves.sort(key=lambda m: m.start)
            if abs(x1 - x0) > 1 and not ev.get("backwards") and "face" not in ev:
                tr.facing.append((t0, 1 if x1 > x0 else -1))
                tr.facing.sort(key=lambda m: m[0])
        else:
            dur = float(ev.get("dur", act.dur))
        seg = Seg(t0, t0 + dur, name, dict(ev), st, act.end_state, move)
        tr.add_seg(seg)
        for frac, snd in act.sfx:
            scene.sfx.append((t0 + frac * dur, snd))
        end = max(end, t0 + dur)

        tgt = ev.get("target")
        if tgt and name in ("punch", "kick", "throw"):
            frac = {"punch": 0.35, "kick": 0.38, "throw": 0.6}[name]
            th = t0 + frac * dur
            ttr = tracks[tgt]
            react = "fall" if ev.get("ko") else "hit"
            ra = A.ACTIONS[react]
            ttr.add_seg(Seg(th, th + ra.dur, react, {}, ttr.state_at(th), ra.end_state))
            for fr, snd in ra.sfx:
                scene.sfx.append((th + fr * ra.dur, snd))
            if ev.get("ko"):
                ttr.mood.append((th, "dizzy"))
                ttr.mood.sort(key=lambda m: m[0])
            if name != "throw":
                scene.effects.append((th, 0.7, who, "pow" if name == "punch" else "bam", ev.get("text"), None, 0, 0))
            scene.shakes.append((th, th + 0.3, 0.6))
            end = max(end, th + ra.dur)

    for k in SPEECH_KEYS:
        if k in ev:
            voice = char_voice(chars, who)
            key = voice_key(ev[k], voice, k)
            d = _speech_dur(ev, key, speech, has_action="do" in ev)
            scene.bubbles.append({"start": start, "end": start + d, "who": who, "text": str(ev[k]), "style": k})
            info = speech.get(key)
            env, rate = (info[1], info[2]) if info else (None, 0)
            if k != "think":
                tr.speaking.append((start, start + d, env, rate))
            if k == "think" and "mood" not in ev and "do" not in ev:
                pass
            scene.voices.append((start, key, 1.25 if k == "shout" else (0.8 if k == "think" else 1.0)))
            end = max(end, start + d)

    if "fx" in ev:
        kinds = ev["fx"] if isinstance(ev["fx"], list) else [ev["fx"]]
        for kind in kinds:
            d = float(ev.get("fx_dur", FX_DUR.get(kind, 1.2)))
            scene.effects.append((start, d, who, kind, ev.get("text"), ev.get("color"), 0, 0))
            if kind in FX_SFX and "sfx" not in ev:
                scene.sfx.append((start, FX_SFX[kind]))
    if "sfx" in ev:
        scene.sfx.append((start, ev["sfx"]))
    return end


# ---------------------------------------------------------------------------
# Camera
# ---------------------------------------------------------------------------

AUTO_SAMPLES = (-0.9, -0.45, 0.0, 0.45, 0.9)  # seconds around the frame, for smooth framing
# on-screen figure height as a fraction of frame height: (min, max)
AUTO_FILL = {True: (0.15, 0.27), False: (0.22, 0.42)}


def _auto_frame(scene, t, m):
    """Centre and zoom that keep everyone on stage in view. Returns (cx, zoom relative to fit)."""
    cxs, needs, hmax = [], [], 0.0
    for d in AUTO_SAMPLES:
        tt = min(max(t + d, 0.0), scene.duration)
        xs, hs = [], []
        for tr in scene.tracks.values():
            if tr.visible_at(tt):
                x = tr.x_at(tt)
                if -30 < x < m.SW + 30:
                    xs.append(x)
                    hs.append(tr.H)
        if xs:
            lo, hi, h = min(xs), max(xs), max(hs)
            hmax = max(hmax, h)
            cxs.append((lo + hi) / 2)
            needs.append(hi - lo + 1.15 * h + 60)
    if not cxs:
        hmax = 190.0
        cx, need = m.SW / 2, m.W / (0.18 * m.H / hmax)
    else:
        cx, need = sum(cxs) / len(cxs), max(needs)
    lo_f, hi_f = AUTO_FILL[m.portrait]
    ztot = clamp(m.W / need, lo_f * m.H / hmax, hi_f * m.H / hmax)
    return cx, ztot / m.fit


def _cam_resolve(spec, scene, t, m, auto):
    base = auto[1] if auto else scene.base_zoom
    zoom = float(spec.get("zoom", 1.0)) * base
    x = spec.get("x")
    if x is None:
        if spec.get("follow") in scene.tracks:
            x = scene.tracks[spec["follow"]].x_at(t)
        elif spec.get("focus"):
            xs = [scene.tracks[n].x_at(t) for n in spec["focus"] if n in scene.tracks]
            x = sum(xs) / len(xs) if xs else m.SW / 2
        else:
            x = auto[0] if auto else m.SW / 2
    y = spec.get("y")
    if y is None:
        if m.portrait:  # put the ground about 72% of the way down the frame
            y = m.gy - 0.22 * m.H / (zoom * m.fit)
        else:
            y = lerp(m.SH / 2, m.gy - 120, clamp(zoom - 1.0))
    return float(x), float(y), zoom


def camera_at(scene, t, m):
    """-> (cx, cy, zoom relative to m.fit, shake_x, shake_y) in stage units / output pixels."""
    auto = _auto_frame(scene, t, m) if scene.auto_camera else None
    spec = scene.cam0
    active = None
    for seg in scene.cam_segs:
        if t >= seg[0]:
            active = seg
    if active is None:
        cx, cy, z = _cam_resolve(spec, scene, t, m, auto)
    else:
        s, e, a, b, ease = active
        u = EASE.get(ease, smooth)((t - s) / max(1e-6, e - s))
        ax, ay, az = _cam_resolve(a, scene, t, m, auto)
        bx, by, bz = _cam_resolve(b, scene, t, m, auto)
        cx, cy, z = lerp(ax, bx, u), lerp(ay, by, u), lerp(az, bz, u)
    ox = oy = 0.0
    for s, e, amp in scene.shakes:
        if s <= t < e:
            k = (1 - (t - s) / (e - s)) * amp * 14 * m.fit
            ox += math.sin(t * 91) * k
            oy += math.cos(t * 77) * k
    return cx, cy, z, ox, oy
