"""ProfileScorer: how a posting is matched against the candidate profile."""

import pytest

import scout


def test_matching_backend_role_in_germany_scores_well(scorer):
    score = scorer.score(
        title="Junior Backend Engineer",
        snippet="We build APIs in Python and Docker. Office in Berlin.",
        location="Berlin, Germany",
        url="https://boards.greenhouse.io/acme/jobs/123",
        is_dork=True,
    )
    # +3 role in title, +2 skills in text, +2 contract type, +2 allowed location
    assert score >= 7


def test_score_is_clamped_to_ten(scorer):
    score = scorer.score(
        title="Junior Backend Engineer Python Docker PostgreSQL at Celonis",
        snippet="Python Docker PostgreSQL. Remote within Germany, office in Nürnberg.",
        location="Nürnberg",
        url="https://jobs.lever.co/celonis/abc",
    )
    assert score == 10


def test_unrelated_title_is_not_relevant(scorer):
    assert scorer.score("Office Assistant", "Answer phones and file paperwork.", "Berlin") == 0


@pytest.mark.parametrize("title", ["Senior Backend Engineer", "Lead Software Engineer", "Engineering Manager Backend"])
def test_negative_title_keywords_disqualify(scorer, title):
    assert scorer.score(title, "Python and Docker.", "Berlin") == -10


def test_entry_level_title_overrides_senior_blocker(scorer):
    # "Senior" next to "Working Student" is a common German ATS artefact, not a seniority signal.
    score = scorer.score("Working Student Backend Engineer (Senior Team)", "Python", "Berlin")
    assert score > 0


def test_year_requirement_in_body_disqualifies(scorer):
    assert scorer.score("Backend Engineer", "You bring 8+ years of Python experience.", "Berlin") == -10


def test_crowdwork_titles_are_blocked(scorer):
    assert scorer.score("AI Trainer for Python Code", "Python", "Remote") == -10


def test_future_cohort_titles_are_blocked(scorer):
    assert scorer.score("Backend Engineer Graduate Program 2027", "Python", "Berlin") == -10


def test_required_german_disqualifies(scorer):
    snippet = "Backend Engineer with Python. Fließende Deutschkenntnisse in Wort und Schrift erforderlich."
    assert scorer.score("Backend Engineer", snippet, "Berlin") == -10


def test_german_as_a_plus_is_allowed(scorer):
    snippet = "Backend Engineer with Python. Fluent German is a plus, English is our working language."
    assert scorer.score("Backend Engineer", snippet, "Berlin") > 0


def test_out_of_scope_location_without_relocation_disqualifies(scorer):
    assert scorer.score("Backend Engineer", "Python and Docker.", "London, United Kingdom") == -10


def test_out_of_scope_location_with_visa_sponsorship_is_kept(scorer):
    score = scorer.score(
        "Backend Engineer",
        "Python and Docker. We offer visa sponsorship and relocation support.",
        "London, United Kingdom",
    )
    assert score > 0


def test_remote_restricted_to_another_country_disqualifies(scorer):
    assert scorer.score("Backend Engineer", "Python", "Remote (US only)") == -10


def test_remote_is_allowed_when_profile_allows_remote(scorer):
    assert scorer.score("Backend Engineer", "Python", "Remote") > 0


def test_home_city_gets_extra_point(scorer):
    berlin = scorer.score("Backend Engineer", "Python", "Berlin")
    nuremberg = scorer.score("Backend Engineer", "Python", "Nürnberg")
    assert nuremberg == berlin + 1


def test_target_company_gets_boost(scorer):
    plain = scorer.score("Backend Engineer", "Python", "Berlin", url="https://example.com/jobs/1")
    target = scorer.score("Backend Engineer", "Python", "Berlin", url="https://jobs.siemens.com/jobs/1")
    assert target == min(10, plain + 3)


def test_skill_bonus_is_capped(scorer):
    # Three skills in the title would be +6, but the bonus stops at +4.
    stuffed = scorer.score("Python Docker PostgreSQL Backend Engineer", "", "Berlin")
    assert stuffed == 3 + 4 + 2


def test_full_text_replaces_snippet_when_given(scorer):
    # The snippet is clean, but the full page says German is mandatory.
    score = scorer.score(
        "Backend Engineer",
        "Python role in Berlin.",
        "Berlin",
        full_text="Python role in Berlin. Deutsch C1 erforderlich.",
    )
    assert score == -10


def test_blacklisted_url_is_rejected(scorer):
    assert scorer.score("Backend Engineer", "Python", "Berlin", url="https://www.indeed.com/viewjob?jk=1") == -10


def test_target_country_switches_location_rules(profile):
    uk = scout.ProfileScorer(profile, target_country="United Kingdom")
    assert uk.score("Backend Engineer", "Python", "London") > 0
    assert uk.score("Backend Engineer", "Python", "Berlin, Germany") == -10


@pytest.mark.parametrize("country", [None, "", "all", "Any", "All (profile default)"])
def test_blank_or_all_country_means_no_filter(profile, country):
    assert scout.ProfileScorer(profile, target_country=country).target_country is None


def test_score_job_uses_given_scorer(scorer):
    assert scout.score_job("Backend Engineer", "Python", "Berlin", scorer=scorer) == scorer.score(
        "Backend Engineer", "Python", "Berlin"
    )


def test_short_country_alias_does_not_match_inside_a_word(profile):
    swiss = scout.ProfileScorer(profile, target_country="Switzerland")
    assert swiss.score("Backend Engineer", "Python", "Chicago, United States") == -10
    assert swiss.score("Backend Engineer", "Python", "Zürich, CH") > 0
