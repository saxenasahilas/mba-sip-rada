"""Generate an Editorial Financial Terminal dashboard for docs/index.html.

Warm alabaster canvas (#F7F6F2), crisp white surfaces (#FFFFFF), hairline
borders (#E6E4DD), charcoal ink (#161614), Deep Forest accent (#124534),
Newsreader masthead serif + Inter body + tabular-nums/JetBrains Mono figures.

Features:
  - Executive masthead ("India MBA SIP Desk") with live status pill & Export menu
  - Unified 4-metric horizontal ribbon (Companies, Direct ATS, Active Roles, New Today)
  - Single-row command bar with "/" search shortcut & multi-select filter popovers
  - Removable active filter chips (shown only when filters are active)
  - Two tabs: Hiring Companies (default) and All Roles
  - Company monograms, normalized City +N hover badge, 2-tier Stipend/CTC, "05 Dec" dates
  - Interactive OUTREACH status dropdown (Pending / Contacted / Skip) saved in localStorage
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from html import escape

from . import config, filters, paths, priority, readme


def _sort_key(r: dict):
    return ((r.get("posted_at") or "")[:10], (r.get("first_seen_at") or ""))


def _city_bucket(loc: str) -> list[str]:
    low = (loc or "").lower()
    buckets: list[str] = []
    checks = [
        ("Bengaluru", ("bengaluru", "bangalore")),
        ("Mumbai", ("mumbai", "navi mumbai", "thane")),
        ("Delhi NCR", ("delhi", "new delhi", "gurugram", "gurgaon", "noida", "faridabad", "ghaziabad")),
        ("Hyderabad", ("hyderabad",)),
        ("Pune", ("pune", "pimpri")),
        ("Chennai", ("chennai",)),
        ("Kolkata", ("kolkata",)),
        ("Ahmedabad", ("ahmedabad",)),
    ]
    for label, tokens in checks:
        if any(re.search(rf"\b{re.escape(t)}\b", low) for t in tokens):
            buckets.append(label)
    if not buckets and "india" in low:
        buckets.append("Pan-India")
    return buckets


_NOISE_CITY_RE = re.compile(
    r"\b(general\s+office|metropolitan\s+region|division|district|india|remote[- ]?first)\b",
    re.I,
)
_STATE_TAIL_RE = re.compile(
    r",?\s*\b(maharashtra|karnataka|telangana|tamil\s+nadu|haryana|uttar\s+pradesh|"
    r"delhi|rajasthan|gujarat|odisha|west\s+bengal|kerala|punjab|madhya\s+pradesh|"
    r"chhattisgarh|jharkhand|bihar|ka|mh|ts|tn|dl|hr|gj|up|wb|ap|pb)\b",
    re.I,
)


def _clean_city(raw: str) -> str:
    """Turn 'MUMBAI GENERAL OFFICE' or 'Pune Division, Maharashtra, India' -> 'Mumbai'/'Pune'."""
    s = (raw or "").strip()
    if not s or s == "—":
        return "India"
    # Strip leading "India - " prefix
    s = re.sub(r"^india\s*[-–/]\s*", "", s, flags=re.I)
    s = _STATE_TAIL_RE.sub("", s)
    s = _NOISE_CITY_RE.sub("", s)
    s = re.sub(r"[\s,/-]+$", "", re.sub(r"^[\s,/-]+", "", s))
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;-")
    if not s:
        return "India"
    # Title-case shouting uppercase strings; normalize Bangalore -> Bengaluru, Gurgaon -> Gurugram
    if s.isupper() or s.islower():
        s = s.title()
    s = re.sub(r"\bBangalore\b", "Bengaluru", s, flags=re.I)
    s = re.sub(r"\bGurgaon\b", "Gurugram", s, flags=re.I)
    return s


def _monogram(name: str) -> str:
    words = [w for w in re.findall(r"[A-Za-z0-9]+", name or "") if w.lower() not in ("the", "pvt", "ltd", "inc", "india")]
    if not words:
        return "CO"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def _split_pay(pay: str) -> tuple[str, str]:
    """Split '~₹1.25L–1.75L/mo (CTC 28–34 LPA)' into ('~₹1.25L–1.75L/mo', 'CTC 28–34 LPA')."""
    s = (pay or "").strip()
    if not s:
        return "", ""
    m = re.match(r"^(.*?)\s*\((CTC[^)]+)\)\s*$", s, re.I)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return s, ""


def _safe_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def generate(store_data: dict, stats: dict) -> None:
    open_jobs = [r for r in store_data.values() if r.get("is_open")]
    open_jobs.sort(key=_sort_key, reverse=True)
    open_jobs.sort(key=priority.sort_tuple)

    companies = readme.build_hiring_companies(open_jobs)
    direct_count = sum(1 for c in companies if c.get("is_direct"))
    tier1_direct_count = sum(1 for c in companies if c.get("is_direct") and c.get("signal_tier") == 1)
    sip_total = sum(1 for r in open_jobs if (r.get("track") or "SIP") == "SIP")
    fp_total = sum(1 for r in open_jobs if (r.get("track") or "SIP") == "FP")
    updated = datetime.now(UTC).strftime("%b %d, %H:%M UTC")
    repo = config.repo_slug()
    boards_total = f"{stats.get('companies_total', 0):,}"
    fetch_pct = f"{int(stats.get('fetch_success_rate', 0) * 100)}%"
    new_today = stats.get("new_this_run", 0)

    company_payload = []
    city_counts: Counter = Counter()
    for c in companies:
        city_tags = sorted({b for loc in c["cities"] for b in _city_bucket(loc)})
        for b in city_tags:
            city_counts[b] += 1
        cleaned_cities: list[str] = []
        for loc in c["cities"]:
            cc = _clean_city(loc)
            if cc and cc not in cleaned_cities:
                cleaned_cities.append(cc)
        if not cleaned_cities:
            cleaned_cities = ["India"]
        pay_main, pay_sub = _split_pay(c["stipend"])
        sip_main, sip_sub = _split_pay(c.get("sip_pay") or "")
        fp_main, fp_sub = _split_pay(c.get("fp_pay") or "")
        company_payload.append(
            {
                "key": c["company_key"],
                "company": c["company"],
                "mono": _monogram(c["company"]),
                "source_type": c["source_type"],
                "source_detail": c.get("source_detail") or c["source_type"],
                "src_kind": "ATS Direct" if c["is_direct"] else "Portal",
                "signal_tier": c.get("signal_tier", 2),
                "tracks": c.get("tracks", "SIP"),
                "sip_count": c.get("sip_count", 0),
                "fp_count": c.get("fp_count", 0),
                "active_roles": c["active_roles"],
                "top_roles": c.get("top_roles", ""),
                "domains": c["domains"],
                "sip_domains": c.get("sip_domains") or c["domains"],
                "fp_domains": c.get("fp_domains") or c["domains"],
                "cycles": c["cycles"],
                "primary_city": cleaned_cities[0],
                "all_cities": cleaned_cities,
                "city_tags": city_tags,
                "pay_main": pay_main,
                "pay_sub": pay_sub,
                "sip_pay_main": sip_main or pay_main,
                "sip_pay_sub": sip_sub or pay_sub,
                "fp_pay_main": fp_main or pay_main,
                "fp_pay_sub": fp_sub or pay_sub,
                "stipend": c["stipend"],
                "sample_url": c["sample_url"],
                "sip_url": c.get("sip_url") or c["sample_url"],
                "fp_url": c.get("fp_url") or c["sample_url"],
                "linkedin_hr_search_url": c.get("find_hr_url") or c.get("linkedin_hr_search_url") or "",
                "first_seen": c["first_seen"],
            }
        )

    roles_payload = []
    by_category: dict[str, int] = {}
    for r in open_jobs:
        cat = r.get("category") or "General Management"
        by_category[cat] = by_category.get(cat, 0) + 1
        salary = (
            r.get("salary")
            or r.get("stipend")
            or r.get("estimated_stipend")
            or r.get("estimated_ctc")
            or ""
        )
        pay_main, pay_sub = _split_pay(str(salary))
        src_kind = config.source_bucket(r.get("source"))
        track = r.get("track") or "SIP"
        dur = r.get("duration") or (
            "Full-Time" if track == "FP" else filters.detect_duration(r.get("title") or "", r.get("season") or "")
        )
        raw_loc = (r.get("location") or "").strip() or "India"
        clean_locs = []
        for part in re.split(r"[;|/]", raw_loc):
            cc = _clean_city(part)
            if cc and cc not in clean_locs:
                clean_locs.append(cc)
        if not clean_locs:
            clean_locs = ["India"]
        roles_payload.append(
            {
                "company": r.get("company") or "",
                "mono": _monogram(r.get("company") or ""),
                "track": track,
                "source_type": config.source_type_label(r.get("source")),
                "src_kind": src_kind,
                "signal_tier": int(r.get("signal_tier") or priority.signal_tier(r.get("company") or "", r.get("source"))),
                "title": r.get("title") or "",
                "duration": dur,
                "cycle": r.get("season") or "",
                "inferred": bool(r.get("season_inferred")),
                "domain": cat,
                "primary_city": clean_locs[0],
                "all_cities": clean_locs,
                "location": raw_loc,
                "city_tags": _city_bucket(raw_loc),
                "ctc_min_lpa": r.get("ctc_min_lpa"),
                "ctc_max_lpa": r.get("ctc_max_lpa"),
                "pay_main": pay_main,
                "pay_sub": pay_sub,
                "pay": str(salary),
                "skills": [str(s) for s in (r.get("skills") or [])[:4]],
                "posted": (r.get("posted_at") or "")[:10],
                "first_seen": (r.get("first_seen_at") or "")[:10],
                "url": r.get("url") or "",
            }
        )

    domains = sorted(by_category.keys())
    cycles = sorted({r["cycle"] for r in roles_payload if r["cycle"]})
    top_cities = [city for city, _ in city_counts.most_common(10)]

    html_doc = f"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>India MBA Career Desk — SIP &amp; Final Placements Radar</title>
<meta name="description" content="India MBA summer internships (SIP), Live Projects, and Final Placements (FP) intelligence desk.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&family=Newsreader:opsz,wght@6..72,500;6..72,600&display=swap" rel="stylesheet">
<style>
  :root {{
    --bg: #F7F6F2;
    --surface: #FFFFFF;
    --surface-hover: #FAF9F5;
    --surface-muted: #F2F0EA;
    --line: #E6E4DD;
    --line-strong: #D6D3C9;
    --ink: #161614;
    --stone: #66645E;
    --stone-light: #949188;
    --forest: #124534;
    --forest-hover: #0C3125;
    --forest-bg: #ECF5F0;
    --gold: #9A6700;
    --gold-bg: #FDF6E7;
    --gold-dot: #C98A12;
    --skip-bg: #F2F1EC;
    --skip-dot: #9C9A92;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font: 13.5px/1.5 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    -webkit-font-smoothing: antialiased;
  }}
  .num, .mono {{
    font-variant-numeric: tabular-nums;
  }}
  .mono {{
    font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace;
    font-size: 12px;
  }}
  .wrap {{
    max-width: 1260px;
    margin: 0 auto;
    padding: 24px 24px 64px;
  }}

  /* Masthead */
  .masthead {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 16px;
    padding-bottom: 18px;
    border-bottom: 1px solid var(--line);
    margin-bottom: 16px;
  }}
  .mast-left {{
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 12px;
  }}
  h1 {{
    margin: 0;
    font-family: 'Newsreader', Georgia, serif;
    font-weight: 500;
    font-size: 28px;
    letter-spacing: -0.02em;
    line-height: 1.15;
    color: var(--ink);
  }}
  .live-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 3px 10px;
    border-radius: 999px;
    background: var(--surface);
    border: 1px solid var(--line);
    color: var(--stone);
    font-size: 11.5px;
    font-weight: 500;
    cursor: default;
  }}
  .live-dot {{
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--forest);
  }}

  .mast-actions {{
    display: flex;
    align-items: center;
    gap: 8px;
  }}
  /* Export & Action Dropdowns */
  .dropdown-wrap {{
    position: relative;
    display: inline-block;
  }}
  .pat-pop {{
    position: absolute;
    right: 0;
    top: calc(100% + 6px);
    width: 340px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 10px;
    box-shadow: 0 12px 32px rgba(22, 22, 20, 0.1);
    padding: 14px;
    z-index: 45;
    display: none;
  }}
  .pat-pop.open {{ display: block; }}
  .pat-pop h3 {{
    margin: 0 0 6px;
    font-size: 13px;
    font-weight: 600;
    color: var(--ink);
  }}
  .pat-pop p {{
    margin: 0 0 10px;
    font-size: 12px;
    color: var(--stone);
    line-height: 1.45;
  }}
  .pat-pop input {{
    width: 100%;
    border: 1px solid var(--line-strong);
    border-radius: 7px;
    padding: 7px 10px;
    font-size: 12.5px;
    font-family: 'JetBrains Mono', monospace;
    color: var(--ink);
    background: var(--bg);
    margin-bottom: 10px;
  }}
  .pat-pop input:focus {{
    outline: none;
    border-color: var(--forest);
    background: var(--surface);
  }}
  .pat-actions {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }}
  .pat-link {{
    font-size: 11.5px;
    color: var(--forest);
    text-decoration: none;
    font-weight: 500;
  }}
  .pat-link:hover {{ text-decoration: underline; }}
  .live-pill a {{
    color: var(--forest);
    text-decoration: none;
    font-weight: 600;
  }}
  .live-pill a:hover {{ text-decoration: underline; }}
  .live-dot.running {{
    background: var(--gold-dot);
    animation: pulse 1.4s infinite ease-in-out;
  }}
  @keyframes pulse {{
    0%, 100% {{ opacity: 1; }}
    50% {{ opacity: 0.35; }}
  }}
  .btn {{
    background: var(--surface);
    color: var(--ink);
    border: 1px solid var(--line-strong);
    border-radius: 8px;
    padding: 7px 13px;
    font-size: 12.5px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    transition: border-color .15s, background .15s;
  }}
  .btn:hover {{
    background: var(--surface-hover);
    border-color: var(--stone);
  }}
  .btn-primary {{
    background: var(--forest);
    color: #FFFFFF;
    border-color: var(--forest);
  }}
  .btn-primary:hover {{
    background: var(--forest-hover);
    border-color: var(--forest-hover);
  }}
  .menu-pop {{
    position: absolute;
    right: 0;
    top: calc(100% + 6px);
    min-width: 230px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 10px;
    box-shadow: 0 10px 28px rgba(22, 22, 20, 0.08);
    padding: 5px;
    z-index: 40;
    display: none;
  }}
  .menu-pop.open {{ display: block; }}
  .menu-item {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    width: 100%;
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 8px 10px;
    font-size: 12.5px;
    font-weight: 500;
    font-family: inherit;
    color: var(--ink);
    text-decoration: none;
    text-align: left;
    cursor: pointer;
  }}
  .menu-item:hover {{
    background: var(--surface-hover);
    color: var(--forest);
  }}
  .menu-sub {{
    color: var(--stone-light);
    font-size: 11px;
  }}

  /* Unified Metric Ribbon */
  .ribbon {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 10px;
    margin-bottom: 16px;
    overflow: hidden;
  }}
  .rib-cell {{
    padding: 13px 18px;
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
  }}
  .rib-cell + .rib-cell {{
    border-left: 1px solid var(--line);
  }}
  .rib-lbl {{
    color: var(--stone);
    font-size: 12px;
    font-weight: 500;
  }}
  .rib-val {{
    font-size: 20px;
    font-weight: 600;
    letter-spacing: -0.02em;
    color: var(--ink);
  }}
  @media (max-width: 780px) {{
    .ribbon {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .rib-cell:nth-child(3) {{ border-left: none; border-top: 1px solid var(--line); }}
    .rib-cell:nth-child(4) {{ border-top: 1px solid var(--line); }}
  }}

  /* Tabs & Outreach Summary */
  .nav-bar {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
  }}
  .tabs {{
    display: inline-flex;
    gap: 4px;
    background: var(--surface-muted);
    padding: 3px;
    border-radius: 9px;
    border: 1px solid var(--line);
  }}
  .tab {{
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 6px 14px;
    font-size: 13px;
    font-weight: 600;
    font-family: inherit;
    color: var(--stone);
    cursor: pointer;
    transition: all .12s;
  }}
  .tab:hover {{ color: var(--ink); }}
  .tab.active {{
    background: var(--surface);
    color: var(--forest);
    box-shadow: 0 1px 2px rgba(22, 22, 20, 0.05);
  }}
  .outreach-meta {{
    display: flex;
    align-items: center;
    gap: 14px;
    font-size: 12px;
    color: var(--stone);
  }}
  .dot-lbl {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
  }}
  .sdot {{
    width: 7px;
    height: 7px;
    border-radius: 50%;
    display: inline-block;
  }}
  .sdot.pending {{ background: var(--gold-dot); }}
  .sdot.contacted {{ background: var(--forest); }}
  .sdot.skip {{ background: var(--skip-dot); }}

  /* Single-Row Command Bar */
  .cmd-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 10px;
    padding: 7px 10px;
    margin-bottom: 10px;
  }}
  .search-box {{
    position: relative;
    flex: 1;
    min-width: 220px;
    display: flex;
    align-items: center;
  }}
  .search-box input {{
    width: 100%;
    border: 1px solid transparent;
    background: transparent;
    color: var(--ink);
    font-size: 13px;
    font-family: inherit;
    padding: 6px 34px 6px 8px;
    border-radius: 6px;
  }}
  .search-box input::placeholder {{ color: var(--stone-light); }}
  .search-box input:focus {{
    outline: none;
    background: var(--surface-hover);
    border-color: var(--forest);
  }}
  .kbd-hint {{
    position: absolute;
    right: 8px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 11px;
    color: var(--stone-light);
    border: 1px solid var(--line);
    background: var(--bg);
    padding: 1px 6px;
    border-radius: 4px;
    pointer-events: none;
  }}
  .filter-group {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }}
  .ms-wrap {{
    position: relative;
  }}
  .ms-btn {{
    background: var(--bg);
    color: var(--ink);
    border: 1px solid var(--line);
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12.5px;
    font-weight: 500;
    font-family: inherit;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    white-space: nowrap;
  }}
  .ms-btn:hover {{
    border-color: var(--line-strong);
    background: var(--surface-hover);
  }}
  .ms-btn.has-val {{
    background: var(--forest-bg);
    border-color: rgba(18, 69, 52, 0.25);
    color: var(--forest);
    font-weight: 600;
  }}
  .ms-cnt {{
    font-variant-numeric: tabular-nums;
    font-size: 11px;
    font-weight: 600;
  }}
  .ms-pop {{
    position: absolute;
    right: 0;
    top: calc(100% + 6px);
    min-width: 225px;
    max-height: 280px;
    overflow-y: auto;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 10px;
    box-shadow: 0 10px 28px rgba(22, 22, 20, 0.09);
    padding: 6px;
    z-index: 35;
    display: none;
  }}
  .ms-pop.open {{ display: block; }}
  .ms-opt {{
    display: flex;
    align-items: center;
    gap: 8px;
    padding: 6px 8px;
    border-radius: 6px;
    font-size: 12.5px;
    color: var(--ink);
    cursor: pointer;
    user-select: none;
  }}
  .ms-opt:hover {{ background: var(--surface-hover); }}
  .ms-opt input {{ accent-color: var(--forest); margin: 0; cursor: pointer; }}

  /* Active Removable Chips Strip (hidden when empty) */
  .active-chips {{
    display: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-bottom: 10px;
  }}
  .active-chips.show {{ display: flex; }}
  .achip {{
    display: inline-flex;
    align-items: center;
    gap: 5px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 999px;
    padding: 3px 9px;
    font-size: 11.5px;
    color: var(--ink);
  }}
  .achip button {{
    background: none;
    border: none;
    color: var(--stone);
    cursor: pointer;
    font-size: 13px;
    line-height: 1;
    padding: 0 1px;
  }}
  .achip button:hover {{ color: var(--ink); }}
  .clear-all {{
    background: none;
    border: none;
    color: var(--forest);
    font-size: 11.5px;
    font-weight: 600;
    cursor: pointer;
    padding: 3px 6px;
    font-family: inherit;
  }}
  .clear-all:hover {{ text-decoration: underline; }}

  /* Data Table */
  .table-shell {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 10px;
    overflow: hidden;
  }}
  .table-scroll {{
    overflow-x: auto;
    max-height: 74vh;
    overflow-y: auto;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }}
  thead th {{
    position: sticky;
    top: 0;
    z-index: 5;
    background: #FAF9F5;
    border-bottom: 1px solid var(--line);
    color: var(--stone);
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    text-align: left;
    padding: 10px 12px;
    white-space: nowrap;
  }}
  tbody td {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--line);
    vertical-align: middle;
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr:hover {{ background: var(--surface-hover); }}
  tbody tr.row-skip {{ opacity: 0.55; }}

  .comp-cell {{
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 180px;
  }}
  .mono-avatar {{
    width: 28px;
    height: 28px;
    border-radius: 7px;
    background: var(--surface-muted);
    border: 1px solid var(--line);
    color: #4A4842;
    font-size: 11px;
    font-weight: 600;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    letter-spacing: 0.02em;
  }}
  .comp-name {{
    font-weight: 600;
    color: var(--ink);
    line-height: 1.3;
  }}
  .comp-sub {{
    font-size: 11px;
    color: var(--stone);
  }}

  .badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 11px;
    font-weight: 500;
    white-space: nowrap;
  }}
  .badge-ats {{
    background: var(--forest-bg);
    color: var(--forest);
  }}
  .badge-portal {{
    background: var(--surface-muted);
    color: var(--stone);
    border: 1px solid var(--line);
  }}
  .badge-domain {{
    background: var(--bg);
    color: var(--ink);
    border: 1px solid var(--line);
    margin: 2px 4px 2px 0;
  }}
  .badge-plus {{
    background: var(--surface-muted);
    color: var(--stone);
    border: 1px solid var(--line);
    font-size: 10.5px;
    padding: 1px 6px;
    margin-left: 5px;
    cursor: help;
  }}
  .badge-dur {{
    font-size: 10.5px;
    padding: 1px 7px;
    margin-left: 6px;
    vertical-align: middle;
  }}
  .badge-dur.sip {{
    background: var(--forest-bg);
    color: var(--forest);
  }}
  .badge-dur.long {{
    background: var(--gold-bg);
    color: var(--gold);
  }}
  .badge-dur.roll {{
    background: var(--surface-muted);
    color: var(--stone);
    border: 1px solid var(--line);
  }}
  .badge-track {{
    font-size: 10.5px;
    font-weight: 600;
    padding: 1px 7px;
    margin-left: 6px;
    vertical-align: middle;
  }}
  .badge-track.sip {{
    background: #ECF5F0;
    color: #124534;
    border: 1px solid rgba(18, 69, 52, 0.22);
  }}
  .badge-track.fp {{
    background: #EEF2FF;
    color: #1E40AF;
    border: 1px solid rgba(30, 64, 175, 0.22);
  }}
  .badge-track.both {{
    background: #FDF6E7;
    color: #9A6700;
    border: 1px solid rgba(154, 103, 0, 0.28);
  }}
  .hr-btn {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px 9px;
    border-radius: 7px;
    border: 1px solid var(--line-strong);
    background: var(--bg);
    color: var(--ink);
    font-size: 11.5px;
    font-weight: 600;
    text-decoration: none;
    white-space: nowrap;
    transition: border-color .12s, background .12s, color .12s;
  }}
  .hr-btn:hover {{
    background: var(--forest-bg);
    border-color: rgba(18, 69, 52, 0.35);
    color: var(--forest);
  }}

  .pay-main {{
    font-weight: 600;
    color: var(--ink);
    white-space: nowrap;
  }}
  .pay-sub {{
    font-size: 11px;
    color: var(--stone);
    white-space: nowrap;
  }}
  .date-cell {{
    white-space: nowrap;
    color: var(--stone);
  }}
  .ext-icon {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: 6px;
    color: var(--stone);
    text-decoration: none;
    font-size: 14px;
    font-weight: 600;
    transition: background .12s, color .12s;
  }}
  .ext-icon:hover {{
    background: var(--forest-bg);
    color: var(--forest);
  }}

  /* Outreach Status Dropdown Pill */
  .outreach-wrap {{
    position: relative;
    display: inline-block;
  }}
  .status-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    border: 1px solid transparent;
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 11.5px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    white-space: nowrap;
  }}
  .status-pill.pending {{
    background: var(--gold-bg);
    color: var(--gold);
    border-color: rgba(154, 103, 0, 0.18);
  }}
  .status-pill.contacted {{
    background: var(--forest-bg);
    color: var(--forest);
    border-color: rgba(18, 69, 52, 0.2);
  }}
  .status-pill.skip {{
    background: var(--skip-bg);
    color: var(--stone);
    border-color: var(--line-strong);
  }}
  .status-menu {{
    position: absolute;
    right: 0;
    top: calc(100% + 4px);
    min-width: 132px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 8px;
    box-shadow: 0 8px 22px rgba(22, 22, 20, 0.1);
    padding: 4px;
    z-index: 30;
    display: none;
  }}
  .status-menu.open {{ display: block; }}
  .status-opt {{
    display: flex;
    align-items: center;
    gap: 7px;
    width: 100%;
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 6px 8px;
    font-size: 12px;
    font-weight: 500;
    font-family: inherit;
    color: var(--ink);
    cursor: pointer;
    text-align: left;
  }}
  .status-opt:hover {{ background: var(--surface-hover); }}

  .empty {{
    padding: 36px 20px;
    text-align: center;
    color: var(--stone);
  }}

  /* Quiet Footer */
  footer {{
    margin-top: 18px;
    padding-top: 14px;
    border-top: 1px solid var(--line);
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    color: var(--stone);
  }}
  footer a {{
    color: var(--stone);
    text-decoration: none;
  }}
  footer a:hover {{
    color: var(--forest);
    text-decoration: underline;
  }}
</style></head><body><div class="wrap">

  <header class="masthead">
    <div class="mast-left">
      <h1>India MBA Career Desk</h1>
      <span class="live-pill" id="livePill" title="{escape(boards_total)} boards polled · {escape(fetch_pct)} fetch success · Strictly India-located MBA SIP &amp; FP roles">
        <span class="live-dot" id="liveDot"></span><span id="liveText">Updated {escape(updated)}</span>
      </span>
    </div>
    <div class="mast-actions">
      <div class="dropdown-wrap" id="updateWrap">
        <button class="btn" id="updateNowBtn" type="button" title="Trigger live GitHub Actions scrape (~8–10 min)">↻ Update Now</button>
        <div class="pat-pop" id="patPop">
          <h3>Trigger Live Refresh</h3>
          <p>Enter a GitHub Fine-Grained PAT with <strong>Actions: Read &amp; write</strong> on <code>{escape(repo)}</code>. Saved only in your browser&rsquo;s <code>localStorage</code>.</p>
          <input id="patInput" type="password" placeholder="github_pat_..." autocomplete="off">
          <div class="pat-actions">
            <a class="pat-link" href="https://github.com/{escape(repo)}/actions/workflows/update.yml" target="_blank" rel="noopener">Open Actions ↗</a>
            <div style="display:flex;gap:6px;">
              <button class="btn" id="patClearBtn" type="button" style="display:none">Clear PAT</button>
              <button class="btn btn-primary" id="patRunBtn" type="button">Save &amp; Run</button>
            </div>
          </div>
        </div>
      </div>
      <div class="dropdown-wrap" id="exportWrap">
        <button class="btn btn-primary" id="exportToggle" type="button">Export ▾</button>
        <div class="menu-pop" id="exportMenu">
          <button class="menu-item" id="exportFilteredBtn" type="button">
            <span>Export filtered view</span><span class="menu-sub">CSV</span>
          </button>
          <a class="menu-item" href="data/hiring_companies.csv" download="hiring_companies.csv">
            <span>Hiring companies (full)</span><span class="menu-sub">CSV</span>
          </a>
          <a class="menu-item" href="data/internships.csv" download="internships.csv">
            <span>Summer internships SIP (full)</span><span class="menu-sub">CSV</span>
          </a>
          <a class="menu-item" href="data/fulltime.csv" download="fulltime.csv">
            <span>Final placements FP (full)</span><span class="menu-sub">CSV</span>
          </a>
        </div>
      </div>
    </div>
  </header>

  <section class="ribbon" aria-label="Key metrics">
    <div class="rib-cell">
      <span class="rib-lbl">Total Live Roles</span>
      <span class="rib-val num" id="kpiTotalRoles">{len(roles_payload)}</span>
    </div>
    <div class="rib-cell">
      <span class="rib-lbl">SIP Roles</span>
      <span class="rib-val num" id="kpiSipRoles">{sip_total}</span>
    </div>
    <div class="rib-cell">
      <span class="rib-lbl">FP Roles</span>
      <span class="rib-val num" id="kpiFpRoles">{fp_total}</span>
    </div>
    <div class="rib-cell">
      <span class="rib-lbl">Hiring Companies</span>
      <span class="rib-val num" id="kpiCompanies">{len(companies)}</span>
    </div>
    <div class="rib-cell">
      <span class="rib-lbl">Tier 1 ATS Direct</span>
      <span class="rib-val num" id="kpiTier1Direct">{tier1_direct_count}</span>
    </div>
  </section>

  <div class="nav-bar">
    <div style="display:flex;flex-wrap:wrap;align-items:center;gap:10px;">
      <div class="tabs">
        <button class="tab active" id="tabCompanies" type="button">Hiring Companies <span class="num" id="tabCompaniesCnt">({len(companies)})</span></button>
        <button class="tab" id="tabRoles" type="button">All Roles <span class="num" id="tabRolesCnt">({len(roles_payload)})</span></button>
      </div>
      <div class="tabs" id="trackSwitcher" role="group" aria-label="Track filter">
        <button class="tab active" data-track="All" type="button">All</button>
        <button class="tab" data-track="SIP" type="button">SIP</button>
        <button class="tab" data-track="FP" type="button">FP</button>
      </div>
    </div>
    <div class="outreach-meta">
      <span id="visibleCount" class="num"></span>
      <span id="outreachCounts"></span>
    </div>
  </div>

  <div class="cmd-bar">
    <div class="search-box">
      <input id="q" type="search" placeholder="Search company, role, domain, city, or stipend…" autocomplete="off">
      <span class="kbd-hint">/</span>
    </div>
    <div class="filter-group" id="filterGroup">
      <button class="ms-btn" id="atsDirectQuick" type="button" title="Toggle ATS Direct companies only">ATS Direct Only</button>
      <div class="ms-wrap" data-filter="domain">
        <button class="ms-btn" type="button">Domain <span class="ms-cnt"></span> ▾</button>
        <div class="ms-pop"></div>
      </div>
      <div class="ms-wrap" data-filter="city">
        <button class="ms-btn" type="button">City <span class="ms-cnt"></span> ▾</button>
        <div class="ms-pop"></div>
      </div>
      <div class="ms-wrap" data-filter="source">
        <button class="ms-btn" type="button">Source <span class="ms-cnt"></span> ▾</button>
        <div class="ms-pop"></div>
      </div>
      <div class="ms-wrap" data-filter="cycle">
        <button class="ms-btn" type="button">Cycle <span class="ms-cnt"></span> ▾</button>
        <div class="ms-pop"></div>
      </div>
      <div class="ms-wrap" data-filter="status" id="statusFilterWrap">
        <button class="ms-btn" type="button">Status <span class="ms-cnt"></span> ▾</button>
        <div class="ms-pop"></div>
      </div>
    </div>
  </div>

  <div class="active-chips" id="activeChips"></div>

  <div class="table-shell" id="companiesWrap">
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Company</th>
            <th>Source</th>
            <th>Roles</th>
            <th>Domains</th>
            <th>City</th>
            <th>Stipend / Benchmark</th>
            <th>First Seen</th>
            <th>Links</th>
            <th>Outreach</th>
          </tr>
        </thead>
        <tbody id="companiesBody"></tbody>
      </table>
    </div>
  </div>

  <div class="table-shell" id="rolesWrap" style="display:none">
    <div class="table-scroll">
      <table>
        <thead>
          <tr>
            <th>Company</th>
            <th>Role</th>
            <th>Domain</th>
            <th>Cycle</th>
            <th>City</th>
            <th>Stipend / Benchmark</th>
            <th>Posted</th>
            <th>Apply</th>
          </tr>
        </thead>
        <tbody id="rolesBody"></tbody>
      </table>
    </div>
  </div>

  <footer>
    <span>India MBA Career Desk · Updated every 6 hours · {escape(boards_total)} boards monitored ({escape(fetch_pct)} OK) · {new_today} new today</span>
    <span>
      <a href="api/hiring_companies.json">Companies JSON</a> ·
      <a href="api/jobs.json">Jobs JSON</a> ·
      <a href="api/sip.json">SIP JSON</a> ·
      <a href="api/fp.json">FP JSON</a> ·
      <a href="feed.xml">RSS</a> ·
      <a href="https://github.com/{escape(repo)}" target="_blank" rel="noopener">GitHub</a>
    </span>
  </footer>

</div>

<script>
(function () {{
  var COMPANIES = {_safe_json(company_payload)};
  var ROLES = {_safe_json(roles_payload)};
  var REPO_SLUG = {_safe_json(repo)};
  var OPTIONS = {{
    domain: {_safe_json(domains)},
    city: {_safe_json(top_cities)},
    source: ['ATS Direct', 'Portal'],
    cycle: {_safe_json(cycles)},
    status: ['Pending', 'Contacted', 'Skip']
  }};
  var MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
  var STORAGE_KEY = 'mba_career_outreach_v1';

  var statusMap = {{}};
  try {{
    var rawSt = localStorage.getItem(STORAGE_KEY) || localStorage.getItem('iimr_placecom_status_v1') || '{{}}';
    statusMap = JSON.parse(rawSt) || {{}};
  }} catch (e) {{
    statusMap = {{}};
  }}
  function saveStatus() {{
    try {{ localStorage.setItem(STORAGE_KEY, JSON.stringify(statusMap)); }} catch (e) {{}}
  }}
  function getStatus(key) {{
    return statusMap[key] || 'Pending';
  }}

  var state = {{
    tab: 'companies',
    track: 'All',
    q: '',
    domain: [],
    city: [],
    source: [],
    cycle: [],
    status: []
  }};

  function esc(s) {{
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }}

  function fmtDate(iso) {{
    if (!iso || iso.length < 10) return '—';
    var parts = iso.slice(0, 10).split('-');
    var m = parseInt(parts[1], 10);
    if (!m || m < 1 || m > 12) return iso.slice(0, 10);
    return parts[2] + ' ' + MONTHS[m - 1];
  }}

  function renderCityCell(primary, allCities) {{
    var extra = allCities.length > 1 ? allCities.length - 1 : 0;
    var badge = extra ? '<span class="badge badge-plus" title="' + esc(allCities.join('; ')) + '">+' + extra + '</span>' : '';
    return '<span>' + esc(primary) + '</span>' + badge;
  }}

  function renderPayCell(main, sub) {{
    if (!main && !sub) return '<span class="pay-sub">—</span>';
    var out = '<div class="pay-main mono">' + esc(main || '—') + '</div>';
    if (sub) out += '<div class="pay-sub mono">' + esc(sub) + '</div>';
    return out;
  }}

  function buildFilterPopovers() {{
    document.querySelectorAll('.ms-wrap').forEach(function (wrap) {{
      var key = wrap.dataset.filter;
      var pop = wrap.querySelector('.ms-pop');
      var opts = OPTIONS[key] || [];
      pop.innerHTML = opts.map(function (val) {{
        var checked = state[key].indexOf(val) !== -1 ? ' checked' : '';
        return '<label class="ms-opt"><input type="checkbox" data-k="' + key + '" value="' + esc(val) + '"' + checked + '><span>' + esc(val) + '</span></label>';
      }}).join('');
      var btn = wrap.querySelector('.ms-btn');
      var cntEl = wrap.querySelector('.ms-cnt');
      var n = state[key].length;
      btn.className = 'ms-btn' + (n ? ' has-val' : '');
      cntEl.textContent = n ? '· ' + n : '';
    }});
    var quickBtn = document.getElementById('atsDirectQuick');
    if (quickBtn) {{
      var atsOn = state.source.length === 1 && state.source[0] === 'ATS Direct';
      quickBtn.className = 'ms-btn' + (atsOn ? ' has-val' : '');
    }}
    document.getElementById('statusFilterWrap').style.display = state.tab === 'companies' ? '' : 'none';
  }}

  function renderActiveChips() {{
    var el = document.getElementById('activeChips');
    var chips = [];
    if (state.q) {{
      chips.push({{ k: 'q', v: state.q, label: 'Search: "' + state.q + '"' }});
    }}
    ['domain', 'city', 'source', 'cycle', 'status'].forEach(function (k) {{
      if (k === 'status' && state.tab !== 'companies') return;
      state[k].forEach(function (v) {{
        chips.push({{ k: k, v: v, label: k.charAt(0).toUpperCase() + k.slice(1) + ': ' + v }});
      }});
    }});
    if (!chips.length) {{
      el.className = 'active-chips';
      el.innerHTML = '';
      return;
    }}
    el.className = 'active-chips show';
    el.innerHTML = chips.map(function (c) {{
      return '<span class="achip">' + esc(c.label) + '<button type="button" data-rk="' + esc(c.k) + '" data-rv="' + esc(c.v) + '" aria-label="Remove">×</button></span>';
    }}).join('') + '<button type="button" class="clear-all" id="clearAllBtn">Clear all</button>';
  }}

  function anyMatch(selected, values) {{
    if (!selected.length) return true;
    for (var i = 0; i < selected.length; i++) {{
      if (values.indexOf(selected[i]) !== -1) return true;
    }}
    return false;
  }}

  function companyTracksMatch(c) {{
    if (state.track === 'SIP') return c.sip_count > 0;
    if (state.track === 'FP') return c.fp_count > 0;
    return true;
  }}

  function companyDomains(c) {{
    if (state.track === 'SIP') return c.sip_domains || c.domains;
    if (state.track === 'FP') return c.fp_domains || c.domains;
    return c.domains;
  }}

  function matchesCompany(c) {{
    if (!companyTracksMatch(c)) return false;
    if (state.source.length && state.source.indexOf(c.src_kind) === -1) return false;
    if (!anyMatch(state.domain, companyDomains(c))) return false;
    if (!anyMatch(state.city, c.city_tags)) return false;
    if (!anyMatch(state.cycle, c.cycles)) return false;
    if (state.status.length && state.status.indexOf(getStatus(c.key)) === -1) return false;
    if (state.q) {{
      var hay = (c.company + ' ' + c.tracks + ' ' + c.top_roles + ' ' + c.source_type + ' ' + c.domains.join(' ') + ' ' + c.all_cities.join(' ') + ' ' + c.stipend).toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }}
    return true;
  }}

  function matchesRole(r) {{
    if (state.track !== 'All' && r.track !== state.track) return false;
    if (state.source.length && state.source.indexOf(r.src_kind) === -1) return false;
    if (state.domain.length && state.domain.indexOf(r.domain) === -1) return false;
    if (!anyMatch(state.city, r.city_tags)) return false;
    if (state.cycle.length && state.cycle.indexOf(r.cycle) === -1) return false;
    if (state.q) {{
      var hay = (r.company + ' ' + r.track + ' ' + r.title + ' ' + r.domain + ' ' + r.location + ' ' + r.pay + ' ' + r.skills.join(' ') + ' ' + r.source_type).toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }}
    return true;
  }}

  function updateKPIs() {{
    var trackRoles = state.track === 'All' ? ROLES : ROLES.filter(function (r) {{ return r.track === state.track; }});
    var trackCos = COMPANIES.filter(companyTracksMatch);
    var sipCnt = ROLES.filter(function (r) {{ return r.track === 'SIP'; }}).length;
    var fpCnt = ROLES.filter(function (r) {{ return r.track === 'FP'; }}).length;
    var t1Cnt = trackCos.filter(function (c) {{ return c.src_kind === 'ATS Direct' && c.signal_tier === 1; }}).length;
    document.getElementById('kpiTotalRoles').textContent = trackRoles.length;
    document.getElementById('kpiSipRoles').textContent = state.track === 'FP' ? 0 : sipCnt;
    document.getElementById('kpiFpRoles').textContent = state.track === 'SIP' ? 0 : fpCnt;
    document.getElementById('kpiCompanies').textContent = trackCos.length;
    document.getElementById('kpiTier1Direct').textContent = t1Cnt;
    document.getElementById('tabCompaniesCnt').textContent = '(' + trackCos.length + ')';
    document.getElementById('tabRolesCnt').textContent = '(' + trackRoles.length + ')';
  }}

  function updateOutreachSummary() {{
    var pool = COMPANIES.filter(companyTracksMatch);
    var counts = {{ Pending: 0, Contacted: 0, Skip: 0 }};
    pool.forEach(function (c) {{
      var s = getStatus(c.key);
      counts[s] = (counts[s] || 0) + 1;
    }});
    document.getElementById('outreachCounts').innerHTML =
      state.tab === 'companies'
        ? '<span class="dot-lbl"><i class="sdot pending"></i>Pending <strong class="num">' + counts.Pending + '</strong></span> ' +
          '<span class="dot-lbl"><i class="sdot contacted"></i>Contacted <strong class="num">' + counts.Contacted + '</strong></span> ' +
          '<span class="dot-lbl"><i class="sdot skip"></i>Skip <strong class="num">' + counts.Skip + '</strong></span>'
        : '';
  }}

  function trackBadgeHtml(tr) {{
    var cls = tr === 'SIP + FP' ? 'both' : (tr === 'FP' ? 'fp' : 'sip');
    return '<span class="badge badge-track ' + cls + '">' + esc(tr) + '</span>';
  }}

  function renderCompanies() {{
    var pool = COMPANIES.filter(companyTracksMatch);
    var list = pool.filter(matchesCompany);
    if (state.track === 'All') {{
      list = list.slice().sort(function (a, b) {{
        var ad = a.src_kind === 'ATS Direct' ? 0 : 1;
        var bd = b.src_kind === 'ATS Direct' ? 0 : 1;
        if (ad !== bd) return ad - bd;
        var ab = a.tracks === 'SIP + FP' ? 0 : 1;
        var bb = b.tracks === 'SIP + FP' ? 0 : 1;
        return ab - bb;
      }});
    }}
    document.getElementById('visibleCount').textContent = list.length + ' of ' + pool.length + ' companies';
    var body = document.getElementById('companiesBody');
    if (!list.length) {{
      body.innerHTML = '<tr><td colspan="9" class="empty">No hiring companies match your filters.</td></tr>';
      return;
    }}
    body.innerHTML = list.map(function (c) {{
      var st = getStatus(c.key);
      var stLow = st.toLowerCase();
      var rowCls = st === 'Skip' ? ' class="row-skip"' : '';
      var srcCls = c.src_kind === 'ATS Direct' ? 'badge-ats' : 'badge-portal';
      var doms = companyDomains(c);
      var domainHtml = doms.map(function (d) {{ return '<span class="badge badge-domain">' + esc(d) + '</span>'; }}).join('');
      var roleCount = state.track === 'SIP' ? c.sip_count : (state.track === 'FP' ? c.fp_count : c.active_roles);
      var roleUrl = state.track === 'SIP' ? c.sip_url : (state.track === 'FP' ? c.fp_url : c.sample_url);
      var payM = state.track === 'SIP' ? c.sip_pay_main : (state.track === 'FP' ? c.fp_pay_main : c.pay_main);
      var payS = state.track === 'SIP' ? c.sip_pay_sub : (state.track === 'FP' ? c.fp_pay_sub : c.pay_sub);
      var roleLink = roleUrl ? '<a class="ext-icon" href="' + esc(roleUrl) + '" target="_blank" rel="noopener" title="Open career posting">↗</a>' : '';
      var hrLink = c.linkedin_hr_search_url ? '<a class="hr-btn" href="' + esc(c.linkedin_hr_search_url) + '" target="_blank" rel="noopener" title="Search Campus Recruiting / Talent Acquisition in India on LinkedIn">Find HR ↗</a>' : '';
      var linksCell = '<div style="display:flex;align-items:center;gap:6px;">' + hrLink + roleLink + '</div>';
      var outreachHtml =
        '<div class="outreach-wrap" data-key="' + esc(c.key) + '">' +
          '<button type="button" class="status-pill ' + stLow + '">' +
            '<i class="sdot ' + stLow + '"></i>' + esc(st) + ' ▾' +
          '</button>' +
          '<div class="status-menu">' +
            ['Pending', 'Contacted', 'Skip'].map(function (opt) {{
              return '<button type="button" class="status-opt" data-st="' + opt + '"><i class="sdot ' + opt.toLowerCase() + '"></i>' + opt + '</button>';
            }}).join('') +
          '</div>' +
        '</div>';
      return '<tr' + rowCls + '>' +
        '<td><div class="comp-cell"><span class="mono-avatar">' + esc(c.mono) + '</span><div><span class="comp-name">' + esc(c.company) + '</span>' + trackBadgeHtml(c.tracks) + '</div></div></td>' +
        '<td><span class="badge ' + srcCls + '" title="' + esc(c.source_detail) + '">' + esc(c.source_type) + '</span></td>' +
        '<td class="num"><strong>' + roleCount + '</strong></td>' +
        '<td>' + domainHtml + '</td>' +
        '<td>' + renderCityCell(c.primary_city, c.all_cities) + '</td>' +
        '<td>' + renderPayCell(payM, payS) + '</td>' +
        '<td class="date-cell mono">' + esc(fmtDate(c.first_seen)) + '</td>' +
        '<td>' + linksCell + '</td>' +
        '<td>' + outreachHtml + '</td>' +
      '</tr>';
    }}).join('');
  }}

  function renderRoles() {{
    var pool = state.track === 'All' ? ROLES : ROLES.filter(function (r) {{ return r.track === state.track; }});
    var list = ROLES.filter(matchesRole);
    document.getElementById('visibleCount').textContent = list.length + ' of ' + pool.length + ' roles';
    var body = document.getElementById('rolesBody');
    if (!list.length) {{
      body.innerHTML = '<tr><td colspan="8" class="empty">No roles match your filters.</td></tr>';
      return;
    }}
    body.innerHTML = list.map(function (r) {{
      var srcCls = r.src_kind === 'ATS Direct' ? 'badge-ats' : 'badge-portal';
      var durCls = r.duration === '6-Mo / Immediate' ? 'long' : (r.duration === 'Rolling / Live Project' || r.duration === 'Full-Time' ? 'roll' : 'sip');
      var durHtml = '<span class="badge badge-dur ' + durCls + '">' + esc(r.duration || 'Summer SIP') + '</span>';
      var cyc = r.cycle + (r.inferred ? ' ~' : '');
      var linkHtml = r.url ? '<a class="ext-icon" href="' + esc(r.url) + '" target="_blank" rel="noopener" title="Apply">↗</a>' : '—';
      return '<tr>' +
        '<td><div class="comp-cell"><span class="mono-avatar">' + esc(r.mono) + '</span><div><div class="comp-name">' + esc(r.company) + '</div><span class="badge ' + srcCls + '">' + esc(r.source_type) + '</span></div></div></td>' +
        '<td><strong>' + esc(r.title) + '</strong>' + trackBadgeHtml(r.track || 'SIP') + durHtml + (r.skills.length ? '<div class="comp-sub">' + esc(r.skills.join(' · ')) + '</div>' : '') + '</td>' +
        '<td><span class="badge badge-domain">' + esc(r.domain) + '</span></td>' +
        '<td class="mono">' + esc(cyc) + '</td>' +
        '<td>' + renderCityCell(r.primary_city, r.all_cities) + '</td>' +
        '<td>' + renderPayCell(r.pay_main, r.pay_sub) + '</td>' +
        '<td class="date-cell mono">' + esc(fmtDate(r.posted)) + '</td>' +
        '<td>' + linkHtml + '</td>' +
      '</tr>';
    }}).join('');
  }}

  function render() {{
    buildFilterPopovers();
    renderActiveChips();
    updateKPIs();
    updateOutreachSummary();
    document.getElementById('tabCompanies').className = 'tab' + (state.tab === 'companies' ? ' active' : '');
    document.getElementById('tabRoles').className = 'tab' + (state.tab === 'roles' ? ' active' : '');
    document.querySelectorAll('#trackSwitcher .tab').forEach(function (btn) {{
      btn.className = 'tab' + (btn.dataset.track === state.track ? ' active' : '');
    }});
    document.getElementById('companiesWrap').style.display = state.tab === 'companies' ? '' : 'none';
    document.getElementById('rolesWrap').style.display = state.tab === 'roles' ? '' : 'none';
    if (state.tab === 'companies') renderCompanies();
    else renderRoles();
  }}

  function csvCell(v) {{
    var s = String(v == null ? '' : v);
    if (s.indexOf('"') !== -1 || s.indexOf(',') !== -1 || s.indexOf('\\n') !== -1) {{
      return '"' + s.replace(/"/g, '""') + '"';
    }}
    return s;
  }}

  function exportFilteredCSV() {{
    var rows, filename;
    var suffix = state.track === 'All' ? '' : '-' + state.track.toLowerCase();
    if (state.tab === 'companies') {{
      var list = COMPANIES.filter(matchesCompany);
      rows = [['Company', 'Tracks', 'SIP_Count', 'FP_Count', 'Signal_Tier', 'source_type', 'Source/ATS Detail', 'Active MBA Roles Count', 'Top_Roles', 'Domains', 'Cities', 'Stipend/Benchmark', 'Sample Role URL', 'Find_HR_URL', 'First Seen Date', 'Outreach Status']];
      list.forEach(function (c) {{
        rows.push([c.company, c.tracks, c.sip_count, c.fp_count, c.signal_tier, c.source_type, c.source_detail, c.active_roles, c.top_roles, c.domains.join('; '), c.all_cities.join('; '), c.stipend, c.sample_url, c.linkedin_hr_search_url, c.first_seen, getStatus(c.key)]);
      }});
      filename = 'mba-career-hiring-companies' + suffix + '.csv';
    }} else {{
      var rlist = ROLES.filter(matchesRole);
      rows = [['Company', 'Track', 'Source/ATS Type', 'Title', 'Duration', 'Domain', 'Cycle', 'Location', 'Stipend/Benchmark', 'CTC Min LPA', 'CTC Max LPA', 'Skills', 'Posted', 'URL']];
      rlist.forEach(function (r) {{
        rows.push([r.company, r.track, r.source_type, r.title, r.duration, r.domain, r.cycle, r.location, r.pay, r.ctc_min_lpa == null ? '' : r.ctc_min_lpa, r.ctc_max_lpa == null ? '' : r.ctc_max_lpa, r.skills.join('; '), r.posted, r.url]);
      }});
      filename = 'mba-career-roles' + suffix + '.csv';
    }}
    var csv = rows.map(function (row) {{ return row.map(csvCell).join(','); }}).join('\\n');
    var blob = new Blob([csv], {{ type: 'text/csv;charset=utf-8;' }});
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }}

  function closeAllMenus() {{
    document.querySelectorAll('.ms-pop.open, .menu-pop.open, .status-menu.open, .pat-pop.open').forEach(function (el) {{
      el.classList.remove('open');
    }});
  }}

  /* --- GitHub Actions Update Now (Option A: browser PAT in localStorage) --- */
  var PAT_KEY = 'mba_sip_gh_pat_v1';
  var pollTimer = null;

  function getPat() {{
    try {{ return localStorage.getItem(PAT_KEY) || ''; }} catch (e) {{ return ''; }}
  }}
  function setPat(tok) {{
    try {{
      if (tok) localStorage.setItem(PAT_KEY, tok);
      else localStorage.removeItem(PAT_KEY);
    }} catch (e) {{}}
  }}

  function setLiveStatus(html, isRunning) {{
    document.getElementById('liveText').innerHTML = html;
    document.getElementById('liveDot').className = 'live-dot' + (isRunning ? ' running' : '');
  }}

  function ghHeaders(pat) {{
    return {{
      'Accept': 'application/vnd.github+json',
      'Authorization': 'Bearer ' + pat,
      'Content-Type': 'application/json'
    }};
  }}

  function pollRun(pat, prevRunId, dispatchedMs) {{
    if (pollTimer) clearInterval(pollTimer);
    var url = 'https://api.github.com/repos/' + REPO_SLUG + '/actions/workflows/update.yml/runs?branch=main&per_page=3';
    function tick() {{
      fetch(url, {{ headers: ghHeaders(pat) }})
        .then(function (r) {{ return r.ok ? r.json() : null; }})
        .then(function (data) {{
          if (!data || !data.workflow_runs || !data.workflow_runs.length) return;
          var run = null;
          for (var i = 0; i < data.workflow_runs.length; i++) {{
            var candidate = data.workflow_runs[i];
            if ((prevRunId && candidate.id !== prevRunId) || new Date(candidate.created_at).getTime() >= dispatchedMs) {{
              run = candidate;
              break;
            }}
          }}
          if (!run) return;
          var link = '<a href="' + esc(run.html_url) + '" target="_blank" rel="noopener">View run ↗</a>';
          if (run.status === 'completed') {{
            clearInterval(pollTimer);
            pollTimer = null;
            document.getElementById('updateNowBtn').disabled = false;
            if (run.conclusion === 'success') {{
              setLiveStatus('Refresh complete · Netlify updating · <a href="javascript:location.reload()">Reload ↻</a>', false);
            }} else {{
              setLiveStatus('Update ended (' + esc(run.conclusion || 'unknown') + ') · ' + link, false);
            }}
          }} else {{
            var lbl = run.status === 'in_progress' ? 'Refreshing (~8 min)… ' : 'Queued… ';
            setLiveStatus(lbl + link, true);
          }}
        }})
        .catch(function () {{}});
    }}
    setTimeout(tick, 4000);
    pollTimer = setInterval(tick, 15000);
  }}

  function triggerUpdate(pat) {{
    var btn = document.getElementById('updateNowBtn');
    btn.disabled = true;
    setLiveStatus('Dispatching workflow…', true);
    var runsUrl = 'https://api.github.com/repos/' + REPO_SLUG + '/actions/workflows/update.yml/runs?branch=main&per_page=1';
    var dispatchUrl = 'https://api.github.com/repos/' + REPO_SLUG + '/actions/workflows/update.yml/dispatches';
    var dispatchedMs = Date.now() - 10000;

    fetch(runsUrl, {{ headers: ghHeaders(pat) }})
      .then(function (r) {{ return r.ok ? r.json() : null; }})
      .then(function (d) {{
        var prevId = (d && d.workflow_runs && d.workflow_runs[0]) ? d.workflow_runs[0].id : null;
        return fetch(dispatchUrl, {{
          method: 'POST',
          headers: ghHeaders(pat),
          body: JSON.stringify({{ ref: 'main' }})
        }}).then(function (resp) {{
          if (resp.status === 204) {{
            setLiveStatus('Queued on GitHub Actions…', true);
            pollRun(pat, prevId, dispatchedMs);
          }} else if (resp.status === 401 || resp.status === 403) {{
            btn.disabled = false;
            setPat('');
            setLiveStatus('Token rejected (' + resp.status + ') — click Update Now to re-enter PAT', false);
          }} else {{
            btn.disabled = false;
            setLiveStatus('Dispatch failed (HTTP ' + resp.status + ')', false);
          }}
        }});
      }})
      .catch(function () {{
        btn.disabled = false;
        setLiveStatus('Network error triggering workflow', false);
      }});
  }}

  document.getElementById('updateNowBtn').addEventListener('click', function (e) {{
    e.stopPropagation();
    var pat = getPat();
    if (pat && !e.shiftKey) {{
      closeAllMenus();
      triggerUpdate(pat);
      return;
    }}
    var pop = document.getElementById('patPop');
    var wasOpen = pop.classList.contains('open');
    closeAllMenus();
    if (!wasOpen) {{
      document.getElementById('patInput').value = pat;
      document.getElementById('patClearBtn').style.display = pat ? '' : 'none';
      pop.classList.add('open');
      document.getElementById('patInput').focus();
    }}
  }});
  document.getElementById('patPop').addEventListener('click', function (e) {{
    e.stopPropagation();
  }});
  document.getElementById('patRunBtn').addEventListener('click', function () {{
    var val = document.getElementById('patInput').value.trim();
    if (!val) return;
    setPat(val);
    closeAllMenus();
    triggerUpdate(val);
  }});
  document.getElementById('patClearBtn').addEventListener('click', function () {{
    setPat('');
    document.getElementById('patInput').value = '';
    document.getElementById('patClearBtn').style.display = 'none';
    closeAllMenus();
  }});

  document.getElementById('q').addEventListener('input', function (e) {{
    state.q = e.target.value.trim().toLowerCase();
    render();
  }});

  document.getElementById('tabCompanies').addEventListener('click', function () {{
    state.tab = 'companies';
    render();
  }});
  document.getElementById('tabRoles').addEventListener('click', function () {{
    state.tab = 'roles';
    render();
  }});
  document.getElementById('trackSwitcher').addEventListener('click', function (e) {{
    var btn = e.target.closest('button[data-track]');
    if (!btn) return;
    state.track = btn.dataset.track || 'All';
    render();
  }});

  document.getElementById('exportToggle').addEventListener('click', function (e) {{
    e.stopPropagation();
    var menu = document.getElementById('exportMenu');
    var wasOpen = menu.classList.contains('open');
    closeAllMenus();
    if (!wasOpen) menu.classList.add('open');
  }});
  document.getElementById('exportFilteredBtn').addEventListener('click', function () {{
    closeAllMenus();
    exportFilteredCSV();
  }});

  document.getElementById('atsDirectQuick').addEventListener('click', function () {{
    var atsOn = state.source.length === 1 && state.source[0] === 'ATS Direct';
    state.source = atsOn ? [] : ['ATS Direct'];
    render();
  }});

  document.getElementById('filterGroup').addEventListener('click', function (e) {{
    var btn = e.target.closest('.ms-btn');
    if (btn) {{
      e.stopPropagation();
      var pop = btn.parentElement.querySelector('.ms-pop');
      var wasOpen = pop.classList.contains('open');
      closeAllMenus();
      if (!wasOpen) pop.classList.add('open');
      return;
    }}
    if (e.target.closest('.ms-pop')) e.stopPropagation();
  }});

  document.getElementById('filterGroup').addEventListener('change', function (e) {{
    var cb = e.target;
    if (!cb || cb.type !== 'checkbox') return;
    var k = cb.dataset.k;
    var v = cb.value;
    var arr = state[k];
    var idx = arr.indexOf(v);
    if (cb.checked && idx === -1) arr.push(v);
    else if (!cb.checked && idx !== -1) arr.splice(idx, 1);
    render();
  }});

  document.getElementById('activeChips').addEventListener('click', function (e) {{
    if (e.target.id === 'clearAllBtn') {{
      state.q = '';
      state.domain = [];
      state.city = [];
      state.source = [];
      state.cycle = [];
      state.status = [];
      document.getElementById('q').value = '';
      render();
      return;
    }}
    var btn = e.target.closest('button[data-rk]');
    if (!btn) return;
    var k = btn.dataset.rk;
    var v = btn.dataset.rv;
    if (k === 'q') {{
      state.q = '';
      document.getElementById('q').value = '';
    }} else {{
      state[k] = state[k].filter(function (item) {{ return item !== v; }});
    }}
    render();
  }});

  document.getElementById('companiesBody').addEventListener('click', function (e) {{
    var pill = e.target.closest('.status-pill');
    if (pill) {{
      e.stopPropagation();
      var menu = pill.parentElement.querySelector('.status-menu');
      var wasOpen = menu.classList.contains('open');
      closeAllMenus();
      if (!wasOpen) menu.classList.add('open');
      return;
    }}
    var opt = e.target.closest('.status-opt');
    if (opt) {{
      e.stopPropagation();
      var wrap = opt.closest('.outreach-wrap');
      statusMap[wrap.dataset.key] = opt.dataset.st;
      saveStatus();
      closeAllMenus();
      render();
    }}
  }});

  document.addEventListener('click', closeAllMenus);
  document.addEventListener('keydown', function (e) {{
    if (e.key === '/' && document.activeElement.tagName !== 'INPUT') {{
      e.preventDefault();
      document.getElementById('q').focus();
    }} else if (e.key === 'Escape') {{
      closeAllMenus();
      if (document.activeElement === document.getElementById('q')) {{
        document.getElementById('q').blur();
      }}
    }}
  }});

  render();
}})();
</script>
</body></html>"""

    os.makedirs(paths.DOCS_DIR, exist_ok=True)
    with open(paths.DASHBOARD_PATH, "w", encoding="utf-8") as f:
        f.write(html_doc)
