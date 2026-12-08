"""Chatterbox narration worker (MIT-licensed, expressive). Runs in its own virtualenv because of its heavy
torch dependencies; studio.voice calls it as a subprocess.

Usage:  <venv>/bin/python studio/voice_cb.py job.json
job = {
  "engine": "turbo" | "standard",      # turbo: understands [sigh] [gasp] [laugh] [chuckle] ...; standard: emotion dial
  "ref": "path/to/voice.wav" | null,   # voice to clone (>= ~10 s); null = the model's built-in voice
  "exaggeration": 0.7, "cfg": 0.3,     # standard engine only
  "temperature": 0.8,
  "lines": [{"text": "...", "out": "/abs/path/line-00.wav"}]
}
"""
import json
import os
import re
import sys
import time

import torch
import torchaudio as ta

torch.set_num_threads(max(1, os.cpu_count() or 1))
TAG = re.compile(r"\[(clear throat|sigh|shush|cough|groan|sniff|gasp|chuckle|laugh)\]\s*", re.I)


NUM = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four", "5": "five", "6": "six", "7": "seven",
       "8": "eight", "9": "nine"}


def _words(text):
    text = TAG.sub("", text).lower().replace("'", "")
    return [NUM.get(w, w) for w in re.findall(r"[a-z]+|\d", text)]


def _asr():
    """Small speech-to-text model used to check every line says what the script says (None if unavailable)."""
    try:
        from transformers import pipeline
        return pipeline("automatic-speech-recognition", model="openai/whisper-base.en", device="cpu")
    except Exception as e:                                   # never block a render on the checker
        print(f"  (line check unavailable: {e})", flush=True)
        return None


def _score(asr, wav, sr, text):
    import difflib
    import torchaudio.functional as AF
    audio = AF.resample(wav.squeeze(0), sr, 16000).numpy()
    heard = asr({"raw": audio, "sampling_rate": 16000})["text"]
    want, got = _words(text), _words(heard)
    return difflib.SequenceMatcher(None, want, got).ratio(), heard.strip()


def main(job_path):
    job = json.load(open(job_path))
    turbo = job.get("engine", "turbo") == "turbo"
    t0 = time.time()
    if turbo:
        from chatterbox.tts_turbo import ChatterboxTurboTTS as Model
    else:
        from chatterbox.tts import ChatterboxTTS as Model
    model = Model.from_pretrained(device="cpu")
    print(f"loaded {'turbo' if turbo else 'standard'} in {time.time() - t0:.0f}s", flush=True)

    ex = float(job.get("exaggeration", 0.5))
    if job.get("ref"):
        if turbo:
            model.prepare_conditionals(job["ref"])
        else:
            model.prepare_conditionals(job["ref"], exaggeration=ex)

    asr = _asr() if job.get("check", True) else None
    for line in job["lines"]:
        text = line["text"] if turbo else TAG.sub("", line["text"])   # standard model would read tags aloud
        best = None
        for attempt in range(3):
            t = time.time()
            if turbo:
                wav = model.generate(text, temperature=float(job.get("temperature", 0.8)))
            else:
                wav = model.generate(text, exaggeration=ex, cfg_weight=float(job.get("cfg", 0.5)),
                                     temperature=float(job.get("temperature", 0.8)))
            dur = wav.shape[-1] / model.sr
            score, heard = _score(asr, wav, model.sr, text) if asr else (1.0, "")
            print(f"  {dur:.1f}s audio in {time.time() - t:.1f}s, match {score:.0%}: {text[:50]!r} -> {heard[:50]!r}",
                  flush=True)
            if best is None or score > best[0]:
                best = (score, wav)
            if score >= 0.8:
                break
        if best[0] < 0.8:
            print(f"  WARNING: best take only matched {best[0]:.0%}: {text!r}", flush=True)
        ta.save(line["out"], best[1], model.sr)


if __name__ == "__main__":
    main(sys.argv[1])
