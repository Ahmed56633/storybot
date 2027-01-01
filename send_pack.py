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


def _artifacts():
    r = requests.get(f"https://api.github.com/repos/{REPO}/actions/artifacts?per_page=100", headers=GH, timeout=60)
    r.raise_for_status()
    arts = [a for a in r.json()["artifacts"] if a["name"].startswith("short-") and not a["expired"]]
    arts.sort(key=lambda a: a["created_at"], reverse=True)
    return arts


def latest_artifacts(count):
    return list(reversed(_artifacts()[:count]))  # oldest first = posting order


def artifacts_for_runs(runs):
    """The videos of exactly these StoryBot run numbers, in the given order. Stops if one is gone."""
    found = {a["name"]: a for a in _artifacts()}
    missing = [r for r in runs if f"short-{r}" not in found]
    if missing:
        raise SystemExit(f"No saved video for run(s): {', '.join(missing)}. Nothing was posted.")
    return [found[f"short-{r}"] for r in runs]


def unpack(art, into):
    r = requests.get(art["archive_download_url"], headers=GH, timeout=300)
    r.raise_for_status()
    zipfile.ZipFile(io.BytesIO(r.content)).extractall(into)
    files = {}
    for root, _, names in os.walk(into):
        for n in names:
            files[n] = os.path.join(root, n)
    return files


def main():
    count = int(os.environ.get("COUNT") or 4)
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    arts = latest_artifacts(count)
    if not arts:
        approval.send_text("⚠️ Koi video nahi mili (GitHub videos sirf 3 din rakhta hai).")
        sys.exit(1)
    approval.send_text(f"📦 {len(arts)} videos, #1 se shuru. Har video: thumbnail → video → 📋 COPY")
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
            if os.environ.get("TARGET") == "youtube":
                from storybot import youtube_pack
                if not youtube_pack.send(video, story, label=head, thumb=files.get("thumbnail.jpg")):
                    raise RuntimeError("YouTube section not connected yet")
                sent += 1
                continue
            approval._call("sendMessage", chat_id=chat, text=f"━━━━━━━━━━ {head} ━━━━━━━━━━")
            if "thumbnail.jpg" in files:
                with open(files["thumbnail.jpg"], "rb") as f:
                    approval._call("sendPhoto", files={"photo": (f"{n}-thumbnail.jpg", f, "image/jpeg")},
                                   chat_id=chat, caption=f"{head} 🖼️ Thumbnail")
            with open(approval._small_copy(video, work), "rb") as f:
                approval._call("sendVideo", files={"video": (f"{n}-video.mp4", f, "video/mp4")}, chat_id=chat,
                               caption=f"{head} 🎬 {story.get('title', '')}", supports_streaming="true")
            approval._call("sendMessage", chat_id=chat, text=approval.copy_text(story, head))
            sent += 1
            print(f"{head} sent: {art['name']} {story.get('title_roman', '')}")
        except Exception as e:  # noqa: BLE001  (one bad pack must not stop the rest)
            print(f"#{n} failed ({art['name']}): {e}")
            approval.send_text(f"⚠️ #{n} nahi bheji ja saki.")
    approval.send_text(f"✅ {sent}/{len(arts)} videos bhej di gayin.")
    if not sent:
        sys.exit(1)


if __name__ == "__main__":
    main()
