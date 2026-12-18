"""Exercise the forecasting score generator against the receipts and altered copies."""

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from statistics import mean
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tests"))
from forecasting_generator import assert_rejected
sys.path.pop(0)

SCRIPT = Path("forecasting/scripts/build_rule_scores.py")
CURRENT = Path("data/current/ce_replication_2019_2025.json")
COMPONENTS = Path("data/inkind/ce_inkind_bls_components_2019_2025.json")
UNCERTAINTY = Path("data/inkind/ce_replicate_uncertainty_2019_2025.json")
CURRENT_SOURCE = CURRENT.with_name("provenance.json")
INKIND_SOURCE = COMPONENTS.with_name("provenance.json")
INPUTS = (CURRENT, COMPONENTS, UNCERTAINTY, CURRENT_SOURCE, INKIND_SOURCE)
MANIFESTS = (CURRENT.with_name("SHA256SUMS"), COMPONENTS.with_name("SHA256SUMS"))
SCORES = Path("forecasting/data/rule_scores_2020_2025.json")
TABLES = Path("forecasting/tables")
RULES = TABLES / "rule_scores.md"
FEASIBLE = TABLES / "growth_rule_runs.md"
AFTER = TABLES / "growth_rule_after_the_fact.md"


def read(path):
    return json.loads((REPO / path).read_bytes())


def generate(root, output):
    return subprocess.run(
        [sys.executable, "-IB", str(SCRIPT), "--output-root", str(output)],
        cwd=root, capture_output=True, text=True, check=False,
    )


class ForecastingScoreTests(unittest.TestCase):
    def test_outputs_regenerate_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            result = generate(REPO, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs = {SCORES, RULES, FEASIBLE, AFTER}
            self.assertEqual({p.relative_to(output) for p in output.rglob("*") if p.is_file()}, outputs)
            for path in outputs:
                self.assertEqual((output / path).read_bytes(), (REPO / path).read_bytes(), path)

    def test_input_hashes_and_commits(self):
        inputs = read(SCORES)["inputs"]
        self.assertEqual(set(inputs), {str(p) for p in INPUTS + MANIFESTS})
        for path in INPUTS + MANIFESTS:
            digest = hashlib.sha256((REPO / path).read_bytes()).hexdigest()
            self.assertEqual(inputs[str(path)]["sha256"], digest)
        self.assertEqual(inputs[str(CURRENT)]["calculator_commit"], read(CURRENT_SOURCE)["calculator_commit"])
        for path in (COMPONENTS, UNCERTAINTY):
            receipt = read(INKIND_SOURCE)["artifacts"][str(path)]
            self.assertEqual(inputs[str(path)]["calculator_commit"], receipt["calculator_commit"])

    def test_scores_match_receipts(self):
        scores = read(SCORES)
        self.assertEqual(scores["standard_error_multiple"], 1)
        for row in read(CURRENT)["projection_evaluation"]["rows"]:
            rule = scores["rules"][row["rule"]]
            year = str(row["target_year"])
            self.assertEqual(rule["annual_mean_absolute_error_percent"][year], row["mean_absolute_error_percent"])
            for tenure, error in row["errors_percent"].items():
                self.assertEqual(rule["cells"][year][tenure]["error_percent"], error)

        components = read(COMPONENTS)["runs"]
        uncertainty = read(UNCERTAINTY)["runs"]
        self.assertEqual(set(scores["runs"]), set(components))
        for run, result in scores["runs"].items():
            levels = components[run]["years"]
            self.assertIs(result["feasible"], components[run]["deflator"] == "package")
            self.assertEqual(set(result["stages"]), {"without_home_internet", "without_in_kind", "with_in_kind"})
            for stage, score in result["stages"].items():
                errors, ses, differences = [], [], []
                within = 0
                for year in range(2020, 2026):
                    growth = uncertainty[run]["growth"][f"{year-1}-{year}"]
                    for tenure, bls in growth["bls_growth"].items():
                        old = levels[str(year-1)][stage]["gap_percent"][tenure]
                        new = levels[str(year)][stage]["gap_percent"][tenure]
                        cell = score["cells"][str(year)][tenure]
                        error = cell["error_percent"]
                        self.assertAlmostEqual(error, (new - old) / (1 + old / 100), places=10)
                        if stage == "without_home_internet":
                            old_level = levels[str(year-1)][stage]["thresholds"][tenure]
                            new_level = levels[str(year)][stage]["thresholds"][tenure]
                            estimate = 100 * (new_level - old_level) / old_level
                            self.assertAlmostEqual(cell["growth_percent"], estimate, places=10)
                            self.assertIsNone(cell["growth_standard_error_points"])
                            self.assertIsNone(cell["error_standard_error_percent"])
                            self.assertIsNone(cell["within_one_standard_error"])
                        else:
                            estimate = growth[stage][tenure]["estimate"]
                            se = growth[stage][tenure]["standard_error"]
                            self.assertEqual(cell["growth_standard_error_points"], se)
                            ses.append(se)
                            covered = abs(error * (1 + bls / 100)) <= scores["standard_error_multiple"] * se
                            self.assertIs(cell["within_one_standard_error"], covered)
                            within += covered
                        other = 100 * ((100 + estimate) / (100 + bls) - 1)
                        self.assertAlmostEqual(cell["error_from_growth_percent"], other, places=10)
                        differences.append(abs(error - other))
                        errors.append(error)
                self.assertLessEqual(max(differences), 0.01)
                self.assertAlmostEqual(score["max_difference_points"], max(differences), places=10)
                if stage == "without_home_internet":
                    self.assertIsNone(score["growth_standard_error_range_points"])
                    self.assertIsNone(score["within_one_standard_error"])
                else:
                    self.assertEqual(score["growth_standard_error_range_points"], [min(ses), max(ses)])
                    self.assertEqual(score["within_one_standard_error"], within)
                self.assertEqual(len(errors), 18)

    def test_means_excluding_2025(self):
        scores = read(SCORES)
        results = list(scores["rules"].values())
        for run in scores["runs"].values():
            results.extend(run["stages"].values())
        self.assertEqual(len(results), 4 + 6 * 3)
        for score in results:
            errors = [
                abs(cell["error_percent"]) for year, row in score["cells"].items()
                if year != "2025" for cell in row.values()
            ]
            self.assertEqual(len(errors), 15)
            self.assertAlmostEqual(score["mean_absolute_error_2020_2024_percent"], mean(errors), places=12)

    def table_rows(self, path):
        table = (REPO / path).read_text()
        self.assertNotIn("-0.00", table)
        return [[cell.strip() for cell in row.strip("|").split("|")] for row in table.splitlines()[2:]]

    def test_registered_forecast_labels(self):
        benchmark = self.table_rows(TABLES / "backtest.md")
        self.assertEqual([row[0] for row in benchmark], [
            "CPI-U", "Composite prices (fixed 2019 base)", "Replication growth", "**Equal blend**",
        ])
        self.assertEqual(
            (REPO / TABLES / "nowcast.md").read_text().splitlines()[0],
            "| Tenure | Replication growth | Composite prices | Equal blend | Registered 2025 forecast |",
        )
        evaluation = self.table_rows(TABLES / "evaluation_main.md")
        self.assertEqual([row[0] for row in evaluation], [
            "**Registered equal blend**", "Replication growth", "Composite prices", "CPI-U",
        ])
        levels = (REPO / TABLES / "evaluation_levels_main.md").read_text().splitlines()[0]
        self.assertEqual(levels.split("|")[3].strip(), "Registered forecast")

    def test_growth_run_labels(self):
        for path, header in ((FEASIBLE, "Run (own CPI weights)"), (AFTER, "Run (BLS FCSUti index)")):
            with self.subTest(path=path):
                self.assertTrue((REPO / path).read_text().startswith(f"| {header} |"))
                self.assertEqual(
                    [row[0] for row in self.table_rows(path)],
                    ["Spending summaries"] * 3 + ["Published definitions"] * 3 + ["Item-level records"] * 3,
                )

    def error_columns(self, score):
        errors = [c["error_percent"] for year in score["cells"].values() for c in year.values()]
        self.assertEqual(len(errors), 18)
        self.assertAlmostEqual(score["mean_absolute_error_percent"], mean(map(abs, errors)), places=12)
        self.assertAlmostEqual(score["mean_signed_error_percent"], mean(errors), places=12)
        self.assertEqual(score["largest_absolute_error_percent"], max(map(abs, errors)))
        self.assertEqual(score["below_bls"], sum(e < 0 for e in errors))
        signed = score["mean_signed_error_percent"]
        return [
            f"{score['mean_absolute_error_percent']:.2f}%",
            f"{signed:+.2f}%" if round(signed, 2) else "0.00%",
            f"{score['largest_absolute_error_percent']:.2f}%",
        ]

    def test_table_rounding_signs_and_counts(self):
        scores = read(SCORES)
        rows = []
        for name in ("cpi_u", "fcsuti_cpi", "replication_ratio", "blend"):
            rule = scores["rules"][name]
            annual = rule["annual_mean_absolute_error_percent"]
            rows.append([
                rule["label"], *(f"{annual[str(y)]:.2f}%" for y in range(2020, 2026)),
                *self.error_columns(rule), str(rule["below_bls"]),
            ])
        self.assertEqual(self.table_rows(RULES), rows)
        for path, feasible in ((FEASIBLE, True), (AFTER, False)):
            rows = []
            for run in scores["runs"].values():
                if run["feasible"] != feasible:
                    continue
                baseline = run["stages"]["without_home_internet"]
                rows.append([
                    run["label"], "Without home internet or benefits", *self.error_columns(baseline), "—", "—",
                ])
                for stage, label in (("without_in_kind", "without"), ("with_in_kind", "with")):
                    score = run["stages"][stage]
                    low, high = score["growth_standard_error_range_points"]
                    rows.append([
                        run["label"], f"Home internet {label} benefits", *self.error_columns(score),
                        f"{low:.2f}–{high:.2f}", str(score["within_one_standard_error"]),
                    ])
            self.assertEqual(len(rows), 9)
            self.assertEqual(self.table_rows(path), rows)


class ScoreMutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Each run still checks every digest. Reuse the generator's decoded
        # receipts only for byte-identical inputs that it reads without edits.
        cls.decoded = dict.fromkeys((REPO / path).read_bytes() for path in INPUTS)
        cls.addClassCleanup(cls.decoded.clear)

    def reject(self, changes, problem, rehash=True):
        loads = json.loads

        def decode(raw, **options):
            if raw not in self.decoded:
                return loads(raw, **options)
            if self.decoded[raw] is None:
                self.decoded[raw] = loads(raw, **options)
            return self.decoded[raw]

        with tempfile.TemporaryDirectory() as tmp:
            root, output = Path(tmp) / "repo", Path(tmp) / "out"
            (root / SCRIPT).parent.mkdir(parents=True)
            shutil.copyfile(REPO / SCRIPT, root / SCRIPT)
            for path in INPUTS:
                target = root / path
                target.parent.mkdir(parents=True, exist_ok=True)
                if path in changes:
                    target.write_text(json.dumps(changes[path]))
                else:
                    target.symlink_to(REPO / path)
            # Reseal semantic mutations so a stale hash cannot mask the failure.
            for path in MANIFESTS:
                lines = []
                for line in (REPO / path).read_text().splitlines():
                    digest, name = line.split()
                    if rehash and Path(name) in changes:
                        digest = hashlib.sha256((root / name).read_bytes()).hexdigest()
                    lines.append(f"{digest}  {name}")
                (root / path).write_text("\n".join(lines) + "\n")
            with patch.object(json, "loads", decode):
                assert_rejected(self, root / SCRIPT, output, problem)

    def test_manifest_mismatch(self):
        for path in INPUTS:
            with self.subTest(path=path):
                self.reject({path: {}}, f"SHA-256 mismatch for {path}", rehash=False)

    def test_missing_and_extra_dimensions(self):
        docs = {path: read(path) for path in (CURRENT, COMPONENTS, UNCERTAINTY)}
        year = ("runs", "package", "years")
        growth = ("runs", "fcsuti", "growth")
        for path, keys, key, problem in (
            (COMPONENTS, ("runs",), "package", "Component runs"),
            (UNCERTAINTY, ("runs",), "fcsuti_item_level", "Uncertainty runs"),
            (COMPONENTS, year, "2019", "components years"),
            (COMPONENTS, year + ("2020",), "without_in_kind", "components stages"),
            (COMPONENTS, year + ("2025", "with_in_kind", "gap_percent"), "renter", "gap_percent tenures"),
            (UNCERTAINTY, growth, "2019-2020", "growth years"),
            (UNCERTAINTY, growth + ("2022-2023",), "with_in_kind", "growth stages"),
            (UNCERTAINTY, growth + ("2024-2025", "bls_growth"), "renter", "bls_growth tenures"),
            (CURRENT, ("projection_evaluation", "rows", 0, "errors_percent"), "renter", "tenures"),
        ):
            doc = node = docs[path]
            for part in keys:
                node = node[part]
            for missing in (True, False):
                with self.subTest(path=path, keys=keys, missing=missing), patch.dict(node):
                    if missing:
                        del node[key]
                    else:
                        node["unexpected"] = node[key]
                    self.reject({path: doc}, problem)

    def test_projection_coverage(self):
        for change, problem in (("remove", "rule and year"), ("repeat", "Duplicate projection")):
            with self.subTest(change=change):
                doc = read(CURRENT)
                rows = doc["projection_evaluation"]["rows"]
                if change == "remove":
                    rows.pop()
                else:
                    rows.append(rows[0])
                self.reject({CURRENT: doc}, problem)

    def test_unknown_deflator(self):
        for path in (COMPONENTS, UNCERTAINTY):
            with self.subTest(path=path):
                doc = read(path)
                doc["runs"]["package"]["deflator"] = "unknown"
                self.reject({path: doc}, "deflator for package")

    def test_deflators_swapped_in_both_receipts(self):
        docs = {path: read(path) for path in (COMPONENTS, UNCERTAINTY)}
        for doc in docs.values():
            first, second = doc["runs"]["package"], doc["runs"]["fcsuti"]
            first["deflator"], second["deflator"] = second["deflator"], first["deflator"]
        self.reject(docs, "deflator for package")

    def test_nonfinite_values(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                doc = read(CURRENT)
                doc["projection_evaluation"]["rows"][0]["errors_percent"]["renter"] = value
                self.reject({CURRENT: doc}, "finite number")

    def test_package_baseline(self):
        doc = read(COMPONENTS)
        year = doc["runs"]["package"]["years"]["2019"]
        year["without_home_internet"]["gap_percent"]["renter"] += 0.001
        self.reject({COMPONENTS: doc}, "package without_home_internet vs replication_ratio 2020 renter")

    def test_baseline_growth_disagrees_with_gap(self):
        doc = read(COMPONENTS)
        year = doc["runs"]["fcsuti_item_level"]["years"]["2025"]
        year["without_home_internet"]["thresholds"]["renter"] += 1
        self.reject({COMPONENTS: doc}, "fcsuti_item_level without_home_internet 2025 renter growth error")

    def test_growth_disagreement(self):
        for stage in ("without_in_kind", "with_in_kind"):
            with self.subTest(stage=stage):
                doc = read(UNCERTAINTY)
                growth = doc["runs"]["package_item_level"]["growth"]["2021-2022"]
                growth[stage]["owner_without_mortgage"]["estimate"] += 0.1
                self.reject({UNCERTAINTY: doc}, "growth error differs by more than 0.01")

    def test_small_difference_must_follow_from_implicate_averaging(self):
        doc = read(COMPONENTS)
        year = doc["runs"]["package"]["years"]["2025"]
        year["with_in_kind"]["gap_percent"]["renter"] += 0.001
        self.reject({COMPONENTS: doc}, "package with_in_kind 2025 renter implicate difference")


if __name__ == "__main__":
    unittest.main()
