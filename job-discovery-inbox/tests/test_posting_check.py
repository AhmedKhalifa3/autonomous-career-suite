"""Posting checks: open or closed, real location, and work-permit rules. Every HTTP call is faked."""

import json
from unittest.mock import MagicMock

import pytest

import posting_check as pc
import scout


def _res(status=200, payload=None, text="", content=None, url=""):
    res = MagicMock()
    res.status_code = status
    res.json.return_value = payload if payload is not None else {}
    res.text = text
    res.content = content if content is not None else text.encode()
    res.url = url
    return res


class FakeSession:
    """Answers GETs by URL substring; an unknown URL fails the test."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        for fragment, res in self.routes.items():
            if fragment in url:
                if isinstance(res, Exception):
                    raise res
                return res
        raise AssertionError(f"Unexpected HTTP call to {url}")


def sponsorship(text):
    return pc.offers_visa_sponsorship(text)


# --- Countries ---------------------------------------------------------------

@pytest.mark.parametrize("location, expected", [
    ("Berlin, Germany", {"germany"}),
    ("Berlin, DE", {"germany"}),
    ("Hamburg, Remote", {"germany"}),
    ("Pleasanton, CA", {"united states"}),
    ("Austin, TX", {"united states"}),
    ("Remote (US or Canada)", {"united states", "canada"}),
    ("Bengaluru", {"india"}),
    ("Leuven, Belgium", {"belgium"}),
    ("Málaga, Spain", {"spain"}),
    ("30 Rockefeller Plaza, New York, NY", {"united states"}),
    ("Remote U.S.", {"united states"}),
    ("London UK", {"united kingdom"}),
    ("Bordeaux, FR", {"france"}),
    ("Remote / Specified in JD", set()),
    ("Remote", set()),
])
def test_countries_in(location, expected):
    assert pc.countries_in(location) == expected


def test_canonical_country_accepts_codes_and_names():
    assert pc.canonical_country("DE") == "germany"
    assert pc.canonical_country("Deutschland") == "germany"
    assert pc.canonical_country("usa") == "united states"
    assert pc.canonical_country("Narnia") is None


# --- ATS checks --------------------------------------------------------------

def test_ashby_job_on_board_is_open_with_location():
    s = FakeSession({"api.ashbyhq.com/posting-api/job-board/headout": _res(payload={"jobs": [{
        "id": "575a9f45-486b-4368-a69c-aab596733817", "title": "Software Engineer in Test",
        "location": "Bengaluru", "workplaceType": "Hybrid", "isListed": True,
        "descriptionPlain": "1–3 years of automation testing.",
    }]})})
    info = pc.check_posting("https://jobs.ashbyhq.com/headout/575a9f45-486b-4368-a69c-aab596733817", s)
    assert info.status == pc.OPEN
    assert info.countries == {"india"}
    assert info.location == "Bengaluru (Hybrid)"
    assert "automation" in info.text


def test_ashby_board_is_fetched_once_per_company():
    board = _res(payload={"jobs": [{"id": "a1", "location": "Berlin", "isListed": True},
                                   {"id": "b2", "location": "Munich", "isListed": True}]})
    s = FakeSession({"api.ashbyhq.com/posting-api/job-board/acme": board})
    assert pc.check_posting("https://jobs.ashbyhq.com/acme/a1", s).countries == {"germany"}
    assert pc.check_posting("https://jobs.ashbyhq.com/acme/b2", s).countries == {"germany"}
    assert len(s.calls) == 1


def test_ashby_job_missing_from_board_is_closed():
    s = FakeSession({"api.ashbyhq.com": _res(payload={"jobs": [{"id": "other"}]})})
    info = pc.check_posting("https://jobs.ashbyhq.com/gismart/e7fb7b6a-14e5-451e-b564-39d051cc5101", s)
    assert info.status == pc.CLOSED


def test_lever_404_is_closed():
    s = FakeSession({"api.lever.co/v0/postings/jobgether/a7700e43": _res(404)})
    info = pc.check_posting("https://jobs.lever.co/jobgether/a7700e43-3786-4f52-b209-84f599ef5f62/apply", s)
    assert info.status == pc.CLOSED


def test_lever_reads_country_and_workplace():
    s = FakeSession({"api.lever.co/v0/postings/veeva/48dd": _res(payload={
        "text": "Software Engineer in Test", "country": "US", "workplaceType": "remote",
        "categories": {"location": "California, Pleasanton", "allLocations": ["California, Pleasanton"]},
        "descriptionPlain": "Write automated tests.", "lists": [], "additionalPlain": "",
    })})
    info = pc.check_posting("https://jobs.lever.co/veeva/48dd28f0-4bb2-4c20-bab5-d5e1ba61ef22/apply", s)
    assert info.status == pc.OPEN
    assert info.countries == {"united states"}
    assert info.remote is True


def test_eu_lever_uses_eu_api():
    s = FakeSession({"api.eu.lever.co/v0/postings/acme/abc": _res(404)})
    assert pc.check_posting("https://jobs.eu.lever.co/acme/abc", s).status == pc.CLOSED


def test_greenhouse_open_and_closed():
    open_s = FakeSession({"boards-api.greenhouse.io/v1/boards/acme/jobs/123": _res(payload={
        "title": "QA Engineer", "location": {"name": "Berlin, Germany"},
        "content": "&lt;p&gt;Playwright and Python&lt;/p&gt;", "company_name": "Acme GmbH",
    })})
    info = pc.check_posting("https://job-boards.greenhouse.io/acme/jobs/123", open_s)
    assert info.status == pc.OPEN and info.countries == {"germany"}
    assert info.company == "Acme GmbH"
    assert info.text == "Playwright and Python"

    closed_s = FakeSession({"boards-api.greenhouse.io": _res(404)})
    assert pc.check_posting("https://boards.greenhouse.io/boku/jobs/5400488004", closed_s).status == pc.CLOSED


def test_smartrecruiters_reads_location_and_company():
    s = FakeSession({"api.smartrecruiters.com/v1/companies/nbcuniversal3/postings/744000162180744": _res(payload={
        "name": "Associate SDET", "company": {"name": "NBCUniversal"},
        "location": {"city": "New York", "region": "NY", "country": "us", "remote": True},
        "jobAd": {"sections": {"jobDescription": {"text": "<p>Build tests</p>"}}},
    })})
    info = pc.check_posting(
        "https://jobs.smartrecruiters.com/nbcuniversal3/744000162180744-associate-sdet-software", s)
    assert info.status == pc.OPEN
    assert info.company == "NBCUniversal"
    assert info.countries == {"united states"}
    assert info.remote is True


def test_smartrecruiters_404_is_closed():
    s = FakeSession({"api.smartrecruiters.com": _res(404)})
    assert pc.check_posting("https://jobs.smartrecruiters.com/Talan/744000083880818-junior-qa-engineer",
                            s).status == pc.CLOSED


PERSONIO_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs><position><id>2836556</id><office>Leuven</office><name>Test Automation Engineer</name>
<jobDescriptions><jobDescription><name>Role</name><value>&lt;p&gt;Valid work authorization in Belgium.&lt;/p&gt;</value>
</jobDescription></jobDescriptions></position></workzag-jobs>"""


def test_personio_reads_feed():
    s = FakeSession({
        "relu.jobs.personio.de/job/2836556": _res(200, text="<html>job</html>"),
        "relu.jobs.personio.de/xml": _res(200, content=PERSONIO_FEED),
    })
    info = pc.check_posting("https://relu.jobs.personio.de/job/2836556?language=en", s)
    assert info.status == pc.OPEN
    assert info.countries == {"belgium"}
    assert info.title == "Test Automation Engineer"
    assert "work authorization in Belgium" in info.text


def test_personio_404_or_missing_from_feed_is_closed():
    gone = FakeSession({"jobs.personio.de/job/": _res(404)})
    assert pc.check_posting("https://visual-components.jobs.personio.de/job/2784264", gone).status == pc.CLOSED

    missing = FakeSession({
        "jobs.personio.de/job/": _res(200, text="<html></html>"),
        "jobs.personio.de/xml": _res(200, content=b"<workzag-jobs></workzag-jobs>"),
    })
    assert pc.check_posting("https://acme.jobs.personio.de/job/1111", missing).status == pc.CLOSED


# --- Generic pages -----------------------------------------------------------

def test_page_with_closed_marker_is_closed():
    s = FakeSession({"example.com": _res(200, text="<h1>Sorry, this job has expired</h1>",
                                         url="https://example.com/jobs/12345")})
    info = pc.check_posting("https://example.com/jobs/12345", s)
    assert info.status == pc.CLOSED and "expired" in info.reason


def test_page_redirecting_to_careers_index_is_closed():
    s = FakeSession({"boku.com": _res(200, text="<h1>Careers</h1>", url="https://www.boku.com/careers/")})
    info = pc.check_page(s, "https://www.boku.com/careers/jobs/5400488004")
    assert info.status == pc.CLOSED


def test_page_404_is_closed():
    s = FakeSession({"example.com": _res(404)})
    assert pc.check_posting("https://example.com/jobs/1", s).status == pc.CLOSED


def test_page_json_ld_gives_location_and_expiry():
    posting = {"@context": "https://schema.org", "@type": "JobPosting", "title": "QA Engineer",
               "hiringOrganization": {"name": "Acme"}, "validThrough": "2099-01-01",
               "jobLocation": {"address": {"addressLocality": "Paris", "addressCountry": "FR"}},
               "description": "<p>Python tests</p>"}
    markup = f'<script type="application/ld+json">{json.dumps(posting)}</script><p>Apply</p>'
    s = FakeSession({"example.com": _res(200, text=markup, url="https://example.com/job/99999")})
    info = pc.check_posting("https://example.com/job/99999", s)
    assert info.status == pc.OPEN
    assert info.company == "Acme"
    assert info.countries == {"france"}
    assert info.location == "Paris, FR"

    posting["validThrough"] = "2001-01-01"
    markup = f'<script type="application/ld+json">{json.dumps(posting)}</script>'
    s = FakeSession({"example.com": _res(200, text=markup, url="https://example.com/job/99999")})
    assert pc.check_posting("https://example.com/job/99999", s).status == pc.CLOSED


def test_network_error_is_unknown_not_closed():
    s = FakeSession({"example.com": ConnectionError("down")})
    info = pc.check_posting("https://example.com/jobs/1", s)
    assert info.status == pc.UNKNOWN


def test_social_posts_are_not_fetched():
    s = FakeSession({})
    assert pc.check_posting("https://x.com/someone/status/1", s).status == pc.UNKNOWN
    assert s.calls == []


# --- Work permit -------------------------------------------------------------

def test_no_work_countries_means_no_permit_check():
    info = pc.PostingInfo(status=pc.OPEN, countries={"united states"})
    assert pc.work_permit_problem(info, [], sponsorship) is None


def test_job_in_allowed_country_is_kept():
    info = pc.PostingInfo(status=pc.OPEN, countries={"germany"})
    assert pc.work_permit_problem(info, ["Germany"], sponsorship) is None


def test_job_abroad_without_sponsorship_is_dropped():
    info = pc.PostingInfo(status=pc.OPEN, countries={"india"}, text="Hybrid in Bengaluru.")
    assert "India" in pc.work_permit_problem(info, ["Germany"], sponsorship)


def test_job_abroad_with_visa_sponsorship_is_kept():
    info = pc.PostingInfo(status=pc.OPEN, countries={"netherlands"},
                          text="We offer visa sponsorship and relocation support.")
    assert pc.work_permit_problem(info, ["Germany"], sponsorship) is None


def test_relocation_help_alone_is_not_sponsorship():
    info = pc.PostingInfo(status=pc.OPEN, countries={"france"},
                          text="Benefits include parental leave, relocation support and meal allowances.")
    assert pc.work_permit_problem(info, ["Germany"]) is not None


def test_visa_sponsorship_where_applicable_is_kept():
    info = pc.PostingInfo(status=pc.OPEN, countries={"france"},
                          text="Relocation assistance is provided, including visa sponsorship where applicable.")
    assert pc.work_permit_problem(info, ["Germany"]) is None


@pytest.mark.parametrize("text, expected", [
    ("We sponsor work visas for this role.", True),
    ("Support with your visa application.", True),
    ("Blue Card support available.", True),
    ("We are unable to offer visa sponsorship.", False),
    ("We do not provide visa support.", False),
    ("Relocation package included.", False),
])
def test_offers_visa_sponsorship(text, expected):
    assert pc.offers_visa_sponsorship(text) is expected


def test_explicit_no_sponsorship_wins():
    info = pc.PostingInfo(status=pc.OPEN, countries={"netherlands"},
                          text="Relocation support available. We cannot offer visa sponsorship.")
    assert pc.work_permit_problem(info, ["Germany"], sponsorship) is not None


def test_required_work_authorization_elsewhere_is_dropped():
    info = pc.PostingInfo(status=pc.OPEN, text="Requirements: valid work authorization in Belgium.")
    assert "Belgium" in pc.work_permit_problem(info, ["Germany"], sponsorship)


def test_multi_country_job_including_germany_is_kept():
    info = pc.PostingInfo(status=pc.OPEN, countries={"france", "germany", "united kingdom"})
    assert pc.work_permit_problem(info, ["Germany"], sponsorship) is None


def test_unknown_location_is_kept():
    info = pc.PostingInfo(status=pc.UNKNOWN)
    assert pc.work_permit_problem(info, ["Germany"], sponsorship) is None


def test_feed_location_is_used_when_check_finds_none():
    info = pc.PostingInfo(status=pc.UNKNOWN)
    assert "Argentina" in pc.work_permit_problem(info, ["Germany"], sponsorship, fallback_location="Argentina")


# --- Scout integration -------------------------------------------------------

def _hit(url, company="Ashbyhq", role="Junior QA Engineer"):
    return {"company": company, "role": role, "url": url, "snippet": "Python Pytest test automation",
            "location": "Germany", "source": "Search Dork"}


def test_run_scout_drops_closed_and_out_of_country_postings(monkeypatch, profile, capsys):
    profile = dict(profile, work_countries=["Germany"],
                   target_roles=["QA Engineer"], skills=["Python", "Pytest", "Test Automation"])
    hits = [
        _hit("https://jobs.ashbyhq.com/acme/1111-open", company="Ashbyhq"),
        _hit("https://jobs.lever.co/gone/2222"),
        _hit("https://jobs.lever.co/usco/3333"),
    ]
    infos = {
        "1111-open": pc.PostingInfo(status=pc.OPEN, company="Acme", location="Berlin, Germany (Hybrid)",
                                    countries={"germany"}, text="Python Pytest test automation in Berlin"),
        "2222": pc.PostingInfo(status=pc.CLOSED, reason="Lever says the posting no longer exists"),
        "3333": pc.PostingInfo(status=pc.OPEN, location="New York, NY", countries={"united states"},
                               text="Python Pytest test automation"),
    }
    monkeypatch.setattr(scout, "search_duckduckgo", lambda *a, **k: [dict(h) for h in hits])
    monkeypatch.setattr(scout, "fetch_job_page_text", lambda url: "Python Pytest test automation")
    monkeypatch.setattr(scout, "check_posting",
                        lambda url: next(v for k, v in infos.items() if k in url))
    monkeypatch.setattr(scout.time, "sleep", lambda s: None)

    jobs = scout.run_scout(["all_roles"], profile_data=profile, include_apis=False,
                           queries_dict={"all_roles": ['site:jobs.ashbyhq.com "QA Engineer"']})

    assert [j["url"] for j in jobs] == ["https://jobs.ashbyhq.com/acme/1111-open"]
    assert jobs[0]["company"] == "Acme"
    assert jobs[0]["location"] == "Berlin, Germany (Hybrid)"
    assert jobs[0]["posting_check"] == "open"
    out = capsys.readouterr().out
    assert "Dropped 2 matches" in out
    # Dropped postings are remembered, so the next run doesn't check them again.
    seen = json.loads(open("seen_jobs.json").read())
    assert "https://jobs.lever.co/gone/2222" in seen
