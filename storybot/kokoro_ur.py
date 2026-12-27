"""Urdu stories in Kokoro-82M's Hindi voices (open model, Apache 2.0, runs inside GitHub, no key needed).

Kokoro has no Urdu, but spoken Urdu and Hindi share their sounds. So the free text AI first writes each
Urdu line in Hindi letters word by word, then the Hindi voice reads it. The Urdu words stay attached to
the sound of their Hindi twins, so the subtitles still follow the voice.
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
FILES = {  # this export also reports when every sound is spoken
    "kokoro-v1.0.onnx": "beb0d1848dee9a49da392cc3df26958d46cfa35d321edf434f52949153f0df3a",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}

PROMPT = """Write these Urdu lines in Devanagari (Hindi letters) so a Hindi voice pronounces them exactly like
spoken Pakistani Urdu.
- Only change the letters. NEVER translate or swap a word for a Hindi synonym.
- Keep the words in the same order. Every line must have exactly as many space-separated words as "n" says:
  one Devanagari word for each Urdu word, never join or split words.
- Write the vowels as they are spoken, choosing by meaning: اس = इस or उस, کی = की or कि, میں = में or मैं,
  ملا = मिला or मला.
- Use the nuqta letters for Urdu sounds: ق = क़, خ = ख़, غ = ग़, ز ذ ض ظ = ज़, ف = फ़, ڑ = ड़, ڑھ = ढ़.
- Write numbers and English words as they are spoken, in Devanagari.
- Keep punctuation where it is: ۔ becomes ।, ، becomes a comma, ؟ becomes ?.
%(names)s
Return ONLY JSON: {"lines": {"0": "devanagari line", "1": "...", ...}} with every line below.

LINES:
"""

_MARK = str.maketrans({"۔": "।", "،": ",", "؟": "?", "؛": ",", "…": ","})
_BAD = re.compile(r"[\u0600-\u06FFA-Za-z]")
_ENGINE = {}


def _words(text):
    """Space-separated words; a lonely mark (a dash or '...') is not a word."""
    return [w for w in str(text).split() if re.search(r"\w", w)]


def _good(urdu, hindi):
    return (isinstance(hindi, str) and not _BAD.search(hindi)
            and len(_words(hindi)) == len(_words(urdu)))


def to_devanagari(texts, characters, cfg, tries=3):
    """[urdu line] -> [devanagari line]. Raises if the AI cannot give a clean line for each one."""
    names = "; ".join(f"{c['name']} is said \"{c['name_roman']}\"" for c in characters if c.get("name_roman"))
    prompt = PROMPT % {"names": f"- Names: {names}.\n" if names else ""}
    done = {}
    for _ in range(tries):
        todo = [i for i in range(len(texts)) if i not in done]
        if not todo:
            break
        for k in range(0, len(todo), 8):
            part = {str(i): {"n": len(_words(texts[i])), "urdu": " ".join(_words(texts[i]))}
                    for i in todo[k:k + 8]}
            try:
                got = ask_json(prompt + json.dumps(part, ensure_ascii=False), cfg, rounds=1).get("lines") or {}
            except Exception as e:  # noqa: BLE001
                print(f"  Hindi letters: AI skipped ({str(e)[:100]})")
                continue
            for i in part:
                if _good(texts[int(i)], got.get(i)):
                    done[int(i)] = got[i]
    missing = [i for i in range(len(texts)) if i not in done]
    if missing:
        raise RuntimeError(f"no clean Hindi letters for {len(missing)} of {len(texts)} lines")
    return [done[i] for i in range(len(texts))]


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


def _engine():
    if not _ENGINE:
        from kokoro_onnx import Kokoro
        from misaki.espeak import EspeakG2P
        _ENGINE["tts"] = Kokoro(_file("kokoro-v1.0.onnx"), _file("voices-v1.0.bin"))
        _ENGINE["g2p"] = EspeakG2P(language="hi")
    return _ENGINE["tts"], _ENGINE["g2p"]


def _phonemes(hindi, g2p):
    """Phonemes with exactly one space-separated group per word, so timings can be given back to the words."""
    words = _words(hindi.translate(_MARK))
    out = g2p(" ".join(words))[0].split()
    if len(out) != len(words):  # espeak joined or split something: ask word by word
        out = ["".join(g2p(w)[0].split()) or "ə" for w in words]
    return " ".join(out)


def speak(urdu, hindi, voice, speed):
    """Returns (audio at 24 kHz, [{text: urdu word, start, end}])."""
    tts, g2p = _engine()
    audio, sr, timed = tts.create_timed(_phonemes(hindi, g2p), voice=voice, speed=speed, lang="hi",
                                        is_phonemes=True)
    audio = np.asarray(audio, dtype=np.float32)
    groups = [[]]
    for t in timed:
        if t.phoneme.isspace():
            groups.append([])
        elif re.search(r"\w", t.phoneme):
            groups[-1].append(t)
    groups = [g for g in groups if g]
    said = _words(urdu)
    if len(groups) != len(said):
        return audio, None  # caller spreads the words evenly
    words = [{"text": w, "start": g[0].start, "end": g[-1].end} for w, g in zip(said, groups)]
    loud = np.where(np.abs(audio) > 0.01)[0]
    if len(loud):  # cut silence at both ends and move the words with it
        lead = max(loud[0] - int(0.03 * sr), 0)
        audio = audio[lead:loud[-1] + int(0.08 * sr)]
        words = [{**w, "start": max(w["start"] - lead / sr, 0.0), "end": w["end"] - lead / sr} for w in words]
    return audio, words
