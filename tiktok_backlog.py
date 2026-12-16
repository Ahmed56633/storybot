"""Posts the latest finished videos to TikTok as PRIVATE (only the owner sees them), oldest first.
The owner then opens each one in the TikTok app and changes 'Who can watch' to Everyone.
Run it from Actions -> "TikTok: post latest videos as private"."""
import json
import os
import sys
import tempfile

import yaml

from send_pack import latest_artifacts, unpack
from storybot import approval
from storybot.uploaders import tiktok


def main():
    count = int(os.environ.get("COUNT") or 4)
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    cfg["tiktok_mode"], cfg["tiktok_privacy"] = "direct", "SELF_ONLY"
    arts = latest_artifacts(count)
    done = []
    for n, art in enumerate(arts, 1):
        work = tempfile.mkdtemp()
        try:
            files = unpack(art, work)
            story = json.load(open(files["story.json"], encoding="utf-8"))["story"]
            res = tiktok(files["short.mp4"], story, cfg)
            done.append(f"#{n} {story.get('title_roman') or story.get('title')}: {res}")
            print(done[-1])
        except Exception as e:  # noqa: BLE001
            done.append(f"#{n} FAILED: {e}")
            print(done[-1])
    approval.send_text("📲 TikTok (Private):\n" + "\n".join(done) +
                       "\n\nTikTok app → Profile → 🔒 video → ⋯ → Privacy → Everyone")
    if not any("FAILED" not in d for d in done):
        sys.exit(1)


if __name__ == "__main__":
    main()
