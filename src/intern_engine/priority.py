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
    # --- Healthcare / Pharma / Industrial ---
    "dr. reddy's", "dr reddys", "cipla", "sun pharma", "abbott", "pfizer",
    "novartis", "astrazeneca", "gsk", "sanofi", "johnson & johnson", "philips",
    "siemens", "honeywell", "bosch", "schneider electric", "ge", "cummins",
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
