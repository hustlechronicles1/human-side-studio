"""Turn one episode script (JSON) into a finished Short plus an upload sheet.

Usage:  python -m studio.make_video episodes/001-example.json [--offline]
"""
import argparse
import json
import random
import shutil

from . import ambient, captions, chat, config, edit, media, thumbnail, voice

REQUIRED = ("id", "title", "description", "scenes")


def load(path):
    ep = json.loads(open(path, encoding="utf-8").read())
    missing = [k for k in REQUIRED if k not in ep]
    if missing:
        raise SystemExit(f"{path}: missing {', '.join(missing)}")
    for i, s in enumerate(ep["scenes"]):
        if not s.get("text"):
            raise SystemExit(f"{path}: scene {i + 1} needs 'text'")
        if s.get("visual") == "chat":
            c = s.get("chat", {})
            if not c.get("messages") and not c.get("continue"):
                raise SystemExit(f"{path}: chat scene {i + 1} needs chat.messages (or continue: true)")
        elif not s.get("query"):
            raise SystemExit(f"{path}: scene {i + 1} needs 'query' (or visual: chat)")
    return ep


def pick_music(ep, seconds, workdir):
    if ep.get("music") == "none":
        return None
    tracks = sorted(p for p in config.MUSIC_DIR.glob("*") if p.suffix.lower() in (".mp3", ".wav", ".m4a", ".ogg"))
    if ep.get("music") and (config.MUSIC_DIR / ep["music"]).exists():
        return config.MUSIC_DIR / ep["music"]
    if tracks:
        return random.Random(ep["id"]).choice(tracks)
    return ambient.make(seconds + 1, workdir / "ambient.wav")


def upload_sheet(ep, credits, path, seconds):
    tags = ep.get("tags", [])
    hashtags = " ".join("#" + t.replace(" ", "") for t in ep.get("hashtags", ["shorts", "psychology"]))
    people = sorted({c["author"] for c in credits if c and c.get("author")})
    credit_line = "Visuals: Pixabay" + (f" ({', '.join(people[:6])})" if people else "") + ". Narration: AI voice."
    if ep.get("source"):
        credit_line += f"\nSource: {ep['source']}"
    text = (
        f"# {ep['title']}\n\n"
        f"Length: {seconds:.0f}s\n\n"
        "## Title\n```\n" + ep["title"] + "\n```\n\n"
        "## Description\n```\n" + ep["description"].strip() + f"\n\n{hashtags}\n\n{credit_line}\n```\n\n"
        "## Tags\n```\n" + ", ".join(tags) + "\n```\n\n"
        + ("## Pinned comment\n```\n" + ep["pinned_comment"] + "\n```\n\n" if ep.get("pinned_comment") else "")
        + "## Visuals used (scene: ref, link)\n"
        + "\n".join(f"- scene {i + 1}: `{c.get('ref', '')}` {c['page']}" for i, c in enumerate(credits) if c) + "\n"
    )
    path.write_text(text, encoding="utf-8")


def make(path, offline=False):
    ep = load(path)
    vid = ep["id"]
    workdir = config.OUT_DIR / "work" / vid
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True)
    scenes = ep["scenes"]
    pace = {**config.PACE_DEFAULTS, **ep.get("pace", {})}
    config.SCENE_PAUSE, config.TRANSITION, config.END_TAIL = pace["pause"], pace["transition"], pace["tail"]
    layout = {**config.LAYOUT_DEFAULTS, **ep.get("layout", {})}
    config.CAPTION_Y, config.CHAT_LIMIT_Y = int(layout["caption_y"]), int(layout["chat_limit_y"])
    print(f"== {vid}: {ep['title']} ({len(scenes)} scenes, pace {pace})", flush=True)

    narration, durations, speech = voice.narrate(
        scenes, ep.get("voice", config.DEFAULT_VOICE), ep.get("speed", config.DEFAULT_SPEED), workdir,
        engine=ep.get("voice_engine", "kokoro"), style=ep.get("voice_style"))
    starts, offsets, lengths, total = edit.timeline(durations)

    used, credits, clips, transitions, visuals = set(), [], [], [], []
    threads = {}                                             # running chat conversations, by contact name
    reserved = [s["pin"] for s in scenes if s.get("pin")]   # pinned shots can't be grabbed by earlier scenes
    for i, scene in enumerate(scenes):
        if not scene.get("pin") and reserved:
            scene = {**scene, "exclude": scene.get("exclude", []) + reserved}
        need = lengths[i]
        clip = workdir / f"clip-{i:02d}.mp4"
        if scene.get("visual") == "chat":
            spec = dict(scene["chat"])
            name = spec.get("name", "Babe")
            if spec.get("continue") and name in threads:
                prior = threads[name]
                spec.setdefault("time", prior.get("time"))
                spec.setdefault("status", prior.get("status", "online"))
                spec["messages"] = [{**m, "at": 0.0, "typing": 0} for m in prior["messages"]] + spec.get("messages", [])
            threads[name] = spec
            chat.render(spec, need, clip)
            vis = {"path": chat.still(spec, workdir / f"chat-{i:02d}.png"), "kind": "chat", "credit": None}
        else:
            vis = media.placeholder(scene, i, workdir) if offline else media.pick(scene, i, vid, used, need)
        credits.append(vis["credit"])
        visuals.append(vis)
        if vis["kind"] == "chat":
            pass
        elif vis["kind"] == "video":
            edit.video_clip(vis["path"], need, clip, speed=scene.get("speed", 0.9))
        else:
            motion = scene.get("motion") or config.MOTIONS[i % len(config.MOTIONS)]
            edit.photo_clip(vis["path"], need, motion, clip)
        clips.append(clip)
        same_thread = (scene.get("visual") == "chat" and i > 0 and scenes[i - 1].get("visual") == "chat"
                       and scene["chat"].get("continue")
                       and scene["chat"].get("name", "Babe") == scenes[i - 1]["chat"].get("name", "Babe"))
        if same_thread:
            transitions.append(("fade", 0.04))          # same conversation: a clean cut, like a real phone
        elif scene.get("visual") == "chat" and i > 0 and scenes[i - 1].get("visual") == "chat":
            transitions.append("fade")                  # switching chats: soft fade, never a black flash
        else:
            transitions.append(scene.get("transition") or config.TRANSITIONS[i % len(config.TRANSITIONS)])
        print(f"  scene {i + 1}/{len(scenes)}: {vis['kind']} {need:.2f}s", flush=True)

    hide = [(offsets[i], offsets[i] + lengths[i]) for i, s in enumerate(scenes) if s.get("visual") == "chat"]
    ass = captions.build(scenes, starts, speech, ep.get("header", ""), workdir / "captions.ass", ep.get("hook"), hide)
    music = pick_music(ep, total, workdir)
    config.OUT_DIR.mkdir(exist_ok=True)
    out = config.OUT_DIR / f"{vid}.mp4"
    edit.assemble(clips, transitions, offsets, total, narration, music, ass, out, workdir, loop=ep.get("loop", False))
    upload_sheet(ep, credits, config.OUT_DIR / f"{vid}-upload.md", total)
    if not offline:
        thumbnail.for_episode(ep, workdir, visuals)
    print(f"Done: {out} ({total:.1f}s)", flush=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("episode")
    ap.add_argument("--offline", action="store_true", help="placeholder visuals, no stock-media API")
    args = ap.parse_args()
    make(args.episode, offline=args.offline)
