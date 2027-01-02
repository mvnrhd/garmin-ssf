from __future__ import annotations

import re

from .activity_mapper import (
    RUN_TYPES,
    activity_family,
    is_indoor_bike,
    is_optional_semi_activity,
)
from .garmin_client import format_duration, format_km
from .intervals import (
    BALLANLAUF_RE,
    INTERVAL_BLOCK_RE,
    METER_RE,
    SPECIAL_EFFORT_RE,
    TIME_INTERVAL_BLOCK_RE,
    UNTRACKED_EFFORTS_RE,
    find_interval_lap_indices,
    find_interval_laps,
    find_special_effort_lap_indices,
    find_time_interval_lap_indices,
    find_time_interval_laps,
    looks_like_interval_session,
    parse_interval_specs,
    parse_special_effort_specs,
    parse_time_interval_specs,
)
from .models import (
    DEVIATION_MARKER,
    ActivityMatch,
    GarminActivity,
    GarminLap,
    PlanRow,
    WorkoutType,
)

EASY_SEGMENT_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*km\s*(einl|eil\.?|ausl)", re.IGNORECASE
)
PROGRESSIVE_RUN_RE = re.compile(r"\b(?:gesteigert|progressiv)\b", re.IGNORECASE)
PACE_SEGMENT_RE = re.compile(
    r"\b\d+(?:[.,]\d+)?\s*km\s*(?:in\s*)?"
    r"\d{1,2}:\d{2}(?:\s*[-–]\s*\d{1,2}:\d{2})?\s*(?:min)?\b",
    re.IGNORECASE,
)


def _hr(value: float | None) -> str | None:
    return str(int(round(value))) if value is not None else None


def _pace_value(seconds: float | None) -> str | None:
    if not seconds or seconds <= 0:
        return None
    minutes, secs = divmod(int(round(seconds)), 60)
    return f"{minutes}:{secs:02d}"


def _seconds_text(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    total = int(round(seconds))
    if total < 60:
        return f"{total}''"
    minutes, secs = divmod(total, 60)
    return f"{minutes}:{secs:02d}"


def _hr_range(values: list[float | None]) -> str | None:
    hearts = [int(round(value)) for value in values if value is not None]
    if not hearts:
        return None
    low, high = min(hearts), max(hearts)
    return f"HF {low}" if low == high else f"HF {low}–{high}"


def _average_power_w(
    activity: GarminActivity, laps: list[GarminLap]
) -> int | None:
    power = activity.raw.get("averagePower")
    if power is None:
        power = activity.raw.get("avgPower")
    try:
        average = float(power) if power is not None else None
    except (TypeError, ValueError):
        average = None
    if average is not None and average > 0:
        return int(round(average))

    power_laps = [
        lap
        for lap in laps
        if lap.avg_power_w is not None
        and lap.duration_seconds is not None
        and lap.duration_seconds > 0
    ]
    duration = sum(lap.duration_seconds or 0 for lap in power_laps)
    if duration <= 0:
        return None
    average = sum(
        (lap.avg_power_w or 0) * (lap.duration_seconds or 0)
        for lap in power_laps
    ) / duration
    return int(round(average)) if average > 0 else None


def _format_activity(
    activity: GarminActivity,
    workouts: list[WorkoutType],
    laps: list[GarminLap] | None = None,
) -> str:
    family = activity_family(activity)
    duration = format_duration(activity.duration_seconds)
    heart = _hr(activity.avg_hr)
    pace = _pace_value(activity.avg_pace_sec_per_km)
    distance = format_km(activity.distance_km)

    if family == WorkoutType.BIKE:
        parts = []
        if is_indoor_bike(activity):
            parts.append("Rad indoor")
        else:
            parts.append(f"Rad {distance} km" if activity.distance_km is not None else "Rad")
        if activity.elevation_gain is not None and activity.elevation_gain > 0:
            parts.append(f"{int(round(activity.elevation_gain))} HM")
        if duration != "-":
            parts.append(duration)
        power = _average_power_w(activity, laps or [])
        if power is not None:
            parts.append(f"Ø {power} W")
        if heart:
            parts.append(f"HF {heart}")
        return " · ".join(parts)

    if family == WorkoutType.STRENGTH:
        return activity.name if activity.name and activity.name != "Activity" else "Kraft"

    if family == WorkoutType.UNKNOWN:
        parts = [
            activity.name
            if activity.name and activity.name != "Activity"
            else "Andere Garmin-Aktivität"
        ]
        if activity.distance_km is not None:
            parts.append(f"{distance} km")
        if duration != "-":
            parts.append(duration)
        if heart:
            parts.append(f"HF {heart}")
        return " · ".join(parts)

    parts: list[str] = []
    if WorkoutType.RACE in workouts and activity.name and activity.name != "Activity":
        parts.append(activity.name)
    if activity.distance_km is not None:
        parts.append(f"{distance} km")
    if WorkoutType.RACE in workouts and duration != "-":
        parts.append(duration)
    if pace:
        parts.append(f"{pace}/km")
    if heart:
        parts.append(f"HF {heart}")
    if not parts and duration != "-":
        parts.append(duration)
    return " · ".join(parts) if parts else activity.name


def _format_lap_splits(
    laps: list[GarminLap], activity: GarminActivity | None = None
) -> list[str]:
    valid_laps = [
        lap for lap in laps if lap.distance_m and lap.duration_seconds
    ]
    if (
        len(valid_laps) == 1
        and activity is not None
        and activity.distance_km is not None
        and activity.duration_seconds is not None
    ):
        lap = valid_laps[0]
        same_distance = abs(
            lap.distance_m - activity.distance_km * 1000
        ) <= max(50, activity.distance_km * 10)
        same_duration = abs(
            lap.duration_seconds - activity.duration_seconds
        ) <= max(5, activity.duration_seconds * 0.01)
        if same_distance and same_duration:
            return []

    lines: list[str] = []
    for index, lap in enumerate(valid_laps, start=1):
        distance = format_km(lap.distance_m / 1000)
        distance_km = lap.distance_m / 1000
        calculated_pace = lap.duration_seconds / distance_km
        pace = lap.avg_pace_sec_per_km
        if (
            pace is None
            or abs(pace - calculated_pace) > max(10, calculated_pace * 0.1)
        ):
            pace = calculated_pace
        details = [_seconds_text(lap.duration_seconds)]
        if pace:
            details.append(f"{_pace_value(pace)}/km")
        heart = _hr(lap.avg_hr)
        if heart:
            details.append(f"HF {heart}")
        lines.append(f"{index}. {distance} km · {' · '.join(details)}")
    return lines


def _has_multiple_pace_segments(plan: str | None) -> bool:
    return bool(plan and len(PACE_SEGMENT_RE.findall(plan)) >= 2)


def _split_heading(row: PlanRow) -> str:
    if WorkoutType.RACE in row.workout_types:
        label = next(
            (line.strip() for line in (row.plan or "").splitlines() if line.strip()),
            None,
        )
        return f"{label} - Splits:" if label else "Wettkampf - Splits:"

    interval_label = (
        _interval_split_label(row.plan)
        if WorkoutType.INTERVALS in row.workout_types
        else None
    )
    if interval_label:
        return f"{interval_label} - Splits:"
    if WorkoutType.DEVELOPMENT_RUN in row.workout_types:
        return "Entwicklungs-DL - Splits:"
    if PROGRESSIVE_RUN_RE.search(row.plan or ""):
        return "Gesteigerter DL - Splits:"
    if _has_multiple_pace_segments(row.plan):
        return "Mehrteiliger DL - Splits:"
    if WorkoutType.INTERVALS in row.workout_types:
        return "Intervalle - Splits:"
    if WorkoutType.LONG_RUN in row.workout_types:
        return "Langer DL - Splits:"
    return "Lauf - Splits:"


def _append_lap_splits(
    lines: list[str], splits: list[str], heading: str = "Splits:"
) -> None:
    if not splits:
        return
    lines.append(heading)
    lines.extend(splits)


def _special_effort_label(plan: str | None) -> str | None:
    if not plan:
        return None
    labels: list[str] = []
    for line in plan.splitlines():
        if not SPECIAL_EFFORT_RE.search(line):
            continue
        line_specs: list[tuple[int, list[float]]] = []
        for match in INTERVAL_BLOCK_RE.finditer(line):
            sequence = match.group("sequence") or match.group("single") or ""
            distances = [
                float(value.replace(",", "."))
                for value in METER_RE.findall(sequence)
            ]
            if distances:
                line_specs.append((int(match.group("count")), distances))
        unit = "BAL" if BALLANLAUF_RE.search(line) else "Treppenlauf"
        detail = _distance_specs_label(line_specs)
        labels.append(f"{unit} {detail}".strip())
    return " + ".join(labels) if labels else None


def _distance_specs_label(specs: list[tuple[int, list[float]]]) -> str | None:
    labels: list[str] = []
    for repetitions, distances in specs:
        distance_label = "/".join(
            f"{distance:g}".replace(".", ",") for distance in distances
        )
        if len(distances) > 1:
            labels.append(f"{repetitions}x({distance_label})")
        elif repetitions > 1:
            labels.append(f"{repetitions}x{distance_label}")
        else:
            labels.append(distance_label)
    return " + ".join(labels) if labels else None


def _interval_plan_label(plan: str | None) -> str | None:
    if not plan:
        return None

    entries: list[tuple[int, str]] = []
    for line in plan.splitlines():
        if UNTRACKED_EFFORTS_RE.search(line):
            continue
        covered_spans: list[tuple[int, int]] = []
        for match in INTERVAL_BLOCK_RE.finditer(line):
            sequence = match.group("sequence") or match.group("single") or ""
            distances = [
                float(value.replace(",", "."))
                for value in METER_RE.findall(sequence)
            ]
            if not distances:
                continue

            sets = match.group("sets")
            count = match.group("count")
            count_max = match.group("count_max")
            repeat_label = (
                f"{sets}x" if sets else ""
            ) + str(count)
            if count_max:
                repeat_label += f"-{count_max}"
            distance_label = "/".join(
                f"{distance:g}".replace(".", ",") for distance in distances
            )
            if len(distances) > 1:
                label = f"{repeat_label}x({distance_label})"
            elif repeat_label == "1" and not sets and not count_max:
                label = distance_label
            else:
                label = f"{repeat_label}x{distance_label}"
            entries.append((match.start(), label))
            covered_spans.append(match.span())

        if "/" in line:
            for match in METER_RE.finditer(line):
                if any(start <= match.start() < end for start, end in covered_spans):
                    continue
                distance = float(match.group(1).replace(",", "."))
                entries.append(
                    (match.start(), f"{distance:g}".replace(".", ","))
                )

    return " + ".join(label for _position, label in sorted(entries)) or None


def _interval_split_label(plan: str | None) -> str | None:
    if not plan:
        return None

    time_labels = [
        f"{match.group('count')}x{match.group('minutes')}min"
        for line in plan.splitlines()
        if not UNTRACKED_EFFORTS_RE.search(line)
        for match in TIME_INTERVAL_BLOCK_RE.finditer(line)
    ]
    if time_labels:
        return " + ".join(time_labels)

    return _interval_plan_label(plan)


def _easy_hint(plan: str | None, label: str) -> float | None:
    if not plan:
        return None
    values = []
    for match in EASY_SEGMENT_RE.finditer(plan):
        segment = match.group(2).lower().rstrip(".")
        is_start = segment in {"einl", "eil"}
        if (label == "einl" and is_start) or (label == "ausl" and segment == "ausl"):
            values.append(float(match.group(1).replace(",", ".")))
    return max(values) if values else None


def _format_interval_session(
    row: PlanRow,
    activities: list[GarminActivity],
    laps_by_id: dict[str, list[GarminLap]],
) -> tuple[list[str], set[str]] | None:
    specs = parse_interval_specs(row.plan)
    time_specs = parse_time_interval_specs(row.plan)
    if not specs and not time_specs:
        return None

    candidates: list[
        tuple[int, GarminActivity, list[GarminLap], list[int]]
    ] = []
    for activity in activities:
        if activity_family(activity) not in RUN_TYPES:
            continue
        activity_laps = laps_by_id.get(activity.activity_id, [])
        selected_indices = (
            find_interval_lap_indices(activity_laps, specs)
            if specs
            else find_time_interval_lap_indices(activity_laps, time_specs)
        )
        selected = [activity_laps[index] for index in selected_indices]
        if selected:
            candidates.append(
                (len(selected), activity, selected, selected_indices)
            )
    if not candidates:
        return None

    candidates.sort(key=lambda item: (-item[0], item[1].activity_id))
    _count, interval_activity, selected, selected_indices = candidates[0]

    split_lines = _format_lap_splits(selected)
    if not split_lines:
        return None
    lines = [
        f"{_interval_split_label(row.plan) or 'Intervalle'} - Splits:",
        *split_lines,
    ]

    used = {interval_activity.activity_id}
    work_indices = list(selected_indices)
    special_result = _format_special_effort_splits(
        row, activities, laps_by_id
    )
    if special_result:
        special_activity_id, special_lines, special_indices = special_result
        if special_activity_id == interval_activity.activity_id:
            special_indices = [
                index for index in special_indices if index not in selected_indices
            ]
            special_laps = [
                laps_by_id[special_activity_id][index]
                for index in special_indices
            ]
            special_split_lines = _format_lap_splits(special_laps)
            if special_split_lines:
                special_lines = [
                    special_lines[0],
                    *special_split_lines,
                ]
                work_indices.extend(special_indices)
            else:
                special_lines = []
        if special_lines:
            used.add(special_activity_id)
            al_index = next(
                (index for index, line in enumerate(lines) if line.startswith("AL:")),
                len(lines),
            )
            lines[al_index:al_index] = special_lines

    others = [
        activity
        for activity in activities
        if activity.activity_id not in used
        and activity_family(activity) in RUN_TYPES
        and activity.distance_km is not None
    ]

    def pick(
        hint: float | None, candidates: list[GarminActivity] | None = None
    ) -> GarminActivity | None:
        candidates = candidates or others
        if hint is None or not candidates:
            return None
        activity = min(
            candidates, key=lambda item: abs((item.distance_km or 0) - hint)
        )
        return activity

    has_timing = interval_activity.start_local is not None
    before_interval = [
        activity
        for activity in others
        if has_timing
        and activity.start_local is not None
        and activity.start_local < interval_activity.start_local
    ]
    after_interval = [
        activity
        for activity in others
        if has_timing
        and activity.start_local is not None
        and activity.start_local > interval_activity.start_local
    ]
    easy_start = pick(_easy_hint(row.plan, "einl"), before_interval)
    if easy_start:
        lines.insert(0, f"EL: {format_km(easy_start.distance_km)} km")
        used.add(easy_start.activity_id)
        others = [activity for activity in others if activity.activity_id not in used]
    elif _easy_hint(row.plan, "einl") is not None:
        prefix_laps = laps_by_id.get(interval_activity.activity_id, [])[
            : min(work_indices)
        ]
        prefix_distance = sum(lap.distance_m or 0 for lap in prefix_laps)
        if prefix_distance > 0:
            lines.insert(0, f"EL: {format_km(prefix_distance / 1000)} km")

    after_interval = [
        activity
        for activity in after_interval
        if activity.activity_id not in used
    ]
    easy_end = pick(_easy_hint(row.plan, "ausl"), after_interval)
    if easy_end:
        lines.append(f"AL: {format_km(easy_end.distance_km)} km")
        used.add(easy_end.activity_id)
    elif _easy_hint(row.plan, "ausl") is not None:
        suffix_laps = laps_by_id.get(interval_activity.activity_id, [])[
            max(work_indices) + 1 :
        ]
        suffix_distance = sum(lap.distance_m or 0 for lap in suffix_laps)
        if suffix_distance > 0:
            lines.append(f"AL: {format_km(suffix_distance / 1000)} km")

    return lines, used


def _format_special_effort_splits(
    row: PlanRow,
    activities: list[GarminActivity],
    laps_by_id: dict[str, list[GarminLap]],
) -> tuple[str, list[str], list[int]] | None:
    specs = parse_special_effort_specs(row.plan)
    if not specs:
        return None

    candidates: list[tuple[int, GarminActivity, list[GarminLap], list[int]]] = []
    for activity in activities:
        if activity_family(activity) not in RUN_TYPES:
            continue
        activity_laps = laps_by_id.get(activity.activity_id, [])
        indices = find_special_effort_lap_indices(activity_laps, specs)
        selected = [activity_laps[index] for index in indices]
        if selected:
            candidates.append((len(selected), activity, selected, indices))
    if not candidates:
        return None

    candidates.sort(key=lambda item: (-item[0], item[1].activity_id))
    _count, activity, selected, indices = candidates[0]
    split_lines = _format_lap_splits(selected)
    if not split_lines:
        return None
    label = _special_effort_label(row.plan) or "Lauf-ABC"
    return (
        activity.activity_id,
        [f"{label} - Splits:", *split_lines],
        indices,
    )


def _planned_easy_segment_before_special(
    plan: str | None,
) -> tuple[str | None, float | None]:
    if not plan:
        return None, None
    before: list[str] = []
    for line in plan.splitlines():
        if SPECIAL_EFFORT_RE.search(line):
            break
        before.append(line)
    if not before:
        return None, None
    preceding_plan = "\n".join(before)
    warmup = next(
        (
            match
            for match in EASY_SEGMENT_RE.finditer(preceding_plan)
            if match.group(2).lower().rstrip(".") in {"einl", "eil"}
        ),
        None,
    )
    distance = warmup or re.search(
        r"(\d+(?:[.,]\d+)?)\s*km\s*(?:DL|GA1DL)\b",
        preceding_plan,
        re.IGNORECASE,
    )
    if not warmup and not re.search(
        r"\b(?:DL|GA1DL)\b", preceding_plan, re.IGNORECASE
    ):
        return None, None
    target_km = (
        float(distance.group(1).replace(",", ".")) if distance else None
    )
    return ("EL" if warmup else "DL"), target_km


def _format_lap_segment(laps: list[GarminLap]) -> str | None:
    valid_laps = [
        lap
        for lap in laps
        if lap.distance_m and lap.duration_seconds
    ]
    distance_m = sum(lap.distance_m or 0 for lap in valid_laps)
    duration = sum(lap.duration_seconds or 0 for lap in valid_laps)
    if distance_m <= 0 or duration <= 0:
        return None

    parts = [
        f"{format_km(distance_m / 1000)} km",
        f"{_pace_value(duration / (distance_m / 1000))}/km",
    ]
    hr_laps = [lap for lap in valid_laps if lap.avg_hr is not None]
    hr_duration = sum(lap.duration_seconds or 0 for lap in hr_laps)
    if hr_duration:
        avg_hr = sum(
            (lap.avg_hr or 0) * (lap.duration_seconds or 0)
            for lap in hr_laps
        ) / hr_duration
        parts.append(f"HF {int(round(avg_hr))}")
    return " · ".join(parts)


def _has_deviation(
    row: PlanRow,
    activities: list[GarminActivity],
    laps_by_id: dict[str, list[GarminLap]],
    *,
    allow_optional_cross_training: bool = False,
) -> bool:
    if allow_optional_cross_training:
        activities = [
            activity
            for activity in activities
            if not is_optional_semi_activity(activity)
        ]
        if not activities:
            return False

    planned = set(row.workout_types) - {WorkoutType.UNKNOWN}
    if not planned:
        return True

    families = {activity_family(activity) for activity in activities}
    has_run = bool(families & RUN_TYPES)
    has_bike = WorkoutType.BIKE in families
    has_strength = WorkoutType.STRENGTH in families
    plans_run = bool(planned & RUN_TYPES)
    plans_bike = WorkoutType.BIKE in planned
    plans_strength = WorkoutType.STRENGTH in planned

    if WorkoutType.REST in planned and (has_run or has_bike or has_strength):
        return True
    if plans_run and not has_run:
        return True
    if plans_bike and not has_bike:
        return True
    if plans_strength and not (has_strength or has_run or has_bike):
        return True
    if has_bike and not plans_bike:
        return True
    if has_run and not plans_run and not plans_bike:
        return True
    if has_strength and not plans_strength and not (plans_run or plans_bike):
        return True

    if WorkoutType.RACE in planned:
        return False

    run_activities = [
        activity for activity in activities if activity_family(activity) in RUN_TYPES
    ]
    actual_intervals = any(
        looks_like_interval_session(laps_by_id.get(activity.activity_id, []))
        for activity in run_activities
    )
    interval_specs = parse_interval_specs(row.plan)
    time_interval_specs = parse_time_interval_specs(row.plan)
    if interval_specs or time_interval_specs:
        has_detailed_laps = any(
            len(laps_by_id.get(activity.activity_id, [])) > 1
            for activity in run_activities
        )
        matches_planned_intervals = any(
            (
                find_interval_laps(
                    laps_by_id.get(activity.activity_id, []), interval_specs
                )
                if interval_specs
                else find_time_interval_laps(
                    laps_by_id.get(activity.activity_id, []), time_interval_specs
                )
            )
            for activity in run_activities
        )
        return has_detailed_laps and not matches_planned_intervals
    if UNTRACKED_EFFORTS_RE.search(row.plan or ""):
        return False
    return actual_intervals


def format_result(
    row: PlanRow,
    match: ActivityMatch,
    *,
    laps: list[GarminLap] | None = None,
    laps_by_id: dict[str, list[GarminLap]] | None = None,
    notes: str | None = None,
    resolve_branch: bool = False,
    allow_optional_cross_training: bool = False,
) -> str:
    if row.branch_hint and not resolve_branch:
        return "[Wettkampf-Entscheidung noetig]"

    if match.activity is None:
        wants_rest = WorkoutType.REST in row.workout_types or "frei" in (
            row.plan or ""
        ).lower()
        return "kein Training" if wants_rest else "nicht gefunden"

    lap_map = dict(laps_by_id or {})
    if laps is not None and match.activity.activity_id:
        lap_map.setdefault(match.activity.activity_id, laps)

    if WorkoutType.RACE in row.workout_types:
        # On a race day, separately recorded warm-up/cool-down activities are
        # not part of the race result written into the plan.
        activities = [match.activity]
    else:
        activities = sorted(
            [match.activity, *match.alternatives],
            key=lambda activity: (
                activity.start_local is None,
                activity.start_local.isoformat() if activity.start_local else "",
            ),
        )
    deviation = (
        DEVIATION_MARKER
        if _has_deviation(
            row,
            activities,
            lap_map,
            allow_optional_cross_training=allow_optional_cross_training,
        )
        else None
    )

    if (
        WorkoutType.RACE not in row.workout_types
        and WorkoutType.INTERVALS in row.workout_types
    ):
        interval_result = _format_interval_session(row, activities, lap_map)
        if interval_result:
            interval_lines, used_activity_ids = interval_result
            lines = list(interval_lines)
            lines.extend(
                "Weitere Garmin-Aktivität: "
                f"{_format_activity(activity, row.workout_types, lap_map.get(activity.activity_id, []))}"
                for activity in activities
                if activity.activity_id not in used_activity_ids
            )
            if deviation:
                lines.insert(0, deviation)
            if notes and notes.strip():
                lines.append(notes.strip())
            return "\n".join(lines)

    special_effort_result = (
        _format_special_effort_splits(row, activities, lap_map)
        if WorkoutType.RACE not in row.workout_types
        else None
    )
    visible_activities = activities
    if (
        special_effort_result
        and special_effort_result[0] != match.activity.activity_id
    ):
        visible_activities = [
            activity
            for activity in activities
            if activity.activity_id != special_effort_result[0]
        ]

    lines = [
        _format_activity(
            activity,
            row.workout_types,
            lap_map.get(activity.activity_id, []),
        )
        for activity in visible_activities
    ]

    if special_effort_result:
        primary_index = next(
            (
                index
                for index, activity in enumerate(visible_activities)
                if activity.activity_id == match.activity.activity_id
            ),
            0,
        )
        special_activity_id, special_lines, special_indices = special_effort_result
        if special_activity_id == match.activity.activity_id:
            activity_laps = lap_map.get(special_activity_id, [])
            preceding = [
                lap
                for index, lap in enumerate(activity_laps)
                if index < special_indices[0]
            ]
            easy_segment_kind, target_km = _planned_easy_segment_before_special(
                row.plan
            )
            prefix_distance_km = sum(
                lap.distance_m or 0 for lap in preceding
            ) / 1000
            if (
                easy_segment_kind is not None
                and preceding
                and (
                    target_km is None
                    or abs(prefix_distance_km - target_km)
                    <= max(0.5, target_km * 0.15)
                )
            ):
                segment_result = _format_lap_segment(preceding)
                if segment_result:
                    lines[primary_index] = (
                        f"EL: {format_km(prefix_distance_km)} km"
                        if easy_segment_kind == "EL"
                        else segment_result
                    )
            lines[primary_index + 1 : primary_index + 1] = special_lines

            after_plan = False
            has_cooldown = False
            for line in (row.plan or "").splitlines():
                if SPECIAL_EFFORT_RE.search(line):
                    after_plan = True
                    continue
                if after_plan and EASY_SEGMENT_RE.search(line):
                    if "ausl" in line.casefold():
                        has_cooldown = True
            if has_cooldown and special_indices[-1] + 1 < len(activity_laps):
                cooldown = _format_lap_segment(
                    activity_laps[special_indices[-1] + 1 :]
                )
                if cooldown:
                    lines.append(f"AL: {cooldown}")
        else:
            lines[primary_index + 1 : primary_index + 1] = special_lines

    if WorkoutType.RACE in row.workout_types and row.plan:
        label = next(
            (part.strip() for part in row.plan.splitlines() if part.strip()), None
        )
        if label and lines:
            main_index = next(
                (
                    index
                    for index, activity in enumerate(activities)
                    if activity.activity_id == match.activity.activity_id
                ),
                0,
            )
            main_result = lines[main_index]
            activity_name = match.activity.name
            if activity_name and main_result.startswith(activity_name):
                lines[main_index] = label + main_result[len(activity_name) :]
            else:
                lines.insert(main_index, label)

    if (
        WorkoutType.RACE in row.workout_types
        and activity_family(match.activity) in RUN_TYPES
        and laps
    ):
        _append_lap_splits(
            lines,
            _format_lap_splits(laps, match.activity),
            _split_heading(row),
        )

    has_untracked_efforts = bool(
        UNTRACKED_EFFORTS_RE.search(row.plan or "")
    ) and not parse_interval_specs(row.plan)
    individual_splits = (
        WorkoutType.DEVELOPMENT_RUN in row.workout_types
        or bool(PROGRESSIVE_RUN_RE.search(row.plan or ""))
        or _has_multiple_pace_segments(row.plan)
    )
    if (
        laps
        and WorkoutType.RACE not in row.workout_types
        and activity_family(match.activity) == WorkoutType.EASY_RUN
    ):
        if individual_splits:
            _append_lap_splits(
                lines,
                _format_lap_splits(laps, match.activity),
                _split_heading(row),
            )
        elif (
            not has_untracked_efforts
            and (
                WorkoutType.INTERVALS in row.workout_types
                or WorkoutType.LONG_RUN in row.workout_types
            )
        ):
            _append_lap_splits(
                lines,
                _format_lap_splits(laps, match.activity),
                _split_heading(row),
            )

    if notes and notes.strip():
        lines.append(notes.strip())
    if deviation:
        lines.insert(0, deviation)

    return "\n".join(lines)
