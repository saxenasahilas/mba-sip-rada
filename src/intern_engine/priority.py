"""Company prestige ranking for Indian MBA campus & summer internship hiring.

Lower rank = higher priority for PlaceCom outreach and priority-sorted views.
"""

from __future__ import annotations

import re

# Ordered roughly by IIM / Indian B-school summer placement recruiter tiers.
TOP_COMPANIES = [
    # --- Tier-1 Strategy & Management Consulting ---
    "mckinsey", "bcg", "boston consulting group", "bain", "kearney",
    "oliver wyman", "alvarez & marsal", "alvarez and marsal", "arthur d. little",
    "strategy&", "simon-kucher", "l.e.k.", "accenture strategy", "zs associates",
    # --- Investment Banking / Markets / PE / VC ---
    "goldman sachs", "goldman", "morgan stanley", "jpmorgan", "j.p. morgan",
    "jp morgan", "citi", "citibank", "bank of america", "bofa", "barclays",
    "hsbc", "deutsche bank", "nomura", "ubs", "avendus", "o3 capital",
    "de shaw", "arcesium", "blackrock", "blackstone", "bain capital",
    # --- Marquee FMCG & Consumer ---
    "hindustan unilever", "hul", "unilever", "procter & gamble", "p&g",
    "itc", "nestle", "mondelez", "marico", "dabur", "godrej", "colgate-palmolive",
    "britannia", "reckitt", "pepsico", "coca-cola", "l'oreal", "loreal",
    "asian paints", "pidilite", "titan", "tata consumer", "kraft heinz",
    # --- Conglomerates & Leadership Programs ---
    "tata administrative services", "tas", "aditya birla group", "reliance",
    "mahindra", "rpg", "larsen & toubro", "l&t", "vedanta", "adani", "piramal",
    "jindal", "bajaj auto", "hero motocorp", "tvs motor",
    # --- Big 4 & Consulting Advisory ---
    "deloitte", "pwc", "ey", "ernst & young", "ernst young", "kpmg", "grant thornton",
    "bdo", "genpact", "wns", "evalueserve", "gartner", "forrester",
    "cushman & wakefield", "cushman wakefield", "jll", "cbre", "colliers",
    # --- Global Tech PM / Strategy / Finance ---
    "google", "microsoft", "amazon", "adobe", "uber", "atlassian", "salesforce",
    "apple", "meta", "visa", "mastercard", "paypal", "american express", "amex",
    "walmart", "intuit", "oracle", "sap", "ibm", "cisco", "servicenow",
    # --- Indian Digital / E-Com / FinTech ---
    "flipkart", "swiggy", "zomato", "meesho", "nykaa", "zepto", "blinkit",
    "phonepe", "paytm", "razorpay", "cred", "groww", "zerodha", "myntra",
    "makemytrip", "ola", "ather", "delhivery", "udaan", "airtel", "jio",
    # --- BFSI & NBFCs ---
    "icici bank", "hdfc bank", "kotak mahindra", "axis bank", "yes bank",
    "indusind bank", "dbs bank", "standard chartered", "bnp paribas",
    "societe generale", "bajaj finserv", "sbi capital", "crisil", "icra",
    # --- Healthcare / Pharma / Industrial / Enterprise ---
    "dr. reddy's", "dr reddys", "cipla", "sun pharma", "abbott", "pfizer",
    "novartis", "astrazeneca", "gsk", "sanofi", "johnson & johnson", "philips",
    "siemens", "honeywell", "bosch", "schneider electric", "ge", "cummins",
    "oaktree", "oaktree capital", "revvity", "motorola", "motorola solutions",
    "pearson", "eurofins", "stryker", "guidewire", "rubrik", "globalization partners",
    "g-p", "atlys", "fampay", "zaggle", "shiprocket", "gokwik", "oxford economics",
    "labcorp", "smiths detection", "qad",
    # --- IT Consulting / Enterprise ---
    "accenture", "tcs", "tata consultancy", "infosys", "wipro", "cognizant",
    "capgemini", "hcltech", "tech mahindra", "ltimindtree",
]

_RANK = {name: i for i, name in enumerate(TOP_COMPANIES)}
_RANK_RES = [(re.compile(rf"\b{re.escape(name)}\b"), i) for name, i in _RANK.items()]
UNRANKED = 10_000


def rank(company: str) -> int:
    """Lower = higher priority. Unknown companies sort last."""
    c = (company or "").strip().lower()
    if c in _RANK:
        return _RANK[c]
    for pattern, i in _RANK_RES:
        if pattern.search(c):
            return i
    return UNRANKED


def signal_tier(company: str, source: str | None) -> int:
    """1 = Tier-1 recognized brand on ATS Direct; 2 = ATS Direct or recognized brand; 3 = generic Portal."""
    from . import config  # local import to avoid cycle

    is_direct = not config.is_portal_source(source)
    recognized = rank(company) < UNRANKED
    if is_direct and recognized:
        return 1
    if is_direct or recognized:
        return 2
    return 3


def sort_tuple(record: dict) -> tuple[int, int, int]:
    """Ranking key: (signal_tier, 0 if ATS Direct else 1, company_rank)."""
    from . import config  # local import to avoid cycle

    comp = record.get("company", "")
    src = record.get("source", "")
    tier = int(record.get("signal_tier") or signal_tier(comp, src))
    direct_flag = 0 if not config.is_portal_source(src) else 1
    return (tier, direct_flag, rank(comp))
