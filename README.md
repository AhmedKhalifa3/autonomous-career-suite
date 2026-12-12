# 🚀 Autonomous Career Suite

> **An end-to-end, AI-powered autonomous job discovery, triage, resume tailoring, and application tracking pipeline.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10+-3776AB.svg?logo=python&logoColor=white)](https://python.org)
[![CustomTkinter GUI](https://img.shields.io/badge/UI-CustomTkinter-blueviolet.svg)](https://github.com/TomSchimansky/CustomTkinter)
[![FastMCP](https://img.shields.io/badge/Protocol-FastMCP-4B32C3.svg)](https://github.com/jlowin/fastmcp)
[![Notion API](https://img.shields.io/badge/Integration-Notion%20API-000000.svg?logo=notion&logoColor=white)](https://developers.notion.com)
[![Claude & Cursor](https://img.shields.io/badge/AI%20Clients-Claude%20%7C%20Cursor-D97706.svg?logo=anthropic&logoColor=white)](https://claude.ai)

**In short:** a scout searches company career pages and ATS boards (Personio, Greenhouse, Lever, Ashby, plus a few job APIs) for roles that match your profile, scores each one, and drops the matches into a Notion inbox. You triage them in a desktop app or by chatting with Claude or Cursor, track the ones you pursue in a second Notion database, and can have a tailored one-page CV compiled for each application.

**You need:** Python 3.10+, git, a free Notion account, and optionally Claude Desktop or Cursor for the chat workflow. CV tailoring is optional too: compile on Overleaf, on your own computer with a TeX engine, or turn it off (see [`CV_BACKEND`](#cv-generation-optional)).

---

## 🌟 The Vision

Landing high-impact software engineering roles requires speed, personalization, and meticulous tracking. Most candidates burn out manually scraping job boards, copy-pasting resumes, and losing track of applications.

The **Autonomous Career Suite** completely automates this lifecycle by linking four decoupled, production-grade microservices into an intelligent closed-loop agent pipeline:

```text
┌────────────────────────────────────────────────────────────────────────┐
│  1. JOB DISCOVERY INBOX (Scraper & Dynamic Scorer)                     │
│  • Precision ATS search dorks (Personio, Greenhouse, Lever, Ashby)     │
│  • Profile-driven scoring engine (profile.yaml)                        │
│  • Zero-duplicate persistent cache (seen_jobs.json)                    │
└───────────────────────────────────┬────────────────────────────────────┘
                                    │ Pushes matching leads as 'New'
                                    ▼
┌────────────────────────────────────────────────────────────────────────┐
│  NOTION DUAL-DATABASE BACKBONE                                         │
│  • Database 1: Job Discovery Inbox (Triage & Match Fit)                │
│  • Database 2: Active Applications Tracker (Stages, Dates, Resumes)    │
└──────────────────┬──────────────────────────────────┬──────────────────┘
                   │ Synchronized                     │ MCP Protocol
                   ▼                                  ▼
┌──────────────────────────────────────┐ ┌───────────────────────────────┐
│  2. CAREER COCKPIT GUI               │ │  3. NOTION TRACKER MCP        │
│  (Desktop Mission Control)           │ │  (Claude / Cursor Integration)│
│  • CustomTkinter dark-mode desktop app│ │  • FastMCP server interface  │
│  • Sub-25ms debounced search & filter│ │  • Interactive AI triage tool │
│  • 1-Click Notion promotion & triage │ │  • Run scout & inspect leads  │
│  • Embedded scout runner & live logs │ │                               │
└──────────────────┬───────────────────┘ └───────────────┬───────────────┘
                   │                                     │ Trigger CV tailoring
                   └──────────────────┬──────────────────┘
                                      ▼
┌────────────────────────────────────────────────────────────────────────┐
│  4. OVERLEAF CV AGENT (optional CV compiler)                           │
│  • Deep JD keyword & skill analysis                                    │
│  • LaTeX compile on Overleaf or locally (CV_BACKEND)                   │
│  • Attaches tailored 1-page PDF to Notion & logs status 'Applied'      │
└────────────────────────────────────────────────────────────────────────┘
```

---

## 📦 The 4 Pillars

| Component | Folder | Description | Key Technologies |
| :--- | :--- | :--- | :--- |
| **1. Job Discovery Inbox** | [`job-discovery-inbox/`](job-discovery-inbox) | Autonomous ATS scraper & dynamic scoring engine scanning unlisted job boards and ATS APIs. | `Python`, `ddgs`, `PyYAML`, `requests`, `Notion API` |
| **2. Career Cockpit GUI** | [`career-dashboard-gui/`](career-dashboard-gui) | Native desktop mission control for rapid manual lead triage, one-click promotion, live scout runs, and profile editing. | `Python`, `CustomTkinter`, `notion-client`, `Dark Theme` |
| **3. Notion Tracker MCP** | [`notion-tracker-mcp/`](notion-tracker-mcp) | Model Context Protocol server exposing Notion databases to Claude Desktop & Cursor with full job description body archiving. | `Python`, `FastMCP`, `notion-client`, `mcp` |
| **4. Overleaf CV Agent** | [`overleaf-cv-agent/`](overleaf-cv-agent) | Compiles tailored 1-page LaTeX resumes on Overleaf or locally with a TeX engine (`CV_BACKEND`). | `Python`, `httpx`, `BeautifulSoup4`, `LaTeX`, `CLSI` |

---

## 📸 Screenshots

<!--
  Screenshots to add (save under docs/images/ and uncomment the lines below):
  1. docs/images/cockpit-inbox.png        Career Cockpit, Discovery Inbox tab with a few scored leads
  2. docs/images/cockpit-applications.png Career Cockpit, Active Applications tab
  3. docs/images/claude-triage.png        Claude Desktop listing discovered jobs through the MCP server
  4. docs/images/scout-demo.gif           A short GIF of a scout run streaming into the cockpit console
  Blur or use test data: no real company contacts, API keys or database IDs.

![Career Cockpit: Discovery Inbox](docs/images/cockpit-inbox.png)
![Career Cockpit: Active Applications](docs/images/cockpit-applications.png)
![Triage in Claude Desktop](docs/images/claude-triage.png)
-->

*Screenshots coming soon.*

---

## ⚡ Quickstart

Works on **macOS, Windows, and Linux**. You need **Python 3.10 or newer** and **git**.

| OS | Get Python 3.10+ |
| :--- | :--- |
| macOS | `brew install python@3.12 python-tk@3.12`, or the installer from [python.org](https://www.python.org/downloads/). The Python 3.9 that ships with macOS is too old. |
| Windows | `winget install Python.Python.3.12`, or the installer from [python.org](https://www.python.org/downloads/). |
| Ubuntu / Debian | `sudo apt install python3 python3-venv python3-tk` |

### 1. Install (one command)

**macOS / Linux**

```bash
git clone https://github.com/AhmedKhalifa3/autonomous-career-suite.git && cd autonomous-career-suite && ./install.sh
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/AhmedKhalifa3/autonomous-career-suite.git; cd autonomous-career-suite; powershell -ExecutionPolicy Bypass -File .\install.ps1
```

The installer:

1. Finds a Python 3.10+ on your machine (set `PYTHON=/path/to/python` to pick one yourself).
2. Checks that the 4 module folders are present.
3. Creates a separate `.venv` in each module and installs its requirements. A `.venv` built with an older Python is rebuilt automatically.
4. Creates `.env` and `job-discovery-inbox/profile.yaml` from their templates (existing files are never overwritten).
5. Adds a **Career Cockpit** launcher: an app in `~/Applications` on macOS, a Start Menu shortcut on Windows, an app-menu entry on Linux.
6. Prints the Claude Desktop / Cursor MCP config with the correct paths for your machine.

It is safe to run again at any time, for example after `git pull`. Options:

```bash
./install.sh --only job-discovery-inbox notion-tracker-mcp   # set up some modules only
./install.sh --no-launcher                                   # skip the desktop launcher
./install.sh --recreate                                      # rebuild every .venv from scratch
```

(`quickstart.sh` still works and runs `install.sh`.)

### Updating from a submodule checkout

Until December 2026 the four modules were separate repositories pulled in as git submodules. They now live directly in this repository, with their full history. `git pull` can't turn an old submodule checkout into the new layout, so make a fresh clone instead:

```bash
mv autonomous-career-suite autonomous-career-suite-old
git clone https://github.com/AhmedKhalifa3/autonomous-career-suite.git
cp autonomous-career-suite-old/.env autonomous-career-suite/
cp autonomous-career-suite-old/job-discovery-inbox/profile.yaml autonomous-career-suite/job-discovery-inbox/
cd autonomous-career-suite && ./install.sh
```

Copy any other personal files from the module folders the same way, such as `overleaf-cv-agent/cv.tex`, or `seen_jobs.json` and `discovered_jobs.json` in `job-discovery-inbox/`. If you clone to the same path as before, the MCP paths in your Claude Desktop config stay the same. Otherwise, replace them with the block the installer prints. Delete the old folder once everything works.

---

### 2. Set up Notion

The suite stores leads and applications in two Notion databases. Create a Notion integration, then let the setup script build both databases with every property the modules expect:

```bash
python3 scripts/create_notion_databases.py --parent "<link to an empty Notion page shared with your integration>"
```

**[docs/NOTION_SETUP.md](docs/NOTION_SETUP.md)** walks through it step by step, lists every property if you would rather create the databases by hand, and covers the common errors.

---

### 3. Configure Environment Variables

Fill in your credentials in the `.env` file the installer created at the suite root. Every module reads it.

* **`NOTION_API_KEY`**: Your Notion integration internal token.
* **`NOTION_JOB_TRACKER_DB_ID`**: Job Applications database ID (the setup script prints it).
* **`NOTION_DISCOVERED_JOBS_DB_ID`**: Job Discovery Inbox database ID (the setup script prints it).
* **`CV_BACKEND`**: Where tailored CVs are compiled: `overleaf` (default), `local` or `none`. See below.
* **`OVERLEAF_PROJECT_ID`**: Your Overleaf resume project ID (only with `CV_BACKEND=overleaf`).
* **`OVERLEAF_SESSION`**: Your Overleaf `overleaf_session2` browser cookie (only with `CV_BACKEND=overleaf`).

#### CV generation (optional)

| `CV_BACKEND` | What happens |
|---|---|
| `overleaf` | The CV compiles on Overleaf. Needs the two Overleaf values above; the cookie expires now and then. |
| `local` | The CV compiles on this computer, with no Overleaf account. Needs a TeX engine: `brew install --cask basictex` then `sudo tlmgr install enumitem titlesec` (macOS), `winget install MiKTeX.MiKTeX` (Windows), `sudo apt install texlive-latex-extra` (Linux). Run the installer again afterwards and it confirms the engine was found. |
| `none` | No CV generation. The installer leaves the CV MCP server out of the config it prints. |

Details are in the [overleaf-cv-agent README](overleaf-cv-agent/README.md#-choose-where-cvs-compile-cv_backend).

Then tune your search in `job-discovery-inbox/profile.yaml`.

---

### Manual setup (any OS)

If you prefer to set up a module by hand:

```bash
cd job-discovery-inbox                 # or any other module
python3 -m venv .venv                  # Windows: py -3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

---

## 🖥️ Career Cockpit Desktop App

You can launch the visual triage station directly:

```bash
cd career-dashboard-gui
./run.sh        # macOS / Linux
run.bat         # Windows (or double-click it)
```

Or open **Career Cockpit** from Launchpad / Spotlight (macOS), the Start Menu (Windows), or your applications menu (Linux).

* **Sub-25ms debounced search & tag filters** across roles, companies, locations, and match scores.
* **1-Click promotion (`🚀 Move to Applications`)** to seamlessly promote leads to your tracking board.
* **Built-in Job Scout runner** with real-time streaming console logs.
* **Interactive Profile Editor (`⚙️ Profile`)** to tune keywords, seniority, and preferences without touching raw YAML files.

---

## 🤖 Claude Desktop & Cursor Integration

The installer prints this block with the real paths filled in. Add it to your Claude Desktop configuration:

* **macOS**: `~/Library/Application Support/Claude/claude_desktop_config.json`
* **Windows**: `%APPDATA%\Claude\claude_desktop_config.json` (use `.venv\\Scripts\\python.exe` as the `command`)
* **Linux**: `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "notion-job-tracker": {
      "command": "/absolute/path/to/autonomous-career-suite/notion-tracker-mcp/.venv/bin/python",
      "args": ["/absolute/path/to/autonomous-career-suite/notion-tracker-mcp/server.py"],
      "env": {
        "NOTION_API_KEY": "secret_your_notion_key",
        "NOTION_JOB_TRACKER_DB_ID": "your_applications_db_id",
        "NOTION_DISCOVERED_JOBS_DB_ID": "your_discovery_inbox_db_id"
      }
    }
  }
}
```

Now Claude Desktop and Cursor can directly execute the full discovery, triage, and application cycle in conversation!

---

## 🔄 Daily Workflow Walkthrough

Choose between rapid desktop triage or full autonomous AI conversation:

### Workflow A: Visual Desktop Cockpit
1. **Launch Cockpit:** Open `Career Cockpit` from your app menu, or run `./run.sh` (`run.bat` on Windows).
2. **Trigger Scout:** Click **`▶ Run Job Scout`** to scrape ATS boards and score new postings against `profile.yaml`.
3. **Filter & Triage:** Inspect match scores, read full descriptions, and dismiss or archive irrelevant roles.
4. **1-Click Promote:** Click **`🚀 Move to Applications`** to graduate the role to your active Kanban application tracker.

### Workflow B: Autonomous Agent (Claude / Cursor)
1. **Scout for New Roles:**
   Tell Claude:
   > *"Claude, run job scout for the past 24 hours."*  
   *`scout.py` searches Personio, Greenhouse, Lever, and Ashby, matches postings against your `profile.yaml`, and pushes approved leads directly to Notion.*

2. **Triage Fresh Leads:**
   Tell Claude:
   > *"Check my Job Discovery Inbox using `list_discovered_jobs` and show me the fresh leads."*  
   *Claude displays the table, summarizes match fit, and flags any outliers.*

3. **Dismiss or Tailor:**
   Tell Claude:
   > *"Dismiss lead #2. For lead #1, tailor my CV and compile the PDF."*  
   *The agent updates Notion status to `Dismissed` for #2, compiles a tailored PDF for #1 (on Overleaf or locally, per `CV_BACKEND`), creates an application entry, archives the full job description in the Notion page body (preventing data loss if links expire), and attaches the compiled resume.*

---

## 🤝 Contributing

Contributions are welcome, from bug reports to new job sources. Read **[CONTRIBUTING.md](CONTRIBUTING.md)** for how the four modules in this repository fit together, how to set up a dev environment, and where to send your pull request.

---

## 📄 License

This suite is open-source under the [MIT License](LICENSE).
Built with ❤️ by [Ahmed Khalifa](https://github.com/AhmedKhalifa3).
