from __future__ import annotations

import re
from dataclasses import dataclass

from .activity_mapper import HALF_MARATHON_RACE_REASON
from .models import BranchGroup, PlanRow, WorkoutType

NO_RACE_RE = re.compile(
    r"kein\s+wettkampf|ohne\s+wettkampf|kann\s+auch\s+mit\s+gps|mit\s+gps",
    re.IGNORECASE,
)
CONDITIONAL_EVENT_RE = re.compile(
    r"\bwenn\s+(?!kein\b|ohne\b|wettkampf\b|race\b)([\w.-]+)",
    re.IGNORECASE,
)
RACE_RE = re.compile(
    r"(?<!kein\s)(?<!ohne\s)(?:\bwettkampf\b|\brace\b|\brennen\b|\bwk\b)",
    re.IGNORECASE,
)
RACE_NAME_RE = re.compile(
    r"lauf|cross|race|rennen|wettkampf|\bwk\b|silvester|stadtlauf|testlauf",
    re.IGNORECASE,
)
RACE_EVENT_LABEL_RE = re.compile(
    r"\b(?:cross(?:lauf)?|race|rennen|wettkampf|silvesterlauf|stadtlauf|"
    r"testlauf|meisterschaft)\b",
    re.IGNORECASE,
)
PREFIX_RE = re.compile(
    r"^\s*\(?(?:wenn|falls|je\s+nachdem|alternativ|oder|kann\s+auch)\b[^\n:]*:?\s*\)?$",
    re.IGNORECASE,
)

RACE_SCENARIO = "race"
NO_RACE_SCENARIO = "no_race"
UNKNOWN_SCENARIO = "unknown"


@dataclass
class BranchDecision:
    group_id: int
    week_number: int | None
    scenario: str
    source: str
    evidence: str


def alternative_scenario(hint: str | None) -> str:
    if not hint:
        return UNKNOWN_SCENARIO
    if NO_RACE_RE.search(hint):
        return NO_RACE_SCENARIO
    if RACE_RE.search(hint) or CONDITIONAL_EVENT_RE.search(hint):
        return RACE_SCENARIO
    return UNKNOWN_SCENARIO


def strip_alternative_prefix(text: str | None) -> str:
    if not text:
        return ""
    lines = [line.strip() for line in str(text).splitlines()]
    if not lines:
        return ""
    first = PREFIX_RE.sub("", lines[0]).strip()
    remaining = lines[1:]
    if first:
        remaining = [first] + remaining
    return "\n".join(part for part in remaining if part).strip()


def detect_scenario(rows: list[PlanRow], matches: dict) -> tuple[str, str]:
    for row in rows:
        event_label = bool(
            row.result
            and "\n" not in row.result
            and not re.search(r"\bHF\b|\d{1,2}:\d{2}|/km", row.result, re.I)
            and not re.match(
                r"^\s*(?:kein|keine|nicht|abgesagt|notiz)\b",
                row.result,
                re.I,
            )
            and RACE_EVENT_LABEL_RE.search(row.result)
        )
        if WorkoutType.RACE not in row.workout_types and not event_label:
            continue
        match = matches.get(row.row)
        activity = match.activity if match else None
        if activity is None:
            continue
        if event_label or RACE_NAME_RE.search(activity.name):
            return RACE_SCENARIO, f"race activity: {activity.name}"
    for row in rows:
        match = matches.get(row.row)
        if (
            match
            and match.activity
            and HALF_MARATHON_RACE_REASON in match.reasons
        ):
            return RACE_SCENARIO, f"half-marathon activity: {match.activity.name}"
    for row in rows:
        hint = row.branch_hint or ""
        event = CONDITIONAL_EVENT_RE.search(hint)
        if not event:
            continue
        location = event.group(1).casefold()
        for candidate in rows:
            match = matches.get(candidate.row)
            activities = (
                [match.activity, *match.alternatives]
                if match and match.activity
                else []
            )
            for activity in activities:
                if location in (activity.name or "").casefold():
                    return RACE_SCENARIO, f"conditional event activity: {activity.name}"

    for row in rows:
        if WorkoutType.RACE not in row.workout_types:
            continue
        match = matches.get(row.row)
        if match and match.activity:
            return NO_RACE_SCENARIO, f"no race activity: {match.activity.name}"
    return NO_RACE_SCENARIO, "no race activity found"


def choose_plan(row: PlanRow, scenario: str) -> tuple[str | None, bool]:
    """Return (plan_text, used_alternative)."""
    hint = row.result or row.branch_hint
    alternative = alternative_scenario(hint)
    if alternative == scenario and hint:
        return strip_alternative_prefix(hint), True
    return row.plan, False
