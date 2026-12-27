"""Skill tags + pay extraction from posting text (runs inside enrichment).

Same philosophy as sponsorship.py: precision over recall. The vocabulary is a
curated list of technologies students actually filter by — whole-word matches
only, so "Go" needs the word Go (not "goal") and bare "C"/"R" are excluded as
too noisy. Pay is extracted only from explicit money-with-period phrases
("$45/hr", "$120,000 per year"), never inferred.
"""

from __future__ import annotations

import re

# Canonical display name -> match pattern. Order = display priority when a
# posting matches more than MAX_SKILLS. Languages first (the strongest filter
# signal), then ML, then infra/web.
_VOCAB: list[tuple[str, str]] = [
    # --- MBA / Management / Strategy / Finance / Marketing / Ops ---
    ("Financial Modeling", r"financial\s+model(?:ing|ling)|dcf|valuation"),
    ("Excel", r"ms\s*excel|microsoft\s+excel|\bexcel\b|vlookup|pivot\s+tables?"),
    ("PowerPoint", r"powerpoint|\bppt\b|pitch\s+decks?|executive\s+presentations?"),
    ("SQL", r"sql"),
    ("Power BI", r"power\s*bi"),
    ("Tableau", r"tableau"),
    ("Python", r"python"),
    ("Market Research", r"market\s+research|primary\s+research|secondary\s+research|consumer\s+insights"),
    ("GTM Strategy", r"go[\s-]+to[\s-]+market|\bgtm\b|launch\s+strategy"),
    ("P&L Management", r"p\s*&\s*l|profit\s+and\s+loss|unit\s+economics"),
    ("Product Strategy", r"product\s+strategy|product\s+roadmap|wireframing|user\s+stories|jira"),
    ("A/B Testing", r"a/b\s+testing|experimentation|conversion\s+rate|funnel\s+optimization"),
    ("Brand Management", r"brand\s+(?:strategy|management|positioning|equity)|media\s+planning"),
    ("Digital Marketing", r"performance\s+marketing|google\s+ads|meta\s+ads|seo|sem|google\s+analytics|ga4"),
    ("B2B Sales", r"b2b\s+sales|enterprise\s+sales|account\s+management|lead\s+pipeline|salesforce|hubspot|\bcrm\b"),
    ("Supply Chain", r"supply\s+chain|demand\s+planning|inventory\s+management|procurement|sap\s+(?:mm|sd|scm)"),
    ("Six Sigma", r"six\s+sigma|lean\s+management|process\s+improvement|kaizen"),
    ("HR Analytics", r"hr\s+analytics|hris|workday\s+hcm|talent\s+acquisition|compensation\s+&\s+benefits"),
    ("M&A / Due Diligence", r"due\s+diligence|mergers\s+&\s+acquisitions|\bm&a\b|deal\s+advisory|bloomberg"),
    ("SQL / BI", r"looker|qlik|metabase|data\s+visualization"),
    # --- Technical skills retained for PM / Analytics roles ---
    ("Java", r"java(?!\s*script)"),
    ("LLMs", r"llms?|large\s+language\s+models?|gen(?:erative)?\s*ai"),
    ("AWS", r"aws|amazon\s+web\s+services"),
    ("GCP", r"gcp|google\s+cloud"),
    ("Azure", r"azure"),
]

_COMPILED = [
    (name, re.compile(r"(?<![\w+#])(?:" + pat + r")(?![\w+])", re.IGNORECASE))
    for name, pat in _VOCAB
]

MAX_SKILLS = 8

_WS_RE = re.compile(r"\s+")


def extract(text: str | None) -> list[str]:
    """Skill tags found in the text, canonical order, capped at MAX_SKILLS."""
    if not text:
        return []
    found = [name for name, pattern in _COMPILED if pattern.search(text)]
    return found[:MAX_SKILLS]


# --- pay ----------------------------------------------------------------------
# "$45/hr", "$41.50 - $55 per hour"
_HOURLY_RE = re.compile(
    r"\$\s*(\d{2,3}(?:\.\d{1,2})?)"
    r"(?:\s*(?:-|–|—|to)\s*\$?\s*(\d{2,3}(?:\.\d{1,2})?))?"
    r"\s*(?:/\s*|\bper\s+)(?:hour|hr)\b",
    re.IGNORECASE,
)
# "$120,000 - $140,000 per year / annually / /yr"
_CURRENCY = r"(?:\$|usd\b|us\s*\$|cad\b)"
# "150,000" or the abbreviated "150k" that most US postings use for a band.
_USD_AMT = r"(\d{1,3}(?:,\d{3})+|\d{1,3}\s*k\b|\d{5,6})"
_ANNUAL_RE = re.compile(
    _CURRENCY
    + r"\s*" + _USD_AMT
    + r"(?:\s*(?:-|–|—|to)\s*(?:" + _CURRENCY + r")?\s*" + _USD_AMT + r")?"
    r"[^$\n]{0,30}?(?:/\s*(?:year|yr)|per\s+(?:year|annum)|annual(?:ly|ized)?|a\s+year)",
    re.IGNORECASE,
)


def _hourly_ok(v: float) -> bool:
    return 12 <= v <= 200


def _annual_ok(v: float) -> bool:
    return 20_000 <= v <= 500_000


def _fmt_hourly(v: float) -> str:
    return f"${v:g}"


def _fmt_annual(v: float) -> str:
    return f"${v / 1000:g}k"


def _amount(raw: str) -> float:
    """'150,000' -> 150000.0, '150k' -> 150000.0, '180' -> 180.0."""
    return float(raw.replace(",", "").lower().rstrip("k")) * (
        1000.0 if raw.lower().rstrip().endswith("k") else 1.0
    )


def extract_pay(text: str | None) -> str | None:
    """A compact pay string from explicit wage phrases, or None.

    Hourly beats annual (intern pay is usually quoted hourly; an annual figure
    in the same posting is often the conversion or a full-time band).
    """
    if not text:
        return None
    flat = _WS_RE.sub(" ", text)

    m = _HOURLY_RE.search(flat)
    if m:
        lo = float(m.group(1))
        hi = float(m.group(2)) if m.group(2) else None
        if _hourly_ok(lo) and (hi is None or (_hourly_ok(hi) and hi >= lo)):
            if hi and hi != lo:
                return f"{_fmt_hourly(lo)}–{_fmt_hourly(hi)}/hr"
            return f"{_fmt_hourly(lo)}/hr"

    m = _ANNUAL_RE.search(flat)
    if m:
        lo = _amount(m.group(1))
        hi = _amount(m.group(2)) if m.group(2) else None
        if _annual_ok(lo) and (hi is None or (_annual_ok(hi) and hi >= lo)):
            if hi and hi != lo:
                return f"{_fmt_annual(lo)}–{_fmt_annual(hi)}/yr"
            return f"{_fmt_annual(lo)}/yr"
    return None


# --- degree, experience, batch, stipend (Indian contexts) ---
# The unit separator between the amount and "month" is optional, so the two
# halves have to allow whitespace independently: "INR 50,000 /month" and
# "INR 50,000 per month" are both common, and only the first one used to parse.
_UNIT_SEP = r"(?:\s*/|\s*per|\s*a)?\s*"
# "50,000", "50000" or "50k" — Indian postings abbreviate far more than US ones.
_INR_AMT = r"(\d{1,3}(?:,\d{3})+|\d{2,3}\s*k\b|\d{4,5})"
_STIPEND_INR_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*" + _INR_AMT + r"(?:\s*(?:-|to)\s*(?:₹|rs\.?|inr)?\s*" + _INR_AMT + r")?"
    + _UNIT_SEP
    + r"(month|mo)",
    re.IGNORECASE,
)
_STIPEND_K_RE = re.compile(
    r"(\d{1,2})k(?:\s*(?:-|to)\s*(\d{1,2})k)?\s*(?:inr|/month|/mo|per month)",
    re.IGNORECASE,
)
_CTC_LPA_RANGE_RE = re.compile(
    r"(?:ctc|package|compensation|salary|pay|fixed)?\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:lpa|lacs?|lakhs?|l\b)"
    r"(?:\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:lpa|lacs?|lakhs?|l\b)?)?"
    r"(?:\s*(?:p\.?a\.?|per\s+annum|fixed|ctc|package))?",
    re.IGNORECASE,
)
# Handles formats like "12-15 LPA", "10 - 12 Lacs p.a.", "14L fixed"
_CTC_DASH_LPA_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*"
    r"(\d{1,2}(?:\.\d{1,2})?)\s*(?:lpa|lacs?(?:\s*p\.?a\.?)?|lakhs?(?:\s*p\.?a\.?)?)\b",
    re.IGNORECASE,
)
# Handles "14L fixed", "14.5L p.a.", "12L CTC"
_CTC_L_SHORT_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*(\d{1,2}(?:\.\d{1,2})?)\s*L\s*(?:fixed|ctc|p\.?a\.?|per\s+annum|package)\b",
    re.IGNORECASE,
)
# Handles Indian comma-separated annual rupees: "₹12,00,000 - ₹15,00,000" or "Rs. 12,00,000 p.a."
_CTC_INR_ANNUAL_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(\d{1,2},\d{2},\d{3})(?:\s*(?:-|–|to)\s*(?:₹|rs\.?|inr)?\s*(\d{1,2},\d{2},\d{3}))?",
    re.IGNORECASE,
)
_CTC_LPA_RE = _CTC_LPA_RANGE_RE

_DEGREE_RE = re.compile(
    r"\b(MBA|PGDM|PGP|PGPM|MMS|B\.?Tech|M\.?Tech|B\.?E\.?|M\.?E\.?|B\.?S\.?|M\.?S\.?|Ph\.?D|Bachelor's|Master's)\b",
    re.IGNORECASE,
)
_EXP_RE = re.compile(r"(fresher|0-1\s*years?|1-2\s*years?|2\+?\s*years?)", re.IGNORECASE)
_BATCH_RE = re.compile(r"(?:batch|class)\s*(?:of)?\s*(202[4-9])", re.IGNORECASE)


def _inr_thousands(raw: str) -> int:
    """'30,000' -> 30, '50k' -> 50, '50000' -> 50. Always whole thousands."""
    return int(_amount(raw)) // 1000


def _fmt_lpa(val: float) -> str:
    return str(int(val)) if abs(val - round(val)) < 1e-6 else f"{val:.2f}".rstrip("0").rstrip(".")


def parse_ctc_lpa(text: str | None) -> tuple[float | None, float | None, str | None]:
    """Parse Indian annual CTC strings into (min_lpa, max_lpa, formatted).

    Supports '12 LPA', '12-15 LPA', '₹12,00,000 - ₹15,00,000', '14L fixed',
    and '10-12 Lacs p.a.'. Sanity-bounds values to 1..150 LPA.
    """
    if not text:
        return None, None, None
    flat = _WS_RE.sub(" ", str(text))
    lo: float | None = None
    hi: float | None = None

    m = _CTC_INR_ANNUAL_RE.search(flat)
    if m:
        lo = round(float(m.group(1).replace(",", "")) / 100000.0, 2)
        hi = round(float(m.group(2).replace(",", "")) / 100000.0, 2) if m.group(2) else lo
    else:
        m = _CTC_DASH_LPA_RE.search(flat)
        if m:
            lo = float(m.group(1))
            hi = float(m.group(2))
        else:
            m = _CTC_L_SHORT_RE.search(flat)
            if m:
                lo = float(m.group(1))
                hi = lo
            else:
                m = re.search(
                    r"(?:₹|rs\.?|inr|ctc|salary|package|pay)?\s*(\d{1,2}(?:\.\d{1,2})?)\s*(?:lpa|lacs?\s*(?:p\.?a\.?|per\s+annum)|lakhs?\s*(?:p\.?a\.?|per\s+annum))",
                    flat,
                    re.IGNORECASE,
                )
                if m:
                    lo = float(m.group(1))
                    hi = lo

    if lo is None:
        return None, None, None
    if hi is None:
        hi = lo
    if lo > hi:
        lo, hi = hi, lo
    if not (1.0 <= lo <= 150.0 and 1.0 <= hi <= 150.0):
        return None, None, None
    if abs(hi - lo) < 1e-6:
        return lo, hi, f"₹{_fmt_lpa(lo)} LPA"
    return lo, hi, f"₹{_fmt_lpa(lo)}–{_fmt_lpa(hi)} LPA"


def is_anomalous_monthly_inr(text: str | None, min_inr: int = 10000) -> bool:
    """True when text states an explicit monthly INR figure below min_inr (e.g. '5,000 INR / per month')."""
    if not text:
        return False
    low = _WS_RE.sub(" ", str(text)).strip().lower()
    if not low or any(tok in low for tok in ("lpa", "lac", "lakh", "annual", "year", "yr", "$", "usd", "/hr", "hour")):
        return False
    if not any(tok in low for tok in ("inr", "₹", "rs", "/mo", "month")):
        return False
    if not any(tok in low for tok in ("/mo", "month")):
        return False
    nums = re.findall(r"(\d[\d,]*(?:\.\d+)?)", low)
    if not nums:
        return False
    vals: list[float] = []
    for n in nums:
        v = float(n.replace(",", ""))
        if re.search(rf"{re.escape(n)}\s*k\b", low):
            v *= 1000.0
        vals.append(v)
    return bool(vals) and max(vals) < min_inr


def extract_stipend(text: str | None) -> str | None:
    if not text:
        return None
    flat = _WS_RE.sub(" ", text)
    m = _STIPEND_INR_RE.search(flat)
    if m:
        lo = _inr_thousands(m.group(1))
        hi = _inr_thousands(m.group(2)) if m.group(2) else None
        if max(lo, hi or lo) >= 10:
            if hi is not None and hi != lo:
                return f"₹{lo}k–{hi}k/mo"
            return f"₹{lo}k/mo"
    m = _STIPEND_K_RE.search(flat)
    if m:
        lo_k = int(m.group(1))
        hi_k = int(m.group(2)) if m.group(2) else None
        if max(lo_k, hi_k or lo_k) >= 10:
            if hi_k and hi_k != lo_k:
                return f"₹{lo_k}k–{hi_k}k/mo"
            return f"₹{lo_k}k/mo"
    _, _, ctc_fmt = parse_ctc_lpa(flat)
    if ctc_fmt:
        return ctc_fmt
    return None


def extract_degree(text: str | None) -> str | None:
    if not text:
        return None
    # Prefer MBA/PGDM when mentioned alongside undergraduate degrees
    mba_m = re.search(r"\b(MBA|PGDM|PGP|PGPM|MMS)\b", text, re.IGNORECASE)
    if mba_m:
        return "MBA/PGDM"
    m = _DEGREE_RE.search(text)
    if m:
        d = m.group(1).lower().replace(".", "").replace("'", "")
        if d in ("btech", "be", "bachelors", "bs"):
            return "B.Tech/BS"
        if d in ("mtech", "me", "masters", "ms"):
            return "M.Tech/MS"
        if d == "phd":
            return "PhD"
        return m.group(1)
    return None


def extract_experience(text: str | None) -> str | None:
    if not text:
        return None
    m = _EXP_RE.search(text)
    if m:
        e = m.group(1).lower()
        if "fresher" in e or "0-1" in e:
            return "0-1 Yr"
        if "1-2" in e:
            return "1-2 Yrs"
        if "2+" in e or "2 years" in e:
            return "2+ Yrs"
        return m.group(1)
    return None


def extract_batch(text: str | None) -> str | None:
    if not text:
        return None
    m = _BATCH_RE.search(text)
    if m:
        return m.group(1)
    return None


MBA_FUNCTIONS: tuple[str, ...] = (
    "Product",
    "Consulting",
    "Finance",
    "Marketing",
    "Operations",
    "Analytics",
    "General Mgmt",
)

_FN_PRODUCT_MARKETING_RE = re.compile(r"\bproduct\s+marketing\b", re.I)
_FN_HR_RE = re.compile(
    r"\b(human\s+resources|hrbp|talent\s+acquisition|people\s+operations|"
    r"employee\s+relations|learning\s*(?:&|and)\s*development|industrial\s+relations|"
    r"recruitment|recruiting)\b|\bhr\b",
    re.I,
)
_FN_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Consulting",
        re.compile(
            r"\b(consultant|consulting|advisory|corporate\s+strategy|business\s+strategy|"
            r"strategy\s+(?:intern|analyst|associate|manager|lead)|transformation|"
            r"management\s+consulting)\b",
            re.I,
        ),
    ),
    (
        "Finance",
        re.compile(
            r"\b(finance|financial|investment\s+banking|private\s+equity|venture\s+capital|"
            r"equity\s+research|wealth\s+management|asset\s+management|portfolio|"
            r"fp&a|treasury|credit|underwriting|valuation|m&a|mergers|audit|tax|"
            r"actuarial|capital\s+markets|investor\s+relations|fintech|banking)\b",
            re.I,
        ),
    ),
    (
        "Product",
        re.compile(
            r"\b(product\s+(?:manager|management|owner|analyst|associate|intern|lead|strategy)|"
            r"apm|associate\s+product)\b",
            re.I,
        ),
    ),
    (
        "Analytics",
        re.compile(
            r"\b(analytics|data\s+scien\w*|data\s+analyst|business\s+analyst|"
            r"business\s+intelligence|decision\s+scien\w*|insights?\s+analyst|"
            r"quant\w*|econometric\w*|statistical\s+analyst)\b|\bbi\b",
            re.I,
        ),
    ),
    (
        "Marketing",
        re.compile(
            r"\b(marketing|brand|category\s+(?:manager|executive|intern|lead)|"
            r"merchandising|growth|sales|business\s+development|"
            r"account\s+(?:manager|executive)|key\s+account|gtm|go-to-market|"
            r"customer\s+success|partnerships|e-?commerce|pricing|crm|"
            r"communications|public\s+relations|demand\s+generation)\b",
            re.I,
        ),
    ),
    (
        "Operations",
        re.compile(
            r"\b(operations|supply\s+chain|logistics|procurement|sourcing|vendor|"
            r"inventory|warehouse|fulfil?lment|manufacturing|production|"
            r"demand\s+planning|s&op|process\s+(?:excellence|improvement)|six\s+sigma|"
            r"program\s+manager)\b",
            re.I,
        ),
    ),
)


def _match_function(text: str) -> str | None:
    if not text:
        return None
    if _FN_PRODUCT_MARKETING_RE.search(text):
        return "Marketing"
    if _FN_HR_RE.search(text):
        return "General Mgmt"
    for label, pattern in _FN_RULES:
        if pattern.search(text):
            return label
    return None


def classify_function(title: str | None, description: str | None = "") -> str:
    """Tag an MBA role into one of 7 core functions."""
    t = (title or "").strip()
    if t:
        matched = _match_function(t)
        if matched:
            return matched
    d = (description or "").strip()[:1500]
    if d:
        matched = _match_function(d)
        if matched:
            return matched
    return "General Mgmt"
