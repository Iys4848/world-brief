"""Publish through Meta's official Instagram API.

Works with both Meta login types, chosen from the token:
- Instagram Login (token starts with "IG"): graph.instagram.com. The token lasts
  60 days; renew_token_if_due() renews it weekly and hands the new token to the
  workflow, which saves it back into the IG_ACCESS_TOKEN secret.
- Facebook Login (system-user token): graph.facebook.com, never expires.
Secrets: IG_ACCESS_TOKEN, optional IG_USER_ID.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import time

import requests

log = logging.getLogger(__name__)
VERSION = os.environ.get("GRAPH_VERSION", "v25.0")
RENEW_AFTER_DAYS = 7


class PublishError(RuntimeError):
    pass


def _env(name: str) -> str:
    v = os.environ.get(name, "").strip()
    if not v:
        raise PublishError(f"Missing setting {name}. Add it under the repository's Actions secrets.")
    return v


def _token() -> str:
    return _env("IG_ACCESS_TOKEN")


def is_ig_login(token: str | None = None) -> bool:
    return (token or _token()).startswith("IG")


def _graph() -> str:
    host = "graph.instagram.com" if is_ig_login() else "graph.facebook.com"
    return f"https://{host}/{VERSION}"


def renew_token_if_due(last_renewed: str | None) -> tuple[str | None, str | None]:
    """Renew an Instagram Login token if it's 7+ days since the last renewal.

    Returns (renewed_at_iso or None, warning or None). The new token is written to
    the file named by NEW_TOKEN_FILE for the workflow to store as the secret.
    """
    if not is_ig_login():
        return None, None
    now = dt.datetime.now(dt.timezone.utc)
    if last_renewed and now - dt.datetime.fromisoformat(last_renewed) < dt.timedelta(days=RENEW_AFTER_DAYS):
        return None, None
    r = requests.get("https://graph.instagram.com/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": _token()}, timeout=30)
    data = r.json() if r.content else {}
    if not r.ok or "access_token" not in data:
        return None, f"Instagram token renewal failed: {data.get('error', {}).get('message', r.text)[:200]}"
    new = data["access_token"]
    print(f"::add-mask::{new}", flush=True)  # hide it in GitHub logs
    out = os.environ.get("NEW_TOKEN_FILE", "").strip()
    if not out:
        return None, "Token renewed but NEW_TOKEN_FILE isn't set, so it couldn't be saved."
    with open(out, "w", encoding="utf-8") as f:
        f.write(new)
    os.environ["IG_ACCESS_TOKEN"] = new
    days = int(data.get("expires_in", 0)) // 86400
    log.info("Instagram token renewed; valid for %d more days", days)
    return now.isoformat(), None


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
    """IG_USER_ID if set, otherwise discovered from the token."""
    v = os.environ.get("IG_USER_ID", "").strip()
    if v:
        return v
    if is_ig_login():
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
    ig = ig_user_id()
    info = _call("GET", "me" if is_ig_login() else ig, fields="username")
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
    ig = ig_user_id()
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
