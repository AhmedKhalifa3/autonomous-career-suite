"""Pure helpers: text extraction, URL checks, company and title parsing, filters."""

import pytest

import scout


def test_html_extractor_drops_scripts_and_keeps_lines():
    parser = scout.HTMLTextExtractor()
    parser.feed(
        "<html><head><style>.x{}</style><script>alert(1)</script></head>"
        "<body><h1>Backend   Engineer</h1><p>Python</p><ul><li>Docker</li></ul></body></html>"
    )
    assert parser.get_text() == "Backend Engineer\nPython\nDocker"


@pytest.mark.parametrize(
    "text, expected",
    [
        ("We offer visa sponsorship for this role.", True),
        ("Relocation support is available.", True),
        ("We cannot provide visa sponsorship.", False),
        ("No relocation support.", False),
        ("", False),
        ("Great team, flexible hours.", False),
    ],
)
def test_check_relocation_sponsorship(text, expected):
    assert scout.check_relocation_sponsorship(text) is expected


def test_build_language_filter_empty():
    assert scout.build_language_filter([]) == (None, [])


def test_build_language_filter_unknown_language_uses_english_patterns():
    regex, exemptions = scout.build_language_filter(["Klingon"])
    assert regex.search("you must be fluent in klingon")
    assert not regex.search("klingon speakers welcome")
    assert "klingon is a plus" in exemptions


def test_expand_profile_keyword_variants():
    assert {"principal", "principle", "principals"} <= scout.expand_profile_keyword_variants("Principal")
    assert {"senior", "sr", "sr.", "snr"} <= scout.expand_profile_keyword_variants("senior")
    assert "teamlead" in scout.expand_profile_keyword_variants("lead")
    assert scout.expand_profile_keyword_variants("  ") == set()


@pytest.mark.parametrize(
    "url, is_dork, expected",
    [
        ("", False, False),
        ("https://boards.greenhouse.io/acme/jobs/1", True, True),
        ("https://boards.greenhouse.io/", True, False),  # bare landing page
        ("https://boards.greenhouse.io/careers", True, False),
        ("https://random-blog.com/post/hiring", True, False),  # not an ATS domain
        ("https://random-blog.com/post/hiring", False, True),  # API feeds skip the domain allowlist
        ("https://www.linkedin.com/jobs/view/1", False, False),  # blacklisted
        ("https://duckduckgo.com/y.js?ad_id=1", False, False),  # ad click
        ("https://x.com/acme/status/123", True, True),
        ("https://x.com/explore", True, False),
    ],
)
def test_is_valid_job_url(url, is_dork, expected):
    assert scout.is_valid_job_url(url, is_dork=is_dork) is expected


def test_is_valid_job_url_accepts_custom_domains():
    url = "https://careers.example.org/jobs/42"
    assert not scout.is_valid_job_url(url, is_dork=True)
    assert scout.is_valid_job_url(url, is_dork=True, custom_domains=["careers.example.org"])


@pytest.mark.parametrize(
    "title, url, expected",
    [
        ("Backend Engineer at Acme", "https://jobs.lever.co/acme/1", "Acme"),
        ("Werkstudent Python bei Siemens", "https://jobs.siemens.com/1", "Siemens"),
        ("Backend Engineer | Globex", "https://example.com/1", "Globex"),
        ("Initech - Backend Engineer", "https://example.com/1", "Initech"),
        ("Backend Engineer", "https://jobs.ashbyhq.com/umbrella/1", "Umbrella"),
        ("Software Engineer in Test @ Headout", "https://jobs.ashbyhq.com/headout/575a9f45", "Headout"),
        ("Veeva Systems - Software Engineer in Test", "https://jobs.lever.co/veeva/48dd28f0/apply", "Veeva Systems"),
        ("Associate SDET", "https://jobs.smartrecruiters.com/nbcuniversal3/744000162180744-associate-sdet", "Nbcuniversal3"),
        ("Associate SDET | NBCUniversal", "https://jobs.smartrecruiters.com/nbcuniversal3/744000162180744", "NBCUniversal"),
        ("Software Engineer in Test @ Headout - Ashby", "https://jobs.ashbyhq.com/headout/575a9f45", "Headout"),
        ("Backend Engineer", "https://jobs.lever.co/form3/123", "Form3"),
        ("Forward Deployed Engineer | Forward", "https://jobs.ashbyhq.com/forward/1", "Forward"),
        ("Backend Engineer | Acme", "https://acme.workable.com/j/ABC123/", "Acme"),
        ("Backend Engineer", "https://acme.workable.com/j/ABC123/", "Acme"),
        ("Backend Engineer", "https://apply.workable.com/acme-labs/j/ABC123/", "Acme Labs"),
        ("QA Engineer", "https://job-boards.greenhouse.io/acme-labs/jobs/123", "Acme Labs"),
        ("Backend Engineer", "https://acme.personio.de/job/1", "Acme"),
        ("Python Job", "https://www.stellenwerk.de/erlangen-nuernberg/job/1", "Stellenwerk (Erlangen Nuernberg)"),
        ('Jane Doe on X: "We are hiring a backend engineer"', "https://x.com/janedoe/status/1", "Jane Doe"),
        ("hiring backend engineers", "https://x.com/acmehq/status/1", "@acmehq"),
    ],
)
def test_extract_company_from_title(title, url, expected):
    assert scout.extract_company_from_title(title, url) == expected


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("Backend Engineer - Greenhouse", "Backend Engineer"),
        ("Backend Engineer | Jobs at Acme", "Backend Engineer"),
        ("Working Student Python – Personio", "Working Student Python"),
        ('Jane on X: "Hiring a Backend Engineer"', "Hiring a Backend Engineer"),
        ("Backend Engineer", "Backend Engineer"),
    ],
)
def test_clean_role_title(raw, expected):
    assert scout.clean_role_title(raw) == expected


@pytest.mark.parametrize(
    "role, company, expected",
    [
        ("Veeva Systems - Software Engineer in Test", "Veeva Systems", "Software Engineer in Test"),
        ("Software Engineer in Test @ Headout", "Headout", "Software Engineer in Test"),
        ("Backend Engineer | Globex", "Globex", "Backend Engineer"),
        ("Backend Engineer at Acme", "Acme", "Backend Engineer"),
        ("Backend Engineer", "Acme", "Backend Engineer"),
        ("Forward Deployed Engineer | Forward", "Forward", "Forward Deployed Engineer"),
        ("Acme", "Acme", "Acme"),  # never empties the role
    ],
)
def test_strip_company_from_role(role, company, expected):
    assert scout.strip_company_from_role(role, company) == expected


@pytest.mark.parametrize(
    "url, expected",
    [
        ("https://jobs.lever.co/drivetrain", True),
        ("https://boards.greenhouse.io/acme/jobs", True),
        ("https://jobs.lever.co/drivetrain/0b1c2d3e", False),
        ("https://jobs.ashbyhq.com/headout/575a9f45", False),
        ("https://acme.jobs.personio.de/job/1", False),  # not a slug-style host
        ("https://acme.workable.com/j/ABC123/", False),  # company subdomain, not a path slug
        ("https://apply.workable.com/acme/", True),
    ],
)
def test_is_ats_board_page(url, expected):
    assert scout.is_ats_board_page(url) is expected


def test_board_landing_page_is_not_a_valid_dork_result():
    assert not scout.is_valid_job_url("https://jobs.lever.co/drivetrain", is_dork=True)
    assert scout.is_valid_job_url("https://jobs.lever.co/drivetrain/0b1c2d3e", is_dork=True)


def test_markdown_report_escapes_pipes_and_badges_scores():
    report = scout.generate_markdown_report(
        [
            {"score": 8, "role": "Backend | Python", "company": "Acme", "location": "Berlin",
             "source": "Jobicy API", "url": "https://x.test/1"},
            {"score": 3, "role": "Engineer", "company": "Globex", "location": "Remote",
             "source": "Search Dork", "url": ""},
        ]
    )
    assert "Total fresh matching roles: **2**" in report
    assert "| 🔥 High (8) | **Backend / Python** | Acme |" in report
    assert "| ⭐ Med (3) | **Engineer** | Globex | Remote | Search Dork | N/A |" in report
