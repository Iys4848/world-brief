"""Step 6: hard checks in code. The model's output is never trusted on its own."""
from __future__ import annotations

import logging
from difflib import SequenceMatcher
from urllib.parse import urlparse

import requests

from . import config
from .models import Edition, Story

log = logging.getLogger(__name__)
UA = "Mozilla/5.0 (compatible; WorldBriefBot/1.0; link check)"


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _norm(url: str) -> str:
    p = urlparse(url)
    return f"{p.netloc.lower().removeprefix('www.')}{p.path.rstrip('/')}"


def story_problems(s: Story, seen_urls: set[str]) -> list[str]:
    probs = []
    seen_norm = {_norm(u) for u in seen_urls}
    if len(s.headline) > 60:
        probs.append(f"headline is {len(s.headline)} chars (max 60)")
    words = len(s.body.split())
    if not 20 <= words <= 55:
        probs.append(f"body is {words} words (need 25-50)")
    if s.region not in config.REGIONS:
        probs.append(f"region '{s.region}' not allowed")
    if s.topic not in config.TOPICS:
        probs.append(f"topic '{s.topic}' not allowed")
    if not s.sources:
        probs.append("no sources")
    outlets = set()
    for src in s.sources:
        d = _domain(src.url)
        if not urlparse(src.url).scheme.startswith("http"):
            probs.append(f"bad URL {src.url}")
            continue
        if config.tier_of(d) is None:
            probs.append(f"source {d} is not on the vetted list")
        if _norm(src.url) not in seen_norm:
            probs.append(f"source URL was never opened during research: {src.url}")
        outlets.add(config.outlet_of(d) or d)
    if s.status == "confirmed" and len(outlets) < 2:
        if not any(config.tier_of(_domain(x.url)) == "primary" for x in s.sources):
            probs.append("confirmed story needs two independent outlets")
    if s.status == "developing":
        if not any(o.split()[0].lower() in s.body.lower() for o in outlets):
            probs.append("developing story must name its outlet in the body")
    return probs


def edition_problems(ed: Edition, seen_urls: set[str], recent_headlines: list[str]) -> tuple[list[str], list[int]]:
    """Return (edition-level problems, indexes of stories that must be dropped)."""
    drop, probs = [], []
    for i, s in enumerate(ed.stories):
        sp = story_problems(s, seen_urls)
        if any(SequenceMatcher(None, s.headline.lower(), h.lower()).ratio() > 0.8
               for h in recent_headlines) and not s.is_update:
            sp.append("repeats a story from a recent edition")
        if sp:
            drop.append(i)
            probs.append(f"Story {i + 1} '{s.headline}': " + "; ".join(sp))
    kept = [s for i, s in enumerate(ed.stories) if i not in drop]
    if len(kept) < config.MIN_STORIES:
        probs.append(f"only {len(kept)} stories pass (need {config.MIN_STORIES})")
    if len(kept) > config.MAX_STORIES:
        probs.append(f"{len(kept)} stories (max {config.MAX_STORIES})")
    if sum(s.status == "developing" for s in kept) > config.MAX_DEVELOPING:
        probs.append("more than one developing story")
    if len({s.region for s in kept}) < config.MIN_REGIONS:
        probs.append(f"covers fewer than {config.MIN_REGIONS} regions")
    if kept and all(s.topic in config.CONFLICT_TOPICS for s in kept):
        probs.append("needs at least one non-conflict story")
    return probs, drop


def dead_links(ed: Edition) -> list[str]:
    """Links that clearly no longer exist (404/410). Bot-blocking (403) is tolerated."""
    bad = []
    for s in ed.stories:
        for src in s.sources:
            try:
                r = requests.get(src.url, headers={"User-Agent": UA}, timeout=15,
                                 allow_redirects=True, stream=True)
                if r.status_code in (404, 410):
                    bad.append(src.url)
                r.close()
            except requests.RequestException as exc:
                log.warning("link check error %s: %s", src.url, exc)
    return bad


def build_caption(ed: Edition, slot_label: str, date_label: str) -> str:
    for max_sources in (3, 2, 1):
        caption = _caption(ed, slot_label, date_label, max_sources)
        if len(caption) <= 2200:  # Instagram's limit
            return caption
    raise ValueError(f"caption is {len(caption)} characters (max 2,200)")


def _caption(ed: Edition, slot_label: str, date_label: str, max_sources: int) -> str:
    regions = sorted({s.region for s in ed.stories if s.region != "Global"})
    parts = [f"{slot_label} · {date_label}",
             f"{len(ed.stories)} stories from {', '.join(regions) or 'around the world'}. Swipe →", ""]
    for c in ed.corrections:
        parts += [f"CORRECTION to \"{c.previous_headline}\": {c.note}", ""]
    for i, s in enumerate(ed.stories, 1):
        prefix = "DEVELOPING: " if s.status == "developing" else ""
        parts.append(f"{i}) {prefix}{s.headline}")
        parts.append(s.caption_detail)
        for src in s.sources[:max_sources]:
            parts.append(f"{src.outlet}: {src.url.replace('https://', '').replace('www.', '')}")
        parts.append("")
    parts.append("How we work: AI-assisted summaries, checked against at least two independent "
                 "outlets. \"Developing\" means one reputable source so far. Spotted an error? "
                 "Comment and we'll correct it in the next edition.")
    tags = []
    for t in ed.hashtags[:8]:
        t = "".join(ch for ch in t.lower() if ch.isalnum() or ch == "_")
        if t and t not in tags:
            tags.append(t)
    if tags:
        parts += ["", " ".join("#" + t for t in tags)]
    return "\n".join(parts)
