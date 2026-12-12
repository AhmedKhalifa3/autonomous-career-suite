"""MCP tools: the properties and blocks they write to Notion, with the client mocked."""

import pytest

import server
from tests.conftest import DISCOVERY_DB, TRACKER_DB, make_page

# --- track_job_application ---------------------------------------------------


def test_track_new_application_maps_every_property(notion):
    result = server.track_job_application(
        company="Acme",
        role="Machine Learning Engineer",
        job_url="https://acme.test/jobs/1",
        status="Applied",
        location="Berlin",
        priority="High",
        applied_date="2026-12-01",
        contact="Jane Recruiter",
        next_followup="2026-12-15",
        notes="Referred by Sam",
    )
    assert result.startswith("✅ Logged new application")

    kwargs = notion.pages.create.call_args.kwargs
    assert kwargs["parent"] == {"database_id": TRACKER_DB}
    assert kwargs["properties"] == {
        "Company": {"title": [{"type": "text", "text": {"content": "Acme"}}]},
        "Role": {"rich_text": [{"type": "text", "text": {"content": "Machine Learning Engineer"}}]},
        "Status": {"select": {"name": "Applied"}},
        "Job URL": {"url": "https://acme.test/jobs/1"},
        "Applied Date": {"date": {"start": "2026-12-01"}},
        "Location": {"rich_text": [{"type": "text", "text": {"content": "Berlin"}}]},
        "Notes": {"rich_text": [{"type": "text", "text": {"content": "Referred by Sam"}}]},
        "Priority": {"select": {"name": "High"}},
        "Recruiter Contact": {"rich_text": [{"type": "text", "text": {"content": "Jane Recruiter"}}]},
        "Next Follow-up": {"date": {"start": "2026-12-15"}},
        "Domain": {"select": {"name": "AI / Machine Learning"}},
    }


def test_track_defaults_applied_date_to_today(notion):
    server.track_job_application(company="Acme", role="Engineer")
    start = notion.created_properties()["Applied Date"]["date"]["start"]
    assert len(start) == 10 and start[4] == "-"


def test_track_uses_status_type_when_database_uses_it(notion):
    notion.schemas[TRACKER_DB]["Status"] = {"type": "status", "status": {"options": []}}
    server.track_job_application(company="Acme", role="Engineer", status="Applied")
    assert notion.created_properties()["Status"] == {"status": {"name": "Applied"}}


def test_track_updates_matching_role_instead_of_duplicating(notion):
    notion.rows[TRACKER_DB] = [
        make_page("p-frontend", "Acme", role="Frontend Engineer"),
        make_page("p-backend", "Acme", role="Backend Engineer"),
    ]
    result = server.track_job_application(company="acme", role="backend engineer", status="Interview",
                                           notes="Onsite next week")
    assert result.startswith("✅ Updated existing application")
    notion.pages.create.assert_not_called()
    assert notion.pages.update.call_args.kwargs["page_id"] == "p-backend"
    appended = notion.blocks.children.append.call_args.kwargs
    assert appended["block_id"] == "p-backend"
    assert appended["children"][1]["paragraph"]["rich_text"][0]["text"]["content"] == "Onsite next week"


def test_track_new_role_at_known_company_creates_new_page(notion):
    notion.rows[TRACKER_DB] = [make_page("p-frontend", "Acme", role="Frontend Engineer")]
    server.track_job_application(company="Acme", role="Backend Engineer")
    notion.pages.create.assert_called_once()
    notion.pages.update.assert_not_called()


def test_track_attaches_external_cv_link(notion):
    server.track_job_application(company="Acme", role="Engineer", cv_file_path="https://cdn.test/cv/Jane_CV.pdf?x=1")
    assert notion.created_properties()["CV"] == {"files": [{
        "type": "external", "name": "Jane_CV.pdf", "external": {"url": "https://cdn.test/cv/Jane_CV.pdf?x=1"},
    }]}


def test_track_uploads_local_cv(notion, tmp_path):
    cv = tmp_path / "Jane_CV.pdf"
    cv.write_bytes(b"%PDF-1.4")
    server.track_job_application(company="Acme", role="Engineer", cv_file_path=str(cv))
    notion.file_uploads.create.assert_called_once_with(filename="Jane_CV.pdf", content_type="application/pdf")
    assert notion.file_uploads.send.call_args.kwargs["file_upload_id"] == "upload-1"
    assert notion.created_properties()["CV"]["files"][0]["file_upload"] == {"id": "upload-1"}


def test_track_reports_missing_cv_file(notion):
    result = server.track_job_application(company="Acme", role="Engineer", cv_file_path="/nope/cv.pdf")
    assert result.startswith("❌ Failed to read/upload CV file")
    notion.pages.create.assert_not_called()


def test_track_reports_missing_credentials(monkeypatch):
    monkeypatch.delenv("NOTION_API_KEY", raising=False)
    monkeypatch.setattr(server, "NOTION_API_KEY", "")
    assert "NOTION_API_KEY is not set" in server.track_job_application(company="Acme", role="Engineer")


# --- page body ---------------------------------------------------------------


def test_build_notion_blocks_layout():
    blocks = server.build_notion_blocks(
        summary="Builds APIs", match_points=["Python", "Docker"], notes="Follow up",
        job_url="https://acme.test/1", location="Berlin", job_description="Para one\n\nPara two",
    )
    types = [b["type"] for b in blocks]
    assert types == [
        "callout",
        "heading_2", "paragraph",
        "heading_2", "bulleted_list_item", "bulleted_list_item",
        "heading_2", "paragraph",
        "heading_2", "paragraph", "paragraph",
    ]
    callout = blocks[0]["callout"]["rich_text"][0]["text"]["content"]
    assert "📍 Location: Berlin" in callout and "🔗 Job Link: https://acme.test/1" in callout


def test_build_notion_blocks_splits_long_paragraphs():
    blocks = server.build_notion_blocks(job_description="x" * 4000)
    chunks = [b["paragraph"]["rich_text"][0]["text"]["content"] for b in blocks if b["type"] == "paragraph"]
    assert [len(c) for c in chunks] == [1800, 1800, 400]


# --- update_job_status -------------------------------------------------------


def test_update_status_single_match(notion):
    notion.rows[TRACKER_DB] = [make_page("p1", "Acme", role="Backend Engineer", status="Applied")]
    result = server.update_job_status(company="Acme", new_status="Interview", update_notes="Call on Monday")
    assert result == "✅ Status for **Acme** (Backend Engineer) updated to **Interview**."
    assert notion.updated_properties() == {"Status": {"select": {"name": "Interview"}}}
    notion.blocks.children.append.assert_called_once()


def test_update_status_uses_status_type(notion):
    notion.schemas[TRACKER_DB]["Status"] = {"type": "status", "status": {"options": []}}
    notion.rows[TRACKER_DB] = [make_page("p1", "Acme", status="Applied", status_type="status")]
    server.update_job_status(company="Acme", new_status="Offer")
    assert notion.updated_properties() == {"Status": {"status": {"name": "Offer"}}}


def test_update_status_asks_which_role_when_ambiguous(notion):
    notion.rows[TRACKER_DB] = [
        make_page("p1", "Acme", role="Frontend Engineer", status="Applied"),
        make_page("p2", "Acme", role="Backend Engineer", status="Interview"),
    ]
    result = server.update_job_status(company="Acme", new_status="Offer")
    assert result.startswith("⚠️ Found 2 different positions")
    notion.pages.update.assert_not_called()

    server.update_job_status(company="Acme", new_status="Offer", role="backend")
    assert notion.pages.update.call_args.kwargs["page_id"] == "p2"


def test_update_status_unknown_company(notion):
    assert server.update_job_status(company="Nobody", new_status="Offer").startswith("❌ Could not find")


# --- list / details ----------------------------------------------------------


def test_list_applications_filters_and_renders(notion):
    notion.rows[TRACKER_DB] = [
        make_page("p1", "Acme", role="Backend Engineer", status="Interview", url="https://acme.test/1"),
        make_page("p2", "Globex", role="Data Engineer", status="Applied"),
    ]
    out = server.list_job_applications(status_filter="Interview")
    assert notion.queries[-1]["filter"] == {"property": "Status", "select": {"equals": "Interview"}}
    assert "| **Acme** | Backend Engineer | `Interview` | [Link](https://acme.test/1) |" in out
    assert "Globex" not in out


def test_get_job_details_renders_blocks(notion):
    notion.rows[TRACKER_DB] = [make_page("p1", "Acme", role="Backend Engineer")]
    notion.blocks.children.list.return_value = {"results": [
        {"type": "heading_2", "heading_2": {"rich_text": [{"plain_text": "Overview"}]}},
        {"type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Builds APIs"}]}},
        {"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": [{"plain_text": "Python"}]}},
    ]}
    out = server.get_job_details(company="Acme")
    assert "## 🏢 Job Details for Acme - Backend Engineer" in out
    assert "### Overview" in out and "Builds APIs" in out and "* Python" in out


# --- Discovery inbox ---------------------------------------------------------


def test_list_discovered_jobs_uses_status_type_filter(notion):
    notion.rows[DISCOVERY_DB] = [
        make_page("d1", "Acme", role="Backend Engineer", status="New", status_type="status",
                  url="https://acme.test/1", notes="Source: Jobicy API. Score: 7."),
        make_page("d2", "Globex", status="Dismissed", status_type="status"),
    ]
    out = server.list_discovered_jobs(status_filter="New")
    assert notion.queries[-1]["filter"] == {"property": "Status", "status": {"equals": "New"}}
    assert "| **Acme** | Backend Engineer | - | [Apply / Link](https://acme.test/1) | Source: Jobicy API" in out
    assert "Globex" not in out


def test_update_discovered_job_status(notion):
    notion.rows[DISCOVERY_DB] = [
        make_page("d1", "Acme", role="Frontend Engineer"),
        make_page("d2", "Acme", role="Backend Engineer"),
    ]
    server.update_discovered_job_status(company="Acme", new_status="Approved", role="Backend")
    assert notion.pages.update.call_args.kwargs == {
        "page_id": "d2", "properties": {"Status": {"status": {"name": "Approved"}}},
    }


def test_delete_discovered_job_archives_page(notion):
    notion.rows[DISCOVERY_DB] = [make_page("d1", "Acme", role="Backend Engineer")]
    result = server.delete_discovered_job(company="Acme")
    notion.pages.update.assert_called_once_with(page_id="d1", archived=True)
    assert "Acme" in result and "Backend Engineer" in result


def test_delete_discovered_job_refuses_ambiguous_match(notion):
    notion.rows[DISCOVERY_DB] = [make_page("d1", "Acme", role="A"), make_page("d2", "Acme", role="B")]
    assert server.delete_discovered_job(company="Acme").startswith("⚠️ Multiple entries")
    notion.pages.update.assert_not_called()


def test_clean_dismissed_archives_only_dismissed(notion):
    notion.rows[DISCOVERY_DB] = [
        make_page("d1", "Acme", status="Dismissed", status_type="status"),
        make_page("d2", "Globex", status="New", status_type="status"),
        make_page("d3", "Initech", status="Dismissed", status_type="status"),
    ]
    result = server.clean_dismissed_discovered_jobs()
    archived = [c.kwargs["page_id"] for c in notion.pages.update.call_args_list]
    assert archived == ["d1", "d3"]
    assert result.startswith("🗑️ Cleaned 2 dismissed job(s)")


@pytest.mark.parametrize("tool", [server.list_discovered_jobs, server.clean_dismissed_discovered_jobs])
def test_discovery_tools_need_discovery_db(notion, monkeypatch, tool):
    monkeypatch.setenv("NOTION_DISCOVERED_JOBS_DB_ID", "")
    monkeypatch.setattr(server, "NOTION_DISCOVERED_JOBS_DB_ID", "")
    assert "NOTION_DISCOVERED_JOBS_DB_ID is not set" in tool()


# --- insights ----------------------------------------------------------------


def test_insights_counts_statuses_and_flags_stale(notion):
    notion.rows[TRACKER_DB] = [
        make_page("p1", "Acme", role="Backend Engineer", status="Applied", date="2020-01-01"),
        make_page("p2", "Globex", role="ML Engineer", status="Interview", date="2020-01-02"),
        make_page("p3", "Initech", role="Backend Engineer", status="Rejected", date="2020-02-01"),
    ]
    out = server.get_application_insights()
    assert "- **Total Tracked:** 3" in out
    assert "- **Rejections:** 1" in out
    assert "- **January 2020:** 2 applications" in out
    assert "- **Backend:** 2 (67%)" in out
    assert "- **AI / Machine Learning:** 1 (33%)" in out
    stale = out.split("Stale Applications")[1]
    assert "**Acme**" in stale and "Globex" not in stale  # only "Applied" counts as waiting


# --- run_job_scout -----------------------------------------------------------


def test_run_job_scout_builds_command(monkeypatch, tmp_path):
    (tmp_path / "scout.py").write_text("")
    monkeypatch.setenv("SCOUT_PROJECT_PATH", str(tmp_path))
    calls = []

    class Done:
        returncode = 0
        stdout = "Found 2 new matching postings"
        stderr = ""

    def fake_run(cmd, **kwargs):
        calls.append((cmd, kwargs))
        return Done()

    monkeypatch.setattr("subprocess.run", fake_run)
    out = server.run_job_scout(freshness="week", category="all", profile_path="/p/profile.yaml")

    cmd, kwargs = calls[0]
    assert cmd[1:] == [str(tmp_path / "scout.py"), "--fresh", "week", "--category", "all", "--push-notion",
                       "--profile", "/p/profile.yaml"]
    assert kwargs["cwd"] == str(tmp_path)
    assert out.startswith("✅ Job Scout executed successfully!")


def test_run_job_scout_reports_missing_scout(monkeypatch, tmp_path):
    monkeypatch.setenv("SCOUT_PROJECT_PATH", str(tmp_path))
    assert server.run_job_scout().startswith("❌ scout.py not found")


# --- review fixes ------------------------------------------------------------


def test_track_update_keeps_the_original_applied_date(notion):
    notion.rows[TRACKER_DB] = [make_page("p1", "Acme", role="Engineer", date="2026-11-01")]
    server.track_job_application(company="Acme", role="Engineer", status="Interview")
    assert "Applied Date" not in notion.pages.update.call_args.kwargs["properties"]


def test_track_update_sets_an_explicit_applied_date(notion):
    notion.rows[TRACKER_DB] = [make_page("p1", "Acme", role="Engineer", date="2026-11-01")]
    server.track_job_application(company="Acme", role="Engineer", applied_date="2026-11-05")
    props = notion.pages.update.call_args.kwargs["properties"]
    assert props["Applied Date"] == {"date": {"start": "2026-11-05"}}


def test_long_job_description_is_kept_whole_and_sent_in_batches(notion):
    jd = "\n".join(f"Line {i}" for i in range(250))
    server.track_job_application(company="Acme", role="Engineer", job_description=jd)
    created = notion.pages.create.call_args.kwargs["children"]
    appended = [c.kwargs["children"] for c in notion.blocks.children.append.call_args_list]
    assert len(created) == 100 and all(len(batch) <= 100 for batch in appended)
    texts = [b["paragraph"]["rich_text"][0]["text"]["content"]
             for b in created + [b for batch in appended for b in batch] if b["type"] == "paragraph"]
    assert "Line 0" in texts and "Line 249" in texts


@pytest.mark.parametrize("role, domain", [
    ("HTML Developer", "Software Engineering"),
    ("Retail Backend Engineer", "Backend"),
    ("AI/ML Engineer", "AI / Machine Learning"),
    ("Rapid Prototyper", "Software Engineering"),
])
def test_infer_domain_matches_short_acronyms_as_words(role, domain):
    assert server.infer_domain(role) == domain


def test_update_discovered_refuses_without_role_when_ambiguous(notion):
    notion.rows[DISCOVERY_DB] = [make_page("d1", "Acme", role="Frontend"), make_page("d2", "Acme", role="Backend")]
    assert server.update_discovered_job_status(company="Acme", new_status="Approved").startswith("⚠️")
    notion.pages.update.assert_not_called()


def test_update_discovered_refuses_a_role_that_matches_none(notion):
    notion.rows[DISCOVERY_DB] = [make_page("d1", "Acme", role="Frontend"), make_page("d2", "Acme", role="Backend")]
    assert server.update_discovered_job_status(company="Acme", new_status="Approved", role="Data").startswith("❌")
    notion.pages.update.assert_not_called()


def test_update_discovered_prefers_the_exact_role(notion):
    notion.rows[DISCOVERY_DB] = [
        make_page("d1", "Acme", role="Backend Engineer"),
        make_page("d2", "Acme", role="Senior Backend Engineer"),
    ]
    server.update_discovered_job_status(company="Acme", new_status="Approved", role="backend engineer")
    assert notion.pages.update.call_args.kwargs["page_id"] == "d1"


def test_delete_discovered_refuses_a_single_lead_with_another_role(notion):
    notion.rows[DISCOVERY_DB] = [make_page("d1", "Acme", role="Frontend")]
    assert server.delete_discovered_job(company="Acme", role="Backend").startswith("❌")
    notion.pages.update.assert_not_called()


def test_update_discovered_prefers_the_exact_company(notion):
    notion.rows[DISCOVERY_DB] = [
        make_page("d1", "Acme", role="Backend Engineer"),
        make_page("d2", "Acme Labs", role="Engineer"),
    ]
    server.update_discovered_job_status(company="Acme", new_status="Approved", role="Engineer")
    assert notion.pages.update.call_args.kwargs["page_id"] == "d1"


def test_delete_discovered_refuses_several_partial_company_matches(notion):
    notion.rows[DISCOVERY_DB] = [make_page("d1", "Acme Labs", role="A"), make_page("d2", "Acme Corp", role="A")]
    assert server.delete_discovered_job(company="Acme", role="A").startswith("⚠️")
    notion.pages.update.assert_not_called()
