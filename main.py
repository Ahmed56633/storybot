"""StoryBot: writes a new story, makes a vertical video and uploads it everywhere - 100% free.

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

from storybot import approval
from storybot import history as hist
from storybot import research, seo, thumbnail
from storybot import images as images_mod
from storybot import llm as llm_mod
from storybot.images import make_images
from storybot.music import compose
from storybot.render import build_video
from storybot.story import write_story
from storybot.uploaders import UPLOADERS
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
    latest = best[1] - timedelta(minutes=sch["safety_margin_minutes"])
    if latest <= now:
        return now_utc
    return now_utc + timedelta(seconds=random.uniform(0, (latest - now).total_seconds()))


def _wait_until(when, cfg, what="posting"):
    secs = (when - datetime.now(timezone.utc)).total_seconds()
    if secs > 0:
        local = when.astimezone(timezone(timedelta(hours=cfg["schedule"]["utc_offset_hours"])))
        print(f"  waiting {secs / 60:.0f} min -> {what} at {local:%H:%M:%S} PKT")
        time.sleep(secs)


def _scene_budget(cfg, history):
    """How many pictures this video may use, so all of today's videos fit in the free limit."""
    b = cfg["budget"]
    left = b["daily_neurons"] - hist.neurons_today(history)
    videos_left = max(b["videos_per_day"] - hist.runs_today(history), 1)
    per_video = left / videos_left - b["neurons_per_story"]
    scenes = int(per_video // b["neurons_per_image"])
    return min(scenes, cfg["lengths"]["long"]["scenes"][1]), left


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--random-wait", action="store_true")
    ap.add_argument("--topic", default=os.environ.get("OWNER_TOPIC", ""))
    args = ap.parse_args()
    started = time.time()

    with open(os.path.join(ROOT, "config.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    keys = ["GITHUB_TOKEN", "CF_ACCOUNT_ID", "CF_API_TOKEN", "GROQ_API_KEY", "GEMINI_API_KEY", "HF_TOKEN",
            "YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "FB_PAGE_ID", "FB_PAGE_TOKEN", "IG_USER_ID",
            "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "YT_API_KEY"]
    print("Keys found: " + ", ".join(f"{k}={'yes' if os.environ.get(k) else 'NO'}" for k in keys))
    history = hist.load()
    post_at = _slot_deadline(cfg, datetime.now(timezone.utc)) if args.random_wait else None

    max_scenes, left = _scene_budget(cfg, history)
    print(f"Free picture budget: {left} neurons left today -> up to {max_scenes} pictures for this video")
    if max_scenes < cfg["budget"]["min_scenes"]:
        print("Not enough free picture budget left today. Skipping this run (no cost, tries again next slot).")
        return

    out_dir = os.path.join(ROOT, "output")
    os.makedirs(out_dir, exist_ok=True)
    work = tempfile.mkdtemp(prefix="storybot_")
    lang = cfg.get("language", "urdu")

    try:
        cfg["_research"] = research.daily(cfg)
    except Exception as e:  # noqa: BLE001  (research is a bonus: never stop the video)
        print(f"  research skipped: {e}")
        cfg["_research"] = research.load()

    def make_video():
        """Writes a story and makes the full video + thumbnail. Returns everything the rest needs."""
        print("1/5 Writing the story...")
        story = write_story(cfg, history, max_scenes)
        story["lang_code"] = "ur" if lang.lower() == "urdu" else "en"
        story["no"] = history.get("video_no", len(history.get("stories", []))) + 1  # running video number
        ch = cfg.get("channel", {})
        if ch:
            tags = story.get("hashtags", [])
            story["hashtags"] = list(dict.fromkeys([tags[0] if tags else "#shorts"] + ch.get("hashtags", []) + tags[1:]))
            story["tags"] = list(dict.fromkeys(story.get("tags", []) + ch.get("keywords", [])))
            if ch.get("watermark"):
                story["watermark"] = ch.get("handle", "")
            story["channel_line"] = (f"{ch.get('name_urdu', '')} | {ch.get('name', '')} {ch.get('handle', '')}\n"
                                     "Roz nayi sabaq amoz Urdu kahaniyan. Follow karein!\n"
                                     "Original story. Pictures, voices and music made with AI.")
        tag = f" - part {story['part']}/{story['parts']}" if story["parts"] > 1 else ""
        print(f"  \"{story.get('title_roman') or story['title']}\"{tag} | {story.get('length')} | "
              f"{story['words']} words | {len(story['scenes'])} scenes")

        series = history.get("active_series") if story.get("part", 1) > 1 else None
        cast = cast_voices(story, hist.recent_voices(history), fixed=series["cast"] if series else None,
                           language=lang, cfg=cfg, last_narrator=hist.last_narrator(history))
        try:
            print("2/5 Making pictures...")
            start_refs = {}
            if series:
                start_refs = {cid: os.path.join(ROOT, p) for cid, p in series.get("refs", {}).items()
                              if os.path.exists(os.path.join(ROOT, p))}
            pics, refs = make_images(story, cfg, os.path.join(work, "img"), start_refs)
        finally:
            b = cfg["budget"]
            hist.add_neurons(history, images_mod.USED["cloudflare_images"] * b["neurons_per_image"]
                             + llm_mod.USED["cloudflare_calls"] * b["neurons_per_story"])
            images_mod.USED["cloudflare_images"] = llm_mod.USED["cloudflare_calls"] = 0
            hist.save(history)

        print("3/5 Recording voices...")
        voice_path = os.path.join(work, "voice.wav")
        words, seg_times = make_voice(story, cast, cfg, voice_path)

        print("4/5 Music, sound effects, 3D motion and captions...")
        music_path = compose(story.get("mood", "warm"), seg_times[-1]["end"] + 5, os.path.join(work, "music.wav"))
        video = build_video(pics, voice_path, music_path, words, seg_times, story, cast, cfg, work,
                            os.path.join(out_dir, "short.mp4"))
        story["seo"] = seo.build(story, cfg)
        make_thumb(story, pics, 0)
        return story, cast, video, pics, refs

    def make_thumb(story, pics, variant):
        try:
            story["_thumb"] = thumbnail.make(pics, story, cfg, os.path.join(out_dir, "thumbnail.jpg"), work,
                                             variant=variant)
            print(f"  thumbnail ready (version {variant + 1})")
        except Exception as e:  # noqa: BLE001  (a missing thumbnail must not stop the video)
            print(f"  thumbnail failed: {e}")
        with open(os.path.join(out_dir, "story.json"), "w", encoding="utf-8") as f:
            json.dump({"story": story}, f, ensure_ascii=False, indent=2)

    results = {}
    uploads_on = not args.no_upload and cfg.get("upload_enabled", True)
    need = {"youtube": "YT_REFRESH_TOKEN", "facebook": "FB_PAGE_TOKEN", "instagram": "IG_USER_ID",
            "tiktok": "TIKTOK_REFRESH_TOKEN"}
    from storybot.tiktok_auth import connected as tiktok_connected
    order = [n for n, on in cfg["platforms"].items()
             if on and (tiktok_connected() if n == "tiktok" else os.environ.get(need.get(n, ""), ""))]
    if os.environ.get("MAKE_WEBHOOK_URL") and (cfg["platforms"].get("facebook") or cfg["platforms"].get("instagram")):
        order = [n for n in order if n not in ("facebook", "instagram")] + ["make_meta"]  # FB + IG via Make.com
    if not order:
        post_at = None
    acfg = cfg.get("approval", {})
    pk_today = datetime.now(timezone(timedelta(hours=cfg["schedule"]["utc_offset_hours"]))).strftime("%Y-%m-%d")
    auto = bool(acfg.get("auto_until")) and pk_today <= str(acfg["auto_until"])
    if auto:
        # owner: until auto_until, publish on Facebook + Instagram without asking; TikTok goes to drafts
        print(f"  auto publishing (no approval) until {acfg['auto_until']}")
        cfg["tiktok_mode"] = "inbox"
    asking = not auto and acfg.get("enabled", True) and approval.enabled() and uploads_on and bool(order)
    cfg["_owner_notes"] = history.get("owner_notes", [])[-8:]
    if args.topic.strip() and args.topic.strip().lower() != "any":
        cfg["_owner_topic"] = args.topic.strip()[:500]
        print(f"  owner's request: {cfg['_owner_topic']}")

    story, cast, video, pics, refs = make_video()
    remakes = thumb_variant = 0
    if auto:
        results["approval"] = "auto"
    elif not asking:
        if approval.enabled():
            try:
                approval.notify(video, story, work, "Abhi uploading band hai. Ye sirf check karne ke liye hai.")
                print("  sent to Telegram for viewing (uploads are off, not waiting)")
            except Exception as e:  # noqa: BLE001
                print(f"  Telegram send failed: {e}")
        if uploads_on and acfg.get("required", True):
            print("  approval is required but Telegram is not connected: not uploading")
            uploads_on = False
    else:
        # send for approval about half an hour before the posting time
        before = acfg.get("send_before_minutes", 30)
        if post_at:
            _wait_until(post_at - timedelta(minutes=before), cfg, what="sending for approval")
        while True:
            now = datetime.now(timezone.utc)
            local = (post_at or now).astimezone(timezone(timedelta(hours=cfg["schedule"]["utc_offset_hours"])))
            note = (f"Approve karne par {local:%I:%M %p} (PKT) par post hogi" if post_at and post_at > now
                    else "Approve karne par foran post hogi") + ": " + ", ".join({"youtube": "YouTube", "tiktok": "TikTok (drafts)",
                                    "make_meta": "Facebook + Instagram"}.get(n, n) for n in order)
            job_left = started + acfg.get("job_minutes", 290) * 60 - 25 * 60 - time.time()
            wait = max(60, min(acfg.get("wait_minutes", 180) * 60, job_left))
            try:
                decision, notes = approval.ask(video, story, work, wait, note,
                                               can_remake=job_left > 45 * 60 and remakes < acfg.get("max_remakes", 2))
            except Exception as e:  # noqa: BLE001
                print(f"  Telegram approval failed: {e}")
                decision, notes = "error", []
            if notes:  # owner's messages: kept and used in every future story
                history.setdefault("owner_notes", []).extend(notes)
                history["owner_notes"] = history["owner_notes"][-20:]
                cfg["_owner_notes"] = history["owner_notes"][-8:]
                hist.save(history)
            print(f"  approval: {decision}")
            if decision == "thumbnail":
                thumb_variant += 1
                make_thumb(story, pics, thumb_variant)
                continue
            if decision.startswith("title:"):
                new_title = decision[6:].strip()
                story["seo"]["title"] = new_title[:100]
                story["seo"]["youtube_title"] = (new_title if "#shorts" in new_title.lower()
                                                 else f"{new_title[:91]} #shorts")
                continue
            if decision == "remake":
                remakes += 1
                history.setdefault("rejected_titles", []).append(story["title"])
                history["rejected_titles"] = history["rejected_titles"][-40:]
                approval.send_text("🔄 Theek hai, nayi video ban rahi hai (15-25 minute)...")
                story, cast, video, pics, refs = make_video()
                thumb_variant = 0
                continue
            results["approval"] = decision
            if decision != "approved":
                uploads_on = False
            elif not cfg["platforms"].get("youtube"):
                try:
                    from storybot import youtube_pack
                    if not youtube_pack.send(video, story):
                        approval.send_text("▶️ YouTube: upar wali video khud upload karein (📋 COPY se title copy).")
                except Exception as e:  # noqa: BLE001
                    print(f"  YouTube section send failed: {e}")
            break

    if not uploads_on:
        print("5/5 Not uploading (uploads off, --no-upload, or not approved)")
    else:
        print("5/5 Uploading...")
        skipped = [n for n, on in cfg["platforms"].items() if on and n not in order
                   and not (n in ("facebook", "instagram") and "make_meta" in order)]
        if skipped:
            print(f"  not connected yet (no keys), skipping: {', '.join(skipped)}")
        if post_at:
            _wait_until(post_at, cfg)
        random.shuffle(order)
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
    ups = {k: v for k, v in results.items() if k != "approval"}
    if ups and auto:
        approval.published_notice(ups, story, video)
    elif ups:
        approval.send_text(approval.simple_status(ups, story))
    print("Done.")
    ups = {k: v for k, v in results.items() if k != "approval"}
    if ups and all(str(r).startswith("FAILED") for r in ups.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
