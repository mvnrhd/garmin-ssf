import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell.rich_text import CellRichText, InlineFont, TextBlock

from garmin_ssf.models import ContentKind, RowKind, WorkoutType
from garmin_ssf.plan_parser import enrich_plan
from garmin_ssf.workbook import filter_plan, load_plan, plan_date_range


class WorkbookParserTests(unittest.TestCase):
    def test_parses_weeks_days_and_filters(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet.append(["Marvin", "GA1DL", "4:55-5:05min", None])
            sheet.append(["21. KW.", None, None, None])
            sheet.append(
                [datetime(2026, 5, 18), "Montag", "8km DL", "kein Training"]
            )
            sheet.append(
                [datetime(2026, 5, 19), "Dienstag", "12km DL", "12km – HF 137"]
            )
            sheet.append([None, None, None, None])
            sheet.append(["22. KW.", None, None, None])
            sheet.append([datetime(2026, 5, 25), "Montag", "Rad 60min", "Rad 60km"])
            workbook.save(path)

            plan = enrich_plan(load_plan(path))
            days = [row for row in plan.rows if row.kind == RowKind.DAY]

            self.assertEqual(plan.sheet_name, "Tabelle1")
            self.assertEqual([week.week_number for week in plan.weeks], [21, 22])
            self.assertEqual(len(days), 3)
            self.assertEqual(days[0].week_number, 21)
            self.assertEqual(days[0].content_kind, ContentKind.RESULT)
            self.assertEqual(days[0].primary_workout, WorkoutType.EASY_RUN)
            self.assertEqual(plan.rows[1].kind, RowKind.WEEK)

            only_week_22 = filter_plan(plan, week=22)
            self.assertEqual(len(only_week_22.rows), 1)
            self.assertEqual(only_week_22.rows[0].row, 7)

            one_day = filter_plan(
                plan, date_from=date(2026, 5, 19), date_to=date(2026, 5, 19)
            )
            self.assertEqual(len(one_day.rows), 1)
            self.assertEqual(one_day.rows[0].row, 4)

            plan_start, plan_end = plan_date_range(plan)
            self.assertEqual(plan_start, date(2026, 5, 18))
            self.assertEqual(plan_end, date(2026, 5, 25))

    def test_reads_italic_note_from_rich_text(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet.append(["Name", None, None, None])
            sheet.append(["21. KW.", None, None, None])
            sheet.append(
                [
                    datetime(2026, 5, 18),
                    "Montag",
                    "Brühler Stadtlauf 5km",
                    CellRichText(
                        "Brühler Stadtlauf 5km · 5,13 km",
                        TextBlock(InlineFont(i=True), "\nwar richtig gut"),
                    ),
                ]
            )
            workbook.save(path)

            plan = load_plan(path)
            day = next(row for row in plan.rows if row.kind == RowKind.DAY)

            self.assertEqual(day.result, "Brühler Stadtlauf 5km · 5,13 km\nwar richtig gut")
            self.assertEqual(day.manual_note, "war richtig gut")

    def test_deviation_marker_is_not_read_as_manual_note(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            marker = "Abweichend vom Plan"
            sheet.append(["Name", None, None, None])
            sheet.append(["21. KW.", None, None, None])
            sheet.append(
                [
                    datetime(2026, 5, 18),
                    "Montag",
                    "12km DL",
                    CellRichText(
                        TextBlock(InlineFont(i=True), marker),
                        "\n12,02 km · 4:52/km",
                        TextBlock(InlineFont(i=True), "\nlief gut"),
                    ),
                ]
            )
            workbook.save(path)

            day = next(
                row
                for row in load_plan(path).rows
                if row.kind == RowKind.DAY
            )

            self.assertEqual(day.manual_note, "lief gut")
            self.assertIn((0, len(marker)), day.result_italic_ranges)


if __name__ == "__main__":
    unittest.main()
