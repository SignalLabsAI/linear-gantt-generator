import os
import requests


NOTION_API_URL = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


def _headers():
    token = os.environ.get("NOTION_API_KEY", "")
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Notion-Version": NOTION_VERSION,
    }


def _find_existing_database(parent_page_id, title):
    """Search for an existing database by title under the parent page."""
    resp = requests.post(
        f"{NOTION_API_URL}/search",
        json={
            "query": title,
            "filter": {"value": "database", "property": "object"},
        },
        headers=_headers(),
    )
    data = resp.json()
    if resp.status_code != 200:
        return None

    for result in data.get("results", []):
        # Match by title and parent
        db_title = ""
        for t in result.get("title", []):
            db_title += t.get("plain_text", "")
        parent = result.get("parent", {})
        parent_id = parent.get("page_id", "").replace("-", "")
        if db_title == title and parent_id == parent_page_id.replace("-", ""):
            return result["id"]

    return None


def _fetch_existing_pages(database_id):
    """Fetch all pages in the database, indexed by LinearID."""
    pages_by_linear_id = {}
    start_cursor = None

    while True:
        payload = {"page_size": 100}
        if start_cursor:
            payload["start_cursor"] = start_cursor

        resp = requests.post(
            f"{NOTION_API_URL}/databases/{database_id}/query",
            json=payload,
            headers=_headers(),
        )
        data = resp.json()
        if resp.status_code != 200:
            break

        for page in data.get("results", []):
            props = page.get("properties", {})
            linear_id_prop = props.get("LinearID", {}).get("rich_text", [])
            if linear_id_prop:
                linear_id = linear_id_prop[0].get("plain_text", "")
                if linear_id:
                    pages_by_linear_id[linear_id] = page["id"]

        if data.get("has_more"):
            start_cursor = data["next_cursor"]
        else:
            break

    return pages_by_linear_id


def _ensure_linear_id_property(database_id):
    """Add LinearID property to an existing database if missing."""
    resp = requests.patch(
        f"{NOTION_API_URL}/databases/{database_id}",
        json={"properties": {"LinearID": {"rich_text": {}}}},
        headers=_headers(),
    )
    # Ignore errors — property may already exist
    return resp.status_code == 200


def create_database(parent_page_id, title="Sprint Gantt Chart"):
    """Create a Notion database with Gantt-relevant properties."""
    payload = {
        "parent": {"type": "page_id", "page_id": parent_page_id},
        "title": [{"type": "text", "text": {"content": title}}],
        "properties": {
            "Task": {"title": {}},
            "LinearID": {"rich_text": {}},
            "Epic": {"rich_text": {}},
            "Assignee": {"rich_text": {}},
            "Status": {
                "select": {
                    "options": [
                        {"name": "Todo", "color": "yellow"},
                        {"name": "In Progress", "color": "blue"},
                        {"name": "In Review", "color": "purple"},
                        {"name": "Done", "color": "green"},
                        {"name": "Canceled", "color": "red"},
                        {"name": "Backlog", "color": "default"},
                    ]
                }
            },
            "Estimate": {"number": {}},
            "Date": {"date": {}},
            "Type": {
                "select": {
                    "options": [
                        {"name": "Epic", "color": "orange"},
                        {"name": "Subtask", "color": "blue"},
                    ]
                }
            },
        },
    }

    resp = requests.post(
        f"{NOTION_API_URL}/databases",
        json=payload,
        headers=_headers(),
    )
    data = resp.json()
    if resp.status_code != 200:
        raise RuntimeError(f"Notion API error: {data}")
    return data["id"]


def _build_properties(task, epic_title, task_type):
    """Build Notion page properties from a task dict."""
    from gantt_builder import _parse_date

    start = _parse_date(task["start_date"])
    end = _parse_date(task["due_date"])

    date_prop = None
    if start or end:
        date_prop = {}
        if start:
            date_prop["start"] = start.isoformat()
        if end:
            date_prop["end"] = end.isoformat()
        if start and not end:
            date_prop["end"] = None
        if end and not start:
            date_prop["start"] = end.isoformat()

    properties = {
        "Task": {"title": [{"text": {"content": task["title"]}}]},
        "LinearID": {"rich_text": [{"text": {"content": task["id"]}}]},
        "Epic": {"rich_text": [{"text": {"content": epic_title}}]},
        "Assignee": {"rich_text": [{"text": {"content": task.get("assignee", "")}}]},
        "Status": {"select": {"name": task["status"]}},
        "Type": {"select": {"name": task_type}},
    }

    if task.get("estimate"):
        properties["Estimate"] = {"number": task["estimate"]}

    if date_prop:
        properties["Date"] = {"date": date_prop}

    return properties


def _add_page(database_id, task, epic_title, task_type):
    """Add a new row to the Notion database."""
    properties = _build_properties(task, epic_title, task_type)

    resp = requests.post(
        f"{NOTION_API_URL}/pages",
        json={"parent": {"database_id": database_id}, "properties": properties},
        headers=_headers(),
    )
    data = resp.json()
    if resp.status_code != 200:
        raise RuntimeError(f"Notion API error adding page: {data}")
    return data["id"]


def _update_page(page_id, task, epic_title, task_type):
    """Update an existing row in the Notion database."""
    properties = _build_properties(task, epic_title, task_type)

    resp = requests.patch(
        f"{NOTION_API_URL}/pages/{page_id}",
        json={"properties": properties},
        headers=_headers(),
    )
    data = resp.json()
    if resp.status_code != 200:
        raise RuntimeError(f"Notion API error updating page: {data}")
    return data["id"]


def push_to_notion(epics, parent_page_id, title="Sprint Gantt Chart"):
    """Create or update a Notion database with epic/subtask data."""
    # Check for existing database
    db_id = _find_existing_database(parent_page_id, title)

    if db_id:
        print(f"Found existing Notion database: {db_id}")
        # Ensure LinearID property exists on older databases
        _ensure_linear_id_property(db_id)
        existing_pages = _fetch_existing_pages(db_id)
        print(f"  {len(existing_pages)} existing tasks found")
    else:
        print("Creating new Notion database...")
        db_id = create_database(parent_page_id, title)
        print(f"Database created: {db_id}")
        existing_pages = {}

    added = 0
    updated = 0

    for group in epics:
        epic = group["epic"]
        children = group["children"]

        # Epic row
        if epic["id"] in existing_pages:
            _update_page(existing_pages[epic["id"]], epic, epic["title"], "Epic")
            updated += 1
        else:
            _add_page(db_id, epic, epic["title"], "Epic")
            added += 1

        # Subtask rows
        for child in children:
            if child["id"] in existing_pages:
                _update_page(existing_pages[child["id"]], child, epic["title"], "Subtask")
                updated += 1
            else:
                _add_page(db_id, child, epic["title"], "Subtask")
                added += 1

    print(f"Done: {added} added, {updated} updated.")
    return db_id
