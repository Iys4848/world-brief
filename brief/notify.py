"""Push alerts to the phone through ntfy. Never raises: alerts must not break runs."""
from __future__ import annotations

import logging
import os

import requests

log = logging.getLogger(__name__)


def send(title: str, message: str, priority: str = "default", url: str | None = None,
         tags: str = "") -> None:
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        log.info("ntfy not configured; alert: %s | %s", title, message)
        return
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    headers = {"Title": title.encode("utf-8"), "Priority": priority, "Tags": tags}
    if url:
        headers["Click"] = url
    try:
        requests.post(f"{server}/{topic}", data=message.encode("utf-8"), headers=headers, timeout=15)
    except requests.RequestException as exc:
        log.warning("ntfy failed: %s", exc)
