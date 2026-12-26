"""Unstop jobs API: public search."""

from __future__ import annotations

import re

from .. import config
from ..models import Job
from ..net import Net

URL = "https://unstop.com/api/public/opportunity/search-result"
_MAX_PAGES = 5

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "https://unstop.com/internships",
    "Accept": "application/json",
}

_CLUB_ORG_RE = re.compile(
    r"\b(college|university\s+of|student\s+council|placement\s+cell|e[\s-]?cell|society|fest)\b",
    re.I,
)


def _stipend_ok(salary: float, pay_in: str, min_monthly: int, min_total: int) -> bool:
    """Enforce >= ₹25k/mo (or >= ₹50k for 2-month/total, >= ₹3L/yr annual)."""
    if salary <= 0:
        return False
    p = (pay_in or "monthly").lower()
    if any(tok in p for tok in ("annual", "year", "yr")):
        return salary >= (min_monthly * 12)
    if "week" in p:
        return salary >= (min_monthly / 4)
    if "day" in p:
        return salary >= (min_monthly / 22)
    if any(tok in p for tok in ("total", "lump", "fixed", "project", "one")):
        return salary >= min_total
    return salary >= min_monthly


def _fp_salary_ok(salary: float, pay_in: str, min_lpa: float) -> bool:
    """Enforce >= min_lpa CTC for Unstop full-time jobs when salary is stated."""
    if salary <= 0:
        return True
    p = (pay_in or "yearly").lower()
    if any(tok in p for tok in ("lpa", "lac", "lakh")):
        return salary >= min_lpa
    if salary < 200 and any(tok in p for tok in ("annual", "year", "yr")):
        return salary >= min_lpa
    if any(tok in p for tok in ("month", "mo")):
        return (salary * 12) >= (min_lpa * 100000)
    return salary >= (min_lpa * 100000)


def _format_unstop_pay(min_s: float, max_s: float, pay_in: str, opp_type: str) -> str | None:
    salary = max(min_s, max_s)
    if salary <= 0:
        return None
    p = (pay_in or "").lower()
    if opp_type == "jobs" and (salary >= 100000 or "year" in p or "annual" in p or "lpa" in p):
        lo = round(min_s / 100000.0, 2) if min_s >= 100000 else min_s
        hi = round(max_s / 100000.0, 2) if max_s >= 100000 else max_s
        if hi and lo and lo != hi and hi <= 150:
            return f"₹{lo:g}–{hi:g} LPA"
        if hi <= 150:
            return f"₹{hi:g} LPA"
    return f"₹{int(salary):,}/{pay_in or 'monthly'}"


async def fetch(company: dict, net: Net) -> list[Job]:
    raw_slug = company["slug"]
    if raw_slug.startswith("jobs:"):
        opp_type = company.get("opportunity", "jobs")
        category = raw_slug.removeprefix("jobs:")
    else:
        opp_type = company.get("opportunity", "internships")
        category = raw_slug
    cfg = config.load_config()
    min_monthly = config.portal_min_stipend_inr(cfg)
    min_total = config.portal_min_total_stipend_inr(cfg)
    min_fp_ctc = config.min_fp_ctc_lpa(cfg)
    jobs: list[Job] = []
    seen_ids: set[str] = set()

    for page in range(1, _MAX_PAGES + 1):
        params = {"page": str(page), "opportunity": opp_type, "searchTerm": category}
        headers = dict(HEADERS)
        headers["Referer"] = f"https://unstop.com/{opp_type}"
        data = await net.get_json(URL, params=params, headers=headers)

        items = (
            data.get("data", {}).get("data", [])
            if isinstance(data.get("data"), dict)
            else data.get("data", [])
        )
        if not items:
            items = data.get("opportunities", [])

        if not items:
            break

        for item in items:
            jd = item.get("jobDetail") or {}
            paid_unpaid = str(jd.get("paid_unpaid") or "").lower()
            min_s = float(jd.get("min_salary") or 0)
            max_s = float(jd.get("max_salary") or 0)
            salary = max(min_s, max_s)
            pay_in = str(jd.get("pay_in") or ("yearly" if opp_type == "jobs" else "monthly"))

            if opp_type == "internships":
                if paid_unpaid != "paid" or not _stipend_ok(salary, pay_in, min_monthly, min_total):
                    continue
                stipend_str = _format_unstop_pay(min_s, max_s, pay_in, opp_type)
                salary_str = None
            else:
                if paid_unpaid == "unpaid":
                    continue
                if salary > 0 and not _fp_salary_ok(salary, pay_in, min_fp_ctc):
                    continue
                stipend_str = None
                salary_str = _format_unstop_pay(min_s, max_s, pay_in, opp_type)

            org = item.get("organisation") or {}
            comp_name = (org.get("name") or "Unknown").strip()
            if _CLUB_ORG_RE.search(comp_name):
                continue

            cities = item.get("city", []) or jd.get("locations", [])
            if isinstance(cities, list):
                location = ", ".join(str(c) for c in cities if c) or "India"
            else:
                location = str(cities or "India")

            path = (
                item.get("seo_url")
                or item.get("opportunityUrl")
                or item.get("public_url")
                or f"opportunity/{item.get('id')}"
            )
            url = path if path.startswith("http") else f"https://unstop.com/{path.lstrip('/')}"

            jid = (
                f"unstop:{category}:{item.get('id')}"
                if opp_type == "internships"
                else f"unstop:{opp_type}:{category}:{item.get('id')}"
            )
            if jid in seen_ids:
                continue
            seen_ids.add(jid)

            jobs.append(
                Job(
                    id=jid,
                    source="unstop",
                    company=comp_name,
                    company_slug=raw_slug,
                    title=(item.get("title") or "").strip(),
                    location=location,
                    url=url,
                    posted_at=item.get("start_date") or item.get("published_date"),
                    stipend=stipend_str,
                    salary=salary_str,
                    description=jd.get("details") or item.get("details") or None,
                )
            )

        # Pagination check if applicable
        current_page = data.get("data", {}).get("current_page") if isinstance(data.get("data"), dict) else None
        last_page = data.get("data", {}).get("last_page") if isinstance(data.get("data"), dict) else None
        if current_page and last_page and current_page >= last_page:
            break

    return jobs
