import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from garmin_ssf import cli
from garmin_ssf.models import (
    ContentKind,
    PlanRow,
    RowKind,
    TrainingPlan,
    WeekBlock,
    WorkoutType,
)


class FillDataTests(unittest.TestCase):
    def test_load_quote_picks_from_user_provided_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quotes.json"
            path.write_text(
                json.dumps(
                    {
                        "quotes": [
                            {"text": "First quote", "author": "First author"},
                            {"text": "Second quote", "author": "Second author"},
                        ]
                    }
                ),
                encoding="utf-8",
            )
            with patch.object(
                cli.random, "choice", return_value=("Second quote", "Second author")
            ) as choose:
                quote = cli._load_quote(path)

        self.assertEqual(quote, ("Second quote", "Second author"))
        choose.assert_called_once_with(
            [
                ("First quote", "First author"),
                ("Second quote", "Second author"),
            ]
        )

    def test_empty_quotes_file_returns_no_quote(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quotes.json"
            path.write_text('{"quotes": []}', encoding="utf-8")

            self.assertIsNone(cli._load_quote(path))

    def test_quote_author_is_optional(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "quotes.json"
            path.write_text(
                json.dumps({"quotes": [{"text": "No author included"}]}),
                encoding="utf-8",
            )

            self.assertEqual(cli._load_quote(path), ("No author included", None))

    def test_quote_without_author_only_prints_the_text(self):
        output = io.StringIO()
        with redirect_stdout(output):
            cli._print_quote(("No author included", None))

        self.assertIn('"No author included"', output.getvalue())
        self.assertNotIn("Quote to finish", output.getvalue())
        self.assertNotIn("- ", output.getvalue())

    def test_quote_text_is_colored_in_interactive_terminal(self):
        class TerminalBuffer(io.StringIO):
            def isatty(self):
                return True

        output = TerminalBuffer()
        with (
            patch.object(cli.sys, "stdout", output),
            patch.dict(os.environ, {"TERM": "xterm"}, clear=True),
        ):
            cli._print_quote(("Colorful quote", "Author"))

        self.assertIn("\033[1m\033[36m\"Colorful quote\"", output.getvalue())

    def test_fill_prints_selected_quote_after_successful_write(self):
        today = date.today()
        row = PlanRow(
            row=5,
            date=datetime.combine(today, datetime.min.time()),
            week_number=today.isocalendar().week,
            kind=RowKind.DAY,
            plan="5km DL",
            content_kind=ContentKind.EMPTY,
            workout_types=[WorkoutType.EASY_RUN],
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
        )
        fill_result = SimpleNamespace(
            changes=[
                SimpleNamespace(
                    row=row.row,
                    column="D",
                    old=None,
                    new="5,00 km",
                    reason="empty",
                )
            ],
            decisions=[],
            matches={},
            activity_count=1,
        )
        args = SimpleNamespace(
            file="plan.xlsx",
            output=None,
            dry_run=False,
            no_backup=False,
            no_note_prompt=True,
            notes=None,
            race=False,
            no_race=False,
            cache_dir="cache",
        )
        output = io.StringIO()

        with (
            patch.object(cli, "_filtered", return_value=plan),
            patch.object(
                cli, "_load_quote", return_value=("Keep going.", "A. Runner")
            ),
            patch.object(
                cli, "_ensure_fill_data", return_value=("cache", "activities.json", 0, 0)
            ),
            patch.object(cli, "build_fill_plan", return_value=fill_result),
            patch.object(cli, "_collect_activity_notes", return_value={}),
            patch.object(cli, "count_placeholder_fonts", return_value=0),
            patch.object(cli, "count_note_font_fixes", return_value=0),
            patch.object(cli, "count_result_rows_needing_fit", return_value=0),
            patch.object(
                cli,
                "_prepare_output_target",
                return_value=(Path("plan.xlsx"), None, False),
            ),
            patch.object(cli, "write_changes", return_value=0),
            redirect_stdout(output),
        ):
            result = cli.cmd_fill(args)

        self.assertEqual(result, 0)
        rendered = output.getvalue()
        self.assertIn('"Keep going."\n- A. Runner', rendered)
        self.assertLess(rendered.index("Wrote 1 cell(s)"), rendered.index("Keep going."))

    def test_terminal_colors_are_enabled_only_for_supported_terminals(self):
        terminal = SimpleNamespace(isatty=lambda: True)
        with (
            patch.object(cli.sys, "stdout", terminal),
            patch.dict(os.environ, {"TERM": "xterm"}, clear=True),
        ):
            self.assertIn("\033[", cli._style("heading", "bold"))

        with (
            patch.object(cli.sys, "stdout", terminal),
            patch.dict(os.environ, {"TERM": "xterm", "NO_COLOR": ""}, clear=True),
        ):
            self.assertEqual(cli._style("heading", "bold"), "heading")

    def test_terminal_colors_are_disabled_when_output_is_redirected(self):
        redirected = SimpleNamespace(isatty=lambda: False)
        with patch.object(cli.sys, "stdout", redirected):
            self.assertEqual(cli._style("heading", "bold"), "heading")

    def test_fill_excludes_future_rows_from_results_and_formatting(self):
        today = date.today()
        past = PlanRow(
            row=5,
            date=datetime.combine(today - timedelta(days=1), datetime.min.time()),
            week_number=(today - timedelta(days=1)).isocalendar().week,
            kind=RowKind.DAY,
            plan="5km DL",
            content_kind=ContentKind.EMPTY,
            workout_types=[WorkoutType.EASY_RUN],
        )
        future = PlanRow(
            row=6,
            date=datetime.combine(today + timedelta(days=1), datetime.min.time()),
            week_number=(today + timedelta(days=1)).isocalendar().week,
            kind=RowKind.DAY,
            plan="8km DL",
            result="Notiz für die Zukunft",
            content_kind=ContentKind.NOTE,
            workout_types=[WorkoutType.EASY_RUN],
        )
        plan = TrainingPlan(
            path=Path("plan.xlsx"),
            sheet_name="Tabelle1",
            rows=[past, future],
            weeks=[
                WeekBlock(
                    f"{past.week_number}. KW.",
                    past.week_number,
                    past.row,
                    past.row,
                    day_rows=[past.row],
                ),
                WeekBlock(
                    f"{future.week_number}. KW.",
                    future.week_number,
                    future.row,
                    future.row,
                    day_rows=[future.row],
                ),
            ],
        )
        args = SimpleNamespace(
            file="plan.xlsx",
            output=None,
            dry_run=True,
            no_backup=False,
            no_note_prompt=True,
            notes=None,
            race=False,
            no_race=False,
            cache_dir="cache",
        )
        fill_result = SimpleNamespace(
            changes=[],
            decisions=[],
            matches={},
            activity_count=0,
        )

        with (
            patch.object(cli, "_filtered", return_value=plan),
            patch.object(
                cli,
                "_ensure_fill_data",
                return_value=("cache", "activities.json", 0, 0),
            ) as ensure_data,
            patch.object(cli, "build_fill_plan", return_value=fill_result) as build,
            patch.object(cli, "count_placeholder_fonts", return_value=0) as placeholders,
            patch.object(cli, "count_note_font_fixes", return_value=0) as note_fonts,
            patch.object(
                cli, "count_result_rows_needing_fit", return_value=0
            ) as row_fit,
        ):
            self.assertEqual(cli.cmd_fill(args), 0)

        filtered_plan = ensure_data.call_args.args[0]
        self.assertEqual([row.row for row in filtered_plan.rows], [past.row])
        self.assertEqual(
            [row.row for row in build.call_args.args[0].rows], [past.row]
        )
        placeholders.assert_called_once_with("plan.xlsx", "Tabelle1", [past.row])
        note_fonts.assert_called_once_with("plan.xlsx", "Tabelle1", [past.row])
        row_fit.assert_called_once_with("plan.xlsx", "Tabelle1", [past.row])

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
