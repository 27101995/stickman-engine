"""Action library. Each action maps (t, dur, ctx) -> pose.

ctx keys: dist (distance travelled during a move), H (figure height), params (event dict),
          state (body state before the action).
Body states: standing, sitting, floor, lying.
"""
import math

from .skeleton import P, blend, over
from .util import clamp, ease_in, ease_out, lerp, smooth

S = math.sin
C = math.cos
TAU = 2 * math.pi

STAND = P(ls=-9, le=8, rs=9, re=8, lh=-5, lk=2, rh=5, rk=2)
SIT = P(lean=-4, ls=12, le=55, rs=20, re=55, lh=88, lk=88, rh=84, rk=84)
FLOOR = P(lean=-8, head=4, ls=-30, le=0, rs=25, re=45, lh=82, lk=18, rh=76, rk=40)
LYING = P(lean=-90, head=-6, ls=96, le=0, rs=92, re=0, lh=88, lk=0, rh=92, rk=0)
PRONE = P(lean=90, head=-30, ls=150, le=0, rs=160, re=0, lh=-88, lk=0, rh=-92, rk=0)
CROUCH = P(lean=28, head=-10, ls=-35, le=20, rs=-25, re=20, lh=70, lk=110, rh=60, rk=110)


def seg(u, a, b):
    """Progress of u inside the [a,b] window, clamped."""
    return clamp((u - a) / (b - a)) if b > a else 1.0


# ---------------------------------------------------------------------------
# idles
# ---------------------------------------------------------------------------

def idle(t, dur, ctx):
    b = S(t * 1.6)
    return over(STAND, ls=-9 + b * 2, rs=9 - b * 2, head=S(t * 0.7) * 2, dy=0.003 * b)


def idle_sit(t, dur, ctx):
    b = S(t * 1.6)
    return over(SIT, head=S(t * 0.7) * 2, lean=-4 + b)


def idle_floor(t, dur, ctx):
    return over(FLOOR, head=4 + S(t * 0.7) * 2)


def idle_lie(t, dur, ctx):
    return over(LYING, dy=0.004 * S(t * 1.2))


def idle_prone(t, dur, ctx):
    return over(PRONE, dy=0.003 * S(t * 1.2))


def talk(t, dur, ctx):
    return over(STAND, rs=28 + 18 * S(t * 2.3), re=55 + 25 * S(t * 3.1 + 1),
                ls=-12 + 10 * S(t * 1.7), le=20 + 15 * S(t * 2.6), head=4 * S(t * 3.3), lean=2 + 2 * S(t * 1.1))


def talk_sit(t, dur, ctx):
    return over(SIT, rs=35 + 15 * S(t * 2.3), re=60 + 20 * S(t * 3.1), head=4 * S(t * 3.3))


def talk_floor(t, dur, ctx):
    return over(FLOOR, rs=40 + 15 * S(t * 2.3), re=55 + 20 * S(t * 3.1), head=4 + 4 * S(t * 3.3))


IDLE_FOR = {"standing": "idle", "sitting": "idle_sit", "floor": "idle_floor", "lying": "idle_lie", "prone": "idle_prone"}
TALK_FOR = {"standing": "talk", "sitting": "talk_sit", "floor": "talk_floor", "lying": "idle_lie", "prone": "idle_prone"}


# ---------------------------------------------------------------------------
# locomotion (distance driven so feet do not slide)
# ---------------------------------------------------------------------------

def _phase(ctx, cycle, t, speed):
    d = ctx.get("dist", 0.0)
    if d <= 0.01 and ctx["params"].get("to") is None and ctx["params"].get("by") is None:
        d = t * speed
    return d / (cycle * ctx["H"]) * TAU


def walk(t, dur, ctx):
    ph = _phase(ctx, 0.95, t, 150)
    s, c = S(ph), C(ph)
    return P(lean=4, head=-2,
             lh=26 * s, lk=6 + 38 * max(0, c), rh=-26 * s, rk=6 + 38 * max(0, -c),
             ls=-22 * s, le=12 + 8 * max(0, -s), rs=22 * s, re=12 + 8 * max(0, s))


def run(t, dur, ctx):
    ph = _phase(ctx, 1.55, t, 380)
    s, c = S(ph), C(ph)
    return P(lean=16, head=-8,
             lh=45 * s + 10, lk=25 + 75 * max(0, c), rh=-45 * s + 10, rk=25 + 75 * max(0, -c),
             ls=-50 * s, le=85, rs=50 * s, re=85, dy=0.025 * abs(C(ph)))


def sneak(t, dur, ctx):
    ph = _phase(ctx, 0.7, t, 80)
    s, c = S(ph), C(ph)
    return P(lean=22, head=-14,
             lh=20 * s + 18, lk=35 + 30 * max(0, c), rh=-20 * s + 18, rk=35 + 30 * max(0, -c),
             ls=55, le=70, rs=65, re=70)


def march(t, dur, ctx):
    ph = _phase(ctx, 0.9, t, 140)
    s = S(ph)
    return P(lean=0, head=-4, lh=45 * max(0, s), lk=70 * max(0, s), rh=45 * max(0, -s), rk=70 * max(0, -s),
             ls=-35 * s, le=0, rs=35 * s, re=0)


def jump(t, dur, ctx):
    u = t / dur
    h = float(ctx["params"].get("height", 0.45))
    if u < 0.22:
        k = smooth(u / 0.22)
        return blend(STAND, over(CROUCH, ls=-40, rs=-40), k)
    if u < 0.82:
        a = (u - 0.22) / 0.6
        air = over(STAND, ls=165, le=10, rs=155, re=10, lh=40, lk=70, rh=20, rk=50, lean=-4)
        p = blend(CROUCH, air, smooth(a * 3))
        p["dy"] = h * S(math.pi * a)
        return p
    k = smooth((u - 0.82) / 0.18)
    land = over(CROUCH, ls=40, rs=50, lean=15, lh=55, rh=48, lk=90, rk=90)
    return blend(land, STAND, k)


def jump_spin(t, dur, ctx):  # an excited hop in place
    p = jump(t, dur, ctx)
    return p


# ---------------------------------------------------------------------------
# gestures
# ---------------------------------------------------------------------------

def wave(t, dur, ctx):
    return over(idle(t, dur, ctx), rs=150, re=25 + 28 * S(t * 9), head=-4)


def wave_both(t, dur, ctx):
    return over(idle(t, dur, ctx), rs=155, re=25 + 28 * S(t * 9), ls=200, le=-25 - 28 * S(t * 9 + 1))


def point(t, dur, ctx):
    k = ease_out(t / 0.25)
    return over(STAND, rs=lerp(9, 88, k), re=lerp(8, 0, k), lean=3, head=-3)


def point_up(t, dur, ctx):
    k = ease_out(t / 0.25)
    return over(STAND, rs=lerp(9, 165, k), re=lerp(8, 0, k), head=-12)


def cheer(t, dur, ctx):
    hop = abs(S(t * 6))
    return over(STAND, ls=195 + 10 * S(t * 12), le=-10, rs=160 + 10 * S(t * 12), re=10,
                head=-12, dy=0.06 * hop, lk=hop * 20, rk=hop * 20)


def clap(t, dur, ctx):
    o = S(t * 16)
    return over(STAND, rs=72 + 6 * o, re=55 - 18 * o, ls=60 - 6 * o, le=65 + 18 * o, head=-3)


def think(t, dur, ctx):
    return over(STAND, rs=22, re=128, ls=40, le=95, head=-14 + 2 * S(t * 1.3), lean=-2)


def shrug(t, dur, ctx):
    k = smooth(t / 0.3) * (1 - smooth((t - dur + 0.35) / 0.35))
    return blend(STAND, P(ls=-35, le=-75, rs=35, re=75, head=8, dy=0.02, lh=-5, rh=5, lk=2, rk=2, look=0.6), k)


def nod(t, dur, ctx):
    return over(idle(t, dur, ctx), head=12 * abs(S(t * 7)))


def shake_head(t, dur, ctx):
    return over(idle(t, dur, ctx), look=0.9 + 0.9 * S(t * 9), head=3)


def facepalm(t, dur, ctx):
    k = ease_out(t / 0.3)
    return blend(STAND, P(rs=30, re=125, ls=-10, le=10, head=24, lean=10, lh=-5, rh=5, lk=2, rk=2), k)


def bow(t, dur, ctx):
    k = S(math.pi * clamp(t / dur))
    return blend(STAND, P(lean=55, head=20, ls=-50, le=0, rs=-50, re=0, lh=-5, rh=5), smooth(k * 1.4))


def look_around(t, dur, ctx):
    return over(idle(t, dur, ctx), look=0.9 + 0.95 * S(t * 2.2), head=-4)


def phone(t, dur, ctx):
    return over(idle(t, dur, ctx), rs=28, re=150, head=6)


def drink(t, dur, ctx):
    k = abs(S(t * math.pi / max(dur, 0.1)))
    return over(idle(t, dur, ctx), rs=lerp(20, 40, k), re=lerp(70, 140, k), head=lerp(0, -18, k))


def stretch(t, dur, ctx):
    k = S(math.pi * clamp(t / dur))
    return blend(STAND, P(ls=200, le=-5, rs=165, re=5, lean=-10, head=-20, dy=0.02, lh=-5, rh=5), smooth(k * 1.5))


def scratch_head(t, dur, ctx):
    return over(idle(t, dur, ctx), rs=150, re=95 + 15 * S(t * 14), head=8)


def hands_on_hips(t, dur, ctx):
    return over(idle(t, dur, ctx), ls=-40, le=-100, rs=40, re=100)


def cross_arms(t, dur, ctx):
    return over(idle(t, dur, ctx), ls=40, le=75, rs=48, re=72, head=-4)


def hug(t, dur, ctx):
    k = ease_out(t / 0.4)
    return blend(STAND, P(ls=80, le=55, rs=90, re=60, lean=8, head=6, lh=-5, rh=5), k)


def high_five(t, dur, ctx):
    k = ease_out(t / 0.3)
    return blend(STAND, P(rs=155, re=10, ls=-15, le=10, lean=6, lh=-5, rh=12, rk=5), k)


def dance(t, dur, ctx):
    beat = t * 2.2
    bi = int(beat)
    u = beat - bi
    bounce = abs(S(beat * math.pi))
    up = bi % 2 == 0
    rs, ls = (160, 15) if up else (25, 200)
    return P(lean=4 * S(beat * math.pi), head=-6 * bounce, rs=rs, re=10, ls=ls, le=-10,
             lh=-10 + 18 * S(beat * math.pi), lk=10 + 30 * bounce, rh=10 + 18 * S(beat * math.pi), rk=10 + 30 * bounce,
             dx=0.04 * S(beat * math.pi), dy=0.02 * (1 - bounce))


def dance_robot(t, dur, ctx):
    beat = int(t * 3)
    moves = [
        P(ls=90, le=90, rs=0, re=90, lh=-5, rh=5),
        P(ls=0, le=90, rs=90, re=90, lh=-5, rh=5, head=10),
        P(ls=90, le=-90, rs=90, re=90, lh=-5, rh=5, head=-10),
        P(ls=180, le=0, rs=0, re=90, lh=-5, rh=5, look=1),
    ]
    return moves[beat % len(moves)]


def tremble(t, dur, ctx):
    return P(lean=-6, head=6, ls=70, le=80, rs=80, re=80, lh=8, lk=30, rh=2, rk=30, dx=0.006 * S(t * 60))


def cry(t, dur, ctx):
    return P(lean=10, head=22, ls=40, le=130, rs=45, re=128, lh=-5, rh=5, lk=4, rk=4, dy=0.004 * S(t * 18))


def laugh(t, dur, ctx):
    return over(STAND, lean=-10 + 4 * S(t * 12), head=-14 + 4 * S(t * 12), ls=25, le=80, rs=35, re=75,
                dy=0.008 * abs(S(t * 12)))


def stomp(t, dur, ctx):
    s = S(t * 7)
    return P(lean=6, head=6, ls=-20, le=60, rs=20, re=60,
             lh=40 * max(0, s), lk=60 * max(0, s), rh=40 * max(0, -s), rk=60 * max(0, -s))


def fist_pump(t, dur, ctx):
    o = abs(S(t * 6))
    return over(STAND, rs=120 + 40 * o, re=60 - 50 * o, head=-10, ls=-15)


# ---------------------------------------------------------------------------
# combat
# ---------------------------------------------------------------------------

def punch(t, dur, ctx):
    u = t / dur
    guard = P(lean=4, head=4, ls=60, le=95, rs=30, re=120, lh=-12, lk=12, rh=20, rk=8)
    strike = P(lean=18, head=0, ls=40, le=95, rs=90, re=0, lh=-25, lk=8, rh=28, rk=10)
    if u < 0.25:
        return blend(STAND, guard, smooth(u / 0.25))
    if u < 0.4:
        return blend(guard, strike, ease_out((u - 0.25) / 0.15))
    if u < 0.7:
        return strike
    return blend(strike, STAND, smooth((u - 0.7) / 0.3))


def kick(t, dur, ctx):
    u = t / dur
    chamber = P(lean=-10, head=4, ls=-40, le=40, rs=60, re=90, lh=-8, lk=6, rh=80, rk=110)
    strike = P(lean=-25, head=8, ls=-60, le=20, rs=40, re=70, lh=-10, lk=4, rh=100, rk=0)
    if u < 0.25:
        return blend(STAND, chamber, smooth(u / 0.25))
    if u < 0.4:
        return blend(chamber, strike, ease_out((u - 0.25) / 0.15))
    if u < 0.65:
        return strike
    return blend(strike, STAND, smooth((u - 0.65) / 0.35))


def block(t, dur, ctx):
    k = ease_out(t / 0.2)
    return blend(STAND, P(lean=-6, head=10, ls=95, le=95, rs=110, re=80, lh=-14, lk=18, rh=14, rk=14), k)


def hit(t, dur, ctx):  # recoil from being hit
    u = t / dur
    k = S(math.pi * clamp(u))
    return blend(STAND, P(lean=-25, head=-25, ls=-60, le=20, rs=-40, re=30, lh=-12, rh=20, lk=10, rk=5, dx=-0.06), k)


def fall(t, dur, ctx):
    u = clamp(t / dur)
    k = ease_in(u)
    mid = P(lean=-45, head=-20, ls=150, le=30, rs=190, re=-20, lh=40, lk=30, rh=60, rk=20)
    if k < 0.5:
        return blend(STAND, mid, k * 2)
    return blend(mid, LYING, (k - 0.5) * 2)


def fall_forward(t, dur, ctx):
    return blend(STAND, PRONE, ease_in(clamp(t / dur)))


def getup(t, dur, ctx):
    u = clamp(t / dur)
    start = {"lying": LYING, "prone": PRONE}.get(ctx.get("state"), FLOOR)
    if u < 0.5:
        return blend(start, CROUCH, smooth(u * 2))
    return blend(CROUCH, STAND, smooth((u - 0.5) * 2))


def sit(t, dur, ctx):
    return blend(STAND, SIT, smooth(t / dur))


def sit_floor(t, dur, ctx):
    u = clamp(t / dur)
    if u < 0.5:
        return blend(STAND, CROUCH, smooth(u * 2))
    return blend(CROUCH, FLOOR, smooth((u - 0.5) * 2))


def stand(t, dur, ctx):
    st = ctx.get("state")
    if st in ("lying", "floor", "prone"):
        return getup(t, dur, ctx)
    return blend(SIT, STAND, smooth(t / dur))


def lie_down(t, dur, ctx):
    u = clamp(t / dur)
    if u < 0.5:
        return blend(STAND, FLOOR, smooth(u * 2))
    return blend(FLOOR, LYING, smooth((u - 0.5) * 2))


def type_(t, dur, ctx):
    return over(SIT, lean=6, head=6, ls=55, le=35 + 8 * S(t * 18), rs=62, re=30 + 8 * S(t * 18 + 2))


def pickup(t, dur, ctx):
    k = S(math.pi * clamp(t / dur))
    return blend(STAND, P(lean=70, head=-20, ls=10, le=0, rs=20, re=0, lh=20, lk=40, rh=30, rk=40), smooth(k * 1.3))


def throw(t, dur, ctx):
    u = t / dur
    wind = P(lean=-12, head=-4, ls=40, le=30, rs=-120, re=-30, lh=-15, lk=10, rh=15, rk=5)
    rel = P(lean=18, head=0, ls=-30, le=10, rs=110, re=0, lh=-25, lk=6, rh=30, rk=10)
    if u < 0.4:
        return blend(STAND, wind, smooth(u / 0.4))
    if u < 0.55:
        return blend(wind, rel, ease_out((u - 0.4) / 0.15))
    return blend(rel, STAND, smooth((u - 0.55) / 0.45))


def sleep(t, dur, ctx):
    return idle_lie(t, dur, ctx)


def pose_hero(t, dur, ctx):
    k = ease_out(t / 0.35)
    return blend(STAND, P(ls=-40, le=-100, rs=40, re=100, lh=-14, rh=14, head=-8, lean=-3), k)


def freeze(t, dur, ctx):
    return dict(ctx.get("prev_pose") or STAND)


class Action:
    def __init__(self, fn, dur=1.5, requires="standing", end_state=None, move=False, speed=0.0,
                 sfx=(), loop_ok=True):
        self.fn = fn
        self.dur = dur
        self.requires = requires  # body state needed (auto-inserted transition otherwise)
        self.end_state = end_state
        self.move = move
        self.speed = speed  # px/s for a 190px tall figure
        self.sfx = sfx  # list of (fraction, sound)


ACTIONS = {
    # internal
    "idle": Action(idle, 1.0, None),
    "idle_sit": Action(idle_sit, 1.0, None),
    "idle_floor": Action(idle_floor, 1.0, None),
    "idle_lie": Action(idle_lie, 1.0, None),
    "idle_prone": Action(idle_prone, 1.0, None),
    "talk": Action(talk, 1.0, None),
    "talk_sit": Action(talk_sit, 1.0, None),
    "talk_floor": Action(talk_floor, 1.0, None),
    # locomotion
    "walk": Action(walk, 2.0, "standing", move=True, speed=150),
    "run": Action(run, 1.2, "standing", move=True, speed=380, sfx=()),
    "sneak": Action(sneak, 2.5, "standing", move=True, speed=75),
    "march": Action(march, 2.0, "standing", move=True, speed=130),
    "jump": Action(jump, 1.0, "standing", move=True, sfx=((0.2, "boing"),)),
    "slide": Action(idle, 1.0, None, move=True, speed=200),
    # gestures
    "wave": Action(wave, 1.6), "wave_both": Action(wave_both, 1.6),
    "point": Action(point, 1.4), "point_up": Action(point_up, 1.4),
    "cheer": Action(cheer, 1.8), "clap": Action(clap, 1.6, sfx=((0.05, "clap"),)),
    "think": Action(think, 2.0), "shrug": Action(shrug, 1.4),
    "nod": Action(nod, 1.0, None), "shake_head": Action(shake_head, 1.2),
    "facepalm": Action(facepalm, 1.5), "bow": Action(bow, 1.6),
    "look_around": Action(look_around, 2.0), "phone": Action(phone, 2.0),
    "drink": Action(drink, 1.6), "stretch": Action(stretch, 1.8),
    "scratch_head": Action(scratch_head, 1.4), "hands_on_hips": Action(hands_on_hips, 1.5),
    "cross_arms": Action(cross_arms, 1.5), "hug": Action(hug, 1.8), "high_five": Action(high_five, 1.0),
    "dance": Action(dance, 4.0), "dance_robot": Action(dance_robot, 3.0),
    "tremble": Action(tremble, 1.5), "cry": Action(cry, 2.0), "laugh": Action(laugh, 1.8),
    "stomp": Action(stomp, 1.4), "fist_pump": Action(fist_pump, 1.4), "hero": Action(pose_hero, 1.5),
    # combat
    "punch": Action(punch, 0.8, sfx=((0.35, "hit"),)),
    "kick": Action(kick, 0.9, sfx=((0.38, "hit"),)),
    "block": Action(block, 1.0), "hit": Action(hit, 0.6, None),
    "fall": Action(fall, 0.8, None, end_state="lying", sfx=((0.95, "thud"),)),
    "fall_forward": Action(fall_forward, 0.8, None, end_state="prone", sfx=((0.95, "thud"),)),
    # state changes
    "getup": Action(getup, 1.0, None, end_state="standing"),
    "stand": Action(stand, 0.8, None, end_state="standing"),
    "sit": Action(sit, 0.8, "standing", end_state="sitting"),
    "sit_floor": Action(sit_floor, 1.0, "standing", end_state="floor"),
    "lie_down": Action(lie_down, 1.2, "standing", end_state="lying"),
    "sleep": Action(sleep, 2.0, "lying"),
    "type": Action(type_, 2.0, "sitting"),
    "pickup": Action(pickup, 1.2), "throw": Action(throw, 0.9, sfx=((0.45, "whoosh"),)),
}

# gestures that only use the upper body: they play while sitting too (legs keep the current state)
UPPER_BODY = ("wave", "wave_both", "point", "point_up", "cheer", "clap", "think", "shrug", "nod", "shake_head",
              "facepalm", "look_around", "phone", "drink", "scratch_head", "cross_arms", "laugh", "cry",
              "fist_pump", "high_five", "hug", "stretch")
for _n in UPPER_BODY:
    ACTIONS[_n].requires = None
    ACTIONS[_n].upper = True
for _a in ACTIONS.values():
    if not hasattr(_a, "upper"):
        _a.upper = False

ALIASES = {"celebrate": "cheer", "victory": "cheer", "hi": "wave", "bye": "wave", "scared": "tremble",
           "angry": "stomp", "sit_down": "sit", "stand_up": "stand", "get_up": "getup", "typing": "type",
           "call": "phone", "lie": "lie_down", "yes": "nod", "no": "shake_head", "fight": "block"}

STATE_TRANSITION = {  # how to get back to standing from each state
    "sitting": "stand", "floor": "getup", "lying": "getup", "prone": "getup",
}


def get(name):
    name = ALIASES.get(name, name)
    if name not in ACTIONS:
        raise KeyError(f"unknown action '{name}'. Known: {', '.join(sorted(ACTIONS))}")
    return name, ACTIONS[name]


def evaluate(name, t, dur, ctx):
    return ACTIONS[name].fn(t, dur, ctx)
