from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from getpass import getpass
from pathlib import Path

from .activity_mapper import match_plan_rows
from .branch_resolution import NO_RACE_SCENARIO, RACE_SCENARIO
from .config import DEFAULT_SHEET
from .excel_writer import (
    count_note_font_fixes,
    count_placeholder_fonts,
    count_result_rows_needing_fit,
    create_backup,
    write_changes,
)
from .filler import build_fill_plan, is_race_label_only
from .garmin_client import (
    DEFAULT_CACHE_DIR,
    GarminToolError,
    fetch_activities,
    fetch_activity_laps,
    format_duration,
    format_km,
    format_pace,
    has_tokens,
    find_cache_file,
    laps_cache_path,
    load_cached_activities,
    load_cached_laps,
    login_session,
    logout_tokenstore,
    open_cached_session,
    resolve_tokenstore,
    token_file_path,
)
from .result_formatter import format_result
from .models import ContentKind, RowKind, WorkoutType
from .plan_parser import enrich_plan
from .workbook import content_counts, filter_plan, load_plan, plan_date_range

ACTION_BY_CONTENT = {
    ContentKind.EMPTY: "CANDIDATE",
    ContentKind.NOTE: "CANDIDATE",
    ContentKind.UNKNOWN: "REVIEW",
    ContentKind.ALTERNATIVE: "RESOLVE",
    ContentKind.RESULT: "KEEP",
}

_ANSI = {
    "bold": "\033[1m",
    "cyan": "\033[36m",
    "green": "\033[32m",
    "yellow": "\033[33m",
    "red": "\033[31m",
    "reset": "\033[0m",
}


def _color_enabled() -> bool:
    return (
        "NO_COLOR" not in os.environ
        and os.getenv("TERM") != "dumb"
        and hasattr(sys.stdout, "isatty")
        and sys.stdout.isatty()
    )


def _style(text: str, *styles: str) -> str:
    if not _color_enabled():
        return text
    prefix = "".join(_ANSI[style] for style in styles)
    return f"{prefix}{text}{_ANSI['reset']}"


def _section(title: str, *, leading_blank: bool = True) -> None:
    if leading_blank:
        print()
    print(_style(title, "bold", "cyan"))


def _field(label: str, value: object) -> None:
    print(f"{_style(f'{label:<12}', 'cyan')} {value}")


def _status(kind: str, message: str) -> None:
    styles = {
        "ok": ("green",),
        "warn": ("yellow",),
        "error": ("red",),
        "dry-run": ("yellow",),
    }
    labels = {"ok": "OK", "warn": "WARN", "error": "ERROR", "dry-run": "DRY-RUN"}
    print(f"{_style(labels[kind], *styles[kind])}  {message}")


def _load_quote(path: str | Path = "quotes.json") -> tuple[str, str | None] | None:
    quote_path = Path(path).expanduser()
    try:
        payload = json.loads(quote_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as error:
        _status("warn", f"Could not read quotes from {quote_path}: {error}")
        return None

    entries = payload.get("quotes") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        _status("warn", f"Expected a 'quotes' list in {quote_path}.")
        return None

    valid_quotes = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        text = entry.get("text")
        author = entry.get("author")
        if not isinstance(text, str) or not text.strip():
            continue
        if author is not None and not isinstance(author, str):
            continue
        normalized_author = author.strip() if author else None
        valid_quotes.append((text.strip(), normalized_author))
    if not valid_quotes:
        return None
    return random.choice(valid_quotes)


def _print_quote(quote: tuple[str, str | None] | None) -> None:
    if quote is None:
        return
    text, author = quote
    print()
    print(_style(f'"{text}"', "bold", "cyan"))
    if author:
        print(f"- {author}")


def _parse_date(value: str) -> date:
    return datetime.strptime(value, "%Y-%m-%d").date()


def _short(value: str | None, width: int = 42) -> str:
    if not value:
        return "-"
    clean = " ".join(str(value).split())
    if len(clean) <= width:
        return clean
    return clean[: width - 1] + "~"


def _fmt_date(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d") if value else "-"


def _fmt_workout(row) -> str:
    return ",".join(workout.value for workout in row.workout_types)


def _add_plan_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", help="Path to the Excel training plan")
    parser.add_argument("--sheet", default=DEFAULT_SHEET, help="Worksheet name")
    parser.add_argument("--week", type=int, help="Only this calendar week, e.g. 21")
    parser.add_argument("--from", dest="date_from", type=_parse_date, help="YYYY-MM-DD")
    parser.add_argument("--to", dest="date_to", type=_parse_date, help="YYYY-MM-DD")


def _load(args: argparse.Namespace):
    plan = load_plan(args.file, args.sheet)
    return enrich_plan(plan)


def _filtered(args: argparse.Namespace):
    plan = _load(args)
    return filter_plan(plan, week=args.week, date_from=args.date_from, date_to=args.date_to)


def _same_path(left: str | Path, right: str | Path) -> bool:
    return os.path.normcase(str(Path(left).expanduser().resolve())) == os.path.normcase(
        str(Path(right).expanduser().resolve())
    )


def _prepare_output_target(
    source: str | Path,
    output: str | Path,
    *,
    no_backup: bool,
) -> tuple[Path, Path | None, bool]:
    source_path = Path(source).expanduser()
    output_path = Path(output).expanduser()
    if output_path.exists() and output_path.is_dir():
        raise ValueError(f"Output path is a directory: {output_path}")

    if _same_path(source_path, output_path):
        backup = create_backup(source_path) if not no_backup else None
        return source_path, backup, False

    output_path.parent.mkdir(parents=True, exist_ok=True)
    backup = (
        create_backup(output_path)
        if output_path.exists() and not no_backup
        else None
    )
    shutil.copy2(source_path, output_path)
    return output_path, backup, True


def _fill_session(args):
    tokenstore = resolve_tokenstore(args.tokenstore)
    if has_tokens(tokenstore):
        try:
            return open_cached_session(tokenstore)
        except GarminToolError as error:
            if "Authentication failed" not in str(error):
                raise
            print("Gespeicherter Garmin-Login abgelaufen; bitte neu anmelden.")
            force = True
    else:
        force = False

    email = args.email or os.getenv("GARMIN_EMAIL") or input("Garmin email: ").strip()
    password = os.getenv("GARMIN_PASSWORD")
    if not password:
        password = getpass("Garmin password: ")
    return login_session(email, password, tokenstore, force=force)


def _ensure_fill_data(plan, args) -> tuple[str, str, int, int]:
    start, end = plan_date_range(plan)
    if start is None or end is None:
        raise ValueError("No dated rows found for this plan")

    session = None

    def get_session():
        nonlocal session
        if session is None:
            session = _fill_session(args)
        return session

    cache_path = None if args.refresh else find_cache_file(start, end, args.cache_dir)
    if cache_path is not None:
        activities, cache_path = load_cached_activities(start, end, args.cache_dir)
        activity_source = "cache"
    else:
        activities, cache_path, activity_source = fetch_activities(
            get_session().client,
            start,
            end,
            cache_dir=args.cache_dir,
            refresh=args.refresh,
        )

    matched = match_plan_rows(plan.rows, activities)
    activity_ids = []
    for match in matched.values():
        if match.activity and match.activity.activity_id:
            activity_ids.append(match.activity.activity_id)
        activity_ids.extend(
            activity.activity_id
            for activity in match.alternatives
            if activity.activity_id
        )

    unique_ids = list(dict.fromkeys(activity_ids))
    laps_fetched = 0
    laps_cached = 0
    for activity_id in unique_ids:
        path = laps_cache_path(activity_id, args.cache_dir)
        if path.exists() and not args.refresh:
            laps_cached += 1
            continue
        try:
            client = get_session().client
        except GarminToolError as error:
            _status("warn", f"Garmin-Laps konnten nicht geladen werden: {error}")
            break
        try:
            fetch_activity_laps(
                client,
                activity_id,
                cache_dir=args.cache_dir,
                refresh=args.refresh,
            )
            laps_fetched += 1
        except GarminToolError as error:
            _status("warn", f"Laps für Aktivität {activity_id} nicht verfügbar: {error}")

    return activity_source, str(cache_path), laps_fetched, laps_cached


def cmd_inspect(args: argparse.Namespace) -> int:
    plan = _load(args)
    shown = filter_plan(
        plan, week=args.week, date_from=args.date_from, date_to=args.date_to
    )
    day_count = sum(1 for row in plan.rows if row.kind == RowKind.DAY)
    weeks = ", ".join(str(block.week_number) for block in plan.weeks) or "-"
    counts = content_counts(plan)
    state_counts = " ".join(
        f"{kind.value}={count}" for kind, count in counts.items() if count
    )

    _section("Training plan", leading_blank=False)
    _field("File", plan.path)
    _field("Sheets", f"{', '.join(plan.sheet_names)} (using {plan.sheet_name})")
    _field("Rows", f"{len(plan.rows)} total | {day_count} days | {len(plan.weeks)} weeks")
    _field("Weeks", weeks)
    _field("Column D", state_counts or "-")
    _field("Branches", f"{len(plan.branches)} group(s)")

    if args.week or args.date_from or args.date_to:
        _section("Filtered rows")
        print("ROW DATE        WK  KIND      D-STATE      WORKOUT              D")
        for row in shown.rows:
            print(
                f"{row.row:>3} {_fmt_date(row.date):<12} "
                f"{(row.week_number or 0):>2}  {row.kind.value:<9} "
                f"{row.content_kind.value:<12} {_fmt_workout(row):<19} "
                f"{_short(row.result)}"
            )

    return 0


def cmd_preview(args: argparse.Namespace) -> int:
    shown = _filtered(args)
    matches = {}
    cache_path = None

    if args.with_garmin:
        start, end = plan_date_range(shown)
        if start is None or end is None:
            raise ValueError("No dated rows found for this preview")
        activities, cache_path = load_cached_activities(start, end, args.cache_dir)
        matches = match_plan_rows(shown.rows, activities)

    actions = []
    for row in shown.rows:
        if row.branch_hint:
            actions.append("RESOLVE")
        elif args.with_garmin:
            match = matches.get(row.row)
            proposed = (
                format_result(row, match, laps=[]) if match else "nicht gefunden"
            )
            actions.append("REVIEW" if "nicht gefunden" in proposed else "PROPOSE")
        else:
            actions.append(ACTION_BY_CONTENT[row.content_kind])

    counts = Counter(actions)
    mode = "OFFLINE + cached Garmin" if args.with_garmin else "OFFLINE"
    _section("Preview", leading_blank=False)
    _field("Mode", mode)
    _field("Writes", "none")
    _field("File", shown.path)
    _field("Weeks", ", ".join(str(b.week_number) for b in shown.weeks) or "-")
    if cache_path:
        _field("Cache", cache_path)
    _field(
        "Actions",
        " | ".join(f"{key} {value}" for key, value in sorted(counts.items())) or "-",
    )

    _section("Plan rows")
    print("ROW DATE        WK  ACTION    WORKOUT              RESULT / D")
    for row, action in zip(shown.rows, actions):
        if args.with_garmin:
            match = matches.get(row.row)
            if match is None:
                detail = "nicht gefunden"
            else:
                lap_map = {}
                if match.activity:
                    lap_map[match.activity.activity_id] = load_cached_laps(
                        match.activity.activity_id, args.cache_dir
                    )
                for activity in match.alternatives:
                    if activity.activity_id and activity.activity_id not in lap_map:
                        lap_map[activity.activity_id] = load_cached_laps(
                            activity.activity_id, args.cache_dir
                        )
                detail = _short(format_result(row, match, laps_by_id=lap_map), 60)
        else:
            detail = _short(row.result)

        print(
            f"{row.row:>3} {_fmt_date(row.date):<12} "
            f"{(row.week_number or 0):>2}  {action:<8} "
            f"{_fmt_workout(row):<19} {detail}"
        )

    _section("Branch decisions")
    if not shown.branches:
        print("  none")
    else:
        for branch in shown.branches:
            rows = ",".join(str(number) for number in branch.rows)
            print(
                f"  #{branch.id} week={branch.week_number} "
                f"date={_fmt_date(branch.date)} rows={rows}"
            )
            print(f"    {branch.evidence}")

    return 0


def _collect_activity_notes(rows, fill_plan, args) -> dict[int, str | None]:
    activity_notes: dict[int, str | None] = {}
    for row in rows:
        match = fill_plan.matches.get(row.row)
        if match is None or match.activity is None:
            has_planned_workout = (
                (
                    bool((row.plan or "").strip())
                    and WorkoutType.REST not in row.workout_types
                )
                or is_race_label_only(row)
            )
            if args.no_note_prompt or not has_planned_workout:
                continue

            date_label = row.date.strftime("%Y-%m-%d") if row.date else "?"
            existing_note = row.manual_note or next(
                (
                    line.strip()[len("Notiz:") :].strip()
                    for line in (row.result or "").splitlines()
                    if line.strip().casefold().startswith("notiz:")
                ),
                None,
            )
            existing_hint = (
                f"; vorhanden: {existing_note}" if existing_note else ""
            )
            print(
                f"\nZeile {row.row} · {date_label} · "
                f"Plan: {_short(row.plan or row.result, 46)}\n"
                f"Garmin: keine Aktivität gefunden{existing_hint}"
            )
            text = input(
                "Notiz zum ausgefallenen Training "
                "[Enter=überspringen/beibehalten, -=löschen]: "
            )
            if text.strip() == "-":
                activity_notes[row.row] = None
            elif text.strip():
                activity_notes[row.row] = text.strip()
            continue

        if args.notes and WorkoutType.RACE in row.workout_types:
            activity_notes[row.row] = args.notes
            continue
        if args.no_note_prompt:
            continue

        date_label = row.date.strftime("%Y-%m-%d") if row.date else "?"
        existing_note = row.manual_note or next(
            (
                line.strip()[len("Notiz:") :].strip()
                for line in (row.result or "").splitlines()
                if line.strip().casefold().startswith("notiz:")
            ),
            None,
        )
        planned = _short(row.plan, 46)
        activity_label = match.activity.name or "Garmin-Aktivität"
        distance = format_km(match.activity.distance_km)
        if distance != "-":
            activity_label += f" ({distance} km)"
        existing_hint = (
            f"; vorhanden: {existing_note}" if existing_note else ""
        )
        print(
            f"\nZeile {row.row} · {date_label} · Plan: {planned}\n"
            f"Garmin: {activity_label}{existing_hint}"
        )
        text = input("Notiz [Enter=überspringen/beibehalten, -=löschen]: ")
        if text.strip() == "-":
            activity_notes[row.row] = None
        elif text.strip():
            activity_notes[row.row] = text.strip()
    return activity_notes


def cmd_fill(args: argparse.Namespace) -> int:
    selected = _filtered(args)
    quote = _load_quote(getattr(args, "quotes_file", "quotes.json"))
    today = date.today()
    shown = filter_plan(selected, date_to=today)
    future_rows = sum(
        1
        for row in selected.rows
        if row.kind == RowKind.DAY and row.date and row.date.date() > today
    )
    has_fillable_rows = any(
        row.kind == RowKind.DAY and row.date is not None
        for row in shown.rows
    )
    if has_fillable_rows:
        activity_source, activity_cache, laps_fetched, laps_cached = (
            _ensure_fill_data(shown, args)
        )
    else:
        activity_source, activity_cache, laps_fetched, laps_cached = (
            "none",
            "-",
            0,
            0,
        )
    scenario = None
    if args.race:
        scenario = RACE_SCENARIO
    elif args.no_race:
        scenario = NO_RACE_SCENARIO

    def build(notes: dict[int, str | None] | None = None):
        return build_fill_plan(
            shown,
            cache_dir=args.cache_dir,
            scenario_override=scenario,
            notes=notes,
        )

    fill_plan = build()
    activity_notes = _collect_activity_notes(shown.rows, fill_plan, args)
    if activity_notes:
        fill_plan = build(activity_notes)

    mode = (
        _style("DRY-RUN", "bold", "yellow")
        if args.dry_run
        else _style("WRITE", "bold", "green")
    )
    weeks = ", ".join(str(block.week_number) for block in shown.weeks) or "-"
    output_path = (
        Path(args.output).expanduser() if args.output else Path(args.file).expanduser()
    )
    same_target = _same_path(args.file, output_path)
    format_rows = [
        row.row for row in shown.rows if row.kind == RowKind.DAY
    ]
    format_count = count_placeholder_fonts(
        args.file, shown.sheet_name, format_rows
    )
    note_font_count = count_note_font_fixes(
        args.file, shown.sheet_name, format_rows
    )
    row_fit_count = count_result_rows_needing_fit(
        args.file, shown.sheet_name, format_rows
    )
    _section("Fill summary", leading_blank=False)
    _field("Mode", mode)
    _field("File", shown.path)
    if not same_target:
        _field("Output", output_path)
    _field("Sheet", shown.sheet_name)
    _field("Weeks", weeks)
    if future_rows:
        _field("Future", f"{future_rows} row(s) left unchanged")
    _field("Garmin", f"activities: {activity_source} ({activity_cache})")
    _field("Laps", f"{laps_fetched} fetched | {laps_cached} cached")
    _field("Activities", fill_plan.activity_count)
    _field("Changes", f"{len(fill_plan.changes)} cell(s)")
    _field("Formatting", f"{format_count} placeholder font(s) -> black")
    _field("Note fonts", f"{note_font_count} -> Arial italic")
    _field("Row height", f"{row_fit_count} row(s) need adjustment")

    _section("Branch decisions")
    if not fill_plan.decisions:
        print("  none")
    else:
        for decision in fill_plan.decisions:
            print(
                f"  #{decision.group_id} week={decision.week_number} "
                f"scenario={decision.scenario} ({decision.source})"
            )

    if activity_notes:
        _section("Activity notes")
        for row_number, note in activity_notes.items():
            print(f"  {row_number}: {note if note is not None else '[gelöscht]'}")

    _section("Proposed cell changes")
    print("ROW  COL  OLD                          NEW                                                REASON")
    for change in fill_plan.changes:
        print(
            f"{change.row:>3}  {change.column}    "
            f"{_short(change.old, 26):<26}  "
            f"{_short(change.new, 48):<48}  {change.reason}"
        )

    if args.dry_run:
        print()
        _status("dry-run", "Review complete; nothing was written.")
        _print_quote(quote)
        return 0
    has_changes = bool(
        fill_plan.changes or format_count or note_font_count or row_fit_count
    )
    if not has_changes and same_target:
        _status("ok", "No changes to write.")
        _print_quote(quote)
        return 0

    target_path, backup, copied = _prepare_output_target(
        args.file, output_path, no_backup=args.no_backup
    )
    if backup:
        print()
        _field("Backup", backup)

    if not has_changes and copied:
        print()
        _status("ok", f"Copied unchanged workbook to {target_path}")
        _print_quote(quote)
        return 0

    normalized = write_changes(
        target_path,
        shown.sheet_name,
        fill_plan.changes,
        normalize_rows=format_rows,
    )
    print()
    _status(
        "ok",
        f"Wrote {len(fill_plan.changes)} cell(s); normalized {normalized} font(s); "
        f"adjusted {row_fit_count} row height(s).",
    )
    _print_quote(quote)
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    tokenstore = resolve_tokenstore(args.tokenstore)
    email = args.email or os.getenv("GARMIN_EMAIL") or input("Garmin email: ").strip()
    password = os.getenv("GARMIN_PASSWORD")
    if not password:
        password = getpass("Garmin password: ")

    session = login_session(email, password, tokenstore, force=True)
    try:
        user = session.client.get_full_name()
    except Exception:
        user = "unknown"

    _status("ok", "Login successful.")
    _field("User", user)
    _field("Timezone", session.timezone or "unknown")
    _field("Tokens", token_file_path(tokenstore))
    return 0


def cmd_logout(args: argparse.Namespace) -> int:
    tokenstore = resolve_tokenstore(args.tokenstore)
    if not has_tokens(tokenstore):
        _status("ok", "No local tokens to remove.")
        return 0
    path = logout_tokenstore(tokenstore)
    _status("ok", f"Local tokens removed: {path}")
    return 0


def _activity_range(args: argparse.Namespace) -> tuple[date, date]:
    start = args.date_from
    end = args.date_to

    if args.week and not args.plan:
        raise ValueError("--week requires --plan")

    if args.plan:
        plan = load_plan(args.plan, args.sheet)
        if args.week:
            plan = filter_plan(plan, week=args.week)
        plan_start, plan_end = plan_date_range(plan)
        start = start or plan_start
        end = end or plan_end

    if start is None:
        end = end or date.today()
        start = end - timedelta(days=6)
    if end is None:
        end = start
    if start > end:
        raise ValueError("--from must not be after --to")
    return start, end


def cmd_activities(args: argparse.Namespace) -> int:
    tokenstore = resolve_tokenstore(args.tokenstore)
    start, end = _activity_range(args)
    session = open_cached_session(tokenstore)
    activities, cache_path, source = fetch_activities(
        session.client,
        start,
        end,
        cache_dir=args.cache_dir,
        refresh=args.refresh,
    )

    _section("Garmin activities", leading_blank=False)
    _field("Tokens", token_file_path(tokenstore))
    _field("Timezone", session.timezone or "unknown")
    _field("Range", f"{start.isoformat()} -> {end.isoformat()}")
    _field("Cache", f"{cache_path} ({source})")
    _field("Activities", len(activities))
    print("\nID          DATE        TYPE       NAME                  DISTANCE  DURATION  HR    PACE")
    for activity in activities:
        print(
            f"{_short(activity.activity_id, 10):<10} "
            f"{activity.date_local.isoformat() if activity.date_local else '-':<12} "
            f"{_short(activity.activity_type, 9):<9} "
            f"{_short(activity.name, 20):<20} "
            f"{format_km(activity.distance_km):>8}  "
            f"{format_duration(activity.duration_seconds):>8}  "
            f"{_short(str(int(activity.avg_hr)) if activity.avg_hr else '-', 4):<4}  "
            f"{format_pace(activity.avg_pace_sec_per_km):>9}"
        )

    if args.with_laps:
        print("\nID          LAPS  SOURCE   CACHE")
        for activity in activities:
            if not activity.activity_id:
                continue
            try:
                laps, lap_path, lap_source = fetch_activity_laps(
                    session.client,
                    activity.activity_id,
                    cache_dir=args.cache_dir,
                    refresh=args.refresh,
                )
                print(
                    f"{_short(activity.activity_id, 10):<10} "
                    f"{len(laps):>4}  {lap_source:<7} {lap_path}"
                )
            except GarminToolError as error:
                _status(
                    "warn",
                    f"Lap data for activity {_short(activity.activity_id, 10)} unavailable: {error}",
                )

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m garmin_ssf",
        description="Inspect SSF plans and fetch Garmin Connect activities",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser("inspect", help="Show parsed workbook structure")
    _add_plan_arguments(inspect_parser)
    inspect_parser.set_defaults(func=cmd_inspect)

    preview_parser = subparsers.add_parser("preview", help="Show offline change candidates")
    _add_plan_arguments(preview_parser)
    preview_parser.add_argument(
        "--offline",
        action="store_true",
        help="Accepted for compatibility; offline is the default",
    )
    preview_parser.add_argument(
        "--with-garmin",
        action="store_true",
        help="Use cached Garmin activities to propose result cells",
    )
    preview_parser.add_argument(
        "--cache-dir", default=str(DEFAULT_CACHE_DIR), help="Activity cache directory"
    )
    preview_parser.set_defaults(func=cmd_preview)

    fill_parser = subparsers.add_parser(
        "fill", help="Fill the Excel training plan; fetch missing Garmin data"
    )
    _add_plan_arguments(fill_parser)
    scenario_group = fill_parser.add_mutually_exclusive_group()
    scenario_group.add_argument(
        "--race", action="store_true", help="Force the Wettkampf scenario"
    )
    scenario_group.add_argument(
        "--no-race", action="store_true", help="Force the no-Wettkampf scenario"
    )
    fill_parser.add_argument(
        "--force",
        action="store_true",
        help=argparse.SUPPRESS,
    )
    fill_parser.add_argument(
        "--dry-run", action="store_true", help="Show changes without writing"
    )
    fill_parser.add_argument(
        "--no-backup", action="store_true", help="Do not create a backup copy"
    )
    fill_parser.add_argument(
        "--output",
        help="Write the filled workbook to this path instead of modifying the input",
    )
    fill_parser.add_argument(
        "--quotes-file",
        default="quotes.json",
        help="JSON file with user-provided quotes and authors (default: quotes.json)",
    )
    fill_parser.add_argument(
        "--notes",
        "--race-note",
        dest="notes",
        help="Apply one note to race rows; other activities are prompted as usual",
    )
    fill_parser.add_argument(
        "--no-note-prompt",
        action="store_true",
        help="Skip prompts for activities and missed workouts; still apply --notes/--race-note to race rows",
    )
    fill_parser.add_argument(
        "--cache-dir", default=str(DEFAULT_CACHE_DIR), help="Activity cache directory"
    )
    fill_parser.add_argument(
        "--refresh",
        action="store_true",
        help="Fetch activities and laps from Garmin even when cached",
    )
    fill_parser.add_argument("--email", help="Garmin email (or GARMIN_EMAIL)")
    fill_parser.add_argument("--tokenstore", help="Token directory or JSON path")
    fill_parser.set_defaults(func=cmd_fill)

    login_parser = subparsers.add_parser("login", help="Log in to Garmin Connect and save tokens")
    login_parser.add_argument("--email", help="Garmin email (or GARMIN_EMAIL)")
    login_parser.add_argument("--tokenstore", help="Token directory or JSON path")
    login_parser.set_defaults(func=cmd_login)

    logout_parser = subparsers.add_parser("logout", help="Remove local Garmin tokens")
    logout_parser.add_argument("--tokenstore", help="Token directory or JSON path")
    logout_parser.set_defaults(func=cmd_logout)

    activities_parser = subparsers.add_parser(
        "activities", help="Fetch and cache Garmin activities for a date range"
    )
    activities_parser.add_argument("--plan", help="Derive the date range from this Excel plan")
    activities_parser.add_argument("--sheet", default=DEFAULT_SHEET, help="Worksheet name")
    activities_parser.add_argument("--week", type=int, help="Only this week (requires --plan)")
    activities_parser.add_argument("--from", dest="date_from", type=_parse_date, help="YYYY-MM-DD")
    activities_parser.add_argument("--to", dest="date_to", type=_parse_date, help="YYYY-MM-DD")
    activities_parser.add_argument("--tokenstore", help="Token directory or JSON path")
    activities_parser.add_argument(
        "--cache-dir", default=str(DEFAULT_CACHE_DIR), help="Raw JSON cache directory"
    )
    activities_parser.add_argument(
        "--refresh", action="store_true", help="Ignore cache and fetch from Garmin"
    )
    activities_parser.add_argument(
        "--laps",
        dest="with_laps",
        action="store_true",
        help="Also fetch and cache lap data for each activity",
    )
    activities_parser.set_defaults(func=cmd_activities)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        return args.func(args)
    except FileNotFoundError:
        _status("error", f"File not found: {getattr(args, 'file', getattr(args, 'plan', '-'))}")
        return 1
    except (ValueError, GarminToolError) as error:
        _status("error", str(error))
        return 1
