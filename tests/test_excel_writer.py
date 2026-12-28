import tempfile
import unittest
from copy import copy
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.cell.rich_text import CellRichText, InlineFont, TextBlock

from garmin_ssf.excel_writer import (
    CellChange,
    count_note_font_fixes,
    count_placeholder_fonts,
    count_result_rows_needing_fit,
    create_backup,
    plan_change,
    result_change,
    write_changes,
)
from garmin_ssf.models import ContentKind


class ExcelWriterTests(unittest.TestCase):
    def test_result_change_policy(self):
        self.assertEqual(
            result_change(5, None, ContentKind.EMPTY, "12 km").reason, "empty"
        )
        self.assertEqual(
            result_change(5, "Gym.", ContentKind.NOTE, "12 km").reason, "note"
        )
        self.assertIsNone(
            result_change(5, "12km HF 130", ContentKind.RESULT, "13 km")
        )
        self.assertEqual(
            result_change(
                5, "12km HF 130", ContentKind.RESULT, "13 km", force=True
            ).reason,
            "refresh",
        )
        self.assertIsNone(
            result_change(5, "Wenn Wettkampf: ...", ContentKind.ALTERNATIVE, "13 km")
        )
        self.assertEqual(
            result_change(
                5, "Wenn Wettkampf: ...", ContentKind.ALTERNATIVE, "13 km", is_branch=True
            ).reason,
            "alternative",
        )
        self.assertIsNone(result_change(5, "12 km", ContentKind.RESULT, "12 km"))

    def test_plan_change(self):
        self.assertEqual(
            plan_change(5, "old plan", "new plan").reason, "branch-plan"
        )
        self.assertIsNone(plan_change(5, "same", "same"))

    def test_write_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet["C5"] = "old plan"
            sheet["D5"] = None
            workbook.save(path)

            write_changes(
                path,
                "Tabelle1",
                [
                    CellChange(5, "C", "old plan", "new plan", "branch-plan"),
                    CellChange(5, "D", None, "12 km", "empty"),
                ],
            )

            saved = load_workbook(path)["Tabelle1"]
            self.assertEqual(saved["C5"].value, "new plan")
            self.assertEqual(saved["D5"].value, "12 km")

    def test_note_is_saved_italic_without_prefix(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            workbook.active.title = "Tabelle1"
            workbook.active["D5"].font = Font(name="Arial", size=10)
            workbook.active.row_dimensions[5].height = 14.25
            workbook.save(path)

            write_changes(
                path,
                "Tabelle1",
                [
                    CellChange(
                        5,
                        "D",
                        None,
                        "Wettkampf · 5,13 km\nlief richtig gut",
                        "race",
                        italic_note="lief richtig gut",
                    )
                ],
            )

            cell = load_workbook(path, rich_text=True)["Tabelle1"]["D5"]
            self.assertIsInstance(cell.value, CellRichText)
            self.assertEqual(str(cell.value), "Wettkampf · 5,13 km\nlief richtig gut")
            self.assertNotIn("Notiz:", str(cell.value))
            self.assertTrue(cell.alignment.wrap_text)
            self.assertGreater(
                cell.parent.row_dimensions[5].height,
                14.25,
            )
            italic_runs = [
                part
                for part in cell.value
                if isinstance(part, TextBlock) and part.font.i
            ]
            self.assertEqual(len(italic_runs), 1)
            self.assertEqual(italic_runs[0].text, "lief richtig gut")
            self.assertEqual(italic_runs[0].font.rFont, "Arial")

    def test_deviation_marker_and_manual_note_are_italic_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            workbook.active.title = "Tabelle1"
            workbook.save(path)

            marker = "Abweichend vom Plan"
            text = f"{marker}\nRad 54,63 km · 1:46:34\nlief gut"
            write_changes(
                path,
                "Tabelle1",
                [
                    CellChange(
                        5,
                        "D",
                        None,
                        text,
                        "empty",
                        italic_note="lief gut",
                        italic_ranges=((0, len(marker)),),
                    )
                ],
            )

            cell = load_workbook(path, rich_text=True)["Tabelle1"]["D5"]
            italic_text = "".join(
                part.text
                for part in cell.value
                if isinstance(part, TextBlock) and part.font.i
            )
            self.assertEqual(italic_text, f"{marker}lief gut")
            self.assertIn("Rad 54,63 km", str(cell.value))

    def test_existing_multiline_result_row_is_resized_without_cell_change(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet.column_dimensions["D"].width = 55
            sheet["D5"] = "Wettkampf · 5,13 km · 17:44\nEine Notiz, die sichtbar sein soll"
            alignment = copy(sheet["D5"].alignment)
            alignment.wrap_text = True
            sheet["D5"].alignment = alignment
            sheet.row_dimensions[5].height = 14.25
            workbook.save(path)

            self.assertEqual(
                count_result_rows_needing_fit(path, "Tabelle1", [5]), 1
            )
            write_changes(path, "Tabelle1", [], normalize_rows=[5])

            saved = load_workbook(path)["Tabelle1"]
            self.assertGreater(saved.row_dimensions[5].height, 14.25)

    def test_only_selected_result_ranges_are_bold(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet["D5"] = None
            sheet["D5"].font = Font(name="Arial", bold=True)
            workbook.save(path)

            text = "Lauf · 5,13 km · 17:44\nwar gut"
            bold_start = len("Lauf · ")
            bold_end = text.index("\n")
            write_changes(
                path,
                "Tabelle1",
                [
                    CellChange(
                        5,
                        "D",
                        None,
                        text,
                        "race",
                        italic_note="war gut",
                        bold_ranges=((bold_start, bold_end),),
                    )
                ],
            )

            cell = load_workbook(path, rich_text=True)["Tabelle1"]["D5"]
            self.assertFalse(cell.font.bold)
            bold_text = "".join(
                part.text
                for part in cell.value
                if isinstance(part, TextBlock) and part.font.b
            )
            italic_text = "".join(
                part.text
                for part in cell.value
                if isinstance(part, TextBlock) and part.font.i
            )
            self.assertEqual(bold_text.rstrip("\r\n"), "5,13 km · 17:44")
            self.assertEqual(italic_text, "war gut")
            self.assertTrue(all(part.font.rFont == "Arial" for part in cell.value if isinstance(part, TextBlock)))

    def test_line_breaks_are_attached_to_rich_text_runs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            workbook.active.title = "Tabelle1"
            workbook.save(path)

            first = "1. 0,16 km · 30'' · 3:12/km · HF 97"
            second = "2. 0,16 km · 33'' · 3:33/km · HF 120"
            text = f"BAL 10x200 - Splits:\n{first}\n{second}"
            first_start = text.index(first)
            second_start = text.index(second)
            write_changes(
                path,
                "Tabelle1",
                [
                    CellChange(
                        5,
                        "D",
                        None,
                        text,
                        "empty",
                        bold_ranges=(
                            (first_start, first_start + len(first)),
                            (second_start, second_start + len(second)),
                        ),
                    )
                ],
            )

            cell = load_workbook(path, rich_text=True)["Tabelle1"]["D5"]
            self.assertEqual(str(cell.value), text)
            self.assertFalse(
                any(isinstance(part, str) and part == "\n" for part in cell.value)
            )
            self.assertIn(
                f"{first}\n",
                [part.text for part in cell.value if isinstance(part, TextBlock)],
            )
            self.assertIn(
                second,
                [part.text for part in cell.value if isinstance(part, TextBlock)],
            )

    def test_existing_italic_note_font_is_normalized_to_cell_font(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet["D5"] = CellRichText(
                "Wettkampf", TextBlock(InlineFont(i=True), "\nNotiz")
            )
            sheet["D5"].font = Font(name="Arial", size=10)
            workbook.save(path)

            self.assertEqual(count_note_font_fixes(path, "Tabelle1", [5]), 1)
            write_changes(path, "Tabelle1", [], normalize_rows=[5])

            cell = load_workbook(path, rich_text=True)["Tabelle1"]["D5"]
            italic_run = next(
                part for part in cell.value if isinstance(part, TextBlock)
            )
            self.assertEqual(italic_run.font.rFont, "Arial")
            self.assertTrue(italic_run.font.i)
            self.assertFalse(italic_run.font.b)

    def test_orange_placeholder_font_is_normalized(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "Tabelle1"
            sheet["D5"] = None
            sheet["D5"].font = Font(color="FFFF860D", bold=True)
            sheet["D6"] = None
            sheet["D6"].font = Font(color="FFFF860D", bold=True)
            workbook.save(path)

            self.assertEqual(count_placeholder_fonts(path, "Tabelle1", [5, 6]), 2)
            normalized = write_changes(
                path,
                "Tabelle1",
                [CellChange(5, "D", None, "12 km", "empty")],
                normalize_rows=[5],
            )

            cell = load_workbook(path)["Tabelle1"]["D5"]
            untouched = load_workbook(path)["Tabelle1"]["D6"]
            self.assertEqual(normalized, 1)
            self.assertEqual(cell.font.color.rgb, "FF000000")
            self.assertFalse(cell.font.bold)
            self.assertEqual(untouched.font.color.rgb, "FFFF860D")

    def test_create_backup(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.xlsx"
            path.write_text("content", encoding="utf-8")

            backup = create_backup(path)

            self.assertTrue(backup.exists())
            self.assertNotEqual(backup, path)
            self.assertEqual(backup.read_text(encoding="utf-8"), "content")
            self.assertEqual(path.read_text(encoding="utf-8"), "content")


if __name__ == "__main__":
    unittest.main()
