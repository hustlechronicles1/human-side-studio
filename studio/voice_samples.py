"""Render the same dramatic lines in several voices so they can be compared by ear.

Usage:  python -m studio.voice_samples <chatterbox-venv-python>
Writes out/samples/*.mp3
"""
import json
import subprocess
import sys

import numpy as np
import soundfile as sf

from . import config, voice

FEMALE = [
    "My boyfriend's phone lit up at one A.M.",
    "The caller ID just said... Mechanic.",
    "[sigh] Nobody's mechanic calls at one in the morning.",
    "So I picked up.",
    "And a woman whispered, 'Babe... are you home yet?'",
    "[gasp] I didn't say a word.",
]
MALE = [l.replace("boyfriend", "girlfriend").replace("a woman whispered", "a man whispered") for l in FEMALE]
REF_TEXT = ("I never thought a single message could change everything. But that night, sitting in the dark, "
            "I read it again and again, and I finally understood what had been happening all along.")

VARIANTS = [
    # name, engine, ref voice (kokoro id or None), exaggeration, cfg, lines
    ("A-current-kokoro", "kokoro", "af_heart", 0, 0, FEMALE),
    ("B-chatterbox-dramatic", "standard", None, 0.8, 0.3, FEMALE),
    ("C-turbo-with-sighs", "turbo", None, 0, 0, FEMALE),
    ("D-chatterbox-channel-voice", "standard", "af_heart", 0.75, 0.3, FEMALE),
    ("E-chatterbox-male", "standard", "am_michael", 0.75, 0.3, MALE),
    ("F-turbo-male-with-sighs", "turbo", "am_michael", 0, 0, MALE),
]


def kokoro_lines(lines, voice_id, out_dir):
    engine = voice._engine()
    paths = []
    for i, text in enumerate(lines):
        clean = voice.TAG.sub("", text) if hasattr(voice, "TAG") else text
        clean = clean.replace("[sigh] ", "").replace("[gasp] ", "")
        samples, sr = engine.create(clean, voice=voice_id, speed=1.0, lang="en-us")
        p = out_dir / f"k-{voice_id}-{i:02d}.wav"
        sf.write(p, samples, sr)
        paths.append(p)
    return paths


def join(paths, out_mp3, gap=0.35):
    chunks, sr = [], 24000
    for p in paths:
        data, sr = sf.read(p, dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        chunks += [data, np.zeros(int(gap * sr), np.float32)]
    wav = out_mp3.with_suffix(".wav")
    sf.write(wav, np.concatenate(chunks), sr)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-15:TP=-1.5",
                    "-b:a", "160k", str(out_mp3)], check=True)
    wav.unlink()


def main(cb_python):
    out = config.OUT_DIR / "samples"
    work = out / "work"
    work.mkdir(parents=True, exist_ok=True)
    refs = {}
    for vid in {v[2] for v in VARIANTS if v[2]}:
        samples, sr = voice._engine().create(REF_TEXT, voice=vid, speed=0.95, lang="en-us")
        refs[vid] = work / f"ref-{vid}.wav"
        sf.write(refs[vid], samples, sr)

    for name, engine, ref, ex, cfg, lines in VARIANTS:
        print(f"== {name}", flush=True)
        if engine == "kokoro":
            paths = kokoro_lines(lines, ref, work)
        else:
            paths = [work / f"{name}-{i:02d}.wav" for i in range(len(lines))]
            job = {"engine": engine, "ref": str(refs[ref]) if ref else None, "exaggeration": ex, "cfg": cfg,
                   "lines": [{"text": t, "out": str(p)} for t, p in zip(lines, paths)]}
            jp = work / f"{name}.json"
            jp.write_text(json.dumps(job))
            subprocess.run([cb_python, "studio/voice_cb.py", str(jp)], check=True)
        join(paths, out / f"{name}.mp3")
    print("done", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
