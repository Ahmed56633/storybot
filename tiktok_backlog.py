"""Posts the latest finished videos, oldest first, to the platforms in PLATFORMS:
  make_meta = Facebook + Instagram Reels (public, through Make.com)
  tiktok    = TikTok private post, or TikTok drafts while TikTok does not allow private posts
Run it from Actions -> "Post latest videos (backlog)"."""
import json
import os
import sys
import tempfile
import time

import yaml

from send_pack import artifacts_for_runs, latest_artifacts, unpack
from storybot import approval
from storybot.uploaders import make_meta, tiktok

LABEL = {"tiktok": "TikTok", "make_meta": "Facebook + Instagram"}


def main():
    count = int(os.environ.get("COUNT") or 4)
    platforms = [p.strip() for p in (os.environ.get("PLATFORMS") or "make_meta,tiktok").split(",") if p.strip()]
    cfg = yaml.safe_load(open("config.yaml", encoding="utf-8"))
    if cfg.get("tiktok_mode") != "ask":
        cfg["tiktok_mode"], cfg["tiktok_privacy"] = "direct", "SELF_ONLY"
    runs = [r.strip() for r in (os.environ.get("RUNS") or "").split(",") if r.strip()]
    arts = artifacts_for_runs(runs) if runs else latest_artifacts(count)
    done, short = [], []
    for n, art in enumerate(arts, 1):
        work = tempfile.mkdtemp()
        try:
            files = unpack(art, work)
            story = json.load(open(files["story.json"], encoding="utf-8"))["story"]
        except Exception as e:  # noqa: BLE001
            done.append(f"#{n} FAILED: {e}")
            continue
        for name in platforms:
            if name == "make_meta" and n > 1:
                time.sleep(8 * 60)  # the website keeps one video: give Meta time to fetch the previous one
            try:
                res = {"tiktok": tiktok, "make_meta": make_meta}[name](files["short.mp4"], story, cfg)
            except Exception as e:  # noqa: BLE001
                res = f"FAILED: {e}"
            done.append(f"#{n} {story.get('title_roman') or story.get('title')} | {LABEL[name]}: {res}")
            short.append(approval.simple_status({name: res}).split("\n", 1)[1].replace(":", f" #{n}:", 1))
            print(done[-1])
    approval.send_text("📤 Upload ka haal:\n" + "\n".join(short))
    if done and all("FAILED" in d for d in done):
        sys.exit(1)


if __name__ == "__main__":
    main()
