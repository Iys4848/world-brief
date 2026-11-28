"""Step 7: upload slides to public storage and publish through Meta's Instagram API.

Uses the Instagram API with Facebook Login (graph.facebook.com) and a system-user
token. Required secrets: IG_ACCESS_TOKEN, IG_USER_ID, R2_ACCOUNT_ID,
R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET, R2_PUBLIC_BASE_URL.
"""
from __future__ import annotations

import logging
import os
import time
from pathlib import Path

import boto3
import requests

log = logging.getLogger(__name__)
GRAPH = f"https://graph.facebook.com/{os.environ.get('GRAPH_VERSION', 'v23.0')}"


class PublishError(RuntimeError):
    pass


def _env(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        raise PublishError(f"Missing setting {name}. Add it under the repository's Actions secrets.")
    return v


# ---------- storage ----------

def upload(paths: list[Path], prefix: str) -> list[str]:
    s3 = boto3.client(
        "s3",
        endpoint_url=f"https://{_env('R2_ACCOUNT_ID')}.r2.cloudflarestorage.com",
        aws_access_key_id=_env("R2_ACCESS_KEY_ID"),
        aws_secret_access_key=_env("R2_SECRET_ACCESS_KEY"),
        region_name="auto",
    )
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
    params["access_token"] = _env("IG_ACCESS_TOKEN")
    for attempt in range(3):
        r = requests.request(method, f"{GRAPH}/{path}", data=params if method == "POST" else None,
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
    pages = _call("GET", "me/accounts", fields="name,instagram_business_account{id,username}").get("data", [])
    linked = [p["instagram_business_account"] for p in pages if p.get("instagram_business_account")]
    if len(linked) != 1:
        raise PublishError(f"Found {len(linked)} Instagram accounts linked to this token's Pages; "
                           "set the IG_USER_ID secret to choose one.")
    os.environ["IG_USER_ID"] = linked[0]["id"]
    return linked[0]["id"]


def check_account() -> dict:
    """Fails fast with a clear message if the token is expired or lacks access."""
    ig = ig_user_id()
    info = _call("GET", ig, fields="username,name")
    limit = _call("GET", f"{ig}/content_publishing_limit", fields="quota_usage,config")
    data = (limit.get("data") or [{}])[0]
    total = (data.get("config") or {}).get("quota_total", 50)
    if data.get("quota_usage", 0) >= total:
        raise PublishError(f"Instagram publishing quota used up ({data.get('quota_usage')}/{total}).")
    return {"username": info.get("username"), "quota_usage": data.get("quota_usage"), "quota_total": total}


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
