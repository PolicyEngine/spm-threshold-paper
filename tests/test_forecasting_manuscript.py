"""Mutation tests for the forecast paper. All edits are to private copies."""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from functools import cache
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from forecasting.scripts import build_text_figures, check_manuscript as guard, manuscript_claims

SOURCE = (REPO / "forecasting/index.qmd").read_text()
BIB = (REPO / "forecasting/references.bib").read_text()
CITED_DOC = json.loads((REPO / "forecasting/data/cited_figures.json").read_bytes())
CITED = guard.cited_figures(CITED_DOC, BIB)


class ManuscriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pins = guard.claims(REPO)
        # Most edits affect a single section. Reuse the scan only when the
        # entire text, heading, starting line and every pin are unchanged.
        scan = cache(guard.check_section)

        def check_section(section, raw, first_line, phrases):
            return scan(section, raw, first_line, tuple(phrases)).copy()

        cls.enterClassContext(patch.object(guard, "check_section", check_section))

    def check(self, text, allow=False):
        return guard.check_text(text, BIB, self.pins, CITED, allow)

    def reject(self, old, new, reason="expected once"):
        # Mutations in the prose should survive changes in line wrapping.
        pattern = r"\s+".join(map(re.escape, old.split()))
        changed, count = re.subn(pattern, lambda _: new, SOURCE, count=1)
        self.assertEqual(count, 1, old)
        errors = self.check(changed)
        self.assertTrue(any(reason in error for error in errors), (old, new, errors))

    def test_all_sourced_claims_and_citations_pass(self):
        self.assertEqual(self.check(SOURCE), [])

    def test_cited_phrases_are_unique_and_section_specific(self):
        self.reject("rise 2.9", "rise 2.8")
        phrase = "2024 SPM poverty rate at 12.4 percent"
        self.reject(phrase, f"{phrase} and {phrase}", "expected once, found 2")
        moved = SOURCE.replace(phrase, "") + f"\n\n{phrase} [@creamer2025]."
        self.assertIn(f"Introduction: expected once, found 0: {phrase!r}", self.check(moved))
        entry = dict(CITED_DOC["figures"][0], section="Missing heading")
        cited = guard.cited_figures(dict(CITED_DOC, figures=[entry, *CITED_DOC["figures"][1:]]), BIB)
        self.assertIn("missing section Missing heading", guard.check_figures(SOURCE, self.pins, cited))

    def test_citations_must_be_in_the_same_paragraph(self):
        self.reject("[@wheaton2021]", "", "missing @wheaton2021 in paragraph")
        for separator in ("\n  \n", "\r\n \r\n"):
            with self.subTest(separator=separator):
                self.reject("[@wheaton2021]", separator + "[@wheaton2021]", "missing @wheaton2021 in paragraph")
        self.reject("[@wheaton2021]", "<!-- @wheaton2021 -->", "missing @wheaton2021 in paragraph")
        # Both required keys matter. The second is cited twice in this paragraph.
        self.reject("@blsce2025shutdown;", "", "missing @blsce2025shutdown in paragraph")
        once = SOURCE.replace("; @blscepumd2025]", "]", 1)
        self.assertNotEqual(once, SOURCE)
        self.assertEqual(self.check(once), [])
        errors = self.check(once.replace("[@blscepumd2025]", ""))
        self.assertTrue(any("missing @blscepumd2025 in paragraph" in e for e in errors), errors)

    def test_cited_figure_record_validation(self):
        first = CITED_DOC["figures"][0]

        def reject(entry, reason):
            document = dict(CITED_DOC, figures=[entry, *CITED_DOC["figures"][1:]])
            with self.assertRaisesRegex(ValueError, reason):
                guard.cited_figures(document, BIB)

        for field in ("section", "phrase", "citations", "locator", "url", "quote", "checked"):
            with self.subTest(field=field):
                reject({k: v for k, v in first.items() if k != field}, field)
                reject(dict(first, **{field: 1}), field)
        reject(dict(first, citations=[False]), "citations")
        reject(dict(first, citations=["unknown2023"]), "unknown citation @unknown2023")
        reject(dict(first, checked="2026-02-29"), "checked date")
        reject(dict(first, url="http://example.org"), "https URL")
        reject(dict(first, url="https://"), "https URL")
        reject(dict(first, phrase=CITED_DOC["figures"][-1]["phrase"]), "duplicate phrase")

    def test_composite_gap_rounds_outward(self):
        bound = manuscript_claims.composite_gap_bound([-0.66277843, 0.41])
        self.assertGreater(bound, 0.66277843)
        self.assertEqual(str(bound), "0.67")
        self.assertEqual(str(manuscript_claims.composite_gap_bound([0.14])), "0.14")
        self.reject("0.67 points a year", "0.66 points a year")
        self.reject("comes in three stages", "comes in two stages")

    def test_abstract_scope_and_inventory(self):
        self.reject("2.29 percent", "12.29 percent")
        self.reject("0.49 to 0.66", "0.66 to 0.49")
        self.reject("six overlapping", "twenty-six overlapping")
        self.reject("rank the replication runs.", "rank the replication runs. Also 2025 percent.", "unpinned")
        self.reject("abstract: |", "abstract: |\n  Other.\nabstract: |", "cannot read abstract")
        self.reject("abstract: |", "summary: |", "cannot read abstract")

    def test_each_contextual_pin_rejects_a_mutation(self):
        # Use the actual section slices, including the abstract and captions.
        with patch.object(guard, "check_section", wraps=guard.check_section) as check:
            self.assertEqual(guard.check_figures(SOURCE, self.pins, CITED), [])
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
                self.assertTrue(any("unpinned" in e for e in self.check(SOURCE + "\n" + extra)))
        self.reject("33 to 39 percent", "33 to 39 percent and 33 to 39 percent", "unpinned")

    def test_code_table_comments_and_line_wrapping(self):
        extra = "\n\n~~~\n42 @bad\n~~~\n\n| 9001 |\n|---|\n| 33 |\n\n<!-- 18 @missing -->\n"
        self.assertEqual(self.check(SOURCE.replace("annual growth from", "annual\n growth from")
                                    + extra + "Inline \x60123\x60."), [])
        self.reject("CPI-U rose 10.01", "CPI-U rose \x6010.01\x60")

    def test_phrase_cannot_move_to_a_different_section(self):
        phrase = "the threshold outgrew CPI-U by 11.61 points"
        self.assertIn(phrase, SOURCE)
        moved = SOURCE.replace(phrase, "the threshold outgrew CPI-U") + "\n" + phrase
        self.assertTrue(any("Why CPI-U falls short" in e and "expected once" in e for e in self.check(moved)))
        self.reject("## How it scored", "## How it scored\n\n## How it scored", "duplicate section")
        self.reject("## How it scored", "## Different", "missing section")

    def test_measurement_units_signs_counts_and_rounding(self):
        for old, new in (
            ("−0.04 percent", "0.04 percent"), ("0.42 percent", "0.420 percent"),
            ("15 of 18", "15 of 19"), ("16 of their 20", "17 of their 20"),
            ("six target years", "five target years"), ("six combinations of run and stage", "sixteen combinations of run and stage"),
            ("2.28 points", "2.28 percent"), ("11 to 15", "11 to 16"),
            ("0.38 to 2.28", "0.37 to 2.28"), ("0.46 percent", "0.45 percent"),
            ("0.33 to 0.57", "0.31 to 0.57"), ("best, at 0.49 percent", "best, at 0.50 percent"),
            ("2020Q2 through 2025Q1", "2020Q3 through 2025Q1"),
            ("January 13, 2026", "January 14, 2026"), ("aged 16", "aged 17"),
            (r"\$944.58", r"\$1,944.58"), ("341 areas", "3410 areas"),
            ("−0.14 percent", "+0.14 percent"), ("ten blocks", "ten-year blocks"),
            ("nine combinations", "six combinations"), ("five imputations", "four imputations"),
            ("349 modeled areas", "341 modeled areas"), ("2029 through 2035", "2030 through 2035"),
            ("34 to 39 percent", "33 to 39 percent"), ("61 to 66 percent", "61 to 67 percent"),
            ("the same 0.74 and 1.20", "the same 0.74 and 1.21"),
            ("2023 through 2025", "2023 and 2025"), ("six behind our price rules", "five behind our price rules"),
        ):
            with self.subTest(old=old):
                self.reject(old, new)

    def test_swapped_neighbours_and_ordered_triples(self):
        for old, new in (
            ("4.10, 0.81 and 5.72", "0.81, 4.10 and 5.72"),
            ("thresholds by 0.69 percent for owners with mortgages, 0.55",
             "thresholds by 0.55 percent for owners with mortgages, 0.69"),
            ("0.62 points less than with them. Without rental assistance alone, it grows 0.57",
             "0.57 points less than with them. Without rental assistance alone, it grows 0.62"),
            ("2.29 and 1.65 percent", "1.65 and 2.29 percent"),
            (r"\$327, \$560 and \$393", r"\$560, \$327 and \$393"),
            (r"\$1,241 to \$1,252", r"\$1,252 to \$1,241"),
            (r"\$41,036.34 for owners with", r"\$41,036.34 for owners without"),
            (r"\$46,380 for owners without", r"\$46,380 for owners with"),
            (r"\$42,923 and \$54,735", r"\$54,735 and \$42,923"),
            ("composite prices by 2.02", "CPI-U by 2.02"),
            ("without the in-kind benefits' terms", "without rental assistance"),
        ):
            with self.subTest(old=old):
                self.reject(old, new)

    def test_markers_only(self):
        for marker in ("[NEEDS CITATION here]", "[PENDING-GEN: test]", "TODO"):
            draft = SOURCE + "\n" + marker
            self.assertTrue(any("unresolved marker" in e for e in self.check(draft)))
            self.assertEqual(self.check(draft, allow=True), [])
            self.assertTrue(self.check(draft + " 49 percent", allow=True))
        self.assertIsNone(guard.MARKER.search("out-of-pocket spending"))

    def test_disallowed_phrases(self):
        for phrase in ("AS bls DOES", "Closest", "as close\nas possible"):
            self.assertTrue(any("prohibited" in e for e in self.check(SOURCE + "\n" + phrase, True)))

    def test_citations_and_targets_both_directions(self):
        self.reject("@corinth2023", "@unknown2023", "unknown citation")
        self.reject("@tbl-rolling)", "@tbl-missing)", "unresolved reference")
        self.reject("@sec-scores", "@sec-missing", "unresolved reference")
        # The appendix now supplies a second reference to each table.
        self.assertIn("unreferenced target #tbl-rolling", self.check(
            SOURCE.replace("@tbl-rolling)", "there)").replace("@tbl-rolling,", "there,")
        ))
        self.assertIn("unreferenced target #sec-scores", self.check(SOURCE.replace("@sec-scores", "the main results")))
        self.reject("{#sec-growth}", "{#sec-growth .unnumbered}", "unnumbered")
        self.reject("{#tbl-rolling}", "{#tbl-rolling}\n::: {#tbl-rolling}", "duplicate target")
        self.assertTrue(guard.check_references(SOURCE, BIB.replace("{corinth2023,", "{other,")))


class GeneratedArtifactTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The strict subprocess independently regenerates and verifies every
        # included table and JSON. Reuse those verified bytes for mutations.
        paths = [f"forecasting/tables/{name}.md" for name in guard.TABLES.values()]
        cls.outputs = {key: (REPO / key).read_bytes() for key in [*paths, *guard.JSON_OUTPUTS]}
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        for key, content in cls.outputs.items():
            path = cls.root / key
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(content)
        for key in ("data/current/rolling_forecast_2026_09_09.json", "data/current/ce_replication_2019_2025.json",
                    "data/threshold_series.json", "data/nowcast_2025.json", "data/bls_2025_thresholds.json",
                    "data/COMMITMENT-MANIFEST.txt", "data/census_wp2026_17_rates.json", "data/bls_cpi_series.json",
                    "data/inkind/ce_replicate_uncertainty_2019_2025.json", "forecasting/data/release_dates.json",
                    "data/spm_thresholds_current_2026-09-04.xlsx",
                    "data/inkind/ce_inkind_bls_components_2019_2025.json"):
            path = cls.root / key
            path.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(REPO / key, path)
        (cls.root / "forecasting/data/pce").symlink_to(REPO / "forecasting/data/pce", target_is_directory=True)
        cls.enterClassContext(patch.object(manuscript_claims, "json", loads=cache(json.loads)))

    def test_strict_guard_on_committed_manuscript(self):
        env = os.environ.copy()
        env.pop("FORECASTING_ALLOW_MARKERS", None)
        run = subprocess.run(
            [sys.executable, "-IB", "forecasting/scripts/check_manuscript.py"],
            cwd=REPO, env=env, text=True, capture_output=True,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertIn("Forecasting manuscript: 0 failure(s).", run.stdout)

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

    def test_whole_threshold_pins_follow_a_changed_price_index(self):
        components, replication, _ = build_text_figures.read_inputs()
        levels = replication["bls_fcsuti_index"]["levels_2013_100"]
        levels["2025"] *= 1.01
        replication["decompositions"]["2022-2025"]["bls_price_factor"] = levels["2025"] / levels["2022"]
        key = "forecasting/data/text_figures.json"
        path = self.root / key
        changed = json.loads(self.outputs[key])
        changed.update(build_text_figures.figures(components, replication))
        try:
            path.write_text(json.dumps(changed))
            errors = guard.check_figures(SOURCE, guard.claims(self.root), CITED)
            for phrase in ("would have captured", "would still have left"):
                self.assertTrue(any(phrase in e and "expected once" in e for e in errors), errors)
            self.assertFalse(any("Prices therefore account" in e for e in errors))
        finally:
            path.write_bytes(self.outputs[key])

    def test_increment_pin_requires_same_rounded_mae_in_each_period(self):
        key = "forecasting/data/pce_rule_scores_2006_2025.json"
        path = self.root / key
        for span in ("2006–2019", "2020–2025"):
            for field in ("mean_absolute_error_without_increment_percent", "mean_absolute_error_percent"):
                with self.subTest(span=span, field=field):
                    changed = json.loads(self.outputs[key])
                    changed["rules"]["pce"]["periods"][span][field] += 0.01
                    try:
                        path.write_text(json.dumps(changed))
                        with self.assertRaisesRegex(ValueError, f"Without the increment, {span}"):
                            guard.claims(self.root)
                    finally:
                        path.write_bytes(self.outputs[key])

    def test_claims_follow_values_even_after_an_artifact_is_rebuilt(self):
        self.assertEqual(guard.check_figures(SOURCE, guard.claims(self.root), CITED), [])
        for key, fields, new, phrase in (
            ("forecasting/data/text_figures.json", "renter_growth_2024_2025.rental_assistance_points",
             100, "rental assistance alone"),
            ("forecasting/data/rule_scores_2020_2025.json",
             "runs.package.stages.without_home_internet.mean_absolute_error_2020_2024_percent",
             0.38, "our main run misses"),
            ("forecasting/data/pce_rule_scores_2006_2025.json",
             "rules.cpi_u.periods.2006–2019.mean_absolute_error_percent", 1.14, "Over 2006"),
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
                    errors = guard.check_figures(SOURCE, guard.claims(self.root), CITED)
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
                errors = guard.check_figures(SOURCE, guard.claims(self.root), CITED)
                self.assertTrue(any(phrase in e for e in errors), errors)
            finally:
                path.write_text(original)

    def test_publication_date_must_match_the_workbook(self):
        path = self.root / "forecasting/data/release_dates.json"
        original = path.read_text()
        try:
            changed = json.loads(original)
            row = max((r for r in changed["current_method"] if r["thresholds"]), key=lambda r: r["target_year"])
            row["thresholds"]["date"] = "2026-08-25"
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "thresholds workbook dates publication"):
                guard.claims(self.root)
        finally:
            path.write_text(original)

    def test_window_composition_follows_the_rolling_receipt(self):
        path = self.root / "data/current/rolling_forecast_2026_09_09.json"
        original = path.read_text()
        try:
            changed = json.loads(original)
            for scenario in changed["scenarios"].values():
                scenario["years"]["2030"]["ce_window"].update(observed_quarters=4, projected_quarters=16)
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "quarter counts"):
                guard.claims(self.root)
            changed["scenarios"]["zero_real"]["years"]["2030"]["ce_window"].update(
                observed_quarters=0, projected_quarters=20
            )
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "different CE windows"):
                guard.claims(self.root)
        finally:
            path.write_text(original)

    def test_tenure_code_three_matches_the_text(self):
        path = self.root / "data/inkind/ce_inkind_bls_components_2019_2025.json"
        original = path.read_text()
        try:
            changed = json.loads(original)
            changed["item_level"]["all_rules_off_check"]["sample_policy"]["tenure3"] = "exclude"
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "summary run no longer uses the sample"):
                guard.claims(self.root)
        finally:
            path.write_text(original)

    def test_no_unit_has_tenure_code_three(self):
        path = self.root / "data/inkind/ce_inkind_bls_components_2019_2025.json"
        original = path.read_text()
        try:
            changed = json.loads(original)
            changed["item_level"]["definition_check"]["2025"]["member_roles"]["code_3_units"] = 1
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "tenure code 3, which the text says none has"):
                guard.claims(self.root)
        finally:
            path.write_text(original)

    def test_item_level_sample_matches_the_text(self):
        path = self.root / "data/inkind/ce_inkind_bls_components_2019_2025.json"
        original = path.read_text()
        try:
            changed = json.loads(original)
            changed["runs"]["package_item_level"]["sample_policy"]["tenure5"] = "exclude"
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, "item-level runs no longer use the sample"):
                guard.claims(self.root)
        finally:
            path.write_text(original)


class EvidenceTests(unittest.TestCase):
    def reject_receipt(self, name, mutate):
        path = REPO / f"data/{name}.json"
        receipt = json.loads(path.read_bytes())
        mutate(receipt)
        read = Path.read_bytes
        with patch.object(Path, "read_bytes", lambda p: json.dumps(receipt).encode() if p == path else read(p)):
            with self.assertRaises(ValueError):
                guard.claims(REPO)

    def test_sample_evidence(self):
        name = "inkind/ce_inkind_bls_components_2019_2025"
        for value in (None, False, 0.0, 1):
            with self.subTest(count=value):
                self.reject_receipt(name, lambda r: r["item_level"]["definition_check"]["2025"]
                                    ["member_roles"].update(code_3_units=value))
        for mutation in (
            lambda i: i["definition_check"].pop("2025"),
            lambda i: i["cumulative"]["stages"]["home_equity"]["sample_policy"].update(tenure5="include"),
            lambda i: i["home_equity_stage_less_fcsuti_bls_definition_percent"].clear(),
            lambda i: i["cumulative"]["years"]["2025"]["home_equity"]["with_in_kind"].update(renter=1),
        ):
            with self.subTest(mutation=mutation):
                self.reject_receipt(name, lambda r: mutation(r["item_level"]))

    def test_rolling_evidence(self):
        def wrong_split(r):
            for scenario in r["scenarios"].values():
                scenario["years"]["2026"]["ce_window"].update(observed_quarters=1, projected_quarters=19)

        def swap(r, field):
            rows = r["scenarios"]["ce_trend"]["years"]["2035"]["median_diagnostics"]
            if isinstance(rows, dict):
                rows = rows.values()
            yes = next(row for row in rows if row[field])
            no = next(row for row in rows if not row[field])
            yes[field], no[field] = False, True

        for mutation in (
            wrong_split,
            lambda r: r["scenarios"].update(extra=r["scenarios"]["zero_real"]),
            lambda r: r["scenarios"]["ce_trend"].update(real_growth_rate=0),
            lambda r: swap(r, "thin_support"),
            lambda r: swap(r, "local_median_topcode_warning"),
            lambda r: r["assumptions"]["ce"]["annual_cpi"]["CUUR0000SA0"].update({"2025": 320}),
        ):
            with self.subTest(mutation=mutation):
                self.reject_receipt("current/rolling_forecast_2026_09_09", mutation)

    def test_prices_and_rank(self):
        with self.subTest("annual CPI"):
            self.reject_receipt("bls_cpi_series", lambda r: r["CUUR0000SA0"].update({"2025": 320}))

        with self.subTest("missing month"), patch.object(
            manuscript_claims, "cpi_months", side_effect=[set(range(1, 13)), set(range(1, 12))]
        ), self.assertRaises(ValueError):
            guard.claims(REPO)

        def rename(r):
            weights = r["results"]["2025"]["variants"]["exclude_unresolved"]["construction"]["cpi_component_weights"]
            weights["other"] = weights.pop("food")

        with self.subTest("component names"):
            self.reject_receipt("current/ce_replication_2019_2025", rename)
        original = manuscript_claims.table

        def rerank(repo, name, **kwargs):
            rows = original(repo, name, **kwargs)
            if name == "backtest":
                rows[0][-1] = "0.10"
            return rows

        outputs = {f"forecasting/tables/{name}.md" for name in guard.TABLES.values()}
        expected = {key: (REPO / key).read_bytes() for key in [*outputs, *guard.JSON_OUTPUTS]}
        with patch.object(guard, "table", rerank):
            self.assertIn("the repaired benchmark ranking has changed", guard.check_artifacts(REPO, SOURCE, expected))

    def test_selection_sample_and_publication_sources(self):
        pins = guard.claims(REPO)
        for old, new in (
            ("scored best", "scored worst"),
            ("We kept the equal blend", "We dropped the equal blend"),
            ("the records our sample rules keep", "all its records"),
            ("[@blsthresholdsxlsx, source note]", ""),
            ("[@blsthresholdsxlsx, source note; @forecastrecord]", "[@forecastrecord]"),
        ):
            with self.subTest(old=old):
                changed = re.sub(r"\s+".join(map(re.escape, old.split())), new, SOURCE, count=1)
                self.assertNotEqual(changed, SOURCE)
                self.assertTrue(guard.check_text(changed, BIB, pins, CITED))


if __name__ == "__main__":
    unittest.main()
