"""Renders README.md, data/internships.csv, and data/hiring_companies.csv from the job store."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import urllib.parse
from datetime import UTC, datetime, timedelta
from html import unescape

from . import compensation, config, filters, paths, priority, quality, skills

# "Infosys Ltd." / "Infosys Limited" / "Infosys" should all match one line in
# companies.txt. Everything that is not a letter or digit is noise for that
# comparison, so it is stripped on both sides.
_NOISE_RE = re.compile(r"[^a-z0-9]+")

# Roles from boards outside the India scope (currently the ypatodkar VC
# directory). They are remote internships an India-scoped reader cannot
# necessarily take, so they get their own section and an explicit caveat rather
# than being mixed in with the India/Remote sections.
GLOBAL_SECTION = "Global remote (US-based companies)"


def _norm(name: str) -> str:
    return _NOISE_RE.sub("", (name or "").lower())


def _cell(value) -> str:
    """Clean and escape one value for a Markdown table cell.

    Unescapes HTML entities ('&amp;', '&#x27;') so company names and titles
    render cleanly, while still escaping literal '|' pipes and newlines.
    """
    text = unescape(str(value if value is not None else ""))
    return text.replace("|", "\\|").replace("\n", " ").replace("\r", " ")


def _seeded_company_names() -> set[str]:
    """companies.txt, lowercased, plus its punctuation-free form.

    Used only when config `company_filter` is on. Matching is by NAME and by
    normalized name — never by ATS board slug. A slug like "1kosmos-in" does
    not appear in a hand-written list of company names, which is why an
    earlier version of this file matched on it and silently dropped 110 of
    134 open roles from the README while the dashboard showed all of them.
    """
    names: set[str] = set()
    try:
        with open(paths.COMPANIES_TXT_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip().lower()
                if not line or line.startswith("#"):
                    continue
                names.add(line)
                names.add(_norm(line))
    except OSError:
        pass
    return names


def _is_seeded(company: str, seeds: set[str]) -> bool:
    low = (company or "").lower()
    return low in seeds or _norm(company) in seeds


def _flag(job: dict) -> str:
    """The "new in the last 48h" marker."""
    first_seen = job.get("first_seen_at") or ""
    try:
        dt = datetime.fromisoformat(first_seen.replace("Z", "+00:00"))
        if (datetime.now(UTC) - dt).total_seconds() < 48 * 3600:
            return " \U0001f195"
    except (ValueError, TypeError):
        pass
    return ""


def _pretty_date(job: dict) -> str:
    """Render a real posted date as 'Oct 14, 2026', or '—' when unknown."""
    posted = (job.get("posted_at") or "")[:10]
    if not posted:
        return "—"
    try:
        return datetime.strptime(posted, "%Y-%m-%d").strftime("%b %d, %Y")
    except ValueError:
        return posted


def _short_location(location: str, limit: int = 38) -> str:
    location = (location or "").strip() or "—"
    location = location.replace("\n", " ")
    if len(location) > limit:
        return location[: limit - 1].rstrip() + "…"
    return location


def _pay(job: dict) -> str:
    """Best available pay figure, marking which kind it is.

    Order matters: a figure the posting itself states (salary, stipend) beats
    one the engine inferred, and an inference is prefixed with ~ so nobody
    mistakes a benchmark for a promise.
    """
    for field, prefix in (
        ("salary", ""),
        ("stipend", ""),
        ("estimated_stipend", "~"),
        ("estimated_ctc", "~"),
    ):
        value = job.get(field)
        if value:
            return f"{prefix}{value}"
    return ""


def _specs(job: dict) -> str:
    """Pay, degree and experience as one compact cell."""
    parts = []
    if pay := _pay(job):
        parts.append(f"**{pay}**")
    if job.get("degree"):
        parts.append(str(job["degree"]))
    if job.get("experience"):
        parts.append(str(job["experience"]))
    return "<br>".join(_cell(p) for p in parts)


def _skill_tags(job: dict) -> str:
    """Up to four extracted skills as inline code tags."""
    raw = job.get("skills") or []
    if isinstance(raw, str):
        raw = [raw]
    tags = [_cell(s) for s in list(raw)[:4]]
    return " ".join(f"`{t}`" for t in tags)


def _sort_key(record: dict):
    """Newest real posted date first; undated rows sink below dated ones."""
    return (
        (record.get("posted_at") or "")[:10] or "0000-00-00",
        (record.get("first_seen_at") or ""),
    )


def _select(records: list[dict], cfg: dict, label: str) -> list[dict]:
    """Cap what a section shows, newest posted date first.

    Both caps live here rather than in the pipeline on purpose. The store is a
    record of what is actually open; trimming it at collection time would make
    upsert close the roles that were trimmed away, reporting live openings as
    taken down.
    """
    # Sections are labelled "<cycle> (India)" / "<cycle> (Remote)", but
    # section_limits in config.json is keyed by the bare cycle. Try the full
    # label first so an exact per-section override still wins, then the cycle,
    # then a global "default".
    cycle = label.split(" (")[0]
    per_company = config.max_per_company_per_track(cfg)

    if per_company > 0:
        ranked = sorted(records, key=_sort_key, reverse=True)
        if config.list_sort(cfg) == "priority":
            ranked.sort(key=priority.sort_tuple)
        seen: dict[tuple[str, str], int] = {}
        kept: list[dict] = []
        for job in ranked:
            ckey = quality.canonical_company_key(job.get("company") or "") or (job.get("company") or "").lower().strip()
            track = job.get("track") or "SIP"
            key = (ckey, track)
            if seen.get(key, 0) >= per_company:
                continue
            seen[key] = seen.get(key, 0) + 1
            kept.append(job)
        records = kept

    limit = (
        config.section_limit(cfg, label)
        or config.section_limit(cfg, cycle)
        or config.section_limit(cfg, "default")
    )
    scored = sorted(records, key=_sort_key, reverse=True)
    if config.list_sort(cfg) == "priority":
        scored.sort(key=priority.sort_tuple)
    return scored[:limit] if limit else scored


def _group(records: list[dict], cycles: list[str], rolling_label: str = "Rolling / Live Project", split_remote: bool = False) -> dict[str, list[dict]]:
    """Bucket roles by cycle (folding India Remote-First into <cycle> (India) when India-only)."""
    sections: dict[str, list[dict]] = {}
    for cycle in cycles:
        sections[f"{cycle} (India)"] = []
        if split_remote:
            sections[f"{cycle} (Remote)"] = []
    sections[f"{rolling_label} (India)"] = []
    if split_remote:
        sections[f"{rolling_label} (Remote)"] = []
    sections[GLOBAL_SECTION] = []

    for job in records:
        if job.get("scope") == "global":
            sections[GLOBAL_SECTION].append(job)
            continue
        season = job.get("season") or rolling_label
        loc = job.get("location", "")
        is_rem = split_remote and filters.is_remote_or_hybrid(loc) and not filters.is_india(loc)
        label = f"{season} (Remote)" if is_rem else f"{season} (India)"
        sections.setdefault(label, []).append(job)

    for label in sections:
        sections[label].sort(key=_sort_key, reverse=True)
    return sections


def generate(store_data: dict, stats: dict | None = None) -> dict:
    """Render README.md, data/internships.csv, data/fulltime.csv, and data/hiring_companies.csv."""
    cfg = config.load_config()
    cycle_list = config.cycles(cfg)
    rolling_label = config.rolling_label(cfg)
    repo = config.repo_slug()
    owner, _, name = repo.partition("/")
    if stats is None:
        try:
            with open(paths.STATS_PATH, encoding="utf-8") as f:
                stats = json.load(f)
        except (OSError, json.JSONDecodeError):
            stats = {}

    open_jobs = [r for r in store_data.values() if r.get("is_open")]
    open_jobs.sort(key=_sort_key, reverse=True)

    seeds: set[str] = set()
    if config.company_filter_enabled(cfg):
        seeds = _seeded_company_names()
        before = len(open_jobs)
        open_jobs = [j for j in open_jobs if _is_seeded(j.get("company", ""), seeds)]
        print(
            f"company_filter: {len(open_jobs)}/{before} roles match companies.txt"
        )

    sip_jobs = [j for j in open_jobs if (j.get("track") or "SIP") == "SIP"]
    fp_jobs = [j for j in open_jobs if (j.get("track") or "SIP") == "FP"]

    sections = _group(
        sip_jobs,
        cycle_list,
        rolling_label=rolling_label,
        split_remote=config.want_remote(cfg),
    )
    sections[GLOBAL_SECTION] = sections.pop(GLOBAL_SECTION)
    dash_url = config.dashboard_url(cfg)

    lines = [
        '<div align="center">',
        "  <h1>\U0001f1ee\U0001f1f3 India MBA SIP &amp; Final Placement Radar</h1>",
        "  <p><strong>Self-updating engine tracking MBA Summer Internships (SIP), "
        "Live Projects, and Final Placements (FP / Early-Career) across India.</strong></p>",
        "  <p>",
        f'    <a href="{dash_url}">',
        '      <img src="https://img.shields.io/badge/Live_Dashboard-000000?style=for-the-badge&logo=netlify&logoColor=white" alt="Live Dashboard" />',
        "    </a>",
        f'    <a href="https://github.com/{repo}/blob/main/data/hiring_companies.csv">',
        '      <img src="https://img.shields.io/badge/Hiring_Companies_DB-16a34a?style=for-the-badge" alt="Hiring Companies CSV" />',
        "    </a>",
        f'    <a href="https://github.com/{repo}/blob/main/data/fulltime.csv">',
        '      <img src="https://img.shields.io/badge/Full_Time_FP_CSV-0f766e?style=for-the-badge" alt="Full Time FP CSV" />',
        "    </a>",
        f'    <a href="https://{owner.lower()}.github.io/{name}/api/jobs.json">',
        '      <img src="https://img.shields.io/badge/JSON_API-007ACC?style=for-the-badge&logo=json&logoColor=white" alt="JSON API" />',
        "    </a>",
        f'    <a href="https://{owner.lower()}.github.io/{name}/feed.xml">',
        '      <img src="https://img.shields.io/badge/RSS-subscribe-e67e22?style=for-the-badge" alt="RSS" />',
        "    </a>",
        "  </p>",
        "  <p>",
        f'    <img src="https://img.shields.io/badge/SIP%20Roles-{len(sip_jobs)}-124534?style=for-the-badge" alt="SIP Roles" />',
        f'    <img src="https://img.shields.io/badge/FP%20Roles-{len(fp_jobs)}-1d4ed8?style=for-the-badge" alt="FP Roles" />',
        f'    <img src="https://img.shields.io/badge/Companies-{_company_count()}-22c55e?style=for-the-badge" alt="Companies" />',
        "    <img src=\"https://img.shields.io/badge/Updates-Every_6h-3fb950?style=for-the-badge\" alt=\"Updates\" />",
        "  </p>",
        f"  <p><em>Last updated: {datetime.now(UTC).strftime('%b %d, %Y at %H:%M UTC')}</em></p>",
        "</div>",
        "",
        "---",
        "",
        "## Summer Internships (SIP)",
        "",
    ]

    inferred_count = 0

    def _render_table(rows: list[dict], heading: str | None = None, note: str | None = None) -> None:
        nonlocal inferred_count
        if heading:
            lines.append(f"### {_cell(heading)} <kbd>{len(rows)} open</kbd>")
            lines.append("")
        if note:
            lines.append(note)
            lines.append("")
        lines.append(
            "| \U0001f3e2 Company | \U0001f4bc Role | \U0001f3f7\ufe0f Category "
            "| \U0001f4b0 Pay & Specs | \U0001f4cd Location | \U0001f4c5 Posted | \U0001f517 Apply |"
        )
        lines.append("|---|---|---|---|---|---|:---:|")
        for job in rows:
            url = job.get("url") or ""
            apply_link = f"[Apply ↗]({url})" if url else "—"
            tilde = " <sup>~</sup>" if job.get("season_inferred") else ""
            flag = _flag(job)
            if job.get("season_inferred"):
                inferred_count += 1
            specs = _specs(job) or "—"
            skills_str = _skill_tags(job)
            src_tag = config.source_bucket(job.get("source"))
            dur = job.get("duration") or filters.detect_duration(
                job.get("title", ""), job.get("season", "")
            )
            dur_note = f" `{dur}`" if dur and dur not in ("Summer SIP", "Full-Time") else ""
            lines.append(
                f"| **{_cell(job.get('company', ''))}** "
                f"| {_cell(job.get('title', ''))}{tilde}{flag}{dur_note} "
                f"| `{_cell(job.get('category', ''))}` · _{src_tag}_ "
                f"| {specs} | {_cell(_short_location(job.get('location', '')))} "
                f"| {_pretty_date(job)} | {apply_link} |"
            )
            if skills_str:
                lines.append(f"| | <sub>{skills_str}</sub> ||||||")
        lines.append("")

    for label, jobs in sections.items():
        if not jobs:
            continue
        selected = _select(jobs, cfg, label)
        if not selected:
            continue
        note = None
        if label == GLOBAL_SECTION:
            note = (
                "> Remote internships at US venture-backed companies. **Remote "
                "means remote within the employer's country** — nearly all of "
                "these are US-only and need US work authorisation. Listed "
                "separately so they are never mistaken for India-open roles."
            )
        _render_table(selected, heading=label, note=note)

    lines.append("---")
    lines.append("")
    lines.append("## Final Placements (FP) — Campus & Early-Career (0–3 Yrs)")
    lines.append("")
    if fp_jobs:
        fp_selected = _select(fp_jobs, cfg, "Final Placements (India)")
        _render_table(fp_selected)
    else:
        lines.append("_No Final Placement roles matched in the current snapshot._")
        lines.append("")

    if inferred_count:
        lines.append(
            "_~ = the title doesn't state a year; bucketed here from its posting "
            f"date ({inferred_count} of {len(open_jobs)})._"
        )
        lines.append("")

    # Recently closed.
    #
    # Restricted to roles that were ever in scope. The store also holds roles
    # that failed the region filter on their way in — Coinbase in San
    # Francisco, ACLU Kentucky — and listing those as "taken down" would claim
    # the engine once tracked them, which it did not. Someone chasing an
    # application should only see closures for roles that were real.
    window = (datetime.now(UTC) - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
    closed = [
        r
        for r in store_data.values()
        if not r.get("is_open")
        and (r.get("closed_at") or "") >= window
        and filters.region_ok(
            r.get("location", ""),
            False,
            False,
            config.want_india(cfg),
            config.want_remote(cfg),
            source=r.get("source"),
        )
    ]
    closed.sort(key=lambda r: r.get("closed_at", ""), reverse=True)
    if closed:
        lines.append("<details>")
        lines.append(
            f"<summary><strong>Recently closed</strong> — "
            f"{len(closed)} roles taken down in the last 14 days</summary>"
        )
        lines.append("")
        lines.append("| Company | Role | Cycle | Closed |")
        lines.append("|---|---|---|---|")
        for r in closed[:25]:
            lines.append(
                f"| {_cell(r.get('company', ''))} | {_cell(r.get('title', ''))} "
                f"| {_cell(r.get('season', ''))} "
                f"| {(r.get('closed_at') or '')[:10]} |"
            )
        lines.append("")
        lines.append("</details>")
        lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## Hiring timeline",
            "",
            "Internships posted per week, from each role's real published date. "
            "Redrawn automatically on every run — when this line takes off, "
            "recruiting season is open:",
            "",
            "<picture>",
            '  <source media="(prefers-color-scheme: dark)" srcset="docs/trends-dark.svg">',
            '  <img alt="Internships posted per week, from real published dates" '
            'src="docs/trends-light.svg">',
            "</picture>",
            "",
            "## How this stays current",
            "",
            _engine_line(stats, open_jobs) if stats else "",
            "",
            "## How it works",
            "",
            "A Python engine reads public company hiring feeds directly, keeps the "
            "internships that match the scope, de-duplicates across sources, records "
            "each role's published date once so it never shifts, extracts the stack "
            "and any stated pay from the posting's own text, and regenerates this "
            "page through GitHub Actions. Every list below is sorted newest posting "
            "first, and every Apply link is re-checked about once a day: a posting "
            "that comes back 404 twice running is removed rather than left for you "
            "to click. The full source is in this repo.",
            "",
            "Companies are found two ways: dataset mining for ATS tokens, and "
            "InternDoor's public seed list plus Indian MBA recruiter lists in `companies.txt`. "
            "Direct ATS roles come straight from each employer's careers system.",
            "",
            "## Scope",
            "",
            "- **Roles:** MBA Summer Internships (SIP), Live Projects, and Final Placements / "
            "Early-Career roles (0–3 yrs) across 9 domains "
            "(Consulting & Strategy, Finance & Markets, Product Management, Marketing & Brand, "
            "Sales & Growth, Operations & Supply Chain, HR & People, General Management, Business Analytics)",
            "- **Region:** India (strictly India-located roles)",
            f"- **Cycles:** {', '.join(cycle_list)}, {rolling_label}, Full-Time (2027)",
            "- **CSV Exports:** [`data/hiring_companies.csv`](data/hiring_companies.csv) (deduplicated company tracker), "
            "[`data/internships.csv`](data/internships.csv) (SIP), & [`data/fulltime.csv`](data/fulltime.csv) (FP)",
            "",
            "## Platforms polled",
            "",
            _platform_line(),
            "",
            "## Contributing",
            "",
            "Add a company to `companies.txt` and run `python run.py discover`. "
            "See [CONTRIBUTING.md](CONTRIBUTING.md).",
            "",
            "## Legend",
            "",
            "- `~` on the cycle — the title states no year; bucketed from the "
            "posting date",
            "- \U0001f195 — first seen in the last 48 hours",
            "- **Bold** pay — quoted by the company",
            "- ~Pay~ with a tilde — inferred, not stated by the company",
            "",
            "_Roles can close at any time — always confirm on the company's page "
            "before applying._",
            "",
        ]
    )

    os.makedirs(os.path.dirname(paths.README_PATH), exist_ok=True)
    with open(paths.README_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    _write_csv(sip_jobs)
    _write_fulltime_csv(fp_jobs)
    hiring_companies_count = _write_hiring_companies_csv(open_jobs)

    return {
        "open": len(open_jobs),
        "sip": len(sip_jobs),
        "fp": len(fp_jobs),
        "companies": _company_count(),
        "hiring_companies": hiring_companies_count,
    }


def _engine_line(stats: dict, open_jobs: list[dict]) -> str:
    """One honest sentence about what the last run actually did."""
    companies = stats.get("companies_total") or 0
    platforms = len(stats.get("companies_by_source") or {})
    ok_rate = stats.get("fetch_success_rate")
    coverage = stats.get("posted_date_coverage")
    latency = (stats.get("detection_latency") or {}).get("median_minutes")

    bits = [f"**{companies:,} companies** across **{platforms} ATS platforms**"]
    if isinstance(ok_rate, (int, float)):
        bits.append(f"{int(ok_rate * 100)}% fetch success")
    if isinstance(coverage, (int, float)):
        bits.append(f"real posted dates on {int(coverage * 100)}% of open roles")
    if isinstance(latency, (int, float)):
        bits.append(f"median detection lag {latency / 60:.1f}h")
    return (
        "_Engine (last run): "
        + " · ".join(bits)
        + ". One async pass every 6 hours, with retry/backoff, per-host rate "
        "limits and a circuit breaker that quarantines dead endpoints._"
    )


def _platform_line() -> str:
    """Group the registry by platform family, biggest first."""
    try:
        with open(paths.COMPANIES_PATH, encoding="utf-8") as f:
            registry = json.load(f)
    except (OSError, json.JSONDecodeError):
        return "_(registry unavailable)_"

    families = {
        "Applicant tracking systems": (
            "workday", "greenhouse", "lever", "ashby", "smartrecruiters",
            "workable", "oracle", "rippling", "breezy", "recruitee", "eightfold",
            "icims", "successfactors", "darwinbox", "keka",
        ),
        "Custom careers scrapers": ("google", "bloomberg", "bytedance", "uber", "custom"),
        "Indian job portals": ("internshala", "naukri", "instahyre", "unstop"),
        "Aggregators": ("linkedin", "indeed", "wellfound", "amazon", "yc_waas"),
    }
    counts: dict[str, int] = {}
    for company in registry:
        ats = company.get("ats", "?")
        for label, members in families.items():
            if ats in members:
                counts[label] = counts.get(label, 0) + 1
                break
        else:
            counts["Other"] = counts.get("Other", 0) + 1

    return "\n".join(
        f"- **{label}** — {n:,} companies" for label, n in sorted(
            counts.items(), key=lambda kv: -kv[1]
        )
    )


def _company_count() -> int:
    try:
        with open(paths.COMPANIES_PATH, encoding="utf-8") as f:
            return len(json.load(f))
    except (OSError, json.JSONDecodeError):
        return 0


_CSV_FIELDS = [
    "company",
    "source_type",
    "signal_tier",
    "title",
    "duration",
    "season",
    "season_inferred",
    "category",
    "location",
    "salary",
    "stipend",
    "estimated_stipend",
    "estimated_ctc",
    "pay_source",
    "degree",
    "experience",
    "skills",
    "posted_at",
    "first_seen_at",
    "url",
]


def _write_csv(jobs: list[dict]) -> None:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Company",
            "Source/ATS Type",
            "Signal Tier",
            "Title",
            "Duration",
            "Cycle",
            "Cycle Inferred",
            "Domain",
            "Location",
            "Salary",
            "Stipend",
            "Est. Stipend",
            "Est. CTC",
            "Pay Source",
            "Degree",
            "Experience",
            "Skills",
            "Posted",
            "First Seen",
            "URL",
        ]
    )
    for job in jobs:
        row = []
        for field in _CSV_FIELDS:
            if field == "source_type":
                value = config.source_type_label(job.get("source"))
            elif field == "duration":
                value = job.get("duration") or filters.detect_duration(
                    job.get("title", ""), job.get("season", "")
                )
            elif field == "signal_tier":
                value = job.get("signal_tier") or priority.signal_tier(
                    job.get("company", ""), job.get("source")
                )
            else:
                value = job.get(field)
            if field == "skills" and isinstance(value, list):
                value = "; ".join(value)
            if field == "posted_at":
                value = (value or "")[:10]
            row.append("" if value is None else value)
        writer.writerow(row)
    os.makedirs(os.path.dirname(paths.CSV_PATH), exist_ok=True)
    with open(paths.CSV_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())


def _write_fulltime_csv(jobs: list[dict]) -> None:
    """Write FP-only roles (data/fulltime.csv) including parsed CTC bounds."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Company",
            "Source/ATS Type",
            "Signal Tier",
            "Title",
            "Domain",
            "Location",
            "CTC",
            "CTC Min (LPA)",
            "CTC Max (LPA)",
            "Est. CTC",
            "Degree",
            "Experience",
            "Skills",
            "Posted",
            "First Seen",
            "URL",
        ]
    )
    for job in jobs:
        skills_val = job.get("skills")
        if isinstance(skills_val, list):
            skills_val = "; ".join(skills_val)
        writer.writerow(
            [
                job.get("company") or "",
                config.source_type_label(job.get("source")),
                job.get("signal_tier")
                or priority.signal_tier(job.get("company", ""), job.get("source")),
                job.get("title") or "",
                job.get("category") or "",
                job.get("location") or "",
                job.get("salary") or job.get("stipend") or "",
                "" if job.get("ctc_min_lpa") is None else job.get("ctc_min_lpa"),
                "" if job.get("ctc_max_lpa") is None else job.get("ctc_max_lpa"),
                job.get("estimated_ctc") or "",
                job.get("degree") or "",
                job.get("experience") or "",
                skills_val or "",
                (job.get("posted_at") or "")[:10],
                job.get("first_seen_at") or "",
                job.get("url") or "",
            ]
        )
    os.makedirs(os.path.dirname(paths.FULLTIME_CSV_PATH), exist_ok=True)
    with open(paths.FULLTIME_CSV_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())


def _company_group_key(name: str) -> str:
    """Fold company names for deduplicating hiring company rows."""
    key = quality.canonical_company_key(name)
    return key or _norm(name) or (name or "").strip().lower()


def linkedin_hr_search_url(company: str) -> str:
    """One-click Google X-Ray search for Campus Recruiting / TA profiles in India on LinkedIn."""
    clean = quality.clean_company_for_search(company)
    query = (
        f'site:linkedin.com/in "{clean}" '
        f'("Campus" OR "University Recruiting" OR "Talent Acquisition" OR "HRBP") India'
    )
    encoded = urllib.parse.quote_plus(query)
    return f"https://www.google.com/search?q={encoded}"


def _best_benchmark(company: str, jobs: list[dict]) -> str:
    """Pick stated pay first, else seeded/cached MBA benchmark."""
    for j in jobs:
        if pay := _pay(j):
            return pay
    norm = compensation.normalize_company(company)
    for key, val in compensation.SEEDED_BENCHMARKS.items():
        if norm == key or (norm and norm.startswith(key)):
            stipend = val.get("stipend")
            ctc = val.get("ctc")
            if stipend and ctc:
                return f"~{stipend} (CTC {ctc})"
            if stipend:
                return f"~{stipend}"
    return ""


def build_hiring_companies(jobs: list[dict]) -> list[dict]:
    """Deduplicate active jobs into one structured outreach record per company."""
    grouped: dict[str, list[dict]] = {}
    for job in jobs:
        comp = unescape((job.get("company") or "").strip())
        if not comp:
            continue
        grouped.setdefault(_company_group_key(comp), []).append(job)

    entries: list[tuple[tuple, dict]] = []
    for key, group in grouped.items():
        direct_jobs = [j for j in group if not config.is_portal_source(j.get("source"))]
        portal_jobs = [j for j in group if config.is_portal_source(j.get("source"))]
        sip_group = [j for j in group if (j.get("track") or "SIP") == "SIP"]
        fp_group = [j for j in group if (j.get("track") or "SIP") == "FP"]

        if sip_group and fp_group:
            tracks_label = "SIP + FP"
        elif fp_group:
            tracks_label = "FP"
        else:
            tracks_label = "SIP"

        name_pool = direct_jobs or group
        raw_display = min(
            (unescape(str(j.get("company") or "")).strip() for j in name_pool if j.get("company")),
            key=lambda n: (len(n), n.lower()),
            default="",
        )
        display_name = quality.preferred_company_name(raw_display, is_direct=bool(direct_jobs))

        if direct_jobs and portal_jobs:
            coarse_type = "Mixed"
        elif direct_jobs:
            coarse_type = "ATS Direct"
        else:
            coarse_type = "Portal"

        src_labels: list[str] = []
        for j in sorted(group, key=lambda r: config.is_portal_source(r.get("source"))):
            lbl = config.source_type_label(j.get("source"))
            if lbl not in src_labels:
                src_labels.append(lbl)

        domains = sorted({unescape(str(j.get("category") or "")).strip() for j in group if j.get("category")})
        sip_domains = sorted({unescape(str(j.get("category") or "")).strip() for j in sip_group if j.get("category")})
        fp_domains = sorted({unescape(str(j.get("category") or "")).strip() for j in fp_group if j.get("category")})
        fn_order = {fn: idx for idx, fn in enumerate(skills.MBA_FUNCTIONS)}

        def _extract_functions(pool: list[dict]) -> list[str]:
            fns = {
                (j.get("function") or skills.classify_function(
                    unescape(str(j.get("title") or "")),
                    unescape(str(j.get("description") or "")),
                ))
                for j in pool
            }
            return sorted(fns, key=lambda fn: fn_order.get(fn, 99))

        functions = _extract_functions(group)
        sip_functions = _extract_functions(sip_group)
        fp_functions = _extract_functions(fp_group)
        cycles = sorted({str(j.get("season") or "").strip() for j in group if j.get("season")})

        def _extract_cities(pool: list[dict]) -> list[str]:
            out: list[str] = []
            for j in pool:
                raw_loc = unescape((j.get("location") or "").strip())
                for part in re.split(r"[;|/]", raw_loc):
                    c = part.strip()
                    if c and c != "—" and c not in out:
                        out.append(c)
            return out

        cities = _extract_cities(group)
        sip_cities = _extract_cities(sip_group)
        fp_cities = _extract_cities(fp_group)

        stipend = _best_benchmark(display_name, group)
        sip_pay = _best_benchmark(display_name, sip_group) if sip_group else ""
        fp_pay = _best_benchmark(display_name, fp_group) if fp_group else ""

        ordered = sorted(
            group,
            key=lambda r: (
                0 if not config.is_portal_source(r.get("source")) else 1,
                int(r.get("signal_tier") or priority.signal_tier(r.get("company", ""), r.get("source"))),
                -(int((r.get("posted_at") or "0000-00-00")[:10].replace("-", "")) if re.match(r"^\d{4}-\d{2}-\d{2}", (r.get("posted_at") or "")[:10]) else 0),
            ),
        )
        top_titles: list[str] = []
        for r in ordered:
            t = unescape((r.get("title") or "").strip())
            if t and t not in top_titles:
                top_titles.append(t)
            if len(top_titles) >= 3:
                break

        sample_url = next((j.get("url") or "" for j in ordered if j.get("url")), "")
        sip_url = next((j.get("url") or "" for j in ordered if (j.get("track") or "SIP") == "SIP" and j.get("url")), "")
        fp_url = next((j.get("url") or "" for j in ordered if (j.get("track") or "SIP") == "FP" and j.get("url")), "")
        hr_url = linkedin_hr_search_url(display_name)
        best_tier = min(
            int(j.get("signal_tier") or priority.signal_tier(display_name, j.get("source")))
            for j in group
        )

        first_seen_dates = [
            (j.get("first_seen_at") or "")[:10]
            for j in group
            if (j.get("first_seen_at") or "")[:10]
        ]
        first_seen = min(first_seen_dates) if first_seen_dates else ""

        sort_meta = (
            0 if direct_jobs else 1,
            0 if tracks_label == "SIP + FP" else 1,
            best_tier,
            priority.rank(display_name),
            -len(group),
            display_name.lower(),
        )
        entries.append(
            (
                sort_meta,
                {
                    "company": display_name,
                    "company_key": key,
                    "source_type": coarse_type,
                    "source_detail": "; ".join(src_labels),
                    "is_direct": bool(direct_jobs),
                    "signal_tier": best_tier,
                    "tracks": tracks_label,
                    "sip_count": len(sip_group),
                    "fp_count": len(fp_group),
                    "active_roles": len(group),
                    "top_roles": "; ".join(top_titles),
                    "domains": domains,
                    "sip_domains": sip_domains,
                    "fp_domains": fp_domains,
                    "functions": functions,
                    "sip_functions": sip_functions,
                    "fp_functions": fp_functions,
                    "cycles": cycles,
                    "cities": cities or ["India"],
                    "sip_cities": sip_cities or (["India"] if sip_group else []),
                    "fp_cities": fp_cities or (["India"] if fp_group else []),
                    "stipend": stipend,
                    "sip_pay": sip_pay,
                    "fp_pay": fp_pay,
                    "sample_url": sample_url,
                    "sip_url": sip_url,
                    "fp_url": fp_url,
                    "linkedin_hr_search_url": hr_url,
                    "find_hr_url": hr_url,
                    "first_seen": first_seen,
                },
            )
        )

    entries.sort(key=lambda item: item[0])
    return [item[1] for item in entries]


def _write_hiring_companies_csv(jobs: list[dict]) -> int:
    """Write deduplicated data/hiring_companies.csv for outreach tracking."""
    companies = build_hiring_companies(jobs)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Company",
            "Tracks",
            "SIP_Count",
            "FP_Count",
            "Signal_Tier",
            "source_type",
            "Source/ATS Detail",
            "Active MBA Roles Count",
            "Top_Roles",
            "Domains",
            "Cities",
            "Stipend/Benchmark",
            "Sample Role URL",
            "Find_HR_URL",
            "First Seen Date",
        ]
    )
    for c in companies:
        cities_list = c["cities"]
        cities_str = "; ".join(cities_list[:8]) + (" (+more)" if len(cities_list) > 8 else "")
        writer.writerow(
            [
                c["company"],
                c["tracks"],
                c["sip_count"],
                c["fp_count"],
                c["signal_tier"],
                c["source_type"],
                c["source_detail"],
                c["active_roles"],
                c["top_roles"],
                "; ".join(c["domains"]),
                cities_str or "India",
                c["stipend"],
                c["sample_url"],
                c["find_hr_url"],
                c["first_seen"],
            ]
        )

    os.makedirs(os.path.dirname(paths.HIRING_COMPANIES_CSV_PATH), exist_ok=True)
    with open(paths.HIRING_COMPANIES_CSV_PATH, "w", encoding="utf-8", newline="") as f:
        f.write(buf.getvalue())
    return len(companies)