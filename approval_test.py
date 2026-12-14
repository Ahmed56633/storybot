"""One-click check: sends the last preview video to Telegram with Approve/Reject and waits 15 min."""
import json
import sys

from storybot import approval

folder = sys.argv[1] if len(sys.argv) > 1 else "preview"
with open(f"{folder}/story.json", encoding="utf-8") as f:
    story = json.load(f)["story"]
if not approval.enabled():
    sys.exit("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID secrets are missing")
print("Result:", approval.ask(f"{folder}/short.mp4", story, "/tmp", 15 * 60, "TEST: koi bhi button dabayein, kuch post nahi hoga."))
