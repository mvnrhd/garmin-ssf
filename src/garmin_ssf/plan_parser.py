from __future__ import annotations

from .branch_resolver import build_branch_groups, detect_branch_hint
from .cell_classifier import classify_cell
from .models import RowKind, TrainingPlan
from .workout_classifier import classify_workout, extract_planned_km


def enrich_plan(plan: TrainingPlan) -> TrainingPlan:
    for row in plan.rows:
        if row.kind != RowKind.DAY:
            continue

        row.content_kind, row.flags = classify_cell(row.result)
        row.workout_types = classify_workout(row.plan)
        row.planned_km = extract_planned_km(row.plan)

        hint = detect_branch_hint(row.plan, row.result)
        if hint:
            row.branch_hint = hint
            if "branch" not in row.flags:
                row.flags.append("branch")

    plan.branches = build_branch_groups(plan.rows)
    return plan
