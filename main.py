"""StoryBot: writes a new story, makes a vertical short and uploads it everywhere.

Run:  python main.py              (make + upload)
      python main.py --no-upload  (make only, to check the video)
"""
import argparse
import json
import os
import random
import sys
import tempfile
import time
import traceback
from datetime import datetime, timedelta, timezone

import yaml

from storybot import history as hist
from storybot.images import make_images
from storybot.music import compose
from storybot.story import write_story
from storybot.uploaders import UPLOADERS
from storybot.video import build_video
from storybot.voice import cast_voices, make_voice

ROOT = os.path.dirname(os.path.abspath(__file__))


def _slot_deadline(cfg, now_utc):
    """Find the posting window we are in and return a random posting moment inside it."""
    sch = cfg["schedule"]
    tz = timezone(timedelta(hours=sch["utc_offset_hours"]))
    now = now_utc.astimezone(tz)
    best = None
    for slot in sch["slots"]:
        hh, mm = map(int, slot["start"].split(":"))
        for day in (-1, 0):
            start = (now + timedelta(days=day)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            end = start + timedelta(minutes=slot["minutes"])
            if start <= now < end:
                best = (start, end)
    if not best:
        return now_utc
    start, end = best
    latest = end - timedelta(minutes=sch["safety_margin_minutes"])
    if latest <= now:
        return now_utc
    span = (latest - now).total_seconds()
    return now_utc + timedelta(seconds=random.uniform(0, span))


def _wait_until(when):
    secs = (when - datetime.now(timezone.utc)).total_seconds()
    if secs > 0:
        local = when.astimezone(timezone(timedelta(hours=5)))
        print(f"  waiting {secs / 60:.0f} min -> posting at {local:%H:%M:%S} PKT")
        time.sleep(secs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--random-wait", action="store_true",
                    help="post at a random moment inside the current time window")
    args = ap.parse_args()

    with open(os.path.join(ROOT, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    keys = ["GEMINI_API_KEY", "GITHUB_TOKEN", "GROQ_API_KEY", "CF_ACCOUNT_ID", "CF_API_TOKEN", "HF_TOKEN",
            "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "FB_PAGE_ID", "FB_PAGE_TOKEN", "IG_USER_ID"]
    print("Keys found: " + ", ".join(f"{k}={'yes' if os.environ.get(k) else 'NO'}" for k in keys))
    history = hist.load()
    post_at = _slot_deadline(cfg, datetime.now(timezone.utc)) if args.random_wait else None
    out_dir = os.path.join(ROOT, "output")
    os.makedirs(out_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="storybot_")

    print("1/5 Writing the story...")
    story = write_story(cfg, history)
    tag = f" - part {story['part']}/{story['parts']}" if story["parts"] > 1 else ""
    print(f"  \"{story['title']}\"{tag} ({story['genre']}, {story['setting']}, {story['era']})")

    series = history.get("active_series") if story.get("part", 1) > 1 else None
    cast = cast_voices(story, hist.recent_voices(history), fixed=series["cast"] if series else None)
    with open(os.path.join(out_dir, "story.json"), "w", encoding="utf-8") as f:
        json.dump({"story": story, "cast": cast}, f, ensure_ascii=False, indent=2)

    print("2/5 Making pictures...")
    start_refs = {}
    if series:
        start_refs = {cid: os.path.join(ROOT, p) for cid, p in series.get("refs", {}).items()
                      if os.path.exists(os.path.join(ROOT, p))}
    images, refs = make_images(story, cfg, os.path.join(work, "img"), start_refs)

    print("3/5 Recording voices...")
    voice_path = os.path.join(work, "voice.wav")
    words, seg_times = make_voice(story, cast, cfg, voice_path)

    print("4/5 Composing music + building video...")
    music_path = compose(story.get("mood", "warm"), seg_times[-1]["end"] + 4, os.path.join(work, "music.wav"))
    video = build_video(images, voice_path, music_path, words, seg_times, story, cast, cfg, work,
                        os.path.join(out_dir, "short.mp4"))

    results = {}
    if args.no_upload:
        print("5/5 Skipping uploads (--no-upload)")
    else:
        print("5/5 Uploading...")
        if post_at:
            _wait_until(post_at)
        order = [n for n, on in cfg["platforms"].items() if on]
        random.shuffle(order)  # a different platform goes first each time
        lo, hi = cfg["schedule"]["platform_gap_minutes"]
        for k, name in enumerate(order):
            if k and post_at:
                gap = random.uniform(lo, hi) * 60
                print(f"  waiting {gap / 60:.1f} min before {name}")
                time.sleep(gap)
            try:
                results[name] = UPLOADERS[name](video, story, cfg)
                print(f"  {name}: OK -> {results[name]}")
            except Exception as e:  # one platform failing must not stop the others
                results[name] = f"FAILED: {e}"
                print(f"  {name}: FAILED")
                traceback.print_exc()

    hist.add(history, story, cast, results, refs)
    print("Done.")
    if results and all(str(r).startswith("FAILED") for r in results.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
