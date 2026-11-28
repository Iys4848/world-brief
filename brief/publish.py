"""Step 7: upload slides to public storage and publish through Meta's Instagram API.

Supports both Meta login types, chosen automatically from the token:
- Instagram Login (token starts with "IG"): graph.instagram.com. The token lasts
  60 days, so it is renewed weekly and the newest copy is kept in a private R2
  bucket (R2_PRIVATE_BUCKET).
- Facebook Login (system-user token): graph.facebook.com, never expires.
Secrets: IG_ACCESS_TOKEN, optional IG_USER_ID, R2_ACCOUNT_ID, R2_ACCESS_KEY_ID,
R2_SECRET_ACCESS_KEY, R2_BUCKET, R2_PUBLIC_BASE_URL, R2_PRIVATE_BUCKET.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from pathlib import Path

import boto3
import requests

log = logging.getLogger(__name__)
VERSION = os.environ.get("GRAPH_VERSION", "v25.0")
TOKEN_KEY = "ig-token.json"
REFRESH_AFTER_DAYS = 7


class PublishError(RuntimeError):
    pass


def _env(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        raise PublishError(f"Missing setting {name}. Add it under the repository's Actions secrets.")
    return v


def _s3():
    return boto3.client(
        "s3",
        endpoint_url=f"https://{_env('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com",
        aws_access_key_id=_env("R2_ACCESS_KEY_ID"),
        aws_secret_access_key=_env("R2_SECRET_ACCESS_KEY"),
        region_name="auto",
    )


# ---------- token ----------

_token_cache: str | None = None


def _is_ig_login(token: str) -> bool:
    return token.startswith("IG")


def _graph() -> str:
    host = "graph.instagram.com" if _is_ig_login(_token()) else "graph.facebook.com"
    return f"https://{host}/{VERSION}"


def _token() -> str:
    """Newest token: the renewed copy in private storage if there is one, else the secret."""
    global _token_cache
    if _token_cache:
        return _token_cache
    secret = _env("IG_ACCESS_TOKEN")
    token = secret
    if _is_ig_login(secret) and os.environ.get("R2_PRIVATE_BUCKET"):
        try:
            obj = _s3().get_object(Bucket=os.environ["R2_PRIVATE_BUCKET"], Key=TOKEN_KEY)
            saved = json.loads(obj["Body"].read())
            # A new secret (e.g. after you reconnect) wins over an older saved copy.
            if saved.get("source_secret_tail") == secret[-8:]:
                token = saved["token"]
        except Exception as exc:  # first run, or no saved copy yet
            log.info("No saved Instagram token copy (%s); using the secret.", exc.__class__.__name__)
    _token_cache = token
    return token


def renew_token_if_due() -> str | None:
    """Renew an Instagram Login token weekly. Returns a warning message or None."""
    global _token_cache
    token = _token()
    if not _is_ig_login(token):
        return None
    bucket = os.environ.get("R2_PRIVATE_BUCKET", "").strip()
    if not bucket:
        return "R2_PRIVATE_BUCKET is not set, so the Instagram token can't be renewed; it will expire."
    s3 = _s3()
    saved = {}
    try:
        saved = json.loads(s3.get_object(Bucket=bucket, Key=TOKEN_KEY)["Body"].read())
    except Exception:
        pass
    secret_tail = _env("IG_ACCESS_TOKEN")[-8:]
    last = saved.get("renewed_at") if saved.get("source_secret_tail") == secret_tail else None
    now = dt.datetime.now(dt.timezone.utc)
    if last and now - dt.datetime.fromisoformat(last) < dt.timedelta(days=REFRESH_AFTER_DAYS):
        return None
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": token}, timeout=30)
    data = r.json() if r.content else {}
    if not r.ok or "access_token" not in data:
        return f"Instagram token renewal failed: {data.get('error', {}).get('message', r.text)[:200]}"
    _token_cache = data["access_token"]
    expires = now + dt.timedelta(seconds=int(data.get("expires_in", 0)))
    s3.put_object(Bucket=bucket, Key=TOKEN_KEY, ContentType="application/json",
                  Body=json.dumps({"token": _token_cache, "renewed_at": now.isoformat(),
                                   "expires_at": expires.isoformat(),
                                   "source_secret_tail": secret_tail}).encode())
    log.info("Instagram token renewed; valid until %s", expires.date())
    return None


# ---------- storage ----------

def upload(paths: list[Path], prefix: str) -> list[str]:
    s3 = _s3()
    bucket, base = _env("R2_BUCKET"), _env("R2_PUBLIC_BASE_URL").rstrip("/")
    urls = []
    for p in paths:
        key = f"{prefix}/{p.name}"
        s3.upload_file(str(p), bucket, key, ExtraArgs={"ContentType": "image/jpeg"})
        url = f"{base}/{key}"
        r = requests.get(url, timeout=20)
        if r.status_code != 200 or not r.headers.get("content-type", "").startswith("image/jpeg"):
            raise PublishError(f"Uploaded image is not publicly readable: {url} ({r.status_code})")
        urls.append(url)
    return urls


# ---------- graph api ----------

def _call(method: str, path: str, **params) -> dict:
    params["access_token"] = _token()
    for attempt in range(3):
        r = requests.request(method, f"{_graph()}/{path}", data=params if method == "POST" else None,
                             params=params if method == "GET" else None, timeout=60)
        data = r.json() if r.content else {}
        if r.ok:
            return data
        err = data.get("error", {})
        transient = err.get("is_transient") or r.status_code >= 500 or err.get("code") in (1, 2, 4, 17, 32)
        if transient and attempt < 2:
            time.sleep(10 * (attempt + 1))
            continue
        raise PublishError(f"Instagram API error on {path}: {err.get('message', r.text)[:300]} "
                           f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
    raise PublishError("unreachable")


def ig_user_id() -> str:
    """IG_USER_ID if set, otherwise the Instagram account linked to the token's Page."""
    v = os.environ.get("IG_USER_ID", "").strip()
    if v:
        return v
    if _is_ig_login(_token()):
        me = _call("GET", "me", fields="user_id,username")
        os.environ["IG_USER_ID"] = str(me["user_id"])
        return os.environ["IG_USER_ID"]
    pages = _call("GET", "me/accounts", fields="name,instagram_business_account{id,username}").get("data", [])
    linked = [p["instagram_business_account"] for p in pages if p.get("instagram_business_account")]
    if len(linked) != 1:
        raise PublishError(f"Found {len(linked)} Instagram accounts linked to this token's Pages; "
                           "set the IG_USER_ID secret to choose one.")
    os.environ["IG_USER_ID"] = linked[0]["id"]
    return linked[0]["id"]


def check_account() -> dict:
    """Fails fast with a clear message if the token is expired or lacks access."""
    warning = renew_token_if_due()
    if warning:
        log.warning(warning)
    ig = ig_user_id()
    info = _call("GET", "me" if _is_ig_login(_token()) else ig, fields="username")
    limit = _call("GET", f"{ig}/content_publishing_limit", fields="quota_usage,config")
    data = (limit.get("data") or [{}])[0]
    total = (data.get("config") or {}).get("quota_total", 50)
    if data.get("quota_usage", 0) >= total:
        raise PublishError(f"Instagram publishing quota used up ({data.get('quota_usage')}/{total}).")
    return {"username": info.get("username"), "quota_usage": data.get("quota_usage"),
            "quota_total": total, "warning": warning}


def _wait_ready(container_id: str, timeout_s: int = 300) -> None:
    start = time.time()
    while time.time() - start < timeout_s:
        st = _call("GET", container_id, fields="status_code,status").get("status_code")
        if st == "FINISHED":
            return
        if st in ("ERROR", "EXPIRED"):
            raise PublishError(f"Instagram could not process media {container_id}: {st}")
        time.sleep(5)
    raise PublishError(f"Timed out waiting for Instagram to process {container_id}")


def publish_carousel(image_urls: list[str], caption: str) -> dict:
    ig = _env("IG_USER_ID")
    children = []
    for url in image_urls:
        try:
            cid = _call("POST", f"{ig}/media", image_url=url, is_carousel_item="true")["id"]
        except PublishError:
            time.sleep(15)  # one retry per image
            cid = _call("POST", f"{ig}/media", image_url=url, is_carousel_item="true")["id"]
        children.append(cid)
    for cid in children:
        _wait_ready(cid)
    carousel = _call("POST", f"{ig}/media", media_type="CAROUSEL",
                     children=",".join(children), caption=caption)["id"]
    _wait_ready(carousel)
    media_id = _call("POST", f"{ig}/media_publish", creation_id=carousel)["id"]
    info = _call("GET", media_id, fields="permalink,timestamp,media_type")
    if info.get("media_type") != "CAROUSEL_ALBUM" or not info.get("permalink"):
        raise PublishError(f"Published media {media_id} could not be confirmed: {info}")
    return {"media_id": media_id, "permalink": info["permalink"], "timestamp": info.get("timestamp")}


def comment(media_id: str, text: str) -> None:
    _call("POST", f"{media_id}/comments", message=text[:2200])
