import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from garmin_ssf.garmin_client import (
    cache_path_for,
    fetch_activities,
    fetch_activity_laps,
    find_cache_file,
    has_tokens,
    format_duration,
    format_km,
    format_pace,
    laps_cache_path,
    load_cached_activities,
    load_cached_laps,
    parse_activity,
    parse_laps,
    token_file_path,
)

RAW_ACTIVITY = {
    "activityId": 123456789,
    "activityName": "12km DL",
    "activityType": {"typeKey": "running"},
    "startTimeLocal": "2026-05-19 07:30:00",
    "distance": 12090.0,
    "duration": 3510.0,
    "averageSpeed": 3.44,
    "averageHR": 139.4,
    "maxHR": 158.0,
    "elevationGain": 42.5,
}


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def get_activities_by_date(self, start, end):
        self.calls += 1
        return self.payload

    def get_activity_laps(self, activity_id):
        self.calls += 1
        return {
            "lapDTOs": [
                {
                    "lapIndex": 1,
                    "distance": 500,
                    "duration": 101,
                    "averageHR": 144,
                    "averageSpeed": 4.95,
                },
                {
                    "lapIndex": 2,
                    "distance": 500,
                    "duration": 102,
                    "averageHR": 162,
                    "averageSpeed": 4.90,
                },
            ]
        }


class GarminClientTests(unittest.TestCase):
    def test_parse_activity(self):
        activity = parse_activity(RAW_ACTIVITY)

        self.assertEqual(activity.activity_id, "123456789")
        self.assertEqual(activity.activity_type, "running")
        self.assertEqual(activity.date_local, date(2026, 5, 19))
        self.assertEqual(activity.distance_km, 12.09)
        self.assertEqual(activity.duration_seconds, 3510.0)
        self.assertEqual(activity.avg_hr, 139.4)
        self.assertAlmostEqual(activity.avg_pace_sec_per_km, 1000 / 3.44, places=2)

    def test_formatters(self):
        self.assertEqual(format_duration(3661), "1:01:01")
        self.assertEqual(format_duration(3510), "58:30")
        self.assertEqual(format_pace(299), "4:59/km")
        self.assertEqual(format_km(12.09), "12,09")

    def test_token_file_path(self):
        self.assertEqual(
            token_file_path(".garmin"), Path(".garmin") / "garmin_tokens.json"
        )
        self.assertEqual(
            token_file_path(".garmin/tokens.json"), Path(".garmin/tokens.json")
        )

    def test_has_tokens(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Path(directory) / "store"
            self.assertFalse(has_tokens(store))
            store.mkdir()
            (store / "garmin_tokens.json").write_text("{}", encoding="utf-8")
            self.assertTrue(has_tokens(store))

    def test_fetch_uses_cache_and_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient([RAW_ACTIVITY])
            start = date(2026, 5, 18)
            end = date(2026, 5, 24)

            activities, path, source = fetch_activities(
                client, start, end, cache_dir=directory
            )
            self.assertEqual(source, "garmin")
            self.assertEqual(len(activities), 1)
            self.assertEqual(client.calls, 1)
            self.assertTrue(path.exists())

            cached = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(cached[0]["activityId"], 123456789)

            fetch_activities(client, start, end, cache_dir=directory)
            self.assertEqual(client.calls, 1)

            fetch_activities(client, start, end, cache_dir=directory, refresh=True)
            self.assertEqual(client.calls, 2)

            expected = cache_path_for(start, end, directory)
            self.assertEqual(path, expected)

    def test_load_cached_activities(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient([RAW_ACTIVITY])
            start = date(2026, 5, 18)
            end = date(2026, 5, 24)
            fetch_activities(client, start, end, cache_dir=directory)

            activities, path = load_cached_activities(start, end, directory)

            self.assertEqual(path, cache_path_for(start, end, directory))
            self.assertEqual(activities[0].activity_id, "123456789")

    def test_find_cache_file_accepts_covering_range(self):
        with tempfile.TemporaryDirectory() as directory:
            broad_start = date(2026, 5, 11)
            broad_end = date(2026, 5, 24)
            broad = cache_path_for(broad_start, broad_end, directory)
            broad.parent.mkdir(parents=True, exist_ok=True)
            broad.write_text("[]", encoding="utf-8")

            self.assertEqual(
                find_cache_file(date(2026, 5, 18), date(2026, 5, 19), directory),
                broad,
            )
            self.assertIsNone(
                find_cache_file(date(2026, 5, 25), date(2026, 5, 25), directory)
            )

    def test_parse_laps(self):
        raw = {
            "lapDTOs": [
                {
                    "lapIndex": 1,
                    "distance": 500,
                    "duration": 101,
                    "averageHR": 144,
                    "averageSpeed": 4.95,
                    "averagePower": 218.5,
                }
            ]
        }

        laps = parse_laps(raw)

        self.assertEqual(len(laps), 1)
        self.assertEqual(laps[0].index, 1)
        self.assertEqual(laps[0].distance_m, 500)
        self.assertEqual(laps[0].avg_hr, 144)
        self.assertAlmostEqual(laps[0].avg_pace_sec_per_km, 1000 / 4.95, places=2)
        self.assertEqual(laps[0].avg_power_w, 218.5)

    def test_fetch_activity_laps_uses_cache_and_refresh(self):
        with tempfile.TemporaryDirectory() as directory:
            client = FakeClient([])

            laps, path, source = fetch_activity_laps(client, 123, cache_dir=directory)

            self.assertEqual(source, "garmin")
            self.assertEqual(len(laps), 2)
            self.assertEqual(path, laps_cache_path(123, directory))
            self.assertEqual(client.calls, 1)

            fetch_activity_laps(client, 123, cache_dir=directory)
            self.assertEqual(client.calls, 1)

            fetch_activity_laps(client, 123, cache_dir=directory, refresh=True)
            self.assertEqual(client.calls, 2)

            cached = load_cached_laps(123, directory)
            self.assertEqual(len(cached), 2)


if __name__ == "__main__":
    unittest.main()
