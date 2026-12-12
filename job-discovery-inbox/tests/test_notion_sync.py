"""NotionJobSyncer: schema discovery and job -> Notion property mapping, with the API mocked."""

from unittest.mock import MagicMock

import pytest
import requests

from notion_sync import NotionJobSyncer

SCHEMA = {
    "Company": {"type": "title"},
    "Role": {"type": "rich_text"},
    "Job URL": {"type": "url"},
    "Status": {"type": "status"},
    "Location": {"type": "select"},
    "Match Score": {"type": "number"},
    "Category": {"type": "select"},
    "Date Found": {"type": "date"},
    "Notes": {"type": "rich_text"},
}


def _response(status=200, payload=None):
    res = MagicMock()
    res.status_code = status
    res.json.return_value = payload or {}
    return res


@pytest.fixture
def notion(monkeypatch):
    """Fake Notion REST API: serves a schema and records every POST."""
    state = {"schema": dict(SCHEMA), "posts": [], "post_responses": []}

    def _get(url, headers=None, timeout=None):
        assert url == "https://api.notion.com/v1/databases/db123"
        assert headers["Authorization"] == "Bearer secret_test"
        return _response(payload={"properties": state["schema"]})

    def _post(url, headers=None, json=None, timeout=None):
        state["posts"].append((url, json))
        if state["post_responses"]:
            nxt = state["post_responses"].pop(0)
            if isinstance(nxt, Exception):
                raise nxt
            return nxt
        return _response()

    monkeypatch.setattr(requests, "get", _get)
    monkeypatch.setattr(requests, "post", _post)
    monkeypatch.setattr("notion_sync.time.sleep", lambda s: None)
    return state


def _syncer():
    return NotionJobSyncer(api_key="secret_test", database_id="db123")


def test_not_configured_without_credentials():
    syncer = NotionJobSyncer()
    assert not syncer.is_configured()
    assert syncer.push_job({"company": "Acme"}) is False
    assert syncer.get_all_job_urls() == set()


def test_template_placeholders_are_not_credentials(monkeypatch):
    # install.py copies .env.example to .env; its placeholder values must not trigger Notion calls.
    monkeypatch.setenv("NOTION_API_KEY", "ntn_your_notion_api_secret_key_here")
    monkeypatch.setenv("NOTION_DISCOVERED_JOBS_DB_ID", "your_discovery_inbox_database_id_here")
    monkeypatch.setenv("NOTION_JOB_TRACKER_DB_ID", "your_applications_database_id_here")
    assert not NotionJobSyncer().is_configured()


def test_reads_ids_from_environment(monkeypatch, notion):
    monkeypatch.setenv("NOTION_API_KEY", "secret_test")
    monkeypatch.setenv("NOTION_JOB_TRACKER_DB_ID", "db123")
    assert NotionJobSyncer().is_configured()


def test_schema_is_mapped_by_name_and_type(notion):
    assert _syncer().property_map == {
        "company": ("Company", "title"),
        "role": ("Role", "rich_text"),
        "url": ("Job URL", "url"),
        "status": ("Status", "status"),
        "location": ("Location", "select"),
        "score": ("Match Score", "number"),
        "category": ("Category", "select"),
        "date": ("Date Found", "date"),
        "notes": ("Notes", "rich_text"),
    }


def test_push_job_builds_full_payload(notion):
    job = {
        "company": "Acme", "role": "Backend Engineer", "url": "https://acme.test/1",
        "location": "Berlin", "category": "api_feed", "score": 7,
        "source": "Jobicy API", "snippet": "Python and Docker",
    }
    assert _syncer().push_job(job) is True

    url, payload = notion["posts"][-1]
    assert url == "https://api.notion.com/v1/pages"
    assert payload["parent"] == {"database_id": "db123"}
    props = payload["properties"]
    assert props["Company"] == {"title": [{"text": {"content": "Acme"}}]}
    assert props["Role"] == {"rich_text": [{"text": {"content": "Backend Engineer"}}]}
    assert props["Job URL"] == {"url": "https://acme.test/1"}
    assert props["Status"] == {"status": {"name": "New"}}
    assert props["Location"] == {"select": {"name": "Berlin"}}
    assert props["Category"] == {"select": {"name": "Api Feed"}}
    assert props["Match Score"] == {"number": 7}
    assert set(props["Date Found"]["date"]) == {"start"}
    notes = props["Notes"]["rich_text"][0]["text"]["content"]
    assert notes.startswith("Source: Jobicy API.\nScore: 7.")
    assert notes.endswith("Python and Docker")


def test_push_job_adapts_to_select_and_text_types(notion):
    notion["schema"].update({
        "Status": {"type": "select"},
        "Location": {"type": "rich_text"},
        "Match Score": {"type": "select"},
    })
    syncer = _syncer()
    syncer.push_job({"company": "Acme", "location": "Remote", "score": 5})
    syncer.push_job({"company": "Globex", "location": "Remote", "score": 3})

    high, med = (p["properties"] for _, p in notion["posts"])
    assert high["Status"] == {"select": {"name": "New"}}
    assert high["Location"] == {"rich_text": [{"text": {"content": "Remote"}}]}
    assert high["Match Score"] == {"select": {"name": "🔥 High"}}
    assert med["Match Score"] == {"select": {"name": "⭐ Med"}}


def test_push_job_truncates_long_text(notion):
    _syncer().push_job({"company": "Acme", "location": "L" * 300, "snippet": "x" * 5000})
    props = notion["posts"][-1][1]["properties"]
    assert len(props["Location"]["select"]["name"]) == 99
    assert len(props["Notes"]["rich_text"][0]["text"]["content"]) == 1900


def test_push_job_skips_missing_optional_fields(notion):
    _syncer().push_job({"company": "Acme"})
    props = notion["posts"][-1][1]["properties"]
    assert "Job URL" not in props
    assert "Location" not in props
    assert "Category" not in props


def test_push_job_falls_back_to_company_title_when_schema_unknown(notion):
    notion["schema"] = {}
    _syncer().push_job({"company": "Acme"})
    assert notion["posts"][-1][1]["properties"] == {"Company": {"title": [{"text": {"content": "Acme"}}]}}


def test_push_job_retries_once_on_timeout(notion):
    notion["post_responses"] = [requests.exceptions.Timeout(), _response()]
    assert _syncer().push_job({"company": "Acme"}) is True
    assert len(notion["posts"]) == 2


def test_push_job_reports_api_rejection(notion):
    notion["post_responses"] = [_response(status=400)]
    assert _syncer().push_job({"company": "Acme"}) is False


def test_check_exists_filters_on_url_property(notion):
    notion["post_responses"] = [_response(payload={"results": [{"id": "p1"}]})]
    assert _syncer().check_exists("https://acme.test/1") is True
    url, body = notion["posts"][-1]
    assert url == "https://api.notion.com/v1/databases/db123/query"
    assert body["filter"] == {"property": "Job URL", "url": {"equals": "https://acme.test/1"}}


def test_get_all_job_urls_follows_pagination(notion):
    def page(urls, more, cursor=None):
        return _response(payload={
            "results": [{"properties": {"Job URL": {"url": u}}} for u in urls],
            "has_more": more, "next_cursor": cursor,
        })

    notion["post_responses"] = [page(["https://a.test", None], True, "c2"), page(["https://b.test"], False)]
    assert _syncer().get_all_job_urls() == {"https://a.test", "https://b.test"}
    assert notion["posts"][1][1]["start_cursor"] == "c2"


def test_get_all_job_urls_strict_raises_on_a_failed_page(notion):
    ok = _response(payload={"results": [{"properties": {"Job URL": {"url": "https://a.test"}}}],
                            "has_more": True, "next_cursor": "c2"})
    notion["post_responses"] = [ok, _response(status=502)]
    with pytest.raises(RuntimeError, match="502"):
        _syncer().get_all_job_urls(strict=True)


def test_get_all_job_urls_lenient_returns_partial_results(notion):
    ok = _response(payload={"results": [{"properties": {"Job URL": {"url": "https://a.test"}}}],
                            "has_more": True, "next_cursor": "c2"})
    notion["post_responses"] = [ok, _response(status=502)]
    assert _syncer().get_all_job_urls() == {"https://a.test"}
