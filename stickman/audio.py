"""Voices (Piper neural TTS or Windows SAPI), procedural sound effects and the final mix."""
import hashlib
import json
import os
import re
import subprocess
import wave

import numpy as np

RATE = 44100
ENV_RATE = 50  # mouth-envelope samples per second

PS_SCRIPT = r"""
param([string]$jobs)
Add-Type -AssemblyName System.Speech
$list = Get-Content -Raw -Encoding UTF8 $jobs | ConvertFrom-Json
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(22050, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($j in $list) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  try {
    if ($j.voice -eq 'female') { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female) }
    elseif ($j.voice -eq 'male') { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Male) }
    elseif ($j.voice) {
      $match = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Name -like ('*' + $j.voice + '*') } | Select-Object -First 1
      if ($match) { $s.SelectVoice($match.VoiceInfo.Name) }
    }
  } catch {}
  $s.Rate = [int]$j.rate
  $s.SetOutputToWaveFile($j.path, $fmt)
  $s.Speak([string]$j.text)
  $s.Dispose()
}
"""


def cache_dir():
    d = os.environ.get("STICKMAN_CACHE") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".cache")
    os.makedirs(os.path.join(d, "tts"), exist_ok=True)
    return d


# Voice backends: "piper" (free neural voices, any OS) or "sapi" (Windows built-in).
BACKEND = None
PIPER_DEFAULT = "en_US-ryan-medium"
PIPER_MAP = {  # character voice names -> Piper voices
    "": PIPER_DEFAULT, "male": PIPER_DEFAULT, "david": PIPER_DEFAULT,
    "female": "en_US-amy-medium", "zira": "en_US-amy-medium",
    "hazel": "en_GB-alba-medium", "narrator": "en_GB-alba-medium",
}
PIPER_PATTERN = re.compile(r"^[a-z]{2,3}_[A-Z]{2}-[^-]+-(x_low|low|medium|high)$")


def piper_voice(name):
    """Map a script voice name to a Piper voice id (a full id like en_US-joe-medium is used as is)."""
    name = (name or "").strip()
    if PIPER_PATTERN.match(name):
        return name
    return PIPER_MAP.get(name.lower(), PIPER_DEFAULT)


def choose_backend(pref="auto"):
    if pref in ("none", None):
        return None
    if pref in ("auto", "piper"):
        try:
            import piper  # noqa: F401
            return "piper"
        except ImportError:
            if pref == "piper":
                raise SystemExit("Piper is not installed: pip install piper-tts")
    if pref in ("auto", "sapi") and os.name == "nt":
        return "sapi"
    return None


def _key_file(key):
    h = hashlib.sha1(repr((BACKEND,) + tuple(key)).encode("utf8")).hexdigest()[:20]
    return os.path.join(cache_dir(), "tts", h + ".wav")


def _clean(text):
    text = re.sub(r"[*_~#<>\[\]{}]", "", str(text))
    return text.replace("...", ", ").strip() or "hmm"


def synthesize(keys, log=print):
    """Generate missing wav files for all speech keys with the active backend."""
    jobs = []
    seen = set()
    for key in keys:
        path = _key_file(key)
        if key in seen or os.path.exists(path):
            continue
        seen.add(key)
        text, voice, rate, pitch, kind = key
        if kind == "shout":
            rate = rate + 1
        jobs.append({"text": _clean(text), "path": path + ".raw.wav", "voice": voice or "", "rate": max(-10, min(10, rate))})
    if not jobs:
        return
    log(f"  synthesizing {len(jobs)} voice line(s) with {BACKEND}...")
    if BACKEND == "piper":
        _synth_piper(jobs, log)
    else:
        _synth_sapi(jobs)
    for key in keys:
        path = _key_file(key)
        raw = path + ".raw.wav"
        if os.path.exists(raw):
            data = _read_wav(raw)
            pitch = key[3]
            if abs(pitch - 1.0) > 1e-3:
                data = _resample(data, 1.0 / pitch)
            data = _trim(data)
            _write_wav(path, data)
            os.remove(raw)


def _synth_sapi(jobs):
    d = cache_dir()
    job_file = os.path.join(d, "jobs.json")
    ps_file = os.path.join(d, "tts.ps1")
    with open(job_file, "w", encoding="utf8") as fh:
        json.dump(jobs, fh, ensure_ascii=False)
    with open(ps_file, "w", encoding="utf8") as fh:
        fh.write(PS_SCRIPT)
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps_file, job_file],
                   check=True, capture_output=True)


def _synth_piper(jobs, log):
    from pathlib import Path

    from piper import PiperVoice
    from piper.config import SynthesisConfig
    from piper.download_voices import download_voice

    vdir = Path(cache_dir()) / "piper"
    vdir.mkdir(parents=True, exist_ok=True)
    loaded = {}
    for j in jobs:
        name = piper_voice(j["voice"])
        if name not in loaded:
            model = vdir / f"{name}.onnx"
            if not model.exists():
                log(f"  downloading Piper voice {name} (one time, ~63 MB)...")
                download_voice(name, vdir)
            loaded[name] = PiperVoice.load(model)
        cfg = SynthesisConfig(length_scale=1.0 / (1.0 + 0.08 * j["rate"]))
        with wave.open(j["path"], "wb") as w:
            loaded[name].synthesize_wav(j["text"], w, syn_config=cfg)


def _read_wav(path):
    with wave.open(path, "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        ch = w.getnchannels()
        raw = w.readframes(n)
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != RATE:
        a = _resample(a, RATE / sr)
    return a


def _write_wav(path, data):
    d = np.clip(data, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((d * 32767).astype(np.int16).tobytes())


def _resample(a, factor):
    n = max(1, int(len(a) * factor))
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


def _trim(a, thr=0.01):
    idx = np.where(np.abs(a) > thr)[0]
    if len(idx) == 0:
        return a
    s = max(0, idx[0] - int(0.03 * RATE))
    e = min(len(a), idx[-1] + int(0.08 * RATE))
    return a[s:e]


def envelope(a):
    hop = RATE // ENV_RATE
    n = len(a) // hop + 1
    env = np.zeros(n, dtype=np.float32)
    for i in range(n):
        seg = a[i * hop:(i + 1) * hop]
        if len(seg):
            env[i] = float(np.sqrt(np.mean(seg * seg)))
    ref = np.percentile(env, 90) if np.any(env > 0) else 1.0
    env = np.clip(env / max(ref, 1e-4), 0, 1)
    env[env < 0.12] = 0
    # light smoothing
    sm = np.convolve(env, np.ones(3) / 3, mode="same")
    return [round(float(v), 3) for v in sm]


def prepare_speech(keys, log=print, engine="auto"):
    """Returns dict key -> (seconds, envelope, ENV_RATE). Empty if no voice backend is available."""
    global BACKEND
    BACKEND = choose_backend(engine)
    if not keys:
        return {}
    if BACKEND is None:
        if engine != "none":
            log("  (no voice engine available - install piper-tts; rendering without voices)")
        return {}
    try:
        synthesize(keys, log)
    except Exception as e:  # pragma: no cover
        log(f"  TTS failed ({e}); rendering without voices")
        return {}
    out = {}
    for key in keys:
        p = _key_file(key)
        if os.path.exists(p):
            a = _read_wav(p)
            out[key] = (len(a) / RATE, envelope(a), ENV_RATE)
    return out


# ---------------------------------------------------------------------------
# Procedural sound effects
# ---------------------------------------------------------------------------

def _t(sec):
    return np.arange(int(sec * RATE)) / RATE


def _noise(n, seed=1):
    return np.random.default_rng(seed).uniform(-1, 1, n).astype(np.float32)


def _lowpass(a, k):
    return np.convolve(a, np.ones(k) / k, mode="same")


def sfx(name):
    if name == "hit":
        t = _t(0.28)
        f = 160 * np.exp(-t * 12) + 45
        thump = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 14)
        crack = _lowpass(_noise(len(t), 2), 3) * np.exp(-t * 40)
        return 0.9 * thump + 0.6 * crack
    if name == "thud":
        t = _t(0.4)
        f = 90 * np.exp(-t * 6) + 35
        return 1.0 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 9) + 0.3 * _lowpass(_noise(len(t), 3), 25) * np.exp(-t * 20)
    if name == "boing":
        t = _t(0.45)
        f = 180 + 380 * (1 - np.exp(-t * 9)) + 40 * np.sin(2 * np.pi * 14 * t)
        return 0.5 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 5)
    if name in ("whoosh", "swoosh"):
        t = _t(0.4)
        env = np.sin(np.pi * t / 0.4) ** 2
        return 0.6 * _lowpass(_noise(len(t), 4), 9) * env
    if name == "clap":
        out = np.zeros(int(1.6 * RATE), dtype=np.float32)
        for i in range(4):
            s = int((0.05 + i * 0.393) * RATE)
            t = _t(0.06)
            burst = _lowpass(_noise(len(t), 10 + i), 2) * np.exp(-t * 70)
            out[s:s + len(burst)] += burst[: len(out) - s]
        return 0.7 * out
    if name == "pop":
        t = _t(0.09)
        f = 500 + 900 * t / 0.09
        return 0.45 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 35)
    if name == "ding":
        t = _t(1.2)
        return 0.35 * (np.sin(2 * np.pi * 1318 * t) + 0.5 * np.sin(2 * np.pi * 2637 * t)) * np.exp(-t * 4)
    if name == "boom":
        t = _t(0.9)
        f = 70 * np.exp(-t * 3) + 28
        return 1.0 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 4) + 0.5 * _lowpass(_noise(len(t), 5), 40) * np.exp(-t * 5)
    if name == "step":
        t = _t(0.08)
        return 0.25 * _lowpass(_noise(len(t), 6), 12) * np.exp(-t * 60)
    if name == "tada":
        out = []
        for fr, d in ((523, 0.12), (659, 0.12), (784, 0.5)):
            t = _t(d)
            out.append(0.3 * (np.sign(np.sin(2 * np.pi * fr * t)) * 0.3 + np.sin(2 * np.pi * fr * t)) * np.exp(-t * 3))
        return np.concatenate(out)
    if name == "sad":
        out = []
        for fr, d in ((392, 0.35), (370, 0.35), (349, 0.35), (330, 0.9)):
            t = _t(d)
            out.append(0.3 * np.sin(2 * np.pi * fr * t * (1 + 0.004 * np.sin(2 * np.pi * 6 * t))) * np.minimum(1, (d - t) * 8))
        return np.concatenate(out)
    if name == "slip":
        t = _t(0.5)
        f = 900 - 700 * t / 0.5
        return 0.35 * np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t * 2)
    raise KeyError(f"unknown sfx '{name}'")


SFX_NAMES = ["hit", "thud", "boing", "whoosh", "clap", "pop", "ding", "boom", "step", "tada", "sad", "slip"]
FX_SFX = {"exclaim": "pop", "question": "pop", "lightbulb": "ding", "pow": "hit", "bam": "hit", "sparkle": "ding"}


def mix(movie, path, voices=True, effects=True, log=print):
    total = int(movie.duration * RATE) + RATE
    buf = np.zeros(total, dtype=np.float32)
    cache = {}

    def add(at, clip, gain):
        s = int(at * RATE)
        if s >= total or s < 0:
            return
        e = min(total, s + len(clip))
        buf[s:e] += clip[: e - s] * gain

    n_v = n_s = 0
    for sc in movie.scenes:
        if voices:
            for t, key, gain in sc.voices:
                p = _key_file(key)
                if os.path.exists(p):
                    if p not in cache:
                        cache[p] = _read_wav(p)
                    add(sc.start + t, cache[p], 0.9 * gain)
                    n_v += 1
        if effects:
            for t, name in sc.sfx:
                if name not in cache:
                    try:
                        cache[name] = sfx(name).astype(np.float32)
                    except KeyError as e:
                        log(f"  warning: {e}")
                        cache[name] = np.zeros(1, dtype=np.float32)
                add(sc.start + t, cache[name], 0.55)
                n_s += 1
    peak = float(np.max(np.abs(buf))) if len(buf) else 0
    if peak > 0.95:
        buf = np.tanh(buf / peak * 1.4) / np.tanh(1.4) * 0.95
    _write_wav(path, buf)
    log(f"  audio: {n_v} voice clip(s), {n_s} sound effect(s)")
    return n_v + n_s > 0
