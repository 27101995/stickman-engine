"""Static checks for story scripts. Returns human-readable problems (empty list = valid)."""
from . import actions as A
from .audio import SFX_NAMES
from .timeline import SPEECH_KEYS, auto_say_dur, build
from .world import FX_DUR, PRESETS, PROPS

MOODS = {"neutral", "happy", "sad", "angry", "surprised", "scared", "worried", "laugh", "love", "cry", "dizzy", "blush"}
ACCESSORIES = {"tophat", "cap", "crown", "bow", "spiky_hair", "long_hair", "ponytail", "glasses", "sunglasses",
               "beard", "mustache", "headband", "tie", "cape"}
HOLD_ITEMS = {"sword", "phone", "cup", "balloon", "pizza", "pizza_box", "flower", "umbrella", "briefcase", "ball",
              "book", "gift", "torch", "sign"}
EVENT_KEYS = {"who", "do", "to", "by", "speed", "height", "dur", "say", "think", "shout", "narrate", "caption",
              "mood", "face", "hold", "fx", "fx_dur", "text", "color", "sfx", "target", "ko", "camera", "shake",
              "show", "x", "y", "at", "parallel", "delay", "nowait", "wait", "ease", "backwards", "say_dur", "block"}
STATES = {"standing", "sitting", "sit", "floor", "lying", "lie"}


def _bg_ok(bg):
    if isinstance(bg, dict):
        bg = bg.get("preset", "white")
    if bg in PRESETS:
        return True
    try:
        from .util import rgb
        rgb(bg)
        return True
    except (ValueError, TypeError):
        return False


def validate(script):
    errs = []
    if not isinstance(script, dict):
        return ["script must be a JSON object"]
    chars = script.get("characters", {})
    if not isinstance(chars, dict):
        errs.append("'characters' must be an object")
        chars = {}
    for name, c in chars.items():
        for acc in (c or {}).get("accessories", []):
            if acc not in ACCESSORIES:
                errs.append(f"character '{name}': unknown accessory '{acc}'")
    scenes = script.get("scenes")
    if not scenes:
        return errs + ["script has no scenes"]

    for i, sc in enumerate(scenes, 1):
        where = f"scene {i}"
        if sc.get("type") == "title":
            continue
        if not _bg_ok(sc.get("background", sc.get("bg", "white"))):
            errs.append(f"{where}: unknown background '{sc.get('background')}'")
        for p in sc.get("props", []):
            if p.get("type") not in PROPS:
                errs.append(f"{where}: unknown prop '{p.get('type')}'")
        cast = sc.get("cast", {})
        for name, cs in cast.items():
            cs = cs or {}
            if cs.get("state", "standing") not in STATES:
                errs.append(f"{where}: cast '{name}' has unknown state '{cs.get('state')}'")
            if cs.get("mood", "neutral") not in MOODS:
                errs.append(f"{where}: cast '{name}' has unknown mood '{cs.get('mood')}'")
            _check_hold(errs, where, cs.get("hold"))
        for j, ev in enumerate(sc.get("events", []), 1):
            w = f"{where} event {j}"
            for k in ev:
                if k not in EVENT_KEYS:
                    errs.append(f"{w}: unknown key '{k}'")
            whos = ev.get("who")
            whos = [] if whos is None else (whos if isinstance(whos, list) else [whos])
            for who in whos:
                if who not in cast:
                    errs.append(f"{w}: '{who}' is not in this scene's cast ({', '.join(cast) or 'empty'})")
            needs_who = [k for k in ("do", "say", "think", "shout", "mood", "face", "hold", "target") if k in ev]
            if needs_who and not whos:
                errs.append(f"{w}: '{needs_who[0]}' needs a 'who'")
            if "do" in ev:
                try:
                    name, act = A.get(ev["do"])
                    if ("to" in ev or "by" in ev) and not act.move:
                        errs.append(f"{w}: action '{ev['do']}' cannot take 'to'/'by' (only walk, run, sneak, march, jump, slide)")
                except KeyError:
                    errs.append(f"{w}: unknown action '{ev['do']}'")
            if "mood" in ev and ev["mood"] not in MOODS:
                errs.append(f"{w}: unknown mood '{ev['mood']}'")
            fx = ev.get("fx")
            for f in (fx if isinstance(fx, list) else [fx] if fx else []):
                if f not in FX_DUR:
                    errs.append(f"{w}: unknown fx '{f}'")
            if "sfx" in ev and ev["sfx"] not in SFX_NAMES:
                errs.append(f"{w}: unknown sfx '{ev['sfx']}'")
            if "hold" in ev:
                _check_hold(errs, w, ev["hold"])
            if "target" in ev and ev["target"] not in cast:
                errs.append(f"{w}: target '{ev['target']}' is not in the cast")
            to = ev.get("to")
            if isinstance(to, str) and to not in ("offscreen_left", "offscreen_right", "exit_left", "exit_right", "center") and to not in cast:
                errs.append(f"{w}: bad 'to' value '{to}'")
            if isinstance(to, dict) and to.get("char") not in cast:
                errs.append(f"{w}: 'to.char' '{to.get('char')}' is not in the cast")
            face = ev.get("face")
            if face is not None and face not in ("left", "right", "turn", "other", "back", 1, -1) and face not in cast:
                errs.append(f"{w}: bad 'face' value '{face}'")
            for k in SPEECH_KEYS + ("narrate", "caption"):
                if k in ev and not isinstance(ev[k], str):
                    errs.append(f"{w}: '{k}' must be a string")
    if not errs:
        try:
            build(script)
        except Exception as e:  # anything the builder still rejects
            errs.append(f"build error: {e}")
    return errs


def _check_hold(errs, where, hold):
    if hold is None:
        return
    name = str(hold).split(":", 1)[0]
    if name not in HOLD_ITEMS:
        errs.append(f"{where}: unknown hold item '{hold}'")


def estimate_duration(script):
    """Duration without TTS (speech uses reading-time estimates)."""
    return build(script).duration
