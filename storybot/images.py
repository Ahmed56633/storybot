"""Story pictures with automatic backup, and character reference pictures for a consistent look.

Order (first one that works is used, per picture):
  1. Cloudflare Workers AI - FLUX.2 [klein] 4B  (official, free 10,000 neurons/day, native 9:16,
                                                  uses earlier pictures as reference = same faces)
  2. Google Gemini image (Nano Banana)          (official, works if your Gemini account has image quota)
  3. Hugging Face - FLUX.1 schnell              (official, small free monthly credit)       - HF_TOKEN
  4. Cloudflare Workers AI - FLUX.1 schnell     (official, square picture cropped to 9:16)
  5. Pollinations (free, no key, one picture every ~46 s, small logo is cropped away)
When a free daily quota is used up, that provider is skipped for the rest of the run.
"""
import base64
import random
import urllib.parse
import io
import re
import os
import time

import requests
from PIL import Image, ImageFilter

W, H = 640, 1136  # 9:16, multiples of 16; set from config, upscaled later

from .story import picture_prompt


def _cf_url(model):
    return (f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CF_ACCOUNT_ID']}"
            f"/ai/run/{model}")


def _cf_headers():
    return {"Authorization": f"Bearer {os.environ['CF_API_TOKEN']}"}


def _png512(path):
    im = Image.open(path).convert("RGB")
    im.thumbnail((504, 504))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


OUT = set()  # providers whose free daily quota is finished in this run


def _cf_check(r):
    if r.status_code == 200:
        return
    if r.status_code == 429 and "daily free allocation" in r.text:
        OUT.add("cloudflare")
    raise RuntimeError(f"{r.status_code} {r.text[:200]}")


def cf_klein(prompt, refs, cfg):
    if not os.environ.get("CF_API_TOKEN"):
        raise RuntimeError("no CF_API_TOKEN")
    if "cloudflare" in OUT:
        raise RuntimeError("free daily quota used up")
    files = {"prompt": (None, prompt[:2000]), "width": (None, str(W)), "height": (None, str(H))}
    for i, path in enumerate(refs[:4]):
        files[f"input_image_{i}"] = (f"ref{i}.png", _png512(path), "image/png")
    r = requests.post(_cf_url("@cf/black-forest-labs/flux-2-klein-4b"), headers=_cf_headers(),
                      files=files, timeout=180)
    _cf_check(r)
    return base64.b64decode(r.json()["result"]["image"])


def gemini_image(prompt, refs, cfg):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no GEMINI_API_KEY")
    if "gemini" in OUT:
        raise RuntimeError("no free Gemini image quota")
    parts = [{"inline_data": {"mime_type": "image/png", "data": base64.b64encode(_png512(p)).decode()}}
             for p in refs[:3]]
    parts.append({"text": prompt})
    last = None
    for model in cfg["images"]["gemini_image_models"]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        r = requests.post(url, headers={"x-goog-api-key": key}, timeout=180, json={
            "contents": [{"parts": parts}],
            "generationConfig": {"responseModalities": ["IMAGE"], "imageConfig": {"aspectRatio": "9:16"}},
        })
        if r.status_code == 200:
            for p in r.json()["candidates"][0]["content"]["parts"]:
                data = p.get("inlineData") or p.get("inline_data")
                if data:
                    return base64.b64decode(data["data"])
        last = f"{model}: {r.status_code} {r.text[:150]}"
        if r.status_code in (403, 429) and "free tier" in r.text.lower():
            OUT.add("gemini")
            break
    raise RuntimeError(last)


def hf_flux(prompt, refs, cfg):
    token = os.environ.get("HF_TOKEN")
    if not token:
        raise RuntimeError("no HF_TOKEN")
    r = requests.post(
        "https://router.huggingface.co/hf-inference/models/black-forest-labs/FLUX.1-schnell",
        headers={"Authorization": f"Bearer {token}"}, timeout=180,
        json={"inputs": prompt[:1500], "parameters": {"width": W, "height": H}})
    if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image"):
        raise RuntimeError(f"{r.status_code} {r.text[:150]}")
    return r.content


def cf_schnell(prompt, refs, cfg):
    if not os.environ.get("CF_API_TOKEN"):
        raise RuntimeError("no CF_API_TOKEN")
    if "cloudflare" in OUT:
        raise RuntimeError("free daily quota used up")
    r = requests.post(_cf_url("@cf/black-forest-labs/flux-1-schnell"), headers=_cf_headers(),
                      json={"prompt": prompt[:2000], "steps": 8}, timeout=180)
    _cf_check(r)
    im = Image.open(io.BytesIO(base64.b64decode(r.json()["result"]["image"]))).convert("RGB")
    # square -> 9:16 centre crop
    w, h = im.size
    cw = int(h * 9 / 16)
    im = im.crop(((w - cw) // 2, 0, (w - cw) // 2 + cw, h)).resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


_POLL = {"last": 0.0}


def pollinations(prompt, refs, cfg):
    """Free public endpoint: no key, one request at a time, at least 45 s apart, logo in a corner."""
    pw, ph = 576, 1024  # 9:16 inside the free 768x768 pixel budget
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(prompt[:900], safe="")
           + f"?width={pw}&height={ph}&seed={random.randint(1, 2_000_000_000)}")
    for attempt in range(3):
        wait = _POLL["last"] + 47 - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            r = requests.get(url, timeout=300)
        finally:
            _POLL["last"] = time.time()
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
            break
        if r.status_code in (402, 429, 502, 503, 504):
            time.sleep(min(int(r.headers.get("Retry-After", "50") or 50), 120))
            continue
        raise RuntimeError(f"{r.status_code} {r.text[:150]}")
    else:
        raise RuntimeError(f"{r.status_code} {r.text[:150]}")
    im = Image.open(io.BytesIO(r.content)).convert("RGB")
    w, h = im.size  # cut the edges so the small corner logo is gone, keep 9:16
    im = im.crop((int(w * 0.04), int(h * 0.04), int(w * 0.96), int(h * 0.96))).resize((W, H), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=95)
    return buf.getvalue()


USED = {"cloudflare_images": 0}

PROVIDERS = [("Cloudflare FLUX.2 klein", cf_klein), ("Gemini image", gemini_image),
             ("Hugging Face FLUX", hf_flux), ("Cloudflare FLUX.1 schnell", cf_schnell),
             ("Pollinations", pollinations)]


def _is_valid(data):
    im = Image.open(io.BytesIO(data))
    im.load()
    if min(im.size) < 400:
        raise ValueError("picture too small")
    small = im.convert("L").resize((32, 32))
    lo, hi = small.getextrema()
    if hi - lo < 25:  # blank / black safety-filter picture
        raise ValueError("blank picture")
    return im.convert("RGB")


def make_images(story, cfg, out_dir, start_refs=None):
    """Returns (scene picture paths, {character_id: reference picture path})."""
    global W, H
    W, H = cfg["images"]["width"], cfg["images"]["height"]
    os.makedirs(out_dir, exist_ok=True)
    looks = {c["id"]: c for c in story["characters"]}
    for c in story["characters"]:          # never let a look describe bare skin
        c["look"] = re.sub(r"\b(shirtless|bare[- ]chested|topless|no shirt|naked|bikini)\b", "fully clothed",
                           c.get("look", ""), flags=re.I)
    refs = dict(start_refs or {})
    paths = []
    for i, scene in enumerate(story["scenes"]):
        cids = [c for c in scene.get("characters", []) if c in looks]
        ref_ids = [c for c in cids if c in refs][:4]
        prompt = picture_prompt(story, scene)
        if ref_ids:
            who = "; ".join(f"reference image {k} shows {looks[c]['name']}" for k, c in enumerate(ref_ids))
            prompt = (f"Use the reference images only to keep the same faces, hair and clothes ({who}). "
                      f"New scene: {prompt}")[:1990]
        path = os.path.join(out_dir, f"scene_{i:02d}.jpg")
        errors = []
        for attempt in range(2):
            for name, fn in PROVIDERS:
                try:
                    im = _is_valid(fn(prompt, [refs[c] for c in ref_ids], cfg))
                    im.save(path, quality=95)
                    if name.startswith("Cloudflare"):
                        USED["cloudflare_images"] += 1
                    print(f"  picture {i + 1}/{len(story['scenes'])}: {name}")
                    break
                except Exception as e:  # noqa: BLE001
                    errors.append(f"{name}: {str(e)[:120]}")
            else:
                time.sleep(20)
                continue
            break
        else:
            raise RuntimeError(f"All picture providers failed for scene {i + 1}:\n" + "\n".join(errors[-8:]))
        paths.append(path)
        # first good solo picture of a character becomes their reference
        for c in cids if len(cids) == 1 else []:
            if c not in refs:
                ref = os.path.join(out_dir, f"ref_{c}.jpg")
                im = Image.open(path)
                w, h = im.size
                im.crop((0, int(h * 0.05), w, int(h * 0.05) + w)).filter(ImageFilter.SHARPEN).save(ref, quality=92)
                refs[c] = ref
    return paths, refs
