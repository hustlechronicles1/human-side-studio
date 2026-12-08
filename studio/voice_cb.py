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

    for line in job["lines"]:
        text = line["text"] if turbo else TAG.sub("", line["text"])   # standard model would read tags aloud
        t = time.time()
        if turbo:
            wav = model.generate(text, temperature=float(job.get("temperature", 0.8)))
        else:
            wav = model.generate(text, exaggeration=ex, cfg_weight=float(job.get("cfg", 0.5)),
                                 temperature=float(job.get("temperature", 0.8)))
        ta.save(line["out"], wav, model.sr)
        dur = wav.shape[-1] / model.sr
        print(f"  {dur:.1f}s audio in {time.time() - t:.1f}s: {text[:60]}", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
