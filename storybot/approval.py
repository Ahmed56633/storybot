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

from .requests_ import dispatch as _dispatch, mark_seen as _mark, seen_id as _seen, topic_of as _request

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


def _no(story):
    return f"#{story['no']}" if story.get("no") else "#"


def _caption(story, post_note):
    part = f" (Ep {story['part']}/{story['parts']})" if story.get("parts", 1) > 1 else ""
    lines = [f"{_no(story)} 🎬 {story.get('title', '')}{part}"]
    if post_note:
        lines += ["", post_note]
    return "\n".join(lines)[:1000]


NAMES = {"youtube": "YouTube", "tiktok": "TikTok", "make_meta": "Facebook + Instagram",
         "facebook": "Facebook", "instagram": "Instagram"}


def simple_status(results, story=None):
    """Plain words for the owner: posted or not. No error codes."""
    lines = [f"{_no(story) if story else ''} 📤 Upload ka haal:".strip()]
    for k, v in results.items():
        v = str(v)
        if v.startswith("FAILED"):
            lines.append(f"❌ {NAMES.get(k, k)}: upload nahi hui")
        elif v.startswith("skipped"):
            lines.append(f"⏭️ {NAMES.get(k, k)}: aap ne chhor di")
        elif k == "tiktok" and "inbox" not in v:
            lines.append(f"✅ {NAMES.get(k, k)}: post ho gayi")
        elif k == "tiktok" or "inbox" in v:
            lines.append(f"📲 {NAMES.get(k, k)}: drafts mein chali gayi (caption paste karke Post karein)")
        else:
            lines.append(f"✅ {NAMES.get(k, k)}: upload ho gayi")
    return "\n".join(lines)


def social_caption(story):
    """One short caption for TikTok / Instagram / Facebook / YouTube description."""
    meta = story.get("seo") or {}
    moral = str(story.get("moral", "")).removeprefix("سبق:").strip()
    tags = " ".join(h for h in meta.get("hashtags", []) if h.lower() != "#shorts")
    return "\n".join(x for x in [story.get("description", ""), f"💡 سبق: {moral}" if moral else "", tags] if x)


def copy_text(story, label=None):
    """Everything to copy for one video, in ONE short message."""
    meta = story.get("seo") or {}
    label = label or _no(story)
    return (f"{label} 📋 COPY\n\n"
            f"▶️ TITLE:\n{meta.get('youtube_title') or story.get('title', '')}\n\n"
            f"📝 CAPTION / DESCRIPTION:\n{social_caption(story)}\n\n"
            f"🏷️ TAGS: {', '.join(meta.get('tags', [])[:8])}")[:4000]


def _preview_details(story):
    """Before the video: thumbnail, then one copy message (title, caption, tags)."""
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    _call("sendMessage", chat_id=chat, text=f"━━━━━━━━━━ {_no(story)} ━━━━━━━━━━")
    thumb = story.get("_thumb")
    if thumb and os.path.exists(thumb):
        with open(thumb, "rb") as f:
            _call("sendPhoto", files={"photo": ("thumbnail.jpg", f, "image/jpeg")}, chat_id=chat,
                  caption=f"{_no(story)} 🖼️ Thumbnail")
    if story.get("seo"):
        _call("sendMessage", chat_id=chat, text=copy_text(story))


def notify(video, story, work, note):
    """Just show the video (no buttons, no waiting) - used while uploads are switched off."""
    try:
        _preview_details(story)
    except Exception as e:  # noqa: BLE001
        print(f"  details not sent: {e}")
    with open(_small_copy(video, work), "rb") as f:
        _call("sendVideo", files={"video": ("story.mp4", f, "video/mp4")},
              chat_id=str(os.environ["TELEGRAM_CHAT_ID"]).strip(),
              caption=_caption(story, note),
              supports_streaming="true")


HELP = ("Aap mujhe yahan likh bhi sakte hain:\n"
        "• video: kahani ka idea  → us idea par nayi video bana kar bhej dunga (sirf 'nayi video' = koi bhi nayi kahani)\n"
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
    try:
        from .youtube_pack import learn
        learn(old)
    except Exception as e:  # noqa: BLE001
        print(f"  YouTube section check failed: {e}")
    offset = old[-1]["update_id"] + 1 if old else None
    early = [(u.get("message") or {}).get("text", "").strip() for u in old
             if str((u.get("message") or {}).get("chat", {}).get("id")) == chat]
    early = [t[:300] for t in early if t and not t.startswith("/") and _request(t) is None]
    try:
        _preview_details(story)
    except Exception as e:  # noqa: BLE001
        print(f"  details not sent: {e}")
    with open(_small_copy(video, work), "rb") as f:
        msg = _call("sendVideo", files={"video": ("story.mp4", f, "video/mp4")}, chat_id=chat,
                    caption=_caption(story, post_note + "\nNeeche button dabayein 👇"),
                    supports_streaming="true", reply_markup=json.dumps(keyboard))
    msg_id = msg["message_id"]
    print(f"  sent to Telegram, waiting up to {wait_seconds / 60:.0f} min for an answer")

    end, decision, notes = time.time() + wait_seconds, None, list(early)
    if early:
        send_text(f"📝 Aap ke {len(early)} purane message mil gaye, note kar liye.")
    while time.time() < end and not decision:
        params = {"timeout": int(min(50, max(1, end - time.time()))),
                  "allowed_updates": ["callback_query", "message", "channel_post"]}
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
            topic = _request(text)
            if topic is not None:
                if u["update_id"] > _seen():
                    _mark(u["update_id"])
                    try:
                        _dispatch(topic)
                        send_text("✅ Nayi video ki request mil gayi. Is video ke baad banegi.")
                    except Exception as e:  # noqa: BLE001
                        print(f"  request dispatch failed: {e}")
                        send_text("❌ Request shuru nahi ho saki. Thori der baad dobara likhein.")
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


# ---------------- TikTok post settings (TikTok's Direct Post rules) ----------------
# Before anything goes to TikTok the owner sees the account name, the caption, picks the privacy
# (no default), turns comments / duet / stitch on or off, says if it is promoted content, and sees
# TikTok's music notice. Only "Post to TikTok" posts it.

PRIVACY_NAMES = {"PUBLIC_TO_EVERYONE": "🌍 Sab log (Public)", "MUTUAL_FOLLOW_FRIENDS": "👥 Friends",
                 "FOLLOWER_OF_CREATOR": "👤 Followers", "SELF_ONLY": "🔒 Sirf main"}
MUSIC_NOTICE = "By posting, you agree to TikTok's Music Usage Confirmation."


def _tt_text(creator, caption, s):
    name = creator.get("creator_nickname") or creator.get("creator_username") or "TikTok"
    user = creator.get("creator_username")
    lines = [f"🎵 TikTok par post karein?", f"Account: {name}" + (f" (@{user})" if user else ""), "",
             f"Caption:\n{caption}", "",
             f"Privacy: {PRIVACY_NAMES.get(s['privacy'], s['privacy']) if s['privacy'] else '👇 chunein'}",
             "Comments " + ("✅" if not s["disable_comment"] else "❌") + " · Duet " + ("✅" if not s["disable_duet"] else "❌")
             + " · Stitch " + ("✅" if not s["disable_stitch"] else "❌"),
             "Promotion/brand content: " + ("✅ haan" if s["brand_organic"] else "❌ nahi"), "",
             "Caption badalne ke liye likhein: caption: naya caption", "",
             MUSIC_NOTICE]
    if s["brand_organic"]:
        lines.append("Your video will be labeled as 'Promotional content'.")
    return "\n".join(lines)


def _tt_keyboard(creator, s, rid):
    rows, opts = [], creator.get("privacy_level_options") or ["SELF_ONLY"]
    row = []
    for o in opts:
        mark = "• " if s["privacy"] == o else ""
        row.append({"text": mark + PRIVACY_NAMES.get(o, o), "callback_data": f"tp{opts.index(o)}:{rid}"})
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    toggles = []
    for key, label, locked in (("disable_comment", "Comments", creator.get("comment_disabled")),
                               ("disable_duet", "Duet", creator.get("duet_disabled")),
                               ("disable_stitch", "Stitch", creator.get("stitch_disabled"))):
        if not locked:
            toggles.append({"text": label + (" ❌" if s[key] else " ✅"), "callback_data": f"tg{key[8]}:{rid}"})
    if toggles:
        rows.append(toggles)
    rows.append([{"text": "Promotion " + ("✅" if s["brand_organic"] else "❌"), "callback_data": f"tb:{rid}"}])
    rows.append([{"text": "📤 Post to TikTok", "callback_data": f"tpost:{rid}"}])
    rows.append([{"text": "📲 Drafts mein bhejo", "callback_data": f"tdraft:{rid}"},
                 {"text": "⏭️ TikTok chhoro", "callback_data": f"tskip:{rid}"}])
    return {"inline_keyboard": rows}


def tiktok_settings(creator, caption, wait_seconds=45 * 60):
    """Returns ("post", settings) | ("drafts", None) | ("skip", None). No answer = drafts."""
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    rid = uuid.uuid4().hex[:8]
    opts = creator.get("privacy_level_options") or ["SELF_ONLY"]
    s = {"privacy": None, "disable_comment": bool(creator.get("comment_disabled")),
         "disable_duet": bool(creator.get("duet_disabled")), "disable_stitch": bool(creator.get("stitch_disabled")),
         "brand_organic": False, "title": caption}
    old = _call("getUpdates", timeout=0) or []
    offset = old[-1]["update_id"] + 1 if old else None
    msg = _call("sendMessage", chat_id=chat, text=_tt_text(creator, s["title"], s),
                reply_markup=_tt_keyboard(creator, s, rid))
    end, result = time.time() + wait_seconds, None
    while time.time() < end and not result:
        params = {"timeout": int(min(50, max(1, end - time.time()))), "allowed_updates": ["callback_query", "message"]}
        if offset is not None:
            params["offset"] = offset
        try:
            updates = _call("getUpdates", **params) or []
        except Exception as e:  # noqa: BLE001
            print(f"  Telegram poll problem: {e}")
            time.sleep(10)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            m = u.get("message") or {}
            text = (m.get("text") or "").strip()
            if str(m.get("chat", {}).get("id")) == chat and text.lower().startswith("caption:"):
                s["title"] = text.split(":", 1)[1].strip()[:2200] or s["title"]
            else:
                cq = u.get("callback_query")
                if not cq:
                    continue
                key, _, r = (cq.get("data") or "").partition(":")
                note = ""
                if r != rid or str(cq.get("from", {}).get("id")) != chat:
                    note = "Ye purana button hai."
                elif key.startswith("tp") and key[2:].isdigit():
                    s["privacy"] = opts[int(key[2:])]
                elif key.startswith("tg"):
                    k = {"c": "disable_comment", "d": "disable_duet", "s": "disable_stitch"}[key[2]]
                    s[k] = not s[k]
                elif key == "tb":
                    s["brand_organic"] = not s["brand_organic"]
                    if s["brand_organic"] and s["privacy"] == "SELF_ONLY":
                        s["privacy"] = None  # TikTok: promoted content cannot be private
                elif key == "tpost":
                    if not s["privacy"]:
                        note = "Pehle privacy chunein 👆"
                    else:
                        result = ("post", s)
                elif key == "tdraft":
                    result = ("drafts", None)
                elif key == "tskip":
                    result = ("skip", None)
                try:
                    _call("answerCallbackQuery", callback_query_id=cq["id"], text=note or "✅")
                except Exception:  # noqa: BLE001
                    pass
                if result:
                    break
            try:
                _call("editMessageText", chat_id=chat, message_id=msg["message_id"],
                      text=_tt_text(creator, s["title"], s), reply_markup=_tt_keyboard(creator, s, rid))
            except Exception:  # noqa: BLE001  ("message is not modified")
                pass
    try:
        _call("editMessageReplyMarkup", chat_id=chat, message_id=msg["message_id"], reply_markup={"inline_keyboard": []})
    except Exception:  # noqa: BLE001
        pass
    return result or ("drafts", None)


def published_notice(results, story, video):
    """Auto mode: only what was published (Facebook + Instagram), then the video and its TikTok
    description as separate messages, so the description copies cleanly."""
    if not enabled():
        return
    chat = os.environ["TELEGRAM_CHAT_ID"]
    title = (story.get("seo") or {}).get("title") or story.get("title_roman") or story.get("title", "")
    meta = str(results.get("make_meta", ""))
    if meta and not meta.startswith("FAILED"):
        send_text(f"{_no(story)} ✅ Publish ho gayi: {title}\nFacebook ✅  Instagram ✅")
    elif meta:
        send_text(f"{_no(story)} ❌ Facebook + Instagram par publish nahi hui: {title}")
    tt = str(results.get("tiktok", ""))
    try:
        if os.path.getsize(video) <= MAX_SEND:
            with open(video, "rb") as f:
                _call("sendVideo", files={"video": ("story.mp4", f, "video/mp4")}, chat_id=chat,
                      caption=f"{_no(story)} 🎵 TikTok video" + (" (drafts mein bhi bheji)" if "inbox" in tt else ""),
                      supports_streaming="true")
    except Exception as e:  # noqa: BLE001
        print(f"  TikTok video not sent: {e}")
    send_text(social_caption(story))
