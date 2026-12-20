import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from garmin_ssf import cli
from garmin_ssf.models import WorkoutType


class FillDataTests(unittest.TestCase):
    def test_output_target_copies_source_and_backs_up_existing_target(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.xlsx"
            output = Path(directory) / "filled.xlsx"
            source.write_bytes(b"source workbook")
            output.write_bytes(b"previous output")

            target, backup, copied = cli._prepare_output_target(
                source, output, no_backup=False
            )

            self.assertEqual(target, output)
            self.assertTrue(copied)
            self.assertEqual(source.read_bytes(), b"source workbook")
            self.assertEqual(output.read_bytes(), b"source workbook")
            self.assertIsNotNone(backup)
            self.assertEqual(backup.read_bytes(), b"previous output")

    def test_fill_parser_accepts_output_path(self):
        args = cli.build_parser().parse_args(
            ["fill", "source.xlsx", "--output", "filled.xlsx"]
        )

        self.assertEqual(args.output, "filled.xlsx")

    def test_fill_prompts_for_note_when_planned_workout_has_no_activity(self):
        row = SimpleNamespace(
            row=8,
            date=datetime(2026, 5, 18),
            plan="10km DL",
            workout_types=[WorkoutType.EASY_RUN],
            manual_note=None,
            result=None,
        )
        fill_plan = SimpleNamespace(
            matches={8: SimpleNamespace(activity=None)}
        )
        args = SimpleNamespace(no_note_prompt=False, notes=None)

        with patch("builtins.input", return_value="krank") as prompt:
            notes = cli._collect_activity_notes([row], fill_plan, args)

        self.assertEqual(notes, {8: "krank"})
        prompt.assert_called_once()

    def test_missing_activity_cache_is_fetched_automatically(self):
        plan = SimpleNamespace(rows=[])
        args = SimpleNamespace(
            refresh=False,
            cache_dir="cache",
            tokenstore=None,
            email=None,
        )
        session = SimpleNamespace(client=object())
        cache_path = Path("cache/activities_2026-05-18_2026-05-24.json")

        with (
            patch.object(
                cli, "plan_date_range", return_value=(date(2026, 5, 18), date(2026, 5, 24))
            ),
            patch.object(cli, "find_cache_file", return_value=None),
            patch.object(cli, "_fill_session", return_value=session) as get_session,
            patch.object(
                cli,
                "fetch_activities",
                return_value=([], cache_path, "garmin"),
            ) as fetch,
            patch.object(cli, "match_plan_rows", return_value={}),
        ):
            result = cli._ensure_fill_data(plan, args)

        get_session.assert_called_once_with(args)
        fetch.assert_called_once_with(
            session.client,
            date(2026, 5, 18),
            date(2026, 5, 24),
            cache_dir="cache",
            refresh=False,
        )
        self.assertEqual(result, ("garmin", str(cache_path), 0, 0))

    def test_existing_activity_cache_does_not_require_login(self):
        plan = SimpleNamespace(rows=[])
        args = SimpleNamespace(refresh=False, cache_dir="cache")
        cache_path = Path("cache/activities_2026-05-18_2026-05-24.json")

        with (
            patch.object(
                cli, "plan_date_range", return_value=(date(2026, 5, 18), date(2026, 5, 24))
            ),
            patch.object(cli, "find_cache_file", return_value=cache_path),
            patch.object(cli, "load_cached_activities", return_value=([], cache_path)),
            patch.object(cli, "_fill_session") as get_session,
            patch.object(cli, "match_plan_rows", return_value={}),
        ):
            result = cli._ensure_fill_data(plan, args)

        get_session.assert_not_called()
        self.assertEqual(result, ("cache", str(cache_path), 0, 0))


if __name__ == "__main__":
    unittest.main()
