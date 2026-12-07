"""One-time check: uploads the last preview video to YouTube as PRIVATE, to prove the keys work."""
import json
import sys

import yaml

from storybot import uploaders

folder = sys.argv[1] if len(sys.argv) > 1 else "preview"
with open("config.yaml", encoding="utf-8") as f:
    cfg = yaml.safe_load(f)
with open(f"{folder}/story.json", encoding="utf-8") as f:
    story = json.load(f)["story"]
cfg["youtube_privacy"] = "private"
url = uploaders.youtube(f"{folder}/short.mp4", story, cfg)
print("YouTube upload OK (private):", url)
