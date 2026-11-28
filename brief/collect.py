"""Step 1: pull recent headlines from vetted public feeds."""
from __future__ import annotations

import datetime as dt
import logging
from calendar import timegm
from difflib import SequenceMatcher

import feedparser
import requests

from . import config
from .models import Headline

log = logging.getLogger(__name__)
UA = "WorldBriefBot/1.0 (+news summaries with links to sources)"


def _clean(text: str) -> str:
    import html
    import re

    text = re.sub(r"<[^>]+>", " ", text or "")
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def fetch_feed(url: str) -> list[dict]:
    resp = requests.get(url, headers={"User-Agent": UA}, timeout=20)
    resp.raise_for_status()
    return feedparser.parse(resp.content).entries


def collect(now: dt.datetime | None = None) -> tuple[list[Headline], dict[str, str]]:
    """Return recent headlines and a per-feed status map."""
    now = now or dt.datetime.now(dt.timezone.utc)
    cutoff = now - dt.timedelta(hours=config.HEADLINE_WINDOW_HOURS)
    out: list[Headline] = []
    status: dict[str, str] = {}
    for outlet, urls in config.FEEDS.items():
        for url in urls:
            try:
                entries = fetch_feed(url)
                status[url] = f"ok ({len(entries)})"
            except Exception as exc:  # one dead feed must not stop the run
                status[url] = f"failed: {exc.__class__.__name__}"
                log.warning("feed failed %s: %s", url, exc)
                continue
            for e in entries:
                t = e.get("published_parsed") or e.get("updated_parsed")
                if not t:
                    continue
                published = dt.datetime.fromtimestamp(timegm(t), dt.timezone.utc)
                if published < cutoff or published > now + dt.timedelta(minutes=10):
                    continue
                title = _clean(e.get("title", ""))
                link = (e.get("link") or "").split("?at_medium")[0]
                if not title or not link:
                    continue
                out.append(Headline(
                    outlet=outlet, title=title,
                    summary=_clean(e.get("summary", ""))[:400],
                    url=link, published=published.isoformat(timespec="minutes"),
                ))
    working = sum(1 for s in status.values() if s.startswith("ok"))
    if working < config.MIN_WORKING_FEEDS:
        raise RuntimeError(f"Only {working} feeds responded (need {config.MIN_WORKING_FEEDS}).")
    return _dedupe(out), status


def _dedupe(items: list[Headline]) -> list[Headline]:
    seen: list[Headline] = []
    for h in sorted(items, key=lambda h: h.published, reverse=True):
        if any(h.url == s.url or (h.outlet == s.outlet and
               SequenceMatcher(None, h.title.lower(), s.title.lower()).ratio() > 0.85) for s in seen):
            continue
        seen.append(h)
    return seen
