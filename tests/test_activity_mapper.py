from datetime import datetime
import unittest

from garmin_ssf.activity_mapper import (
    HALF_MARATHON_RACE_REASON,
    activity_family,
    match_plan_rows,
)
from garmin_ssf.models import GarminActivity, PlanRow, RowKind, WorkoutType


def make_activity(
    activity_id="1",
    day=19,
    activity_type="running",
    distance_km=12.09,
):
    return GarminActivity(
        activity_id=activity_id,
        name="Lauf",
        activity_type=activity_type,
        start_local=datetime(2026, 5, day, 7, 30),
        distance_km=distance_km,
        duration_seconds=3510,
        avg_hr=139,
        max_hr=158,
        avg_pace_sec_per_km=291,
        elevation_gain=42,
    )


def make_row(workout=WorkoutType.LONG_RUN, day=19, planned_km=(12.0,)):
    return PlanRow(
        row=4,
        date=datetime(2026, 5, day),
        kind=RowKind.DAY,
        workout_types=[workout],
        planned_km=list(planned_km),
    )


class ActivityMapperTests(unittest.TestCase):
    def test_activity_family(self):
        self.assertEqual(activity_family(make_activity()), WorkoutType.EASY_RUN)
        self.assertEqual(
            activity_family(make_activity(activity_type="cycling")), WorkoutType.BIKE
        )
        self.assertEqual(
            activity_family(make_activity(activity_type="strength")),
            WorkoutType.STRENGTH,
        )

    def test_same_day_candidate_wins(self):
        same_day = make_activity("same", day=19)
        next_day = make_activity("next", day=20)

        match = match_plan_rows([make_row()], [next_day, same_day])[4]

        self.assertEqual(match.activity.activity_id, "same")
        self.assertIn("date", match.reasons)

    def test_no_candidate_for_far_away_activity(self):
        far_away = make_activity("far", day=23)

        match = match_plan_rows([make_row()], [far_away])[4]

        self.assertIsNone(match.activity)
        self.assertEqual(match.reasons, ["no candidate"])

    def test_type_mismatch_is_penalized(self):
        run = make_activity("run", day=19)
        bike = make_activity("bike", day=19, activity_type="cycling")

        match = match_plan_rows([make_row(WorkoutType.BIKE)], [bike, run])[4]

        self.assertEqual(match.activity.activity_id, "bike")

    def test_alternative_activity_is_kept(self):
        running = make_activity("run", day=19)
        bike = make_activity("bike", day=19, activity_type="cycling")

        match = match_plan_rows([make_row(WorkoutType.LONG_RUN)], [running, bike])[4]

        self.assertEqual(match.activity.activity_id, "run")
        self.assertEqual([item.activity_id for item in match.alternatives], ["bike"])

    def test_activity_is_assigned_to_only_one_row(self):
        activity = make_activity("only", day=19)
        first = make_row(WorkoutType.EASY_RUN, day=19)
        second = make_row(WorkoutType.EASY_RUN, day=20)
        second.row = 5

        matches = match_plan_rows([first, second], [activity])

        self.assertEqual(matches[4].activity.activity_id, "only")
        self.assertIsNone(matches[5].activity)

    def test_header_rows_are_ignored(self):
        header = PlanRow(row=1, kind=RowKind.HEADER)

        self.assertEqual(match_plan_rows([header], []), {})

    def test_road_biking_is_bike(self):
        self.assertEqual(
            activity_family(make_activity(activity_type="road_biking")),
            WorkoutType.BIKE,
        )

    def test_unknown_activity_is_kept_on_its_local_date(self):
        yoga = make_activity("yoga", day=19, activity_type="yoga")

        match = match_plan_rows([make_row()], [yoga])[4]

        self.assertEqual(match.activity.activity_id, "yoga")

    def test_all_same_day_activities_are_kept_together(self):
        run = make_activity("run", day=19, distance_km=8)
        bike = make_activity(
            "bike", day=19, activity_type="cycling", distance_km=20
        )
        strength = make_activity(
            "strength", day=19, activity_type="strength", distance_km=0
        )

        match = match_plan_rows([make_row()], [run, bike, strength])[4]

        ids = {match.activity.activity_id} | {
            activity.activity_id for activity in match.alternatives
        }
        self.assertEqual(ids, {"run", "bike", "strength"})

    def test_bike_wins_for_same_day_run_plan(self):
        bike = make_activity("bike", day=24, activity_type="road_biking", distance_km=68.47)
        nearby_run = make_activity("run", day=23, distance_km=1.07)
        row = make_row(WorkoutType.LONG_RUN, day=24, planned_km=(18.0,))

        match = match_plan_rows([row], [nearby_run, bike])[4]

        self.assertEqual(match.activity.activity_id, "bike")

    def test_half_marathon_with_same_name_warmup_wins_over_warmup_match(self):
        row = make_row(
            WorkoutType.EASY_RUN,
            day=19,
            planned_km=(8.0, 1.5),
        )
        row.workout_types = [
            WorkoutType.INTERVALS,
            WorkoutType.EASY_RUN,
            WorkoutType.STRENGTH,
        ]
        warmup = make_activity("warmup", day=19, distance_km=2.96)
        warmup.name = "Dortmund Laufen"
        warmup.start_local = datetime(2026, 5, 19, 10, 19)
        race = make_activity("race", day=19, distance_km=21.27)
        race.name = "Dortmund Laufen"
        race.start_local = datetime(2026, 5, 19, 11, 0)

        match = match_plan_rows([row], [warmup, race])[4]

        self.assertEqual(match.activity.activity_id, "race")
        self.assertIn(HALF_MARATHON_RACE_REASON, match.reasons)
        self.assertEqual(
            [activity.activity_id for activity in match.alternatives], ["warmup"]
        )

    def test_half_marathon_plan_prefers_race_distance_to_warmup(self):
        row = make_row(WorkoutType.RACE, day=19, planned_km=())
        row.plan = "HM Dortmund"
        warmup = make_activity("warmup", day=19, distance_km=2.96)
        warmup.name = "Dortmund Laufen"
        race = make_activity("race", day=19, distance_km=21.27)
        race.name = "Dortmund Laufen"
        race.start_local = datetime(2026, 5, 19, 11, 0)

        match = match_plan_rows([row], [warmup, race])[4]

        self.assertEqual(match.activity.activity_id, "race")
        self.assertIn(HALF_MARATHON_RACE_REASON, match.reasons)

    def test_half_marathon_distance_on_long_run_is_not_inferred_as_race(self):
        row = make_row(WorkoutType.LONG_RUN, day=19, planned_km=(20.0,))
        warmup = make_activity("warmup", day=19, distance_km=2.96)
        warmup.name = "Dortmund Laufen"
        warmup.start_local = datetime(2026, 5, 19, 10, 19)
        long_run = make_activity("long-run", day=19, distance_km=21.27)
        long_run.name = "Dortmund Laufen"
        long_run.start_local = datetime(2026, 5, 19, 11, 0)

        match = match_plan_rows([row], [warmup, long_run])[4]

        self.assertEqual(match.activity.activity_id, "long-run")
        self.assertNotIn(HALF_MARATHON_RACE_REASON, match.reasons)

    def test_activity_is_not_shifted_to_neighbor_day_when_same_day_plan_exists(self):
        activity = make_activity("same-day", day=19, distance_km=1.07)
        planned_day = make_row(WorkoutType.INTERVALS, day=19)
        next_day = make_row(WorkoutType.EASY_RUN, day=20)
        next_day.row = 5

        matches = match_plan_rows([planned_day, next_day], [activity])

        self.assertEqual(matches[4].activity.activity_id, "same-day")
        self.assertIsNone(matches[5].activity)

    def test_one_day_date_difference_is_not_matched(self):
        run_plan = make_row(WorkoutType.EASY_RUN, day=19)

        for day in (18, 20):
            with self.subTest(activity_day=day):
                run = make_activity("run", day=day)
                match = match_plan_rows([run_plan], [run])[4]
                self.assertIsNone(match.activity)

    def test_blank_plan_row_is_matched_to_real_activity(self):
        blank = PlanRow(
            row=9,
            date=datetime(2026, 5, 24),
            kind=RowKind.DAY,
            workout_types=[WorkoutType.UNKNOWN],
        )
        activity = make_activity("run", day=24)

        self.assertEqual(match_plan_rows([blank], [activity])[9].activity, activity)


if __name__ == "__main__":
    unittest.main()
