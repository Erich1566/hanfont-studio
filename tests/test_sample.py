import unittest
from collections import Counter

from tools.sample500 import select


class SamplingTests(unittest.TestCase):
    def test_overlap_ties_and_repeatability(self):
        chars = "".join(chr(0x4E00 + i) for i in range(900))
        corpus = Counter(chars[:300] * 2)
        common, risk = chars[180:600], chars[:100] + "𠀀"
        rows = select(chars, corpus, common, risk, "trial")
        self.assertEqual(rows, select(chars[::-1], corpus, common, risk, "trial"))
        self.assertEqual(len({r["char"] for r in rows}), 500)
        self.assertEqual(Counter(r["group"] for r in rows),
                         dict(risk=75, frequent=200, common=100, rare=125))
        self.assertTrue(all(r["char"] in chars for r in rows))
        self.assertNotEqual(rows, select(chars, corpus, common, risk, "other"))

    def test_reserve_and_insufficient_inventory(self):
        chars = [chr(0x20000 + i) for i in range(500)]
        rows = select(chars, Counter(), [], [], "test")
        self.assertEqual(sum(r["group"] == "reserve" for r in rows), 375)
        with self.assertRaises(ValueError):
            select(chars[:-1] * 2, Counter(), [], [], "test")
