"""Sends the latest finished videos to Telegram as numbered packs, oldest first:
   #1 thumbnail -> #1 video -> #1 title / description / tags / caption, then #2, #3 ...

Videos come from the workflow artifacts (short-<run>), which GitHub keeps for 3 days.
Run it from Actions -> "Send videos to Telegram" -> Run workflow.
"""
import io
import json
import os
import sys
import tempfile
import zipfile

import requests

from storybot import approval

REPO = os.environ["GITHUB_REPOSITORY"]
GH = {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}


def latest_artifacts(count):
    r = requests.get(f"https://api.github.com/repos/{REPO}/actions/artifacts?per_page=100", headers=GH, timeout=60)
    r.raise_for_status()
    arts = [a for a in r.json()["artifacts"] if a["name"].startswith("short-") and not a["expired"]]
    arts.sort(key=lambda a: a["created_at"], reverse=True)
    return list(reversed(arts[:count]))  # oldest first = posting order


def unpack(art, into):
    r = requests.get(art["archive_download_url"], headers=GH, timeout=300)
    r.raise_for_status()
    zipfile.ZipFile(io.BytesIO(r.content)).extractall(into)
    files = {}
    for root, _, names in os.walk(into):
        for n in names:
            files[n] = os.path.join(root, n)
    return files


def caption_for_social(story, meta):
    moral = str(story.get("moral", "")).removeprefix("سبق:").strip()
    lines = [meta.get("title") or story.get("title", "")]
    if story.get("description"):
        lines += ["", story["description"]]
    if moral:
        lines += ["", f"💡 سبق: {moral}"]
    lines += ["", " ".join(h for h in meta.get("hashtags", []) if h.lower() != "#shorts")]
    return "\n".join(lines).strip()


def main():
    count = int(os.environ.get("COUNT") or 4)
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    arts = latest_artifacts(count)
    if not arts:
        approval.send_text("⚠️ Koi video nahi mili (GitHub videos sirf 3 din rakhta hai).")
        sys.exit(1)
    approval.send_text(f"📦 {len(arts)} videos aa rahi hain, tarteeb se (#1 sab se pehle post karein).\n"
                       "Har video ke saath: thumbnail, video, title, description, tags aur caption.")
    sent = 0
    for n, art in enumerate(arts, 1):
        work = tempfile.mkdtemp()
        try:
            files = unpack(art, work)
            video = files.get("short.mp4")
            story = json.load(open(files["story.json"], encoding="utf-8"))["story"] if "story.json" in files else {}
            if not video:
                raise RuntimeError("video file missing")
            meta = story.get("seo") or {}
            head = f"#{n}/{len(arts)}"
            if "thumbnail.jpg" in files:
                with open(files["thumbnail.jpg"], "rb") as f:
                    approval._call("sendPhoto", files={"photo": (f"{n}-thumbnail.jpg", f, "image/jpeg")},
                                   chat_id=chat, caption=f"{head} 🖼️ Thumbnail")
            with open(approval._small_copy(video, work), "rb") as f:
                approval._call("sendVideo", files={"video": (f"{n}-video.mp4", f, "video/mp4")}, chat_id=chat,
                               caption=f"{head} 🎬 {story.get('title', '')}\n🔤 {story.get('title_roman', '')}"[:1000],
                               supports_streaming="true")
            text = (f"{head} 📝 YOUTUBE TITLE:\n{meta.get('youtube_title') or story.get('title', '')}\n\n"
                    f"{head} 📄 DESCRIPTION:\n{meta.get('description', '')}\n\n"
                    f"{head} 🏷️ TAGS:\n{', '.join(meta.get('tags', []))}")
            approval._call("sendMessage", chat_id=chat, text=text[:4000])
            approval._call("sendMessage", chat_id=chat,
                           text=f"{head} 📲 TikTok / Instagram / Facebook CAPTION:\n\n{caption_for_social(story, meta)}"[:4000])
            sent += 1
            print(f"{head} sent: {art['name']} {story.get('title_roman', '')}")
        except Exception as e:  # noqa: BLE001  (one bad pack must not stop the rest)
            print(f"#{n} failed ({art['name']}): {e}")
            approval.send_text(f"⚠️ #{n} nahi bheji ja saki: {e}")
    approval.send_text(f"✅ {sent}/{len(arts)} videos bhej di gayin.")
    if not sent:
        sys.exit(1)


if __name__ == "__main__":
    main()
