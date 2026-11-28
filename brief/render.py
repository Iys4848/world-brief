"""Step 5: draw 1080x1350 JPEG slides with Pillow. Type and shapes only."""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import config
from .models import Edition, Story

W, H = 1080, 1350
PAD = 84
BG = (14, 26, 43)
FG = (242, 245, 248)
MUTED = (159, 176, 195)
ACCENT = (69, 201, 184)
RULE = (35, 52, 74)
TAGS = {"confirmed": ((31, 77, 58), (143, 227, 176), "CONFIRMED"),
        "developing": ((77, 58, 18), (245, 198, 110), "DEVELOPING")}

FONT_DIRS = [Path(__file__).resolve().parent.parent / "fonts",
             Path("/usr/share/fonts"), Path("C:/Windows/Fonts")]
# (file name, weight for variable fonts). The repo ships the Google Fonts
# variable files in fonts/; system fonts are fallbacks only.
FONT_CHOICES = {
    "display": [("Archivo-VF.ttf", 800), ("DejaVuSans-Bold.ttf", None), ("arialbd.ttf", None)],
    "body": [("Inter-VF.ttf", 400), ("DejaVuSans.ttf", None), ("arial.ttf", None)],
    "mono": [("JetBrainsMono-VF.ttf", 600), ("DejaVuSansMono-Bold.ttf", None), ("consolab.ttf", None)],
}


class OverflowError_(Exception):
    """Text does not fit on the slide."""


def _find(name: str) -> str | None:
    for d in FONT_DIRS:
        if d.is_file():
            continue
        if not d.exists():
            continue
        direct = d / name
        if direct.exists():
            return str(direct)
        for p in d.rglob(name):
            return str(p)
    return None


_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def font(role: str, size: int) -> ImageFont.FreeTypeFont:
    key = (role, size)
    if key not in _cache:
        for name, weight in FONT_CHOICES[role]:
            path = _find(name)
            if path:
                f = ImageFont.truetype(path, size)
                if weight is not None:
                    axes = f.get_variation_axes()
                    values = []
                    for ax in axes:
                        tag = ax.get("name", b"")
                        tag = tag.decode() if isinstance(tag, bytes) else str(tag)
                        if tag.lower() in ("weight", "wght"):
                            values.append(weight)
                        elif tag.lower() in ("optical size", "opsz"):
                            values.append(max(ax["minimum"], min(ax["maximum"], size // 2)))
                        else:
                            values.append(ax.get("default", ax["minimum"]))
                    f.set_variation_by_axes(values)
                _cache[key] = f
                break
        else:
            raise RuntimeError(f"No usable font for {role}; install fonts-dejavu-core.")
    return _cache[key]


def wrap(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    for para in text.split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if draw.textlength(trial, font=f) <= width:
                line = trial
            else:
                if line:
                    lines.append(line)
                line = word
        lines.append(line)
    return lines


def _block(draw, xy, text, f, fill, width, spacing, max_lines=None) -> int:
    x, y = xy
    lines = wrap(draw, text, f, width)
    if max_lines and len(lines) > max_lines:
        raise OverflowError_(f"{len(lines)} lines > {max_lines}: {text[:40]}...")
    asc, desc = f.getmetrics()
    lh = int((asc + desc) * spacing)
    for ln in lines:
        draw.text((x, y), ln, font=f, fill=fill)
        y += lh
    return y


def _frame(index: int, total: int) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    fy = H - PAD - 34
    d.line([(PAD, fy - 24), (W - PAD, fy - 24)], fill=RULE, width=2)
    d.text((PAD, fy), config.BRAND.upper(), font=font("mono", 26), fill=MUTED)
    label = f"{index}/{total}"
    d.text((W - PAD - d.textlength(label, font=font("mono", 26)), fy), label,
           font=font("mono", 26), fill=MUTED)
    return img, d


def cover(edition: Edition, slot_label: str, date_label: str, total: int) -> Image.Image:
    img, d = _frame(1, total)
    inner = W - 2 * PAD
    y = PAD
    d.text((PAD, y), config.BRAND.upper(), font=font("display", 40), fill=ACCENT)
    y += 76
    d.text((PAD, y), f"{slot_label.upper()} · {date_label.upper()}", font=font("mono", 28), fill=MUTED)
    y += 90
    y = _block(d, (PAD, y), edition.cover_title, font("display", 96), FG, inner, 1.05, max_lines=3)
    y += 50
    for i, s in enumerate(edition.stories, 1):
        tag = " (developing)" if s.status == "developing" else ""
        y = _block(d, (PAD, y), f"{i}. {s.headline}{tag}", font("body", 40), FG, inner, 1.25, max_lines=3)
        y += 14
    if y > H - PAD - 110:
        raise OverflowError_("cover list too long")
    return img


def story_slide(story: Story, index: int, total: int) -> Image.Image:
    img, d = _frame(index, total)
    inner = W - 2 * PAD
    bg, fg, label = TAGS[story.status]
    tf = font("mono", 26)
    tw = d.textlength(label, font=tf)
    d.rounded_rectangle([PAD, PAD, PAD + tw + 36, PAD + 52], radius=6, fill=bg)
    d.text((PAD + 18, PAD + 11), label, font=tf, fill=fg)
    y = PAD + 92
    d.text((PAD, y), f"{story.region} · {story.topic}".upper(), font=font("mono", 28), fill=MUTED)
    y += 70
    y = _block(d, (PAD, y), story.headline, font("display", 70), FG, inner, 1.08, max_lines=3)
    y += 40
    y = _block(d, (PAD, y), story.body, font("body", 42), FG, inner, 1.38, max_lines=9)
    y += 34
    outlets = " · ".join(dict.fromkeys(s.outlet for s in story.sources))
    if story.status == "developing":
        outlets += " (single source)"
    y = _block(d, (PAD, y), outlets, font("body", 32), MUTED, inner, 1.3, max_lines=2)
    if y > H - PAD - 90:
        raise OverflowError_(f"story slide too long: {story.headline}")
    return img


def render(edition: Edition, slot_label: str, date_label: str, out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    total = 1 + len(edition.stories)
    images = [cover(edition, slot_label, date_label, total)]
    images += [story_slide(s, i + 2, total) for i, s in enumerate(edition.stories)]
    paths = []
    for i, im in enumerate(images, 1):
        p = out_dir / f"slide-{i}.jpg"
        im.save(p, "JPEG", quality=90, optimize=True, progressive=True)
        if os.path.getsize(p) > 8 * 1024 * 1024:
            raise RuntimeError(f"{p.name} is over Instagram's 8 MB limit")
        paths.append(p)
    return paths


def check_fits(edition: Edition, slot_label: str, date_label: str) -> list[str]:
    """Return a list of overflow problems without writing files."""
    problems = []
    total = 1 + len(edition.stories)
    try:
        cover(edition, slot_label, date_label, total)
    except OverflowError_ as e:
        problems.append(f"Cover: {e}. Shorten headlines or the cover title.")
    for i, s in enumerate(edition.stories):
        try:
            story_slide(s, i + 2, total)
        except OverflowError_ as e:
            problems.append(f"Story '{s.headline}': {e}. Shorten its headline or body.")
    return problems
