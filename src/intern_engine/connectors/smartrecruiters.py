"""SmartRecruiters postings API: public, no auth."""

from __future__ import annotations

from .. import filters
from ..models import Job
from ..net import Net

URL = "https://api.smartrecruiters.com/v1/companies/{slug}/postings"
_PAGE_SIZE = 100
_MAX_JOBS = 300

_COUNTRY = {
    "us": "United States",
    "ca": "Canada",
    "gb": "United Kingdom",
    "in": "India",
    "de": "Germany",
    "ie": "Ireland",
    "au": "Australia",
}


def _location(loc) -> str:
    if not isinstance(loc, dict):
        return "—"
    country = _COUNTRY.get(
        (loc.get("country") or "").lower(), (loc.get("country") or "").upper()
    )
    text = ", ".join(p for p in (loc.get("city"), loc.get("region"), country) if p)
    if loc.get("remote"):
        text = f"{text} (Remote)" if text else "Remote"
    return text or "—"


async def fetch(company: dict, net: Net) -> list[Job]:
    import asyncio

    slug = company["slug"]
    fp_queries = ("management trainee", "mba", "leadership program", "associate product manager")

    async def _fetch_query(q: str, limit: int, max_jobs: int, retries: int = 1) -> list[dict]:
        rows: list[dict] = []
        for off in range(0, max_jobs, limit):
            try:
                d = await net.get_json(
                    URL.format(slug=slug),
                    params={"limit": limit, "offset": off, "q": q, "country": "in"},
                    retries=retries,
                )
            except Exception:
                break
            chunk = d.get("content", [])
            rows.extend(chunk)
            if len(chunk) < limit:
                break
        return rows

    batches = await asyncio.gather(
        _fetch_query("intern", _PAGE_SIZE, _MAX_JOBS, retries=1),
        *(_fetch_query(q, 50, 50, retries=0) for q in fp_queries),
    )
    postings: list[dict] = []
    seen_pids: set[str] = set()
    for batch in batches:
        for posting in batch:
            pid = str(posting.get("id") or "")
            if pid and pid in seen_pids:
                continue
            if pid:
                seen_pids.add(pid)
            postings.append(posting)

    jobs: list[Job] = []
    for posting in postings:
        pid = posting.get("id")
        loc_str = _location(posting.get("location"))
        if not filters.is_india(loc_str):
            continue
        jobs.append(
            Job(
                id=f"smartrecruiters:{slug}:{pid}",
                source="smartrecruiters",
                company=company["name"],
                company_slug=slug,
                title=(posting.get("name") or "").strip(),
                location=loc_str,
                url=f"https://jobs.smartrecruiters.com/{slug}/{pid}",
                posted_at=posting.get("releasedDate"),
            )
        )
    return jobs
