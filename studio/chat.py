"""A generated text-message screen (generic chat look, no real app's branding), animated message by message.

Scene JSON:
  {"visual": "chat", "chat": {
      "name": "Babe", "status": "online",
      "messages": [
        {"from": "me",   "text": "I GOT THE JOB!!!", "at": 0.0},
        {"from": "them", "text": "k", "at": 0.9, "typing": 0.5}
      ]}}
  at     = seconds into the scene when the bubble pops in
  typing = show a "..." bubble for this long before a reply
"""
import math

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import config

W, H, FPS = config.WIDTH, config.HEIGHT, config.FPS
GOLD = tuple(int(config.BRAND_GOLD[i:i + 2], 16) for i in (0, 2, 4))
THEM_BG = (44, 47, 56)
ME_TEXT = (18, 18, 18)
THEM_TEXT = (244, 244, 246)
GREY = (150, 155, 166)
TOP_Y = 300            # header bar starts here (keeps clear of the Shorts top overlay)
FIRST_MSG_Y = 520
SIDE = 64
MAX_BUBBLE = 880


def _font(name, size):
    return ImageFont.truetype(str(config.FONTS_DIR / f"Montserrat-{name}.ttf"), size)


def _wrap(text, font, max_w):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and font.getlength(trial) > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines or [""]


def _bubble(text, me):
    font = _font("SemiBold", 68)
    pad_x, pad_y, line_h = 48, 34, 84
    lines = _wrap(text, font, MAX_BUBBLE - 2 * pad_x)
    w = int(max(font.getlength(l) for l in lines)) + 2 * pad_x
    w = max(w, 120)
    h = line_h * len(lines) + 2 * pad_y - 8
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=48, fill=(GOLD if me else THEM_BG) + (255,))
    # a squared-off corner on the speaker's side, like a tail
    if me:
        d.rectangle([w - 48, h - 48, w - 1, h - 1], fill=GOLD + (255,))
    else:
        d.rectangle([0, h - 48, 48, h - 1], fill=THEM_BG + (255,))
    for i, line in enumerate(lines):
        d.text((pad_x, pad_y + i * line_h - 4), line, font=font, fill=(ME_TEXT if me else THEM_TEXT) + (255,))
    return img


def _typing_bubble(phase):
    w, h = 200, 116
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=40, fill=THEM_BG + (255,))
    d.rectangle([0, h - 40, 40, h - 1], fill=THEM_BG + (255,))
    for k in range(3):
        lift = 8 * max(0.0, math.sin(phase * 2 * math.pi - k * 0.9))
        cx, cy = 58 + k * 42, h // 2 - lift
        shade = 190 if lift > 3 else 130
        d.ellipse([cx - 12, cy - 12, cx + 12, cy + 12], fill=(shade, shade, shade + 8, 255))
    return img


def _base(spec):
    yy = np.linspace(0, 1, H)[:, None, None]
    top, bottom = np.array([13, 15, 20]), np.array([21, 23, 29])
    arr = (top * (1 - yy) + bottom * yy).repeat(W, axis=1).astype(np.uint8)
    img = Image.fromarray(arr, "RGB").convert("RGBA")
    d = ImageDraw.Draw(img)
    # header bar: back chevron, avatar with initial, name, status
    y = TOP_Y
    d.line([(78, y + 62), (56, y + 84), (78, y + 106)], fill=(230, 230, 235, 255), width=7, joint="curve")
    name = spec.get("name", "Babe")
    d.ellipse([110, y + 34, 210, y + 134], fill=GOLD + (255,))
    d.text((160, y + 84), name[:1].upper(), font=_font("Black", 52), fill=ME_TEXT + (255,), anchor="mm")
    d.text((240, y + 40), name, font=_font("ExtraBold", 56), fill=(245, 245, 247, 255))
    d.text((240, y + 106), spec.get("status", "online"), font=_font("SemiBold", 34), fill=GREY + (255,))
    d.line([(0, y + 170), (W, y + 170)], fill=(40, 43, 52, 255), width=3)
    return img


def _pill(text):
    font = _font("SemiBold", 34)
    w, h = int(font.getlength(text)) + 48, 58
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([0, 0, w - 1, h - 1], radius=29, fill=(36, 39, 47, 255))
    d.text((w / 2, h / 2), text, font=font, fill=GREY + (255,), anchor="mm")
    return img


def _layout(spec):
    items, y = [], FIRST_MSG_Y
    if spec.get("time"):
        pill = _pill(spec["time"])
        items.append({"kind": "pill", "sprite": pill, "x": (W - pill.width) // 2, "y": y, "start": 0.0, "me": False,
                      "h": pill.height})
        y += pill.height + 30
    for m in spec.get("messages", []):
        me = m.get("from", "me") == "me"
        sprite = _bubble(m["text"], me)
        x = W - SIDE - sprite.width if me else SIDE
        at = float(m.get("at", 0))
        if not me and m.get("typing"):
            items.append({"kind": "typing", "x": SIDE, "y": y, "start": max(0.0, at - float(m["typing"])), "end": at,
                          "h": 116})
        items.append({"kind": "msg", "sprite": sprite, "x": x, "y": y, "start": at, "me": me, "h": sprite.height})
        y += sprite.height + 30
    return items


def _ease(t):
    return 1 - (1 - max(0.0, min(1.0, t))) ** 3


HEADER_H = TOP_Y + 172


def _scroll(items, t, final=False):
    """How far the thread has scrolled up at time t (eases in as each new message needs room)."""
    off = 0.0
    for it in sorted(items, key=lambda i: i["start"]):
        if not final and t < it["start"]:
            break
        if it["kind"] == "typing" and (final or t >= it["end"]):
            continue
        need = max(0.0, it["y"] + it["h"] - config.CHAT_LIMIT_Y)
        if need > off:
            age = 1.0 if (final or it["start"] <= 0) else (t - it["start"]) / 0.22
            off += (need - off) * _ease(age)
    return off


def _frame(base, items, t, final=False):
    img = base.copy()
    header = base.crop((0, 0, W, HEADER_H))
    off = int(round(_scroll(items, t, final)))
    for it in items:
        it = {**it, "y": it["y"] - off}
        if it["y"] + it.get("h", 0) < HEADER_H - 40:
            continue
        if not final and t < it["start"]:
            continue
        if it["kind"] == "pill":
            img.alpha_composite(it["sprite"], (it["x"], it["y"]))
            continue
        if it["kind"] == "typing":
            if final or t >= it["end"]:
                continue
            img.alpha_composite(_typing_bubble((t - it["start"]) * 1.4), (it["x"], it["y"]))
            continue
        age = 1.0 if (final or it["start"] <= 0) else (t - it["start"])   # opening message is visible on frame 1
        s = 0.82 + 0.18 * _ease(age / 0.18)
        sprite = it["sprite"]
        if s < 0.999:
            sw, sh = max(1, round(sprite.width * s)), max(1, round(sprite.height * s))
            sprite = sprite.resize((sw, sh), Image.LANCZOS)
            alpha = sprite.getchannel("A").point(lambda a: int(a * min(1.0, age / 0.12)))
            sprite.putalpha(alpha)
        # grow from the speaker's side
        ox = it["x"] + (it["sprite"].width - sprite.width if it["me"] else 0)
        oy = it["y"] + (it["sprite"].height - sprite.height) // 2
        img.alpha_composite(sprite, (int(ox), int(oy)))
    img.paste(header, (0, 0))                      # messages scroll underneath the header bar
    return img


def render(spec, seconds, out_path):
    from .edit import _encoder
    base, items = _base(spec), _layout(spec)
    n = max(2, round(seconds * FPS))
    enc = _encoder(out_path)
    for i in range(n):
        t = i / FPS
        frame = np.ascontiguousarray(np.asarray(_frame(base, items, t).convert("RGB"))[:, :, ::-1])
        enc.stdin.write(frame.tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("Encoding chat clip failed")


def still(spec, out_path):
    """Final state of the conversation as an image (used for thumbnails)."""
    _frame(_base(spec), _layout(spec), 0, final=True).convert("RGB").save(out_path)
    return out_path
