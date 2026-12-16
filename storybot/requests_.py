"""Owner asks for an extra video from Telegram, e.g.  "video: ek imandar bachay ki kahani".
A request starts the StoryBot workflow at once with that idea (approval as usual)."""
import os
import re

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEEN = os.path.join(ROOT, "telegram_seen.txt")
PAT = re.compile(r"^\s*(nayi video|new video|video|ویڈیو|نئی ویڈیو)\s*[:\-–]?\s*", re.I)


def topic_of(text):
    """'video: <idea>' -> idea ('' = any new story). None = not a request."""
    m = PAT.match(text or "")
    if not m:
        return None
    return text[m.end():].strip()[:500]


def seen_id():
    try:
        return int(open(SEEN).read().strip() or 0)
    except (OSError, ValueError):
        return 0


def mark_seen(update_id):
    if update_id > seen_id():
        with open(SEEN, "w") as f:
            f.write(str(update_id))


def dispatch(topic):
    repo, token = os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"]
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/storybot.yml/dispatches",
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                      json={"ref": "main", "inputs": {"topic": topic or "any"}}, timeout=60)
    if r.status_code >= 300:
        raise RuntimeError(f"{r.status_code} {r.text[:200]}")
