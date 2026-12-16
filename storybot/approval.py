"""Approval agent: sends the finished video to the owner on Telegram with Approve / Reject buttons
and waits for the answer. Free (Telegram Bot API). Needs secrets TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID.

Nothing is posted unless the owner presses Approve. No answer in time = not posted.
"""
import json
import os
import subprocess
import time
import uuid

import requests

API = "https://api.telegram.org/bot{token}/{method}"
MAX_SEND = 45 * 1024 * 1024  # Telegram bots can send files up to 50 MB


def enabled():
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def _call(method, files=None, **params):
    """params go to Telegram as they are (including Telegram's own 'timeout' for long polling)."""
    http_timeout = int(params.get("timeout", 0)) + 30
    token = os.environ["TELEGRAM_BOT_TOKEN"].strip().strip('"').strip()
    if token.lower().startswith("bot") and ":" in token:
        token = token[3:]
    url = API.format(token=token, method=method)
    for attempt in range(3):
        try:
            if files:
                r = requests.post(url, data=params, files=files, timeout=300)
            else:
                r = requests.post(url, json=params, timeout=http_timeout)
            data = r.json()
            if data.get("ok"):
                return data.get("result")
            raise RuntimeError(f"Telegram {method}: {data.get('description')}")
        except (requests.RequestException, ValueError):
            if attempt == 2:
                raise
            time.sleep(5)


def send_text(text):
    if enabled():
        try:
            _call("sendMessage", chat_id=os.environ["TELEGRAM_CHAT_ID"], text=text)
        except Exception as e:  # noqa: BLE001
            print(f"  Telegram message failed: {e}")


def _small_copy(video, work):
    """Telegram limit is 50 MB: send a lighter copy if needed (the real upload uses the full video)."""
    if os.path.getsize(video) <= MAX_SEND:
        return video
    small = os.path.join(work, "telegram_preview.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf", "scale=720:-2",
                    "-c:v", "libx264", "-crf", "30", "-preset", "veryfast", "-c:a", "aac", "-b:a", "96k",
                    small], check=True)
    return small


def _caption(story, post_note):
    part = f"  (قسط {story['part']}/{story['parts']})" if story.get("parts", 1) > 1 else ""
    lines = [
        (f"#{story['no']} " if story.get("no") else "") + "🎬 نئی کہانی تیار ہے" + part,
        f"📖 {story.get('title', '')}",
        f"🔤 {story.get('title_roman', '')}",
        f"💡 سبق: {story.get('moral', '')}",
        "",
        post_note,
        "✅ Approve = post karo     ❌ Reject = post na karo",
    ]
    return "\n".join(lines)[:1000]


def _preview_details(story):
    """Before the video: thumbnail + title, description and tags exactly as they will be posted."""
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    meta = story.get("seo")
    thumb = story.get("_thumb")
    if thumb and os.path.exists(thumb):
        with open(thumb, "rb") as f:
            _call("sendPhoto", files={"photo": ("thumbnail.jpg", f, "image/jpeg")}, chat_id=chat,
                  caption=(f"#{story['no']} " if story.get("no") else "") + "🖼️ Thumbnail")
    if meta:
        text = ((f"#{story['no']} " if story.get("no") else "") + f"📝 TITLE:\n{meta['youtube_title']}\n\n📄 DESCRIPTION:\n{meta['description']}\n\n"
                f"🏷️ TAGS ({len(meta['tags'])}):\n{', '.join(meta['tags'])}")
        _call("sendMessage", chat_id=chat, text=text[:4000])
        moral = str(story.get("moral", "")).removeprefix("سبق:").strip()
        cap = "\n".join(x for x in [meta.get("title", ""), story.get("description", ""),
                                     f"💡 سبق: {moral}" if moral else "",
                                     " ".join(h for h in meta.get("hashtags", []) if h.lower() != "#shorts")] if x)
        _call("sendMessage", chat_id=chat, text=("📲 TikTok CAPTION (copy karein):\n\n" + cap)[:4000])


def notify(video, story, work, note):
    """Just show the video (no buttons, no waiting) - used while uploads are switched off."""
    try:
        _preview_details(story)
    except Exception as e:  # noqa: BLE001
        print(f"  details not sent: {e}")
    with open(_small_copy(video, work), "rb") as f:
        _call("sendVideo", files={"video": ("story.mp4", f, "video/mp4")},
              chat_id=str(os.environ["TELEGRAM_CHAT_ID"]).strip(),
              caption=_caption(story, note).replace("✅ Approve = post karo     ❌ Reject = post na karo", ""),
              supports_streaming="true")


HELP = ("Aap mujhe yahan likh bhi sakte hain:\n"
        "• title: naya title  → isi video ka title badal dunga\n"
        "• koi bhi aur baat (jaise \"awaaz dheemi karo\", \"kahani lambi ho\") → note kar lunga; aage ki "
        "har kahani mein khayal rakhunga, aur 🔄 dabane par nayi video mein bhi.")


def ask(video, story, work, wait_seconds, post_note, can_remake=True):
    """Returns (decision, notes). decision: approved | rejected | timeout | thumbnail | remake | title:<text>.
    notes: anything else the owner wrote while deciding."""
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    rid = uuid.uuid4().hex[:10]
    rows = [[{"text": "✅ Approve", "callback_data": f"ok:{rid}"}],
            [{"text": "🖼️ Thumbnail badlo", "callback_data": f"th:{rid}"}]]
    if can_remake:
        rows[1].append({"text": "🔄 Nayi video banao", "callback_data": f"re:{rid}"})
    rows.append([{"text": "❌ Aaj ye post na karo", "callback_data": f"no:{rid}"}])
    keyboard = {"inline_keyboard": rows}
    names = {"ok": "approved", "no": "rejected", "th": "thumbnail", "re": "remake"}

    # messages the owner wrote since the last run are kept as notes; old button presses are ignored
    old = _call("getUpdates", timeout=0) or []
    offset = old[-1]["update_id"] + 1 if old else None
    early = [(u.get("message") or {}).get("text", "").strip() for u in old
             if str((u.get("message") or {}).get("chat", {}).get("id")) == chat]
    early = [t[:300] for t in early if t and not t.startswith("/")]
    try:
        _preview_details(story)
    except Exception as e:  # noqa: BLE001
        print(f"  details not sent: {e}")
    with open(_small_copy(video, work), "rb") as f:
        msg = _call("sendVideo", files={"video": ("story.mp4", f, "video/mp4")}, chat_id=chat,
                    caption=_caption(story, post_note).replace(
                        "✅ Approve = post karo     ❌ Reject = post na karo", "Neeche button dabayein 👇"),
                    supports_streaming="true", reply_markup=json.dumps(keyboard))
    msg_id = msg["message_id"]
    print(f"  sent to Telegram, waiting up to {wait_seconds / 60:.0f} min for an answer")

    end, decision, notes = time.time() + wait_seconds, None, list(early)
    if early:
        send_text(f"📝 Aap ke {len(early)} purane message mil gaye, note kar liye.")
    while time.time() < end and not decision:
        params = {"timeout": int(min(50, max(1, end - time.time()))),
                  "allowed_updates": ["callback_query", "message"]}
        if offset is not None:
            params["offset"] = offset
        try:
            updates = _call("getUpdates", **params) or []
        except Exception as e:  # noqa: BLE001  (network hiccup: keep waiting)
            print(f"  Telegram poll problem: {e}")
            time.sleep(10)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            cq = u.get("callback_query")
            if cq:
                key, _, r = (cq.get("data") or "").partition(":")
                ok = str(cq.get("from", {}).get("id")) == chat and r == rid and key in names
                try:
                    _call("answerCallbackQuery", callback_query_id=cq["id"],
                          text="Theek hai ✅" if ok else "Ye purani video hai.")
                except Exception:  # noqa: BLE001
                    pass
                if ok:
                    decision = names[key]
                    break
                continue
            m = u.get("message") or {}
            text = (m.get("text") or "").strip()
            if str(m.get("chat", {}).get("id")) != chat or not text:
                continue
            if text.startswith("/"):
                send_text(HELP)
                continue
            low = text.lower()
            if low.startswith(("title:", "title :", "ٹائٹل:", "عنوان:")):
                decision = "title:" + text.split(":", 1)[1].strip()
                break
            notes.append(text[:300])
            send_text("📝 Note kar liya. Aage ki kahaniyon mein iska khayal rakhunga.\n"
                      "Isi video ke liye: 🔄 dabayein to is note ke saath nayi video banegi.")

    try:
        _call("editMessageReplyMarkup", chat_id=chat, message_id=msg_id, reply_markup={"inline_keyboard": []})
    except Exception:  # noqa: BLE001
        pass
    decision = decision or "timeout"
    reply = {"approved": "✅ Approved. Waqt par charon platforms par post hogi.",
             "rejected": "❌ Theek hai, ye video post nahi hogi.",
             "timeout": "⏰ Waqt khatam, jawab nahi mila. Ye video post nahi hogi.",
             "thumbnail": "🖼️ Naya thumbnail bana raha hun...",
             "remake": ""}.get(decision, "✏️ Title badal diya. Naya preview aa raha hai...")
    if reply:
        send_text(reply)
    return decision, notes
