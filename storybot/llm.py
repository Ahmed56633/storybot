"""Text AI with automatic backup.

Order (first one that works is used):
  1. Google Gemini            (official, free tier)          - GEMINI_API_KEY
  3. Groq (Llama / GPT-OSS)   (official, free tier, optional)- GROQ_API_KEY
  4. Cloudflare Workers AI    (official, same free account as the pictures) - CF_ACCOUNT_ID + CF_API_TOKEN
"""
import json
import os
import re
import time

import requests


def _gemini(prompt, cfg):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("no GEMINI_API_KEY")
    last = None
    for model in cfg["llm"]["gemini_models"]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        r = requests.post(url, headers={"x-goog-api-key": key}, timeout=180, json={
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 1.0, "responseMimeType": "application/json"},
        })
        if r.status_code == 200:
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        last = f"{model}: {r.status_code} {r.text[:400]}"
    raise RuntimeError(last)


def _openai_style(url, key, model, prompt, json_mode=True, max_tokens=None, extra_headers=None, extra_body=None):
    body = {
        "model": model,
        "temperature": 1.0,
        "messages": [
            {"role": "system", "content": "You are a professional short-story writer. Reply with JSON only."},
            {"role": "user", "content": prompt},
        ],
    }
    if json_mode:
        body["response_format"] = {"type": "json_object"}
    if max_tokens:
        body["max_tokens"] = max_tokens
    body.update(extra_body or {})
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    headers.update(extra_headers or {})
    r = requests.post(url, timeout=180, headers=headers, json=body)
    if r.status_code != 200:
        raise RuntimeError(f"{model}: {r.status_code} {r.text[:300]}")
    try:
        data = r.json()
    except ValueError:
        raise RuntimeError(f"{model}: not JSON reply: {r.text[:300]}")
    choice = (data.get("choices") or [{}])[0]
    content = (choice.get("message") or {}).get("content") or ""
    if "{" not in content:
        raise RuntimeError(f"{model}: no JSON in answer (finish={choice.get('finish_reason')}): {content[:200]!r}")
    return content


def _github(prompt, cfg):
    key = os.environ.get("GITHUB_TOKEN")
    if not key:
        raise RuntimeError("no GITHUB_TOKEN")
    gh_headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    errors = []
    for model in cfg["llm"]["github_models"]:
        # new endpoint first, then the older Azure-hosted GitHub Models endpoint
        for url, name, hdr in (
            ("https://models.github.ai/inference/chat/completions", model, gh_headers),
            ("https://models.inference.ai.azure.com/chat/completions", model.split("/")[-1], {}),
        ):
            try:
                return _openai_style(url, key, name, prompt, max_tokens=4000, extra_headers=hdr)
            except Exception as e:  # noqa: BLE001
                errors.append(str(e)[:150])
    raise RuntimeError(" | ".join(errors))


_GROQ_SKIP = ("whisper", "guard", "tts", "orpheus", "compound", "safeguard", "prompt-guard", "playai")
_GROQ_LIKE = ("gpt-oss", "kimi", "qwen", "llama-4", "deepseek", "mistral", "llama")
_GROQ_LIVE = {}


def _groq_models(cfg, key):
    """Configured models that still exist, then any other big chat model Groq offers now
    (Groq retires models often, so we never depend on one name)."""
    if "list" not in _GROQ_LIVE:
        try:
            r = requests.get("https://api.groq.com/openai/v1/models", timeout=30,
                             headers={"Authorization": f"Bearer {key}"})
            _GROQ_LIVE["list"] = [m["id"] for m in r.json().get("data", [])] if r.status_code == 200 else []
        except Exception:  # noqa: BLE001
            _GROQ_LIVE["list"] = []
    live = _GROQ_LIVE["list"]
    wanted = cfg["llm"]["groq_models"]
    if not live:
        return wanted
    out = [m for m in wanted if m in live]
    extra = [m for m in live if m not in out and any(k in m for k in _GROQ_LIKE)
             and not any(k in m for k in _GROQ_SKIP)]
    return out + sorted(extra, key=lambda m: [k in m for k in _GROQ_LIKE].index(True))


def _groq(prompt, cfg):
    key = os.environ.get("GROQ_API_KEY")
    if not key:
        raise RuntimeError("no GROQ_API_KEY")
    errors = []
    for model in _groq_models(cfg, key):
        extra = {"reasoning_effort": "low"} if "gpt-oss" in model else None
        for attempt in range(2):
            try:
                return _openai_style("https://api.groq.com/openai/v1/chat/completions", key, model, prompt,
                                     max_tokens=6000, extra_body=extra)
            except Exception as e:  # noqa: BLE001
                msg = str(e)
                m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", msg)
                if attempt == 0 and " 429 " in msg and m:
                    wait = int(m.group(1) or 0) * 60 + float(m.group(2))
                    if wait <= 75:
                        print(f"  Groq {model} busy, waiting {wait:.0f}s")
                        time.sleep(wait + 2)
                        continue
                errors.append(msg[:160])
                break
    raise RuntimeError(" | ".join(errors) or "no Groq model available")


def _cloudflare(prompt, cfg):
    acc, key = os.environ.get("CF_ACCOUNT_ID"), os.environ.get("CF_API_TOKEN")
    if not (acc and key):
        raise RuntimeError("no Cloudflare keys")
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/v1/chat/completions"
    last = None
    for model in cfg["llm"]["cloudflare_models"]:
        try:
            return _openai_style(url, key, model, prompt, json_mode=False, max_tokens=7000)
        except Exception as e:  # noqa: BLE001
            last = e
    raise RuntimeError(last)


PROVIDERS_BY_NAME = {"gemini": ("Gemini", _gemini), "github": ("GitHub Models", _github),
                     "groq": ("Groq", _groq), "cloudflare": ("Cloudflare", _cloudflare)}
DEFAULT_ORDER = ["groq", "cloudflare", "gemini"]
USED = {"cloudflare_calls": 0}


def _parse(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    try:
        return json.loads(text[start:end + 1])
    except ValueError as e:
        raise RuntimeError(f"bad JSON ({e}): {text[:150]!r} ... {text[-150:]!r}")


def ask_json(prompt, cfg, rounds=2):
    """Ask the text AI for JSON. Tries every provider, twice, before giving up."""
    errors = []
    order = cfg.get("llm", {}).get("order", DEFAULT_ORDER)
    providers = [PROVIDERS_BY_NAME[k] for k in order if k in PROVIDERS_BY_NAME]
    for rnd in range(rounds):
        for name, fn in providers:
            try:
                data = _parse(fn(prompt, cfg))
                print(f"  text AI: {name}")
                if name == "Cloudflare":
                    USED["cloudflare_calls"] += 1
                return data
            except Exception as e:  # noqa: BLE001
                errors.append(f"{name}: {str(e)[:400]}")
                print(f"  text AI {name} skipped: {str(e)[:160]}")
        time.sleep(30 * (rnd + 1))
    raise RuntimeError("All text AI providers failed:\n" + "\n".join(errors))
