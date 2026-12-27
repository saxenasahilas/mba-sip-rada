"""Workday (enterprise tier) — the biggest ATS in intern hiring.

Two public URL shapes exist and both are supported:
  subdomain:  https://{tenant}.{wd}.myworkdayjobs.com/{site}
  path-style: https://{wd}.myworkdaysite.com/recruiting/{tenant}/{site}
The CXS JSON API lives under /wday/cxs/{tenant}/{site} on either host.

Three things this connector gets right that a naive one does not:

  * It asks Workday for "intern" in the search box. The endpoint returns the
    whole board otherwise, which for a large tenant is thousands of postings
    across dozens of pages, all of which the pipeline then throws away.

  * It resolves Workday's relative dates. `postedOn` is free text like
    "Posted 6 Days Ago", never an ISO date. Left alone, every Workday role
    looks undated: the age cutoff silently never fires and the newest-first
    sort degenerates into insertion order. Here it becomes a real date.
    "30+ Days Ago" resolves to None rather than to a guess.

  * It reads the data centre from `wd`, which is what the registry actually
    stores. The old connector read `dc`, a key that does not exist in
    companies.json, so every tenant fell through to probing all five data
    centres in sequence — five times the requests, mostly to 404s.
"""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime, timedelta

from .. import filters
from ..models import Job
from ..net import Net

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "application/json",
}

_DAYS_AGO = re.compile(r"(\d+)\s*\+?\s*days?\s+ago", re.IGNORECASE)

_PAGE_SIZE = 20  # hard server-side cap per request
_MAX_JOBS = 100  # intern-search results beyond this are noise
_FP_QUERIES = ("management trainee", "mba", "leadership program", "associate product manager")

# Only used for the handful of registry rows that never recorded a data centre.
_FALLBACK_DCS = ("wd5", "wd1", "wd3")


def _resolve_posted(text: str | None) -> str | None:
    """Workday's free-text 'postedOn' into an ISO date, or None if unknowable."""
    if not text:
        return None
    lowered = text.lower()
    if "today" in lowered:
        days = 0
    elif "yesterday" in lowered:
        days = 1
    elif "30+" in lowered:
        return None  # too vague to be a real date
    else:
        match = _DAYS_AGO.search(lowered)
        if not match or int(match.group(1)) >= 30:
            return None
        days = int(match.group(1))
    return (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT00:00:00Z")


def _urls(company: dict, dc: str | None) -> tuple[str, str]:
    """(cxs jobs endpoint, public base URL) for either Workday host shape."""
    tenant, site = company["slug"], company.get("site") or ""
    host = company.get("host")  # set for path-style tenants by discovery
    if host:
        return (
            f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
            f"https://{host}/recruiting/{tenant}/{site}",
        )
    sub_host = f"{tenant}.{dc}.myworkdayjobs.com"
    return (
        f"https://{sub_host}/wday/cxs/{tenant}/{site}/jobs",
        f"https://{sub_host}/{site}",
    )


def _location(posting: dict) -> str:
    locs = posting.get("locationsText")
    if isinstance(locs, list):
        locs = ", ".join(locs)
    if not locs:
        bullets = posting.get("bulletFields") or []
        locs = ", ".join(b for b in bullets if isinstance(b, str))
    return str(locs).strip() or "—"


_MULTI_LOC_RE = re.compile(r"^(?:\d+\s+locations|multiple\s+locations|—)$", re.I)


def _extract_india_facets(facets: list[dict] | None) -> dict[str, list[str]]:
    """Collect India/Indian-city Workday location facet IDs from the board's facets."""
    if not isinstance(facets, list):
        return {}
    out: dict[str, list[str]] = {}

    def _scan(group_list: list[dict]) -> None:
        for f in group_list:
            if not isinstance(f, dict):
                continue
            param = f.get("facetParameter") or ""
            vals = f.get("values") or []
            if param == "locationMainGroup":
                _scan(vals)
                continue
            if param in ("locations", "locationCountry"):
                ids = [
                    str(v["id"])
                    for v in vals
                    if isinstance(v, dict)
                    and v.get("id")
                    and filters.is_india(str(v.get("descriptor") or ""))
                ]
                if ids:
                    out.setdefault(param, [])
                    for fid in ids:
                        if fid not in out[param] and len(out[param]) < 20:
                            out[param].append(fid)

    _scan(facets)
    return out


def _body(offset: int, search_text: str = "intern", applied_facets: dict | None = None) -> dict:
    return {
        "appliedFacets": applied_facets or {},
        "limit": _PAGE_SIZE,
        "offset": offset,
        # Ask the board for focused campus/early-career terms instead of downloading
        # thousands of unrelated full-time roles across dozens of pages.
        "searchText": search_text,
    }


async def fetch(company: dict, net: Net) -> list[Job]:
    tenant = company.get("slug")
    if not tenant or not company.get("site"):
        raise ValueError(
            f"Workday connector needs 'slug' (tenant) and 'site' — got {company}"
        )

    # Registry rows store the data centre as "wd"; older rows may use "dc";
    # and a few have neither, in which case probe the common ones once.
    dc = company.get("wd") or company.get("dc")
    candidates = [dc] if dc else list(_FALLBACK_DCS)

    async def _first_page(url: str) -> dict | None:
        """Return page 1, or None when this endpoint is not a live board."""
        try:
            data = await net.post_json(url, json=_body(0, "intern"), headers=HEADERS, retries=1)
        except Exception:
            return None
        return data if isinstance(data, dict) and "jobPostings" in data else None

    api_url = base = ""
    first: dict | None = None
    for candidate in candidates:
        api_url, base = _urls(company, candidate)
        first = await _first_page(api_url)
        if first is not None:
            break
    if first is None:
        return []

    india_facets = _extract_india_facets(first.get("facets"))
    used_india_facets = bool(india_facets)

    jobs: list[Job] = []
    seen_ids: set[str] = set()

    def _parse(data: dict, faceted: bool = False) -> None:
        for posting in data.get("jobPostings", []):
            path = posting.get("externalPath") or ""
            jid = f"workday:{tenant}:{path or posting.get('title')}"
            if jid in seen_ids:
                continue
            loc_str = _location(posting)
            if not filters.is_india(loc_str):
                if faceted and _MULTI_LOC_RE.match(loc_str):
                    loc_str = "India"
                else:
                    continue
            seen_ids.add(jid)
            jobs.append(
                Job(
                    id=jid,
                    source="workday",
                    company=company["name"],
                    company_slug=tenant,
                    title=(posting.get("title") or "").strip(),
                    location=loc_str,
                    url=(base + path) if path else base,
                    posted_at=_resolve_posted(posting.get("postedOn")),
                )
            )

    _parse(first, faceted=False)

    # Re-query page 1 with India location facet if global results exceeded page 1.
    intern_pages_source = first
    if used_india_facets and int(first.get("total") or 0) > len(first.get("jobPostings", [])):
        try:
            faceted_first = await net.post_json(
                api_url, json=_body(0, "intern", india_facets), headers=HEADERS, retries=1
            )
            if isinstance(faceted_first, dict) and "jobPostings" in faceted_first:
                _parse(faceted_first, faceted=True)
                intern_pages_source = faceted_first
        except Exception:
            pass

    for offset in range(_PAGE_SIZE, _MAX_JOBS, _PAGE_SIZE):
        if len(intern_pages_source.get("jobPostings", [])) < _PAGE_SIZE and offset == _PAGE_SIZE:
            break
        try:
            data = await net.post_json(
                api_url,
                json=_body(offset, "intern", india_facets if used_india_facets else None),
                headers=HEADERS,
            )
        except Exception:
            break
        postings = data.get("jobPostings", [])
        _parse(data, faceted=used_india_facets)
        if len(postings) < _PAGE_SIZE:
            break

    # Lightweight single-page FP campus queries run concurrently on the live endpoint.
    fp_results = await asyncio.gather(
        *(
            net.post_json(
                api_url,
                json=_body(0, q, india_facets if used_india_facets else None),
                headers=HEADERS,
                retries=0,
            )
            for q in _FP_QUERIES
        ),
        return_exceptions=True,
    )
    for res in fp_results:
        if isinstance(res, dict) and "jobPostings" in res:
            _parse(res, faceted=used_india_facets)

    return jobs[: _MAX_JOBS + (_PAGE_SIZE * len(_FP_QUERIES))]