# MBA SIP Radar India

A self-updating engine that tracks MBA Summer Internships (SIP), Management
Trainees, and Live Projects in India. It reads public company hiring feeds and
Indian job portals, applies anti-noise and India-only guardrails, and regenerates
`README.md`, `data/hiring_companies.csv`, `data/internships.csv`, the static
dashboard (`docs/index.html`), RSS feed (`docs/feed.xml`), and JSON API on every
6-hour run.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full pipeline design.

The public-facing page is `README.md` — it is generated, so edit
`src/intern_engine/readme.py` rather than the file itself.

## Layout

```
run.py                     CLI entrypoint
src/intern_engine/
  paths.py                 every file path, computed from the repo root
  models.py                the one Job dataclass every connector produces
  net.py                   shared async HTTP: retries, backoff, per-host limits
  filters.py               internship / MBA scope / duration / stipend floor / India region
  skills.py                pulls MBA skills, pay, stipend, degree out of posting text
  compensation.py          MBA stipend & CTC estimates for roles that state none
  priority.py              company prestige & ATS Direct signal-tier ranking
  quality.py               blocklist + canonical company alias normalization
  slug_variants.py         company name -> candidate ATS slugs
  discover.py              finds new companies and resolves their ATS boards
  interndoor.py            legacy software seed reader (disabled in MBA mode)
  harvester.py             probes candidate slugs to validate a registry entry
  pipeline.py              the run: fetch -> filter -> alias dedup -> enrich -> store
  enrich.py                per-role detail fetch that fills in skills and pay
  health.py                circuit breaker that quarantines dead endpoints
  linkcheck.py             re-checks open Apply links, removes 404s
  store.py                 the job store: first-seen, open/closed, retention
  trends.py                postings-per-week chart
  readme.py                renders README.md, internships.csv, and hiring_companies.csv
  dashboard.py             renders docs/index.html (Editorial Financial Terminal UI)
  publish.py               renders docs/feed.xml, docs/api/*.json, and copies docs/data/*.csv
  connectors/              one module per ATS, each exposing fetch(company, net)
```

## Adding a company

1. Append the name to `companies.txt` (one per line).
2. Run `python run.py discover`.

Discovery resolves the name to a real ATS board by generating slug candidates
(`slug_variants.generate_candidates`) and probing them. For Workday and Oracle
tenants, which cannot be derived from a company name, it instead mines the
apply URLs out of the public internship datasets — which is how most large
Indian employers get picked up.

Confirm the outcome in `tracked_companies.txt` / `untracked_companies.txt`.

## Adding an ATS

1. Create `src/intern_engine/connectors/<ats>.py` exposing exactly
   `async def fetch(company: dict, net: Net) -> list[Job]`.
2. Register it in `pipeline.CONNECTORS`, keyed on the `ats` value.
3. Make it discoverable: add a probe template in `discover._PROBE_URLS` and a
   URL pattern in `discover._PATTERNS`. Without one of those, the platform can
   only be onboarded by hand-editing `data/companies.json`.

A connector should raise when the board is entirely unavailable — that is what
trips the circuit breaker in `health.py`, and returning an empty list instead
would mark every one of the company's roles closed.

`ypatodkar` is a deliberate exception to the India scope: it is a US-only VC
directory, so its roles would be vetoed by the region filter. It keeps only
remote internships, tags them `scope="global"`, and `readme._group` renders them
into their own trailing section (`readme.GLOBAL_SECTION`) with a caveat. A new
connector that is also out-of-scope follows the same path — set `scope` rather
than loosening `filters.region_ok`, which would let every US Workday tenant
flood the India list.

## Config

`data/config.json`, overlaid onto `config.DEFAULTS`.

| key | default | meaning |
|---|---|---|
| `cycles` | `["Summer 2027", "Spring 2027", "Winter 2026"]` | which recruiting cycles to keep |
| `regions` | `["India"]` | strict India-only location scope |
| `role_scope` | `"mba"` | `mba` keeps 9 MBA domains; `tech` keeps SWE/ML |
| `min_monthly_stipend_inr` | `25000` | minimum portal stipend (₹25k/mo); unstated ATS Direct roles stay |
| `max_age_days` | `60` | drop roles older than this |
| `max_per_company` | `2` | cap roles per company in README (all roles kept in `hiring_companies.csv`) |
| `section_limits` | `{}` | cap roles per README section, keyed by cycle |
| `infer_undated` | `true` | bucket roles whose title states no year |
| `infer_max_age_days` | `60` | how recent an undated role must be to infer |
| `enrich` | `true` | fetch full posting text to extract skills and pay |
| `pay_lookup` | `false` | look up pay for roles that state none (costs an API call) |
| `max_enrich_per_run` | `300` | ceiling on detail fetches per run |
| `allowlist_only` | `false` | keep only companies in the priority list |
| `include_international` | `false` | keep roles outside the configured regions |
| `company_filter` | `false` | restrict the README to `companies.txt` |
| `list_sort` | `"priority"` | order by `priority` (ATS Direct + Tier-1 first) or `date` |
| `link_check` | `true` | re-request open Apply links and remove the ones that are gone |
| `link_check_budget` | `60` | Apply links re-requested per run |
| `link_check_recheck_hours` | `24` | how long a link's verdict is trusted |
| `link_check_strikes` | `2` | consecutive 404s before a role is removed (minimum 2) |
| `link_check_confirm_hours` | `1` | delay before re-checking a link that already 404'd once |
| `include_interndoor` | `false` | software-only feed, disabled in MBA mode |

## Environment

All optional — the engine runs without any of them.

| var | effect |
|---|---|
| `WORKDAY_PROXY` | routes Workday/Oracle fetches through a proxy. Datacentre IPs are blocked far more aggressively than residential ones, so this materially raises the hit rate on the largest block of the registry. |
| `GEMINI_API_KEY` | enables grounded pay lookup in `compensation.py` |
| `DISCORD_WEBHOOK_URL` | not wired up in this fork |
| `YC_WAAS_SESSION_KEY` | enables the YC Work at a Startup connector |

## Commands

```
python run.py discover   # find new companies -> data/companies.json
python run.py harvest    # probe candidate slugs -> data/companies.json
python run.py update     # fetch, filter, enrich, store, publish everything
python run.py all        # all three
```

`verify_all.py` audits the registry and reports which boards are alive, empty
or dead. It writes to `logs/` and is not part of CI.

## Data files

| file | what it is |
|---|---|
| `data/companies.json` | the registry: every company and the ATS board it resolves to |
| `data/jobs.json` | the job store, the source of truth for all output |
| `data/health.json` | per-endpoint failure counts driving the circuit breaker |
| `data/link_status.json` | last Apply-link check per open role: status, strikes, when |
| `data/history.jsonl` | one line per run, for the dashboard sparkline |
| `data/stats.json` | the latest run's metrics |
| `data/interndoor_seeds.json` | cached InternDoor company seeds |
| `data/compensation_cache.json` | pay lookups, cached |
| `companies.txt` | hand-curated seed company names |
| `tracked_companies.txt` | generated coverage report, do not edit |
| `untracked_companies.txt` | generated coverage report, do not edit |

Roles can close at any time; always confirm on the company's own page.