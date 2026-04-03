import os
from datetime import timedelta

import requests


LINEAR_API_URL = "https://api.linear.app/graphql"

# First, find the current active cycle
ACTIVE_CYCLE_QUERY = """
query {
  cycles(filter: { isActive: { eq: true } }, first: 10) {
    nodes {
      id
      name
      number
      startsAt
      endsAt
      team {
        name
      }
    }
  }
}
"""

# Then fetch issues in that cycle
CYCLE_ISSUES_QUERY = """
query($cycleId: ID!, $after: String) {
  issues(
    filter: {
      cycle: { id: { eq: $cycleId } }
      parent: { null: true }
    }
    first: 100
    after: $after
  ) {
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      id
      title
      startedAt
      dueDate
      estimate
      state {
        name
        color
      }
      assignee {
        name
      }
      children {
        nodes {
          id
          title
          startedAt
          dueDate
          estimate
          state {
            name
            color
          }
          assignee {
            name
          }
        }
      }
    }
  }
}
"""

# Fetch all issues in the cycle (with parent info to identify subtasks)
CYCLE_CHILD_ISSUES_QUERY = """
query($cycleId: ID!, $after: String) {
  issues(
    filter: {
      cycle: { id: { eq: $cycleId } }
    }
    first: 100
    after: $after
  ) {
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      id
      title
      startedAt
      dueDate
      updatedAt
      estimate
      state {
        name
        color
      }
      assignee {
        name
      }
      parent {
        id
        title
        startedAt
        dueDate
        estimate
        state {
          name
          color
        }
        assignee {
          name
        }
      }
    }
  }
}
"""

# Fetch only issues updated since a given time
CYCLE_CHILD_ISSUES_DELTA_QUERY = """
query($cycleId: ID!, $since: DateTimeOrDuration!, $after: String) {
  issues(
    filter: {
      cycle: { id: { eq: $cycleId } }
      updatedAt: { gte: $since }
    }
    first: 100
    after: $after
  ) {
    pageInfo {
      hasNextPage
      endCursor
    }
    nodes {
      id
      title
      startedAt
      dueDate
      updatedAt
      estimate
      state {
        name
        color
      }
      assignee {
        name
      }
      parent {
        id
        title
        startedAt
        dueDate
        estimate
        state {
          name
          color
        }
        assignee {
          name
        }
      }
    }
  }
}
"""


def _headers():
    api_key = os.environ.get("LINEAR_API_KEY", "")
    return {
        "Authorization": api_key,
        "Content-Type": "application/json",
    }


def _parse_issue(node):
    start_date = node.get("startedAt")
    due_date = node.get("dueDate")
    estimate = node.get("estimate")

    # Each estimation point = 1 day
    if estimate:
        from datetime import datetime
        if not start_date and due_date:
            due = datetime.fromisoformat(due_date.replace("Z", "+00:00")).date()
            start_date = (due - timedelta(days=int(estimate))).isoformat()
        elif start_date and not due_date:
            start = datetime.fromisoformat(start_date.replace("Z", "+00:00")).date()
            due_date = (start + timedelta(days=int(estimate))).isoformat()

    return {
        "id": node["id"],
        "title": node["title"],
        "start_date": start_date,
        "due_date": due_date,
        "estimate": estimate,
        "status": node["state"]["name"] if node.get("state") else "Unknown",
        "status_color": node["state"]["color"] if node.get("state") else "#cccccc",
        "assignee": node["assignee"]["name"] if node.get("assignee") else "",
    }


def _derive_epic_dates(epic, children):
    """If an epic has no start/due date, derive from its children."""
    start_dates = [c["start_date"] for c in children if c["start_date"]]
    due_dates = [c["due_date"] for c in children if c["due_date"]]

    if not epic["start_date"] and start_dates:
        epic["start_date"] = min(start_dates)
    if not epic["due_date"] and due_dates:
        epic["due_date"] = max(due_dates)

    return epic


def _post(query, variables=None):
    resp = requests.post(
        LINEAR_API_URL,
        json={"query": query, "variables": variables or {}},
        headers=_headers(),
    )
    data = resp.json()
    if resp.status_code != 200:
        raise RuntimeError(f"Linear API error ({resp.status_code}): {data}")
    if "errors" in data:
        raise RuntimeError(f"Linear API errors: {data['errors']}")
    return data["data"]


def fetch_active_cycles():
    """Fetch all currently active cycles (sprints)."""
    data = _post(ACTIVE_CYCLE_QUERY)
    return data["cycles"]["nodes"]


def fetch_epics(cycle_id=None, updated_since=None):
    """Fetch epics with their children. If cycle_id given, only issues in that cycle."""
    if cycle_id:
        return _fetch_epics_for_cycle(cycle_id, updated_since=updated_since)
    return _fetch_all_epics()


def _fetch_epics_for_cycle(cycle_id, updated_since=None):
    """Fetch all issues in the cycle and group subtasks under their parent epics."""
    epics_by_id = {}
    standalone = []  # issues in cycle with no parent (and no children in cycle)

    # Pick query based on whether we're doing a delta sync
    if updated_since:
        query = CYCLE_CHILD_ISSUES_DELTA_QUERY
        base_vars = {"cycleId": cycle_id, "since": updated_since}
    else:
        query = CYCLE_CHILD_ISSUES_QUERY
        base_vars = {"cycleId": cycle_id}

    # Fetch issues in the cycle
    after = None
    while True:
        variables = {**base_vars}
        if after:
            variables["after"] = after
        data = _post(query, variables)
        issues_data = data["issues"]

        for node in issues_data["nodes"]:
            parent_node = node.get("parent")
            child = _parse_issue(node)

            if parent_node:
                # This is a subtask — group under its parent
                parent_id = parent_node["id"]
                if parent_id not in epics_by_id:
                    epics_by_id[parent_id] = {
                        "epic": _parse_issue(parent_node),
                        "children": [],
                    }
                existing_ids = {c["id"] for c in epics_by_id[parent_id]["children"]}
                if child["id"] not in existing_ids:
                    epics_by_id[parent_id]["children"].append(child)
            else:
                # No parent — collect separately
                standalone.append(child)

        if issues_data["pageInfo"]["hasNextPage"]:
            after = issues_data["pageInfo"]["endCursor"]
        else:
            break

    # Also fetch parent issues directly in the cycle (skip during delta sync)
    if not updated_since:
        after = None
        while True:
            variables = {"cycleId": cycle_id, "after": after} if after else {"cycleId": cycle_id}
            data = _post(CYCLE_ISSUES_QUERY, variables)
            issues_data = data["issues"]

            for node in issues_data["nodes"]:
                epic = _parse_issue(node)
                if epic["id"] not in epics_by_id:
                    epics_by_id[epic["id"]] = {"epic": epic, "children": []}

            if issues_data["pageInfo"]["hasNextPage"]:
                after = issues_data["pageInfo"]["endCursor"]
            else:
                break

    # Derive dates for all epics
    for group in epics_by_id.values():
        group["epic"] = _derive_epic_dates(group["epic"], group["children"])

    return list(epics_by_id.values())


def _fetch_all_epics():
    """Fetch all parent issues with children (original behavior)."""
    query = """
    query($after: String) {
      issues(
        filter: { parent: { null: true } }
        first: 100
        after: $after
      ) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id title startedAt dueDate
          state { name color }
          assignee { name }
          children {
            nodes {
              id title startedAt dueDate
              state { name color }
              assignee { name }
            }
          }
        }
      }
    }
    """
    epics = []
    after = None
    while True:
        variables = {"after": after} if after else {}
        data = _post(query, variables)
        issues_data = data["issues"]

        for node in issues_data["nodes"]:
            children_nodes = node.get("children", {}).get("nodes", [])
            if not children_nodes:
                continue
            epic = _parse_issue(node)
            children = [_parse_issue(c) for c in children_nodes]
            epic = _derive_epic_dates(epic, children)
            epics.append({"epic": epic, "children": children})

        if issues_data["pageInfo"]["hasNextPage"]:
            after = issues_data["pageInfo"]["endCursor"]
        else:
            break

    return epics
