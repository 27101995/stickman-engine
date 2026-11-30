"""Prompt mode: turn a one-line idea into a validated story script using Claude."""
import json
import os
import re
import sys

from . import actions as A
from .audio import SFX_NAMES
from .validate import ACCESSORIES, HOLD_ITEMS, MOODS, estimate_duration, validate
from .world import FX_DUR, PRESETS, PROPS

DEFAULT_MODEL = "claude-opus-5-5"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "the_last_slice.json")
MAX_REPAIRS = 3


def _reference():
    acts = sorted(k for k in A.ACTIONS if not k.startswith(("idle", "talk")))
    return f"""
# Stickman Engine script reference

A script is one JSON object:
{{
  "title": str, "width": 1280, "height": 720, "fps": 30,
  "narrator": {{"voice": "Hazel"}},
  "characters": {{ "<id>": {{ "accessories": [...], "accessory_color": "#hex", "voice": "David|Zira|Hazel",
                              "rate": -2..3, "pitch": 0.8..1.2, "height": 160..230, "color": "#hex" }} }},
  "scenes": [ <title scene> | <story scene>, ... ]
}}

Title scene: {{"type": "title", "text": "BIG TEXT", "subtitle": "...", "duration": 3, "bg": "#hex",
              "events": [{{"narrate": "...", "at": 0.3}}]  (optional)}}
Story scene: {{"background": <bg>, "props": [...], "cast": {{...}}, "camera": {{"zoom": 1.0}} (optional), "events": [...]}}

## Stage geometry
- Vertical Reels: set "width": 1080, "height": 1920 (and optionally a top-level "header": "HOOK LINE"). Positions stay
  on the same 1280-wide stage; an automatic camera frames whoever is on stage, so keep characters 150–300 px apart.
- World is 1280 wide; the ground line is at y=576. The default camera zoom (1.2) shows x≈110..1170.
- Keep characters who are on stage between x=180 and x=1100. Two people talking stand 130–260 px apart.
- Enter or exit with "to": "offscreen_left" / "offscreen_right" (cast x of -120 or 1400 starts them off stage).
- Seats (bench/chair/stool/sofa): a sitting character's cast x is where they sit. A bench at x seats two at x-45 and x+45.
- Props at the same x as a character will overlap them; spread props out (trees/houses near the edges).

## Cast entry (per scene, every character in the scene's events must be in its cast)
{{"x": number, "facing": "left"|"right", "state": "standing"|"sitting"|"floor"|"lying", "mood": <mood>, "hold": <item>, "hidden": bool}}

## Events and timing
Events run one after another: each starts when the previous one ends (action length, speech length, or "dur").
- "parallel": true → start together with the previous event; "delay": s → shift start; "at": s → absolute time in scene
- "nowait": true → don't hold up later events; {{"wait": s}} → pause
- Events with no "who" (camera, caption, shake, sfx, fx with x/y) never hold up the timeline.

Event keys:
- "who": id or list of ids
- "do": action. One of: {", ".join(acts)}
  Aliases also accepted: {", ".join(sorted(A.ALIASES))}
- "to" / "by": only for walk, run, sneak, march, jump, slide. "to" = x number, "offscreen_left", "offscreen_right",
  "center", a character id, or {{"char": "<id>", "gap": 140}} (stop next to them).
- "speed" (px/s), "height" (jump height, 0.3–0.6), "dur" (seconds)
- "say" / "think" / "shout": bubble text, voiced with lip-sync. Keep lines ≤ 12 words.
- "narrate": narrator voice + subtitle. "caption": subtitle only (with "dur").
- "mood": {", ".join(sorted(MOODS))}  (persists until changed)
- "face": "left" | "right" | "turn" | <character id>
- "hold": {", ".join(sorted(HOLD_ITEMS))}  (sign needs text: "sign:SALE"; add ":#hex" for colour) or null to drop
- "fx": {", ".join(sorted(FX_DUR))}  (optional "fx_dur", "text" for fx "text")
- "sfx": {", ".join(SFX_NAMES)}
- "target": <id> on punch/kick/throw → target reacts automatically; add "ko": true to knock them down
- "camera": {{"zoom": 1.3, "x": 500}} | {{"follow": "<id>"}} | {{"focus": ["a","b"]}} with "dur" (zoom is relative to the default)
- "shake": 0.3–1.0, "show": false/true, "x": number (teleport)

Body states carry over: after "sit" a character stays seated until "stand"; walking while seated auto-stands.
Upper-body gestures (wave, point, drink, think, nod, laugh, cry, clap, phone...) work while seated.
A gesture with "parallel": true right after a walk plays while walking (e.g. waving while walking).
"fall" ends lying face-up; "fall_forward" ends face-down; use "getup" to stand again.

## Backgrounds
{", ".join(PRESETS)} — or any "#hex" colour.
## Props ({{"type", "x", optional "scale", "flip", "color", "y", "layer": "front", "text" for sign, "height" for building, "width" for table/fence}})
{", ".join(sorted(PROPS))}
## Accessories
{", ".join(sorted(ACCESSORIES))}
## Voices
David (male, US), Zira (female, US), Hazel (female, UK), or any Piper voice id such as en_US-joe-medium or
en_GB-northern_english_male-medium. Differentiate same-voice characters with pitch (0.8–1.2) and rate.
"""


SYSTEM = """You write scripts for the Stickman Engine, which turns a JSON script into an animated stick figure video \
with voices, speech bubbles, sound effects and camera moves.

Write a complete, funny or charming short story that fits the user's idea and target length. Good scripts:
- open with a title scene and end with an end card (title scene), with 2–4 story scenes in between
- have a clear setup, a twist or conflict, and a payoff; 2–4 characters with distinct looks and voices
- show, don't just tell: characters move, react, and use props, effects and sound effects at story beats
- keep dialogue short and punchy (≤ 12 words per bubble) and use the narrator sparingly
- use "parallel" for reactions so scenes don't feel like a slow list; use camera focus/zoom for key moments
- keep everyone on stage within the visible area unless entering or leaving

Use only the actions, moods, props, backgrounds, effects, sounds, accessories and items listed in the reference. \
Reply with the script as a single JSON object in a ```json code block, with no comments and nothing after it."""


def _system_blocks():
    with open(EXAMPLE, encoding="utf8") as fh:
        example = fh.read()
    text = SYSTEM + "\n\n" + _reference() + "\n\n## Complete example script (≈90 seconds)\n```json\n" + example + "\n```"
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def _extract_json(text):
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    raw = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    if not raw:
        raise ValueError("no JSON object in the reply")
    return json.loads(raw)


def slugify(text, n=40):
    s = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return (s[:n].rstrip("_") or "story")


def generate(prompt, duration=90, model=DEFAULT_MODEL, effort="high", log=print):
    """Ask Claude for a script, validate it, and send problems back until it passes."""
    try:
        import anthropic
    except ImportError:
        raise SystemExit("The 'anthropic' package is missing. Install it with: pip install anthropic")

    client = anthropic.Anthropic()
    messages = [{"role": "user", "content":
                 f"Idea: {prompt}\n\nTarget length: about {duration} seconds of video "
                 f"(roughly {max(6, duration // 6)}–{max(8, duration // 4)} lines of dialogue in total)."}]
    system = _system_blocks()
    usage = {"in": 0, "out": 0, "cache": 0}
    script = None

    for attempt in range(MAX_REPAIRS + 1):
        label = "writing the script" if attempt == 0 else f"fixing problems (round {attempt})"
        log(f"  Claude is {label}...")
        try:
            with client.beta.messages.stream(
                model=model,
                max_tokens=64000,
                system=system,
                messages=messages,
                output_config={"effort": effort},
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            ) as stream:
                resp = stream.get_final_message()
        except anthropic.AuthenticationError:
            raise SystemExit("Claude API authentication failed. Set ANTHROPIC_API_KEY (or run `ant auth login`).")
        except anthropic.RateLimitError:
            raise SystemExit("Claude API rate limit hit. Wait a minute and try again.")
        except anthropic.APIStatusError as e:
            raise SystemExit(f"Claude API error {e.status_code}: {e.message}")
        except anthropic.APIConnectionError:
            raise SystemExit("Could not reach the Claude API. Check your internet connection.")
        except TypeError as e:  # no credentials configured at all
            if "api_key" in str(e) or "auth" in str(e).lower():
                raise SystemExit("No Claude API key found. Set ANTHROPIC_API_KEY (or run `ant auth login`).")
            raise

        u = resp.usage
        usage["in"] += u.input_tokens or 0
        usage["out"] += u.output_tokens or 0
        usage["cache"] += getattr(u, "cache_read_input_tokens", 0) or 0
        if resp.stop_reason == "refusal":
            raise SystemExit("Claude declined to write this story. Try rephrasing the idea.")
        if resp.stop_reason == "max_tokens":
            raise SystemExit("The script was cut off (too long). Try a shorter target duration.")

        text = "".join(b.text for b in resp.content if b.type == "text")
        messages.append({"role": "assistant", "content": resp.content})
        problems = []
        try:
            script = _extract_json(text)
            problems = validate(script)
        except (ValueError, json.JSONDecodeError) as e:
            problems = [f"the reply is not valid JSON: {e}"]
            script = None

        if not problems and script is not None:
            est = estimate_duration(script)
            if est < duration * 0.65 or est > duration * 1.5:
                problems = [f"the script runs about {est:.0f}s but the target is {duration}s; "
                            f"{'add more story beats' if est < duration else 'cut it down'} to get closer"]
                if attempt == MAX_REPAIRS:  # length is a soft goal: accept on the last round
                    problems = []
        if not problems:
            log(f"  tokens: {usage['in']} in ({usage['cache']} cached), {usage['out']} out")
            return script
        log("  " + f"{len(problems)} problem(s): " + "; ".join(problems[:4]) + (" ..." if len(problems) > 4 else ""))
        messages.append({"role": "user", "content":
                         "The engine rejected the script:\n- " + "\n- ".join(problems) +
                         "\n\nReply with the complete corrected script as one JSON object in a ```json block."})

    raise SystemExit("Could not get a valid script after several attempts:\n- " + "\n- ".join(problems))


def save(script, prompt, out=None):
    if out is None:
        os.makedirs(os.path.join(ROOT, "stories"), exist_ok=True)
        out = os.path.join(ROOT, "stories", slugify(script.get("title") or prompt) + ".json")
    with open(out, "w", encoding="utf8") as fh:
        json.dump(script, fh, indent=2, ensure_ascii=False)
    return out


if __name__ == "__main__":  # pragma: no cover
    print(_reference(), file=sys.stdout)
