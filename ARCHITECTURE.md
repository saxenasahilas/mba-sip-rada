# MBA SIP Radar India — Architecture

A self-updating engine tracking **MBA Summer Internships (SIP)**, **Management Trainees**, and **Live Projects** across India. Polls corporate ATS boards and Indian job portals every 6 hours via GitHub Actions, deduplicates across sources, and deploys static outputs from `docs/` via Netlify (`netlify.toml`).

## Pipeline Overview (`run.py update`)

1. **Registry & Circuit Breaker (`health.py`)**: Reads ~5,990 entries from `data/companies.json` and benches persistently failing boards with exponential backoff.
2. **Concurrent Fetch (`pipeline.py`, `connectors/*.py`)**: Polls corporate ATS endpoints (`workday`, `greenhouse`, `lever`, `ashby`, `smartrecruiters`, `oracle`, `rippling`, `workable`, `custom`) and Indian portals (`linkedin`, `unstop`, `naukri`, `indeed`, `instahyre`, `wellfound`).
3. **Classification & Guardrails (`filters.py`, `quality.py`)**:
   - `role_scope: "mba"` across 9 MBA domains (*Consulting & Strategy*, *Finance & Markets*, *Product Management*, *Marketing & Brand*, *Sales & Growth*, *Operations & Supply Chain*, *HR & People*, *General Management*, *Business Analytics*).
   - `regions: ["India"]` keeps strictly India-located roles.
   - Anti-noise gate drops unpaid roles, telecalling/BPO, field/D2D sales, campus ambassadors, CA articleships/industrial trainees, pure SWE/hardware roles, and staffing agencies (`data/blocklist.json`).
   - Portal stipend floor (`min_monthly_stipend_inr: 25000`) drops low-stipend portal listings while preserving unstated-pay ATS Direct roles.
   - Duration tagging classifies roles into `Summer SIP`, `6-Mo / Immediate`, or `Rolling / Live Project`.
4. **Canonical Alias Deduplication (`quality.py`, `pipeline.py`)**: Strips legal/regional suffixes (`Pvt. Ltd.`, `India`, `Solutions`, etc.), folds aliases (`G-P` → `Globalization Partners`, `Motorola` → `Motorola Solutions`), and prefers **ATS Direct** over **Portal** duplicates.
5. **Enrichment & Dead-Link Check (`enrich.py`, `skills.py`, `compensation.py`, `linkcheck.py`)**: Extracts MBA skills, degree (`MBA/PGDM`), stipends, and grounded compensation benchmarks; removes confirmed 404 Apply links.
6. **Publishing (`readme.py`, `dashboard.py`, `publish.py`)**:
   - `README.md`: Tiered/ATS-first tables (`max_per_company: 2`).
   - `data/hiring_companies.csv` & `docs/data/hiring_companies.csv`: Deduplicated company outreach DB with `source_type` and `linkedin_hr_search_url`.
   - `data/internships.csv` & `docs/data/internships.csv`: Full active roles export.
   - `docs/index.html`: Editorial Financial Terminal static dashboard deployed by `netlify.toml` (`publish = "docs"`).
   - `docs/api/*.json` & `docs/feed.xml`: JSON API and Atom RSS feed.

## Configuration (`data/config.json`)

| Key | Value | Purpose |
| --- | --- | --- |
| `role_scope` | `"mba"` | 9-domain MBA classification & anti-noise guardrails |
| `regions` | `["India"]` | Strict India-only location scope |
| `min_monthly_stipend_inr` | `25000` | Portal monthly stipend floor (₹25,000/mo) |
| `max_per_company` | `2` | README per-company display cap (all roles kept in `hiring_companies.csv`) |
| `list_sort` | `"priority"` | Ranks ATS Direct & Tier-1 brands above generic portal posts |
| `internshala_enabled` | `false` | Disabled by default due to low-stipend noise |
| `include_interndoor` | `false` | Software-only feed disabled for MBA scope |
| `include_ypatodkar` | `false` | US-only remote board disabled for India-only scope |

## Hosting & Automation

- **Netlify (`netlify.toml`)**: Publishes `docs/` directly with zero build step.
- **Update Schedule (`.github/workflows/update.yml`)**: Runs every 6 hours (`0 */6 * * *` UTC) and commits updated `data/`, `docs/`, and `README.md`.
- **Discovery Schedule (`.github/workflows/discover.yml`)**: Runs daily (`0 2 * * *` UTC) to probe new ATS boards from `companies.txt`.
