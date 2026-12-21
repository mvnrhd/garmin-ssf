from datetime import datetime
import unittest

from garmin_ssf.activity_mapper import HALF_MARATHON_RACE_REASON
from garmin_ssf.branch_resolution import (
    NO_RACE_SCENARIO,
    RACE_SCENARIO,
    UNKNOWN_SCENARIO,
    alternative_scenario,
    choose_plan,
    detect_scenario,
    strip_alternative_prefix,
)
from garmin_ssf.models import (
    ActivityMatch,
    GarminActivity,
    PlanRow,
    WorkoutType,
)


def make_activity(name):
    return GarminActivity(
        activity_id="1",
        name=name,
        activity_type="running",
        start_local=datetime(2026, 5, 18, 10, 0),
        distance_km=10.0,
        duration_seconds=2400,
        avg_hr=155,
        max_hr=170,
        avg_pace_sec_per_km=240,
        elevation_gain=10,
    )


class BranchResolutionTests(unittest.TestCase):
    def test_alternative_scenario(self):
        self.assertEqual(
            alternative_scenario("Wenn kein Wettkampf: 10km DL"), NO_RACE_SCENARIO
        )
        self.assertEqual(
            alternative_scenario("(kann auch mit GPS gemacht werden): 3km"),
            NO_RACE_SCENARIO,
        )
        self.assertEqual(alternative_scenario("Wenn Wettkampf: 10km"), RACE_SCENARIO)
        self.assertEqual(alternative_scenario("Wenn Dortmund"), RACE_SCENARIO)
        self.assertEqual(alternative_scenario("Gym."), UNKNOWN_SCENARIO)
        self.assertEqual(alternative_scenario(None), UNKNOWN_SCENARIO)

    def test_strip_alternative_prefix(self):
        self.assertEqual(
            strip_alternative_prefix("Wenn kein Wettkampf:\n10km DL\nGym."),
            "10km DL\nGym.",
        )
        self.assertEqual(
            strip_alternative_prefix("Wenn Dortmund\n3km einl.\nGym."),
            "3km einl.\nGym.",
        )
        self.assertEqual(
            strip_alternative_prefix(
                "(kann auch mit GPS gemacht werden): \n3km einl.\n8km GA2DL"
            ),
            "3km einl.\n8km GA2DL",
        )
        self.assertEqual(strip_alternative_prefix("10km DL"), "10km DL")

    def test_detect_race_scenario_from_activity_name(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.RACE])
        match = ActivityMatch(
            row=5, date=None, activity=make_activity("Silvesterlauf 2026"), score=0
        )

        scenario, source = detect_scenario([row], {5: match})

        self.assertEqual(scenario, RACE_SCENARIO)
        self.assertIn("Silvesterlauf", source)

    def test_detect_race_scenario_from_event_title_in_result(self):
        row = PlanRow(
            row=64,
            result="LVN-Cross Wesseling",
            workout_types=[WorkoutType.DEVELOPMENT_RUN],
        )
        match = ActivityMatch(
            row=64,
            date=None,
            activity=make_activity("Wesseling Laufen"),
            score=0,
        )

        scenario, source = detect_scenario([row], {64: match})

        self.assertEqual(scenario, RACE_SCENARIO)
        self.assertIn("Wesseling Laufen", source)

    def test_detect_race_scenario_from_inferred_half_marathon(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.EASY_RUN])
        match = ActivityMatch(
            row=5,
            date=None,
            activity=make_activity("Dortmund Laufen"),
            score=0,
            reasons=[HALF_MARATHON_RACE_REASON],
        )

        scenario, source = detect_scenario([row], {5: match})

        self.assertEqual(scenario, RACE_SCENARIO)
        self.assertIn("half-marathon activity", source)

    def test_detect_no_race_scenario(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.RACE])
        match = ActivityMatch(
            row=5, date=None, activity=make_activity("8km GA2DL"), score=0
        )

        scenario, _source = detect_scenario([row], {5: match})

        self.assertEqual(scenario, NO_RACE_SCENARIO)

    def test_choose_plan_uses_alternative_for_matching_scenario(self):
        row = PlanRow(
            row=5,
            plan="20min lockerer DL",
            result="Wenn kein Wettkampf:\n10km DL",
            workout_types=[WorkoutType.LONG_RUN],
        )

        plan, used = choose_plan(row, NO_RACE_SCENARIO)
        self.assertEqual(plan, "10km DL")
        self.assertTrue(used)

        plan, used = choose_plan(row, RACE_SCENARIO)
        self.assertEqual(plan, "20min lockerer DL")
        self.assertFalse(used)


if __name__ == "__main__":
    unittest.main()
