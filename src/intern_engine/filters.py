"""All the text classification: is it an internship? MBA/tech scope? which season?

These are deliberately simple, central, and easy to tune. As we see real data
we widen/narrow these patterns here, in one place.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

# --- internship & track detection (whole words, never substrings) -----------
_INTERN_RE = re.compile(
    r"\b("
    r"intern|interns|internship|internships|co[\s-]?op|"
    r"summer\s+trainee|summer\s+associate|summer\s+analyst|summer\s+fellow|"
    r"apprentice|fellowship|live\s+project"
    r")\b",
    re.IGNORECASE,
)
_MT_LP_RE = re.compile(
    r"\b("
    r"management\s+trainee|\bmt\b|leadership\s+program|leadership\s+trainee|"
    r"young\s+leader(?:s)?(?:\s+program)?|graduate\s+trainee"
    r")\b",
    re.IGNORECASE,
)
_EXPLICIT_INTERN_TITLE_RE = re.compile(
    r"\b(intern|interns|internship|internships|summer)\b",
    re.IGNORECASE,
)
_EXPLICIT_INTERN_DESC_RE = re.compile(
    r"\b("
    r"summer\s+intern(?:ship)?|internship\s+(?:program|programme|duration|opportunity|role)|"
    r"as\s+an?\s+(?:summer\s+)?intern|this\s+is\s+an?\s+(?:2[\s-]?month|summer)\s+intern(?:ship)?|"
    r"stipend\s*[:\-]"
    r")\b",
    re.IGNORECASE,
)
# Hard senior titles that are never entry-level internships.
_HARD_SENIOR_RE = re.compile(
    r"\b("
    r"senior|sr\.?|staff|principal|director|vp|vice\s+president|"
    r"chief|cxo|partner|avp|svp|evp|general\s+manager|\bgm\b|\bdgm\b|\bhead\b"
    r")\b",
    re.IGNORECASE,
)
# Strict seniority blocklist for MBA Final Placements (full-time early-career 0-3 yrs).
# Uses whole-word matching so 'lead' does not match 'leadership'.
_FP_SENIOR_RE = re.compile(
    r"\b("
    r"senior|sr\.?|staff|principal|lead|team\s+lead|tech\s+lead|"
    r"head\s+of|\bhead\b|director|associate\s+director|managing\s+director|"
    r"vp|vice\s+president|avp|svp|evp|\bgm\b|\bdgm\b|general\s+manager|"
    r"chief|cxo|ceo|cfo|cmo|coo|cto|cio|chro|"
    r"architect|partner|manager\s+ii|manager\s+iii|senior\s+manager"
    r")\b",
    re.IGNORECASE,
)
_FP_LEVEL_II_RE = re.compile(
    r"\b(?:analyst|associate|specialist|consultant|executive|coordinator|officer|advisor)\s+(?:ii|iii|iv)\b",
    re.IGNORECASE,
)
_FP_EARLY_SIGNAL_RE = re.compile(
    r"\b(?:"
    r"0\s*[-–to]+\s*[123]\s*(?:yrs?|years?)|"
    r"1\s*[-–to]+\s*[23]\s*(?:yrs?|years?)|"
    r"mba|pgdm|pgp|pgpm|campus|graduate"
    r")\b",
    re.IGNORECASE,
)
_FP_POSITIVE_RE = re.compile(
    r"\b("
    r"management\s+trainee|\bmt\b|leadership\s+program|leadership\s+trainee|"
    r"young\s+leader(?:s)?|graduate\s+trainee|\bmba\b|\bpgdm\b|\bpgp\b|\bpgpm\b|"
    r"associate\s+product\s+manager|\bapm\b|associate\s+consultant|"
    r"junior\s+consultant|business\s+analyst|strategy\s+analyst|"
    r"financial\s+analyst|investment\s+banking\s+analyst|brand\s+executive|"
    r"assistant\s+brand\s+manager|\babm\b|\bhrbp\b|hr\s+executive|"
    r"operations\s+executive|supply\s+chain\s+analyst|program\s+coordinator|"
    r"category\s+executive|"
    r"0\s*[-–to]+\s*[123]\s*(?:yrs?|years?)|1\s*[-–to]+\s*[23]\s*(?:yrs?|years?)"
    r")\b",
    re.IGNORECASE,
)
_FP_SENIOR_EXP_RE = re.compile(
    r"(?:"
    r"\b([4-9]|[12]\d)\s*(?:\+|to|-|–)\s*\d*\s*(?:years?|yrs?)\b|"
    r"\b(?:min(?:imum)?|at\s+least|requires?)\s+([4-9]|[12]\d)\s*\+?\s*(?:years?|yrs?)\b|"
    r"\b([4-9]|[12]\d)\s*\+?\s*(?:years?|yrs?)\s+(?:of\s+)?(?:relevant\s+|prior\s+|work\s+|industry\s+)?experience\b|"
    r"\bexperience\s*(?:of|:)?\s*([4-9]|[12]\d)\s*(?:\+|to|-|–)?\s*\d*\s*(?:years?|yrs?)\b"
    r")",
    re.IGNORECASE,
)
_RECRUITER_ADMIN_RE = re.compile(
    r"\b("
    r"intern(?:ship)?s?\s+(?:program|programme|recruitment|recruiting|coordinator|manager|lead)|"
    r"(?:program|recruiting|recruitment|talent)\s+(?:manager|lead)\s*[-,:]?\s*intern(?:ship)?s?|"
    r"campus\s+recruit\w*|university\s+recruit\w*|"
    r"early\s+careers?\s+(?:manager|lead|partner|specialist)"
    r")\b",
    re.IGNORECASE,
)

# --- anti-noise exclusions (unpaid, telecalling/BPO, field sales, ambassadors) ---
_NOISE_TITLE_RE = re.compile(
    r"\b("
    r"unpaid|no\s+stipend|zero\s+stipend|without\s+stipend|volunteer|voluntary|honorary|"
    r"telecaller|telecalling|tele[\s-]?calling|telesales|tele[\s-]?sales|telemarketing|"
    r"cold\s+calling|voice\s+process|non[\s-]?voice|\bbpo\b|\bkpo\b|"
    r"call\s+center|call\s+centre|customer\s+support|customer\s+care|chat\s+support|"
    r"helpdesk|process\s+associate|"
    r"field\s+sales|door[\s-]+to[\s-]+door|\bd2d\b|feet\s+on\s+street|foot\s+soldier|"
    r"\bfos\b|direct\s+sales|b2c\s+field|canvassing|store\s+promoter|kiosk|"
    r"field\s+executive|field\s+marketing\s+executive|"
    r"campus\s+ambassador|brand\s+ambassador|student\s+ambassador|"
    r"campus\s+representative|college\s+representative|campus\s+ninja|campus\s+hero|"
    r"campus\s+captain|student\s+partner|"
    r"us\s+it\s+recruiter|bench\s+sales|technical\s+recruiter|it\s+recruiter|"
    r"recruitment\s+consultant"
    r")\b",
    re.IGNORECASE,
)
_NOISE_DESC_RE = re.compile(
    r"\b("
    r"unpaid\s+intern(?:ship)?|unpaid\s+role|this\s+is\s+an\s+unpaid|"
    r"stipend\s*[:\-]?\s*unpaid|no\s+stipend|zero\s+stipend|"
    r"door[\s-]+to[\s-]+door|cold\s+calling|tele[\s-]?calling|telecaller|"
    r"campus\s+ambassador"
    r")\b",
    re.IGNORECASE,
)

# --- tech-role detection (used when role_scope == "tech") --------------------
_INCLUDE_RE = re.compile(
    r"\b("
    r"software|developer|swe|sde|sdet|full[\s-]?stack|front[\s-]?end|back[\s-]?end|"
    r"web developer|web engineer|mobile|ios|android|devops|sre|site reliability|"
    r"infrastructure|platform engineer|platform engineering|distributed systems|"
    r"operating system|compiler|embedded|firmware|cloud|cloud engineer|cloud intern|"
    r"qa|qa engineer|qa intern|quality assurance|automation engineer|automation tester|"
    r"data science|data scientist|data engineer|data analyst|analytics engineer|"
    r"machine learning|ml|deep learning|ai|artificial intelligence|nlp|computer vision|"
    r"research scientist|applied scientist|research engineer|ml engineer|ai engineer|"
    r"genai|generative ai|llm|quantitative developer|quant developer|"
    r"cyber|cybersecurity|appsec|application security|information security|infosec|"
    r"security engineer|security intern|devsecops|computer science|programming"
    r")\b",
    re.IGNORECASE,
)
_EXCLUDE_RE = re.compile(
    r"\b("
    r"mechanical|aerospace|aeronautical|astrodynamics|aerodynamic|propulsion|avionics|"
    r"guidance|navigation|gnc|naval|civil engineer|chemical|chemistry|chemist|"
    r"biology|biological|materials|structural|thermal|fluid|manufacturing|"
    r"industrial engineer|electrical|fpga|asic|pcb|analog|photonics|optical|"
    r"hardware|physical design|silicon|semiconductor|vlsi|rtl|"
    r"recruit|recruiting|recruiter|sales|account executive|account manager|"
    r"account management|marketing|marketer|unpaid|"
    r"campus ambassador|content writer|content writing|seo|digital marketing|telecaller|"
    r"subject matter expert|sme|business development|bda|lead generation|"
    r"legal|counsel|accounting|human resources|people operations|people team|talent|"
    r"communications|supply chain|product design|product designer|"
    r"product manager|product management|ux design|graphic design|industrial design|"
    r"phd|ph\.d|doctoral|mba|bba|bcom|b\.com|chartered accountant|ca"
    r")\b",
    re.IGNORECASE,
)

# --- MBA-role detection (used when role_scope == "mba") ----------------------
# Covers all 9 MBA domains: Consulting & Strategy, Finance & Markets,
# Product Management, Marketing & Brand, Sales & Growth, Operations & Supply Chain,
# HR & People, General Management, Business Analytics.
_MBA_INCLUDE_RE = re.compile(
    r"\b("
    r"mba|pgdm|pgp|pgpm|b[\s-]?school|management\s+trainee|leadership\s+program|"
    r"leadership\s+trainee|summer\s+associate|summer\s+analyst|summer\s+trainee|"
    r"summer\s+intern|live\s+project|general\s+management|tas|"
    r"consulting|consultant|strategy|strategic|advisory|chief\s+of\s+staff|"
    r"founder'?s\s+office|ceo'?s?\s+office|transformation|due\s+diligence|"
    r"mergers|m&a|market\s+intelligence|industry\s+research|"
    r"finance|financial|investment\s+banking|private\s+equity|venture\s+capital|"
    r"equity\s+research|asset\s+management|wealth\s+management|portfolio|"
    r"treasury|corporate\s+finance|fp&a|fpa|valuation|credit|risk\s+management|"
    r"risk\s+analyst|capital\s+markets|global\s+markets|commercial\s+banking|"
    r"corporate\s+banking|fintech|underwriting|tax|audit|"
    r"product\s+manager|product\s+management|\bapm\b|associate\s+product|"
    r"product\s+intern|product\s+strategy|product\s+ops|product\s+operations|"
    r"product\s+owner|digital\s+product|"
    r"marketing|brand|branding|brand\s+manager|assistant\s+brand\s+manager|"
    r"category\s+manager|category\s+management|merchandising|trade\s+marketing|"
    r"shopper\s+marketing|digital\s+marketing|performance\s+marketing|"
    r"growth\s+marketing|product\s+marketing|consumer\s+insights|market\s+research|"
    r"lifecycle\s+marketing|public\s+relations|\bcrm\b|communications|"
    r"sales|business\s+development|b2b|enterprise\s+sales|account\s+manager|"
    r"account\s+management|key\s+account|key\s+accounts|client\s+servicing|"
    r"client\s+partner|partnerships|alliances|revenue|growth|gtm|go[\s-]+to[\s-]+market|"
    r"commercial|channel\s+sales|inside\s+sales|sales\s+strategy|sales\s+operations|"
    r"presales|pre[\s-]+sales|"
    r"operations|supply\s+chain|logistics|procurement|sourcing|vendor\s+management|"
    r"inventory|demand\s+planning|fulfillment|fulfilment|warehouse|distribution|"
    r"manufacturing\s+operations|lean|six\s+sigma|process\s+excellence|"
    r"program\s+manage\w*|project\s+manage\w*|service\s+delivery|business\s+operations|"
    r"human\s+resources|\bhr\b|hrbp|talent\s+acquisition|talent\s+management|"
    r"people\s+operations|people\s+partner|people\s+team|learning\s+and\s+development|"
    r"l&d|organizational\s+development|compensation|rewards|employee\s+engagement|"
    r"employer\s+branding|workforce|"
    r"business\s+analyst|business\s+analytics|data\s+analyst|analytics|"
    r"product\s+analyst|strategy\s+analyst|marketing\s+analyst|pricing\s+analyst|"
    r"revenue\s+analyst|operations\s+analyst|decision\s+science|"
    r"business\s+intelligence|insights\s+analyst"
    r")\b",
    re.IGNORECASE,
)

# Pure engineering / coding / hardware / clinical / creative-only roles excluded
# in MBA scope. Does NOT block "Technical Product Manager Intern" or "IT Consulting".
_MBA_EXCLUDE_RE = re.compile(
    r"\b("
    r"software\s+engineer\w*|software\s+develop\w*|swe|sde|sdet|"
    r"full[\s-]?stack|front[\s-]?end|back[\s-]?end|web\s+developer|"
    r"mobile\s+developer|ios\s+developer|android\s+developer|"
    r"devops|sre|site\s+reliability|cloud\s+engineer|platform\s+engineer|"
    r"qa\s+engineer|qa\s+tester|quality\s+assurance\s+engineer|automation\s+tester|"
    r"data\s+scientist|data\s+engineer|ml\s+engineer|ai\s+engineer|"
    r"machine\s+learning\s+engineer|deep\s+learning|computer\s+vision|"
    r"research\s+scientist|applied\s+scientist|quantitative\s+developer|quant\s+developer|"
    r"security\s+engineer|cybersecurity|appsec|infosec|devsecops|"
    r"embedded|firmware|vlsi|rtl|asic|fpga|pcb|semiconductor|silicon|"
    r"mechanical\s+engineer\w*|civil\s+engineer\w*|electrical\s+engineer\w*|"
    r"chemical\s+engineer\w*|aerospace|aeronautical|avionics|robotics\s+engineer\w*|"
    r"biotech|pharmacist|nurse|medical\s+officer|clinical|"
    r"graphic\s+design\w*|interior\s+design\w*|fashion\s+design\w*|architect\w*|"
    r"ui/ux|ux\s+design\w*|product\s+design\w*|"
    r"video\s+editor|3d\s+artist|animator|content\s+writ\w*|copywrit\w*|"
    r"phd|ph\.d|doctoral|postdoc|post[\s-]?doc|"
    r"ca\s+industrial\s+trainee|industrial\s+trainee|articleship|ca\s+intern|chartered\s+accountant|"
    r"b\.?tech|b\.?e\.?|m\.?tech"
    r")\b",
    re.IGNORECASE,
)

# --- season detection --------------------------------------------------------
_YEAR_RE = re.compile(r"\b(20\d\d)\b")
# "Summer '27" / "SWE Intern '27": two-digit years behind an apostrophe.
_SHORT_YEAR_RE = re.compile(r"['’](\d{2})\b")
# A graduation year in a title ("Class of 2027", "Graduating 2027") names the
# student, not the internship cycle — those years must not bucket the role.
_TITLE_GRAD_RE = re.compile(
    r"\b(?:class\s+of|grad(?:uating|uation)?(?:\s+(?:date|year))?:?(?:\s+in)?)\s+['’]?(?:20)?\d{2}\b",
    re.IGNORECASE,
)
_ROLLING_TITLE_RE = re.compile(
    r"\b(live\s+project|rolling|off[\s-]?cycle)\b",
    re.IGNORECASE,
)
_LONG_DURATION_RE = re.compile(
    r"\b("
    r"6[\s-]*months?|six[\s-]+months?|"
    r"jan(?:uary)?\s*[-–—to]+\s*jun(?:e)?|"
    r"immediate\s+join(?:er|ing)s?|"
    r"full[\s-]?time\s+intern(?:ship)?s?"
    r")\b",
    re.IGNORECASE,
)
_STIPEND_NUM_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)")


def detect_duration(title: str, season: str = "", description: str = "") -> str:
    """Tag role duration: '6-Mo / Immediate', 'Rolling / Live Project', or 'Summer SIP'."""
    if title and _LONG_DURATION_RE.search(title):
        return "6-Mo / Immediate"
    if description and re.search(
        r"\b(duration\s*[:\-]?\s*6\s*months?|6[\s-]*month\s+(?:internship|co-op)|jan(?:uary)?\s*[-–—to]+\s*jun(?:e)?\s*20\d\d)\b",
        description,
        re.I,
    ):
        return "6-Mo / Immediate"
    if season == "Rolling / Live Project" or is_rolling_title(title):
        return "Rolling / Live Project"
    return "Summer SIP"


def stipend_meets_floor(stipend_text: str | None, min_monthly_inr: int = 25000) -> bool:
    """Drop portal listings that explicitly state an INR stipend below min_monthly_inr.

    Roles with unstated pay (None / empty / non-INR) return True so unstated
    MNC / ATS Direct postings are always preserved.
    """
    if not stipend_text:
        return True
    s = str(stipend_text).strip()
    if not s:
        return True
    low = s.lower()
    if any(bad in low for bad in ("unpaid", "no stipend", "zero stipend")):
        return False
    # Only judge explicit INR amounts (₹ / rs / inr / lpa / k/mo)
    if not any(tok in low for tok in ("₹", "rs", "inr", "lpa", "/mo", "month", "annual", "total", "lump")):
        return True
    if "$" in s or "usd" in low:
        return True

    raw_nums = _STIPEND_NUM_RE.findall(s)
    if not raw_nums:
        return True
    vals = []
    for n in raw_nums:
        val = float(n.replace(",", ""))
        # Handle "25k" / "1.2L"
        if re.search(rf"{re.escape(n)}\s*k\b", low):
            val *= 1000
        elif re.search(rf"{re.escape(n)}\s*(?:l|lac|lakh|lakhs)\b", low):
            val *= 100000
        vals.append(val)
    hi = max(vals)
    lo = min(vals)

    if "lpa" in low:
        return hi * 100000 >= min_monthly_inr * 12
    if any(tok in low for tok in ("annual", "year", "yr")):
        return hi >= min_monthly_inr * 12
    if "week" in low:
        return hi >= (min_monthly_inr / 4)
    if any(tok in low for tok in ("total", "lump", "fixed", "project")):
        return hi >= min_monthly_inr * 2
    # Monthly
    return hi >= min_monthly_inr and (len(vals) == 1 or lo >= min_monthly_inr * 0.6)


def is_noise(title: str, description: str = "", stipend: str | None = None) -> bool:
    """Reject unpaid roles, telecalling/BPO, field sales, and campus ambassador gigs."""
    if title and _NOISE_TITLE_RE.search(title):
        return True
    if stipend and re.search(r"\b(unpaid|no\s+stipend|zero)\b", str(stipend), re.I):
        return True
    if description and _NOISE_DESC_RE.search(description):
        return True
    return False


def is_internship(title: str, description: str = "") -> bool:
    if not title:
        return False
    if _HARD_SENIOR_RE.search(title):
        return False
    if _RECRUITER_ADMIN_RE.search(title):
        return False
    # Management Trainee / Leadership Program route to FP unless intern/summer is explicit.
    if _MT_LP_RE.search(title):
        if _EXPLICIT_INTERN_TITLE_RE.search(title):
            return True
        if description and _EXPLICIT_INTERN_DESC_RE.search(description):
            return True
        return False
    return bool(_INTERN_RE.search(title))


def is_tech(title: str) -> bool:
    """Keep software/data/ML/security roles; reject hardware/mech/non-tech."""
    if _EXCLUDE_RE.search(title):
        return False
    return bool(_INCLUDE_RE.search(title))


def is_mba(title: str, description: str = "", stipend: str | None = None) -> bool:
    """Keep MBA-relevant internships / MT roles across 9 domains; drop noise & pure SWE."""
    if is_noise(title, description=description, stipend=stipend):
        return False
    if _MBA_EXCLUDE_RE.search(title):
        return False
    return bool(_MBA_INCLUDE_RE.search(title))


def has_senior_experience(text: str) -> bool:
    """True when text states a 4+ year experience requirement."""
    return bool(text and _FP_SENIOR_EXP_RE.search(text))


def ctc_meets_floor(
    pay_text: str | None,
    min_lpa: float = 10.0,
    ctc_max_lpa: float | None = None,
) -> bool:
    """Drop portal FP listings whose stated CTC is explicitly below min_lpa.

    Unstated ATS Direct roles return True.
    """
    from . import skills  # local import to avoid cycles

    if ctc_max_lpa is not None:
        return ctc_max_lpa >= min_lpa
    if not pay_text:
        return True
    s = str(pay_text).strip()
    if not s:
        return True
    _, hi, _ = skills.parse_ctc_lpa(s)
    if hi is not None:
        return hi >= min_lpa
    low = s.lower()
    if any(tok in low for tok in ("/mo", "month", "stipend")):
        return stipend_meets_floor(s, min_monthly_inr=int(round((min_lpa * 100000) / 12)))
    return True


def classify_track(
    title_or_job,
    description: str = "",
    experience: str = "",
    salary: str = "",
    stipend: str = "",
    role_scope: str = "mba",
) -> str | None:
    """Classify a posting as 'SIP', 'FP', or None (rejected).

    Accepts either a Job/dict or a title string plus optional metadata fields.
    """
    if not isinstance(title_or_job, str):
        title = getattr(title_or_job, "title", None) or (
            title_or_job.get("title", "") if isinstance(title_or_job, dict) else ""
        )
        description = description or (
            getattr(title_or_job, "description", None)
            or (title_or_job.get("description", "") if isinstance(title_or_job, dict) else "")
            or ""
        )
        experience = experience or (
            getattr(title_or_job, "experience", None)
            or (title_or_job.get("experience", "") if isinstance(title_or_job, dict) else "")
            or ""
        )
        salary = salary or (
            getattr(title_or_job, "salary", None)
            or (title_or_job.get("salary", "") if isinstance(title_or_job, dict) else "")
            or ""
        )
        stipend = stipend or (
            getattr(title_or_job, "stipend", None)
            or (title_or_job.get("stipend", "") if isinstance(title_or_job, dict) else "")
            or ""
        )
    else:
        title = title_or_job

    title = (title or "").strip()
    if not title:
        return None
    if _RECRUITER_ADMIN_RE.search(title):
        return None
    if is_noise(title, description=description, stipend=stipend or salary):
        return None
    if role_scope == "tech":
        return "SIP" if (is_internship(title, description) and is_tech(title)) else None

    if _MBA_EXCLUDE_RE.search(title):
        return None

    # 1) Summer Internship / Live Project / Co-op / explicit intern
    if is_internship(title, description):
        if _MBA_INCLUDE_RE.search(title):
            return "SIP"
        return None

    # 2) MBA Final Placement / Early-Career Full-Time role (0-3 yrs)
    if _HARD_SENIOR_RE.search(title) or _FP_SENIOR_RE.search(title):
        return None
    exp_blob = " ".join(part for part in (title, experience, description[:2500]) if part)
    if has_senior_experience(exp_blob):
        return None
    if _FP_LEVEL_II_RE.search(title) and not _FP_EARLY_SIGNAL_RE.search(exp_blob):
        return None
    if not _MBA_INCLUDE_RE.search(title):
        return None
    pos_blob = " ".join(part for part in (title, experience, description[:2000]) if part)
    if not _FP_POSITIVE_RE.search(pos_blob):
        return None
    return "FP"


def is_rolling_title(title: str) -> bool:
    """True for live projects / MT / rolling roles without an explicit term."""
    return bool(title and _ROLLING_TITLE_RE.search(title))


_CYCLE_RE = re.compile(r"(Summer|Fall|Spring|Winter)\s+(\d{4})", re.IGNORECASE)


def is_cycle_label(value) -> bool:
    """True for a well-formed "<Term> <Year>" label (tracked or not)."""
    return bool(value) and bool(_CYCLE_RE.fullmatch(str(value).strip()))


def states_explicit_year(title: str) -> bool:
    """True when the title names a year (graduation years don't count).

    Used as a hard stop: when detect_season refused a year-stating title, that
    year is off-cycle — the role must not be rescued by a sticky stored season
    or a posting-date inference ("Summer 2026 Intern" stays out, period).
    """
    scannable = _TITLE_GRAD_RE.sub(" ", title)
    return bool(_YEAR_RE.search(scannable) or _SHORT_YEAR_RE.search(scannable))


def detect_season(title: str, cycles=("Summer 2027", "Fall 2026"), *_ignored) -> str | None:
    """Bucket a title into a cycle ONLY if the year is explicit in the title.

    This is strict on purpose: a role must actually state its year (e.g. "2027"
    or "Fall 2026"). Titles with no year fall through to `infer_season`, which
    reasons from the posting date instead and marks the result as inferred —
    a stated year always wins over an inference.

    Examples (cycles = Summer 2027, Fall 2026):
      "Software Engineer Intern, Summer 2027"  -> "Summer 2027"
      "2027 Software Engineer Intern"          -> "Summer 2027"  (year explicit)
      "Fall 2026 Data Science Intern"          -> "Fall 2026"
      "Software Engineer Intern"               -> None  (no year -> drop)
      "Summer 2026 Intern"                     -> None  (past -> drop)
      "Fall 2027 Intern"                       -> None  (cycle not tracked)
    """
    parsed = []  # (term, year, label)
    for label in cycles:
        m = _CYCLE_RE.match(label.strip())
        if m:
            parsed.append((m.group(1).capitalize(), m.group(2), label))

    scannable = _TITLE_GRAD_RE.sub(" ", title)  # drop graduation-year phrases
    years = set(_YEAR_RE.findall(scannable))
    years |= {f"20{d}" for d in _SHORT_YEAR_RE.findall(scannable)}
    if not years:
        return None  # no explicit year in the title -> drop

    t = title.lower()
    if "summer" in t:
        term = "Summer"
    elif "fall" in t or "autumn" in t:
        term = "Fall"
    elif "spring" in t:
        term = "Spring"
    elif "winter" in t:
        term = "Winter"
    else:
        term = None

    # 1) exact term + year match (e.g. "Summer 2027")
    for cterm, cyear, label in parsed:
        if cyear in years and term == cterm:
            return label
    # 2) year matches a tracked cycle and the title has no conflicting term
    #    (e.g. "2027 Software Engineer Intern" -> the 2027 cycle)
    for _cterm, cyear, label in parsed:
        if cyear in years and term is None:
            return label
    # year stated but term conflicts (e.g. "Fall 2027") -> not a tracked cycle
    return None


# For yearless titles: the month a term's recruiting rolls over to next year.
# Posting month <= rollover -> that term THIS year is still the plausible target;
# after it -> companies are hiring for the term NEXT year. ("Summer Intern"
# posted in March means this summer; posted in July it means next summer.)
_TERM_ROLLOVER_MONTH = {"Summer": 4, "Fall": 8, "Spring": 2, "Winter": 10}


def infer_season(
    title: str,
    posted_at: str | None,
    cycles=("Summer 2027", "Fall 2026"),
    max_age_days: int = 45,
    now: datetime | None = None,
) -> str | None:
    """Best-effort cycle for a title with NO explicit year, from its posting date.

    `detect_season` stays strict (a stated year always wins and never lands
    here). This handles the measured majority of real postings whose titles
    just say "Software Engineer Intern": a role *posted recently* is recruiting
    for the next upcoming cycle of its term (default term: Summer, the dominant
    intern cycle). Recency is what makes the guess sound, so postings older
    than `max_age_days` — evergreen/stale listings — are never inferred.

    Returns a tracked cycle label, or None (leave the role dropped).
    """
    if states_explicit_year(title):
        # The title states a year and detect_season still refused it — that's
        # an explicit OFF-cycle role ("Summer 2026 Intern"). Guessing a cycle
        # from the posting date would override what the company wrote.
        return None
    now = now or datetime.now(UTC)
    
    if not posted_at:
        # For scrapers that can't easily extract a precise date (LinkedIn, Naukri, etc.),
        # assume the posting is fresh since it is currently actively listed.
        posted = now
    else:
        try:
            posted = datetime.strptime(posted_at[:10], "%Y-%m-%d").replace(tzinfo=UTC)
            age_days = (now - posted).days
            if not (-1 <= age_days <= max_age_days):  # -1 tolerates feed timezone skew
                return None
        except ValueError:
            posted = now

    t = title.lower()
    if "summer" in t:
        term = "Summer"
    elif "fall" in t or "autumn" in t:
        term = "Fall"
    elif "spring" in t:
        term = "Spring"
    elif "winter" in t:
        term = "Winter"
    else:
        term = "Summer"

    year = posted.year if posted.month <= _TERM_ROLLOVER_MONTH[term] else posted.year + 1
    label = f"{term} {year}"
    return label if label in cycles else None


# --- season stated in posting TEXT (verifies date-inferred cycles) ------------
_TEXT_CYCLE_RE = re.compile(r"\b(summer|fall|autumn|winter|spring)\s+(?:of\s+)?(20\d\d)\b", re.I)
# "start date July 2026" / "June 8, 2027 through August 2027": a month+year is
# as good as a stated term once mapped through the calendar.
_TEXT_MONTH_RE = re.compile(
    r"\b(january|february|march|april|may|june|july|august|september|october|"
    r"november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\.?\s+"
    r"(?:\d{1,2}(?:st|nd|rd|th)?,?\s+)?(20\d\d)\b",
    re.I,
)
_MONTH_NUM = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}
_MONTH_TERM = {
    1: "Winter",
    2: "Winter",
    3: "Spring",
    4: "Spring",
    5: "Summer",
    6: "Summer",
    7: "Summer",
    8: "Summer",
    9: "Fall",
    10: "Fall",
    11: "Fall",
    12: "Winter",
}
_INTERNISH_RE = re.compile(
    r"\b(intern(?:ship)?s?|co[\s-]?op|start\s+date|program|term|semester)\b", re.I
)
# A date in these contexts describes the candidate or the company, not the
# internship cycle ("graduating in December 2027", "founded in November 2014").
# Same-sentence only: a period/!/?/; between the keyword and the date resets it.
_NOT_CYCLE_BACK_RE = re.compile(
    r"\b(?:graduat\w*|class\s+of|degree|diploma|founded|established|commencement)\b[^.!?;]*$",
    re.I,
)


def season_from_text(text: str, near: int = 90, now: datetime | None = None) -> str | None:
    """The cycle a posting's own text states, or None.

    Precision-first, mirroring detect_season's ethos. A mention counts only when
    ALL of these hold, and a verdict is returned only when every counted mention
    agrees — a posting listing several terms (grad-window boilerplate) never
    overrides the date inference:

      - "<term> <year>" or "<month> [day,] <year>" (month mapped via calendar)
      - internship-ish words within `near` characters (skips stray dates)
      - the year is plausible for a live posting (this year .. +2), which kills
        "founded in November 2014"-style company history
      - the same sentence doesn't frame it as a graduation/company date
        ("graduating in December 2027" is the candidate, not the cycle)
    """
    if not text:
        return None
    now = now or datetime.now(UTC)
    year_lo, year_hi = now.year, now.year + 2

    def _counted(m: re.Match, label: str, year: int) -> str | None:
        if not (year_lo <= year <= year_hi):
            return None
        lo = max(0, m.start() - near)
        if not _INTERNISH_RE.search(text[lo : m.end() + near]):
            return None
        if _NOT_CYCLE_BACK_RE.search(text[lo : m.start()]):
            return None
        return label

    labels = set()
    for m in _TEXT_CYCLE_RE.finditer(text):
        term = m.group(1).capitalize()
        term = "Fall" if term == "Autumn" else term
        label = _counted(m, f"{term} {m.group(2)}", int(m.group(2)))
        if label:
            labels.add(label)
    for m in _TEXT_MONTH_RE.finditer(text):
        term = _MONTH_TERM[_MONTH_NUM[m.group(1).lower().rstrip(".")]]
        label = _counted(m, f"{term} {m.group(2)}", int(m.group(2)))
        if label:
            labels.add(label)
    return labels.pop() if len(labels) == 1 else None


def detect_season_from_description(
    text: str, cycles=("Summer 2027", "Fall 2026"), now: datetime | None = None
) -> str | None:
    """Extract explicit season/cycle from job description when missing in title."""
    if not text:
        return None
    # 1. Try strict season_from_text (matches "<term> <year>" or "<month> <year>")
    season = season_from_text(text, now=now)
    if season and season in cycles:
        return season

    # 2. Check for explicit cycle mentions (e.g. "Summer 2027", "Fall 2026", "2027 Intern")
    text_clean = _TITLE_GRAD_RE.sub(" ", text)  # drop "graduating in 2027"
    for label in cycles:
        if re.search(r"\b" + re.escape(label) + r"\b", text_clean, re.I):
            return label
        m = _CYCLE_RE.match(label.strip())
        if m:
            cyear = m.group(2)
            # Year near intern/internship
            if re.search(r"\b" + cyear + r"\b.{0,40}\b(intern|internship|co-op)\b", text_clean, re.I):
                return label
            if re.search(r"\b(intern|internship|co-op)\b.{0,40}\b" + cyear + r"\b", text_clean, re.I):
                return label
    return None


# --- location: US / Canada detection -----------------------------------------
# Full state/province names are matched case-insensitively; the 2-letter codes
# are matched case-SENSITIVELY (uppercase) so "OR"/"IN" don't match the words
# "or"/"in" inside a city name.
_US_STATES = [
    "alabama",
    "alaska",
    "arizona",
    "arkansas",
    "california",
    "colorado",
    "connecticut",
    "delaware",
    "florida",
    "georgia",
    "hawaii",
    "idaho",
    "illinois",
    "indiana",
    "iowa",
    "kansas",
    "kentucky",
    "louisiana",
    "maine",
    "maryland",
    "massachusetts",
    "michigan",
    "minnesota",
    "mississippi",
    "missouri",
    "montana",
    "nebraska",
    "nevada",
    "new hampshire",
    "new jersey",
    "new mexico",
    "new york",
    "north carolina",
    "north dakota",
    "ohio",
    "oklahoma",
    "oregon",
    "pennsylvania",
    "rhode island",
    "south carolina",
    "south dakota",
    "tennessee",
    "texas",
    "utah",
    "vermont",
    "virginia",
    "washington",
    "west virginia",
    "wisconsin",
    "wyoming",
    "district of columbia",
]
_CA_PROVINCES = [
    "ontario",
    "quebec",
    "british columbia",
    "alberta",
    "manitoba",
    "saskatchewan",
    "nova scotia",
    "new brunswick",
    "newfoundland",
    "labrador",
    "prince edward island",
    "yukon",
    "northwest territories",
    "nunavut",
]
_US_CODES = [
    "AL",
    "AK",
    "AZ",
    "AR",
    "CA",
    "CO",
    "CT",
    "DE",
    "FL",
    "GA",
    "HI",
    "ID",
    "IL",
    "IN",
    "IA",
    "KS",
    "KY",
    "LA",
    "ME",
    "MD",
    "MA",
    "MI",
    "MN",
    "MS",
    "MO",
    "MT",
    "NE",
    "NV",
    "NH",
    "NJ",
    "NM",
    "NY",
    "NC",
    "ND",
    "OH",
    "OK",
    "OR",
    "PA",
    "RI",
    "SC",
    "SD",
    "TN",
    "TX",
    "UT",
    "VT",
    "VA",
    "WA",
    "WV",
    "WI",
    "WY",
    "DC",
    "US",
    "USA",
]
_CA_CODES = ["ON", "QC", "BC", "AB", "MB", "SK", "NS", "NB", "NL", "PE", "YT", "NT", "NU"]

_US_COUNTRY = (
    "united states",
    "u.s.a",
    "u.s.",
    "u.s",
    "usa",
    "america",
    "nationwide",
    "north america",
    "namer",
    "noram",
)
_CA_COUNTRY = ("canada", "canadian")
# "Latin America" / "South America" must not read as the US ("america" token).
_AMERICA_NOT_US_RE = re.compile(r"\b(?:south|latin|central)\s+america")

# Countries that appear in ATS location strings and must never read as US, even
# when a state-code lookalike sits next to them ("IN - Bangalore, India" is not
# Indiana). An explicit US token still wins for multi-country strings.
_NON_US_COUNTRIES = (
    "india",
    "united kingdom",
    "germany",
    "france",
    "poland",
    "ireland",
    "netherlands",
    "spain",
    "italy",
    "portugal",
    "romania",
    "hungary",
    "czech",
    "slovakia",
    "sweden",
    "switzerland",
    "belgium",
    "austria",
    "denmark",
    "norway",
    "finland",
    "greece",
    "turkey",
    "israel",
    "united arab emirates",
    "saudi arabia",
    "qatar",
    "egypt",
    "nigeria",
    "kenya",
    "south africa",
    "brazil",
    "mexico",
    "argentina",
    "colombia",
    "chile",
    "peru",
    "costa rica",
    "japan",
    "china",
    "singapore",
    "korea",
    "taiwan",
    "hong kong",
    "philippines",
    "indonesia",
    "vietnam",
    "thailand",
    "malaysia",
    "pakistan",
    "bangladesh",
    "sri lanka",
    "australia",
    "new zealand",
    "uk",
    "england",
    "scotland",
    "wales",
)
_NON_US_RE = re.compile(r"\b(" + "|".join(re.escape(c) for c in _NON_US_COUNTRIES) + r")\b")

_FOREIGN_COUNTRIES_LIST = [
    c for c in _NON_US_COUNTRIES if c not in ("india", "bharat")
] + [
    "uk", "england", "scotland", "wales", "canada", "canadian",
    "ukraine", "puerto rico", "russia", "belarus",
    # Major non-India cities that frequently appear in ATS location strings without country name
    "london", "manchester", "edinburgh", "dublin", "paris", "lyon",
    "amsterdam", "rotterdam", "berlin", "munich", "frankfurt", "hamburg",
    "zurich", "geneva", "basel", "madrid", "barcelona", "milan", "rome",
    "brussels", "vienna", "warsaw", "prague", "budapest", "bucharest",
    "stockholm", "copenhagen", "oslo", "helsinki", "lisbon", "athens",
    "istanbul", "tel aviv", "dubai", "abu dhabi", "riyadh", "doha",
    "tokyo", "osaka", "seoul", "shanghai", "beijing", "shenzhen",
    "taipei", "bangkok", "kuala lumpur", "jakarta", "manila", "ho chi minh",
    "hanoi", "toronto", "vancouver", "montreal", "ottawa", "calgary",
    "sydney", "melbourne", "brisbane", "auckland", "johannesburg",
    "cape town", "nairobi", "cairo", "lagos", "sao paulo", "mexico city",
    "bogota", "buenos aires", "santiago",
]
_FOREIGN_COUNTRY_RE = re.compile(r"\b(" + "|".join(re.escape(c) for c in _FOREIGN_COUNTRIES_LIST) + r")\b", re.IGNORECASE)

_US_MAJOR_CITIES = [
    "san francisco", "palo alto", "mountain view", "sunnyvale", "san jose",
    "santa clara", "cupertino", "redwood city", "fremont", "oakland", "berkeley",
    "seattle", "bellevue", "redmond", "new york", "nyc", "manhattan", "brooklyn",
    "boston", "cambridge", "chicago", "austin", "dallas", "houston", "los angeles",
    "san diego", "denver", "boulder", "atlanta", "pittsburgh", "philadelphia",
    "indianapolis", "minneapolis", "raleigh", "charlotte", "durham", "portland",
    "salt lake city", "phoenix", "tempe", "detroit", "columbus", "washington dc",
]
_US_CITY_RE = re.compile(r"\b(" + "|".join(re.escape(c) for c in _US_MAJOR_CITIES) + r")\b", re.IGNORECASE)

_US_NAME_RE = re.compile(
    r"\b(" + "|".join(re.escape(n) for n in _US_STATES) + r")\b", re.IGNORECASE
)
_CA_NAME_RE = re.compile(
    r"\b(" + "|".join(re.escape(n) for n in _CA_PROVINCES) + r")\b", re.IGNORECASE
)
# case-sensitive; (?!-) avoids matching country-style prefixes like "DE-Berlin"
# (Germany) as the US state code DE (Delaware).
_US_CODE_RE = re.compile(r"\b(" + "|".join(_US_CODES) + r")\b(?!-)")
_US_PREFIX_RE = re.compile(r"\b(US|USA|U\.S\.?)\s*[-/|]\s*(?:Remote|Hybrid|[A-Za-z]+)", re.I)
_CA_CODE_RE = re.compile(r"\b(" + "|".join(_CA_CODES) + r")\b(?!-)")


def is_united_states(location: str) -> bool:
    if not location:
        return False
    if _US_PREFIX_RE.search(location):
        return True
    low = location.lower()
    stripped = _AMERICA_NOT_US_RE.sub(" ", low)
    if any(token in stripped for token in _US_COUNTRY):
        return True
    if _NON_US_RE.search(low):
        return False  # a named foreign country outranks state-name/code guesses
    if _US_CITY_RE.search(low):
        return True  # major US tech cities: San Francisco, Palo Alto, etc.
    if _US_NAME_RE.search(low):
        return True  # full state names first: "Ontario, California" IS the US
    if any(token in low for token in _CA_COUNTRY) or _CA_NAME_RE.search(low):
        # An unambiguous Canada signal vetoes state-CODE lookalikes:
        # "Milton, Ontario, CA" is Canada, not the California code.
        return False
    if _US_CODE_RE.search(location):
        return True
    return False


def is_foreign_country(location: str) -> bool:
    """True when location mentions a specific foreign country (not India)."""
    if not location:
        return False
    low = location.lower()
    if is_india(low):
        return False
    return bool(_FOREIGN_COUNTRY_RE.search(low))


def is_canada(location: str) -> bool:
    if not location:
        return False
    low = location.lower()
    if any(token in low for token in _CA_COUNTRY):
        return True
    if _CA_NAME_RE.search(low):
        return True
    if _CA_CODE_RE.search(location):
        return True
    return False


def is_us_or_canada(location: str) -> bool:
    return is_united_states(location) or is_canada(location)


# --- location: India detection ------------------------------------------------
_INDIA_COUNTRY_RE = re.compile(r"\b(?:india|bharat)\b", re.IGNORECASE)
_INDIA_CITIES = [
    "bangalore",
    "bengaluru",
    "hyderabad",
    "mumbai",
    "pune",
    "delhi",
    "new delhi",
    "gurgaon",
    "gurugram",
    "noida",
    "chennai",
    "kolkata",
    "ahmedabad",
    "jaipur",
    "lucknow",
    "chandigarh",
    "indore",
    "kochi",
    "coimbatore",
    "thiruvananthapuram",
    "trivandrum",
    "nagpur",
    "bhopal",
    "visakhapatnam",
    "vizag",
    "mysore",
    "mysuru",
    "mangalore",
    "mangaluru",
    "vadodara",
    "surat",
    "goa",
    "patna",
    "ranchi",
    "bhubaneswar",
    "dehradun",
    "agra",
    "varanasi",
    "amritsar",
    "ludhiana",
    "greater noida",
    "faridabad",
    "ghaziabad",
    "navi mumbai",
    "thane",
    "mohali",
    "panchkula",
]
_INDIA_STATES = [
    "karnataka",
    "telangana",
    "maharashtra",
    "tamil nadu",
    "andhra pradesh",
    "west bengal",
    "gujarat",
    "rajasthan",
    "uttar pradesh",
    "madhya pradesh",
    "haryana",
    "kerala",
    "punjab",
    "odisha",
    "jharkhand",
    "uttarakhand",
    "goa",
    "assam",
    "himachal pradesh",
    "chhattisgarh",
    "bihar",
]
_INDIA_CITY_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c in _INDIA_CITIES) + r")\b", re.IGNORECASE
)
_INDIA_STATE_RE = re.compile(
    r"\b(" + "|".join(re.escape(s) for s in _INDIA_STATES) + r")\b", re.IGNORECASE
)


_INDIA_STATE_CODE_RE = re.compile(
    r"\b(KA|MH|TS|TN|DL|HR|GJ|UP|WB|AP|PB|KL|RJ|MP|OD|JH|UT|GA|AS|CH)\s*,\s*(IN|India|IND)\b",
    re.IGNORECASE,
)


def is_india(location: str) -> bool:
    """True when the location string points to India."""
    if not location:
        return False
    if _INDIA_COUNTRY_RE.search(location):
        return True
    low = location.lower()
    if _INDIA_CITY_RE.search(low):
        return True
    if _INDIA_STATE_RE.search(low):
        return True
    if _INDIA_STATE_CODE_RE.search(location):
        return True
    return False


# --- remote / hybrid detection -----------------------------------------------
_REMOTE_RE = re.compile(
    r"\b(remote|work\s+from\s+home|wfh|anywhere|distributed|virtual)\b",
    re.IGNORECASE,
)
_HYBRID_RE = re.compile(
    r"\b(hybrid|flexible\s+location|partly\s+remote)\b",
    re.IGNORECASE,
)


def is_remote_or_hybrid(location: str) -> bool:
    """True when the location suggests remote or hybrid work."""
    if not location:
        return False
    return bool(_REMOTE_RE.search(location) or _HYBRID_RE.search(location))


def region_ok(
    location: str,
    want_us: bool,
    want_canada: bool,
    want_india: bool = False,
    want_remote: bool = False,
    source: str | None = None,
) -> bool:
    """True if the location matches one of the wanted regions.

    `source` is accepted and unused: callers pass the ATS that produced the
    role, and it is the natural hook for a future per-board trust policy
    (e.g. "only trust a bare Remote from an aggregator that is India-scoped").
    """
    if not location:
        return False

    # If user strictly doesn't want US/Canada, reject jobs localized there.
    # Checks full states, abbreviations, and major US tech cities.
    if not want_us and is_united_states(location):
        return False
    if not want_canada and is_canada(location):
        return False

    # Option A: Strict foreign country veto.
    # If location is in a specific foreign country (Poland, UK, Hungary, etc.),
    # reject even if it says "Remote".
    if not want_us and not want_canada and is_foreign_country(location):
        return False

    if want_us and is_united_states(location):
        return True
    if want_canada and is_canada(location):
        return True
    if want_india and is_india(location):
        return True

    # Remote. `regions` listing "Remote" is an explicit request for remote
    # roles, so a bare "Remote"/"Hybrid" qualifies on its own — most such
    # postings are open to applicants in India, and refusing them all cost
    # this project two thirds of its own README (134 open roles -> 21).
    #
    # The veto above still applies, so "Remote - Berlin, Germany" is rejected
    # while "Remote" and "Remote (APAC)" are kept.
    if want_remote and is_remote_or_hybrid(location):
        return True

    return False


# --- category tagging (first match wins; order = specific before generic) -----
_TECH_CATEGORY_PATTERNS = [
    ("Quant", re.compile(r"\b(quant|quantitative|trading|trader)\b", re.IGNORECASE)),
    (
        "Data & ML/AI",
        re.compile(
            r"\b(data|machine learning|\bml\b|\bai\b|artificial intelligence|"
            r"deep learning|nlp|computer vision|research scientist|"
            r"applied scientist|analytics)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Hardware",
        re.compile(
            r"\b(hardware|electrical|firmware|asic|fpga|robotics|mechanical|"
            r"chip|silicon|manufacturing|industrial|analog|photonics|optical)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Software",
        re.compile(
            r"\b(software|developer|swe|backend|frontend|full[\s-]?stack|"
            r"mobile|ios|android|devops|sre|infrastructure|platform|systems|"
            r"cloud|web|compiler|embedded|firmware|engineer|engineering|"
            r"programming|computer science)\b",
            re.IGNORECASE,
        ),
    ),
]

_MBA_CATEGORY_PATTERNS = [
    (
        "Product Management",
        re.compile(
            r"\b(product\s+manager|product\s+management|\bapm\b|associate\s+product|"
            r"product\s+intern|product\s+strategy|product\s+ops|product\s+operations|"
            r"product\s+owner|digital\s+product)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Consulting & Strategy",
        re.compile(
            r"\b(consulting|consultant|strategy|strategic|advisory|chief\s+of\s+staff|"
            r"founder'?s\s+office|ceo'?s?\s+office|transformation|due\s+diligence|"
            r"mergers|m&a|market\s+intelligence|industry\s+research)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Finance & Markets",
        re.compile(
            r"\b(finance|financial|investment\s+banking|private\s+equity|"
            r"venture\s+capital|equity\s+research|asset\s+management|"
            r"wealth\s+management|portfolio|treasury|corporate\s+finance|fp&a|fpa|"
            r"valuation|credit|risk\s+management|risk\s+analyst|capital\s+markets|"
            r"global\s+markets|commercial\s+banking|corporate\s+banking|fintech|"
            r"underwriting|tax|audit)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Operations & Supply Chain",
        re.compile(
            r"\b(supply\s+chain|logistics|procurement|sourcing|vendor\s+management|"
            r"operations|inventory|demand\s+planning|fulfillment|fulfilment|"
            r"warehouse|distribution|manufacturing\s+operations|lean|six\s+sigma|"
            r"process\s+excellence|program\s+manage\w*|project\s+manage\w*|"
            r"service\s+delivery|business\s+operations)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "HR & People",
        re.compile(
            r"\b(human\s+resources|\bhr\b|hrbp|talent\s+acquisition|"
            r"talent\s+management|talent\s+branding|talent\s+attraction|"
            r"employer\s+branding|people\s+operations|people\s+partner|people\s+team|"
            r"learning\s+and\s+development|l&d|organizational\s+development|"
            r"compensation|rewards|employee\s+engagement|workforce)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Marketing & Brand",
        re.compile(
            r"\b(marketing|brand|branding|brand\s+manager|assistant\s+brand\s+manager|"
            r"category\s+manager|category\s+management|merchandising|trade\s+marketing|"
            r"shopper\s+marketing|digital\s+marketing|performance\s+marketing|"
            r"growth\s+marketing|product\s+marketing|consumer\s+insights|"
            r"market\s+research|lifecycle\s+marketing|public\s+relations|\bcrm\b|"
            r"communications)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Sales & Growth",
        re.compile(
            r"\b(sales|business\s+development|b2b|enterprise\s+sales|"
            r"account\s+manager|account\s+management|key\s+account|key\s+accounts|"
            r"client\s+servicing|client\s+partner|partnerships|alliances|revenue|"
            r"growth|gtm|go[\s-]+to[\s-]+market|commercial|channel\s+sales|"
            r"inside\s+sales|sales\s+strategy|sales\s+operations|presales|pre[\s-]+sales)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "Business Analytics",
        re.compile(
            r"\b(business\s+analyst|business\s+analytics|data\s+analyst|analytics|"
            r"product\s+analyst|strategy\s+analyst|marketing\s+analyst|"
            r"pricing\s+analyst|revenue\s+analyst|operations\s+analyst|"
            r"decision\s+science|business\s+intelligence|insights\s+analyst)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "General Management",
        re.compile(
            r"\b(general\s+management|management\s+trainee|leadership\s+program|"
            r"leadership\s+trainee|summer\s+associate|summer\s+analyst|"
            r"summer\s+trainee|mba|pgdm|pgp|pgpm|tas|live\s+project|summer\s+intern)\b",
            re.IGNORECASE,
        ),
    ),
]


def categorize(title: str, role_scope: str = "mba") -> str:
    patterns = _TECH_CATEGORY_PATTERNS if role_scope == "tech" else _MBA_CATEGORY_PATTERNS
    for name, pattern in patterns:
        if pattern.search(title):
            return name
    return "Other" if role_scope == "tech" else "General Management"


# Short alias. Older call sites used `is_foreign`, which never existed and blew
# up on any role outside India; keep the short name working so that cannot recur.
is_foreign = is_foreign_country
