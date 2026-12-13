"""Shared fixtures. Every test runs offline: no network, no Notion, no real files."""

import pytest

import posting_check
import scout


@pytest.fixture(autouse=True)
def _isolate(monkeypatch, tmp_path):
    # Never talk to a real Notion workspace, whatever the developer's .env says.
    for var in ("NOTION_API_KEY", "NOTION_DISCOVERED_JOBS_DB_ID", "NOTION_JOB_TRACKER_DB_ID"):
        monkeypatch.delenv(var, raising=False)
    # run_scout writes seen_jobs.json and discovered_jobs.* to the working directory.
    monkeypatch.chdir(tmp_path)
    scout._PAGE_CACHE.clear()
    posting_check.clear_cache()


@pytest.fixture
def profile():
    """A small, fixed profile so scores don't move when profile.example.yaml changes."""
    return {
        "target_roles": ["Backend Engineer", "Software Engineer"],
        "skills": ["Python", "Docker", "PostgreSQL"],
        "contract_types": ["Junior", "Working Student"],
        "locations": ["Remote", "Germany", "Nürnberg"],
        "target_companies": ["jobs.siemens.com", "Celonis"],
        "excluded_language_requirements": ["German"],
        "negative_keywords": ["principal", "8+ years", "sales"],
        "negative_title_keywords": ["senior", "lead", "manager"],
        "ats_platforms": ["greenhouse", "lever", "personio"],
        "allowed_domains": [],
        "blocked_domains": [],
        "custom_queries": [],
    }


@pytest.fixture
def scorer(profile):
    return scout.ProfileScorer(profile)
