"""Command line for every step.

Used by the scheduled Claude task (research side, on Claude Pro):
    python -m brief.run collect --slot evening      -> work/headlines.json, work/context.json
    python -m brief.run validate editions/FILE.json -> lists problems, exit 1 if any

Used by GitHub Actions (posting side):
    python -m brief.run finish editions/FILE.json   -> checks, slides, posts (or dry run)
    python -m brief.run watchdog --slot evening     -> alerts if no edition arrived
    python -m brief.run check                       -> tests the Instagram token and alerts
    python -m brief.run reset-failures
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

from . import collect, config, notify, qa, render
from .models import EditionFile, RunRecord

log = logging.getLogger("brief")
ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state" / "history.json"
OUT = ROOT / "out"
WORK = ROOT / "work"


# ---------- state ----------

def load_state() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text(encoding="utf-8"))
    return {"runs": [], "consecutive_failures": 0, "last_edition": None, "token_renewed_at": None}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    state["runs"] = state["runs"][-120:]
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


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


def recent_headlines(state: dict) -> list[str]:
    return [h for r in state["runs"][-4:] if r["status"] == "published" for h in r["headlines"]]


# ---------- time ----------

def slot_target(slot: str, date_key: str | None = None) -> dt.datetime:
    tz = ZoneInfo(config.TIMEZONE)
    hh, mm = map(int, config.SLOTS[slot]["time"].split(":"))
    if date_key:
        d = dt.date.fromisoformat(date_key)
    else:
        now = dt.datetime.now(tz)
        d = now.date()
        if now - now.replace(hour=hh, minute=mm, second=0, microsecond=0) > dt.timedelta(hours=12):
            d += dt.timedelta(days=1)
    return dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz)


def labels(slot: str, target: dt.datetime) -> tuple[str, str]:
    return config.SLOTS[slot]["label"], target.strftime("%a %d %b %Y").replace(" 0", " ")


# ---------- research side ----------

def next_slot() -> str:
    """The slot whose posting time comes next."""
    now = dt.datetime.now(ZoneInfo(config.TIMEZONE))
    return min(config.SLOTS, key=lambda s: (slot_target(s) - now).total_seconds() % 86400)


def cmd_collect(slot: str) -> int:
    if slot == "auto":
        slot = next_slot()
    WORK.mkdir(exist_ok=True)
    target = slot_target(slot)
    headlines, status = collect.collect()
    (WORK / "headlines.json").write_text(
        json.dumps([h.model_dump() for h in headlines], indent=1, ensure_ascii=False), encoding="utf-8")
    state = load_state()
    last = state.get("last_edition") or {}
    context = {
        "slot": slot, "date": target.date().isoformat(), "post_time_local": target.isoformat(),
        "edition_file": f"editions/{target.date().isoformat()}-{slot}.json",
        "previous_edition_stories": last.get("stories", []),
        "recent_headlines_do_not_repeat": recent_headlines(state),
        "allowed_domains": config.ALLOWED_DOMAINS, "regions": config.REGIONS, "topics": config.TOPICS,
        "feeds": status,
    }
    (WORK / "context.json").write_text(json.dumps(context, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(headlines)} headlines from {sum(s.startswith('ok') for s in status.values())} feeds "
          f"-> work/headlines.json; context -> work/context.json; write the edition to {context['edition_file']}")
    return 0


def problems_for(ef: EditionFile, check_links: bool = True) -> list[str]:
    state = load_state()
    probs, _ = qa.edition_problems(ef.edition, set(ef.opened_urls), recent_headlines(state))
    target = slot_target(ef.slot, ef.date)
    slot_label, date_label = labels(ef.slot, target)
    probs += render.check_fits(ef.edition, slot_label, date_label)
    try:
        qa.build_caption(ef.edition, slot_label, date_label)
    except ValueError as e:
        probs.append(str(e))
    if check_links:
        dead = qa.dead_links(ef.edition)
        if dead:
            probs.append("dead source links: " + ", ".join(dead))
    return probs


def cmd_validate(path: str) -> int:
    ef = EditionFile.model_validate_json(Path(path).read_text(encoding="utf-8"))
    probs = problems_for(ef)
    if probs:
        print("PROBLEMS (fix all, then validate again):")
        for p in probs:
            print(" -", p)
        return 1
    print("OK: edition passes every check.")
    return 0


# ---------- posting side ----------

def cmd_finish(path: str) -> int:
    ef = EditionFile.model_validate_json(Path(path).read_text(encoding="utf-8"))
    slot, date_key = ef.slot, ef.date
    target = slot_target(slot, date_key)
    slot_label, date_label = labels(slot, target)
    deadline = target + dt.timedelta(minutes=config.SLOTS[slot]["grace_minutes"])
    live = (os.environ.get("BRIEF_LIVE", "").lower() == "true" and bool(os.environ.get("IG_ACCESS_TOKEN"))
            and os.environ.get("BRIEF_PAUSED", "").lower() not in ("1", "true", "yes"))
    mode = "publish" if live else "dry-run"
    state = load_state()
    log.info("Edition %s %s, mode %s", date_key, slot, mode)

    if mode == "publish":
        if any(r["slot"] == slot and r["date"] == date_key and r["status"] == "published" for r in state["runs"]):
            log.info("Already published; nothing to do.")
            return 0
        if state["consecutive_failures"] >= config.FAILURE_PAUSE_THRESHOLD:
            notify.send("World Brief is paused", f"{state['consecutive_failures']} editions failed in a row. "
                        "Check GitHub, then run 'reset-failures'.", priority="high", tags="warning")
            return 0
        if dt.datetime.now(dt.timezone.utc) > deadline:
            record(state, RunRecord(slot=slot, date=date_key, status="skipped",
                                    reason="edition arrived after the posting window"), alert=True)
            return 0

    out_dir = OUT / f"{date_key}-{slot}"
    try:
        probs = problems_for(ef)
        if probs:
            raise RuntimeError("Edition failed checks, nothing posted:\n" + "\n".join(probs))
        caption = qa.build_caption(ef.edition, slot_label, date_label)
        slides = render.render(ef.edition, slot_label, date_label, out_dir)
        (out_dir / "caption.txt").write_text(caption, encoding="utf-8")
        headlines = [s.headline for s in ef.edition.stories]

        if mode == "dry-run":
            record(state, RunRecord(slot=slot, date=date_key, status="dry-run", headlines=headlines), alert=False)
            notify.send(f"Dry run ready: {slot_label}", f"{len(headlines)} stories passed every check. "
                        "Slides are in the GitHub run's artifacts.", tags="memo")
            return 0

        from . import media, publish
        renewed, warning = publish.renew_token_if_due(state.get("token_renewed_at"))
        if renewed:
            state["token_renewed_at"] = renewed
            save_state(state)
        if warning:
            notify.send("World Brief: Instagram token", warning, priority="high", tags="key")
        acct = publish.check_account()
        log.info("Instagram OK: @%s, quota %s/%s", acct["username"], acct["quota_usage"], acct["quota_total"])
        delay = (target - dt.datetime.now(target.tzinfo)).total_seconds()
        if delay > 0:
            log.info("Waiting %.0f s for the %s slot", delay, config.SLOTS[slot]["time"])
            time.sleep(delay)
        urls = media.push(slides, f"{date_key}-{slot}")
        result = publish.publish_carousel(urls, caption)
        last = state.get("last_edition") or {}
        for c in ef.edition.corrections:
            if last.get("media_id"):
                publish.comment(last["media_id"], f"Correction: {c.note}")
        state["last_edition"] = {"media_id": result["media_id"], "date": date_key, "slot": slot,
                                 "stories": [s.model_dump() for s in ef.edition.stories]}
        record(state, RunRecord(slot=slot, date=date_key, status="published", media_id=result["media_id"],
                                permalink=result["permalink"], headlines=headlines), alert=False)
        notify.send(f"Posted: {slot_label}", f"{len(headlines)} stories.", url=result["permalink"],
                    tags="white_check_mark")
        return 0
    except Exception as exc:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
        log.error("Run failed: %s", exc)
        record(state, RunRecord(slot=slot, date=date_key, status="failed" if mode == "publish" else "dry-run",
                                reason=str(exc)[:1500]), alert=True, failed=mode == "publish")
        return 1


def cmd_watchdog(slot: str) -> int:
    """Runs after each slot's window: alerts if no edition was handled."""
    target = slot_target(slot)
    if target > dt.datetime.now(target.tzinfo):  # slot is later today; check the previous one
        target -= dt.timedelta(days=1)
    date_key = target.date().isoformat()
    state = load_state()
    if any(r["slot"] == slot and r["date"] == date_key for r in state["runs"]):
        log.info("%s %s was handled.", slot, date_key)
        return 0
    if not (ROOT / "editions" / f"{date_key}-{slot}.json").exists():
        reason = ("No edition arrived from the scheduled Claude task. It may have been delayed, refused "
                  "because the Claude Pro usage limit was reached, or failed. Check claude.ai/code.")
    else:
        reason = "An edition arrived but wasn't processed. Check the GitHub Actions log."
    record(state, RunRecord(slot=slot, date=date_key, status="skipped", reason=reason), alert=True)
    return 0


def cmd_check() -> int:
    from . import publish
    if not os.environ.get("IG_ACCESS_TOKEN"):
        log.info("INSTAGRAM: IG_ACCESS_TOKEN not set yet")
        notify.send("World Brief check", "Phone alerts work. Instagram isn't connected yet.", tags="bell")
        return 0
    try:
        acct = publish.check_account()
        log.info("INSTAGRAM OK: @%s, quota %s/%s", acct["username"], acct["quota_usage"], acct["quota_total"])
        notify.send("World Brief check", f"Phone alerts work. Connected to @{acct['username']}.", tags="bell")
        return 0
    except Exception as exc:
        log.error("INSTAGRAM FAILED: %s", exc)
        notify.send("World Brief check", f"Instagram connection failed: {exc}"[:900], priority="high")
        return 1


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect"); c.add_argument("--slot", choices=[*config.SLOTS, "auto"], default="auto")
    v = sub.add_parser("validate"); v.add_argument("path")
    f = sub.add_parser("finish"); f.add_argument("path")
    w = sub.add_parser("watchdog"); w.add_argument("--slot", choices=list(config.SLOTS), required=True)
    sub.add_parser("check")
    sub.add_parser("reset-failures")
    a = p.parse_args()
    if a.cmd == "collect":
        sys.exit(cmd_collect(a.slot))
    if a.cmd == "validate":
        sys.exit(cmd_validate(a.path))
    if a.cmd == "finish":
        sys.exit(cmd_finish(a.path))
    if a.cmd == "watchdog":
        sys.exit(cmd_watchdog(a.slot))
    if a.cmd == "check":
        sys.exit(cmd_check())
    st = load_state()
    st["consecutive_failures"] = 0
    save_state(st)
    print("Failure counter reset.")


if __name__ == "__main__":
    main()
