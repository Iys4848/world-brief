"""Offline checks: rendering, QA rules and captions. No API keys needed.

Run: python -m tests.test_offline
"""
from __future__ import annotations

import json
from pathlib import Path

from brief import qa, render
from brief.models import Edition

HERE = Path(__file__).parent
SAMPLE = Edition.model_validate_json((HERE / "sample_edition.json").read_text(encoding="utf-8"))
SEEN = {src.url for s in SAMPLE.stories for src in s.sources}


def test_sample_passes_qa():
    probs, drop = qa.edition_problems(SAMPLE, SEEN, recent_headlines=[])
    assert probs == [] and drop == [], probs


def test_unseen_url_is_rejected():
    ed = SAMPLE.model_copy(deep=True)
    ed.stories[0].sources[0].url = "https://www.bbc.co.uk/news/articles/made-up"
    probs, drop = qa.edition_problems(ed, SEEN, [])
    assert drop == [0] and "never opened" in probs[0]


def test_single_source_confirmed_is_rejected():
    ed = SAMPLE.model_copy(deep=True)
    ed.stories[1].sources = ed.stories[1].sources[:1]
    _, drop = qa.edition_problems(ed, SEEN, [])
    assert 1 in drop


def test_unvetted_domain_is_rejected():
    ed = SAMPLE.model_copy(deep=True)
    ed.stories[2].sources[0].url = "https://africa.dailynewsegypt.com/x"
    _, drop = qa.edition_problems(ed, SEEN | {"https://africa.dailynewsegypt.com/x"}, [])
    assert 2 in drop


def test_two_developing_is_rejected():
    ed = SAMPLE.model_copy(deep=True)
    ed.stories[3].status = "developing"
    ed.stories[3].sources = ed.stories[3].sources[:1]
    probs, _ = qa.edition_problems(ed, SEEN, [])
    assert any("more than one developing" in p for p in probs)


def test_repeat_is_rejected():
    _, drop = qa.edition_problems(SAMPLE, SEEN, ["Spain heads to the polls on Sunday"])
    assert 0 in drop


def test_overflow_is_detected():
    ed = SAMPLE.model_copy(deep=True)
    ed.stories[0].body = " ".join(["Extremely long text"] * 60)
    assert render.check_fits(ed, "Evening brief", "Sat 28 Nov 2026")


def test_caption_and_render():
    cap = qa.build_caption(SAMPLE, "Evening brief", "Sat 28 Nov 2026")
    assert len(cap) <= 2200 and cap.count("#") <= 30
    out = HERE.parent / "out" / "test-render"
    paths = render.render(SAMPLE, "Evening brief", "Sat 28 Nov 2026", out)
    assert len(paths) == 6
    from PIL import Image
    for p in paths:
        with Image.open(p) as im:
            assert im.size == (1080, 1350) and im.format == "JPEG"
    (out / "caption.txt").write_text(cap, encoding="utf-8")


def test_edition_file_round_trip():
    from brief import run
    from brief.models import EditionFile
    ef = EditionFile(slot="evening", date="2026-11-28", opened_urls=sorted(SEEN), notes="test", edition=SAMPLE)
    again = EditionFile.model_validate_json(ef.model_dump_json())
    assert run.problems_for(again, check_links=False) == []


if __name__ == "__main__":
    failed = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS {name}")
            except Exception as exc:
                failed += 1
                print(f"FAIL {name}: {exc!r}")
    raise SystemExit(1 if failed else 0)
