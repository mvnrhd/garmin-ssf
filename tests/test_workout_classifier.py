import unittest

from garmin_ssf.models import WorkoutType
from garmin_ssf.workout_classifier import classify_workout, extract_planned_km


class WorkoutClassifierTests(unittest.TestCase):
    def test_easy_run_with_strength(self):
        types = classify_workout("8km DL (Puls 145-155)\nStabi / Kraft / Gym")
        self.assertIn(WorkoutType.EASY_RUN, types)
        self.assertIn(WorkoutType.STRENGTH, types)

    def test_long_run_priority(self):
        types = classify_workout("20km DL (<150)\n5x100m Steig.")
        self.assertEqual(types[0], WorkoutType.LONG_RUN)

    def test_short_dl_is_not_long_run(self):
        types = classify_workout("10km DL (Puls 145-155)")
        self.assertNotIn(WorkoutType.LONG_RUN, types)

    def test_race(self):
        types = classify_workout("Testlauf Wettkampf Porz 5km / 10km")
        self.assertEqual(types[0], WorkoutType.RACE)

    def test_half_marathon_abbreviation_is_a_race(self):
        types = classify_workout("HM Dortmund")
        self.assertEqual(types, [WorkoutType.RACE])

    def test_intervals(self):
        types = classify_workout("3km einl.\n10x500m 1:30min TP 1:42min\n3km ausl.")
        self.assertIn(WorkoutType.INTERVALS, types)

    def test_abbreviations(self):
        self.assertIn(WorkoutType.INTERVALS, classify_workout("Steig."))
        self.assertIn(WorkoutType.INTERVALS, classify_workout("BS mit GP"))
        self.assertIn(WorkoutType.STRENGTH, classify_workout("Gym. / Dehnen"))

    def test_bike(self):
        types = classify_workout("Rad indoor: 1:26:06")
        self.assertIn(WorkoutType.BIKE, types)

    def test_planned_km_hints(self):
        hints = extract_planned_km("3+12+3km DL\n10x500m 1:30min TP")
        self.assertEqual(hints, [3.0, 12.0, 3.0, 5.0])

    def test_planned_km_hints_support_nested_and_variable_repetitions(self):
        hints = extract_planned_km(
            "2x5x80m\n2x4-5x300m\n6-8x400m"
        )
        self.assertEqual(hints, [0.8, 2.7, 2.8])


if __name__ == "__main__":
    unittest.main()
