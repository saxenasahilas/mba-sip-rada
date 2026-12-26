"""Naukri.com job search — India's largest job board.

Uses Naukri's internal search JSON API with browser-like headers.
Scrapling's StealthyFetcher is used to bypass Cloudflare protection.
Configured for MBA experience window (0–2 years).
"""

from __future__ import annotations

import asyncio
import json
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from .. import config
from ..models import Job
from ..net import Net

_EXECUTOR = ThreadPoolExecutor(max_workers=1, thread_name_prefix="naukri")

# Naukri's internal JSON search API: experience=0..3 captures both freshers
# and MBA candidates with up to 3 years of pre-MBA / early work experience.
_API_URL = (
    "https://www.naukri.com/jobapi/v4/search"
    "?noOfResults=20&urlType=search_by_keyword&searchType=adv"
    "&keyword={keyword}&location=india&experience={exp}&page={page}"
)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Appid": "109",
    "Systemid": "109",
    "Content-Type": "application/json",
    "Referer": "https://www.naukri.com/",
    "X-Requested-With": "XMLHttpRequest",
}

_MAX_PAGES = 3
_EXP_MIN_RE = re.compile(r"(\d+)\s*(?:-|to)?\s*(\d+)?\s*(?:yrs?|years?)", re.I)


def _scrape_page(url: str) -> dict:
    """Fetch one page using Scrapling's StealthyFetcher, else httpx."""
    try:
        import os

        from scrapling.fetchers import StealthyFetcher

        proxy = os.environ.get("WORKDAY_PROXY")
        fetcher = StealthyFetcher(auto_match=False, proxy=proxy) if proxy else StealthyFetcher(auto_match=False)
        resp = fetcher.get(url, headers=_HEADERS, timeout=30, stealth=True)
        text = resp.content or ""
        text = text.lstrip("\ufeff")
        return json.loads(text)
    except ImportError:
        try:
            resp = httpx.get(url, headers=_HEADERS, timeout=20, follow_redirects=True)
            return resp.json() if resp.status_code == 200 else {}
        except Exception:
            return {}
    except Exception:
        return {}


def _placeholder(job: dict, kind: str) -> str:
    for p in job.get("placeholders", []):
        if p.get("type") == kind:
            return (p.get("label") or "").strip()
    return ""


def _location(job: dict) -> str:
    place = _placeholder(job, "location")
    if place:
        return place
    locs = job.get("locations", [])
    if locs:
        return ", ".join(str(loc) for loc in locs[:3])
    return "India"


def _exp_ok(exp_text: str, max_exp: int = 3) -> bool:
    """Keep roles accepting 0–max_exp years of experience."""
    if not exp_text:
        return True
    m = _EXP_MIN_RE.search(exp_text)
    if not m:
        return True
    min_yrs = int(m.group(1))
    return min_yrs <= max_exp


async def fetch(company: dict, net: Net) -> list[Job]:
    """Search Naukri for MBA internships / FP roles matching the slug keyword."""
    cfg = config.load_config()
    max_exp = config.fp_max_experience_years(cfg)
    keyword = company.get("slug", "mba-summer-intern").replace("-", "+")
    jobs: list[Job] = []
    loop = asyncio.get_event_loop()

    for page in range(1, _MAX_PAGES + 1):
        url = _API_URL.format(keyword=keyword, exp=max_exp, page=page)
        data = await loop.run_in_executor(_EXECUTOR, _scrape_page, url)

        job_list = data.get("jobDetails", [])
        if not job_list:
            if page == 1:
                raise RuntimeError("Naukri rate limited or returned 0 jobs on page 1")
            break

        for item in job_list:
            exp = _placeholder(item, "experience")
            if not _exp_ok(exp, max_exp):
                continue
            job_id = str(item.get("jobId", ""))
            title = (item.get("title") or "").strip()
            comp = (item.get("companyName") or "Unknown").strip()
            jd_url = item.get("jdURL") or f"https://www.naukri.com/job-listings-{job_id}"
            sal = _placeholder(item, "salary") or None

            jobs.append(
                Job(
                    id=f"naukri:{job_id}",
                    source="naukri",
                    company=comp,
                    company_slug=re.sub(r"[^a-z0-9]", "-", comp.lower()).strip("-"),
                    title=title,
                    location=_location(item),
                    url=jd_url,
                    posted_at=item.get("footerPlaceholderLabel"),
                    experience=exp or "0-2 Yrs",
                    salary=sal if sal and "not disclosed" not in sal.lower() else None,
                )
            )

        await asyncio.sleep(2.0)  # be extra polite to Naukri

    return jobs
