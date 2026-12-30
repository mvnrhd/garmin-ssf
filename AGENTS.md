# Agent Guide

## Project

`garmin-ssf` is a Python 3.12+ command-line tool that reads SSF training plans
from Excel, matches Garmin Connect activities, formats results, and optionally
writes the changes back to the workbook.

## Start Here

- `README.md` — user-facing behavior, CLI examples, and local setup.
- `CONTRIBUTING.md` — pull request titles, squash-merge, and release conventions.
- `pyproject.toml` — Python requirement, dependencies, and package entry point.
- `src/garmin_ssf/cli.py` — command-line actions and top-level workflow.
- `src/garmin_ssf/models.py` — shared data models and workout enums.
- `src/garmin_ssf/workbook.py` and `plan_parser.py` — workbook loading and plan
  interpretation.
- `src/garmin_ssf/workout_classifier.py` — workout type and distance hints.
- `src/garmin_ssf/activity_mapper.py` — matching Garmin activities to plan rows.
- `src/garmin_ssf/branch_resolution.py` and `branch_resolver.py` — conditional
  plan alternatives and race decisions.
- `src/garmin_ssf/filler.py` — builds proposed plan/result cell changes.
- `src/garmin_ssf/result_formatter.py` and `intervals.py` — Garmin result,
  interval, and lap formatting.
- `src/garmin_ssf/garmin_client.py` — Garmin authentication and activity data.
- `src/garmin_ssf/excel_writer.py` — workbook writes, formatting, and backups.

## Tests

The project uses the standard-library `unittest` framework. Run the full suite
from the repository root:

```shell
python -m unittest discover -s tests -v
```

Tests live in `tests/`; most modules have a corresponding `test_*.py` file.
Add a focused regression test alongside the relevant module when changing
matching, parsing, formatting, or workbook behavior. Tests should not require
live Garmin credentials or network access.

## Implementation Notes

- Keep matching and formatting changes in their corresponding modules; use
  `filler.build_fill_plan` to compose proposed cell changes.
- Keep Excel mutation in `excel_writer.py`. Preserve the preview/write flow and
  workbook backup behavior.
- Avoid accessing or changing real training plans, `.garmin` credentials, or
  generated files under `output/` during development.
- Update `README.md` when a user-visible behavior or command changes.
