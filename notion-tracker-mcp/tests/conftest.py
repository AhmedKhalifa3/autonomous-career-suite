"""A fake notion_client.Client so the MCP tools run without a Notion workspace."""

import copy
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pytest

import server

TRACKER_DB = "a" * 32
DISCOVERY_DB = "b" * 32

TRACKER_SCHEMA: Dict[str, Any] = {
    "Company": {"type": "title"},
    "Role": {"type": "rich_text"},
    "Status": {"type": "select", "select": {"options": [{"name": "Applied"}, {"name": "Interview"}]}},
    "Job URL": {"type": "url"},
    "Applied Date": {"type": "date"},
    "Next Follow-up": {"type": "date"},
    "Location": {"type": "rich_text"},
    "Notes": {"type": "rich_text"},
    "Priority": {"type": "select"},
    "CV": {"type": "files"},
    "Recruiter Contact": {"type": "rich_text"},
    "Domain": {"type": "select"},
}

DISCOVERY_SCHEMA: Dict[str, Any] = {
    "Company": {"type": "title"},
    "Role": {"type": "rich_text"},
    "Status": {"type": "status", "status": {"options": [{"name": "New"}, {"name": "Dismissed"}]}},
    "Job URL": {"type": "url"},
    "Location": {"type": "rich_text"},
    "Notes": {"type": "rich_text"},
}


def make_page(page_id: str, company: str, role: str = "", status: str = "", status_type: str = "select",
              url: str = "", date: str = "", notes: str = "") -> Dict[str, Any]:
    """Builds a page the way the Notion API returns it."""
    props: Dict[str, Any] = {
        "Company": {"type": "title", "title": [{"plain_text": company}] if company else []},
        "Role": {"type": "rich_text", "rich_text": [{"plain_text": role}] if role else []},
        "Status": {"type": status_type, status_type: {"name": status} if status else None},
        "Job URL": {"type": "url", "url": url or None},
        "Applied Date": {"type": "date", "date": {"start": date} if date else None},
        "Location": {"type": "rich_text", "rich_text": []},
        "Notes": {"type": "rich_text", "rich_text": [{"plain_text": notes}] if notes else []},
    }
    return {"id": page_id, "url": f"https://notion.so/{page_id}", "properties": props}


class FakeNotion:
    """Stands in for notion_client.Client. Pages are served by the classic /query endpoint."""

    def __init__(self) -> None:
        self.schemas: Dict[str, Dict[str, Any]] = {
            TRACKER_DB: copy.deepcopy(TRACKER_SCHEMA),
            DISCOVERY_DB: copy.deepcopy(DISCOVERY_SCHEMA),
        }
        self.rows: Dict[str, List[Dict[str, Any]]] = {TRACKER_DB: [], DISCOVERY_DB: []}
        self.queries: List[Dict[str, Any]] = []

        self.databases = MagicMock()
        self.databases.retrieve.side_effect = lambda database_id: {"properties": self.schemas[database_id]}
        self.data_sources = MagicMock()
        self.pages = MagicMock()
        self.pages.create.return_value = {"id": "new-page", "url": "https://notion.so/new-page"}
        self.blocks = MagicMock()
        self.file_uploads = MagicMock()
        self.file_uploads.create.return_value = {"id": "upload-1"}

    def request(self, path: str, method: str, body: Dict[str, Any]) -> Dict[str, Any]:
        db_id = path.split("/")[1]
        self.queries.append({"db": db_id, **body})
        return {"results": self._filter(self.rows[db_id], body.get("filter")), "has_more": False}

    @staticmethod
    def _filter(pages, flt):
        if not flt:
            return list(pages)
        prop = flt["property"]
        if "title" in flt:
            needle = flt["title"]["contains"].lower()
            return [p for p in pages
                    if needle in "".join(t["plain_text"] for t in p["properties"][prop]["title"]).lower()]
        kind = "status" if "status" in flt else "select"
        wanted = flt[kind]["equals"]
        return [p for p in pages if (p["properties"][prop].get(kind) or {}).get("name") == wanted]

    # Helpers for assertions
    def updated_properties(self) -> Dict[str, Any]:
        return self.pages.update.call_args.kwargs["properties"]

    def created_properties(self) -> Dict[str, Any]:
        return self.pages.create.call_args.kwargs["properties"]


@pytest.fixture
def notion(monkeypatch):
    fake = FakeNotion()
    monkeypatch.setenv("NOTION_API_KEY", "secret_test")
    monkeypatch.setenv("NOTION_JOB_TRACKER_DB_ID", TRACKER_DB)
    monkeypatch.setenv("NOTION_DISCOVERED_JOBS_DB_ID", DISCOVERY_DB)
    monkeypatch.setattr(server, "get_notion_client", lambda: fake)
    server._SCHEMA_CACHE.clear()
    yield fake
    server._SCHEMA_CACHE.clear()
