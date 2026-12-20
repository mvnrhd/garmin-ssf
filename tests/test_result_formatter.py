from datetime import datetime
import unittest

from garmin_ssf.models import (
    ActivityMatch,
    GarminActivity,
    GarminLap,
    PlanRow,
    WorkoutType,
)
from garmin_ssf.result_formatter import format_result


def make_activity(distance_km=12.09, avg_hr=139, pace=291, activity_type="running"):
    return GarminActivity(
        activity_id="1",
        name="12km DL",
        activity_type=activity_type,
        start_local=datetime(2026, 5, 19, 7, 30),
        distance_km=distance_km,
        duration_seconds=3510,
        avg_hr=avg_hr,
        max_hr=158,
        avg_pace_sec_per_km=pace,
        elevation_gain=42,
    )


def make_match(activity=None, alternatives=None):
    return ActivityMatch(
        row=4,
        date=None,
        activity=activity,
        score=0,
        alternatives=alternatives or [],
    )


class ResultFormatterTests(unittest.TestCase):
    def test_long_run_format(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.LONG_RUN])

        result = format_result(row, make_match(make_activity()))

        self.assertEqual(result, "12,09 km · 4:51/km · HF 139")

    def test_interval_format_with_laps(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.INTERVALS])
        laps = [
            GarminLap(1, 500, 101, 144, 150, 4.95, 101),
            GarminLap(2, 500, 102, 162, 168, 4.90, 102),
        ]

        result = format_result(row, make_match(make_activity()), laps=laps)

        self.assertIn("2×500 m", result)
        self.assertIn("1:41–1:42", result)
        self.assertIn("HF 144–162", result)

    def test_long_laps_show_pace_range(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.LONG_RUN])
        laps = [
            GarminLap(1, 5000, 1450, 138, 145, 3.45, 290),
            GarminLap(2, 5000, 1500, 146, 153, 3.33, 300),
        ]

        result = format_result(row, make_match(make_activity()), laps=laps)

        self.assertIn("2 Laps", result)
        self.assertIn("Pace 4:50–5:00/km", result)
        self.assertIn("HF 138–146", result)

    def test_progressive_run_lists_each_split_with_heart_rate(self):
        row = PlanRow(
            row=4,
            plan="3+12+3km DL (gesteigert alle 4km)",
            workout_types=[WorkoutType.EASY_RUN],
        )
        laps = [
            GarminLap(1, 3001.2, 863.247, 133, 148, 3.477, 287.604),
            GarminLap(2, 4997.78, 1365.445, 147, 167, 3.66, 273.224),
            GarminLap(3, 5002, 1284.1, 160, 173, 3.895, 256.739),
            GarminLap(4, 4996.65, 1227.562, 161, 173, 4.07, 245.700),
            GarminLap(5, 1735.11, 485.711, 156, 175, 3.572, 279.955),
        ]

        result = format_result(row, make_match(make_activity()), laps=laps)

        self.assertIn("3,00 km: 14:23 · 4:48/km · HF 133", result)
        self.assertIn("5,00 km: 22:45 · 4:33/km · HF 147", result)
        self.assertIn("5,00 km: 21:24 · 4:17/km · HF 160", result)
        self.assertIn("5,00 km: 20:28 · 4:06/km · HF 161", result)
        self.assertIn("1,74 km: 8:06 · 4:40/km · HF 156", result)

    def test_progressive_run_omits_single_lap_matching_whole_activity(self):
        activity = make_activity(distance_km=20.21, avg_hr=136, pace=307)
        activity.duration_seconds = 6194.05
        row = PlanRow(
            row=4,
            plan="3+15+3km DL (gesteigert alle 4km)",
            workout_types=[WorkoutType.EASY_RUN],
        )
        total_lap = GarminLap(
            1, 20206.92, 6194.053, 136, 155, 3.262, 306.56
        )

        result = format_result(row, make_match(activity), laps=[total_lap])

        self.assertEqual(result, "20,21 km · 5:07/km · HF 136")

    def test_not_found(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.EASY_RUN])

        self.assertEqual(format_result(row, make_match()), "nicht gefunden")

    def test_rest_day(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.REST], plan="frei")

        self.assertEqual(format_result(row, make_match()), "kein Training")

    def test_branch_decision(self):
        row = PlanRow(
            row=4,
            workout_types=[WorkoutType.RACE],
            branch_hint="Wenn Wettkampf: ...",
        )

        self.assertEqual(
            format_result(row, make_match(make_activity())),
            "[Wettkampf-Entscheidung noetig]",
        )

    def test_bike_result(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.BIKE])

        result = format_result(
            row, make_match(make_activity(distance_km=42.5, activity_type="cycling"))
        )

        self.assertTrue(result.startswith("Rad 42,50 km"))
        self.assertIn("HF 139", result)

    def test_unknown_activity_keeps_its_name_and_duration(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.UNKNOWN])
        yoga = make_activity(distance_km=None, activity_type="yoga")
        yoga.name = "Yoga"
        yoga.duration_seconds = 1515.6
        yoga.avg_pace_sec_per_km = None
        yoga.avg_hr = 66

        result = format_result(row, make_match(yoga))

        self.assertIn("Yoga · ", result)
        self.assertIn("25:16", result)
        self.assertIn("HF 66", result)

    def test_same_day_activities_are_formatted_in_time_order(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.LONG_RUN])
        yoga = make_activity(distance_km=None, activity_type="yoga")
        yoga.name = "Yoga"
        yoga.start_local = datetime(2026, 5, 24, 18, 26)
        bike = make_activity(distance_km=68.47, activity_type="road_biking")
        bike.start_local = datetime(2026, 5, 24, 10, 43)

        result = format_result(row, make_match(yoga, alternatives=[bike]))

        self.assertLess(result.index("Rad 68,47 km"), result.index("Yoga · "))

    def test_race_result_ignores_other_same_day_activities(self):
        row = PlanRow(
            row=4,
            workout_types=[WorkoutType.RACE],
            plan="Brühler Stadtlauf 5km",
        )
        race = make_activity(distance_km=5.13)
        race.activity_id = "race"
        race.name = "Brühl Laufen"
        race.start_local = datetime(2026, 5, 23, 15, 31)
        race.duration_seconds = 1063.867
        race.avg_pace_sec_per_km = 207.0
        race.avg_hr = 158
        warmup = make_activity(distance_km=1.07)
        warmup.activity_id = "warmup"
        warmup.name = "Brühl Laufen"
        warmup.start_local = datetime(2026, 5, 23, 15, 14)
        cooldown = make_activity(distance_km=2.66)
        cooldown.activity_id = "cooldown"
        cooldown.name = "Bonn Laufen"
        cooldown.start_local = datetime(2026, 5, 23, 17, 31)

        result = format_result(
            row, make_match(race, alternatives=[warmup, cooldown])
        )

        lines = result.splitlines()
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("Brühler Stadtlauf 5km"))
        self.assertIn("5,13 km", lines[0])
        self.assertIn("17:44", lines[0])
        self.assertNotIn("1,07 km", result)
        self.assertNotIn("2,66 km", result)
        self.assertNotIn("Bonn Laufen", result)

    def test_race_result_lists_each_garmin_split(self):
        row = PlanRow(
            row=4,
            workout_types=[WorkoutType.RACE],
            plan="Nippeser Geländelauf",
        )
        race = make_activity(distance_km=5.0)
        race.activity_id = "race"
        race.name = "Köln Laufen"
        race.duration_seconds = 1200
        race.avg_pace_sec_per_km = 240
        race.avg_hr = 160
        warmup = make_activity(distance_km=2.73)
        warmup.activity_id = "warmup"
        warmup.name = "Köln Laufen"
        laps = [
            GarminLap(1, 1000, 245, 150, 158, 4.08, 245),
            GarminLap(2, 1000, 235, 162, 170, 4.26, 235),
        ]

        result = format_result(
            row,
            make_match(race, alternatives=[warmup]),
            laps=laps,
        )

        self.assertIn("Nippeser Geländelauf · 5,00 km", result)
        self.assertIn("1,00 km: 4:05 · 4:05/km · HF 150", result)
        self.assertIn("1,00 km: 3:55 · 3:55/km · HF 162", result)
        self.assertNotIn("2,73 km", result)

    def test_race_name_is_shown(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.RACE])
        activity = make_activity()
        activity.name = "Silvesterlauf"

        self.assertTrue(format_result(row, make_match(activity)).startswith("Silvesterlauf"))

    def test_race_plan_label_is_used(self):
        row = PlanRow(
            row=4,
            workout_types=[WorkoutType.RACE],
            plan="Brühler Stadtlauf 5km",
        )
        activity = make_activity()
        activity.name = "Brühl Laufen"

        result = format_result(row, make_match(activity))

        self.assertTrue(result.startswith("Brühler Stadtlauf 5km"))
        self.assertIn("12,09 km", result)
        self.assertIn("58:30", result)

    def test_note_is_appended(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.EASY_RUN])

        result = format_result(row, make_match(make_activity()), notes="  lief gut ")

        self.assertTrue(result.endswith("lief gut"))
        self.assertNotIn("Notiz:", result)

    def test_road_biking_result(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.LONG_RUN])
        activity = make_activity(distance_km=68.47, activity_type="road_biking")

        result = format_result(row, make_match(activity))

        self.assertTrue(result.startswith("Abweichend vom Plan\n"))
        self.assertIn("Rad 68,47 km", result)
        self.assertNotIn("Laps", result)

    def test_interval_session_uses_alternative_laps(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan="3km einl.\n4x(400m / 500m / 300m)\n3km ausl.",
        )
        interval = make_activity(distance_km=6.78)
        interval.activity_id = "intervals"
        warmup = make_activity(distance_km=2.43)
        warmup.activity_id = "warmup"
        cooldown = make_activity(distance_km=1.64)
        cooldown.activity_id = "cooldown"
        laps = [
            GarminLap(1, 400, 78, 140, 150, 5.0, 195),
            GarminLap(2, 500, 101, 145, 155, 4.95, 202),
            GarminLap(3, 300, 55, 150, 160, 5.4, 185),
        ]
        match = make_match(interval, alternatives=[warmup, cooldown])

        result = format_result(row, match, laps_by_id={"intervals": laps})

        self.assertIn("EL: 2,43 km", result)
        self.assertIn("1x(400/500/300): 1:18/1:41/55''", result)
        self.assertIn("HF 140–150", result)
        self.assertIn("AL: 1,64 km", result)

    def test_interval_session_parses_unparenthesized_400m_and_eil_abbreviation(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan=(
                "3km eil.\n"
                "4x80m Steig.\n"
                "4x30m BS 2min GP\n"
                "12x400m 1:30min TP 77s"
            ),
        )
        warmup = make_activity(distance_km=2.49)
        warmup.activity_id = "warmup"
        intervals = make_activity(distance_km=7.04)
        intervals.activity_id = "intervals"
        cooldown = make_activity(distance_km=1.07)
        cooldown.activity_id = "cooldown"
        laps = []
        for index in range(12):
            laps.append(GarminLap(index * 2 + 1, 400, 76, 145, 150, 5.26, 190))
            if index < 11:
                laps.append(GarminLap(index * 2 + 2, 200, 90, 140, 148, 2.22, 450))
        match = make_match(warmup, alternatives=[intervals, cooldown])

        result = format_result(row, match, laps_by_id={"intervals": laps})

        self.assertIn("EL: 2,49 km", result)
        self.assertIn("12x400:", result)
        self.assertIn("Weitere Garmin-Aktivität:", result)
        self.assertNotIn("80", result)
        self.assertNotIn("30", result)

    def test_deviation_marks_bike_instead_of_planned_run(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.EASY_RUN],
            plan="12km DL",
        )
        bike = make_activity(distance_km=54.63, activity_type="road_biking")

        result = format_result(row, make_match(bike))

        self.assertTrue(result.startswith("Abweichend vom Plan\n"))
        self.assertIn("Rad 54,63 km", result)

    def test_deviation_detects_intervals_on_easy_run_day(self):
        row = PlanRow(row=5, workout_types=[WorkoutType.EASY_RUN], plan="12km DL")
        activity = make_activity()
        laps = []
        for index in range(4):
            laps.append(GarminLap(index * 2 + 1, 400, 76, 145, 150, 5.26, 190))
            if index < 3:
                laps.append(GarminLap(index * 2 + 2, 200, 90, 140, 148, 2.22, 450))

        result = format_result(
            row,
            make_match(activity),
            laps_by_id={activity.activity_id: laps},
        )

        self.assertTrue(result.startswith("Abweichend vom Plan\n"))

    def test_interval_session_parses_multiple_workout_blocks(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan=(
                "3km einl.\n"
                "3x2000m / 2x1000m 3min / 2min TP\n"
                "3km ausl."
            ),
        )
        warmup = make_activity(distance_km=2.56)
        warmup.activity_id = "warmup"
        intervals = make_activity(distance_km=9.44)
        intervals.activity_id = "intervals"
        cooldown = make_activity(distance_km=2.54)
        cooldown.activity_id = "cooldown"
        laps = [
            GarminLap(1, 2010, 460, 143, 150, 4.35, 230),
            GarminLap(2, 474, 180, 131, 140, 2.63, 380),
            GarminLap(3, 2017, 460, 143, 150, 4.38, 228),
            GarminLap(4, 340, 180, 133, 140, 1.89, 530),
            GarminLap(5, 2000, 460, 146, 152, 4.35, 230),
            GarminLap(6, 314, 182, 134, 140, 1.73, 578),
            GarminLap(7, 1017, 213, 149, 155, 4.77, 209),
            GarminLap(8, 274, 120, 146, 150, 2.28, 438),
            GarminLap(9, 998, 218, 148, 155, 4.58, 218),
        ]
        match = make_match(intervals, alternatives=[warmup, cooldown])

        result = format_result(row, match, laps_by_id={"intervals": laps})

        self.assertIn(
            "3x2000: 7:40, 7:40, 7:40 – 2x1000: 3:33, 3:38", result
        )
        self.assertIn("EL: 2,56 km", result)
        self.assertIn("AL: 2,54 km", result)

    def test_interval_session_keeps_single_effort_before_repeated_blocks(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan="4000m / 2x2000m 5min / 3min TP",
        )
        intervals = make_activity(distance_km=8.64)
        intervals.activity_id = "intervals"
        laps = [
            GarminLap(1, 3919, 925, 155, 160, 4.24, 236),
            GarminLap(2, 602, 300, 146, 150, 2.0, 499),
            GarminLap(3, 1985, 454, 173, 180, 4.38, 229),
            GarminLap(4, 187, 194, 146, 150, 0.97, 1035),
            GarminLap(5, 1948, 449, 180, 185, 4.34, 230),
        ]

        result = format_result(row, make_match(intervals), laps_by_id={"intervals": laps})

        self.assertIn("4000: 15:25 – 2x2000: 7:34, 7:29", result)

    def test_strides_do_not_emit_lap_results_as_separate_activity(self):
        row = PlanRow(
            row=4,
            plan="12km DL\n5x100m Steig.",
            workout_types=[WorkoutType.EASY_RUN, WorkoutType.INTERVALS],
        )
        laps = [
            GarminLap(1, 100, 25, 130, 140, 4.0, 250),
            GarminLap(2, 100, 24, 132, 142, 4.1, 240),
        ]

        result = format_result(row, make_match(make_activity()), laps=laps)

        self.assertIn("12,09 km", result)
        self.assertNotIn("Laps", result)
        self.assertNotIn("2×100 m", result)

    def test_sprints_in_warmup_do_not_emit_lap_results(self):
        row = PlanRow(
            row=4,
            plan="3km einl.\n4x50m BS (Sprint) 1:30 GP",
            workout_types=[WorkoutType.EASY_RUN, WorkoutType.INTERVALS],
        )
        laps = [
            GarminLap(1, 50, 12, 130, 140, 4.0, 250),
            GarminLap(2, 50, 11, 132, 142, 4.1, 220),
        ]

        result = format_result(row, make_match(make_activity()), laps=laps)

        self.assertIn("12,09 km", result)
        self.assertNotIn("Laps", result)
        self.assertNotIn("2×50 m", result)


if __name__ == "__main__":
    unittest.main()
