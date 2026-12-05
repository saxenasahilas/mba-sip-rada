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
    """Enforce >= ₹20k/mo (or >= ₹40k for 2-month/total, >= ₹2.4L/yr annual)."""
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


async def fetch(company: dict, net: Net) -> list[Job]:
    category = company["slug"]
    cfg = config.load_config()
    min_monthly = config.portal_min_stipend_inr(cfg)
    min_total = config.portal_min_total_stipend_inr(cfg)
    jobs = []

    for page in range(1, _MAX_PAGES + 1):
        params = {"page": str(page), "opportunity": "internships", "searchTerm": category}
        data = await net.get_json(URL, params=params, headers=HEADERS)

        # Handle variations in response format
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
            # Check stipend requirement: must be paid and >= ₹20k/mo (or ₹40k+ total)
            jd = item.get("jobDetail") or {}
            paid_unpaid = str(jd.get("paid_unpaid") or "").lower()
            if paid_unpaid != "paid":
                continue

            min_s = float(jd.get("min_salary") or 0)
            max_s = float(jd.get("max_salary") or 0)
            salary = max(min_s, max_s)
            pay_in = str(jd.get("pay_in") or "monthly")
            if not _stipend_ok(salary, pay_in, min_monthly, min_total):
                continue

            stipend_str = f"₹{int(salary):,}/{pay_in}"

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

            jobs.append(
                Job(
                    id=f"unstop:{category}:{item.get('id')}",
                    source="unstop",
                    company=comp_name,
                    company_slug=category,
                    title=(item.get("title") or "").strip(),
                    location=location,
                    url=url,
                    posted_at=item.get("start_date") or item.get("published_date"),
                    stipend=stipend_str,
                    description=jd.get("details") or item.get("details") or None,
                )
            )

        # Pagination check if applicable
        current_page = data.get("data", {}).get("current_page") if isinstance(data.get("data"), dict) else None
        last_page = data.get("data", {}).get("last_page") if isinstance(data.get("data"), dict) else None
        if current_page and last_page and current_page >= last_page:
            break

    return jobs
