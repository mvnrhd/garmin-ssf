from __future__ import annotations

import re

from .models import GarminLap

INTERVAL_BLOCK_RE = re.compile(
    r"(?:(?P<sets>\d+)\s*[x×]\s*)?"
    r"(?P<count>\d+)(?:\s*[-–]\s*(?P<count_max>\d+))?\s*[x×]\s*"
    r"(?:\(\s*(?P<sequence>[^)]*?\d+(?:[.,]\d+)?\s*m[^)]*)\)"
    r"|(?P<single>\d+(?:[.,]\d+)?\s*m\b))",
    re.IGNORECASE,
)
TIME_INTERVAL_BLOCK_RE = re.compile(
    r"(?P<count>\d+)\s*[x×]\s*"
    r"(?P<minutes>\d+(?:[.,]\d+)?)\s*min(?:uten)?\b",
    re.IGNORECASE,
)
METER_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*m\b", re.IGNORECASE)
UNTRACKED_EFFORTS_RE = re.compile(
    r"(?:"
    r"\bSteig\.(?=\s|$)"
    r"|\bflieg\.(?=\s|$)"
    r"|\bfliegende(?:r|n)?\s+Läufe?\b"
    r"|\bSteigerungslauf\b|\bSteigerungsläufe\b|\bSteigerungen\b"
    r"|\bBS\b|\bBeschleunigungslauf\b|\bBeschleunigungsläufe\b|\bSprints?\b"
    r"|\bBAL\b|\bBerganläuf(?:e|en)?\b"
    r"|\bTreppenläuf(?:e|en)?\b|\bStufenläuf(?:e|en)?\b"
    r")",
    re.IGNORECASE,
)
BALLANLAUF_RE = re.compile(r"\bBAL\b|\bBerganläuf(?:e|en)?\b", re.IGNORECASE)
SPECIAL_EFFORT_RE = re.compile(
    r"\bBAL\b|\bBerganläuf(?:e|en)?\b|\bTreppenläuf(?:e|en)?\b|"
    r"\bStufenläuf(?:e|en)?\b",
    re.IGNORECASE,
)

MAX_INTERVAL_PACE = 260
MAX_SPECIAL_EFFORT_PACE = 420


def _interval_repetitions(match: re.Match[str]) -> int:
    sets = int(match.group("sets") or 1)
    repetitions = int(match.group("count_max") or match.group("count"))
    return sets * repetitions


def parse_interval_specs(plan: str | None) -> list[tuple[int, list[float]]]:
    if not plan:
        return []
    entries: list[tuple[int, int, list[float]]] = []
    for line in plan.splitlines():
        if UNTRACKED_EFFORTS_RE.search(line):
            continue
        covered_spans: list[tuple[int, int]] = []
        for match in INTERVAL_BLOCK_RE.finditer(line):
            sequence = match.group("sequence") or match.group("single") or ""
            meters = [
                float(value.replace(",", "."))
                for value in METER_RE.findall(sequence)
            ]
            if meters:
                entries.append(
                    (match.start(), _interval_repetitions(match), meters)
                )
                covered_spans.append(match.span())

        # Plans can mix a single effort with repeated blocks, e.g.
        # "4000m / 2x2000m". Keep standalone distances on interval lines,
        # but don't mistake warm-up/cool-down distances for work intervals.
        if "/" in line:
            for match in METER_RE.finditer(line):
                if any(start <= match.start() < end for start, end in covered_spans):
                    continue
                entries.append(
                    (
                        match.start(),
                        1,
                        [float(match.group(1).replace(",", "."))],
                    )
                )

    return [
        (repetitions, distances)
        for _position, repetitions, distances in sorted(
            entries, key=lambda item: item[0]
        )
    ]


def parse_time_interval_specs(plan: str | None) -> list[tuple[int, float]]:
    if not plan:
        return []
    specs: list[tuple[int, float]] = []
    for line in plan.splitlines():
        if UNTRACKED_EFFORTS_RE.search(line):
            continue
        specs.extend(
            (
                int(match.group("count")),
                float(match.group("minutes").replace(",", ".")) * 60,
            )
            for match in TIME_INTERVAL_BLOCK_RE.finditer(line)
        )
    return specs


def parse_special_effort_specs(
    plan: str | None,
) -> list[tuple[int, list[float]]]:
    if not plan:
        return []
    specs: list[tuple[int, list[float]]] = []
    for line in plan.splitlines():
        if not SPECIAL_EFFORT_RE.search(line):
            continue
        for match in INTERVAL_BLOCK_RE.finditer(line):
            sequence = match.group("sequence") or match.group("single") or ""
            distances = [
                float(value.replace(",", ".")) for value in METER_RE.findall(sequence)
            ]
            if distances:
                specs.append((_interval_repetitions(match), distances))
    return specs


def find_interval_lap_indices(
    laps: list[GarminLap], specs: list[tuple[int, list[float]]]
) -> list[int]:
    targets = [
        distance
        for repetitions, distances in specs
        for _ in range(repetitions)
        for distance in distances
    ]
    selected: list[int] = []
    target_index = 0
    for lap_index, lap in enumerate(laps):
        if target_index >= len(targets):
            break
        if (
            not lap.distance_m
            or not lap.duration_seconds
            or not lap.avg_pace_sec_per_km
            or lap.avg_pace_sec_per_km > MAX_INTERVAL_PACE
        ):
            continue
        target = targets[target_index]
        tolerance = max(80.0, target * 0.25)
        if abs(target - lap.distance_m) <= tolerance:
            selected.append(lap_index)
            target_index += 1
    return selected


def find_interval_laps(
    laps: list[GarminLap], specs: list[tuple[int, list[float]]]
) -> list[GarminLap]:
    return [laps[index] for index in find_interval_lap_indices(laps, specs)]


def find_special_effort_lap_indices(
    laps: list[GarminLap], specs: list[tuple[int, list[float]]]
) -> list[int]:
    selected: set[int] = set()
    targets = [
        distance
        for repetitions, distances in specs
        for _ in range(repetitions)
        for distance in distances
    ]
    for target in targets:
        candidates = [
            index
            for index, lap in enumerate(laps)
            if index not in selected
            and lap.distance_m
            and lap.duration_seconds
            and lap.avg_pace_sec_per_km
            and lap.avg_pace_sec_per_km <= MAX_SPECIAL_EFFORT_PACE
            and abs(target - lap.distance_m) <= max(80.0, target * 0.25)
        ]
        if not candidates:
            continue
        best = min(
            candidates,
            key=lambda index: (
                laps[index].avg_pace_sec_per_km or float("inf"),
                index,
            ),
        )
        selected.add(best)
    return sorted(selected)


def find_time_interval_lap_indices(
    laps: list[GarminLap], specs: list[tuple[int, float]]
) -> list[int]:
    targets = [duration for repetitions, duration in specs for _ in range(repetitions)]
    selected: list[int] = []
    target_index = 0
    for lap_index, lap in enumerate(laps):
        if target_index >= len(targets):
            break
        if (
            not lap.duration_seconds
            or not lap.distance_m
            or not lap.avg_pace_sec_per_km
            or lap.avg_pace_sec_per_km > MAX_INTERVAL_PACE
        ):
            continue
        target = targets[target_index]
        if abs(target - lap.duration_seconds) <= max(20.0, target * 0.2):
            selected.append(lap_index)
            target_index += 1
    return selected


def find_time_interval_laps(
    laps: list[GarminLap], specs: list[tuple[int, float]]
) -> list[GarminLap]:
    return [laps[index] for index in find_time_interval_lap_indices(laps, specs)]


def looks_like_interval_session(laps: list[GarminLap]) -> bool:
    efforts = [
        (index, lap)
        for index, lap in enumerate(laps)
        if lap.distance_m
        and 200 <= lap.distance_m <= 3000
        and lap.avg_pace_sec_per_km
        and lap.avg_pace_sec_per_km <= MAX_INTERVAL_PACE
    ]
    for seed_index, seed in efforts:
        target = seed.distance_m or 0
        cluster = [
            (index, lap)
            for index, lap in efforts
            if abs((lap.distance_m or 0) - target) <= max(80, target * 0.2)
        ]
        if len(cluster) >= 4:
            return True
        if len(cluster) < 3:
            continue
        recoveries = 0
        for (previous_index, _), (next_index, _) in zip(cluster, cluster[1:]):
            between = laps[previous_index + 1 : next_index]
            if any(
                (lap.avg_pace_sec_per_km or 0) > 300
                or (
                    lap.distance_m is not None
                    and lap.distance_m < target * 0.7
                )
                for lap in between
            ):
                recoveries += 1
        if recoveries >= 1:
            return True
    return False
