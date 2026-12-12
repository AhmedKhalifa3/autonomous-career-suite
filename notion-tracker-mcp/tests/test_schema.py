"""Schema discovery: which Notion property plays which role, and page value readers."""

import pytest

import server
from tests.conftest import DISCOVERY_DB, TRACKER_DB, make_page


def test_tracker_schema_is_mapped(notion):
    schema = server.inspect_database_schema(notion, TRACKER_DB)
    assert schema == {
        "data_source_id": None,
        "title_prop": "Company",
        "role_prop": "Role",
        "status_prop": "Status",
        "status_type": "select",
        "url_prop": "Job URL",
        "date_prop": "Applied Date",
        "location_prop": "Location",
        "notes_prop": "Notes",
        "priority_prop": "Priority",
        "cv_prop": "CV",
        "contact_prop": "Recruiter Contact",
        "followup_prop": "Next Follow-up",
        "domain_prop": "Domain",
        "status_options": ["Applied", "Interview"],
    }


def test_status_type_property_is_recognised(notion):
    schema = server.inspect_database_schema(notion, DISCOVERY_DB)
    assert schema["status_prop"] == "Status"
    assert schema["status_type"] == "status"
    assert schema["status_options"] == ["New", "Dismissed"]


def test_fallbacks_pick_any_select_and_date(notion):
    notion.schemas[TRACKER_DB] = {
        "Name": {"type": "title"},
        "Pipeline": {"type": "select", "select": {"options": [{"name": "Open"}]}},
        "When": {"type": "date"},
    }
    schema = server.inspect_database_schema(notion, TRACKER_DB)
    assert schema["title_prop"] == "Name"
    assert schema["status_prop"] == "Pipeline"
    assert schema["date_prop"] == "When"


def test_schema_is_cached(notion):
    server.inspect_database_schema(notion, TRACKER_DB)
    server.inspect_database_schema(notion, TRACKER_DB)
    assert notion.databases.retrieve.call_count == 1


def test_data_sources_model_is_supported(notion):
    notion.databases.retrieve.side_effect = lambda database_id: {
        "properties": {}, "data_sources": [{"id": "ds-1"}],
    }
    notion.data_sources.retrieve.return_value = {"properties": {"Company": {"type": "title"}}}
    schema = server.inspect_database_schema(notion, TRACKER_DB)
    assert schema["data_source_id"] == "ds-1"
    assert schema["title_prop"] == "Company"


def test_schema_errors_are_wrapped(notion):
    notion.databases.retrieve.side_effect = RuntimeError("unauthorized")
    with pytest.raises(RuntimeError, match="Error inspecting Notion database"):
        server.inspect_database_schema(notion, TRACKER_DB)


def test_query_prefers_data_source_and_paginates(notion):
    server._SCHEMA_CACHE[TRACKER_DB] = {"data_source_id": "ds-1"}
    notion.data_sources.query.side_effect = [
        {"results": [{"id": "1"}], "has_more": True, "next_cursor": "c2"},
        {"results": [{"id": "2"}], "has_more": False},
    ]
    assert [p["id"] for p in server.query_database_pages(notion, TRACKER_DB)] == ["1", "2"]
    assert notion.data_sources.query.call_args.kwargs["start_cursor"] == "c2"
    assert notion.queries == []


def test_query_falls_back_to_database_endpoint(notion):
    server._SCHEMA_CACHE[TRACKER_DB] = {"data_source_id": "ds-1"}
    notion.data_sources.query.side_effect = RuntimeError("not supported")
    notion.rows[TRACKER_DB] = [make_page("1", "Acme")]
    assert [p["id"] for p in server.query_database_pages(notion, TRACKER_DB)] == ["1"]


@pytest.mark.parametrize("raw, expected", [
    ("", ""),
    ("0123456789abcdef0123456789abcdef", "0123456789abcdef0123456789abcdef"),
    ("01234567-89ab-cdef-0123-456789abcdef", "0123456789abcdef0123456789abcdef"),
    ("https://www.notion.so/team/Jobs-0123456789abcdef0123456789abcdef?v=99", "0123456789abcdef0123456789abcdef"),
])
def test_clean_id(raw, expected):
    assert server.clean_id(raw) == expected


@pytest.mark.parametrize("role, domain", [
    ("Machine Learning Engineer", "AI / Machine Learning"),
    ("Data Engineer (Spark)", "Data Engineering"),
    ("Site Reliability Engineer", "Platform & DevOps"),
    ("React Developer", "Frontend"),
    ("Full Stack Developer", "Fullstack"),
    ("Golang Developer", "Backend"),
    ("Software Engineer", "Software Engineering"),
])
def test_infer_domain(role, domain):
    assert server.infer_domain(role) == domain


def test_page_readers():
    page = make_page("1", "Acme", role="Backend Engineer", status="Interview", date="2026-01-05", notes="Call Mon")
    assert server.get_page_company(page, "Company") == "Acme"
    assert server.get_page_role(page, "Role") == "Backend Engineer"
    assert server.get_page_status(page, "Status") == "Interview"
    assert server.get_page_date(page, "Applied Date") == "2026-01-05"
    assert server.get_page_text(page, "Notes") == "Call Mon"


def test_page_readers_handle_missing_values():
    page = make_page("1", "")
    assert server.get_page_company(page, "Company") == ""
    assert server.get_page_role(page, None) == ""
    assert server.get_page_status(page, "Status") == "-"
    assert server.get_page_status(page, None) == "-"
    assert server.get_page_date(page, "Applied Date") is None
    assert server.get_page_text(page, "Missing") == ""


def test_status_reader_supports_status_type():
    page = make_page("1", "Acme", status="New", status_type="status")
    assert server.get_page_status(page, "Status") == "New"
