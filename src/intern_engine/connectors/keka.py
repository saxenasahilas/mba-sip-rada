"""Keka Hire public career portal connector (Indian startups & enterprises).

Uses Keka's unauthenticated active jobs JSON API:
    https://{slug}.keka.com/careers/api/jobs/{portal}/active
where `portal` defaults to `"default"`.
"""

from __future__ import annotations

import asyncio

from .. import filters
from ..models import Job
from ..net import Net

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def _format_location(item: dict) -> tuple[str, bool]:
    locs = item.get("jobLocations") or []
    parts: list[str] = []
    explicit_in = False
    explicit_non_in = False

    for loc in locs:
        if not isinstance(loc, dict):
            continue
        code = str(loc.get("countryCode") or "").upper()
        country = str(loc.get("countryName") or "").strip()
        if code == "IN" or country.lower() == "india":
            explicit_in = True
        elif code or country:
            explicit_non_in = True
        text = ", ".join(
            str(p).strip()
            for p in (loc.get("city") or loc.get("name"), loc.get("state"), country)
            if p and str(p).strip()
        )
        if text and text not in parts:
            parts.append(text)

    joined = " | ".join(parts)
    if explicit_in and not explicit_non_in:
        return joined or "India", True
    if explicit_non_in and not filters.is_india(joined):
        return joined, False
    return joined, filters.is_india(joined)


def _format_salary(item: dict) -> str | None:
    sr = item.get("salaryRange")
    if isinstance(sr, dict):
        lo = float(sr.get("minimum") or 0)
        hi = float(sr.get("maximum") or 0)
        currency = str(sr.get("currency") or "INR").upper()
        period = sr.get("salaryPeriod")
        if currency == "INR" and max(lo, hi) > 0:
            hi = max(lo, hi)
            lo = lo or hi
            # Keka salaryPeriod 4 = Annual, 3 = Monthly
            if period == 3 or hi < 250000:
                lo_k = int(round(lo / 1000))
                hi_k = int(round(hi / 1000))
                return f"₹{lo_k}k/mo" if lo_k == hi_k else f"₹{lo_k}k–{hi_k}k/mo"
            lo_l = round(lo / 100000.0, 2)
            hi_l = round(hi / 100000.0, 2)
            if abs(lo_l - hi_l) < 1e-6:
                return f"₹{lo_l:g} LPA"
            return f"₹{lo_l:g}–{hi_l:g} LPA"
    fmt = str(item.get("salaryRangeFormat") or "").strip()
    return fmt or None


async def fetch(company: dict, net: Net) -> list[Job]:
    """Fetch open India roles from a company's public Keka Hire portal."""
    slug = company["slug"]
    portal = company.get("portal") or "default"
    url = f"https://{slug}.keka.com/careers/api/jobs/{portal}/active"

    try:
        data = await net.get_json(url, headers=_HEADERS, retries=1)
    except Exception as exc:
        if "429" in str(exc):
            await asyncio.sleep(1.0)
            return []
        raise

    if isinstance(data, dict):
        items = data.get("data") or data.get("jobs") or []
    elif isinstance(data, list):
        items = data
    else:
        items = []

    await asyncio.sleep(0.5)

    jobs: list[Job] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        jid = item.get("id")
        title = str(item.get("title") or "").strip()
        if not jid or not title:
            continue

        location, in_india = _format_location(item)
        if not in_india:
            continue

        skills_raw = item.get("skillNames")
        skills_list = (
            [str(s).strip() for s in skills_raw[:6] if str(s).strip()]
            if isinstance(skills_raw, list)
            else None
        )
        posted = item.get("publishedOn")
        posted_str = str(posted) if isinstance(posted, str) and len(posted) >= 10 else None
        exp = str(item.get("experience") or "").strip() or None

        jobs.append(
            Job(
                id=f"keka:{slug}:{jid}",
                source="keka",
                company=company["name"],
                company_slug=slug,
                title=title,
                location=location or "India",
                url=f"https://{slug}.keka.com/careers/jobdetails/{jid}",
                posted_at=posted_str,
                salary=_format_salary(item),
                experience=exp,
                skills=skills_list or None,
                description=item.get("description") or None,
            )
        )

    return jobs
