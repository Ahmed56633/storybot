"""Urdu stories in Kokoro-82M's Hindi voices (open model, Apache 2.0, runs inside GitHub, no key needed).

Kokoro has no Urdu, but spoken Urdu and Hindi share their sounds. Each Urdu word gets its sounds from:
  1. words that are written the same but said differently (میں = mein / main): simple rules pick one
  2. urdu_sounds.txt, a list of everyday story words and common names
  3. for the other character names: the free text AI writes them as they are said
  4. the Urdu dictionary of espeak-ng, for everything else (also for the names when no AI answers)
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

# written the same, said differently: (usual, other)
DOUBLE = {"اس": ("उस", "इस"), "ان": ("उन", "इन"), "میں": ("में", "मैं"), "کیا": ("किया", "क्या")}
BEFORE_I = {"کہ", "اگر", "جب", "تو", "لیکن", "مگر", "کیونکہ", "پھر", "اب", "ہاں", "نہیں", "آج"}  # "... main"
AFTER_IS = {"لیے", "لئے", "بار", "دفعہ"}                                                       # "is liye"

ASK = """Write these names from an Urdu story in Devanagari, exactly as Pakistanis say them. "roman" is a hint.
Return ONLY JSON: {"names": {"urdu name": "devanagari", ...}}

NAMES: """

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
                table.update((_core(u), hindi) for u, hindi in (pair.split("=") for pair in line.split()))
    return table


def _double(words, k):
    """Which saying of a double word fits here."""
    word = _core(words[k])
    before = words[k - 1].translate(_MARKS) if k else "."
    starts = not re.search(r"\w$", before)  # first word, or right after a mark such as a comma
    if word == "میں":
        other = starts or _core(before) in BEFORE_I
    elif word == "کیا":
        rest = next((w for w in words[k:] if re.search(r"[؟?۔!]", w)), "")
        other = starts or bool(re.search(r"[؟?]", rest))
    else:
        other = k + 1 < len(words) and _core(words[k + 1]) in AFTER_IS
    return DOUBLE[word][1 if other else 0]


def plan(texts, characters, cfg):
    """For every line, the Devanagari saying of each word, or None where espeak's Urdu should decide."""
    table = _common_words()
    # names as single words ("Noman Ali" is two), with the Latin spelling the story already has as a hint
    names = {_core(n): r for c in characters
             for n, r in zip(_words(c.get("name", "")), _words(c.get("name_roman", "")) + [""] * 5)}
    names = {n: r for n, r in names.items() if n not in table}
    if names:
        try:
            said = ask_json(ASK + json.dumps(names, ensure_ascii=False), cfg, rounds=1).get("names") or {}
            for n, v in said.items():
                v = str(v).strip().replace("ॉ", "ो")
                if _core(n) in names and re.fullmatch(r"[\u0900-\u097F]+", v):
                    table[_core(n)] = v
        except Exception as e:  # noqa: BLE001
            print(f"  names: AI skipped ({str(e)[:100]}), espeak says them")
    lines = []
    for text in texts:
        words = _words(text)
        lines.append([_double(words, k) if _core(w) in DOUBLE else table.get(_core(w))
                      for k, w in enumerate(words)])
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
            words = [{**w, "start": float(max(w["start"] - lead / sr, 0.0)),
                      "end": float(min(w["end"] - lead / sr, len(audio) / sr))} for w in words]
    return audio, words
