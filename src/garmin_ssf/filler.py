from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import date

from .activity_mapper import (
    HALF_MARATHON_RACE_REASON,
    find_shifted_workout_rows,
    is_optional_semi_note,
    match_plan_rows,
)
from .branch_resolution import (
    BranchDecision,
    RACE_SCENARIO,
    UNKNOWN_SCENARIO,
    alternative_scenario,
    choose_plan,
    detect_scenario,
)
from .excel_writer import CellChange, plan_change, result_change
from .models import (
    DEVIATION_MARKER,
    ActivityMatch,
    GarminActivity,
    GarminLap,
    PlanRow,
    RowKind,
    TrainingPlan,
    WorkoutType,
)
from .result_formatter import format_result
from .workout_classifier import classify_workout, extract_planned_km
from .workbook import filter_plan

RACE_TITLE_RE = re.compile(
    r"\b(?:wettkampf|race|run|cross(?:lauf)?|jump\s*(?:u\.|and|&)?\s*run|stadtlauf|hm|marathon|"
    r"halbmarathon|crosslauf|straßenlauf|strassenlauf|rennen|meisterschaft)\b",
    re.IGNORECASE,
)
PLAN_HINT_RE = re.compile(
    r"\b(?:DL|GA1DL|GA2DL|Gym\.?|Stabi|Kraft|Koordination|Steig\w*|TP|GP|BS|"
    r"einl\.?|ausl\.?|Intervalle?)\b"
    r"|\b\d+\s*[x×]\s*\d+(?:[.,]\d+)?\s*m\b",
    re.IGNORECASE,
)
SHIFT_NOTE_RE = re.compile(r"^Einheit auf .+ verschoben$")
RESULT_SIGNATURE_RE = re.compile(
    r"(?:"
    r"\b\d+(?:[.,]\d+)?\s*km\s*[·–]\s*\d{1,2}:\d{2}/km"
    r"|\bRad:\s*\d+(?:[.,]\d+)?\s*km\s*[·–]\s*\d{1,2}:\d{2}"
    r"|^\s*EL:\s*\d"
    r"|^\s*\d+\s*[x×]\s*\d+\s*:\s*\d"
    r"|^\s*\d+(?:[.,]\d+)?\s*:\s*\d{1,2}:\d{2}"
    r")",
    re.IGNORECASE | re.MULTILINE,
)

@dataclass
class FillPlan:
    changes: list[CellChange]
    decisions: list[BranchDecision]
    matches: dict[int, ActivityMatch]
    activity_count: int


def _is_race(row: PlanRow) -> bool:
    return WorkoutType.RACE in row.workout_types


def _existing_note(value: str | None) -> str | None:
    if not value:
        return None
    for line in str(value).splitlines():
        stripped = line.strip()
        if stripped.casefold().startswith("notiz:"):
            note = stripped[len("notiz:") :].strip()
            return note or None
    return None


def _note_for_row(
    row: PlanRow, notes: dict[int, str | None] | None
) -> str | None:
    if notes is not None and row.row in notes:
        return notes[row.row]
    return row.manual_note or _existing_note(row.result)


def _note_only_change(
    row: PlanRow, note: str | None, *, clear: bool = False
) -> CellChange | None:
    current = (row.result or "").strip()
    existing_note = row.manual_note or _existing_note(current)
    if not clear and (not note or not note.strip()):
        return None
    if existing_note:
        if current == existing_note:
            current = ""
        elif current.endswith(f"\n{existing_note}"):
            current = current[: -(len(existing_note) + 1)].strip()
        else:
            lines = []
            for line in current.splitlines():
                stripped = line.strip()
                if (
                    stripped.casefold().startswith("notiz:")
                    and stripped[len("notiz:") :].strip() == existing_note
                ):
                    continue
                lines.append(line)
            current = "\n".join(lines).strip()
    if clear:
        if not existing_note:
            return None
        new = current
        italic_note = None
    else:
        text = (note or "").strip()
        if existing_note == text:
            return None
        new = f"{current}\n{text}" if current else text
        italic_note = text
    if new == (row.result or "").strip():
        return None
    return CellChange(
        row.row,
        "D",
        row.result,
        new,
        "manual-note",
        italic_note=italic_note,
        bold_ranges=_result_bold_ranges(row, new),
        italic_ranges=_result_italic_ranges(new),
    )


def _result_bold_ranges(
    row: PlanRow, value: str
) -> tuple[tuple[int, int], ...]:
    if WorkoutType.RACE in row.workout_types:
        label = next(
            (line.strip() for line in (row.plan or "").splitlines() if line.strip()),
            None,
        )
        if label and value.startswith(f"{label} · "):
            start = len(label) + 3
            end = value.find("\n", start)
            return ((start, len(value) if end < 0 else end),)
        return ()

    if WorkoutType.INTERVALS not in row.workout_types:
        return ()

    ranges: list[tuple[int, int]] = []
    offset = 0
    for line in value.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        if (
            re.match(r"^\d+\s*[x×]\s*(?:\(|\d)", content)
            or re.match(r"^\d+(?:[.,]\d+)?\s*:\s*\d{1,2}:\d{2}\b", content)
            or re.match(r"^\d+\.\s+\d+(?:[.,]\d+)?\s+km\b", content)
            or content.startswith("HF ")
        ):
            ranges.append((offset, offset + len(content)))
        offset += len(line)
    return tuple(ranges)


def _result_italic_ranges(value: str) -> tuple[tuple[int, int], ...]:
    if value == DEVIATION_MARKER or value.startswith(f"{DEVIATION_MARKER}\n"):
        return ((0, len(DEVIATION_MARKER)),)
    return ()


def _plan_from_result(row: PlanRow) -> str | None:
    value = (row.result or "").strip()
    if not value or is_race_label_only(row):
        return None

    note = row.manual_note or _existing_note(value)
    lines = []
    for line in value.splitlines():
        stripped = line.strip()
        if note and stripped == note:
            continue
        if stripped.casefold().startswith("notiz:"):
            continue
        lines.append(line)
    content = "\n".join(lines).strip()
    if content.casefold().startswith(DEVIATION_MARKER.casefold()):
        content = content[len(DEVIATION_MARKER) :].lstrip(" :\n")
    if RESULT_SIGNATURE_RE.search(content) or not PLAN_HINT_RE.search(content):
        return None

    workout_types = classify_workout(content)
    planned_workouts = {
        WorkoutType.RACE,
        WorkoutType.LONG_RUN,
        WorkoutType.INTERVALS,
        WorkoutType.DEVELOPMENT_RUN,
        WorkoutType.EASY_RUN,
        WorkoutType.BIKE,
        WorkoutType.STRENGTH,
    }
    if not planned_workouts.intersection(workout_types):
        return None
    return content


def _format_existing_interval_result(
    row: PlanRow, note: str | None
) -> CellChange | None:
    if not row.result or WorkoutType.INTERVALS not in row.workout_types:
        return None

    bold_ranges = _result_bold_ranges(row, row.result)
    if not bold_ranges:
        return None
    italic_ranges = _result_italic_ranges(row.result)
    if (
        not row.result_base_bold
        and row.result_bold_ranges == bold_ranges
        and all(item in row.result_italic_ranges for item in italic_ranges)
    ):
        return None

    return result_change(
        row.row,
        row.result,
        row.content_kind,
        row.result,
        italic_note=note,
        bold_ranges=bold_ranges,
        italic_ranges=italic_ranges,
        format_only=True,
    )


def is_race_label_only(row: PlanRow) -> bool:
    if not row.result:
        return False
    normalize = lambda value: " ".join(value.split()).casefold()
    result = normalize(row.result)

    plan_label = next(
        (line.strip() for line in (row.plan or "").splitlines() if line.strip()),
        None,
    )
    if _is_race(row) and plan_label and result == normalize(plan_label):
        return True

    # Event titles are sometimes entered directly in D, even when column C
    # contains no race workout. Recognize standalone titles, not result lines.
    if "\n" in row.result or " · " in row.result:
        return False
    if re.search(r"\bHF\b|\d{1,2}:\d{2}|/km", row.result, re.IGNORECASE):
        return False
    if re.match(r"^\s*(?:kein|keine|nicht|abgesagt|notiz)\b", row.result, re.IGNORECASE):
        return False
    return bool(RACE_TITLE_RE.search(row.result))


def _is_completed_race_title(row: PlanRow, match: ActivityMatch) -> bool:
    if not is_race_label_only(row) or match.activity is None:
        return False
    if _is_race(row) or match.alternatives:
        return True

    title_words = [
        word.casefold()
        for word in re.findall(r"[^\W_]+", row.result or "", re.UNICODE)
        if len(word) >= 5
        and word.casefold()
        not in {
            "wettkampf",
            "geländelauf",
            "gelandelauf",
            "stadtlauf",
            "halbmarathon",
            "crosslauf",
            "meisterschaft",
        }
    ]
    activity_words = [
        word.casefold()
        for word in re.findall(r"[^\W_]+", match.activity.name or "", re.UNICODE)
    ]
    return any(
        title.startswith(activity) or activity.startswith(title)
        for title in title_words
        for activity in activity_words
        if min(len(title), len(activity)) >= 5
    )


def _inferred_race_title(activity) -> str:
    activity_name = (activity.name or "").strip()
    if RACE_TITLE_RE.search(activity_name):
        return activity_name
    location = re.sub(
        r"\s+(?:laufen|running|run)$",
        "",
        activity_name,
        flags=re.IGNORECASE,
    ).strip()
    return f"Halbmarathon {location}" if location else "Halbmarathon"


def _format_row_as_inferred_race(
    row: PlanRow, match: ActivityMatch
) -> PlanRow:
    if (
        match.activity is None
        or HALF_MARATHON_RACE_REASON not in match.reasons
        or WorkoutType.RACE in row.workout_types
    ):
        return row
    return replace(
        row,
        plan=_inferred_race_title(match.activity),
        workout_types=[WorkoutType.RACE],
    )


def _upsert_plan_change(
    changes: list[CellChange], row: PlanRow, proposed_plan: str | None
) -> None:
    replacement = plan_change(row.row, row.plan, proposed_plan)
    existing_index = next(
        (
            index
            for index, change in enumerate(changes)
            if change.row == row.row and change.column == "C"
        ),
        None,
    )
    if existing_index is None:
        if replacement:
            changes.append(replacement)
    elif replacement:
        changes[existing_index] = replacement
    else:
        changes.pop(existing_index)


def _rebuild_empty_result(row: PlanRow, note: str | None) -> CellChange | None:
    note_text = note.strip() if note and note.strip() else None
    if row.result == note_text:
        return None
    return CellChange(
        row.row,
        "D",
        row.result,
        note_text,
        "manual-note" if note_text else "clear",
        italic_note=note_text,
    )


def _shift_note(target: PlanRow) -> str:
    target_day = target.weekday
    if not target_day:
        target_day = (
            "Montag",
            "Dienstag",
            "Mittwoch",
            "Donnerstag",
            "Freitag",
            "Samstag",
            "Sonntag",
        )[target.date.weekday()]
    return f"Einheit auf {target_day}, {target.date:%d.%m.%Y} verschoben"


def _shift_note_change(row: PlanRow, value: str) -> CellChange | None:
    current = (row.result or "").strip()
    if current == value:
        return None
    if current and not SHIFT_NOTE_RE.fullmatch(current):
        return None
    return CellChange(
        row.row,
        "D",
        row.result,
        value,
        "shifted",
        italic_ranges=((0, len(value)),),
    )


def _combined_notes(
    note: str | None, shift_note: str | None
) -> str | None:
    note = note.strip() if note and note.strip() else None
    if note and shift_note:
        return f"{note}\n{shift_note}"
    return note or shift_note


def _laps_for(
    match: ActivityMatch, laps_by_id: dict[str, list[GarminLap]]
) -> list[GarminLap]:
    if match.activity is None:
        return []
    return laps_by_id.get(match.activity.activity_id, [])


def build_fill_plan(
    plan: TrainingPlan,
    *,
    activities: list[GarminActivity] | None = None,
    laps_by_id: dict[str, list[GarminLap]] | None = None,
    scenario_override: str | None = None,
    notes: dict[int, str | None] | None = None,
) -> FillPlan:
    activities = activities or []
    laps_by_id = laps_by_id or {}
    plan = filter_plan(plan, date_to=date.today())
    if not any(
        row.kind == RowKind.DAY and row.date is not None
        for row in plan.rows
    ):
        return FillPlan(
            changes=[],
            decisions=[],
            matches={},
            activity_count=0,
        )

    matches = match_plan_rows(plan.rows, activities)
    shifted_rows = find_shifted_workout_rows(plan.rows, matches)
    rows_by_number = {row.row: row for row in plan.rows}
    shifted_sources_by_target = {
        target.row: rows_by_number[source_row]
        for source_row, target in shifted_rows.items()
    }
    shift_notes = {
        row_number: _shift_note(target)
        for row_number, target in shifted_rows.items()
        if matches[row_number].activity is not None
        or not rows_by_number[row_number].result
        or SHIFT_NOTE_RE.fullmatch(rows_by_number[row_number].result.strip())
    }

    changes: list[CellChange] = []
    decisions: list[BranchDecision] = []
    branch_rows: set[int] = set()
    scenarios_by_week: dict[int | None, str] = {}
    conditional_scenarios_by_week: dict[int | None, set[str]] = {}
    race_event_weeks = {
        row.week_number
        for row in plan.rows
        if is_race_label_only(row)
        and (match := matches.get(row.row)) is not None
        and match.activity is not None
    }

    for branch in plan.branches:
        rows = [
            row for row in plan.rows if row.branch_group == branch.id
        ]
        branch_rows.update(row.row for row in rows)
        conditional_scenarios = {
            alternative
            for row in rows
            if (alternative := alternative_scenario(row.branch_hint))
            != UNKNOWN_SCENARIO
        }
        conditional_scenarios_by_week[branch.week_number] = conditional_scenarios
        scenario_rows = [
            row for row in plan.rows if row.week_number == branch.week_number
        ]

        if scenario_override:
            scenario, source = scenario_override, "flag"
        else:
            scenario, source = detect_scenario(scenario_rows, matches)
        scenarios_by_week[branch.week_number] = scenario

        decisions.append(
            BranchDecision(
                group_id=branch.id,
                week_number=branch.week_number,
                scenario=scenario,
                source=source,
                evidence=branch.evidence,
            )
        )

        for row in rows:
            note = _note_for_row(row, notes)
            clear_note = (
                notes is not None
                and row.row in notes
                and notes[row.row] is None
            )
            proposed_plan, _used_alternative = choose_plan(row, scenario)
            change = plan_change(row.row, row.plan, proposed_plan)
            if change:
                changes.append(change)
            result_row = replace(
                row,
                plan=proposed_plan,
                workout_types=classify_workout(proposed_plan),
                planned_km=extract_planned_km(proposed_plan),
            )

            match = matches.get(row.row)
            if match is None or match.activity is None:
                if is_optional_semi_note(row.result) and not clear_note:
                    continue
                empty_result = (
                    _shift_note_change(row, shift_notes[row.row])
                    if row.row in shift_notes and not note
                    else _rebuild_empty_result(row, note)
                )
                if empty_result:
                    changes.append(empty_result)
                continue

            original_plan = result_row.plan
            result_row = _format_row_as_inferred_race(result_row, match)
            if result_row.plan != original_plan:
                _upsert_plan_change(changes, row, result_row.plan)
            proposed_result = format_result(
                result_row,
                match,
                laps=_laps_for(match, laps_by_id),
                laps_by_id=laps_by_id,
                notes=note,
                resolve_branch=True,
                allow_optional_cross_training=is_optional_semi_note(
                    row.result
                ),
            )
            bold_ranges = _result_bold_ranges(result_row, proposed_result)
            italic_ranges = _result_italic_ranges(proposed_result)
            change = result_change(
                row.row,
                row.result,
                row.content_kind,
                proposed_result,
                force=True,
                is_branch=True,
                italic_note=note,
                bold_ranges=bold_ranges,
                italic_ranges=italic_ranges,
                format_only=(
                    row.result == proposed_result
                    and (
                        row.result_base_bold
                        or row.result_bold_ranges != bold_ranges
                        or any(
                            item not in row.result_italic_ranges
                            for item in italic_ranges
                        )
                    )
                ),
            )
            if change is None:
                change = _format_existing_interval_result(result_row, note)
            if change is None:
                change = _note_only_change(row, note, clear=clear_note)
            if change:
                changes.append(change)

    for week_number in race_event_weeks:
        scenarios_by_week.setdefault(
            week_number, scenario_override or RACE_SCENARIO
        )

    for row in plan.rows:
        if row.kind != RowKind.DAY or row.row in branch_rows:
            continue
        match = matches.get(row.row)
        if (
            not (row.plan or "").strip()
            and row.workout_types == [WorkoutType.UNKNOWN]
            and (match is None or match.activity is None)
            and not row.result
        ):
            continue
        note = _note_for_row(row, notes)
        clear_note = (
            notes is not None
            and row.row in notes
            and notes[row.row] is None
        )
        transferred_plan = _plan_from_result(row)
        applicable_scenarios = conditional_scenarios_by_week.get(
            row.week_number, set()
        )
        active_event_scenario = (
            row.week_number in race_event_weeks
            and scenarios_by_week.get(row.week_number) == RACE_SCENARIO
        )
        if (
            scenarios_by_week.get(row.week_number) not in applicable_scenarios
            and not active_event_scenario
        ):
            transferred_plan = None
        result_row = row
        if transferred_plan:
            change = plan_change(row.row, row.plan, transferred_plan)
            if change:
                changes.append(change)
            result_row = replace(
                row,
                plan=transferred_plan,
                workout_types=classify_workout(transferred_plan),
                planned_km=extract_planned_km(transferred_plan),
            )
        if match is None or match.activity is None:
            if is_optional_semi_note(row.result) and not clear_note:
                continue
            empty_result = (
                _shift_note_change(row, shift_notes[row.row])
                if row.row in shift_notes and not note
                else _rebuild_empty_result(row, note)
            )
            if empty_result:
                changes.append(empty_result)
            continue

        race_title = row.result if _is_completed_race_title(row, match) else None
        if race_title:
            change = plan_change(row.row, row.plan, race_title)
            if change:
                changes.append(change)
            result_row = replace(
                result_row,
                plan=race_title,
                workout_types=[WorkoutType.RACE],
            )
        else:
            original_plan = result_row.plan
            result_row = _format_row_as_inferred_race(result_row, match)
            if result_row.plan != original_plan:
                _upsert_plan_change(changes, row, result_row.plan)
        if shifted_source := shifted_sources_by_target.get(row.row):
            result_row = replace(
                result_row,
                plan=shifted_source.plan,
                workout_types=shifted_source.workout_types,
                planned_km=shifted_source.planned_km,
            )
        result_notes = _combined_notes(note, shift_notes.get(row.row))

        proposed_result = format_result(
            result_row,
            match,
            laps=_laps_for(match, laps_by_id),
            laps_by_id=laps_by_id,
            notes=result_notes,
            allow_optional_cross_training=is_optional_semi_note(row.result),
        )
        bold_ranges = _result_bold_ranges(result_row, proposed_result)
        italic_ranges = _result_italic_ranges(proposed_result)
        change = result_change(
            row.row,
            row.result,
            row.content_kind,
            proposed_result,
            force=True,
            italic_note=result_notes,
            bold_ranges=bold_ranges,
            italic_ranges=italic_ranges,
            format_only=(
                row.result == proposed_result
                and (
                    row.result_base_bold
                    or row.result_bold_ranges != bold_ranges
                    or any(
                        item not in row.result_italic_ranges
                        for item in italic_ranges
                    )
                    )
                ),
        )
        if change is None:
            change = _format_existing_interval_result(result_row, note)
        if change is None:
            change = _note_only_change(row, note, clear=clear_note)
        if change:
            changes.append(change)

    return FillPlan(
        changes=changes,
        decisions=decisions,
        matches=matches,
        activity_count=len(activities),
    )
