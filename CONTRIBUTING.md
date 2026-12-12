# Contributing

Thanks for helping improve the Autonomous Career Suite. Bug reports, new job sources, docs fixes and small cleanups are all welcome.

## How the code is organised

Everything lives in this one repository. The code is split into four modules, each in its own folder with its own `requirements.txt`, tests and `.venv`:

| Folder | What it does |
| :--- | :--- |
| `job-discovery-inbox/` | Scout: searches ATS boards, scores postings against `profile.yaml`, pushes matches to Notion |
| `career-dashboard-gui/` | Career Cockpit desktop app (CustomTkinter) |
| `notion-tracker-mcp/` | MCP server for Claude Desktop and Cursor |
| `overleaf-cv-agent/` | Compiles a tailored LaTeX CV on Overleaf or locally (optional) |

The top level holds the installer (`install.py`, `install.sh`, `install.ps1`), the shared `.env.example`, the setup script in `scripts/` and the docs.

Every change, to a module or to the top level, is one pull request here. A change that touches two modules goes in the same pull request. The modules used to be separate repositories; those are archived and their full history is in this repository (`git log -- job-discovery-inbox/` shows it).

## Development setup

You need Python 3.10 or newer and git.

```bash
git clone https://github.com/AhmedKhalifa3/autonomous-career-suite.git
cd autonomous-career-suite
./install.sh            # Windows: powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer creates a separate `.venv` in each module. Activate the one for the module you work on:

```bash
cd job-discovery-inbox
source .venv/bin/activate      # Windows: .venv\Scripts\activate
```

To send a change, fork this repository on GitHub, then push a branch to your fork:

```bash
git remote add fork https://github.com/<you>/autonomous-career-suite.git
git checkout -b my-change
# ...edit, commit...
git push fork my-change
```

For Notion, use a **test workspace or test databases**, never your real job search. [docs/NOTION_SETUP.md](docs/NOTION_SETUP.md) explains how to create them in a minute with `scripts/create_notion_databases.py`.

## Before you open a pull request

- Keep the change focused: one fix or feature per PR.
- Run the linter and tests of each module you touched, and add a test for new logic where you can:

  ```bash
  cd job-discovery-inbox
  pip install -r requirements-dev.txt   # inside the module's .venv
  ruff check .
  python -m pytest -q
  ```

  CI runs the same checks for every module, plus the installer on macOS, Windows and Linux.
- Check it still works on the OSes you can reach. The suite supports macOS, Windows and Linux, so use `pathlib` / `os.path` rather than hard-coded `/` paths, and open files with `encoding="utf-8"`.
- If you change which Notion properties a module reads or writes, update [docs/NOTION_SETUP.md](docs/NOTION_SETUP.md) and `scripts/create_notion_databases.py` in the same change.
- Update the README when behaviour or setup changes.

## Never commit secrets

`.env`, `profile.yaml` and the Overleaf session cookie are personal. They are in `.gitignore`; keep them out of commits, screenshots, logs and issue reports. If you paste output into an issue, remove API keys, database IDs and cookies first.

If you find a security problem, please don't open a public issue. Use GitHub's **Report a vulnerability** button on the Security tab instead.

## Adding a job source

The scout lives in `job-discovery-inbox/scout.py`; `fetch_arbeitnow_jobs()` is a short example to copy. A new source should return postings with the same fields the existing ones produce (`company`, `role`, `url`, `location`, `snippet`, `source`) so scoring and the Notion sync work unchanged. Respect the site's terms of use and rate limits.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
