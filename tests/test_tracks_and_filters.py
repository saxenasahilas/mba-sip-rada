"""Unit tests for MBA SIP + FP track classification, CTC parsing, dedup, and Find HR URLs."""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from intern_engine import config, filters, models, pipeline, quality, readme, skills
from intern_engine.connectors import lever


def test_classify_track_sip_and_fp() -> None:
    assert filters.classify_track("Management Trainee") == "FP"
    assert filters.classify_track("Management Trainee - Sales", description="Full time campus hire") == "FP"
    assert filters.classify_track("Leadership Program - MBA") == "FP"
    assert filters.classify_track("Management Trainee (Summer Intern)") == "SIP"
    assert filters.classify_track("Management Trainee", description="2-month summer internship program") == "SIP"
    assert filters.classify_track("Associate Product Manager", experience="0-2 Yrs") == "FP"
    assert filters.classify_track("Summer Intern") == "SIP"
    assert filters.classify_track("Product Manager Intern") == "SIP"
    assert filters.classify_track("Assistant Brand Manager Intern") == "SIP"
    assert filters.classify_track("Category Manager Intern") == "SIP"


def test_reject_senior_noise_ca_swe() -> None:
    assert filters.classify_track("Senior Manager - Strategy", description="MBA") is None
    assert filters.classify_track("Director - Marketing", description="MBA") is None
    assert filters.classify_track("VP - Finance") is None
    assert filters.classify_track("Lead Business Analyst", description="0-2 years") is None
    assert filters.classify_track("Associate Product Manager", description="Requires 5+ years of experience.") is None
    assert filters.classify_track("Business Analyst", experience="4-6 Yrs", description="MBA") is None
    assert filters.classify_track("CA Industrial Trainee - Finance") is None
    assert filters.classify_track("Articleship - Audit") is None
    assert filters.classify_track("Software Engineer Intern") is None
    assert filters.classify_track("Field Sales Executive", description="door-to-door") is None
    assert filters.classify_track("Campus Ambassador Intern") is None
    assert filters.classify_track("Financial Analyst II") is None
    assert filters.classify_track("IT Business Analyst II") is None
    assert filters.classify_track("Financial Analyst II", description="MBA graduate with 0-2 years experience") == "FP"
    assert filters.classify_track("Financial Analyst II", experience="0-2 Yrs") == "FP"


def test_ctc_parser_and_floor() -> None:
    assert skills.parse_ctc_lpa("12 LPA")[:2] == (12.0, 12.0)
    assert skills.parse_ctc_lpa("CTC 12-15 LPA") == (12.0, 15.0, "₹12–15 LPA")
    assert skills.parse_ctc_lpa("₹12,00,000 - ₹15,00,000 p.a.") == (12.0, 15.0, "₹12–15 LPA")
    assert skills.parse_ctc_lpa("14L fixed") == (14.0, 14.0, "₹14 LPA")
    assert skills.parse_ctc_lpa("10-12 Lacs p.a.") == (10.0, 12.0, "₹10–12 LPA")
    assert filters.ctc_meets_floor("6 LPA", min_lpa=10.0) is False
    assert filters.ctc_meets_floor("10-14 LPA", min_lpa=10.0) is True
    assert filters.ctc_meets_floor(None, min_lpa=10.0) is True


def test_pipeline_keep_matching_and_dedup() -> None:
    cfg = config.load_config()
    blocklist = quality.load_blocklist()
    mock_results = [
        (
            {"name": "Amazon", "slug": "amazon", "ats": "amazon"},
            [
                models.Job(id="amz:fp1", source="amazon", company="Amazon", company_slug="amazon", title="Associate Product Manager (0-2 yrs)", location="Bengaluru, India", url="https://amazon.jobs/1"),
                models.Job(id="amz:sip1", source="amazon", company="Amazon", company_slug="amazon", title="Product Manager Intern", location="Bengaluru, India", url="https://amazon.jobs/2"),
                models.Job(id="amz:us1", source="amazon", company="Amazon", company_slug="amazon", title="Management Trainee", location="Seattle, WA, USA", url="https://amazon.jobs/3"),
                models.Job(id="amz:rem1", source="amazon", company="Amazon", company_slug="amazon", title="Management Trainee", location="Remote", url="https://amazon.jobs/4"),
            ],
            None,
        ),
        (
            {"name": "LinkedIn Portal", "slug": "mba", "ats": "linkedin"},
            [
                models.Job(id="li:fp1", source="linkedin", company="Acme Corp", company_slug="mba", title="Management Trainee", location="Mumbai, India", url="https://linkedin.com/jobs/1", salary="6 LPA"),
                models.Job(id="li:fp2", source="linkedin", company="Acme Corp", company_slug="mba", title="Associate Consultant MBA", location="Mumbai, India", url="https://linkedin.com/jobs/2", salary="12-15 LPA"),
                models.Job(id="li:fp3", source="linkedin", company="Amazon India", company_slug="mba", title="Associate Product Manager (0-2 yrs)", location="Bengaluru, India", url="https://linkedin.com/jobs/3", salary="28 LPA"),
                models.Job(id="li:agency", source="linkedin", company="MediNex Workforce Solutions", company_slug="mba", title="HR Management Trainee", location="Delhi, India", url="https://linkedin.com/jobs/4", salary="12 LPA"),
            ],
            None,
        ),
    ]
    kept, _, _, _, _, _ = pipeline._keep_matching(mock_results, cfg, blocklist, {})
    kept = pipeline._dedup(kept)
    kept_ids = {j.id for j in kept}
    assert kept_ids == {"amz:fp1", "amz:sip1", "li:fp2"}
    assert {j.track for j in kept if j.company == "Amazon"} == {"SIP", "FP"}


def test_find_hr_url() -> None:
    hr_url = readme.linkedin_hr_search_url("Procter & Gamble (P&G)")
    assert hr_url.startswith("https://www.google.com/search?q=site%3Alinkedin.com%2Fin+")
    assert "Procter+%26+Gamble" in hr_url
    assert "%28P%26G%29" not in hr_url

    hr_clean = readme.linkedin_hr_search_url("Acme Solutions India Pvt. Ltd.")
    assert "%22Acme+Solutions%22" in hr_clean
    assert "Pvt" not in hr_clean
    assert filters.is_india("Indianapolis, IN") is False
    assert filters.is_india("Remote - India") is True
    assert filters.is_india("Bengaluru, Karnataka") is True


def test_pay_guard_and_sanitize_store() -> None:
    assert skills.is_anomalous_monthly_inr("5,000–5,000 INR / per month salary") is True
    assert skills.is_anomalous_monthly_inr("₹25,000/month") is False
    assert skills.is_anomalous_monthly_inr("₹12–15 LPA") is False
    assert lever._salary({"salaryRange": {"min": 5000, "max": 5000, "currency": "INR", "interval": "per-month-salary"}}) is None
    assert lever._salary({"salaryRange": {"min": 30000, "max": 40000, "currency": "INR", "interval": "per-month"}}) == "30,000–40,000 INR / per month"

    cfg = config.load_config()
    blocklist = quality.load_blocklist()
    sample = {
        "j1": {"company": "Paytm", "title": "Talent Acquisition Intern", "location": "Gurugram, Haryana", "source": "lever", "track": "SIP", "salary": "5,000–5,000 INR / per month salary", "is_open": True},
        "j2": {"company": "Acme", "title": "Management Trainee", "location": "Mumbai, India", "source": "workday", "track": "SIP", "is_open": True},
        "j3": {"company": "Amazon", "title": "Financial Analyst II", "location": "Bengaluru, India", "source": "amazon", "track": "FP", "is_open": True},
        "j4": {"company": "Amazon", "title": "Product Manager Intern", "location": "Seattle, WA", "source": "amazon", "track": "SIP", "is_open": True},
    }
    res = pipeline.sanitize_store(sample, cfg, blocklist)
    assert res["pay_sanitized"] == 1
    assert res["re_bucketed"] == 1
    assert res["closed"] == 2
    assert sample["j1"]["salary"] is None and sample["j1"]["is_open"] is True
    assert sample["j1"]["function"] == "General Mgmt"
    assert sample["j2"]["track"] == "FP"
    assert sample["j2"]["function"] == "General Mgmt"
    assert sample["j3"]["is_open"] is False
    assert sample["j4"]["is_open"] is False


def test_classify_function_and_dashboard_pay() -> None:
    from intern_engine import dashboard

    assert skills.classify_function("Associate Product Manager", "") == "Product"
    assert skills.classify_function("Management Consultant - Strategy", "") == "Consulting"
    assert skills.classify_function("Investment Banking Analyst", "") == "Finance"
    assert skills.classify_function("Assistant Brand Manager", "") == "Marketing"
    assert skills.classify_function("Product Marketing Intern", "") == "Marketing"
    assert skills.classify_function("Supply Chain Operations Trainee", "") == "Operations"
    assert skills.classify_function("Business Analyst", "") == "Analytics"
    assert skills.classify_function("Management Trainee", "") == "General Mgmt"
    assert skills.classify_function("HRBP Intern", "") == "General Mgmt"
    assert skills.classify_function("Management Trainee", "Work closely on financial modeling and treasury") == "Finance"

    main, sub, is_est = dashboard._split_pay_meta("~₹1.0L–1.5L/mo (CTC 28–40 LPA)")
    assert main == "₹1.0L–1.5L/mo" and sub == "CTC 28–40 LPA" and is_est is True

    main2, sub2, is_est2 = dashboard._split_pay_meta("₹80k/mo", is_est_hint=False)
    assert main2 == "₹80k/mo" and sub2 == "" and is_est2 is False


if __name__ == "__main__":
    test_classify_track_sip_and_fp()
    test_reject_senior_noise_ca_swe()
    test_ctc_parser_and_floor()
    test_pipeline_keep_matching_and_dedup()
    test_find_hr_url()
    test_pay_guard_and_sanitize_store()
    test_classify_function_and_dashboard_pay()
    print("All unit tests passed!")
