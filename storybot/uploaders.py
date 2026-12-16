"""Uploads the finished short to YouTube, Facebook, Instagram and TikTok using their official free APIs."""
import os
import subprocess
import time

import requests


def display_title(story):
    t = story["title"]
    if story.get("title_roman"):
        t = f"{t} | {story['title_roman']}"
    if story.get("parts", 1) > 1:
        t = f"{t} (Ep {story['part']}/{story['parts']})"
    return t


def _caption(story, max_len=2000, with_title=True):
    meta = story.get("seo")
    if meta:
        text = (meta["title"] + "\n\n" if with_title else "") + meta["description"]
        return text[:max_len]
    tags = " ".join(story.get("hashtags", [])[:15])
    parts = [display_title(story)] if with_title else []
    moral = story.get("moral", "") if story.get("part", 1) == story.get("parts", 1) else ""
    parts += [story.get("description", ""), f"Moral: {moral}" if moral else "",
              story.get("channel_line", "Original story. Pictures, voices and music made with AI."), tags]
    return "\n\n".join(p for p in parts if p)[:max_len]


# ---------------- YouTube ----------------

def youtube(video, story, cfg):
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        None,
        refresh_token=os.environ["YT_REFRESH_TOKEN"],
        client_id=os.environ["YT_CLIENT_ID"],
        client_secret=os.environ["YT_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    meta = story.get("seo", {})
    title = meta.get("youtube_title") or display_title(story)[:90]
    if "#shorts" not in title.lower():
        title = f"{title} #shorts"[:100]
    body = {
        "snippet": {
            "title": title,
            "description": _caption(story, 4900, with_title=False),
            "tags": meta.get("tags") or story.get("tags", [])[:25],
            "categoryId": "24",  # Entertainment
            "defaultLanguage": story.get("lang_code", "ur"),
            "defaultAudioLanguage": story.get("lang_code", "ur"),
        },
        "status": {
            "privacyStatus": cfg.get("youtube_privacy", "private"),
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,  # honest AI label (YouTube policy)
        },
    }
    media = MediaFileUpload(video, mimetype="video/mp4", chunksize=-1, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    thumb = story.get("_thumb")
    if thumb and os.path.exists(thumb):
        try:
            yt.thumbnails().set(videoId=resp["id"], media_body=MediaFileUpload(thumb, mimetype="image/jpeg")).execute()
            print("  youtube: thumbnail set")
        except Exception as e:  # noqa: BLE001  (needs a phone-verified channel)
            print(f"  youtube: thumbnail not set ({str(e)[:160]})")
    return f"https://youtube.com/shorts/{resp['id']}"


# ---------------- Facebook Page Reels ----------------

def facebook(video, story, cfg):
    v = cfg.get("graph_version", "v23.0")
    page = os.environ["FB_PAGE_ID"]
    token = os.environ["FB_PAGE_TOKEN"]
    size = os.path.getsize(video)

    r = requests.post(f"https://graph.facebook.com/{v}/{page}/video_reels",
                      data={"upload_phase": "start", "access_token": token}, timeout=60)
    r.raise_for_status()
    vid = r.json()["video_id"]

    with open(video, "rb") as f:
        r = requests.post(f"https://rupload.facebook.com/video-upload/{v}/{vid}",
                          headers={"Authorization": f"OAuth {token}", "offset": "0",
                                   "file_size": str(size)},
                          data=f, timeout=600)
    r.raise_for_status()

    r = requests.post(f"https://graph.facebook.com/{v}/{page}/video_reels", data={
        "upload_phase": "finish", "video_id": vid, "access_token": token,
        "video_state": "PUBLISHED" if cfg.get("facebook_publish", True) else "DRAFT",
        "title": display_title(story)[:100],
        "description": _caption(story, 2000),
    }, timeout=60)
    r.raise_for_status()
    return f"https://www.facebook.com/reel/{vid}"


# ---------------- Instagram Reels ----------------

def instagram(video, story, cfg):
    v = cfg.get("graph_version", "v23.0")
    ig = os.environ["IG_USER_ID"]
    token = os.environ.get("IG_TOKEN") or os.environ["FB_PAGE_TOKEN"]
    size = os.path.getsize(video)

    r = requests.post(f"https://graph.facebook.com/{v}/{ig}/media", data={
        "media_type": "REELS", "upload_type": "resumable",
        "caption": _caption(story, 2200),
        "share_to_feed": "true" if cfg.get("instagram_share_to_feed", True) else "false",
        "access_token": token,
    }, timeout=60)
    r.raise_for_status()
    container = r.json()["id"]

    with open(video, "rb") as f:
        r = requests.post(f"https://rupload.facebook.com/ig-api-upload/{v}/{container}",
                          headers={"Authorization": f"OAuth {token}", "offset": "0",
                                   "file_size": str(size)},
                          data=f, timeout=600)
    r.raise_for_status()

    for _ in range(60):  # wait up to ~10 min for Instagram to process
        s = requests.get(f"https://graph.facebook.com/{v}/{container}",
                         params={"fields": "status_code,status", "access_token": token},
                         timeout=30).json()
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram processing failed: {s}")
        time.sleep(10)
    else:
        raise RuntimeError("Instagram took too long to process the video")

    r = requests.post(f"https://graph.facebook.com/{v}/{ig}/media_publish",
                      data={"creation_id": container, "access_token": token}, timeout=60)
    r.raise_for_status()
    return f"instagram media {r.json().get('id')}"


# ---------------- TikTok ----------------

TT = "https://open.tiktokapis.com/v2"


def _tiktok_token():
    from .tiktok_auth import access_token
    return access_token()


def _tiktok_inbox(video, h, size):
    """Until TikTok approves the app, direct posts can only be private. So the video goes to the
    owner's TikTok inbox (drafts) instead: TikTok sends a notification, one tap posts it publicly."""
    r = requests.post(f"{TT}/post/publish/inbox/video/init/", headers=h, json={
        "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": size, "total_chunk_count": 1},
    }, timeout=60).json()
    if r.get("error", {}).get("code") not in (None, "ok"):
        raise RuntimeError(f"TikTok inbox init failed: {r}")
    with open(video, "rb") as f:
        up = requests.put(r["data"]["upload_url"], data=f, timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Length": str(size),
            "Content-Range": f"bytes 0-{size - 1}/{size}"})
    up.raise_for_status()
    return f"tiktok inbox {r['data']['publish_id']} (open TikTok -> notification -> Post)"


def tiktok(video, story, cfg):
    token = _tiktok_token()
    h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8"}
    size = os.path.getsize(video)
    if cfg.get("tiktok_mode", "inbox") == "inbox":
        return _tiktok_inbox(video, h, size)

    info = requests.post(f"{TT}/post/publish/creator_info/query/", headers=h, timeout=60).json()
    creator = info.get("data", {}) or {}
    options = creator.get("privacy_level_options", [])
    privacy = cfg.get("tiktok_privacy", "SELF_ONLY")
    if options and privacy not in options:
        privacy = "SELF_ONLY" if "SELF_ONLY" in options else options[0]

    title = f"{display_title(story)} {' '.join(story.get('hashtags', [])[:6])}"[:2200]
    post_info = {"title": title, "privacy_level": privacy,
                 "disable_comment": False, "disable_duet": False, "disable_stitch": False}
    if cfg.get("tiktok_mode") == "ask":
        # the owner chooses everything on Telegram (TikTok's Direct Post rules); nothing is posted without "Post"
        from . import approval
        limit = creator.get("max_video_post_duration_sec")
        try:
            secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                         "csv=p=0", video], capture_output=True, text=True).stdout.strip())
        except Exception:  # noqa: BLE001
            secs = 0
        if limit and secs > limit:
            approval.send_text(f"TikTok: video {limit} second se lambi hai, drafts mein bhej raha hoon.")
            return _tiktok_inbox(video, h, size)
        choice, s = approval.tiktok_settings(creator, title)
        if choice == "skip":
            return "skipped by owner"
        if choice == "drafts":
            return _tiktok_inbox(video, h, size)
        privacy = s["privacy"]
        post_info = {"title": s["title"], "privacy_level": privacy, "disable_comment": s["disable_comment"],
                     "disable_duet": s["disable_duet"], "disable_stitch": s["disable_stitch"],
                     "brand_organic_toggle": s["brand_organic"], "brand_content_toggle": False}
    post_info["is_aigc"] = True  # honest AI-generated label
    r = requests.post(f"{TT}/post/publish/video/init/", headers=h, json={
        "post_info": post_info,
        "source_info": {"source": "FILE_UPLOAD", "video_size": size,
                        "chunk_size": size, "total_chunk_count": 1},
    }, timeout=60).json()
    if r.get("error", {}).get("code") not in (None, "ok"):
        print(f"  TikTok private post not allowed ({r.get('error')}), sending to drafts instead")
        return _tiktok_inbox(video, h, size)
    publish_id = r["data"]["publish_id"]
    upload_url = r["data"]["upload_url"]

    with open(video, "rb") as f:
        up = requests.put(upload_url, data=f, timeout=600, headers={
            "Content-Type": "video/mp4", "Content-Length": str(size),
            "Content-Range": f"bytes 0-{size - 1}/{size}"})
    up.raise_for_status()

    for _ in range(40):
        s = requests.post(f"{TT}/post/publish/status/fetch/", headers=h,
                          json={"publish_id": publish_id}, timeout=30).json()
        status = s.get("data", {}).get("status")
        if status == "PUBLISH_COMPLETE":
            return f"tiktok {publish_id} ({privacy})"
        if status == "FAILED":
            raise RuntimeError(f"TikTok publish failed: {s}")
        time.sleep(10)
    return f"tiktok {publish_id} (still processing, {privacy})"


# ---------------- Facebook + Instagram through Make.com (free) ----------------
# Meta's developer site is closed for this account, so Facebook Reels and Instagram Reels go through Make.com,
# an official Meta partner: GitHub gives Make the video link + caption, Make posts it with its own Meta app.

def _public_video_url(video):
    """A direct .mp4 link Meta can download (Instagram needs a link, not a file).
    First our own website (GitHub Pages), then free file hosts as a backup."""
    try:
        from .hosting import public_video_url
        return public_video_url(video)
    except Exception as e:  # noqa: BLE001
        print(f"  own website hosting failed ({str(e)[:160]}), trying free file hosts")
    hosts = [
        ("catbox", lambda f: requests.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"},
                                           files={"fileToUpload": ("story.mp4", f, "video/mp4")}, timeout=300)),
        ("0x0", lambda f: requests.post("https://0x0.st", files={"file": ("story.mp4", f, "video/mp4")},
                                        headers={"User-Agent": "storybot/1.0"}, timeout=300)),
    ]
    last = None
    for name, send in hosts:
        try:
            with open(video, "rb") as f:
                r = send(f)
            url = r.text.strip()
            if r.status_code == 200 and url.startswith("https://") and url.endswith(".mp4"):
                return url
            last = f"{name}: {r.status_code} {url[:120]}"
        except Exception as e:  # noqa: BLE001
            last = f"{name}: {e}"
    raise RuntimeError(f"could not host the video for Make ({last})")


def make_url():
    url = os.environ["MAKE_WEBHOOK_URL"].strip().strip('"').strip()
    return url if url.startswith("http") else "https://" + url


def make_meta(video, story, cfg):
    url = _public_video_url(video)
    meta = story.get("seo", {})
    payload = {"video_url": url, "title": meta.get("title") or display_title(story),
               "caption": _caption(story, 2100), "facebook": bool(cfg["platforms"].get("facebook")),
               "instagram": bool(cfg["platforms"].get("instagram"))}
    r = requests.post(make_url(), json=payload, timeout=120)
    if r.status_code >= 300:
        raise RuntimeError(f"Make webhook {r.status_code}: {r.text[:200]}")
    return f"sent to Make ({r.text.strip()[:60] or 'accepted'})"


UPLOADERS = {"youtube": youtube, "facebook": facebook, "instagram": instagram, "tiktok": tiktok,
             "make_meta": make_meta}
