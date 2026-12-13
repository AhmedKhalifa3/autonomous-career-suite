"""Job sources and the end-to-end scout run, with every HTTP call mocked."""

import json
import sys
import types
from unittest.mock import MagicMock

import pytest
import requests

import posting_check
import scout


def _response(status=200, payload=None, content=b""):
    res = MagicMock()
    res.status_code = status
    res.json.return_value = payload or {}
    res.content = content
    return res


@pytest.fixture
def fake_get(monkeypatch):
    """Routes requests.get by URL substring. Unknown URLs fail the test."""
    routes = {}
    calls = []

    def _get(url, *args, **kwargs):
        calls.append(url)
        for fragment, res in routes.items():
            if fragment in url:
                if isinstance(res, Exception):
                    raise res
                return res
        raise AssertionError(f"Unexpected HTTP call to {url}")

    monkeypatch.setattr(requests, "get", _get)
    _get.routes = routes
    _get.calls = calls
    return _get


# --- JSON feeds -------------------------------------------------------------

def test_fetch_arbeitnow_jobs_maps_fields(fake_get):
    fake_get.routes["arbeitnow.com"] = _response(payload={"data": [{
        "title": "Backend Engineer",
        "company_name": "Acme",
        "url": "https://www.arbeitnow.com/jobs/acme-1",
        "description": "Python and Docker. " * 50,
        "tags": ["python", "docker"],
        "location": "Berlin",
        "remote": True,
    }]})
    [job] = scout.fetch_arbeitnow_jobs()
    assert job["company"] == "Acme"
    assert job["role"] == "Backend Engineer"
    assert job["location"] == "Berlin (Remote)"
    assert job["source"] == "Arbeitnow API"
    assert job["snippet"].endswith("Tags: python docker")
    assert len(job["full_text"]) > len(job["snippet"])


def test_fetch_jobicy_jobs_maps_fields(fake_get):
    fake_get.routes["jobicy.com"] = _response(payload={"jobs": [{
        "companyName": "Globex", "jobTitle": "Python Developer", "url": "https://jobicy.com/jobs/1",
        "jobExcerpt": "Short", "jobGeo": "Europe",
    }]})
    [job] = scout.fetch_jobicy_jobs()
    assert job == {
        "company": "Globex", "role": "Python Developer", "url": "https://jobicy.com/jobs/1",
        "snippet": "Short", "location": "Europe", "source": "Jobicy API", "full_text": "Short",
    }


def test_fetch_remotive_jobs_maps_fields(fake_get):
    fake_get.routes["remotive.com"] = _response(payload={"jobs": [{
        "title": "Software Engineer", "company_name": "Initech", "url": "https://remotive.com/1",
        "description": "Build things", "candidate_required_location": "Germany",
    }]})
    [job] = scout.fetch_remotive_jobs()
    assert job["location"] == "Germany"
    assert job["snippet"] == "Build things Location: Germany"


@pytest.mark.parametrize("fetch, host", [
    (scout.fetch_arbeitnow_jobs, "arbeitnow.com"),
    (scout.fetch_jobicy_jobs, "jobicy.com"),
    (scout.fetch_remotive_jobs, "remotive.com"),
])
def test_feeds_return_empty_on_http_error(fake_get, fetch, host):
    fake_get.routes[host] = _response(status=503)
    assert fetch() == []


@pytest.mark.parametrize("fetch, host", [
    (scout.fetch_arbeitnow_jobs, "arbeitnow.com"),
    (scout.fetch_jobicy_jobs, "jobicy.com"),
    (scout.fetch_remotive_jobs, "remotive.com"),
])
def test_feeds_return_empty_on_network_failure(fake_get, fetch, host):
    fake_get.routes[host] = requests.ConnectionError("down")
    assert fetch() == []


# --- Job page scraping ------------------------------------------------------

def test_fetch_job_page_text_strips_html_and_caches(fake_get):
    fake_get.routes["acme.test"] = _response(content=b"<p>Python</p><script>x()</script><p>Docker</p>")
    url = "https://acme.test/jobs/1"
    assert scout.fetch_job_page_text(url) == "Python\nDocker"
    assert scout.fetch_job_page_text(url) == "Python\nDocker"
    assert fake_get.calls == [url]


def test_fetch_job_page_text_skips_social_links(fake_get):
    assert scout.fetch_job_page_text("https://x.com/acme/status/1") == ""
    assert fake_get.calls == []


def test_fetch_job_page_text_returns_empty_on_failure(fake_get):
    fake_get.routes["acme.test"] = _response(status=404)
    assert scout.fetch_job_page_text("https://acme.test/gone") == ""


# --- DuckDuckGo search ------------------------------------------------------

@pytest.fixture
def fake_ddgs(monkeypatch):
    """Installs a stand-in `ddgs` module that returns canned results."""
    state = {"results": [], "queries": []}

    class FakeDDGS:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def text(self, query, **kwargs):
            state["queries"].append((query, kwargs))
            return list(state["results"])

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=FakeDDGS))
    return state


def test_search_duckduckgo_parses_results(fake_ddgs):
    fake_ddgs["results"] = [{
        "title": "Backend Engineer | Greenhouse",
        "href": "https://boards.greenhouse.io/acme/jobs/1",
        "body": "Python in Berlin",
    }]
    [job] = scout.search_duckduckgo('site:boards.greenhouse.io "Backend Engineer" Berlin', timelimit="d")
    assert job["role"] == "Backend Engineer"
    assert job["location"] == "Berlin"
    assert job["source"] == "Search Dork"
    assert job["url"] == "https://boards.greenhouse.io/acme/jobs/1"
    assert fake_ddgs["queries"][0][1]["timelimit"] == "d"


def test_search_duckduckgo_falls_back_to_week_then_any_time_for_empty_day(fake_ddgs):
    scout.search_duckduckgo('site:jobs.lever.co "Backend Engineer"', timelimit="d")
    assert [kw.get("timelimit") for _, kw in fake_ddgs["queries"]] == ["d", "w", None]


def test_search_duckduckgo_drops_week_filter_for_empty_site_dork(fake_ddgs):
    scout.search_duckduckgo('site:jobs.lever.co "Backend Engineer"', timelimit="w")
    assert [kw.get("timelimit") for _, kw in fake_ddgs["queries"]] == ["w", None]


def test_search_duckduckgo_keeps_week_filter_for_plain_queries(fake_ddgs):
    scout.search_duckduckgo('"Backend Engineer" Berlin', timelimit="w")
    assert [kw.get("timelimit") for _, kw in fake_ddgs["queries"]] == ["w"]


# --- End-to-end run ---------------------------------------------------------

def _api_job(**overrides):
    job = {
        "company": "Acme", "role": "Backend Engineer", "url": "https://jobicy.com/jobs/acme-backend",
        "snippet": "Python and Docker, remote in Germany.", "location": "Germany",
        "source": "Jobicy API", "full_text": "Python and Docker, remote in Germany.",
    }
    job.update(overrides)
    return job


@pytest.fixture
def offline_feeds(monkeypatch):
    feeds = {"arbeitnow": [], "jobicy": [], "remotive": []}
    monkeypatch.setattr(scout, "fetch_arbeitnow_jobs", lambda: [dict(j) for j in feeds["arbeitnow"]])
    monkeypatch.setattr(scout, "fetch_jobicy_jobs", lambda: [dict(j) for j in feeds["jobicy"]])
    monkeypatch.setattr(scout, "fetch_remotive_jobs", lambda: [dict(j) for j in feeds["remotive"]])
    monkeypatch.setattr(scout, "search_duckduckgo", lambda *a, **k: [])
    monkeypatch.setattr(scout, "fetch_job_page_text", lambda url: "")
    # Posting checks hit the network; by default they can't tell, so every lead is kept.
    monkeypatch.setattr(scout, "check_posting", lambda url: posting_check.PostingInfo(reason="offline"))
    monkeypatch.setattr(scout.time, "sleep", lambda s: None)
    return feeds


def test_run_scout_keeps_matches_and_writes_outputs(offline_feeds, profile, tmp_path):
    offline_feeds["jobicy"] = [
        _api_job(),
        _api_job(company="Globex", role="Senior Backend Engineer", url="https://jobicy.com/jobs/senior"),
        _api_job(company="Hooli", role="Sales Manager", url="https://jobicy.com/jobs/sales"),
    ]
    jobs = scout.run_scout(["all_roles"], profile_data=profile, queries_dict={"all_roles": []})

    assert [j["company"] for j in jobs] == ["Acme"]
    assert jobs[0]["category"] == "api_feed"
    assert jobs[0]["score"] >= 3
    assert json.loads((tmp_path / "seen_jobs.json").read_text()) == ["https://jobicy.com/jobs/acme-backend"]
    assert "Acme" in (tmp_path / "discovered_jobs.md").read_text(encoding="utf-8")


def test_run_scout_skips_seen_urls_and_keeps_old_leads(offline_feeds, profile, tmp_path):
    (tmp_path / "seen_jobs.json").write_text(json.dumps(["https://jobicy.com/jobs/acme-backend"]))
    old = _api_job(company="Old Lead", url="https://jobicy.com/jobs/old", score=5)
    (tmp_path / "discovered_jobs.json").write_text(json.dumps([old]))
    offline_feeds["jobicy"] = [_api_job()]

    jobs = scout.run_scout(["all_roles"], profile_data=profile, queries_dict={"all_roles": []})
    assert [j["company"] for j in jobs] == ["Old Lead"]


def test_run_scout_scores_search_results(offline_feeds, profile, monkeypatch):
    hits = [{
        "company": "Acme", "role": "Junior Backend Engineer", "url": "https://boards.greenhouse.io/acme/jobs/1",
        "snippet": "Python and Docker in Berlin", "location": "Berlin", "source": "Search Dork",
    }]
    monkeypatch.setattr(scout, "search_duckduckgo", lambda *a, **k: [dict(h) for h in hits])
    jobs = scout.run_scout(
        ["all_roles"], profile_data=profile, include_apis=False,
        queries_dict={"all_roles": ['site:boards.greenhouse.io "Backend Engineer"']},
    )
    assert len(jobs) == 1
    assert jobs[0]["category"] == "all_roles"


def test_run_scout_pushes_to_notion_when_asked(offline_feeds, profile, monkeypatch):
    offline_feeds["jobicy"] = [_api_job()]
    pushed = []

    class FakeSyncer:
        def is_configured(self):
            return True

        def get_all_job_urls(self, strict=False):
            return set()

        def push_job(self, job):
            pushed.append(job["company"])
            return True

    monkeypatch.setattr(scout, "NotionJobSyncer", FakeSyncer)
    scout.run_scout(["all_roles"], profile_data=profile, queries_dict={"all_roles": []}, push_to_notion=True)
    assert pushed == ["Acme"]


def test_search_duckduckgo_can_report_rate_limits(fake_ddgs, monkeypatch):
    monkeypatch.setattr(scout.time, "sleep", lambda s: None)

    class Limited:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def text(self, query, **kwargs):
            raise RuntimeError("202 Ratelimit")

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=Limited))
    assert scout.search_duckduckgo("q") == []
    with pytest.raises(scout.SearchRateLimited):
        scout.search_duckduckgo("q", raise_on_rate_limit=True)


def test_run_scout_stops_searching_after_three_rate_limits(offline_feeds, profile, monkeypatch):
    calls = []

    def limited(query, **kwargs):
        calls.append(query)
        raise scout.SearchRateLimited("202 Ratelimit")

    monkeypatch.setattr(scout, "search_duckduckgo", limited)
    scout.run_scout(["all_roles"], profile_data=profile, include_apis=False,
                    queries_dict={"all_roles": [f"q{i}" for i in range(10)]})
    assert calls == ["q0", "q1", "q2"]


def test_run_scout_push_retries_pending_local_leads(offline_feeds, profile, monkeypatch, tmp_path):
    waiting = _api_job(company="Waiting", url="https://jobicy.com/jobs/waiting", score=5)
    synced = _api_job(company="Synced", url="https://jobicy.com/jobs/synced", score=5)
    (tmp_path / "discovered_jobs.json").write_text(json.dumps([waiting, synced]))
    pushed = []

    class FakeSyncer:
        def is_configured(self):
            return True

        def get_all_job_urls(self, strict=False):
            return {"https://jobicy.com/jobs/synced"}

        def push_job(self, job):
            pushed.append(job["company"])
            return True

    monkeypatch.setattr(scout, "NotionJobSyncer", FakeSyncer)
    scout.run_scout(["all_roles"], profile_data=profile, queries_dict={"all_roles": []}, push_to_notion=True)
    assert pushed == ["Waiting"]
    left = json.loads((tmp_path / "discovered_jobs.json").read_text())
    assert [j["company"] for j in left] == ["Synced"]


@pytest.mark.parametrize("first_error, timelimit", [("No results found", "w"), (None, "d")])
def test_rate_limits_in_fallback_searches_are_reported(monkeypatch, first_error, timelimit):
    monkeypatch.setattr(scout.time, "sleep", lambda s: None)
    calls = []

    class Limited:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def text(self, query, **kwargs):
            calls.append(kwargs.get("timelimit"))
            if len(calls) == 1:
                if first_error:
                    raise RuntimeError(first_error)
                return []
            raise RuntimeError("202 Ratelimit")

    monkeypatch.setitem(sys.modules, "ddgs", types.SimpleNamespace(DDGS=Limited))
    with pytest.raises(scout.SearchRateLimited):
        scout.search_duckduckgo('site:jobs.lever.co "x"', timelimit=timelimit, raise_on_rate_limit=True)


def test_run_scout_push_does_not_retry_old_leads_when_notion_lookup_fails(
    offline_feeds, profile, monkeypatch, tmp_path
):
    old = _api_job(company="Old", url="https://jobicy.com/jobs/old", score=5)
    (tmp_path / "discovered_jobs.json").write_text(json.dumps([old]))
    offline_feeds["jobicy"] = [_api_job()]
    pushed = []

    class FailingLookup:
        def is_configured(self):
            return True

        def get_all_job_urls(self, strict=False):
            if strict:
                raise RuntimeError("HTTP 502")
            return set()

        def push_job(self, job):
            pushed.append(job["company"])
            return True

    monkeypatch.setattr(scout, "NotionJobSyncer", FailingLookup)
    scout.run_scout(["all_roles"], profile_data=profile, queries_dict={"all_roles": []}, push_to_notion=True)
    assert pushed == ["Acme"]
