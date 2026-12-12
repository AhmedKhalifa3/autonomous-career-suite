## What does this change?

<!-- One or two sentences. Link the issue it fixes, for example "Fixes #12". -->

## Which part does it touch?

- [ ] `job-discovery-inbox/`
- [ ] `career-dashboard-gui/`
- [ ] `notion-tracker-mcp/`
- [ ] `overleaf-cv-agent/`
- [ ] Installer or other top-level files
- [ ] Docs only

## How did you test it?

<!-- Commands you ran and on which OS (macOS / Windows / Linux), plus Python version. -->

## Checklist

- [ ] `ruff check .` and `python -m pytest -q` pass in each module I touched
- [ ] No API keys, Notion database IDs, cookies or personal data in the diff, screenshots or logs
- [ ] README or docs updated if setup or behaviour changed
- [ ] `docs/NOTION_SETUP.md` and `scripts/create_notion_databases.py` updated if Notion properties changed
