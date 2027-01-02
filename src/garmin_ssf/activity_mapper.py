from __future__ import annotations

import re
from datetime import timedelta

from .models import ActivityMatch, GarminActivity, PlanRow, RowKind, WorkoutType

RUN_TYPES = {
    WorkoutType.EASY_RUN,
    WorkoutType.DEVELOPMENT_RUN,
    WorkoutType.INTERVALS,
    WorkoutType.LONG_RUN,
    WorkoutType.RACE,
}
HALF_MARATHON_RACE_REASON = "race-distance:half-marathon"
HALF_MARATHON_DISTANCE_RANGE_KM = (20.0, 22.5)
WARMUP_DISTANCE_RANGE_KM = (1.5, 5.0)
HALF_MARATHON_PLAN_RE = re.compile(r"\b(?:hm|halbmarathon)\b", re.IGNORECASE)
SEMI_OPTIONAL_NOTE_RE = re.compile(r"^\s*semi\s*\?\s*$", re.IGNORECASE)


def is_optional_semi_note(value: str | None) -> bool:
    return bool(value and SEMI_OPTIONAL_NOTE_RE.fullmatch(value))


def is_optional_semi_activity(activity: GarminActivity) -> bool:
    return activity_family(activity) not in RUN_TYPES


def is_indoor_bike(activity: GarminActivity) -> bool:
    key = activity.activity_type.casefold()
    name = activity.name.casefold()
    return (
        "indoor" in key
        or "indoor" in name
        or key in {"virtual_ride", "virtualride"}
        or "zwift" in name
    )


def activity_family(activity: GarminActivity) -> WorkoutType:
    key = activity.activity_type.lower()
    name = activity.name.lower()

    if any(token in key for token in ("run", "trail")):
        return WorkoutType.EASY_RUN
    if is_indoor_bike(activity) or any(
        token in key for token in ("bike", "bik", "cycl", "rad")
    ):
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


def _is_half_marathon_race_candidate(
    row: PlanRow,
    activity: GarminActivity,
    same_day_activities: list[GarminActivity],
) -> bool:
    distance = activity.distance_km
    planned_distance = max(row.planned_km, default=0.0)
    if (
        distance is None
        or not HALF_MARATHON_DISTANCE_RANGE_KM[0]
        <= distance
        <= HALF_MARATHON_DISTANCE_RANGE_KM[1]
        or activity_family(activity) != WorkoutType.EASY_RUN
        or WorkoutType.LONG_RUN in row.workout_types
        or WorkoutType.RACE in row.workout_types
        or planned_distance <= 0
        or distance < planned_distance * 1.5
        or distance - planned_distance < 6
        or activity.start_local is None
    ):
        return False

    return any(
        other.activity_id != activity.activity_id
        and other.date_local == activity.date_local
        and other.name.strip().casefold() == activity.name.strip().casefold()
        and other.start_local is not None
        and timedelta(0) < activity.start_local - other.start_local <= timedelta(hours=3)
        and other.distance_km is not None
        and WARMUP_DISTANCE_RANGE_KM[0]
        <= other.distance_km
        <= WARMUP_DISTANCE_RANGE_KM[1]
        for other in same_day_activities
    )


def _is_half_marathon_plan_candidate(
    row: PlanRow, activity: GarminActivity
) -> bool:
    distance = activity.distance_km
    return bool(
        WorkoutType.RACE in row.workout_types
        and HALF_MARATHON_PLAN_RE.search(row.plan or "")
        and distance is not None
        and HALF_MARATHON_DISTANCE_RANGE_KM[0]
        <= distance
        <= HALF_MARATHON_DISTANCE_RANGE_KM[1]
        and activity_family(activity) == WorkoutType.EASY_RUN
    )


def _score(
    row: PlanRow,
    activity: GarminActivity,
    same_day_activities: list[GarminActivity] | None = None,
) -> tuple[float, list[str]] | None:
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

    if _is_half_marathon_plan_candidate(
        row, activity
    ) or _is_half_marathon_race_candidate(
        row, activity, same_day_activities or [activity]
    ):
        score += 60
        reasons.append(HALF_MARATHON_RACE_REASON)

    name = activity.name.lower()
    if row.primary_workout == WorkoutType.RACE and any(
        token in name for token in ("lauf", "race", "wk", "5k", "10k")
    ):
        score += 20
        reasons.append("race-name")

    return score, reasons


def _activity_matches_primary_workout(
    row: PlanRow, activity: GarminActivity
) -> bool:
    family = activity_family(activity)
    if row.primary_workout in RUN_TYPES:
        return family == WorkoutType.EASY_RUN
    return family == row.primary_workout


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
            result = _score(row, activity, activities)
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


def find_shifted_workout_rows(
    rows: list[PlanRow], matches: dict[int, ActivityMatch]
) -> dict[int, PlanRow]:
    """Find unambiguous planned workouts completed on an adjacent day."""
    day_rows = [row for row in rows if row.kind == RowKind.DAY and row.date]
    row_by_date = {row.date.date(): row for row in day_rows}
    candidates: list[tuple[int, int]] = []

    for source in day_rows:
        source_match = matches.get(source.row)
        if (
            source_match is None
            or source.branch_group is not None
            or source.manual_note
            or is_optional_semi_note(source.result)
            or not (source.plan or "").strip()
            or not (
                set(source.workout_types)
                - {WorkoutType.UNKNOWN, WorkoutType.REST}
            )
        ):
            continue

        source_activities = (
            [source_match.activity, *source_match.alternatives]
            if source_match.activity is not None
            else []
        )
        if any(
            _activity_matches_primary_workout(source, activity)
            for activity in source_activities
        ):
            continue

        for day_offset in (-1, 1):
            target_date = source.date.date() + timedelta(days=day_offset)
            target = row_by_date.get(target_date)
            if target is None or target.branch_group is not None:
                continue
            target_match = matches.get(target.row)
            if (
                target_match is None
                or target_match.activity is None
            ):
                continue

            target_has_workout = bool(
                set(target.workout_types)
                - {WorkoutType.UNKNOWN, WorkoutType.REST}
            )
            if target_has_workout:
                continue

            target_activities = [
                target_match.activity,
                *target_match.alternatives,
            ]
            for activity in target_activities:
                family = activity_family(activity)
                if not _compatible(source.workout_types, family):
                    continue

                hint = _distance_hint(source, family)
                distance = activity.distance_km
                if (
                    hint is not None
                    and distance is not None
                    and family == WorkoutType.EASY_RUN
                    and bool(set(source.workout_types) & RUN_TYPES)
                    and abs(hint - distance) > max(3.0, hint * 0.4)
                ):
                    continue
                candidates.append((source.row, target.row))
                break

    source_counts: dict[int, int] = {}
    target_counts: dict[int, int] = {}
    for source_row, target_row in candidates:
        source_counts[source_row] = source_counts.get(source_row, 0) + 1
        target_counts[target_row] = target_counts.get(target_row, 0) + 1

    return {
        source_row: next(row for row in day_rows if row.row == target_row)
        for source_row, target_row in candidates
        if source_counts[source_row] == 1 and target_counts[target_row] == 1
    }
