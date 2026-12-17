"""Appendix C wording and receipt mutations without cloning the checkout."""

import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
try:
    from imputation_pins import check_imputation, rental_tests
finally:
    sys.path.pop(0)


class ImputationPinTests(unittest.TestCase):
    def setUp(self):
        paper = (ROOT / "paper/index.qmd").read_text()
        start = "# Appendix C: imputation models {#sec-imputation .unnumbered}"
        end = "# Data and code availability {#sec-availability .unnumbered}"
        self.text = " ".join(paper.split(start)[1].split(end)[0].split())
        folder = ROOT / "data/inkind"
        self.inputs = {
            "replication": json.loads((folder / "ce_inkind_replication_2019_2025.json").read_text()),
            "components": json.loads((folder / "ce_inkind_bls_components_2019_2025.json").read_text()),
        }
        self.rent = json.loads((ROOT / "data/rent_sensitivity/rent_model_sensitivity_2022.json").read_text())

    def pins(self, text, phrases=None):
        def has_number(phrase, *, text):
            if phrases is not None:
                phrases.append(phrase)
            return phrase in text

        def count_word(value):
            return {3: "three", 4: "four", 5: "five", 6: "six"}.get(value, str(value))

        return dict(check_imputation(self.inputs, self.rent, text, has_number, count_word))

    def test_each_pinned_phrase_is_required(self):
        phrases = []
        results = self.pins(self.text, phrases)
        self.assertEqual(len(results), 12)
        self.assertEqual([name for name, ok in results.items() if not ok], [])
        for phrase in phrases:
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.text)
                self.assertFalse(all(self.pins(self.text.replace(phrase, "…")).values()))

    def test_each_figure_and_direction_is_required(self):
        phrases = []
        self.assertTrue(all(self.pins(self.text, phrases).values()))
        for phrase in phrases:
            start = self.text.index(phrase)
            for match in re.finditer(r"\d+(?:[.,]\d+)*", phrase):
                for replacement in ("99999", "+" + match[0], "−" + match[0], "-" + match[0]):
                    with self.subTest(phrase=phrase, offset=match.start(), replacement=replacement):
                        changed = self.text[:start + match.start()] + replacement + self.text[start + match.end():]
                        self.assertFalse(all(self.pins(changed).values()))
        for old, new in (
            ("below 150 percent", "above 150 percent"),
            ("a positive benefit", "a negative benefit"),
            ("BLS also includes CE units", "BLS also excludes CE units"),
            ("We sum those values", "We average those values"),
            ("probability proportional to", "probability inversely proportional to"),
            ("We do not use these values", "We use these values"),
            ("rises 0.8 percent", "falls 0.8 percent"),
            ("falls 30 percent", "rises 30 percent"),
            ("falls 13 percent", "rises 13 percent"),
        ):
            with self.subTest(direction=old):
                self.assertFalse(all(self.pins(self.text.replace(old, new)).values()))

    def test_each_stated_value_is_bound_to_its_claim(self):
        for words in (
            "We draw five implicates", "the five recipients", "fewer than five donors",
            "For all four programs", "over an assumed 179 school days", "below 150 percent",
            "at 150 percent", "from the 2019 file", "2014–2017", "the 2018 CPS ASEC Bridge File",
            "2014 to 2019", "October 1, 2020", "six states whose WIC", "six more states",
            "12 states", "June and September 2020", "November 2020", "October 2022",
            "from April 2020", "mid-January 2021", "2023–2025", "first add them in our 2023 thresholds",
            "We add no WIC from reference year 2020", "our 2025 window", "we give these units none",
            "we give each imputed CE recipient", "No public source we found holds those amounts",
            "includes SNAP benefits", "money income excludes SNAP", "units other than the unit in the CE's sample",
            "If we applied BLS's rule state by state", "We have not estimated the main run's thresholds that way",
            "For reference year 2022", "10,809 per assisted renter", "25 to 75 percent", "0.8 percent",
            "6,159 renters", "3,120 report", "156 of those", "29 assisted renters",
            "30 percent", "16 percent", "13 percent", "10,809, we average five implicates",
        ):
            with self.subTest(words=words):
                self.assertEqual(self.text.count(words), 1)
                self.assertFalse(all(self.pins(self.text.replace(words, "…")).values()))

    def test_rental_tests_distinguish_draws_from_point_predictions(self):
        predictions = {"predicted_median", "predicted_mean", "levels_predicted"}
        tests = predictions | {"next_interview_rent"}
        self.assertEqual(rental_tests(self.rent), tests)
        self.assertTrue(self.pins(self.text)["rent sensitivities"])
        changed = self.text.replace("In three more tests", "In four more tests")
        self.assertFalse(self.pins(changed)["rent sensitivities"])
        variants = self.rent["variants"]
        for name in tests:
            with self.subTest(missing=name):
                self.rent["variants"] = {key: row for key, row in variants.items() if key != name}
                self.assertEqual(rental_tests(self.rent), tests - {name})
                self.assertFalse(self.pins(self.text)["rent sensitivities"])
        self.rent["variants"] = {**variants, "extra": variants["next_interview_rent"]}
        self.assertFalse(self.pins(self.text)["rent sensitivities"])

    def test_receipt_mutations(self):
        rep = self.inputs["replication"]
        method = rep["in_kind_methodology"]
        files = method["parameter_files_sha256"]
        diagnostics = rep["imputation_diagnostics"]
        published = self.inputs["components"]["bls"]["years"]
        with_wic = rep["results"]["2025"]
        rent = self.rent
        for record, field, replacement, label in (
            (rep["code_sha256"], "spm_calculator/ce_inkind.py", "0" * 64, "method constants"),
            (rep["code_sha256"], "spm_calculator/cps_asec.py", "0" * 64, "Census school lunch"),
            (rep["code_sha256"], "spm_calculator/ce_threshold.py", "0" * 64, "2025 WIC window"),
            (files, "census_wic_state_monthly_cost.csv", "0" * 64, "WIC food cost"),
            (files, "usda_wic_ebt_statewide.csv", "0" * 64, "WIC EBT dates"),
            (method, "components", method["components"][:-1], "programs"),
            (method, "components", ["unknown", *method["components"][1:]], "programs"),
            (method, "implicates", 4, "implicate"),
            (method, "parameter_draws", False, "implicate"),
            (method, "pmm_neighbors", 4, "implicate"),
            (method, "min_cell_donors", 6, "implicate"),
            (method, "ridge", 0, "method constants"),
            (method, "wic_ebt_all_states_from_reference_year", None, "broadband start"),
            (method, "broadband_first_reference_year", 2021, "broadband start"),
            (published["2024"]["band"]["pooled"], "broadband", 0, "broadband start"),
            (diagnostics["nslp"]["2018"], "value_source", "usda_formula", "Census school lunch"),
            (diagnostics["nslp"]["2019"], "value_source", "usda_formula", "Census school lunch"),
            (diagnostics["wic"]["2016"], "ce_mean_amount_per_unit", 0, "WIC years"),
            (diagnostics["wic"]["2020"], "ce_mean_amount_per_unit", 1, "WIC years"),
            (with_wic["sample_mean_in_kind_threshold_year_dollars"], "wic", 1, "2025 WIC window"),
            (with_wic["component_lift_percent"]["wic"], "renter", 1, "2025 WIC window"),
            (rep, "limitations", [], "programs"),
            (rep, "limitations", [], "school lunch EBT"),
            (rep, "limitations", [], "WIC food cost"),
            (rent, "part_period_bounds", [0.30, 0.75], "rent sensitivities"),
            (rent, "limitations", [], "rent sensitivities"),
            (rent["sample"], "part_period_assisted", 30, "rent sensitivities"),
            (rent["variants"]["predicted_mean"], "share_with_zero_benefit", None, "rent sensitivities"),
            (rent["variants"]["next_interview_rent"], "share_with_zero_benefit", 0.0, "rent sensitivities"),
            (rent["variants"]["base"], "share_with_zero_benefit", 0.0, "rent sensitivities"),
            (rent["variants"]["predicted_mean"], "percent_vs_base", -1, "rent sensitivities"),
        ):
            with self.subTest(field=field, pin=label):
                previous = record[field]
                self.assertNotEqual(previous, replacement)
                record[field] = replacement
                try:
                    failed = [name for name, ok in self.pins(self.text).items() if not ok]
                    self.assertTrue(any(name.startswith(label) for name in failed), failed)
                finally:
                    record[field] = previous
