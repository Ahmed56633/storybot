"""Puts the approved video on our own website (GitHub Pages, branch 'site') so Facebook/Instagram
(through Make) can download it from a normal https link. Free and reliable.

The 'site' branch is rebuilt from scratch every time (website pages from docs/ + only the newest video),
so the repository does not grow with old videos.
"""
import os
import shutil
import subprocess
import tempfile
import time

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def pages_base():
    repo = os.environ.get("GITHUB_REPOSITORY", "Ahmed56633/storybot")
    owner, name = repo.split("/")
    return f"https://{owner.lower()}.github.io/{name}/"


def publish_site(video=None):
    """Push docs/ (+ the video as v/<stamp>.mp4) to the 'site' branch. Returns the video URL or None."""
    token, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (token and repo):
        raise RuntimeError("GITHUB_TOKEN / GITHUB_REPOSITORY missing")
    work = tempfile.mkdtemp(prefix="site_")
    shutil.copytree(os.path.join(ROOT, "docs"), work, dirs_exist_ok=True)
    rel = None
    if video:
        os.makedirs(os.path.join(work, "v"), exist_ok=True)
        rel = f"v/{time.strftime('%Y%m%d-%H%M%S')}.mp4"
        shutil.copy(video, os.path.join(work, rel))
    _run(["git", "init", "-q", "-b", "site"], work)
    _run(["git", "add", "-A"], work)
    _run(["git", "-c", "user.name=storybot", "-c", "user.email=storybot@users.noreply.github.com",
          "commit", "-qm", "site + latest video"], work)
    _run(["git", "push", "-qf", f"https://x-access-token:{token}@github.com/{repo}.git", "site"], work)
    shutil.rmtree(work, ignore_errors=True)
    return pages_base() + rel if rel else None


def public_video_url(video, wait_minutes=8):
    url = publish_site(video)
    end = time.time() + wait_minutes * 60
    while time.time() < end:  # GitHub Pages needs a minute or two to deploy
        try:
            r = requests.head(url, timeout=20, allow_redirects=True)
            if r.status_code == 200 and "video" in r.headers.get("content-type", ""):
                return url
        except requests.RequestException:
            pass
        time.sleep(15)
    raise RuntimeError(f"video not live on the website yet: {url} (is GitHub Pages set to the 'site' branch?)")
