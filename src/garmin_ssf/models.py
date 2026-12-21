from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path


class RowKind(str, Enum):
    HEADER = "header"
    WEEK = "week"
    DAY = "day"
    BLANK = "blank"
    UNKNOWN = "unknown"


class ContentKind(str, Enum):
    EMPTY = "empty"
    RESULT = "result"
    ALTERNATIVE = "alternative"
    NOTE = "note"
    UNKNOWN = "unknown"


class WorkoutType(str, Enum):
    RACE = "race"
    LONG_RUN = "long_run"
    INTERVALS = "intervals"
    DEVELOPMENT_RUN = "development_run"
    EASY_RUN = "easy_run"
    BIKE = "bike"
    STRENGTH = "strength"
    REST = "rest"
    UNKNOWN = "unknown"


DEVIATION_MARKER = "Abweichend vom Plan"


@dataclass
class PlanRow:
    row: int
    date: datetime | None = None
    week_number: int | None = None
    weekday: str | None = None
    plan: str | None = None
    result: str | None = None
    manual_note: str | None = None
    result_base_bold: bool = False
    result_bold_ranges: tuple[tuple[int, int], ...] = ()
    result_italic_ranges: tuple[tuple[int, int], ...] = ()
    kind: RowKind = RowKind.UNKNOWN
    content_kind: ContentKind = ContentKind.UNKNOWN
    workout_types: list[WorkoutType] = field(default_factory=list)
    planned_km: list[float] = field(default_factory=list)
    branch_hint: str | None = None
    branch_group: int | None = None
    flags: list[str] = field(default_factory=list)

    @property
    def primary_workout(self) -> WorkoutType:
        for workout in WorkoutType:
            if workout in self.workout_types:
                return workout
        return WorkoutType.UNKNOWN


@dataclass
class GarminActivity:
    activity_id: str
    name: str
    activity_type: str
    start_local: datetime | None
    distance_km: float | None
    duration_seconds: float | None
    avg_hr: float | None
    max_hr: float | None
    avg_pace_sec_per_km: float | None
    elevation_gain: float | None
    raw: dict = field(default_factory=dict)

    @property
    def date_local(self) -> date | None:
        return self.start_local.date() if self.start_local else None


@dataclass
class GarminLap:
    index: int
    distance_m: float | None
    duration_seconds: float | None
    avg_hr: float | None
    max_hr: float | None
    avg_speed_mps: float | None
    avg_pace_sec_per_km: float | None
    avg_power_w: float | None = None


@dataclass
class ActivityMatch:
    row: int
    date: date | None
    activity: GarminActivity | None
    score: float
    reasons: list[str] = field(default_factory=list)
    alternatives: list[GarminActivity] = field(default_factory=list)
    proposed_result: str | None = None


@dataclass
class GarminSession:
    client: object
    tokenstore: Path
    timezone: str | None


@dataclass
class WeekBlock:
    label: str
    week_number: int | None
    start_row: int
    end_row: int
    note: str | None = None
    day_rows: list[int] = field(default_factory=list)


@dataclass
class BranchGroup:
    id: int
    week_number: int | None
    rows: list[int]
    date: datetime | None
    evidence: str
    decision_required: bool = True


@dataclass
class TrainingPlan:
    path: Path
    sheet_name: str
    rows: list[PlanRow]
    weeks: list[WeekBlock]
    sheet_names: list[str] = field(default_factory=list)
    branches: list[BranchGroup] = field(default_factory=list)
