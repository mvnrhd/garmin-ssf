from __future__ import annotations

import re
from datetime import datetime

from .config import BRANCH_DECISION_RE
from .models import BranchGroup, PlanRow, RowKind

SECONDARY_ALTERNATIVE_RE = re.compile(
    r"^\s*(?:\(?kann\s+auch\b|oder\b|wenn\b|falls\b|je\s+nachdem\b|alternativ\b)",
    re.IGNORECASE | re.MULTILINE,
)


def _snippet(text: str, limit: int = 80) -> str:
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    return clean[: limit - 1] + "…"


def _find_hint(plan: str | None, result: str | None, pattern) -> str | None:
    parts = [part.strip() for part in (plan, result) if part and str(part).strip()]
    if not parts:
        return None

    text = "\n".join(parts)
    match = pattern.search(text)
    if not match:
        return None

    for line in text.splitlines():
        if match.group(0).lower() in line.lower():
            return _snippet(line)

    return _snippet(match.group(0))


def detect_branch_hint(plan: str | None, result: str | None) -> str | None:
    return _find_hint(plan, result, BRANCH_DECISION_RE)


def build_branch_groups(rows: list[PlanRow]) -> list[BranchGroup]:
    day_rows = [row for row in rows if row.kind == RowKind.DAY]
    decision_weeks = {
        row.week_number for row in day_rows if row.branch_hint is not None
    }

    for row in day_rows:
        if row.branch_hint is None and row.week_number in decision_weeks:
            hint = _find_hint(row.plan, row.result, SECONDARY_ALTERNATIVE_RE)
            if hint:
                row.branch_hint = hint
                if "branch" not in row.flags:
                    row.flags.append("branch")

    marked = [row for row in day_rows if row.branch_hint is not None]
    if not marked:
        return []

    by_week: dict[int | None, list[PlanRow]] = {}
    for row in marked:
        by_week.setdefault(row.week_number, []).append(row)

    groups: list[BranchGroup] = []
    for week_number in sorted(by_week, key=lambda value: (value is None, value or 0)):
        candidates = by_week[week_number]
        evidence = " | ".join(
            dict.fromkeys(_snippet(row.branch_hint or "", 55) for row in candidates)
        )
        group = BranchGroup(
            id=len(groups) + 1,
            week_number=week_number,
            rows=[row.row for row in candidates],
            date=next((row.date for row in candidates if row.date), None),
            evidence=_snippet(evidence, 140),
        )
        for row in candidates:
            row.branch_group = group.id
        groups.append(group)

    return groups


def format_branch_date(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else "unknown"
