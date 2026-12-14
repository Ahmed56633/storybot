"""Researcher + Competitor agents (free: YouTube Data API key, about 600 of the 10,000 free units a day).

Once a day it looks at which Urdu/Hindi story videos are getting the most views right now, which
channels are winning, and turns that into a few ABSTRACT story themes. The writer only gets the
themes (e.g. "a poor child's honesty is tested by a rich stranger"), never titles, names, plots or
lines from other people's videos, so every story stays 100% original.
Result is saved in research.json and a short report is sent to the owner on Telegram.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "research.json")
API = "https://www.googleapis.com/youtube/v3/"
DEFAULT_QUERIES = [("urdu kahani", "ur"), ("sabaq amoz kahani", "ur"), ("urdu moral story", "ur"),
                   ("emotional urdu story", "ur"), ("hindi moral kahani", "hi")]


def _today(cfg):
    tz = timezone(timedelta(hours=cfg["schedule"]["utc_offset_hours"]))
    return datetime.now(tz).strftime("%Y-%m-%d")


def load():
    try:
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _get(endpoint, **params):
    params["key"] = os.environ["YT_API_KEY"].strip()
    r = requests.get(API + endpoint, params=params, timeout=40)
    if r.status_code != 200:
        raise RuntimeError(f"YouTube {endpoint}: {r.status_code} {r.text[:200]}")
    return r.json()


def _chunks(items, n=50):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def _collect(cfg):
    rcfg = cfg.get("research", {})
    queries = [tuple(q) for q in rcfg.get("queries", [])] or DEFAULT_QUERIES
    since = (datetime.now(timezone.utc) - timedelta(days=rcfg.get("days", 14))).strftime("%Y-%m-%dT%H:%M:%SZ")
    ids = []
    for q, lang in queries:  # 100 units each
        data = _get("search", part="id", q=q, type="video", order="viewCount", maxResults=25,
                    publishedAfter=since, relevanceLanguage=lang, regionCode="PK", videoDuration="short")
        ids += [it["id"]["videoId"] for it in data.get("items", []) if it.get("id", {}).get("videoId")]
    ids = list(dict.fromkeys(ids))
    videos = []
    for part in _chunks(ids):  # 1 unit each
        videos += _get("videos", part="snippet,statistics", id=",".join(part)).get("items", [])
    chan_ids = list({v["snippet"]["channelId"] for v in videos})
    chans = {}
    for part in _chunks(chan_ids):
        for c in _get("channels", part="snippet,statistics", id=",".join(part)).get("items", []):
            chans[c["id"]] = c
    return videos, chans


def _rank(videos, chans):
    now = datetime.now(timezone.utc)
    rows = []
    for v in videos:
        sn, st = v["snippet"], v.get("statistics", {})
        views = int(st.get("viewCount", 0))
        age_h = max(1.0, (now - datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))).total_seconds() / 3600)
        ch = chans.get(sn["channelId"], {})
        subs = int(ch.get("statistics", {}).get("subscriberCount", 0) or 0)
        rows.append({
            "title": sn.get("title", "")[:120], "channel": sn.get("channelTitle", ""), "channel_id": sn["channelId"],
            "views": views, "views_per_hour": round(views / age_h, 1),
            "outlier": round(views / max(subs, 500), 2), "subs": subs,
            "url": f"https://youtube.com/shorts/{v['id']}",
            "about": (sn.get("description", "") or "")[:200],
            "tags": [t for t in sn.get("tags", [])][:30],
        })
    rows.sort(key=lambda r: r["views_per_hour"] * (1 + min(r["outlier"], 20)), reverse=True)
    comp = {}
    for r in rows:
        c = comp.setdefault(r["channel_id"], {"channel": r["channel"], "subs": r["subs"], "hits": 0, "views": 0})
        c["hits"] += 1
        c["views"] += r["views"]
    competitors = sorted(comp.values(), key=lambda c: c["views"], reverse=True)[:8]
    return rows[:15], competitors


def _top_tags(top, competitors):
    """Tags that several winning videos share (generic search words, not channel names)."""
    names = {c["channel"].lower() for c in competitors} | {r["channel"].lower() for r in top}
    count = {}
    for r in top:
        for t in {t.strip().lower() for t in r.get("tags", [])}:
            if 3 <= len(t) <= 40 and t not in names and not any(n and n in t for n in names):
                count[t] = count.get(t, 0) + 1
    return [t for t, n in sorted(count.items(), key=lambda x: -x[1]) if n >= 2][:20]


def _themes(top, cfg):
    from .llm import ask_json
    listing = "\n".join(f"- {r['title']} | {r['about'][:120]}" for r in top)
    prompt = f"""These Urdu/Hindi story Shorts are getting the most views this week:
{listing}

Study WHY they work and give us abstract story THEMES for our own channel.
Rules:
- Themes must be general ideas, never a copy: no titles, no character names, no exact plots, no lines.
- Family friendly moral stories only (no violence, romance, politics, religion debates, real people).
Answer only JSON:
{{"themes": ["6 short abstract themes in English, each 6-14 words"],
  "hooks": ["3 short opening-hook STYLES in English (how the first line grabs attention)"],
  "keywords": ["10 search phrases viewers type right now to find such videos, Roman Urdu/Hindi/English, 1-4 words, generic only (no channel or person names)"],
  "hashtags": ["5 generic trending hashtags for these stories, like #moralstory"],
  "note": "one sentence in Roman Urdu: what is trending this week"}}"""
    data = ask_json(prompt, cfg)
    return ([str(t) for t in data.get("themes", [])][:6], [str(h) for h in data.get("hooks", [])][:3],
            str(data.get("note", ""))[:200], [str(k).strip() for k in data.get("keywords", [])][:10],
            [str(h).strip() for h in data.get("hashtags", [])][:5])


def _report(res):
    from . import approval
    lines = ["🔎 Aaj ki research (Researcher + Competitor agent)", res.get("note", ""), "", "📈 Trending themes:"]
    lines += [f"{i}. {t}" for i, t in enumerate(res["themes"], 1)]
    if res.get("keywords"):
        lines += ["", "🔑 Aaj ke SEO keywords: " + ", ".join(res["keywords"][:8])]
    if res.get("hashtags"):
        lines += ["#️⃣ Trending hashtags: " + " ".join(res["hashtags"])]
    lines += ["", "🏆 Sab se aage channels (2 hafte):"]
    lines += [f"• {c['channel']}: {c['hits']} hit videos, {c['views']:,} views, {c['subs']:,} subs"
              for c in res["competitors"][:5]]
    if res["top_videos"]:
        t = res["top_videos"][0]
        lines += ["", f"🔥 Sab se tez video: {t['views']:,} views ({t['views_per_hour']:,}/ghanta)", t["url"]]
    lines += ["", "Kahaniyan in themes se sirf idea leti hain, copy kuch nahi hota."]
    approval.send_text("\n".join(lines)[:4000])


def daily(cfg):
    """Fresh research once a day; otherwise returns the saved one. Never stops the video if it fails."""
    res = load()
    fresh = res.get("date") == _today(cfg) and not os.environ.get("RESEARCH_FORCE")
    if fresh or not os.environ.get("YT_API_KEY"):
        return res
    print("Researcher: checking what Urdu stories are trending today...")
    videos, chans = _collect(cfg)
    top, competitors = _rank(videos, chans)
    if not top:
        return res
    themes, hooks, note, keywords, hashtags = _themes(top, cfg)
    res = {"date": _today(cfg), "themes": themes, "hooks": hooks, "note": note,
           "keywords": keywords, "hashtags": hashtags, "top_tags": _top_tags(top, competitors),
           "top_videos": top, "competitors": competitors}
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=2)
    print(f"  {len(videos)} videos, {len(chans)} channels -> {len(themes)} themes")
    try:
        _report(res)
    except Exception as e:  # noqa: BLE001
        print(f"  research report not sent: {e}")
    return res
