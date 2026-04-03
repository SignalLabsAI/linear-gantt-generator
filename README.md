# Linear Gantt Generator

Fetches sprint data from Linear and generates a Gantt chart as an Excel file and/or a Notion database (with Timeline view support).

## Features

- Fetches the **current active sprint** from Linear automatically
- Groups tasks by **epic** (parent issue) with subtasks underneath
- **Derives missing dates** from estimation points (1 point = 1 day)
- **Excel output** with colored Gantt bars, frozen panes, today marker, weekend shading
- **Notion sync** with upsert — creates a database on first run, updates only changed tasks after
- **Delta sync** — only fetches issues changed since the last run (via `updatedAt` filter)

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your keys:

```env
# Required
LINEAR_API_KEY=lin_api_your_key_here

# Optional — enables Notion sync
NOTION_API_KEY=ntn_your_key_here
NOTION_PAGE_ID=your_page_id_here
```

**Linear API key**: Generate at [Linear Settings > API](https://linear.app/settings/api).

**Notion setup** (optional):
1. Create an integration at [notion.so/my-integrations](https://www.notion.so/my-integrations)
2. Share a Notion page with the integration (page menu > "Connect to" > your integration)
3. Copy the page ID from the URL (the 32-character hex string after the page title)

## Usage

```bash
# Standard run — delta sync if .last_sync exists, full sync otherwise
python main.py

# Force a full sync (ignores .last_sync)
python main.py --full
```

### What happens on each run

| Scenario | Linear fetch | Excel | Notion |
|----------|-------------|-------|--------|
| First run (no `.last_sync`) | All sprint issues | Generated | All tasks added |
| Subsequent runs | Only changed issues | Skipped | Only changed tasks updated |
| `--full` flag | All sprint issues | Generated | All tasks added/updated |

### Notion Timeline view

After the first sync, open the database in Notion:
1. Click **+** to add a view > select **Timeline**
2. Set the date property to **Date**
3. **Color by Status**: View menu (***) > Color > Status
4. **Group by Epic**: View menu (***) > Group > Epic

## Project Structure

```
linear-gantt-generator/
├── main.py              # Entry point, orchestrates sync
├── linear_client.py     # Linear GraphQL API client
├── gantt_builder.py     # Excel Gantt chart generator
├── notion_client.py     # Notion API client (upsert logic)
├── requirements.txt     # Python dependencies
├── .env.example         # Environment variable template
└── .gitignore
```

## Excel Output

The generated `gantt_output.xlsx` includes:

- **Epic rows** — bold white text on dark background
- **Subtask rows** — indented, with colored bars by status
- **Columns** — Task, Assignee, Status, Estimate, Start, End, then one column per day
- **Color coding** — green (done), blue (in progress), purple (in review), gray (todo), red (canceled)
- **Today marker** — orange-bordered column
- **Weekends** — light gray background
- **Frozen panes** — info columns stay fixed while scrolling dates

## Date Derivation

If a task is missing a start or end date but has an estimation:

- **Has due date + estimate** → `start = due - estimate days`
- **Has start date + estimate** → `end = start + estimate days`
- **Epic with no dates** → derived from min/max of its children's dates
