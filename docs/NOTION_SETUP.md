# Notion setup

The suite keeps everything in two Notion databases:

| Database | What goes in it | `.env` variable |
| :--- | :--- | :--- |
| **Job Discovery Inbox** | Every posting the scout finds. You triage each one to `Approved` or `Dismissed`. | `NOTION_DISCOVERED_JOBS_DB_ID` |
| **Job Applications** | The roles you actually pursue, from `Wishlist` to `Offer` or `Rejected`. | `NOTION_JOB_TRACKER_DB_ID` |

Setup takes about five minutes:

1. [Create a Notion integration](#1-create-a-notion-integration) and copy its token.
2. [Create the two databases](#2-create-the-two-databases), with the script or by hand.
3. [Share them with the integration](#3-share-the-databases-with-the-integration).
4. [Put the IDs in `.env`](#4-put-the-ids-in-env) and [check the connection](#5-check-the-connection).

---

## 1. Create a Notion integration

1. Open [notion.so/profile/integrations](https://www.notion.so/profile/integrations) and click **New integration**.
2. Name it, for example `Career Suite`, pick your workspace, and leave the type as **Internal**.
3. Under **Capabilities**, keep **Read content**, **Update content** and **Insert content** on.
4. Save, then copy the **Internal Integration Secret** (it starts with `ntn_` or `secret_`).
5. Put it in the `.env` file at the root of the suite:

   ```env
   NOTION_API_KEY=ntn_your_secret_here
   ```

## 2. Create the two databases

### Option A: run the setup script (recommended)

1. In Notion, create an empty page to hold the databases, for example `Job Search`.
2. Share that page with your integration: page menu **`•••`** > **Connections** > pick your integration.
3. Copy the page's link (**Share** > **Copy link**) and run, from the suite root:

   ```bash
   python3 scripts/create_notion_databases.py --parent "https://www.notion.so/your-workspace/Job-Search-1a2b3c..."
   ```

   On Windows use `py -3` instead of `python3`.

The script needs only Python 3.10+ (no extra packages). It creates both databases with every property listed below and prints the two `.env` lines to paste. Because they live inside the page you shared, they are already connected to your integration, so you can skip step 3.

### Option B: create them by hand

Create two full-page **table** databases and give them exactly these properties. The modules find properties by **name keywords and type**, so keep the names (or see [How properties are matched](#how-properties-are-matched) before renaming anything).

#### Job Discovery Inbox

| Property | Type | Options / notes | Written by |
| :--- | :--- | :--- | :--- |
| `Company` | Title | Company name | scout |
| `Role` | Text | Job title | scout |
| `Job URL` | URL | Link to the posting. Also used to skip duplicates. | scout |
| `Status` | Select | `New`, `Approved`, `Dismissed`, `Applied`, `Moved to Pipeline` | scout sets `New`; cockpit and MCP change it |
| `Location` | Text | City, country or `Remote` | scout |
| `Category` | Select | Filled from the scout's search category, for example `Backend` | scout |
| `Score` | Number | Match score from 0 to 10. The cockpit's score filters need a Number. | scout |
| `Date Found` | Date | Day the scout found the posting | scout |
| `Notes` | Text | Source, score and a snippet of the description | scout |

#### Job Applications

| Property | Type | Options / notes | Written by |
| :--- | :--- | :--- | :--- |
| `Company` | Title | Company name | cockpit, MCP |
| `Role` | Text | Job title. Must be Text, not Select. | cockpit, MCP |
| `Job URL` | URL | Link to the posting | cockpit, MCP |
| `Status` | **Select** | `Wishlist`, `Applied`, `Screening`, `Interview`, `Offer`, `Rejected` | cockpit, MCP |
| `Date Applied` | Date | Day you applied | cockpit, MCP |
| `Location` | Text | Must be Text, not Select. | cockpit, MCP |
| `Priority` | Select | `High`, `Medium`, `Low`. **Required by the cockpit**, which writes to a property named exactly `Priority`. | cockpit, MCP |
| `Domain` | Select | Filled from the role title, for example `AI / Machine Learning` or `Data Engineering` | MCP |
| `Contact` | Text | Recruiter or referral. The cockpit reads a property named exactly `Contact`. | MCP |
| `Next follow-up` | Date | When to chase. The cockpit reads a property named exactly `Next follow-up`. | MCP |
| `CV` | Files & media | The tailored CV PDF | MCP, CV agent |
| `Notes` | Text | Short notes. Longer notes and the full job description go in the page body. | cockpit, MCP |

> [!IMPORTANT]
> In **Job Applications**, `Status` must be a **Select** property, not Notion's built-in **Status** type. The MCP server writes it as a select, and Notion rejects that write on a Status property. The Discovery Inbox accepts either type, but Select is simpler: Notion adds missing Select options on its own, while Status options have to exist beforehand.

## 3. Share the databases with the integration

Skip this if you used the script. Otherwise, on **each** database page: **`•••`** > **Connections** > pick your integration.

Without this, every API call fails with `404 Could not find database` even though the ID is right.

## 4. Put the IDs in `.env`

The database ID is the 32-character string in the database's link, before `?v=`:

```text
https://www.notion.so/your-workspace/1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d?v=...
                                     └──────────── database ID ────────┘
```

Add both IDs to the `.env` at the suite root (every module reads it):

```env
NOTION_API_KEY=ntn_your_secret_here
NOTION_DISCOVERED_JOBS_DB_ID=1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d
NOTION_JOB_TRACKER_DB_ID=6d5c4b3a2f1e0d9c8b7a6f5e4d3c2b1a
```

If you use Claude Desktop or Cursor, put the same three values in the `env` block of the MCP config the installer printed.

## 5. Check the connection

- **From Claude or Cursor:** ask *"Verify my Notion connection"*. The `verify_notion_connection` tool checks the Job Applications database and lists the properties it matched. Then ask *"List my discovered jobs"* to check the inbox.
- **From the cockpit:** open **Career Cockpit** and click **Refresh All Notion Data**. Both tabs should load without errors.
- **From the scout:** run `python scout.py --fresh 24h` in `job-discovery-inbox`. New postings appear in the Discovery Inbox with status `New`.

---

## How properties are matched

None of the modules hard-code your column names, except the three cockpit ones noted above. Each one reads the database schema and picks properties by type and by a keyword in the name (case does not matter):

| Field | Type | Name must contain |
| :--- | :--- | :--- |
| Company | Title | anything (the title column) |
| Role | Text | `role`, `position`, `title` or `job` |
| Job URL | URL | anything for the MCP server and cockpit; `url` or `link` for the scout |
| Status | Select or Status | `status`, `stage` or `state` |
| Date | Date | `date`, `applied` or `created`, and not `follow` or `next` |
| Next follow-up | Date | `follow` or `next` |
| Location | Text | `location` or `place` |
| Score (inbox) | Number | `score` |
| Category (inbox) | Select or Text | `category` |
| Priority (tracker) | Select | `priority` |
| Domain (tracker) | Select | `domain`, `field`, `track` or `category` |
| Contact (tracker) | Text | `contact`, `recruiter` or `person` |
| CV (tracker) | Files & media | anything, or `cv` / `resume` in the name |
| Notes | Text | `note` |

Two things follow from this:

- **Extra columns are fine** as long as their names don't contain one of these keywords. A Text column called `Job Type`, for example, could be picked up as the role or location.
- **One date column per database is safest for the cockpit.** In Job Applications the cockpit uses the first date column Notion returns, which can be `Next follow-up` instead of `Date Applied`. The MCP server always tells them apart.

## Troubleshooting

| Symptom | Fix |
| :--- | :--- |
| `404 Could not find database` | Share the database (or its parent page) with your integration, step 3. |
| `401 Unauthorized` | `NOTION_API_KEY` is wrong or was regenerated. Copy it again from the integration page. |
| `Status is expected to be status` | Job Applications' `Status` is a Status property. Change its type to Select. |
| Promote to Applications fails in the cockpit | Job Applications has no `Priority` Select property. Add it. |
| Scout finds jobs but nothing reaches Notion | Check `NOTION_DISCOVERED_JOBS_DB_ID` and that the inbox is shared with the integration. If that variable is empty, the scout writes to the Job Applications database instead. |
| The scout adds the same posting twice | The inbox needs a URL property whose name contains `url` or `link`; the scout uses it to skip postings it has already pushed. |
| Score filter in the cockpit shows nothing | `Score` must be a Number property. |
