"""backend.py: Notion schema mapping and local inbox handling, with the Notion client mocked.

The GUI in app.py needs a display, so only the backend it calls is tested here.
"""

import json
from unittest.mock import MagicMock

import pytest

import backend

DISCOVERY_DB = "b" * 32
TRACKER_DB = "a" * 32

DISCOVERY_SCHEMA = {
    "Company": {"type": "title"},
    "Role": {"type": "rich_text"},
    "Status": {"type": "status"},
    "Job URL": {"type": "url"},
    "Location": {"type": "rich_text"},
    "Match Score": {"type": "number"},
    "Category": {"type": "select"},
    "Notes": {"type": "rich_text"},
    "Date Found": {"type": "date"},
}

TRACKER_SCHEMA = {
    "Company": {"type": "title"},
    "Position": {"type": "rich_text"},
    "Stage": {"type": "select"},
    "Link": {"type": "url"},
    "Applied": {"type": "date"},
    "Priority": {"type": "select"},
}


@pytest.fixture
def notion(monkeypatch, tmp_path):
    client = MagicMock()
    schemas = {DISCOVERY_DB: DISCOVERY_SCHEMA, TRACKER_DB: TRACKER_SCHEMA}
    client.databases.retrieve.side_effect = lambda database_id: {"properties": schemas[database_id]}
    client.rows = []
    client.request.side_effect = lambda path, method, body: {"results": list(client.rows), "has_more": False}

    monkeypatch.setenv("NOTION_API_KEY", "secret_test")
    monkeypatch.setenv("NOTION_DISCOVERED_JOBS_DB_ID", DISCOVERY_DB)
    monkeypatch.setenv("NOTION_JOB_TRACKER_DB_ID", TRACKER_DB)
    monkeypatch.setattr(backend, "get_notion_client", lambda: client)
    monkeypatch.setattr(backend, "DEFAULT_SCOUT_DIR", str(tmp_path))
    backend._SCHEMA_CACHE.clear()
    yield client
    backend._SCHEMA_CACHE.clear()


def _page(page_id, **values):
    props = {
        "Company": {"type": "title", "title": [{"plain_text": values.get("company", "")}]},
        "Role": {"type": "rich_text", "rich_text": [{"plain_text": values.get("role", "")}]},
        "Status": {"type": "status", "status": {"name": values["status"]} if "status" in values else None},
        "Job URL": {"type": "url", "url": values.get("url")},
        "Location": {"type": "rich_text", "rich_text": []},
        "Match Score": {"type": "number", "number": values.get("score")},
        "Category": {"type": "select", "select": None},
        "Notes": {"type": "rich_text", "rich_text": []},
        "Date Found": {"type": "date", "date": {"start": "2026-12-01"}},
    }
    return {"id": page_id, "properties": props}


@pytest.mark.parametrize("raw, expected", [
    ("", ""),
    ("01234567-89ab-cdef-0123-456789abcdef", "0123456789abcdef0123456789abcdef"),
    ("https://www.notion.so/me/Job-Inbox-0123456789abcdef0123456789abcdef?v=1", "0123456789abcdef0123456789abcdef"),
])
def test_clean_id(raw, expected):
    assert backend.clean_id(raw) == expected


def test_discovery_schema_is_mapped(notion):
    schema = backend.inspect_database_schema(notion, DISCOVERY_DB)
    assert schema == {
        "data_source_id": None,
        "title_prop": "Company",
        "role_prop": "Role",
        "status_prop": "Status",
        "status_type": "status",
        "url_prop": "Job URL",
        "location_prop": "Location",
        "score_prop": "Match Score",
        "category_prop": "Category",
        "notes_prop": "Notes",
        "date_prop": "Date Found",
        "priority_prop": None,
    }


def test_tracker_schema_uses_keyword_matches(notion):
    schema = backend.inspect_database_schema(notion, TRACKER_DB)
    assert schema["role_prop"] == "Position"
    assert (schema["status_prop"], schema["status_type"]) == ("Stage", "select")
    assert schema["priority_prop"] == "Priority"


def test_fetch_discovered_leads_maps_pages(notion):
    notion.rows = [_page("p1", company="Acme", role="Backend Engineer", status="New", url="https://a.test", score=7)]
    [lead] = backend.fetch_discovered_leads(status_filter="New")
    assert notion.request.call_args.kwargs["body"]["filter"] == {"property": "Status", "status": {"equals": "New"}}
    assert lead == {
        "id": "p1", "company": "Acme", "role": "Backend Engineer", "location": "-", "status": "New",
        "score": "7", "category": "-", "url": "https://a.test", "notes": "", "date": "2026-12-01",
        "source_type": "notion",
    }


def test_fetch_all_leads_has_no_filter(notion):
    backend.fetch_discovered_leads(status_filter="all")
    assert "filter" not in notion.request.call_args.kwargs["body"]


def test_update_lead_status_uses_status_type(notion):
    assert backend.update_lead_status("p1", "Approved") is True
    notion.pages.update.assert_called_once_with(page_id="p1", properties={"Status": {"status": {"name": "Approved"}}})


def test_promote_lead_maps_to_tracker(notion):
    lead = {"company": "Acme", "role": "Backend Engineer", "url": "https://a.test", "score": "9", "notes": "n"}
    backend.promote_lead_to_application(lead, initial_status="Applied")
    kwargs = notion.pages.create.call_args.kwargs
    assert kwargs["parent"] == {"database_id": TRACKER_DB}
    props = kwargs["properties"]
    assert props["Company"] == {"title": [{"text": {"content": "Acme"}}]}
    assert props["Position"] == {"rich_text": [{"text": {"content": "Backend Engineer"}}]}
    assert props["Stage"] == {"select": {"name": "Applied"}}
    assert props["Link"] == {"url": "https://a.test"}
    assert props["Priority"] == {"select": {"name": "High"}}
    assert set(props["Applied"]["date"]) == {"start"}


def test_promote_lead_skips_priority_when_tracker_has_none(notion):
    no_priority = {k: v for k, v in TRACKER_SCHEMA.items() if k != "Priority"}
    notion.databases.retrieve.side_effect = lambda database_id: {"properties": no_priority}
    backend.promote_lead_to_application({"company": "Acme", "score": "9"})
    assert "Priority" not in notion.pages.create.call_args.kwargs["properties"]


def test_push_single_lead_maps_fields(notion):
    lead = {"company": "Acme", "role": "Backend Engineer", "url": "https://a.test", "location": "Berlin",
            "score": "7", "notes": "Python", "status": "New"}
    assert backend.push_single_lead_to_notion(lead) is True
    props = notion.pages.create.call_args.kwargs["properties"]
    assert props["Status"] == {"status": {"name": "New"}}
    assert props["Match Score"] == {"number": 7}
    assert props["Location"] == {"rich_text": [{"text": {"content": "Berlin"}}]}


def test_push_single_lead_skips_duplicates(notion):
    notion.rows = [_page("existing", company="Acme")]
    assert backend.push_single_lead_to_notion({"company": "Acme", "url": "https://a.test"}) is False
    notion.pages.create.assert_not_called()


def test_local_jobs_load_and_push_updates_files(notion, tmp_path):
    jobs = [
        {"company": "Acme", "role": "Backend Engineer", "url": "https://a.test", "score": 7, "snippet": "Python"},
        {"company": "Globex", "role": "Data Engineer", "url": "https://g.test", "score": 4},
    ]
    (tmp_path / "discovered_jobs.json").write_text(json.dumps(jobs), encoding="utf-8")

    local = backend.load_local_discovered_jobs()
    assert [j["id"] for j in local] == ["local_0", "local_1"]
    assert local[0]["notes"] == "Python" and local[0]["score"] == "7"

    progress = []
    pushed = backend.push_leads_to_notion(local[:1], progress_callback=lambda i, n: progress.append((i, n)))
    assert pushed == 1 and progress == [(1, 1)]
    assert json.loads((tmp_path / "seen_jobs.json").read_text()) == ["https://a.test"]
    remaining = json.loads((tmp_path / "discovered_jobs.json").read_text())
    assert [j["company"] for j in remaining] == ["Globex"]


def test_load_local_jobs_handles_missing_or_bad_file(notion, tmp_path):
    assert backend.load_local_discovered_jobs() == []
    (tmp_path / "discovered_jobs.json").write_text("{not json", encoding="utf-8")
    assert backend.load_local_discovered_jobs() == []


def test_missing_credentials_raise(monkeypatch):
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    monkeypatch.setattr(backend, "NOTION_API_KEY", "")
    with pytest.raises(ValueError, match="NOTION_API_KEY"):
        backend.get_notion_client()


def test_fetch_follows_every_page(notion):
    rows = [_page(f"p{i}", company=f"C{i}", status="New") for i in range(450)]

    def paged(path, method, body):
        start = int(body.get("start_cursor") or 0)
        batch = rows[start:start + 100]
        more = start + 100 < len(rows)
        return {"results": batch, "has_more": more, "next_cursor": str(start + 100) if more else None}

    notion.request.side_effect = paged
    assert len(backend.fetch_discovered_leads()) == 450


def test_query_pages_still_honours_an_explicit_limit(notion):
    notion.rows = [_page(f"p{i}") for i in range(5)]
    assert len(backend.query_pages(notion, DISCOVERY_DB, max_results=1)) == 1


def test_remove_local_lead_persists(notion, tmp_path):
    jobs = [{"company": "Acme", "url": "https://a.test"}, {"company": "Globex", "url": "https://g.test"}]
    (tmp_path / "discovered_jobs.json").write_text(json.dumps(jobs), encoding="utf-8")
    assert backend.remove_local_lead("https://a.test")
    assert [j["company"] for j in backend.load_local_discovered_jobs()] == ["Globex"]
    assert backend.remove_local_lead("https://missing.test")


def test_remove_local_lead_waits_for_a_running_scout(notion, tmp_path, monkeypatch):
    (tmp_path / "discovered_jobs.json").write_text(json.dumps([{"url": "https://a.test"}]), encoding="utf-8")
    monkeypatch.setattr(backend, "scout_is_running", lambda: True)
    assert backend.remove_local_lead("https://a.test") is False
    assert len(backend.load_local_discovered_jobs()) == 1
