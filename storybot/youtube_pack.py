"""YouTube section: a separate Telegram channel that gets ONLY what is needed to upload on YouTube,
in order: #N divider, thumbnail, full-quality video file, title, description, tags.

Setup (once): make a Telegram channel (e.g. "YT Uploads"), add the bot as admin, post the word: storybot
The bot remembers that channel (file yt_chat.txt)."""
import os

from . import approval

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, "yt_chat.txt")


def chat_id():
    if os.environ.get("TELEGRAM_YT_CHAT_ID", "").strip():
        return os.environ["TELEGRAM_YT_CHAT_ID"].strip()
    try:
        return open(FILE).read().strip() or None
    except OSError:
        return None


def learn(updates):
    """Finds 'storybot' posted in a channel where the bot is admin and remembers that channel."""
    for u in updates or []:
        p = u.get("channel_post") or {}
        if "storybot" in (p.get("text") or "").lower():
            cid = str(p["chat"]["id"])
            if cid != chat_id():
                with open(FILE, "w") as f:
                    f.write(cid)
                approval._call("sendMessage", chat_id=cid,
                               text="✅ YouTube section jur gaya. Ab har approved video yahan number ke saath aayegi.")
                approval.send_text("✅ YouTube section (channel) jur gaya.")
            return cid
    return None


def send(video, story, label=None, thumb=None):
    cid = chat_id()
    if not cid:
        return False
    meta = story.get("seo") or {}
    label = label or (f"#{story['no']}" if story.get("no") else "#")
    thumb = thumb or story.get("_thumb")
    approval._call("sendMessage", chat_id=cid, text=f"━━━━━━ ▶️ YouTube {label} ━━━━━━")
    if thumb and os.path.exists(thumb):
        with open(thumb, "rb") as f:
            approval._call("sendPhoto", files={"photo": ("thumbnail.jpg", f, "image/jpeg")}, chat_id=cid,
                           caption=f"{label} 🖼️ THUMBNAIL (Studio → Thumbnail → Upload file)")
    if os.path.getsize(video) <= approval.MAX_SEND:
        with open(video, "rb") as f:   # as a file: full quality, nothing compressed
            approval._call("sendDocument", files={"document": (f"{label.strip('#')}-video.mp4", f, "video/mp4")},
                           chat_id=cid, caption=f"{label} 🎬 VIDEO (download karke upload karein)")
    else:
        with open(approval._small_copy(video, os.path.dirname(video)), "rb") as f:
            approval._call("sendVideo", files={"video": ("video.mp4", f, "video/mp4")}, chat_id=cid,
                           caption=f"{label} 🎬 VIDEO")
    title = meta.get("youtube_title") or story.get("title", "")
    approval._call("sendMessage", chat_id=cid, text=f"{label} ▶️ TITLE:\n\n{title}"[:4000])
    approval._call("sendMessage", chat_id=cid, text=f"{label} 📄 DESCRIPTION:\n\n{meta.get('description', '')}"[:4000])
    approval._call("sendMessage", chat_id=cid, text=f"{label} 🏷️ TAGS:\n\n{', '.join(meta.get('tags', []))}"[:4000])
    approval._call("sendMessage", chat_id=cid, text=(
        f"{label} ✅ Studio mein: Not made for kids → Altered content: Yes (AI) → Public → Publish"))
    return True
