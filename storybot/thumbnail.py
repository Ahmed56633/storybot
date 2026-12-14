"""Thumbnail: the most gripping picture of the story + big Urdu title, 1080x1920 (vertical, for Shorts)."""
import os
import subprocess

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "fonts")
W, H = 1080, 1920


def _pick(pics, variant=0):
    """Pictures ranked: the hook scene first, then the liveliest (bright, contrasty) ones.
    variant 0 = best, 1 = second best, ... (used when the owner asks for another thumbnail)."""
    scored = []
    for i, p in enumerate(pics):
        im = cv2.imread(p, cv2.IMREAD_GRAYSCALE)
        if im is None:
            continue
        s = float(im.std()) + (25 if i == 0 else 0) - (40 if im.mean() < 45 else 0) - i * 0.5
        scored.append((s, p))
    scored.sort(key=lambda x: -x[0])
    return scored[variant % len(scored)][1] if scored else pics[0]


COLORS = ["&H0000E1FF", "&H00FFFFFF", "&H0066FF66", "&H00FFD27F"]  # yellow, white, green, light blue


def _esc(s):
    return str(s).replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def make(pics, story, cfg, out_path, work, variant=0):
    src = cv2.imread(_pick(pics, variant))
    h, w = src.shape[:2]
    scale = max(W / w, H / h)
    big = cv2.resize(src, (int(w * scale + 0.5), int(h * scale + 0.5)), interpolation=cv2.INTER_CUBIC)
    y0, x0 = (big.shape[0] - H) // 2, (big.shape[1] - W) // 2
    img = big[y0:y0 + H, x0:x0 + W].copy()
    img = cv2.convertScaleAbs(img, alpha=1.12, beta=4)  # a little punch
    shade = np.linspace(0, 1, H, dtype=np.float32) ** 2.2  # dark at the bottom for the title
    shade = np.maximum(shade, (1 - np.linspace(0, 1, H, dtype=np.float32)) ** 6 * 0.6)
    img = (img * (1 - 0.78 * shade[:, None, None])).astype(np.uint8)
    bg = os.path.join(work, "thumb_bg.png")
    cv2.imwrite(bg, img)

    urdu = cfg.get("language", "urdu").lower() == "urdu"
    font = "UrduCaption" if urdu else "StoryCaption"
    title = _esc(story.get("title", ""))
    roman = _esc(story.get("title_roman", ""))
    handle = _esc(cfg.get("channel", {}).get("handle", ""))
    rl = "‏" if urdu else ""
    badge = ""
    if story.get("parts", 1) > 1:
        badge = f"Dialogue: 0,0:00:00.00,0:00:05.00,Badge,,0,0,0,,{rl}قسط {story['part']}{rl}"
    ass = f"""[Script Info]
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Big,{font},175,{COLORS[variant % len(COLORS)]},&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,10,8,2,70,70,330,1
Style: Roman,StoryCaption,60,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,1,0,0,0,100,100,0,0,1,5,3,2,70,70,215,1
Style: Badge,{font},80,&H00000000,&H00000000,&H0000D7FF,&H0000D7FF,0,0,0,0,100,100,0,0,3,18,0,8,60,60,120,1
Style: Mark,StoryCaption,42,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,3,2,2,60,60,110,1
[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:05.00,Big,,0,0,0,,{rl}{title}{rl}
Dialogue: 0,0:00:00.00,0:00:05.00,Roman,,0,0,0,,{roman}
Dialogue: 0,0:00:00.00,0:00:05.00,Mark,,0,0,0,,{handle}
{badge}
"""
    ass_path = os.path.join(work, "thumb.ass")
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write(ass)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", bg,
                    "-vf", f"ass={ass_path}:fontsdir={FONTS}", "-frames:v", "1", "-q:v", "3", out_path], check=True)
    if os.path.getsize(out_path) > 1_900_000:  # YouTube limit is 2 MB
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", out_path, "-q:v", "6", out_path + ".jpg"],
                       check=True)
        os.replace(out_path + ".jpg", out_path)
    return out_path
