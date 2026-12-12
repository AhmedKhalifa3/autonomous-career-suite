#!/usr/bin/env python3
"""Create the two Notion databases the Autonomous Career Suite needs.

Usage:
    python scripts/create_notion_databases.py --parent <notion-page-url-or-id>

The parent page must already be shared with your Notion integration
(page menu "..." > Connections > your integration). The script reads
NOTION_API_KEY from the environment or from the suite's .env file, creates
"Job Discovery Inbox" and "Job Applications" with every property the
modules expect, and prints the two database IDs to paste into .env.

Only the Python standard library is used, so any Python 3.10+ can run it.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

NOTION_VERSION = "2022-06-28"
API = "https://api.notion.com/v1"
SUITE_ROOT = Path(__file__).resolve().parent.parent


def _options(*names_and_colors: tuple[str, str]) -> dict:
    return {"select": {"options": [{"name": n, "color": c} for n, c in names_and_colors]}}


# Property names are matched by keyword in the code (see docs/NOTION_SETUP.md),
# so keep these names unless you know which keyword each module looks for.
DISCOVERY_PROPERTIES: dict = {
    "Company": {"title": {}},
    "Role": {"rich_text": {}},
    "Job URL": {"url": {}},
    "Status": _options(
        ("New", "blue"),
        ("Approved", "green"),
        ("Dismissed", "red"),
        ("Applied", "purple"),
        ("Moved to Pipeline", "gray"),
    ),
    "Location": {"rich_text": {}},
    "Category": {"select": {"options": []}},
    "Score": {"number": {"format": "number"}},
    "Date Found": {"date": {}},
    "Notes": {"rich_text": {}},
}

APPLICATIONS_PROPERTIES: dict = {
    "Company": {"title": {}},
    "Role": {"rich_text": {}},
    "Job URL": {"url": {}},
    "Status": _options(
        ("Wishlist", "gray"),
        ("Applied", "blue"),
        ("Screening", "yellow"),
        ("Interview", "purple"),
        ("Offer", "green"),
        ("Rejected", "red"),
    ),
    "Date Applied": {"date": {}},
    "Location": {"rich_text": {}},
    "Priority": _options(("High", "red"), ("Medium", "yellow"), ("Low", "gray")),
    "Domain": {"select": {"options": []}},
    "Contact": {"rich_text": {}},
    "Next follow-up": {"date": {}},
    "CV": {"files": {}},
    "Notes": {"rich_text": {}},
}


def load_api_key() -> str:
    key = os.getenv("NOTION_API_KEY", "").strip()
    env_file = SUITE_ROOT / ".env"
    if not key and env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("NOTION_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not key or "your_notion" in key:
        sys.exit("NOTION_API_KEY is not set. Add it to .env or export it first.")
    return key


def parse_page_id(value: str) -> str:
    """Accepts a raw ID or a Notion URL and returns the 32-character page ID."""
    # The ID is the last 32 hex characters of the URL's last path segment,
    # with or without dashes: ".../My-Page-1a2b...?pvs=4" or a bare UUID.
    segment = value.strip().split("?")[0].split("#")[0].rstrip("/").split("/")[-1]
    page_id = segment.replace("-", "")[-32:]
    if not re.fullmatch(r"[0-9a-fA-F]{32}", page_id):
        sys.exit(f"Could not find a Notion page ID in: {value}")
    return page_id.lower()


def create_database(api_key: str, parent_id: str, title: str, properties: dict) -> str:
    body = {
        "parent": {"type": "page_id", "page_id": parent_id},
        "title": [{"type": "text", "text": {"content": title}}],
        "properties": properties,
    }
    req = urllib.request.Request(
        f"{API}/databases",
        data=json.dumps(body).encode("utf-8"),
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            return json.loads(res.read())["id"].replace("-", "")
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")
        hint = ""
        if e.code == 404:
            hint = "\nShare the parent page with your integration: page menu '...' > Connections."
        sys.exit(f"Notion returned {e.code} while creating '{title}': {detail}{hint}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--parent", required=True, help="URL or ID of the Notion page to create the databases in")
    args = parser.parse_args()

    api_key = load_api_key()
    parent_id = parse_page_id(args.parent)

    discovery_id = create_database(api_key, parent_id, "Job Discovery Inbox", DISCOVERY_PROPERTIES)
    print(f"Created 'Job Discovery Inbox': {discovery_id}")
    tracker_id = create_database(api_key, parent_id, "Job Applications", APPLICATIONS_PROPERTIES)
    print(f"Created 'Job Applications':    {tracker_id}")

    print("\nAdd these lines to your .env:\n")
    print(f"NOTION_DISCOVERED_JOBS_DB_ID={discovery_id}")
    print(f"NOTION_JOB_TRACKER_DB_ID={tracker_id}")


if __name__ == "__main__":
    main()
