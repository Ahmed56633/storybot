"""Urdu words -> Roman Urdu (Urdu in English letters) for the on-screen subtitles.
The free text AI writes the spellings people use on social media ("zindagi", "kya", "mein");
a simple letter-by-letter guess fills any word the AI missed."""
import json
import re

from .llm import ask_json

PUNCT = re.compile(r"[\s\.\,\!\?\:\;\"'«»()\[\]،۔؟!٭…\-–—]+")

LETTERS = {
    "ا": "a", "آ": "aa", "أ": "a", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ث": "s", "ج": "j", "چ": "ch",
    "ح": "h", "خ": "kh", "د": "d", "ڈ": "d", "ذ": "z", "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh", "س": "s",
    "ش": "sh", "ص": "s", "ض": "z", "ط": "t", "ظ": "z", "ع": "a", "غ": "gh", "ف": "f", "ق": "q", "ک": "k",
    "ك": "k", "گ": "g", "ل": "l", "م": "m", "ن": "n", "ں": "n", "و": "o", "ہ": "h", "ھ": "h", "ۂ": "h",
    "ء": "", "ی": "i", "ي": "i", "ے": "e", "ئ": "i", "ۓ": "e", "ة": "h",
    "َ": "a", "ِ": "i", "ُ": "u", "ّ": "", "ْ": "", "ٰ": "a", "ً": "an",
}

PROMPT = """Write each Urdu word in Roman Urdu, the way Pakistanis type Urdu on WhatsApp and YouTube
(simple English letters, no accents). Examples: ہے = hai, میں = mein, کیا = kya, زندگی = zindagi,
بچہ = bacha, اللہ = Allah, سبق = sabaq, نہیں = nahi.
Return ONLY JSON: {"words": {"urdu word": "roman", ...}} with every word below.

WORDS:
"""


def _core(w):
    return PUNCT.sub("", w)


def guess(word):
    out = "".join(LETTERS.get(ch, ch if ch.isascii() else "") for ch in word)
    out = re.sub(r"(.)\1{2,}", r"\1\1", out)
    return out or word


def build_map(texts, cfg):
    words = []
    for t in texts:
        for w in str(t).split():
            c = _core(w)
            if c and not c.isascii() and c not in words:
                words.append(c)
    table = {}
    for i in range(0, len(words), 150):
        part = words[i:i + 150]
        try:
            got = ask_json(PROMPT + json.dumps(part, ensure_ascii=False), cfg, rounds=1).get("words") or {}
            for k, v in got.items():
                v = str(v).strip()
                if v and v.isascii() and len(v) < 40:
                    table[_core(k)] = v
        except Exception as e:  # noqa: BLE001
            print(f"  Roman Urdu AI skipped ({str(e)[:100]}), using simple spelling")
    return table


def to_roman(text, table):
    out = []
    for w in str(text).split():
        c = _core(w)
        if not c:
            continue
        r = c if c.isascii() else table.get(c) or guess(c)
        tail = "?" if w.endswith(("؟", "?")) else ("!" if w.endswith("!") else
                                                    ("," if w.endswith(("،", ",")) else ("." if w.endswith("۔") else "")))
        out.append(r + tail)
    return " ".join(out)
