"""TikTok login token, kept in the repo ENCRYPTED with the TikTok client secret (a GitHub Secret).

TikTok gives a new refresh token from time to time; keeping it here (encrypted) lets the bot save the
new one by itself, with nothing to update by hand. Without the client secret the file is useless.
"""
import base64
import hashlib
import os

import requests
from cryptography.fernet import Fernet

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILE = os.path.join(ROOT, "tiktok_token.enc")
TT = "https://open.tiktokapis.com/v2"
REDIRECT = "https://ahmed56633.github.io/storybot/"


def _box():
    secret = os.environ["TIKTOK_CLIENT_SECRET"].strip()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(("storybot:" + secret).encode()).digest()))


def connected():
    return bool(os.environ.get("TIKTOK_CLIENT_KEY") and os.environ.get("TIKTOK_CLIENT_SECRET")
                and (os.environ.get("TIKTOK_REFRESH_TOKEN") or os.path.exists(FILE)))


def save(refresh_token):
    with open(FILE, "wb") as f:
        f.write(_box().encrypt(refresh_token.encode()))


def load():
    if os.path.exists(FILE):
        with open(FILE, "rb") as f:
            return _box().decrypt(f.read()).decode()
    return os.environ["TIKTOK_REFRESH_TOKEN"]


def _token(data):
    r = requests.post(f"{TT}/oauth/token/", data={
        "client_key": os.environ["TIKTOK_CLIENT_KEY"].strip(),
        "client_secret": os.environ["TIKTOK_CLIENT_SECRET"].strip(), **data},
        headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=60)
    out = r.json()
    if "access_token" not in out:
        raise RuntimeError(f"TikTok token error: {out.get('error')} {out.get('error_description')}")
    return out


def exchange(code):
    """One time: the code from the TikTok login page -> long-lived refresh token (saved encrypted)."""
    out = _token({"grant_type": "authorization_code", "code": code.strip(), "redirect_uri": REDIRECT})
    save(out["refresh_token"])
    return out


def access_token():
    rt = load()
    out = _token({"grant_type": "refresh_token", "refresh_token": rt})
    if out.get("refresh_token") and out["refresh_token"] != rt:
        save(out["refresh_token"])  # committed by the workflow, so the next run uses the new one
    return out["access_token"]
