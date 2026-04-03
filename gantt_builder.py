from datetime import datetime, timedelta, date

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


# Fixed columns before the date columns
INFO_COLUMNS = ["Task", "Assignee", "Status", "Estimate", "Start", "End"]
DATE_COL_START = len(INFO_COLUMNS) + 1  # 1-indexed

# Color defaults by status category
STATUS_COLORS = {
    "done": "27AE60",
    "in progress": "3498DB",
    "in review": "9B59B6",
    "todo": "BDC3C7",
    "backlog": "BDC3C7",
    "canceled": "E74C3C",
    "cancelled": "E74C3C",
}

EPIC_BG = "2C3E50"
EPIC_FONT_COLOR = "FFFFFF"
TODAY_COL_FILL = "FFF9C4"
HEADER_BG = "34495E"
HEADER_FONT = "FFFFFF"
WEEKEND_BG = "F0F0F0"


def _parse_date(date_str):
    if not date_str:
        return None
    # Linear returns ISO dates like "2024-03-15" or "2024-03-15T00:00:00.000Z"
    return datetime.fromisoformat(date_str.replace("Z", "+00:00")).date()


def _get_bar_color(status, status_color):
    """Get a fill color for the Gantt bar."""
    # Try matching status name first
    for key, color in STATUS_COLORS.items():
        if key in status.lower():
            return color
    # Fall back to Linear's status color (strip the #)
    if status_color and status_color.startswith("#"):
        return status_color[1:]
    return "3498DB"  # default blue


def _compute_date_range(epics):
    """Find the min start and max end across all tasks."""
    all_dates = []
    for group in epics:
        for task in [group["epic"]] + group["children"]:
            s = _parse_date(task["start_date"])
            e = _parse_date(task["due_date"])
            if s:
                all_dates.append(s)
            if e:
                all_dates.append(e)

    if not all_dates:
        today = date.today()
        return today - timedelta(days=7), today + timedelta(days=30)

    min_date = min(all_dates) - timedelta(days=3)
    max_date = max(all_dates) + timedelta(days=3)
    return min_date, max_date


def build_gantt(epics, output_path="gantt_output.xlsx"):
    wb = Workbook()
    ws = wb.active
    ws.title = "Gantt Chart"

    date_start, date_end = _compute_date_range(epics)
    num_days = (date_end - date_start).days + 1
    dates = [date_start + timedelta(days=i) for i in range(num_days)]

    # --- Header row ---
    header_fill = PatternFill(start_color=HEADER_BG, end_color=HEADER_BG, fill_type="solid")
    header_font = Font(bold=True, color=HEADER_FONT, size=10)

    for col_idx, col_name in enumerate(INFO_COLUMNS, start=1):
        cell = ws.cell(row=1, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")

    for i, d in enumerate(dates):
        col = DATE_COL_START + i
        label = d.strftime("%a\n%m/%d")
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill = header_fill
        cell.font = Font(bold=True, color=HEADER_FONT, size=8)
        cell.alignment = Alignment(horizontal="center", wrap_text=True)

    # --- Column widths ---
    ws.column_dimensions["A"].width = 42
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 14
    ws.column_dimensions["D"].width = 10
    ws.column_dimensions["E"].width = 12
    ws.column_dimensions["F"].width = 12
    for i in range(num_days):
        col_letter = get_column_letter(DATE_COL_START + i)
        ws.column_dimensions[col_letter].width = 4.5

    # --- Weekend and Today column fills ---
    today = date.today()
    today_fill = PatternFill(start_color=TODAY_COL_FILL, end_color=TODAY_COL_FILL, fill_type="solid")
    weekend_fill = PatternFill(start_color=WEEKEND_BG, end_color=WEEKEND_BG, fill_type="solid")

    row = 2  # start writing data from row 2

    for group in epics:
        epic = group["epic"]
        children = group["children"]

        # --- Epic header row ---
        epic_fill = PatternFill(start_color=EPIC_BG, end_color=EPIC_BG, fill_type="solid")
        epic_font = Font(bold=True, color=EPIC_FONT_COLOR, size=11)
        epic_start = _parse_date(epic["start_date"])
        epic_end = _parse_date(epic["due_date"])

        ws.cell(row=row, column=1, value=epic["title"]).font = epic_font
        ws.cell(row=row, column=2, value=epic["assignee"]).font = epic_font
        ws.cell(row=row, column=3, value=epic["status"]).font = epic_font
        ws.cell(row=row, column=4, value=epic.get("estimate", "")).font = epic_font
        ws.cell(row=row, column=5, value=str(epic_start) if epic_start else "").font = epic_font
        ws.cell(row=row, column=6, value=str(epic_end) if epic_end else "").font = epic_font

        for col_idx in range(1, DATE_COL_START + num_days):
            ws.cell(row=row, column=col_idx).fill = epic_fill
            ws.cell(row=row, column=col_idx).font = epic_font

        # Epic Gantt bar (slightly different shade)
        if epic_start and epic_end:
            bar_color = _get_bar_color(epic["status"], epic["status_color"])
            bar_fill = PatternFill(start_color=bar_color, end_color=bar_color, fill_type="solid")
            for i, d in enumerate(dates):
                if epic_start <= d <= epic_end:
                    cell = ws.cell(row=row, column=DATE_COL_START + i)
                    cell.fill = bar_fill

        row += 1

        # --- Subtask rows ---
        for child in children:
            child_start = _parse_date(child["start_date"])
            child_end = _parse_date(child["due_date"])
            bar_color = _get_bar_color(child["status"], child["status_color"])

            ws.cell(row=row, column=1, value=f"  {child['title']}").font = Font(size=10)
            ws.cell(row=row, column=2, value=child["assignee"]).font = Font(size=10)
            ws.cell(row=row, column=3, value=child["status"]).font = Font(size=10)
            ws.cell(row=row, column=4, value=child.get("estimate", "")).font = Font(size=10)
            ws.cell(row=row, column=5, value=str(child_start) if child_start else "").font = Font(size=10)
            ws.cell(row=row, column=6, value=str(child_end) if child_end else "").font = Font(size=10)

            # Gantt bar
            if child_start and child_end:
                bar_fill = PatternFill(start_color=bar_color, end_color=bar_color, fill_type="solid")
                for i, d in enumerate(dates):
                    if child_start <= d <= child_end:
                        ws.cell(row=row, column=DATE_COL_START + i).fill = bar_fill

            # Weekend / today highlights (only for cells without a bar)
            for i, d in enumerate(dates):
                col = DATE_COL_START + i
                cell = ws.cell(row=row, column=col)
                if cell.fill == PatternFill():  # no existing fill
                    if d == today:
                        cell.fill = today_fill
                    elif d.weekday() >= 5:
                        cell.fill = weekend_fill

            row += 1

        # Blank separator row between epics
        row += 1

    # --- Today column marker in header ---
    for i, d in enumerate(dates):
        if d == today:
            col = DATE_COL_START + i
            for r in range(1, row):
                cell = ws.cell(row=r, column=col)
                if cell.fill == PatternFill() or cell.fill.start_color.rgb == "00000000":
                    cell.fill = today_fill
                # Add a left border to mark today
                cell.border = Border(
                    left=Side(style="medium", color="FF6F00"),
                    right=Side(style="medium", color="FF6F00"),
                )

    # --- Freeze panes (freeze info columns + header row) ---
    ws.freeze_panes = ws.cell(row=2, column=DATE_COL_START)

    wb.save(output_path)
    return output_path
