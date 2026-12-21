from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, TextBlock

from .config import COL_DATE, COL_PLAN, COL_RESULT, COL_WEEKDAY, DEFAULT_SHEET, WEEK_HEADER_RE
from .models import (
    DEVIATION_MARKER,
    ContentKind,
    PlanRow,
    RowKind,
    TrainingPlan,
    WeekBlock,
)


def _to_datetime(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime(value.year, value.month, value.day)


def _to_date(value: date | datetime | None) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    return value


def _blank(*values: object) -> bool:
    return all(value is None or not str(value).strip() for value in values)


def _text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _italic_note(value: object) -> str | None:
    if not isinstance(value, CellRichText):
        return None
    parts = [
        part.text
        for part in value
        if (
            isinstance(part, TextBlock)
            and part.font.i
            and part.text.strip()
            and not part.text.strip().casefold().startswith(
                DEVIATION_MARKER.casefold()
            )
        )
    ]
    note = "".join(parts).strip()
    return note or None


def _italic_ranges(value: object) -> tuple[tuple[int, int], ...]:
    if not isinstance(value, CellRichText):
        return ()
    raw_text = str(value)
    leading = len(raw_text) - len(raw_text.lstrip())
    end_limit = len(raw_text.rstrip())
    ranges: list[tuple[int, int]] = []
    offset = 0
    for part in value:
        text = part.text if isinstance(part, TextBlock) else str(part)
        end = offset + len(text)
        if isinstance(part, TextBlock) and part.font.i:
            start_trimmed = max(offset, leading)
            end_trimmed = min(end, end_limit)
            if start_trimmed < end_trimmed:
                ranges.append(
                    (start_trimmed - leading, end_trimmed - leading)
                )
        offset = end
    return tuple(ranges)


def _bold_ranges(value: object) -> tuple[tuple[int, int], ...]:
    if not isinstance(value, CellRichText):
        return ()
    raw_text = str(value)
    leading = len(raw_text) - len(raw_text.lstrip())
    end_limit = len(raw_text.rstrip())
    ranges: list[tuple[int, int]] = []
    offset = 0
    for part in value:
        text = part.text if isinstance(part, TextBlock) else str(part)
        end = offset + len(text)
        if isinstance(part, TextBlock) and part.font.b:
            start_trimmed = max(offset, leading)
            end_trimmed = min(end, end_limit)
            if start_trimmed < end_trimmed:
                ranges.append(
                    (start_trimmed - leading, end_trimmed - leading)
                )
        offset = end
    return tuple(ranges)


def load_plan(path: str | Path, sheet_name: str = DEFAULT_SHEET) -> TrainingPlan:
    file_path = Path(path)
    workbook = load_workbook(file_path, data_only=False, rich_text=True)
    sheet = workbook[sheet_name] if sheet_name in workbook.sheetnames else workbook.worksheets[0]

    rows: list[PlanRow] = []
    weeks: list[WeekBlock] = []
    current_week: WeekBlock | None = None

    for row_number in range(1, sheet.max_row + 1):
        values = [sheet.cell(row_number, column).value for column in range(1, 5)]
        date_value, weekday_value, plan_value, result_value = values

        if isinstance(date_value, (datetime, date)):
            rows.append(
                PlanRow(
                    row=row_number,
                    date=_to_datetime(date_value),
                    week_number=current_week.week_number if current_week else None,
                    weekday=_text(weekday_value),
                    plan=_text(plan_value),
                    result=_text(result_value),
                    manual_note=_italic_note(result_value),
                    result_base_bold=bool(
                        sheet.cell(row_number, COL_RESULT).font.bold
                    ),
                    result_bold_ranges=_bold_ranges(result_value),
                    result_italic_ranges=_italic_ranges(result_value),
                    kind=RowKind.DAY,
                )
            )
            if current_week:
                current_week.day_rows.append(row_number)
            continue

        week_match = WEEK_HEADER_RE.match(_text(date_value) or "")
        if week_match:
            if current_week:
                current_week.end_row = row_number - 1

            label = _text(date_value) or ""
            note = " / ".join(
                text for text in (_text(plan_value), _text(result_value)) if text
            ) or None
            current_week = WeekBlock(
                label=label,
                week_number=int(week_match.group(1)),
                start_row=row_number,
                end_row=sheet.max_row,
                note=note,
            )
            weeks.append(current_week)
            rows.append(
                PlanRow(
                    row=row_number,
                    week_number=current_week.week_number,
                    plan=_text(plan_value),
                    result=_text(result_value),
                    kind=RowKind.WEEK,
                )
            )
            continue

        if _blank(*values):
            rows.append(
                PlanRow(
                    row=row_number,
                    week_number=current_week.week_number if current_week else None,
                    kind=RowKind.BLANK,
                )
            )
            continue

        if row_number == 1:
            kind = RowKind.HEADER
        else:
            kind = RowKind.UNKNOWN

        rows.append(
            PlanRow(
                row=row_number,
                week_number=current_week.week_number if current_week else None,
                weekday=_text(weekday_value),
                plan=_text(plan_value),
                result=_text(result_value),
                kind=kind,
            )
        )

    if current_week:
        current_week.end_row = sheet.max_row

    return TrainingPlan(
        path=file_path,
        sheet_name=sheet.title,
        rows=rows,
        weeks=weeks,
        sheet_names=list(workbook.sheetnames),
    )


def filter_plan(
    plan: TrainingPlan,
    *,
    week: int | None = None,
    date_from: date | datetime | None = None,
    date_to: date | datetime | None = None,
) -> TrainingPlan:
    start = _to_date(date_from)
    end = _to_date(date_to)

    def keep(row: PlanRow) -> bool:
        if row.kind != RowKind.DAY:
            return False
        if week is not None and row.week_number != week:
            return False
        current = _to_date(row.date)
        if start and (current is None or current < start):
            return False
        if end and (current is None or current > end):
            return False
        return True

    rows = [row for row in plan.rows if keep(row)]
    kept_row_numbers = {row.row for row in rows}
    kept_weeks = {row.week_number for row in rows}
    weeks = [
        replace(
            block,
            day_rows=[
                row_number
                for row_number in block.day_rows
                if row_number in kept_row_numbers
            ],
        )
        for block in plan.weeks
        if (week is None or block.week_number == week)
        and block.week_number in kept_weeks
    ]
    branches = [
        replace(
            branch,
            rows=[
                row_number
                for row_number in branch.rows
                if row_number in kept_row_numbers
            ],
        )
        for branch in plan.branches
        if (week is None or branch.week_number == week)
        and any(row_number in kept_row_numbers for row_number in branch.rows)
    ]

    return replace(
        plan,
        rows=rows,
        weeks=weeks,
        branches=branches,
    )


def plan_date_range(plan: TrainingPlan) -> tuple[date | None, date | None]:
    dates = [
        _to_date(row.date)
        for row in plan.rows
        if row.kind == RowKind.DAY and row.date is not None
    ]
    valid = [value for value in dates if value is not None]
    if not valid:
        return None, None
    return min(valid), max(valid)


def content_counts(plan: TrainingPlan) -> dict[ContentKind, int]:
    counts = {kind: 0 for kind in ContentKind}
    for row in plan.rows:
        if row.kind == RowKind.DAY:
            counts[row.content_kind] += 1
    return counts
