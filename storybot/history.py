"""Remembers every story, name, place and voice used, and the running series."""
import difflib
import json
import os
import shutil
import uuid
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "history.json")
SERIES_DIR = os.path.join(ROOT, "series")


def load():
    if os.path.exists(PATH):
        with open(PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"stories": []}


def save(history):
    with open(PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, ensure_ascii=False, indent=1)


def _singles(history):
    return history.get("stories", [])


def avoid_lists(history, limit=400):
    stories = _singles(history)[-limit:]
    titles = list(dict.fromkeys([*(s["title"] for s in stories), *history.get("rejected_titles", [])]))
    names = sorted({n for s in stories for n in s.get("names", [])})
    places = list(dict.fromkeys(s.get("place", "").split(",")[0][:40] for s in stories if s.get("place")))
    morals = list(dict.fromkeys(s.get("moral", "") for s in stories[-150:] if s.get("moral")))
    j = lambda xs: "; ".join(xs) or "none yet"  # noqa: E731
    return {"titles": j(titles), "names": ", ".join(names) or "none yet",
            "places": j(places), "morals": j(morals)}


def is_repeat(history, story):
    stories = _singles(history)
    title = story["title"].lower()
    for s in stories:
        if difflib.SequenceMatcher(None, title, s["title"].lower()).ratio() > 0.8:
            return f"title like '{s['title']}'"
    # names only have to differ from the last 25 stories (there are only so many Urdu names)
    used = {n.lower() for s in stories[-25:] for n in s.get("names", [])}
    main = story["characters"][:2]
    for c in main:
        if c["name"].lower() in used:
            return f"name '{c['name']}'"
    return None


def _utc_day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def neurons_today(history):
    return history.get("neurons", {}).get(_utc_day(), 0)


def add_neurons(history, amount):
    day = _utc_day()
    nd = history.setdefault("neurons", {})
    nd[day] = nd.get(day, 0) + int(amount)
    for old in sorted(nd)[:-7]:      # keep one week
        nd.pop(old, None)


def runs_today(history):
    day = _utc_day()
    return sum(1 for s in history.get("stories", []) if s.get("date", "").startswith(day))


def recent_voices(history, n=12):
    out = []
    for s in _singles(history)[-n:]:
        out += s.get("voices", [])
    return set(out)


def last_narrator(history):
    return next((s["narrator"] for s in reversed(_singles(history)) if s.get("narrator")), None)


def add(history, story, cast, results, ref_images):
    part, parts = story.get("part", 1), story.get("parts", 1)
    if story.get("no"):
        history["video_no"] = story["no"]
    history.setdefault("stories", []).append({
        "date": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "title": story["title"] + (f" (Part {part}/{parts})" if parts > 1 else ""),
        "moral": story.get("moral", ""),
        "names": [c["name"] for c in story["characters"]],
        "place": story.get("place", ""),
        "genre": story.get("genre"), "setting": story.get("setting"),
        "voices": sorted({p for v in cast.values() for p in v["voice"].split(",")}),
        "narrator": cast["narrator"]["voice"],
        "uploads": results,
    })

    # ---- series bookkeeping ----
    if parts > 1:
        if part == 1:
            sid = uuid.uuid4().hex[:8]
            history["active_series"] = {
                "id": sid, "title": story["title"], "title_roman": story.get("title_roman", ""),
                "parts": parts, "next_part": 2,
                "place": story.get("place", ""), "outline": story.get("series_outline", ""),
                "characters": story["characters"], "cast": cast,
                "genre": story["genre"], "setting": story["setting"],
                "era": story["era"], "style": story["style"],
                "summaries": [story.get("part_summary", "")], "refs": {},
            }
        else:
            s = history["active_series"]
            s["next_part"] = part + 1
            s["summaries"].append(story.get("part_summary", ""))
            known = {c["id"] for c in s["characters"]}
            s["characters"] += [c for c in story["characters"] if c["id"] not in known]
            s["cast"].update(cast)
        s = history["active_series"]
        # keep small reference pictures so characters look the same in the next part
        folder = os.path.join(SERIES_DIR, s["id"])
        os.makedirs(folder, exist_ok=True)
        for cid, path in ref_images.items():
            if cid not in s["refs"] and os.path.exists(path):
                dest = os.path.join(folder, f"{cid}.jpg")
                shutil.copy(path, dest)
                s["refs"][cid] = os.path.relpath(dest, ROOT)
        if s["next_part"] > s["parts"]:  # series finished
            shutil.rmtree(folder, ignore_errors=True)
            history.pop("active_series", None)
    save(history)
