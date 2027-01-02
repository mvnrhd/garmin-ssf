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

        self.assertIn("Intervalle - Splits:\n", result)
        self.assertIn("1. 0,50 km · 1:41 · 3:22/km · HF 144", result)
        self.assertIn("2. 0,50 km · 1:42 · 3:24/km · HF 162", result)

    def test_planned_intervals_mark_deviation_when_detailed_laps_do_not_match(self):
        row = PlanRow(
            row=4,
            plan="3km einl.\n5x600m / 5x400m\n3km ausl.",
            workout_types=[WorkoutType.INTERVALS],
        )
        short_run = make_activity(distance_km=1.56, avg_hr=171, pace=228)
        short_run.activity_id = "short"
        main_run = make_activity(distance_km=9.81, avg_hr=154, pace=250)
        main_run.activity_id = "main"
        main_run.start_local = datetime(2026, 8, 19, 17, 37)
        other_run = make_activity(distance_km=1.51, avg_hr=164, pace=274)
        other_run.activity_id = "other"
        other_run.start_local = datetime(2026, 8, 19, 18, 30)
        match = make_match(short_run, alternatives=[main_run, other_run])
        laps_by_id = {
            "short": [GarminLap(1, 1560, 355, 171, 191, 4.388, 228)],
            "main": [
                GarminLap(1, 2207, 612, 130, 150, 3.597, 278),
                GarminLap(2, 5000, 1145, 162, 180, 4.367, 229),
                GarminLap(3, 1132, 360, 160, 177, 3.144, 319),
                GarminLap(4, 1468, 332, 167, 182, 4.422, 227),
            ],
            "other": [GarminLap(1, 1512, 414, 164, 174, 3.652, 274)],
        }

        result = format_result(
            row,
            match,
            laps=laps_by_id["short"],
            laps_by_id=laps_by_id,
        )

        self.assertTrue(result.startswith("Abweichend vom Plan\n"))

    def test_long_laps_show_pace_range(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.LONG_RUN])
        laps = [
            GarminLap(1, 5000, 1450, 138, 145, 3.45, 290),
            GarminLap(2, 5000, 1500, 146, 153, 3.33, 300),
        ]

        result = format_result(row, make_match(make_activity()), laps=laps)

        self.assertIn("Langer DL - Splits:\n", result)
        self.assertIn("1. 5,00 km · 24:10 · 4:50/km · HF 138", result)
        self.assertIn("2. 5,00 km · 25:00 · 5:00/km · HF 146", result)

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

        self.assertIn("HF 139\nGesteigerter DL - Splits:\n", result)
        self.assertIn("1. 3,00 km · 14:23 · 4:48/km · HF 133", result)
        self.assertIn("2. 5,00 km · 22:45 · 4:33/km · HF 147", result)
        self.assertIn("3. 5,00 km · 21:24 · 4:17/km · HF 160", result)
        self.assertIn("4. 5,00 km · 20:28 · 4:06/km · HF 161", result)
        self.assertIn("5. 1,74 km · 8:06 · 4:40/km · HF 156", result)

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

    def test_development_run_lists_garmin_laps_separately(self):
        activity = make_activity(distance_km=15.76, avg_hr=153, pace=266)
        activity.duration_seconds = 4188.457
        row = PlanRow(
            row=4,
            plan=(
                "2km einl. (u. dann direkt in den zügigen DL übergehen)\n"
                "12km Entw.-DL (Puls 155-165)\n"
                "2km ausl."
            ),
            workout_types=[WorkoutType.DEVELOPMENT_RUN, WorkoutType.EASY_RUN],
        )
        laps = [
            GarminLap(1, 1998.71, 571.223, 124, 140, 3.499, 285.796),
            GarminLap(2, 11998.62, 3093.815, 163, 174, 3.878, 257.865),
            GarminLap(3, 1766.12, 523.419, 158, 170, 3.374, 296.384),
        ]

        result = format_result(row, make_match(activity), laps=laps)

        self.assertIn("HF 153\nEntwicklungs-DL - Splits:\n", result)
        self.assertIn("1. 2,00 km · 9:31 · 4:46/km · HF 124", result)
        self.assertIn("2. 12,00 km · 51:34 · 4:18/km · HF 163", result)
        self.assertIn("3. 1,77 km · 8:43 · 4:56/km · HF 158", result)
        self.assertNotIn("3 Laps:", result)

    def test_long_run_with_multiple_pace_segments_lists_each_split(self):
        activity = make_activity(distance_km=25.01, avg_hr=146, pace=278)
        activity.duration_seconds = 6963.09
        row = PlanRow(
            row=4,
            plan=(
                "25km DL\n"
                "15km in 5:10-5:15min / 7km in 3:50-4:00min / "
                "3km 4:50-4:55min\n"
                "5x100m Steig."
            ),
            workout_types=[
                WorkoutType.LONG_RUN,
                WorkoutType.INTERVALS,
                WorkoutType.EASY_RUN,
            ],
        )
        laps = [
            GarminLap(1, 14999.07, 4462.424, 138, 154, 3.361, 297.530),
            GarminLap(2, 7003.01, 1636.939, 155, 172, 4.278, 233.754),
            GarminLap(3, 3003.92, 863.727, 154, 171, 3.478, 287.522),
        ]

        result = format_result(row, make_match(activity), laps=laps)

        self.assertIn("HF 146\nMehrteiliger DL - Splits:\n", result)
        self.assertIn("1. 15,00 km · 74:22 · 4:58/km · HF 138", result)
        self.assertIn("2. 7,00 km · 27:17 · 3:54/km · HF 155", result)
        self.assertIn("3. 3,00 km · 14:24 · 4:48/km · HF 154", result)
        self.assertNotIn("3 Laps:", result)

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
        activity = make_activity(distance_km=42.5, activity_type="cycling")
        activity.elevation_gain = 372.4
        activity.raw["averagePower"] = 187.4

        result = format_result(row, make_match(activity))

        self.assertTrue(result.startswith("Rad 42,50 km"))
        self.assertIn("372 HM", result)
        self.assertIn("Ø 187 W", result)
        self.assertIn("HF 139", result)

    def test_zwift_virtual_ride_is_formatted_as_indoor_bike(self):
        row = PlanRow(
            row=4,
            workout_types=[WorkoutType.EASY_RUN],
            plan="10km DL",
        )
        activity = make_activity(
            distance_km=31.33,
            avg_hr=132,
            pace=103,
            activity_type="virtual_ride",
        )
        activity.elevation_gain = None
        activity.name = "Zwift - London Calling in London"
        activity.duration_seconds = 3236
        activity.raw["avgPower"] = 181

        result = format_result(row, make_match(activity))

        self.assertEqual(
            result,
            "Abweichend vom Plan\nRad indoor · 53:56 · Ø 181 W · HF 132",
        )
        self.assertNotIn("31,33 km", result)
        self.assertNotIn("/km", result)

    def test_bike_result_averages_lap_power_when_summary_is_missing(self):
        row = PlanRow(row=4, workout_types=[WorkoutType.BIKE])
        activity = make_activity(distance_km=42.5, activity_type="cycling")
        laps = [
            GarminLap(1, 20000, 600, 139, 158, 4.0, 250, 100),
            GarminLap(2, 22500, 1200, 145, 165, 4.0, 250, 200),
        ]

        result = format_result(row, make_match(activity), laps=laps)

        self.assertIn("Ø 167 W", result)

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
        self.assertIn("HF 160\nNippeser Geländelauf - Splits:\n", result)
        self.assertIn("1. 1,00 km · 4:05 · 4:05/km · HF 150", result)
        self.assertIn("2. 1,00 km · 3:55 · 3:55/km · HF 162", result)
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
        self.assertIn("4x(400/500/300) - Splits:\n", result)
        self.assertIn("1. 0,40 km · 1:18 · 3:15/km · HF 140", result)
        self.assertIn("2. 0,50 km · 1:41 · 3:22/km · HF 145", result)
        self.assertIn("3. 0,30 km · 55'' · 3:05/km · HF 150", result)
        self.assertIn("AL: 1,64 km", result)

    def test_interval_session_finds_warmup_and_cooldown_inside_one_activity(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS, WorkoutType.EASY_RUN],
            plan="3km einl.\n4x400m 2min TP\nBAL 4x100m\n3km ausl.",
        )
        activity = make_activity(distance_km=8.2, avg_hr=145, pace=280)
        activity.activity_id = "combined"
        laps = [GarminLap(1, 3000, 900, 135, 145, 3.33, 300)]
        for index in range(4):
            laps.append(
                GarminLap(index * 2 + 2, 400, 90, 150 + index, 160, 4.44, 225)
            )
            if index < 3:
                laps.append(
                    GarminLap(index * 2 + 3, 200, 100, 140, 150, 2.0, 500)
                )
        for index in range(4):
            laps.append(
                GarminLap(index * 2 + 10, 100, 30, 150 + index, 160, 3.33, 300)
            )
            if index < 3:
                laps.append(
                    GarminLap(index * 2 + 11, 150, 75, 145, 155, 2.0, 500)
                )
        laps.append(GarminLap(18, 3000, 930, 155, 165, 3.23, 310))

        result = format_result(
            row,
            make_match(activity),
            laps_by_id={"combined": laps},
        )

        self.assertIn("EL: 3,00 km", result)
        self.assertIn("4x400 - Splits:\n", result)
        self.assertIn("1. 0,40 km · 1:30 · 3:45/km · HF 150", result)
        self.assertIn("4. 0,40 km · 1:30 · 3:45/km · HF 153", result)
        self.assertIn("BAL 4x100 - Splits:\n", result)
        self.assertIn("1. 0,10 km · 30'' · 5:00/km · HF 150", result)
        self.assertIn("AL: 3,00 km", result)

    def test_time_based_interval_session_uses_effort_lap_paces(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS, WorkoutType.EASY_RUN],
            plan=(
                "3km einl.\n"
                "4x80m Steig.\n"
                "Min-Läufe: 6x5min 2:30min TP (P = leicht unter DL-Tempo)\n"
                "3km ausl."
            ),
        )
        warmup = make_activity(distance_km=2.07)
        warmup.activity_id = "warmup"
        intervals = make_activity(distance_km=10.37)
        intervals.activity_id = "intervals"
        cooldown = make_activity(distance_km=0.99)
        cooldown.activity_id = "cooldown"
        laps = [
            GarminLap(1, 1300.8, 301.269, 138, 149, 4.318, 231.59),
            GarminLap(2, 445.26, 150.329, 148, 157, 2.963, 337.61),
            GarminLap(3, 1324.5, 300.1, 150, 158, 4.415, 226.55),
            GarminLap(4, 480.1, 150.6, 152, 163, 3.188, 313.68),
            GarminLap(5, 1307.0, 300.0, 155, 163, 4.357, 229.52),
            GarminLap(6, 485.2, 150.7, 160, 168, 3.218, 310.66),
            GarminLap(7, 1338.5, 300.1, 160, 169, 4.460, 224.22),
            GarminLap(8, 475.9, 150.5, 167, 174, 3.162, 316.36),
            GarminLap(9, 1343.2, 300.4, 170, 175, 4.471, 223.61),
            GarminLap(10, 478.6, 150.5, 172, 178, 3.180, 314.37),
            GarminLap(11, 1375.4, 300.7, 171, 177, 4.574, 218.63),
            GarminLap(12, 16.2, 3.5, 176, 176, 4.635, 215.84),
        ]
        match = make_match(warmup, alternatives=[intervals, cooldown])

        result = format_result(
            row,
            match,
            laps_by_id={"intervals": laps},
        )

        self.assertIn("EL: 2,07 km", result)
        self.assertIn("6x5min - Splits:\n", result)
        self.assertIn("1. 1,30 km · 5:01 · 3:52/km · HF 138", result)
        self.assertIn("2. 1,32 km · 5:00 · 3:47/km · HF 150", result)
        self.assertIn("6. 1,38 km · 5:01 · 3:39/km · HF 171", result)
        self.assertIn("AL: 0,99 km", result)
        self.assertNotIn("1x5:", result)
        self.assertNotIn("Abweichend vom Plan", result)

    def test_interval_session_parses_unparenthesized_400m_and_eil_abbreviation(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan=(
                "3km eil.\n"
                "4x80m Steig.\n"
                "4x40m flieg.\n"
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
        self.assertIn("12x400 - Splits:\n", result)
        self.assertIn("1. 0,40 km · 1:16 · 3:10/km · HF 145", result)
        self.assertIn("12. 0,40 km · 1:16 · 3:10/km · HF 145", result)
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

        self.assertIn("3x2000 + 2x1000 - Splits:\n", result)
        self.assertIn("1. 2,01 km · 7:40 · 3:50/km · HF 143", result)
        self.assertIn("4. 1,02 km · 3:33 · 3:29/km · HF 149", result)
        self.assertIn("5. 1,00 km · 3:38 · 3:38/km · HF 148", result)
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

        self.assertIn("1. 3,92 km · 15:25 · 3:56/km · HF 155", result)
        self.assertIn("2. 1,99 km · 7:34 · 3:49/km · HF 173", result)
        self.assertIn("3. 1,95 km · 7:29 · 3:50/km · HF 180", result)

    def test_nested_interval_repetitions_match_every_lap(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan="2x5x80m 2min GP / 4min SP",
        )
        activity = make_activity(distance_km=0.8)
        laps = [
            GarminLap(index + 1, 80, 12, 145, 150, 6.67, 150)
            for index in range(10)
        ]

        result = format_result(row, make_match(activity), laps=laps)

        self.assertIn("2x5x80 - Splits:\n", result)
        self.assertIn("10. 0,08 km", result)

    def test_variable_repetition_range_matches_actual_lap_count(self):
        row = PlanRow(
            row=5,
            workout_types=[WorkoutType.INTERVALS],
            plan="2x4-5x300m 1:30min TP",
        )
        activity = make_activity(distance_km=2.7)
        laps = [
            GarminLap(index + 1, 300, 70, 150, 160, 4.29, 233)
            for index in range(9)
        ]

        result = format_result(row, make_match(activity), laps=laps)

        self.assertIn("2x4-5x300 - Splits:\n", result)
        self.assertIn("9. 0,30 km", result)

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

    def test_ballanlaeufe_are_split_out_without_replacing_the_easy_run(self):
        row = PlanRow(
            row=4,
            plan=(
                "8km DL (Puls 145-155)\n"
                "BAL 8x200m (Pause = locker zurücktraben)\n"
                "Stabi\nGym."
            ),
            workout_types=[
                WorkoutType.INTERVALS,
                WorkoutType.EASY_RUN,
                WorkoutType.STRENGTH,
            ],
        )
        easy_run = make_activity(distance_km=8.09, avg_hr=126, pace=331)
        easy_run.activity_id = "easy-run"
        hill_repeats = make_activity(distance_km=2.54, avg_hr=141, pace=311)
        hill_repeats.activity_id = "hill-repeats"
        hill_laps = []
        for index in range(8):
            hill_laps.append(
                GarminLap(index * 2 + 1, 150, 35, 140, 150, 4.3, 233)
            )
            hill_laps.append(
                GarminLap(index * 2 + 2, 180, 70, 145, 155, 2.6, 389)
            )

        result = format_result(
            row,
            make_match(easy_run, alternatives=[hill_repeats]),
            laps_by_id={"hill-repeats": hill_laps},
        )

        self.assertTrue(result.startswith("8,09 km · 5:31/km · HF 126"))
        self.assertIn("BAL 8x200 - Splits:\n", result)
        self.assertIn("1. 0,15 km · 35'' · 3:53/km · HF 140", result)
        self.assertIn("8. 0,15 km · 35'' · 3:53/km · HF 140", result)
        self.assertNotIn("2,54 km · 5:11/km · HF 141", result)
        self.assertNotIn("Abweichend vom Plan", result)

    def test_easy_run_and_ballanlaeufe_split_within_one_activity(self):
        row = PlanRow(
            row=4,
            plan="8km DL (Puls 145-155)\nBAL 8x200m\n2km ausl.",
            workout_types=[
                WorkoutType.INTERVALS,
                WorkoutType.EASY_RUN,
            ],
        )
        activity = make_activity(distance_km=12.46, avg_hr=145, pace=324)
        activity.activity_id = "combined-bal"
        laps = [GarminLap(1, 8000, 2600, 140, 150, 3.08, 325)]
        for index in range(8):
            laps.append(
                GarminLap(index * 2 + 2, 150, 35, 145 + index, 155, 4.29, 233)
            )
            if index < 7:
                laps.append(
                    GarminLap(index * 2 + 3, 180, 70, 140, 150, 2.57, 389)
                )
        laps.append(GarminLap(17, 2000, 600, 145, 155, 3.33, 300))

        result = format_result(
            row,
            make_match(activity),
            laps_by_id={"combined-bal": laps},
        )

        self.assertTrue(result.startswith("8,00 km · 5:25/km · HF 140"))
        self.assertIn("BAL 8x200 - Splits:\n", result)
        self.assertIn("1. 0,15 km · 35'' · 3:53/km · HF 145", result)
        self.assertIn("8. 0,15 km · 35'' · 3:53/km · HF 152", result)
        self.assertIn("AL: 2,00 km · 5:00/km · HF 145", result)
        self.assertNotIn("12,46 km", result)

    def test_treppenlauf_splits_can_be_extracted_from_a_combined_run(self):
        row = PlanRow(
            row=4,
            plan="3km einl.\n4x100m Treppenläufe\n2km ausl.",
            workout_types=[WorkoutType.INTERVALS, WorkoutType.EASY_RUN],
        )
        activity = make_activity(distance_km=5.8, avg_hr=145, pace=300)
        activity.activity_id = "combined-stairs"
        laps = [GarminLap(1, 3000, 900, 135, 145, 3.33, 300)]
        for index in range(4):
            laps.append(
                GarminLap(index * 2 + 2, 100, 30, 150 + index, 160, 3.33, 300)
            )
            if index < 3:
                laps.append(
                    GarminLap(index * 2 + 3, 100, 90, 145, 155, 1.11, 900)
                )
        laps.append(GarminLap(9, 2000, 620, 150, 160, 3.23, 310))

        result = format_result(
            row,
            make_match(activity),
            laps_by_id={"combined-stairs": laps},
        )

        self.assertIn("EL: 3,00 km", result)
        self.assertIn("Treppenlauf 4x100 - Splits:\n", result)
        self.assertIn("1. 0,10 km · 30'' · 5:00/km · HF 150", result)
        self.assertIn("AL: 2,00 km · 5:10/km · HF 150", result)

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
