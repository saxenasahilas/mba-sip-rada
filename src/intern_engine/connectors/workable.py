"""Workable jobs API: public, no auth. POST v3 endpoint with pagination."""

from __future__ import annotations

from ..models import Job
from ..net import Net

URL = "https://apply.workable.com/api/v3/accounts/{slug}/jobs"
_MAX_PAGES = 3


def _location(job: dict) -> str:
    loc = job.get("location") or {}
    if not isinstance(loc, dict):
        loc = {}
    text = ", ".join(
        p for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p
    )
    if job.get("remote") or job.get("workplace") == "remote":
        text = f"{text} (Remote)" if text else "Remote"
    return text or "—"


async def fetch(company: dict, net: Net) -> list[Job]:
    slug = company["slug"]

    jobs: list[Job] = []
    queries = (
        ("intern", _MAX_PAGES),
        ("management trainee", 1),
        ("mba", 1),
        ("leadership program", 1),
        ("associate product manager", 1),
    )
    seen_urls: set[str] = set()
    for q_text, max_pages in queries:
        token = None
        for _ in range(max_pages):
            body: dict = {
                "query": q_text,
                "location": [],
                "department": [],
                "worktype": [],
                "remote": [],
            }
            if token:
                body["token"] = token
            try:
                data = await net.post_json(
                    URL.format(slug=slug),
                    json=body,
                    retries=0,
                )
            except Exception as exc:
                if "429" in str(exc) or "404" in str(exc):
                    return jobs
                break
            results = data.get("results", [])
            for item in results:
                shortcode = item.get("shortcode", "")
                url = item.get("url") or f"https://apply.workable.com/{slug}/j/{shortcode}/"
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                jobs.append(
                    Job(
                        id=f"workable:{slug}:{shortcode}",
                        source="workable",
                        company=company["name"],
                        company_slug=slug,
                        title=(item.get("title") or "").strip(),
                        location=_location(item),
                        url=url,
                        posted_at=item.get("published"),
                    )
                )
            token = data.get("nextPage")
            if not token:
                break
    return jobs
