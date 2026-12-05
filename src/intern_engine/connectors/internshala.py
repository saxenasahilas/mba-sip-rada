"""Internshala connector — Scrapling primary with httpx fallback.

Enforces the MBA anti-noise stipend floor (>= ₹20,000/month or >= ₹40,000
lump-sum/2-month) so unpaid and low-stipend spam never enters the pipeline.
"""

from __future__ import annotations

import asyncio
import re
from concurrent.futures import ThreadPoolExecutor

import httpx

from .. import config
from ..models import Job
from ..net import Net

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="internshala")

_AJAX_URL = "https://internshala.com/internships_ajax/internship_list_container_ajax/{category}/page-{page}/"
_MAX_PAGES = 3
_AJAX_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json",
    "Referer": "https://internshala.com/internships/",
}

_PATH_RE = re.compile(r'href="(/internship/detail/[^"]+)"')
_TITLE_RE = re.compile(r'class="[^"]*profile[^"]*"[^>]*>\s*<a[^>]*>([^<]+)</a>', re.IGNORECASE)
_COMPANY_RE = re.compile(
    r'class="[^"]*company_name[^"]*"[^>]*>.*?(?:<a[^>]*>)?\s*([^<\n]{2,80}?)\s*(?:</a>)?\s*</div>',
    re.DOTALL | re.IGNORECASE,
)
_LOCATION_RE = re.compile(
    r'class="[^"]*location[^"]*"[^>]*>\s*(?:<[^>]+>)*\s*([^<]{2,60}?)\s*(?:<|$)', re.IGNORECASE
)
_STIPEND_RE = re.compile(
    r'class="[^"]*stipend[^"]*"[^>]*>\s*(?:<[^>]+>)*\s*([^<]{2,60}?)\s*(?:<|$)', re.IGNORECASE
)
_TAG_RE = re.compile(r"<[^>]+>")
_NUM_RE = re.compile(r"(\d[\d,]*)")


def _clean(text: str) -> str:
    return _TAG_RE.sub("", text).strip()


def _stipend_passes(stipend: str | None, min_monthly: int, min_total: int) -> bool:
    """Drop unpaid, performance-only, or below-floor Internshala postings."""
    if not stipend:
        return False
    low = stipend.lower()
    if any(bad in low for bad in ("unpaid", "performance", "no stipend")):
        return False
    # Only INR stipends
    nums = [int(n.replace(",", "")) for n in _NUM_RE.findall(stipend)]
    if not nums:
        return False
    hi = max(nums)
    lo = min(nums)
    if "week" in low:
        return hi >= (min_monthly // 4)
    if any(tok in low for tok in ("lump", "total", "fixed")):
        return hi >= min_total
    # Monthly: require the lower bound to meet the floor too so bait ranges don't pass
    return lo >= min_monthly and hi >= min_monthly


def _parse_html_with_scrapling(
    html: str, category: str, min_monthly: int, min_total: int
) -> list[Job]:
    """Parse internship cards using Scrapling's selector engine."""
    jobs: list[Job] = []
    try:
        from scrapling.parser import Selector

        page = Selector(html)

        for card in page.css(".individual_internship"):
            t_list = card.css(".job-title-href") or card.css(".profile a")
            if not t_list:
                continue
            title_el = t_list[0]
            title = (title_el.text or "").strip()
            path = title_el.attrib.get("href", "")

            c_list = card.css(".company-name") or card.css(".company_name")
            company = (c_list[0].text or "").strip() if c_list else "Unknown"

            l_list = card.css(".locations a") or card.css(".location_link") or card.css(".location")
            location = (l_list[0].text or "").strip() if l_list else "—"

            s_list = card.css(".stipend")
            stipend = (s_list[0].text or "").strip() if s_list else None
            if not _stipend_passes(stipend, min_monthly, min_total):
                continue

            job_id_m = re.search(r"-([a-zA-Z0-9]+)$", path)
            job_id = job_id_m.group(1) if job_id_m else re.sub(r"[^a-z0-9]", "", path)[-12:]

            jobs.append(
                Job(
                    id=f"internshala:{category}:{job_id}",
                    source="internshala",
                    company=company,
                    company_slug=category,
                    title=title,
                    location=location,
                    url=f"https://internshala.com{path}",
                    posted_at=None,
                    stipend=stipend,
                )
            )
    except ImportError:
        jobs = _parse_html_regex(html, category, min_monthly, min_total)
    return jobs


def _parse_html_regex(
    html: str, category: str, min_monthly: int, min_total: int
) -> list[Job]:
    """Regex-based fallback parser (no external deps)."""
    jobs: list[Job] = []
    cards = html.split("individual_internship")[1:]
    for card in cards:
        path_m = _PATH_RE.search(card)
        title_m = _TITLE_RE.search(card)
        if not path_m or not title_m:
            continue
        stipend_m = _STIPEND_RE.search(card)
        stipend = _clean(stipend_m.group(1)) if stipend_m else None
        if not _stipend_passes(stipend, min_monthly, min_total):
            continue

        path = path_m.group(1)
        title = _clean(title_m.group(1))
        comp_m = _COMPANY_RE.search(card)
        company = _clean(comp_m.group(1)) if comp_m else "Unknown"
        loc_m = _LOCATION_RE.search(card)
        location = _clean(loc_m.group(1)) if loc_m else "—"
        job_id_m = re.search(r"-([a-zA-Z0-9]+)$", path)
        job_id = job_id_m.group(1) if job_id_m else path[-10:]
        jobs.append(
            Job(
                id=f"internshala:{category}:{job_id}",
                source="internshala",
                company=company,
                company_slug=category,
                title=title,
                location=location,
                url=f"https://internshala.com{path}",
                posted_at=None,
                stipend=stipend,
            )
        )
    return jobs


def _fetch_page_sync(url: str) -> dict:
    """Synchronous page fetch via Scrapling Fetcher, falling back to httpx."""
    try:
        from scrapling.fetchers import Fetcher

        fetcher = Fetcher(auto_match=False)
        resp = fetcher.get(url, headers=_AJAX_HEADERS, timeout=20)
        return resp.json() or {}
    except ImportError:
        try:
            resp = httpx.get(url, headers=_AJAX_HEADERS, timeout=15, follow_redirects=True)
            return resp.json() if resp.status_code == 200 else {}
        except Exception:
            return {}
    except Exception:
        return {}


async def fetch(company: dict, net: Net) -> list[Job]:
    cfg = config.load_config()
    if not config.internshala_enabled(cfg):
        return []
    min_monthly = config.portal_min_stipend_inr(cfg)
    min_total = config.portal_min_total_stipend_inr(cfg)

    category = company["slug"]
    jobs: list[Job] = []
    loop = asyncio.get_event_loop()

    for page in range(1, _MAX_PAGES + 1):
        url = _AJAX_URL.format(category=category, page=page)
        data = await loop.run_in_executor(_EXECUTOR, _fetch_page_sync, url)

        html = data.get("internship_list_html") or data.get("html") or ""
        if not html:
            break

        page_jobs = _parse_html_with_scrapling(html, category, min_monthly, min_total)
        if not page_jobs:
            # Page might have had cards that all failed the stipend floor; keep checking page 2 only if HTML had cards
            if "individual_internship" not in html:
                break
        jobs.extend(page_jobs)
        await asyncio.sleep(0.8)

    return jobs
