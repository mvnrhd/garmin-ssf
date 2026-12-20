from __future__ import annotations

from .models import ActivityMatch, GarminActivity, PlanRow, RowKind, WorkoutType

RUN_TYPES = {WorkoutType.EASY_RUN, WorkoutType.DEVELOPMENT_RUN, WorkoutType.INTERVALS, WorkoutType.LONG_RUN, WorkoutType.RACE}


def activity_family(activity: GarminActivity) -> WorkoutType:
    key = activity.activity_type.lower()
    name = activity.name.lower()

    if any(token in key for token in ("run", "trail")):
        return WorkoutType.EASY_RUN
    if any(token in key for token in ("bike", "bik", "cycl", "rad")):
        return WorkoutType.BIKE
    if "strength" in key or "gym" in name or "kraft" in name:
        return WorkoutType.STRENGTH
    return WorkoutType.UNKNOWN


def _compatible(planned: list[WorkoutType], family: WorkoutType) -> bool:
    planned_set = set(planned)
    if family == WorkoutType.UNKNOWN:
        return False
    if family == WorkoutType.BIKE:
        return WorkoutType.BIKE in planned_set or not (
            planned_set & (RUN_TYPES | {WorkoutType.STRENGTH})
        )
    if family == WorkoutType.STRENGTH:
        return WorkoutType.STRENGTH in planned_set or not (
            planned_set & (RUN_TYPES | {WorkoutType.BIKE})
        )
    return bool(planned_set & RUN_TYPES) or not (
        planned_set & {WorkoutType.BIKE, WorkoutType.STRENGTH}
    )


def _distance_hint(row: PlanRow, family: WorkoutType) -> float | None:
    hints = [value for value in row.planned_km if value and value > 0]
    if not hints:
        return None
    if family == WorkoutType.BIKE:
        return max(hints) if WorkoutType.BIKE in row.workout_types else None
    if family == WorkoutType.STRENGTH:
        return None
    if row.primary_workout in {WorkoutType.LONG_RUN, WorkoutType.RACE}:
        return max(hints)
    if row.primary_workout == WorkoutType.INTERVALS:
        run_hints = [value for value in hints if value >= 1.0]
        return max(run_hints) if run_hints else max(hints)
    return max(hints)


def _score(row: PlanRow, activity: GarminActivity) -> tuple[float, list[str]] | None:
    score = 0.0
    reasons: list[str] = []

    if row.date:
        if not activity.date_local or row.date.date() != activity.date_local:
            return None
        score += 100
        reasons.append("date")

    family = activity_family(activity)
    if _compatible(row.workout_types, family):
        score += 40
        reasons.append(f"type:{family.value}")
    else:
        score -= 25
        reasons.append("type-mismatch")

    hint = _distance_hint(row, family)
    if hint is not None and activity.distance_km is not None:
        difference = abs(hint - activity.distance_km)
        score += max(0.0, 25 - difference * 3)
        if difference <= 3:
            reasons.append(f"distance~{hint:g}")

    name = activity.name.lower()
    if row.primary_workout == WorkoutType.RACE and any(
        token in name for token in ("lauf", "race", "wk", "5k", "10k")
    ):
        score += 20
        reasons.append("race-name")

    return score, reasons


def match_plan_rows(
    rows: list[PlanRow], activities: list[GarminActivity]
) -> dict[int, ActivityMatch]:
    matches: dict[int, ActivityMatch] = {}
    day_rows = [row for row in rows if row.kind == RowKind.DAY]
    row_by_number = {row.row: row for row in day_rows}

    candidates: list[tuple[float, int, GarminActivity, list[str]]] = []
    matching_rows = day_rows
    for row in matching_rows:
        for activity in activities:
            result = _score(row, activity)
            if result is None:
                continue
            score, reasons = result
            candidates.append((score, row.row, activity, reasons))

    candidates.sort(key=lambda item: (-item[0], item[1]))

    used_rows: set[int] = set()
    used_activity_ids: set[str] = set()
    primary: dict[int, ActivityMatch] = {}

    for score, row_number, activity, reasons in candidates:
        if row_number in used_rows or activity.activity_id in used_activity_ids:
            continue
        used_rows.add(row_number)
        used_activity_ids.add(activity.activity_id)
        row = row_by_number[row_number]
        primary[row_number] = ActivityMatch(
            row=row_number,
            date=row.date.date() if row.date else None,
            activity=activity,
            score=score,
            reasons=reasons,
        )

    unassigned = [
        activity for activity in activities if activity.activity_id not in used_activity_ids
    ]
    for row_number, match in primary.items():
        row = row_by_number[row_number]
        if row.date is None:
            continue
        match.alternatives = [
            activity
            for activity in unassigned
            if activity.date_local == row.date.date()
        ]

    for row in day_rows:
        if row.row in primary:
            matches[row.row] = primary[row.row]
        else:
            matches[row.row] = ActivityMatch(
                row=row.row,
                date=row.date.date() if row.date else None,
                activity=None,
                score=0,
                reasons=["no candidate"],
            )

    return matches
