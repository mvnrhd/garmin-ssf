import unittest

from garmin_ssf.cell_classifier import classify_cell
from garmin_ssf.models import ContentKind


class CellClassifierTests(unittest.TestCase):
    def test_classifies_result_cells(self):
        cases = [
            "8,13km – HF 134 – 4:48/km",
            "kein Training da unterwegs gewesen",
            "Ruhetag, noch erschöpft vom WK",
            "Rad indoor: 1:26:06 – 149W – HF 113",
            "EL: 2,5km",
            "Aquajogging 1h",
            "Anreise Urlaub",
            "Saunatag :)",
        ]
        for value in cases:
            with self.subTest(value=value):
                kind, flags = classify_cell(value)
                self.assertEqual(kind, ContentKind.RESULT)
                self.assertTrue(flags)

    def test_classifies_alternatives(self):
        cases = [
            "Wenn kein Wettkampf:\n10km DL (Puls 145-155)",
            "oder frei",
            "(kann auch mit GPS gemacht werden): 3km einl.",
        ]
        for value in cases:
            with self.subTest(value=value):
                kind, _ = classify_cell(value)
                self.assertEqual(kind, ContentKind.ALTERNATIVE)

    def test_classifies_notes_and_unknown(self):
        self.assertEqual(classify_cell("Gym.")[0], ContentKind.NOTE)
        self.assertEqual(
            classify_cell("Ich wünsche euch einen guten Rutsch")[0], ContentKind.NOTE
        )
        self.assertEqual(
            classify_cell("kann irgendwo auf der Straße gemacht werden")[0],
            ContentKind.NOTE,
        )
        self.assertEqual(classify_cell("Semi?")[0], ContentKind.NOTE)
        self.assertEqual(classify_cell("Pfingstsonntag")[0], ContentKind.NOTE)
        self.assertEqual(classify_cell("1. Gruppentraining")[0], ContentKind.NOTE)
        self.assertEqual(classify_cell("irgendwas Unbekanntes")[0], ContentKind.UNKNOWN)

    def test_empty(self):
        self.assertEqual(classify_cell(None)[0], ContentKind.EMPTY)
        self.assertEqual(classify_cell("   ")[0], ContentKind.EMPTY)
        self.assertEqual(classify_cell("-")[0], ContentKind.EMPTY)


if __name__ == "__main__":
    unittest.main()
