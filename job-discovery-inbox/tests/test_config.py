"""config.py: search dork generation and domain allow/block lists."""

import config


def test_dorks_cover_each_platform_and_role(profile):
    dorks = config.generate_search_dorks(profile)["all_roles"]
    assert 'site:boards.greenhouse.io "Backend Engineer"' in dorks
    assert 'site:jobs.lever.co "Junior" "Backend Engineer"' in dorks
    assert 'site:notion.site "we are hiring" "Backend Engineer"' in dorks


def test_dorks_include_target_companies(profile):
    dorks = config.generate_search_dorks(profile)["all_roles"]
    assert 'site:jobs.siemens.com "Backend Engineer"' in dorks
    assert '"Celonis" careers "Backend Engineer"' in dorks


def test_dorks_for_target_country_name_the_country(profile):
    dorks = config.generate_search_dorks(profile, country="Netherlands")["all_roles"]
    assert 'site:boards.greenhouse.io "Backend Engineer" "Netherlands"' in dorks
    assert 'site:jobs.ashbyhq.com "Backend Engineer" "Amsterdam"' in dorks
    # German city searches are only added when the target is Germany.
    assert not any("Berlin" in d for d in dorks)


def test_custom_queries_are_appended(profile):
    profile["custom_queries"] = ['site:join.com "Python"']
    assert config.generate_search_dorks(profile)["all_roles"][-1] == 'site:join.com "Python"'


def test_profile_domains_are_allowed_and_unblocked(profile):
    profile["allowed_domains"] = ["https://www.linkedin.com/jobs"]
    profile["custom_queries"] = ['site:join.com "Python"']
    allowed = config.resolve_allowed_domains(profile)
    blocked = config.resolve_blocked_domains(profile)
    assert {"jobs.siemens.com", "join.com", "linkedin.com", "greenhouse.io"} <= set(allowed)
    assert "linkedin.com" not in blocked
    assert "indeed.com" in blocked


def test_load_profile_merges_with_defaults(tmp_path):
    path = tmp_path / "profile.yaml"
    path.write_text('target_roles: ["Data Engineer"]\n', encoding="utf-8")
    loaded = config.load_profile(str(path))
    assert loaded["target_roles"] == ["Data Engineer"]
    assert loaded["skills"] == config.DEFAULT_PROFILE["skills"]


def test_load_profile_falls_back_on_missing_file(tmp_path):
    assert config.load_profile(str(tmp_path / "nope.yaml")) == config.DEFAULT_PROFILE


def test_a_short_scan_covers_every_role_and_several_sites():
    sites = ["boards.greenhouse.io", "jobs.lever.co", "jobs.ashbyhq.com"]
    roles = ["QA Engineer", "SDET", "Test Engineer", "Backend Engineer"]
    queries = [f'site:{site} "{role}"' for role in roles for site in sites] + ['site:notion.site "we are hiring"']
    ordered = config.spread_queries(queries)
    assert sorted(ordered) == sorted(queries)
    assert {q.split(" ", 1)[1] for q in ordered[:4]} == {f'"{role}"' for role in roles}
    assert len({q.split(" ", 1)[0] for q in ordered[:4]}) == 3
    assert ordered[-1] == 'site:notion.site "we are hiring"'
