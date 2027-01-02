import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from garmin_ssf.filler import _result_bold_ranges, build_fill_plan
from garmin_ssf.models import (
    ActivityMatch,
    BranchGroup,
    ContentKind,
    DEVIATION_MARKER,
    GarminActivity,
    GarminLap,
    PlanRow,
    RowKind,
    TrainingPlan,
    WeekBlock,
    WorkoutType,
)


def make_plan(result, content_kind, workout=WorkoutType.RACE, plan="Silvesterlauf"):
    row = PlanRow(
        row=5,
        date=datetime(2026, 5, 18),
        week_number=21,
        kind=RowKind.DAY,
        plan=plan,
        result=result,
        content_kind=content_kind,
        workout_types=[workout],
        branch_hint="kann auch mit GPS",
        branch_group=1,
    )
    return TrainingPlan(
        path=Path("plan.xlsx"),
        sheet_name="Tabelle1",
        rows=[row],
        weeks=[WeekBlock("21. KW.", 21, 4, 5)],
        branches=[
            BranchGroup(
                id=1,
                week_number=21,
                rows=[5],
                date=datetime(2026, 5, 18),
                evidence="kann auch mit GPS",
            )
        ],
    )


def make_activity(name, activity_id="1"):
    return GarminActivity(
        activity_id=str(activity_id),
        name=name,
        activity_type="running",
        start_local=datetime(2026, 5, 18, 10),
        distance_km=10,
        duration_seconds=2400,
        avg_hr=155,
        max_hr=175,
        avg_pace_sec_per_km=240,
        elevation_gain=0,
    )


class FillerTests(unittest.TestCase):
    def _semi_training_plan(self):
        semi_day = PlanRow(
            row=10,
            date=datetime(2026, 10, 19),
            weekday="Montag",
            week_number=43,
            kind=RowKind.DAY,
            plan="10km DL",
            result="Semi?",
            content_kind=ContentKind.NOTE,
            workout_types=[WorkoutType.EASY_RUN],
            planned_km=[10],
        )
        race_day = PlanRow(
            row=16,
            date=datetime(2026, 10, 25),
            weekday="Sonntag",
            week_number=43,
            kind=RowKind.DAY,
            plan="10km DL",
            result="Wettkampf Dortmund 10km",
            content_kind=ContentKind.RESULT,
            workout_types=[WorkoutType.EASY_RUN],
            planned_km=[10],
        )
        return TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[semi_day, race_day],
            weeks=[WeekBlock("43. KW.", 43, 10, 16)],
        )

    def _semi_week_race(self):
        race = make_activity("Dortmund Laufen", activity_id="race")
        race.start_local = datetime(2026, 10, 25, 10)
        race.distance_km = 10
        race.duration_seconds = 2400
        race.avg_pace_sec_per_km = 240
        return race

    def test_semi_note_is_preserved_when_no_activity_was_recorded(self):
        plan = self._semi_training_plan()
        fill = build_fill_plan(plan, activities=[self._semi_week_race()])

        self.assertFalse(
            any(
                change.row == 10 and change.column == "D"
                for change in fill.changes
            )
        )

    def test_semi_week_accepts_bike_and_swim_during_race_week(self):
        for activity_type, name, distance in (
            ("road_biking", "Bonn Radfahren", 30),
            ("lap_swimming", "Pool Swimming", 1.5),
            ("rowing", "Rudern", 5),
        ):
            with self.subTest(activity_type=activity_type):
                plan = self._semi_training_plan()
                semi_activity = make_activity(name, activity_id="semi")
                semi_activity.activity_type = activity_type
                semi_activity.start_local = datetime(2026, 10, 19, 8)
                semi_activity.distance_km = distance
                semi_activity.duration_seconds = 3600

                fill = build_fill_plan(
                    plan,
                    activities=[semi_activity, self._semi_week_race()],
                )

                semi_result = next(
                    change.new
                    for change in fill.changes
                    if change.row == 10 and change.column == "D"
                )
                self.assertNotIn(DEVIATION_MARKER, semi_result)
                self.assertIn(
                    "Rad 30,00 km"
                    if activity_type == "road_biking"
                    else name,
                    semi_result,
                )

    def test_semi_activity_without_a_race_is_accepted(self):
        plan = self._semi_training_plan()
        bike = make_activity("Bonn Radfahren", activity_id="semi")
        bike.activity_type = "road_biking"
        bike.start_local = datetime(2026, 10, 19, 8)
        bike.distance_km = 30

        fill = build_fill_plan(plan, activities=[bike])

        semi_result = next(
            change.new
            for change in fill.changes
            if change.row == 10 and change.column == "D"
        )
        self.assertNotIn(DEVIATION_MARKER, semi_result)
        self.assertIn("Rad 30,00 km", semi_result)

    def test_shifted_workout_is_noted_on_plan_day_and_result_stays_on_actual_day(self):
        days_since_saturday = (date.today().weekday() - 5) % 7
        saturday = date.today() - timedelta(days=days_since_saturday)
        friday = saturday - timedelta(days=1)
        friday_row = PlanRow(
            row=10,
            date=datetime.combine(friday, datetime.min.time()),
            weekday="Freitag",
            kind=RowKind.DAY,
            plan="3km einl.\n4x400m 1:30min TP\n3km ausl.",
            content_kind=ContentKind.EMPTY,
            workout_types=[WorkoutType.INTERVALS],
            planned_km=[3, 0.4, 3],
        )
        saturday_row = PlanRow(
            row=11,
            date=datetime.combine(saturday, datetime.min.time()),
            weekday="Samstag",
            kind=RowKind.DAY,
            content_kind=ContentKind.EMPTY,
            workout_types=[WorkoutType.UNKNOWN],
        )
        activities = []
        for activity_id, distance, hour in (
            ("2.30", 2.30, 7),
            ("9.66", 9.66, 8),
            ("2.84", 2.84, 9),
        ):
            activity = make_activity("Bonn Laufen", activity_id=activity_id)
            activity.start_local = datetime.combine(
                saturday, datetime.min.time()
            ).replace(hour=hour)
            activity.distance_km = distance
            activities.append(activity)
        interval_laps = []
        for index in range(4):
            interval_laps.append(
                GarminLap(index * 2 + 1, 400, 90, 150, 155, 4.44, 225)
            )
            if index < 3:
                interval_laps.append(
                    GarminLap(index * 2 + 2, 200, 90, 140, 148, 2.22, 450)
                )
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[friday_row, saturday_row],
            weeks=[WeekBlock("KW", None, 10, 11)],
        )

        fill = build_fill_plan(
            plan,
            activities=activities,
            laps_by_id={"9.66": interval_laps},
        )

        changes = {(change.row, change.column): change for change in fill.changes}
        self.assertEqual(
            changes[(10, "D")].new,
            f"Einheit auf Samstag, {saturday:%d.%m.%Y} verschoben",
        )
        self.assertEqual(changes[(10, "D")].reason, "shifted")
        self.assertEqual(
            changes[(10, "D")].italic_ranges,
            ((0, len(changes[(10, "D")].new)),),
        )
        self.assertIn("EL: 2,30 km", changes[(11, "D")].new)
        self.assertIn("4x400 - Splits:", changes[(11, "D")].new)
        self.assertIn("1. 0,40 km", changes[(11, "D")].new)
        self.assertIn("AL: 2,84 km", changes[(11, "D")].new)
        self.assertNotIn("Abweichend vom Plan", changes[(11, "D")].new)
        self.assertEqual(fill.matches[10].activity, None)
        self.assertIn(
            fill.matches[11].activity.activity_id,
            {activity.activity_id for activity in activities},
        )

        friday_row.result = changes[(10, "D")].new
        friday_row.content_kind = ContentKind.UNKNOWN
        rerun = build_fill_plan(
            plan,
            activities=activities,
            laps_by_id={"9.66": interval_laps},
        )
        self.assertFalse(
            any(change.row == 10 and change.column == "D" for change in rerun.changes)
        )

    def test_shift_note_is_not_added_when_adjacent_planned_workout_was_done(self):
        days_since_wednesday = (date.today().weekday() - 2) % 7
        if days_since_wednesday == 0:
            days_since_wednesday = 7
        wednesday = date.today() - timedelta(days=days_since_wednesday)
        thursday = wednesday + timedelta(days=1)
        rows = [
            PlanRow(
                row=10,
                date=datetime.combine(thursday, datetime.min.time()),
                kind=RowKind.DAY,
                plan="10km DL",
                content_kind=ContentKind.EMPTY,
                workout_types=[WorkoutType.EASY_RUN],
                planned_km=[10],
            ),
            PlanRow(
                row=11,
                date=datetime.combine(wednesday, datetime.min.time()),
                kind=RowKind.DAY,
                plan="3km einl.\nMin-Läufe: 6x5min 2:30min TP\n3km ausl.",
                content_kind=ContentKind.EMPTY,
                workout_types=[WorkoutType.INTERVALS, WorkoutType.EASY_RUN],
                planned_km=[3],
            ),
        ]
        activity = make_activity("Bonn Laufen")
        activity.start_local = datetime.combine(
            wednesday, datetime.min.time()
        ).replace(hour=8)
        activity.distance_km = 10
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=rows,
            weeks=[WeekBlock("KW", None, 10, 11)],
        )

        fill = build_fill_plan(plan, activities=[activity])

        source_changes = [
            change for change in fill.changes if change.row == 10 and change.column == "D"
        ]
        self.assertEqual(source_changes, [])
        self.assertEqual(fill.matches[11].activity.activity_id, activity.activity_id)

    def test_source_distance_fit_cannot_override_actual_day_plan(self):
        days_since_saturday = (date.today().weekday() - 5) % 7
        saturday = date.today() - timedelta(days=days_since_saturday)
        friday = saturday - timedelta(days=1)
        rows = [
            PlanRow(
                row=10,
                date=datetime.combine(friday, datetime.min.time()),
                kind=RowKind.DAY,
                plan="10km DL",
                content_kind=ContentKind.EMPTY,
                workout_types=[WorkoutType.EASY_RUN],
                planned_km=[10],
            ),
            PlanRow(
                row=11,
                date=datetime.combine(saturday, datetime.min.time()),
                kind=RowKind.DAY,
                plan="5km DL",
                content_kind=ContentKind.EMPTY,
                workout_types=[WorkoutType.EASY_RUN],
                planned_km=[5],
            ),
        ]
        activity = make_activity("Bonn Laufen")
        activity.start_local = datetime.combine(saturday, datetime.min.time())
        activity.distance_km = 9.8
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=rows,
            weeks=[WeekBlock("KW", None, 10, 11)],
        )

        fill = build_fill_plan(plan, activities=[activity])

        self.assertFalse(
            any(change.row == 10 and change.column == "D" for change in fill.changes)
        )

    def test_alternative_activity_on_plan_day_is_kept_with_shift_note(self):
        days_since_saturday = (date.today().weekday() - 5) % 7
        saturday = date.today() - timedelta(days=days_since_saturday)
        friday = saturday - timedelta(days=1)
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[
                PlanRow(
                    row=10,
                    date=datetime.combine(friday, datetime.min.time()),
                    weekday="Freitag",
                    kind=RowKind.DAY,
                    plan="10km DL",
                    content_kind=ContentKind.EMPTY,
                    workout_types=[WorkoutType.EASY_RUN],
                    planned_km=[10],
                ),
                PlanRow(
                    row=11,
                    date=datetime.combine(saturday, datetime.min.time()),
                    weekday="Samstag",
                    kind=RowKind.DAY,
                    content_kind=ContentKind.EMPTY,
                    workout_types=[WorkoutType.UNKNOWN],
                ),
            ],
            weeks=[WeekBlock("KW", None, 10, 11)],
        )
        bike = make_activity("Bonn Radfahren", activity_id="bike")
        bike.activity_type = "road_biking"
        bike.start_local = datetime.combine(friday, datetime.min.time()).replace(hour=8)
        bike.distance_km = 25
        run = make_activity("Bonn Laufen", activity_id="run")
        run.start_local = datetime.combine(saturday, datetime.min.time()).replace(hour=8)
        run.distance_km = 9.8

        fill = build_fill_plan(plan, activities=[bike, run])

        changes = {
            (change.row, change.column): change for change in fill.changes
        }
        source_result = changes[(10, "D")]
        self.assertIn("Rad", source_result.new)
        self.assertIn("Einheit auf Samstag", source_result.new)
        self.assertEqual(source_result.italic_note, source_result.new.splitlines()[-1])
        self.assertIn("9,80 km", changes[(11, "D")].new)

    def test_short_unplanned_run_is_not_inferred_as_shifted_long_run(self):
        days_since_saturday = (date.today().weekday() - 5) % 7
        saturday = date.today() - timedelta(days=days_since_saturday)
        friday = saturday - timedelta(days=1)
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[
                PlanRow(
                    row=10,
                    date=datetime.combine(friday, datetime.min.time()),
                    weekday="Freitag",
                    kind=RowKind.DAY,
                    content_kind=ContentKind.EMPTY,
                    workout_types=[WorkoutType.UNKNOWN],
                ),
                PlanRow(
                    row=11,
                    date=datetime.combine(saturday, datetime.min.time()),
                    weekday="Samstag",
                    kind=RowKind.DAY,
                    plan="8km DL (<150)\nBAL 8x200m\nGym.",
                    content_kind=ContentKind.EMPTY,
                    workout_types=[
                        WorkoutType.EASY_RUN,
                        WorkoutType.INTERVALS,
                        WorkoutType.STRENGTH,
                    ],
                    planned_km=[8, 0.2],
                ),
            ],
            weeks=[WeekBlock("KW", None, 10, 11)],
        )
        friday_run = make_activity("Bonn Laufen", activity_id="friday-run")
        friday_run.start_local = datetime.combine(
            friday, datetime.min.time()
        ).replace(hour=8)
        friday_run.distance_km = 3.83
        saturday_bike = make_activity("Bonn Radfahren", activity_id="saturday-bike")
        saturday_bike.activity_type = "road_biking"
        saturday_bike.start_local = datetime.combine(
            saturday, datetime.min.time()
        ).replace(hour=8)
        saturday_bike.distance_km = 55.76

        fill = build_fill_plan(plan, activities=[friday_run, saturday_bike])

        self.assertFalse(
            any(
                change.row == 11 and "verschoben" in (change.new or "")
                for change in fill.changes
            )
        )
        self.assertIn("3,83 km", next(
            change.new
            for change in fill.changes
            if change.row == 10 and change.column == "D"
        ))

    def test_future_branch_rows_are_left_completely_unchanged(self):
        future_date = date.today() + timedelta(days=2)
        row = PlanRow(
            row=5,
            date=datetime.combine(future_date, datetime.min.time()),
            week_number=future_date.isocalendar().week,
            kind=RowKind.DAY,
            plan="10km DL",
            result="Wenn kein Wettkampf:\n8km DL\nNotiz: zukünftige Einheit",
            manual_note="zukünftige Einheit",
            content_kind=ContentKind.ALTERNATIVE,
            workout_types=[WorkoutType.EASY_RUN],
            branch_hint="Wenn kein Wettkampf",
            branch_group=1,
        )
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[row],
            weeks=[
                WeekBlock(
                    f"{row.week_number}. KW.",
                    row.week_number,
                    row.row,
                    row.row,
                    day_rows=[row.row],
                )
            ],
            branches=[
                BranchGroup(
                    id=1,
                    week_number=row.week_number,
                    rows=[row.row],
                    date=row.date,
                    evidence="Wenn kein Wettkampf",
                )
            ],
        )

        fill = build_fill_plan(plan)

        self.assertEqual(fill.changes, [])
        self.assertEqual(fill.decisions, [])
        self.assertEqual(fill.matches, {})
        self.assertEqual(fill.activity_count, 0)

    def test_race_title_in_result_activates_weekend_plan_from_result_column(self):
        saturday = datetime(2026, 11, 14)
        sunday = datetime(2026, 11, 15)
        sunday_plan = "8km DL (<150)\n5x100m Steig.\nGym."
        rows = [
            PlanRow(
                row=64,
                date=saturday,
                week_number=46,
                weekday="Samstag",
                kind=RowKind.DAY,
                plan=(
                    "2km einl.\n10km Entw.-DL (Puls 155-165)\n"
                    "2km ausl.\nGym."
                ),
                result="LVN-Cross Wesseling",
                content_kind=ContentKind.UNKNOWN,
                workout_types=[
                    WorkoutType.DEVELOPMENT_RUN,
                    WorkoutType.EASY_RUN,
                    WorkoutType.STRENGTH,
                ],
                planned_km=[2.0, 10.0, 2.0],
            ),
            PlanRow(
                row=65,
                date=sunday,
                week_number=46,
                weekday="Sonntag",
                kind=RowKind.DAY,
                plan="10km DL (<150)\n5x100m Steig.\nGym.",
                result=sunday_plan,
                content_kind=ContentKind.RESULT,
                workout_types=[
                    WorkoutType.INTERVALS,
                    WorkoutType.EASY_RUN,
                    WorkoutType.STRENGTH,
                ],
                planned_km=[10.0, 0.5],
            ),
        ]
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=rows,
            weeks=[WeekBlock("46. KW.", 46, 64, 65)],
        )
        activities = [
            {
                "activityId": 1,
                "activityName": "Wesseling Laufen",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-11-14 11:29:09",
                "distance": 2501.63,
                "duration": 800.724,
                "averageSpeed": 3.124,
                "averageHR": 139,
            },
            {
                "activityId": 2,
                "activityName": "Wesseling Laufen",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-11-14 12:10:05",
                "distance": 3555.18,
                "duration": 751.755,
                "averageSpeed": 4.729,
                "averageHR": 154,
            },
            {
                "activityId": 3,
                "activityName": "Wesseling Laufen",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-11-14 13:23:40",
                "distance": 2235.31,
                "duration": 776.488,
                "averageSpeed": 2.879,
                "averageHR": 136,
            },
            {
                "activityId": 4,
                "activityName": "Bonn Laufen",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-11-15 13:09:34",
                "distance": 8767.61,
                "duration": 2542.09,
                "averageSpeed": 3.449,
                "averageHR": 132,
            },
        ]

        fill = build_fill_plan(
            plan,
            activities=[
                GarminActivity(
                    activity_id=str(item["activityId"]),
                    name=item["activityName"],
                    activity_type="running",
                    start_local=datetime.fromisoformat(item["startTimeLocal"]),
                    distance_km=item["distance"] / 1000,
                    duration_seconds=item["duration"],
                    avg_hr=item["averageHR"],
                    max_hr=None,
                    avg_pace_sec_per_km=1000 / item["averageSpeed"],
                    elevation_gain=0,
                )
                for item in activities
            ],
        )

        changes = {(change.row, change.column): change for change in fill.changes}
        self.assertEqual(changes[(65, "C")].new, sunday_plan)
        self.assertIn("LVN-Cross Wesseling", changes[(64, "D")].new)
        self.assertIn("3,56 km", changes[(64, "D")].new)
        self.assertNotIn("2,50 km", changes[(64, "D")].new)
        self.assertNotIn("2,24 km", changes[(64, "D")].new)

    def test_half_marathon_distance_and_warmup_are_formatted_as_a_race(self):
        day = datetime(2026, 10, 3)
        row = PlanRow(
            row=16,
            date=day,
            week_number=40,
            kind=RowKind.DAY,
            plan="8km DL\nBAL 10x150m\nGym.",
            content_kind=ContentKind.EMPTY,
            workout_types=[
                WorkoutType.INTERVALS,
                WorkoutType.EASY_RUN,
                WorkoutType.STRENGTH,
            ],
            planned_km=[8.0, 1.5],
        )
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[row],
            weeks=[WeekBlock("40. KW.", 40, 16, 16)],
        )
        raw_activities = [
            {
                "activityId": 24589665277,
                "activityName": "Dortmund Laufen",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-10-03 11:00:02",
                "distance": 21270,
                "duration": 4986.194,
                "averageSpeed": 4.267,
                "averageHR": 172,
            },
            {
                "activityId": 24589657941,
                "activityName": "Dortmund Laufen",
                "activityType": {"typeKey": "running"},
                "startTimeLocal": "2026-10-03 10:19:56",
                "distance": 2960,
                "duration": 846.142,
                "averageSpeed": 3.497,
                "averageHR": 141,
            },
        ]
        race_laps = [
            GarminLap(1, 5015.33, 1133.753, 169, 181, 4.424, 226.04),
            GarminLap(2, 5046.74, 1165.859, 176, 184, 4.329, 231.00),
            GarminLap(3, 5016.71, 1186.983, 172, 185, 4.226, 236.63),
            GarminLap(4, 5073.53, 1240.283, 173, 181, 4.091, 244.44),
            GarminLap(5, 1120.97, 259.316, 170, 177, 4.323, 231.32),
        ]
        laps_by_id = {
            "24589665277": race_laps,
            "24589657941": [
                GarminLap(1, 2959.36, 846.142, 141, 160, 3.497, 285.96)
            ],
        }

        activities = [
            GarminActivity(
                activity_id=str(item["activityId"]),
                name=item["activityName"],
                activity_type="running",
                start_local=datetime.fromisoformat(item["startTimeLocal"]),
                distance_km=item["distance"] / 1000,
                duration_seconds=item["duration"],
                avg_hr=item["averageHR"],
                max_hr=None,
                avg_pace_sec_per_km=1000 / item["averageSpeed"],
                elevation_gain=0,
            )
            for item in raw_activities
        ]
        fill = build_fill_plan(plan, activities=activities, laps_by_id=laps_by_id)
        hm_plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[
                PlanRow(
                    row=16,
                    date=day,
                    week_number=40,
                    kind=RowKind.DAY,
                    plan="HM Dortmund",
                    content_kind=ContentKind.EMPTY,
                    workout_types=[WorkoutType.RACE],
                )
            ],
            weeks=[WeekBlock("40. KW.", 40, 16, 16)],
        )
        hm_fill = build_fill_plan(hm_plan, activities=activities, laps_by_id=laps_by_id)

        result = next(
            change.new
            for change in fill.changes
            if change.row == row.row and change.column == "D"
        )
        plan_change = next(
            change
            for change in fill.changes
            if change.row == row.row and change.column == "C"
        )
        self.assertEqual(plan_change.new, "Halbmarathon Dortmund")
        self.assertTrue(
            result.startswith(
                "Halbmarathon Dortmund · 21,27 km · 1:23:06 · 3:54/km · "
                "HF 172\nHalbmarathon Dortmund - Splits:\n"
            )
        )
        self.assertIn("1. 5,02 km · 18:54 · 3:46/km · HF 169", result)
        self.assertIn("4. 5,07 km · 20:40 · 4:04/km · HF 173", result)
        self.assertNotIn("2,96 km", result)

        hm_result = next(
            change.new
            for change in hm_fill.changes
            if change.row == 16 and change.column == "D"
        )
        self.assertTrue(hm_result.startswith("HM Dortmund · 21,27 km · 1:23:06"))
        self.assertIn("\nHM Dortmund - Splits:\n", hm_result)
        self.assertNotIn("2,96 km", hm_result)
        self.assertNotIn("Abweichend vom Plan", hm_result)

    def test_bold_ranges_exclude_race_label_and_note(self):
        row = PlanRow(
            row=5,
            plan="Stadtlauf 5km",
            workout_types=[WorkoutType.RACE],
        )
        value = "Stadtlauf 5km · 5,13 km · 17:44\nwar super"

        ranges = _result_bold_ranges(row, value)

        self.assertEqual(
            [value[start:end] for start, end in ranges],
            ["5,13 km · 17:44"],
        )

    def test_bold_ranges_include_interval_data_not_warmup_or_cooldown(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.INTERVALS])
        value = (
            "EL: 2,43 km\n"
            "4000 + 2x2000 - Splits:\n"
            "1. 0,40 km · 1:18 · 3:15/km · HF 140\n"
            "2. 0,50 km · 1:41 · 3:22/km · HF 145\n"
            "AL: 1,64 km"
        )

        ranges = _result_bold_ranges(row, value)

        self.assertEqual(
            [value[start:end] for start, end in ranges],
            [
                "1. 0,40 km · 1:18 · 3:15/km · HF 140",
                "2. 0,50 km · 1:41 · 3:22/km · HF 145",
            ],
        )

    def test_bold_ranges_include_simple_interval_blocks(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.INTERVALS])
        value = "Abweichend vom Plan\n12x400: 1:17, 1:16\nHF 140–160"

        ranges = _result_bold_ranges(row, value)

        self.assertEqual(
            [value[start:end] for start, end in ranges],
            ["12x400: 1:17, 1:16", "HF 140–160"],
        )

    def test_bold_ranges_include_single_effort_and_repeated_interval_block(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.INTERVALS])
        value = (
            "EL: 2,53 km\n"
            "4000: 15:25 – 2x2000: 7:34, 7:29\n"
            "HF 173–180\n"
            "AL: 1,19 km"
        )

        ranges = _result_bold_ranges(row, value)

        self.assertEqual(
            [value[start:end] for start, end in ranges],
            ["4000: 15:25 – 2x2000: 7:34, 7:29", "HF 173–180"],
        )

    def test_fill_marks_single_effort_and_repeats_bold(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Bonn Laufen")]
            row = PlanRow(
                row=5,
                date=datetime(2026, 5, 18),
                week_number=21,
                kind=RowKind.DAY,
                plan="4000m / 2x2000m",
                content_kind=ContentKind.EMPTY,
                workout_types=[WorkoutType.INTERVALS],
            )
            plan = TrainingPlan(
                path=Path("plan.xlsx"),
                sheet_name="Tabelle1",
                rows=[row],
                weeks=[WeekBlock("21. KW.", 21, 5, 5)],
            )
            laps = [
                GarminLap(1, 4000, 925, 155, 160, 4.33, 231),
                GarminLap(2, 2000, 454, 175, 180, 4.40, 227),
                GarminLap(3, 2000, 449, 180, 185, 4.45, 225),
            ]

            fill = build_fill_plan(
                plan,
                activities=activities,
                laps_by_id={"1": laps},
            )

            result_change = next(
                change for change in fill.changes if change.column == "D"
            )
            self.assertEqual(
                [
                    result_change.new[start:end]
                    for start, end in result_change.bold_ranges
                ],
                [
                    "1. 4,00 km · 15:25 · 3:51/km · HF 155",
                    "2. 2,00 km · 7:34 · 3:47/km · HF 175",
                    "3. 2,00 km · 7:29 · 3:45/km · HF 180",
                ],
            )

    def test_fill_reformats_existing_interval_result_without_force(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Bonn Laufen")]
            value = (
                "EL: 2,53 km\n"
                "4000: 15:25 – 2x2000: 7:34, 7:29\n"
                "HF 175–180\n"
                "AL: 1,19 km"
            )
            row = PlanRow(
                row=5,
                date=datetime(2026, 5, 18),
                week_number=21,
                kind=RowKind.DAY,
                plan="4000m / 2x2000m",
                result=value,
                content_kind=ContentKind.RESULT,
                workout_types=[WorkoutType.INTERVALS],
            )
            plan = TrainingPlan(
                path=Path("plan.xlsx"),
                sheet_name="Tabelle1",
                rows=[row],
                weeks=[WeekBlock("21. KW.", 21, 5, 5)],
            )
            laps = [
                GarminLap(1, 4000, 925, 155, 160, 4.33, 231),
                GarminLap(2, 2000, 454, 175, 180, 4.40, 227),
                GarminLap(3, 2000, 449, 180, 185, 4.45, 225),
            ]

            with patch("garmin_ssf.filler.format_result", return_value=value):
                fill = build_fill_plan(
                    plan,
                    activities=activities,
                    laps_by_id={"1": laps},
                )

            result_change = next(
                change for change in fill.changes if change.column == "D"
            )
            self.assertEqual(result_change.reason, "format")
            self.assertEqual(result_change.old, value)
            self.assertEqual(result_change.new, value)
            self.assertEqual(
                [
                    result_change.new[start:end]
                    for start, end in result_change.bold_ranges
                ],
                [
                    "4000: 15:25 – 2x2000: 7:34, 7:29",
                    "HF 175–180",
                ],
            )

    def test_race_scenario_keeps_race_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Silvesterlauf 2026")]
            plan = make_plan(
                "(kann auch mit GPS gemacht werden):\n3km einl.",
                ContentKind.ALTERNATIVE,
            )

            fill = build_fill_plan(plan, activities=activities)

            self.assertEqual(fill.decisions[0].scenario, "race")
            c_changes = [change for change in fill.changes if change.column == "C"]
            d_changes = [change for change in fill.changes if change.column == "D"]
            self.assertEqual(c_changes, [])
            self.assertIn("HF 155", d_changes[0].new)

    def test_no_race_scenario_moves_alternative_to_plan(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("8km GA2DL")]
            plan = make_plan(
                "(kann auch mit GPS gemacht werden):\n3km einl.\n8km GA2DL",
                ContentKind.ALTERNATIVE,
            )

            fill = build_fill_plan(plan, activities=activities)

            self.assertEqual(fill.decisions[0].scenario, "no_race")
            c_changes = [change for change in fill.changes if change.column == "C"]
            self.assertEqual(c_changes[0].new, "3km einl.\n8km GA2DL")

    def test_no_race_scenario_updates_plan_even_without_activity(self):
        with tempfile.TemporaryDirectory() as directory:
            alternative = "(kann auch mit GPS gemacht werden):\n3km einl.\n8km GA2DL"
            plan = make_plan(
                alternative,
                ContentKind.ALTERNATIVE,
                plan="15km DL",
            )

            fill = build_fill_plan(plan)

            c_changes = [change for change in fill.changes if change.column == "C"]
            d_changes = [change for change in fill.changes if change.column == "D"]
            self.assertEqual(len(c_changes), 1)
            self.assertEqual(c_changes[0].new, "3km einl.\n8km GA2DL")
            self.assertEqual(len(d_changes), 1)
            self.assertIsNone(d_changes[0].new)

    def test_dortmund_race_selects_conditional_plan_and_race_result(self):
        monday = PlanRow(
            row=43,
            date=datetime(2026, 6, 22),
            week_number=26,
            kind=RowKind.DAY,
            plan="10km DL",
            result="Wenn Dortmund\n3km einl.\n4x80m Steig.",
            content_kind=ContentKind.ALTERNATIVE,
            workout_types=[WorkoutType.EASY_RUN],
            branch_hint="Wenn Dortmund",
            branch_group=1,
        )
        saturday = PlanRow(
            row=48,
            date=datetime(2026, 6, 27),
            week_number=26,
            kind=RowKind.DAY,
            plan="3km einl.\n2x4000m\n3km ausl.",
            result="Jump u. Run Dortmund 5000m",
            content_kind=ContentKind.UNKNOWN,
            workout_types=[WorkoutType.INTERVALS],
        )
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[monday, saturday],
            weeks=[WeekBlock("26. KW.", 26, 43, 48)],
            branches=[
                BranchGroup(
                    id=1,
                    week_number=26,
                    rows=[43],
                    date=monday.date,
                    evidence="Wenn Dortmund",
                )
            ],
        )

        def activity(activity_id, name, started, distance, duration):
            return GarminActivity(
                activity_id=str(activity_id),
                name=name,
                activity_type="running",
                start_local=started,
                distance_km=distance,
                duration_seconds=duration,
                avg_hr=150,
                max_hr=175,
                avg_pace_sec_per_km=duration / distance,
                elevation_gain=0,
            )

        monday_activity = activity(1, "Bonn Laufen", datetime(2026, 6, 22, 18), 5, 1500)
        warmup = activity(2, "Dortmund Laufen", datetime(2026, 6, 27, 19), 2.6, 800)
        race = activity(3, "Dortmund Laufen", datetime(2026, 6, 27, 20), 5.08, 1065)
        cooldown = activity(4, "Dortmund Laufen", datetime(2026, 6, 27, 21), 0.86, 320)
        matches = {
            43: ActivityMatch(43, monday.date.date(), monday_activity, 1),
            48: ActivityMatch(
                48,
                saturday.date.date(),
                race,
                1,
                alternatives=[warmup, cooldown],
            ),
        }

        with patch("garmin_ssf.filler.match_plan_rows", return_value=matches):
            fill = build_fill_plan(plan)

        self.assertEqual(fill.decisions[0].scenario, "race")
        changes = {(change.row, change.column): change for change in fill.changes}
        self.assertEqual(changes[(43, "C")].new, "3km einl.\n4x80m Steig.")
        self.assertTrue(changes[(43, "D")].new)
        self.assertEqual(changes[(48, "C")].new, "Jump u. Run Dortmund 5000m")
        race_result = changes[(48, "D")].new
        self.assertTrue(race_result.startswith("Jump u. Run Dortmund 5000m"))
        self.assertNotIn("Abweichend vom Plan", race_result)
        self.assertNotIn("2,60 km", race_result)
        self.assertNotIn("0,86 km", race_result)

    def test_completed_race_title_moves_to_plan_without_week_branch(self):
        row = PlanRow(
            row=64,
            date=datetime(2026, 7, 11),
            week_number=28,
            kind=RowKind.DAY,
            plan="3km einl.\n3x2000m / 3x1000m\n3km ausl.",
            result="Wettkampf Nippeser Geländelauf",
            content_kind=ContentKind.UNKNOWN,
            workout_types=[WorkoutType.INTERVALS],
        )
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[row],
            weeks=[WeekBlock("28. KW.", 28, 64, 64)],
        )
        race = GarminActivity(
            activity_id="race",
            name="Köln Laufen",
            activity_type="running",
            start_local=datetime(2026, 7, 11, 13),
            distance_km=6.43,
            duration_seconds=1506.8,
            avg_hr=163,
            max_hr=177,
            avg_pace_sec_per_km=234.4,
            elevation_gain=0,
        )
        warmup = GarminActivity(
            activity_id="warmup",
            name="Köln Laufen",
            activity_type="running",
            start_local=datetime(2026, 7, 11, 12),
            distance_km=2.73,
            duration_seconds=844.6,
            avg_hr=143,
            max_hr=150,
            avg_pace_sec_per_km=309.4,
            elevation_gain=0,
        )
        matches = {
            64: ActivityMatch(
                64,
                row.date.date(),
                race,
                1,
                alternatives=[warmup],
            )
        }

        with patch("garmin_ssf.filler.match_plan_rows", return_value=matches):
            fill = build_fill_plan(plan)

        changes = {(change.row, change.column): change for change in fill.changes}
        self.assertEqual(changes[(64, "C")].new, "Wettkampf Nippeser Geländelauf")
        self.assertIn("6,43 km", changes[(64, "D")].new)
        self.assertNotIn("2,73 km", changes[(64, "D")].new)

    def test_existing_result_is_refreshed_by_default(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Silvesterlauf 2026")]
            plan = make_plan("10,00 km · 4:00/km · HF 155", ContentKind.RESULT)

            fill = build_fill_plan(plan, activities=activities)

            d_changes = [change for change in fill.changes if change.column == "D"]
            self.assertEqual(len(d_changes), 1)
            self.assertEqual(d_changes[0].reason, "refresh")

    def test_race_title_alone_is_replaced_with_garmin_result(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Brühl Laufen")]
            plan = make_plan(
                "Brühler Stadtlauf 5km",
                ContentKind.RESULT,
                plan="Brühler Stadtlauf 5km",
            )

            fill = build_fill_plan(plan, activities=activities)

            d_changes = [change for change in fill.changes if change.column == "D"]
            self.assertEqual(len(d_changes), 1)
            self.assertIn("10,00 km", d_changes[0].new)
            self.assertIn("4:00/km", d_changes[0].new)

    def test_unrun_race_title_is_cleared_when_no_activity_exists(self):
        for label in (
            "Wettkampf Musterstadt 5000m",
            "Brühler Stadtlauf 5km",
            "Marathon Köln",
        ):
            with self.subTest(label=label):
                plan = make_plan(
                    label,
                    ContentKind.UNKNOWN,
                    workout=WorkoutType.UNKNOWN,
                    plan="",
                )
                plan.rows[0].branch_hint = None
                plan.rows[0].branch_group = None
                plan.branches = []

                fill = build_fill_plan(plan)

                d_changes = [
                    change for change in fill.changes if change.column == "D"
                ]
                self.assertEqual(len(d_changes), 1)
                self.assertEqual(d_changes[0].old, label)
                self.assertIsNone(d_changes[0].new)
                self.assertEqual(d_changes[0].reason, "clear")

    def test_stale_result_is_cleared_when_no_activity_exists(self):
        plan = make_plan(
            "10,00 km · 4:00/km · HF 155",
            ContentKind.RESULT,
            workout=WorkoutType.EASY_RUN,
            plan="10km DL",
        )
        plan.rows[0].branch_hint = None
        plan.rows[0].branch_group = None
        plan.branches = []

        fill = build_fill_plan(plan)

        d_changes = [change for change in fill.changes if change.column == "D"]
        self.assertEqual(len(d_changes), 1)
        self.assertIsNone(d_changes[0].new)

    def test_plan_text_moves_only_when_its_weekly_condition_is_met(self):
        cases = [
            ("Wenn Dortmund", False),
            ("Wenn kein Wettkampf", True),
        ]
        for condition, should_transfer in cases:
            with self.subTest(condition=condition):
                branch_row = PlanRow(
                    row=43,
                    date=datetime(2026, 6, 22),
                    week_number=26,
                    kind=RowKind.DAY,
                    plan="10km DL",
                    result=f"{condition}\n3km einl.",
                    content_kind=ContentKind.ALTERNATIVE,
                    workout_types=[WorkoutType.EASY_RUN],
                    branch_hint=condition,
                    branch_group=1,
                )
                rows = [
                    branch_row,
                    PlanRow(
                        row=44,
                        date=datetime(2026, 6, 23),
                        week_number=26,
                        kind=RowKind.DAY,
                        plan="15km DL (Puls 145-155)\nGym.",
                        result="8km DL (Puls 145-155)\nGym.",
                        content_kind=ContentKind.RESULT,
                        workout_types=[
                            WorkoutType.EASY_RUN,
                            WorkoutType.STRENGTH,
                        ],
                    ),
                    PlanRow(
                        row=49,
                        date=datetime(2026, 6, 28),
                        week_number=26,
                        kind=RowKind.DAY,
                        plan="3+15+3km DL\nGym.",
                        result="12km DL (<150)\n5x100m Steig.\nGym.",
                        content_kind=ContentKind.RESULT,
                        workout_types=[WorkoutType.LONG_RUN],
                    ),
                ]
                plan = TrainingPlan(
                    path=Path("plan.xlsx"),
                    sheet_name="Tabelle1",
                    rows=rows,
                    weeks=[WeekBlock("26. KW.", 26, 43, 49)],
                    branches=[
                        BranchGroup(
                            id=1,
                            week_number=26,
                            rows=[43],
                            date=branch_row.date,
                            evidence=condition,
                        )
                    ],
                )

                fill = build_fill_plan(plan)
                changes = {
                    (change.row, change.column): change
                    for change in fill.changes
                }
                self.assertEqual(fill.decisions[0].scenario, "no_race")
                for row_number, original in ((44, rows[1]), (49, rows[2])):
                    c_change = changes.get((row_number, "C"))
                    if should_transfer:
                        self.assertIsNotNone(c_change)
                        self.assertEqual(c_change.new, original.result)
                    else:
                        self.assertIsNone(c_change)
                    self.assertIsNone(changes[(row_number, "D")].new)

    def test_transferred_workout_plan_controls_result_formatting(self):
        with tempfile.TemporaryDirectory() as directory:
            planned_workout = (
                "20-30min DL\n"
                "Koordination + Steig.\n"
                "2x300m 60s 1min GP\n"
                "5min ausl. + Gym."
            )
            branch_row = PlanRow(
                row=4,
                date=datetime(2026, 5, 17),
                week_number=21,
                kind=RowKind.DAY,
                plan="10km DL",
                result="Wenn Dortmund\n3km einl.",
                content_kind=ContentKind.ALTERNATIVE,
                workout_types=[WorkoutType.EASY_RUN],
                branch_hint="Wenn Dortmund",
                branch_group=1,
            )
            row = PlanRow(
                row=5,
                date=datetime(2026, 5, 18),
                week_number=21,
                kind=RowKind.DAY,
                plan=None,
                result=planned_workout,
                content_kind=ContentKind.RESULT,
                workout_types=[WorkoutType.UNKNOWN],
            )
            plan = TrainingPlan(
                path=Path("plan.xlsx"),
                sheet_name="Tabelle1",
                rows=[branch_row, row],
                weeks=[WeekBlock("21. KW.", 21, 4, 5)],
                branches=[
                    BranchGroup(
                        id=1,
                        week_number=21,
                        rows=[4],
                        date=branch_row.date,
                        evidence="Wenn Dortmund",
                    )
                ],
            )
            activity = GarminActivity(
                activity_id="activity",
                name="Bonn Laufen",
                activity_type="running",
                start_local=datetime(2026, 5, 18, 10),
                distance_km=10,
                duration_seconds=2400,
                avg_hr=150,
                max_hr=170,
                avg_pace_sec_per_km=240,
                elevation_gain=0,
            )
            matches = {
                5: ActivityMatch(5, datetime(2026, 5, 18).date(), activity, 1)
            }
            laps = [
                GarminLap(1, 300, 63, 117, 120, 4.76, 210),
                GarminLap(2, 300, 61, 126, 130, 4.92, 203),
            ]

            with patch("garmin_ssf.filler.match_plan_rows", return_value=matches):
                fill = build_fill_plan(
                    plan,
                    activities=[],
                    laps_by_id={"activity": laps},
                    scenario_override="race",
                )

            changes = {(change.row, change.column): change for change in fill.changes}
            self.assertEqual(changes[(5, "C")].new, planned_workout)
            self.assertIn("2x300 - Splits:\n", changes[(5, "D")].new)
            self.assertIn("1. 0,30 km · 1:03", changes[(5, "D")].new)
            self.assertNotIn(DEVIATION_MARKER, changes[(5, "D")].new)

    def test_note_is_written_for_planned_workout_without_activity(self):
        plan = make_plan(
            None,
            ContentKind.EMPTY,
            workout=WorkoutType.EASY_RUN,
            plan="10km DL",
        )
        plan.rows[0].branch_hint = None
        plan.rows[0].branch_group = None
        plan.branches = []

        fill = build_fill_plan(plan, notes={5: "krank"})

        d_changes = [change for change in fill.changes if change.column == "D"]
        self.assertEqual(len(d_changes), 1)
        self.assertEqual(d_changes[0].new, "krank")
        self.assertEqual(d_changes[0].italic_note, "krank")

    def test_note_replaces_unrun_race_title(self):
        label = "Wettkampf Musterstadt 5000m"
        plan = make_plan(
            label,
            ContentKind.UNKNOWN,
            workout=WorkoutType.UNKNOWN,
            plan="",
        )
        plan.rows[0].branch_hint = None
        plan.rows[0].branch_group = None
        plan.branches = []

        fill = build_fill_plan(plan, notes={5: "krank"})

        d_changes = [change for change in fill.changes if change.column == "D"]
        self.assertEqual(len(d_changes), 1)
        self.assertEqual(d_changes[0].old, label)
        self.assertEqual(d_changes[0].new, "krank")
        self.assertEqual(d_changes[0].italic_note, "krank")

    def test_scenario_override(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Silvesterlauf 2026")]
            plan = make_plan(
                "(kann auch mit GPS gemacht werden):\n3km einl.",
                ContentKind.ALTERNATIVE,
            )

            fill = build_fill_plan(
                plan, activities=activities, scenario_override="no_race"
            )

            self.assertEqual(fill.decisions[0].source, "flag")
            c_changes = [change for change in fill.changes if change.column == "C"]
            self.assertEqual(c_changes[0].new, "3km einl.")

    def test_race_result_is_written_with_note(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Brühl Laufen")]
            plan = make_plan(
                "Brühler Stadtlauf 5km",
                ContentKind.RESULT,
                plan="Brühler Stadtlauf 5km",
            )

            fill = build_fill_plan(
                plan, activities=activities, notes={5: "lief gut"}
            )

            d_changes = [change for change in fill.changes if change.column == "D"]
            self.assertEqual(len(d_changes), 1)
            self.assertEqual(d_changes[0].reason, "refresh")
            self.assertTrue(d_changes[0].new.startswith("Brühler Stadtlauf 5km"))
            self.assertIn("10,00 km", d_changes[0].new)
            self.assertTrue(d_changes[0].new.endswith("lief gut"))
            self.assertEqual(d_changes[0].italic_note, "lief gut")

    def test_existing_race_note_is_preserved_when_refreshing_result(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Brühl Laufen")]
            plan = make_plan(
                "Brühler Stadtlauf 5km\nNotiz: war mega heiß",
                ContentKind.RESULT,
                plan="Brühler Stadtlauf 5km",
            )

            fill = build_fill_plan(plan, activities=activities)

            d_changes = [change for change in fill.changes if change.column == "D"]
            self.assertEqual(len(d_changes), 1)
            self.assertIn("10,00 km", d_changes[0].new)
            self.assertTrue(d_changes[0].new.endswith("war mega heiß"))
            self.assertEqual(d_changes[0].italic_note, "war mega heiß")

    def test_general_note_can_be_added_replaced_or_cleared(self):
        cases = [
            (
                "12km – 4:50/km – HF 150",
                None,
                "lief gut",
                "10,00 km · 4:00/km · HF 155\nlief gut",
            ),
            (
                "12km – 4:50/km – HF 150\nwar zäh",
                "war zäh",
                "lief gut",
                "10,00 km · 4:00/km · HF 155\nlief gut",
            ),
            (
                "12km – 4:50/km – HF 150\nnotiz: war zäh",
                "war zäh",
                "lief gut",
                "10,00 km · 4:00/km · HF 155\nlief gut",
            ),
            (
                "12km – 4:50/km – HF 150\nwar zäh",
                "war zäh",
                None,
                "10,00 km · 4:00/km · HF 155",
            ),
        ]
        for result, existing_note, new_note, expected in cases:
            with self.subTest(new_note=new_note, existing_note=existing_note):
                plan = make_plan(
                    result,
                    ContentKind.RESULT,
                    workout=WorkoutType.EASY_RUN,
                    plan="10km DL",
                )
                row = plan.rows[0]
                row.branch_hint = None
                row.branch_group = None
                row.manual_note = existing_note
                plan.branches = []

                fill = build_fill_plan(
                    plan,
                    activities=[make_activity("Laufen")],
                    notes={5: new_note},
                )

                d_changes = [
                    change for change in fill.changes if change.column == "D"
                ]
                self.assertEqual(len(d_changes), 1)
                self.assertEqual(d_changes[0].new, expected)
                if new_note:
                    self.assertEqual(d_changes[0].italic_note, new_note)

    def test_activity_is_written_on_blank_plan_day(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Laufen")]
            row = PlanRow(
                row=5,
                date=datetime(2026, 5, 18),
                week_number=21,
                kind=RowKind.DAY,
                result="Pfingstmontag\nKein Gruppentraining",
                content_kind=ContentKind.NOTE,
                workout_types=[WorkoutType.UNKNOWN],
            )
            plan = TrainingPlan(
                path=Path("plan.xlsx"),
                sheet_name="Tabelle1",
                rows=[row],
                weeks=[WeekBlock("21. KW.", 21, 5, 5)],
            )

            fill = build_fill_plan(plan, activities=activities)

            result_changes = [
                change for change in fill.changes if change.column == "D"
            ]
            self.assertEqual(len(result_changes), 1)
            self.assertTrue(result_changes[0].new.startswith("Abweichend vom Plan\n"))
            self.assertIn("10,00 km", result_changes[0].new)
            self.assertNotIn("Pfingstmontag", result_changes[0].new)
            self.assertNotIn("Kein Gruppentraining", result_changes[0].new)

    def test_existing_deviation_marker_is_simplified_and_reformatted(self):
        with tempfile.TemporaryDirectory() as directory:
            activities = [make_activity("Laufen")]
            value = (
                "Abweichend vom Plan: Rad statt Laufeinheit\n"
                "10,00 km · 4:00/km · HF 155"
            )
            row = PlanRow(
                row=5,
                date=datetime(2026, 5, 18),
                week_number=21,
                kind=RowKind.DAY,
                plan="Rad 60km",
                result=value,
                content_kind=ContentKind.RESULT,
                workout_types=[WorkoutType.BIKE],
            )
            plan = TrainingPlan(
                path=Path("plan.xlsx"),
                sheet_name="Tabelle1",
                rows=[row],
                weeks=[WeekBlock("21. KW.", 21, 5, 5)],
            )

            fill = build_fill_plan(plan, activities=activities)

            result_changes = [
                change for change in fill.changes if change.column == "D"
            ]
            self.assertEqual(len(result_changes), 1)
            self.assertEqual(
                result_changes[0].new,
                "Abweichend vom Plan\n10,00 km · 4:00/km · HF 155",
            )
            self.assertEqual(
                result_changes[0].italic_ranges,
                ((0, len("Abweichend vom Plan")),),
            )


if __name__ == "__main__":
    unittest.main()
