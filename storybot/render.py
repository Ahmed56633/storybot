"""Turns still pictures into a lively vertical video, for free.

- 3D effect: a free open depth model (Depth Anything V2 Small, Apache-2.0) tells which parts of a
  picture are near and far; the camera then moves and near things shift more than far things.
- 2-3 different shots from every picture (wide, push-in to the face, close-up drift, pan, tilt).
- Atmosphere effects drawn by code: rain, snow, dust, magic sparkles, embers, fog, light glow.
- Smooth crossfades between pictures, whoosh and ambience sounds, Urdu (Nastaliq) captions.
"""
import json
import math
import os
import random
import re
import subprocess
import wave

import cv2
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONTS = os.path.join(ROOT, "fonts")
RW, RH = 720, 1280          # render size (upscaled to 1080x1920 at the end)
OW, OH = 1080, 1920         # final size
SRC_SCALE = 1.2             # source picture is made 20% bigger than the frame (room to move)
SR = 44100


def run(cmd, **kw):
    p = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg failed:\n" + p.stderr[-2500:])
    return p


def duration(path):
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", path]).stdout
    return float(json.loads(out)["format"]["duration"])


# ---------------------------------------------------------------- depth

_DEPTH = {"pipe": None, "failed": False}


def depth_map(img_bgr):
    """Near = 1, far = 0. Uses Depth Anything V2 Small; falls back to a simple guess."""
    h, w = img_bgr.shape[:2]
    if not _DEPTH["failed"]:
        try:
            if _DEPTH["pipe"] is None:
                from transformers import pipeline
                _DEPTH["pipe"] = pipeline("depth-estimation",
                                          model="depth-anything/Depth-Anything-V2-Small-hf", device=-1)
            from PIL import Image
            out = _DEPTH["pipe"](Image.fromarray(cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)))
            d = out["predicted_depth"]
            d = d.squeeze().cpu().numpy() if hasattr(d, "cpu") else np.asarray(d)
            d = cv2.resize(d.astype(np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
            lo, hi = np.percentile(d, 2), np.percentile(d, 98)
            d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
            return cv2.GaussianBlur(d, (0, 0), 3)
        except Exception as e:  # noqa: BLE001
            print(f"  depth model unavailable ({str(e)[:120]}), using simple depth")
            _DEPTH["failed"] = True
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = 0.35 + 0.5 * (yy / h)
    d += 0.35 * np.exp(-(((xx - w / 2) / (0.28 * w)) ** 2 + ((yy - 0.55 * h) / (0.3 * h)) ** 2))
    return np.clip(d, 0, 1).astype(np.float32)


def subject_point(depth):
    """Where the main subject (nearest big thing) is - used for close-ups."""
    h, w = depth.shape
    thr = np.percentile(depth, 82)
    ys, xs = np.where(depth >= thr)
    if len(xs) < 50:
        return w / 2, h * 0.42
    return float(np.median(xs)), float(np.percentile(ys, 30))   # upper part of subject = face


# ---------------------------------------------------------------- shots

def _ease(t):
    return t * t * (3 - 2 * t)


def plan_shots(dur, subj, src_w, src_h, rng, first_kind=None):
    kmax = src_w / RW                      # whole picture width visible
    n = max(1, min(4, int(dur / 2.3 + 0.5)))   # a fresh angle about every 2-2.5 seconds
    lens = [dur / n] * n
    wides = ["establish", "pan", "pull_out", "tilt"]
    closes = ["push_subject", "closeup_drift", "tilt"]
    kinds = [first_kind or rng.choice(wides)]
    for _ in range(n - 1):  # never the same move twice in a row
        kinds.append(rng.choice([k for k in closes + wides[:2] if k != kinds[-1]]))
    sx, sy = subj
    shots = []
    for kind, L in zip(kinds, lens):
        A = rng.uniform(10, 18) * rng.choice([-1, 1])        # parallax strength (source px)
        if kind == "establish":
            k0, k1 = kmax * 0.98, kmax * 0.88
            c0 = (src_w / 2, src_h / 2)
            c1 = (src_w / 2 + rng.uniform(-20, 20), src_h / 2 + rng.uniform(-20, 20))
            p0, p1 = (-A, 0), (A, 0)
        elif kind == "pull_out":
            k0, k1 = kmax * 0.7, kmax * 0.95
            c0, c1 = (sx, sy), (src_w / 2, src_h / 2)
            p0, p1 = (0, -A * 0.6), (0, A * 0.6)
        elif kind == "pan":
            k0 = k1 = kmax * 0.78
            span = (src_w - RW * k0) / 2
            d = rng.choice([-1, 1])
            c0, c1 = (src_w / 2 - d * span * 0.9, src_h / 2), (src_w / 2 + d * span * 0.9, src_h / 2)
            p0, p1 = (d * A, 0), (-d * A, 0)
        elif kind == "tilt":
            k0 = k1 = kmax * 0.8
            span = (src_h - RH * k0) / 2
            d = rng.choice([-1, 1])
            c0, c1 = (src_w / 2, src_h / 2 - d * span * 0.85), (src_w / 2, src_h / 2 + d * span * 0.85)
            p0, p1 = (0, d * A * 0.7), (0, -d * A * 0.7)
        elif kind == "push_subject":
            k0, k1 = kmax * 0.85, kmax * 0.6
            c0, c1 = (src_w / 2, src_h / 2), (sx, sy)
            p0, p1 = (-A * 0.5, 0), (A * 0.5, 0)
        else:  # closeup_drift
            k0, k1 = kmax * 0.58, kmax * 0.54
            c0 = (sx - rng.uniform(15, 30), sy)
            c1 = (sx + rng.uniform(15, 30), sy - rng.uniform(0, 15))
            p0, p1 = (A, 0), (-A, 0)
        shots.append({"kind": kind, "dur": L, "k": (k0, k1), "c": (c0, c1), "p": (p0, p1)})
    return shots


def _clamp_center(cx, cy, k, src_w, src_h):
    hw, hh = RW * k / 2, RH * k / 2
    cx = min(max(cx, hw), src_w - hw)
    cy = min(max(cy, hh), src_h - hh)
    return cx, cy


class Camera:
    """life=True makes the picture feel alive (free, no AI video): the near subject gently breathes
    (swells and settles about the face) and sways like in a light breeze, more at the top than the feet."""

    def __init__(self, src, depth, subject=None, life=True, rng=None):
        self.src, self.depth = src, depth
        self.h, self.w = src.shape[:2]
        self.life = life
        self.subj = subject or (self.w / 2, self.h * 0.42)
        r = rng or random.Random()
        self.breath_T, self.sway_T, self.ph = r.uniform(3.2, 4.2), r.uniform(4.5, 6.5), r.uniform(0, 6.28)
        u = np.arange(RW, dtype=np.float32) - RW / 2
        v = np.arange(RH, dtype=np.float32) - RH / 2
        self.U, self.V = np.meshgrid(u, v)
        self.d0 = float(np.median(depth))

    def frame(self, shot, t, sec=0.0):
        e = _ease(t)
        k = shot["k"][0] + (shot["k"][1] - shot["k"][0]) * e
        cx = shot["c"][0][0] + (shot["c"][1][0] - shot["c"][0][0]) * e
        cy = shot["c"][0][1] + (shot["c"][1][1] - shot["c"][0][1]) * e
        cx, cy = _clamp_center(cx, cy, k, self.w, self.h)
        px = shot["p"][0][0] + (shot["p"][1][0] - shot["p"][0][0]) * e
        py = shot["p"][0][1] + (shot["p"][1][1] - shot["p"][0][1]) * e
        bx = self.U * k + cx
        by = self.V * k + cy
        if px or py or self.life:
            dd = cv2.remap(self.depth, bx, by, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            if px or py:
                bx = bx + px * (dd - self.d0)
                by = by + py * (dd - self.d0)
            if self.life:
                near = np.clip((dd - 0.5) / 0.4, 0, 1)
                near = near * near * (3 - 2 * near)
                sx, sy = self.subj
                b = 0.011 * math.sin(2 * math.pi * sec / self.breath_T + self.ph)
                bx = bx - (bx - sx) * b * near
                by = by - (by - sy) * b * 1.4 * near
                top = np.clip(1.0 - (by - sy + self.h * 0.1) / self.h, 0.2, 1.0)
                bx = bx + 2.2 * math.sin(2 * math.pi * sec / self.sway_T + self.ph) * near * top
        return cv2.remap(self.src, bx, by, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


# ---------------------------------------------------------------- effects

class Effect:
    def __init__(self, kind, rng):
        self.kind, self.rng = kind, rng
        n = {"rain": 230, "snow": 160, "dust": 70, "sparkle": 55, "embers": 70}.get(kind, 0)
        self.x = rng.uniform(0, RW, n)
        self.y = rng.uniform(0, RH, n)
        self.s = rng.uniform(0.6, 1.4, n)
        self.ph = rng.uniform(0, 6.28, n)
        if kind == "fog":
            noise = rng.random((RH // 8, RW // 4)).astype(np.float32)
            noise = cv2.resize(noise, (RW * 2, RH), interpolation=cv2.INTER_CUBIC)
            self.fog = cv2.GaussianBlur(noise, (0, 0), 40)
            self.fog = (self.fog - self.fog.min()) / (np.ptp(self.fog) + 1e-6)

    def apply(self, img, f):
        k = self.kind
        if k == "rain":
            img = (img * np.array([1.0, 0.95, 0.88], np.float32)).astype(np.uint8)  # cooler, darker
            ov = img.copy()
            self.y = (self.y + 38 * self.s) % (RH + 60)
            for x, y, s in zip(self.x, self.y, self.s):
                cv2.line(ov, (int(x), int(y - 60)), (int(x + 8 * s), int(y - 60 + 34 * s)),
                         (225, 220, 210), 1, cv2.LINE_AA)
            return cv2.addWeighted(ov, 0.45, img, 0.55, 0)
        if k == "snow":
            ov = img.copy()
            self.y = (self.y + 2.2 * self.s) % RH
            xs = (self.x + 12 * np.sin(f * 0.04 + self.ph)) % RW
            for x, y, s in zip(xs, self.y, self.s):
                cv2.circle(ov, (int(x), int(y)), int(1 + 2 * s), (255, 255, 255), -1, cv2.LINE_AA)
            return cv2.addWeighted(ov, 0.7, img, 0.3, 0)
        if k in ("dust", "sparkle", "embers"):
            layer = np.zeros_like(img)
            if k == "dust":
                self.x = (self.x + 0.4 * self.s) % RW
                self.y = (self.y - 0.25 * self.s) % RH
                a = 0.5 + 0.5 * np.sin(f * 0.07 + self.ph)
                for x, y, s, al in zip(self.x, self.y, self.s, a):
                    c = int(150 * al)
                    cv2.circle(layer, (int(x), int(y)), int(1 + s), (c, c + 10, c + 25), -1, cv2.LINE_AA)
            elif k == "sparkle":
                self.y = (self.y - 0.6 * self.s) % RH
                a = np.clip(np.sin(f * 0.15 + self.ph), 0, 1)
                for x, y, s, al in zip(self.x, self.y, self.s, a):
                    r = int(2 + 7 * al * s)
                    col = (int(255 * al), int(240 * al), int(180 * al))
                    cv2.line(layer, (int(x - r), int(y)), (int(x + r), int(y)), col, 1, cv2.LINE_AA)
                    cv2.line(layer, (int(x), int(y - r)), (int(x), int(y + r)), col, 1, cv2.LINE_AA)
                    cv2.circle(layer, (int(x), int(y)), max(1, r // 3), col, -1, cv2.LINE_AA)
            else:  # embers
                self.y = (self.y - 2.0 * self.s) % RH
                xs = (self.x + 6 * np.sin(f * 0.08 + self.ph)) % RW
                a = 0.55 + 0.45 * np.sin(f * 0.3 + self.ph)
                for x, y, s, al in zip(xs, self.y, self.s, a):
                    cv2.circle(layer, (int(x), int(y)), int(1 + 1.6 * s), (40 * al, 140 * al, 255 * al),
                               -1, cv2.LINE_AA)
            layer = cv2.GaussianBlur(layer, (0, 0), 1.2)
            return cv2.add(img, layer)
        if k == "fog":
            off = int(f * 1.5) % RW
            fog = self.fog[:, off:off + RW]
            a = (0.28 * fog)[..., None]
            return (img * (1 - a) + 235 * a).astype(np.uint8)
        if k == "light":
            yy, xx = np.ogrid[0:RH, 0:RW]
            cx = RW * (0.3 + 0.4 * (0.5 + 0.5 * math.sin(f * 0.02)))
            g = np.exp(-(((xx - cx) / (RW * 0.6)) ** 2 + ((yy - RH * 0.25) / (RH * 0.45)) ** 2))
            a = (0.22 * g)[..., None]
            return np.clip(img + a * np.array([120, 200, 255], np.float32), 0, 255).astype(np.uint8)
        return img


# ---------------------------------------------------------------- light leak + stickers

def _leak_layer(rng):
    """A soft warm film light leak that slides across the frame for a moment at a scene change."""
    small = np.zeros((RH // 8, RW // 4), np.float32)
    for _ in range(3):
        cx, cy = rng.uniform(0, RW // 4), rng.uniform(0, RH // 8)
        r = rng.uniform(25, 60)
        yy, xx = np.ogrid[0:RH // 8, 0:RW // 4]
        small += np.exp(-(((xx - cx) / r) ** 2 + ((yy - cy) / (r * 1.6)) ** 2))
    small = np.clip(small / small.max(), 0, 1)
    mask = cv2.resize(small, (RW * 2, RH), interpolation=cv2.INTER_CUBIC)
    color = np.array(rng.choice([[60, 150, 255], [90, 120, 255], [150, 200, 255]]), np.float32)  # BGR warm
    return (mask[..., None] * color).astype(np.uint8)


STICKER_CODES = {"sad": "1f622", "wow": "1f62e", "love": "2764", "pray": "1f932", "angry": "1f620",
                 "happy": "1f60a", "idea": "1f4a1", "star": "2b50"}


def _sticker_png(name):
    """Noto Emoji picture (free, open licence), cached on disk."""
    code = STICKER_CODES.get(name)
    if not code:
        return None
    local = os.path.join(ROOT, "assets", "stickers", f"{code}.png")
    if os.path.exists(local):
        im = cv2.imread(local, cv2.IMREAD_UNCHANGED)
        if im is not None and im.shape[2] == 4:
            return im
    cache = os.path.join(os.path.expanduser("~"), ".cache", "storybot", "emoji")
    os.makedirs(cache, exist_ok=True)
    path = os.path.join(cache, f"{code}.png")
    if not os.path.exists(path):
        try:
            import requests
            r = None
            for url in (f"https://raw.githubusercontent.com/googlefonts/noto-emoji/main/png/128/emoji_u{code}.png",
                        f"https://cdn.jsdelivr.net/gh/googlefonts/noto-emoji@main/png/128/emoji_u{code}.png"):
                r = requests.get(url, timeout=30)
                if r.status_code == 200 and r.content[:4] == b"\x89PNG":
                    break
            else:
                print(f"  sticker '{name}' not available")
                return None
            with open(path, "wb") as f:
                f.write(r.content)
        except Exception:  # noqa: BLE001
            return None
    im = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    return im if im is not None and im.shape[2] == 4 else None


def _put_sticker(fr, png, t, pos):
    """Pop in (small bounce), stay, fade out. t = seconds since the sticker started."""
    if t < 0 or t > 2.0:
        return fr
    if t < 0.3:
        sc = 1.18 * math.sin(t / 0.3 * math.pi / 2)
    elif t < 0.45:
        sc = 1.18 - 0.18 * (t - 0.3) / 0.15
    else:
        sc = 1.0
    alpha = 1.0 if t < 1.6 else max(0.0, 1 - (t - 1.6) / 0.4)
    size = int(150 * sc)
    if size < 8:
        return fr
    st = cv2.resize(png, (size, size), interpolation=cv2.INTER_AREA)
    x, y = int(pos[0] - size / 2), int(pos[1] - size / 2)
    x0, y0 = max(x, 0), max(y, 0)
    x1, y1 = min(x + size, RW), min(y + size, RH)
    if x1 <= x0 or y1 <= y0:
        return fr
    part = st[y0 - y:y1 - y, x0 - x:x1 - x]
    a = (part[..., 3:4].astype(np.float32) / 255.0) * alpha
    roi = fr[y0:y1, x0:x1].astype(np.float32)
    fr[y0:y1, x0:x1] = (roi * (1 - a) + part[..., :3].astype(np.float32) * a).astype(np.uint8)
    return fr


# ---------------------------------------------------------------- timing

def scene_plan(seg_times, n_scenes, total):
    starts = {}
    for s in seg_times:
        starts.setdefault(s["scene"], s["start"])
    order = sorted(k for k in starts if k < n_scenes) or [0]
    starts[order[0]] = 0.0
    out = []
    for i, sc in enumerate(order):
        end = starts[order[i + 1]] if i + 1 < len(order) else total
        out.append([sc, end - starts.get(sc, 0.0)])
    merged = []
    for sc, d in out:
        if merged and d < 1.4:
            merged[-1][1] += d
        else:
            merged.append([sc, d])
    return merged


# ---------------------------------------------------------------- video frames

def render_frames(images, plan, effects, fps, xfade, out_path, use_depth=True, stickers=None, life=True):
    rng = np.random.default_rng(random.randint(0, 1 << 30))
    stickers = stickers or []
    pyrng = random.Random(random.randint(0, 1 << 30))
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
         "-s", f"{RW}x{RH}", "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "17", "-pix_fmt", "yuv420p", out_path], stdin=subprocess.PIPE)
    carry = []          # frames from the previous scene used for the crossfade
    total_frames = 0
    for idx, (sc, dur) in enumerate(plan):
        img = cv2.imread(images[sc])
        src_w, src_h = int(RW * SRC_SCALE), int(RH * SRC_SCALE)
        h, w = img.shape[:2]
        scale = max(src_w / w, src_h / h)
        img = cv2.resize(img, (int(w * scale + 0.5), int(h * scale + 0.5)), interpolation=cv2.INTER_LANCZOS4)
        y0, x0 = (img.shape[0] - src_h) // 2, (img.shape[1] - src_w) // 2
        img = img[y0:y0 + src_h, x0:x0 + src_w]
        depth = depth_map(img) if use_depth else np.full(img.shape[:2], 0.5, np.float32)
        subj = subject_point(depth)
        cam = Camera(img, depth, subj, life=life and use_depth, rng=pyrng)
        shots = plan_shots(dur, subj, src_w, src_h, pyrng,
                           first_kind="establish" if idx == 0 else None)
        eff = Effect(effects[sc] if sc < len(effects) else "none", rng)
        frames_needed = int(round(dur * fps))
        leak = _leak_layer(rng) if (idx > 0 and pyrng.random() < 0.4) else None
        leak_n = int(0.8 * fps)
        name = stickers[sc] if sc < len(stickers) else "none"
        png = _sticker_png(name) if name != "none" else None
        spos = (pyrng.choice([RW * 0.24, RW * 0.76]), RH * pyrng.uniform(0.2, 0.32))
        produced = 0
        g = 0
        for si, shot in enumerate(shots):
            n = int(round(shot["dur"] * fps)) if si < len(shots) - 1 else frames_needed - produced
            n = max(n, 1)
            extra = xfade if (si == len(shots) - 1 and idx < len(plan) - 1) else 0
            for j in range(n + extra):
                t = min(j / max(n - 1, 1), 1.0)
                fr = cam.frame(shot, t, g / fps)
                fr = eff.apply(fr, g)
                g += 1
                if j >= n:                       # tail frames for the next crossfade
                    carry.append(fr)
                    continue
                if carry and produced < len(carry):
                    a = (produced + 1) / (len(carry) + 1)
                    fr = cv2.addWeighted(fr, a, carry[produced], 1 - a, 0)
                if leak is not None and produced < leak_n:
                    k = math.sin(produced / leak_n * math.pi) * 0.33
                    off = int(produced / leak_n * RW * 0.8)
                    fr = cv2.addWeighted(fr, 1.0, leak[:, off:off + RW], k, 0)
                if png is not None:
                    fr = _put_sticker(fr, png, produced / fps - 0.5, spos)
                proc.stdin.write(fr.tobytes())
                produced += 1
        carry = carry[-xfade:] if idx < len(plan) - 1 else []
        total_frames += produced
        print(f"  picture {idx + 1}/{len(plan)}: {len(shots)} shot(s), {dur:.1f}s, effect={eff.kind}"
              + (", light leak" if leak is not None else "") + (f", sticker={name}" if png is not None else ""))
    proc.stdin.close()
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("frame encoding failed")
    return total_frames / fps


# ---------------------------------------------------------------- sound effects

def _noise(n, rng):
    return rng.standard_normal(n).astype(np.float32)


def _lp(x, cutoff):
    from scipy.signal import butter, lfilter
    b, a = butter(2, cutoff / (SR / 2))
    return lfilter(b, a, x).astype(np.float32)


def _bp(x, lo, hi):
    from scipy.signal import butter, lfilter
    b, a = butter(2, [lo / (SR / 2), hi / (SR / 2)], btype="band")
    return lfilter(b, a, x).astype(np.float32)


def _ambience(kind, n, dur, rng):
    """Very soft natural background sounds, made in code (no copyright)."""
    out = np.zeros(n, np.float32)
    if kind == "birds":
        for _ in range(int(dur * 1.3)):
            st = int(rng.uniform(0, max(dur - 0.4, 0.1)) * SR)
            for k in range(rng.integers(1, 4)):  # a short phrase of 1-3 chirps
                ln = int(rng.uniform(0.06, 0.14) * SR)
                tt = np.arange(ln) / SR
                f0 = rng.uniform(2600, 4200)
                sweep = f0 + rng.uniform(-900, 900) * tt / tt[-1]
                ch = np.sin(2 * math.pi * np.cumsum(sweep) / SR) * np.sin(np.linspace(0, math.pi, ln)) ** 2
                a = st + k * int(0.16 * SR)
                out[a:a + ln] += (ch * 0.05)[:len(out[a:a + ln])]
    elif kind == "crickets":
        tt = np.arange(n) / SR
        carrier = np.sin(2 * math.pi * 4600 * tt)
        pulse = (np.sin(2 * math.pi * 30 * tt) > 0.6).astype(np.float32)
        gate = (np.sin(2 * math.pi * 0.9 * tt + rng.uniform(0, 6)) > 0.2).astype(np.float32)
        out = _lp(carrier * pulse * gate, 6000) * 0.035
    elif kind == "wind":
        mod = 0.55 + 0.45 * np.sin(np.linspace(0, dur * 0.7, n) + rng.uniform(0, 6))
        out = _bp(_noise(n, rng), 150, 900) * 0.22 * mod
    elif kind == "water":
        mod = 0.7 + 0.3 * np.sin(np.linspace(0, dur * 2.2, n))
        out = _bp(_noise(n, rng), 400, 2500) * 0.12 * mod
    return out


def make_sfx(plan, effects, total, path, ambiences=None, stickers=None):
    ambiences, stickers = ambiences or [], stickers or []
    rng = np.random.default_rng(random.randint(0, 1 << 30))
    out = np.zeros(int(SR * (total + 1)), np.float32)
    t = 0.0
    for i, (sc, dur) in enumerate(plan):
        s = int(t * SR)
        if i > 0 and rng.random() < 0.6:   # soft whoosh on most picture changes (not all: stays natural)
            n = int(0.45 * SR)
            w = _bp(_noise(n, rng), 300, 3000)
            env = np.sin(np.linspace(0, math.pi, n)) ** 2
            out[max(s - n // 2, 0):max(s - n // 2, 0) + n] += (w * env * 0.11)[:len(out[max(s - n // 2, 0):max(s - n // 2, 0) + n])]
        kind = effects[sc] if sc < len(effects) else "none"
        n = int(dur * SR)
        fade = np.minimum(1, np.minimum(np.arange(n) / (0.4 * SR), (n - np.arange(n)) / (0.4 * SR)))
        if kind == "rain":
            amb = _lp(_noise(n, rng), 2500) * 0.25
        elif kind in ("fog", "snow"):
            mod = 0.5 + 0.5 * np.sin(np.linspace(0, dur * 0.8, n) + rng.uniform(0, 6))
            amb = _lp(_noise(n, rng), 600) * 0.3 * mod
        elif kind == "embers":
            amb = np.zeros(n, np.float32)
            clicks = rng.integers(0, n, int(dur * 25))
            amb[clicks] = rng.uniform(0.2, 0.6, len(clicks))
            amb = _bp(amb, 800, 6000) * 2
        elif kind == "sparkle":
            amb = np.zeros(n, np.float32)
            for k in range(6):
                st = int(rng.uniform(0, min(dur, 3)) * SR)
                ln = int(0.6 * SR)
                tt = np.arange(ln) / SR
                tone = np.sin(2 * math.pi * rng.uniform(1500, 3200) * tt) * np.exp(-tt * 6) * 0.08
                amb[st:st + ln] += tone[:len(amb[st:st + ln])]
        elif kind == "light":
            ln = min(n, int(1.2 * SR))
            tt = np.arange(ln) / SR
            amb = np.zeros(n, np.float32)
            amb[:ln] = np.sin(2 * math.pi * (300 + 500 * tt) * tt) * np.sin(np.linspace(0, math.pi, ln)) * 0.06
        else:
            amb = None
        if amb is not None:
            out[s:s + n] += (amb * fade)[:len(out[s:s + n])]
        place = ambiences[sc] if sc < len(ambiences) else "none"
        if place != "none":
            out[s:s + n] += (_ambience(place, n, dur, rng) * fade)[:len(out[s:s + n])]
        if (stickers[sc] if sc < len(stickers) else "none") != "none":  # soft "pop" with the sticker
            ln = int(0.12 * SR)
            tt = np.arange(ln) / SR
            pop = np.sin(2 * math.pi * (500 + 900 * tt / tt[-1]) * tt) * np.exp(-tt * 30) * 0.12
            a = s + int(0.5 * SR)
            out[a:a + ln] += pop[:len(out[a:a + ln])]
        t += dur
    out = np.clip(out, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((out * 32767).astype(np.int16).tobytes())
    return path


# ---------------------------------------------------------------- captions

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
        if len(cur) >= max_words or re.search(r"[.!?،۔؟,:]$", w["text"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    return chunks


def make_captions(words, story, total, path, palette, names, urdu, show_words=True, roman=None):
    part, parts = story.get("part", 1), story.get("parts", 1)
    # Urdu caption font changes from video to video (all free OFL fonts in fonts/)
    choice = story.get("_caption_font") or random.choice(["lateef", "lateef", "gulzar", "nastaliq"])
    story["_caption_font"] = choice
    font, size = {"lateef": ("Lateef", 116), "gulzar": ("Gulzar", 116),
                  "nastaliq": ("UrduCaption", 96)}[choice] if urdu else ("StoryCaption", 88)
    bold = -1 if (urdu and choice == "lateef") else 0
    tsize = 70 if urdu else 62
    nfont = "Noto Naskh Arabic" if urdu else font
    rl = "\u200f" if urdu else ""        # right-to-left mark keeps Urdu punctuation on the correct side
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {OW}
PlayResY: {OH}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,{font},{size},&H00E6F5FF,&H00FFFFFF,&H00142846,&H96000000,{bold},0,0,0,100,100,0,0,1,8,4,5,50,50,0,1
Style: Name,{nfont},{int(size * 0.72)},&H00000000,&H00000000,&H00FFFFFF,&H78000000,-1,0,0,0,100,100,0,0,3,8,3,5,50,50,0,1
Style: Title,UrduCaption,{tsize},&H00FFFFFF,&H00FFFFFF,&H00000000,&HA0000000,0,0,0,0,100,100,0,0,3,20,0,8,60,60,190,1
Style: Badge,UrduCaption,{int(tsize * 0.75)},&H00000000,&H00000000,&H0000D7FF,&H0000D7FF,0,0,0,0,100,100,0,0,3,14,0,8,60,60,95,1
Style: Mark,StoryCaption,30,&H60FFFFFF,&H60FFFFFF,&H90000000,&H00000000,0,0,0,0,100,100,1,0,1,2,0,9,0,40,60,1
Style: Roman,StoryCaption,84,&H0000E1FF,&H0000E1FF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,1,7,3,5,60,60,0,1
Style: CTA,StoryCaption,50,&H00FFFFFF,&H00FFFFFF,&H002020E0,&H00000000,-1,0,0,0,100,100,2,0,3,16,0,5,40,40,0,1
Style: CTA2,StoryCaption,50,&H00000000,&H00000000,&H0000E1FF,&H00000000,-1,0,0,0,100,100,2,0,3,16,0,5,40,40,0,1
Style: End,UrduCaption,{int(tsize * 1.1)},&H00FFFFFF,&H00FFFFFF,&H00000000,&HB4000000,0,0,0,0,100,100,0,0,3,26,0,5,60,60,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = [f"Dialogue: 2,{_t(0)},{_t(3.4)},Title,,0,0,0,,{{\\fad(150,300)}}{rl}{_clean(story['title'])}{rl}"]
    handle = story.get("watermark")
    if handle:
        ev.append(f"Dialogue: 5,{_t(0)},{_t(total)},Mark,,0,0,0,,{handle}")
    if parts > 1:
        badge = f"{rl}قسط {part}{rl}" if urdu else f"PART {part} OF {parts}"
        ev.append(f"Dialogue: 3,{_t(0)},{_t(3.4)},Badge,,0,0,0,,{{\\fad(150,300)}}{badge}")
        if part < parts:
            end = (f"{rl}اگلی قسط جلد آ رہی ہے{rl}\\N{rl}فالو کریں تاکہ رہ نہ جائے{rl}" if urdu
                   else f"PART {part + 1} COMES NEXT\\NFOLLOW SO YOU DON'T MISS IT")
            ev.append(f"Dialogue: 4,{_t(total - 2.6)},{_t(total)},End,,0,0,0,,"
                      f"{{\\fad(250,0)\\pos({OW // 2},{OH // 2})}}{end}")
    if story.get("_cta", True) and total > 12:
        # call to action: Like / Share / Follow (+ Subscribe), once in the middle and again at the end
        cy = int(OH * 0.86)
        pops = "\\fscx40\\fscy40\\t(0,180,\\fscx108\\fscy108)\\t(180,300,\\fscx100\\fscy100)"
        for st, en in ((total * 0.35, total * 0.35 + 3.2), (max(total - 3.4, total * 0.35 + 4), total)):
            ev.append(f"Dialogue: 6,{_t(st)},{_t(en)},CTA,,0,0,0,,{{\\pos({OW // 2},{cy})\\fad(0,250){pops}}}"
                      "LIKE  •  SHARE  •  FOLLOW")
            ev.append(f"Dialogue: 6,{_t(st + 0.5)},{_t(en)},CTA2,,0,0,0,,{{\\pos({OW // 2},{cy + 92})\\fad(0,250){pops}}}"
                      "SUBSCRIBE  🔔".replace("  🔔", ""))
    if show_words and roman is not None:
        # Roman Urdu subtitles in yellow that follow the voice: the word being spoken pops (white, bigger)
        from .roman import to_roman
        y = int(OH * 0.70)
        rw = [dict(w, text=to_roman(w["text"], roman)) for w in words]
        rw = [w for w in rw if w["text"]]
        chunks = _chunks(rw, 3)
        for ci, chunk in enumerate(chunks):
            stop = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else total
            spk = chunk[0]["speaker"]
            if spk != "narrator" and names.get(spk):
                nm = to_roman(names[spk], roman).title()
                ev.append(f"Dialogue: 1,{_t(chunk[0]['start'])},{_t(min(chunk[-1]['end'] + 0.12, stop))},Name,,0,0,0,,"
                          f"{{\\fnStoryCaption\\pos({OW // 2},{y - 120})\\3c&H{palette.get(spk, 'FFFFFF')}&}}\\h{_clean(nm)}\\h")
            for i, w in enumerate(chunk):
                st = w["start"] if i else chunk[0]["start"]
                en = chunk[i + 1]["start"] if i + 1 < len(chunk) else min(w["end"] + 0.12, stop)
                if en <= st:
                    continue
                parts_ = []
                for j, x in enumerate(chunk):
                    t = _clean(x["text"])
                    parts_.append("{\\c&HFFFFFF&\\fscx112\\fscy112}" + t + "{\\c&H00E1FF&\\fscx100\\fscy100}"
                                  if j == i else t)
                pop = "\\fscx92\\fscy92\\t(0,100,\\fscx100\\fscy100)" if i == 0 else ""
                ev.append(f"Dialogue: 0,{_t(st)},{_t(en)},Roman,,0,0,0,,{{\\pos({OW // 2},{y}){pop}}}" + " ".join(parts_))
    elif show_words:
        y = int(OH * 0.70)
        for chunk in _chunks(words, 3 if urdu else 3):
            spk = chunk[0]["speaker"]
            col = palette.get(spk, "FFFFFF")
            st, en = chunk[0]["start"], chunk[-1]["end"] + 0.12
            text = " ".join(_clean(w["text"]) for w in chunk)
            if not urdu:
                text = text.upper()
            if spk != "narrator" and names.get(spk):
                ev.append(f"Dialogue: 1,{_t(st)},{_t(en)},Name,,0,0,0,,"
                          f"{{\\pos({OW // 2},{y - 130})\\3c&H{col}&}}{rl}\\h{_clean(names[spk])}\\h{rl}")
            colour = "" if spk == "narrator" else f"\\c&H{col}&\\3c&H101010&"
            ev.append(f"Dialogue: 0,{_t(st)},{_t(en)},Cap,,0,0,0,,"
                      f"{{\\pos({OW // 2},{y})\\blur0.6{colour}\\fscx88\\fscy88\\t(0,110,\\fscx100\\fscy100)}}"
                      f"{rl}{text}{rl}")
    with open(path, "w", encoding="utf-8") as f:
        f.write(header + "\n".join(ev) + "\n")


# ---------------------------------------------------------------- final assembly

def build_video(images, voice_path, music_path, words, seg_times, story, cast, cfg, work, out_path):
    urdu = cfg.get("language", "urdu").lower() == "urdu"
    rc = cfg.get("render", {})
    fps = rc.get("fps", 30)
    tail = 2.8 if story.get("part", 1) < story.get("parts", 1) else 1.3
    total = duration(voice_path) + tail
    effects = [sc.get("effect", "none") for sc in story["scenes"]]
    ambiences = [sc.get("ambience", "none") for sc in story["scenes"]]
    stickers = [sc.get("sticker", "none") for sc in story["scenes"]] if rc.get("stickers", True) else []
    plan = scene_plan(seg_times, len(images), total)

    raw = os.path.join(work, "frames.mp4")
    render_frames(images, plan, effects, fps, rc.get("crossfade_frames", 8), raw,
                  use_depth=rc.get("parallax", True), stickers=stickers, life=rc.get("life", True))
    sfx = make_sfx(plan, effects, total, os.path.join(work, "sfx.wav"), ambiences, stickers)

    palette_pool = cfg["caption_colors"][1:]
    random.shuffle(palette_pool)
    palette = {"narrator": cfg["caption_colors"][0]}
    for i, spk in enumerate(s for s in cast if s != "narrator"):
        palette[spk] = palette_pool[i % len(palette_pool)]
    names = {c["id"]: c["name"] for c in story["characters"]}
    subs = os.path.join(work, "captions.ass")
    roman = None
    if urdu and rc.get("caption_style", "roman") == "roman":
        try:
            from .roman import build_map
            roman = build_map([w["text"] for w in words] + list(names.values()), cfg)
            print(f"  Roman Urdu subtitles ({len(roman)} words spelled by AI)")
        except Exception as e:  # noqa: BLE001
            print(f"  Roman Urdu failed ({str(e)[:100]}), Urdu captions instead")
    make_captions(words, story, total, subs, palette, names, urdu, rc.get("captions", True), roman)

    look = random.choice(cfg["looks"])
    vol, svol = cfg.get("music_volume", 0.13), cfg.get("sfx_volume", 0.35)
    fc = (f"[0:v]scale={OW}:{OH}:flags=lanczos,unsharp=5:5:0.6,{look},vignette=PI/5,"
          f"noise=alls=2:allf=t,ass={subs}:fontsdir={FONTS},format=yuv420p[v];"
          f"[1:a]aresample=44100,apad,atrim=0:{total:.2f},asplit=2[vo1][vo2];"
          f"[2:a]aresample=44100,volume={vol},atrim=0:{total:.2f}[mu];"
          f"[mu][vo1]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=400[duck];"
          f"[3:a]aresample=44100,volume={svol},atrim=0:{total:.2f}[fx];"
          f"[vo2][duck][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[a]")
    run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-i", voice_path, "-i", music_path, "-i", sfx,
         "-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-t", f"{total:.2f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "23", "-maxrate", "6M", "-bufsize", "12M",
         "-pix_fmt", "yuv420p", "-r", str(fps),
         "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", out_path])
    print(f"  video ready ({total:.1f}s, {len(plan)} pictures)")
    return out_path
