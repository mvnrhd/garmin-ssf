from __future__ import annotations

import re

from .models import WorkoutType

WORKOUT_PATTERNS: list[tuple[WorkoutType, re.Pattern[str]]] = [
    (
        WorkoutType.RACE,
        re.compile(
            r"(?:wettkampf|stadtlauf|silvesterlauf|testlauf|halbmarathon|"
            r"\bmarathon\b|\bhm\b|\bwk\b|rennen)",
            re.IGNORECASE,
        ),
    ),
    (
        WorkoutType.LONG_RUN,
        re.compile(
            r"(?:\b(?:[2-9]\d|\d{3,})\s*km\s*DL\b|\bGA1DL\s+lang\b|\bDL\s*\([^)]*<150"
            r"|\bSonntag\s*<150\b|\blange[rn]?\s+TL\b)",
            re.IGNORECASE,
        ),
    ),
    (
        WorkoutType.DEVELOPMENT_RUN,
        re.compile(
            r"(?:entw\.?\s*-?\s*DL\b|entwicklungs?dl\b|\bGA2DL\b|zügige[rn]?\s+DL\b)",
            re.IGNORECASE,
        ),
    ),
    (
        WorkoutType.INTERVALS,
        re.compile(
            r"(?:\bBS\b|\bTP\b|\bGA2(?!DL)\b|\bIntervalle?\b|\bSteiger\w*\b"
            r"|\bSprints?\b|\bSteig\.(?=\s|$)|\b\d+(?:[.,]\d+)?\s*m\b"
            r"|\d+\s*[x×]\s*\d+\s*m\b)",
            re.IGNORECASE,
        ),
    ),
    (
        WorkoutType.EASY_RUN,
        re.compile(r"(?:\bDL\b|\bGA1DL\b)", re.IGNORECASE),
    ),
    (
        WorkoutType.BIKE,
        re.compile(
            r"(?:\brad\b|ergometer|inliner|stepper|aqua|freistil|indoor.?rad)",
            re.IGNORECASE,
        ),
    ),
    (
        WorkoutType.STRENGTH,
        re.compile(
            r"(?:stabi|kraft|gym|gymnastik|dehnen|fußstabi|fussstabi|treppe|koordination)",
            re.IGNORECASE,
        ),
    ),
    (
        WorkoutType.REST,
        re.compile(
            r"(?:^\s*frei\b|regeneration|ruhetag|^\s*(?:kein\s+training|pause)\b)",
            re.IGNORECASE,
        ),
    ),
]

CHAIN_KM_RE = re.compile(
    r"(?<!\d)(\d+(?:[.,]\d+)?(?:\s*\+\s*\d+(?:[.,]\d+)?)*)\s*km\b",
    re.IGNORECASE,
)
INTERVAL_M_RE = re.compile(
    r"(?:(?P<sets>\d+)\s*[x×]\s*)?"
    r"(?P<count>\d+)(?:\s*[-–]\s*(?P<count_max>\d+))?\s*[x×]\s*"
    r"(?P<meters>\d+(?:[.,]\d+)?)\s*m\b",
    re.IGNORECASE,
)


def classify_workout(text: str | None) -> list[WorkoutType]:
    if text is None or not str(text).strip():
        return [WorkoutType.UNKNOWN]

    value = str(text)
    found: list[WorkoutType] = []
    for workout, pattern in WORKOUT_PATTERNS:
        if pattern.search(value) and workout not in found:
            found.append(workout)

    if not found:
        return [WorkoutType.UNKNOWN]
    return found


def extract_planned_km(text: str | None) -> list[float]:
    if text is None or not str(text).strip():
        return []

    value = str(text)
    hints: list[float] = []

    for match in CHAIN_KM_RE.finditer(value):
        for part in re.split(r"\s*\+\s*", match.group(1)):
            hints.append(round(float(part.replace(",", ".")), 2))

    for match in INTERVAL_M_RE.finditer(value):
        sets = int(match.group("sets") or 1)
        minimum = int(match.group("count"))
        maximum = int(match.group("count_max") or minimum)
        repetitions = sets * (minimum + maximum) / 2
        meters = float(match.group("meters").replace(",", "."))
        hints.append(round(repetitions * meters / 1000, 2))

    return hints
