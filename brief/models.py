"""Data shapes shared by every step."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field


class Headline(BaseModel):
    outlet: str
    title: str
    summary: str = ""
    url: str
    published: str  # ISO 8601 UTC


class Source(BaseModel):
    outlet: str
    url: str


class Story(BaseModel):
    headline: str = Field(description="Slide headline, max 60 characters, original wording")
    body: str = Field(description="Slide text, 25-50 words, original wording")
    caption_detail: str = Field(description="Fuller caption paragraph, 30-60 words")
    region: str
    topic: str
    status: Literal["confirmed", "developing"]
    is_update: bool = Field(description="True if this updates a story from a previous edition")
    sources: List[Source]


class Held(BaseModel):
    claim: str
    reason: str


class Correction(BaseModel):
    previous_headline: str
    note: str = Field(description="One or two sentences stating what was wrong and the correct fact")


class Edition(BaseModel):
    cover_title: str = Field(description="Short cover line, e.g. 'Five stories in a minute'")
    stories: List[Story]
    held: List[Held]
    corrections: List[Correction]
    hashtags: List[str]


class EditionFile(BaseModel):
    """What the scheduled Claude task writes to editions/<date>-<slot>.json."""
    slot: Literal["morning", "evening"]
    date: str  # YYYY-MM-DD in the posting time zone
    opened_urls: List[str] = Field(description="Every article URL actually opened while verifying")
    notes: str = Field(default="", description="Short verification notes: what was confirmed, cut and why")
    edition: Edition


class RunRecord(BaseModel):
    slot: str
    date: str
    status: Literal["published", "dry-run", "skipped", "failed"]
    media_id: Optional[str] = None
    permalink: Optional[str] = None
    headlines: List[str] = []
    reason: Optional[str] = None
    cost_usd: Optional[float] = None
