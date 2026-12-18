"""Check the aggregate-consumption scores against the inputs and altered copies."""

import csv
import hashlib
import json
import math
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from statistics import mean

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from forecasting.scripts.build_pce_rule import percent
sys.path.pop(0)
sys.path.insert(0, str(REPO / "tests"))
from forecasting_generator import assert_rejected
sys.path.pop(0)

SCRIPT = Path("forecasting/scripts/build_pce_rule.py")
PCE = Path("forecasting/data/pce")
CPI = Path("data/bls_cpi_series.json")
EARLIER = Path("data/threshold_series.json")
CURRENT = Path("data/current/ce_replication_2019_2025.json")
SCORES = Path("forecasting/data/pce_rule_scores_2006_2025.json")
ERRORS = Path("forecasting/tables/pce_rule_scores.md")
GROWTH = Path("forecasting/tables/cumulative_growth.md")
PERIODS = ((2005, 2019), (2019, 2025))
VARIANT = "pce_composite_chosen_after_scoring"
LABELS = {
    "cpi_u": "CPI-U",
    "fcsuti_cpi": "Composite prices",
    "pce": "Aggregate consumption (adapted from Corinth)",
    VARIANT: "Aggregate consumption with composite prices (chosen after scoring)",
}
TENURES = {
    "owner_with_mortgage": "Owners with mortgages",
    "owner_without_mortgage": "Owners without mortgages",
    "renter": "Renters",
}


def read(path):
    return json.loads((REPO / path).read_bytes())


def generate(root, output):
    return subprocess.run(
        [sys.executable, "-IB", str(SCRIPT), "--output-root", str(output)],
        cwd=root, capture_output=True, text=True, check=False,
    )


def series(name):
    with (REPO / PCE / name).open(newline="") as stream:
        rows = csv.reader(stream)
        next(rows)
        return {stamp: float(value) for stamp, value in rows if value}


def consumption_factor(year, index):
    pce = series(f"vintages/PCECA_{year + 1}.csv")
    population = series(f"vintages/CNP16OV_{year + 1}.csv")
    real = []
    for k in range(year - 6, year):
        people = mean(population[f"{k}-{m:02}-01"] for m in range(1, 13))
        real.append(pce[f"{k}-01-01"] * 1_000 / people / index[k])
    return index[year] / index[year - 1] * sum(real[1:]) / sum(real[:-1])


class PceScoreTests(unittest.TestCase):
    def test_outputs_regenerate_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp)
            result = generate(REPO, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            outputs = {SCORES, ERRORS, GROWTH}
            self.assertEqual({p.relative_to(output) for p in output.rglob("*") if p.is_file()}, outputs)
            for path in outputs:
                self.assertEqual((output / path).read_bytes(), (REPO / path).read_bytes(), path)

    def test_inputs_and_vintages(self):
        scores = read(SCORES)
        paths = {CPI, EARLIER, CURRENT, PCE / "SHA256SUMS", PCE / "PROVENANCE.md"}
        for line in (REPO / PCE / "SHA256SUMS").read_text().splitlines():
            digest, name = line.split()
            self.assertEqual(hashlib.sha256((REPO / PCE / name).read_bytes()).hexdigest(), digest)
            paths.add(PCE / name)
        self.assertEqual(set(scores["inputs"]), {str(p) for p in paths})
        for path in paths:
            digest = hashlib.sha256((REPO / path).read_bytes()).hexdigest()
            self.assertEqual(scores["inputs"][str(path)]["sha256"], digest)
        self.assertEqual(scores["vintages"], {str(y): f"{y + 1}-02-15" for y in range(2006, 2026)})
        self.assertEqual(scores["cpi_cross_check_skipped_years"], {s: [2025] for s in read(CPI)})
        self.assertEqual(scores["tenures"], TENURES)
        self.assertEqual(scores["composite_weights"], {
            "CUUR0000SAF": 30, "CUUR0000SAA": 5, "CUUR0000SAH1": 45,
            "CUUR0000SAH2": 12, "CUUR0000SEED": 4,
        })
        self.assertEqual(scores["consumption_window_years"], 5)
        self.assertEqual(scores["proxy_increment"], 0.001)
        self.assertEqual(list(scores["rules"]), list(LABELS))
        for rule, label in LABELS.items():
            self.assertEqual(scores["rules"][rule]["label"], label)
        self.assertIn("primary", scores["rules"]["pce"]["specification"])
        self.assertIn("chosen after scoring", scores["rules"][VARIANT]["specification"])

    def test_factors_from_fixed_base_indexes(self):
        # A fixed 2000 base gives an independent check on both moving windows.
        prices = read(CPI)
        aliases = {"SA0": "CPIAUCNS", "SAF": "CPIFABNS", "SAA": "CPIAPPNS"}
        for code, annual in prices.items():
            monthly = series(aliases.get(code.removeprefix("CUUR0000"), code) + ".csv")
            for y in range(2000, 2005):
                annual[str(y)] = mean(monthly[f"{y}-{m:02}-01"] for m in range(1, 13))

        rules = read(SCORES)["rules"]
        indexes = {"pce": {2000: 1}, VARIANT: {2000: 1}}
        for y in range(2001, 2026):
            ratios = {
                code.removeprefix("CUUR0000"): annual[str(y)] / annual[str(y - 1)]
                for code, annual in prices.items()
            }
            basket = (30 * ratios["SAF"] + 5 * ratios["SAA"] + 45 * ratios["SAH1"]
                      + 12 * ratios["SAH2"] + 4 * ratios["SEED"]) / 96
            indexes["pce"][y] = indexes["pce"][y - 1] * (ratios["SA0"] + 0.001)
            indexes[VARIANT][y] = indexes[VARIANT][y - 1] * basket
            if y < 2006:
                continue
            expected = {"cpi_u": ratios["SA0"], "fcsuti_cpi": basket}
            for rule, index in indexes.items():
                expected[rule] = consumption_factor(y, index)
            for rule, factor in expected.items():
                for tenure in TENURES:
                    cell = rules[rule]["cells"][str(y)][tenure]
                    self.assertAlmostEqual(cell["growth_factor"], factor, delta=1e-13)

    def threshold_periods(self):
        earlier = read(EARLIER)["series"]["bls-corrected-2026-07-17"]["segments"]
        earlier = earlier["published_2005_2019"]["years"]
        current = read(CURRENT)["results"]
        for base, end in PERIODS:
            levels = {}
            for y in range(base, end + 1):
                if base == 2005:
                    levels[y] = {t: earlier[str(y)][t]["threshold"] for t in TENURES}
                else:
                    levels[y] = current[str(y)]["published"]
            yield base, end, levels

    def test_without_increment_from_cpi_u_levels(self):
        periods = read(SCORES)["rules"]["pce"]["periods"]
        cpi = {int(y): level for y, level in read(CPI)["CUUR0000SA0"].items()}
        monthly = series("CPIAUCNS.csv")
        for y in range(2000, 2005):
            cpi[y] = mean(monthly[f"{y}-{m:02}-01"] for m in range(1, 13))
        for base, end, levels in self.threshold_periods():
            absolute_errors = []
            for y in range(base + 1, end + 1):
                factor = consumption_factor(y, cpi)
                absolute_errors.extend(
                    abs(100 * (levels[y - 1][t] * factor / levels[y][t] - 1))
                    for t in TENURES
                )
            period = periods[f"{base + 1}–{end}"]
            sensitivity = period["mean_absolute_error_without_increment_percent"]
            self.assertAlmostEqual(sensitivity, mean(absolute_errors), delta=1e-12)
            self.assertEqual(percent(sensitivity), percent(period["mean_absolute_error_percent"]))

    def test_errors_summaries_and_chains(self):
        scores = read(SCORES)
        for base, end, levels in self.threshold_periods():
            span = f"{base}–{end}"
            for t in TENURES:
                growth = 100 * (levels[end][t] / levels[base][t] - 1)
                self.assertEqual(scores["bls_cumulative_growth_percent"][t][span], growth)
            for name, rule in scores["rules"].items():
                self.assertEqual(set(rule["cells"]), set(map(str, range(2006, 2026))))
                errors, factors = [], []
                for y in range(base + 1, end + 1):
                    cells = rule["cells"][str(y)]
                    self.assertEqual(set(cells), set(TENURES))
                    factors.append(cells["renter"]["growth_factor"])
                    for t, cell in cells.items():
                        expected = 100 * (levels[y - 1][t] * factors[-1] / levels[y][t] - 1)
                        self.assertEqual(cell["error_percent"], expected)
                        errors.append(expected)
                period = rule["periods"][f"{base + 1}–{end}"].copy()
                if name == "pce":
                    del period["mean_absolute_error_without_increment_percent"]
                self.assertEqual(period, {
                    "mean_absolute_error_percent": mean(map(abs, errors)),
                    "mean_signed_error_percent": mean(errors),
                    "largest_absolute_error_percent": max(map(abs, errors)),
                })
                self.assertEqual(rule["cumulative_growth_percent"][span], 100 * (math.prod(factors) - 1))

    def table_rows(self, path):
        text = (REPO / path).read_text()
        self.assertNotIn("-0.00", text)
        return [line.strip("| ").split(" | ") for line in text.splitlines()[2:]]

    def test_table_rounding_and_signs(self):
        scores = read(SCORES)
        errors, growth = [], []
        for tenure, label in TENURES.items():
            values = scores["bls_cumulative_growth_percent"][tenure]
            growth.append([label, *(f"{values[span]:.2f}%" for span in ("2005–2019", "2019–2025"))])
        for rule, label in LABELS.items():
            score = scores["rules"][rule]
            row = [label]
            for span in ("2006–2019", "2020–2025"):
                period = score["periods"][span]
                row.extend([
                    f"{period['mean_absolute_error_percent']:.2f}%",
                    f"{period['mean_signed_error_percent']:+.2f}%",
                    f"{period['largest_absolute_error_percent']:.2f}%",
                ])
            errors.append(row)
            values = score["cumulative_growth_percent"]
            growth.append([label, *(f"{values[span]:.2f}%" for span in ("2005–2019", "2019–2025"))])
        self.assertEqual(self.table_rows(ERRORS), errors)
        self.assertEqual(self.table_rows(GROWTH), growth)
        for value in (-0.004, -0.0, 0.004):
            for signed in (False, True):
                self.assertEqual(percent(value, signed), "0.00%")


class PceMutationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name) / "repo"
        shutil.copytree(REPO / PCE, cls.root / PCE)
        for name in (SCRIPT, CURRENT, EARLIER, CPI):
            (cls.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / name, cls.root / name)

    @contextmanager
    def changed_input(self, path, replacement, *, reseal=True):
        # Restore both files before the next mutation, including subtests.
        try:
            self.write_replacement(path, replacement, reseal)
            with tempfile.TemporaryDirectory() as tmp:
                yield Path(tmp) / "out"
        finally:
            if (REPO / path).exists():
                shutil.copyfile(REPO / path, self.root / path)
            else:
                (self.root / path).unlink(missing_ok=True)
            if reseal and path.suffix == ".csv":
                shutil.copyfile(REPO / PCE / "SHA256SUMS", self.root / PCE / "SHA256SUMS")

    def write_replacement(self, path, replacement, reseal):
        root = self.root
        if replacement is None:
            (root / path).unlink()
        else:
            (root / path).write_text(replacement)
        # A stale digest would hide the failure the altered CSV should trigger.
        if reseal and path.suffix == ".csv":
            manifest = root / PCE / "SHA256SUMS"
            entries = []
            for line in manifest.read_text().splitlines():
                digest, name = line.split()
                if PCE / name == path:
                    if replacement is None:
                        continue
                    digest = hashlib.sha256((root / path).read_bytes()).hexdigest()
                entries.append(f"{digest}  {name}")
            manifest.write_text("\n".join(entries) + "\n")

    def reject(self, path, replacement, problem, *, reseal=True):
        with self.changed_input(path, replacement, reseal=reseal) as output:
            assert_rejected(self, self.root / SCRIPT, output, problem)

    def test_hash_mismatch_including_unused_vintage(self):
        for name in ("CPIAPPNS.csv", "vintages/PCECA_2017.csv", "vintages/A794RC0A052NBEA_2014.csv"):
            with self.subTest(name=name):
                self.reject(PCE / name, "", f"SHA-256 mismatch for {PCE / name}", reseal=False)

    def test_missing_vintage(self):
        for reseal in (True, False):
            with self.subTest(reseal=reseal):
                name = "vintages/CNP16OV_2026.csv"
                self.reject(PCE / name, None, name, reseal=reseal)

    def test_unlisted_csv(self):
        path = PCE / "SHA256SUMS"
        lines = (REPO / path).read_text().splitlines()
        self.reject(path, "\n".join(lines[1:]), "Missing from forecasting/data/pce/SHA256SUMS")
        extra = PCE / "unlisted.csv"
        self.reject(extra, "", "Missing from forecasting/data/pce/SHA256SUMS", reseal=False)
        self.assertFalse((self.root / extra).exists())

    def test_wrong_vintage_date(self):
        path = PCE / "vintages/PCECA_2018.csv"
        data = (REPO / path).read_text().replace("20180215", "20190215")
        self.reject(path, data, "Expected observation_date and PCECA_20180215")

    def test_missing_year_or_month(self):
        for name, prefix, problem in (
            ("vintages/PCECA_2007.csv", "2000-", "Missing PCE for 2000 in vintages/PCECA_2007.csv"),
            ("vintages/CNP16OV_2026.csv", "2024-12-", "CNP16OV_2026.csv 2024 needs twelve months, missing [12]"),
            ("CPIAUCNS.csv", "2000-01-", "CPIAUCNS) 2000 needs twelve months, missing [1]"),
            ("CUUR0000SEED.csv", "2004-", "CUUR0000SEED) 2004 needs twelve months"),
        ):
            with self.subTest(name=name, prefix=prefix):
                path = PCE / name
                rows = (REPO / path).read_text().splitlines()
                self.reject(path, "\n".join(r for r in rows if not r.startswith(prefix)), problem)
        doc = read(CURRENT)
        del doc["results"]["2019"]
        self.reject(CURRENT, json.dumps(doc), "Missing BLS thresholds for 2019 in 2019–2025")

    def test_blank_or_repeated_population_month(self):
        path = PCE / "vintages/CNP16OV_2007.csv"
        original = (REPO / path).read_text()
        blank = original.replace("2000-01-01,211410", "2000-01-01,")
        self.reject(path, blank, "CNP16OV_2007.csv 2000 needs twelve months, missing [1]")
        repeated = original.replace("2000-02-01,", "2000-01-01,")
        self.reject(path, repeated, "Duplicate observation 2000-01-01")

    def test_invalid_csv_values(self):
        for name, original, value in (
            ("vintages/PCECA_2007.csv", "6739.4", "nan"),
            ("vintages/PCECA_2007.csv", "6739.4", "0"),
            ("vintages/CNP16OV_2007.csv", "211410", "-1"),
            ("CPIAUCNS.csv", "168.800", "inf"),
        ):
            with self.subTest(name=name, value=value):
                path = PCE / name
                data = (REPO / path).read_text().replace(f"2000-01-01,{original}", f"2000-01-01,{value}")
                self.reject(path, data, f"{name} 2000-01-01 must be finite and positive")

    def test_invalid_json_values(self):
        doc = read(CPI)
        doc["CUUR0000SA0"]["2025"] = float("nan")
        self.reject(CPI, json.dumps(doc), "CPIAUCNS) 2025 must be finite and positive")
        doc = read(EARLIER)
        segment = doc["series"]["bls-corrected-2026-07-17"]["segments"]["published_2005_2019"]
        segment["years"]["2019"]["renter"]["threshold"] = 0
        self.reject(EARLIER, json.dumps(doc), "2005–2019 2019 renter must be finite and positive")
        doc = read(CURRENT)
        doc["results"]["2019"]["published"]["renter"] = -1
        self.reject(CURRENT, json.dumps(doc), "2019–2025 2019 renter must be finite and positive")

    def test_cpi_overlap(self):
        path = PCE / "CUUR0000SEED.csv"
        data = (REPO / path).read_text().replace("2011-01-01,101.412", "2011-01-01,102.412")
        self.reject(path, data, "CUUR0000SEED) 2011 differs by more than 0.06 index points")

    def test_cpi_at_tolerance_and_incomplete_overlap_use_bls(self):
        path = PCE / "CPIAUCNS.csv"
        rows = []
        for line in (REPO / path).read_text().splitlines():
            if line.startswith("2005-"):
                # The BLS annual value is 195.30, exactly 0.06 below this mean.
                line = line.split(",")[0] + ",195.36"
            if not line.startswith("2006-04-"):
                rows.append(line)
        with self.changed_input(path, "\n".join(rows)) as output:
            result = generate(self.root, output)
            self.assertEqual(result.returncode, 0, result.stderr)
            scores = json.loads((output / SCORES).read_bytes())
        self.assertEqual(scores["cpi_cross_check_skipped_years"]["CUUR0000SA0"], [2006, 2025])
        self.assertEqual(scores["rules"], read(SCORES)["rules"])

    def test_reference_error_identifies_cell(self):
        for rule, year in (("cpi_u", 2020), ("fcsuti_cpi", 2025)):
            with self.subTest(rule=rule):
                doc = read(CURRENT)
                rows = doc["projection_evaluation"]["rows"]
                row = next(r for r in rows if r["rule"] == rule and r["target_year"] == year)
                row["errors_percent"]["owner_without_mortgage"] += 2e-9
                self.reject(CURRENT, json.dumps(doc), f"{rule} {year} owner_without_mortgage differs")

    def test_missing_reference_error(self):
        doc = read(CURRENT)
        row = next(r for r in doc["projection_evaluation"]["rows"] if r["rule"] == "cpi_u")
        del row["errors_percent"]["renter"]
        self.reject(CURRENT, json.dumps(doc), f"Missing projection_evaluation cpi_u {row['target_year']} renter")


if __name__ == "__main__":
    unittest.main()
