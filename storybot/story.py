"""Writes a brand-new Urdu (or English) story, or the next part of a running series.

The AI writes the words and a short English description of each picture. The full picture
prompt (character looks + place + style) is put together by code, so characters stay the same
in every picture and the AI's answer stays short.
"""
import random
import re

from .history import avoid_lists, is_repeat
from .llm import ask_json

EFFECTS = "none, rain, snow, dust, sparkle, embers, fog, light"
STICKERS = ("sad", "wow", "love", "pray", "angry", "happy", "idea", "star")

SCHEMA = """Return ONLY JSON with this exact shape:
{
  "outline": ["1 HOOK: ...", "2 SETUP: who/where/what they want", "3 CONFLICT: the insult, problem or test",
              "4 TURN: the surprise or twist that changes everything", "5 RESULT: consequence, regret, reward",
              "6 MORAL: the lesson"],
  "title": "catchy title in %(lang)s, max 55 characters, no hashtags, no 'part' word",
  "title_roman": "the same title in Roman Urdu / Hinglish letters (for search), max 60 characters",
  "length": "short, medium or long - whatever this story really needs",
  "mood": "one of: sad, suspense, hopeful, happy, mysterious, epic, tense, warm",
  "moral": "one short line in %(lang)s",
  "place": "invented place name + short visual description, in English",
  "characters": [
    {"id": "c1", "name": "name in %(lang)s", "name_roman": "name in Latin letters",
     "gender": "male or female", "age_group": "child, teen, young adult, adult or elderly",
     "look": "in English: face, skin tone, hair, build, modest culturally appropriate South Asian clothing - very specific"}
  ],
  "scenes": [
    {"shot": "in English, max 30 words: who does what, emotion, camera angle", "characters": ["c1"],
     "effect": "one of: %(effects)s", "ambience": "one of: none, birds, crickets, wind, water",
     "sticker": "none, or ONE of: sad, wow, love, pray, angry, happy, idea, star"}
  ],
  "segments": [
    {"speaker": "narrator", "text": "spoken words in %(lang)s", "scene": 0},
    {"speaker": "c1", "text": "a short line this character says aloud, in %(lang)s", "scene": 1}
  ],
  "part_summary": "2 sentences in English: what happened in this video",
  "description": "2-3 sentences in %(lang)s that make people want to watch, ending with a question",
  "hashtags": ["#shorts", "#urdustory", "..."],
  "tags": ["8-15 search keywords in Roman Urdu and English, without #"]
}"""

RULES = """STORY RULES
- 100%% original. Never retell an existing film, drama, book, folk tale or real event. No real people, brands or religious figures. Do not quote scripture.
- Family friendly: no gore, no detailed violence, no sexual content, no hate, nothing dangerous.
- Clear and complete: a viewer must fully understand it in one watch. Simple everyday Urdu, a clear beginning, problem, turning point and ending, and a clear, positive moral (sabaq). No confusing jumps, no open endings in a single story.
- Nothing wrong or misleading: no mocking religion, sects, castes, regions or disabled people, no politics, no real people or brands, no fake facts, no promotion of revenge, cheating, crime or superstition.
- Everyone is always fully and modestly dressed (shalwar kameez, kurta, dupatta, sari, school uniform, coat...). Never shirtless or revealing.
- Written in simple, everyday spoken %(lang)s that families in Pakistan and India understand. Short sentences. Use "..." for dramatic pauses.
- First plan the story in "outline" (6 beats), then write segments that follow the outline in order.
- The story must make complete sense: every surprise is explained, nothing random or magical unless the story type is magical, and the ending clearly resolves the conflict. A viewer must understand exactly what happened and why.
- First segment = a hook that stops scrolling in the first 2-3 seconds: start in the middle of the most dramatic or emotional moment, or with a burning question or a surprising line (e.g. "Us din sab ne us garib bachay par hansa... lekin agle din poora gaon uske samne jhuka tha."). Never start with greetings, "ek dafa ka zikr hai" or a slow description.
- Keep people watching: every 15-20 seconds add a small surprise, a new question or a line like "lekin asal raaz abhi baqi tha...". Short, punchy sentences, real emotion (tears, fear, joy), and a twist before the ending.
- Ending: a satisfying payoff and a one-line moral; for an episode that is not the last, stop on a cliffhanger.
- Real emotions: humiliation, tears, surprise, joy. A strong, believable twist near the end.
- The LAST segment is spoken by the narrator and is the moral in one line (in Urdu, start it with "سبق:").
- Mix narration with several short spoken lines by the characters (each under 14 words).
- Choose the length the story needs:
  short = %(short_w)s words and %(short_s)s scenes; medium = %(medium_w)s words and %(medium_s)s scenes; long = %(long_w)s words and %(long_s)s scenes.
  Never use more than %(max_scenes)d scenes.
- Every segment's "scene" is the index of the picture shown while it is spoken. Scenes go in order; use every scene; change the picture often (every 1-2 sentences).
- Scene "shot": ONE visual moment. Vary the camera (close-up on a face, wide shot, low angle, over-the-shoulder, hands holding an object...). Do NOT describe the characters' looks there (that is added automatically).
- NEVER put readable things in a shot: no signs, boards, letters, documents with writing, screens, books with visible text, banners or "text of the moral". AI pictures cannot write Urdu. Show faces, actions and objects instead (an envelope, a closed book, a box).
- "ambience": soft background sound of the place (birds for daytime village/garden, crickets for night, wind for open land or storms, water for river/sea/rain, else none).
- "sticker": a small emoji that pops up for a moment. Use it in AT MOST 3 scenes of the whole story, only at the strongest emotional moments (sad = 😢, wow = 😮, love = ❤️, pray = 🤲, angry = 😠, happy = 😊, idea = 💡, star = ⭐); every other scene "none".
- "effect": the atmosphere effect for that scene (rain only if it rains in the story, sparkle for magic, embers for fire, dust for old rooms or roads, light for a happy reveal, else none).
"""


def _fmt(r):
    return f"{r[0]}-{r[1]}"


def _rules(cfg, lang, max_scenes):
    L = cfg["lengths"]
    notes = cfg.get("_owner_notes") or []
    extra = ("\nCHANNEL OWNER'S NOTES (follow them, they were written in Roman Urdu/Urdu):\n- "
             + "\n- ".join(notes) + "\n") if notes else ""
    topic = cfg.get("_owner_topic")
    if topic:
        extra = ("\nTHE CHANNEL OWNER ASKED FOR THIS STORY (Roman Urdu/Urdu). Build the whole story around it, "
                 f"keep it original and family-friendly:\n{topic}\n") + extra
    return extra + RULES % {
        "lang": lang, "max_scenes": max_scenes,
        "short_w": _fmt(L["short"]["words"]), "short_s": _fmt(L["short"]["scenes"]),
        "medium_w": _fmt(L["medium"]["words"]), "medium_s": _fmt(L["medium"]["scenes"]),
        "long_w": _fmt(L["long"]["words"]), "long_s": _fmt(L["long"]["scenes"]),
    }


def _lang(cfg):
    return "Urdu (in Urdu script)" if cfg.get("language", "urdu").lower() == "urdu" else "English"


def _schema(lang):
    return SCHEMA % {"lang": lang, "effects": EFFECTS}


def _pick_mix(cfg, history):
    recent = history.get("stories", [])[-30:]
    used = {(s.get("genre"), s.get("setting")) for s in recent}
    for _ in range(80):
        pattern, setting = random.choice(cfg["patterns"]), random.choice(cfg["settings"])
        if (pattern, setting) not in used:
            break
    mix = {"genre": pattern, "setting": setting, "era": random.choice(cfg["eras"]),
           "style": random.choice(cfg["visual_styles"])}
    trends = cfg.get("_research", {})
    if trends.get("themes") and random.random() < cfg.get("research", {}).get("use_chance", 0.6):
        mix["trend"] = random.choice(trends["themes"])
        if trends.get("hooks"):
            mix["hook"] = random.choice(trends["hooks"])
    return mix


def _trend_lines(mix):
    out = ""
    if mix.get("trend"):
        out += (f"Trending theme this week (inspiration only - write a completely original story; never copy any "
                f"existing video's title, names, plot or lines): {mix['trend']}\n")
    if mix.get("hook"):
        out += f"Opening hook style that works now: {mix['hook']}\n"
    return out


def _new_prompt(cfg, history, mix, parts, max_scenes):
    lang = _lang(cfg)
    avoid = avoid_lists(history)
    if parts > 1:
        series = (f"This story is too big for one video: it is PART 1 of a {parts}-part series. "
                  f'Plan the whole series and add "series_outline": "one paragraph per part" to the JSON. '
                  "Part 1 ends on a strong cliffhanger (no moral yet).")
    else:
        series = "This is a complete story in one video."
    return f"""You are the head writer of a viral {lang} story channel on YouTube Shorts, Facebook Reels and Instagram.

Write ONE new story.
Story type: {mix['genre']}
Setting: {mix['setting']}. Era: {mix['era']}.
{_trend_lines(mix)}{series}

{_rules(cfg, lang, max_scenes)}
UNIQUENESS - everything must be new:
- Past titles (do not reuse or imitate): {avoid['titles']}
- Past character names (do not reuse): {avoid['names']}
- Past places: {avoid['places']}
- Past morals/plots (do not repeat): {avoid['morals']}

{_schema(lang)}"""


def _part_prompt(cfg, series, max_scenes):
    lang = _lang(cfg)
    part, total = series["next_part"], series["parts"]
    chars = "\n".join(f"- {c['id']}: {c['name']} ({c.get('name_roman', '')}, {c['gender']}, {c['age_group']})"
                      for c in series["characters"])
    done = "\n".join(f"Part {i + 1}: {s}" for i, s in enumerate(series["summaries"]))
    ending = ("This is the FINAL part: resolve everything with a satisfying twist and end with the moral."
              if part == total else "End this part on a strong cliffhanger (no moral yet).")
    return f"""You are continuing a {lang} story series for YouTube Shorts. Write PART {part} of {total}.

Series title: {series['title']}
Place: {series['place']}
Characters (keep the SAME ids, names and genders; you may add at most one new character with id c{len(series['characters']) + 1}):
{chars}
Series plan: {series['outline']}
Already happened:
{done}

Start with a one-line hook reminding viewers what happened, then continue. {ending}

{_rules(cfg, lang, max_scenes)}
{_schema(lang)}
Keep "title" exactly: {series['title']}"""


_TEXTY = re.compile(r"[^,.;]*\b(text|sign|signboard|board|letters?|written|writing|words?|painted|logo|banner|"
                    r"poster|caption|title|inscription|label|newspaper|screen|fade to black)\b[^,.;]*[,.;]?", re.I)


def _safe_shot(shot):
    """Remove anything that would make the AI draw fake writing."""
    clean = _TEXTY.sub("", shot).strip(" ,.;")
    return clean if len(clean) > 12 else "close-up of the main character's face showing strong emotion, cinematic light"


def _clean(story, cfg, max_scenes):
    for k in ("title", "segments", "scenes", "characters"):
        if not story.get(k):
            raise ValueError(f"story missing '{k}'")
    story["scenes"] = story["scenes"][:max_scenes]
    n = len(story["scenes"])
    ids = {c["id"] for c in story["characters"]}
    for sc in story["scenes"]:
        sc["characters"] = [c for c in sc.get("characters", []) if c in ids]
        if sc.get("effect") not in EFFECTS.replace(" ", "").split(","):
            sc["effect"] = "none"
        sc["shot"] = _safe_shot(sc.get("shot") or sc.get("image_prompt") or "")
        if sc.get("ambience") not in ("birds", "crickets", "wind", "water"):
            sc["ambience"] = "none"
        if sc.get("sticker") not in STICKERS:
            sc["sticker"] = "none"
    used = [sc for sc in story["scenes"] if sc["sticker"] != "none"]
    for sc in used[3:]:          # keep it natural: never more than 3 stickers
        sc["sticker"] = "none"
    segs = []
    for s in story["segments"]:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        spk = s.get("speaker", "narrator")
        try:
            scene = int(s.get("scene", 0))
        except (TypeError, ValueError):
            scene = 0
        segs.append({"speaker": spk if spk in ids else "narrator", "text": text,
                     "scene": max(0, min(scene, n - 1))})
    for i in range(1, len(segs)):
        segs[i]["scene"] = max(segs[i]["scene"], segs[i - 1]["scene"])
    if len(segs) < 4 or n < 5:
        raise ValueError("story too short")
    words = sum(len(x["text"].split()) for x in segs)
    if words < cfg["lengths"]["short"]["words"][0] * 0.55:  # a too-short draft gets lengthened, not thrown away
        raise ValueError(f"story too short ({words} words)")
    if segs[-1]["speaker"] != "narrator":
        segs.append({"speaker": "narrator", "text": story.get("moral") or "", "scene": n - 1})
        if not segs[-1]["text"]:
            raise ValueError("story has no moral at the end")
    story["segments"] = segs
    story["words"] = words
    tags = [h if h.startswith("#") else "#" + h for h in story.get("hashtags", [])]
    if "#shorts" not in [t.lower() for t in tags]:
        tags.insert(0, "#shorts")
    story["hashtags"] = tags
    return story


POLISH = """You are a senior Urdu script editor for a popular Pakistani story channel.
Improve the spoken lines of this story so they sound like natural, fluent, emotional everyday Urdu
(as people speak in Pakistan): fix grammar, gender agreement, wrong words, awkward or machine-like phrases.
Also fix the story logic: if any line is confusing, random or unexplained, rewrite it so the story makes complete
sense and the ending clearly resolves what happened. The last segment must be the narrator's moral starting with "سبق:". Keep the same plot, characters, number of segments, speakers and scene numbers.
Keep the hook strong and the last line as the moral. Write in Urdu script only (no English words unless
everyone uses them, like school or mobile).

Return ONLY JSON: {"title": "improved Urdu title", "segments": [{"speaker": "...", "text": "...", "scene": 0}, ...],
"moral": "...", "description": "..."}

STORY JSON:
"""


def _polish(story, cfg):
    import json as _json
    if not cfg.get("llm", {}).get("polish") or cfg.get("language", "urdu").lower() != "urdu":
        return story
    try:
        slim = {k: story[k] for k in ("title", "moral", "description", "segments") if k in story}
        out = ask_json(POLISH + _json.dumps(slim, ensure_ascii=False), cfg, rounds=1)
        segs = out.get("segments") or []
        if len(segs) >= len(story["segments"]) * 0.8:
            story["segments"] = segs
            for k in ("title", "moral", "description"):
                if out.get(k):
                    story[k] = out[k]
            print("  Urdu polished")
    except Exception as e:  # noqa: BLE001
        print(f"  polish skipped: {str(e)[:120]}")
    return story


EXPAND = """You are the writer of a popular Pakistani Urdu story channel. This story is too short for viewers
to understand and enjoy. Rewrite its spoken segments so the total is about %(want)d-%(top)d words (now %(now)d).
Add short, clear lines (narration and characters' dialogue) that explain why things happen, show feelings and
build suspense. Keep the same plot, characters, speakers, hook, ending and moral (last segment: narrator, starts
with "سبق:"). Scene numbers must stay between 0 and %(last)d and never go down. Urdu script only.

Return ONLY JSON: {"segments": [{"speaker": "...", "text": "...", "scene": 0}, ...]}

STORY JSON:
"""


def _expand(story, want, cfg, max_scenes):
    """Lengthens a short draft instead of throwing it away (the free AI often writes too little)."""
    import json as _json
    try:
        slim = {k: story[k] for k in ("title", "moral", "segments") if k in story}
        out = ask_json(EXPAND % {"want": want, "top": want + 30, "now": story["words"],
                                 "last": len(story["scenes"]) - 1} + _json.dumps(slim, ensure_ascii=False), cfg, rounds=1)
        segs = out.get("segments") or []
        if sum(len((x.get("text") or "").split()) for x in segs) > story["words"]:
            longer = _clean(dict(story, segments=segs), cfg, max_scenes)
            print(f"  story lengthened: {story['words']} -> {longer['words']} words")
            return longer
    except Exception as e:  # noqa: BLE001
        print(f"  lengthening skipped: {str(e)[:120]}")
    return story


def _ask_story(prompt, cfg, max_scenes, tries=3):
    last = None
    for t in range(tries):
        try:
            story = _clean(ask_json(prompt, cfg), cfg, max_scenes)
            want = cfg["lengths"].get(story.get("length"), {}).get("words", [0])[0]
            if story["words"] < want * 0.9:
                story = _expand(story, want, cfg, max_scenes)
            if t < tries - 1 and story["words"] < want * 0.75:
                raise ValueError(f"story shorter than its length ({story['words']} of {want}+ words)")
            return _clean(_polish(story, cfg), cfg, max_scenes)
        except ValueError as e:
            last = e
            print(f"  story rejected ({e}), asking again...")
    raise RuntimeError(f"Could not get a good story: {last}")


def write_story(cfg, history, max_scenes):
    series = history.get("active_series")
    if series and series["next_part"] <= series["parts"] and not cfg.get("_owner_topic"):
        print(f"  continuing series: {series['title']} (part {series['next_part']}/{series['parts']})")
        story = _ask_story(_part_prompt(cfg, series, max_scenes), cfg, max_scenes)
        known = {c["id"]: c for c in series["characters"]}
        story["characters"] = [known.get(c["id"], c) for c in story["characters"]]
        story.update({"title": series["title"], "title_roman": series.get("title_roman", ""),
                      "genre": series["genre"], "setting": series["setting"], "era": series["era"],
                      "style": series["style"], "place": series["place"],
                      "part": series["next_part"], "parts": series["parts"], "series_id": series["id"]})
        return story

    mix = _pick_mix(cfg, history)
    parts = 1
    if random.random() < cfg["series"]["chance"]:
        parts = random.randint(cfg["series"]["min_parts"], cfg["series"]["max_parts"])
    for _ in range(3):
        story = _ask_story(_new_prompt(cfg, history, mix, parts, max_scenes), cfg, max_scenes)
        problem = is_repeat(history, story)
        if not problem:
            break
        print(f"  rejected (repeat: {problem}), writing another...")
    else:
        if not problem.startswith("name"):  # a repeated name alone is fine after 3 tries; a repeated story is not
            raise RuntimeError("Could not get a unique story")
        print("  keeping it: only a name is repeated")
    story.update(mix)
    story["part"], story["parts"] = 1, parts
    return story


def picture_prompt(story, scene):
    """Full English picture prompt: the shot + every character's fixed look + place + style."""
    looks = {c["id"]: c for c in story["characters"]}
    ages = {"child": "8-10 year old", "teen": "15 year old", "young adult": "22 year old",
            "adult": "40 year old", "elderly": "70 year old"}

    def person(c):
        g = "girl" if c.get("gender", "").startswith("f") else "boy"
        if c.get("age_group") not in ("child", "teen"):
            g = "woman" if c.get("gender", "").startswith("f") else "man"
        return (f"{c.get('name_roman') or 'person'} (a {ages.get(c.get('age_group'), '')} South Asian {g}): "
                f"{c['look']}")

    who = "; ".join(person(looks[c]) for c in scene.get("characters", []) if c in looks)
    parts = [scene["shot"]]
    if who:
        parts.append(f"Characters: {who}")
    parts.append(f"Setting: {story.get('place', '')}, {story.get('setting', '')}, {story.get('era', '')}")
    parts.append(story["style"])
    parts.append("everyone fully and modestly clothed, family friendly")
    parts.append("vertical 9:16 composition, main subject centered, absolutely no text, no letters, "
                 "no signs, no writing, no watermark")
    return ". ".join(p for p in parts if p)
