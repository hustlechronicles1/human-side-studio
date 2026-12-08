"""Narration with Kokoro (open-weight, Apache-2.0, runs on CPU)."""
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

import numpy as np
import soundfile as sf

from . import config

_kokoro = None


def ensure_models():
    config.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for path in (config.KOKORO_MODEL, config.KOKORO_VOICES):
        if not path.exists() or path.stat().st_size < 1_000_000:
            print(f"Downloading {path.name} ...", flush=True)
            urllib.request.urlretrieve(config.KOKORO_URL + path.name, path)


def _engine():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        ensure_models()
        _kokoro = Kokoro(str(config.KOKORO_MODEL), str(config.KOKORO_VOICES))
    return _kokoro


def _trim(samples, sr, threshold=0.004):
    """Cut leading/trailing near-silence so scene timing is tight."""
    idx = np.where(np.abs(samples) > threshold)[0]
    if len(idx) == 0:
        return samples
    start = max(0, idx[0] - int(0.03 * sr))
    end = min(len(samples), idx[-1] + int(0.08 * sr))
    return samples[start:end]


TAGS = re.compile(r"\[(clear throat|sigh|shush|cough|groan|sniff|gasp|chuckle|laugh)\]\s*", re.I)
REF_TEXT = ("I never thought a single message could change everything. But that night, sitting in the dark, "
            "I read it again and again, and I finally understood what had been happening all along.")


def _read_mono(path):
    data, sr = sf.read(path, dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != 24000:                                   # keep one sample rate across engines
        out = Path(str(path) + ".24k.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-ar", "24000", "-ac", "1", str(out)],
                       check=True)
        data, sr = sf.read(out, dtype="float32")
    return data, sr


def _tempo(path, speed):
    if abs(speed - 1.0) < 0.01:
        return path
    out = Path(str(path) + f".x{speed:.2f}.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-filter:a", f"atempo={speed:.3f}", str(out)],
                   check=True)
    return out


def _chatterbox(scenes, engine, style, workdir):
    """Expressive narration via the Chatterbox worker (separate virtualenv). Returns per-scene wav paths."""
    style = style or {}
    ref = style.get("ref")
    if ref and not ref.endswith(".wav"):              # a Kokoro voice id: make a reference clip to clone
        samples, sr = _engine().create(REF_TEXT, voice=ref, speed=0.95, lang="en-us")
        ref_path = workdir / f"ref-{ref}.wav"
        sf.write(ref_path, samples, sr)
        ref = str(ref_path)
    outs = [workdir / f"line-{i:02d}.wav" for i in range(len(scenes))]
    job = {"engine": engine, "ref": ref, "exaggeration": style.get("exaggeration", 0.7),
           "cfg": style.get("cfg", 0.3), "temperature": style.get("temperature", 0.8),
           "lines": [{"text": sc.get("say") or sc["text"], "out": str(o)} for sc, o in zip(scenes, outs)]}
    job_path = workdir / "voice-job.json"
    job_path.write_text(json.dumps(job))
    py = os.environ.get("CHATTERBOX_PYTHON", ".cbvenv/bin/python")
    worker = Path(__file__).with_name("voice_cb.py")
    subprocess.run([py, str(worker), str(job_path)], check=True)
    return outs


def narrate(scenes, voice, speed, workdir, engine="kokoro", style=None):
    """Synthesize each scene. Returns (narration_wav_path, [scene_durations], [speech_durations])."""
    chunks, durations, speech = [], [], []
    sr = 24000
    paths = _chatterbox(scenes, engine, style, workdir) if engine in ("turbo", "standard") else None
    for i, scene in enumerate(scenes):
        if paths:
            samples, sr = _read_mono(_tempo(paths[i], speed))
        else:
            text = TAGS.sub("", scene.get("say") or scene["text"])
            samples, sr = _engine().create(text, voice=voice, speed=speed, lang="en-us")
        samples = _trim(np.asarray(samples, dtype=np.float32), sr)
        pause = scene.get("pause", config.SCENE_PAUSE)
        padded = np.concatenate([samples, np.zeros(int(pause * sr), dtype=np.float32)])
        chunks.append(padded)
        speech.append(len(samples) / sr)
        durations.append(len(padded) / sr)
        print(f"  voice {i + 1}/{len(scenes)}: {speech[-1]:.2f}s", flush=True)
    tail = np.zeros(int(config.END_TAIL * sr), dtype=np.float32)
    audio = np.concatenate(chunks + [tail])
    path = workdir / "narration.wav"
    sf.write(path, audio, sr)
    return path, durations, speech
