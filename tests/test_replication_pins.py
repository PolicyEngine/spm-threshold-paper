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
        cls.inputs = inputs
        cls.components = inputs["components"]
        cls.errors = ii.uncertainty_figures(inputs, ii.published_standard_errors(data))["runs"][ii.MAIN_RUN]
        cls.figures = ii.replication_figures(cls.components)

        paper = (REPO / "paper/index.qmd").read_text()
        cls.sections = dict(re.findall(r"^#+ .*?\{#sec-([\w-]+)[^}]*\}\n([\s\S]*?)(?=^#+ |\Z)", paper, re.M))
        start, end = PAPER_TEXT.block_scalar_span(paper, "abstract")
        cls.sections["abstract"] = paper[start:end]
        cls.bounded = staticmethod(guard_function("bounded"))
        cls.stated = staticmethod(guard_function(
            "stated", has_number=guard_function("has_number", bounded=cls.bounded),
            normalized=guard_function("normalized"), phrase_misses=[],
        ))

    def claims(self, inputs=None, figures=None):
        counts = {4: "four", 5: "five", 6: "six"}
        return article_claims(inputs or self.inputs, figures or self.figures, self.errors, counts.__getitem__)

    def pins(self):
        pins = self.claims()
        pins["path"] = path_claims(ii.path_figures(self.components, self.figures["published"]))
        return pins

    def test_every_figure_rejects_a_mutation_in_its_own_phrase(self):
        source = (REPO / "scripts/check_paper.py").read_text()
        for key, ties in self.pins().items():
            self.assertIn(f'for literal, phrase in claims["{key}"]:', source)
            self.assertIn(f"stated(literal, {key.upper().replace('-', '_')}_SOURCE, phrase)", source)
            raw = self.sections[key]
            for literal, phrase in ties:
                with self.subTest(section=key, literal=literal, phrase=phrase):
                    self.assertTrue(self.stated(literal, raw, phrase))
                    mutated = re.sub(self.bounded(literal), "99999", phrase)
                    self.assertNotEqual(mutated, phrase)
                    changed = " ".join(raw.split()).replace(phrase, mutated, 1)
                    # Leave a copy of the figure outside its original context.
                    self.assertFalse(self.stated(literal, changed + "\n" + literal, phrase))

    def test_each_number_including_both_bounds_rejects_an_adjoining_sign(self):
        for key, ties in self.pins().items():
            raw = " ".join(self.sections[key].split())
            for phrase, literal in {phrase: token for token, phrase in ties}.items():
                start = raw.index(phrase)
                for match in re.finditer(r"[+−]?\d+(?:[.,]\d+)*", phrase):
                    for replacement in ("99999", "+" + match[0], "−" + match[0], "-" + match[0]):
                        with self.subTest(section=key, figure=match[0], replacement=replacement):
                            changed = raw[:start + match.start()] + replacement + raw[start + match.end():]
                            self.assertFalse(self.stated(literal, changed + "\n" + literal, phrase), phrase)

    def test_independent_word_and_direction_changes_fail_locally(self):
        pins = self.pins()
        for section, old, new in (
            ("abstract", "five in-kind benefits", "six in-kind benefits"),
            ("intro", "five in-kind benefits", "six in-kind benefits"),
            ("benefits", "the five benefits", "the six benefits"),
            ("benefits", "draw five implicates", "draw six implicates"),
            ("published-run", "We add home internet and the five", "We add home internet and the six"),
            ("terms", "publishes the share of $0.2", "publishes the share of $0.3"),
            ("terms", "a separate Other share", "an included Other share"),
            ("abstract", "percent below", "percent above"),
            ("intro", "percent above them", "percent below them"),
            ("intro", "Ours exceed", "Ours fall below"),
            ("intro", "trail them", "exceed them"),
            ("intro", "the 80 percent", "the 90 percent"),
            ("intro", "2024 and 2025 pools", "2023 and 2025 pools"),
            ("intro", "thresholds rise by", "thresholds fall by"),
            ("main", "in 2025 we estimate", "in 2024 we estimate"),
            ("main", "Across the five", "Across the six"),
            ("main", "mortgage trail", "mortgage exceed"),
            ("main", "still fall short", "still exceed"),
            ("published-run", "thresholds exceed", "thresholds fall below"),
            ("published-run", "we lower", "we raise"),
            ("alternatives", "four documented exclusions", "three documented exclusions"),
            ("alternatives", "every threshold rises", "every threshold falls"),
            ("alternatives", "by 0.65", "by −0.65"),
            ("alternatives", "by 0.65", "by +0.65"),
            ("alternatives", "the 80 percent", "the 90 percent"),
            ("alternatives", "2024 and 2025 pools", "2023 and 2025 pools"),
            ("alternatives", "six thresholds fall", "six thresholds rise"),
            ("alternatives", "a shift above", "a shift below"),
            ("terms", "assistance exceeds", "assistance trails"),
            ("terms", "spending falls short", "spending exceeds"),
            ("discussion", "we lower", "we raise"),
            ("path", "percent below", "percent above"),
            ("path", "Thresholds then fall", "Thresholds then rise"),
            ("standard-errors", "each threshold rises", "each threshold falls"),
            ("standard-errors", "For most units", "For few units"),
            ("standard-errors", "2015Q1 and 2015Q2", "2015Q2 and 2015Q3"),
            ("standard-errors", "2019–2021 thresholds", "2019–2022 thresholds"),
            ("standard-errors", "index in every replicate", "index in one replicate"),
        ):
            with self.subTest(section=section, old=old):
                text = " ".join(self.sections[section].split())
                self.assertEqual(text.count(old), 1)
                changed = text.replace(old, new)
                self.assertFalse(all(self.stated(token, changed, phrase) for token, phrase in pins[section]))

    def test_benefits_and_separate_other_are_supported_by_receipts(self):
        method = self.inputs["replication"]["in_kind_methodology"]
        with patch.dict(method, components=method["components"][:-1]):
            with self.assertRaisesRegex(ValueError, "five benefits"):
                self.claims()
        with patch.dict(self.components["accountings"], other_separate="0.3 FCSUti"):
            with self.assertRaisesRegex(ValueError, "separate Other"):
                self.claims()

    def test_unsigned_magnitudes_require_the_stated_directions(self):
        main = self.figures["runs"][ii.MAIN_RUN]
        for result, key, sign, message in (
            (main["with_in_kind"], "gaps", 1, "below to above"),
            (main["with_in_kind"], "gaps", -1, "below to above"),
            (main["without_in_kind"], "effects", -1, "stated direction"),
        ):
            with self.subTest(key=key, sign=sign), patch.dict(result[key], dict.fromkeys(ii.CELLS, sign)):
                with self.assertRaisesRegex(ValueError, message):
                    self.claims()
        with patch.dict(main["with_in_kind"], mean=0.37):
            with self.assertRaisesRegex(ValueError, "trail"):
                self.claims()
        path = ii.path_figures(self.components, self.figures["published"])
        start = path["run", "fcsuti", "without_home_internet"]
        with patch.dict(start["gaps"], dict.fromkeys(ii.CELLS, -1)):
            with self.assertRaisesRegex(ValueError, "below to above"):
                path_claims(path)

    def test_most_units_and_fixed_factors_need_receipt_evidence(self):
        uncertainty = self.inputs["uncertainty"]
        changes = uncertainty["checks"]["half_sample_patterns"]["quarters_with_changes"]
        for quarter, record in changes.items():
            with self.subTest(quarter=quarter), patch.dict(record, share_keeping_pattern=0.5):
                with self.assertRaisesRegex(ValueError, "most units"):
                    self.claims()
        fixed = uncertainty["method"]["held_fixed"]
        with patch.dict(uncertainty["method"], held_fixed=[s for s in fixed if "FCSUti" not in s]):
            with self.assertRaisesRegex(ValueError, "held fixed"):
                self.claims()

    def test_changed_pair_moves_the_affected_windows(self):
        patterns = self.inputs["uncertainty"]["checks"]["half_sample_patterns"]
        changes = patterns["quarters_with_changes"].copy()
        changes["2018Q1"] = changes.pop("2017Q1")
        with patch.dict(patterns, quarters_with_changes=changes):
            pins = self.claims()["standard-errors"]
            self.assertIn("2017Q4 and 2018Q1", dict(pins)["2018Q1"])
            self.assertIn("2019–2022", dict(pins))
            self.assertNotIn("2019–2021", dict(pins))

    def test_body_figures_do_not_read_broad_runs(self):
        runs = {k: v for k, v in self.components["runs"].items() if k not in ("package", "fcsuti")}
        restricted = dict(self.components, runs=runs)
        figures = ii.replication_figures(restricted)
        self.assertEqual(self.claims(dict(self.inputs, components=restricted), figures), self.claims())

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
