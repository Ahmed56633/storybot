"""Voices: a different narrator and a different voice for every character, every story.

URDU, in order (config voice.urdu_engine):
  1. Kokoro-82M Hindi voices (see kokoro_ur.py). The narrator changes with every new story.
  2. Microsoft Edge neural voices (free, Pakistani) - for the whole video if Kokoro cannot do it.
Each character also gets its own pitch and speed, so no two characters sound the same.
ENGLISH, in order:
  1. Kokoro-82M  (open model, Apache 2.0 licence = free for commercial use, runs inside GitHub,
                  no outside service that can shut down; 28 English voices + voice blending)
  2. Google Gemini TTS (official API, 30 voices)               - GEMINI_API_KEY
"""
import base64
import os
import random
import re
import subprocess
import wave

import numpy as np
import requests

SR = 24000

KOKORO = {
    ("female", "a"): ["af_heart", "af_bella", "af_nicole", "af_aoede", "af_kore", "af_sarah",
                      "af_nova", "af_sky", "af_jessica", "af_river", "af_alloy"],
    ("male", "a"): ["am_michael", "am_fenrir", "am_puck", "am_echo", "am_eric", "am_liam",
                    "am_onyx", "am_adam"],
    ("female", "b"): ["bf_emma", "bf_isabella", "bf_alice", "bf_lily"],
    ("male", "b"): ["bm_george", "bm_fable", "bm_lewis", "bm_daniel"],
}
NARRATOR_BEST = {"female": ["af_heart", "af_bella", "bf_emma", "af_nicole"],
                 "male": ["am_michael", "bm_george", "am_fenrir", "bm_fable", "am_onyx"]}
GEMINI_VOICES = {
    "female": ["Zephyr", "Kore", "Leda", "Aoede", "Callirrhoe", "Autonoe", "Despina", "Erinome",
               "Laomedeia", "Achernar", "Gacrux", "Pulcherrima", "Vindemiatrix", "Sulafat"],
    "male": ["Puck", "Charon", "Fenrir", "Orus", "Enceladus", "Iapetus", "Umbriel", "Algieba",
             "Algenib", "Rasalgethi", "Alnilam", "Schedar", "Achird", "Zubenelgenubi", "Sadachbia",
             "Sadaltager"],
}
EDGE_URDU = {
    # Only the Pakistani (ur-PK) voices: Pakistani accent and lehja for every character.
    # Different characters get different pitch/speed so two people never sound the same.
    "male": ["ur-PK-AsadNeural"],
    "female": ["ur-PK-UzmaNeural"],
}
AGE_STYLE = {  # speed, pitch factor
    "child": (1.05, 1.18), "teen": (1.04, 1.07), "young adult": (1.0, 1.0),
    "adult": (0.98, 1.0), "elderly": (0.9, 0.94),
}


# ---------------- casting ----------------

def _pick_voice(gender, used, recent, narrator=False):
    accent = random.choice(["a", "a", "b"])
    pool = [v for v in KOKORO[(gender, accent)] if v not in used]
    if not pool:
        pool = [v for k, vs in KOKORO.items() if k[0] == gender for v in vs if v not in used]
    fresh = [v for v in pool if v not in recent] or pool
    if narrator:
        best = [v for v in NARRATOR_BEST[gender] if v in fresh]
        main = random.choice(best or fresh)
    else:
        main = random.choice(fresh)
    accent = main[0]
    voice = main
    # blend with a second voice of the same accent -> a brand-new unique voice
    if random.random() < 0.6:
        others = [v for v in KOKORO[(gender, accent)] if v != main and v not in used]
        if others:
            voice = f"{main},{random.choice(others)}"
    return voice, accent


def _cast_urdu(story, fixed=None):
    cast = dict(fixed or {})
    looks = {c["id"]: c for c in story["characters"]}
    speakers = ["narrator"] + list(dict.fromkeys(s["speaker"] for s in story["segments"]
                                                 if s["speaker"] != "narrator"))
    used = {}  # voice -> pitch offsets already taken
    for c in cast.values():
        used.setdefault(c["voice"], []).append(c.get("pitch_hz", 0))
    for spk in speakers:
        if spk in cast:
            continue
        if spk == "narrator":
            gender, age = random.choice(["male", "female"]), "adult"
        else:
            c = looks[spk]
            gender = "female" if c.get("gender", "").lower().startswith("f") else "male"
            age = c.get("age_group", "adult").lower()
        # a small boy sounds natural with the (higher) female voice, a little lower and quicker
        voice_gender = "female" if (gender == "male" and age == "child") else gender
        pool = EDGE_URDU[voice_gender][:]
        random.shuffle(pool)
        free = [v for v in pool if v not in used]
        voice = free[0] if free else min(pool, key=lambda v: len(used.get(v, [])))
        taken = used.get(voice, [])
        by_age = {"child": [18, 26, 10], "teen": [8, 14, 2], "young adult": [0, 6, -6],
                  "adult": [0, -10, 8, -16], "elderly": [-18, -24, -12]}
        offsets = by_age.get(age, [0, -12, 10, -20, 18])
        if gender == "male" and age == "child":
            offsets = [-6, -10, -2]
        if spk == "narrator":
            offsets = [-4, 0, -8]
        offsets = offsets + [o + d for d in (12, -12, 20, -20) for o in offsets]
        hz = next((o for o in offsets if all(abs(o - t) >= 8 for t in taken)), random.randint(-24, 24))
        speed, pitch = AGE_STYLE.get(age, (1.0, 1.0))
        if spk == "narrator":
            speed = 0.95  # storyteller pace: calm and clear
        speed *= random.uniform(0.98, 1.02)
        used.setdefault(voice, []).append(hz)
        cast[spk] = {"engine": "edge", "voice": voice, "pitch_hz": hz, "speed": round(speed, 3),
                     "pitch": pitch, "lang": "ur", "gemini": "Kore" if gender == "female" else "Puck"}
    return cast


def _next_voice(voices, last):
    """The narrator voices take turns, story by story."""
    return voices[(voices.index(last) + 1) % len(voices)] if last in voices else voices[0]


def _cast_kokoro_urdu(story, voices, last_narrator, fixed=None):
    """Hindi Kokoro voices for the Urdu story. Every entry keeps its Edge voice as "backup"."""
    backup = _cast_urdu(story, {k: v["backup"] for k, v in (fixed or {}).items()})
    cast = dict(fixed or {})
    looks = {c["id"]: c for c in story["characters"]}
    by_gender = {"male": [v for v in voices if v[1] == "m"] or voices,
                 "female": [v for v in voices if v[1] == "f"] or voices}
    taken = [(c["voice"], c["pitch"]) for c in cast.values()]
    for spk, spare in backup.items():
        if spk in cast:
            continue
        if spk == "narrator":
            voice, speed, pitch = _next_voice(voices, last_narrator), 0.95, 1.0
        else:
            c = looks[spk]
            gender = "female" if c.get("gender", "").lower().startswith("f") else "male"
            age = c.get("age_group", "adult").lower()
            pool = by_gender["female" if age == "child" else gender]
            voice = min(pool, key=lambda v: sum(t[0] == v for t in taken))
            speed, base = AGE_STYLE.get(age, (1.0, 1.0))
            # the same voice again: a clearly higher or lower tone
            steps = [base * k for k in (1.0, 1.07, 0.93, 1.14, 0.87)]
            pitch = next((p for p in steps if all(v != voice or abs(p - q) >= 0.05 for v, q in taken)), base)
        taken.append((voice, pitch))
        cast[spk] = {"engine": "kokoro_ur", "voice": voice, "speed": speed, "pitch": round(pitch, 3),
                     "lang": "ur", "gemini": spare["gemini"], "backup": spare}
    return cast


def cast_voices(story, history_recent, fixed=None, language="urdu", cfg=None, last_narrator=None):
    if language.lower() == "urdu":
        vc = (cfg or {}).get("voice", {})
        # a story that began with the Edge voices keeps them until its last episode
        began_edge = any(c.get("engine") == "edge" for c in (fixed or {}).values())
        if vc.get("urdu_engine") == "kokoro" and vc.get("urdu_voices") and not began_edge:
            return _cast_kokoro_urdu(story, vc["urdu_voices"], last_narrator, fixed)
        return _cast_urdu(story, {k: v.get("backup", v) for k, v in (fixed or {}).items()})
    """Returns {speaker_id: {voice, lang, speed, pitch, gemini}} for narrator + every speaking character."""
    cast = dict(fixed or {})
    used = {p for c in cast.values() for p in c["voice"].split(",")}
    gem_used = {c["gemini"] for c in cast.values()}
    looks = {c["id"]: c for c in story["characters"]}
    speakers = ["narrator"] + list(dict.fromkeys(s["speaker"] for s in story["segments"]
                                                 if s["speaker"] != "narrator"))
    for spk in speakers:
        if spk in cast:
            continue
        if spk == "narrator":
            gender, age = random.choice(["male", "female"]), "adult"
        else:
            c = looks[spk]
            gender = "female" if c.get("gender", "").lower().startswith("f") else "male"
            age = c.get("age_group", "adult").lower()
        voice, lang = _pick_voice(gender, used, history_recent, narrator=spk == "narrator")
        used.update(voice.split(","))
        speed, pitch = AGE_STYLE.get(age, (1.0, 1.0))
        speed *= random.uniform(0.96, 1.04)
        gpool = [v for v in GEMINI_VOICES[gender] if v not in gem_used]
        gem = random.choice(gpool or GEMINI_VOICES[gender])
        gem_used.add(gem)
        cast[spk] = {"voice": voice, "lang": lang, "speed": round(speed, 3),
                     "pitch": pitch, "gemini": gem}
    return cast


# ---------------- engines ----------------

_PIPES = {}


def _kokoro(text, spec):
    from kokoro import KPipeline  # loaded only when needed
    lang = spec["lang"]
    if lang not in _PIPES:
        _PIPES[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    pipe = _PIPES[lang]
    chunks, words, offset = [], [], 0.0
    for res in pipe(text, voice=spec["voice"], speed=spec["speed"], split_pattern=r"\n+"):
        audio = res.audio.cpu().numpy() if hasattr(res.audio, "cpu") else np.asarray(res.audio)
        dur = len(audio) / SR
        toks = getattr(res, "tokens", None) or []
        got = [t for t in toks if getattr(t, "start_ts", None) is not None and t.text.strip()
               and re.search(r"\w", t.text)]
        if got:
            for t in got:
                words.append({"text": t.text, "start": offset + t.start_ts,
                              "end": offset + (t.end_ts or t.start_ts + 0.2)})
        else:
            words += _spread(res.graphemes, offset, dur)
        chunks.append(audio)
        offset += dur
    if not chunks:
        raise RuntimeError("kokoro produced no audio")
    return np.concatenate(chunks).astype(np.float32), _merge_punct(words, text)


async def _edge_stream(text, spec, path):
    import edge_tts
    rate = f"{int(round((spec.get('speed', 1.0) - 1) * 100)):+d}%"
    pitch = f"{int(spec.get('pitch_hz', 0)):+d}Hz"
    comm = edge_tts.Communicate(text, spec["voice"], rate=rate, pitch=pitch, boundary="WordBoundary")
    words = []
    with open(path, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                st = chunk["offset"] / 10_000_000
                words.append({"text": chunk["text"], "start": st, "end": st + chunk["duration"] / 10_000_000})
    return words


def _edge(text, spec, tmp):
    import asyncio
    mp3 = tmp + ".mp3"
    words = asyncio.run(_edge_stream(text, spec, mp3))
    wav = tmp + ".wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-ac", "1", "-ar", str(SR), wav], check=True)
    with wave.open(wav) as w:
        audio = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    # trim leading/trailing silence edge-tts adds, shifting word times
    idx = np.where(np.abs(audio) > 0.01)[0]
    if len(idx):
        lead = max(idx[0] - int(0.03 * SR), 0)
        audio = audio[lead:idx[-1] + int(0.08 * SR)]
        words = [{**w, "start": w["start"] - lead / SR, "end": w["end"] - lead / SR} for w in words]
    if not words:
        words = _spread(text, 0.0, len(audio) / SR)
    return audio, words


def _gemini_tts(text, spec, cfg):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no GEMINI_API_KEY")
    last = None
    for model in cfg["voice"]["gemini_tts_models"]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        r = requests.post(url, headers={"x-goog-api-key": key}, timeout=120, json={
            "contents": [{"parts": [{"text": f"Read this like an audiobook storyteller: {text}"}]}],
            "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": spec["gemini"]}}}},
        })
        if r.status_code == 200:
            b64 = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"]
            pcm = np.frombuffer(base64.b64decode(b64), dtype=np.int16).astype(np.float32) / 32768
            return pcm, _spread(text, 0.0, len(pcm) / SR)
        last = f"{model}: {r.status_code} {r.text[:150]}"
    raise RuntimeError(last)


def _spread(text, offset, dur):
    """Estimate word timings when the engine gives none."""
    ws = text.split()
    if not ws:
        return []
    total = sum(len(w) + 2 for w in ws)
    t, out = offset + 0.05, []
    usable = max(dur - 0.1, 0.1)
    for w in ws:
        d = usable * (len(w) + 2) / total
        out.append({"text": w, "start": t, "end": t + d * 0.92})
        t += d
    return out


def _merge_punct(words, text):
    """Kokoro gives punctuation as separate tokens; glue it back so captions read naturally."""
    out = []
    for w in words:
        if out and not re.search(r"\w", w["text"]):
            out[-1]["text"] += w["text"]
        else:
            out.append(dict(w))
    return out


def _pitch(audio, factor, tmp):
    if abs(factor - 1.0) < 0.01:
        return audio
    a, b = tmp + "_in.wav", tmp + "_out.wav"
    _write(a, audio)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", a, "-af",
                    f"asetrate={int(SR * factor)},aresample={SR},atempo={1 / factor:.4f}", b], check=True)
    with wave.open(b) as w:
        out = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    return out


def _write(path, audio):
    pcm = (np.clip(audio, -1, 1) * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ---------------- whole story ----------------

def _speak_kokoro_urdu(story, cast, cfg):
    """All segments in the Kokoro Hindi voices: [(audio, words)]. A slow voice is sped up a little when the
    video would otherwise pass the Reels limit."""
    from . import kokoro_ur
    segs = story["segments"]
    hindi = kokoro_ur.to_devanagari([s["text"] for s in segs], story["characters"], cfg)
    limit = cfg.get("voice", {}).get("max_seconds", 86)
    pace = 1.0
    for _ in range(2):
        out = []
        for seg, line in zip(segs, hindi):
            spec = cast[seg["speaker"]]
            audio, words = kokoro_ur.speak(seg["text"], line, spec["voice"], spec["speed"] * pace)
            out.append((audio, words or _spread(seg["text"], 0.0, len(audio) / SR)))
        total = sum(len(a) for a, _ in out) / SR + 0.4 * len(out)
        if total <= limit or pace > 1.0:
            break
        pace = min(total / limit, 1.15)
        print(f"  {total:.0f}s of voice is too long, reading {pace:.2f}x faster")
    return out


def make_voice(story, cast, cfg, out_path):
    """Speaks every segment with its speaker's voice. Returns (words, segment_times)."""
    ready = None
    if any(c.get("engine") == "kokoro_ur" for c in cast.values()):
        try:
            ready = _speak_kokoro_urdu(story, cast, cfg)
        except Exception as e:  # noqa: BLE001  (a video in the old voice is better than no video)
            print(f"  Kokoro Urdu failed ({str(e)[:160]}), using the Edge voices for this video")
            cast = {k: v.get("backup", v) for k, v in cast.items()}
    audio_parts, words, seg_times = [], [], []
    t = 0.25
    audio_parts.append(np.zeros(int(SR * 0.25), dtype=np.float32))
    engine_used = set()
    prev = None
    for i, seg in enumerate(story["segments"]):
        spec = cast[seg["speaker"]]
        if ready:
            audio, w = ready[i]
            engine_used.add("Kokoro Urdu")
        elif spec.get("engine") == "edge":
            audio, w = None, None
            for attempt in range(3):
                try:
                    audio, w = _edge(seg["text"], spec, out_path + f".seg{i}")
                    engine_used.add("Edge Urdu")
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"  Edge voice attempt {attempt + 1} failed: {str(e)[:120]}")
                    import time
                    time.sleep(5 * (attempt + 1))
            if audio is None:
                audio, w = _gemini_tts(seg["text"], spec, cfg)
                engine_used.add("Gemini TTS")
        else:
            try:
                audio, w = _kokoro(seg["text"], spec)
                engine_used.add("Kokoro")
            except Exception as e:  # noqa: BLE001
                print(f"  Kokoro failed ({str(e)[:100]}), using Gemini TTS")
                audio, w = _gemini_tts(seg["text"], spec, cfg)
                engine_used.add("Gemini TTS")
        audio = _pitch(audio, spec["pitch"], out_path + f".seg{i}")
        peak = np.max(np.abs(audio)) or 1
        audio = audio / peak * 0.89
        gap = 0.18 if seg["speaker"] == prev else 0.42
        if i:
            audio_parts.append(np.zeros(int(SR * gap), dtype=np.float32))
            t += gap
        dur = len(audio) / SR
        for x in w:
            words.append({"text": x["text"], "start": t + x["start"], "end": t + x["end"],
                          "speaker": seg["speaker"]})
        seg_times.append({"start": t, "end": t + dur, "scene": seg["scene"], "speaker": seg["speaker"]})
        audio_parts.append(audio)
        t += dur
        prev = seg["speaker"]
    _write(out_path, np.concatenate(audio_parts))
    desc = ", ".join(f"{k}={v['voice']}({v.get('pitch_hz', 0):+d}Hz)" for k, v in cast.items())
    print(f"  voices: {desc} [{'/'.join(sorted(engine_used))}]")
    return words, seg_times
