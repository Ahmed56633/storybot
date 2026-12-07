"""Writes a brand-new story (or the next part of a running series)."""
import random

from .history import avoid_lists, is_repeat
from .llm import ask_json

SCHEMA = """Return ONLY JSON with this exact shape:
{
  "title": "catchy title, max 60 characters, no hashtags, no 'Part' word",
  "mood": "one of: sad, suspense, hopeful, happy, mysterious, epic, tense, warm",
  "moral": "one short line (for the last part of a series, or a single story)",
  "place": "invented place name + short visual description",
  "characters": [
    {"id": "c1", "name": "...", "gender": "male or female", "age_group": "child, teen, young adult, adult or elderly",
     "look": "face, skin tone, hair, build, clothing - very specific, the same in every picture"}
  ],
  "scenes": [
    {"image_prompt": "...", "characters": ["c1"]}
  ],
  "segments": [
    {"speaker": "narrator", "text": "...", "scene": 0},
    {"speaker": "c1", "text": "a short line this character says aloud", "scene": 1}
  ],
  "part_summary": "2-3 sentences: what happened in this video",
  "description": "2-3 sentences for the post that make people want to watch, ending with a question for the comments",
  "hashtags": ["#shorts", "#story", "..."],
  "tags": ["8-15 search keywords without #"]
}"""

RULES = """STORY RULES
- 100% original. Never retell or copy any existing film, drama, book, fairy tale, folk tale, fable, song or real event. No real people, brands, logos or copyrighted characters.
- Family friendly and safe for YouTube, Meta and TikTok: no gore, no detailed violence, no sexual content, no hate, no dangerous acts, no medical or financial advice.
- Clear, emotional, high quality writing in simple English (age 12+). Short sentences.
- The FIRST segment is a hook that stops scrolling (a shocking moment, a question or a mystery) - not a slow introduction.
- Mix narration with 2-5 short spoken lines by the characters (dialogue makes it feel real). Each spoken line is under 15 words.
- LENGTH IS IMPORTANT: total spoken words across all segments must be between {words} and {words_max} (about 50-60 seconds). Write 10-16 segments. Count the words before answering.
- Every segment's "scene" is the index of the picture shown while it is spoken. Scenes go in order; every scene index 0..{last} is used.

PICTURE RULES (for every image_prompt)
- Exactly {n} scenes. One clear moment each: who, doing what, where, emotion, camera shot (close-up, medium, wide, over-the-shoulder, low angle...). Vary the shots.
- Repeat the FULL look of every character in the picture (from "look") so they stay identical in every picture.
- Vertical 9:16 composition with the main subject in the centre.
- Style for all pictures: {style}.
- No text, letters, captions, logos, watermarks, signatures or brand names in the picture.
"""


def _pick_mix(cfg, history):
    recent = history.get("stories", [])[-40:]
    used = {(s.get("genre"), s.get("setting")) for s in recent}
    for _ in range(80):
        genre, setting = random.choice(cfg["genres"]), random.choice(cfg["settings"])
        if (genre, setting) not in used:
            break
    return {
        "genre": genre, "setting": setting,
        "era": random.choice(cfg["eras"]),
        "style": random.choice(cfg["visual_styles"]),
    }


def _new_prompt(cfg, history, mix, parts):
    n = cfg["scenes_per_video"]
    avoid = avoid_lists(history)
    if parts > 1:
        series = (f"This is PART 1 of a {parts}-part series. Plan the whole series now and add "
                  f'"series_outline": ["one-paragraph plan for part 1", ... up to part {parts}] to the JSON. '
                  "Part 1 must end on a strong cliffhanger (no moral yet).")
    else:
        series = "This is a complete single story with a twist near the end and a clear moral at the end."
    return f"""You write viral, emotional short stories for YouTube Shorts, Instagram Reels, TikTok and Facebook Reels.

Write ONE new story in English.
Genre: {mix['genre']}. Setting: {mix['setting']}. Era: {mix['era']}.
{series}

{RULES.format(words=cfg['words_per_video'], words_max=int(cfg['words_per_video'] * 1.2), n=n, last=n - 1, style=mix['style'])}
UNIQUENESS - the story, characters and place must be completely new:
- Do not reuse these past titles: {avoid['titles']}
- Do not reuse these character names: {avoid['names']}
- Do not reuse these places: {avoid['places']}
- Do not repeat these plots/morals: {avoid['morals']}
- Give characters fresh, varied names from many cultures, and new looks.

{SCHEMA}"""


def _part_prompt(cfg, series):
    n = cfg["scenes_per_video"]
    part, total = series["next_part"], series["parts"]
    last = part == total
    chars = "\n".join(f"- {c['id']}: {c['name']} ({c['gender']}, {c['age_group']}): {c['look']}"
                      for c in series["characters"])
    done = "\n".join(f"Part {i + 1}: {s}" for i, s in enumerate(series["summaries"]))
    ending = ("This is the FINAL part: resolve everything with a satisfying twist and end with the moral."
              if last else "End this part on a strong cliffhanger (no moral yet).")
    return f"""You are continuing a short-video story series. Write PART {part} of {total}.

Title of the series: {series['title']}
Place: {series['place']}
Characters (keep EXACTLY the same names, ids, genders and looks; you may add at most one new character with id c{len(series['characters']) + 1}):
{chars}

Series plan: {series['outline']}
What already happened:
{done}

Start with a 1-sentence hook that reminds viewers what happened, then continue. {ending}

{RULES.format(words=cfg['words_per_video'], words_max=int(cfg['words_per_video'] * 1.2), n=n, last=n - 1, style=series['style'])}
{SCHEMA}
Keep "title" exactly: {series['title']}"""


def _clean(story, cfg):
    for k in ("title", "segments", "scenes", "characters"):
        if not story.get(k):
            raise ValueError(f"story missing '{k}'")
    n = cfg["scenes_per_video"]
    story["scenes"] = story["scenes"][:n]
    ids = {c["id"] for c in story["characters"]}
    segs = []
    for s in story["segments"]:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        spk = s.get("speaker", "narrator")
        segs.append({"speaker": spk if spk in ids else "narrator", "text": text,
                     "scene": max(0, min(int(s.get("scene", 0)), len(story["scenes"]) - 1))})
    if len(segs) < 3 or len(story["scenes"]) < 3:
        raise ValueError("story too short")
    words = sum(len(x["text"].split()) for x in segs)
    if words < cfg["words_per_video"] * 0.7:
        raise ValueError(f"story too short ({words} words)")
    # scenes must move forward in time
    for i in range(1, len(segs)):
        segs[i]["scene"] = max(segs[i]["scene"], segs[i - 1]["scene"])
    story["segments"] = segs
    tags = [h if h.startswith("#") else "#" + h for h in story.get("hashtags", [])]
    if "#shorts" not in [t.lower() for t in tags]:
        tags.insert(0, "#shorts")
    story["hashtags"] = tags
    return story


def _ask_story(prompt, cfg, tries=3):
    last = None
    for _ in range(tries):
        try:
            return _clean(ask_json(prompt, cfg), cfg)
        except ValueError as e:
            last = e
            print(f"  story rejected ({e}), asking again...")
    raise RuntimeError(f"Could not get a good story: {last}")


def write_story(cfg, history):
    series = history.get("active_series")
    if series and series["next_part"] <= series["parts"]:
        print(f"  continuing series: {series['title']} (part {series['next_part']}/{series['parts']})")
        story = _ask_story(_part_prompt(cfg, series), cfg)
        # force the same cast so looks and voices stay identical
        known = {c["id"]: c for c in series["characters"]}
        story["characters"] = [known.get(c["id"], c) for c in story["characters"]]
        story.update({"title": series["title"], "genre": series["genre"], "setting": series["setting"],
                      "era": series["era"], "style": series["style"], "part": series["next_part"],
                      "parts": series["parts"], "series_id": series["id"]})
        return story

    mix = _pick_mix(cfg, history)
    parts = 1
    if random.random() < cfg["series"]["chance"]:
        parts = random.randint(cfg["series"]["min_parts"], cfg["series"]["max_parts"])
    for attempt in range(3):
        story = _ask_story(_new_prompt(cfg, history, mix, parts), cfg)
        problem = is_repeat(history, story)
        if not problem:
            break
        print(f"  rejected (repeat: {problem}), writing another...")
    else:
        raise RuntimeError("Could not get a unique story")
    story.update(mix)
    story["part"], story["parts"] = 1, parts
    return story
