"""Builds the 1080x1920 short: moving pictures, smooth transitions, film look, captions, voices, music."""
import json
import os
import random
import re
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "fonts")
FPS = 30
W, H = 1080, 1920
XF = 0.4  # transition length (s)

MOTIONS = [
    ("min(1+0.16*on/{n},1.16)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),           # push in
    ("1.16-0.16*on/{n}", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"),                  # pull out
    ("1.14", "(iw-iw/zoom)*on/{n}", "ih/2-(ih/zoom/2)"),                           # pan right
    ("1.14", "(iw-iw/zoom)*(1-on/{n})", "ih/2-(ih/zoom/2)"),                       # pan left
    ("min(1+0.2*on/{n},1.2)", "iw/2-(iw/zoom/2)", "ih/3-(ih/zoom/3)"),             # push to faces
    ("1.14", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*(1-on/{n})"),                       # tilt up
    ("1.14", "iw/2-(iw/zoom/2)", "(ih-ih/zoom)*on/{n}"),                           # tilt down
]
TRANSITIONS = ["fade", "dissolve", "smoothleft", "smoothright", "smoothup", "fadeblack", "circleopen"]


def run(cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + p.stderr[-2500:])
    return p


def duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path]).stdout
    return float(json.loads(out)["format"]["duration"])


def _clip(img, seconds, out, motion):
    n = max(int(round(seconds * FPS)), 2)
    z, x, y = (m.format(n=n) for m in motion)
    vf = (f"scale={W * 2}:{H * 2}:force_original_aspect_ratio=increase:flags=lanczos,crop={W * 2}:{H * 2},"
          f"zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={W}x{H}:fps={FPS},setsar=1,format=yuv420p")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", img, "-vf", vf, "-frames:v", str(n),
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-r", str(FPS), out])


# ---------------- captions ----------------

def _t(t):
    t = max(t, 0)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def _clean(w):
    return re.sub(r"[{}\\]", "", w)


def _chunks(words, max_words=3):
    chunks, cur = [], []
    for w in words:
        if cur and (w["speaker"] != cur[-1]["speaker"] or w["start"] - cur[-1]["end"] > 0.35):
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= max_words or re.search(r"[.!?,;:]$", w["text"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def make_captions(words, story, total, path, palette, names):
    part, parts = story.get("part", 1), story.get("parts", 1)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,StoryCaption,90,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,0,0,0,0,100,100,1,0,1,7,3,5,60,60,0,1
Style: Name,StoryCaption,44,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,0,0,0,0,100,100,2,0,3,10,0,5,60,60,0,1
Style: Title,StoryCaption,62,&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,3,18,0,8,70,70,170,1
Style: Badge,StoryCaption,46,&H00000000,&H00000000,&H0000D7FF,&H0000D7FF,0,0,0,0,100,100,2,0,3,12,0,8,70,70,90,1
Style: End,StoryCaption,76,&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,0,0,0,0,100,100,1,0,3,24,0,5,70,70,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = [f"Dialogue: 2,{_t(0)},{_t(3.2)},Title,,0,0,0,,{{\\fad(150,300)}}{_clean(story['title']).upper()}"]
    if parts > 1:
        ev.append(f"Dialogue: 3,{_t(0)},{_t(3.2)},Badge,,0,0,0,,{{\\fad(150,300)}}PART {part} OF {parts}")
        if part < parts:
            ev.append(f"Dialogue: 4,{_t(total - 2.6)},{_t(total)},End,,0,0,0,,"
                      f"{{\\fad(250,0)\\pos({W // 2},{H // 2})}}PART {part + 1} COMES NEXT\\NFOLLOW SO YOU DON'T MISS IT")
    y = int(H * 0.66)
    for chunk in _chunks(words):
        spk = chunk[0]["speaker"]
        color = palette.get(spk, palette["narrator"])
        if spk != "narrator":  # show who is talking
            ev.append(f"Dialogue: 1,{_t(chunk[0]['start'])},{_t(chunk[-1]['end'] + 0.15)},Name,,0,0,0,,"
                      f"{{\\pos({W // 2},{y - 100})\\3c&H{color}&\\4c&H{color}&\\c&H000000&}}{_clean(names[spk]).upper()}")
        for i, w in enumerate(chunk):
            end = chunk[i + 1]["start"] if i + 1 < len(chunk) else w["end"] + 0.15
            parts_txt = []
            for j, ww in enumerate(chunk):
                txt = _clean(ww["text"]).upper()
                if j == i:
                    txt = f"{{\\c&H{color}&\\fscx112\\fscy112}}{txt}{{\\c&HFFFFFF&\\fscx100\\fscy100}}"
                parts_txt.append(txt)
            ev.append(f"Dialogue: 0,{_t(w['start'])},{_t(end)},Cap,,0,0,0,,"
                      f"{{\\pos({W // 2},{y})}}{' '.join(parts_txt)}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(ev) + "\n")


# ---------------- timing ----------------

def scene_durations(seg_times, n_scenes, total):
    starts = {}
    for s in seg_times:
        starts.setdefault(s["scene"], s["start"])
    order = sorted(starts)
    if not order:
        order = [0]
        starts = {0: 0.0}
    starts[order[0]] = 0.0
    out = []
    for k, sc in enumerate(order):
        end = starts[order[k + 1]] if k + 1 < len(order) else total
        out.append((sc, end - starts[sc]))
    # very long scenes are split visually by re-using motion; very short ones are merged
    merged = []
    for sc, d in out:
        if merged and d < 1.2:
            merged[-1] = (merged[-1][0], merged[-1][1] + d)
        else:
            merged.append((sc, d))
    return [(sc, d) for sc, d in merged if sc < n_scenes]


# ---------------- final build ----------------

def build_video(images, voice_path, music_path, words, seg_times, story, cast, cfg, work, out_path):
    total = duration(voice_path) + (2.8 if story.get("part", 1) < story.get("parts", 1) else 1.4)
    plan = scene_durations(seg_times, len(images), total)
    motions = MOTIONS[:]
    random.shuffle(motions)

    clips = []
    for k, (sc, d) in enumerate(plan):
        length = d + (XF if k < len(plan) - 1 else 0)
        clip = os.path.join(work, f"clip_{k:02d}.mp4")
        _clip(images[sc], length, clip, motions[k % len(motions)])
        clips.append((clip, d))
    print(f"  {len(clips)} moving shots ready")

    palette_pool = cfg["caption_colors"][:]
    random.shuffle(palette_pool)
    palette = {"narrator": palette_pool[0]}
    for i, spk in enumerate([s for s in cast if s != "narrator"]):
        palette[spk] = palette_pool[(i + 1) % len(palette_pool)]
    names = {c["id"]: c["name"] for c in story["characters"]}
    subs = os.path.join(work, "captions.ass")
    make_captions(words, story, total, subs, palette, names)

    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for c, _ in clips:
        cmd += ["-i", c]
    vi = len(clips)
    cmd += ["-i", voice_path, "-i", music_path]

    # smooth transitions between shots
    fc, last, offset = [], "[0:v]", 0.0
    for k in range(1, len(clips)):
        offset += clips[k - 1][1]
        tr = random.choice(TRANSITIONS)
        out = f"[x{k}]"
        fc.append(f"{last}[{k}:v]xfade=transition={tr}:duration={XF}:offset={offset:.3f}{out}")
        last = out
    grade = random.choice(cfg["looks"])
    fc.append(f"{last}{grade},vignette=PI/5,noise=alls=5:allf=t,"
              f"ass={subs}:fontsdir={FONTS},format=yuv420p[v]")
    vol = cfg.get("music_volume", 0.12)
    fc.append(f"[{vi}:a]aresample=44100,apad,atrim=0:{total:.2f}[vo]")
    fc.append(f"[{vi + 1}:a]aresample=44100,volume={vol},atrim=0:{total:.2f}[mu]")
    # music ducks under the voices
    fc.append("[vo]asplit=2[vo1][vo2]")
    fc.append("[mu][vo1]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[duck]")
    fc.append("[vo2][duck]amix=inputs=2:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
            "-r", str(FPS), "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart", out_path]
    run(cmd)
    print(f"  video ready ({total:.1f}s)")
    return out_path
