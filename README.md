# Stickman Engine

A script-driven animated stick figure video generator. You write a short JSON story (characters, scenes, what each character does and says), and the engine renders an MP4 with:

- procedural, skeleton-based animation: 50+ actions (walk, run, jump, dance, punch, sit, fall…) with automatic blending between them
- facial expressions, blinking, and lip-sync driven by the voice audio
- speech, thought and shout bubbles with a typewriter reveal
- voices from Piper, free neural text-to-speech that runs offline on any OS (one voice per character, plus a narrator), procedural sound effects and optional background music
- 12 background presets with parallax, 30+ props, held items, comic effects (POW!, hearts, ?, !, Zzz…)
- camera pans, zooms, follow, focus and shake, plus title cards, captions and fades

At 1280×720, 30 fps it renders a 90-second video in under a minute on a 12-thread CPU.

## Requirements

- Python 3.9+ with `Pillow` and `numpy` (`pip install -r requirements.txt`)
- `ffmpeg` on PATH (or `pip install imageio-ffmpeg`)
- Voices use Piper (`piper-tts`, in requirements). Each voice model (~63 MB) downloads once on first use into `.cache/piper/`. `--voices sapi` uses the Windows built-in voices instead.

## Prompt mode: an idea in, a video out

Prompt mode turns a one-line idea into a script. Claude (`claude-opus-5-5`) writes the script, the engine validates it, and any problems (an unknown action, a character not in the cast, the wrong length) go back to Claude to fix, up to 3 rounds. Then the video renders.

```powershell
$env:ANTHROPIC_API_KEY = "sk-ant-..."     # once per terminal, or set it permanently in Windows
.\stickman.cmd make "a cat and a dog compete in a cooking show" -d 90
.\stickman.cmd generate "a robot learns to dance" -d 60    # script only -> stories\<title>.json
.\stickman.cmd check stories\a_robot_learns_to_dance.json  # validate a script you edited by hand
```

`generate` stops after writing the script, so you can tweak lines or timing before rendering. Options: `-d/--duration` (target seconds, default 90), `--model`, `--effort low|medium|high|xhigh|max` (default high), plus every `render` option on `make`. A 90-second script should cost roughly $0.10–0.50 in API usage (estimated, not yet measured); the engine reference in the system prompt is cached across repair rounds. Refused requests fall back to another model on the server side (`fallbacks: "default"`).

## Usage

`stickman.cmd` runs the engine with the bundled `.venv`. `python -m stickman` works too, from any Python that has the requirements installed.

```powershell
python -m stickman render examples\the_last_slice.json -o out\the_last_slice.mp4
python -m stickman render story.json --draft            # fast preview (no anti-aliasing)
python -m stickman render story.json --from 30 --to 45  # just one section
python -m stickman sheet story.json -o sheet.png        # contact sheet: a frame every 3 s
python -m stickman still story.json -t 12.5 -o f.png    # a single frame
python -m stickman info story.json                      # scene timings
python -m stickman list                                 # every action / mood / fx / prop / background
```

**Vertical videos (Reels, Shorts, TikTok):** add `--format vertical` to `render`, `still` or `sheet` to get 1080×1920 from the same script. In vertical, an automatic camera keeps the characters framed large, and a script-level `"header": "..."` shows a hook line at the top. `--format square` and `--format hd` are also available.

`python -m stickman lines story.json` exports every spoken line with its start and end time, for adding an external voice track. Running the engine from an automated agent or on Linux is covered in [INTEGRATION.md](INTEGRATION.md).

Render options: `--voices auto|piper|sapi`, `--no-tts`, `--no-sfx`, `--workers N`, `--ss N` (supersampling, default 2), `--fps`, `--crf`.

## Script format

```jsonc
{
  "title": "My Story",
  "width": 1280, "height": 720, "fps": 30,
  "zoom": 1.2,                                  // base camera zoom (bigger = larger characters)
  "music": "music.mp3", "music_volume": 0.18,   // optional, looped under everything
  "narrator": { "voice": "Hazel" },

  "characters": {
    "max": { "accessories": ["cap"], "accessory_color": "#2f6fdb", "voice": "David", "rate": 1 },
    "lily": { "accessories": ["ponytail", "bow"], "voice": "Zira", "pitch": 1.08, "height": 180 }
  },

  "scenes": [
    { "type": "title", "text": "MY STORY", "subtitle": "episode 1", "duration": 3 },
    {
      "background": "park",                     // or {"preset": "park", "sky": ["#..", "#.."], "ground": "#.."}
      "props": [ { "type": "bench", "x": 640 }, { "type": "tree", "x": 150, "scale": 1.2 } ],
      "cast": {
        "max":  { "x": -100, "hold": "pizza", "mood": "happy" },
        "lily": { "x": 900, "facing": "left", "state": "sitting" }
      },
      "camera": { "zoom": 1.0 },
      "events": [
        { "who": "max", "do": "walk", "to": 600 },
        { "who": "max", "say": "Hi Lily!", "do": "wave" },
        { "who": "lily", "say": "Oh hey!", "mood": "happy", "parallel": true, "delay": 0.5 }
      ]
    }
  ]
}
```

### Timing

Events run **one after another**. Each one starts when the previous one finishes, and its length comes from the action, the speech audio, or `dur`. You can change that per event:

| key | effect |
| --- | --- |
| `"parallel": true` | start at the same time as the previous event |
| `"delay": 0.5` | shift the start by this many seconds |
| `"at": 12.0` | start at an absolute time within the scene |
| `"nowait": true` | do not hold up the events that follow |
| `{ "wait": 1.0 }` | pause |

Camera, caption, shake and other events with no `who` don't hold up the timeline. A scene ends one second after its last event; override with `"hold"` or `"duration"`.

### Event keys

| key | meaning |
| --- | --- |
| `who` | character name, or a list (`["max","lily"]`) |
| `do` | action: `walk run sneak march jump slide wave wave_both point point_up cheer clap think shrug nod shake_head facepalm bow look_around phone drink stretch scratch_head hands_on_hips cross_arms hug high_five dance dance_robot tremble cry laugh stomp fist_pump hero punch kick block hit fall fall_forward getup stand sit sit_floor lie_down sleep type pickup throw` |
| `to` / `by` | for walk/run/sneak/march/jump/slide: a target x, `"offscreen_left"`, `"offscreen_right"`, `"center"`, a character name, or `{ "char": "lily", "gap": 120 }` |
| `speed`, `height` | movement speed (px/s), jump height (fraction of body height) |
| `say` / `think` / `shout` | speech bubble, voiced and lip-synced |
| `narrate` | narrator voice and a subtitle caption |
| `caption` | on-screen subtitle without a voice (with `dur`) |
| `mood` | `neutral happy sad angry surprised scared worried laugh love cry dizzy blush` (stays until changed) |
| `face` | `"left"`, `"right"`, `"turn"`, or a character name to face them |
| `hold` | item in the hand: `sword phone cup balloon pizza pizza_box flower umbrella briefcase ball book gift torch sign:TEXT` (append `:#color`), or `null` to drop it |
| `fx` | `pow bam hearts question exclaim lightbulb sweat zzz sparkle anger dizzy notes dust speed tears text` (with `"text"` and `"fx_dur"`) |
| `sfx` | `hit thud boing whoosh clap pop ding boom step tada sad slip` |
| `target` + `ko` | on punch/kick/throw: the target reacts automatically (`hit`, or `fall` if `"ko": true`), with a POW effect and camera shake |
| `camera` | `{ "zoom": 1.5, "x": 400 }`, `{ "follow": "max" }`, `{ "focus": ["max","lily"] }` with `dur` and `ease` |
| `shake` | camera shake strength, e.g. `0.6` |
| `show` | `false` / `true` hides or shows a character |
| `x` | teleport a character to this x position |

Body states carry over between actions. A character who sits stays seated until they `stand`. Walking while seated adds the stand-up automatically. Upper-body gestures (wave, drink, point…) play while seated. Gestures also combine with walking: `{ "do": "walk" }` followed by `{ "do": "wave", "parallel": true }` makes the character wave while walking.

### Backgrounds and props

Backgrounds: `white paper park city sunset night room office desert beach snow space`, or any color like `"#223344"`.

Props: `tree pine palm bush flower rock cactus house building lamp bench chair stool sofa table desk bed tv door window picture plant sign car fence mailbox box trash campfire tent cake cloud podium`. Every prop takes `x`, `scale`, `flip`, `color`, `y` (lift off the ground), and `"layer": "front"` to draw it in front of the characters. Chairs, benches, stools and sofas match the seated hip height, so put the prop's `x` where the character sits.

Characters take `color`, `height` (default 190), `width` (line thickness), `solid_head`, `accessories` (`tophat cap crown bow spiky_hair long_hair ponytail glasses sunglasses beard mustache headband tie cape`), `voice` (`male`/`David`, `female`/`Zira`, `Hazel` for British female, or any Piper voice id such as `en_US-joe-medium`), `rate` (-10..10) and `pitch`.

## How it works

```
script.json ─► timeline.py ─► per-character tracks (body segments, moves, facing, mood, speech)
                │                     │
   audio.py ◄───┘ (TTS lengths +      ▼
   lip-sync envelopes)       render.py: per frame → pose (actions.py + blending)
                                      → skeleton.py forward kinematics + drawing
                                      → world.py backgrounds / props / fx / bubbles
                                      → 2× supersample → ffmpeg (H.264 + AAC)
```

`actions.py` is the easiest place to add new moves. Each action is a function `(t, dur, ctx) -> pose`, where a pose is a dict of joint angles (see the top of `skeleton.py`).
