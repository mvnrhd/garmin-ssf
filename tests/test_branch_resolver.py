import unittest
from datetime import datetime

from garmin_ssf.branch_resolver import build_branch_groups, detect_branch_hint
from garmin_ssf.models import PlanRow, RowKind


class BranchResolverTests(unittest.TestCase):
    def test_detects_only_real_decisions(self):
        self.assertIsNotNone(detect_branch_hint(None, "Wenn kein Wettkampf:\n10km DL"))
        self.assertIsNotNone(detect_branch_hint("Wenn Wettkampf: Silvesterlauf", None))
        self.assertIsNotNone(detect_branch_hint(None, "Wenn Dortmund\n3km einl."))
        self.assertIsNone(detect_branch_hint("8km DL oder 60min Rad", None))
        self.assertIsNone(detect_branch_hint("Wettkampf Bergisch Gladbach 5000m", None))

    def test_groups_hint_rows_by_week(self):
        rows = [
            PlanRow(
                row=3,
                date=datetime(2026, 12, 30),
                week_number=53,
                kind=RowKind.DAY,
                plan="20min lockerer DL",
                result="Wenn kein Wettkampf:\n10km DL",
            ),
            PlanRow(
                row=4,
                date=datetime(2026, 12, 31),
                week_number=53,
                kind=RowKind.DAY,
                plan="Silvesterlauf",
                result="(kann auch mit GPS gemacht werden): 8km GA2DL",
            ),
        ]
        for row in rows:
            row.branch_hint = detect_branch_hint(row.plan, row.result)

        groups = build_branch_groups(rows)

        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0].rows, [3, 4])
        self.assertEqual(groups[0].week_number, 53)
        self.assertEqual([row.branch_group for row in rows], [1, 1])


if __name__ == "__main__":
    unittest.main()
