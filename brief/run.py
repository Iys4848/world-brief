"""Orchestrates one edition. Usage:

    python -m brief.run --slot morning --mode dry-run|publish [--now] [--no-wait]

dry-run does everything except upload and publish, and writes the slides,
caption and report to out/. publish posts to Instagram.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path
from zoneinfo import ZoneInfo

from . import collect, config, notify, qa, render, research
from .models import Edition, RunRecord

log = logging.getLogger("brief")
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "history.json"
OUT = ROOT / "out"


def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"runs": [], "consecutive_failures": 0, "last_edition": None}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    state["runs"] = state["runs"][-120:]
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def slot_times(slot: str, now_utc: dt.datetime) -> tuple[dt.datetime, dt.datetime]:
    tz = ZoneInfo(config.TIMEZONE)
    local = now_utc.astimezone(tz)
    hh, mm = map(int, config.SLOTS[slot]["time"].split(":"))
    target = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if local - target > dt.timedelta(hours=12):
        target += dt.timedelta(days=1)
    deadline = target + dt.timedelta(minutes=config.SLOTS[slot]["grace_minutes"])
    return target, deadline


def run(slot: str, mode: str, wait: bool) -> int:
    now = dt.datetime.now(dt.timezone.utc)
    target, deadline = slot_times(slot, now)
    date_key = target.date().isoformat()
    slot_label = config.SLOTS[slot]["label"]
    date_label = target.strftime("%a %d %b %Y").replace(" 0", " ")
    state = load_state()

    if mode == "publish":
        if os.environ.get("BRIEF_PAUSED", "").lower() in ("1", "true", "yes"):
            log.info("Posting is paused (BRIEF_PAUSED). Nothing to do.")
            return 0
        if any(r["slot"] == slot and r["date"] == date_key and r["status"] == "published"
               for r in state["runs"]):
            log.info("%s %s already published; backup trigger exits.", slot, date_key)
            return 0
        if state["consecutive_failures"] >= config.FAILURE_PAUSE_THRESHOLD:
            notify.send("World Brief is paused", f"{state['consecutive_failures']} editions failed in a row. "
                        "Check the latest run in GitHub, then reset with the 'reset failures' run.",
                        priority="high", tags="warning")
            return 0
        if now > deadline.astimezone(dt.timezone.utc):
            record(state, RunRecord(slot=slot, date=date_key, status="skipped",
                                    reason="started after the posting window"), alert=True)
            return 0

    usage = research.Usage()
    out_dir = OUT / f"{date_key}-{slot}"
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        if mode == "publish":
            from . import publish
            acct = publish.check_account()
            log.info("Instagram account OK: @%s, quota %s/%s", acct["username"],
                     acct["quota_usage"], acct["quota_total"])
            if acct.get("warning"):
                notify.send("World Brief: Instagram token", acct["warning"], priority="high", tags="key")

        headlines, feed_status = collect.collect(now)
        (out_dir / "feeds.json").write_text(json.dumps(feed_status, indent=2), encoding="utf-8")
        log.info("Collected %d headlines from %d feeds", len(headlines),
                 sum(s.startswith("ok") for s in feed_status.values()))

        prev = state.get("last_edition")
        report, seen = research.research(headlines, slot_label, now.isoformat(timespec="minutes"),
                                         prev and prev.get("stories"), usage)
        (out_dir / "report.txt").write_text(report, encoding="utf-8")

        recent = [h for r in state["runs"][-4:] if r["status"] == "published" for h in r["headlines"]]
        edition, problems = None, ["not written yet"]
        feedback = None
        for attempt in range(2):
            edition = research.write_edition(report, slot_label, date_label, usage, feedback)
            problems, drop = qa.edition_problems(edition, seen, recent)
            problems += render.check_fits(edition, slot_label, date_label)
            if not problems:
                break
            feedback = "\n".join(problems)
            log.warning("QA attempt %d failed:\n%s", attempt + 1, feedback)
        if problems:  # last resort: drop failing stories and re-check
            problems, drop = qa.edition_problems(edition, seen, recent)
            edition.stories = [s for i, s in enumerate(edition.stories) if i not in drop]
            problems, _ = qa.edition_problems(edition, seen, recent)
            problems += render.check_fits(edition, slot_label, date_label)
        if problems:
            raise RuntimeError("Edition failed checks, nothing posted:\n" + "\n".join(problems))

        dead = qa.dead_links(edition)
        if dead:
            raise RuntimeError("Dead source links, nothing posted: " + ", ".join(dead))

        caption = qa.build_caption(edition, slot_label, date_label)
        slides = render.render(edition, slot_label, date_label, out_dir)
        (out_dir / "caption.txt").write_text(caption, encoding="utf-8")
        (out_dir / "edition.json").write_text(edition.model_dump_json(indent=2), encoding="utf-8")
        cost = usage.cost(config.MODEL)
        log.info("Edition ready: %d stories, %d slides, est. cost $%.2f", len(edition.stories), len(slides), cost)

        if mode == "dry-run":
            record(state, RunRecord(slot=slot, date=date_key, status="dry-run", cost_usd=cost,
                                    headlines=[s.headline for s in edition.stories]), alert=False)
            notify.send(f"Dry run ready: {slot_label}", f"{len(edition.stories)} stories, est. ${cost:.2f}. "
                        "Slides are in the run's artifacts.", tags="memo")
            return 0

        from . import publish
        if wait:
            delay = (target.astimezone(dt.timezone.utc) - dt.datetime.now(dt.timezone.utc)).total_seconds()
            if delay > 0:
                log.info("Waiting %.0f s for the %s slot", delay, config.SLOTS[slot]["time"])
                time.sleep(delay)
        urls = publish.upload(slides, f"{date_key}-{slot}")
        result = publish.publish_carousel(urls, caption)
        last = state.get("last_edition") or {}
        for c in edition.corrections:
            if last.get("media_id"):
                publish.comment(last["media_id"], f"Correction: {c.note}")
        state["last_edition"] = {"media_id": result["media_id"], "date": date_key, "slot": slot,
                                 "stories": [s.model_dump() for s in edition.stories]}
        record(state, RunRecord(slot=slot, date=date_key, status="published", cost_usd=cost,
                                media_id=result["media_id"], permalink=result["permalink"],
                                headlines=[s.headline for s in edition.stories]), alert=False)
        notify.send(f"Posted: {slot_label}", f"{len(edition.stories)} stories. Cost ${cost:.2f}.",
                    url=result["permalink"], tags="white_check_mark")
        return 0
    except Exception as exc:
        (out_dir / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        log.error("Run failed: %s", exc)
        record(state, RunRecord(slot=slot, date=date_key, status="failed" if mode == "publish" else "dry-run",
                                reason=str(exc)[:1500], cost_usd=usage.cost(config.MODEL)),
               alert=True, failed=mode == "publish")
        return 1


def record(state: dict, rec: RunRecord, alert: bool, failed: bool = False) -> None:
    if rec.status == "published":
        state["consecutive_failures"] = 0
    elif failed:
        state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
    state["runs"].append(rec.model_dump())
    save_state(state)
    if alert:
        notify.send(f"Not posted: {rec.slot} {rec.date}", (rec.reason or rec.status)[:900],
                    priority="high", tags="warning")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    p.add_argument("--slot", choices=list(config.SLOTS), required=False)
    p.add_argument("--mode", choices=["dry-run", "publish"], default="dry-run")
    p.add_argument("--no-wait", action="store_true", help="publish immediately instead of at the slot time")
    p.add_argument("--reset-failures", action="store_true")
    p.add_argument("--check", action="store_true", help="test the Meta, R2 and alert setup without posting")
    a = p.parse_args()
    if a.check:
        sys.exit(check_connections())
    if a.reset_failures:
        st = load_state()
        st["consecutive_failures"] = 0
        save_state(st)
        print("Failure counter reset.")
        return
    slot = a.slot or nearest_slot()
    sys.exit(run(slot, a.mode, wait=not a.no_wait))


def check_connections() -> int:
    """Report which accounts are connected. Posts nothing to Instagram."""
    from . import publish
    ok = True
    if os.environ.get("IG_ACCESS_TOKEN"):
        try:
            acct = publish.check_account()
            log.info("META OK: connected to @%s (id %s), publishing quota %s/%s used", acct["username"],
                     os.environ.get("IG_USER_ID"), acct["quota_usage"], acct["quota_total"])
            if acct.get("warning"):
                log.warning("META TOKEN: %s", acct["warning"])
        except Exception as exc:
            ok = False
            log.error("META FAILED: %s", exc)
    else:
        log.info("META: IG_ACCESS_TOKEN not set yet")
    if os.environ.get("R2_BUCKET"):
        try:
            p = OUT / "check" / "check.jpg"
            p.parent.mkdir(parents=True, exist_ok=True)
            from PIL import Image
            Image.new("RGB", (64, 80), (14, 26, 43)).save(p, "JPEG")
            url = publish.upload([p], "check")[0]
            log.info("STORAGE OK: test image is public at %s", url)
        except Exception as exc:
            ok = False
            log.error("STORAGE FAILED: %s", exc)
    else:
        log.info("STORAGE: R2 secrets not set yet")
    log.info("CLAUDE: %s", "key is set" if os.environ.get("ANTHROPIC_API_KEY") else "ANTHROPIC_API_KEY not set yet")
    notify.send("World Brief connection check", "Phone alerts work." if ok else "Some checks failed; see the run log.",
                tags="bell")
    return 0 if ok else 1


def nearest_slot() -> str:
    now = dt.datetime.now(dt.timezone.utc)
    return min(config.SLOTS, key=lambda s: abs((slot_times(s, now)[0] - now.astimezone(ZoneInfo(config.TIMEZONE))).total_seconds()))


if __name__ == "__main__":
    main()
