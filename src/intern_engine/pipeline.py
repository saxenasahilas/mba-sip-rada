"""The watcher + spotter.

One async pass per run: quarantine-check every tracked company (circuit breaker),
fetch the healthy ones concurrently (global + per-host concurrency caps),
normalize into one shape, keep the roles that match the configured scope,
de-duplicate across sources, enrich the keepers with the posting's full text
(skills, pay, degree), merge into the store, and record run metrics + a history
line.

The publish layer is deliberately NOT in here. run_update returns
(stats, store, new_ids) and run.py owns every rendering step, so a broken
renderer can never take down a scrape.
"""

from __future__ import annotations

import asyncio
import html
import json
import os
import re
import statistics
import time
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import httpx

from . import (
    compensation,
    config,
    enrich,
    filters,
    health,
    linkcheck,
    models,
    paths,
    priority,
    quality,
    skills,
    store,
)
from .connectors import (
    amazon,
    ashby,
    bloomberg,
    breezy,
    bytedance,
    custom_careers,
    darwinbox,
    eightfold,
    google,
    greenhouse,
    icims,
    indeed,
    instahyre,
    interndoor,
    internshala,
    keka,
    lever,
    linkedin,
    naukri,
    oracle,
    recruitee,
    rippling,
    smartrecruiters,
    successfactors,
    uber,
    unstop,
    wellfound,
    workable,
    workday,
    yc_waas,
    ypatodkar,
)
from .net import HostLimiter, Net

# Sources that block datacentre/cloud IPs far more aggressively than the rest.
# Routed through WORKDAY_PROXY when one is configured.
_PROXIED_ATS = ("workday", "oracle")

CONNECTORS = {
    # --- mainstream ATS ---
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "smartrecruiters": smartrecruiters.fetch,
    "workable": workable.fetch,
    "workday": workday.fetch,
    "oracle": oracle.fetch,
    "rippling": rippling.fetch,
    "breezy": breezy.fetch,
    "recruitee": recruitee.fetch,
    "eightfold": eightfold.fetch,
    "darwinbox": darwinbox.fetch,
    "keka": keka.fetch,
    # --- enterprise and custom careers sites ---
    "amazon": amazon.fetch,
    "custom": custom_careers.fetch,
    "google": google.fetch,
    "icims": icims.fetch,
    "successfactors": successfactors.fetch,
    "bloomberg": bloomberg.fetch,
    "bytedance": bytedance.fetch,
    "uber": uber.fetch,
    # --- non-India board, kept for its remote internships only ---
    # Its roles are US-based and out of the India region scope, so they are
    # published in their own labelled section rather than the India ones.
    "ypatodkar": ypatodkar.fetch,
    # --- indian aggregators ---
    # InternDoor republishes India openings but resolves each listing's
    # applyUrl to the employer's own ATS, so these Apply links still land on the
    # company's board. Used as a job source here; interndoor.py uses the same
    # feed separately as a company-seed list for discovery.
    "interndoor": interndoor.fetch,
    "internshala": internshala.fetch,
    "naukri": naukri.fetch,
    "instahyre": instahyre.fetch,
    "unstop": unstop.fetch,
    "wellfound": wellfound.fetch,
    "yc_waas": yc_waas.fetch,
    # --- keyword aggregators (their `slug` is a search term, not a board) ---
    # These rate-limit hard from datacentre IPs. The health circuit breaker is
    # what keeps them cheap: repeated failure backs each keyword off
    # exponentially up to 72h, so a blocked run costs three requests, not 200.
    "linkedin": linkedin.fetch,
    "indeed": indeed.fetch,
}

GLOBAL_CONCURRENCY = 64
PER_HOST_CONCURRENCY = 8
_PER_COMPANY_TIMEOUT = 30.0
USER_AGENT = f"intern-engine-mba-india/2.0 (+https://github.com/{config.repo_slug()})"


def _load_companies() -> list[dict]:
    with open(paths.COMPANIES_PATH, encoding="utf-8") as f:
        return json.load(f)


async def _fetch_one(company: dict, net: Net):
    """Return (company, jobs, error); never raises (failures are isolated)."""
    fetch = CONNECTORS.get(company.get("ats"))
    if fetch is None:
        return company, [], f"no connector for {company.get('ats')}"
    try:
        jobs = await asyncio.wait_for(fetch(company, net), timeout=_PER_COMPANY_TIMEOUT)
        return company, jobs, None
    except TimeoutError:
        return company, [], f"TimeoutError: >{_PER_COMPANY_TIMEOUT:.0f}s"
    except Exception as exc:  # noqa: BLE001 — one bad endpoint must not stop a run
        return company, [], f"{type(exc).__name__}: {exc}"


async def _fetch_all(companies: list[dict], enrich_after):
    """Fetch every company, then run `enrich_after(results, net, workday_net)` on
    the same client session so enrichment reuses open connections."""
    limiter = HostLimiter(PER_HOST_CONCURRENCY)
    gate = asyncio.Semaphore(GLOBAL_CONCURRENCY)
    proxy = os.environ.get("WORKDAY_PROXY") or None

    common = dict(
        limits=httpx.Limits(max_connections=64, max_keepalive_connections=32),
        timeout=httpx.Timeout(20.0, connect=10.0),
        headers={"User-Agent": USER_AGENT},
        follow_redirects=True,
    )

    async with httpx.AsyncClient(**common) as client:
        default_net = Net(client, limiter)
        workday_client = (
            httpx.AsyncClient(proxy=proxy, **common) if proxy else None
        )
        workday_net = Net(workday_client, limiter) if workday_client else default_net

        done = 0
        total = len(companies)

        async def worker(company: dict):
            nonlocal done
            net = (
                workday_net if company.get("ats") in _PROXIED_ATS else default_net
            )
            async with gate:
                res = await _fetch_one(company, net)
            done += 1
            if done % 1000 == 0 or done == total:
                print(f"  progress: {done}/{total} fetched", flush=True)
            return res

        try:
            results = await asyncio.gather(*(worker(c) for c in companies))
            enrich_result = await enrich_after(results, default_net, workday_net)
            return results, enrich_result
        finally:
            if workday_client is not None:
                await workday_client.aclose()


def _dedup(jobs: list) -> list:
    """Collapse the same role seen more than once across ATS / portals.

    1) Normalizes company names via quality.canonical_company_key() (strips
       legal/regional suffixes and maps aliases like 'G-P' -> 'Globalization
       Partners', 'Motorola' -> 'Motorola Solutions').
    2) ATS Direct always beats Portal; dated beats undated; higher tier wins.
    3) Drops Portal duplicates whenever the same (canonical_company, category)
       already exists on an ATS Direct board.
    """
    jobs = sorted(
        jobs,
        key=lambda j: (
            0 if not config.is_portal_source(j.source) else 1,
            j.posted_at is None,
            getattr(j, "signal_tier", 2),
            priority.rank(j.company),
        ),
    )
    seen_titles: set[tuple[str, str, str]] = set()
    direct_categories: set[tuple[str, str, str]] = set()
    unique = []
    for job in jobs:
        ckey = quality.canonical_company_key(job.company)
        track = getattr(job, "track", "SIP") or "SIP"
        title_norm = re.sub(r"[^a-z0-9]+", "", html.unescape(job.title).lower())
        tkey = (ckey, track, title_norm)
        if tkey in seen_titles:
            continue

        is_direct = not config.is_portal_source(job.source)
        cat_key = (ckey, track, (job.category or "").lower())
        if is_direct:
            direct_categories.add(cat_key)
        elif cat_key in direct_categories:
            # Drop portal duplicate when ATS Direct already covers (company, track, domain)
            continue

        seen_titles.add(tkey)
        unique.append(job)
    return unique


def _keep_matching(results, cfg, blocklist, existing=None):
    """Classify every fetched role. Returns the kept roles plus run counters."""
    cycles = config.cycles(cfg)
    enabled_tracks = set(config.tracks(cfg))
    scope = config.role_scope(cfg)
    rolling_label = config.rolling_label(cfg)
    restrict = config.restrict_region(cfg)
    wants_us = config.want_us(cfg)
    wants_canada = config.want_canada(cfg)
    wants_india = config.want_india(cfg)
    wants_remote = config.want_remote(cfg)
    international = config.include_international(cfg)
    allowlist = config.allowlist_only(cfg)
    infer = config.infer_undated(cfg)
    infer_age = config.infer_max_age_days(cfg)
    max_age = config.max_age_days(cfg)
    min_stipend = config.portal_min_stipend_inr(cfg)
    min_fp_ctc = config.min_fp_ctc_lpa(cfg)
    cutoff = (
        (datetime.now(UTC) - timedelta(days=max_age)).strftime("%Y-%m-%d")
        if max_age
        else None
    )

    existing = existing or {}
    kept: list = []
    succeeded: set[str] = set()
    errors = 0
    errors_by_ats: Counter = Counter()
    dropped_no_year = 0
    dropped_offcycle = 0

    for company, jobs, error in results:
        if error is not None:
            errors += 1
            errors_by_ats[company.get("ats", "?")] += 1
            continue
        succeeded.add(f"{company['ats']}:{company['slug']}")
        if quality.is_blocked(company["name"], blocklist):
            continue
        if allowlist and not quality.is_recognized(company["name"]):
            continue
        for job in jobs:
            job.company = quality.preferred_company_name(
                job.company, is_direct=not config.is_portal_source(job.source)
            )
            job.title = html.unescape(job.title or "").strip()
            if quality.is_blocked(job.company, blocklist):
                continue

            if skills.is_anomalous_monthly_inr(job.salary):
                job.salary = None
            if skills.is_anomalous_monthly_inr(job.stipend):
                job.stipend = None

            track = filters.classify_track(
                job.title,
                description=job.description or "",
                experience=job.experience or "",
                salary=job.salary or "",
                stipend=job.stipend or "",
                role_scope=scope,
            )
            if not track or track not in enabled_tracks:
                continue

            is_portal = config.is_portal_source(job.source)
            if scope == "mba":
                if track == "SIP":
                    if is_portal and not filters.stipend_meets_floor(
                        job.stipend or job.salary, min_stipend
                    ):
                        continue
                else:
                    pay_blob = " ".join(
                        p for p in (job.salary or "", job.stipend or "", job.description or "") if p
                    )
                    ctc_min, ctc_max, ctc_fmt = skills.parse_ctc_lpa(pay_blob)
                    if ctc_min is not None:
                        job.ctc_min_lpa = ctc_min
                        job.ctc_max_lpa = ctc_max
                        if not job.salary and ctc_fmt:
                            job.salary = ctc_fmt
                    if is_portal and not filters.ctc_meets_floor(
                        job.salary or job.stipend,
                        min_lpa=min_fp_ctc,
                        ctc_max_lpa=job.ctc_max_lpa,
                    ):
                        continue

            if track == "FP":
                season = "Full-Time (2027)"
                inferred = False
                if filters.states_explicit_year(job.title):
                    years = [int(y) for y in filters._YEAR_RE.findall(job.title)]
                    if years and max(years) < datetime.now(UTC).year:
                        dropped_offcycle += 1
                        continue
            else:
                season = filters.detect_season(job.title, cycles)
                inferred = False
                if season is None:
                    if filters.states_explicit_year(job.title):
                        dropped_offcycle += 1
                        continue
                    if scope == "mba" and filters.is_rolling_title(job.title):
                        season = rolling_label
                        inferred = False
                    else:
                        prior = existing.get(job.id) or {}
                        prior_season = prior.get("season")
                        if prior_season in cycles or prior_season == rolling_label:
                            season = prior_season
                            inferred = bool(prior.get("season_inferred"))
                        elif infer:
                            season = filters.infer_season(
                                job.title, job.posted_at, cycles, infer_age
                            )
                            inferred = season is not None
                if season is None:
                    season = rolling_label if scope == "mba" else "Term Unconfirmed"
                    inferred = True

            if restrict:
                in_region = filters.region_ok(
                    job.location,
                    wants_us,
                    wants_canada,
                    wants_india,
                    wants_remote,
                    source=job.source,
                )
                if not in_region:
                    if not international or not job.location:
                        continue

            posted_day = (job.posted_at or "")[:10]
            if cutoff and posted_day and posted_day < cutoff:
                continue

            job.track = track
            job.season = season
            job.season_inferred = inferred
            job.category = filters.categorize(job.title, role_scope=scope)
            job.function = skills.classify_function(job.title, job.description or "")
            job.source_type = config.source_bucket(job.source)
            job.signal_tier = priority.signal_tier(job.company, job.source)
            job.duration = (
                "Full-Time"
                if track == "FP"
                else filters.detect_duration(job.title, season, job.description or "")
            )
            kept.append(job)

    return kept, succeeded, errors, errors_by_ats, dropped_no_year, dropped_offcycle


async def _enrich_stage(results, net: Net, workday_net: Net):
    """Keep, de-duplicate, then pull full posting text for the survivors.

    Note there is deliberately NO per-company cap here. Capping what the
    pipeline collects means the discarded roles are absent from `seen_ids`, so
    store.upsert closes them as "no longer on the board" — the engine would
    mark genuinely open roles closed purely to shorten a page. Caps are a
    rendering concern and live in readme._select / dashboard instead.
    """
    cfg = config.load_config()
    blocklist = quality.load_blocklist()
    existing = store.load(paths.JOBS_PATH)

    kept, succeeded, errors, errors_by_ats, no_year, offcycle = _keep_matching(
        results, cfg, blocklist, existing
    )
    kept = _dedup(kept)

    enriched_ids: set[str] = set()
    detail_fetches = 0
    if config.enrich_enabled(cfg):
        # Enrich the non-proxied sources on one client and Workday/Oracle on
        # the other, so the proxy keeps doing its job during enrichment too.
        plain = [j for j in kept if j.source not in _PROXIED_ATS]
        proxied = [j for j in kept if j.source in _PROXIED_ATS]
        limit = config.max_enrich_per_run(cfg)
        ids_a, fetches_a = await enrich.enrich_jobs(plain[:limit], existing, net)
        ids_b, fetches_b = await enrich.enrich_jobs(proxied[:limit], existing, workday_net)
        enriched_ids = ids_a | ids_b
        detail_fetches = fetches_a + fetches_b

        # A full posting can name the cycle even when the title does not.
        # Correct the inferred bucket and clear the flag when it does.
        cycles = config.cycles(cfg)
        for job in kept:
            if job.track != "SIP" or not job.season_inferred:
                continue
            from_text = filters.detect_season_from_description(
                job.description or "", cycles
            )
            if from_text:
                job.season = from_text
                job.season_inferred = False

    # Post-enrichment anti-noise check (catches unpaid/telecalling/field-sales
    # or 4+ yr experience revealed only inside the full JD), portal stipend/CTC
    # floor enforcement, duration backfill, and US-only USD hourly remote drop.
    if config.role_scope(cfg) == "mba":
        wants_us = config.want_us(cfg)
        min_stipend = config.portal_min_stipend_inr(cfg)
        min_fp_ctc = config.min_fp_ctc_lpa(cfg)
        filtered_kept = []
        for job in kept:
            re_track = filters.classify_track(
                job.title,
                description=job.description or "",
                experience=job.experience or "",
                salary=job.salary or "",
                stipend=job.stipend or "",
                role_scope="mba",
            )
            if not re_track:
                continue
            job.track = re_track
            is_portal = config.is_portal_source(job.source)
            if job.track == "SIP":
                if is_portal and not filters.stipend_meets_floor(
                    job.stipend or job.salary, min_stipend
                ):
                    continue
                job.duration = filters.detect_duration(job.title, job.season, job.description or "")
            else:
                pay_blob = " ".join(
                    p for p in (job.salary or "", job.stipend or "", job.description or "") if p
                )
                ctc_min, ctc_max, ctc_fmt = skills.parse_ctc_lpa(pay_blob)
                if ctc_min is not None:
                    job.ctc_min_lpa = ctc_min
                    job.ctc_max_lpa = ctc_max
                    if not job.salary and ctc_fmt:
                        job.salary = ctc_fmt
                if is_portal and not filters.ctc_meets_floor(
                    job.salary or job.stipend,
                    min_lpa=min_fp_ctc,
                    ctc_max_lpa=job.ctc_max_lpa,
                ):
                    continue
                job.season = "Full-Time (2027)"
                job.season_inferred = False
                job.duration = "Full-Time"
            if not wants_us and not filters.is_india(job.location) and job.salary and "/hr" in job.salary and "$" in job.salary:
                continue
            filtered_kept.append(job)
        kept = filtered_kept

    # Re-apply the age cutoff after enrichment.
    #
    # _keep_matching can only filter on a date the list API already knew about.
    # The Workday detail endpoint routinely reveals the real go-live date for a
    # role the list API reported as undated — and that date is sometimes more
    # than a year old. Without this second pass those stale postings sail
    # through as "open": a Valeo role last posted in August 2025 survived
    # several runs purely because its age was unknown at filter time.
    max_age = config.max_age_days(cfg)
    if max_age:
        cutoff = (datetime.now(UTC) - timedelta(days=max_age)).strftime("%Y-%m-%d")
        before = len(kept)

        def _is_current(job: models.Job) -> bool:
            # The best date we have for this role is either what this fetch
            # reported or what an earlier enrichment resolved. Preferring only
            # the fresh value lets a stale role live forever: Workday's list
            # API degrades a >30-day-old posting to "Posted 30+" and the
            # connector returns None, so every run would see "undated" and
            # keep a posting the detail endpoint already proved is a year old.
            prior = (existing.get(job.id) or {}).get("posted_at") or ""
            posted = min(
                (d for d in ((job.posted_at or "")[:10], prior[:10]) if d),
                default="",
            )
            # Undated roles stay: the cutoff cannot judge what it cannot see,
            # and _keep_matching already applied it to any date known then.
            return not posted or posted >= cutoff

        kept = [job for job in kept if _is_current(job)]
        stale = before - len(kept)
        if stale:
            print(
                f"  Dropped {stale} roles older than {max_age}d "
                f"(before {cutoff}), revealed by enrichment."
            )

    compensation.save_cache()

    # Dead Apply links.
    #
    # Second, independent signal on top of the fetch: a role disappears from
    # the list when its company stops listing it, but only when that company's
    # fetch succeeded — a quarantined or rate-limited board leaves its old rows
    # looking open forever. Roles returned by THIS run are excluded outright,
    # so a role whose own board just listed it can never be removed here.
    seen_now = {j.id for j in kept}
    stale_open = [
        record
        for jid, record in existing.items()
        if record.get("is_open") and record.get("url") and jid not in seen_now
    ]
    dead_ids, links_checked, dead_strikes = await linkcheck.check_dead_links(
        stale_open, net, workday_net
    )
    if dead_ids:
        print(
            f"  Dead Apply links: {len(dead_ids)} roles confirmed 404 "
            f"({links_checked} links checked, {dead_strikes} 404s seen)."
        )

    return (
        kept,
        succeeded,
        errors,
        errors_by_ats,
        enriched_ids,
        detail_fetches,
        no_year,
        offcycle,
        dead_ids,
        links_checked,
    )


def _detection_latency(existing: dict, window_days: int = 7) -> dict:
    """How long a role sat live before this engine first saw it.

    The gap between the company's published date and our first_seen_at. Only
    meaningful for roles whose posted_at is a real date.
    """
    cutoff = datetime.now(UTC) - timedelta(days=window_days)
    deltas: list[float] = []
    for record in existing.values():
        posted = (record.get("posted_at") or "")[:10]
        first_seen = record.get("first_seen_at") or ""
        if not posted or not first_seen:
            continue
        try:
            p = datetime.fromisoformat(posted + "T00:00:00+00:00")
            f = datetime.fromisoformat(first_seen.replace("Z", "+00:00"))
        except ValueError:
            continue
        if p < cutoff or f < p:
            continue  # outside the window, or first seen before it was posted
        deltas.append((f - p).total_seconds() / 60)
    if not deltas:
        return {"median_minutes": None, "sample_size": 0, "window_days": window_days}
    return {
        "median_minutes": round(statistics.median(deltas), 1),
        "sample_size": len(deltas),
        "window_days": window_days,
    }


def _posted_date_coverage(records: list[dict]) -> float:
    if not records:
        return 0.0
    dated = sum(1 for r in records if r.get("posted_at"))
    return round(dated / len(records), 3)


_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}")


def _repair_legacy_dates(store: dict) -> int:
    """Clear Workday's free-text postedAt strings left in the store.

    Before the Workday connector resolved relative dates, every role it
    produced was stored with posted_at = "Posted 6 Days Ago". upsert()
    deliberately never refreshes posted_at, because a real published date must
    never shift between runs — so those junk strings would otherwise persist
    until the record aged out of the 60-day purge, weeks later, keeping the
    newest-first sort and the age cutoff broken the whole time.

    A real ISO date is left completely alone. Only values that are clearly not
    dates are cleared, so the next fetch repopulates them properly.
    """
    repaired = 0
    for record in store.values():
        posted = record.get("posted_at")
        if posted and not _ISO_DATE_RE.match(str(posted)):
            record["posted_at"] = None
            repaired += 1
    return repaired


def sanitize_store(
    existing: dict,
    cfg: dict | None = None,
    blocklist: dict | None = None,
) -> dict[str, int]:
    """Re-validate existing open records in data/jobs.json against current rules.

    Re-buckets track changes (e.g. Management Trainee -> FP), clears anomalous
    < ₹10,000/mo pay strings, and closes blocked/non-India/off-track legacy rows.
    """
    cfg = cfg if cfg is not None else config.load_config()
    blocklist = blocklist if blocklist is not None else quality.load_blocklist()
    scope = config.role_scope(cfg)
    enabled_tracks = set(config.tracks(cfg))
    restrict = config.restrict_region(cfg)
    wants_us = config.want_us(cfg)
    wants_canada = config.want_canada(cfg)
    wants_india = config.want_india(cfg)
    wants_remote = config.want_remote(cfg)
    international = config.include_international(cfg)
    min_stipend = config.portal_min_stipend_inr(cfg)
    min_fp_ctc = config.min_fp_ctc_lpa(cfg)
    rolling_label = config.rolling_label(cfg)
    ts = store.now_iso()

    counts = {"closed": 0, "re_bucketed": 0, "pay_sanitized": 0}

    for record in existing.values():
        if not isinstance(record, dict) or not record.get("is_open"):
            continue

        if skills.is_anomalous_monthly_inr(record.get("salary")):
            record["salary"] = None
            counts["pay_sanitized"] += 1
        if skills.is_anomalous_monthly_inr(record.get("stipend")):
            record["stipend"] = None
            counts["pay_sanitized"] += 1

        comp = str(record.get("company") or "")
        if quality.is_blocked(comp, blocklist):
            record["is_open"] = False
            record["closed_at"] = ts
            record["closed_reason"] = "backfill_blocked"
            counts["closed"] += 1
            continue

        if restrict and record.get("scope") != "global":
            loc = str(record.get("location") or "")
            if not filters.region_ok(
                loc, wants_us, wants_canada, wants_india, wants_remote, source=record.get("source")
            ):
                if not international or not loc:
                    record["is_open"] = False
                    record["closed_at"] = ts
                    record["closed_reason"] = "backfill_region"
                    counts["closed"] += 1
                    continue

        new_track = filters.classify_track(record, role_scope=scope)
        if not new_track or new_track not in enabled_tracks:
            record["is_open"] = False
            record["closed_at"] = ts
            record["closed_reason"] = "backfill_track"
            counts["closed"] += 1
            continue

        src = record.get("source")
        is_portal = config.is_portal_source(src)
        if new_track == "SIP":
            if is_portal and not filters.stipend_meets_floor(
                record.get("stipend") or record.get("salary"), min_stipend
            ):
                record["is_open"] = False
                record["closed_at"] = ts
                record["closed_reason"] = "backfill_pay_floor"
                counts["closed"] += 1
                continue
        else:
            if record.get("ctc_max_lpa") is None:
                pay_blob = " ".join(
                    p for p in (record.get("salary") or "", record.get("stipend") or "") if p
                )
                ctc_min, ctc_max, ctc_fmt = skills.parse_ctc_lpa(pay_blob)
                if ctc_min is not None:
                    record["ctc_min_lpa"] = ctc_min
                    record["ctc_max_lpa"] = ctc_max
                    if not record.get("salary") and ctc_fmt:
                        record["salary"] = ctc_fmt
            if is_portal and not filters.ctc_meets_floor(
                record.get("salary") or record.get("stipend"),
                min_lpa=min_fp_ctc,
                ctc_max_lpa=record.get("ctc_max_lpa"),
            ):
                record["is_open"] = False
                record["closed_at"] = ts
                record["closed_reason"] = "backfill_pay_floor"
                counts["closed"] += 1
                continue

        old_track = record.get("track") or "SIP"
        if old_track != new_track:
            record["track"] = new_track
            counts["re_bucketed"] += 1
            if new_track == "FP":
                record["season"] = "Full-Time (2027)"
                record["season_inferred"] = False
                record["duration"] = "Full-Time"
            else:
                record["duration"] = filters.detect_duration(
                    record.get("title", ""), record.get("season") or rolling_label
                )

        record["source_type"] = config.source_bucket(src)
        record["signal_tier"] = priority.signal_tier(comp, src)
        record["function"] = skills.classify_function(
            record.get("title") or "", record.get("description") or ""
        )

    return counts


def run_update() -> tuple[dict, dict, list[str]]:
    cfg = config.load_config()
    blocklist = quality.load_blocklist()
    companies = _load_companies()
    existing = store.load(paths.JOBS_PATH)

    dates_repaired = _repair_legacy_dates(existing)
    if dates_repaired:
        print(f"Cleared {dates_repaired} non-ISO posted dates from the store.")

    backfill = sanitize_store(existing, cfg, blocklist)
    if any(backfill.values()):
        print(
            f"Backfill sanitized store: {backfill['closed']} closed, "
            f"{backfill['re_bucketed']} re-bucketed, {backfill['pay_sanitized']} pay cleaned."
        )

    health_data = health.load()

    disabled_ats: set[str] = set()
    if not config.include_interndoor(cfg):
        disabled_ats.add("interndoor")
    if not config.include_ypatodkar(cfg):
        disabled_ats.add("ypatodkar")
    if not config.internshala_enabled(cfg):
        disabled_ats.add("internshala")
    if disabled_ats:
        companies = [c for c in companies if c.get("ats") not in disabled_ats]

    if config.include_yc_waas(cfg):
        companies.append(
            {
                "name": "Y Combinator (Work at a Startup)",
                "slug": "yc",
                "ats": "yc_waas",
            }
        )

    active, benched = health.partition(companies, health_data)

    started = time.monotonic()
    print(f"Fetching {len(active)} companies ({len(benched)} quarantined)...")

    results, enrich_result = asyncio.run(_fetch_all(active, _enrich_stage))
    (
        kept,
        succeeded,
        errors,
        errors_by_ats,
        enriched_ids,
        detail_fetches,
        dropped_no_year,
        dropped_offcycle,
        dead_ids,
        links_checked,
    ) = enrich_result

    for company, _jobs, error in results:
        health.record(health_data, company, error)
    health.save(health_data)

    rows = []
    for job in kept:
        row = asdict(job)
        for field in models.TRANSIENT_FIELDS:
            row.pop(field, None)
        rows.append(row)

    new_ids = store.upsert(existing, rows, succeeded, enriched_ids)

    # Close roles whose Apply link is a confirmed 404. After upsert, and
    # guarded on is_open, so a role the fetch already closed is not
    # double-stamped and a dead link can never reopen anything.
    closed_by_link = 0
    if dead_ids:
        ts = store.now_iso()
        for jid in dead_ids:
            record = existing.get(jid)
            if record and record.get("is_open"):
                record["is_open"] = False
                record["closed_at"] = ts
                record["closed_reason"] = "link_404"
                closed_by_link += 1

    purged = store.purge(existing)
    store.save(paths.JOBS_PATH, existing)

    duration = round(time.monotonic() - started, 1)
    open_records = [r for r in existing.values() if r.get("is_open")]
    attempted = len(companies) - len(benched)

    stats = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "duration_seconds": duration,
        "companies_total": len(companies),
        "companies_by_source": dict(Counter(c["ats"] for c in companies)),
        "quarantined": len(benched),
        "fetched_ok": len(succeeded),
        "fetch_errors": errors,
        "errors_by_source": dict(errors_by_ats),
        "fetch_success_rate": round(len(succeeded) / max(attempted, 1), 3),
        "roles_matched": len(kept),
        "roles_by_track": dict(Counter(j.track for j in kept)),
        "roles_cycle_inferred": sum(1 for j in kept if j.season_inferred),
        "dropped_no_year_in_title": dropped_no_year,
        "dropped_offcycle_by_text": dropped_offcycle,
        "roles_by_source": dict(Counter(j.source for j in kept)),
        "roles_by_cycle": dict(Counter(j.season for j in kept)),
        "roles_by_category": dict(Counter(j.category for j in kept)),
        "roles_by_region": dict(
            Counter(
                (
                    "India"
                    if filters.is_india(j.location)
                    else (
                        "Remote" if filters.is_remote_or_hybrid(j.location) else "Other"
                    )
                )
                for j in kept
            )
        ),
        "posted_date_coverage": _posted_date_coverage(open_records),
        "enriched_this_run": len(enriched_ids),
        "enrichment_detail_fetches": detail_fetches,
        "purged_this_run": purged,
        "dates_repaired": dates_repaired,
        "links_checked": links_checked,
        "removed_dead_links": closed_by_link,
        "new_this_run": len(new_ids),
        "open_total": len(open_records),
        "detection_latency": _detection_latency(existing),
    }

    with open(paths.STATS_PATH, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2, ensure_ascii=False)

    _append_history(stats)
    return stats, existing, new_ids


_HISTORY_KEEP = 2000


def _append_history(stats: dict) -> None:
    line = json.dumps(
        {
            "ts": stats["generated_at"],
            "open": stats["open_total"],
            "new": stats["new_this_run"],
            "companies": stats["companies_total"],
            "ok_rate": stats["fetch_success_rate"],
            "quarantined": stats["quarantined"],
            "secs": stats["duration_seconds"],
        },
        ensure_ascii=False,
    )
    lines = []
    try:
        with open(paths.HISTORY_PATH, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        pass
    lines.append(line)
    os.makedirs(os.path.dirname(paths.HISTORY_PATH), exist_ok=True)
    with open(paths.HISTORY_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines[-_HISTORY_KEEP:]) + "\n")