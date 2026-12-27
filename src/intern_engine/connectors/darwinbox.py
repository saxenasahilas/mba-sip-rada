"""Darwinbox public career portal connector (Indian enterprise ATS).

Uses Darwinbox's public, unauthenticated JSON feed:
    https://{host}/ms/candidateapi/job?page={page}&limit=50
where host defaults to `{slug}.darwinbox.in` (overridable via `company["host"]`).

Cloudflare sits in front of `*.darwinbox.in`, so requests use `curl_cffi`
Chrome TLS impersonation inside a bounded thread pool (falling back to httpx).
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor

import httpx

from .. import filters
from ..models import Job
from ..net import Net

_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="darwinbox")
_PAGE_SIZE = 50
_MAX_PAGES = 4
_TIMEOUT = 15

_CURL_HEADERS = {
    "Accept": "application/json",
}
_HTTPX_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json",
}


def _fetch_page_sync(url: str) -> tuple[int, dict]:
    """Fetch one Darwinbox JSON page using curl_cffi TLS impersonation."""
    try:
        from curl_cffi import requests as creq

        # Omit User-Agent override so curl_cffi matches its native TLS fingerprint.
        last_status = 0
        for profile in ("chrome", "safari17_0"):
            resp = creq.get(url, headers=_CURL_HEADERS, impersonate=profile, timeout=_TIMEOUT)
            last_status = resp.status_code
            if last_status == 200:
                return 200, resp.json()
            if last_status != 403:
                return last_status, {}
        return last_status, {}
    except ImportError:
        try:
            resp = httpx.get(url, headers=_HTTPX_HEADERS, timeout=_TIMEOUT, follow_redirects=True)
            if resp.status_code != 200:
                return resp.status_code, {}
            return 200, resp.json()
        except Exception:
            return 0, {}
    except Exception:
        return 0, {}


def _format_location(item: dict) -> str:
    tips = item.get("tool_tip_locations")
    if isinstance(tips, list) and tips:
        parts = [str(t).strip() for t in tips if str(t).strip()]
        if parts:
            return " | ".join(parts)
    loc = str(item.get("officelocation_show_arr") or "").strip()
    return loc


def _format_exp(item: dict) -> str | None:
    lo = str(item.get("experience_from_num") or "").strip()
    hi = str(item.get("experience_to_num") or "").strip()
    if lo and hi:
        return f"{lo}-{hi} Yrs"
    if lo:
        return f"{lo}+ Yrs"
    return None


async def fetch(company: dict, net: Net) -> list[Job]:
    """Fetch open India roles from a company's public Darwinbox job portal."""
    slug = company["slug"]
    host = company.get("host") or f"{slug}.darwinbox.in"
    loop = asyncio.get_event_loop()

    jobs: list[Job] = []
    seen_ids: set[str] = set()

    for page in range(1, _MAX_PAGES + 1):
        url = f"https://{host}/ms/candidateapi/job?page={page}&limit={_PAGE_SIZE}"
        status, data = await loop.run_in_executor(_EXECUTOR, _fetch_page_sync, url)

        if status == 429:
            await asyncio.sleep(1.5)
            break
        if status != 200 or not isinstance(data, dict):
            if page == 1 and status in (403, 404, 500, 502, 503):
                raise RuntimeError(f"Darwinbox HTTP {status} for {host}")
            break

        msg = data.get("message") or {}
        raw_jobs = msg.get("jobs") if isinstance(msg, dict) else None
        if not raw_jobs:
            break

        for item in raw_jobs:
            jid_raw = str(item.get("id") or "").strip()
            title = str(item.get("title") or item.get("designation_display_name") or "").strip()
            if not jid_raw or not title:
                continue

            location = _format_location(item)
            if not filters.is_india(location):
                continue

            jid = f"darwinbox:{slug}:{jid_raw}"
            if jid in seen_ids:
                continue
            seen_ids.add(jid)

            posted = item.get("created_on")
            if isinstance(posted, str) and len(posted) >= 10:
                posted = posted[:19] + ("Z" if len(posted) == 19 else "")
            else:
                posted = None

            jobs.append(
                Job(
                    id=jid,
                    source="darwinbox",
                    company=company["name"],
                    company_slug=slug,
                    title=title,
                    location=location,
                    url=f"https://{host}/ms/candidate/careers/{jid_raw}",
                    posted_at=posted,
                    experience=_format_exp(item),
                )
            )

        total = int(msg.get("jobscount") or 0) if isinstance(msg, dict) else 0
        if len(raw_jobs) < _PAGE_SIZE or (total and page * _PAGE_SIZE >= total):
            break
        await asyncio.sleep(0.6)

    return jobs
