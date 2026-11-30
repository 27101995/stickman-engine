# Using the engine from an automated agent

This note is for an agent (or script) that clones this repo and renders videos on its own, for example in a Linux cloud environment.

## Setup (Linux or Windows)

```bash
git clone <this repo> stickman-engine && cd stickman-engine
python3 -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt                     # Pillow, numpy, imageio-ffmpeg (+ anthropic, optional)
```

- **ffmpeg:** taken from PATH if present, otherwise the `imageio-ffmpeg` package supplies its own binary.
- **Python 3.9+.** No GPU and no Windows apps are needed for rendering.
- **Fonts:** Windows uses Comic Sans, Arial and Impact. On Linux, install DejaVu or Liberation fonts for nicer text (`apt-get install fonts-dejavu-core`). Without them, Pillow's built-in font is used.

## Run

```bash
python -m stickman check  story.json                     # validate; exit code 1 + list of problems if invalid
python -m stickman render story.json -o out/story.mp4 --no-tts
python -m stickman lines  story.json -o out/story.lines.json --no-tts   # spoken lines with start/end times
```

Useful render flags: `--draft` (fast preview), `--no-sfx`, `--from S --to S`, `--workers N`.

## Input

A JSON script with characters, scenes and events. The full format is in [README.md](README.md). Complete working examples:
- [examples/the_last_slice.json](examples/the_last_slice.json) (≈91 s, three characters, four scenes)
- [examples/showcase.json](examples/showcase.json) (≈25 s, fight with knockout, camera moves)

The repo does not take a bare text prompt. The agent writes the JSON script itself; `check` reports any mistakes so it can fix them before rendering.

## Output

An H.264/AAC MP4 at the script's `width`×`height` (default 1280×720, 30 fps).

- **Included:** animation, speech, thought and shout bubbles with the dialogue text, narrator subtitles, title cards, and sound effects (punches, falls, pops…).
- **Voices:** generated with Windows built-in text-to-speech, so they only work when rendering on Windows. On Linux, pass `--no-tts`. Bubbles and mouth movement still play, and line lengths come from reading-time estimates.
- **Adding your own voice track:** render with `--no-tts`, then `lines` gives every line's `start`/`end`/`who`/`text` in the video's timeline. Generate one clip per line, place each at its `start`, and mix the result onto the MP4 with ffmpeg. If a clip is longer than its slot, add `"dur": <seconds>` to that event and re-render; the bubble stays up for that long.

## Keys and costs

None for rendering. The only paid feature is the optional `generate`/`make` prompt mode, which calls the Claude API and needs `ANTHROPIC_API_KEY`. Automated agents should write scripts themselves and leave that mode alone.

## Known limits

- **Vertical 9:16 (Reels/Shorts) is not tuned yet.** Setting `"width": 1080, "height": 1920` renders, but the stage was designed for landscape, so the characters come out small at the bottom of a mostly empty frame. Until a vertical mode exists, render landscape, or crop a 9:16 window from a 1080p render with ffmpeg (`crop=ih*9/16:ih`), keeping the action near the centre.
- The figures are drawn in side view, so a head shake moves the eyes rather than turning the head.
