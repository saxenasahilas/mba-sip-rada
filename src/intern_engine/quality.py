"""Company-level quality gate and canonical alias normalization.

Two independent controls:
  - blocklist (data/blocklist.json): exact company names + name substrings to drop
    (e.g. staffing agencies). Applied to both registry entries and portal job rows.
  - allowlist_only (config): when true, ONLY show recognizable companies (those in
    the priority list). Stricter, lower coverage; off by default.
"""

from __future__ import annotations

import json
import re
from html import unescape

from . import paths, priority

_DEFAULT_BLOCKLIST = {"companies": [], "name_contains": []}

_TRAILING_PARENS_RE = re.compile(r"\s*\([^)]{1,24}\)\s*$")
_LEGAL_SUFFIX_RE = re.compile(
    r"\b(?:private\s+limited|pvt\.?\s*ltd\.?|limited|ltd\.?|llp|inc\.?|llc|"
    r"corp\.?|corporation|co\.?|india|solutions|technologies|technology|"
    r"services|systems|global|enterprises|group|international)\b",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

# Known cross-source company aliases (folded lowercase alphanumeric key -> canonical key)
_COMPANY_ALIASES: dict[str, str] = {
    "gp": "globalizationpartners",
    "globalizationpartners": "globalizationpartners",
    "motorola": "motorola",
    "motorolasolutions": "motorola",
    "pg": "proctergamble",
    "proctergamble": "proctergamble",
    "proctergamblepg": "proctergamble",
    "hul": "hindustanunilever",
    "unilever": "hindustanunilever",
    "hindustanunilever": "hindustanunilever",
    "ey": "ernstyoung",
    "ernstyoung": "ernstyoung",
    "pwc": "pwc",
    "pricewaterhousecoopers": "pwc",
    "jpmorgan": "jpmorgan",
    "jpmorganchase": "jpmorgan",
    "bofa": "bankofamerica",
    "bankofamerica": "bankofamerica",
    "amex": "americanexpress",
    "americanexpress": "americanexpress",
    "citi": "citibank",
    "citibank": "citibank",
    "lt": "larsentoubro",
    "lnt": "larsentoubro",
    "larsentoubro": "larsentoubro",
    "bcg": "bostonconsultinggroup",
    "bostonconsultinggroup": "bostonconsultinggroup",
    "tas": "tataadministrativeservices",
    "drreddys": "drreddys",
    "cushmanwakefield": "cushmanwakefield",
}

_CANONICAL_DISPLAY: dict[str, str] = {
    "globalizationpartners": "Globalization Partners",
    "motorola": "Motorola Solutions",
    "proctergamble": "Procter & Gamble (P&G)",
    "hindustanunilever": "Hindustan Unilever (HUL)",
    "ernstyoung": "EY",
    "pwc": "PwC",
    "jpmorgan": "JPMorgan Chase",
    "bankofamerica": "Bank of America",
    "americanexpress": "American Express",
    "citibank": "Citibank",
    "larsentoubro": "Larsen & Toubro",
    "bostonconsultinggroup": "Boston Consulting Group (BCG)",
    "cushmanwakefield": "Cushman & Wakefield",
}


_SEARCH_STRIP_RE = re.compile(
    r"\b(?:private\s+limited|pvt\.?\s*ltd\.?|limited|ltd\.?|llp|inc\.?|llc|"
    r"corp\.?|corporation|co\.?|india)\b",
    re.IGNORECASE,
)


def clean_company_for_search(name: str) -> str:
    """Strip parenthetical tags and legal/India suffixes for exact Google X-Ray quotes."""
    raw = unescape((name or "").replace("®", "").replace("™", "")).strip()
    if not raw:
        return ""
    cleaned = _TRAILING_PARENS_RE.sub("", raw)
    stripped = _SEARCH_STRIP_RE.sub(" ", cleaned)
    stripped = re.sub(r"[,./\-]+$", "", stripped).strip()
    stripped = re.sub(r"\s{2,}", " ", stripped).strip()
    return stripped or cleaned or raw


def canonical_company_key(name: str) -> str:
    """Normalize company names across ATS/portals by stripping legal/regional
    suffixes and folding known aliases ('G-P' -> 'globalizationpartners',
    'Motorola Solutions' -> 'motorola').
    """
    raw = unescape((name or "").replace("®", "").replace("™", "")).strip()
    if not raw:
        return ""
    raw_alnum = _NON_ALNUM_RE.sub("", raw.lower())
    if raw_alnum in _COMPANY_ALIASES:
        return _COMPANY_ALIASES[raw_alnum]

    cleaned = _TRAILING_PARENS_RE.sub("", raw)
    # Strip trailing/inner legal and regional suffixes, guarding against emptying the name
    stripped = _LEGAL_SUFFIX_RE.sub(" ", cleaned).strip()
    key = _NON_ALNUM_RE.sub("", stripped.lower()) if stripped else raw_alnum
    if not key:
        key = raw_alnum
    return _COMPANY_ALIASES.get(key, key)


def preferred_company_name(name: str, is_direct: bool = False) -> str:
    """Human-readable display name, preferring canonical alias names when mapped."""
    clean = unescape(name or "").strip()
    key = canonical_company_key(clean)
    if key in _CANONICAL_DISPLAY:
        return _CANONICAL_DISPLAY[key]
    return clean


def load_blocklist() -> dict:
    try:
        with open(paths.BLOCKLIST_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return dict(_DEFAULT_BLOCKLIST)
    return {
        "companies": {c.lower().strip() for c in data.get("companies", [])},
        "name_contains": [s.lower() for s in data.get("name_contains", [])],
    }


def is_blocked(company: str, blocklist: dict) -> bool:
    name = (company or "").lower().strip()
    if not name:
        return True
    if name in blocklist.get("companies", set()):
        return True
    return any(token in name for token in blocklist.get("name_contains", []))


def is_recognized(company: str) -> bool:
    """True if the company is in the curated priority list (used by allowlist mode)."""
    return priority.rank(company) < priority.UNRANKED
