"""Title, description, tags and hashtags for every platform (made once, shown in the approval message)."""

import re

TAG_CHARS = 480  # YouTube allows 500 characters of tags in total
# Tags must describe OUR video. Trending words about other kinds of content are left out (misleading tags
# break YouTube's spam policy).
OFF_TOPIC = ("islam", "quran", "hadees", "hadith", "nabi", "dua", "hindu", "bhagwan", "krishna", "ram ",
             "religious", "news", "cartoon", "anime", "song", "prank", "funny")


def _on_topic(t):
    low = t.lower()
    return (not any(w in low for w in OFF_TOPIC)) and not re.search(r"[\u0900-\u097F]", t)


def _clean(s):
    return " ".join(str(s or "").replace("<", "").replace(">", "").split())


def build(story, cfg):
    """Uses today's research (trending keywords, hashtags and tags of winning videos) when there is one."""
    ch = cfg.get("channel", {})
    res = cfg.get("_research") or {}
    trend_kw = [_clean(k) for k in res.get("keywords", []) if _clean(k) and _on_topic(k)]
    trend_tags = [_clean(t) for t in res.get("top_tags", []) if _clean(t) and _on_topic(t) and t != "shorts"]
    trend_hash = [_clean(h) for h in res.get("hashtags", []) if _clean(h) and _on_topic(h)]
    handle = ch.get("handle", "")
    last_part = story.get("part", 1) == story.get("parts", 1)

    # ---- title: Urdu + Roman (people search both), part number, keyword if there is room
    title = _clean(story.get("title"))
    if story.get("title_roman"):
        title = f"{title} | {_clean(story['title_roman'])}"
    if story.get("parts", 1) > 1:
        title = f"{title} (Part {story['part']}/{story['parts']})"
    title_kw = [k.title() for k in trend_kw if 6 <= len(k) <= 22][:3]
    for extra in [*(f" | {k}" for k in title_kw), " | Urdu Kahani", " | Moral Story"]:
        if len(title) + len(extra) + 9 <= 100:
            title += extra
            break
    yt_title = title if "#shorts" in title.lower() else f"{title[:91]} #shorts"

    # ---- hashtags: first three show above the YouTube title
    tags_h = []
    ch_hash = ch.get("hashtags", [])
    for h in [*ch_hash[:1], *trend_hash[:2], *ch_hash[1:], *story.get("hashtags", [])]:
        h = "#" + _clean(h).lstrip("#").replace(" ", "")
        if len(h) > 2 and h.lower() not in {t.lower() for t in tags_h} and h.lower() != "#shorts":
            tags_h.append(h)
    hashtags = ["#shorts", *tags_h][:10]

    # ---- description
    lines = []
    if story.get("description"):
        lines += [_clean(story["description"]), ""]
    if last_part and story.get("moral"):
        moral = _clean(story["moral"]).removeprefix("سبق:").removeprefix("Sabaq:").strip()
        lines += [f"💡 Sabaq / سبق: {moral}", ""]
    if not last_part:
        lines += [f"⏭️ Agli qist (Part {story['part'] + 1}) jald aa rahi hai. Follow karein taake reh na jaye!", ""]
    lines += ["👍 Kahani achhi lagi to Like karein, 💬 comment mein batayein aap ne kya seekha,",
              f"🔔 aur roz nayi kahani ke liye Subscribe karein {handle}", ""]
    if story.get("channel_line"):
        lines += [story["channel_line"], ""]
    keywords = list(dict.fromkeys([*trend_kw[:6], *ch.get("keywords", [])[:6]]))
    if keywords:
        lines += ["🔎 " + ", ".join(keywords), ""]
    lines += [" ".join(hashtags)]
    description = "\n".join(lines).strip()[:4800]

    # ---- tags: story-specific first, then channel keywords, within 480 characters
    tags, used = [], 0
    for t in [*story.get("tags", [])[:8], story.get("title_roman", ""), *trend_kw, *trend_tags,
              *ch.get("keywords", []), *story.get("tags", [])[8:]]:
        t = _clean(t).replace(",", " ")[:60]
        if t and t.lower() not in {x.lower() for x in tags} and used + len(t) + 1 <= TAG_CHARS:
            tags.append(t)
            used += len(t) + 1

    return {"title": title[:100], "youtube_title": yt_title[:100], "description": description,
            "tags": tags, "hashtags": hashtags}
