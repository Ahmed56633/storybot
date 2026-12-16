"""Every few minutes: looks for 'video: ...' messages from the owner on Telegram and starts a video for each."""
import os

from storybot import approval
from storybot import requests_ as req


def main():
    if not approval.enabled():
        return
    chat = str(os.environ["TELEGRAM_CHAT_ID"]).strip()
    seen = req.seen_id()
    updates = approval._call("getUpdates", timeout=0, allowed_updates=["message", "callback_query", "channel_post"]) or []
    try:
        from storybot.youtube_pack import learn
        learn(updates)
    except Exception as e:  # noqa: BLE001
        print(f"YouTube section check failed: {e}")  # no offset: nothing is used up
    for u in updates:
        m = u.get("message") or {}
        if u["update_id"] <= seen or str(m.get("chat", {}).get("id")) != chat:
            continue
        topic = req.topic_of(m.get("text", ""))
        if topic is None:
            continue
        req.mark_seen(u["update_id"])
        try:
            req.dispatch(topic)
            approval.send_text("✅ Nayi video ki request mil gayi" + (f": {topic}" if topic else "") +
                               "\nBan kar Telegram par aayegi (takreeban 30-60 minute). "
                               "Agar abhi koi aur video ban rahi ho to us ke baad.")
        except Exception as e:  # noqa: BLE001
            print(f"dispatch failed: {e}")
            approval.send_text("❌ Request shuru nahi ho saki. Thori der baad dobara likhein.")


if __name__ == "__main__":
    main()
