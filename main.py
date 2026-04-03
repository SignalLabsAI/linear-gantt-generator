import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

from linear_client import fetch_active_cycles, fetch_epics
from gantt_builder import build_gantt
from notion_client import push_to_notion

LAST_SYNC_FILE = Path(__file__).parent / ".last_sync"


def _read_last_sync():
    """Read last sync timestamp. Returns ISO string or None."""
    if LAST_SYNC_FILE.exists():
        ts = LAST_SYNC_FILE.read_text().strip()
        if ts:
            return ts
    return None


def _write_last_sync():
    """Write current time as last sync timestamp."""
    LAST_SYNC_FILE.write_text(datetime.now(timezone.utc).isoformat())


def main():
    load_dotenv()

    force_full = "--full" in sys.argv
    last_sync = _read_last_sync()

    print("Fetching active sprint(s) from Linear...")
    cycles = fetch_active_cycles()

    updated_since = None
    if last_sync and not force_full:
        print(f"Delta sync (changes since {last_sync[:19]})")
        updated_since = last_sync
    else:
        print("Full sync")

    if not cycles:
        print("No active sprint found. Fetching all epics instead...")
        epics = fetch_epics(updated_since=updated_since)
    else:
        for c in cycles:
            team = c.get("team", {}).get("name", "Unknown")
            print(f"  - Sprint #{c['number']} ({team}): {c['startsAt'][:10]} to {c['endsAt'][:10]}")

        cycle = cycles[0]
        cycle_id = cycle["id"]
        print(f"\nUsing sprint #{cycle['number']}...")
        epics = fetch_epics(cycle_id=cycle_id, updated_since=updated_since)

    if not epics:
        if updated_since:
            print("No changes since last sync.")
        else:
            print("No epics with subtasks found.")
        _write_last_sync()
        sys.exit(0)

    print(f"Found {len(epics)} epics with changes. Generating Gantt chart...")

    # Excel output (always full — regenerates the whole file)
    if not updated_since:
        output = build_gantt(epics)
        print(f"Excel Gantt chart saved to: {output}")
    else:
        print("Skipping Excel (delta sync — run with --full to regenerate)")

    # Notion output
    notion_page_id = os.environ.get("NOTION_PAGE_ID")
    if notion_page_id:
        sprint_title = "Sprint Gantt Chart"
        if cycles:
            sprint_title = f"Sprint #{cycles[0]['number']} Gantt Chart"
        push_to_notion(epics, notion_page_id, title=sprint_title)
    else:
        print("Skipping Notion (set NOTION_PAGE_ID and NOTION_API_KEY in .env to enable)")

    _write_last_sync()


if __name__ == "__main__":
    main()
