"""Tunable settings, loaded from data/config.json (with safe defaults).

Configured for India MBA Summer Internship & Management Trainee tracking.
"""

from __future__ import annotations

import json
import os
import re

from . import paths

DEFAULTS = {
    "cycles": ["Summer 2027", "Spring 2027", "Winter 2026"],
    "tracks": ["SIP", "FP"],
    "default_cycle": "Summer 2027",
    "rolling_label": "Rolling / Live Project",
    "regions": ["India"],
    "role_scope": "mba",
    "min_monthly_stipend_inr": 25000,
    "portal_min_stipend_inr": 25000,
    "portal_min_total_stipend_inr": 50000,
    "min_fp_ctc_lpa": 10.0,
    "fp_max_experience_years": 3,
    "max_per_company": 2,
    "max_per_company_per_track": 2,
    "internshala_enabled": False,
    "include_ypatodkar": False,
    "include_yc_waas": False,
    "dashboard_url": "https://mba-sip-daily-update.netlify.app/",
    "repo_slug": "saxenasahilas/mba-sip-radar",
}

_FALLBACK_REPO = "saxenasahilas/mba-sip-radar"

_INDIA_TOKENS = {"india", "in", "bharat"}
_REMOTE_TOKENS = {"remote", "wfh", "work from home", "anywhere"}
_US_TOKENS = {"us", "usa", "united states", "u.s.", "america"}
_CANADA_TOKENS = {"canada"}
_GLOBAL_TOKENS = {"global", "international", "worldwide", "any", "all"}


def repo_slug() -> str:
    """'owner/name' for public links: config override, Actions env, else git remote."""
    cfg_slug = (load_config().get("repo_slug") or "").strip()
    if cfg_slug and "/" in cfg_slug:
        return cfg_slug
    env = os.environ.get("GITHUB_REPOSITORY")
    if env and "/" in env:
        return env
    try:
        with open(os.path.join(paths.ROOT, ".git", "config"), encoding="utf-8") as f:
            m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?\s", f.read())
            if m:
                return m.group(1)
    except OSError:
        pass
    return _FALLBACK_REPO


def dashboard_url(cfg: dict | None = None) -> str:
    cfg = cfg if cfg is not None else load_config()
    return str(cfg.get("dashboard_url") or DEFAULTS["dashboard_url"])


def pages_base() -> str:
    owner, _, name = repo_slug().partition("/")
    return f"https://{owner.lower()}.github.io/{name}"


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    try:
        with open(paths.CONFIG_PATH, encoding="utf-8") as f:
            cfg.update(json.load(f))
    except (OSError, json.JSONDecodeError):
        pass
    return cfg


def cycles(cfg: dict) -> list[str]:
    return list(cfg.get("cycles") or DEFAULTS["cycles"])


def want_india(cfg: dict) -> bool:
    return any(str(r).lower() in _INDIA_TOKENS for r in (cfg.get("regions") or []))


def want_remote(cfg: dict) -> bool:
    return any(str(r).lower() in _REMOTE_TOKENS for r in (cfg.get("regions") or []))


def want_us(cfg: dict) -> bool:
    return any(str(r).lower() in _US_TOKENS for r in (cfg.get("regions") or []))


def want_canada(cfg: dict) -> bool:
    return any(str(r).lower() in _CANADA_TOKENS for r in (cfg.get("regions") or []))


def restrict_region(cfg: dict) -> bool:
    regions = cfg.get("regions") or []
    if not regions:
        return False
    return not any(str(r).lower() in _GLOBAL_TOKENS for r in regions)


def allowlist_only(cfg: dict) -> bool:
    """Only keep roles from companies in the curated priority list. Strict:
    much less coverage, much less noise. Off by default."""
    return bool(cfg.get("allowlist_only", False))


def include_international(cfg: dict) -> bool:
    """Keep roles outside the configured regions. They get labelled rather
    than dropped, which is how "verified remote" roles survive a strict
    India-only region setting."""
    return bool(cfg.get("include_international", False))


def max_age_days(cfg: dict) -> int:
    return int(cfg.get("max_age_days") or 365)


def max_per_company(cfg: dict) -> int:
    """Cap on roles kept per company per run. 0 means no cap."""
    return int(cfg.get("max_per_company") or 0)


def infer_undated(cfg: dict) -> bool:
    return bool(cfg.get("infer_undated", True))


def infer_max_age_days(cfg: dict) -> int:
    return int(cfg.get("infer_max_age_days", 45))


def section_limit(cfg: dict, label: str) -> int | None:
    limit = (cfg.get("section_limits") or {}).get(label)
    return int(limit) if limit else None


def enrich_enabled(cfg: dict) -> bool:
    """Fetch each kept posting's full text to pull out skills/pay/degree."""
    return bool(cfg.get("enrich", True))


def pay_lookup_enabled(cfg: dict) -> bool:
    """Look up pay for roles whose posting states none. Off by default: it
    needs an API key and a network call per unknown role."""
    return bool(cfg.get("pay_lookup", False))


def max_enrich_per_run(cfg: dict) -> int:
    return int(cfg.get("max_enrich_per_run", 300))


def company_filter_enabled(cfg: dict) -> bool:
    """Restrict the published list to companies named in companies.txt.

    Off by default. When on, matching is by company NAME (and a normalized
    form of it), never by ATS board slug — a slug like "1kosmos-in" does not
    appear in a list of human-typed company names, and matching on it silently
    drops almost every role.
    """
    return bool(cfg.get("company_filter", False))


def include_interndoor(cfg: dict) -> bool:
    """Also seed discovery from InternDoer's public feed.

    Off by default (software-only feed, disabled for MBA scope).
    """
    return bool(cfg.get("include_interndoor", False))


def include_ypatodkar(cfg: dict) -> bool:
    """Whether to poll ypatodkar (US-only remote tech/VC board)."""
    return bool(cfg.get("include_ypatodkar", False))


def include_yc_waas(cfg: dict) -> bool:
    """Whether to poll YC Work at a Startup."""
    return bool(cfg.get("include_yc_waas", False))


def internshala_enabled(cfg: dict) -> bool:
    """Whether to poll Internshala (gated by portal_min_stipend_inr)."""
    return bool(cfg.get("internshala_enabled", True))


def role_scope(cfg: dict) -> str:
    """Active role scope: 'mba' or 'tech'."""
    val = str(cfg.get("role_scope", "mba")).lower().strip()
    return val if val in ("mba", "tech") else "mba"


def rolling_label(cfg: dict) -> str:
    """Bucket label for active rolling internships / live projects / MT roles."""
    return str(cfg.get("rolling_label") or "Rolling / Live Project")


def portal_min_stipend_inr(cfg: dict) -> int:
    """Minimum monthly INR stipend required for job portals (Unstop/Internshala)."""
    return int(cfg.get("min_monthly_stipend_inr") or cfg.get("portal_min_stipend_inr", 25000))


def portal_min_total_stipend_inr(cfg: dict) -> int:
    """Minimum lump-sum/2-month INR stipend required for job portals."""
    return int(cfg.get("portal_min_total_stipend_inr") or portal_min_stipend_inr(cfg) * 2)


def tracks(cfg: dict) -> list[str]:
    return list(cfg.get("tracks") or DEFAULTS["tracks"])


def min_fp_ctc_lpa(cfg: dict) -> float:
    """Minimum annual CTC (in LPA) for portal FP roles when stated."""
    return float(cfg.get("min_fp_ctc_lpa") or DEFAULTS["min_fp_ctc_lpa"])


def fp_max_experience_years(cfg: dict) -> int:
    """Upper bound on years of experience for early-career MBA FP roles."""
    return int(cfg.get("fp_max_experience_years") or DEFAULTS["fp_max_experience_years"])


def max_per_company_per_track(cfg: dict) -> int:
    """Cap on roles shown per company per track in rendered outputs."""
    return int(cfg.get("max_per_company_per_track") or max_per_company(cfg) or 2)


PORTAL_SOURCES = frozenset(
    {"linkedin", "naukri", "indeed", "unstop", "internshala", "instahyre", "wellfound", "yc_waas", "interndoor", "ypatodkar"}
)


def is_portal_source(source: str | None) -> bool:
    return (source or "").lower() in PORTAL_SOURCES


def source_bucket(source: str | None) -> str:
    """Coarse outreach source classification: 'ATS Direct' or 'Portal'."""
    return "Portal" if is_portal_source(source) else "ATS Direct"


def source_type_label(source: str | None) -> str:
    """Human-readable outreach tag: ATS Direct vs Portal."""
    src = (source or "unknown").lower()
    return f"Portal ({src})" if src in PORTAL_SOURCES else f"ATS Direct ({src})"


def list_sort(cfg: dict) -> str:
    """Order a capped list of roles by.

    "date" (the default) is strictly newest-posted first — what a reader wants
    from a live list. "priority" floats the most sought-after companies to the
    top of a capped section, keeping recency inside each prestige band; it was
    the original behaviour and is kept as an opt-in for a deliberately curated
    page, where hiding a Google role behind a limit is worse than hiding a
    fresher one.
    """
    value = str(cfg.get("list_sort", "date")).lower()
    return value if value in ("date", "priority") else "date"


def link_check_enabled(cfg: dict) -> bool:
    """Re-request open Apply links and remove the ones that are gone.

    On by default: a dead link in a live list is the one failure the reader
    always notices. The cost is bounded by link_check_budget per run.
    """
    return bool(cfg.get("link_check", True))


def link_check_budget(cfg: dict) -> int:
    """How many Apply links one run may re-request."""
    return int(cfg.get("link_check_budget", 60))


def link_check_recheck_hours(cfg: dict) -> int:
    """How long a link's verdict is trusted before it is requested again.

    With the default budget of 60 and an hourly run, every open role in the
    list gets re-checked about once a day.
    """
    return int(cfg.get("link_check_recheck_hours", 24))


def link_check_strikes(cfg: dict) -> int:
    """Consecutive 404s needed before a role is removed. 2 = never trust one."""
    return max(2, int(cfg.get("link_check_strikes", 2)))


def link_check_confirm_hours(cfg: dict) -> int:
    """Re-check delay for a link that already came back 404 once.

    Much shorter than link_check_recheck_hours: the first 404 is not trusted,
    so the second confirmation should land on the next hourly run rather than
    the next day. A link that was merely blocked by a CDN clears its strike
    immediately when it comes back 200.
    """
    return max(0, int(cfg.get("link_check_confirm_hours", 1)))
