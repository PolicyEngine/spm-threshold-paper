"""Check the seven article tables independently against raw receipt cells."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from statistics import mean

REPO = Path(__file__).resolve().parents[1]
DATA = REPO / "data/inkind"
sys.path.insert(0, str(REPO / "scripts"))
try:
    import replication_text as text
    from build_replication_tables import span as format_span
finally:
    sys.path.pop(0)

YEARS = tuple(map(str, range(2019, 2026)))
TENURES = ("owner_with_mortgage", "owner_without_mortgage", "renter")
LABELS = [text.TENURE_LABELS[t] for t in TENURES]
CELLS = [(y, t) for y in YEARS for t in TENURES]
STAGES = ("without_home_internet", "without_in_kind", "with_in_kind")


def span(values, suffix="%"):
    return " to ".join(
        ("0.00" if round(value, 2) == 0 else f"{value:+.2f}") + suffix
        for value in (min(values), max(values))
    )


def summary(gaps):
    return [span(gaps), f"{mean(map(abs, gaps)):.2f}%", f"{sum(g > 0 for g in gaps)} of {len(gaps)}"]


class ReplicationTableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        subprocess.run(
            [sys.executable, "-B", "scripts/build_replication_tables.py", "--output-root", temp.name],
            cwd=REPO, check=True,
        )
        cls.tables = Path(temp.name) / "paper/tables"
        c = json.loads((DATA / "ce_inkind_bls_components_2019_2025.json").read_text())
        cls.bls = {(y, t): c["bls"]["years"][y]["published_thresholds"][t] for y, t in CELLS}
        cls.runs = {name: run["years"] for name, run in c["runs"].items()}
        cls.item = c["item_level"]
        cls.main = cls.runs["fcsuti_item_level"]
        cls.definition = cls.runs["fcsuti_bls_definition"]

    def rows(self, name, headers):
        lines = (self.tables / (name + ".md")).read_text().splitlines()
        self.assertEqual(lines[0], "| " + " | ".join(headers) + " |")
        return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:]]

    def gap(self, value, y, t):
        return 100 * (value / self.bls[y, t] - 1)

    def test_documented_rules_sources_and_alternative_coverage(self):
        rows = self.rows("documented", text.TABLE1_COLUMNS)
        keys = ("rule", "main", "class", "source", "alternative")
        self.assertEqual(rows, [[r[k] for k in keys] for r in text.TABLE1_ROWS])
        self.assertEqual(
            (self.tables / "documented.md").read_text().splitlines()[1],
            "|:------------------|:----------------------|:----------------|:----------------------|:----------------------|",
        )
        covered = [key for r in text.TABLE1_ROWS for key in r["alternatives"]]
        self.assertEqual(len(set(covered)), len(covered))
        self.assertCountEqual(covered, [a["key"] for a in text.ALTERNATIVES])

    def alternatives(self):
        return self.rows("alternatives", [
            "Alternative", "Cells", "Changed run's gaps", "Mean absolute deviation", "Above BLS", "Shift, points",
        ])

    def test_apparel_and_property_labels_identify_the_variants(self):
        rules = {row[0]: row[-1] for row in self.rows("documented", text.TABLE1_COLUMNS)}
        self.assertIn("Every grouped apparel code the summary omits, with men's suits from 2021Q2", rules["Clothing"])
        prop = "Property codes ignored, except for rent-free units' own homes"
        self.assertEqual(rules["Primary residence"], prop)
        self.assertEqual(rules["WIC from reference year 2020"], "Not tested on the main run")
        labels = {spec["key"]: row[0] for row, spec in zip(self.alternatives(), text.ALTERNATIVES)}
        grouped = "Clothing: every grouped apparel code, with men's suits from 2021Q2"
        self.assertEqual(labels["leave_one_out", "apparel_groupings"], grouped)
        self.assertEqual(labels["definition_run_apparel", "apparel_groupings"], grouped + ", published-definitions run")
        self.assertEqual(labels["leave_one_out", "current_residence_off"], prop)
        self.assertEqual(labels["leave_one_out", "unresolved_property_dropped"], "Unresolved property references excluded")

    def test_span_preserves_mixed_sign_bounds_and_omits_zero_signs(self):
        self.assertEqual(format_span([-0.0004, 0.0045], "", collapse=True), "0.00 to 0.00")
        self.assertEqual(format_span([-1e-14, 0.75], ""), "0.00 to +0.75")
        self.assertEqual(format_span([0.0, 0.001], collapse=True), "0.00%")
        self.assertEqual(format_span([-0.123, -0.119], collapse=True), "-0.12%")
        terms = self.rows("gap_terms", ["Term", *LABELS])
        broadband = next(row for row in terms if row[0] == "Broadband subsidies")
        self.assertEqual(broadband[2], "0.00 to 0.00")
        rent_free = next(row for row in self.alternatives() if row[0] == "Rent-free units in the band only")
        self.assertEqual(rent_free[-1], "0.00 to +0.75")

    def test_alternatives_use_bls_points_and_the_named_base_and_cells(self):
        rows = self.alternatives()
        self.assertEqual(len(rows), len(text.ALTERNATIVES))
        for row, spec in zip(rows, text.ALTERNATIVES):
            kind, name = spec["key"]
            with self.subTest(kind=kind, name=name):
                base = self.main
                if kind == "definition_run_apparel":
                    base = self.definition
                    changed = self.item[kind]["variants"][name]["years"]
                elif kind == "run":
                    changed = self.runs[name]
                else:
                    changed = self.item["leave_one_out"][name]["years"]
                cells = CELLS[-6:] if name == "food_all_quarters" else CELLS
                gaps, shifts = [], []
                for y, t in cells:
                    level = changed[y]["with_in_kind"]
                    value = level["thresholds"][t] if kind == "run" else level[t]
                    gaps.append(self.gap(value, y, t))
                    shifts.append(gaps[-1] - self.gap(base[y]["with_in_kind"]["thresholds"][t], y, t))
                scope = "2024-2025 (6)" if len(cells) == 6 else "All 21"
                shift = span(shifts, "")
                if name == "no_property_code_cross_tenure":
                    self.assertTrue(all(changed[y]["records_tagged_unlike_main"] == 0 for y in YEARS))
                    self.assertLess(max(map(abs, shifts)), 1e-9)
                    shift = "Moves no record"
                self.assertEqual(row, [spec["label"], scope, *summary(gaps), shift])

    def test_levels_and_definitions_by_year_and_tenure(self):
        levels = self.rows("main_levels", [
            "Year", "Tenure", "Ours", "BLS", "Out-of-pocket", "With home internet", "With both",
        ])
        comparison = self.rows("definitions_comparison", ["Year", *LABELS])
        expected, pairs = [], []
        for y in YEARS:
            pair = [y]
            for t in TENURES:
                ours = mean(d[t] for d in self.main[y]["with_in_kind"]["thresholds_by_implicate"])
                gaps = [self.gap(self.main[y][s]["thresholds"][t], y, t) for s in STAGES]
                defined = self.gap(self.definition[y]["with_in_kind"]["thresholds"][t], y, t)
                expected.append([y, text.TENURE_LABELS[t], f"${ours:,.0f}", f"${self.bls[y, t]:,.0f}",
                                 *(f"{g:+.2f}%" for g in gaps)])
                pair.append(f"{defined:+.2f}% / {gaps[-1]:+.2f}%")
            pairs.append(pair)
        self.assertEqual(levels, expected)
        self.assertEqual(comparison, pairs)

    def test_path_effects_use_previous_stage(self):
        rows = self.rows("path", [
            "Stage", "Gaps", "Mean absolute deviation", "Above BLS", "Effect, percent of the stage before",
        ])
        expected, previous = [], None
        for label, key in text.PATH_ROWS:
            if key[0] == "run":
                levels = [self.runs[key[1]][y][key[2]]["thresholds"][t] for y, t in CELLS]
            else:
                levels = [self.item["cumulative"]["years"][y][key[1]]["with_in_kind"][t] for y, t in CELLS]
            gaps = [self.gap(v, y, t) for v, (y, t) in zip(levels, CELLS)]
            effect = "-" if previous is None else span([100 * (v / p - 1) for v, p in zip(levels, previous)])
            expected.append([label, *summary(gaps), effect])
            previous = levels
        self.assertEqual(rows, expected)

    def test_gap_terms_and_total_use_separate_other(self):
        rows = self.rows("gap_terms", ["Term", *LABELS])
        self.assertEqual([r[0] for r in rows], [label for label, _ in text.TERM_ROWS] + ["Total gap"])
        for col, t in enumerate(TENURES, 1):
            cells = [self.main[y]["level_gap_percent_of_bls"]["other_separate"][t] for y in YEARS]
            for row, (_, names) in zip(rows, text.TERM_ROWS):
                values = [sum(c["terms"][name] for name in names) for c in cells]
                expected = span(values, "")
                if f"{min(values):+.2f}" == f"{max(values):+.2f}":
                    expected = expected.split(" to ")[0]
                self.assertEqual(row[col], expected)
            self.assertEqual(rows[-1][col], span([c["total"] for c in cells], ""))

    def test_standard_errors_use_item_run_by_year_and_tenure(self):
        rows = self.rows("standard_errors", [
            "Year", "Tenure", "Without benefits", "With benefits", "BLS", "Ratio to BLS", "Benefits' lift",
        ])
        u = json.loads((DATA / "ce_replicate_uncertainty_2019_2025.json").read_text())
        expected = []
        for y, t in CELLS:
            r = u["runs"]["fcsuti_item_level"]["years"][y]
            before, after = (r[s][t]["standard_error"] for s in STAGES[1:])
            bls = r["bls"]["standard_errors"][t]
            lift = r["in_kind_lift_percent"][t]
            expected.append([
                y, text.TENURE_LABELS[t], f"${before:,.0f}", f"${after:,.0f}", f"${bls:,.0f}",
                f"{after/bls:.2f}", f"{lift['estimate']:.2f}% ({lift['standard_error']:.2f})",
            ])
        self.assertEqual(rows, expected)

    def test_gap_sum_and_published_base_are_independent_checks(self):
        from test_inkind_inputs import INKIND

        c = json.loads((DATA / INKIND.COMPONENTS).read_text())
        row = c["runs"][INKIND.MAIN_RUN]["years"]["2020"]["level_gap_percent_of_bls"]["other_separate"]["renter"]
        row["terms"]["shelter"] += 1e-8
        with self.assertRaisesRegex(ValueError, "gap term sum"):
            INKIND.replication_figures(c)
        row["total"] += 1e-8
        with self.assertRaisesRegex(ValueError, "total gap"):
            INKIND.replication_figures(c)

    def test_alternative_keys_must_be_in_one_rule_exactly_once(self):
        from test_inkind_inputs import INKIND
        from unittest.mock import patch

        component = {"item_level": {}, "runs": {}}
        row = next(r for r in text.TABLE1_ROWS if r["alternatives"])
        for keys in ([], row["alternatives"] * 2, [("run", "unknown")]):
            with self.subTest(keys=keys), patch.dict(row, alternatives=keys):
                with self.assertRaisesRegex(ValueError, "Table 1 alternative coverage"):
                    INKIND.switch_figures(component, {})
