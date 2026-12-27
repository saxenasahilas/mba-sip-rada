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
import urllib.parse
from collections import Counter
from datetime import UTC, datetime
from html import escape

from . import config, filters, paths, priority, quality, readme, skills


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
    """Turn 'MUMBAI GENERAL OFFICE' or 'Client Site - IND - Chennai...' -> 'Mumbai'/'Chennai'."""
    s = (raw or "").strip()
    if not s or s == "—":
        return "India"
    s = re.sub(r"^(?:client\s+site\s*[-–/]\s*)?(?:ind|india)\s*[-–/]\s*", "", s, flags=re.I)
    s = _STATE_TAIL_RE.sub("", s)
    s = _NOISE_CITY_RE.sub("", s)
    s = re.sub(r"[\s,/-]+$", "", re.sub(r"^[\s,/-]+", "", s))
    s = re.sub(r"\s{2,}", " ", s).strip(" ,;-")
    if not s:
        return "India"
    if s.isupper() or s.islower():
        s = s.title()
    s = re.sub(r"\bBangalore\b", "Bengaluru", s, flags=re.I)
    s = re.sub(r"\bGurgaon\b", "Gurugram", s, flags=re.I)
    return s


_BRAND_DOMAINS: dict[str, str] = {
    "amazon": "amazon.com",
    "barclays": "barclays.com",
    "paytm": "paytm.com",
    "meesho": "meesho.com",
    "cred": "cred.club",
    "gartner": "gartner.com",
    "cushman & wakefield": "cushmanwakefield.com",
    "capco": "capco.com",
    "airtel": "airtel.in",
    "avendus capital": "avendus.com",
    "flipkart": "flipkart.com",
    "swiggy": "swiggy.com",
    "zomato": "zomato.com",
    "razorpay": "razorpay.com",
    "groww": "groww.in",
    "guidewire": "guidewire.com",
    "rubrik": "rubrik.com",
    "delhivery": "delhivery.com",
    "cars24": "cars24.com",
    "bigbasket": "bigbasket.com",
    "gokwik": "gokwik.co",
    "ge aerospace": "ge.com",
    "factset": "factset.com",
    "levi strauss & co.": "levistrauss.com",
    "syngenta group": "syngenta.com",
    "arista networks": "arista.com",
    "state street": "statestreet.com",
    "hewlett packard (hp)": "hp.com",
    "hitachi energy": "hitachienergy.com",
    "beghou consulting": "beghouconsulting.com",
    "ey": "ey.com",
    "pwc": "pwc.com",
    "deloitte": "deloitte.com",
    "kpmg": "kpmg.com",
    "mckinsey": "mckinsey.com",
    "google": "google.com",
    "microsoft": "microsoft.com",
    "adobe": "adobe.com",
    "uber": "uber.com",
    "visa": "visa.com",
    "mastercard": "mastercard.com",
    "zaggle": "zaggle.in",
    "clickpost": "clickpost.ai",
    "atlys": "atlys.com",
    "fampay": "fampay.in",
    "fortrea": "fortrea.com",
    "icon": "iconplc.com",
    "medline": "medline.com",
    "weatherford": "weatherford.com",
    "genpact": "genpact.com",
    "eurofins": "eurofins.com",
    "qad": "qad.com",
    "innovaccer": "innovaccer.com",
    "puma": "puma.com",
    "sika": "sika.com",
    "alliancebernstein": "alliancebernstein.com",
    "egis": "egis-group.com",
    "erm": "erm.com",
    "eversana": "eversana.com",
    "fidelity national information services": "fisglobal.com",
    "gallup": "gallup.com",
    "maersk": "maersk.com",
    "mitsubishi ufg": "mufg.jp",
    "oaknorth": "oaknorth.com",
    "rga reinsurance": "rgare.com",
    "rtx": "rtx.com",
    "schweitzer engineering": "selinc.com",
    "signify": "signify.com",
    "unisys": "unisys.com",
    "valeo": "valeo.com",
    "woolpert": "woolpert.com",
    "loreal": "loreal.com",
    "l'oreal": "loreal.com",
    "cisco": "cisco.com",
    "phonepe": "phonepe.com",
    "makemytrip": "makemytrip.com",
    "bnp paribas": "bnpparibas.com",
    "shiprocket": "shiprocket.in",
    "oxford economics": "oxfordeconomics.com",
    "procter & gamble": "pg.com",
    "hindustan unilever": "hul.co.in",
    "unilever": "unilever.com",
    "itc": "itcportal.com",
    "icici": "icicibank.com",
    "hdfc": "hdfcbank.com",
    "kotak": "kotak.com",
    "axis bank": "axisbank.com",
    "mahindra": "mahindra.com",
    "tata": "tata.com",
    "bajaj": "bajajfinserv.in",
    "reliance": "ril.com",
    "jio": "jio.com",
    "cipla": "cipla.com",
    "dr. reddy": "drreddys.com",
    "nykaa": "nykaa.com",
    "myntra": "myntra.com",
    "zepto": "zeptonow.com",
    "blinkit": "blinkit.com",
    "ather": "atherenergy.com",
    "jpmorgan": "jpmorganchase.com",
    "goldman sachs": "goldmansachs.com",
    "morgan stanley": "morganstanley.com",
    "citibank": "citigroup.com",
    "hsbc": "hsbc.com",
    "deutsche bank": "db.com",
    "nomura": "nomura.com",
    "ubs": "ubs.com",
    "blackrock": "blackrock.com",
    "boston consulting group": "bcg.com",
    "bain": "bain.com",
    "kearney": "kearney.com",
    "accenture": "accenture.com",
    "piramal": "piramal.com",
    "licious": "licious.in",
    "titan": "titancompany.in",
}

_SHARED_HOSTS = (
    "linkedin.com", "unstop.com", "naukri.com", "indeed.com", "internshala.com",
    "myworkdayjobs.com", "myworkdaysite.com", "greenhouse.io", "lever.co",
    "ashbyhq.com", "smartrecruiters.com", "workable.com", "oraclecloud.com",
    "rippling.com", "breezy.hr", "recruitee.com", "eightfold.ai", "icims.com",
    "sapsf.com", "darwinbox.in", "darwinbox.com", "keka.com", "wellfound.com",
    "instahyre.com",
)


def _company_domain(name: str) -> str:
    low = (name or "").strip().lower()
    if low in _BRAND_DOMAINS:
        return _BRAND_DOMAINS[low]
    for k, dom in _BRAND_DOMAINS.items():
        if k in low:
            return dom
    return ""


def _company_site_url(name: str, brand_domain: str, sample_url: str = "") -> str:
    """Resolve the company's official website URL for clickable company icons."""
    if brand_domain:
        return f"https://{brand_domain}"
    if sample_url:
        try:
            host = urllib.parse.urlparse(sample_url).netloc.lower()
            if host and not any(host == sh or host.endswith("." + sh) for sh in _SHARED_HOSTS):
                return f"https://{host}"
        except Exception:
            pass
    clean = quality.clean_company_for_search(name) or (name or "").strip()
    return f"https://www.google.com/search?q={urllib.parse.quote_plus(clean + ' official website')}"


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


def _split_pay_meta(pay: str, is_est_hint: bool = False) -> tuple[str, str, bool]:
    """Split pay into (main, sub, is_estimated) and strip leading '~' benchmark prefix."""
    raw = (pay or "").strip()
    if not raw:
        return "", "", False
    is_est = is_est_hint or raw.startswith("~")
    cleaned = raw.lstrip("~").strip()
    main, sub = _split_pay(cleaned)
    return main, sub, is_est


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
    now_utc = datetime.now(UTC)
    updated = now_utc.strftime("%b %d, %H:%M UTC")
    updated_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    repo = config.repo_slug()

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
        pay_main, pay_sub, pay_est = _split_pay_meta(c["stipend"])
        sip_main, sip_sub, sip_est = _split_pay_meta(c.get("sip_pay") or "")
        fp_main, fp_sub, fp_est = _split_pay_meta(c.get("fp_pay") or "")
        brand_dom = _company_domain(c["company"])
        comp_fns = c.get("functions") or ["General Mgmt"]
        company_payload.append(
            {
                "key": c["company_key"],
                "company": c["company"],
                "mono": _monogram(c["company"]),
                "brand_domain": brand_dom,
                "site_url": _company_site_url(c["company"], brand_dom, c["sample_url"]),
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
                "functions": comp_fns,
                "sip_functions": c.get("sip_functions") or comp_fns,
                "fp_functions": c.get("fp_functions") or comp_fns,
                "cycles": c["cycles"],
                "primary_city": cleaned_cities[0],
                "all_cities": cleaned_cities,
                "city_tags": city_tags,
                "pay_main": pay_main,
                "pay_sub": pay_sub,
                "pay_est": pay_est,
                "sip_pay_main": sip_main or pay_main,
                "sip_pay_sub": sip_sub or pay_sub,
                "sip_pay_est": sip_est if (sip_main or sip_sub) else pay_est,
                "fp_pay_main": fp_main or pay_main,
                "fp_pay_sub": fp_sub or pay_sub,
                "fp_pay_est": fp_est if (fp_main or fp_sub) else pay_est,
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
        stated_salary = r.get("salary") or r.get("stipend") or ""
        est_salary = r.get("estimated_stipend") or r.get("estimated_ctc") or ""
        salary = stated_salary or est_salary
        pay_main, pay_sub, pay_est = _split_pay_meta(str(salary), is_est_hint=(not stated_salary and bool(est_salary)))
        src_kind = config.source_bucket(r.get("source"))
        track = r.get("track") or "SIP"
        dur = r.get("duration") or (
            "Full-Time" if track == "FP" else filters.detect_duration(r.get("title") or "", r.get("season") or "")
        )
        fn_label = r.get("function") or skills.classify_function(r.get("title") or "", r.get("description") or "")
        raw_loc = (r.get("location") or "").strip() or "India"
        clean_locs = []
        for part in re.split(r"[;|/]", raw_loc):
            cc = _clean_city(part)
            if cc and cc not in clean_locs:
                clean_locs.append(cc)
        if not clean_locs:
            clean_locs = ["India"]
        r_brand_dom = _company_domain(r.get("company") or "")
        roles_payload.append(
            {
                "company": r.get("company") or "",
                "mono": _monogram(r.get("company") or ""),
                "brand_domain": r_brand_dom,
                "site_url": _company_site_url(r.get("company") or "", r_brand_dom, r.get("url") or ""),
                "track": track,
                "source_type": config.source_type_label(r.get("source")),
                "src_kind": src_kind,
                "signal_tier": int(r.get("signal_tier") or priority.signal_tier(r.get("company") or "", r.get("source"))),
                "title": r.get("title") or "",
                "fn": fn_label,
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
                "pay_est": pay_est,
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
<link rel="icon" type="image/svg+xml" href="favicon.svg">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<script>
(function () {{
  try {{
    var savedTheme = localStorage.getItem('mba_sip_theme_v1');
    document.documentElement.setAttribute('data-theme', savedTheme === 'light' ? 'light' : 'dark');
  }} catch (e) {{
    document.documentElement.setAttribute('data-theme', 'dark');
  }}
}})();
</script>
<style>
  :root,
  [data-theme="dark"] {{
    color-scheme: dark;
    --bg: #0B0F17;
    --surface: #111824;
    --surface-hover: #172133;
    --surface-muted: #161F30;
    --thead-bg: #0E1420;
    --line: #1E293B;
    --line-strong: #2B394F;
    --ink: #F1F5F9;
    --stone: #94A3B8;
    --stone-light: #64748B;
    --forest: #5B5CEB;
    --forest-hover: #4F46E5;
    --forest-bg: rgba(91, 92, 235, 0.16);
    --accent-border: rgba(91, 92, 235, 0.45);
    --accent-text: #A5B4FC;
    --emerald: #10B981;
    --emerald-text: #34D399;
    --emerald-bg: rgba(16, 185, 129, 0.14);
    --blue-text: #60A5FA;
    --blue-bg: rgba(59, 130, 246, 0.16);
    --gold: #FBBF24;
    --gold-bg: rgba(245, 158, 11, 0.14);
    --gold-dot: #F59E0B;
    --signal: #F87171;
    --signal-bg: rgba(235, 47, 51, 0.16);
    --signal-border: rgba(235, 47, 51, 0.35);
    --skip-bg: #161F30;
    --skip-dot: #64748B;
    --pill-text: #CBD5E1;
    --status-pending-ink: #E2E8F0;
    --link-ink: #818CF8;
    --switch-track-bg: #273449;
    --shadow-pop: 0 16px 36px rgba(0, 0, 0, 0.45);
  }}
  [data-theme="light"] {{
    color-scheme: light;
    --bg: #F4F4EF;
    --surface: #FFFFFF;
    --surface-hover: #F7F7F3;
    --surface-muted: #F4F4EF;
    --thead-bg: #F8F8F4;
    --line: #DCDCD2;
    --line-strong: #DCDCD2;
    --ink: #141B2D;
    --stone: #576071;
    --stone-light: #576071;
    --forest: #2456A6;
    --forest-hover: #1B4487;
    --forest-bg: #EEF3FA;
    --accent-border: #2456A6;
    --accent-text: #2456A6;
    --emerald: #059669;
    --emerald-text: #047857;
    --emerald-bg: #ECFDF5;
    --blue-text: #2456A6;
    --blue-bg: #EEF3FA;
    --gold: #B45309;
    --gold-bg: #FFFBEB;
    --gold-dot: #D97706;
    --signal: #DF3E86;
    --signal-bg: #FCEBF3;
    --signal-border: #F5B8D4;
    --skip-bg: #F4F4EF;
    --skip-dot: #8A93A2;
    --pill-text: #334155;
    --status-pending-ink: #141B2D;
    --link-ink: #2456A6;
    --switch-track-bg: #CBD5E1;
    --shadow-pop: 0 12px 28px rgba(20, 27, 45, 0.10);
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
    max-width: 1320px;
    margin: 0 auto;
    padding: 20px 24px 48px;
  }}

  /* Masthead */
  .masthead {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 14px;
    padding-bottom: 18px;
    margin-bottom: 16px;
  }}
  .mast-left {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }}
  .brand-mark {{
    width: 36px;
    height: 36px;
    border-radius: 9px;
    background: transparent;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    box-shadow: 0 3px 10px rgba(36, 86, 166, 0.25);
    flex-shrink: 0;
  }}
  h1 {{
    margin: 0;
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    font-weight: 700;
    font-size: 20px;
    letter-spacing: -0.02em;
    line-height: 1.2;
    color: var(--ink);
  }}
  .live-pill {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 10px;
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
    background: var(--emerald);
    box-shadow: 0 0 8px rgba(16, 185, 129, 0.7);
  }}

  .mast-actions {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }}
  .top-search {{
    position: relative;
    display: flex;
    align-items: center;
    width: 260px;
  }}
  .top-search input {{
    width: 100%;
    background: var(--surface);
    border: 1px solid var(--line);
    color: var(--ink);
    border-radius: 8px;
    padding: 7px 42px 7px 12px;
    font-size: 12.5px;
    font-family: inherit;
  }}
  .top-search input::placeholder {{ color: var(--stone-light); }}
  .top-search input:focus {{
    outline: none;
    border-color: var(--forest);
  }}
  .top-search .kbd-hint {{
    right: 8px;
  }}
  /* Export & Action Dropdowns */
  .dropdown-wrap {{
    position: relative;
    display: inline-block;
  }}
  .modal-backdrop {{
    position: fixed;
    inset: 0;
    background: rgba(6, 10, 18, 0.72);
    backdrop-filter: blur(4px);
    display: none;
    align-items: center;
    justify-content: center;
    padding: 20px;
    z-index: 80;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .admin-modal {{
    width: 100%;
    max-width: 400px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 12px;
    box-shadow: 0 24px 48px rgba(0, 0, 0, 0.55);
    padding: 18px 20px;
  }}
  .admin-modal-head {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
  }}
  .admin-modal h3 {{
    margin: 0;
    font-size: 14px;
    font-weight: 600;
    color: var(--ink);
  }}
  .admin-close {{
    background: transparent;
    border: none;
    color: var(--stone);
    font-size: 18px;
    line-height: 1;
    cursor: pointer;
    padding: 2px 6px;
    border-radius: 6px;
  }}
  .admin-close:hover {{ background: var(--surface-hover); color: var(--ink); }}
  .admin-modal p {{
    margin: 0 0 12px;
    font-size: 12px;
    color: var(--stone);
    line-height: 1.5;
  }}
  .admin-modal input {{
    width: 100%;
    border: 1px solid var(--line-strong);
    border-radius: 7px;
    padding: 8px 10px;
    font-size: 12.5px;
    font-family: 'JetBrains Mono', monospace;
    color: var(--ink);
    background: var(--bg);
    margin-bottom: 10px;
  }}
  .admin-modal input:focus {{
    outline: none;
    border-color: var(--forest);
    background: var(--surface-muted);
  }}
  .admin-status {{
    min-height: 18px;
    margin-bottom: 10px;
    font-size: 11.5px;
    color: var(--stone);
  }}
  .pat-actions {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 8px;
  }}
  .pat-link {{
    font-size: 11.5px;
    color: var(--link-ink);
    text-decoration: none;
    font-weight: 500;
  }}
  .pat-link:hover {{ text-decoration: underline; }}
  .footer-admin-btn {{
    background: transparent;
    border: 1px solid transparent;
    color: var(--stone-light);
    font-size: 11.5px;
    font-family: inherit;
    padding: 2px 7px;
    border-radius: 5px;
    cursor: pointer;
  }}
  .footer-admin-btn:hover {{
    color: var(--stone);
    border-color: var(--line-strong);
    background: var(--surface);
  }}
  .live-pill a {{
    color: var(--link-ink);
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
    border-color: var(--accent-border);
  }}
  .btn-primary {{
    background: linear-gradient(135deg, #4F46E5, #6366F1);
    color: #FFFFFF;
    border-color: rgba(129, 140, 248, 0.35);
    box-shadow: 0 2px 10px rgba(79, 70, 229, 0.28);
  }}
  .btn-primary:hover {{
    background: linear-gradient(135deg, #4338CA, #5855EB);
    border-color: rgba(129, 140, 248, 0.55);
  }}
  [data-theme="light"] .brand-mark {{
    background: transparent;
    box-shadow: 0 3px 10px rgba(36, 86, 166, 0.22);
  }}
  [data-theme="light"] .btn-primary {{
    background: #2456A6;
    border-color: #2456A6;
    box-shadow: 0 2px 8px rgba(36, 86, 166, 0.20);
  }}
  [data-theme="light"] .btn-primary:hover {{
    background: #1B4487;
    border-color: #1B4487;
  }}
  [data-theme="light"] #kpiTotalRoles {{
    color: #2456A6;
  }}
  [data-theme="light"] .rib-pill-blue {{
    background: #EEF3FA;
    color: #2456A6;
  }}
  .menu-pop {{
    position: absolute;
    right: 0;
    top: calc(100% + 6px);
    min-width: 240px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 10px;
    box-shadow: var(--shadow-pop);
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
    color: var(--accent-text);
  }}
  .menu-sub {{
    color: var(--stone-light);
    font-size: 11px;
  }}

  /* 5-Card Executive KPI Grid */
  .ribbon {{
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }}
  .rib-cell {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 15px 18px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    gap: 8px;
    transition: border-color .15s;
  }}
  .rib-cell:hover {{
    border-color: var(--line-strong);
  }}
  .rib-top {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }}
  .rib-lbl {{
    color: var(--stone);
    font-size: 12px;
    font-weight: 500;
  }}
  .rib-main {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }}
  .rib-val {{
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.025em;
    line-height: 1.05;
    color: var(--ink);
  }}
  .rib-sub {{
    font-size: 11.5px;
    color: var(--stone-light);
    display: flex;
    align-items: center;
    gap: 5px;
  }}
  .rib-delta {{
    color: var(--emerald-text);
    font-weight: 600;
  }}
  .rib-pill-blue {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 6px;
    background: var(--blue-bg);
    color: var(--blue-text);
    font-size: 11px;
    font-weight: 500;
  }}
  .logo-stack {{
    display: flex;
    align-items: center;
  }}
  .logo-stack-item {{
    width: 22px;
    height: 22px;
    border-radius: 6px;
    background: var(--surface-muted);
    border: 1.5px solid var(--surface);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    overflow: hidden;
    margin-left: -4px;
    font-size: 9px;
    font-weight: 700;
    color: var(--ink);
  }}
  .logo-stack-item:first-child {{ margin-left: 0; }}
  .logo-stack-item img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    background: #fff;
  }}
  @media (max-width: 960px) {{
    .ribbon {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
    .top-search {{ display: none; }}
  }}

  /* Unified Single Control Bar */
  .toolbar-shell {{
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 11px;
    padding: 9px 12px;
    margin-bottom: 12px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .nav-bar {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--line);
  }}
  .tabs {{
    display: inline-flex;
    gap: 3px;
    background: var(--bg);
    padding: 3px;
    border-radius: 9px;
    border: 1px solid var(--line);
  }}
  .tab {{
    background: transparent;
    border: none;
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 600;
    font-family: inherit;
    color: var(--stone);
    cursor: pointer;
    transition: all .12s;
  }}
  .tab:hover {{ color: var(--ink); }}
  .tab.active {{
    background: var(--surface-muted);
    color: var(--ink);
    box-shadow: inset 0 0 0 1px var(--line-strong);
  }}
  [data-theme="light"] .tab.active {{
    background: #EEF3FA;
    color: #2456A6;
    box-shadow: inset 0 0 0 1px rgba(36, 86, 166, 0.28);
  }}
  .outreach-meta {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px 14px;
    font-size: 12px;
    color: var(--stone);
  }}
  .notes-actions {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }}
  .tool-btn {{
    background: var(--surface);
    color: var(--stone);
    border: 1px solid var(--line-strong);
    border-radius: 7px;
    padding: 4px 9px;
    font-size: 11.5px;
    font-weight: 500;
    font-family: inherit;
    cursor: pointer;
    white-space: nowrap;
    transition: background .12s, color .12s, border-color .12s;
  }}
  .tool-btn:hover {{
    background: var(--surface-hover);
    color: var(--ink);
    border-color: #3E506E;
  }}
  .notes-toast {{
    font-size: 11px;
    color: var(--emerald-text);
    font-weight: 500;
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
  .sdot.contacted {{ background: var(--emerald); }}
  .sdot.skip {{ background: var(--skip-dot); }}

  /* Command Row inside Unified Toolbar */
  .cmd-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    padding: 0;
    margin: 0;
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
    background: var(--bg);
    border-color: var(--forest);
    box-shadow: 0 0 0 3px var(--forest-bg);
  }}
  .top-search input:focus {{
    outline: none;
    border-color: var(--forest);
    box-shadow: 0 0 0 3px var(--forest-bg);
  }}
  .kbd-hint {{
    position: absolute;
    right: 8px;
    font-family: 'JetBrains Mono', monospace;
    font-size: 10.5px;
    color: var(--stone-light);
    border: 1px solid var(--line-strong);
    background: var(--surface-muted);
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
  .switch-btn {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--bg);
    color: var(--stone);
    border: 1px solid var(--line);
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12.5px;
    font-weight: 500;
    font-family: inherit;
    cursor: pointer;
    white-space: nowrap;
  }}
  .switch-btn.on {{
    color: var(--ink);
    border-color: var(--accent-border);
    background: var(--forest-bg);
  }}
  [data-theme="light"] .switch-btn.on {{
    color: var(--forest);
  }}
  .switch-track {{
    width: 28px;
    height: 16px;
    border-radius: 999px;
    background: var(--switch-track-bg);
    position: relative;
    transition: background .15s;
    flex-shrink: 0;
  }}
  .switch-btn.on .switch-track {{
    background: var(--forest);
  }}
  .switch-knob {{
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: #F1F5F9;
    position: absolute;
    top: 2px;
    left: 2px;
    transition: transform .15s;
  }}
  .switch-btn.on .switch-knob {{
    transform: translateX(12px);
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
    border-color: var(--accent-border);
    color: var(--accent-text);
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
    box-shadow: var(--shadow-pop);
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
    color: var(--link-ink);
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
    border-radius: 12px;
    overflow: hidden;
  }}
  .table-scroll {{
    overflow-x: auto;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }}
  thead th {{
    background: var(--thead-bg);
    border-bottom: 1px solid var(--line);
    color: var(--stone-light);
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    text-align: left;
    padding: 11px 14px;
    white-space: nowrap;
  }}
  tbody td {{
    padding: 11px 14px;
    border-bottom: 1px solid var(--line);
    vertical-align: middle;
  }}
  tbody tr:last-child td {{ border-bottom: none; }}
  tbody tr:hover {{ background: var(--surface-hover); }}
  tbody tr.row-skip {{ opacity: 0.5; }}

  .comp-cell {{
    display: flex;
    align-items: center;
    gap: 11px;
    min-width: 195px;
  }}
  .comp-ico-link {{
    display: inline-flex;
    flex-shrink: 0;
    border-radius: 8px;
    text-decoration: none;
    transition: transform .12s, box-shadow .12s;
  }}
  .comp-ico-link:hover {{
    transform: translateY(-1px);
    box-shadow: 0 0 0 2px rgba(99, 102, 241, 0.45);
  }}
  .comp-logo {{
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: #FFFFFF;
    border: 1px solid var(--line-strong);
    object-fit: contain;
    padding: 2px;
    flex-shrink: 0;
  }}
  .mono-avatar {{
    width: 30px;
    height: 30px;
    border-radius: 8px;
    background: var(--surface-muted);
    border: 1px solid var(--line-strong);
    color: var(--ink);
    font-size: 11px;
    font-weight: 700;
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
    margin-top: 2px;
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
    background: var(--surface-muted);
    color: var(--pill-text);
    border: 1px solid var(--line-strong);
  }}
  .badge-portal {{
    background: var(--bg);
    color: var(--stone);
    border: 1px solid var(--line);
  }}
  .badge-domain {{
    background: var(--surface-muted);
    color: var(--pill-text);
    border: 1px solid var(--line-strong);
    margin: 2px 4px 2px 0;
  }}
  .badge-signal {{
    background: var(--signal-bg);
    color: var(--signal);
    border: 1px solid var(--signal-border);
    font-size: 10px;
    font-weight: 700;
    padding: 1px 6px;
    border-radius: 5px;
    margin-left: 5px;
    vertical-align: middle;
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
    background: var(--emerald-bg);
    color: var(--emerald-text);
  }}
  .badge-dur.long {{
    background: var(--gold-bg);
    color: var(--gold);
  }}
  .badge-dur.roll {{
    background: var(--surface-muted);
    color: var(--stone);
    border: 1px solid var(--line-strong);
  }}
  .badge-track {{
    font-size: 10px;
    font-weight: 600;
    padding: 1px 7px;
    border-radius: 5px;
    margin-top: 3px;
    display: inline-block;
  }}
  .badge-track.sip {{
    background: var(--emerald-bg);
    color: var(--emerald-text);
    border: 1px solid rgba(52, 211, 153, 0.25);
  }}
  .badge-track.fp {{
    background: var(--blue-bg);
    color: var(--blue-text);
    border: 1px solid rgba(96, 165, 250, 0.25);
  }}
  .badge-track.both {{
    background: var(--gold-bg);
    color: var(--gold);
    border: 1px solid rgba(251, 191, 36, 0.28);
  }}
  .badge-fn {{
    font-size: 10.5px;
    font-weight: 600;
    padding: 1px 7px;
    border-radius: 999px;
    margin: 2px 4px 0 0;
    display: inline-block;
    vertical-align: middle;
    border: 1px solid var(--line-strong);
    background: var(--surface-muted);
    color: #CBD5E1;
  }}
  .badge-fn.fn-product {{ background: rgba(99, 102, 241, 0.14); color: #A5B4FC; border-color: rgba(129, 140, 248, 0.3); }}
  .badge-fn.fn-consulting {{ background: rgba(16, 185, 129, 0.12); color: #6EE7B7; border-color: rgba(52, 211, 153, 0.26); }}
  .badge-fn.fn-finance {{ background: rgba(245, 158, 11, 0.13); color: #FCD34D; border-color: rgba(251, 191, 36, 0.28); }}
  .badge-fn.fn-marketing {{ background: rgba(236, 72, 153, 0.13); color: #F9A8D4; border-color: rgba(244, 114, 182, 0.28); }}
  .badge-fn.fn-operations {{ background: rgba(59, 130, 246, 0.13); color: #93C5FD; border-color: rgba(96, 165, 250, 0.28); }}
  .badge-fn.fn-analytics {{ background: rgba(20, 184, 166, 0.13); color: #5EEAD4; border-color: rgba(45, 212, 191, 0.28); }}
  .badge-fn.fn-general {{ background: var(--surface-muted); color: var(--pill-text); border-color: var(--line-strong); }}
  [data-theme="light"] .badge-ats,
  [data-theme="light"] .badge-portal,
  [data-theme="light"] .badge-domain,
  [data-theme="light"] .badge-fn,
  [data-theme="light"] .badge-fn.fn-product,
  [data-theme="light"] .badge-fn.fn-consulting,
  [data-theme="light"] .badge-fn.fn-finance,
  [data-theme="light"] .badge-fn.fn-marketing,
  [data-theme="light"] .badge-fn.fn-operations,
  [data-theme="light"] .badge-fn.fn-analytics,
  [data-theme="light"] .badge-fn.fn-general {{
    background: #F4F4EF;
    color: #334155;
    border-color: #E2E2DA;
  }}
  [data-theme="light"] .badge-track.sip {{
    background: #F4F4EF;
    color: #141B2D;
    border-color: #DCDCD2;
  }}
  [data-theme="light"] .badge-track.fp,
  [data-theme="light"] .badge-track.both {{
    background: #EEF3FA;
    color: #2456A6;
    border-color: #C7D7EE;
  }}
  [data-theme="light"] .badge-signal {{
    background: #FCEBF3;
    color: #DF3E86;
    border-color: #F5B8D4;
  }}
  [data-theme="light"] .badge-dur.sip,
  [data-theme="light"] .badge-dur.long,
  [data-theme="light"] .badge-dur.roll {{
    background: #F4F4EF;
    color: #334155;
    border: 1px solid #E2E2DA;
  }}
  .badge-est {{
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    font-size: 9.5px;
    font-weight: 600;
    letter-spacing: 0.02em;
    padding: 1px 5px;
    margin-left: 5px;
    border-radius: 4px;
    vertical-align: middle;
    background: rgba(148, 163, 184, 0.12);
    color: var(--stone);
    border: 1px solid var(--line-strong);
  }}
  .hr-btn {{
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 4px 10px;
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
    border-color: var(--accent-border);
    color: var(--accent-text);
  }}
  [data-theme="light"] .hr-btn {{
    background: #EEF3FA;
    border-color: #2456A6;
    color: #2456A6;
  }}
  [data-theme="light"] .hr-btn:hover {{
    background: #2456A6;
    border-color: #2456A6;
    color: #FFFFFF;
  }}

  .pay-main {{
    font-weight: 600;
    color: var(--ink);
    white-space: nowrap;
  }}
  .pay-sub {{
    font-size: 11px;
    color: var(--stone-light);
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
    color: var(--accent-text);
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
    border: 1px solid var(--line-strong);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 11.5px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    white-space: nowrap;
    background: var(--surface-muted);
    color: var(--ink);
  }}
  .status-pill.pending {{
    background: var(--surface-muted);
    color: var(--status-pending-ink);
    border-color: var(--line-strong);
  }}
  .status-pill.contacted {{
    background: var(--emerald-bg);
    color: var(--emerald-text);
    border-color: rgba(16, 185, 129, 0.3);
  }}
  .status-pill.skip {{
    background: var(--bg);
    color: var(--stone-light);
    border-color: var(--line);
  }}
  [data-theme="light"] .status-pill.pending,
  [data-theme="light"] .status-pill.contacted,
  [data-theme="light"] .status-pill.skip {{
    background: #FFFFFF;
    color: #141B2D;
    border-color: #DCDCD2;
  }}
  [data-theme="light"] .status-pill.skip {{
    background: #F4F4EF;
    color: #576071;
  }}
  .status-menu {{
    position: absolute;
    right: 0;
    top: calc(100% + 4px);
    min-width: 132px;
    background: var(--surface);
    border: 1px solid var(--line-strong);
    border-radius: 8px;
    box-shadow: var(--shadow-pop);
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

  /* Pagination Bar */
  .pager {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    padding: 12px 16px;
    border-top: 1px solid var(--line);
    background: var(--thead-bg);
    font-size: 12px;
    color: var(--stone);
  }}
  .pager-btns {{
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }}
  .pg-btn {{
    background: transparent;
    border: 1px solid var(--line-strong);
    color: var(--ink);
    border-radius: 6px;
    padding: 4px 10px;
    font-size: 12px;
    font-weight: 500;
    font-family: inherit;
    cursor: pointer;
  }}
  .pg-btn:hover:not(:disabled) {{
    background: var(--surface-hover);
  }}
  .pg-btn:disabled {{
    opacity: 0.4;
    cursor: default;
  }}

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
    color: var(--stone-light);
  }}
  footer a {{
    color: var(--stone);
    text-decoration: none;
  }}
  footer a:hover {{
    color: var(--accent-text);
    text-decoration: underline;
  }}
  .theme-btn {{
    background: var(--surface);
    color: var(--stone);
    border: 1px solid var(--line);
    border-radius: 8px;
    width: 32px;
    height: 32px;
    padding: 0;
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    transition: border-color .15s, color .15s, background .15s;
  }}
  .theme-btn:hover {{
    background: var(--surface-hover);
    border-color: var(--accent-border);
    color: var(--ink);
  }}

  /* Seasonal Snowfall Overlay & Toggle */
  #snowCanvas {{
    position: fixed;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
    z-index: 9999;
    display: none;
  }}
  .snow-btn {{
    background: var(--surface);
    color: var(--stone);
    border: 1px solid var(--line);
    border-radius: 8px;
    width: 32px;
    height: 32px;
    padding: 0;
    font-size: 14px;
    line-height: 1;
    cursor: pointer;
    display: none;
    align-items: center;
    justify-content: center;
    transition: border-color .15s, color .15s, background .15s;
  }}
  .snow-btn:hover {{
    background: var(--surface-hover);
    border-color: var(--line-strong);
    color: var(--ink);
  }}
  .snow-btn.on {{
    color: #E0F2FE;
    border-color: rgba(147, 197, 253, 0.35);
    background: rgba(59, 130, 246, 0.14);
  }}
  [data-theme="light"] .snow-btn.on {{
    color: var(--forest);
    border-color: var(--accent-border);
    background: var(--forest-bg);
  }}
</style></head><body>
<canvas id="snowCanvas" aria-hidden="true"></canvas>
<div class="wrap">

  <header class="masthead">
    <div class="mast-left">
      <span class="brand-mark" aria-hidden="true">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="36" height="36">
          <rect width="64" height="64" rx="16" fill="#2456A6"/>
          <path d="M16 46 V24 L32 38 L48 24 V46" fill="none" stroke="#FFFFFF" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
          <circle cx="32" cy="17" r="5" fill="#DF3E86"/>
        </svg>
      </span>
      <h1>India MBA Career Desk</h1>
      <span class="live-pill" id="livePill" title="Last refreshed {escape(updated)} · Strictly India-located MBA SIP &amp; FP roles">
        <span class="live-dot" id="liveDot"></span><span id="liveText">Updated {escape(updated)}</span>
      </span>
    </div>
    <div class="mast-actions">
      <button class="btn" id="adminHeaderBtn" type="button" style="display:none" title="Admin refresh controls">⚙ Admin</button>
      <div class="dropdown-wrap" id="exportWrap">
        <button class="btn" id="exportToggle" type="button">⬇ Export ▾</button>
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
      <button class="theme-btn" id="themeToggle" type="button" title="Switch to light mode" aria-label="Toggle color theme" aria-pressed="false">☀</button>
      <button class="snow-btn" id="snowToggle" type="button" title="Toggle seasonal snowfall" aria-label="Toggle seasonal snowfall" aria-pressed="false">❄</button>
    </div>
  </header>

  <section class="ribbon" aria-label="Key metrics">
    <div class="rib-cell">
      <div class="rib-top"><span class="rib-lbl">Active India MBA Roles</span></div>
      <div class="rib-main">
        <span class="rib-val num" id="kpiTotalRoles">{len(roles_payload)}</span>
        <svg width="64" height="26" viewBox="0 0 64 26" fill="none" aria-hidden="true">
          <path d="M2 22 C12 20, 18 13, 28 16 C38 19, 46 8, 62 4" stroke="#10B981" stroke-width="2" stroke-linecap="round"/>
          <path d="M2 22 C12 20, 18 13, 28 16 C38 19, 46 8, 62 4 L62 25 L2 25 Z" fill="rgba(16,185,129,0.12)"/>
        </svg>
      </div>
      <div class="rib-sub"><span id="kpiTrackBreakdown" class="num">{sip_total} SIP · {fp_total} FP</span></div>
    </div>
    <div class="rib-cell">
      <div class="rib-top"><span class="rib-lbl">SIP Roles</span></div>
      <div class="rib-main"><span class="rib-val num" id="kpiSipRoles">{sip_total}</span></div>
      <div class="rib-sub">Summer Internships</div>
    </div>
    <div class="rib-cell">
      <div class="rib-top"><span class="rib-lbl">FP Roles</span></div>
      <div class="rib-main"><span class="rib-val num" id="kpiFpRoles">{fp_total}</span></div>
      <div class="rib-sub"><span class="rib-pill-blue">Full-Time Placements</span></div>
    </div>
    <div class="rib-cell">
      <div class="rib-top"><span class="rib-lbl">Active Hiring Companies</span></div>
      <div class="rib-main">
        <span class="rib-val num" id="kpiCompanies">{len(companies)}</span>
        <div class="logo-stack" id="kpiLogoStack"></div>
      </div>
      <div class="rib-sub"><span id="kpiDirectSub" class="num">{direct_count} direct career sites · {tier1_direct_count} Tier 1</span></div>
    </div>
    <div class="rib-cell">
      <div class="rib-top"><span class="rib-lbl">Last Updated</span></div>
      <div class="rib-main"><span class="rib-val num" id="kpiLastUpdated" style="font-size:21px;">{escape(updated)}</span></div>
      <div class="rib-sub"><span class="mono">{escape(updated)}</span></div>
    </div>
  </section>

  <div class="toolbar-shell">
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
        <span class="notes-actions" id="outreachNotesBar">
          <button type="button" class="tool-btn" id="exportNotesBtn" title="Download outreach statuses &amp; remarks as JSON">Export Notes</button>
          <button type="button" class="tool-btn" id="importNotesBtn" title="Import or merge outreach notes JSON">Import Notes</button>
          <input type="file" id="importNotesFile" accept=".json,application/json" style="display:none">
          <span class="notes-toast" id="notesToast" aria-live="polite"></span>
        </span>
      </div>
    </div>

    <div class="cmd-bar">
      <div class="search-box">
        <input id="q" type="search" placeholder="Search company, role, function, city, or compensation…" autocomplete="off">
        <span class="kbd-hint">/</span>
      </div>
      <div class="filter-group" id="filterGroup">
        <button class="switch-btn" id="atsDirectQuick" type="button" role="switch" aria-checked="false" title="Toggle ATS Direct companies only">
          <span class="switch-track"><span class="switch-knob"></span></span>
          <span>ATS Direct Only</span>
        </button>
        <div class="ms-wrap" data-filter="fn" id="fnFilterWrap">
          <button class="ms-btn" type="button">Function <span class="ms-cnt"></span> ▾</button>
          <div class="ms-pop"></div>
        </div>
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
        <div class="ms-wrap" data-filter="status" id="statusFilterWrap">
          <button class="ms-btn" type="button">Status <span class="ms-cnt"></span> ▾</button>
          <div class="ms-pop"></div>
        </div>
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
            <th>Compensation</th>
            <th>First Seen</th>
            <th>Links</th>
            <th>Outreach</th>
          </tr>
        </thead>
        <tbody id="companiesBody"></tbody>
      </table>
    </div>
    <div class="pager" id="companiesPager"></div>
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
            <th>Compensation</th>
            <th>Posted</th>
            <th>Apply</th>
          </tr>
        </thead>
        <tbody id="rolesBody"></tbody>
      </table>
    </div>
    <div class="pager" id="rolesPager"></div>
  </div>

  <footer>
    <span>India MBA Career Desk · Strictly India-located SIP &amp; FP opportunities · <span id="footerRelUpdated">Updated {escape(updated)}</span></span>
    <span style="display:flex;flex-wrap:wrap;align-items:center;gap:6px;">
      <a href="api/hiring_companies.json">Companies JSON</a> ·
      <a href="api/jobs.json">Jobs JSON</a> ·
      <a href="api/sip.json">SIP JSON</a> ·
      <a href="api/fp.json">FP JSON</a> ·
      <a href="feed.xml">RSS</a> ·
      <a href="https://github.com/{escape(repo)}" target="_blank" rel="noopener">GitHub</a> ·
      <button class="footer-admin-btn" id="openAdminBtn" type="button" title="Admin refresh controls">⚙ Admin</button>
    </span>
  </footer>

</div>

<div class="modal-backdrop" id="adminModal" role="dialog" aria-modal="true" aria-labelledby="adminModalTitle">
  <div class="admin-modal">
    <div class="admin-modal-head">
      <h3 id="adminModalTitle">⚙ Admin · Live Refresh</h3>
      <button class="admin-close" id="adminCloseBtn" type="button" aria-label="Close modal">×</button>
    </div>
    <p>Enter a GitHub Fine-Grained PAT with <strong>Actions: Read &amp; write</strong> on <code>{escape(repo)}</code> to dispatch a live workflow refresh (~8–10 min). Stored only in your browser&rsquo;s <code>localStorage</code>.</p>
    <input id="patInput" type="password" placeholder="github_pat_..." autocomplete="off">
    <div class="admin-status" id="adminStatusText"></div>
    <div class="pat-actions">
      <a class="pat-link" href="https://github.com/{escape(repo)}/actions/workflows/update.yml" target="_blank" rel="noopener">Open Actions ↗</a>
      <div style="display:flex;gap:6px;">
        <button class="btn" id="patClearBtn" type="button" style="display:none">Clear PAT</button>
        <button class="btn btn-primary" id="patRunBtn" type="button">↻ Trigger Refresh</button>
      </div>
    </div>
  </div>
</div>

<script>
(function () {{
  var COMPANIES = {_safe_json(company_payload)};
  var ROLES = {_safe_json(roles_payload)};
  var REPO_SLUG = {_safe_json(repo)};
  var UPDATED_ISO = {_safe_json(updated_iso)};
  var UPDATED_FALLBACK = {_safe_json(updated)};
  var OPTIONS = {{
    fn: {_safe_json(list(skills.MBA_FUNCTIONS))},
    domain: {_safe_json(domains)},
    city: {_safe_json(top_cities)},
    source: ['ATS Direct', 'Portal'],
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
    var entry = statusMap[key];
    if (!entry) return 'Pending';
    if (typeof entry === 'string') return entry;
    if (typeof entry === 'object' && entry.status) return entry.status;
    return 'Pending';
  }}
  function setStatus(key, nextSt) {{
    var cur = statusMap[key];
    if (cur && typeof cur === 'object') {{
      statusMap[key] = Object.assign({{}}, cur, {{ status: nextSt }});
    }} else {{
      statusMap[key] = nextSt;
    }}
  }}

  var PAGE_SIZE = 25;
  var state = {{
    tab: 'companies',
    track: 'All',
    page: 1,
    q: '',
    fn: [],
    domain: [],
    city: [],
    source: [],
    status: []
  }};

  function renderAvatar(mono, dom, name, siteUrl) {{
    var inner;
    if (dom) {{
      var imgUrl = 'https://www.google.com/s2/favicons?domain=' + encodeURIComponent(dom) + '&sz=64';
      inner = '<img class="comp-logo" src="' + imgUrl + '" alt="' + esc(name) + '" loading="lazy" onerror="this.style.display=\\'none\\';this.nextElementSibling.style.display=\\'inline-flex\\'">' +
        '<span class="mono-avatar" style="display:none">' + esc(mono) + '</span>';
    }} else {{
      inner = '<span class="mono-avatar">' + esc(mono) + '</span>';
    }}
    if (siteUrl) {{
      return '<a class="comp-ico-link" href="' + esc(siteUrl) + '" target="_blank" rel="noopener" title="Visit ' + esc(name) + ' website ↗">' + inner + '</a>';
    }}
    return inner;
  }}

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

  function renderPayCell(main, sub, isEst) {{
    if (!main && !sub) return '<span class="pay-sub">—</span>';
    var estBadge = isEst ? ' <span class="badge badge-est" title="Estimated campus benchmark">Est.</span>' : '';
    var out = '<div class="pay-main mono">' + esc(main || '—') + estBadge + '</div>';
    if (sub) out += '<div class="pay-sub mono">' + esc(sub) + '</div>';
    return out;
  }}

  function fnBadgeClass(fn) {{
    var low = String(fn || '').toLowerCase();
    if (low === 'product') return 'fn-product';
    if (low === 'consulting') return 'fn-consulting';
    if (low === 'finance') return 'fn-finance';
    if (low === 'marketing') return 'fn-marketing';
    if (low === 'operations') return 'fn-operations';
    if (low === 'analytics') return 'fn-analytics';
    return 'fn-general';
  }}

  function fnBadgeHtml(fn) {{
    var label = fn || 'General Mgmt';
    return '<span class="badge badge-fn ' + fnBadgeClass(label) + '">' + esc(label) + '</span>';
  }}

  function fmtRelativeTime(iso) {{
    if (!iso) return UPDATED_FALLBACK;
    var ms = new Date(iso).getTime();
    if (!ms || isNaN(ms)) return UPDATED_FALLBACK;
    var diffSec = Math.max(0, Math.floor((Date.now() - ms) / 1000));
    if (diffSec < 60) return 'just now';
    var diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return diffMin + 'm ago';
    var diffHr = Math.floor(diffMin / 60);
    if (diffHr < 48) return diffHr + 'h ago';
    var diffDay = Math.floor(diffHr / 24);
    return diffDay + 'd ago';
  }}

  function refreshTimestamps() {{
    var rel = fmtRelativeTime(UPDATED_ISO);
    var liveEl = document.getElementById('liveText');
    if (liveEl) liveEl.textContent = 'Updated ' + rel;
    var kpiEl = document.getElementById('kpiLastUpdated');
    if (kpiEl) kpiEl.textContent = rel === 'just now' ? 'Just now' : rel;
    var footEl = document.getElementById('footerRelUpdated');
    if (footEl) footEl.textContent = 'Updated ' + rel;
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
      quickBtn.className = 'switch-btn' + (atsOn ? ' on' : '');
      quickBtn.setAttribute('aria-checked', atsOn ? 'true' : 'false');
    }}
    document.getElementById('statusFilterWrap').style.display = state.tab === 'companies' ? '' : 'none';
  }}

  function renderActiveChips() {{
    var el = document.getElementById('activeChips');
    var chips = [];
    if (state.q) {{
      chips.push({{ k: 'q', v: state.q, label: 'Search: "' + state.q + '"' }});
    }}
    ['fn', 'domain', 'city', 'source', 'status'].forEach(function (k) {{
      if (k === 'status' && state.tab !== 'companies') return;
      var lblPrefix = k === 'fn' ? 'Function' : (k.charAt(0).toUpperCase() + k.slice(1));
      state[k].forEach(function (v) {{
        chips.push({{ k: k, v: v, label: lblPrefix + ': ' + v }});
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

  function companyFunctions(c) {{
    if (state.track === 'SIP') return c.sip_functions || c.functions || ['General Mgmt'];
    if (state.track === 'FP') return c.fp_functions || c.functions || ['General Mgmt'];
    return c.functions || ['General Mgmt'];
  }}

  function matchesCompany(c) {{
    if (!companyTracksMatch(c)) return false;
    if (state.source.length && state.source.indexOf(c.src_kind) === -1) return false;
    if (!anyMatch(state.fn, companyFunctions(c))) return false;
    if (!anyMatch(state.domain, companyDomains(c))) return false;
    if (!anyMatch(state.city, c.city_tags)) return false;
    if (state.status.length && state.status.indexOf(getStatus(c.key)) === -1) return false;
    if (state.q) {{
      var hay = (c.company + ' ' + c.tracks + ' ' + c.top_roles + ' ' + c.source_type + ' ' + companyFunctions(c).join(' ') + ' ' + c.domains.join(' ') + ' ' + c.all_cities.join(' ') + ' ' + c.stipend).toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }}
    return true;
  }}

  function matchesRole(r) {{
    if (state.track !== 'All' && r.track !== state.track) return false;
    if (state.source.length && state.source.indexOf(r.src_kind) === -1) return false;
    if (state.fn.length && state.fn.indexOf(r.fn) === -1) return false;
    if (state.domain.length && state.domain.indexOf(r.domain) === -1) return false;
    if (!anyMatch(state.city, r.city_tags)) return false;
    if (state.q) {{
      var hay = (r.company + ' ' + r.track + ' ' + r.title + ' ' + (r.fn || '') + ' ' + r.domain + ' ' + r.location + ' ' + r.pay + ' ' + r.skills.join(' ') + ' ' + r.source_type).toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }}
    return true;
  }}

  function updateKPIs() {{
    var trackRoles = state.track === 'All' ? ROLES : ROLES.filter(function (r) {{ return r.track === state.track; }});
    var trackCos = COMPANIES.filter(companyTracksMatch);
    var sipCnt = ROLES.filter(function (r) {{ return r.track === 'SIP'; }}).length;
    var fpCnt = ROLES.filter(function (r) {{ return r.track === 'FP'; }}).length;
    var directCos = trackCos.filter(function (c) {{ return c.src_kind === 'ATS Direct'; }}).length;
    document.getElementById('kpiTotalRoles').textContent = trackRoles.length;
    document.getElementById('kpiSipRoles').textContent = state.track === 'FP' ? 0 : sipCnt;
    document.getElementById('kpiFpRoles').textContent = state.track === 'SIP' ? 0 : fpCnt;
    document.getElementById('kpiCompanies').textContent = trackCos.length;
    var tbEl = document.getElementById('kpiTrackBreakdown');
    if (tbEl) tbEl.textContent = (state.track === 'FP' ? 0 : sipCnt) + ' SIP · ' + (state.track === 'SIP' ? 0 : fpCnt) + ' FP';
    var directEl = document.getElementById('kpiDirectSub');
    if (directEl) directEl.textContent = directCos + ' direct career sites';
    document.getElementById('tabCompaniesCnt').textContent = '(' + trackCos.length + ')';
    document.getElementById('tabRolesCnt').textContent = '(' + trackRoles.length + ')';
    var stackEl = document.getElementById('kpiLogoStack');
    if (stackEl) {{
      stackEl.innerHTML = trackCos.slice(0, 5).map(function (c) {{
        var content = c.brand_domain
          ? '<img src="https://www.google.com/s2/favicons?domain=' + encodeURIComponent(c.brand_domain) + '&sz=64" alt="" onerror="this.parentNode.textContent=\\'' + esc(c.mono) + '\\'">'
          : esc(c.mono);
        return '<a class="logo-stack-item" href="' + esc(c.site_url || '#') + '" target="_blank" rel="noopener" title="Visit ' + esc(c.company) + ' website" style="text-decoration:none">' + content + '</a>';
      }}).join('');
    }}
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
    var lbl = tr === 'SIP + FP' ? 'SIP · FP' : tr;
    return '<span class="badge badge-track ' + cls + '">' + esc(lbl) + '</span>';
  }}

  function renderPager(elId, total, page, totalPages, noun) {{
    var el = document.getElementById(elId);
    if (!el) return;
    if (!total) {{
      el.innerHTML = '';
      return;
    }}
    var start = (page - 1) * PAGE_SIZE + 1;
    var end = Math.min(page * PAGE_SIZE, total);
    el.innerHTML =
      '<div class="pager-btns">' +
        '<span class="num">Page ' + page + ' of ' + totalPages + '</span>' +
        '<span>·</span>' +
        '<button type="button" class="pg-btn" data-pg="prev"' + (page <= 1 ? ' disabled' : '') + '>Previous</button>' +
        '<button type="button" class="pg-btn" data-pg="next"' + (page >= totalPages ? ' disabled' : '') + '>Next &gt;</button>' +
      '</div>' +
      '<div class="num">Showing ' + start + '–' + end + ' of ' + total + ' ' + noun + '</div>';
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
    document.getElementById('visibleCount').textContent = list.length + ' Companies';
    var totalPages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
    if (state.page > totalPages) state.page = totalPages;
    var pageSlice = list.slice((state.page - 1) * PAGE_SIZE, state.page * PAGE_SIZE);
    var body = document.getElementById('companiesBody');
    if (!list.length) {{
      body.innerHTML = '<tr><td colspan="9" class="empty">No hiring companies match your filters.</td></tr>';
      renderPager('companiesPager', 0, 1, 1, 'companies');
      return;
    }}
    body.innerHTML = pageSlice.map(function (c) {{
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
      var payEst = state.track === 'SIP' ? c.sip_pay_est : (state.track === 'FP' ? c.fp_pay_est : c.pay_est);
      var fns = companyFunctions(c);
      var fnPills = fns.slice(0, 2).map(fnBadgeHtml).join('');
      if (fns.length > 2) fnPills += '<span class="badge badge-plus" title="' + esc(fns.join(', ')) + '">+' + (fns.length - 2) + '</span>';
      var roleLink = roleUrl ? '<a class="ext-icon" href="' + esc(roleUrl) + '" target="_blank" rel="noopener" title="Open career posting">↗</a>' : '';
      var hrLink = c.linkedin_hr_search_url ? '<a class="hr-btn" href="' + esc(c.linkedin_hr_search_url) + '" target="_blank" rel="noopener" title="Google X-Ray LinkedIn India HR search">Find HR ↗</a>' : '';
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
      var tierBadge = c.signal_tier === 1 ? '<span class="badge badge-signal" title="High-signal employer (Tier 1)">Tier 1</span>' : '';
      return '<tr' + rowCls + '>' +
        '<td><div class="comp-cell">' + renderAvatar(c.mono, c.brand_domain, c.company, c.site_url) + '<div><div class="comp-name">' + esc(c.company) + tierBadge + '</div><div>' + trackBadgeHtml(c.tracks) + ' ' + fnPills + '</div></div></div></td>' +
        '<td><span class="badge ' + srcCls + '" title="' + esc(c.source_detail) + '">' + esc(c.source_type) + '</span></td>' +
        '<td class="num"><strong>' + roleCount + '</strong></td>' +
        '<td>' + domainHtml + '</td>' +
        '<td>' + renderCityCell(c.primary_city, c.all_cities) + '</td>' +
        '<td>' + renderPayCell(payM, payS, payEst) + '</td>' +
        '<td class="date-cell mono">' + esc(fmtDate(c.first_seen)) + '</td>' +
        '<td>' + linksCell + '</td>' +
        '<td>' + outreachHtml + '</td>' +
      '</tr>';
    }}).join('');
    renderPager('companiesPager', list.length, state.page, totalPages, 'companies');
  }}

  function renderRoles() {{
    var pool = state.track === 'All' ? ROLES : ROLES.filter(function (r) {{ return r.track === state.track; }});
    var list = ROLES.filter(matchesRole);
    document.getElementById('visibleCount').textContent = list.length + ' Roles';
    var totalPages = Math.max(1, Math.ceil(list.length / PAGE_SIZE));
    if (state.page > totalPages) state.page = totalPages;
    var pageSlice = list.slice((state.page - 1) * PAGE_SIZE, state.page * PAGE_SIZE);
    var body = document.getElementById('rolesBody');
    if (!list.length) {{
      body.innerHTML = '<tr><td colspan="8" class="empty">No roles match your filters.</td></tr>';
      renderPager('rolesPager', 0, 1, 1, 'roles');
      return;
    }}
    body.innerHTML = pageSlice.map(function (r) {{
      var srcCls = r.src_kind === 'ATS Direct' ? 'badge-ats' : 'badge-portal';
      var durCls = r.duration === '6-Mo / Immediate' ? 'long' : (r.duration === 'Rolling / Live Project' || r.duration === 'Full-Time' ? 'roll' : 'sip');
      var durHtml = '<span class="badge badge-dur ' + durCls + '">' + esc(r.duration || 'Summer SIP') + '</span>';
      var cyc = r.cycle + (r.inferred ? ' ~' : '');
      var linkHtml = r.url ? '<a class="ext-icon" href="' + esc(r.url) + '" target="_blank" rel="noopener" title="Apply">↗</a>' : '—';
      return '<tr>' +
        '<td><div class="comp-cell">' + renderAvatar(r.mono, r.brand_domain, r.company, r.site_url) + '<div><div class="comp-name">' + esc(r.company) + '</div><span class="badge ' + srcCls + '">' + esc(r.source_type) + '</span></div></div></td>' +
        '<td><strong>' + esc(r.title) + '</strong><div>' + trackBadgeHtml(r.track || 'SIP') + ' ' + fnBadgeHtml(r.fn) + durHtml + '</div>' + (r.skills.length ? '<div class="comp-sub">' + esc(r.skills.join(' · ')) + '</div>' : '') + '</td>' +
        '<td><span class="badge badge-domain">' + esc(r.domain) + '</span></td>' +
        '<td class="mono">' + esc(cyc) + '</td>' +
        '<td>' + renderCityCell(r.primary_city, r.all_cities) + '</td>' +
        '<td>' + renderPayCell(r.pay_main, r.pay_sub, r.pay_est) + '</td>' +
        '<td class="date-cell mono">' + esc(fmtDate(r.posted)) + '</td>' +
        '<td>' + linkHtml + '</td>' +
      '</tr>';
    }}).join('');
    renderPager('rolesPager', list.length, state.page, totalPages, 'roles');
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
      rows = [['Company', 'Tracks', 'Functions', 'SIP_Count', 'FP_Count', 'Signal_Tier', 'source_type', 'Source/ATS Detail', 'Active MBA Roles Count', 'Top_Roles', 'Domains', 'Cities', 'Compensation', 'Sample Role URL', 'Find_HR_URL', 'First Seen Date', 'Outreach Status']];
      list.forEach(function (c) {{
        rows.push([c.company, c.tracks, companyFunctions(c).join('; '), c.sip_count, c.fp_count, c.signal_tier, c.source_type, c.source_detail, c.active_roles, c.top_roles, c.domains.join('; '), c.all_cities.join('; '), c.stipend, c.sample_url, c.linkedin_hr_search_url, c.first_seen, getStatus(c.key)]);
      }});
      filename = 'mba-career-hiring-companies' + suffix + '.csv';
    }} else {{
      var rlist = ROLES.filter(matchesRole);
      rows = [['Company', 'Track', 'Function', 'Source/ATS Type', 'Title', 'Duration', 'Domain', 'Cycle', 'Location', 'Compensation', 'CTC Min LPA', 'CTC Max LPA', 'Skills', 'Posted', 'URL']];
      rlist.forEach(function (r) {{
        rows.push([r.company, r.track, r.fn || 'General Mgmt', r.source_type, r.title, r.duration, r.domain, r.cycle, r.location, r.pay, r.ctc_min_lpa == null ? '' : r.ctc_min_lpa, r.ctc_max_lpa == null ? '' : r.ctc_max_lpa, r.skills.join('; '), r.posted, r.url]);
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
    document.querySelectorAll('.ms-pop.open, .menu-pop.open, .status-menu.open').forEach(function (el) {{
      el.classList.remove('open');
    }});
  }}

  /* --- Admin Live Refresh Modal (browser PAT in localStorage) --- */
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
    var liveEl = document.getElementById('liveText');
    if (liveEl) liveEl.innerHTML = html;
    var dotEl = document.getElementById('liveDot');
    if (dotEl) dotEl.className = 'live-dot' + (isRunning ? ' running' : '');
    var stEl = document.getElementById('adminStatusText');
    if (stEl) stEl.innerHTML = html;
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
          var runBtn = document.getElementById('patRunBtn');
          if (run.status === 'completed') {{
            clearInterval(pollTimer);
            pollTimer = null;
            if (runBtn) runBtn.disabled = false;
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
    var btn = document.getElementById('patRunBtn');
    if (btn) btn.disabled = true;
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
            if (btn) btn.disabled = false;
            setPat('');
            setLiveStatus('Token rejected (' + resp.status + ') — please re-enter PAT', false);
          }} else {{
            if (btn) btn.disabled = false;
            setLiveStatus('Dispatch failed (HTTP ' + resp.status + ')', false);
          }}
        }});
      }})
      .catch(function () {{
        if (btn) btn.disabled = false;
        setLiveStatus('Network error triggering workflow', false);
      }});
  }}

  function openAdminModal() {{
    closeAllMenus();
    var modal = document.getElementById('adminModal');
    if (!modal) return;
    var pat = getPat();
    var inp = document.getElementById('patInput');
    var clr = document.getElementById('patClearBtn');
    if (inp) inp.value = pat;
    if (clr) clr.style.display = pat ? '' : 'none';
    modal.classList.add('open');
    if (inp) inp.focus();
  }}

  function closeAdminModal() {{
    var modal = document.getElementById('adminModal');
    if (modal) modal.classList.remove('open');
  }}

  (function initAdminControls() {{
    var isAdminParam = false;
    try {{
      isAdminParam = new URLSearchParams(window.location.search).get('admin') === '1';
    }} catch (e) {{ isAdminParam = false; }}
    var hdrBtn = document.getElementById('adminHeaderBtn');
    if (hdrBtn) {{
      if (isAdminParam) hdrBtn.style.display = '';
      hdrBtn.addEventListener('click', openAdminModal);
    }}
    var footBtn = document.getElementById('openAdminBtn');
    if (footBtn) footBtn.addEventListener('click', openAdminModal);
    var closeBtn = document.getElementById('adminCloseBtn');
    if (closeBtn) closeBtn.addEventListener('click', closeAdminModal);
    var modal = document.getElementById('adminModal');
    if (modal) {{
      modal.addEventListener('click', function (e) {{
        if (e.target === modal) closeAdminModal();
      }});
    }}
    var runBtn = document.getElementById('patRunBtn');
    if (runBtn) {{
      runBtn.addEventListener('click', function () {{
        var inp = document.getElementById('patInput');
        var val = (inp ? inp.value : '').trim() || getPat();
        if (!val) {{
          setLiveStatus('Please enter a GitHub PAT first.', false);
          return;
        }}
        setPat(val);
        var clr = document.getElementById('patClearBtn');
        if (clr) clr.style.display = '';
        triggerUpdate(val);
      }});
    }}
    var clearBtn = document.getElementById('patClearBtn');
    if (clearBtn) {{
      clearBtn.addEventListener('click', function () {{
        setPat('');
        var inp = document.getElementById('patInput');
        if (inp) inp.value = '';
        clearBtn.style.display = 'none';
        setLiveStatus('Saved PAT cleared.', false);
      }});
    }}
  }})();

  document.getElementById('q').addEventListener('input', function (e) {{
    state.q = e.target.value.trim().toLowerCase();
    state.page = 1;
    render();
  }});

  document.getElementById('tabCompanies').addEventListener('click', function () {{
    state.tab = 'companies';
    state.page = 1;
    render();
  }});
  document.getElementById('tabRoles').addEventListener('click', function () {{
    state.tab = 'roles';
    state.page = 1;
    render();
  }});
  document.getElementById('trackSwitcher').addEventListener('click', function (e) {{
    var btn = e.target.closest('button[data-track]');
    if (!btn) return;
    state.track = btn.dataset.track || 'All';
    state.page = 1;
    render();
  }});

  ['companiesPager', 'rolesPager'].forEach(function (pid) {{
    var pEl = document.getElementById(pid);
    if (!pEl) return;
    pEl.addEventListener('click', function (e) {{
      var btn = e.target.closest('button[data-pg]');
      if (!btn || btn.disabled) return;
      state.page += (btn.dataset.pg === 'next' ? 1 : -1);
      if (state.page < 1) state.page = 1;
      render();
      window.scrollTo({{ top: 0, behavior: 'smooth' }});
    }});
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
    state.page = 1;
    render();
  }});

  var filterGroupEl = document.getElementById('filterGroup');
  if (filterGroupEl) {{
    filterGroupEl.addEventListener('click', function (e) {{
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
    filterGroupEl.addEventListener('change', function (e) {{
      var cb = e.target;
      if (!cb || cb.type !== 'checkbox') return;
      var k = cb.dataset.k;
      var v = cb.value;
      var arr = state[k];
      if (!arr) return;
      var idx = arr.indexOf(v);
      if (cb.checked && idx === -1) arr.push(v);
      else if (!cb.checked && idx !== -1) arr.splice(idx, 1);
      state.page = 1;
      render();
    }});
  }}

  document.getElementById('activeChips').addEventListener('click', function (e) {{
    if (e.target.id === 'clearAllBtn') {{
      state.q = '';
      state.fn = [];
      state.domain = [];
      state.city = [];
      state.source = [];
      state.status = [];
      state.page = 1;
      document.getElementById('q').value = '';
      render();
      return;
    }}
    var btn = e.target.closest('button[data-rk]');
    if (!btn) return;
    var k = btn.dataset.rk;
    var v = btn.dataset.rv;
    state.page = 1;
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
      setStatus(wrap.dataset.key, opt.dataset.st);
      saveStatus();
      closeAllMenus();
      render();
    }}
  }});

  /* --- 1-Click Outreach Notes Export / Import (mba_career_outreach_v1) --- */
  var notesToastTimer = null;
  function showNotesToast(msg, isError) {{
    var el = document.getElementById('notesToast');
    if (!el) return;
    el.style.color = isError ? '#FCA5A5' : 'var(--emerald-text)';
    el.textContent = msg;
    if (notesToastTimer) clearTimeout(notesToastTimer);
    notesToastTimer = setTimeout(function () {{
      el.textContent = '';
    }}, 3500);
  }}

  (function initNotesBackup() {{
    var expBtn = document.getElementById('exportNotesBtn');
    var impBtn = document.getElementById('importNotesBtn');
    var impFile = document.getElementById('importNotesFile');
    if (expBtn) {{
      expBtn.addEventListener('click', function () {{
        var rawOutreach = statusMap;
        try {{
          var stored = localStorage.getItem(STORAGE_KEY);
          if (stored) rawOutreach = JSON.parse(stored) || statusMap;
        }} catch (e) {{}}
        var json = JSON.stringify(rawOutreach, null, 2);
        var blob = new Blob([json], {{ type: 'application/json;charset=utf-8;' }});
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = 'mba-outreach-notes-' + new Date().toISOString().slice(0, 10) + '.json';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        showNotesToast('Exported ' + Object.keys(rawOutreach).length + ' notes', false);
      }});
    }}
    if (impBtn && impFile) {{
      impBtn.addEventListener('click', function () {{
        impFile.click();
      }});
      impFile.addEventListener('change', function () {{
        var file = impFile.files && impFile.files[0];
        if (!file) return;
        var reader = new FileReader();
        reader.onload = function () {{
          try {{
            var parsed = JSON.parse(String(reader.result || ''));
            if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {{
              showNotesToast('Invalid notes JSON', true);
              return;
            }}
            var payload = (parsed.outreach && typeof parsed.outreach === 'object' && !Array.isArray(parsed.outreach))
              ? parsed.outreach
              : parsed;
            var merged = 0;
            Object.keys(payload).forEach(function (k) {{
              var val = payload[k];
              if (typeof val === 'string' && (val === 'Pending' || val === 'Contacted' || val === 'Skip')) {{
                statusMap[k] = val;
                merged++;
              }} else if (val && typeof val === 'object' && !Array.isArray(val)) {{
                statusMap[k] = val;
                merged++;
              }}
            }});
            saveStatus();
            render();
            showNotesToast('Imported ' + merged + ' entries', false);
          }} catch (err) {{
            showNotesToast('Could not parse JSON', true);
          }} finally {{
            impFile.value = '';
          }}
        }};
        reader.readAsText(file);
      }});
    }}
  }})();

  document.addEventListener('click', closeAllMenus);
  document.addEventListener('keydown', function (e) {{
    if (((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') || (e.key === '/' && document.activeElement.tagName !== 'INPUT')) {{
      e.preventDefault();
      var target = document.getElementById('q');
      if (target) target.focus();
    }} else if (e.key === 'Escape') {{
      closeAllMenus();
      closeAdminModal();
      if (document.activeElement && document.activeElement.id === 'q') {{
        document.activeElement.blur();
      }}
    }}
  }});

  refreshTimestamps();
  render();

  /* --- Dark / Light Theme Toggle (mba_sip_theme_v1) --- */
  (function initThemeToggle() {{
    var THEME_KEY = 'mba_sip_theme_v1';
    var btn = document.getElementById('themeToggle');
    function currentTheme() {{
      return document.documentElement.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
    }}
    function syncThemeBtn() {{
      if (!btn) return;
      var isLight = currentTheme() === 'light';
      btn.textContent = isLight ? '☾' : '☀';
      btn.title = isLight ? 'Switch to dark mode' : 'Switch to light mode';
      btn.setAttribute('aria-pressed', isLight ? 'true' : 'false');
    }}
    if (btn) {{
      btn.addEventListener('click', function () {{
        var next = currentTheme() === 'light' ? 'dark' : 'light';
        document.documentElement.setAttribute('data-theme', next);
        try {{ localStorage.setItem(THEME_KEY, next); }} catch (e) {{}}
        syncThemeBtn();
        if (typeof window.CustomEvent === 'function') {{
          window.dispatchEvent(new CustomEvent('mba-theme-change', {{ detail: next }}));
        }}
      }});
    }}
    syncThemeBtn();
  }})();

  /* --- Seasonal Snowfall Overlay (Dec 21 – Jan 1, local visitor date) --- */
  (function initSeasonalSnow() {{
    var now = new Date();
    var m = now.getMonth() + 1;
    var d = now.getDate();
    var inSeason = (m === 12 && d >= 21) || (m === 1 && d === 1);
    if (!inSeason) return;

    var canvas = document.getElementById('snowCanvas');
    var toggleBtn = document.getElementById('snowToggle');
    if (!canvas || !toggleBtn || !canvas.getContext) return;
    var ctx = canvas.getContext('2d');
    if (!ctx) return;
    var SNOW_KEY = 'mba_career_snow_v1';
    var reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    var savedPref = null;
    try {{
      savedPref = localStorage.getItem(SNOW_KEY);
    }} catch (e) {{
      savedPref = null;
    }}

    var enabled = savedPref ? savedPref === 'on' : !reduceMotion;
    var rafId = null;
    var lastTime = 0;
    var flakes = [];
    var width = 0;
    var height = 0;

    // Offscreen 32x32 radial-gradient snowflake sprite matching active dark/light theme.
    var sprite = document.createElement('canvas');
    sprite.width = 32;
    sprite.height = 32;
    var sctx = sprite.getContext('2d');
    function buildSnowSprite() {{
      if (!sctx) return;
      sctx.clearRect(0, 0, 32, 32);
      var isLight = document.documentElement.getAttribute('data-theme') === 'light';
      var grad = sctx.createRadialGradient(16, 16, 0, 16, 16, 16);
      if (isLight) {{
        grad.addColorStop(0, 'rgba(36, 86, 166, 0.35)');
        grad.addColorStop(0.35, 'rgba(36, 86, 166, 0.22)');
        grad.addColorStop(0.7, 'rgba(36, 86, 166, 0.08)');
        grad.addColorStop(1, 'rgba(36, 86, 166, 0)');
      }} else {{
        grad.addColorStop(0, 'rgba(255, 255, 255, 1)');
        grad.addColorStop(0.35, 'rgba(255, 255, 255, 0.85)');
        grad.addColorStop(0.7, 'rgba(255, 255, 255, 0.25)');
        grad.addColorStop(1, 'rgba(255, 255, 255, 0)');
      }}
      sctx.fillStyle = grad;
      sctx.fillRect(0, 0, 32, 32);
    }}
    buildSnowSprite();
    window.addEventListener('mba-theme-change', buildSnowSprite);

    function targetCount() {{
      var w = width || window.innerWidth || 1200;
      return Math.round(Math.max(45, Math.min(120, w / 12)));
    }}

    function resize() {{
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = window.innerWidth;
      height = window.innerHeight;
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }}

    function spawnFlake(randomY) {{
      var z = 0.15 + Math.pow(Math.random(), 1.6) * 0.85;
      var size = 1.5 + z * 5.5;
      return {{
        z: z,
        size: size,
        x: Math.random() * (width || window.innerWidth),
        y: randomY ? Math.random() * (height || window.innerHeight) : -size,
        vy: 18 + z * 55,
        alpha: 0.2 + z * 0.6,
        swayAmp: 8 + (1 - z) * 14,
        swayFreq: 0.4 + Math.random() * 0.9,
        phase: Math.random() * Math.PI * 2
      }};
    }}

    function ensureFlakes() {{
      var want = targetCount();
      while (flakes.length < want) {{
        flakes.push(spawnFlake(true));
      }}
      if (flakes.length > want) {{
        flakes.length = want;
      }}
    }}

    function stopLoop() {{
      if (rafId) {{
        cancelAnimationFrame(rafId);
        rafId = null;
      }}
      lastTime = 0;
    }}

    function step(nowMs) {{
      if (!enabled || document.hidden) {{
        stopLoop();
        return;
      }}
      if (!lastTime) lastTime = nowMs;
      var dt = Math.min((nowMs - lastTime) / 1000, 0.05);
      lastTime = nowMs;

      var t = nowMs / 1000;
      var wind = Math.sin(t * 0.15) * 18 + Math.sin(t * 0.043 + 1.7) * 12;

      ctx.clearRect(0, 0, width, height);
      for (var i = 0; i < flakes.length; i++) {{
        var f = flakes[i];
        f.x += (wind * (0.4 + f.z * 0.8) + Math.sin(t * f.swayFreq + f.phase) * f.swayAmp) * dt;
        f.y += f.vy * dt;

        if (f.y > height + f.size) {{
          flakes[i] = spawnFlake(false);
          continue;
        }}
        if (f.x > width + f.size) f.x = -f.size;
        else if (f.x < -f.size) f.x = width + f.size;

        ctx.globalAlpha = f.alpha;
        ctx.drawImage(sprite, f.x - f.size * 0.5, f.y - f.size * 0.5, f.size, f.size);
      }}
      ctx.globalAlpha = 1;
      rafId = requestAnimationFrame(step);
    }}

    function syncSnowState() {{
      toggleBtn.style.display = 'inline-flex';
      toggleBtn.className = 'snow-btn' + (enabled ? ' on' : '');
      toggleBtn.setAttribute('aria-pressed', enabled ? 'true' : 'false');
      toggleBtn.title = enabled ? 'Turn seasonal snowfall off' : 'Turn seasonal snowfall on';
      if (enabled) {{
        resize();
        ensureFlakes();
        canvas.style.display = 'block';
        if (!document.hidden && !rafId) {{
          lastTime = 0;
          rafId = requestAnimationFrame(step);
        }}
      }} else {{
        stopLoop();
        ctx.clearRect(0, 0, width, height);
        canvas.style.display = 'none';
      }}
    }}

    toggleBtn.addEventListener('click', function () {{
      enabled = !enabled;
      try {{ localStorage.setItem(SNOW_KEY, enabled ? 'on' : 'off'); }} catch (e) {{}}
      syncSnowState();
    }});

    document.addEventListener('visibilitychange', function () {{
      if (!enabled) return;
      if (document.hidden) {{
        stopLoop();
      }} else if (!rafId) {{
        lastTime = 0;
        rafId = requestAnimationFrame(step);
      }}
    }});

    window.addEventListener('resize', function () {{
      if (enabled) {{
        resize();
        ensureFlakes();
      }}
    }});

    syncSnowState();
  }})();
}})();
</script>
</body></html>"""

    os.makedirs(paths.DOCS_DIR, exist_ok=True)
    with open(paths.DASHBOARD_PATH, "w", encoding="utf-8") as f:
        f.write(html_doc)
    favicon_svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="36" height="36">
  <rect width="64" height="64" rx="16" fill="#2456A6"/>
  <path d="M16 46 V24 L32 38 L48 24 V46" fill="none" stroke="#FFFFFF" stroke-width="5.5" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="32" cy="17" r="5" fill="#DF3E86"/>
</svg>
"""
    with open(os.path.join(paths.DOCS_DIR, "favicon.svg"), "w", encoding="utf-8") as f:
        f.write(favicon_svg)
