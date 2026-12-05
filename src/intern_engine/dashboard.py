"""Generate a self-contained PlaceCom dashboard for Netlify / GitHub Pages.

Writes docs/index.html with:
  - Two tabs: Hiring Companies (default PlaceCom view) and All Roles
  - Instant search + clickable filter chips (Source, Domain, City, Cycle, Status)
  - Lightweight localStorage outreach status toggle (Pending / Contacted / Skip)
  - 1-click filtered CSV export + direct links to docs/data/*.csv
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from html import escape

from . import config, paths, readme


def _sort_key(r: dict):
    return ((r.get("posted_at") or "")[:10], (r.get("first_seen_at") or ""))


def _cards(stats: dict, company_count: int, direct_count: int) -> str:
    items = [
        ("Hiring Companies", company_count),
        ("Direct ATS Companies", direct_count),
        ("Active MBA Roles", stats.get("open_total", 0)),
        ("Boards Polled", f"{stats.get('companies_total', 0):,}"),
        ("Fetch Success", f"{int(stats.get('fetch_success_rate', 0) * 100)}%"),
        ("New This Run", stats.get("new_this_run", 0)),
    ]
    return "".join(
        f'<div class="card"><div class="num">{escape(str(v))}</div>'
        f'<div class="lbl">{escape(label)}</div></div>'
        for label, v in items
    )


def _bars(counter: dict) -> str:
    if not counter:
        return "<p class='muted'>none</p>"
    top = max(counter.values())
    rows = []
    for name, n in sorted(counter.items(), key=lambda kv: -kv[1]):
        pct = int(n / top * 100) if top else 0
        rows.append(
            f'<div class="bar"><span class="bname">{escape(str(name))}</span>'
            f'<span class="btrack"><span class="bfill" style="width:{pct}%"></span></span>'
            f'<span class="bval">{n}</span></div>'
        )
    return "".join(rows)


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


def _safe_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def generate(store_data: dict, stats: dict) -> None:
    open_jobs = [r for r in store_data.values() if r.get("is_open")]
    open_jobs.sort(key=_sort_key, reverse=True)

    per_company = config.max_per_company(config.load_config())
    if per_company > 0:
        seen: dict[str, int] = {}
        capped: list[dict] = []
        for r in open_jobs:
            key = (r.get("company") or "").lower().strip()
            if seen.get(key, 0) >= per_company:
                continue
            seen[key] = seen.get(key, 0) + 1
            capped.append(r)
        open_jobs = capped

    companies = readme.build_hiring_companies(open_jobs)
    direct_count = sum(1 for c in companies if c.get("is_direct"))
    updated = datetime.now(UTC).strftime("%b %d, %Y at %H:%M UTC")
    repo = config.repo_slug()

    # Prepare compact client-side JSON payloads
    company_payload = []
    city_counts: Counter = Counter()
    for c in companies:
        city_tags = sorted({b for loc in c["cities"] for b in _city_bucket(loc)})
        for b in city_tags:
            city_counts[b] += 1
        cities_str = "; ".join(c["cities"][:6]) + (" (+more)" if len(c["cities"]) > 6 else "")
        company_payload.append(
            {
                "key": c["company_key"],
                "company": c["company"],
                "source_type": c["source_type"],
                "src_kind": "Direct ATS" if c["is_direct"] else "Job Portal",
                "active_roles": c["active_roles"],
                "domains": c["domains"],
                "cycles": c["cycles"],
                "cities": cities_str or "India",
                "city_tags": city_tags,
                "stipend": c["stipend"],
                "sample_url": c["sample_url"],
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
        src_kind = "Job Portal" if config.is_portal_source(r.get("source")) else "Direct ATS"
        loc = (r.get("location") or "").strip() or "India"
        roles_payload.append(
            {
                "company": r.get("company") or "",
                "source_type": config.source_type_label(r.get("source")),
                "src_kind": src_kind,
                "title": r.get("title") or "",
                "cycle": r.get("season") or "",
                "inferred": bool(r.get("season_inferred")),
                "domain": cat,
                "location": loc,
                "city_tags": _city_bucket(loc),
                "pay": str(salary),
                "skills": [str(s) for s in (r.get("skills") or [])[:5]],
                "posted": (r.get("posted_at") or "")[:10] or "—",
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
<title>IIM Raipur PlaceCom — India MBA Summer Internships</title>
<meta name="description" content="India MBA summer internships, Management Trainees & Live Projects — IIM Raipur PlaceCom.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
  :root {{ --bg:#090b10; --card:#111521; --card2:#161b2a; --line:#23293d; --txt:#e8ecf5;
           --muted:#8b93ab; --accent:#6366f1; --accent2:#818cf8; --green:#22c55e;
           --amber:#f59e0b; --slate:#64748b; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--txt);
          font:14px/1.55 'Inter',-apple-system,BlinkMacSystemFont,sans-serif; }}
  .wrap {{ max-width:1240px; margin:0 auto; padding:28px 20px 72px; }}
  header {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:flex-start; gap:16px; margin-bottom:22px; }}
  h1 {{ font-size:26px; margin:0 0 4px; background:linear-gradient(135deg,#818cf8,#c084fc);
        -webkit-background-clip:text; -webkit-text-fill-color:transparent; }}
  .sub {{ color:var(--muted); margin:0; font-size:13px; }}
  .sub a {{ color:var(--accent2); text-decoration:none; }}
  .sub a:hover {{ text-decoration:underline; }}
  .actions {{ display:flex; flex-wrap:wrap; gap:8px; align-items:center; }}
  .btn {{ background:var(--card); color:var(--txt); border:1px solid var(--line); border-radius:9px;
          padding:8px 13px; font-size:12.5px; font-weight:600; cursor:pointer; text-decoration:none;
          display:inline-flex; align-items:center; gap:6px; transition:border-color .15s, background .15s; }}
  .btn:hover {{ border-color:var(--accent); background:var(--card2); }}
  .btn.primary {{ background:var(--accent); border-color:var(--accent); color:#fff; }}
  .btn.primary:hover {{ background:#5558e6; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:10px; margin-bottom:20px; }}
  .card {{ background:var(--card); border:1px solid var(--line); border-radius:11px; padding:14px 16px; }}
  .num {{ font-size:24px; font-weight:700; letter-spacing:-.3px; }}
  .lbl {{ color:var(--muted); font-size:11px; margin-top:2px; text-transform:uppercase; letter-spacing:.5px; }}
  .tabs {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:12px;
           border-bottom:1px solid var(--line); margin:18px 0 14px; padding-bottom:10px; }}
  .tab-group {{ display:flex; gap:8px; }}
  .tab {{ background:transparent; color:var(--muted); border:1px solid transparent; border-radius:9px;
          padding:8px 14px; font-size:13.5px; font-weight:600; cursor:pointer; }}
  .tab.active {{ background:var(--card2); color:var(--txt); border-color:var(--line); }}
  .status-summary {{ display:flex; gap:12px; font-size:12px; color:var(--muted); align-items:center; }}
  .dot {{ display:inline-block; width:8px; height:8px; border-radius:50%; margin-right:5px; }}
  .dot.pending {{ background:var(--amber); }}
  .dot.contacted {{ background:var(--green); }}
  .dot.skip {{ background:var(--slate); }}
  .controls {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:14px; margin-bottom:14px; }}
  .search-row {{ display:flex; flex-wrap:wrap; gap:10px; margin-bottom:10px; }}
  .search-row input {{ flex:1; min-width:240px; background:var(--bg); color:var(--txt); border:1px solid var(--line);
                       border-radius:9px; padding:9px 12px; font-size:13.5px; font-family:inherit; }}
  .search-row input:focus {{ outline:none; border-color:var(--accent); }}
  .chip-row {{ display:flex; flex-wrap:wrap; gap:6px; align-items:center; margin-top:7px; }}
  .chip-lbl {{ color:var(--muted); font-size:11px; font-weight:600; text-transform:uppercase; letter-spacing:.4px;
               min-width:58px; }}
  .chip {{ background:var(--bg); color:var(--muted); border:1px solid var(--line); border-radius:999px;
           padding:4px 10px; font-size:12px; cursor:pointer; font-family:inherit; transition:all .12s; }}
  .chip:hover {{ color:var(--txt); border-color:#3a4364; }}
  .chip.active {{ background:rgba(99,102,241,.18); color:#c7d2fe; border-color:var(--accent); font-weight:600; }}
  .meta-bar {{ display:flex; justify-content:space-between; align-items:center; margin:10px 0 8px; font-size:12.5px; color:var(--muted); }}
  .table-wrap {{ overflow-x:auto; background:var(--card); border:1px solid var(--line); border-radius:12px; }}
  table {{ width:100%; border-collapse:collapse; font-size:13px; }}
  th,td {{ text-align:left; padding:10px 12px; border-bottom:1px solid var(--line); vertical-align:top; }}
  th {{ color:var(--muted); font-weight:600; font-size:11px; text-transform:uppercase; letter-spacing:.5px;
        background:var(--card2); white-space:nowrap; }}
  tr:last-child td {{ border-bottom:none; }}
  tr.row-skip {{ opacity:.52; }}
  a.ext {{ color:var(--accent2); text-decoration:none; font-weight:600; white-space:nowrap; }}
  a.ext:hover {{ text-decoration:underline; }}
  .badge {{ display:inline-block; padding:2px 8px; border-radius:999px; font-size:11px; font-weight:500;
            white-space:nowrap; margin:2px 3px 2px 0; }}
  .badge.direct {{ background:rgba(34,197,94,.14); color:#86efac; border:1px solid rgba(34,197,94,.3); }}
  .badge.portal {{ background:rgba(99,102,241,.14); color:#c7d2fe; border:1px solid rgba(99,102,241,.28); }}
  .badge.domain {{ background:var(--bg); color:var(--txt); border:1px solid var(--line); }}
  .badge.sk {{ background:var(--bg); color:#a5b4fc; border:1px solid var(--line); font-size:10.5px; }}
  .st-group {{ display:inline-flex; border:1px solid var(--line); border-radius:8px; overflow:hidden; background:var(--bg); }}
  .st-btn {{ background:transparent; color:var(--muted); border:none; padding:4px 8px; font-size:11px; font-weight:600;
             cursor:pointer; font-family:inherit; }}
  .st-btn + .st-btn {{ border-left:1px solid var(--line); }}
  .st-btn.active-pending {{ background:rgba(245,158,11,.18); color:#fcd34d; }}
  .st-btn.active-contacted {{ background:rgba(34,197,94,.2); color:#86efac; }}
  .st-btn.active-skip {{ background:rgba(100,116,139,.28); color:#cbd5e1; }}
  details.analytics {{ margin-top:24px; background:var(--card); border:1px solid var(--line); border-radius:12px; padding:12px 16px; }}
  details.analytics summary {{ cursor:pointer; font-weight:600; font-size:13.5px; }}
  .panels {{ display:grid; grid-template-columns:1fr 1fr; gap:18px; margin-top:12px; }}
  @media(max-width:720px) {{ .panels {{ grid-template-columns:1fr; }} }}
  .bar {{ display:flex; align-items:center; gap:10px; margin:5px 0; font-size:12.5px; }}
  .bname {{ width:155px; color:var(--muted); }}
  .btrack {{ flex:1; height:6px; background:#1c2236; border-radius:6px; overflow:hidden; }}
  .bfill {{ display:block; height:100%; background:linear-gradient(90deg,#6366f1,#a855f7); border-radius:6px; }}
  .bval {{ width:34px; text-align:right; }}
  .muted {{ color:var(--muted); }}
  .empty {{ padding:28px; text-align:center; color:var(--muted); }}
  footer {{ color:var(--muted); font-size:12px; margin-top:28px; padding-top:16px; border-top:1px solid var(--line); }}
</style></head><body><div class="wrap">
  <header>
    <div>
      <h1>🇮🇳 IIM Raipur PlaceCom — MBA Summer Internships</h1>
      <p class="sub">Strictly India-located MBA SIP, Management Trainees &amp; Live Projects · Refreshed {escape(updated)} ·
        <a href="api/hiring_companies.json">Companies JSON</a> ·
        <a href="api/jobs.json">Jobs JSON</a> ·
        <a href="feed.xml">RSS</a> ·
        <a href="https://github.com/{escape(repo)}" target="_blank" rel="noopener">GitHub</a>
      </p>
    </div>
    <div class="actions">
      <a class="btn" href="data/hiring_companies.csv" download="hiring_companies.csv">⬇ Calling DB CSV</a>
      <a class="btn" href="data/internships.csv" download="internships.csv">⬇ All Roles CSV</a>
      <button class="btn primary" id="exportBtn" type="button">⬇ Export Filtered CSV</button>
    </div>
  </header>

  <div class="grid">{_cards(stats, len(companies), direct_count)}</div>

  <div class="tabs">
    <div class="tab-group">
      <button class="tab active" id="tabCompanies" type="button">Hiring Companies ({len(companies)})</button>
      <button class="tab" id="tabRoles" type="button">All Roles ({len(roles_payload)})</button>
    </div>
    <div class="status-summary" id="statusSummary"></div>
  </div>

  <div class="controls">
    <div class="search-row">
      <input id="q" type="search" placeholder="Instant search: company, role title, domain, city, stipend, or skill…" autocomplete="off">
      <button class="btn" id="resetFilters" type="button">Reset Filters</button>
    </div>
    <div class="chip-row" id="chipsSource"></div>
    <div class="chip-row" id="chipsDomain"></div>
    <div class="chip-row" id="chipsCity"></div>
    <div class="chip-row" id="chipsCycle"></div>
    <div class="chip-row" id="chipsStatus"></div>
  </div>

  <div class="meta-bar">
    <span id="resultCount"></span>
    <span class="muted">Outreach statuses are saved locally in your browser (localStorage).</span>
  </div>

  <div class="table-wrap" id="companiesWrap">
    <table>
      <thead>
        <tr>
          <th>Company</th>
          <th>Source / ATS</th>
          <th>Roles</th>
          <th>Domains</th>
          <th>Cities</th>
          <th>Stipend / Benchmark</th>
          <th>First Seen</th>
          <th>Link</th>
          <th>PlaceCom Status</th>
        </tr>
      </thead>
      <tbody id="companiesBody"></tbody>
    </table>
  </div>

  <div class="table-wrap" id="rolesWrap" style="display:none">
    <table>
      <thead>
        <tr>
          <th>Company</th>
          <th>Role</th>
          <th>Domain</th>
          <th>Cycle</th>
          <th>City / Location</th>
          <th>Stipend / Benchmark</th>
          <th>Posted</th>
          <th>Apply</th>
        </tr>
      </thead>
      <tbody id="rolesBody"></tbody>
    </table>
  </div>

  <details class="analytics">
    <summary>Pipeline breakdown (by domain, source, cycle, region)</summary>
    <div class="panels">
      <div><h3>By MBA Domain</h3>{_bars(by_category)}</div>
      <div><h3>By Source</h3>{_bars(stats.get("roles_by_source", {}))}</div>
      <div><h3>By Cycle</h3>{_bars(stats.get("roles_by_cycle", {}))}</div>
      <div><h3>By Region</h3>{_bars(stats.get("roles_by_region", {}))}</div>
    </div>
  </details>

  <footer>IIM Raipur PlaceCom Intern Engine · Strictly India-located MBA roles · Auto-updated every 6 hours via GitHub Actions.</footer>
</div>

<script>
(function () {{
  var COMPANIES = {_safe_json(company_payload)};
  var ROLES = {_safe_json(roles_payload)};
  var DOMAINS = {_safe_json(domains)};
  var CITIES = {_safe_json(top_cities)};
  var CYCLES = {_safe_json(cycles)};
  var STORAGE_KEY = 'iimr_placecom_status_v1';

  var statusMap = {{}};
  try {{
    statusMap = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{{}}') || {{}};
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
    q: '',
    source: 'All',
    domain: 'All',
    city: 'All',
    cycle: 'All',
    status: 'All'
  }};

  function esc(s) {{
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }}

  function renderChipRow(elId, label, values, stateKey) {{
    var el = document.getElementById(elId);
    var html = '<span class="chip-lbl">' + esc(label) + '</span>';
    ['All'].concat(values).forEach(function (val) {{
      var active = state[stateKey] === val ? ' active' : '';
      html += '<button type="button" class="chip' + active + '" data-k="' + stateKey + '" data-v="' + esc(val) + '">' + esc(val) + '</button>';
    }});
    el.innerHTML = html;
  }}

  function renderAllChips() {{
    renderChipRow('chipsSource', 'Source', ['Direct ATS', 'Job Portal'], 'source');
    renderChipRow('chipsDomain', 'Domain', DOMAINS, 'domain');
    renderChipRow('chipsCity', 'City', CITIES, 'city');
    renderChipRow('chipsCycle', 'Cycle', CYCLES, 'cycle');
    var statusRow = document.getElementById('chipsStatus');
    if (state.tab === 'companies') {{
      statusRow.style.display = 'flex';
      renderChipRow('chipsStatus', 'Status', ['Pending', 'Contacted', 'Skip'], 'status');
    }} else {{
      statusRow.style.display = 'none';
    }}
  }}

  function matchesCompany(c) {{
    if (state.source !== 'All' && c.src_kind !== state.source) return false;
    if (state.domain !== 'All' && c.domains.indexOf(state.domain) === -1) return false;
    if (state.city !== 'All' && c.city_tags.indexOf(state.city) === -1) return false;
    if (state.cycle !== 'All' && c.cycles.indexOf(state.cycle) === -1) return false;
    var st = getStatus(c.key);
    if (state.status !== 'All' && st !== state.status) return false;
    if (state.q) {{
      var hay = (c.company + ' ' + c.source_type + ' ' + c.domains.join(' ') + ' ' + c.cities + ' ' + c.stipend).toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }}
    return true;
  }}

  function matchesRole(r) {{
    if (state.source !== 'All' && r.src_kind !== state.source) return false;
    if (state.domain !== 'All' && r.domain !== state.domain) return false;
    if (state.city !== 'All' && r.city_tags.indexOf(state.city) === -1) return false;
    if (state.cycle !== 'All' && r.cycle !== state.cycle) return false;
    if (state.q) {{
      var hay = (r.company + ' ' + r.title + ' ' + r.domain + ' ' + r.location + ' ' + r.pay + ' ' + r.skills.join(' ') + ' ' + r.source_type).toLowerCase();
      if (hay.indexOf(state.q) === -1) return false;
    }}
    return true;
  }}

  function updateStatusSummary() {{
    var counts = {{ Pending: 0, Contacted: 0, Skip: 0 }};
    COMPANIES.forEach(function (c) {{
      var s = getStatus(c.key);
      counts[s] = (counts[s] || 0) + 1;
    }});
    document.getElementById('statusSummary').innerHTML =
      '<span><i class="dot pending"></i>Pending: <strong>' + counts.Pending + '</strong></span>' +
      '<span><i class="dot contacted"></i>Contacted: <strong>' + counts.Contacted + '</strong></span>' +
      '<span><i class="dot skip"></i>Skip: <strong>' + counts.Skip + '</strong></span>';
  }}

  function renderCompanies() {{
    var list = COMPANIES.filter(matchesCompany);
    var body = document.getElementById('companiesBody');
    document.getElementById('resultCount').textContent = 'Showing ' + list.length + ' of ' + COMPANIES.length + ' hiring companies';
    if (!list.length) {{
      body.innerHTML = '<tr><td colspan="9" class="empty">No hiring companies match these filters.</td></tr>';
      return list;
    }}
    body.innerHTML = list.map(function (c) {{
      var st = getStatus(c.key);
      var rowCls = st === 'Skip' ? ' class="row-skip"' : '';
      var srcCls = c.src_kind === 'Direct ATS' ? 'direct' : 'portal';
      var domainHtml = c.domains.map(function (d) {{ return '<span class="badge domain">' + esc(d) + '</span>'; }}).join('');
      var linkHtml = c.sample_url ? '<a class="ext" href="' + esc(c.sample_url) + '" target="_blank" rel="noopener">Open ↗</a>' : '—';
      var toggleHtml = '<div class="st-group" data-key="' + esc(c.key) + '">' +
        ['Pending', 'Contacted', 'Skip'].map(function (opt) {{
          var cls = st === opt ? ' active-' + opt.toLowerCase() : '';
          return '<button type="button" class="st-btn' + cls + '" data-st="' + opt + '">' + opt + '</button>';
        }}).join('') +
      '</div>';
      return '<tr' + rowCls + '>' +
        '<td><strong>' + esc(c.company) + '</strong></td>' +
        '<td><span class="badge ' + srcCls + '">' + esc(c.source_type) + '</span></td>' +
        '<td><strong>' + c.active_roles + '</strong></td>' +
        '<td>' + domainHtml + '</td>' +
        '<td>' + esc(c.cities) + '</td>' +
        '<td class="muted">' + esc(c.stipend || '—') + '</td>' +
        '<td class="muted">' + esc(c.first_seen || '—') + '</td>' +
        '<td>' + linkHtml + '</td>' +
        '<td>' + toggleHtml + '</td>' +
      '</tr>';
    }}).join('');
    return list;
  }}

  function renderRoles() {{
    var list = ROLES.filter(matchesRole);
    var body = document.getElementById('rolesBody');
    document.getElementById('resultCount').textContent = 'Showing ' + list.length + ' of ' + ROLES.length + ' active roles';
    if (!list.length) {{
      body.innerHTML = '<tr><td colspan="8" class="empty">No roles match these filters.</td></tr>';
      return list;
    }}
    body.innerHTML = list.map(function (r) {{
      var srcCls = r.src_kind === 'Direct ATS' ? 'direct' : 'portal';
      var skHtml = r.skills.length ? '<div>' + r.skills.map(function (s) {{ return '<span class="badge sk">' + esc(s) + '</span>'; }}).join('') + '</div>' : '';
      var cyc = r.cycle + (r.inferred ? ' ~' : '');
      var linkHtml = r.url ? '<a class="ext" href="' + esc(r.url) + '" target="_blank" rel="noopener">Apply ↗</a>' : '—';
      return '<tr>' +
        '<td><strong>' + esc(r.company) + '</strong><div><span class="badge ' + srcCls + '">' + esc(r.source_type) + '</span></div></td>' +
        '<td>' + esc(r.title) + skHtml + '</td>' +
        '<td><span class="badge domain">' + esc(r.domain) + '</span></td>' +
        '<td><span class="badge portal">' + esc(cyc) + '</span></td>' +
        '<td>' + esc(r.location) + '</td>' +
        '<td class="muted">' + esc(r.pay || '—') + '</td>' +
        '<td class="muted">' + esc(r.posted) + '</td>' +
        '<td>' + linkHtml + '</td>' +
      '</tr>';
    }}).join('');
    return list;
  }}

  function render() {{
    renderAllChips();
    updateStatusSummary();
    document.getElementById('tabCompanies').className = 'tab' + (state.tab === 'companies' ? ' active' : '');
    document.getElementById('tabRoles').className = 'tab' + (state.tab === 'roles' ? ' active' : '');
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
    if (state.tab === 'companies') {{
      var list = COMPANIES.filter(matchesCompany);
      rows = [['Company', 'Source/ATS Type', 'Active MBA Roles Count', 'Domains', 'Cities', 'Stipend/Benchmark', 'Sample Role URL', 'First Seen Date', 'PlaceCom Status']];
      list.forEach(function (c) {{
        rows.push([c.company, c.source_type, c.active_roles, c.domains.join('; '), c.cities, c.stipend, c.sample_url, c.first_seen, getStatus(c.key)]);
      }});
      filename = 'placecom-hiring-companies.csv';
    }} else {{
      var rlist = ROLES.filter(matchesRole);
      rows = [['Company', 'Source/ATS Type', 'Title', 'Domain', 'Cycle', 'Location', 'Stipend/Benchmark', 'Skills', 'Posted', 'URL']];
      rlist.forEach(function (r) {{
        rows.push([r.company, r.source_type, r.title, r.domain, r.cycle, r.location, r.pay, r.skills.join('; '), r.posted, r.url]);
      }});
      filename = 'placecom-all-roles.csv';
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
  document.getElementById('resetFilters').addEventListener('click', function () {{
    state.q = '';
    state.source = 'All';
    state.domain = 'All';
    state.city = 'All';
    state.cycle = 'All';
    state.status = 'All';
    document.getElementById('q').value = '';
    render();
  }});
  document.getElementById('exportBtn').addEventListener('click', exportFilteredCSV);

  document.querySelector('.controls').addEventListener('click', function (e) {{
    var btn = e.target.closest('.chip');
    if (!btn) return;
    state[btn.dataset.k] = btn.dataset.v;
    render();
  }});

  document.getElementById('companiesBody').addEventListener('click', function (e) {{
    var btn = e.target.closest('.st-btn');
    if (!btn) return;
    var grp = btn.closest('.st-group');
    if (!grp) return;
    statusMap[grp.dataset.key] = btn.dataset.st;
    saveStatus();
    render();
  }});

  render();
}})();
</script>
</body></html>"""

    os.makedirs(paths.DOCS_DIR, exist_ok=True)
    with open(paths.DASHBOARD_PATH, "w", encoding="utf-8") as f:
        f.write(html_doc)
