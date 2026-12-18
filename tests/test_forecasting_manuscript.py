"""Mutation tests for the forecast paper. All edits are to private copies."""

import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from forecasting.scripts import check_manuscript as guard

SOURCE = (REPO / "forecasting/index.qmd").read_text()
BIB = (REPO / "forecasting/references.bib").read_text()


def supported_copy(text):
    """Isolate the paper's known drafting gaps from each mutation.

    Remove only the unsupported phrases on the input copy. Supply incoming
    links for the unused targets and let Quarto number the appendix. The
    production guard has no exemptions for these passages or IDs.
    """
    if not guard.MARKER.search(text):
        return text
    for phrase in (
        "projections of 2021 poverty adjusted the\n2019 thresholds",
        "rise 2.9 percent a year after\n2020, their average annual growth over the five years through 2020",
        "estimates for 2020 and 2021\nused the 2019 thresholds",
        "In September 2025,\nCensus reported that CPI-U growth from the 2023 thresholds",
        "at 12.4 percent", "through 2033", "from 2007 to 2021, 42 percent\nagainst 38 percent",
        "units with exactly two children", "two-bedroom", "October or November 2025",
        "for 2025Q4 represent a\nthird",
    ):
        text = text.replace(phrase, "…")
    text = text.replace("{#sec-reproducibility .unnumbered}", "{#sec-reproducibility}")
    for key in ("sec-intro", "sec-growth", "sec-rules", "sec-registered", "sec-rolling",
                "sec-discussion", "tbl-evaluation-levels"):
        if "{#" + key + "}" in text and "@" + key not in text:
            text += f"\nSee @{key}.\n"
    return re.sub(r"\[PENDING(?:-GEN)?:[^\[\]]*\]", "", text)


class ManuscriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = guard.claims(REPO)
        cls.copy = supported_copy(SOURCE)

    def check(self, text, allow=False):
        return guard.check_text(text, BIB, self.pins, allow)

    def reject(self, old, new, reason="expected once"):
        self.assertIn(old, self.copy)
        errors = self.check(self.copy.replace(old, new, 1))
        self.assertTrue(any(reason in error for error in errors), (old, new, errors))

    def test_all_sourced_claims_and_citations_pass(self):
        # A draft can have missing sources. Every computed phrase still
        # has to match on the untouched manuscript.
        errors = self.check(SOURCE, allow=True)
        self.assertFalse([e for e in errors if "unpinned" not in e
                          and not e.startswith(("unreferenced target", "unresolved reference"))])
        self.assertEqual(self.check(self.copy), [])

    def test_abstract_scope_and_inventory(self):
        self.reject("2.29 percent", "12.29 percent")
        self.reject("0.49 to 0.66", "0.66 to 0.49")
        self.reject("six overlapping", "twenty-six overlapping")
        self.reject("years cannot rank them.", "years cannot rank them. Also 2025 percent.", "unpinned")
        self.reject("abstract: |", "abstract: |\n  Other.\nabstract: |", "cannot read abstract")
        self.reject("abstract: |", "summary: |", "cannot read abstract")

    def test_each_contextual_pin_rejects_a_mutation(self):
        # Use the actual section slices, including the abstract and captions.
        with patch.object(guard, "check_section", wraps=guard.check_section) as check:
            self.assertEqual(guard.check_figures(self.copy, self.pins), [])
        for call in check.call_args_list:
            section, raw, first, phrases = call.args
            text = " ".join(raw.split())
            for phrase in phrases:
                with self.subTest(section=section, phrase=phrase):
                    altered, count = guard.TOKEN.subn("9999", phrase, count=1)
                    self.assertEqual(count, 1)
                    changed = text.replace(phrase, altered, 1)
                    errors = guard.check_section(section, changed, first, phrases)
                    self.assertTrue(any("expected once" in e and repr(phrase) in e for e in errors), errors)

    def test_unmatched_new_and_duplicate_tokens(self):
        for extra in ("2.29 percent", "a 2025 percent error", "2030 areas", "x301b", "six years",
                      "one year", "2022–2025", "9th", "0.49 to 0.66", r"\$1,252", "$400 and $900",
                      "$4.01$ percent", "[@creamer2025, 8 percent]"):
            with self.subTest(extra=extra):
                self.assertTrue(any("unpinned" in e for e in self.check(self.copy + "\n" + extra)))
        self.reject("only 33 to 39 percent", "only 33 to 39 percent and 33 to 39 percent", "unpinned")

    def test_code_table_comments_and_line_wrapping(self):
        extra = "\n\n~~~\n42 @bad\n~~~\n\n| 9001 |\n|---|\n| 33 |\n\n<!-- 18 @missing -->\n"
        self.assertEqual(self.check(self.copy.replace("annual growth run", "annual\n growth run")
                                    + extra + "Inline \x60123\x60."), [])
        self.reject("CPI-U rose 10.01", "CPI-U rose \x6010.01\x60")

    def test_phrase_cannot_move_to_a_different_section(self):
        phrase = "the threshold outgrew CPI-U by 11.61 points"
        self.assertIn(phrase, self.copy)
        moved = self.copy.replace(phrase, "the threshold outgrew CPI-U") + "\n" + phrase
        self.assertTrue(any("Why CPI-U falls short" in e and "expected once" in e for e in self.check(moved)))
        self.reject("## How it scored", "## How it scored\n\n## How it scored", "duplicate section")
        self.reject("## How it scored", "## Different", "missing section")

    def test_measurement_units_signs_counts_and_rounding(self):
        for old, new in (
            ("−0.04 percent", "0.04 percent"), ("0.42\npercent", "0.420\npercent"),
            ("15 of 18", "15 of 19"), ("16 of their 20", "17 of their 20"),
            ("Six target years", "Five target years"), ("six runs with home internet", "sixteen runs with home internet"),
            ("2.28 points", "2.28 percent"), ("11 to\n15", "11 to\n16"),
            ("0.38 to 2.28", "0.37 to 2.28"), ("0.46 percent", "0.45 percent"),
            ("0.33 to\n0.57", "0.31 to\n0.57"), ("0.49 percent, and the", "0.50 percent, and the"),
            ("2020Q2 through 2025Q1", "2020Q3 through 2025Q1"),
            ("January 13, 2026", "January 14, 2026"), ("aged 16", "aged 17"),
            (r"\$944.58", r"\$1,944.58"), ("341 areas", "3410 areas"),
            ("−0.14 percent", "+0.14 percent"), ("ten blocks", "ten-year blocks"),
        ):
            with self.subTest(old=old):
                self.reject(old, new)

    def test_swapped_neighbours_and_ordered_triples(self):
        for old, new in (
            ("4.10, 0.81 and 5.72", "0.81, 4.10 and 5.72"),
            ("0.69, 0.55 and 2.27", "0.55, 0.69 and 2.27"),
            ("0.57 of the 0.62", "0.62 of the 0.57"),
            ("2.29 and 1.65 percent", "1.65 and 2.29 percent"),
            (r"\$327, \$560 and \$393", r"\$560, \$327 and \$393"),
            (r"\$1,241 to \$1,252", r"\$1,252 to \$1,241"),
            (r"\$41,036.34 for owners with", r"\$41,036.34 for owners without"),
            (r"\$46,380 for owners without", r"\$46,380 for owners with"),
            (r"\$42,923 and \$54,735", r"\$54,735 and \$42,923"),
            ("composite prices by 2.02", "CPI-U by 2.02"),
            ("Without the in-kind benefits' terms", "Without rental assistance"),
        ):
            with self.subTest(old=old):
                self.reject(old, new)

    def test_markers_only(self):
        for marker in ("[NEEDS CITATION here]", "[PENDING-GEN: test]", "TODO"):
            draft = self.copy + "\n" + marker
            self.assertTrue(any("unresolved marker" in e for e in self.check(draft)))
            self.assertEqual(self.check(draft, allow=True), [])
            self.assertTrue(self.check(draft + " 49 percent", allow=True))
        self.assertIsNone(guard.MARKER.search("out-of-pocket spending"))

    def test_disallowed_phrases(self):
        for phrase in ("AS bls DOES", "Closest", "as close\nas possible"):
            self.assertTrue(any("prohibited" in e for e in self.check(self.copy + "\n" + phrase, True)))

    def test_citations_and_targets_both_directions(self):
        self.reject("@corinth2023", "@unknown2023", "unknown citation")
        self.reject("@tbl-rolling)", "@tbl-missing)", "unresolved reference")
        self.reject("@sec-scores", "@sec-missing", "unresolved reference")
        self.reject("@tbl-rolling)", "there)", "unreferenced target #tbl-rolling")
        self.reject("@sec-scores", "the main results", "unreferenced target #sec-scores")
        self.reject("{#sec-reproducibility}", "{#sec-reproducibility .unnumbered}", "unnumbered")
        self.reject("{#tbl-rolling}", "{#tbl-rolling}\n::: {#tbl-rolling}", "duplicate target")
        self.assertTrue(guard.check_references(self.copy, BIB.replace("{corinth2023,", "{other,")))


class GeneratedArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.outputs = guard.regenerate(REPO)
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        for key in cls.outputs:
            if (REPO / key).exists():
                path = cls.root / key
                path.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(REPO / key, path)

    def test_all_includes_and_json_match(self):
        self.assertEqual(guard.check_artifacts(REPO, SOURCE, self.outputs), [])
        self.assertEqual(guard.check_artifacts(self.root, SOURCE, self.outputs), [])

    def test_missing_and_unknown_includes(self):
        for replacement, reason in (("tables/unwritten.md", "no table generator"),
                                    ("tables/nowcast.md", "expected tables/backtest.md"),
                                    ("../tables/backtest.md", "no table generator")):
            changed = SOURCE.replace("tables/backtest.md", replacement)
            self.assertTrue(any(reason in e for e in guard.check_artifacts(self.root, changed, self.outputs)))

    def test_every_included_table_and_json_is_checked_without_repair(self):
        names = ["forecasting/" + name for name in guard.INCLUDE.findall(SOURCE)]
        for key in names + list(guard.JSON_OUTPUTS):
            with self.subTest(path=key):
                path = self.root / key
                original = path.read_bytes()
                try:
                    path.write_bytes(original + b" ")
                    errors = guard.check_artifacts(self.root, SOURCE, self.outputs)
                    self.assertTrue(any(key in e for e in errors))
                    self.assertEqual(path.read_bytes(), original + b" ")
                finally:
                    path.write_bytes(original)

    def test_claims_follow_values_even_after_an_artifact_is_rebuilt(self):
        for key in ("data/current/rolling_forecast_2026_09_09.json", "data/current/ce_replication_2019_2025.json",
                    "data/threshold_series.json", "data/nowcast_2025.json", "data/bls_2025_thresholds.json",
                    "data/COMMITMENT-MANIFEST.txt", "data/census_wp2026_17_rates.json",
                    "forecasting/data/release_dates.json"):
            path = self.root / key
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(REPO / key, path)
        (self.root / "forecasting/data/pce").symlink_to(REPO / "forecasting/data/pce", target_is_directory=True)
        source = supported_copy(SOURCE)
        self.assertEqual(guard.check_figures(source, guard.claims(self.root)), [])
        for key, fields, new, phrase in (
            ("forecasting/data/text_figures.json", "renter_growth_2024_2025.rental_assistance_points",
             100, "rental assistance alone"),
            ("forecasting/data/rule_scores_2020_2025.json",
             "runs.package.stages.without_home_internet.mean_absolute_error_2020_2024_percent",
             0.38, "summary-based run without"),
            ("forecasting/data/pce_rule_scores_2006_2025.json",
             "rules.pce.periods.2006–2019.mean_absolute_error_percent", 100, "Over 2006"),
            ("data/evaluation_2025.json", "rules.Amended nowcast (50/50 blend, committed).mae",
             1, "registered blend fell short"),
        ):
            with self.subTest(path=key):
                path = self.root / key
                original = path.read_text()
                try:
                    changed = entry = json.loads(original)
                    *keys, field = fields.split(".")
                    for name in keys:
                        entry = entry[name]
                    entry[field] = new
                    path.write_text(json.dumps(changed))
                    errors = guard.check_figures(source, guard.claims(self.root))
                    self.assertTrue(any(phrase in e for e in errors), errors)
                finally:
                    path.write_text(original)
        for key, reason in (("release_dates.json", "CE release did not precede"),
                            ("rule_scores_2020_2025.json", "two largest annual misses")):
            path = self.root / "forecasting/data" / key
            original = path.read_text()
            try:
                changed = json.loads(original)
                if key == "release_dates.json":
                    changed["current_method"][0]["ce_release"]["date"] = "2021-02-01"
                else:
                    changed["rules"]["fcsuti_cpi"]["annual_mean_absolute_error_percent"]["2020"] = 99
                path.write_text(json.dumps(changed))
                with self.assertRaisesRegex(ValueError, reason):
                    guard.claims(self.root)
            finally:
                path.write_text(original)
        for name, old, new, phrase in (("inkind_accounting", "11.61", "41.16", "threshold outgrew"),
                                       ("backtest", "0.41%", "0.99%", "replication growth missed")):
            path = self.root / "forecasting/tables" / (name + ".md")
            original = path.read_text()
            try:
                path.write_text(original.replace(old, new))
                errors = guard.check_figures(source, guard.claims(self.root))
                self.assertTrue(any(phrase in e for e in errors), errors)
            finally:
                path.write_text(original)


if __name__ == "__main__":
    unittest.main()
