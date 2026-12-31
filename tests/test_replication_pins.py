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
        counts = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}
        return article_claims(inputs or self.inputs, figures or self.figures, self.errors, counts.__getitem__)

    def pins(self):
        pins = self.claims()
        pins["path"].extend(path_claims(ii.path_figures(self.components, self.figures["published"])))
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
            ("intro", "when we then add the imputed", "when we then remove the imputed"),
            ("intro", "2019 through 2025", "2020 through 2025"),
            ("intro", "2019 through 2025", "2019 through 2024"),
            ("intro", "In three places", "In two places"),
            ("intro", "Since April 2023", "Since April 2024"),
            ("intro", "Since April 2023", "Since May 2023"),
            ("intro", "We impute four of them", "We impute five of them"),
            ("intro", "four spending exclusions", "three spending exclusions"),
            ("main", "When we add the imputed", "When we remove the imputed"),
            ("main", "from their out-of-pocket levels", "from BLS's levels"),
            ("main", "owners with a mortgage trail", "owners without a mortgage trail"),
            ("main", "For owners without mortgages", "For owners with mortgages"),
            ("main", "Our renter thresholds", "Our owner thresholds"),
            ("published-run", "Without home internet or the benefits", "With home internet and the benefits"),
            ("published-run", "in three ways", "in four ways"),
            ("published-run", "From 2023Q2", "From 2023Q3"),
            ("published-run", "with home internet and the benefits included", "without home internet or the benefits"),
            ("published-run", "remove cross-tenure items", "retain cross-tenure items"),
            ("published-run", "keep shelter and utilities", "exclude shelter and utilities"),
            ("published-run", "sample with rent-free units", "sample without rent-free units"),
            ("published-run", "count UCC 190904 at full value", "count UCC 190904 at half value"),
            ("terms", "BLS publishes two internet rows", "BLS publishes three internet rows"),
            ("terms", "For renters, we estimate a rental", "For owners, we estimate a rental"),
            ("terms", "raised BLS's rental", "lowered BLS's rental"),
            ("terms", "in 2024 and 2025", "in 2023 and 2025"),
            ("terms", "in 2024 and 2025", "in 2024 and 2026"),
            ("standard-errors", "With the benefits, we estimate", "Without the benefits, we estimate"),
            ("standard-errors", "times the standard error of that rise", "times the standard error of the level"),
            ("path", "count 190904 at full value", "count 190904 at half value"),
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
            ("alternatives", "a shift of more than", "a shift of less than"),
            ("alternatives", "in either direction", "in one direction"),
            ("alternatives", "largest absolute shift", "largest shift"),
            ("alternatives", "largest absolute gap", "largest gap"),
            ("alternatives", "in absolute value", "in signed value"),
            ("alternatives", "except where they mark", "including where they mark"),
            ("alternatives", "published-definitions run's rise", "published-definitions run's fall"),
            ("alternatives", "In the main run and the published-definitions run", "In the main run only"),
            ("alternatives", ", which omits some of what Garner and Munoz count as apparel. When", ". When"),
            ("alternatives", "drop records whose property", "keep records whose property"),
            ("terms", "assistance term of +1.34", "assistance term of −1.34"),
            ("terms", "clothing terms range from −0.88", "clothing terms range from +0.88"),
            ("terms", "school lunch terms from −0.41", "school lunch terms from 0.41"),
            ("terms", "Our clothing terms", "Our clothing spending"),
            ("terms", "a rental assistance term", "rental assistance"),
            ("terms", "our school lunch terms", "our school lunch values"),
            ("terms", "trail BLS's in every year", "exceed BLS's in every year"),
            ("discussion", "we lower", "we raise"),
            ("path", "percent below", "percent above"),
            ("path", "Thresholds then fall", "Thresholds then rise"),
            ("path", "From there, we give each stage's effect as a percent of the stage before.",
             "At each remaining stage, we remove spending."),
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

    def test_introduction_cannot_swap_the_runs_mean_absolute_deviations(self):
        text = " ".join(self.sections["intro"].split())
        swap = {"0.80": "1.29", "1.29": "0.80"}
        changed, count = re.subn(r"0\.80|1\.29", lambda m: swap[m[0]], text)
        self.assertEqual(count, 2)
        ties = [(token, phrase) for token, phrase in self.claims()["intro"] if token in swap]
        self.assertCountEqual([token for token, _ in ties], swap.keys())
        for token, phrase in ties:
            self.assertIn(token, changed)
            self.assertFalse(self.stated(token, changed, phrase))

    def test_definition_counts_and_dates_need_their_receipt_evidence(self):
        original = self.components["limitations"]
        for old, new in (
            ("in three ways:", "in two ways:"),
            ("restaurant alcohol from 2023Q2", "restaurant alcohol from 2023Q3"),
            ("From 2023Q2 the Interview", "From 2023Q1 the Interview"),
            ("the main run counts renters' utilities", "the main run excludes renters' utilities"),
            ("takes clothing from FMLI's apparel summary", "does not use the apparel summary"),
        ):
            changed = [line.replace(old, new) for line in original]
            with self.subTest(old=old), patch.dict(self.components, limitations=changed):
                self.assertNotEqual(changed, original)
                with self.assertRaises(ValueError):
                    self.claims()
        checks = self.components["bls"]["years"]["2025"]["checks"]
        with patch.dict(checks, internet_row="internet_oop_row"):
            with self.assertRaisesRegex(ValueError, "internet rows"):
                self.claims()

    def test_bls_rent_must_rise_in_each_of_the_last_two_years(self):
        years = self.components["bls"]["years"]
        for prior, year in (("2023", "2024"), ("2024", "2025")):
            before = years[prior]["band"]["by_tenure"]["renter"]["rental_assistance"]
            current = years[year]["band"]["by_tenure"]["renter"]
            for amount in (before, before - 1):
                with self.subTest(year=year, amount=amount), patch.dict(current, rental_assistance=amount):
                    with self.assertRaisesRegex(ValueError, "rise in both"):
                        self.claims()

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
        for field in ("largest_unit_gap_dollars", "largest_other_apparel_gap_dollars"):
            with self.subTest(apparel=field), patch.dict(item["apparel"], {field: 0.0051}):
                with self.assertRaisesRegex(ValueError, "MTBI reproduces FMLI's apparel"):
                    ii.method_claims(self.components)
