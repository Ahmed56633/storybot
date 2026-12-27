"""Urdu stories in Kokoro-82M's Hindi voices (open model, Apache 2.0, runs inside GitHub, no key needed).

Kokoro has no Urdu, but spoken Urdu and Hindi share their sounds. Each Urdu word gets its sounds from:
  1. words that are written the same but said differently (اس = is / us): the free text AI picks by meaning
  2. the character names: the AI writes them as they are said
  3. urdu_sounds.txt, a list of everyday story words
  4. the Urdu dictionary of espeak-ng, for everything else
If the AI is not available, steps 1 and 2 use the most common saying, so this never needs the AI to work.
"""
import hashlib
import json
import os
import re

import numpy as np
import requests

from .llm import ask_json

CACHE = os.path.expanduser("~/.cache/kokoro-onnx")
BASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/"
FILES = {  # this export also reports when every sound is spoken, so the subtitles can follow the voice
    "kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}

# written the same, said differently: the first saying is used when the AI gives no answer
CHOICES = {
    "اس": {"us": "उस", "is": "इस"}, "ان": {"un": "उन", "in": "इन"}, "اسے": {"use": "उसे", "ise": "इसे"},
    "اسی": {"usi": "उसी", "isi": "इसी"}, "انہیں": {"unhein": "उन्हें", "inhein": "इन्हें"},
    "انھیں": {"unhein": "उन्हें", "inhein": "इन्हें"},
    "میں": {"mein": "में", "main": "मैं"}, "کیا": {"kiya": "किया", "kya": "क्या"},
}
ASK = """Some Urdu words are written the same but said differently. In these story lines such words carry a
number, like اس[3]. For every number choose the right saying from the meaning:
  اس us (that/he/she) or is (this) - ان un (those/they) or in (these) - اسے use or ise - اسی usi or isi
  انہیں unhein or inhein - میں mein (in, inside) or main (I) - کیا kiya (did) or kya (what, or a question)
In storytelling about someone, us/un/use/unhein is usual.
Also write every character name in Devanagari exactly as Pakistanis say it.
Return ONLY JSON: {"words": {"1": "us", "2": "main", ...}, "names": {"urdu name": "devanagari", ...}}

"""

_EDGES = re.compile(r"^[^\w]+|[^\w]+$")
_MARKS = str.maketrans({"۔": ".", "،": ",", "؟": "?", "؛": ",", "…": ",", "ي": "ی", "ك": "ک"})
_ENGINE = {}


def _words(text):
    """Space-separated words; a lonely mark (a dash or '...') is not a word."""
    return [w for w in str(text).split() if re.search(r"\w", w)]


def _core(word):
    return _EDGES.sub("", re.sub(r"[\u064B-\u0652\u0670]", "", word.translate(_MARKS)))


def _common_words():
    table = {}
    with open(os.path.join(os.path.dirname(__file__), "urdu_sounds.txt"), encoding="utf-8") as f:
        for line in f:
            if not line.startswith("#"):
                table.update(pair.split("=") for pair in line.split())
    return table


def plan(texts, characters, cfg):
    """For every line, the Devanagari saying of each word, or None where espeak's Urdu should decide."""
    table = _common_words()
    lines, marked, asked = [], [], {}
    for text in texts:
        words = _words(text)
        shown = []
        for k, w in enumerate(words):
            if _core(w) in CHOICES:
                asked[str(len(asked) + 1)] = (len(lines), k, _core(w))
                w = f"{w}[{len(asked)}]"
            shown.append(w)
        lines.append([table.get(_core(w)) for w in words])
        marked.append(" ".join(shown))
    # names as single words ("Noman Ali" is two), with the Latin spelling the story already has as a hint
    names = {_core(n): r for c in characters
             for n, r in zip(_words(c.get("name", "")), _words(c.get("name_roman", "")) + [""] * 5)}
    answer = {}
    if asked or names:
        try:
            answer = ask_json(ASK + "NAMES: " + json.dumps(names, ensure_ascii=False) +
                              "\n\nLINES:\n" + "\n".join(marked), cfg, rounds=1)
        except Exception as e:  # noqa: BLE001
            print(f"  word sounds: AI skipped ({str(e)[:100]}), using the usual ones")
    picks = answer.get("words") if isinstance(answer.get("words"), dict) else {}
    for n, (i, k, word) in asked.items():
        options = CHOICES[word]
        pick = options.get(str(picks.get(n, "")).strip().lower())
        if not pick and word == "کیا" and (k == 0 or "؟" in texts[i]):
            pick = options["kya"]
        lines[i][k] = pick or next(iter(options.values()))
    said = answer.get("names") if isinstance(answer.get("names"), dict) else {}
    said = {_core(k): str(v).strip() for k, v in said.items()}
    said = {k: v for k, v in said.items() if k in names and re.fullmatch(r"[\u0900-\u097F]+", v)}
    for i, text in enumerate(texts):
        for k, w in enumerate(_words(text)):
            lines[i][k] = said.get(_core(w)) or lines[i][k]
    print(f"  word sounds: {len(picks)}/{len(asked)} choices and {len(said)}/{len(names)} names by AI")
    return lines


def _file(name):
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        digest, tmp = hashlib.sha256(), path + ".part"
        with requests.get(BASE + name, stream=True, timeout=120) as r, open(tmp, "wb") as f:
            r.raise_for_status()
            for block in r.iter_content(1 << 20):
                f.write(block)
                digest.update(block)
        if digest.hexdigest() != FILES[name]:
            os.remove(tmp)
            raise RuntimeError(f"{name}: download is damaged")
        os.replace(tmp, path)
    return path


def _g2p():
    if "hi" not in _ENGINE:
        from misaki.espeak import EspeakG2P
        _ENGINE["hi"], _ENGINE["ur"] = EspeakG2P(language="hi"), EspeakG2P(language="ur")
    return _ENGINE["hi"], _ENGINE["ur"]


def _tts():
    if "tts" not in _ENGINE:
        from kokoro_onnx import Kokoro
        _ENGINE["tts"] = Kokoro(_file("kokoro-v1.0.onnx"), _file("voices-v1.0.bin"))
    return _ENGINE["tts"]


def phonemes(text, says):
    """Sounds of a line with exactly one space-separated group per word, so timings map back to the words."""
    hi, ur = _g2p()
    words = _words(text)
    whole = ur(" ".join(_core(w) for w in words))[0].split()  # espeak reads a word better inside its line
    out = []
    for k, (w, say) in enumerate(zip(words, says)):
        if say:
            p = hi(say)[0]
        else:
            p = whole[k] if len(whole) == len(words) else ur(_core(w))[0]
            # espeak's Urdu uses a few signs the Hindi voices never learned
            p = p.replace("ʂ", "s").replace("ð", "z").replace("r", "ɾ").replace("ɾ.", "r.")
            p = re.sub(r"a(?!ː)", "ʌ", re.sub(r"a$", "aː", p))
        p = "".join(p.split()) or "ə"
        end = re.search(r"[^\w]*$", w.translate(_MARKS)).group()
        mark = next((m for m in "?!.,:" if m in end), "")
        out.append(p + mark)
    return " ".join(out)


def speak(text, says, voice, speed):
    """Returns (audio at 24 kHz, [{text: urdu word, start, end}] or None if the timings are unclear)."""
    audio, sr, timed = _tts().create_timed(phonemes(text, says), voice=voice, speed=speed, lang="hi",
                                           is_phonemes=True, sentence_pause=0, clause_pause=0)
    audio = np.asarray(audio, dtype=np.float32)
    groups = [[]]
    for t in timed:
        if t.phoneme.isspace():
            groups.append([])
        elif re.search(r"\w", t.phoneme):
            groups[-1].append(t)
    groups = [g for g in groups if g]
    said = _words(text)
    words = None
    if len(groups) == len(said):
        words = [{"text": w, "start": g[0].start, "end": g[-1].end} for w, g in zip(said, groups)]
    loud = np.where(np.abs(audio) > 0.01)[0]
    if len(loud):  # cut silence at both ends and move the words with it
        lead = max(loud[0] - int(0.03 * sr), 0)
        audio = audio[lead:loud[-1] + int(0.08 * sr)]
        if words:
            words = [{**w, "start": max(w["start"] - lead / sr, 0.0), "end": w["end"] - lead / sr} for w in words]
    return audio, words
