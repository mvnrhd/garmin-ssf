from __future__ import annotations

import math
import shutil
from copy import copy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.cell.rich_text import CellRichText, InlineFont, TextBlock
from openpyxl.styles.colors import Color

from .models import ContentKind

REASON_BY_CONTENT = {
    ContentKind.EMPTY: "empty",
    ContentKind.NOTE: "note",
    ContentKind.ALTERNATIVE: "alternative",
    ContentKind.RESULT: "refresh",
    ContentKind.UNKNOWN: "refresh",
}


@dataclass
class CellChange:
    row: int
    column: str
    old: str | None
    new: str | None
    reason: str
    italic_note: str | None = None
    bold_ranges: tuple[tuple[int, int], ...] = ()
    italic_ranges: tuple[tuple[int, int], ...] = ()


@dataclass
class FillResult:
    changes: list[CellChange]
    backup_path: Path | None
    written: bool


def result_change(
    row_number: int,
    current: str | None,
    content_kind: ContentKind,
    proposed: str | None,
    *,
    force: bool = False,
    is_branch: bool = False,
    italic_note: str | None = None,
    bold_ranges: tuple[tuple[int, int], ...] = (),
    italic_ranges: tuple[tuple[int, int], ...] = (),
    format_only: bool = False,
) -> CellChange | None:
    if not proposed:
        return None
    if proposed == current:
        if not format_only:
            return None
        return CellChange(
            row_number,
            "D",
            current,
            proposed,
            "format",
            italic_note=italic_note,
            bold_ranges=bold_ranges,
            italic_ranges=italic_ranges,
        )
    if content_kind in {ContentKind.RESULT, ContentKind.UNKNOWN} and not force:
        return None
    if content_kind == ContentKind.ALTERNATIVE and not (force or is_branch):
        return None
    reason = REASON_BY_CONTENT[content_kind]
    return CellChange(
        row_number,
        "D",
        current,
        proposed,
        reason,
        italic_note=italic_note,
        bold_ranges=bold_ranges,
        italic_ranges=italic_ranges,
    )


def plan_change(
    row_number: int,
    current: str | None,
    proposed: str | None,
) -> CellChange | None:
    if not proposed or proposed == current:
        return None
    return CellChange(row_number, "C", current, proposed, "branch-plan")


def backup_path_for(path: str | Path) -> Path:
    source = Path(path)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    candidate = source.with_name(f"{source.stem}_backup_{timestamp}{source.suffix}")
    counter = 1
    while candidate.exists():
        candidate = source.with_name(
            f"{source.stem}_backup_{timestamp}_{counter}{source.suffix}"
        )
        counter += 1
    return candidate


def create_backup(path: str | Path) -> Path:
    destination = backup_path_for(path)
    shutil.copy2(path, destination)
    return destination


PLACEHOLDER_COLORS = {"FF860D", "FFFF860D"}


def _font_rgb(font) -> str:
    color = font.color
    if color is None or color.type != "rgb" or not isinstance(color.rgb, str):
        return ""
    return color.rgb.upper()[-6:]


def _normalize_font(cell) -> bool:
    font = copy(cell.font)
    rgb = _font_rgb(font)
    if rgb in PLACEHOLDER_COLORS:
        font.color = Color(rgb="FF000000")
        font.bold = False
        cell.font = font
        return True
    return False


def _inline_font(base_font, *, bold: bool, italic: bool) -> InlineFont:
    return InlineFont(
        rFont=base_font.name or "Arial",
        charset=base_font.charset,
        family=base_font.family,
        b=bold,
        i=italic,
        color=base_font.color,
        sz=base_font.sz,
        u=base_font.underline,
        strike=base_font.strike,
        vertAlign=base_font.vertAlign,
    )


def _rich_text_with_styles(
    value: str,
    base_font,
    *,
    note: str | None,
    bold_ranges: tuple[tuple[int, int], ...],
    italic_ranges: tuple[tuple[int, int], ...] = (),
) -> CellRichText:
    boundaries = {0, len(value)}
    for start, end in (*bold_ranges, *italic_ranges):
        if 0 <= start < end <= len(value):
            boundaries.update((start, end))

    note_range = None
    if note and note.strip():
        note_text = note.strip()
        suffix = f"\n{note_text}"
        if value.endswith(suffix):
            note_range = (len(value) - len(note_text), len(value))
        elif value == note_text:
            note_range = (0, len(value))
        if note_range:
            boundaries.update(note_range)

    ordered = sorted(boundaries)
    parts = []
    for start, end in zip(ordered, ordered[1:]):
        text = value[start:end]
        if text in {"\n", "\r", "\r\n"}:
            # Excel may drop line breaks serialized as standalone rich-text runs.
            if parts and isinstance(parts[-1], TextBlock):
                previous = parts[-1]
                parts[-1] = TextBlock(previous.font, f"{previous.text}{text}")
            elif parts:
                parts[-1] += text
            else:
                parts.append(text)
            continue
        in_note = bool(
            note_range and note_range[0] <= start and end <= note_range[1]
        )
        in_bold = any(
            bold_start <= start and end <= bold_end
            for bold_start, bold_end in bold_ranges
        )
        in_italic = any(
            italic_start <= start and end <= italic_end
            for italic_start, italic_end in italic_ranges
        )
        if in_note or in_bold or in_italic:
            parts.append(
                TextBlock(
                    _inline_font(
                        base_font,
                        bold=in_bold and not in_note,
                        italic=in_note or in_italic,
                    ),
                    text,
                )
            )
        else:
            parts.append(text)
    return CellRichText(*parts)


def count_note_font_fixes(
    path: str | Path, sheet_name: str, rows: list[int]
) -> int:
    workbook = load_workbook(path, rich_text=True)
    sheet = (
        workbook[sheet_name]
        if sheet_name in workbook.sheetnames
        else workbook.worksheets[0]
    )
    count = 0
    for row in rows:
        cell = sheet[f"D{row}"]
        if not isinstance(cell.value, CellRichText):
            continue
        font_name = cell.font.name or "Arial"
        if any(
            isinstance(part, TextBlock)
            and part.font.i
            and (
                part.font.rFont != font_name
                or part.font.sz != cell.font.sz
                or part.font.b is not False
            )
            for part in cell.value
        ):
            count += 1
    return count


def _normalize_note_runs(cell) -> bool:
    if not isinstance(cell.value, CellRichText):
        return False
    font_name = cell.font.name or "Arial"
    parts = []
    changed = False
    for part in cell.value:
        if (
            isinstance(part, TextBlock)
            and part.font.i
            and (
                part.font.rFont != font_name
                or part.font.sz != cell.font.sz
                or part.font.b is not False
            )
        ):
            parts.append(
                TextBlock(
                    _inline_font(
                        cell.font,
                        bold=False,
                        italic=True,
                    ),
                    part.text,
                )
            )
            changed = True
        else:
            parts.append(part)
    if changed:
        cell.value = CellRichText(*parts)
    return changed


def _result_row_layout(sheet, row: int) -> tuple[bool, float | None]:
    cell = sheet[f"D{row}"]
    if cell.value is None or not str(cell.value):
        return False, None
    text = str(cell.value)
    width = sheet.column_dimensions["D"].width or 8.43
    capacity = max(1, int(width * 0.95))
    visual_lines = sum(
        max(1, math.ceil(len(line) / capacity))
        for line in text.split("\n")
    )
    if visual_lines <= 1:
        return True, None

    default_height = sheet.sheet_format.defaultRowHeight or 15
    font_size = cell.font.sz or 10
    line_height = max(default_height, font_size * 1.2)
    required_height = visual_lines * line_height
    return True, required_height


def _fit_result_row(sheet, row: int) -> bool:
    cell = sheet[f"D{row}"]
    has_value, required_height = _result_row_layout(sheet, row)
    if not has_value:
        return False

    changed = False
    if not cell.alignment.wrap_text:
        alignment = copy(cell.alignment)
        alignment.wrap_text = True
        cell.alignment = alignment
        changed = True

    if required_height is None:
        return changed
    dimension = sheet.row_dimensions[row]
    current_height = (
        dimension.height or sheet.sheet_format.defaultRowHeight or 15
    )
    if required_height <= current_height:
        return changed
    dimension.height = required_height
    return True


def count_result_rows_needing_fit(
    path: str | Path, sheet_name: str, rows: list[int]
) -> int:
    workbook = load_workbook(path, rich_text=True)
    sheet = (
        workbook[sheet_name]
        if sheet_name in workbook.sheetnames
        else workbook.worksheets[0]
    )
    count = 0
    for row in rows:
        cell = sheet[f"D{row}"]
        has_value, required_height = _result_row_layout(sheet, row)
        if not has_value:
            continue
        current_height = (
            sheet.row_dimensions[row].height
            or sheet.sheet_format.defaultRowHeight
            or 15
        )
        if not cell.alignment.wrap_text or (
            required_height is not None and required_height > current_height
        ):
            count += 1
    return count


def count_placeholder_fonts(
    path: str | Path, sheet_name: str, rows: list[int]
) -> int:
    workbook = load_workbook(path, rich_text=True)
    sheet = (
        workbook[sheet_name]
        if sheet_name in workbook.sheetnames
        else workbook.worksheets[0]
    )
    return sum(
        1
        for row in rows
        if _font_rgb(sheet[f"D{row}"].font) in PLACEHOLDER_COLORS
    )


def write_changes(
    path: str | Path,
    sheet_name: str,
    changes: list[CellChange],
    *,
    normalize_rows: list[int] | None = None,
) -> int:
    workbook = load_workbook(path, rich_text=True)
    sheet = (
        workbook[sheet_name]
        if sheet_name in workbook.sheetnames
        else workbook.worksheets[0]
    )
    rows_to_normalize = set(normalize_rows or [])
    rows_to_normalize.update(
        change.row for change in changes if change.column == "D"
    )
    normalized = sum(
        1 for row in rows_to_normalize if _normalize_font(sheet[f"D{row}"])
    )
    normalized += sum(
        1 for row in rows_to_normalize if _normalize_note_runs(sheet[f"D{row}"])
    )
    for change in changes:
        cell = sheet[f"{change.column}{change.row}"]
        if change.column == "D":
            font = copy(cell.font)
            font.bold = False
            cell.font = font
        if change.new is not None and (
            change.italic_note or change.bold_ranges or change.italic_ranges
        ):
            cell.value = _rich_text_with_styles(
                change.new,
                cell.font,
                note=change.italic_note,
                bold_ranges=change.bold_ranges,
                italic_ranges=change.italic_ranges,
            )
        else:
            cell.value = change.new
    rows_to_fit = set(rows_to_normalize)
    rows_to_fit.update(change.row for change in changes if change.column == "D")
    for row in rows_to_fit:
        _fit_result_row(sheet, row)
    workbook.save(path)
    return normalized
