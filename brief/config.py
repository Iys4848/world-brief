"""Static configuration: brand, schedule, sources and source tiers.

Secrets never live here. They come from environment variables that GitHub
Actions fills from encrypted repository secrets (see README.md).
"""
from __future__ import annotations

import os

BRAND = os.environ.get("BRIEF_BRAND", "World Brief")
TIMEZONE = os.environ.get("BRIEF_TZ", "Asia/Kolkata")
LANGUAGE = "English"

# Slot name -> local posting time (HH:MM in TIMEZONE) and how late we may still post.
SLOTS = {
    "morning": {"time": "08:00", "label": "Morning brief", "grace_minutes": 90},
    "evening": {"time": "19:30", "label": "Evening brief", "grace_minutes": 90},
}

MODEL = os.environ.get("BRIEF_MODEL", "claude-opus-5-5")
HEADLINE_WINDOW_HOURS = 14
MIN_STORIES = 3
MAX_STORIES = 5
MAX_DEVELOPING = 1
MIN_REGIONS = 3
FAILURE_PAUSE_THRESHOLD = 3

# Public RSS/Atom feeds. A feed that fails is skipped for that run; the run
# fails only if fewer than MIN_WORKING_FEEDS respond.
FEEDS = {
    "BBC News": [
        "https://feeds.bbci.co.uk/news/world/rss.xml",
        "https://feeds.bbci.co.uk/news/world/asia/rss.xml",
        "https://feeds.bbci.co.uk/news/world/africa/rss.xml",
        "https://feeds.bbci.co.uk/news/science_and_environment/rss.xml",
    ],
    "Al Jazeera": ["https://www.aljazeera.com/xml/rss/all.xml"],
    "France 24": ["https://www.france24.com/en/rss"],
    "NPR": ["https://feeds.npr.org/1004/rss.xml"],
    "DW": ["https://rss.dw.com/rdf/rss-en-world"],
    "The Guardian": ["https://www.theguardian.com/world/rss"],
    "CBC News": ["https://www.cbc.ca/webfeed/rss/rss-world"],
    "The Hindu": ["https://www.thehindu.com/news/international/feeder/default.rss"],
    "Indian Express": ["https://indianexpress.com/section/world/feed/"],
    "South China Morning Post": ["https://www.scmp.com/rss/91/feed"],
    "Times of Israel": ["https://www.timesofisrael.com/feed/"],
    "Kyiv Independent": ["https://kyivindependent.com/news-archive/rss/"],
    "Daily Maverick": ["https://www.dailymaverick.co.za/dmrss/"],
    "Premium Times": ["https://www.premiumtimesng.com/feed"],
    "Le Monde": ["https://www.lemonde.fr/en/rss/une.xml"],
    "UN News": ["https://news.un.org/feed/subscribe/en/news/all/rss.xml"],
    "WHO": ["https://www.who.int/rss-feeds/news-english.xml"],
}
MIN_WORKING_FEEDS = 6

# Domains Claude may search and read. Anything else is unavailable to it, which
# enforces the source standards at the tool level.
TIER1 = {
    "reuters.com": "Reuters", "apnews.com": "AP", "afp.com": "AFP",
    "bbc.com": "BBC News", "bbc.co.uk": "BBC News", "npr.org": "NPR",
    "dw.com": "DW", "france24.com": "France 24", "nhk.or.jp": "NHK World",
    "abc.net.au": "ABC News (Australia)", "cbc.ca": "CBC News",
}
TIER2 = {
    "theguardian.com": "The Guardian", "aljazeera.com": "Al Jazeera",
    "thehindu.com": "The Hindu", "indianexpress.com": "Indian Express",
    "asia.nikkei.com": "Nikkei Asia", "scmp.com": "South China Morning Post",
    "lemonde.fr": "Le Monde", "english.elpais.com": "El País",
    "kyivindependent.com": "Kyiv Independent", "timesofisrael.com": "Times of Israel",
    "dailymaverick.co.za": "Daily Maverick", "premiumtimesng.com": "Premium Times",
    "folha.uol.com.br": "Folha",
}
PRIMARY = {
    "un.org": "United Nations", "who.int": "WHO", "ecb.europa.eu": "ECB",
    "europa.eu": "European Union", "worldbank.org": "World Bank", "imf.org": "IMF",
}
ALLOWED_DOMAINS = sorted(set(TIER1) | set(TIER2) | set(PRIMARY))

REGIONS = [
    "Africa", "Asia-Pacific", "Europe", "Middle East", "North America",
    "Latin America", "South Asia", "Global",
]
TOPICS = [
    "Politics", "Conflict", "Security", "Economy", "Health", "Science",
    "Climate", "Environment", "Technology", "Culture", "Society", "Disaster",
]
CONFLICT_TOPICS = {"Conflict", "Security"}


def tier_of(domain: str) -> str | None:
    d = domain.lower().removeprefix("www.")
    for table, name in ((TIER1, "tier1"), (TIER2, "tier2"), (PRIMARY, "primary")):
        for known in table:
            if d == known or d.endswith("." + known):
                return name
    return None


def outlet_of(domain: str) -> str | None:
    d = domain.lower().removeprefix("www.")
    for table in (TIER1, TIER2, PRIMARY):
        for known, name in table.items():
            if d == known or d.endswith("." + known):
                return name
    return None
