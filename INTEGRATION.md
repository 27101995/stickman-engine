# Using the engine from an automated agent

This note is for an agent (or script) that clones this repo and renders videos on its own, for example in a Linux cloud environment.

## Setup (Linux or Windows)

```bash
git clone <this repo> stickman-engine && cd stickman-engine
python3 -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt                     # Pillow, numpy, piper-tts, imageio-ffmpeg (+ anthropic, optional)
```

- **ffmpeg:** taken from PATH if present, otherwise the `imageio-ffmpeg` package supplies its own binary.
- **Python 3.9+.** No GPU and no Windows apps are needed, voices included.
- **Voice models:** the first render downloads the Piper voices it needs from Hugging Face, about 63 MB each (three for the default cast). They're stored in `.cache/piper/`. On a machine that starts fresh every run, set the environment variable `STICKMAN_CACHE` to a folder that persists between runs, so the voices download only once.
- **Fonts:** Windows uses Comic Sans, Arial and Impact. On Linux, install DejaVu or Liberation fonts for nicer text (`apt-get install fonts-dejavu-core`). Without them, Pillow's built-in font is used.

## Run

```bash
python -m stickman check  story.json                     # validate; exit code 1 + list of problems if invalid
python -m stickman render story.json -o out/story.mp4      # voices included
python -m stickman lines  story.json -o out/story.lines.json   # spoken lines with start/end times
```

Useful render flags: `--draft` (fast preview), `--no-sfx`, `--from S --to S`, `--workers N`.

## Input

A JSON script with characters, scenes and events. The full format is in [README.md](README.md). Complete working examples:
- [examples/the_last_slice.json](examples/the_last_slice.json) (≈91 s, three characters, four scenes)
- [examples/showcase.json](examples/showcase.json) (≈25 s, fight with knockout, camera moves)
- [examples/showcase_reel.json](examples/showcase_reel.json) (the same, as a vertical Reel with a hook header)

The repo does not take a bare text prompt. The agent writes the JSON script itself; `check` reports any mistakes so it can fix them before rendering.

## Output

An H.264/AAC MP4 at the script's `width`×`height` (default 1280×720, 30 fps).

- **Included:** animation, **voices with lip-sync**, speech, thought and shout bubbles with the dialogue text, narrator voice and subtitles, title cards, and sound effects (punches, falls, pops…).
- **Voices:** Piper neural text-to-speech, free and offline, on Linux and Windows. Pick each character's voice with `"voice"` in `characters`: `"male"`/`"David"` = American male (en_US-ryan), `"female"`/`"Zira"` = American female (en_US-amy), `"Hazel"` = British female (en_GB-alba, the default narrator voice). Any Piper voice id also works, e.g. `"en_US-joe-medium"` or `"en_GB-northern_english_male-medium"`. Make same-voice characters sound different with `"pitch"` (0.8–1.2) and `"rate"` (-2..3).
- **Using your own voices instead (optional):** render with `--no-tts`, then `lines` gives every line's `start`/`end`/`who`/`text`. Generate one clip per line, place each at its `start`, and mix the result onto the MP4 with ffmpeg. If a clip is longer than its slot, add `"dur": <seconds>` to that event and re-render; the bubble stays up for that long.

## Keys and costs

None for rendering. The only paid feature is the optional `generate`/`make` prompt mode, which calls the Claude API and needs `ANTHROPIC_API_KEY`. Automated agents should write scripts themselves and leave that mode alone.

## Vertical Reels / Shorts (9:16)

```bash
python -m stickman render story.json --format vertical -o out/reel.mp4   # 1080x1920, with voices
```

Or put `"width": 1080, "height": 1920` in the script; see [examples/showcase_reel.json](examples/showcase_reel.json).

- **The same script works in both shapes.** Positions are always written on the 1280-wide stage. In vertical, an automatic camera keeps whoever is on stage in frame and zooms in on them, with the ground about 70% of the way down, so the figures fill a quarter of the frame or more.
- **Keep the characters close in Reels.** Two characters talking should stand 150–300 px apart. Wider gaps make the camera zoom out, and the figures get smaller.
- **Explicit camera events still apply.** `zoom` multiplies the automatic zoom, and `x`/`follow`/`focus` override where it points.
- **`"header": "HOOK TEXT"`** (script-wide, or per scene) pins a bold hook line to the top of the frame.
- **Bubbles, subtitles and titles scale up for phone screens.** Subtitles sit above the bottom 20% of the frame, clear of the Reels caption area.
- **Other shapes:** `--format square` (1080×1080) and `--format hd` (1920×1080) are also available.

## Known limits

- The figures are drawn in side view, so a head shake moves the eyes rather than turning the head.
