"""Command line interface: python -m stickman <command> ..."""
import argparse
import json
import os
import sys

from . import actions as A
from . import audio
from .render import Renderer, render_video
from .skeleton import Style
from .timeline import build, collect_lines
from .world import FX_DUR, PRESETS, PROPS


def load_script(path):
    with open(path, encoding="utf8") as fh:
        return json.load(fh)


FORMATS = {"landscape": (1280, 720), "hd": (1920, 1080), "vertical": (1080, 1920), "square": (1080, 1080)}


def prepare(path, tts=True, log=print, fmt=None, engine="auto"):
    script = load_script(path)
    if fmt:
        script["width"], script["height"] = FORMATS[fmt]
    speech = {}
    if tts:
        speech = audio.prepare_speech(collect_lines(script), log, engine=engine)
    movie = build(script, speech)
    return script, movie, speech


def cmd_render(a):
    base = os.path.splitext(os.path.basename(a.script))[0]
    out = a.output or os.path.join("out", base + ".mp4")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    print(f"[1/3] building timeline from {a.script}")
    script, movie, speech = prepare(a.script, tts=not a.no_tts, fmt=a.format, engine=a.voices)
    if a.fps:
        movie.fps = a.fps
    print(f"      {len(movie.scenes)} scenes, {movie.duration:.1f}s at {movie.W}x{movie.H} {movie.fps}fps")
    wav = None
    if not (a.no_tts and a.no_sfx):
        print("[2/3] mixing audio")
        wav = os.path.join(audio.cache_dir(), base + "_mix.wav")
        if not audio.mix(movie, wav, voices=not a.no_tts, effects=not a.no_sfx):
            wav = None
    music = script.get("music")
    if music and not os.path.isabs(music):
        music = os.path.join(os.path.dirname(os.path.abspath(a.script)), music)
    if music and not os.path.exists(music):
        print(f"      music file not found: {music} (skipping)")
        music = None
    ss = 1 if a.draft else a.ss
    workers = a.workers or max(1, min(8, (os.cpu_count() or 2) - 1))
    print(f"[3/3] rendering video (supersample x{ss}, {workers} worker(s))")
    render_video(movie, out, ss=ss, workers=workers, audio=wav, music=music,
                 music_volume=float(script.get("music_volume", 0.18)),
                 t0=a.start or 0.0, t1=a.end, crf=a.crf)


def cmd_still(a):
    _, movie, _ = prepare(a.script, tts=not a.no_tts, fmt=a.format)
    img = Renderer(movie, a.ss).frame(a.time)
    out = a.output or "still.png"
    img.save(out)
    print(f"saved {out}")


def cmd_sheet(a):
    from PIL import Image, ImageDraw
    from .paint import font
    _, movie, _ = prepare(a.script, tts=not a.no_tts, fmt=a.format)
    r = Renderer(movie, 1)
    times = []
    t = a.every / 2
    while t < movie.duration:
        times.append(t)
        t += a.every
    cols = a.cols
    tw = movie.W // 3
    th = movie.H // 3
    rows = (len(times) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * th), (30, 30, 30))
    d = ImageDraw.Draw(sheet)
    for i, t in enumerate(times):
        im = r.frame(t).resize((tw, th), Image.BILINEAR)
        x, y = (i % cols) * tw, (i // cols) * th
        sheet.paste(im, (x, y))
        d.text((x + 6, y + 4), f"{t:.1f}s", fill=(255, 0, 0), font=font("bold", 16))
    out = a.output or "sheet.png"
    sheet.save(out)
    print(f"saved {out} ({len(times)} frames)")


def cmd_info(a):
    _, movie, speech = prepare(a.script, tts=not a.no_tts)
    print(f"{movie.meta.get('title') or a.script}: {movie.duration:.1f}s, {len(movie.scenes)} scenes")
    for i, s in enumerate(movie.scenes, 1):
        label = s.title["text"] if s.kind == "title" else (s.bg if isinstance(s.bg, str) else s.bg.get("preset"))
        print(f"  {i:2d}. {s.start:6.1f}s  +{s.duration:5.1f}s  {s.kind:5s}  {label}  "
              f"cast={','.join(s.tracks) or '-'}  lines={len(s.bubbles)}")


def cmd_list(a):
    acts = sorted(k for k in A.ACTIONS if not k.startswith(("idle", "talk")))
    print("actions:     ", ", ".join(acts))
    print("aliases:     ", ", ".join(f"{k}->{v}" for k, v in sorted(A.ALIASES.items())))
    print("moods:        neutral, happy, sad, angry, surprised, scared, worried, laugh, love, cry, dizzy, blush")
    print("fx:          ", ", ".join(sorted(FX_DUR)))
    print("sfx:         ", ", ".join(audio.SFX_NAMES))
    print("backgrounds: ", ", ".join(PRESETS))
    print("props:       ", ", ".join(sorted(PROPS)))
    print("accessories:  tophat, cap, crown, bow, spiky_hair, long_hair, ponytail, glasses, sunglasses, beard, mustache, headband, tie, cape")
    print("hold:         sword, phone, cup, balloon, pizza, flower, umbrella, briefcase, ball, book, gift, torch, sign:TEXT  (add :#color)")


def cmd_lines(a):
    """Export every spoken line with its start/end time (for adding an external voice track)."""
    _, movie, _ = prepare(a.script, tts=not a.no_tts, engine=a.voices)
    out = []
    for sc in movie.scenes:
        for b in sc.bubbles:
            out.append({"start": round(sc.start + b["start"], 3), "end": round(sc.start + b["end"], 3),
                        "who": b["who"], "kind": b["style"], "text": b["text"]})
        for s, e, text in sc.captions:
            if any(text == v[1][0] for v in sc.voices):  # narrator lines
                out.append({"start": round(sc.start + s, 3), "end": round(sc.start + e, 3),
                            "who": "narrator", "kind": "narrate", "text": text})
        if sc.kind == "title":
            for t, key, _ in sc.voices:
                out.append({"start": round(sc.start + t, 3), "end": None, "who": "narrator", "kind": "narrate", "text": key[0]})
    out.sort(key=lambda d: d["start"])
    data = {"duration": round(movie.duration, 3), "lines": out}
    if a.output:
        with open(a.output, "w", encoding="utf8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
        print(f"saved {a.output} ({len(out)} lines)")
    else:
        print(json.dumps(data, indent=2, ensure_ascii=False))


def cmd_check(a):
    from .validate import validate
    problems = validate(load_script(a.script))
    if problems:
        print(f"{len(problems)} problem(s):")
        for p in problems:
            print("  -", p)
        sys.exit(1)
    print("script OK")


def _generate(a):
    from .generate import generate, save
    print(f"[gen] {a.prompt!r} (~{a.duration}s, {a.model})")
    script = generate(a.prompt, duration=a.duration, model=a.model, effort=a.effort)
    path = save(script, a.prompt, a.output if getattr(a, "cmd", "") == "generate" else a.script_out)
    print(f"[gen] saved script -> {path}  ('{script.get('title', '')}')")
    return path


def cmd_generate(a):
    path = _generate(a)
    print(f"Render it with:  python -m stickman render \"{path}\"")


def cmd_make(a):
    path = _generate(a)
    a.script = path
    cmd_render(a)


def _format_arg(p):
    p.add_argument("--format", choices=sorted(FORMATS),
                   help="output frame: landscape 1280x720, hd 1920x1080, vertical 1080x1920 (Reels/Shorts), "
                        "square 1080x1080; overrides the script's width/height")


def _voices_arg(p):
    p.add_argument("--voices", default="auto", choices=["auto", "piper", "sapi"],
                   help="voice engine: piper (free neural voices, any OS), sapi (Windows built-in); "
                        "auto = piper if installed, else sapi on Windows")


def _render_args(r):
    _format_arg(r)
    _voices_arg(r)
    r.add_argument("--draft", action="store_true", help="fast preview quality (no supersampling)")
    r.add_argument("--ss", type=int, default=2, help="supersampling factor (default 2)")
    r.add_argument("--workers", type=int, default=0, help="parallel render processes (default: cpu-1)")
    r.add_argument("--fps", type=int)
    r.add_argument("--crf", type=int, default=20)
    r.add_argument("--no-tts", action="store_true", help="no voices")
    r.add_argument("--no-sfx", action="store_true", help="no sound effects")
    r.add_argument("--from", dest="start", type=float, help="render from this time (s)")
    r.add_argument("--to", dest="end", type=float, help="render up to this time (s)")


def _gen_args(g):
    from .generate import DEFAULT_MODEL
    g.add_argument("prompt", help="story idea, e.g. \"a cat and a dog compete in a cooking show\"")
    g.add_argument("-d", "--duration", type=int, default=90, help="target length in seconds (default 90)")
    g.add_argument("--model", default=DEFAULT_MODEL)
    g.add_argument("--effort", default="high", choices=["low", "medium", "high", "xhigh", "max"])


def main(argv=None):
    p = argparse.ArgumentParser(prog="stickman", description="Script-driven stick figure animation engine")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("render", help="render a script to MP4")
    r.add_argument("script")
    r.add_argument("-o", "--output")
    _render_args(r)
    r.set_defaults(fn=cmd_render)

    g = sub.add_parser("generate", help="write a story script from a one-line idea (uses Claude)")
    _gen_args(g)
    g.add_argument("-o", "--output", help="script path (default stories/<title>.json)")
    g.set_defaults(fn=cmd_generate)

    mk = sub.add_parser("make", help="idea -> script -> MP4 in one step (uses Claude)")
    _gen_args(mk)
    mk.add_argument("-o", "--output", help="video path (default out/<title>.mp4)")
    mk.add_argument("--script-out", help="script path (default stories/<title>.json)")
    _render_args(mk)
    mk.set_defaults(fn=cmd_make)

    ln = sub.add_parser("lines", help="export spoken lines with timings (JSON) for an external voice track")
    ln.add_argument("script")
    ln.add_argument("-o", "--output")
    ln.add_argument("--no-tts", action="store_true", help="use reading-time estimates instead of real voice lengths")
    _voices_arg(ln)
    ln.set_defaults(fn=cmd_lines)

    ck = sub.add_parser("check", help="validate a script without rendering")
    ck.add_argument("script")
    ck.set_defaults(fn=cmd_check)

    s = sub.add_parser("still", help="render one frame to PNG")
    s.add_argument("script")
    s.add_argument("-t", "--time", type=float, default=0.0)
    s.add_argument("-o", "--output")
    s.add_argument("--ss", type=int, default=2)
    s.add_argument("--no-tts", action="store_true")
    _format_arg(s)
    s.set_defaults(fn=cmd_still)

    c = sub.add_parser("sheet", help="contact sheet of frames for a quick review")
    c.add_argument("script")
    c.add_argument("-o", "--output")
    c.add_argument("--every", type=float, default=3.0)
    c.add_argument("--cols", type=int, default=5)
    c.add_argument("--no-tts", action="store_true")
    _format_arg(c)
    c.set_defaults(fn=cmd_sheet)

    i = sub.add_parser("info", help="print the scene timeline")
    i.add_argument("script")
    i.add_argument("--no-tts", action="store_true")
    i.set_defaults(fn=cmd_info)

    l = sub.add_parser("list", help="list actions, moods, effects, props...")
    l.set_defaults(fn=cmd_list)

    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
