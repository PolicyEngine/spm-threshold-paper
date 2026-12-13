"""Each figure must occur in the right claim and section even when repeated elsewhere."""

import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from test_paper_guard import PAPER_TEXT, guard_function

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "scripts"))
try:
    import inkind_inputs as ii
    from replication_pins import article_claims, path_claims
finally:
    sys.path.pop(0)


class RegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = REPO / "data"
        inputs = ii.load_inkind(data / "inkind", data / "current")
        cls.components = inputs["components"]
        cls.errors = ii.uncertainty_figures(inputs, ii.published_standard_errors(data))["runs"][ii.MAIN_RUN]
        cls.figures = ii.replication_figures(cls.components)

    def test_every_figure_rejects_a_mutation_in_its_own_phrase(self):
        paper = (REPO / "paper/index.qmd").read_text()
        sections = dict(re.findall(r"^#+ .*?\{#sec-([\w-]+)[^}]*\}\n([\s\S]*?)(?=^#+ |\Z)", paper, re.M))
        start, end = PAPER_TEXT.block_scalar_span(paper, "abstract")
        sections["abstract"] = paper[start:end]
        pins = article_claims(self.components, self.figures, self.errors)
        pins["path"] = path_claims(ii.path_figures(self.components, self.figures["published"]))
        bounded = guard_function("bounded")
        stated = guard_function("stated", has_number=guard_function("has_number", bounded=bounded),
                                normalized=guard_function("normalized"), phrase_misses=[])
        source = (REPO / "scripts/check_paper.py").read_text()
        for key, ties in pins.items():
            self.assertIn(f'for literal, phrase in claims["{key}"]:', source)
            self.assertIn(f"stated(literal, {key.upper().replace('-', '_')}_SOURCE, phrase)", source)
            raw = sections[key]
            for literal, phrase in ties:
                with self.subTest(section=key, literal=literal, phrase=phrase):
                    self.assertTrue(stated(literal, raw, phrase))
                    mutated = re.sub(bounded(literal), "99999", phrase)
                    self.assertNotEqual(mutated, phrase)
                    changed = " ".join(raw.split()).replace(phrase, mutated, 1)
                    # Leave a copy of the figure outside its original context.
                    self.assertFalse(stated(literal, changed + "\n" + literal, phrase))

    def test_body_figures_do_not_read_broad_runs(self):
        runs = {k: v for k, v in self.components["runs"].items() if k not in ("package", "fcsuti")}
        restricted = dict(self.components, runs=runs)
        figures = ii.replication_figures(restricted)
        self.assertEqual(article_claims(restricted, figures, self.errors),
                         article_claims(self.components, self.figures, self.errors))

    def test_tenure_claim_rejects_a_large_renter_shift(self):
        shifts = self.figures["alternatives"]["leave_one_out", "pay_kept"]["shifts"]
        with patch.dict(shifts, {("2020", "renter"): -5.0}):
            with self.assertRaisesRegex(ValueError, "largest absolute shift"):
                ii.article_statistics(self.components, self.figures, self.errors)

    def test_reconciliation_needs_every_quarter_and_half_cent_bound(self):
        item = self.components["item_level"]["definition_check"]["2019"]["mtbi_items"]
        for field, value in (("quarters", item["quarters"][1:]), ("largest_unit_gap_dollars", 0.0051)):
            with self.subTest(field=field), patch.dict(item, {field: value}):
                with self.assertRaisesRegex(ValueError, "MTBI reproduces FMLI"):
                    ii.method_claims(self.components)
